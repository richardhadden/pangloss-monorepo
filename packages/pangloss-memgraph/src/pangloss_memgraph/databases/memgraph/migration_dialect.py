"""Memgraph's answers where the backends differ in a migration (`pangloss_cypher.dialect.MigrationDialect`).

Memgraph keeps a map as a property (`meta`, an annotated value, a `TypedDict`), so a part of one is `n.meta.created_by`;
it walks with `-[*BFS ...]->`; it keeps `label_folded` beside every `label` (`folding`), which a migration that changes
labels in Cypher writes again (`rederive`); and its indexes and constraints are made with its own statements, outside a
transaction."""

from typing import Any

import neo4j
from pangloss_cypher.migrations.operations import (
    enum_value_changed,
    enum_value_in,
    ident,
    map_key,
)
from pangloss_cypher import Transaction
from pangloss_cypher import folded_label as folding
from pangloss_models import PanglossMigrationError, literals
from pangloss_models.migrations import changes as c


INSERTED_NODE_META = """
    OPTIONAL MATCH (s)<-[:is_creation_of]-(creation:PGCreation)-[:created_by]->(creator:PGUser)
    WITH *, coalesce(s.meta, {
        created_by: creator.username, created_when: creation.created_when,
        updated_by: creator.username, updated_when: creation.created_when}) AS base_meta
    WITH *, {
        created_by: base_meta.created_by, created_when: base_meta.created_when,
        updated_by: base_meta.updated_by, updated_when: base_meta.updated_when} AS new_meta
"""


async def run_statement(database: Any, statement: str) -> list[dict[str, Any]]:
    from pangloss_memgraph.databases.memgraph.initialise_database import (
        run_statement,
    )

    return await run_statement(
        database.driver, database.settings.DATABASE.DATABASE_NAME, statement
    )


def constraint_exists(rows: list[dict], entry: dict) -> bool:
    return any(
        row["constraint type"] == "unique"
        and row["label"] == entry["label"]
        and row["properties"] == entry["properties"]
        for row in rows
    )


def unique_statement(verb: str, entry: dict) -> str:
    label = ident(entry["label"])
    properties = ", ".join(f"n.{ident(p)}" for p in entry["properties"])
    return f"{verb} CONSTRAINT ON (n:{label}) ASSERT {properties} IS UNIQUE"


def holds_enum(
    ref: str, descriptor: dict, enum: str, keys: str, depth: int = 0
) -> str | None:
    """A Cypher condition that is true when the value `ref` (of the type `descriptor`) has in it a
    value of `enum` that is one of the `$keys` (by value: `enum_value_in`); None if the type has no such enum"""
    kind = descriptor.get("type")
    if kind == "enum":
        return enum_value_in(ref, keys) if descriptor["enum"] == enum else None
    if kind == "list":
        inner = holds_enum(f"x{depth}", descriptor["item"], enum, keys, depth + 1)
        return f"any(x{depth} IN {ref} WHERE {inner})" if inner else None
    if kind == "typedDict":
        parts = [
            holds_enum(f"{ref}.{ident(name)}", field, enum, keys, depth + 1)
            for name, field in descriptor["fields"].items()
        ]
        parts = [p for p in parts if p]
        return "(" + " OR ".join(parts) + ")" if parts else None
    return None


def rewrite_enum(
    ref: str, descriptor: dict, enum: str, values: str, depth: int = 0
) -> str | None:
    """A Cypher expression for the value `ref` with the values of `enum` that are the first of a pair of `$values`
    (pairs `[old, new]`, by value: `enum_value_changed`) changed to the second; None if the type has no such enum"""
    kind = descriptor.get("type")
    if kind == "enum":
        if descriptor["enum"] != enum:
            return None
        return enum_value_changed(ref, values)
    if kind == "list":
        inner = rewrite_enum(f"x{depth}", descriptor["item"], enum, values, depth + 1)
        return f"[x{depth} IN {ref} | {inner}]" if inner else None
    if kind == "typedDict":
        changed = {
            name: rewrite_enum(f"{ref}.{ident(name)}", field, enum, values, depth + 1)
            for name, field in descriptor["fields"].items()
        }
        changed = {
            name: expression for name, expression in changed.items() if expression
        }
        if not changed:
            return None
        # (a key that is not there is left not there)
        built = ref
        for name, expression in changed.items():
            built = (
                f"CASE WHEN {ref}.{ident(name)} IS NULL THEN {built} "
                f"ELSE map.set_key({built}, '{name}', {expression}) END"
            )
        return f"CASE WHEN {ref} IS NULL THEN null ELSE {built} END"
    return None


