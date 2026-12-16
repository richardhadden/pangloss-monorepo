"""A stored value as another type, as a migration's change of a literal type makes it (`AlterLiteralType`,
`AlterListItemType`): the same conversion as the Cypher of the backend (`pangloss_cypher.migrations.conversion`),
for what is kept outside the graph's properties: a version in history (`pangloss_history.upgrade`), and the values a
stored search pattern compares (`patterns`).

The types are those of a snapshot (`{"type": "int"}`, `{"type": "enum", "enum": "Colour"}`), and `enums` the
snapshot's enums. A type is taken as it is stored first (`literals.storage_descriptor`: a `UUID` is a `str`, a
`Literal` of strings a `str`), as the Cypher does.

`CONVERSIONS` are the pairs of scalar types converted, the same as the Cypher's (`test_history_conversions.py` holds
them to it); an enum is converted from a string, to a string, and to another enum. A date, a datetime, a time, a
duration or a float becomes the text Python writes for it (`isoformat()`, an ISO 8601 duration as pydantic writes one,
`P1DT2H`, a float's `str`), which is how a version in history keeps it; the Cypher builds the same text on both
databases (or, on Memgraph, refuses a float: `pangloss_cypher.migrations.conversion`;
`conformance/test_history_upgrade.py` compares them).
"""

import datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from pydantic import TypeAdapter

from pangloss_models.literals import storage_descriptor

# The pairs of scalar types (`old`, `new`) a value is converted between
CONVERSIONS = frozenset(
    {
        ("str", "int"),
        ("str", "float"),
        ("str", "bool"),
        ("str", "decimal"),
        ("str", "date"),
        ("int", "float"),
        ("int", "str"),
        ("int", "decimal"),
        ("int", "bool"),
        ("float", "int"),
        ("float", "str"),
        ("float", "decimal"),
        ("bool", "str"),
        ("bool", "int"),
        ("decimal", "str"),
        ("decimal", "float"),
        ("decimal", "int"),
        ("date", "str"),
        ("datetime", "str"),
        ("time", "str"),
        ("duration", "str"),
    }
)
_TEMPORAL: dict[str, TypeAdapter] = {
    "date": TypeAdapter(datetime.date),
    "datetime": TypeAdapter(datetime.datetime),
    "time": TypeAdapter(datetime.time),
    "duration": TypeAdapter(datetime.timedelta),
}


class Unconvertible(Exception):
    pass


def convert_value(
    old: dict, new: dict, value: Any, enums: dict, mapping: dict | None = None
) -> Any:
    """What a stored value is as another type, as the Cypher of the migration makes it
    (`conversion.py`). Raises `Unconvertible` if it cannot be"""
    old, new = storage_descriptor(old), storage_descriptor(new)
    old_type, new_type = old["type"], new["type"]
    if old_type == new_type and (old_type != "enum" or old["enum"] == new["enum"]):
        return value
    try:
        if new_type == "enum":
            return to_enum(old, new, value, enums, mapping)
        if old_type == "enum":
            if new_type == "str":
                return str(value)
            raise Unconvertible(f"enum to {new_type} is not supported")
        if (old_type, new_type) not in CONVERSIONS:
            raise Unconvertible(f"{old_type} to {new_type} is not supported")
        if old_type in _TEMPORAL and new_type == "str":
            adapter = _TEMPORAL[old_type]
            return adapter.dump_python(
                adapter.validate_python(value, strict=False), mode="json"
            )
        match (old_type, new_type):
            case ("str", "int"):
                return int(str(value).strip())
            case ("str", "float"):
                return float(value)
            case ("str", "bool"):
                lowered = str(value).lower()
                if lowered not in ("true", "false"):
                    raise Unconvertible("not true or false")
                return lowered == "true"
            case ("str", "decimal"):
                Decimal(value)
                return value
            case ("str", "date"):
                return datetime.date.fromisoformat(value).isoformat()
            case ("int", "float"):
                return float(value)
            case ("int" | "float", "str"):
                return str(value)
            case ("int" | "float", "decimal"):
                return str(value)
            case ("int", "bool"):
                return value != 0
            case ("float", "int") | ("decimal", "int"):
                return int(float(value))
            case ("bool", "str"):
                return "true" if value else "false"
            case ("bool", "int"):
                return 1 if value else 0
            case ("decimal", "str"):
                return str(value)
            case ("decimal", "float"):
                return float(value)
    except (
        ValueError,
        TypeError,
        InvalidOperation,
    ) as error:  # (pydantic's ValidationError is a ValueError)
        raise Unconvertible(str(error)) from error
    raise Unconvertible(f"{old_type} to {new_type} is not supported")


def to_enum(old: dict, new: dict, value: Any, enums: dict, mapping: dict | None) -> Any:
    """As the database's conversion does (`pangloss_cypher.migrations.conversion._to_enum`): from another enum or a
    float by value (a float is the member of the same number), from anything else by its text"""
    members = enums.get(new["enum"], {}).get("members", [])
    by_name = {m["name"]: m["value"] for m in members}
    if old["type"] in ("enum", "float"):
        by_value: list[tuple[Any, Any]] = []
        if old["type"] == "enum":
            before = enums.get(old["enum"], {}).get("members", [])
            for old_name, new_name in (mapping or {}).items():
                source = next(
                    (m["value"] for m in before if m["name"] == old_name), None
                )
                if source is not None and new_name in by_name:
                    by_value.append((source, by_name[new_name]))
            for member in before:
                if member["name"] in by_name:
                    by_value.append((member["value"], by_name[member["name"]]))
        else:
            for old_value, new_name in (mapping or {}).items():
                if new_name in by_name:
                    by_value.append((float(old_value), by_name[new_name]))
            by_value += [
                (v, v)
                for v in by_name.values()
                if isinstance(v, (int, float)) and not isinstance(v, bool)
            ]
        for stored, member in by_value:
            # (`True == 1` in Python, not in Cypher)
            if stored == value and isinstance(stored, bool) == isinstance(value, bool):
                return member
        raise Unconvertible(f"not a value of {new['enum']}")
    pairs = {str(v): v for v in by_name.values()}
    for old_value, new_name in (mapping or {}).items():
        if new_name in by_name:
            pairs[str(old_value)] = by_name[new_name]
    text = str(value)
    if text not in pairs:
        raise Unconvertible(f"not a value of {new['enum']}")
    return pairs[text]


__all__ = ["CONVERSIONS", "Unconvertible", "convert_value", "to_enum"]
