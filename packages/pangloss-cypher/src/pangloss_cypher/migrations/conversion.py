"""Cypher to turn a stored value into another type, for a change of the type of a field.

Each gives an expression of the value (`ref`) that is `null` when it cannot be converted, so
that what does not convert can be found; except `date`, which the database reports as an error.
Decimals are stored as strings; enums as the values of their members.

A value made text is the text Python makes of it (`pangloss_models.migrations.conversion`, which history's upgrade of
an old version uses): a datetime or a time as pydantic writes it (`isoformat()`, with six digits of a fraction of a
second when there is one, and `Z` for UTC), a duration as pydantic's ISO 8601 (`P1Y35DT3.5S`, `-PT1H`, `PT0S`), a float
as Python's `str` (`1e+20`, `3.0`). Neither database's `toString` writes these (Memgraph `2024-01-02T03:04:05.000000`
and `P1DT2H0M0.000000S`, Neo4j `2024-01-02T03:04:05.25` and `1.0E20`), so the text is built here: a datetime's and a
time's from the database's text, the same on both (an aware datetime's at the offset it was written at, which is kept
beside it: `written_text`); a duration's from its seconds and microseconds, which the backend gives (`MigrationDialect.duration_parts`); a float's by the backend (`MigrationDialect.float_text`), which Memgraph
cannot do (its `toString` of a float loses digits: `0.30000000000000004` is `0.3`, `1e-300` is `0`), so there the
change is refused. (`conformance/test_history_upgrade.py` holds the three to the same text)
"""

from pangloss_models import PanglossMigrationNotSupported
from pangloss_models.literals import storage_descriptor

from pangloss_cypher.dialect import MigrationDialect

SCALARS = {
    "str",
    "int",
    "float",
    "bool",
    "decimal",
    "date",
    "datetime",
    "time",
    "duration",
}


def convert_expression(
    old: dict,
    new: dict,
    ref: str,
    enums: dict[str, dict],
    mapping: dict | None = None,
    *,
    dialect: MigrationDialect,
    offset: str | None = None,
) -> tuple[str, dict]:
    """`(expression, parameters)` that converts `ref`, of the type `old`, to the type `new`.

    A type is a descriptor of the snapshot (`{"type": "int"}`, `{"type": "enum", "enum":
    "Colour"}`). `mapping` gives the member of an enum for each value, where it is not to be
    found from the enum's values. `dialect` is the backend's, for what is written as text. `offset`: the expression of
    the offset in seconds that `ref`, an aware datetime stored in UTC, was written at (the property beside it,
    `pangloss_models.literals.offset_name`; null for one in UTC or naive): its text is then the text it was written
    as, at that offset"""
    # (what is stored: a `UUID` is a `str`, a `Literal["a", "b"]` the type of its values)
    old, new = storage_descriptor(old), storage_descriptor(new)
    old_type, new_type = old["type"], new["type"]
    params: dict = {}

    if old_type == new_type and (old_type != "enum" or old["enum"] == new["enum"]):
        return ref, params

    if new_type == "enum":
        return _to_enum(old, new, ref, enums, mapping, params)

    if old_type == "enum":
        # (a member is stored as its value)
        if new_type == "str":
            # (each member's text as Python writes it, by value: a float's text is the database's own otherwise,
            # `1` for `1.0` on Memgraph)
            members = enums.get(old["enum"], {}).get("members", [])
            params["enum_text"] = [[m["value"], str(m["value"])] for m in members]
            return (
                f"coalesce(head([pg_e IN $enum_text WHERE pg_e[0] = {ref} | pg_e[1]]), toString({ref}))",
                params,
            )
        raise PanglossMigrationNotSupported(
            f"Converting an enum to {new_type} is not supported: write it by hand"
        )

    if (old_type, new_type) in (("float", "str"), ("float", "decimal")):
        text = dialect.float_text(ref)
        if text is None:
            raise PanglossMigrationNotSupported(
                f"Converting float to {new_type} is not supported on this database: its text of a float is not "
                "Python's (it loses digits); write it by hand"
            )
        return text, params

    table = {
        ("str", "int"): f"toInteger({ref})",
        ("str", "float"): f"toFloat({ref})",
        ("str", "bool"): (
            f"CASE toLower({ref}) WHEN 'true' THEN true WHEN 'false' THEN false ELSE null END"
        ),
        (
            "str",
            "decimal",
        ): f"CASE WHEN toFloat({ref}) IS NULL THEN null ELSE {ref} END",
        ("str", "date"): f"date({ref})",
        ("int", "float"): f"toFloat({ref})",
        ("int", "str"): f"toString({ref})",
        ("int", "decimal"): f"toString({ref})",
        ("int", "bool"): f"{ref} <> 0",
        ("float", "int"): f"toInteger({ref})",
        ("bool", "str"): f"toString({ref})",
        ("bool", "int"): f"CASE WHEN {ref} THEN 1 ELSE 0 END",
        ("decimal", "str"): ref,
        ("decimal", "float"): f"toFloat({ref})",
        ("decimal", "int"): f"toInteger({ref})",
        ("date", "str"): f"toString({ref})",
        ("datetime", "str"): (
            written_text(ref, offset) if offset else temporal_text(ref, 19)
        ),
        ("time", "str"): temporal_text(ref, 8),
        ("duration", "str"): duration_text(ref, dialect.duration_parts(ref)),
    }
    try:
        return table[(old_type, new_type)], params
    except KeyError:
        raise PanglossMigrationNotSupported(
            f"Converting {old_type} to {new_type} is not supported: write it by hand"
        ) from None