async def add_vector_index(database: Any, entry: dict[str, Any]) -> None:
    """Make the vector index, if one of its name is not there; refuse if one of its name is there with other settings.
    (A second `CREATE VECTOR INDEX` makes nothing and says nothing, whatever differs, and the vector indexes are not in
    `SHOW INDEX INFO`: what is there is read from `SHOW VECTOR INDEX INFO`, before and after)"""
    from pangloss_memgraph.databases.memgraph.initialise_database import (
        vector_index_rows,
        vector_index_statement,
    )

    ident(entry["name"])  # (a name a query can have)
    found = vector_index_rows(
        await run_statement(database, "SHOW VECTOR INDEX INFO"), entry
    )
    if found == "same":
        return
    if found is not None:
        raise PanglossMigrationError(
            f"Cannot make the vector index {entry['name']}: {found}"
        )
    await run_statement(database, vector_index_statement(entry))
    rows = await run_statement(database, "SHOW VECTOR INDEX INFO")
    if vector_index_rows(rows, entry) != "same":
        # (another index on the same label and property: Memgraph makes no second one)
        others = ", ".join(
            row["index_name"]
            for row in rows
            if str(row["label"]).removeprefix(":") == entry["label"]
            and row["property"] == entry["properties"][0]
        )
        raise PanglossMigrationError(
            f"The vector index {entry['name']} was not made"
            + (
                f": the database has {others} on :{entry['label']}({entry['properties'][0]}) already"
                if others
                else ""
            )
        )


