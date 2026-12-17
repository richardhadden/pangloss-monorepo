"""What each change does to a database of a Cypher backend.

`apply_change(tx, change, state)` makes a change to the data, in the transaction `tx`.
`state` is the snapshot of the models *before* the change (see
`pangloss_models.migrations.state`): it says the labels of a model and how a field is stored,
so nothing here needs the classes of the models, which may have changed since.

Changes are written for a model and a field, and select by label (`MATCH (n:Statement)`), so
that one change is made wherever the model is used: subclasses carry the label of their
parents, and a nested model is found without knowing what it is nested in.

Indexes and constraints are changed outside of a transaction (`run_ddl`), as the databases require,
by the backend (`MigrationDialect`); so is what depends on how a backend stores a map (`meta`, an
annotated value, a `TypedDict`). Enums are stored as the values of their members, so changing one is a
change to data like any other. See `implementation_docs/migrations.md` 5.6.
"""

import copy
import dataclasses
import datetime
import inspect
import re
import uuid
from collections.abc import Awaitable, Callable
from contextvars import ContextVar
from typing import Any, NoReturn

import neo4j
from pangloss_models import literals
from pangloss_models.context import (
    DOCUMENT,
    KIND_OF,
    PathEntry,
    propagate_context,
    spaces_of,
)
from pydantic import TypeAdapter
from pangloss_models import (
    PanglossMigrationAnswerNeeded,
    PanglossMigrationError,
    PanglossMigrationNotSupported,
)
from pangloss_models.migrations import changes as c
from pangloss_models.migrations.state import apply_change as state_after
from pangloss_models.migrations.state import rename_field
from pangloss_models.migrations.state import rename_model as state_after_rename

from pangloss_cypher.build_tree import EDGE_MODEL, POSITION
from pangloss_cypher.dialect import MigrationDialect
from pangloss_cypher.migrations.conversion import convert_expression
from pangloss_cypher.transactions import Database, Transaction, dialect
from pangloss_cypher.values import convert_type_for_writing

IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

DIRECT_KINDS = {"document", "entity"}
SCALAR_PROPERTY_KINDS = {"literal", "list", "annotatedValue", "typeVar"}


# ---------------------------------------------------------------------------
# Looking things up, and writing Cypher
# ---------------------------------------------------------------------------


def migration_dialect() -> MigrationDialect:
    """Where the backend in use differs (`Dialect.migrations`)"""
    return dialect().migrations


def ident(name: str) -> str:
    """A label, edge type or property name, as it can be put into a query (they cannot be
    parameters). Only identifiers: the names come from class and field names."""
    if not IDENTIFIER.match(name):
        raise PanglossMigrationError(f"'{name}' cannot be used as a name in a query")
    return f"`{name}`"


# --- the offsets beside aware datetimes ---------------------------------------------------------------------------
#
# An aware datetime is stored in UTC, and the offset it was written at in a property beside it (`born#offset`, a key
# `value#offset` in a map, a list beside a list: `pangloss_models.literals.offset_name`). A change that moves, renames
# or takes away a field's values does the same to that property; one that gives values (a default) gives it too; one
# that makes a datetime text makes the text it was written as, and takes it away.


def beside(name: str) -> str:
    """The property beside the field `name` that holds its offsets, as it can be put into a query"""
    ident(name)
    return f"`{literals.offset_name(name)}`"


# (an offset is taken away by `REMOVE` and given only where there is one, `offsets_copied`: Memgraph counts a `SET` of
# null in a dry run even where there was nothing, and the counts of a dry run are of what a change does to the values)


def taken_off(ref: str, names: list[str]) -> str:
    """A `SET` clause and a `REMOVE` clause that take the values `names` off the node or edge `ref`, and their
    offsets"""
    if not names:
        return ""
    values = ", ".join(f"{ref}.{ident(name)} = null" for name in names)
    return f"SET {values}{offsets_off(ref, names)}"


def offsets_off(ref: str, names: list[str]) -> str:
    """A `REMOVE` clause (with a space before it) that takes the offsets beside `names` off `ref`"""
    if not names:
        return ""
    return " REMOVE " + ", ".join(f"{ref}.{beside(name)}" for name in names)


def offsets_copied(source: str, target: str) -> str:
    """A clause (with a space before it) that gives `target` (`n.`b#offset``) the offsets at `source`, where there are
    any"""
    return (
        f" FOREACH (pg_o IN CASE WHEN {source} IS NULL THEN [] ELSE [{source}] END "
        f"| SET {target} = pg_o)"
    )


def offsets_given(target: str, offsets: str) -> str:
    """An assignment (after others in a `SET`, with a comma before it) that gives `target` the offsets of a value given
    (`offset_expression`); nothing when it has none"""
    return "" if offsets == "null" else f", {target} = {offsets}"


def map_key(name: str) -> str:
    """A key of a map, as it can be put into a query: a field's name, or the offsets beside one"""
    if literals.is_offset_name(name):
        return beside(name[: -len(literals.OFFSET_SUFFIX)])
    return ident(name)


def default_offsets(value: Any, descriptor: dict) -> Any:
    """The offsets of a value a migration gives (`literal_expression`: text in a migration file is parsed) that is an
    aware datetime not in UTC, or a list with one; else None"""
    stored = literals.storage_descriptor(descriptor)
    item = stored.get("item", {}) if stored["type"] == "list" else stored
    if item.get("type") != "datetime" or value is None:
        return None
    adapter = TypeAdapter(datetime.datetime)

    def parsed(one: Any) -> Any:
        return adapter.validate_python(one) if isinstance(one, str) else one

    if stored["type"] == "list":
        return literals.offsets_beside([parsed(one) for one in value])
    return literals.offsets_beside(parsed(value))


def offset_expression(
    value: Any, descriptor: dict, params: dict[str, Any], name: str
) -> str:
    """The expression of the offsets of a value a migration gives (`default_offsets`), with what it needs in
    `params`: `null` when it has none"""
    offsets = default_offsets(value, descriptor)
    if offsets is None:
        return "null"
    params[f"{name}_offset"] = offsets
    return f"${name}_offset"


def offsets_written(
    items: list[dict[str, Any]] | dict[str, Any],
) -> Any:
    """Maps (an annotated value, or a list of them) as a rewrite of them made them, without the offsets that are null
    (a map of Memgraph's keeps a key whose value is null)"""
    if isinstance(items, list):
        return [offsets_written(item) for item in items]
    if not isinstance(items, dict):
        return items
    return {
        key: value
        for key, value in items.items()
        if not (literals.is_offset_name(key) and value is None)
    }


def model_of(state: dict, name: str) -> dict:
    try:
        return state["models"][name]
    except KeyError:
        raise PanglossMigrationError(
            f"There is no model {name} at this point"
        ) from None


def field_of(state: dict, model: str, name: str) -> dict:
    for entry in model_of(state, model)["fields"]:
        if entry["name"] == name:
            return entry
    raise PanglossMigrationError(f"There is no field {model}.{name} at this point")


def kept_below(state: dict, model: str, name: str) -> list[str]:
    """The models below `model` (with its label: subclasses, and models with it as a trait) that still have a field
    `name` at this point: a subclass that declares the field itself, or one whose own removal of it is still to come.
    Removing the field from `model` leaves their nodes alone (each subclass that loses it has a `RemoveField` of its
    own), so that a field moved from a base class down to a subclass keeps its data."""
    return sorted(
        other
        for other, entry in state["models"].items()
        if other != model
        and model in entry.get("labels", [])
        and any(f["name"] == name for f in entry.get("fields", []))
    )


def not_of(models: list[str], node: str = "n") -> str:
    """A condition that the node is of none of `models` ("" for none)"""
    if not models:
        return ""
    return " AND NOT (" + " OR ".join(f"{node}:{ident(m)}" for m in models) + ")"


def edge_pairs(field: dict) -> list[tuple[str, str]]:
    """The edge pairs written for a field: its own, then one for each parent field it narrows"""
    pairs = field.get("storage", {}).get("edges", [])
    return [(forward, reverse or f"{forward}_reverse") for forward, reverse in pairs]


def owns_nodes(field: dict) -> bool:
    """Whether a relation is to nodes that belong to the node it is on (anything but an entity)"""
    if field["kind"] == "embedded":
        return True
    return any(option["kind"] != "entity" for option in field.get("options", []))


# When a dry run is counting, what each statement did is added here
COUNTERS: ContextVar[dict[str, int] | None] = ContextVar(
    "migration_counters", default=None
)
COUNTED = [
    "nodes_created",
    "nodes_deleted",
    "relationships_created",
    "relationships_deleted",
    "properties_set",
    "labels_added",
    "labels_removed",
]


async def run(tx: Transaction, query: str, /, **params: Any) -> list[dict[str, Any]]:
    return await run_with(tx, query, params)


async def run_with(
    tx: Transaction, query: str, params: dict[str, Any]
) -> list[dict[str, Any]]:
    """`run`, with the parameters as a dict (a name may be `query`, which the driver's `run` takes)"""
    try:
        result = await tx.run(query, params)  # ty: ignore[invalid-argument-type]
        rows = await result.data()
        counters = COUNTERS.get()
        if counters is not None:
            summary = await result.consume()
            for name in COUNTED:
                counters[name] = counters.get(name, 0) + getattr(
                    summary.counters, name, 0
                )
        return rows
    except neo4j.exceptions.Neo4jError as error:
        raise PanglossMigrationError(
            f"{error.message}\nin: {' '.join(query.split())}"
        ) from error


@dataclasses.dataclass(frozen=True)
class Window:
    """A batch of the nodes an operation is for: those with an id after `after`, in the order of
    their ids, `size` of them. (`first` is true for the first batch: what is checked once is checked
    then.)"""

    after: str
    size: int

    @property
    def first(self) -> bool:
        return self.after == ""

    @property
    def params(self) -> dict[str, Any]:
        return {"_after": self.after, "_size": self.size}


def select_nodes(label: str, where: str, window: Window | None) -> str:
    """The start of a statement for the nodes of a model that match: all of them, or a window"""
    condition = f"({where})" if where else "true"
    if window is None:
        return f"MATCH (n:{label}) WHERE {condition}"
    return (
        f"MATCH (n:{label}) WHERE n.id > $_after AND {condition} "
        f"WITH n ORDER BY n.id LIMIT $_size"
    )


async def run_on_nodes(
    tx: Transaction, window: Window | None, statement: str, **params: Any
) -> list[str] | None:
    """Run a statement that starts with `select_nodes`: with a window, the ids of the nodes it was
    for are returned (the last is where the next batch begins)"""
    if window is None:
        await run(tx, statement, **params)
        return None
    rows = await run(
        tx, f"{statement} RETURN n.id AS id", **{**params, **window.params}
    )
    return [row["id"] for row in rows]


async def any_nodes(tx: Transaction, model: str) -> bool:
    """Whether a model has nodes: what is asked for the nodes that exist is not needed if none do"""
    rows = await run(tx, f"MATCH (n:{ident(model)}) RETURN n.id AS id LIMIT 1")
    return bool(rows)


def is_edge_model(state: dict, model: str) -> bool:
    """Whether a model is an edge model: it has no nodes, its fields are properties of the edges whose values are of
    it, which say so (`pg_edge_model`), both edges of each pair, forward and reverse"""
    return state["models"].get(model, {}).get("kind") == "EdgeModel"


def select_edges(where: str, limit: int | None) -> str:
    """The start of a statement for the edges of an edge model (`$_edge_model`) that match, each named `e`: all of
    them, or `limit` of them (those done no longer match, so a next call finds the next)"""
    window = f"WITH e LIMIT {int(limit)} " if limit else ""
    return (
        f"MATCH ()-[e]->() WHERE e.{EDGE_MODEL} = $_edge_model AND ({where}) {window}"
    )


async def run_on_edges(
    tx: Transaction, model: str, statement: str, **params: Any
) -> int:
    """Run a statement that starts with `select_edges` and sets something on `e`: how many edges it was for"""
    rows = await run(
        tx, f"{statement} RETURN count(e) AS done", _edge_model=model, **params
    )
    return rows[0]["done"] if rows else 0


async def any_edges(tx: Transaction, model: str) -> bool:
    """Whether an edge model has edges whose values are of it"""
    rows = await run(
        tx,
        f"MATCH ()-[e]->() WHERE e.{EDGE_MODEL} = $model RETURN 1 AS found LIMIT 1",
        model=model,
    )
    return bool(rows)


def needs(change: c.Change, value: Any, what: str) -> None:
    if value is None:
        raise PanglossMigrationAnswerNeeded(f"{change.describe()}: {what}")


def literal_expression(
    value: Any,
    descriptor: dict,
    params: dict[str, Any],
    name: str,
    enums: dict[str, dict],
) -> str:
    """The expression for a value of a type, with what it needs in `params`"""
    kind = descriptor["type"]
    if kind == "enum":
        # (an enum is stored as the value of its member)
        members = enums.get(descriptor["enum"], {}).get("members", [])
        member = next(
            (m for m in members if m["name"] == value or m["value"] == value), None
        )
        if member is None:
            raise PanglossMigrationError(
                f"{value!r} is not a member of the enum {descriptor['enum']}"
            )
        params[name] = member["value"]
        return f"${name}"
    if kind == "list":
        items = [
            literal_expression(item, descriptor["item"], params, f"{name}_{i}", enums)
            for i, item in enumerate(value)
        ]
        return "[" + ", ".join(items) + "]"
    if kind == "decimal":
        params[name] = str(value)
    elif isinstance(value, str) and (
        python_type := literals.python_type_of_storage(descriptor)
    ) not in (None, str):
        # (a value written in a migration file is text: a date, a time or a duration is given to the driver as
        # the Python value, which it stores as the database's own type)
        params[name] = TypeAdapter(python_type).validate_python(value)
    else:
        params[name] = value
    # (as it is stored: an aware datetime in UTC, its offset beside it, `offset_expression`)
    params[name] = literals.to_storage(params[name])
    return f"${name}"


def field_descriptor(field: dict) -> dict:
    """The type of a literal or list field, as a descriptor"""
    if field["kind"] == "list":
        return {"type": "list", "item": field["item"]}
    if field["kind"] == "literal":
        return field["type"]
    raise PanglossMigrationNotSupported(f"A {field['kind']} field has no simple type")


# (a property as a backend stores a value: Neo4j keeps a map flat, `name.value`, and a list of maps as `name#json`)
# (and the offset beside a datetime in it, `name.value#offset`: `literals.offset_name`)
STORED_NAME = re.compile(
    r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)*(#offset)?(#json)?$"
)


def where_none_set(
    field: dict, default: Any, enums: dict[str, dict]
) -> tuple[str, str, dict[str, Any]]:
    """The value a change gives the nodes of a field that have none (`default`), as a condition that a node has none,
    the clause that sets it, and its parameters. A literal or a list of them is one property; anything else (an
    annotated value, `{value, certainty}`, a list of them) is stored as the backend stores it when the models write
    it (`Dialect.encode_properties`): on Memgraph a map, on Neo4j flat properties or JSON text, which a map given as a
    property is not (Neo4j refuses it). A node has none when it has none of the properties it would be given"""
    name = field["name"]
    params: dict[str, Any] = {}
    if field["kind"] in ("literal", "list"):
        expression = literal_expression(
            default, field_descriptor(field), params, "default", enums
        )
        offsets = offset_expression(default, field_descriptor(field), params, "default")
        prop = f"n.{ident(name)}"
        return (
            f"{prop} IS NULL",
            f"SET {prop} = {expression}{offsets_given(f'n.{beside(name)}', offsets)}",
            params,
        )
    ident(name)
    stored = convert_type_for_writing(
        dialect().encode_properties({name: default}, node=False)
    )
    for key in stored:
        if not STORED_NAME.match(key):
            raise PanglossMigrationError(f"'{key}' cannot be used as a name in a query")
    condition = " AND ".join(f"n.`{key}` IS NULL" for key in stored) or "false"
    return condition, "SET n += $default", {"default": stored}


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------


async def rename_model(
    tx: Transaction, change: c.RenameModel, state: dict, limit: int | None = None
) -> int:
    """Relabel the nodes, change the `type` they and what they hold have, and work out again the
    context of the documents whose nodes have the name in it (the semantic spaces they are in, and
    the documents that are a part of their context). With a `limit` this is done `limit` at a time:
    a call does the first of these steps that has anything left to do, and says that there may be
    more (it returns `limit`) until all of it is done."""
    if state["models"].get(change.old, {}).get("kind") == "EdgeModel":
        # (an edge model is no node: its name is on the edges whose values are of it)
        window = f"WITH e LIMIT {int(limit)} " if limit else ""
        rows = await run(
            tx,
            f"MATCH ()-[e]->() WHERE e.{EDGE_MODEL} = $old {window}"
            f"SET e.{EDGE_MODEL} = $new RETURN count(e) AS done",
            old=change.old,
            new=change.new,
        )
        return rows[0]["done"] if rows else 0
    old, new = ident(change.old), ident(change.new)
    window = f"WITH n LIMIT {int(limit)} " if limit else ""
    steps = [
        f"MATCH (n:{old}) {window}REMOVE n:{old} SET n:{new} RETURN count(n) AS done",
        f"MATCH (n:{new}) WHERE n.type = $old {window}SET n.type = $new RETURN count(n) AS done",
        f"MATCH (n) WHERE n.head_node_type = $old {window}SET n.head_node_type = $new RETURN count(n) AS done",
    ]
    for step in steps:
        rows = await run(tx, step, old=change.old, new=change.new)
        done = rows[0]["done"] if rows else 0
        if limit and done:
            return limit  # (there may be more of this, or the steps after it)
    # the context of what a renamed document holds has its name in it: the documents with a node
    # that has it are worked out again, and then none has it (so a next call finds the next)
    head_window = (
        f"WITH DISTINCT coalesce(n.head_node_id, n.id) AS head LIMIT {int(limit)} "
        if limit
        else "WITH DISTINCT coalesce(n.head_node_id, n.id) AS head "
    )
    mentions = f"""
        MATCH (n) WHERE {migration_dialect().meta_mentions("n", "$old")}
    """
    heads = await run(tx, f"{mentions}{head_window}RETURN head", old=change.old)
    if heads:
        await recompute_contexts(
            tx,
            [row["head"] for row in heads],
            state_after_rename(state, change.old, change.new),
        )
        again = await run(
            tx,
            f"{mentions} WITH DISTINCT coalesce(n.head_node_id, n.id) AS head "
            "WHERE head IN $heads RETURN count(head) AS left",
            old=change.old,
            heads=[row["head"] for row in heads],
        )
        if again and again[0]["left"]:
            # (what is done is meant to be gone: if it is not, going on would never end)
            raise PanglossMigrationError(
                f"The context of {again[0]['left']} documents still has {change.old} in it after it was "
                "worked out again"
            )
        return limit or 0
    return 0


