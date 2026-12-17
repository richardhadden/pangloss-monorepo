"""Upgrading a stored version to the models of now.

A version is the write form as it was when it was written. The migrations since then are known
(`schema_position` says where the database was), and each change in them has a meaning for a
stored document, the same as the Cypher operation has for the database. They are applied to the
document one change at a time, in the order of the migrations, with the snapshot of the models
kept up to date (to know which fields and labels a node had at that point).

What cannot be done is reported as a `Problem`, and the document is left as far upgraded as it can
be (see `implementation_docs/history.md`, "Restore as a draft"). A problem is `blocking` unless the upgrade lost
nothing that is not in history already (a field that has gone).

The document is never changed: an upgraded copy is made.
"""

import copy
import dataclasses
import logging
from collections.abc import Iterable
from typing import Any

from pangloss_models import literals
from pangloss_models import migrations as _migrations  # noqa: F401  (imports the package)
from pangloss_models.migrations import Migration, apply_change
from pangloss_models.migrations import changes as c

# (the conversion of a value is shared with what else upgrades stored values: `pangloss_models.migrations.patterns`)
from pangloss_models.migrations.conversion import Unconvertible, convert_value
from pangloss_models.migrations.files import MigrationGraph, graph_of
from pangloss_models.migrations.diff import DIRECT_OPTION_KINDS, WRAPPER_OPTION_KINDS
from pangloss_models.migrations.history import states_around

logger = logging.getLogger("pangloss.history.upgrade")


@dataclasses.dataclass
class Problem:
    kind: str
    message: str
    path: str | None = None
    old_value: Any = None
    migration: str | None = None
    # The model and field it is about, by their names in Python (for the interface to name them as the form does)
    model: str | None = None
    field: str | None = None
    # Whether it stops the version being restored without someone's decision
    blocking: bool = True

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "kind": self.kind,
            "message": self.message,
            "blocking": self.blocking,
        }
        if self.path is not None:
            out["path"] = self.path
        if self.old_value is not None:
            out["oldValue"] = self.old_value
        if self.migration is not None:
            out["migration"] = self.migration
        if self.model is not None:
            out["model"] = self.model
        if self.field is not None:
            out["field"] = self.field
        return out


@dataclasses.dataclass
class Upgraded:
    data: Any
    problems: list[Problem]
    # The migrations that were applied to it, as `app.name`
    applied: list[str]

    @property
    def blocking(self) -> list[Problem]:
        return [p for p in self.problems if p.blocking]


class CannotFindPosition(Exception):
    pass


def migrations_after(
    graph: MigrationGraph, position: dict[str, str]
) -> tuple[list[Migration], dict[str, Any]]:
    """The migrations that came after `position` (`{app: last migration}`), in order, and the
    snapshot of the models as they were at it. Raises `CannotFindPosition` if the position is in
    the middle of a squashed migration whose originals are gone (or is not a migration at all)."""
    done: set[tuple[str, str]] = set()
    for app, name in position.items():
        key = (app, name)
        if key not in graph.migrations:
            # (a squashed migration stands in for the originals: only the last of them is a
            # position that it can be used for)
            squash = next(
                (
                    s
                    for s, originals in graph.stands_for.items()
                    if s[0] == app and key in originals
                ),
                None,
            )
            if squash is None or key != graph.stands_for[squash][-1]:
                raise CannotFindPosition(
                    f"{app}.{name} is not a migration that is there now (squashed away, or "
                    "removed): a version written then cannot be upgraded"
                )
            key = squash
        number = graph.migrations[key].number
        done |= {
            m.key
            for m in graph.migrations.values()
            if m.app == app and m.number <= number
        }
    _, _, state = states_around(graph, done)
    return [m for m in graph.order() if m.key not in done], state


def is_node(value: Any, state: dict[str, Any]) -> bool:
    return (
        isinstance(value, dict)
        and isinstance(value.get("type"), str)
        and value["type"] in state["models"]
    )


def is_reference(value: Any, state: dict[str, Any]) -> bool:
    """A reference to an entity (an entity is never part of the document it is named in)"""
    return is_node(value, state) and state["models"][value["type"]]["kind"] == "Entity"


def field_descriptor(entry: dict[str, Any]) -> dict[str, Any] | None:
    """The type of a literal or list field, as a descriptor of the snapshot"""
    if entry["kind"] == "literal":
        return entry["type"]
    if entry["kind"] == "list":
        return {"type": "list", "item": entry["item"]}
    return None


