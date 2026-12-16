"""What a person has to say for a change to be applied to data that exists.

`answers_needed(change, state)` lists the questions for a change; `with_answer` puts an answer
in the change. The answers are in the migration file, so they are written as data (a date as its
ISO text, a decimal as its text).
"""

import dataclasses
import datetime
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from pangloss_models.exceptions import PanglossMigrationError
from pangloss_models.migrations import changes as c
from pangloss_models.migrations.state import apply_change


@dataclass(frozen=True)
class Question:
    #: The field of the change that the answer is for; `defaults.x` is the key `x` of `defaults`
    field: str
    prompt: str
    #: The type of the answer, as a descriptor of the snapshot (None: it cannot be asked, and is
    #: written in the migration file)
    descriptor: dict[str, Any] | None
    #: May be left out (the change then fails if it turns out to be needed)
    optional: bool = False


def field_descriptor(entry: dict[str, Any]) -> dict[str, Any] | None:
    if entry["kind"] == "literal":
        return entry["type"]
    if entry["kind"] == "list":
        return {"type": "list", "item": entry["item"]}
    return None


def annotated_shape(entry: dict[str, Any], state: dict[str, Any]) -> str:
    """The map an annotated value's field (`WithCertainty[str]`) is given as a default, for a person to write it:
    `{"value": str, "certainty": int, "note": str | null}`"""

    def name_of(descriptor: dict[str, Any] | None) -> str:
        if not descriptor:
            return "?"
        if descriptor.get("type") == "enum":
            return f"{descriptor.get('enum')} (an enum's value)"
        if descriptor.get("type") == "list":
            return f"list[{name_of(descriptor.get('item'))}]"
        return str(descriptor.get("type"))

    parts = []
    fields = state["models"].get(entry.get("model") or "", {}).get("fields", [])
    # (the value first, then the others as the snapshot has them)
    for f in sorted(fields, key=lambda f: f["name"] != "value"):
        described = name_of(
            entry.get("valueType") if f["name"] == "value" else field_descriptor(f)
        )
        parts.append(
            f'"{f["name"]}": {described}{" | null" if f.get("nullable") else ""}'
        )
    return "{" + ", ".join(parts) + "}"


def value_wanted(entry: dict[str, Any] | None, state: dict[str, Any]) -> str:
    """What a default for a field is, when it is not a literal's: for an annotated value, its map's shape"""
    if entry and entry.get("kind") == "annotatedValue" and not entry.get("many"):
        return f" (a map: {annotated_shape(entry, state)})"
    return ""


def required_literals(model: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        f
        for f in model.get("fields", [])
        if f["kind"] in ("literal", "list")
        and not f.get("nullable")
        and f["name"] != "value"
    ]


def is_annotated_class(state: dict[str, Any], model: str) -> bool:
    """Whether a model is an annotated value's class: its fields are keys of the maps stored where it is held"""
    return state["models"].get(model, {}).get("kind") == "AnnotatedValue"


def is_edge_model(state: dict[str, Any], model: str) -> bool:
    """Whether a model is an edge model: its fields are values of edges, not of nodes"""
    return state["models"].get(model, {}).get("kind") == "EdgeModel"


def edge_model_fields(state: dict[str, Any], names: Iterable[str]) -> dict[str, Any]:
    """The fields of the edge models named, by name"""
    return {
        entry["name"]: entry
        for name in names
        for entry in state["models"].get(name, {}).get("fields", [])
    }


def carried_edge_models(change: c.Change, state: dict[str, Any]) -> list[str]:
    """The edge models whose values a relation wrapped or unwrapped brings to its edges, as the migration carries
    them (given the snapshot before it): a wrap, those of the edges it had; an unwrap to a relation with an edge
    model, those of the edges into the wrapper if they had one, else those of the wrapper's edges to what it held"""
    if not isinstance(change, c.WrapRelation | c.UnwrapRelation):
        return []
    model = state["models"].get(change.model, {})
    entry = next((f for f in model.get("fields", []) if f["name"] == change.name), {})
    options = entry.get("options") or []
    if isinstance(change, c.WrapRelation):
        return sorted({o["edgeModel"] for o in options if o.get("edgeModel")})
    if not any(o.get("edgeModel") for o in change.options):
        return []  # (the edges have no edge model now: nothing is carried)
    wrapper = next((o for o in options if o.get("type") == change.wrapper), {})
    if wrapper.get("edgeModel"):
        return [wrapper["edgeModel"]]
    params = wrapper.get("params") or {}
    found: set[str] = set()
    for held in state["models"].get(change.wrapper, {}).get("fields", []):
        for of in held.get("options") or []:
            if of.get("kind") != "typeVar" or of.get("name") not in params:
                continue
            if of.get("edgeModel"):
                found.add(of["edgeModel"])
            found |= {
                o["edgeModel"]
                for o in params[of["name"]].get("options") or []
                if o.get("edgeModel")
            }
    return sorted(found)