async def delete_model(
    tx: Transaction, change: c.DeleteModel, state: dict, limit: int | None = None
) -> int:
    """Delete the nodes of a model, with their records and what they hold. With a `limit`, `limit`
    head nodes at a time and then the rest of its nodes (a nested document) `limit` at a time; a
    call returns `limit` while there may be more."""
    model = ident(change.model)
    if limit is None:
        # what records it: creation, updates, deletions; the URLs of an entity
        await run(
            tx,
            f"""
            MATCH (h:{model})<-[e]-(record)
            WHERE type(e) IN ['is_creation_of', 'is_update_of', 'is_deletion_of', 'is_undeletion_of']
            DETACH DELETE record
            """,
        )
        await run(tx, f"MATCH (h:{model})-[:has_url]->(u:PGUrl) DETACH DELETE u")
        # what it owns (the nodes of its document), then it
        await run(
            tx,
            f"MATCH (h:{model}:HeadNode) MATCH (x) WHERE x.head_node_id = h.id DETACH DELETE x",
        )
        await run(tx, f"MATCH (n:{model}) DETACH DELETE n")
        return 0
    rows = await run(
        tx,
        f"MATCH (h:{model}:HeadNode) WITH h LIMIT {int(limit)} RETURN collect(h.id) AS ids",
    )
    ids = rows[0]["ids"] if rows else []
    if ids:
        await run(
            tx,
            f"""
            MATCH (h:{model})<-[e]-(record)
            WHERE h.id IN $ids AND type(e) IN ['is_creation_of', 'is_update_of', 'is_deletion_of', 'is_undeletion_of']
            DETACH DELETE record
            """,
            ids=ids,
        )
        await run(
            tx,
            f"MATCH (h:{model})-[:has_url]->(u:PGUrl) WHERE h.id IN $ids DETACH DELETE u",
            ids=ids,
        )
        await run(tx, "MATCH (x) WHERE x.head_node_id IN $ids DETACH DELETE x", ids=ids)
        await run(tx, f"MATCH (n:{model}) WHERE n.id IN $ids DETACH DELETE n", ids=ids)
        return limit  # (more heads, or the nodes that are not heads, may be left)
    rows = await run(
        tx,
        f"MATCH (n:{model}) WITH n LIMIT {int(limit)} DETACH DELETE n RETURN count(n) AS done",
    )
    return rows[0]["done"] if rows else 0


async def alter_model_labels(
    tx: Transaction,
    change: c.AlterModelLabels,
    state: dict,
    window: Window | None = None,
) -> list[str] | None:
    model = ident(change.model)
    changes = ""
    if change.added:
        changes += " SET n" + "".join(":" + ident(label) for label in change.added)
    if change.removed:
        changes += " REMOVE n" + "".join(":" + ident(label) for label in change.removed)
    return await run_on_nodes(tx, window, select_nodes(model, "", window) + changes)


# ---------------------------------------------------------------------------
# Literal fields
# ---------------------------------------------------------------------------


async def add_field(
    tx: Transaction, change: c.AddField, state: dict, window: Window | None = None
) -> list[str] | None:
    field = change.definition
    if change.from_narrowing:
        return None  # (written already, by the field that narrowed it)
    if field["kind"] == "embedded":
        await add_embedded(tx, change, state)
        return None if window is None else []
    if field["kind"] not in SCALAR_PROPERTY_KINDS or not change.needs_value:
        return (
            None if window is None else []
        )  # (an absent property is none; a relation is empty)
    if is_annotated_class(state, change.model):
        return await annotated_class_change(tx, change, state, window)
    if (field["kind"] == "list" or field.get("many")) and change.default is None:
        change = dataclasses.replace(
            change, default=[]
        )  # (a list that is needed starts empty)
    if is_edge_model(state, change.model):
        await add_edge_field(tx, change, state)
        return None if window is None else []
    if change.default is None and not await any_nodes(tx, change.model):
        return None if window is None else []  # (there are none to give a value to)
    needs(change, change.default, "a value for the nodes that exist (`default`)")
    condition, assignment, params = where_none_set(
        field, change.default, state["enums"]
    )
    return await run_on_nodes(
        tx,
        window,
        select_nodes(ident(change.model), condition, window) + f" {assignment}",
        **params,
    )


async def add_edge_field(
    tx: Transaction, change: c.AddField, state: dict, limit: int | None = None
) -> int:
    """A field of an edge model, new and needing a value (`add_field`): `default` on the edges of the edge model that
    have none, both of each pair; with a `limit`, that many at most. Returns how many were given it"""
    field = change.definition
    if field["kind"] not in SCALAR_PROPERTY_KINDS or not change.needs_value:
        return 0
    if (field["kind"] == "list" or field.get("many")) and change.default is None:
        change = dataclasses.replace(change, default=[])
    if change.default is None and not await any_edges(tx, change.model):
        return 0  # (there are none to give a value to)
    needs(change, change.default, "a value for the edges that exist (`default`)")
    params: dict[str, Any] = {}
    offsets = "null"
    if field["kind"] in ("literal", "list"):
        expression = literal_expression(
            change.default, field_descriptor(field), params, "default", state["enums"]
        )
        offsets = offset_expression(
            change.default, field_descriptor(field), params, "default"
        )
    else:
        params["default"] = change.default
        expression = "$default"
    prop = f"e.{ident(field['name'])}"
    return await run_on_edges(
        tx,
        change.model,
        select_edges(f"{prop} IS NULL", limit)
        + f"SET {prop} = {expression}"
        + offsets_given(f"e.{beside(field['name'])}", offsets),
        **params,
    )


async def remove_edge_field(
    tx: Transaction, change: c.RemoveField, state: dict, limit: int | None = None
) -> int:
    """A field of an edge model, removed: taken off its edges, both of each pair (an edge of an edge model below it
    names that one, `pg_edge_model`, and so keeps it); with a `limit`, that many at most"""
    prop = f"e.{ident(change.name)}"
    # (not REMOVE: Memgraph does not count that in a dry run)
    return await run_on_edges(
        tx,
        change.model,
        select_edges(f"{prop} IS NOT NULL", limit) + taken_off("e", [change.name]),
    )


async def rename_edge_field(
    tx: Transaction, change: c.RenameField, state: dict, limit: int | None = None
) -> int:
    """A field of an edge model, renamed: the property moved on its edges, both of each pair; with a `limit`, that
    many at most"""
    old, new = f"e.{ident(change.old)}", f"e.{ident(change.new)}"
    old_offsets, new_offsets = f"e.{beside(change.old)}", f"e.{beside(change.new)}"
    return await run_on_edges(
        tx,
        change.model,
        select_edges(f"{old} IS NOT NULL", limit)
        + f"SET {new} = {old}{offsets_copied(old_offsets, new_offsets)} "
        f"REMOVE {old}, {old_offsets}",
    )


async def add_embedded(
    tx: Transaction, change: c.AddField, state: dict, limit: int | None = None
) -> int:
    """A field that is an embedded object, new: each node that exists is given one, with the values
    that were answered (`default`: a value for each field the embedded object requires). Done as
    for literals that become an embedded object, with no literals to move."""
    if not await any_nodes(tx, change.model):
        return 0  # (there are none to give one to: nothing to choose or answer)
    field = change.definition
    types = field.get("types") or ([field["model"]] if field.get("model") else [])
    if len(types) != 1:
        raise PanglossMigrationNotSupported(
            f"{change.describe()}: it can be any of {', '.join(types) or 'several'}, and which one the "
            "nodes that exist are given is not known: write it by hand"
        )
    synthetic = c.LiteralsToEmbedded(
        model=change.model,
        name=change.name,
        embedded_model=field["model"],
        fields=[],
        definition=field,
        defaults=change.default if isinstance(change.default, dict) else None,
        embedded_type=types[0],
    )
    return await literals_to_embedded(tx, synthetic, state, limit)


async def delete_relation(
    tx: Transaction,
    model: str,
    field: dict,
    only_pairs: list[tuple[str, str]] | None = None,
    keep: list[str] | None = None,
) -> None:
    """Delete the edges of a relation (and what the node owns through it), but not on nodes of the models `keep`"""
    pairs = only_pairs if only_pairs is not None else edge_pairs(field)
    forward = [f for f, _ in pairs]
    reverse = [r for _, r in pairs]
    label = ident(model)
    skip = not_of(keep or [])
    if owns_nodes(field) and only_pairs is None:
        # the nodes below, without entering entities (which belong to no document)
        await run(
            tx,
            f"""
            MATCH (n:{label})-[e]->(t)
            WHERE type(e) IN $forward AND NOT t:Entity AND NOT coalesce(e.reverse, false){skip}
            OPTIONAL MATCH (t){migration_dialect().owned("owned")}(d)
            WITH collect(DISTINCT t) + collect(DISTINCT d) AS owned
            UNWIND [x IN owned WHERE x IS NOT NULL] AS o
            DETACH DELETE o
            """,
            forward=forward,
        )
    await run(
        tx,
        f"MATCH (n:{label})-[e]->() WHERE type(e) IN $forward AND NOT coalesce(e.reverse, false){skip} DELETE e",
        forward=forward,
    )
    await run(
        tx,
        f"MATCH ()-[e]->(n:{label}) WHERE type(e) IN $reverse AND coalesce(e.reverse, false){skip} DELETE e",
        reverse=reverse,
    )


async def delete_relation_batch(
    tx: Transaction, model: str, field: dict, limit: int, keep: list[str] | None = None
) -> int:
    """`delete_relation`, `limit` at a time: the nodes that `limit` of the relations own (with what
    they own), then `limit` of the forward edges, then `limit` of the reverse. What is done is no
    longer there for the next call to find. Returns the most that any of the three did."""
    pairs = edge_pairs(field)
    forward = [f for f, _ in pairs]
    reverse = [r for _, r in pairs]
    label = ident(model)
    skip = not_of(keep or [])
    done = 0
    if owns_nodes(field):
        rows = await run(
            tx,
            f"""
            MATCH (n:{label})-[e]->(t)
            WHERE type(e) IN $forward AND NOT t:Entity AND NOT coalesce(e.reverse, false){skip}
            WITH t LIMIT {int(limit)}
            OPTIONAL MATCH (t){migration_dialect().owned("owned")}(d)
            WITH collect(DISTINCT t) AS tops, collect(DISTINCT d) AS below
            WITH size(tops) AS handled, tops + [x IN below WHERE x IS NOT NULL] AS owned
            UNWIND owned AS o
            DETACH DELETE o
            RETURN max(handled) AS handled
            """,
            forward=forward,
        )
        done = max(done, rows[0]["handled"] or 0 if rows else 0)
        if done >= limit:
            return done  # (more may be owned: the edges are for a later call)
    rows = await run(
        tx,
        f"MATCH (n:{label})-[e]->() WHERE type(e) IN $forward AND NOT coalesce(e.reverse, false){skip} "
        f"WITH e LIMIT {int(limit)} DELETE e RETURN count(e) AS n",
        forward=forward,
    )
    done = max(done, rows[0]["n"] if rows else 0)
    rows = await run(
        tx,
        f"MATCH ()-[e]->(n:{label}) WHERE type(e) IN $reverse AND coalesce(e.reverse, false){skip} "
        f"WITH e LIMIT {int(limit)} DELETE e RETURN count(e) AS n",
        reverse=reverse,
    )
    return max(done, rows[0]["n"] if rows else 0)


async def apply_edges(
    tx: Transaction, change: c.Change, state: dict, limit: int
) -> int:
    """One batch of a change made `limit` at a time (`batch_kind` calls them `"edges"`): how many it
    did, which is `limit` if there may be more. What is done is no longer there to do, so a call
    again finds the next."""
    match change:
        case c.RenameField() if is_edge_model(state, change.model):
            return await rename_edge_field(tx, change, state, limit)
        case c.AddField() if is_edge_model(state, change.model):
            return await add_edge_field(tx, change, state, limit)
        case c.RemoveField() if is_edge_model(state, change.model):
            return await remove_edge_field(tx, change, state, limit)
        case c.AlterNullability() if is_edge_model(state, change.model):
            return await alter_edge_nullability(tx, change, state, limit)
        case c.RenameField():
            return await rename_relation_edges(tx, change, state, limit)
        case c.AddField():
            return await add_embedded(tx, change, state, limit)
        case c.RemoveField():
            return await delete_relation_batch(
                tx,
                change.model,
                field_of(state, change.model, change.name),
                limit,
                keep=kept_below(state, change.model, change.name),
            )
        case c.AlterReverseName():
            return await alter_reverse_name(tx, change, state, limit)
        case c.UnwrapRelation():
            return await unwrap_relation(tx, change, state, limit)
        case c.WrapRelation():
            return await wrap_relation(tx, change, state, limit)
        case c.ChangeWrapper():
            return await change_wrapper(tx, change, state, limit)
        case c.LiteralsToEmbedded():
            return await literals_to_embedded(tx, change, state, limit)
        case c.EmbeddedToLiterals():
            return await embedded_to_literals(tx, change, state, limit)
        case c.RenameModel():
            return await rename_model(tx, change, state, limit)
        case c.DeleteModel():
            return await delete_model(tx, change, state, limit)
        case c.AlterEnumMemberValue():
            return await alter_enum_member_value(tx, change, state, limit)
        case c.RemoveEnumMember():
            return await remove_enum_member(tx, change, state, limit)
        case c.RecomputeFulfils():
            return await recompute_fulfils(tx, change, state, limit)
        case c.AlterCardinality():
            return await alter_cardinality(tx, change, state, limit)
        case c.AlterRelationTarget():
            return await alter_relation_target(tx, change, state, limit)
        case c.AlterEmbedded():
            return await alter_embedded(tx, change, state, limit)
        case c.AlterParentFields():
            return await alter_parent_fields(tx, change, state, limit)
        case c.AlterEdgeModel():
            return await alter_edge_model(tx, change, state, limit)
        case c.RecordEdgeModels():
            return await record_all_edge_models(tx, change, state, limit)
    raise PanglossMigrationError(f"{type(change).__name__} cannot be made in batches")


async def remove_field(
    tx: Transaction, change: c.RemoveField, state: dict, window: Window | None = None
) -> list[str] | None:
    if change.absorbed:
        return None  # (its edges are written by the field that narrows it now)
    field = field_of(state, change.model, change.name)
    if is_annotated_class(state, change.model):
        return await annotated_class_change(tx, change, state, window)
    if is_edge_model(state, change.model):
        await remove_edge_field(tx, change, state)
        return None if window is None else []
    # (the nodes of a subclass that still has the field keep it: see `kept_below`)
    keep = kept_below(state, change.model, change.name)
    if field["kind"] in SCALAR_PROPERTY_KINDS:
        prop = f"n.{ident(change.name)}"
        return await run_on_nodes(
            tx,
            window,
            select_nodes(
                ident(change.model), f"{prop} IS NOT NULL{not_of(keep)}", window
            )
            # (not REMOVE: Memgraph does not count that in a dry run)
            + " "
            + taken_off("n", [change.name]),
        )
    await delete_relation(tx, change.model, field, keep=keep)
    return None


async def rename_edge_type(
    tx: Transaction,
    model: str,
    old: str,
    new: str,
    reverse: bool,
    limit: int | None = None,
    heads: list[str] | None = None,
) -> int:
    """Edge types are replaced, not changed: a new edge with the properties of the old. With a
    `limit`, that many at most (those done no longer have the old type, so a next call finds the
    next). Returns how many were renamed. `heads` is given the heads of the documents in which a renamed
    forward edge holds a nested node (the name of the field is in the path of what it holds)."""
    label = ident(model)
    if not reverse:
        pattern = f"(a:{label})-[e:{ident(old)}]->(b)"
        guard = "WHERE NOT coalesce(e.reverse, false)"
    else:
        pattern = f"(a)-[e:{ident(old)}]->(b:{label})"
        guard = "WHERE coalesce(e.reverse, false)"
    window = f"WITH a, e, b LIMIT {int(limit)} " if limit else ""
    rows = await run(
        tx,
        f"MATCH {pattern} {guard} {window}"
        f"CREATE (a)-[n:{ident(new)}]->(b) SET n = properties(e) DELETE e "
        "RETURN count(n) AS renamed, "
        "collect(DISTINCT CASE WHEN b.head_node_id IS NOT NULL THEN coalesce(a.head_node_id, a.id) END) AS heads",
    )
    if heads is not None and rows:
        heads.extend(head for head in rows[0]["heads"] if head)
    return rows[0]["renamed"] if rows else 0


async def rename_relation_edges(
    tx: Transaction, change: c.RenameField, state: dict, limit: int | None = None
) -> int:
    """The edges of a renamed relation (forward and reverse); with a `limit`, that many of each at
    most. Returns the most of either that were renamed (the same as `limit` if there may be more)."""
    field = field_of(state, change.model, change.old)
    renamed = field_of(
        rename_field(state, change.model, change.old, change.new),
        change.model,
        change.new,
    )
    (old_forward, old_reverse), (new_forward, new_reverse) = (
        edge_pairs(field)[0],
        edge_pairs(renamed)[0],
    )
    done = 0
    if old_forward != new_forward:
        heads: list[str] = []
        done = max(
            done,
            await rename_edge_type(
                tx, change.model, old_forward, new_forward, False, limit, heads
            ),
        )
        if heads:
            await recompute_contexts(
                tx, heads, rename_field(state, change.model, change.old, change.new)
            )
    if old_reverse != new_reverse:
        done = max(
            done,
            await rename_edge_type(
                tx, change.model, old_reverse, new_reverse, True, limit
            ),
        )
    return done


async def rename_field_data(
    tx: Transaction, change: c.RenameField, state: dict, window: Window | None = None
) -> list[str] | None:
    field = field_of(state, change.model, change.old)
    if is_annotated_class(state, change.model):
        return await annotated_class_change(tx, change, state, window)
    if is_edge_model(state, change.model):
        await rename_edge_field(tx, change, state)
        return None if window is None else []
    if field["kind"] in SCALAR_PROPERTY_KINDS:
        old, new = f"n.{ident(change.old)}", f"n.{ident(change.new)}"
        old_offsets, new_offsets = f"n.{beside(change.old)}", f"n.{beside(change.new)}"
        return await run_on_nodes(
            tx,
            window,
            select_nodes(ident(change.model), f"{old} IS NOT NULL", window)
            + f" SET {new} = {old}{offsets_copied(old_offsets, new_offsets)} "
            f"REMOVE {old}, {old_offsets}",
        )
    await rename_relation_edges(tx, change, state)
    return None


async def alter_nullability(
    tx: Transaction,
    change: c.AlterNullability,
    state: dict,
    window: Window | None = None,
) -> list[str] | None:
    if change.nullable:
        return None if window is None else []
    if is_annotated_class(state, change.model):
        return await annotated_class_change(tx, change, state, window)
    if is_edge_model(state, change.model):
        await alter_edge_nullability(tx, change, state)
        return None if window is None else []
    field = field_of(state, change.model, change.name)
    if field["kind"] in ("relation", "embedded"):
        # (`Person | None` -> `list[Person]` is no longer null, but a list may be empty)
        if not field.get("many"):
            await check_each_has(tx, change, field)
        return None if window is None else []
    needs(change, change.default, "a value where there is none (`default`)")
    condition, assignment, params = where_none_set(
        field, change.default, state["enums"]
    )
    return await run_on_nodes(
        tx,
        window,
        select_nodes(ident(change.model), condition, window) + f" {assignment}",
        **params,
    )


async def check_each_has(
    tx: Transaction, change: c.AlterNullability | c.AlterCardinality, field: dict
) -> None:
    """A relation or an embedded object that may no longer be absent (`Person | None` -> `Person`, or
    `list[Person]` -> `Person`): every node of the model must have one already (there is no default to give one),
    else the migration fails saying how many have not"""
    forward, _ = edge_pairs(field)[0]
    label = ident(change.model)
    without = (
        await run(
            tx,
            f"""
            MATCH (n:{label}) WHERE NOT EXISTS {{ MATCH (n)-[e]->() WHERE type(e) = $forward AND NOT coalesce(e.reverse, false) }}
            RETURN count(n) AS without
            """,
            forward=forward,
        )
    )[0]["without"]
    if without:
        raise PanglossMigrationNotSupported(
            f"{change.model}.{change.name} may no longer be absent, but {without} nodes have none: give each one "
            "first (or keep the field optional)"
        )


async def alter_literal_type(
    tx: Transaction,
    change: c.AlterLiteralType,
    state: dict,
    window: Window | None = None,
) -> list[str] | None:
    return await convert_property(
        tx, change, state, change.old, change.new, False, window
    )


async def alter_list_item_type(
    tx: Transaction,
    change: c.AlterListItemType,
    state: dict,
    window: Window | None = None,
) -> list[str] | None:
    return await convert_property(
        tx, change, state, change.old, change.new, True, window
    )


