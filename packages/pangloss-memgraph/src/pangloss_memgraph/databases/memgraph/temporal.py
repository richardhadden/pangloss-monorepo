"""Datetimes before 1970 through Memgraph's Bolt, both ways (`implementation_docs/memgraph.md`, "Faults to report").

Measured on Memgraph 3.14.0 with the Python driver 6.2.0 (2026-12-16):

- **sent**: a naive datetime (a Bolt `LocalDateTime`, seconds and nanoseconds since 1970) whose seconds are below 0 and
  not a whole number of days (`1956-05-07T03:48:18`, `1969-12-31T23:59:59`) is refused by Memgraph's decoder, which
  drops the connection: the driver tries again and gives up with `ServiceUnavailable`. Midnight before 1970 is taken,
  with a fraction too; an aware datetime (a `DateTime` with an offset) is taken at any time.
- **received**: a datetime before 1970 with a fraction of a second, naive or aware, is sent by Memgraph with its seconds
  rounded towards 0 and the fraction below 0 (`1800-01-01T00:00:00.000001` as `-5364662399, -999999000`), which Bolt
  does not allow: the driver refuses the record (`BrokenRecordError`, "Nanosecond out of range").

So a query whose parameters hold a naive datetime before 1970 is sent with that value as its ISO text, and the
query is given an expression in place of the parameter that makes the value again in Memgraph (`localDateTime(text)`):
`safe_query`, called by the transaction the dialect gives (`TemporalTransaction`). What the parameters are is
otherwise left alone, and a query without such a value is sent as it is. And what the driver reads is mended before
it is read (`install`), for both directions of the fault to be Memgraph's alone to mend."""

import datetime
import re
from typing import Any

import neo4j
import neo4j.time

EPOCH = datetime.datetime(1970, 1, 1)
NANOSECONDS = 1_000_000_000


def refused(value: Any) -> bool:
    """A value Memgraph's decoder may refuse: a naive datetime before 1970, Python's or the driver's own
    (`neo4j.time.DateTime`, which a value read is, and may be sent again: a migration's rewrite of annotated values
    does). (Only those with a time of day are refused; midnight is sent as text too, so the rule is simple and the same
    for every value of a field)"""
    if isinstance(value, neo4j.time.DateTime):
        return value.tzinfo is None and value.year < EPOCH.year
    return (
        isinstance(value, datetime.datetime) and value.tzinfo is None and value < EPOCH
    )


def text_of(value: Any) -> str:
    """The ISO text of a naive datetime, Python's or the driver's (its nanoseconds cut to microseconds, which is what
    Memgraph keeps)"""
    if isinstance(value, neo4j.time.DateTime):
        value = value.to_native()
    return value.isoformat()


def holds_refused(value: Any) -> bool:
    if isinstance(value, dict):
        return any(holds_refused(v) for v in value.values())
    if isinstance(value, (list, tuple)):
        return any(holds_refused(v) for v in value)
    return refused(value)


def key(name: str) -> str:
    return "`" + name.replace("`", "``") + "`"


def rebuilt(value: Any, ref: str, depth: int = 0) -> tuple[Any, str]:
    """What is sent for `value` (which holds a refused datetime), and a Cypher expression that makes the value again
    from what is sent, which is at `ref`"""
    if refused(value):
        return text_of(value), f"localDateTime({ref})"
    if isinstance(value, dict):
        sent: dict[str, Any] = {}
        entries = []
        for name, item in value.items():
            at = f"{ref}.{key(name)}"
            if holds_refused(item):
                sent[name], expression = rebuilt(item, at, depth + 1)
            else:
                sent[name], expression = item, at
            entries.append(f"{key(name)}: {expression}")
        return sent, "{" + ", ".join(entries) + "}"
    # (a list: only its items that hold one are made again, by their places; items of one shape, the rows of a
    # statement of one class, share an expression, so the query grows with the shapes, not the rows. The list and
    # each item are bound to a variable once: Memgraph takes a measurable time over each `$rows[i]`, 2026-12-17)
    whole, index, item = f"pg_l{depth}", f"pg_t{depth}", f"pg_v{depth}"
    items = []
    places: dict[str, list[int]] = {}
    for place, value_item in enumerate(value):
        if holds_refused(value_item):
            sent_item, expression = rebuilt(value_item, item, depth + 1)
            places.setdefault(expression, []).append(place)
            items.append(sent_item)
        else:
            items.append(value_item)
    cases = " ".join(
        f"WHEN {index} IN {where} THEN {expression}"
        for expression, where in places.items()
    )
    return items, (
        f"[{whole} IN [{ref}] | [{index} IN range(0, size({whole}) - 1) | "
        f"[{item} IN [{whole}[{index}]] | CASE {cases} ELSE {item} END][0]]][0]"
    )


def safe_query(query: str, parameters: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """The query and its parameters as Memgraph can take them: each parameter that holds a naive datetime before 1970
    sent with it as text, and the parameter in the query replaced by an expression that makes it again"""
    expressions: dict[str, str] = {}
    sent = dict(parameters)
    for name, value in parameters.items():
        if holds_refused(value):
            sent[name], expressions[name] = rebuilt(value, f"${name}")
    if not expressions:
        return query, parameters
    pattern = re.compile(
        r"\$(" + "|".join(re.escape(name) for name in expressions) + r")\b"
    )
    return pattern.sub(lambda m: f"({expressions[m[1]]})", query), sent


class TemporalTransaction:
    """A transaction whose queries are sent as `safe_query` makes them"""

    def __init__(self, tx: Any) -> None:
        self._tx = tx

    async def run(self, query: Any, parameters: Any = None, **kwargs: Any) -> Any:
        given = {**(parameters or {}), **kwargs}
        if not given:
            return await self._tx.run(query)
        if isinstance(query, neo4j.Query):
            text, sent = safe_query(str(query.text), given)
            query = neo4j.Query(text, query.metadata, query.timeout)  # ty: ignore[invalid-argument-type]
        else:
            query, sent = safe_query(query, given)
        return await self._tx.run(query, sent)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._tx, name)


def normalised(hydrate: Any) -> Any:
    """The driver's reading of a datetime, given what Memgraph sends before 1970 with a fraction (seconds rounded
    towards 0, the fraction below 0) as Bolt has it (seconds rounded down, the fraction from 0 to a second)"""

    def hydrate_datetime(seconds: int, nanoseconds: int, *rest: Any) -> Any:
        if nanoseconds < 0:
            seconds, nanoseconds = seconds - 1, nanoseconds + NANOSECONDS
        return hydrate(seconds, nanoseconds, *rest)

    hydrate_datetime.pangloss_normalised = True  # ty: ignore[unresolved-attribute]
    return hydrate_datetime


def install() -> None:
    """Mend the driver's reading of datetimes, for every connection it makes after (a connection's table of readers is
    made from these functions when it opens). Only a value Bolt does not allow is read otherwise: Neo4j's are as they
    were. (The driver has no way to add a reader: these are its own modules, `neo4j._codec.hydration`; a test fails if
    they move, `test_memgraph_temporal.py`)"""
    from neo4j._codec.hydration.v1 import temporal as v1
    from neo4j._codec.hydration.v2 import temporal as v2

    for module in (v1, v2):
        if not getattr(module.hydrate_datetime, "pangloss_normalised", False):
            module.hydrate_datetime = normalised(module.hydrate_datetime)