def bound(name: str, value: str, body: str) -> str:
    """`body`, in which `name` is `value` (worked out once)"""
    return f"[{name} IN [{value}] | {body}][0]"


DIGITS = "['0', '1', '2', '3', '4', '5', '6', '7', '8', '9']"


def kept_digits(text: str) -> str:
    """How many characters of `text` (digits) are left when the zeros at its end are taken away"""
    return f"reduce(k = 0, i IN range(0, size({text}) - 1) | CASE WHEN substring({text}, i, 1) <> '0' THEN i + 1 ELSE k END)"


def temporal_text(ref: str, head: int) -> str:
    """A datetime's (`head` 19, `2024-01-02T03:04:05`) or a time's (8) text as pydantic writes it, from the database's:
    the fraction of a second six digits long, or none if it is nought (Memgraph writes six always, Neo4j as many as it
    needs); the offset as it is, but `Z` for UTC, and no name of a zone (`[Europe/Berlin]`)"""
    rest = bound(
        "pgc_f",
        "CASE WHEN pgc_r STARTS WITH '.' THEN substring(pgc_r, 1) ELSE '' END",
        bound(
            "pgc_n",
            f"head([i IN range(0, size(pgc_f) - 1) WHERE NOT substring(pgc_f, i, 1) IN {DIGITS}] + [size(pgc_f)])",
            bound(
                "pgc_m",
                "left(left(pgc_f, pgc_n) + '000000', 6)",
                bound(
                    "pgc_z",
                    "split(CASE WHEN pgc_r STARTS WITH '.' THEN substring(pgc_f, pgc_n) ELSE pgc_r END, '[')[0]",
                    "CASE pgc_m WHEN '000000' THEN '' ELSE '.' + pgc_m END"
                    " + CASE pgc_z WHEN '+00:00' THEN 'Z' ELSE pgc_z END",
                ),
            ),
        ),
    )
    text = bound(
        "pgc_s",
        f"toString({ref})",
        f"left(pgc_s, {head}) + " + bound("pgc_r", f"substring(pgc_s, {head})", rest),
    )
    return f"CASE WHEN {ref} IS NULL THEN null ELSE {text} END"


def offset_text(seconds: str) -> str:
    """An offset in seconds (a whole number of minutes, not 0) as pydantic writes it: `+02:00`, `-05:30`"""
    return (
        f"CASE WHEN {seconds} < 0 THEN '-' ELSE '+' END"
        f" + right('0' + toString(abs({seconds}) / 3600), 2)"
        f" + ':' + right('0' + toString(abs({seconds}) % 3600 / 60), 2)"
    )


def written_text(ref: str, offset: str) -> str:
    """The text of a datetime as it was written (pydantic's), from what is stored: `ref` in UTC and `offset`, the
    seconds of the offset it was written at (null for one in UTC or naive, whose text is the stored value's). The wall
    time at the offset is the instant and the offset added (`localDateTime`, which drops the zone), and then the
    offset's own text. (`datetime(ref)`: on Neo4j a list of maps is JSON text, and what is read of it is the text of
    the datetime, which both databases make a datetime again; a datetime is given back as it is)"""
    shifted = (
        "localDateTime(datetime(" + ref + ") + duration('PT' + toString(pgc_o) + 'S'))"
    )
    return bound(
        "pgc_o",
        offset,
        f"CASE WHEN pgc_o IS NULL OR pgc_o = 0 THEN {temporal_text(ref, 19)} "
        f"ELSE {temporal_text(shifted, 19)} + {offset_text('pgc_o')} END",
    )