def converted_items(
    prop: str, offsets: str, old: dict, is_list: bool
) -> tuple[str, str, str | None]:
    """How a conversion goes through a value of the type `old` (`prop`, with `offsets` beside it): what binds `x` to
    each item of a list (`x IN ...`), the expression of a value converted (`x`, or `prop` itself), and the expression of
    its offset, for a datetime (by its place, in a list of them: `x` is then the place)"""
    if literals.storage_descriptor(old)["type"] != "datetime":
        return f"x IN {prop}", "x" if is_list else prop, None
    if is_list:
        return f"x IN range(0, size({prop}) - 1)", f"{prop}[x]", f"{offsets}[x]"
    return f"x IN {prop}", prop, offsets


def offsets_converted(old: dict, new: dict) -> bool:
    """Whether a conversion from `old` to `new` uses up the offsets beside the values (a datetime made text)"""
    return (
        literals.storage_descriptor(old)["type"] == "datetime"
        and literals.storage_descriptor(new)["type"] != "datetime"
    )


async def convert_property(
    tx, change, state, old: dict, new: dict, is_list: bool, window: Window | None = None
) -> list[str] | None:
    """Convert the values of a field to another type. What does not convert is dealt with as
    `on_failure` says; by default that is to fail, and **before anything is changed** (a count of
    what would fail, once, before the first batch)."""
    if is_annotated_class(state, change.model):
        return await annotated_class_change(tx, change, state, window)
    if is_edge_model(state, change.model):
        return await convert_edge_property(tx, change, state, old, new, is_list, window)
    label, prop = ident(change.model), f"n.{ident(change.name)}"
    items, ref, offset = converted_items(prop, f"n.{beside(change.name)}", old, is_list)
    expression, params = convert_expression(
        old,
        new,
        ref,
        state["enums"],
        change.mapping,
        dialect=migration_dialect(),
        offset=offset,
    )
    if is_list:
        converted = f"[{items} | {expression}]"
        failing = f"any({items} WHERE {expression} IS NULL)"
    else:
        converted = expression
        failing = f"{expression} IS NULL"
    policy = change.on_failure or "fail"
    # (a datetime made text: its offset is in the text, and goes)
    offsets_gone = (
        offsets_off("n", [change.name]) if offsets_converted(old, new) else ""
    )

    if window is None or window.first:
        failures = (
            await run(
                tx,
                f"MATCH (n:{label}) WHERE {prop} IS NOT NULL AND {failing} RETURN count(n) AS failed",
                **params,
            )
        )[0]["failed"]
        if failures and policy == "fail":
            raise PanglossMigrationAnswerNeeded(
                f"{failures} values of {change.model}.{change.name} cannot be converted "
                f"({change.describe()}): say what to do with them (`on_failure`: 'null' or 'default')"
            )
        if failures and policy == "default":
            needs(
                change,
                change.default,
                "the value to give what does not convert (`default`)",
            )

    if policy == "default" and change.default is not None:
        default_params: dict[str, Any] = {}
        default = literal_expression(
            change.default,
            new if not is_list else {"type": "list", "item": new},
            default_params,
            "fallback",
            state["enums"],
        )
        params = {**params, **default_params}
        result = f"CASE WHEN {failing} THEN {default} ELSE {converted} END"
    elif policy == "null":
        if is_list:
            result = f"[y IN [{items} | {expression}] WHERE y IS NOT NULL]"
        else:
            result = f"CASE WHEN {failing} THEN null ELSE {converted} END"
    else:
        result = converted
    return await run_on_nodes(
        tx,
        window,
        select_nodes(label, f"{prop} IS NOT NULL", window)
        + f" SET {prop} = {result}{offsets_gone}",
        **params,
    )


async def literal_to_annotated(
    tx: Transaction,
    change: c.LiteralToAnnotatedValue,
    state: dict,
    window: Window | None = None,
) -> list[str] | None:
    if is_edge_model(state, change.model):
        no_annotated_value_on_edges(change)
    annotated = (
        model_of(state, change.annotated_model)
        if change.annotated_model in state["models"]
        else None
    )
    extras = {
        f["name"]: f
        for f in (annotated or {"fields": []})["fields"]
        if f["name"] != "value"
    }
    defaults = change.defaults or {}
    missing = [
        name
        for name, f in extras.items()
        if not f.get("nullable") and name not in defaults
    ]
    if missing:
        raise PanglossMigrationAnswerNeeded(
            f"{change.describe()}: values for the extra fields {', '.join(missing)} (`defaults`)"
        )
    prop = f"n.{ident(change.name)}"
    params: dict[str, Any] = {}
    # (the offset of an aware datetime goes into the map with it: `value#offset`)
    parts = {"value": prop, literals.offset_name("value"): f"n.{beside(change.name)}"}
    for name, value in defaults.items():
        ident(name)
        parts[name] = literal_expression(
            value,
            field_descriptor(extras[name]),
            params,
            "extra_" + name,
            state["enums"],
        )
    return await run_on_nodes(
        tx,
        window,
        select_nodes(ident(change.model), f"{prop} IS NOT NULL", window)
        + " "
        + migration_dialect().set_map("n", change.name, parts)
        + offsets_off("n", [change.name]),
        **params,
    )


async def annotated_to_literal(
    tx: Transaction,
    change: c.AnnotatedValueToLiteral,
    state: dict,
    window: Window | None = None,
) -> list[str] | None:
    if is_edge_model(state, change.model):
        no_annotated_value_on_edges(change)
    ident(change.name)
    field = field_of(state, change.model, change.name)
    annotated = state["models"].get(field.get("model"), {"fields": []})
    keys = ["value"] + [f["name"] for f in annotated["fields"] if f["name"] != "value"]
    # (and the offsets beside them, which a backend that keeps a map flat has as properties too)
    keys += [literals.offset_name(key) for key in keys]
    value = migration_dialect().map_value("n", change.name, "value")
    # (the offset of an aware datetime comes out of the map beside it, before the map is its value)
    offsets = migration_dialect().map_value(
        "n", change.name, literals.offset_name("value")
    )
    return await run_on_nodes(
        tx,
        window,
        select_nodes(ident(change.model), f"{value} IS NOT NULL", window)
        + offsets_copied(offsets, f"n.{beside(change.name)}")
        + " "
        + migration_dialect().unwrap_map("n", change.name, "value", keys),
    )


def no_annotated_value_on_edges(
    change: c.LiteralToAnnotatedValue | c.AnnotatedValueToLiteral,
) -> NoReturn:
    """(An edge model cannot have an annotated value: `initialise()` refuses one. A snapshot that says it has one was
    not made from models, and its edges are not changed by a guess)"""
    raise PanglossMigrationNotSupported(
        f"{change.describe()}: {change.model} is an edge model, which cannot have an annotated value "
        "(`initialise()` refuses one): write it by hand"
    )


# --- an annotated value's own class, and another class in a field: the stored maps ------------------------------------
#
# An annotated value is no node: it is a map on the node that holds it (on Neo4j flat properties, and a list of them
# JSON text), one in a field or a list of them. A change of its class (a field added, removed, renamed, of another
# type, made required) is found as a change of a field of the class (`AddField(model="WithCertainty")`), and another
# class or value in a field as `AlterAnnotatedValue`: both are made here on every value stored, by the places that hold
# them. The values are read as the backend gives them (maps nested again), what they become is worked out by the
# database with them as parameters (so that a conversion is the very Cypher of a field's, `convert_expression`), and
# they are written back as the backend stores what the models write (`Dialect.encode_properties`), what a value no
# longer has taken away.

# (how many nodes' values are read at once, when a change is not made in batches)
ANNOTATED_PAGE = 500


def is_annotated_class(state: dict, model: str) -> bool:
    return state["models"].get(model, {}).get("kind") == "AnnotatedValue"


@dataclasses.dataclass(frozen=True)
class Holder:
    """A place annotated values are stored: the field `name` of the nodes with the label `label` (but those of the
    models `skip`), one value or (`many`) a list of them"""

    label: str
    name: str
    many: bool
    skip: tuple[str, ...] = ()


def annotated_holders(state: dict, annotated: str) -> list[Holder]:
    """Every place the values of an annotated class are stored: each field of a model of nodes that holds it, but one a
    model has from a model above it (its nodes have that one's label, and are done there). A subclass of the annotated
    class is a class of its own, with changes of its own"""
    models = state["models"]

    def holding(entry: dict) -> list[tuple[str, bool]]:
        return [
            (f["name"], bool(f.get("many")))
            for f in entry.get("fields", [])
            if f["kind"] == "annotatedValue" and f.get("model") == annotated
        ]

    found = []
    for name, entry in models.items():
        if entry.get("kind") in ("EdgeModel", "AnnotatedValue"):
            continue
        parents = set(entry.get("labels", [])) - {name}
        for field, many in holding(entry):
            if any(
                p in models and (field, many) in holding(models[p]) for p in parents
            ):
                continue
            found.append(Holder(name, field, many))
    return sorted(found, key=lambda holder: (holder.label, holder.name))


@dataclasses.dataclass
class Rewrite:
    """What a change makes of each stored annotated value: `entries`, the keys it has after, each with the expression of
    its value from the value before (`x`, a map; a key not among them is taken away), with `params`; and `checks`,
    conditions on `x` that it cannot be made, each with what to raise for how many values meet it, counted over every
    value before anything is changed"""

    entries: dict[str, str]
    params: dict[str, Any] = dataclasses.field(default_factory=dict)
    checks: list[tuple[str, Callable[[int], Exception]]] = dataclasses.field(
        default_factory=list
    )


def annotated_entry(key: str) -> str:
    """The value of a key of the value before, in a `Rewrite`"""
    return f"x.{ident(key)}"


def annotated_offsets(key: str) -> str:
    """The offsets beside a key of the value before (`value#offset`), in a `Rewrite`"""
    return f"x.{beside(key)}"


def carried(keys: list[str], renamed: dict[str, str] | None = None) -> dict[str, str]:
    """The entries of a `Rewrite` that keep the values of `keys` (under a new name, as `renamed` says) and the offsets
    beside them"""
    renamed = renamed or {}
    entries: dict[str, str] = {}
    for key in keys:
        entries[renamed.get(key, key)] = annotated_entry(key)
        entries[literals.offset_name(renamed.get(key, key))] = annotated_offsets(key)
    return entries


def class_keys(state: dict, annotated: str) -> list[str]:
    return [f["name"] for f in model_of(state, annotated)["fields"]]


def stored_key(name: str, many: bool) -> str:
    """The property a node's annotated value (or list of them) is kept in, as the backend stores it: the one that is
    there if it has one (Memgraph: `name`; Neo4j: `name.value`, or `name#json` for a list)"""
    probe: dict[str, Any] = {"value": 0}
    stored = dialect().encode_properties({name: [probe] if many else probe}, node=False)
    key = next(iter(stored))
    if not STORED_NAME.match(key):
        raise PanglossMigrationError(f"'{key}' cannot be used as a name in a query")
    return key


async def read_decoded(
    tx: Transaction, query: str, **params: Any
) -> list[dict[str, Any]]:
    """The rows of a read, with what the backend keeps flat nested again (`Dialect.wrap_transaction`)"""
    try:
        result = await dialect().wrap_transaction(tx).run(query, params)
        return await result.data()
    except neo4j.exceptions.Neo4jError as error:
        raise PanglossMigrationError(
            f"{error.message}\nin: {' '.join(query.split())}"
        ) from error


async def annotated_page(
    tx: Transaction,
    holder: Holder,
    rewrite: Rewrite,
    after: str,
    size: int,
    write: bool = True,
) -> tuple[list[str], list[int]]:
    """The values of the nodes of a holder after `after` (`size` of them, in the order of their ids), rewritten (unless
    not `write`): the ids of those nodes, and how many values meet each of the rewrite's checks"""
    key = stored_key(holder.name, holder.many)
    tie = dialect().tie_break("n")
    rows = await read_decoded(
        tx,
        f"MATCH (n:{ident(holder.label)}) WHERE n.`{key}` IS NOT NULL AND n.id > $_after{not_of(list(holder.skip))} "
        f"WITH n ORDER BY n.id LIMIT $_size RETURN n.id AS id, {tie} AS key, properties(n) AS properties",
        _after=after,
        _size=size,
    )
    found = [
        (row, row["properties"].get(holder.name))
        for row in rows
        if row["properties"].get(holder.name) is not None
    ]
    if not found:
        return [row["id"] for row in rows], [0] * len(rewrite.checks)
    entries = ", ".join(
        f"{map_key(name)}: {expression}" for name, expression in rewrite.entries.items()
    )
    counted = "".join(
        f", size([x IN row.items WHERE {condition}]) AS failed_{index}"
        for index, (condition, _) in enumerate(rewrite.checks)
    )
    made = await run_with(
        tx,
        f"UNWIND $_rows AS row RETURN row.key AS key, [x IN row.items | {{{entries}}}] AS items{counted}",
        {
            **rewrite.params,
            "_rows": [
                {"key": row["key"], "items": value if holder.many else [value]}
                for row, value in found
            ],
        },
    )
    failed = [
        sum(row[f"failed_{index}"] for row in made)
        for index in range(len(rewrite.checks))
    ]
    if write:
        before = {row["key"]: value for row, value in found}
        written = []
        for row in made:
            # (a map of Memgraph's keeps a key whose value is null: an offset that is none is no key)
            value = offsets_written(row["items"] if holder.many else row["items"][0])
            old = dialect().encode_properties(
                {holder.name: before[row["key"]]}, node=False
            )
            new = dialect().encode_properties({holder.name: value}, node=False)
            # (what the value no longer has: Neo4j keeps each key of a map as a property of its own)
            props = {name: None for name in old if name not in new}
            written.append({"key": row["key"], "props": {**props, **new}})
        await run(
            tx,
            f"UNWIND $_rows AS row MATCH (n) WHERE {tie} = row.key SET n += row.props",
            _rows=written,
        )
    return [row["id"] for row in rows], failed


async def rewrite_annotated(
    tx: Transaction,
    holders: list[Holder],
    rewrite: Rewrite,
    window: Window | None = None,
) -> list[str] | None:
    """Make a rewrite of every value the holders have: all of them, or a window of the nodes that hold them, holder
    after holder (its position is the start of each id given back, `0001:<id>`, so that the next window goes on from
    the place and the node). What a check finds is counted over them all, and raised, before the first is changed"""
    if rewrite.checks and (window is None or window.first):
        failed = [0] * len(rewrite.checks)
        for holder in holders:
            after = ""
            while True:
                ids, found = await annotated_page(
                    tx, holder, rewrite, after, ANNOTATED_PAGE, write=False
                )
                failed = [a + b for a, b in zip(failed, found, strict=True)]
                if len(ids) < ANNOTATED_PAGE:
                    break
                after = max(ids)
        for (_, refusal), count in zip(rewrite.checks, failed, strict=True):
            if count:
                raise refusal(count)
    start, after = 0, ""
    if window is not None and window.after:
        position, _, after = window.after.partition(":")
        start = int(position)
    done: list[str] = []
    for position in range(start, len(holders)):
        if position != start:
            after = ""
        while True:
            want = window.size - len(done) if window is not None else ANNOTATED_PAGE
            ids, _ = await annotated_page(tx, holders[position], rewrite, after, want)
            done += [f"{position:04d}:{id}" for id in ids]
            if len(ids) < want:
                break
            after = max(ids)
            if window is not None and len(done) >= window.size:
                return done
    return done if window is not None else None


def converting(
    change: Any,
    old: dict,
    new: dict,
    ref: str,
    is_list: bool,
    rewrite: Rewrite,
    enums: dict,
    tag: str,
    offsets: str = "null",
) -> str:
    """The expression of `ref` (a key of the value before, with `offsets` beside it) converted from the type `old` to
    `new`, as a field's values are (`convert_property`): what does not convert fails (a check of the rewrite), or is
    null or the `default`, as the change's `on_failure` says"""
    # (a datetime made text is the text it was written as, at the offset beside it: `ref` is `x.key`)
    is_datetime = literals.storage_descriptor(old)["type"] == "datetime"
    items, item, offset = f"y IN {ref}", "y" if is_list else ref, None
    if is_datetime:
        if is_list:
            items, item = f"y IN range(0, size({ref}) - 1)", f"{ref}[y]"
            offset = f"{offsets}[y]"
        else:
            offset = offsets
    expression, params = convert_expression(
        old,
        new,
        item,
        enums,
        getattr(change, "mapping", None),
        dialect=migration_dialect(),
        offset=offset,
    )
    for name, value in params.items():
        expression = expression.replace(f"${name}", f"${name}_{tag}")
        rewrite.params[f"{name}_{tag}"] = value
    if is_list:
        converted = f"[{items} | {expression}]"
        failing = f"any({items} WHERE {expression} IS NULL)"
    else:
        converted, failing = expression, f"{expression} IS NULL"
    failing = f"{ref} IS NOT NULL AND {failing}"
    policy = change.on_failure or "fail"
    where = f"{change.model}.{change.name}"
    if policy == "default":
        if change.default is None:
            rewrite.checks.append(
                (
                    failing,
                    lambda count: PanglossMigrationAnswerNeeded(
                        f"{change.describe()}: {count} values of {where} do not convert: the value to give them "
                        "(`default`)"
                    ),
                )
            )
            return converted
        fallback = literal_expression(
            change.default,
            new if not is_list else {"type": "list", "item": new},
            rewrite.params,
            f"fallback_{tag}",
            enums,
        )
        return f"CASE WHEN {failing} THEN {fallback} ELSE {converted} END"
    if policy == "null":
        if is_list:
            return f"[z IN [{items} | {expression}] WHERE z IS NOT NULL]"
        return f"CASE WHEN {failing} THEN null ELSE {converted} END"
    rewrite.checks.append(
        (
            failing,
            lambda count: PanglossMigrationAnswerNeeded(
                f"{count} values of {where} cannot be converted ({change.describe()}): say what to do with them "
                "(`on_failure`: 'null' or 'default')"
            ),
        )
    )
    return converted


def class_rewrite(change: c.Change, state: dict) -> Rewrite | None:
    """What a change of a field of an annotated class makes of its values (None: nothing)"""
    model: str = change.model  # ty: ignore[unresolved-attribute]
    keys = class_keys(state, model)
    enums = state["enums"]
    match change:
        case c.AddField():
            if not change.needs_value:
                return None
            field = change.definition
            rewrite = Rewrite(carried(keys))
            default = change.default
            if default is None and (field["kind"] == "list" or field.get("many")):
                default = []
            if default is None:
                # (every value counts: one that exists needs the value)
                rewrite.checks.append(
                    (
                        "true",
                        lambda count: PanglossMigrationAnswerNeeded(
                            f"{change.describe()}: a value for the {count} values that exist (`default`)"
                        ),
                    )
                )
                return rewrite
            expression = literal_expression(
                default, field_descriptor(field), rewrite.params, "default", enums
            )
            offsets = offset_expression(
                default, field_descriptor(field), rewrite.params, "default"
            )
            rewrite.entries[change.name] = (
                f"coalesce({annotated_entry(change.name)}, {expression})"
            )
            rewrite.entries[literals.offset_name(change.name)] = (
                f"CASE WHEN {annotated_entry(change.name)} IS NULL THEN {offsets} "
                f"ELSE {annotated_offsets(change.name)} END"
            )
            return rewrite
        case c.RemoveField():
            return Rewrite(carried([k for k in keys if k != change.name]))
        case c.RenameField():
            return Rewrite(carried(keys, {change.old: change.new}))
        case c.AlterNullability():
            if change.nullable:
                return None
            field = field_of(state, model, change.name)
            rewrite = Rewrite(carried(keys))
            if change.default is None:
                rewrite.checks.append(
                    (
                        f"{annotated_entry(change.name)} IS NULL",
                        lambda count: PanglossMigrationAnswerNeeded(
                            f"{change.describe()}: {count} values have none: a value to give them (`default`)"
                        ),
                    )
                )
                return rewrite
            expression = literal_expression(
                change.default,
                field_descriptor(field),
                rewrite.params,
                "default",
                enums,
            )
            offsets = offset_expression(
                change.default, field_descriptor(field), rewrite.params, "default"
            )
            rewrite.entries[change.name] = (
                f"coalesce({annotated_entry(change.name)}, {expression})"
            )
            rewrite.entries[literals.offset_name(change.name)] = (
                f"CASE WHEN {annotated_entry(change.name)} IS NULL THEN {offsets} "
                f"ELSE {annotated_offsets(change.name)} END"
            )
            return rewrite
        case c.AlterLiteralType() | c.AlterListItemType():
            rewrite = Rewrite(carried(keys))
            rewrite.entries[change.name] = converting(
                change,
                change.old,
                change.new,
                annotated_entry(change.name),
                isinstance(change, c.AlterListItemType),
                rewrite,
                enums,
                "field",
                annotated_offsets(change.name),
            )
            if offsets_converted(change.old, change.new):
                del rewrite.entries[literals.offset_name(change.name)]
            return rewrite
    raise PanglossMigrationNotSupported(
        f"{change.describe()}: a change of this kind to an annotated value's class is not supported: write it by hand"
    )