def answers_needed(
    change: c.Change, state: dict[str, Any], carried: Iterable[str] = ()
) -> list[Question]:
    """The questions for a change, given the snapshot before it. `carried`: for an `AlterEdgeModel`, the edge models
    whose values an earlier change of the migration brought to the edges (`carried_edge_models`)"""
    if (
        isinstance(change, c.AddField)
        and change.definition.get("kind") == "embedded"
        and not change.from_narrowing
    ):
        types = change.definition.get("types") or [change.definition.get("model")]
        embedded = state["models"].get(types[0], {}) if len(types) == 1 else {}
        have = change.default if isinstance(change.default, dict) else {}
        return [
            Question(
                f"default.{f['name']}",
                f"{types[0]}.{f['name']} for the {change.model} that exist (each is given a {types[0]}; "
                f"nothing: it fails if any exist)",
                field_descriptor(f),
                optional=True,
            )
            for f in required_literals(embedded)
            if f["name"] not in have
        ]
    if (
        isinstance(change, c.AddField)
        and change.needs_value
        and not change.from_narrowing
    ):
        # (a list that is needed starts empty: nothing to ask)
        if (
            change.default is None
            and change.definition["kind"] != "list"
            and not change.definition.get("many")
        ):
            where = (
                f"the edges of {change.model}"
                if is_edge_model(state, change.model)
                else (
                    f"the values of {change.model} stored"
                    if is_annotated_class(state, change.model)
                    else "the nodes"
                )
            )
            return [
                Question(
                    "default",
                    f"A value for {change.model}.{change.name} on {where} that exist"
                    f"{value_wanted(change.definition, state)} (nothing: it fails if any exist)",
                    field_descriptor(change.definition),
                    optional=True,
                )
            ]
    if (
        isinstance(change, c.AlterNullability)
        and not change.nullable
        and change.default is None
    ):
        model = state["models"].get(change.model, {})
        entry = next(
            (f for f in model.get("fields", []) if f["name"] == change.name), None
        )
        if entry and entry["kind"] in ("relation", "embedded"):
            # (no default for a relation or an embedded object: the migration checks that each node has one)
            return []
        where = (
            f"on the edges of {change.model} that exist, where there is none"
            if is_edge_model(state, change.model)
            else "where there is none"
        )
        return [
            Question(
                "default",
                f"A value for {change.model}.{change.name} {where}{value_wanted(entry, state)}",
                field_descriptor(entry) if entry else None,
            )
        ]
    if isinstance(change, c.WrapRelation) and change.wrapper_kind == "reifiedRelation":
        wrapper = state["models"].get(change.wrapper, {})
        have = change.defaults or {}
        return [
            Question(
                f"defaults.{f['name']}",
                f"{change.wrapper}.{f['name']} for the relations of {change.model}.{change.name} that exist",
                field_descriptor(f),
            )
            for f in required_literals(wrapper)
            if f["name"] not in have
        ]
    if isinstance(change, c.ChangeWrapper):
        old = {
            f["name"]
            for f in state["models"].get(change.old_wrapper, {}).get("fields", [])
        }
        new = state["models"].get(change.new_wrapper, {})
        have = change.defaults or {}
        return [
            Question(
                f"defaults.{f['name']}",
                f"{change.new_wrapper}.{f['name']} for the relations of {change.model}.{change.name} that exist",
                field_descriptor(f),
            )
            for f in required_literals(new)
            if f["name"] not in old and f["name"] not in have
        ]
    if isinstance(change, c.LiteralsToEmbedded):
        embedded = state["models"].get(
            change.embedded_type or change.embedded_model, {}
        )
        have = change.defaults or {}
        return [
            Question(
                f"defaults.{f['name']}",
                f"{change.embedded_model}.{f['name']} for the {change.model} that exist",
                field_descriptor(f),
            )
            for f in required_literals(embedded)
            if f["name"] not in change.fields and f["name"] not in have
        ]
    if (
        isinstance(change, c.AlterAnnotatedValue)
        and change.new_model is not None
        and change.old_model != change.new_model
    ):
        # (the fields only the new class has, for the values that exist: those both have keep their values)
        old = {
            f["name"]
            for f in state["models"].get(change.old_model or "", {}).get("fields", [])
        }
        new = state["models"].get(change.new_model, {})
        have = change.defaults or {}
        return [
            Question(
                f"defaults.{f['name']}",
                f"{change.new_model}.{f['name']} for the values of {change.model}.{change.name} that exist "
                "(nothing: it fails if any exist)",
                field_descriptor(f),
                optional=True,
            )
            for f in required_literals(new)
            if f["name"] not in old and f["name"] not in have
        ]
    if isinstance(change, c.LiteralToAnnotatedValue):
        annotated = state["models"].get(change.annotated_model) or {}
        have = change.defaults or {}
        return [
            Question(
                f"defaults.{f['name']}",
                f"{change.annotated_model}.{f['name']} for the values of {change.model}.{change.name} that exist",
                field_descriptor(f),
            )
            for f in required_literals(annotated)
            if f["name"] not in have
        ]
    if isinstance(change, c.AlterEdgeModel) and change.new:
        # (a field the edges had already, of an edge model they had or one whose values a wrap or unwrap brought
        # them, has its values: only the others are given one, as the migration does)
        have = {
            **edge_model_fields(state, [*change.old, *carried]),
            **(change.defaults or {}),
        }
        asked = []
        for name in change.new:
            for f in required_literals(state["models"].get(name, {})):
                if f["name"] in have:
                    continue
                have[f["name"]] = f
                asked.append(
                    Question(
                        f"defaults.{f['name']}",
                        f"{name}.{f['name']} on the edges of {change.where} that exist",
                        field_descriptor(f),
                    )
                )
        return asked
    if isinstance(change, c.RemoveEnumMember) and change.replacement is None:
        members = [
            m["name"] for m in state["enums"].get(change.enum, {}).get("members", [])
        ]
        others = [m for m in members if m != change.member]
        return [
            Question(
                "replacement",
                f"{change.enum}.{change.member} is to go. The member to give the values that have it "
                f"({', '.join(others)}; nothing: it fails if any do)",
                {"type": "str"},
                optional=True,
            )
        ]
    return []


