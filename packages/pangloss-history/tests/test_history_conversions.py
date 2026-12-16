"""The conversions of a change of type are the same in Python (`pangloss_models.migrations.conversion`, which history's
upgrade of an old version and a stored search pattern use) and in the Cypher of the migration
(`pangloss_cypher.migrations.conversion`): a pair converted on one side only fails here. (That they give the same
text for the same value is a database test: `pangloss_testing/conformance/test_history_upgrade.py`.)"""

import datetime
from itertools import product

import pytest
from pangloss_cypher.migrations.conversion import SCALARS, convert_expression
from pangloss_models import PanglossMigrationNotSupported
from pangloss_models.migrations.conversion import (
    CONVERSIONS,
    Unconvertible,
    convert_value,
)

ENUMS = {
    "Colour": {"name": "Colour", "members": [{"name": "RED", "value": "red"}]},
    "Hue": {"name": "Hue", "members": [{"name": "RED", "value": 1}]},
}


class Writes:
    """A backend's dialect that can write every value as text (Memgraph cannot write a float so: it refuses those, as
    the database test of the conversions, `conformance/test_history_upgrade.py`, checks)"""

    def duration_parts(self, ref: str) -> str:
        return f"[{ref}.seconds, {ref}.microseconds]"

    def float_text(self, ref: str) -> str | None:
        return f"toString({ref})"


def converted_by_cypher(old: dict, new: dict) -> bool:
    try:
        convert_expression(old, new, "n.f", ENUMS, dialect=Writes())  # ty: ignore[invalid-argument-type]
    except PanglossMigrationNotSupported:
        return False
    return True


def converted_in_python(old: dict, new: dict) -> bool:
    """Whether Python converts the pair at all (a value of the wrong form is another matter: it says so otherwise)"""
    try:
        convert_value(old, new, object(), ENUMS)
    except Unconvertible as error:
        # (how it says a pair it does not convert: "int to date is not supported", "enum to int is not supported")
        refused = f"{'enum' if old['type'] == 'enum' else old['type']} to {new['type']} is not supported"
        return str(error) != refused
    except Exception:
        return True
    return True


def types() -> list[dict]:
    return [{"type": name} for name in sorted(SCALARS)] + [
        {"type": "enum", "enum": "Colour"},
        {"type": "enum", "enum": "Hue"},
    ]


def test_the_scalar_types_are_the_same_on_both_sides():
    from pangloss_models.literals import STORAGES

    assert set(SCALARS) == set(STORAGES)


def test_python_converts_the_pairs_the_cypher_converts_and_no_others():
    cypher = {
        (old["type"], new["type"])
        for old, new in product(types(), types())
        if old != new
        and "enum" not in (old["type"], new["type"])
        and converted_by_cypher(old, new)
    }
    assert cypher == set(CONVERSIONS)
    for old, new in product(types(), types()):
        if old == new:
            continue
        assert converted_by_cypher(old, new) == converted_in_python(old, new), (
            old,
            new,
        )


@pytest.mark.parametrize(
    "old, value, expected",
    [
        ("datetime", "2024-01-02T03:04:05", "2024-01-02T03:04:05"),
        ("datetime", datetime.datetime(2024, 1, 2, 3, 4, 5), "2024-01-02T03:04:05"),
        ("datetime", "2024-01-02T03:04:05.250000", "2024-01-02T03:04:05.250000"),
        ("time", "03:04", "03:04:00"),
        ("time", datetime.time(3, 4, 5), "03:04:05"),
        ("duration", "P1DT2H", "P1DT2H"),
        ("duration", datetime.timedelta(hours=1, seconds=30), "PT1H30S"),
        ("date", datetime.date(800, 12, 25), "0800-12-25"),
    ],
)
def test_a_date_a_time_or_a_duration_becomes_the_text_python_writes_for_it(
    old, value, expected
):
    assert convert_value({"type": old}, {"type": "str"}, value, {}) == expected


def test_a_type_is_converted_as_it_is_stored():
    # (a `Literal` of strings is stored as a `str`, a `UUID` as a `str` with a format: as the Cypher takes them)
    literal = {"type": "literal", "values": ["1", "2"]}
    assert convert_value(literal, {"type": "int"}, "2", {}) == 2
    uuid = {"type": "str", "format": "uuid"}
    assert convert_value(uuid, {"type": "str"}, "x", {}) == "x"
    with pytest.raises(Unconvertible, match="not supported"):
        convert_value({"type": "datetime"}, {"type": "date"}, "2024-01-02T00:00", {})