async def annotated_class_change(
    tx: Transaction, change: c.Change, state: dict, window: Window | None = None
) -> list[str] | None:
    """A field of an annotated class added, removed, renamed, made required or of another type: on every value of the
    class stored, wherever it is (`annotated_holders`)"""
    rewrite = class_rewrite(change, state)
    if rewrite is None:
        return None if window is None else []
    holders = annotated_holders(state, change.model)  # ty: ignore[unresolved-attribute]
    return await rewrite_annotated(tx, holders, rewrite, window)


async def alter_annotated_value(
    tx: Transaction,
    change: c.AlterAnnotatedValue,
    state: dict,
    window: Window | None = None,
) -> list[str] | None:
    """A field that holds another annotated class, or values of another type: each value it has keeps the fields the
    two classes share, loses those the new has not, and is given the `defaults` of those only the new has (one that may
    be empty is left without); its value is converted to the new type (as a field's, `on_failure` and `default`). Not
    on the nodes of a model below that still has the field as it was: its own change comes later (`kept_below`)"""
    field = field_of(state, change.model, change.name)
    if is_edge_model(state, change.model):
        raise PanglossMigrationNotSupported(
            f"{change.describe()}: {change.model} is an edge model, which cannot have an annotated value"
        )
    old_model, new_model = change.old_model, change.new_model
    if old_model is None or new_model is None:
        raise PanglossMigrationNotSupported(f"{change.describe()}: write it by hand")
    old_fields = {f["name"]: f for f in model_of(state, old_model)["fields"]}
    new_fields = {f["name"]: f for f in model_of(state, new_model)["fields"]}
    rewrite = Rewrite({})
    defaults = change.defaults or {}
    missing: list[str] = []
    for name, entry in new_fields.items():
        if name == "value":
            old_type, new_type = change.old_value_type, change.new_value_type
            converted = bool(old_type and new_type and old_type != new_type)
            rewrite.entries[name] = (
                converting(
                    change,
                    old_type,
                    new_type,
                    annotated_entry(name),
                    False,
                    rewrite,
                    state["enums"],
                    "value",
                    annotated_offsets(name),
                )
                if converted
                else annotated_entry(name)
            )
            # (the offset of a datetime goes on with it, unless it is made text)
            if not (converted and offsets_converted(old_type, new_type)):
                rewrite.entries[literals.offset_name(name)] = annotated_offsets(name)
        elif name in old_fields:
            if field_descriptor_or_none(old_fields[name]) != field_descriptor_or_none(
                entry
            ):
                raise PanglossMigrationNotSupported(
                    f"{change.describe()}: {name} is a field of both classes, of another type in {new_model}: write "
                    "it by hand"
                )
            rewrite.entries.update(carried([name]))
        elif name in defaults:
            rewrite.entries[name] = literal_expression(
                defaults[name],
                field_descriptor(entry),
                rewrite.params,
                f"default_{name}",
                state["enums"],
            )
            rewrite.entries[literals.offset_name(name)] = offset_expression(
                defaults[name],
                field_descriptor(entry),
                rewrite.params,
                f"default_{name}",
            )
        elif not entry.get("nullable") and entry["kind"] in ("literal", "list"):
            missing.append(name)
    if missing:
        rewrite.checks.append(
            (
                "true",
                lambda count: PanglossMigrationAnswerNeeded(
                    f"{change.describe()}: values of {', '.join(missing)} for the {count} values that exist "
                    "(`defaults`)"
                ),
            )
        )
    holder = Holder(
        change.model,
        change.name,
        bool(field.get("many")),
        tuple(kept_below(state, change.model, change.name)),
    )
    return await rewrite_annotated(tx, [holder], rewrite, window)


def field_descriptor_or_none(field: dict) -> dict | None:
    try:
        return field_descriptor(field)
    except PanglossMigrationNotSupported:
        return None


# --- the same, for a field of an edge model: on the edges whose values are of it (`pg_edge_model`) --------------------


async def alter_edge_nullability(
    tx: Transaction,
    change: c.AlterNullability,
    state: dict,
    limit: int | None = None,
) -> int:
    """A field of an edge model that may no longer be null (`alter_nullability`): `default` on the edges of the edge
    model that have none, both of each pair; with a `limit`, that many at most (those given it no longer have none).
    Returns how many"""
    if change.nullable:
        return 0
    field = field_of(state, change.model, change.name)
    needs(change, change.default, "a value where there is none (`default`)")
    params: dict[str, Any] = {}
    offsets = "null"
    if field["kind"] in ("literal", "list"):
        expression = literal_expression(
            change.default, field_descriptor(field), params, "default", state["enums"]
        )
        offsets = offset_expression(
            change.default, field_descriptor(field), params, "default"
        )
    else:
        params["default"] = change.default
        expression = "$default"
    prop = f"e.{ident(change.name)}"
    return await run_on_edges(
        tx,
        change.model,
        select_edges(f"{prop} IS NULL", limit)
        + f"SET {prop} = {expression}"
        + offsets_given(f"e.{beside(change.name)}", offsets),
        **params,
    )


async def convert_edge_property(
    tx: Transaction,
    change: c.AlterLiteralType | c.AlterListItemType,
    state: dict,
    old: dict,
    new: dict,
    is_list: bool,
    window: Window | None = None,
) -> list[str] | None:
    """A field of an edge model whose values are converted to another type (`convert_property`), on both edges of each
    pair. What does not convert is counted (once for each pair) and dealt with as `on_failure` says, as for nodes:
    refused, before anything is changed, unless it says otherwise.

    With a `window`, the edges of the nodes that hold the relations: those of the window by their ids, each node's
    forward edges and the reverse edges back to it (a value converted may still look like one to convert, so what is
    done is told by the place of its node, as for the nodes of a model). Returns the ids of those nodes"""
    prop = f"e.{ident(change.name)}"
    items, ref, offset = converted_items(prop, f"e.{beside(change.name)}", old, is_list)
    expression, params = convert_expression(
        old,
        new,
        ref,
        state["enums"],
        change.mapping,
        dialect=migration_dialect(),
        offset=offset,
    )
    if is_list:
        converted = f"[{items} | {expression}]"
        failing = f"any({items} WHERE {expression} IS NULL)"
    else:
        converted = expression
        failing = f"{expression} IS NULL"
    policy = change.on_failure or "fail"
    params = {**params, "_edge_model": change.model}
    # (a datetime made text: its offset is in the text, and goes)
    offsets_gone = (
        offsets_off("e", [change.name]) if offsets_converted(old, new) else ""
    )

    if window is None or window.first:
        failures = (
            await run_with(
                tx,
                f"MATCH ()-[e]->() WHERE e.{EDGE_MODEL} = $_edge_model AND NOT coalesce(e.reverse, false) "
                f"AND {prop} IS NOT NULL AND {failing} RETURN count(e) AS failed",
                params,
            )
        )[0]["failed"]
        if failures and policy == "fail":
            raise PanglossMigrationAnswerNeeded(
                f"{failures} values of {change.model}.{change.name} cannot be converted "
                f"({change.describe()}): say what to do with them (`on_failure`: 'null' or 'default')"
            )
        if failures and policy == "default":
            needs(
                change,
                change.default,
                "the value to give what does not convert (`default`)",
            )

    if policy == "default" and change.default is not None:
        default_params: dict[str, Any] = {}
        default = literal_expression(
            change.default,
            new if not is_list else {"type": "list", "item": new},
            default_params,
            "fallback",
            state["enums"],
        )
        params = {**params, **default_params}
        result = f"CASE WHEN {failing} THEN {default} ELSE {converted} END"
    elif policy == "null":
        if is_list:
            result = f"[y IN [{items} | {expression}] WHERE y IS NOT NULL]"
        else:
            result = f"CASE WHEN {failing} THEN null ELSE {converted} END"
    else:
        result = converted
    if window is None:
        await run_with(
            tx,
            select_edges(f"{prop} IS NOT NULL", None)
            + f"SET {prop} = {result}{offsets_gone}",
            params,
        )
        return None
    # (a node's forward edges of the edge model, and the reverse edges to it: each edge once, whichever way it goes)
    rows = await run_with(
        tx,
        f"""
        MATCH (n)-[f]->() WHERE f.{EDGE_MODEL} = $_edge_model AND NOT coalesce(f.reverse, false) AND n.id > $_after
        WITH DISTINCT n ORDER BY n.id LIMIT $_size
        WITH collect(n) AS held
        UNWIND held AS n
        OPTIONAL MATCH (n)-[e]-() WHERE e.{EDGE_MODEL} = $_edge_model AND {prop} IS NOT NULL
          AND ((startNode(e) = n AND NOT coalesce(e.reverse, false)) OR (endNode(e) = n AND coalesce(e.reverse, false)))
        FOREACH (pg_x IN CASE WHEN e IS NULL THEN [] ELSE [1] END | SET {prop} = {result}{offsets_gone})
        RETURN DISTINCT n.id AS id
        """,
        {**params, **window.params},
    )
    return [row["id"] for row in rows]


# ---------------------------------------------------------------------------
# Relations
# ---------------------------------------------------------------------------


async def alter_cardinality(
    tx: Transaction, change: c.AlterCardinality, state: dict, limit: int | None = None
) -> int:
    """A list that is now a single value: where a node has several, the first is kept (`keep`); where the single
    value is `required`, every node must already have one, checked before anything is changed. With a `limit`, that
    many nodes at a time (a node that has been dealt with has one)."""
    if change.many:
        return 0
    field = field_of(state, change.model, change.name)
    if owns_nodes(field):
        raise PanglossMigrationNotSupported(
            f"{change.describe()}: the extra nodes would have to be deleted; write it by hand"
        )
    if change.required:
        # (each batch asks again: a node with none is never changed, so the count is the same each time, and the
        # first ask is before the first batch)
        await check_each_has(tx, change, field)
    pairs = edge_pairs(field)
    (forward, reverse), others = pairs[0], pairs[1:]
    label = ident(change.model)
    if change.keep != "first":
        several = (
            await run(
                tx,
                f"""
                MATCH (n:{label})-[e]->() WHERE type(e) = $forward AND NOT coalesce(e.reverse, false)
                WITH n, count(e) AS edges WHERE edges > 1 RETURN count(n) AS several
                """,
                forward=forward,
            )
        )[0]["several"]
        if several:
            raise PanglossMigrationAnswerNeeded(
                f"{several} nodes have several {change.model}.{change.name}: say which to keep "
                f"(`keep`: 'first')"
            )
        return 0
    # keep the first of the list (by its position; the database's own id only between edges with none, as it is no
    # order of making: Neo4j gives a deleted edge's id to a new one), and remove the others with their reverse edges
    window = f"WITH n, edges LIMIT {int(limit)} " if limit else ""
    rows = await run(
        tx,
        f"""
        MATCH (n:{label})-[e]->(t) WHERE type(e) = $forward AND NOT coalesce(e.reverse, false)
        WITH n, e, t ORDER BY coalesce(e.{POSITION}, 0), {dialect().tie_break("e")}
        WITH n, collect({{e: e, t: t}}) AS edges WHERE size(edges) > 1
        {window}UNWIND edges[1..] AS extra
        WITH n, extra.e AS e, extra.t AS t
        OPTIONAL MATCH (t)-[r]->(n) WHERE type(r) = $reverse AND coalesce(r.reverse, false)
        DELETE e, r
        RETURN count(DISTINCT n) AS done
        """,
        forward=forward,
        reverse=reverse,
    )
    done = rows[0]["done"] if rows else 0
    for other_forward, other_reverse in others:
        # (the pairs of the parent fields go to the same target)
        other_window = f"WITH n, e, t LIMIT {int(limit)} " if limit else ""
        rows = await run(
            tx,
            f"""
            MATCH (n:{label})-[e]->(t)
            WHERE type(e) = $other AND NOT coalesce(e.reverse, false) AND NOT (n)-[:{ident(forward)}]->(t)
            {other_window}OPTIONAL MATCH (t)-[r]->(n) WHERE type(r) = $other_reverse AND coalesce(r.reverse, false)
            DELETE e, r
            RETURN count(DISTINCT e) AS done
            """,
            other=other_forward,
            other_reverse=other_reverse,
        )
        done = max(done, rows[0]["done"] if rows else 0)
    return done


def allowed_labels(options: list[dict]) -> list[str]:
    """The labels a target can have, for options that are direct"""
    return sorted(
        {
            o["type"]
            for o in options
            if o["kind"]
            in DIRECT_KINDS
            | {
                "reifiedRelation",
                "reifiedRelationDocument",
                "semanticSpace",
                "conjunction",
            }
        }
    )


async def alter_relation_target(
    tx: Transaction,
    change: c.AlterRelationTarget,
    state: dict,
    limit: int | None = None,
) -> int:
    """Edges to what a relation can no longer be to: it fails if there are any (and says how many),
    or they are removed (`on_narrowing`); with a `limit`, that many at a time. Then the edges that stay lose the values
    of an edge model they no longer have, and say the edge model the relation has for them now (one inside a wrapper it
    holds may have changed)"""
    done = await narrow_relation_target(tx, change, state, limit)
    if limit and done:
        return done
    after = state_after(state, change)
    # (the values of an edge model it no longer has there, through the wrappers it holds too: the planner gives those
    # an `AlterEdgeModel` with `held` as well, which finds nothing left to take off; a migration written before it
    # did has only this)
    done = await clear_changed_edge_values(
        tx, state, after, change.model, change.name, limit
    )
    if limit and done >= limit:
        return done
    return max(
        done, await record_edge_models(tx, after, change.model, change.name, limit)
    )


async def narrow_relation_target(
    tx: Transaction,
    change: c.AlterRelationTarget,
    state: dict,
    limit: int | None = None,
) -> int:
    if not change.removed:
        return 0
    field = field_of(state, change.model, change.name)
    allowed = allowed_labels(change.options)
    forward, reverse = edge_pairs(field)[0]
    label = ident(change.model)
    if change.on_narrowing != "remove":
        violations = (
            await run(
                tx,
                f"""
                MATCH (n:{label})-[e]->(t) WHERE type(e) = $forward AND NOT coalesce(e.reverse, false)
                  AND NOT any(l IN labels(t) WHERE l IN $allowed)
                RETURN count(e) AS violations
                """,
                forward=forward,
                allowed=allowed,
            )
        )[0]["violations"]
        if violations:
            raise PanglossMigrationAnswerNeeded(
                f"{violations} relations {change.model}.{change.name} are to what it can no longer be "
                f"to: say what to do (`on_narrowing`: 'remove')"
            )
        return 0
    if owns_nodes(field):
        if await run(
            tx,
            f"""
            MATCH (n:{label})-[e]->(t) WHERE type(e) = $forward AND NOT coalesce(e.reverse, false)
              AND NOT any(l IN labels(t) WHERE l IN $allowed)
            RETURN e LIMIT 1
            """,
            forward=forward,
            allowed=allowed,
        ):
            raise PanglossMigrationNotSupported(
                f"{change.describe()}: nodes that belong to the document would be left; write it by hand"
            )
        return 0
    window = f"WITH n, e, t LIMIT {int(limit)} " if limit else ""
    done = 0
    for pair_forward, pair_reverse in edge_pairs(field):
        rows = await run(
            tx,
            f"""
            MATCH (n:{label})-[e]->(t) WHERE type(e) = $forward AND NOT coalesce(e.reverse, false)
              AND NOT any(l IN labels(t) WHERE l IN $allowed)
            {window}OPTIONAL MATCH (t)-[r]->(n) WHERE type(r) = $reverse AND coalesce(r.reverse, false)
            DELETE e, r
            RETURN count(DISTINCT e) AS done
            """,
            forward=pair_forward,
            reverse=pair_reverse,
            allowed=allowed,
        )
        done = max(done, rows[0]["done"] if rows else 0)
    return done


async def alter_embedded(
    tx: Transaction,
    change: c.AlterEmbedded,
    state: dict,
    limit: int | None = None,
) -> int:
    """An embedded field that names other classes: the embedded objects under it of a class it no longer allows (none
    of whose labels is a class it names now: a subclass of one is allowed) fail the migration, saying how many, unless
    `on_narrowing` is "remove": then they are deleted, with what they own, `limit` of them at a time (what is done is
    not there to be found again), as a relation narrowed removes its edges (`narrow_relation_target`). A widening
    changes nothing. Not on edges of an edge model: an embedded field has none"""
    if not change.narrows:
        return 0
    allowed = list(change.types) or ([change.new_model] if change.new_model else [])
    if not allowed:
        raise PanglossMigrationNotSupported(f"{change.describe()}: write it by hand")
    field = field_of(state, change.model, change.name)
    forward = [pair_forward for pair_forward, _ in edge_pairs(field)]
    label = ident(change.model)
    match = (
        f"MATCH (n:{label})-[e]->(t) WHERE type(e) IN $forward AND NOT coalesce(e.reverse, false) "
        "AND NOT any(l IN labels(t) WHERE l IN $allowed)"
    )
    if change.on_narrowing != "remove":
        rows = await run(
            tx,
            f"{match} RETURN count(DISTINCT t) AS violations",
            forward=forward,
            allowed=allowed,
        )
        violations = rows[0]["violations"] if rows else 0
        if violations:
            raise PanglossMigrationAnswerNeeded(
                f"{violations} {change.model}.{change.name} are of a class it no longer allows (it allows "
                f"{', '.join(allowed)}): say what to do (`on_narrowing`: 'remove', which deletes them)"
            )
        return 0
    window = f"LIMIT {int(limit)} " if limit else ""
    rows = await run(
        tx,
        f"""
        {match}
        WITH DISTINCT t {window}
        OPTIONAL MATCH (t){migration_dialect().owned("owned")}(d)
        WITH collect(DISTINCT t) AS tops, collect(DISTINCT d) AS below
        WITH size(tops) AS handled, tops + [x IN below WHERE x IS NOT NULL] AS owned
        UNWIND owned AS o
        DETACH DELETE o
        RETURN max(handled) AS handled
        """,
        forward=forward,
        allowed=allowed,
    )
    return (rows[0]["handled"] or 0) if rows else 0


async def alter_reverse_name(
    tx: Transaction, change: c.AlterReverseName, state: dict, limit: int | None = None
) -> int:
    field = field_of(state, change.model, change.name)
    old = edge_pairs(field)[0][1]
    if old == change.new:
        return 0
    return await rename_edge_type(
        tx, change.model, old, change.new, reverse=True, limit=limit
    )


