"""Dates, datetimes, times and durations are stored and read back rightly at every place a literal can be, on either
backend: a field, a list, an embedded object, an edge model, an annotated value and a list of them; created, read,
updated and searched by equality and by range.

The values are those the databases or the driver got wrong (found 2026-12-16): a naive datetime before 1970 with a
time of day, which Memgraph's Bolt decoder refuses by dropping the connection; one before 1970 with a fraction of a
second, which Memgraph sends back with a negative fraction that the driver cannot read; a datetime in a named zone in
summer, which the driver sent an hour out (it asks a `ZoneInfo` the offset of its own `DateTime`, and the C `zoneinfo`
reads the `fold` of that object's memory). What Pangloss stores of an aware datetime is its instant in UTC, with the
offset it was written at beside it (`born#offset`): the zone's name is not kept, on either backend, and a search
compares instants (`implementation_docs/relations.md`, "Dates and times"; the offsets at every place are
`test_datetime_offsets.py`). A time with an offset is refused when the model is validated: Memgraph has no such
type."""

import datetime
import zoneinfo
from typing import no_type_check

import pytest
from pangloss_models import (
    AnnotatedValue,
    Compare,
    Document,
    EdgeModel,
    Embedded,
    Entity,
    Items,
    ViaEdge,
    initialise,
)
from pydantic import ValidationError

from .helpers import native, run

pytestmark = pytest.mark.asyncio(loop_scope="session")

BERLIN = zoneinfo.ZoneInfo("Europe/Berlin")
UTC = datetime.UTC

# (naive: each one Memgraph got wrong, and some it did not)
NAIVE = [
    datetime.datetime(1956, 5, 7, 3, 48, 18),
    datetime.datetime(1969, 12, 31, 23, 59, 59, 500000),
    datetime.datetime(1800, 1, 1, 0, 0, 0, 1),
    datetime.datetime(1, 1, 1, 0, 0, 1),
    datetime.datetime(1969, 12, 31),
    datetime.datetime(1970, 1, 1, 0, 0, 0, 500000),
    datetime.datetime(2024, 7, 1, 3, 4, 5, 6),
]

# (aware: in a named zone in summer and in winter, an offset before 1970 with a fraction, and UTC)
AWARE = [
    datetime.datetime(2024, 7, 1, 3, 4, 5, tzinfo=BERLIN),
    datetime.datetime(2024, 1, 1, 3, 4, 5, tzinfo=BERLIN),
    datetime.datetime(
        1956,
        5,
        7,
        3,
        48,
        18,
        250000,
        tzinfo=datetime.timezone(datetime.timedelta(hours=-5)),
    ),
    datetime.datetime(1969, 12, 31, 23, 59, 59, 500000, tzinfo=UTC),
]


def same(read, given):
    """The same value: for an aware datetime the same instant, the same offset and the same wall time"""
    assert read == given, (read, given)
    if isinstance(given, datetime.datetime) and given.tzinfo is not None:
        assert read.tzinfo is not None
        assert read.utcoffset() == given.utcoffset(), (read, given)
        assert read.replace(tzinfo=None) == given.replace(tzinfo=None), (read, given)
    elif isinstance(given, datetime.datetime):
        assert read.tzinfo is None, read


@no_type_check
def declare():
    class WithCertainty[T](AnnotatedValue[T]):
        certainty: int

    class Seen(EdgeModel):
        when: datetime.datetime

    class Stamp(Embedded):
        at: datetime.datetime
        times: list[datetime.datetime]

    class Person(Entity):
        pass

    class Record(Document):
        at: datetime.datetime | None = None
        ats: list[datetime.datetime] = []
        on: datetime.date | None = None
        clock: datetime.time | None = None
        lasted: datetime.timedelta | None = None
        stamp: Stamp | None = None
        # (a relation and a list of annotated values are given always: `record`)
        seen: list[ViaEdge[Person, Seen]]
        noted: WithCertainty[datetime.datetime] | None = None
        noted_often: list[WithCertainty[datetime.datetime]]

    initialise()
    return Person, Record


def record(model, **fields):
    """A `Create` (or, with an `id`, an `Update`) of a record, with nothing in the fields not given that must be"""
    made = model.Update if "id" in fields else model.Create
    return made(**{"label": "r", "seen": [], "noted_often": [], **fields})


def everywhere(value, person):
    """A record with the value at every place a datetime can be"""
    return dict(
        at=value,
        ats=[value, datetime.datetime(2000, 1, 1, tzinfo=value.tzinfo)],
        stamp={"type": "Stamp", "at": value, "times": [value]},
        seen=[{"type": "Person", "id": person.id, "edge_properties": {"when": value}}],
        noted={"value": value, "certainty": 2},
        noted_often=[
            {"value": value, "certainty": 1},
            {"value": value, "certainty": 3},
        ],
    )