def holds_enum(descriptor: dict[str, Any], enum: str) -> bool:
    """Whether a value of the type `descriptor` can have a value of `enum` in it"""
    kind = descriptor.get("type")
    if kind == "enum":
        return descriptor.get("enum") == enum
    if kind == "list":
        return holds_enum(descriptor["item"], enum)
    if kind == "typedDict":
        return any(holds_enum(f, enum) for f in descriptor["fields"].values())
    return False


def enum_mapped(value: Any, descriptor: dict[str, Any], enum: str, swap: Any) -> Any:
    """`value` (of the type `descriptor`) with `swap` applied to each value of `enum` in it, wherever it is"""
    if value is None:
        return value
    kind = descriptor.get("type")
    if kind == "enum":
        return swap(value) if descriptor.get("enum") == enum else value
    if kind == "list" and isinstance(value, list):
        return [enum_mapped(v, descriptor["item"], enum, swap) for v in value]
    if kind == "typedDict" and isinstance(value, dict):
        return {
            key: (
                enum_mapped(item, descriptor["fields"][key], enum, swap)
                if key in descriptor["fields"]
                else item
            )
            for key, item in value.items()
        }
    return value


class Upgrader:
    def __init__(self, data: Any, state: dict[str, Any]):
        self.data = copy.deepcopy(data)
        self.state = state
        self.problems: list[Problem] = []
        self.migration: str | None = None

    # -- looking --

    def nodes(self) -> list[tuple[str, dict[str, Any]]]:
        """Every node of the document (not the entities it refers to), with its path"""
        found: list[tuple[str, dict[str, Any]]] = []

        def visit(value: Any, path: str, root: bool) -> None:
            if isinstance(value, dict):
                if is_node(value, self.state):
                    if is_reference(value, self.state) and not root:
                        return
                    found.append((path, value))
                for key, inner in value.items():
                    visit(inner, f"{path}.{key}" if path else key, False)
            elif isinstance(value, list):
                for index, inner in enumerate(value):
                    visit(inner, f"{path}[{index}]", False)

        visit(self.data, "", True)
        return found

    def nodes_of(self, model: str) -> list[tuple[str, dict[str, Any]]]:
        """The nodes that are of the model, or of a model that has it as a parent or a trait"""
        return [
            (path, node)
            for path, node in self.nodes()
            if model in self.state["models"][node["type"]]["labels"]
        ]

    def is_edge_model(self, model: str) -> bool:
        return self.state["models"].get(model, {}).get("kind") == "EdgeModel"

    def is_annotated_class(self, model: str) -> bool:
        return self.state["models"].get(model, {}).get("kind") == "AnnotatedValue"

    def annotated_values(
        self, model: str, name: str | None = None
    ) -> list[tuple[str, dict[str, Any]]]:
        """Every annotated value of the class `model` the document holds (each a map, in a field or a list of them),
        with its path; with `name`, only those of the fields of that name of the nodes of `model` instead (a field
        that holds another annotated class: `AlterAnnotatedValue`)"""
        found: list[tuple[str, dict[str, Any]]] = []
        models = self.state["models"]
        places = (
            [(path, node, name) for path, node in self.nodes_of(model)]
            if name is not None
            else [
                (path, node, entry["name"])
                for path, node in self.nodes()
                for entry in models[node["type"]]["fields"]
                if entry.get("kind") == "annotatedValue" and entry.get("model") == model
            ]
        )
        for path, node, field in places:
            value = node.get(field)
            here = self.at(path, field)
            if isinstance(value, list):
                found += [
                    (f"{here}[{index}]", item)
                    for index, item in enumerate(value)
                    if isinstance(item, dict)
                ]
            elif isinstance(value, dict):
                found.append((here, value))
        return found

    def edge_values(self) -> list[tuple[str, str, dict[str, Any]]]:
        """Every value of an edge in the document (the `edge_properties` of what a relation holds: of a reference to
        an entity too, which is not walked further), with its path and the edge model it is of. That is the edge
        model the relation's option for the value's class declares, as the write names it (`pg_edge_model`): a value
        of a class below the declared edge model is written, and stored here, as the declared one. Through a wrapper
        the option of what its parameter stands for in this use (`InRole[ViaEdge[Person, Certainty]]`), else the
        edge model the wrapper's own relation declares (`target: list[ViaEdge[T, Certainty]]`); the values of a
        `ViaEdge[InRole[Person], Certainty]` are on the wrapper"""
        found: list[tuple[str, str, dict[str, Any]]] = []
        models = self.state["models"]

        def visit(node: dict[str, Any], path: str, params: dict[str, Any]) -> None:
            for entry in models.get(node["type"], {}).get("fields", []):
                kind = entry.get("kind")
                value = node.get(entry["name"])
                if kind not in ("relation", "embedded") or value is None:
                    continue
                here = self.at(path, entry["name"])
                items = (
                    [(f"{here}[{i}]", v) for i, v in enumerate(value)]
                    if isinstance(value, list)
                    else [(here, value)]
                )
                for at, item in items:
                    if not is_node(item, self.state):
                        continue
                    if kind == "embedded":
                        visit(item, at, {})
                        continue
                    option, edge_model = self.option_of(
                        item["type"], entry.get("options") or [], params
                    )
                    values = item.get("edge_properties")
                    if edge_model is not None and isinstance(values, dict):
                        found.append((f"{at}.edge_properties", edge_model, values))
                    if not is_reference(item, self.state):
                        visit(item, at, (option or {}).get("params") or {})

        if is_node(self.data, self.state):
            visit(self.data, "", {})
        return found

    def option_of(
        self, type_name: str, options: list[dict[str, Any]], params: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, str | None]:
        """The option of a relation that a value of the class `type_name` is held by (its own class first, then its
        parents), with the edge model of its edge. A type variable's options are those its use gives (`params`)"""
        candidates: list[tuple[dict[str, Any], str | None]] = []
        for option in options:
            if option.get("kind") == "typeVar":
                parameter = params.get(option.get("name"))
                for inner in (parameter or {}).get("options") or []:
                    candidates.append((inner, option.get("edgeModel")))
            else:
                candidates.append((option, None))
        labels = self.state["models"].get(type_name, {}).get("labels") or [type_name]
        for label in labels:
            for option, given in candidates:
                if option.get("type") == label:
                    return option, option.get("edgeModel") or given
        return None, None

    def holders_of(self, model: str) -> list[tuple[str, dict[str, Any], str]]:
        """What has the fields of `model`, with its path and the class whose fields it has: the nodes of it, or for an
        edge model the values of its edges (`edge_values`, only those of the edge model itself: an edge records the one
        its relation declares, and a change to the fields of a class below it is a change of its own)"""
        if self.is_edge_model(model):
            return [
                (path, values, edge_model)
                for path, edge_model, values in self.edge_values()
                if edge_model == model
            ]
        if self.is_annotated_class(model):
            # (an annotated value is a map in the node that holds it: its class's fields are its keys)
            return [
                (path, value, model) for path, value in self.annotated_values(model)
            ]
        return [(path, node, node["type"]) for path, node in self.nodes_of(model)]

    def value_holders(self) -> list[tuple[str, dict[str, Any], str]]:
        """What has literal values, with its path and the class whose fields they are: every node of the document,
        and every value of an edge (`edge_values`, of the edge model its relation declares)"""
        return [(path, node, node["type"]) for path, node in self.nodes()] + [
            (path, values, edge_model)
            for path, edge_model, values in self.edge_values()
        ]

    def edges_of(
        self, change: c.AlterEdgeModel
    ) -> list[tuple[str, dict[str, Any], str | None]]:
        """What the edges an `AlterEdgeModel` is of lead to (the reference or node that keeps the edge's values, as
        `edge_properties`), with its path and the edge model the edge is of after the change: the relation's own
        edges, or with `held` those of the wrappers' fields it names, step by step (`Identification.target`). The edge
        model is the change's `options`' (through a wrapper, the use's, else the one its field declares)"""
        found: list[tuple[str, dict[str, Any], str | None]] = []

        def held_in(
            node: dict[str, Any], name: str, path: str
        ) -> list[tuple[str, Any]]:
            value = node.get(name)
            here = self.at(path, name)
            if isinstance(value, list):
                return [(f"{here}[{index}]", item) for index, item in enumerate(value)]
            return [] if value is None else [(here, value)]

        def walk(
            items: list[tuple[str, Any]],
            options: list[dict[str, Any]],
            params: dict[str, Any],
            held: list[str],
        ) -> None:
            for at, item in items:
                if not is_node(item, self.state):
                    continue
                option, edge_model = self.option_of(item["type"], options, params)
                if not held:
                    found.append((at, item, edge_model))
                    continue
                wrapper, name = held[0].split(".", 1)
                if option is None or option.get("type") != wrapper:
                    continue
                entry = self.field_of(item["type"], name)
                if entry is None:
                    continue
                walk(
                    held_in(item, name, at),
                    entry.get("options") or [],
                    option.get("params") or {},
                    held[1:],
                )

        for path, node in self.nodes_of(change.model):
            walk(
                held_in(node, change.name, path), change.options, {}, list(change.held)
            )
        return found

    def edge_model_fields(
        self, names: Iterable[str]
    ) -> dict[str, tuple[str, dict[str, Any]]]:
        """The fields of the edge models named, by name, with the edge model each is of"""
        return {
            entry["name"]: (name, entry)
            for name in names
            for entry in self.state["models"].get(name, {}).get("fields", [])
        }

    def field_of(self, type_name: str, name: str) -> dict[str, Any] | None:
        for entry in self.state["models"][type_name]["fields"]:
            if entry["name"] == name:
                return entry
        return None

    def problem(self, kind: str, message: str, **fields: Any) -> None:
        self.problems.append(Problem(kind, message, migration=self.migration, **fields))

    @staticmethod
    def at(path: str, name: str) -> str:
        return f"{path}.{name}" if path else name

    # -- the changes --

    def apply(self, change: c.Change) -> None:
        # (first, while the version's fields still have the names the snapshot gives them)
        self.migrate_values(change)
        handler = HANDLERS.get(type(change))
        if handler is None:
            model = getattr(change, "model", None)
            # (a change to a model this version has nothing of cannot have changed it)
            if not isinstance(model, str) or self.holders_of(model):
                self.problem(
                    "unsupported-change",
                    f"{change.describe()}: this cannot be applied to a stored version (yet)",
                    model=model if isinstance(model, str) else None,
                    field=getattr(change, "name", None),
                )
        elif handler is not nothing:
            handler(self, change)
        self.state = apply_change(self.state, change)

    def migrate_values(self, change: c.Change) -> None:
        """The literal values whose type says how a change alters them (a codec with `migrate`, found by the format
        the snapshot gives the field: a stored search pattern names classes and fields), of nodes and of edges. One
        the change makes wrong is a problem, and is kept as far as it was brought"""
        for path, node, type_name in self.value_holders():
            for entry in self.state["models"][type_name]["fields"]:
                name = entry["name"]
                if node.get(name) is None or entry.get("kind") not in (
                    "literal",
                    "list",
                ):
                    continue
                descriptor = entry.get("type" if entry["kind"] == "literal" else "item")
                codec = literals.codec_of_format(
                    descriptor.get("format") if isinstance(descriptor, dict) else None
                )
                if codec is None or codec.migrate is None:
                    continue
                value, here = node[name], self.at(path, name)
                if entry["kind"] == "list" and isinstance(value, list):
                    node[name] = [
                        self.migrate_value(
                            codec, change, item, type_name, name, f"{here}[{index}]"
                        )
                        for index, item in enumerate(value)
                    ]
                else:
                    node[name] = self.migrate_value(
                        codec, change, value, type_name, name, here
                    )

    def migrate_value(
        self,
        codec: Any,
        change: c.Change,
        value: Any,
        type_name: str,
        name: str,
        path: str,
    ) -> Any:
        try:
            return codec.migrate(value, change, self.state)
        except literals.ValueNotMigrated as error:
            self.problem(
                error.kind,
                f"{type_name}.{name}: {change.describe()} makes it wrong ({error})",
                model=type_name,
                field=name,
                path=path,
                old_value=value,
            )
            return error.value

    def add_field(self, change: c.AddField) -> None:
        if change.from_narrowing:
            return
        definition = change.definition
        for path, node, _ in self.holders_of(change.model):
            if change.name in node:
                continue
            if change.default is not None:
                node[change.name] = copy.deepcopy(change.default)
            elif change.field_kind == "list" or (
                change.field_kind == "relation" and definition.get("many")
            ):
                node[change.name] = []
            elif definition.get("nullable") or not change.needs_value:
                node[change.name] = None
            else:
                self.problem(
                    "missing-required",
                    f"{change.model}.{change.name} was added after this version, and has no value",
                    model=change.model,
                    field=change.name,
                    path=self.at(path, change.name),
                )

    def remove_field(self, change: c.RemoveField) -> None:
        if change.absorbed:
            return
        for path, node, type_name in self.holders_of(change.model):
            # (a node of a subclass that still has the field keeps it, as the database does: `kept_below`)
            if (
                type_name != change.model
                and self.field_of(type_name, change.name) is not None
            ):
                continue
            if change.name in node:
                old = node.pop(change.name)
                self.problem(
                    "removed-field",
                    f"{change.model}.{change.name} no longer exists (the value is in history)",
                    model=change.model,
                    field=change.name,
                    path=self.at(path, change.name),
                    old_value=old,
                    blocking=False,
                )

    def rename_field(self, change: c.RenameField) -> None:
        for _, node, _ in self.holders_of(change.model):
            if change.old in node:
                node[change.new] = node.pop(change.old)

    def rename_model(self, change: c.RenameModel) -> None:
        def visit(value: Any) -> None:
            if isinstance(value, dict):
                if value.get("type") == change.old:
                    value["type"] = change.new
                for inner in value.values():
                    visit(inner)
            elif isinstance(value, list):
                for inner in value:
                    visit(inner)

        visit(self.data)

    def delete_model(self, change: c.DeleteModel) -> None:
        for path, node in self.nodes():
            if node["type"] == change.model:
                self.problem(
                    "model-removed",
                    f"{change.model} no longer exists: there is nothing to restore it as",
                    model=change.model,
                    path=path or None,
                )

    def convert(self, change: c.AlterLiteralType | c.AlterListItemType) -> None:
        enums = self.state["enums"]
        for path, node, _ in self.holders_of(change.model):
            if change.name not in node:
                continue
            here = self.at(path, change.name)
            value = node[change.name]
            if isinstance(change, c.AlterListItemType):
                if isinstance(value, list):
                    node[change.name] = [
                        self.convert_one(change, v, enums, here) for v in value
                    ]
            else:
                node[change.name] = self.convert_one(change, value, enums, here)

    def convert_one(self, change, value: Any, enums: dict, path: str) -> Any:
        if value is None:
            return None
        try:
            return convert_value(change.old, change.new, value, enums, change.mapping)
        except Unconvertible as error:
            if change.on_failure == "null":
                return None
            if change.on_failure == "default":
                return change.default
            self.problem(
                "type-changed",
                f"{change.model}.{change.name} changed type, and {value!r} cannot be converted: {error}",
                model=change.model,
                field=change.name,
                path=path,
                old_value=value,
            )
            return value

    def alter_nullability(self, change: c.AlterNullability) -> None:
        if change.nullable:
            return
        for path, node, _ in self.holders_of(change.model):
            if node.get(change.name) is None:
                if change.default is not None:
                    node[change.name] = change.default
                else:
                    self.problem(
                        "missing-required",
                        f"{change.model}.{change.name} may no longer be empty, and this version has no value",
                        model=change.model,
                        field=change.name,
                        path=self.at(path, change.name),
                    )

    def enum_fields(
        self, enum: str
    ) -> Iterable[tuple[str, dict[str, Any], dict[str, Any], dict[str, Any]]]:
        """The fields with a value of the enum in them, of nodes and of edges, with what holds each, its path and the
        type of its value as a descriptor: a literal, a list, a `TypedDict` (or a list of them), an annotated value (a
        map of its value and its own fields) or a list of them, as the database's migration has them
        (`pangloss_cypher.migrations.operations.enum_holders`)"""
        models = self.state["models"]
        for path, node, type_name in self.value_holders():
            for entry in models[type_name]["fields"]:
                if entry["name"] not in node:
                    continue
                descriptor = field_descriptor(entry)
                if entry["kind"] == "annotatedValue":
                    own = models.get(entry.get("model"), {}).get("fields", [])
                    one = {
                        "type": "typedDict",
                        "fields": {
                            "value": entry["valueType"],
                            **{
                                f["name"]: field_descriptor(f) or {}
                                for f in own
                                if f["name"] != "value"
                            },
                        },
                    }
                    descriptor = (
                        {"type": "list", "item": one} if entry.get("many") else one
                    )
                if descriptor and holds_enum(descriptor, enum):
                    yield path, node, entry, descriptor

    def alter_enum_member_value(self, change: c.AlterEnumMemberValue) -> None:
        for _, node, entry, descriptor in self.enum_fields(change.enum):
            node[entry["name"]] = enum_mapped(
                node[entry["name"]],
                descriptor,
                change.enum,
                lambda v: change.new if v == change.old else v,
            )

    def remove_enum_member(self, change: c.RemoveEnumMember) -> None:
        members = {
            m["name"]: m["value"] for m in self.state["enums"][change.enum]["members"]
        }
        gone = members.get(change.member)
        replacement = members.get(change.replacement) if change.replacement else None
        for path, node, entry, descriptor in self.enum_fields(change.enum):
            name = entry["name"]
            found: list[Any] = []

            def swap(value: Any, found: list[Any] = found) -> Any:
                if value != gone:
                    return value
                found.append(value)
                return replacement if replacement is not None else value

            swapped = enum_mapped(node[name], descriptor, change.enum, swap)
            if not found:
                continue
            if replacement is None:
                self.problem(
                    "type-changed",
                    f"{change.enum}.{change.member} no longer exists",
                    path=self.at(path, name),
                    old_value=gone,
                )
                continue
            node[name] = swapped

    def alter_relation_target(self, change: c.AlterRelationTarget) -> None:
        if not change.removed:
            return
        refused = self.refused_target(change)
        for path, node in self.nodes_of(change.model):
            value = node.get(change.name)
            items = value if isinstance(value, list) else [value]
            kept = []
            for item in items:
                if isinstance(item, dict) and refused(item.get("type")):
                    if change.on_narrowing == "remove":
                        self.problem(
                            "removed-field",
                            f"{change.model}.{change.name} can no longer be to a {item['type']}: removed",
                            model=change.model,
                            field=change.name,
                            path=self.at(path, change.name),
                            old_value=item,
                            blocking=False,
                        )
                        continue
                    self.problem(
                        "reference-not-allowed",
                        f"{change.model}.{change.name} can no longer be to a {item['type']}",
                        model=change.model,
                        field=change.name,
                        path=self.at(path, change.name),
                        old_value=item,
                    )
                kept.append(item)
            if isinstance(value, list):
                node[change.name] = kept
            elif value is not None and not kept:
                node[change.name] = None

    def refused_target(self, change: c.AlterRelationTarget):
        """Whether a value of the class named can no longer be what the relation holds: as the database's migration
        has it, one none of whose labels is a class the relation can now be to (`options`). (A change written without
        its options: one of the classes it names as removed, `entity:Person`)"""
        if change.options:
            allowed = {
                option["type"]
                for option in change.options
                if option.get("kind") in DIRECT_OPTION_KINDS | WRAPPER_OPTION_KINDS
            }
            models = self.state["models"]

            def by_labels(type_name: Any) -> bool:
                labels = models.get(type_name, {}).get("labels") or [type_name]
                return not any(label in allowed for label in labels)

            return by_labels
        # (what a wrapper no longer holds, `semanticSpace:Negative holding Death`, is not a class of the relation)
        names = {
            removed.split(":", 1)[-1]
            for removed in change.removed
            if " holding " not in removed
        }
        return lambda type_name: type_name in names

    def alter_cardinality(self, change: c.AlterCardinality) -> None:
        for path, node in self.nodes_of(change.model):
            if change.name not in node:
                continue
            value = node[change.name]
            if change.many:
                if not isinstance(value, list):
                    node[change.name] = [] if value is None else [value]
            elif isinstance(value, list):
                if len(value) > 1 and change.keep != "first":
                    self.problem(
                        "cardinality-changed",
                        f"{change.model}.{change.name} is now a single value, and this version has {len(value)}",
                        model=change.model,
                        field=change.name,
                        path=self.at(path, change.name),
                        old_value=value,
                    )
                else:
                    node[change.name] = value[0] if value else None
                    if not value and change.required:
                        # (as the database's migration stops where a node has none: `list[Person]` -> `Person`)
                        self.problem(
                            "missing-required",
                            f"{change.model}.{change.name} is now a single value that may not be empty, and "
                            "this version has none",
                            model=change.model,
                            field=change.name,
                            path=self.at(path, change.name),
                        )

    def alter_edge_model(self, change: c.AlterEdgeModel) -> None:
        """As the database's migration: the fields of the edge models the edges no longer have are taken off their
        values (said, not blocking), those of the new are given the default (`defaults`), none if they may be empty,
        or are a problem; an edge of no edge model now has no values. A value the edge has already (a wrap or unwrap
        brought it) is kept"""
        old = self.edge_model_fields(change.old)
        new = self.edge_model_fields(change.new)
        gone = [name for name in old if name not in new]
        added = {name: held for name, held in new.items() if name not in old}
        defaults = change.defaults or {}

        def removed(at: str, name: str, value: Any) -> None:
            if value is None:
                return
            self.problem(
                "removed-field",
                f"{change.where}: the edges no longer have {name} (the value is in history)",
                model=old[name][0] if name in old else None,
                field=name,
                path=f"{at}.{name}",
                old_value=value,
                blocking=False,
            )

        for at, item, edge_model in self.edges_of(change):
            here = f"{at}.edge_properties"
            values = item.get("edge_properties")
            if edge_model is None:
                if isinstance(values, dict):
                    del item["edge_properties"]
                    for name, value in values.items():
                        removed(here, name, value)
                continue
            if not isinstance(values, dict):
                values = item["edge_properties"] = {}
            for name in gone:
                if name in values:
                    removed(here, name, values.pop(name))
            for name, (model, entry) in added.items():
                if values.get(name) is not None:
                    continue
                if name in defaults:
                    values[name] = copy.deepcopy(defaults[name])
                elif entry.get("nullable"):
                    values[name] = None
                else:
                    self.problem(
                        "missing-required",
                        f"{change.where}: the edges have {model}.{name} now, and this version has no value",
                        model=model,
                        field=name,
                        path=f"{here}.{name}",
                    )

    def alter_annotated_value(self, change: c.AlterAnnotatedValue) -> None:
        """As the database's migration: each value the field holds keeps the fields both classes have, loses those the
        new class has not (said, not blocking), is given the `defaults` of those only the new has (none if it may be
        empty, else a problem), and its value converted to the new type, as a field's is"""
        old_model, new_model = change.old_model or "", change.new_model or ""
        models = self.state["models"]
        old = {f["name"] for f in models.get(old_model, {}).get("fields", [])}
        new = {f["name"]: f for f in models.get(new_model, {}).get("fields", [])}
        defaults = change.defaults or {}
        enums = self.state["enums"]
        for path, value in self.annotated_values(change.model, change.name):
            if value.get("type") == old_model:
                value["type"] = new_model
            for name in sorted(old - set(new) - {"value"}):
                if name in value:
                    gone = value.pop(name)
                    if gone is not None:
                        self.problem(
                            "removed-field",
                            f"{change.model}.{change.name}: {new_model} has no {name} (the value is in history)",
                            model=change.model,
                            field=change.name,
                            path=f"{path}.{name}",
                            old_value=gone,
                            blocking=False,
                        )
            for name, entry in new.items():
                if name == "value" or name in old or value.get(name) is not None:
                    continue
                if name in defaults:
                    value[name] = copy.deepcopy(defaults[name])
                elif entry.get("nullable"):
                    value[name] = None
                else:
                    self.problem(
                        "missing-required",
                        f"{change.model}.{change.name}: {new_model}.{name} has no value in this version",
                        model=change.model,
                        field=change.name,
                        path=f"{path}.{name}",
                    )
            if (
                change.old_value_type
                and change.new_value_type
                and change.old_value_type != change.new_value_type
                and value.get("value") is not None
            ):
                try:
                    value["value"] = convert_value(
                        change.old_value_type,
                        change.new_value_type,
                        value["value"],
                        enums,
                    )
                except Unconvertible as error:
                    if change.on_failure == "null":
                        value["value"] = None
                    elif change.on_failure == "default":
                        value["value"] = change.default
                    else:
                        self.problem(
                            "type-changed",
                            f"{change.model}.{change.name} holds values of another type, and "
                            f"{value['value']!r} cannot be converted: {error}",
                            model=change.model,
                            field=change.name,
                            path=f"{path}.value",
                            old_value=value["value"],
                        )

    def alter_embedded(self, change: c.AlterEmbedded) -> None:
        """As the database's migration: an embedded object of a class the field no longer allows (none of its class's
        labels is one it names) is removed (said, not blocking) when the migration says `on_narrowing: "remove"`, and
        is a problem otherwise"""
        if not change.narrows:
            return
        allowed = set(change.types) or (
            {change.new_model} if change.new_model else set()
        )
        models = self.state["models"]
        for path, node in self.nodes_of(change.model):
            value = node.get(change.name)
            if not isinstance(value, dict) or not isinstance(value.get("type"), str):
                continue
            labels = models.get(value["type"], {}).get("labels") or [value["type"]]
            if any(label in allowed for label in labels):
                continue
            here = self.at(path, change.name)
            if change.on_narrowing == "remove":
                node[change.name] = None
                self.problem(
                    "removed-field",
                    f"{change.model}.{change.name} can no longer be a {value['type']}: removed",
                    model=change.model,
                    field=change.name,
                    path=here,
                    old_value=value,
                    blocking=False,
                )
            else:
                self.problem(
                    "reference-not-allowed",
                    f"{change.model}.{change.name} can no longer be a {value['type']}",
                    model=change.model,
                    field=change.name,
                    path=here,
                    old_value=value,
                )

    def hand_written(self, change: c.Change) -> None:
        self.problem(
            "hand-written-migration",
            f"{self.migration} has changes by hand ({change.describe()}): what it did to the data "
            "is not known here, so what this version means after it may have changed",
        )