async def alter_parent_fields(
    tx: Transaction, change: c.AlterParentFields, state: dict, limit: int | None = None
) -> int:
    """The edge pair of each parent field a field now narrows is written, and those of the parent
    fields it no longer narrows are deleted: `limit` edges at a time at most (those done are no
    longer there to do)"""
    field = field_of(state, change.model, change.name)
    forward, reverse = edge_pairs(field)[0]
    label = ident(change.model)
    new_reverse = {name: rev or f"{name}_reverse" for name, rev in change.edges}
    window = f"WITH n, e, t LIMIT {int(limit)} " if limit else ""
    done = 0
    for parent in change.added:
        parent_reverse = new_reverse[parent]
        rows = await run(
            tx,
            f"""
            MATCH (n:{label})-[e:{ident(forward)}]->(t)
            WHERE NOT coalesce(e.reverse, false) AND NOT (n)-[:{ident(parent)}]->(t)
            {window}CREATE (n)-[f:{ident(parent)}]->(t) SET f = properties(e)
            WITH n, t, f
            OPTIONAL MATCH (t)-[r:{ident(reverse)}]->(n) WHERE coalesce(r.reverse, false)
            FOREACH (x IN CASE WHEN r IS NULL THEN [] ELSE [1] END |
                CREATE (t)-[g:{ident(parent_reverse)}]->(n) SET g = properties(r))
            RETURN count(DISTINCT f) AS done
            """,
        )
        done = max(done, rows[0]["done"] if rows else 0)
    old_reverse = {name: rev for name, rev in edge_pairs(field)}
    removed_pairs = [
        (name, old_reverse[name]) for name in change.removed if name in old_reverse
    ]
    if removed_pairs and limit is None:
        await delete_relation(tx, change.model, field, only_pairs=removed_pairs)
    elif removed_pairs:
        for removed_forward, removed_reverse in removed_pairs:
            for query in (
                f"MATCH (n:{label})-[e:{ident(removed_forward)}]->() WITH e LIMIT {int(limit)} DELETE e RETURN count(e) AS done",  # ty: ignore[invalid-argument-type]
                f"MATCH ()-[e:{ident(removed_reverse)}]->(n:{label}) WITH e LIMIT {int(limit)} DELETE e RETURN count(e) AS done",  # ty: ignore[invalid-argument-type]
            ):
                rows = await run(tx, query)
                done = max(done, rows[0]["done"] if rows else 0)
    return done


def edge_model_properties(state: dict, options: list[dict]) -> dict[str, dict]:
    """The fields of the edge model of the options, by name"""
    names = sorted({o["edgeModel"] for o in options if o.get("edgeModel")})
    return edge_model_fields(state, names)


def edge_model_fields(state: dict, names: list[str]) -> dict[str, dict]:
    """The fields of the edge models named, by name (none for one the snapshot does not have)"""
    properties: dict[str, dict] = {}
    for name in sorted(names):
        for entry in state["models"].get(name, {}).get("fields", []):
            properties[entry["name"]] = entry
    return properties


async def alter_edge_model(
    tx: Transaction, change: c.AlterEdgeModel, state: dict, limit: int | None = None
) -> int:
    """Properties taken off, or given a value on, the edges of a relation (both edges of each pair):
    on all, or `limit` at a time (those done no longer have the property, or now do).

    What the edge models were and are is the change's (`old`, `new`): the snapshot's options of the field may be new
    already, by a change made before this one in the same migration (a relation wrapped, or what it may be to). A value
    is given on the edges whose edge model is one of `new` (`edge_model_places`), and asked for only if one of them has
    none (a relation unwrapped has brought its values). With `held`, the edges are those of what the wrappers the
    relation holds hold, at the end of that path (`Identification.target`: from each `Identification` the relation
    reaches to what it holds), whatever they are to"""
    field = field_of(state, change.model, change.name)
    old = edge_model_fields(state, change.old)
    new = edge_model_fields(state, change.new)
    pairs = edge_pairs(field)
    label = ident(change.model)
    done = 0

    async def on_edges(queries: tuple[str, ...], **params: Any) -> None:
        nonlocal done
        for query in queries:
            rows = await run(tx, query, **params)
            done = max(done, rows[0]["done"] if rows else 0)

    window = f"WITH e LIMIT {int(limit)} " if limit else ""
    gone = [name for name in old if name not in new]
    after = state_after(state, change)
    # (with `held`: the edges of what the wrappers the relation holds hold, at the end of that path)
    held = tuple(change.held)
    at_path = (
        edge_model_places(
            after,
            change.model,
            field_of(after, change.model, change.name),
            declared=True,
            held=held,
        )
        if held
        else []
    )
    for name in gone:
        prop = f"e.{ident(name)}"
        if held:
            patterns = list(
                dict.fromkeys(
                    p for forward, reverse, _ in at_path for p in (forward, reverse)
                )
            )
        else:
            patterns = [
                p
                for forward, reverse in pairs
                for p in (
                    f"(n:{label})-[e:{ident(forward)}]->()",
                    f"()-[e:{ident(reverse)}]->(n:{label})",
                )
            ]
        await on_edges(
            tuple(
                f"MATCH {pattern} WHERE {prop} IS NOT NULL "
                f"{window}{taken_off('e', [name])} RETURN count(e) AS done"
                for pattern in patterns
            )
        )

    places = [
        (forward, reverse)
        for forward, reverse, edge_model in (
            at_path
            if held
            else edge_model_places(
                after,
                change.model,
                field_of(after, change.model, change.name),
                declared=True,
                wrappers=False,
            )
        )
        if edge_model in change.new
    ]
    added = {name: entry for name, entry in new.items() if name not in old}
    defaults = change.defaults or {}
    missing = []
    for name, entry in added.items():
        if entry.get("nullable") or name in defaults:
            continue
        for forward, _ in places:
            if await run(
                tx,
                f"MATCH {forward} WHERE e.{ident(name)} IS NULL RETURN 1 AS found LIMIT 1",
            ):
                missing.append(name)
                break
    if missing:
        raise PanglossMigrationAnswerNeeded(
            f"{change.describe()}: values for {', '.join(missing)} on the edges that exist (`defaults`)"
        )
    for name, value in defaults.items():
        if name not in added:
            continue
        params: dict[str, Any] = {}
        expression = literal_expression(
            value, field_descriptor(added[name]), params, "edge_value", state["enums"]
        )
        offsets = offset_expression(
            value, field_descriptor(added[name]), params, "edge_value"
        )
        for forward, reverse in places:
            await on_edges(
                tuple(
                    f"MATCH {pattern} WHERE e.{ident(name)} IS NULL "
                    f"{window}SET e.{ident(name)} = {expression}"
                    f"{offsets_given(f'e.{beside(name)}', offsets)} "
                    "RETURN count(e) AS done"
                    for pattern in dict.fromkeys((forward, reverse))
                ),
                **params,
            )
    # (and which edge model the edges are of now: its name, or none)
    recorded = await record_edge_models(
        tx, after, change.model, change.name, limit, declared=True
    )
    return max(done, recorded)


async def clear_changed_edge_values(
    tx: Transaction,
    before: dict,
    after: dict,
    model: str,
    name: str,
    limit: int | None = None,
) -> int:
    """The values taken off the edges of a relation whose edge model is another now, or none, in each place
    (`edge_model_places`: through the wrappers it holds too, `InRole[ViaEdge[Person, Certainty]]` to `InRole[Person]`,
    where the planner now gives an `AlterEdgeModel` with `held` as well, and a migration written before did not):
    those of fields the edge model there now has not. On
    all, or `limit` at a time (those done no longer have the value). Returns the most any step did"""
    was = {
        (forward, reverse): edge_model
        for forward, reverse, edge_model in edge_model_places(
            before, model, field_of(before, model, name)
        )
    }
    window = f"WITH e LIMIT {int(limit)} " if limit else ""
    done = 0
    for forward, reverse, edge_model in edge_model_places(
        after, model, field_of(after, model, name)
    ):
        old = was.get((forward, reverse))
        if old is None or old == edge_model:
            continue
        now = edge_model_fields(after, [edge_model] if edge_model else [])
        for gone_name in edge_model_fields(before, [old]):
            if gone_name in now:
                continue
            prop = f"e.{ident(gone_name)}"
            for pattern in dict.fromkeys((forward, reverse)):
                rows = await run(
                    tx,
                    f"MATCH {pattern} WHERE {prop} IS NOT NULL {window}"
                    f"{taken_off('e', [gone_name])} RETURN count(e) AS done",
                )
                done = max(done, rows[0]["done"] if rows else 0)
                if limit and done >= limit:
                    return done
    return done


# ---------------------------------------------------------------------------
# Which edge model an edge is of (`pg_edge_model`)
# ---------------------------------------------------------------------------


def edge_model_places(
    state: dict,
    model: str,
    field: dict,
    declared: bool = False,
    wrappers: bool = True,
    held: tuple[str, ...] | None = None,
) -> list[tuple[str, str, str | None]]:
    """Where the edges of a relation of a model are, with the edge model each is of (or None): a pattern for the
    forward edges and one for the reverse ones, the edge named `e`. The field's own edges by what each is to, and,
    through each wrapper the field can hold, the edges of the wrapper's relations in that use of it
    (`InRole[ViaEdge[Person, Certainty]]`: the edge from an `InRole` reached by this field to a `Person`).

    An edge of a wrapper's own relation to what its parameter stands for (`either: list[ViaEdge[T, Share]]`) has the
    edge model the wrapper declares, whatever it is to; one that declares none is left to the uses of the wrapper,
    unless `declared` (the declaration itself has changed). Without `wrappers`, the field's own edges alone. With
    `held` (`AlterEdgeModel.held`: a step `Wrapper.field` for each wrapper's field from the relation inwards, `()` for
    the relation's own edges), only the places at the end of that path."""
    places: list[tuple[str, str, str | None]] = []

    def walk(
        prefix: str,
        label: str,
        field: dict,
        options: list[dict],
        given: str | None,
        path: tuple[str, ...],
    ) -> None:
        source = f"{prefix}(n:{ident(label)})"
        here = held is None or path == held
        for forward, reverse in edge_pairs(field):
            for option in options:
                if option.get("kind") == "typeVar":
                    name = option.get("edgeModel")
                    if here and (name or (declared and not prefix)):
                        places.append(
                            (
                                f"{source}-[e:{ident(forward)}]->()",
                                f"{source}<-[e:{ident(reverse)}]-()",
                                name,
                            )
                        )
                    continue
                target = option.get("type")
                if not isinstance(target, str) or not IDENTIFIER.match(target):
                    continue
                to = f"(t:{ident(target)})"
                if here:
                    places.append(
                        (
                            f"{source}-[e:{ident(forward)}]->{to}",
                            f"{source}<-[e:{ident(reverse)}]-{to}",
                            option.get("edgeModel") or given,
                        )
                    )
                parameters = option.get("params") or {}
                wrapper = state["models"].get(target)
                if not parameters or wrapper is None or not wrappers:
                    continue
                for inside in wrapper.get("fields", []):
                    if inside.get("kind") != "relation":
                        continue
                    for of in inside.get("options", []):
                        if of.get("kind") == "typeVar" and of.get("name") in parameters:
                            walk(
                                f"{prefix}(:{ident(label)})-[:{ident(forward)}]->",
                                target,
                                inside,
                                parameters[of["name"]].get("options") or [],
                                of.get("edgeModel"),
                                (*path, f"{target}.{inside['name']}"),
                            )

    walk("", model, field, field.get("options") or [], None, ())
    return places


async def record_edge_models(
    tx: Transaction,
    state: dict,
    model: str | None = None,
    name: str | None = None,
    limit: int | None = None,
    declared: bool = False,
    tally: dict[str | None, int] | None = None,
) -> int:
    """Give the edges of a relation (of every relation of every model, if none is named) the name of the edge model
    the models of `state` say each is of, and take it off those that have none: both edges of each pair. Only where
    it is not so already, so that with a `limit` a call again finds the next. Returns the most that any step did.
    `tally`, if given, is added to: how many edges were given each edge model (None: had theirs taken off)."""
    fields = [
        (owner, entry)
        for owner, described in sorted(state["models"].items())
        if model is None or owner == model
        for entry in described.get("fields", [])
        if entry.get("kind") == "relation" and (name is None or entry["name"] == name)
    ]
    window = f"WITH e LIMIT {int(limit)} " if limit else ""
    done = 0
    seen: set[tuple[str, str | None]] = set()
    for owner, entry in fields:
        for forward, reverse, edge_model in edge_model_places(
            state, owner, entry, declared
        ):
            for pattern in (forward, reverse):
                if (pattern, edge_model) in seen:
                    continue
                seen.add((pattern, edge_model))
                if edge_model is None:
                    query = (
                        f"MATCH {pattern} WHERE e.{EDGE_MODEL} IS NOT NULL {window}"
                        f"SET e.{EDGE_MODEL} = null RETURN count(e) AS done"
                    )
                else:
                    query = (
                        f"MATCH {pattern} WHERE coalesce(e.{EDGE_MODEL}, '') <> $edge_model {window}"
                        f"SET e.{EDGE_MODEL} = $edge_model RETURN count(e) AS done"
                    )
                rows = await run(tx, query, edge_model=edge_model)
                count = rows[0]["done"] if rows else 0
                if tally is not None and count:
                    tally[edge_model] = tally.get(edge_model, 0) + count
                done = max(done, count)
                if limit and done >= limit:
                    return done
    return done


async def record_all_edge_models(
    tx: Transaction, change: c.RecordEdgeModels, state: dict, limit: int | None = None
) -> int:
    return await record_edge_models(tx, state, limit=limit)


# ---------------------------------------------------------------------------
# Wrapping a relation in a node
# ---------------------------------------------------------------------------


def narrowers_of(state: dict, forward: str) -> list[str]:
    """The fields that narrow the field with this edge type: they write its edges as well, to
    the same target, and so are the ones that change it"""
    names: set[str] = set()
    for model in state["models"].values():
        for entry in model["fields"]:
            pairs = edge_pairs(entry) if entry.get("storage", {}).get("edges") else []
            if any(pair[0] == forward for pair in pairs[1:]) and pairs:
                names.add(pairs[0][0])
    return sorted(names)


def edge_models_held_at(
    options: list[dict], state: dict, wrapper: str, held: str
) -> tuple[list[str], list[str]]:
    """The edge models of a relation through `wrapper` at the two places that can keep their values, as the write
    puts them: the edges into the wrapper, its use's (`ViaEdge[Identification[Person], Certainty]`), and the wrapper's
    edges to what it holds (its field `held`), what is held's (`Identification[ViaEdge[Person, Certainty]]`) or else
    the one the wrapper's field declares"""
    option = next((o for o in options if o.get("type") == wrapper), None)
    if option is None:
        return [], []
    outer = [option["edgeModel"]] if option.get("edgeModel") else []
    parameters = option.get("params") or {}
    inner: set[str] = set()
    for entry in state["models"].get(wrapper, {}).get("fields", []):
        if entry["name"] != held:
            continue
        for of in entry.get("options", []):
            if of.get("kind") != "typeVar":
                continue
            given = (parameters.get(of.get("name")) or {}).get("options") or []
            found = [o.get("edgeModel") or of.get("edgeModel") for o in given] or [
                of.get("edgeModel")
            ]
            inner |= {name for name in found if name}
    return outer, sorted(inner)


def values_held_at(
    options: list[dict], state: dict, wrapper: str, held: str
) -> tuple[bool, bool]:
    """Whether a relation through `wrapper` keeps the values of an edge model on the edges into the wrapper, and on
    the wrapper's edges to what it holds (`edge_models_held_at`)"""
    outer, inner = edge_models_held_at(options, state, wrapper, held)
    return bool(outer), bool(inner)


def not_carried(state: dict, carried: list[str], there: list[str]) -> list[str]:
    """The fields of the edge models `carried` (the values brought from another place) that the edge models `there`
    have not: values go with a relation by the names of their fields, as `alter_edge_model` keeps them, and one that
    is no field of the edge model at its new place is not carried there"""
    kept = edge_model_fields(state, there)
    return [name for name in edge_model_fields(state, carried) if name not in kept]


def cleared(edge: str, names: list[str]) -> str:
    """Assignments (after a `SET` of others) that take the values `names` off an edge, and a `REMOVE` of their
    offsets"""
    return "".join(f", {edge}.{ident(name)} = null" for name in names) + offsets_off(
        edge, names
    )


def carried_edges(
    pairs: list[tuple[str, str]],
    held: tuple[str, str],
    outer: bool,
    inner: bool,
    dropped: tuple[list[str], list[str]],
) -> str:
    """The edges made when a relation is wrapped (`s` to the new wrapper `r` to `p`, what it was to): each pair of
    the field into the wrapper, in the place in its list that the relation had (`position`), and the pair of the
    wrapper's field `held` to `p`; the values of the old edge (`values`, but its place) on those that keep them now
    (`values_held_at`), but those `dropped` at each place (into the wrapper, from it: `not_carried`)"""
    dropped_outer, dropped_inner = dropped
    clauses = []
    for index, (forward, reverse) in enumerate(pairs):
        if outer:
            clauses += [
                f"CREATE (s)-[f{index}:{ident(forward)}]->(r) SET f{index} = values, f{index}.{POSITION} = position"
                + cleared(f"f{index}", dropped_outer),
                f"CREATE (r)-[g{index}:{ident(reverse)}]->(s) SET g{index} = values, g{index}.reverse = true"
                + cleared(f"g{index}", dropped_outer)
                + f" REMOVE g{index}.{POSITION}",
            ]
        else:
            clauses += [
                f"CREATE (s)-[:{ident(forward)} {{{POSITION}: position}}]->(r)",
                f"CREATE (r)-[:{ident(reverse)} {{reverse: true}}]->(s)",
            ]
    held_forward, held_reverse = held
    if inner:
        clauses += [
            f"CREATE (r)-[hf:{ident(held_forward)}]->(p) SET hf = values, hf.{POSITION} = 0"
            + cleared("hf", dropped_inner),
            f"CREATE (p)-[hr:{ident(held_reverse)}]->(r) SET hr = values, hr.reverse = true"
            + cleared("hr", dropped_inner)
            + f" REMOVE hr.{POSITION}",
        ]
    else:
        clauses += [
            f"CREATE (r)-[:{ident(held_forward)} {{{POSITION}: 0}}]->(p)",
            f"CREATE (p)-[:{ident(held_reverse)} {{reverse: true}}]->(r)",
        ]
    return " ".join(clauses)


def wrapped_dropped(
    change: c.WrapRelation, field: dict, state: dict, held: str
) -> tuple[list[str], list[str]]:
    """The values of a relation wrapped that are not carried to the edges into the wrapper, and to its edges to what
    it holds: those of the relation's edge models that the edge models there have not"""
    carried = sorted({o["edgeModel"] for o in field["options"] if o.get("edgeModel")})
    outer, inner = edge_models_held_at(change.options, state, change.wrapper, held)
    return not_carried(state, carried, outer), not_carried(state, carried, inner)


def unwrapped_values(
    change: c.UnwrapRelation, field: dict, state: dict, held: str
) -> tuple[str, list[str]]:
    """What the edges of a relation unwrapped are given of the edges it went by: the values of the edge that kept
    them (`e` into the wrapper, `te` from it: `values_held_at`), if the relation has an edge model now; otherwise none.
    And those of them that are not carried (`not_carried`: of no field of the relation's edge model now)"""
    now = sorted({o["edgeModel"] for o in change.options if o.get("edgeModel")})
    if not now:
        return "{}", []
    outer, inner = edge_models_held_at(field["options"], state, change.wrapper, held)
    if outer:
        return "properties(e)", not_carried(state, outer, now)
    if inner:
        return "properties(te)", not_carried(state, inner, now)
    return "{}", []


def unwrapped_edges(pairs: list[tuple[str, str]], dropped: list[str]) -> str:
    """The edges a relation unwrapped has again, from `s` to `p`, each pair in the place the edge to the wrapper had,
    with `values`, but those `dropped`"""
    clauses = []
    for index, (forward, reverse) in enumerate(pairs):
        clauses += [
            f"MERGE (s)-[f{index}:{ident(forward)}]->(p) SET f{index} += values, f{index}.{POSITION} = e.{POSITION}"
            + cleared(f"f{index}", dropped),
            f"MERGE (p)-[g{index}:{ident(reverse)} {{reverse: true}}]->(s) SET g{index} += values"
            + cleared(f"g{index}", dropped)
            + f" REMOVE g{index}.{POSITION}",
        ]
    return " ".join(clauses)