def check_everywhere(read, value):
    same(read.at, value)
    same(read.ats[0], value)
    same(read.stamp.at, value)
    same(read.stamp.times[0], value)
    same(read.seen[0].edge_properties.when, value)
    same(read.noted.value, value)
    for item in read.noted_often:
        same(item.value, value)


@no_type_check
@pytest.mark.parametrize(
    "value", NAIVE + AWARE, ids=[f"{n}" for n in range(len(NAIVE + AWARE))]
)
async def test_a_datetime_is_written_and_read_back_at_every_place(
    value, db_driver, clear_database
):
    Person, Record = declare()
    person = await Person.Create(label="P").save()

    saved = await record(Record, **everywhere(value, person)).save()
    check_everywhere(await Record.get(saved.id), value)

    # (and what the database holds is the value: a naive one as it is, an aware one its instant in UTC with the offset
    # it was written at beside it, unless that is 0)
    row = run(db_driver, "MATCH (n:Record) RETURN n.at AS at, n.`at#offset` AS offset")[
        0
    ]
    stored = native(row["at"])
    if value.tzinfo is None:
        same(stored, value)
        assert row["offset"] is None
    else:
        assert stored == value and stored.utcoffset() == datetime.timedelta(0)
        offset = int(value.utcoffset().total_seconds())
        assert row["offset"] == (offset or None)

    # (an update writes them all again)
    later = value + datetime.timedelta(hours=1, microseconds=7)
    await record(Record, id=saved.id, **everywhere(later, person)).save()
    check_everywhere(await Record.get(saved.id), later)


@no_type_check
async def test_a_datetime_in_a_named_zone_keeps_its_instant_and_offset_not_its_name(
    clear_database,
):
    _, Record = declare()
    summer = datetime.datetime(2024, 7, 1, 3, 4, 5, tzinfo=BERLIN)
    winter = datetime.datetime(2024, 1, 1, 3, 4, 5, tzinfo=BERLIN)
    for value, offset in ((summer, 2), (winter, 1)):
        saved = await record(Record, at=value).save()
        read = (await Record.get(saved.id)).at
        assert (
            read.isoformat() == f"{value.replace(tzinfo=None).isoformat()}+0{offset}:00"
        )
        assert read.astimezone(UTC) == value.astimezone(UTC)
        # (a fixed offset: the zone's name is not kept)
        assert not isinstance(read.tzinfo, zoneinfo.ZoneInfo)
        assert getattr(read.tzinfo, "zone", None) is None
        # (as JSON, what the API and the SDK give, and what history keeps of the write: the same text)
        assert f'"{read.isoformat()}"' in (await Record.get(saved.id)).model_dump_json()
        assert f'"{read.isoformat()}"' in record(Record, at=value).model_dump_json()


@no_type_check
async def test_dates_times_and_durations_are_written_and_read_back(clear_database):
    _, Record = declare()
    values = dict(
        on=datetime.date(1, 1, 1),
        clock=datetime.time(3, 4, 5, 6),
        lasted=-datetime.timedelta(days=3, hours=5, microseconds=1),
    )
    saved = await record(Record, **values).save()
    read = await Record.get(saved.id)
    assert (read.on, read.clock, read.lasted) == tuple(values.values())
    later = dict(
        on=datetime.date(1969, 12, 31),
        clock=datetime.time(23, 59, 59, 999999),
        lasted=datetime.timedelta(microseconds=1),
    )
    await record(Record, id=saved.id, **later).save()
    read = await Record.get(saved.id)
    assert (read.on, read.clock, read.lasted) == tuple(later.values())


@no_type_check
async def test_datetimes_before_1970_are_searched_by_equality_and_by_range(
    clear_database,
):
    _, Record = declare()
    values = [
        datetime.datetime(1800, 1, 1, 0, 0, 0, 1),
        datetime.datetime(1956, 5, 7, 3, 48, 18),
        datetime.datetime(1969, 12, 31, 23, 59, 59, 500000),
        datetime.datetime(2024, 7, 1, 3, 4, 5),
    ]
    for value in values:
        await record(Record, label=value.isoformat(), at=value, ats=[value]).save()

    async def find(**where):
        found = (await Record.search(Record.Where(**where))).results
        return sorted(item.label for item in found)

    for value in values:
        assert await find(at=Compare(eq=value)) == [value.isoformat()]
        assert await find(ats=Items(contains=value)) == [value.isoformat()]
    assert await find(
        at=Compare(lt=datetime.datetime(1969, 12, 31, 23, 59, 59, 500000))
    ) == [values[0].isoformat(), values[1].isoformat()]
    assert await find(
        at=Compare(
            between=(
                datetime.datetime(1956, 5, 7, 3, 48, 18),
                datetime.datetime(1969, 12, 31, 23, 59, 59, 600000),
            )
        )
    ) == [values[1].isoformat(), values[2].isoformat()]
    assert await find(at=Compare(gte=datetime.datetime(1969, 12, 31, 23, 59, 59))) == [
        values[2].isoformat(),
        values[3].isoformat(),
    ]