class MemgraphMigrations:
    # --- walks and `meta` -----------------------------------------------------------------------------------------

    def owned(self, name: str) -> str:
        edge, end = f"{name}_edge", f"{name}_to"
        return f"-[*BFS ({edge}, {end} | NOT {end}:Entity AND NOT coalesce({edge}.reverse, false))]->"

    def meta_mentions(self, node: str, model: str) -> str:
        return f"""{node}.meta IS NOT NULL AND (
            {model} IN coalesce({node}.meta.semantic_spaces, [])
            OR any(entry IN coalesce({node}.meta.path, []) WHERE entry.type = {model}))"""

    inserted_node_meta = INSERTED_NODE_META

    def new_meta_properties(self) -> str:
        return """meta: {created_by: new_meta.created_by, created_when: new_meta.created_when,
                    updated_by: new_meta.updated_by, updated_when: new_meta.updated_when,
                    semantic_spaces: [], path: []}"""

    def meta_properties(self, meta: dict[str, Any]) -> dict[str, Any]:
        return {"meta": meta}

    # --- maps -----------------------------------------------------------------------------------------------------

    def set_map(self, node: str, name: str, entries: dict[str, str]) -> str:
        # (a key may be the offsets beside a datetime, `value#offset`: `map_key`. A map of Memgraph's keeps a key whose
        # value is null, and an offset that is none is no key: such a key is put in only when it has a value)
        plain = {k: v for k, v in entries.items() if not literals.is_offset_name(k)}
        built = "{" + ", ".join(f"{map_key(k)}: {v}" for k, v in plain.items()) + "}"
        for key, value in entries.items():
            if key not in plain:
                built = (
                    f"CASE WHEN {value} IS NULL THEN {built} "
                    f"ELSE map.set_key({built}, '{key}', {value}) END"
                )
        return f"SET {node}.{ident(name)} = {built}"

    def map_value(self, node: str, name: str, key: str) -> str:
        return f"{node}.{ident(name)}.{map_key(key)}"

    def unwrap_map(self, node: str, name: str, key: str, keys: list[str]) -> str:
        prop = f"{node}.{ident(name)}"
        return f"SET {prop} = {prop}.{map_key(key)}"

    def enum_test(
        self, node: str, name: str, descriptor: dict[str, Any], enum: str, keys: str
    ) -> str:
        test = holds_enum(f"{node}.{ident(name)}", descriptor, enum, keys)
        assert test is not None, f"{name} has no value of {enum}"
        return test

    def enum_rewrite(
        self, node: str, name: str, descriptor: dict[str, Any], enum: str, values: str
    ) -> list[tuple[str, str]]:
        ref = f"{node}.{ident(name)}"
        new = rewrite_enum(ref, descriptor, enum, values)
        return [(ref, new)] if new else []

    # --- values as text (`pangloss_cypher.migrations.conversion`) ---------------------------------------------------

    def duration_parts(self, ref: str) -> str:
        # (`day` is the whole days, `second` and `microsecond` what is left in each unit, all of its sign)
        return f"[{ref}.day * 86400 + {ref}.second, {ref}.microsecond % 1000000]"

    def float_text(self, ref: str) -> str | None:
        # (Memgraph's `toString` of a float loses digits: `0.30000000000000004` is `0.3`, `1e-300` is `0`)
        return None

    # --- the folded labels ----------------------------------------------------------------------------------------

    async def rederive(self, tx: Transaction, labels: list[str] | None) -> None:
        """The folded labels that are not the label folded are written again (`pangloss_cypher.folded_label.rederive`)"""
        await folding.rederive(tx, labels, "id", ident)

    # --- indexes and constraints ------------------------------------------------------------------------------------

    async def add_index(self, database: Any, change: c.AddIndex, state: dict) -> None:
        from pangloss_memgraph.databases.memgraph.initialise_database import (
            create_index_statement,
            index_exists,
        )

        entry = change.index
        if entry.get("kind") == "vector":
            await add_vector_index(database, entry)
            return
        label, properties = (
            ident(entry["label"]),
            ", ".join(ident(p) for p in entry["properties"]),
        )
        rows = await run_statement(database, "SHOW INDEX INFO")
        if entry.get("kind") == "text":
            name = ident(entry["name"]).strip("`")
            if not any(
                row["index type"] == f"label_text (name: {name})" for row in rows
            ):
                await run_statement(
                    database,
                    f"CREATE TEXT INDEX {ident(entry['name'])} ON :{label}({properties})",
                )
            return
        if not index_exists(rows, entry):
            await run_statement(database, create_index_statement(entry))

    async def remove_index(
        self, database: Any, change: c.RemoveIndex, state: dict
    ) -> None:
        from pangloss_memgraph.databases.memgraph.initialise_database import (
            create_index_statement,
            index_exists,
        )

        entry = change.index
        if entry.get("kind") == "vector":
            rows = await run_statement(database, "SHOW VECTOR INDEX INFO")
            if any(row["index_name"] == entry["name"] for row in rows):
                await run_statement(
                    database, f"DROP VECTOR INDEX {ident(entry['name'])}"
                )
            return
        rows = await run_statement(database, "SHOW INDEX INFO")
        if entry.get("kind") == "text":
            name = ident(entry["name"]).strip("`")
            if any(row["index type"] == f"label_text (name: {name})" for row in rows):
                await run_statement(database, f"DROP TEXT INDEX {ident(entry['name'])}")
            return
        if index_exists(rows, entry):
            await run_statement(
                database, create_index_statement(entry).replace("CREATE", "DROP", 1)
            )

    async def add_constraint(
        self, database: Any, change: c.AddConstraint, state: dict
    ) -> None:
        rows = await run_statement(database, "SHOW CONSTRAINT INFO")
        if not constraint_exists(rows, change.constraint):
            try:
                await run_statement(
                    database, unique_statement("CREATE", change.constraint)
                )
            except neo4j.exceptions.Neo4jError as error:
                raise PanglossMigrationError(
                    f"Cannot make {change.describe()}: {error.message} (the data may break it already)"
                ) from error

    async def remove_constraint(
        self, database: Any, change: c.RemoveConstraint, state: dict
    ) -> None:
        rows = await run_statement(database, "SHOW CONSTRAINT INFO")
        if constraint_exists(rows, change.constraint):
            await run_statement(database, unique_statement("DROP", change.constraint))