def wrapper_properties(
    change: c.WrapRelation, state: dict
) -> tuple[str, dict[str, Any]]:
    """The assignments for the literals of the wrapper node, from the answers given"""
    wrapper = model_of(state, change.wrapper)
    defaults = change.defaults or {}
    params: dict[str, Any] = {}
    assignments: list[str] = []
    missing = []
    for entry in wrapper["fields"]:
        if entry["kind"] not in ("literal", "list"):
            continue  # (relations and the like: nothing to say for what exists)
        name = entry["name"]
        if name in defaults:
            expression = literal_expression(
                defaults[name],
                field_descriptor(entry),
                params,
                f"wrapper_{name}",
                state["enums"],
            )
            assignments.append(f"{ident(name)}: {expression}")
            offsets = offset_expression(
                defaults[name], field_descriptor(entry), params, f"wrapper_{name}"
            )
            if offsets != "null":
                assignments.append(f"{beside(name)}: {offsets}")
        elif not entry.get("nullable"):
            missing.append(name)
    if missing:
        raise PanglossMigrationAnswerNeeded(
            f"{change.describe()}: values for {', '.join(missing)} of {change.wrapper} on the "
            f"relations that exist (`defaults`)"
        )
    return ", ".join(assignments), params


async def wrap_relation(
    tx: Transaction, change: c.WrapRelation, state: dict, limit: int | None = None
) -> int:
    if change.wrapper_kind == "semanticSpace":
        return await wrap_in_semantic_space(tx, change, state, limit)
    if change.wrapper_kind != "reifiedRelation":
        raise PanglossMigrationNotSupported(
            f"{change.describe()}: a relation cannot be wrapped in a {change.wrapper_kind} "
            f"(it has several slots to fill): write it by hand"
        )
    return await wrap_reified(tx, change, state, limit=limit)


async def wrap_reified(
    tx: Transaction, change: c.WrapRelation, state: dict, limit: int | None
) -> int:
    """Wrap relations in a reified relation: all of them, or `limit` (the next, in the order of the
    ids of the nodes). What is wrapped is no longer there to be wrapped, so this is called again
    until it wraps none. Returns how many it wrapped."""
    field = field_of(state, change.model, change.name)
    wrapper = model_of(state, change.wrapper)
    pairs = edge_pairs(field)
    primary = pairs[0][0]
    model, wrapper_label = ident(change.model), ident(change.wrapper)
    # (the first label is read as the class of the node, as the models write them)
    wrapper_labels = "".join(
        ":" + ident(label) for label in [*wrapper["labels"], "PGIndexableNode"]
    )
    assignments, params = wrapper_properties(change, state)
    # (what a field that narrows this one relates to is its to change)
    not_narrowed = "".join(
        f" AND NOT (s)-[:{ident(n)}]->(p)" for n in narrowers_of(state, primary)
    )
    pairs_to_wrap = f"""
        MATCH (s:{model})-[e]->(p)
        WHERE type(e) = $primary AND NOT coalesce(e.reverse, false) AND NOT p:{wrapper_label}{not_narrowed}
        {"WITH s, p, e ORDER BY s.id, p.id LIMIT $limit" if limit else ""}
    """

    count = (
        await run(
            tx,
            f"{pairs_to_wrap} RETURN count(*) AS count",
            primary=primary,
            limit=limit,
        )
    )[0]["count"]
    if not count:
        return 0
    ids = [str(uuid.uuid7()) for _ in range(count)]

    # (the values of the edge go to the edges that keep them now: into the wrapper, or from it to the target)
    outer, inner = values_held_at(change.options, state, change.wrapper, "target")
    new_edges = carried_edges(
        pairs,
        ("target", "target_reverse"),
        outer,
        inner,
        wrapped_dropped(change, field, state, "target"),
    )
    heads = await run(
        tx,
        f"""
        {pairs_to_wrap}
        WITH collect({{s: s, p: p, position: e.{POSITION}, values: properties(e)}}) AS pairs
        UNWIND range(0, size(pairs) - 1) AS i
        WITH pairs[i].s AS s, pairs[i].p AS p, pairs[i].position AS position, pairs[i].values AS values,
             $ids[i] AS new_id
        {migration_dialect().inserted_node_meta}
        CREATE (r{wrapper_labels} {{
            id: new_id,
            type: $wrapper,
            head_node_id: coalesce(s.head_node_id, s.id),
            head_node_type: coalesce(s.head_node_type, s.type),
            {migration_dialect().new_meta_properties()}{", " + assignments if assignments else ""}
        }})
        {new_edges}
        RETURN DISTINCT coalesce(s.head_node_id, s.id) AS head
        """,
        primary=primary,
        ids=ids,
        limit=limit,
        wrapper=change.wrapper,
        **params,
    )
    # the edges that went straight to the target (only those of the relations just wrapped:
    # the others are the narrowing fields', and still to be done)
    await run(
        tx,
        f"""
        MATCH (s:{model})-[e]->(p)
        WHERE type(e) IN $forward AND NOT coalesce(e.reverse, false) AND NOT p:{wrapper_label}
          AND EXISTS {{ MATCH (s)-[:{ident(primary)}]->(r:{wrapper_label})-[:target]->(p) }}
        DELETE e
        """,
        forward=[f for f, _ in pairs],
    )
    await run(
        tx,
        f"""
        MATCH (p)-[e]->(s:{model})
        WHERE type(e) IN $reverse AND coalesce(e.reverse, false) AND NOT p:{wrapper_label}
          AND EXISTS {{ MATCH (s)-[:{ident(primary)}]->(r:{wrapper_label})-[:target]->(p) }}
        DELETE e
        """,
        reverse=[r for _, r in pairs],
    )
    # (the wrapper is now on the path of what it holds)
    await recompute_contexts(tx, [row["head"] for row in heads], state)
    return count


async def unwrap_relation(
    tx: Transaction, change: c.UnwrapRelation, state: dict, limit: int | None = None
) -> int:
    """Unwrap relations: all of them, or `limit` (those unwrapped are no longer there to unwrap, so
    this is called again until it unwraps none). Returns how many."""
    if change.wrapper_kind == "semanticSpace":
        return await unwrap_semantic_space(tx, change, state, limit)
    if change.wrapper_kind != "reifiedRelation":
        raise PanglossMigrationNotSupported(
            f"{change.describe()}: unwrapping a {change.wrapper_kind} is not supported: "
            f"write it by hand"
        )
    field = field_of(state, change.model, change.name)
    pairs = edge_pairs(field)
    primary = pairs[0][0]
    model, wrapper_label = ident(change.model), ident(change.wrapper)

    not_narrowed = "".join(
        f" AND NOT (s)-[:{ident(n)}]->(r)" for n in narrowers_of(state, primary)
    )
    ids = await wrapper_ids(tx, model, wrapper_label, primary, not_narrowed, limit)
    if not ids:
        return 0
    heads = await run(
        tx,
        "MATCH (r) WHERE r.id IN $ids RETURN DISTINCT r.head_node_id AS head",
        ids=ids,
    )
    values, dropped = unwrapped_values(change, field, state, "target")
    await run(
        tx,
        f"""
        MATCH (s:{model})-[e]->(r:{wrapper_label})-[te:target]->(p)
        WHERE type(e) = $primary AND NOT coalesce(e.reverse, false){not_narrowed} AND r.id IN $ids
        WITH s, e, p, te, {values} AS values
        {unwrapped_edges(pairs, dropped)}
        """,
        primary=primary,
        ids=ids,
    )
    # the node between, with the edges to it and from it (that the relations just unwrapped had)
    await run(
        tx,
        f"""
        MATCH (s:{model})-[e]->(r:{wrapper_label})
        WHERE type(e) = $primary AND NOT coalesce(e.reverse, false){not_narrowed} AND r.id IN $ids
        DETACH DELETE r
        """,
        primary=primary,
        ids=ids,
    )
    # (the wrapper is no longer on the path of what it held)
    await recompute_contexts(tx, [row["head"] for row in heads if row["head"]], state)
    return len(ids)


async def wrapper_ids(
    tx: Transaction,
    model: str,
    wrapper_label: str,
    primary: str,
    not_narrowed: str,
    limit: int | None,
) -> list[str]:
    """The ids of the wrapper nodes on the edges of a relation: all of them, or `limit`"""
    window = f"WITH DISTINCT r LIMIT {int(limit)} " if limit else ""
    rows = await run(
        tx,
        f"""
        MATCH (s:{model})-[e]->(r:{wrapper_label})
        WHERE type(e) = $primary AND NOT coalesce(e.reverse, false){not_narrowed}
        {window}RETURN collect(DISTINCT r.id) AS ids
        """,
        primary=primary,
    )
    return rows[0]["ids"] if rows else []


# ---------------------------------------------------------------------------
# Semantic spaces, and the context that nodes are in
# ---------------------------------------------------------------------------


class StoredContext:
    """How a migration looks at the nodes of a document that is stored, for
    `pangloss_models.context.propagate_context` (the one algorithm the models use too): by the id of a
    node, with what was read of the nodes and of the edges between them. An entity is not one of the
    nodes (but for the head, when the head is one)."""

    def __init__(
        self,
        nodes: dict[str, dict],
        children: dict[str, dict[str, list[str]]],
        state: dict,
        out: dict[str, list[PathEntry]],
        degrees: dict[str, str] | None = None,
    ) -> None:
        self.nodes, self.child_ids, self.state = nodes, children, state
        self.out = out
        self.degrees = degrees or {}

    def is_entity(self, node: str) -> bool:
        return False

    def kind_of(self, node: str) -> str:
        labels = self.nodes[node]["labels"]
        # (by the labels, which every node has, and not by the snapshot, which may be of before the change)
        for metatype in (
            "SemanticSpace",
            "Conjunction",
            "ReifiedRelationDocument",
            "ReifiedRelation",
            "Embedded",
            "Entity",
        ):
            if metatype in labels:
                return KIND_OF[metatype]
        return DOCUMENT

    def type_of(self, node: str) -> str:
        return self.nodes[node]["type"]

    def id_of(self, node: str) -> str:
        return node

    def degree_of(self, node: str) -> str | None:
        # (the degree entered on a space, as the paths stored before say it: a migration's state does not say which
        # field is marked `Degree()`, markers not being data, and no migration changes the value)
        return self.degrees.get(node)

    def children(self, node: str):
        held = self.child_ids.get(node, {})
        model = self.state["models"].get(self.nodes[node]["type"], {})
        known: set[str] = set()
        for entry in model.get("fields", []):
            if entry["kind"] not in ("relation", "embedded"):
                continue
            pairs = edge_pairs(entry)
            if not pairs:
                continue
            # (the edges of the parent fields it narrows are the same relation again)
            known.update(forward for forward, _ in pairs)
            for child in held.get(pairs[0][0], []):
                yield entry["name"], child
        # (an edge of no field of the snapshot: the change in hand made it, or will take it away)
        for forward in sorted(set(held) - known):
            for child in held[forward]:
                yield forward, child

    def assign(self, node: str, path: list[PathEntry]) -> None:
        # (a node reached by two fields, one narrowing the other in a way the snapshot does not say: the first)
        self.out.setdefault(node, path)


async def recompute_contexts(tx: Transaction, head_ids: list[str], state: dict) -> None:
    """Write `meta.path`, and the `meta.semantic_spaces` made from it, of every node
    of the documents again, from where the nodes are now. (Nodes that a migration puts a wrapper round, or
    takes one away from, or whose class or field is renamed, have them wrong otherwise.)"""
    for head_id in dict.fromkeys(head_ids):
        rows = await run(
            # (decoded, as the reads of the models are: the `meta` as a map)
            dialect().wrap_transaction(tx),
            f"""
            MATCH (n) WHERE n.id = $id OR n.head_node_id = $id
            RETURN n.id AS id, labels(n) AS labels, n.type AS type,
                   CASE WHEN {dialect().has_meta("n")} THEN {dialect().meta_of("n")} END AS meta
            """,
            id=head_id,
        )
        nodes = {row["id"]: row for row in rows}
        # (in the list's order, by its position; the database's own id only between edges with none, as it is no
        # order of making: Neo4j gives a deleted edge's id to a new one)
        edges = await run(
            tx,
            f"""
            MATCH (a)-[e]->(b)
            WHERE (a.id = $id OR a.head_node_id = $id) AND b.head_node_id = $id
              AND NOT coalesce(e.reverse, false)
            RETURN a.id AS source, b.id AS target, type(e) AS type
            ORDER BY coalesce(e.{POSITION}, 0), {dialect().tie_break("e")}
            """,
            id=head_id,
        )
        children: dict[str, dict[str, list[str]]] = {}
        for edge in edges:
            siblings = children.setdefault(edge["source"], {}).setdefault(
                edge["type"], []
            )
            if (
                edge["target"] not in siblings
            ):  # (parallel edges: a field that narrows another)
                siblings.append(edge["target"])
        if head_id not in nodes:
            continue
        computed: dict[str, list[PathEntry]] = {}
        degrees = {
            entry["id"]: entry["degree"]
            for row in rows
            for entry in ((row["meta"] or {}).get("path") or [])
            if entry.get("degree") is not None
        }
        propagate_context(
            head_id, StoredContext(nodes, children, state, computed, degrees)
        )

        updates = []
        for node_id, path in computed.items():
            meta = nodes[node_id]["meta"]
            if node_id == head_id or meta is None:
                continue  # (a head node has no `meta`)
            updates.append(
                {
                    "id": node_id,
                    "meta": migration_dialect().meta_properties(
                        {
                            **meta,
                            "path": path,
                            "semantic_spaces": spaces_of(path),
                        }
                    ),
                }
            )
        if updates:
            await run(
                tx,
                "UNWIND $updates AS u MATCH (n {id: u.id}) SET n += u.meta",
                updates=updates,
            )


async def wrap_in_semantic_space(
    tx: Transaction, change: c.WrapRelation, state: dict, limit: int | None = None
) -> int:
    """A node for the space on each edge, between the node and what it holds (which is then in the
    space, as is everything below it): on all of them, or on `limit` (what is wrapped is no longer
    there to be wrapped). Returns how many."""
    field = field_of(state, change.model, change.name)
    space_model = model_of(state, change.wrapper)
    pairs = edge_pairs(field)
    primary = pairs[0][0]
    contents_forward, contents_reverse = edge_pairs(
        field_of(state, change.wrapper, "contents")
    )[0]
    model, space_label = ident(change.model), ident(change.wrapper)
    labels = "".join(
        ":" + ident(label) for label in [*space_model["labels"], "PGIndexableNode"]
    )
    not_narrowed = "".join(
        f" AND NOT (s)-[:{ident(n)}]->(p)" for n in narrowers_of(state, primary)
    )

    window = f"WITH s, p, e LIMIT {int(limit)}" if limit else ""
    match = f"""
        MATCH (s:{model})-[e]->(p)
        WHERE type(e) = $primary AND NOT coalesce(e.reverse, false) AND NOT p:{space_label}{not_narrowed}
        {window}
    """
    count = (await run(tx, match + " RETURN count(*) AS count", primary=primary))[0][
        "count"
    ]
    if not count:
        return 0
    ids = [str(uuid.uuid7()) for _ in range(count)]
    # (the values of the edge go to the edges that keep them now: into the space, or from it to what it holds)
    outer, inner = values_held_at(change.options, state, change.wrapper, "contents")
    new_edges = carried_edges(
        pairs,
        (contents_forward, contents_reverse),
        outer,
        inner,
        wrapped_dropped(change, field, state, "contents"),
    )
    heads = await run(
        tx,
        f"""
        {match}
        WITH collect({{s: s, p: p, position: e.{POSITION}, values: properties(e)}}) AS pairs
        UNWIND range(0, size(pairs) - 1) AS i
        WITH pairs[i].s AS s, pairs[i].p AS p, pairs[i].position AS position, pairs[i].values AS values,
             $ids[i] AS new_id
        {migration_dialect().inserted_node_meta}
        CREATE (r{labels} {{
            id: new_id,
            type: $wrapper,
            head_node_id: coalesce(s.head_node_id, s.id),
            head_node_type: coalesce(s.head_node_type, s.type),
            {migration_dialect().new_meta_properties()}
        }})
        {new_edges}
        RETURN DISTINCT coalesce(s.head_node_id, s.id) AS head
        """,
        primary=primary,
        ids=ids,
        wrapper=change.wrapper,
    )
    # the edges that went straight to what is held now
    for direction in ("forward", "reverse"):
        if direction == "forward":
            query = f"""
                MATCH (s:{model})-[e]->(p)
                WHERE type(e) IN $names AND NOT coalesce(e.reverse, false) AND NOT p:{space_label}
                  AND EXISTS {{ MATCH (s)-[:{ident(primary)}]->(r:{space_label})-[:{ident(contents_forward)}]->(p) }}
                DELETE e
            """
            names = [f for f, _ in pairs]
        else:
            query = f"""
                MATCH (p)-[e]->(s:{model})
                WHERE type(e) IN $names AND coalesce(e.reverse, false) AND NOT p:{space_label}
                  AND EXISTS {{ MATCH (s)-[:{ident(primary)}]->(r:{space_label})-[:{ident(contents_forward)}]->(p) }}
                DELETE e
            """
            names = [r for _, r in pairs]
        await run(tx, query, names=names)
    await recompute_contexts(tx, [row["head"] for row in heads], state)
    return count


async def unwrap_semantic_space(
    tx: Transaction, change: c.UnwrapRelation, state: dict, limit: int | None = None
) -> int:
    field = field_of(state, change.model, change.name)
    pairs = edge_pairs(field)
    primary = pairs[0][0]
    contents_forward = edge_pairs(field_of(state, change.wrapper, "contents"))[0][0]
    model, space_label = ident(change.model), ident(change.wrapper)
    not_narrowed = "".join(
        f" AND NOT (s)-[:{ident(n)}]->(r)" for n in narrowers_of(state, primary)
    )
    ids = await wrapper_ids(tx, model, space_label, primary, not_narrowed, limit)
    if not ids:
        return 0
    values, dropped = unwrapped_values(change, field, state, "contents")
    heads = await run(
        tx,
        f"""
        MATCH (s:{model})-[e]->(r:{space_label})-[te:{ident(contents_forward)}]->(p)
        WHERE type(e) = $primary AND NOT coalesce(e.reverse, false){not_narrowed} AND r.id IN $ids
        WITH s, e, p, te, {values} AS values
        {unwrapped_edges(pairs, dropped)}
        RETURN DISTINCT coalesce(s.head_node_id, s.id) AS head
        """,
        primary=primary,
        ids=ids,
    )
    await run(
        tx,
        f"""
        MATCH (s:{model})-[e]->(r:{space_label})
        WHERE type(e) = $primary AND NOT coalesce(e.reverse, false){not_narrowed} AND r.id IN $ids
        DETACH DELETE r
        """,
        primary=primary,
        ids=ids,
    )
    await recompute_contexts(tx, [row["head"] for row in heads], state)
    return len(ids)


# ---------------------------------------------------------------------------
# One wrapper for another, and literals in a node of their own
# ---------------------------------------------------------------------------