@no_type_check
async def test_aware_datetimes_are_searched_by_instant_and_offset(clear_database):
    _, Record = declare()
    summer = datetime.datetime(2024, 7, 1, 3, 4, 5, tzinfo=BERLIN)
    await record(Record, label="summer", at=summer).save()

    async def find(**where):
        return [
            item.label for item in (await Record.search(Record.Where(**where))).results
        ]

    assert await find(at=Compare(eq=summer)) == ["summer"]
    # (the same offset, without the zone's name)
    plus_two = datetime.timezone(datetime.timedelta(hours=2))
    assert await find(at=Compare(eq=summer.replace(tzinfo=plus_two))) == ["summer"]
    # (a range is of instants)
    assert await find(
        at=Compare(lt=datetime.datetime(2024, 7, 1, 1, 4, 6, tzinfo=UTC))
    ) == ["summer"]
    assert await find(
        at=Compare(gt=datetime.datetime(2024, 7, 1, 1, 4, 4, tzinfo=UTC))
    ) == ["summer"]
    assert (
        await find(at=Compare(lt=datetime.datetime(2024, 7, 1, 1, 4, 4, tzinfo=UTC)))
        == []
    )
    # (and the same instant at another offset is the same value, on both databases: what is stored, and what is
    # searched for, is the instant in UTC. Said in `implementation_docs/relations.md`, "Dates and times")
    same_instant = datetime.datetime(2024, 7, 1, 1, 4, 5, tzinfo=UTC)
    assert await find(at=Compare(eq=same_instant)) == ["summer"]
    assert await find(at=Compare(gt=same_instant)) == []


@no_type_check
async def test_a_time_with_an_offset_is_refused_when_validated_at_every_place(
    clear_database,
):
    Person, Record = declare()

    class Timed(EdgeModel):
        at: datetime.time

    class Opening(Embedded):
        opens: datetime.time
        also: list[datetime.time]

    class Shop(Document):
        opens: datetime.time | None = None
        hours: list[datetime.time] = []
        opening: Opening | None = None
        visited: list[ViaEdge[Person, Timed]]

    initialise()
    aware = datetime.time(9, 0, tzinfo=datetime.timezone(datetime.timedelta(hours=2)))
    naive = datetime.time(9, 0)
    for given in (
        dict(opens=aware),
        dict(hours=[naive, aware]),
        dict(opening={"type": "Opening", "opens": aware, "also": []}),
        dict(opening={"type": "Opening", "opens": naive, "also": [aware]}),
        dict(
            visited=[
                {"type": "Person", "id": "0" * 32, "edge_properties": {"at": aware}}
            ]
        ),
    ):
        with pytest.raises(ValidationError, match="time with an offset"):
            Shop.Create(**{"label": "s", "visited": [], **given})
    # (a naive time is taken)
    Shop.Create(label="s", opens=naive, hours=[naive], visited=[])


@no_type_check
async def test_the_times_pangloss_keeps_are_utc_instants_whatever_the_local_zone(
    db_driver, clear_database, monkeypatch
):
    """`created_when`, `updated_when` and a deletion's time are written as `datetime.now(UTC)` and read back aware, at
    offset 0: the zone of the process (here Berlin, with its summer time) plays no part, so a change of the clocks
    changes nothing"""
    import time

    monkeypatch.setenv("TZ", "Europe/Berlin")
    time.tzset()
    try:
        _, Record = declare()
        before = datetime.datetime.now(UTC)
        saved = await record(Record).save()
        await record(Record, id=saved.id, label="again").save()
        read = await Record.get(saved.id)
        await Record.delete(saved.id)
        after = datetime.datetime.now(UTC)

        for when in (read.meta.created_when, read.meta.updated_when):
            assert when.utcoffset() == datetime.timedelta(0), when
            assert before <= when <= after
        assert read.meta.created_when <= read.meta.updated_when
        stored = run(
            db_driver,
            """
            MATCH (d:PGDeletion)-[:is_deletion_of]->(n {id: $id}) RETURN d.deleted_when AS deleted
            """,
            id=str(saved.id),
        )[0]["deleted"]
        deleted = native(stored)
        assert deleted.utcoffset() == datetime.timedelta(0)
        assert read.meta.updated_when <= deleted <= after
    finally:
        monkeypatch.undo()
        time.tzset()