def duration_text(ref: str, parts: str) -> str:
    """A duration's text as pydantic writes it (`P1Y35DT3.5S`, `-PT23H59M30S`, `PT0S`: a year is 365 days, a
    fraction of a second has no zeros at its end), from `parts`, `[seconds, microseconds]` whose sum it is (the two of
    the same sign or not; null if it is not one a `timedelta` can be)"""
    # (made of the same sign: then `pgc_a` whole seconds and `pgc_u` microseconds, both positive, and whether negative)
    same_sign = bound(
        "pgc_p",
        parts,
        bound(
            "pgc_q",
            "CASE WHEN pgc_p[0] > 0 AND pgc_p[1] < 0 THEN [pgc_p[0] - 1, pgc_p[1] + 1000000]"
            " WHEN pgc_p[0] < 0 AND pgc_p[1] > 0 THEN [pgc_p[0] + 1, pgc_p[1] - 1000000]"
            " ELSE pgc_p END",
            "[abs(pgc_q[0]), abs(pgc_q[1]), pgc_q[0] < 0 OR pgc_q[1] < 0]",
        ),
    )
    fraction = bound(
        "pgc_m",
        "right('00000' + toString(pgc_u), 6)",
        f"'.' + left(pgc_m, {kept_digits('pgc_m')})",
    )
    text = (
        "CASE WHEN pgc_a = 0 AND pgc_u = 0 THEN 'PT0S' ELSE"
        " CASE WHEN pgc_g THEN '-' ELSE '' END + 'P'"
        " + CASE WHEN pgc_a / 31536000 > 0 THEN toString(pgc_a / 31536000) + 'Y' ELSE '' END"
        " + CASE WHEN pgc_a / 86400 % 365 > 0 THEN toString(pgc_a / 86400 % 365) + 'D' ELSE '' END"
        " + CASE WHEN pgc_a % 86400 > 0 OR pgc_u > 0 THEN 'T'"
        " + CASE WHEN pgc_a % 86400 / 3600 > 0 THEN toString(pgc_a % 86400 / 3600) + 'H' ELSE '' END"
        " + CASE WHEN pgc_a % 3600 / 60 > 0 THEN toString(pgc_a % 3600 / 60) + 'M' ELSE '' END"
        " + CASE WHEN pgc_a % 60 > 0 OR pgc_u > 0 THEN toString(pgc_a % 60)"
        f" + CASE WHEN pgc_u > 0 THEN {fraction} ELSE '' END + 'S' ELSE '' END"
        " ELSE '' END END"
    )
    body = bound(
        "pgc_d",
        same_sign,
        bound(
            "pgc_a",
            "pgc_d[0]",
            bound("pgc_u", "pgc_d[1]", bound("pgc_g", "pgc_d[2]", text)),
        ),
    )
    return f"CASE WHEN {ref} IS NULL OR {parts} IS NULL THEN null ELSE {body} END"