async def change_wrapper(
    tx: Transaction, change: c.ChangeWrapper, state: dict, limit: int | None = None
) -> int:
    if change.wrapper_kind != "reifiedRelation":
        raise PanglossMigrationNotSupported(
            f"{change.describe()}: only reified relations are supported: write it by hand"
        )
    old, new = model_of(state, change.old_wrapper), model_of(state, change.new_wrapper)
    field = field_of(state, change.model, change.name)
    primary = edge_pairs(field)[0][0]
    model, old_label = ident(change.model), ident(change.old_wrapper)

    old_props = {f["name"] for f in old["fields"] if f["kind"] in ("literal", "list")}
    new_literals = {
        f["name"]: f for f in new["fields"] if f["kind"] in ("literal", "list")
    }
    defaults = change.defaults or {}
    missing = [
        n
        for n, f in new_literals.items()
        if n not in old_props and not f.get("nullable") and n not in defaults
    ]
    if missing:
        raise PanglossMigrationAnswerNeeded(
            f"{change.describe()}: values for {', '.join(missing)} of {change.new_wrapper} (`defaults`)"
        )
    params: dict[str, Any] = {}
    sets = []
    for name, value in defaults.items():
        if name in new_literals and name not in old_props:
            expression = literal_expression(
                value,
                field_descriptor(new_literals[name]),
                params,
                f"wrapper_{name}",
                state["enums"],
            )
            sets.append(f"r.{ident(name)} = {expression}")
    removes = [f"r.{ident(name)}" for name in sorted(old_props - set(new_literals))]
    old_labels = [label for label in old["labels"] if label not in new["labels"]]
    new_labels = [label for label in new["labels"] if label not in old["labels"]]

    clauses = []
    if old_labels:
        clauses.append("REMOVE r" + "".join(":" + ident(label) for label in old_labels))
    if new_labels:
        clauses.append("SET r" + "".join(":" + ident(label) for label in new_labels))
    clauses.append(
        "SET r.type = $new_type" + "".join(", " + assignment for assignment in sets)
    )
    if removes:
        clauses.append("SET " + ", ".join(f"{name} = null" for name in removes))
    # (what is changed no longer has the old label, so a next call finds the next)
    ids = await wrapper_ids(tx, model, old_label, primary, "", limit)
    if not ids:
        return 0
    await move_wrapper_values(tx, change, state, field, ids)
    rows = await run(
        tx,
        f"""
        MATCH (r:{old_label}) WHERE r.id IN $ids
        {" ".join(clauses)}
        RETURN count(r) AS done, collect(DISTINCT r.head_node_id) AS heads
        """,
        ids=ids,
        new_type=change.new_wrapper,
        **params,
    )
    if not rows:
        return 0
    # (the path of what the wrapper holds has its class in it)
    await recompute_contexts(tx, [h for h in rows[0]["heads"] if h], state)
    return rows[0]["done"]


async def move_wrapper_values(
    tx: Transaction, change: c.ChangeWrapper, state: dict, field: dict, ids: list[str]
) -> None:
    """The values of the edge models of the relations through the wrappers `ids` that one wrapper for another puts in
    another place (`edge_models_held_at`): from the edges into the wrapper to its edges to what it holds
    (`ViaEdge[Identification[Person], Certainty]` to `Attested[ViaEdge[Person, Certainty]]`), or back; those of the
    fields the edge model at the new place has (`not_carried`). The old place then keeps only what its edge model now
    has. A wrapper that holds several with different values cannot give them to its one edge, and is refused, before
    anything is changed, rather than one chosen"""
    held_forward, held_reverse = edge_pairs(
        field_of(state, change.old_wrapper, "target")
    )[0]
    was_outer, was_inner = edge_models_held_at(
        field["options"], state, change.old_wrapper, "target"
    )
    now_outer, now_inner = edge_models_held_at(
        change.options, state, change.new_wrapper, "target"
    )
    pairs = edge_pairs(field)
    model = ident(change.model)
    into = [
        (
            f"(s:{model})-[e:{ident(forward)}]->(r)",
            f"(r)-[e:{ident(reverse)}]->(s:{model})",
        )
        for forward, reverse in pairs
    ]
    held = (
        f"(r)-[e:{ident(held_forward)}]->(p)",
        f"(p)-[e:{ident(held_reverse)}]->(r)",
    )

    def moved(was: list[str], now: list[str]) -> list[str]:
        kept = edge_model_fields(state, now)
        return [name for name in edge_model_fields(state, was) if name in kept]

    def assignments(names: list[str], source: str, now: list[str]) -> str:
        # (and which edge model the edges are of now, where it is one; and the offsets beside the values, where there
        # are any)
        made = [f"e.{ident(n)} = {source}.{ident(n)}" for n in names]
        if len(now) == 1:
            made.append(f"e.{EDGE_MODEL} = $edge_model")
        if not made:
            return ""
        return f"SET {', '.join(made)}" + "".join(
            offsets_copied(f"{source}.{beside(n)}", f"e.{beside(n)}") for n in names
        )

    if was_outer and now_inner and not was_inner:
        made = assignments(moved(was_outer, now_inner), "o", now_inner)
        forward = ident(pairs[0][0])
        for pattern in held if made else ():
            await run(
                tx,
                f"""
                MATCH (s:{model})-[o:{forward}]->(r) WHERE r.id IN $ids AND NOT coalesce(o.reverse, false)
                MATCH {pattern}
                {made}
                """,
                ids=ids,
                edge_model=now_inner[0],
            )
    if was_inner and now_outer and not was_outer:
        names = moved(was_inner, now_outer)
        values = (
            "{"
            + ", ".join(
                f"{ident(n)}: t.{ident(n)}, {beside(n)}: t.{beside(n)}" for n in names
            )
            + "}"
        )
        differing = await run(
            tx,
            f"""
            MATCH (s:{model})-[e:{ident(pairs[0][0])}]->(r:{ident(change.old_wrapper)})
            WHERE NOT coalesce(e.reverse, false)
            MATCH (r)-[t:{ident(held_forward)}]->()
            WITH r, collect(DISTINCT {values}) AS found WHERE size(found) > 1
            RETURN count(r) AS differing
            """,
        )
        if differing and differing[0]["differing"]:
            raise PanglossMigrationNotSupported(
                f"{change.describe()}: {differing[0]['differing']} of them hold what has different values of "
                f"{', '.join(was_inner)}, which cannot all be on the one edge into a {change.new_wrapper}: write it "
                "by hand"
            )
        made = assignments(names, "t", now_outer)
        for pattern in (p for pair in into for p in pair) if made else ():
            await run(
                tx,
                f"""
                MATCH {pattern} WHERE r.id IN $ids
                MATCH (r)-[t:{ident(held_forward)}]->()
                WITH e, head(collect(t)) AS t
                {made}
                """,
                ids=ids,
                edge_model=now_outer[0],
            )
    # (what the old place keeps: the fields its edge model now has, which is none where it has none)
    for was, now, patterns in (
        (was_outer, now_outer, [p for pair in into for p in pair]),
        (was_inner, now_inner, list(held)),
    ):
        dropped = not_carried(state, was, now)
        made = [f"e.{ident(name)} = null" for name in dropped]
        if was and not now:
            made.append(f"e.{EDGE_MODEL} = null")
        for pattern in patterns if made else ():
            await run(
                tx,
                f"MATCH {pattern} WHERE r.id IN $ids SET {', '.join(made)}"
                + offsets_off("e", dropped),
                ids=ids,
            )


async def literals_to_embedded(
    tx: Transaction, change: c.LiteralsToEmbedded, state: dict, limit: int | None = None
) -> int:
    """A node of the embedded object on each node that has the fields, with the values moved
    into it: on all of them, or on `limit` (those done no longer have the values). Returns how many."""
    embedded_name = change.embedded_type or change.embedded_model
    embedded = model_of(state, embedded_name)
    own = {f["name"]: f for f in embedded["fields"]}
    required_elsewhere = [
        n
        for n, f in own.items()
        if n not in change.fields
        and not f.get("nullable")
        and f["kind"] in ("literal", "list")
    ]
    defaults = change.defaults or {}
    missing = [n for n in required_elsewhere if n not in defaults]
    if missing:
        raise PanglossMigrationAnswerNeeded(
            f"{change.describe()}: values for {', '.join(missing)} of {embedded_name} (`defaults`)"
        )
    forward, reverse = edge_pairs(change.definition)[0]
    labels = "".join(
        ":" + ident(label) for label in [*embedded["labels"], "PGIndexableNode"]
    )
    model = ident(change.model)
    holds = " OR ".join(f"s.{ident(f)} IS NOT NULL" for f in change.fields) or "true"
    params: dict[str, Any] = {}
    extra = []
    for name, value in defaults.items():
        if name in own:
            extra.append(
                f"{ident(name)}: "
                + literal_expression(
                    value,
                    field_descriptor(own[name]),
                    params,
                    f"default_{name}",
                    state["enums"],
                )
            )
            offsets = offset_expression(
                value, field_descriptor(own[name]), params, f"default_{name}"
            )
            if offsets != "null":
                extra.append(f"{beside(name)}: {offsets}")

    # (each with the offsets beside it, if it has any)
    properties = [
        f"{ident(f)}: s.{ident(f)}, {beside(f)}: s.{beside(f)}" for f in change.fields
    ] + extra
    tail = ", " + ", ".join(properties) if properties else ""
    removes = taken_off("s", change.fields)
    window = f"WITH s LIMIT {int(limit)}" if limit else ""
    match = f"""
        MATCH (s:{model})
        WHERE ({holds}) AND NOT (s)-[:{ident(forward)}]->(:Embedded)
        {window}
    """
    count = (await run(tx, match + " RETURN count(*) AS count"))[0]["count"]
    if not count:
        return 0
    ids = [str(uuid.uuid7()) for _ in range(count)]
    heads = await run(
        tx,
        f"""
        {match}
        WITH collect(s) AS owners
        UNWIND range(0, size(owners) - 1) AS i
        WITH owners[i] AS s, $ids[i] AS new_id
        {migration_dialect().inserted_node_meta}
        CREATE (e{labels} {{
            id: new_id,
            type: $embedded_type,
            head_node_id: coalesce(s.head_node_id, s.id),
            head_node_type: coalesce(s.head_node_type, s.type),
            {migration_dialect().new_meta_properties()}{tail}
        }})
        CREATE (s)-[:{ident(forward)} {{{POSITION}: 0}}]->(e)
        CREATE (e)-[:{ident(reverse)} {{reverse: true}}]->(s)
        {removes}
        RETURN DISTINCT coalesce(s.head_node_id, s.id) AS head
        """,
        ids=ids,
        embedded_type=embedded_name,
        **params,
    )
    # (the new node has its place: a path of its own)
    await recompute_contexts(tx, [row["head"] for row in heads], state)
    return count


async def embedded_to_literals(
    tx: Transaction, change: c.EmbeddedToLiterals, state: dict, limit: int | None = None
) -> int:
    """The values of the embedded objects copied onto the nodes that have them, and the objects
    deleted: all of them, or `limit` (those done are no longer there). Returns how many."""
    field = field_of(state, change.model, change.name)
    forward, reverse = edge_pairs(field)[0]
    model = ident(change.model)
    moves = ", ".join(f"s.{ident(f)} = e.{ident(f)}" for f in change.fields) + "".join(
        offsets_copied(f"e.{beside(f)}", f"s.{beside(f)}") for f in change.fields
    )
    if limit is None:
        await run(
            tx,
            f"""
            MATCH (s:{model})-[x:{ident(forward)}]->(e) WHERE NOT coalesce(x.reverse, false)
            SET {moves}
            """,
        )
        await delete_relation(tx, change.model, field)
        return 0
    rows = await run(
        tx,
        f"""
        MATCH (s:{model})-[x:{ident(forward)}]->(e) WHERE NOT coalesce(x.reverse, false)
        WITH s, e LIMIT {int(limit)}
        SET {moves}
        RETURN collect(e.id) AS ids
        """,
    )
    ids = rows[0]["ids"] if rows else []
    if ids:
        await run(
            tx,
            f"""
            MATCH (e) WHERE e.id IN $ids
            OPTIONAL MATCH (e){migration_dialect().owned("owned")}(d)
            WITH collect(DISTINCT e) + collect(DISTINCT d) AS owned
            UNWIND [x IN owned WHERE x IS NOT NULL] AS o
            DETACH DELETE o
            """,
            ids=ids,
        )
    if ids:
        return len(ids)
    # (the objects are all gone: what is left of the relation, the edges, goes with the last call)
    await delete_relation(tx, change.model, field)
    return 0


# ---------------------------------------------------------------------------
# The classes a node fulfils (`Fulfils`)
# ---------------------------------------------------------------------------


def fulfils_condition(entry: dict) -> str:
    """A Cypher condition that is true of a node `n` that has everything a fulfilled class needs"""
    parts = []
    for need in entry["needs"]:
        if need.get("never"):
            return "false"
        if "property" in need:
            parts.append(f"n.{ident(need['property'])} IS NOT NULL")
        else:
            parts.append(f"EXISTS {{ MATCH (n)-[:{ident(need['edge'])}]->() }}")
    return " AND ".join(parts) or "true"


async def recompute_fulfils(
    tx: Transaction, change: c.RecomputeFulfils, state: dict, limit: int | None = None
) -> int:
    """Give the nodes of the model (of exactly the model, not of its subclasses, which have their
    own change) the labels of the classes they fulfil, and take off those of the classes they do not.

    Each label is looked at by itself: a node should have it if it is one of the model's own, or if
    it fulfils a class that gives it. So a label two classes give is not taken off by one and put
    back by the other. What is done is no longer there to do, so with a `limit` a call again finds
    the next. Returns the most that any label had changed."""
    own = set(model_of(state, change.model)["labels"])
    labels = sorted(
        {
            label
            for entry in [*change.before, *change.after]
            for label in entry["labels"]
        }
        - own
    )
    window = f"WITH n LIMIT {int(limit)} " if limit else ""
    done = 0
    for label in labels:
        providers = [entry for entry in change.after if label in entry["labels"]]
        wanted = (
            " OR ".join(f"({fulfils_condition(entry)})" for entry in providers)
            or "false"
        )
        base = f"MATCH (n:{ident(change.model)}) WHERE n.type = $model"
        for query in (
            f"{base} AND NOT n:{ident(label)} AND ({wanted}) {window}SET n:{ident(label)} RETURN count(n) AS done",
            f"{base} AND n:{ident(label)} AND NOT ({wanted}) {window}REMOVE n:{ident(label)} RETURN count(n) AS done",
        ):
            rows = await run(tx, query, model=change.model)
            done = max(done, rows[0]["done"] if rows else 0)
    return done


# ---------------------------------------------------------------------------
# Indexes and constraints (outside of a transaction): the backend's (`MigrationDialect`)
# ---------------------------------------------------------------------------


async def add_index(database: Database, change: c.AddIndex, state: dict) -> None:
    await database.dialect.migrations.add_index(database, change, state)


async def remove_index(database: Database, change: c.RemoveIndex, state: dict) -> None:
    await database.dialect.migrations.remove_index(database, change, state)


async def add_constraint(
    database: Database, change: c.AddConstraint, state: dict
) -> None:
    await database.dialect.migrations.add_constraint(database, change, state)


async def remove_constraint(
    database: Database, change: c.RemoveConstraint, state: dict
) -> None:
    await database.dialect.migrations.remove_constraint(database, change, state)


# --- the values of an enum -----------------------------------------------------------------------
#
# An enum is stored as the values of its members, wherever it is: a field, a list, in a `TypedDict`
# or an annotated value (a map), or a property of an edge. Changing a value, or moving the values
# off a member, is a change to all of those.


def has_enum(descriptor: dict, enum: str) -> bool:
    """Whether a value of the type `descriptor` can have a value of `enum` in it"""
    kind = descriptor.get("type")
    if kind == "enum":
        return descriptor["enum"] == enum
    if kind == "list":
        return has_enum(descriptor["item"], enum)
    if kind == "typedDict":
        return any(has_enum(field, enum) for field in descriptor["fields"].values())
    return False


def enum_holders(state: dict, enum: str) -> list[dict]:
    """Where the values of an enum are stored: the properties of nodes (of a model's label), and the
    properties of the edges of a relation. Each is `{"label", "property", "type"}` (a node) or also
    `"edges": [forward, reverse]` (an edge). A model that has a field of a parent shares it. An annotated value is a
    `typedDict` of its value and its own fields, and a list of them a list of those."""
    holders: list[dict] = []
    models = state["models"]

    def descriptors(model: dict) -> list[tuple[str, dict]]:
        found = []
        for entry in model["fields"]:
            if entry["kind"] == "literal":
                found.append((entry["name"], entry["type"]))
            elif entry["kind"] == "list":
                found.append((entry["name"], {"type": "list", "item": entry["item"]}))
            elif entry["kind"] == "annotatedValue":
                extra = {
                    f["name"]: field_descriptor(f)
                    for f in models.get(entry.get("model"), {}).get("fields", [])
                    if f["kind"] in ("literal", "list") and f["name"] != "value"
                }
                one = {
                    "type": "typedDict",
                    "fields": {"value": entry["valueType"], **extra},
                }
                # (a list of annotated values is a list of maps, not one map)
                found.append(
                    (
                        entry["name"],
                        {"type": "list", "item": one} if entry.get("many") else one,
                    )
                )
        return found

    for name, model in models.items():
        if model["kind"] in ("EdgeModel", "AnnotatedValue"):
            continue
        parents = set(model.get("labels", [])) - {name}
        for prop, descriptor in descriptors(model):
            if not has_enum(descriptor, enum):
                continue
            inherited = any(
                parent in models and (prop, descriptor) in descriptors(models[parent])
                for parent in parents
            )
            if not inherited:
                holders.append({"label": name, "property": prop, "type": descriptor})
        for entry in model["fields"]:
            if entry["kind"] not in ("relation", "embedded"):
                continue
            edge_models = {
                o.get("edgeModel")
                for o in entry.get("options", [])
                if o.get("edgeModel")
            }
            for edge_model in edge_models:
                for prop, descriptor in descriptors(
                    models.get(edge_model, {"fields": []})
                ):
                    if not has_enum(descriptor, enum):
                        continue
                    pairs = edge_pairs(entry)
                    holders.append(
                        {
                            "label": name,
                            "property": prop,
                            "type": descriptor,
                            "edges": [[forward, reverse] for forward, reverse in pairs],
                        }
                    )
    return holders


def enum_value_in(ref: str, keys: str) -> str:
    """A condition: the stored value `ref` is one of the parameter `keys`, by its value (a float is not matched by its
    text, which each database writes otherwise than Python: Memgraph `1` for `1.0`, Neo4j `1.0E20` for `1e+20`)"""
    return f"{ref} IN ${keys}"


def enum_value_changed(ref: str, values: str) -> str:
    """An expression: the stored value `ref` as the parameter `values`, a list of pairs `[old, new]`, changes it (as it
    is if no pair has it), by its value"""
    return f"coalesce(head([pg_e IN ${values} WHERE pg_e[0] = {ref} | pg_e[1]]), {ref})"


def kept_as_text(descriptor: dict, enum: str) -> bool:
    """Whether the backend keeps a part of a value of the type `descriptor` that holds a value of `enum` as text (Neo4j
    keeps a list of maps, of `TypedDict`s or annotated values, as JSON text), which Cypher cannot change a part of:
    the values of such a property are rewritten in Python, a page at a time (`rewrite_enum_in_text`)"""

    def has_text(described: dict) -> bool:
        kind = described.get("type")
        if kind == "list":
            item = described["item"]
            if item.get("type") == "typedDict" and has_enum(item, enum):
                return True
            return has_text(item)
        if kind == "typedDict":
            return any(has_text(field) for field in described["fields"].values())
        return False

    if not has_text(descriptor):
        return False
    # (the backend's own way of writing such a list: only then is the database's dialect asked)
    probe = dialect().encode_properties({"p": [{"v": 0}]}, node=False)
    return any(key.endswith("#json") for key in probe)


def enum_rewritten(
    value: Any, descriptor: dict, enum: str, mapping: dict
) -> tuple[Any, bool]:
    """`value` (of the type `descriptor`, as read) with the values of `enum` that are keys of `mapping` changed to what
    it gives (by value, as `enum_value_changed`), and whether it had any"""
    if value is None:
        return value, False
    kind = descriptor.get("type")
    if kind == "enum":
        if descriptor["enum"] != enum or isinstance(value, bool):
            return value, False
        for old, new in mapping.items():
            if value == old and not isinstance(old, bool):
                return new, True
        return value, False
    if kind == "list" and isinstance(value, list):
        items = [enum_rewritten(v, descriptor["item"], enum, mapping) for v in value]
        return [item for item, _ in items], any(had for _, had in items)
    if kind == "typedDict" and isinstance(value, dict):
        changed = {
            name: enum_rewritten(value[name], field, enum, mapping)
            for name, field in descriptor["fields"].items()
            if name in value
        }
        return (
            {**value, **{name: item for name, (item, _) in changed.items()}},
            any(had for _, had in changed.values()),
        )
    return value, False