def nothing(upgrader: Upgrader, change: Any) -> None:
    """A change that has no meaning for a stored document (a label, an index, what is derived)"""


HANDLERS: dict[type, Any] = {
    c.AddField: Upgrader.add_field,
    c.RemoveField: Upgrader.remove_field,
    c.RenameField: Upgrader.rename_field,
    c.RenameModel: Upgrader.rename_model,
    c.DeleteModel: Upgrader.delete_model,
    c.AlterLiteralType: Upgrader.convert,
    c.AlterListItemType: Upgrader.convert,
    c.AlterNullability: Upgrader.alter_nullability,
    c.AlterEnumMemberValue: Upgrader.alter_enum_member_value,
    c.RemoveEnumMember: Upgrader.remove_enum_member,
    c.AlterRelationTarget: Upgrader.alter_relation_target,
    c.AlterEdgeModel: Upgrader.alter_edge_model,
    c.AlterCardinality: Upgrader.alter_cardinality,
    c.AlterAnnotatedValue: Upgrader.alter_annotated_value,
    c.AlterEmbedded: Upgrader.alter_embedded,
    c.RunCypher: Upgrader.hand_written,
    c.RunPython: Upgrader.hand_written,
    # (an enum is stored as the values of its members, so the name of an enum or of a member, and
    # the existence of either, are not in the data)
    **{
        kind: nothing
        for kind in (
            c.CreateEnum,
            c.AddEnumMember,
            c.RenameEnumMember,
            c.RenameEnum,
            c.RemoveEnum,
            c.CreateModel,
            c.AlterModelKind,
            c.AlterModelLabels,
            c.AlterModelOption,
            c.ChangeFieldKind,
            c.AlterReverseName,
            c.AlterParentFields,
            c.AddIndex,
            c.RemoveIndex,
            c.AddConstraint,
            c.RemoveConstraint,
            c.RecomputeFulfils,
            c.RecordEdgeModels,
            c.StateOnly,
        )
    },
}


def apply_migrations(
    data: Any, state: dict[str, Any], migrations: Iterable[Migration]
) -> Upgraded:
    """`data` upgraded by the migrations, from models that were `state`"""
    logger.debug("Upgrading a stored version")
    upgrader = Upgrader(data, state)
    applied = []
    for migration in migrations:
        applied.append(f"{migration.app}.{migration.name}")
        upgrader.migration = applied[-1]
        for change in migration.changes:
            upgrader.apply(change)
    if applied:
        logger.info(
            "Stored version upgraded by %s migrations: %s problems (%s blocking)",
            len(applied),
            len(upgrader.problems),
            sum(1 for problem in upgrader.problems if problem.blocking),
        )
    return Upgraded(upgrader.data, upgrader.problems, applied)


def upgrade(data: Any, position: dict[str, str], apps: list[str]) -> Upgraded:
    """`data`, a version written when the migrations were at `position`, as the models are now"""
    graph = graph_of(apps)
    try:
        pending, state = migrations_after(graph, position)
    except CannotFindPosition as error:
        return Upgraded(
            copy.deepcopy(data), [Problem("unknown-position", str(error))], applied=[]
        )
    return apply_migrations(data, state, pending)