def python_float_text(text: str) -> str:
    """A float's text as Python's `str` writes it (`1e+20`, `1e-05`, `0.0001`, `3.0`, `nan`, `inf`), from `text`, the
    text of a backend that writes the shortest digits that are the float again, plainly or as `1.2E-7` (Java's,
    Neo4j's: `1.0E20`, `3.0`, `NaN`, `Infinity`)"""
    # the digits (`pgc_d`, no zeros at either end) and the power of ten of the first (`pgc_e`)
    digits = bound(
        "pgc_u",
        "CASE WHEN pgc_t STARTS WITH '-' THEN substring(pgc_t, 1) ELSE pgc_t END",
        bound(
            "pgc_x",
            "split(pgc_u, 'E')",
            bound(
                "pgc_i",
                "split(pgc_x[0], '.')[0]",
                bound(
                    "pgc_w",
                    "pgc_i + coalesce(split(pgc_x[0], '.')[1], '')",
                    bound(
                        "pgc_z",
                        "head([i IN range(0, size(pgc_w) - 1) WHERE substring(pgc_w, i, 1) <> '0'] + [size(pgc_w)])",
                        bound(
                            "pgc_v",
                            "substring(pgc_w, pgc_z)",
                            "[left(pgc_v, "
                            + kept_digits("pgc_v")
                            + "), size(pgc_i) - 1 - pgc_z + coalesce(toInteger(pgc_x[1]), 0)]",
                        ),
                    ),
                ),
            ),
        ),
    )
    zeros = "reduce(z = '', i IN range(1, {n}) | z + '0')"
    formatted = bound(
        "pgc_d",
        "pgc_y[0]",
        bound(
            "pgc_e",
            "pgc_y[1]",
            "CASE WHEN pgc_e < -4 OR pgc_e >= 16 THEN"
            " left(pgc_d, 1) + CASE WHEN size(pgc_d) > 1 THEN '.' + substring(pgc_d, 1) ELSE '' END"
            " + 'e' + CASE WHEN pgc_e < 0 THEN '-' ELSE '+' END"
            " + CASE WHEN abs(pgc_e) < 10 THEN '0' ELSE '' END + toString(abs(pgc_e))"
            " WHEN pgc_e < 0 THEN '0.' + " + zeros.format(n="-pgc_e - 1") + " + pgc_d"
            " WHEN size(pgc_d) > pgc_e + 1 THEN left(pgc_d, pgc_e + 1) + '.' + substring(pgc_d, pgc_e + 1)"
            " ELSE pgc_d + "
            + zeros.format(n="pgc_e + 1 - size(pgc_d)")
            + " + '.0' END",
        ),
    )
    return bound(
        "pgc_t",
        text,
        "CASE pgc_t WHEN 'NaN' THEN 'nan' WHEN 'Infinity' THEN 'inf' WHEN '-Infinity' THEN '-inf'"
        " WHEN '0.0' THEN '0.0' WHEN '-0.0' THEN '-0.0' ELSE"
        " CASE WHEN pgc_t STARTS WITH '-' THEN '-' ELSE '' END + "
        + bound("pgc_y", digits, formatted)
        + " END",
    )


def _to_enum(old, new, ref, enums, mapping, params) -> tuple[str, dict]:
    """The value of a member of the new enum from a stored value. From a string: the string if it is
    the value of a member (or, for a number, its text). From another enum: the member of the same
    name, unless `mapping` (old member name to new member name) says otherwise. From another enum or
    a float the stored value is matched by its value, not its text (which each database writes otherwise
    than Python: Memgraph `1` for `1.0`, Neo4j `1.0E20` for `1e+20`), so a float is the member of the
    same number"""
    members = enums.get(new["enum"], {}).get("members", [])
    by_name = {m["name"]: m["value"] for m in members}
    if old["type"] in ("enum", "float"):
        by_value: list[list[object]] = []
        if old["type"] == "enum":
            before = enums.get(old["enum"], {}).get("members", [])
            for member in before:
                if member["name"] in by_name:
                    by_value.append([member["value"], by_name[member["name"]]])
            for old_name, new_name in (mapping or {}).items():
                source = next(
                    (m["value"] for m in before if m["name"] == old_name), None
                )
                if source is None or new_name not in by_name:
                    raise PanglossMigrationNotSupported(
                        f"The mapping {old_name!r} -> {new_name!r} is not between members of "
                        f"{old['enum']} and {new['enum']}"
                    )
                # (a mapping is said after the names, and wins)
                by_value.insert(0, [source, by_name[new_name]])
        else:
            for value in by_name.values():
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    by_value.append([value, value])
            for old_value, new_name in (mapping or {}).items():
                if new_name not in by_name:
                    raise PanglossMigrationNotSupported(
                        f"{new_name!r} is not a member of {new['enum']}"
                    )
                by_value.insert(0, [float(old_value), by_name[new_name]])
        params["enum_pairs"] = by_value
        expression = f"head([pg_e IN $enum_pairs WHERE pg_e[0] = {ref} | pg_e[1]])"
        return expression, params

    pairs: dict[str, object] = {str(value): value for value in by_name.values()}
    for old_value, new_name in (mapping or {}).items():
        if new_name not in by_name:
            raise PanglossMigrationNotSupported(
                f"{new_name!r} is not a member of {new['enum']}"
            )
        pairs[str(old_value)] = by_name[new_name]

    params["enum_map"] = pairs
    expression = f"CASE WHEN toString({ref}) IN keys($enum_map) THEN $enum_map[toString({ref})] ELSE null END"
    return expression, params