async def rewrite_enum_in_text(
    tx: Transaction,
    holder: dict,
    enum: str,
    mapping: dict[Any, Any],
    limit: int | None,
    write: bool,
) -> int:
    """The values of a holder (`enum_holders`) that the backend keeps as text (`kept_as_text`) with the values of `enum`
    changed as `mapping` says, read and written a page at a time in the order of the database's ids: how many nodes (or
    edges) have one to change (at most `limit`), changed unless not `write`. What is written is what the backend
    writes of the value (`Dialect.encode_properties`), and only for those that change"""
    name, descriptor = holder["property"], holder["type"]
    # (a list is one property, which has to be there; a `TypedDict` is kept flat, a property for each of its fields)
    there = "true"
    if descriptor.get("type") == "list":
        key = next(iter(dialect().encode_properties({name: [{}]}, node=False)))
        if not STORED_NAME.match(key):
            raise PanglossMigrationError(f"'{key}' cannot be used as a name in a query")
        there = "{var}.`" + key + "` IS NOT NULL"
    label = ident(holder["label"])
    matches: list[tuple[str, str]] = []
    if "edges" in holder:
        forward = [pair[0] for pair in holder["edges"]]
        reverse = [pair[1] for pair in holder["edges"]]
        matches = [
            (f"MATCH (n:{label})-[e]->() WHERE type(e) IN {forward!r}", "e"),
            (f"MATCH ()-[e]->(n:{label}) WHERE type(e) IN {reverse!r}", "e"),
        ]
    else:
        matches = [(f"MATCH (n:{label}) WHERE true", "n")]
    # (in batches, each call goes on from where the one before stopped: the place is kept in the database, written in
    # the transaction of the batch, so a batch tried again starts from the place the last one that was made left)
    batched = limit is not None and write
    done = 0
    for place, (match, var) in enumerate(matches):
        tie = dialect().tie_break(var)
        cursor = text_cursor_key(holder, enum, mapping, place)
        after: Any = await read_text_cursor(tx, cursor) if batched else None
        found = 0
        finished = False
        while limit is None or found < limit:
            rows = await read_decoded(
                tx,
                f"{match} AND {there.format(var=var)} AND ($_after IS NULL OR {tie} > $_after) "
                f"WITH {var} ORDER BY {tie} LIMIT $_size RETURN {tie} AS key, properties({var}) AS properties",
                _after=after,
                _size=ANNOTATED_PAGE,
            )
            TEXT_ROWS_READ[0] += len(rows)
            written = []
            stopped = False
            for row in rows:
                before = row["properties"].get(name)
                after_value, had = enum_rewritten(before, descriptor, enum, mapping)
                if had:
                    if limit is not None and found >= limit:
                        stopped = True
                        break
                    found += 1
                    old = dialect().encode_properties({name: before}, node=False)
                    new = dialect().encode_properties({name: after_value}, node=False)
                    gone = {prop: None for prop in old if prop not in new}
                    written.append({"key": row["key"], "props": {**gone, **new}})
                after = row["key"]
            if write and written:
                await run(
                    tx,
                    f"UNWIND $_rows AS row MATCH {'()-[e]->()' if var == 'e' else '(n)'} "
                    f"WHERE {tie} = row.key SET {var} += row.props",
                    _rows=written,
                )
            if not stopped and len(rows) < ANNOTATED_PAGE:
                finished = True
                break
        if batched:
            await write_text_cursor(tx, cursor, None if finished else after)
        done = max(done, found)
    return done


# Rows read by `rewrite_enum_in_text`, for a test that a rewrite in batches reads each row about once
TEXT_ROWS_READ = [0]
CURSOR_LABEL = "PGMigrationCursor"


def text_cursor_key(holder: dict, enum: str, mapping: dict, place: int) -> str:
    """The name of the place a rewrite in batches of a holder has reached (`rewrite_enum_in_text`)"""
    import hashlib

    said = repr(
        (
            holder["label"],
            holder["property"],
            holder.get("edges"),
            enum,
            sorted(mapping.items(), key=repr),
            place,
        )
    )
    return hashlib.sha256(said.encode()).hexdigest()


async def read_text_cursor(tx: Transaction, key: str) -> Any:
    rows = await run(
        tx, f"MATCH (c:{CURSOR_LABEL} {{key: $key}}) RETURN c.after AS after", key=key
    )
    return rows[0]["after"] if rows else None


async def write_text_cursor(tx: Transaction, key: str, after: Any) -> None:
    """Keep the place reached, or (None: the holder is done) forget it"""
    if after is None:
        await run(tx, f"MATCH (c:{CURSOR_LABEL} {{key: $key}}) DELETE c", key=key)
    else:
        await run(
            tx,
            f"MERGE (c:{CURSOR_LABEL} {{key: $key}}) SET c.after = $after",
            key=key,
            after=after,
        )


async def rewrite_enum_values(
    tx: Transaction,
    state: dict,
    enum: str,
    mapping: dict[Any, Any],
    refuse: Callable[[str, int], None] | None = None,
    limit: int | None = None,
) -> int:
    """Change the stored values of `enum` that are keys of `mapping` (the values themselves) to what it
    gives, everywhere they are. `refuse(where, count)` is called, before anything is changed, for
    each place that has any: it may raise. With a `limit`, that many at most of each place (what is
    changed no longer has the old value, so a next call finds the next). Returns the most that any
    place had changed."""
    window = f"WITH {{v}} LIMIT {int(limit)} " if limit else ""
    keys = list(mapping)
    pairs = [[old, new] for old, new in mapping.items()]
    holders = enum_holders(state, enum)
    queries: list[tuple[str, str, str]] = []  # (where, count query, change query)
    # (what the backend keeps as text: rewritten in Python, `rewrite_enum_in_text`)
    in_text = [holder for holder in holders if kept_as_text(holder["type"], enum)]
    formats = migration_dialect()
    for holder in holders:
        if holder in in_text:
            continue
        label, prop, descriptor = (
            ident(holder["label"]),
            ident(holder["property"]),
            holder["type"],
        )
        if "edges" not in holder:
            test = formats.enum_test("n", holder["property"], descriptor, enum, "keys")
            new = ", ".join(
                f"{target} = {expression}"
                for target, expression in formats.enum_rewrite(
                    "n", holder["property"], descriptor, enum, "values"
                )
            )
            where = f"{holder['label']}.{holder['property']}"
            queries.append(
                (
                    where,
                    f"MATCH (n:{label}) WHERE {test} RETURN count(n) AS count",
                    f"MATCH (n:{label}) WHERE {test} {window.format(v='n')}SET {new} RETURN count(n) AS done",
                )
            )
        else:
            test = formats.enum_test("e", holder["property"], descriptor, enum, "keys")
            new = ", ".join(
                f"{target} = {expression}"
                for target, expression in formats.enum_rewrite(
                    "e", holder["property"], descriptor, enum, "values"
                )
            )
            forward = [pair[0] for pair in holder["edges"]]
            reverse = [pair[1] for pair in holder["edges"]]
            where = f"the edges of {holder['label']}.{holder['edges'][0][0]} ({prop})"
            queries.append(
                (
                    where,
                    f"MATCH (n:{label})-[e]->() WHERE type(e) IN {forward!r} AND {test} RETURN count(e) AS count",
                    f"MATCH (n:{label})-[e]->() WHERE type(e) IN {forward!r} AND {test} {window.format(v='e')}SET {new} RETURN count(e) AS done",
                )
            )
            queries.append(
                (
                    where,
                    f"MATCH ()-[e]->(n:{label}) WHERE type(e) IN {reverse!r} AND {test} RETURN count(e) AS count",
                    f"MATCH ()-[e]->(n:{label}) WHERE type(e) IN {reverse!r} AND {test} {window.format(v='e')}SET {new} RETURN count(e) AS done",
                )
            )
    if refuse is not None:
        for where, count_query, _ in queries:
            count = (await run(tx, count_query, keys=keys, values=pairs))[0]["count"]
            if count:
                refuse(where, count)
        for holder in in_text:
            count = await rewrite_enum_in_text(
                tx, holder, enum, mapping, None, write=False
            )
            if count:
                refuse(text_holder_name(holder), count)
    done = 0
    for _, _, change_query in queries:
        rows = await run(tx, change_query, keys=keys, values=pairs)
        done = max(done, rows[0]["done"] if rows else 0)
    for holder in in_text:
        done = max(
            done,
            await rewrite_enum_in_text(tx, holder, enum, mapping, limit, write=True),
        )
    return done


def text_holder_name(holder: dict) -> str:
    """How a holder is named to the user, as `rewrite_enum_values` names the others"""
    if "edges" in holder:
        return f"the edges of {holder['label']}.{holder['edges'][0][0]} ({holder['property']})"
    return f"{holder['label']}.{holder['property']}"


def member_of(state: dict, enum: str, name: str) -> dict:
    for member in state["enums"].get(enum, {}).get("members", []):
        if member["name"] == name:
            return member
    raise PanglossMigrationError(f"There is no member {enum}.{name} at this point")


async def alter_enum_member_value(
    tx: Transaction,
    change: c.AlterEnumMemberValue,
    state: dict,
    limit: int | None = None,
) -> int:
    """The data that has the old value of a member is given the new (`limit` at a time at most)"""
    if change.old == change.new:
        return 0
    return await rewrite_enum_values(
        tx, state, change.enum, {change.old: change.new}, limit=limit
    )


async def remove_enum_member(
    tx: Transaction, change: c.RemoveEnumMember, state: dict, limit: int | None = None
) -> int:
    """Move the values off a member, to those of the member that `replacement` names (`limit` at
    a time at most)"""
    removed = member_of(state, change.enum, change.member)["value"]
    if change.replacement is None:

        def refuse(where: str, count: int) -> None:
            raise PanglossMigrationAnswerNeeded(
                f"{count} {where} have {change.enum}.{change.member}: say which member to give them "
                f"(`replacement`)"
            )

        # (nothing is changed if there are none: so a call again finds none)
        await rewrite_enum_values(tx, state, change.enum, {removed: removed}, refuse)
        return 0
    replacement = member_of(state, change.enum, change.replacement)["value"]
    return await rewrite_enum_values(
        tx, state, change.enum, {removed: replacement}, limit=limit
    )


# ---------------------------------------------------------------------------
# Choosing
# ---------------------------------------------------------------------------


async def nothing(tx: Any, change: c.Change, state: dict) -> None:
    """Changes that are of the models, and not of the data"""


async def run_cypher(tx: Transaction, change: c.RunCypher, state: dict) -> None:
    """Run the query, unless it is for another backend (its version for this one is next to it: `check_dialects`)"""
    if change.dialect is not None and change.dialect != dialect().name:
        return
    await run_with(tx, change.query, change.parameters)


async def run_python(tx: Transaction, change: c.RunPython, state: dict) -> None:
    try:
        function = change.resolve()
    except (ImportError, AttributeError, ValueError) as error:
        raise PanglossMigrationError(
            f"Cannot find {change.function}: {error}"
        ) from error
    result = function(tx, copy.deepcopy(state))
    if inspect.isawaitable(result):
        await result


def manual(why: str) -> Callable[[Transaction, Any, dict], Awaitable[None]]:
    async def refuse(tx: Transaction, change: c.Change, state: dict) -> None:
        raise PanglossMigrationNotSupported(f"{change.describe()}: {why}")

    return refuse


DATA_HANDLERS: dict[type, Callable[[Transaction, Any, dict], Awaitable[None]]] = {  # ty: ignore[invalid-assignment]
    c.CreateModel: nothing,
    c.DeleteModel: delete_model,
    c.RenameModel: rename_model,
    c.AlterModelLabels: alter_model_labels,
    c.AlterModelOption: nothing,
    c.AlterModelKind: manual("the kind of a model cannot be changed"),
    c.AddField: add_field,
    c.RemoveField: remove_field,
    c.RenameField: rename_field_data,
    c.ChangeFieldKind: manual("the kind of a field cannot be changed"),
    c.AlterLiteralType: alter_literal_type,
    c.AlterListItemType: alter_list_item_type,
    c.AlterNullability: alter_nullability,
    c.LiteralToAnnotatedValue: literal_to_annotated,
    c.AnnotatedValueToLiteral: annotated_to_literal,
    c.AlterAnnotatedValue: alter_annotated_value,
    c.AlterEmbedded: alter_embedded,
    c.AlterRelationTarget: alter_relation_target,
    c.AlterCardinality: alter_cardinality,
    c.AlterReverseName: alter_reverse_name,
    c.AlterParentFields: alter_parent_fields,
    c.AlterEdgeModel: alter_edge_model,
    c.WrapRelation: wrap_relation,
    c.UnwrapRelation: unwrap_relation,
    c.ChangeWrapper: change_wrapper,
    c.LiteralsToEmbedded: literals_to_embedded,
    c.EmbeddedToLiterals: embedded_to_literals,
    c.RemoveEnumMember: remove_enum_member,
    c.AlterEnumMemberValue: alter_enum_member_value,
    c.RecomputeFulfils: recompute_fulfils,
    c.RecordEdgeModels: record_all_edge_models,
    c.CreateEnum: nothing,
    c.AddEnumMember: nothing,
    c.RenameEnumMember: nothing,
    c.RenameEnum: nothing,
    c.RemoveEnum: nothing,
    c.RunCypher: run_cypher,
    c.RunPython: run_python,
    c.StateOnly: nothing,
}

DDL_HANDLERS: dict[type, Callable[[Database, Any, dict], Awaitable[None]]] = {
    c.AddIndex: add_index,
    c.RemoveIndex: remove_index,
    c.AddConstraint: add_constraint,
    c.RemoveConstraint: remove_constraint,
}


WINDOWED_HANDLERS: dict[type, Callable[..., Awaitable[list[str] | None]]] = {
    c.AddField: add_field,
    c.RemoveField: remove_field,
    c.RenameField: rename_field_data,
    c.AlterNullability: alter_nullability,
    c.AlterLiteralType: alter_literal_type,
    c.AlterListItemType: alter_list_item_type,
    c.LiteralToAnnotatedValue: literal_to_annotated,
    c.AnnotatedValueToLiteral: annotated_to_literal,
    c.AlterAnnotatedValue: alter_annotated_value,
    c.AlterModelLabels: alter_model_labels,
}


def batch_kind(change: c.Change, state: dict) -> str | None:
    """How a change can be made in batches, so that a large one is not a single transaction that
    cannot be resumed: `"window"` (the nodes in the order of their ids, a number at a time),
    `"wrap"` (the relations not yet wrapped, a number at a time), `"edges"` (whatever is left to do,
    found by what is no longer there once it is done, a number at a time: edges to rename or delete,
    wrappers to take off, values to change, nodes to relabel or delete), or None (it is made at once).
    `state` is the snapshot before it."""
    if isinstance(change, c.WrapRelation):
        if change.wrapper_kind == "reifiedRelation":
            return "wrap"
        return "edges" if change.wrapper_kind == "semanticSpace" else None
    if isinstance(change, c.UnwrapRelation):
        return (
            "edges"
            if change.wrapper_kind in ("reifiedRelation", "semanticSpace")
            else None
        )
    if isinstance(change, c.ChangeWrapper):
        return "edges" if change.wrapper_kind == "reifiedRelation" else None
    if isinstance(
        change,
        (
            c.LiteralsToEmbedded,
            c.EmbeddedToLiterals,
            c.RenameModel,
            c.DeleteModel,
            c.AlterReverseName,
            c.AlterEnumMemberValue,
            c.RemoveEnumMember,
            c.RecomputeFulfils,
            c.AlterCardinality,
            c.AlterRelationTarget,
            c.AlterEmbedded,
            c.AlterParentFields,
            c.AlterEdgeModel,
            c.RecordEdgeModels,
        ),
    ):
        return "edges"
    if isinstance(change, (c.AddField, c.RemoveField, c.RenameField)) and is_edge_model(
        state, change.model
    ):
        # (its fields are on edges: those left to do are found by what is no longer there once done)
        if isinstance(change, c.AddField):
            field = change.definition
            needed = field["kind"] in SCALAR_PROPERTY_KINDS and change.needs_value
            return "edges" if needed else None
        return "edges"
    if isinstance(change, c.AlterNullability) and is_edge_model(state, change.model):
        # (a value given where there is none: those done no longer match)
        return None if change.nullable else "edges"
    if isinstance(
        change, (c.LiteralToAnnotatedValue, c.AnnotatedValueToLiteral)
    ) and is_edge_model(state, change.model):
        return None  # (refused: an edge model has no annotated value)
    if isinstance(change, c.RenameField):
        field = field_of(state, change.model, change.old)
        return "window" if field["kind"] in SCALAR_PROPERTY_KINDS else "edges"
    if type(change) not in WINDOWED_HANDLERS:
        return None
    if isinstance(change, c.RemoveField):
        if change.absorbed:
            return None
        field = field_of(state, change.model, change.name)
        return "window" if field["kind"] in SCALAR_PROPERTY_KINDS else "edges"
    if isinstance(change, c.AddField):
        field = change.definition
        if field["kind"] == "embedded" and not change.from_narrowing:
            return "edges"
        scalar = field["kind"] in SCALAR_PROPERTY_KINDS
        return (
            "window"
            if scalar and change.needs_value and not change.from_narrowing
            else None
        )
    if isinstance(change, c.AlterNullability):
        if change.nullable:
            return None
        field = field_of(state, change.model, change.name)
        return None if field["kind"] in ("relation", "embedded") else "window"
    return "window"


async def apply_window(
    tx: Transaction, change: c.Change, state: dict, window: Window
) -> list[str]:
    """One batch of a change that `batch_kind` calls a window: the ids of the nodes it was for"""
    return await WINDOWED_HANDLERS[type(change)](tx, change, state, window) or []


def is_ddl(change: c.Change) -> bool:
    """Whether a change is to the database itself (an index, a constraint), made outside a transaction"""
    return type(change) in DDL_HANDLERS


async def apply_change(tx: Transaction, change: c.Change, state: dict) -> None:
    """Make a change to the data, in a transaction, and what the backend derives from what it changed
    (`rederive`). `state` is the snapshot before the change."""
    handler = DATA_HANDLERS.get(type(change))
    if handler is None:
        raise PanglossMigrationNotSupported(
            f"{type(change).__name__} cannot be applied"
        )
    await handler(tx, change, state)
    await rederive(tx, change)


# --- what a backend derives from the properties the models write -----------------------------


def labels_written(change: c.Change) -> list[str] | None:
    """The labels of the nodes whose `label` a change may set, for a backend that keeps something derived from it
    (Memgraph's `label_folded`, which its text index is on): `[]` for none, None for any node (a query or a function
    written by hand, that does not say what it `affects`)"""
    if isinstance(change, (c.RunCypher, c.RunPython)):
        return list(change.affects) if change.affects is not None else None
    if isinstance(change, (c.LiteralsToEmbedded, c.EmbeddedToLiterals)):
        return [change.model, change.embedded_model] if "label" in change.fields else []
    if isinstance(change, c.RenameField):
        return [change.model] if "label" in (change.old, change.new) else []
    if isinstance(
        change,
        (
            c.AddField,
            c.RemoveField,
            c.AlterNullability,
            c.AlterLiteralType,
            c.LiteralToAnnotatedValue,
            c.AnnotatedValueToLiteral,
        ),
    ):
        return [change.model] if change.name == "label" else []
    return []


async def rederive(tx: Transaction, change: c.Change) -> None:
    """Write again what the backend derives from a `label` that the change may have set (`labels_written`), for
    the nodes where it is out of date"""
    labels = labels_written(change)
    if labels is None or labels:
        await migration_dialect().rederive(tx, labels)


async def run_ddl(database: Database, change: c.Change, state: dict) -> None:
    """Make a change to the database itself. Not in a transaction; and safe to repeat."""
    await DDL_HANDLERS[type(change)](database, change, state)