def with_answer(change: c.Change, field: str, value: Any) -> c.Change:
    if "." in field:
        outer, key = field.split(".", 1)
        current = dict(getattr(change, outer) or {})
        current[key] = value
        return dataclasses.replace(change, **{outer: current})
    return dataclasses.replace(change, **{field: value})


def parse_value(text: str, descriptor: dict[str, Any], enums: dict[str, Any]) -> Any:
    """An answer typed by a person, as data for the migration file (a date, a time or a duration as its ISO text;
    a value of a `Literal[...]` must be one of its values)"""
    from pydantic import TypeAdapter, ValidationError

    from pangloss_models.literals import storage_descriptor

    kind = descriptor["type"]
    storage = storage_descriptor(descriptor)["type"]
    text = text.strip()
    try:
        if kind == "literal":
            values = descriptor.get("values") or []
            for value in values:
                if text == str(value) or (
                    isinstance(value, bool) and text.lower() == str(value).lower()
                ):
                    return value
            raise ValueError(text)
        if storage == "int":
            return int(text)
        if storage == "float":
            return float(text)
        if storage == "bool":
            if text.lower() in ("true", "yes", "y", "1"):
                return True
            if text.lower() in ("false", "no", "n", "0"):
                return False
            raise ValueError(text)
        if storage == "decimal":
            float(text)  # (it must be a number: it is kept as the text)
            return text
        if storage == "date":
            return datetime.date.fromisoformat(text).isoformat()
        if storage in ("datetime", "time", "duration"):
            python_type = {
                "datetime": datetime.datetime,
                "time": datetime.time,
                "duration": datetime.timedelta,
            }[storage]
            try:
                parsed = TypeAdapter(python_type).validate_python(text)
            except ValidationError:
                raise ValueError(text) from None
            return TypeAdapter(python_type).dump_python(parsed, mode="json")
        if kind == "enum":
            members = enums.get(descriptor["enum"], {}).get("members", [])
            for member in members:
                if text in (member["name"], str(member["value"])):
                    return member["name"]
            raise ValueError(text)
        if kind == "list":
            return [
                parse_value(part, descriptor["item"], enums)
                for part in text.split(",")
                if part.strip()
            ]
    except ValueError:
        raise PanglossMigrationError(f"'{text}' is not a valid {kind}") from None
    return text


def collect_questions(
    changes: list[c.Change], state: dict[str, Any]
) -> list[tuple[int, Question]]:
    """The questions for a list of changes (the position of the change, and the question), each
    asked of the snapshot just before it"""
    asked: list[tuple[int, Question]] = []
    # (what a wrap or unwrap brought to the edges of a relation, by the relation)
    carried: dict[tuple[str, str], list[str]] = {}
    for index, change in enumerate(changes):
        if isinstance(change, c.WrapRelation | c.UnwrapRelation):
            carried[(change.model, change.name)] = carried_edge_models(change, state)
        brought = (
            carried.get((change.model, change.name), [])
            if isinstance(change, c.AlterEdgeModel) and not change.held
            else []
        )
        asked += [
            (index, question)
            for question in answers_needed(change, state, carried=brought)
        ]
        state = apply_change(state, change)
    return asked
