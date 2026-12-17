"""An aware datetime is stored as its instant in UTC, with the offset it was written at beside it (`born` and
`born#offset`, `pangloss_models.literals.offset_name`), at every place a datetime can be: a field of a head, of a
nested document, of an embedded object, a list (a list of offsets beside it), an edge model's value, an annotated
value's map, a `TypedDict`'s map, a `DBField`. A read gives back the datetime at the offset it was written at; a search
and an order go by the instant, on both backends (each database compares two datetimes at different offsets by their
wall times: `03:00+02:00` is not `01:00Z`). An offset with seconds is refused when the model is validated, as its JSON
cannot say it. A bulk load stores the same. (`implementation_docs/relations.md`, "Dates and times"; the migrations are
`test_migrations_datetime_offsets.py`, history `test_history_datetime_offsets.py`)"""

import datetime
import zoneinfo
from typing import Annotated, TypedDict, no_type_check

import pytest
from pangloss_models import (
    AnnotatedValue,
    Compare,
    DBField,
    Document,
    EdgeModel,
    Embedded,
    Entity,
    Items,
    OrderBy,
    PanglossSearchError,
    PanglossVersionConflictError,
    ViaEdge,
    create_validator,
    initialise,
    update_validator,
)
from pangloss_models.literals import MixedZonesError, OffsetInSecondsError
from pangloss_testing.backends import under_test
from pydantic import ValidationError

from .helpers import native, run

pytestmark = pytest.mark.asyncio(loop_scope="session")


def offset(hours: int = 0, minutes: int = 0, seconds: int = 0) -> datetime.timezone:
    return datetime.timezone(
        datetime.timedelta(hours=hours, minutes=minutes, seconds=seconds)
    )


UTC = datetime.UTC
PLUS_TWO = offset(2)
MINUS_FIVE_THIRTY = offset(-5, -30)

# (written at +02:00; before 1970 at -05:30 with a fraction of a second; in UTC; naive)
WRITTEN = [
    datetime.datetime(2024, 7, 1, 3, 4, 5, tzinfo=PLUS_TWO),
    datetime.datetime(1956, 5, 7, 3, 48, 18, 250000, tzinfo=MINUS_FIVE_THIRTY),
    datetime.datetime(2024, 7, 1, 1, 4, 5, tzinfo=UTC),
    datetime.datetime(1956, 5, 7, 3, 48, 18),
]


def same(read, given):
    """The same datetime as written: the same instant, offset and wall time (or naive, and equal)"""
    assert read == given, (read, given)
    if given.tzinfo is None:
        assert read.tzinfo is None, read
        return
    assert read.utcoffset() == given.utcoffset(), (read, given)
    assert read.replace(tzinfo=None) == given.replace(tzinfo=None), (read, given)
    # (and its JSON, what the API, the SDK and history give, is the text it was written as)
    assert read.isoformat() == given.isoformat()


class Stamped(TypedDict):
    at: datetime.datetime
    times: list[datetime.datetime]


@no_type_check
def declare():
    class WithCertainty[T](AnnotatedValue[T]):
        certainty: int
        noted_when: datetime.datetime | None = None

    class Seen(EdgeModel):
        when: datetime.datetime
        whens: list[datetime.datetime] = []

    class Stamp(Embedded):
        at: datetime.datetime
        times: list[datetime.datetime]

    class Person(Entity):
        born: datetime.datetime | None = None

    class Part(Document):
        at: datetime.datetime | None = None

    class Record(Document):
        at: datetime.datetime | None = None
        ats: list[datetime.datetime] = []
        stamp: Stamp | None = None
        stamped: Stamped | None = None
        parts: list[Part]
        seen: list[ViaEdge[Person, Seen]]
        noted: WithCertainty[datetime.datetime] | None = None
        noted_often: list[WithCertainty[datetime.datetime]]
        kept: Annotated[datetime.datetime | None, DBField] = None

        @create_validator
        def keep(self):
            self.kept = self.at

        @update_validator
        def keep_again(self):
            self.kept = self.at

    initialise()
    return Person, Record


def record(model, **fields):
    """A `Create` (or, with an `id`, an `Update`) of a record, with nothing in the fields not given that must be"""
    made = model.Update if "id" in fields else model.Create
    return made(**{"label": "r", "parts": [], "seen": [], "noted_often": [], **fields})


def everywhere(value, person, other=None):
    """A record with `value` at every place a datetime can be (and `other` beside it in the lists)"""
    other = other or value
    return dict(
        at=value,
        ats=[value, other],
        stamp={"type": "Stamp", "at": value, "times": [other, value]},
        stamped={"at": value, "times": [value, other]},
        parts=[{"type": "Part", "label": "p", "at": value}],
        seen=[
            {
                "type": "Person",
                "id": person.id,
                "edge_properties": {"when": value, "whens": [other, value]},
            }
        ],
        noted={"value": value, "certainty": 2, "noted_when": other},
        noted_often=[
            {"value": value, "certainty": 1},
            {"value": other, "certainty": 3, "noted_when": value},
        ],
    )


def check_everywhere(read, value, other=None):
    """(Not `kept`, a `DBField`: no view has it. What is stored of it is in the test of the stored values)"""
    other = other or value
    same(read.at, value)
    same(read.ats[0], value)
    same(read.ats[1], other)
    same(read.stamp.at, value)
    same(read.stamp.times[0], other)
    same(read.stamp.times[1], value)
    same(read.stamped["at"], value)
    same(read.stamped["times"][1], other)
    same(read.parts[0].at, value)
    same(read.seen[0].edge_properties.when, value)
    same(read.seen[0].edge_properties.whens[0], other)
    same(read.noted.value, value)
    same(read.noted.noted_when, other)
    same(read.noted_often[0].value, value)
    same(read.noted_often[1].value, other)
    same(read.noted_often[1].noted_when, value)


@no_type_check
@pytest.mark.parametrize("value", WRITTEN, ids=["plus-two", "old", "utc", "naive"])
async def test_a_datetime_is_read_back_at_the_offset_it_was_written_at_at_every_place(
    value, clear_database
):
    Person, Record = declare()
    person = await Person.Create(label="P", born=value).save()
    same((await Person.get(person.id)).born, value)
    # (beside a value at another offset, in the lists and maps: each keeps its own)
    other = (
        datetime.datetime(2000, 1, 1, 12, tzinfo=MINUS_FIVE_THIRTY)
        if value.tzinfo
        else datetime.datetime(2000, 1, 1, 12)
    )

    saved = await record(Record, **everywhere(value, person, other)).save()
    check_everywhere(await Record.get(saved.id), value, other)

    # (an update writes them all again, at another offset)
    later = value + datetime.timedelta(hours=1, microseconds=7)
    if value.tzinfo is not None:
        later = later.astimezone(offset(9, 30))
    await record(Record, id=saved.id, **everywhere(later, person, other)).save()
    check_everywhere(await Record.get(saved.id), later, other)


@no_type_check
async def test_what_is_stored_is_the_instant_in_utc_with_the_offset_beside_it(
    db_driver, clear_database
):
    Person, Record = declare()
    person = await Person.Create(label="P").save()
    written, other = WRITTEN[0], WRITTEN[2]
    await record(Record, **everywhere(written, person, other)).save()

    node = run(db_driver, "MATCH (n:Record) RETURN n")[0]["n"]
    at = native(node["at"])
    assert at == written and at.utcoffset() == datetime.timedelta(0)
    assert node["at#offset"] == 7200
    # (a list of offsets beside a list: 0 for one in UTC)
    assert [native(v).utcoffset() for v in node["ats"]] == [datetime.timedelta(0)] * 2
    assert node["ats#offset"] == [7200, 0]
    assert node["kept#offset"] == 7200
    # (in a map, a key beside the key: an annotated value, a list of them, a TypedDict)
    assert node["noted"]["value#offset"] == 7200
    assert "noted_when#offset" not in node["noted"]
    assert [item.get("value#offset") for item in node["noted_often"]] == [7200, None]
    assert node["noted_often"][1]["noted_when#offset"] == 7200
    assert node["stamped"]["at#offset"] == 7200
    assert node["stamped"]["times#offset"] == [7200, 0]
    # (no other property of a node is of no field)
    assert sorted(k for k in node if k.endswith("#offset")) == [
        "at#offset",
        "ats#offset",
        "kept#offset",
    ]

    edge = run(
        db_driver,
        "MATCH (:Record)-[e:seen]->(:Person) RETURN properties(e) AS e",
    )[0]["e"]
    assert native(edge["when"]).utcoffset() == datetime.timedelta(0)
    assert (edge["when#offset"], edge["whens#offset"]) == (7200, [0, 7200])
    (stamp,) = run(db_driver, "MATCH (n:Stamp) RETURN n")
    assert stamp["n"]["at#offset"] == 7200
    (part,) = run(db_driver, "MATCH (n:Part) RETURN n")
    assert part["n"]["at#offset"] == 7200

    # (a datetime written in UTC, or naive, has nothing beside it)
    await record(Record, label="utc", at=other, ats=[other]).save()
    await record(Record, label="naive", at=WRITTEN[3], ats=[WRITTEN[3]]).save()
    for label in ("utc", "naive"):
        (row,) = run(
            db_driver, "MATCH (n:Record {label: $label}) RETURN n", label=label
        )
        assert not [k for k in row["n"] if k.endswith("#offset")], row


@no_type_check
async def test_a_search_and_an_order_go_by_the_instant_whatever_the_offset(
    clear_database,
):
    _, Record = declare()
    # (by their wall times the order is c, b, a; by their instants a, b, c)
    a = datetime.datetime(2024, 7, 1, 3, 0, tzinfo=PLUS_TWO)  # 01:00Z
    b = datetime.datetime(2024, 7, 1, 1, 30, tzinfo=UTC)  # 01:30Z
    c = datetime.datetime(2024, 6, 30, 21, 0, tzinfo=MINUS_FIVE_THIRTY)  # 02:30Z
    for label, value in (("a", a), ("b", b), ("c", c)):
        await record(Record, label=label, at=value, ats=[value]).save()

    async def find(**where):
        found = (await Record.search(Record.Where(**where))).results
        return sorted(item.label for item in found)

    def at(value, tz):
        return value.astimezone(tz)

    assert await find(at=Compare(eq=at(a, UTC))) == ["a"]
    assert await find(at=Compare(eq=at(a, MINUS_FIVE_THIRTY))) == ["a"]
    assert await find(at=Compare(ne=at(a, offset(9)))) == ["b", "c"]
    assert await find(at=Compare(in_=[at(b, offset(9)), at(c, UTC)])) == ["b", "c"]
    assert await find(
        at=Compare(lt=datetime.datetime(2024, 7, 1, 1, 45, tzinfo=UTC))
    ) == ["a", "b"]
    assert await find(at=Compare(gte=at(b, PLUS_TWO))) == ["b", "c"]
    assert await find(at=Compare(between=(at(a, offset(-1)), at(b, offset(1))))) == [
        "a",
        "b",
    ]
    assert await find(ats=Items(contains=at(c, PLUS_TWO))) == ["c"]
    assert await find(ats=Items(contains_any=[at(a, UTC), at(c, UTC)])) == ["a", "c"]

    async def ordered(direction):
        found = await Record.search(
            None, order_by=[OrderBy(field="at", direction=direction)]
        )
        return [item.label for item in found.results]

    assert await ordered("asc") == ["a", "b", "c"]
    assert await ordered("desc") == ["c", "b", "a"]


@no_type_check
async def test_a_naive_value_and_an_aware_one_are_never_equal_nor_ordered(
    clear_database,
):
    """As before: the databases do not compare a local datetime with one with an offset. Equality is false (so `ne` is
    true), and an order (`lt`, `gte`, `between`) is null, which matches nothing. An aware value given for a search of
    naive values is not made naive, nor the other way round"""
    _, Record = declare()
    naive = datetime.datetime(2024, 7, 1, 1, 4, 5)
    aware = datetime.datetime(2024, 7, 1, 1, 4, 5, tzinfo=UTC)
    await record(Record, label="naive", at=naive).save()
    await record(Record, label="aware", at=aware.astimezone(PLUS_TWO)).save()

    async def find(**where):
        found = (await Record.search(Record.Where(**where))).results
        return sorted(item.label for item in found)

    assert await find(at=Compare(eq=aware)) == ["aware"]
    assert await find(at=Compare(eq=naive)) == ["naive"]
    assert await find(at=Compare(ne=aware)) == ["naive"]
    assert await find(at=Compare(ne=naive)) == ["aware"]
    assert await find(at=Compare(lt=aware + datetime.timedelta(days=1))) == ["aware"]
    assert await find(at=Compare(lt=naive + datetime.timedelta(days=1))) == ["naive"]
    assert await find(at=Compare(gte=aware - datetime.timedelta(days=1))) == ["aware"]
    assert await find(
        at=Compare(
            between=(naive - datetime.timedelta(1), naive + datetime.timedelta(1))
        )
    ) == ["naive"]


@no_type_check
async def test_an_offset_with_seconds_is_refused_at_every_place_and_searched_by_instant(
    clear_database,
):
    Person, Record = declare()
    person = await Person.Create(label="P").save()
    seconds = datetime.datetime(1900, 1, 1, 12, tzinfo=offset(0, 19, 32))
    # (a zone's mean time, before it took an offset of whole minutes: Dublin's until 1916)
    dublin = datetime.datetime(
        1900, 1, 1, 12, tzinfo=zoneinfo.ZoneInfo("Europe/Dublin")
    )
    assert dublin.utcoffset() == -datetime.timedelta(minutes=25, seconds=21)
    fine = datetime.datetime(1900, 1, 1, 12, tzinfo=UTC)
    for value in (seconds, dublin):
        places = everywhere(fine, person)
        for name, given in (
            ("at", {"at": value}),
            ("ats", {"ats": [fine, value]}),
            ("stamped", {"stamped": {"at": fine, "times": [value]}}),
            ("noted", {"noted": {"value": value, "certainty": 1}}),
            (
                "noted_often",
                {"noted_often": [{"value": fine, "certainty": 1, "noted_when": value}]},
            ),
            ("stamp", {"stamp": {"type": "Stamp", "at": value, "times": []}}),
            ("parts", {"parts": [{"type": "Part", "label": "p", "at": value}]}),
            (
                "seen",
                {
                    "seen": [
                        {
                            "type": "Person",
                            "id": person.id,
                            "edge_properties": {"when": value},
                        }
                    ]
                },
            ),
        ):
            with pytest.raises(
                ValidationError, match="whole number of minutes"
            ) as refused:
                record(Record, **{**places, **given})
            assert any(
                isinstance(error.get("ctx", {}).get("error"), OffsetInSecondsError)
                for error in refused.value.errors()
            ), name
        with pytest.raises(ValidationError, match="whole number of minutes"):
            Person.Create(label="Q", born=value)

    # (a search may be given one: it is the instant that is compared)
    saved = await record(Record, label="noon", at=fine).save()
    assert [
        item.id
        for item in (
            await Record.search(
                Record.Where(at=Compare(eq=fine.astimezone(offset(0, 19, 32))))
            )
        ).results
    ] == [saved.id]


@no_type_check
async def test_an_update_of_the_offset_alone_is_a_change_though_a_search_finds_both(
    db_driver, clear_database
):
    _, Record = declare()
    written = datetime.datetime(2024, 7, 1, 3, 4, 5, tzinfo=PLUS_TWO)
    in_utc = written.astimezone(UTC)
    saved = await record(Record, at=written).save()

    updated = await record(Record, id=saved.id, at=in_utc).save(expected_version=1)
    read = await Record.get(saved.id)
    same(read.at, in_utc)
    assert read.meta.version == 2
    # (the stored instant is the same, and what was beside it is gone)
    (row,) = run(db_driver, "MATCH (n:Record) RETURN n")
    assert native(row["n"]["at"]) == written
    assert "at#offset" not in row["n"]
    # (an update based on the version before is refused: it is stale)
    with pytest.raises(PanglossVersionConflictError):
        await record(Record, id=saved.id, at=written).save(expected_version=1)
    # (and to a search they are one value)
    for value in (written, in_utc):
        found = await Record.search(Record.Where(at=Compare(eq=value)))
        assert [item.id for item in found.results] == [updated.id]


@no_type_check
async def test_a_bulk_load_stores_and_reads_what_a_write_does(
    db_driver, clear_database
):
    """`pangloss memgraph bulk-load` and Neo4j's: the records of a file, as JSON text, written inside the backend's
    `bulk_ingest`. (An entity a file makes cannot be referred to by another of its records, but by an id the class
    lets a create give: the edges' values are written by the same plan, and are tested above)"""
    from pangloss_models.bulk_upload import upload

    Person, Record = declare()
    bulk = under_test().module("bulk")
    records = [
        (
            1,
            {
                "type": "Person",
                "label": "P",
                "born": "1956-05-07T03:48:18.250000-05:30",
            },
        ),
        (
            2,
            {
                "type": "Record",
                "label": "r",
                "at": "2024-07-01T03:04:05+02:00",
                "ats": ["2024-07-01T03:04:05+02:00", "2024-07-01T01:04:05Z"],
                "parts": [],
                "seen": [],
                "noted": {"value": "2024-07-01T03:04:05+02:00", "certainty": 1},
                "notedOften": [],
            },
        ),
    ]
    async with bulk.bulk_ingest(who="test"):
        await upload(records, concurrency=1)

    written = datetime.datetime(2024, 7, 1, 3, 4, 5, tzinfo=PLUS_TWO)
    (row,) = run(db_driver, "MATCH (n:Record) RETURN n")
    assert native(row["n"]["at"]).utcoffset() == datetime.timedelta(0)
    assert (row["n"]["at#offset"], row["n"]["ats#offset"]) == (7200, [7200, 0])
    assert row["n"]["noted"]["value#offset"] == 7200
    (person,) = run(db_driver, "MATCH (n:Person) RETURN n")
    assert person["n"]["born#offset"] == -19800

    (saved,) = (await Record.list()).results
    read = await Record.get(saved.id)
    same(read.at, written)
    same(read.ats[1], datetime.datetime(2024, 7, 1, 1, 4, 5, tzinfo=UTC))
    same(read.noted.value, written)
    (person,) = (await Person.list()).results
    same(
        (await Person.get(person.id)).born,
        datetime.datetime(1956, 5, 7, 3, 48, 18, 250000, tzinfo=MINUS_FIVE_THIRTY),
    )


@no_type_check
async def test_a_list_of_datetimes_with_and_without_a_zone_together_is_refused(
    db_driver, clear_database
):
    """Neo4j cannot store such a list (a property's list is of one type), and neither database compares or orders the
    one against the other: refused when validated, at every place a list of datetimes can be, in a create, an update and
    a bulk load (which validates each record as `Create` does), and in a search's lists (QUESTIONS.md 27)"""
    from pangloss_models import bulk_upload

    Person, Record = declare()
    person = await Person.Create(label="P").save()
    aware = datetime.datetime(2024, 7, 1, 3, 4, 5, tzinfo=PLUS_TWO)
    naive = datetime.datetime(2024, 7, 1, 3, 4, 5)
    mixed = [aware, naive]
    fine = everywhere(aware, person)
    saved = await record(Record, **fine).save()
    for name, given in (
        ("ats", {"ats": mixed}),
        ("stamped", {"stamped": {"at": aware, "times": mixed}}),
        ("stamp", {"stamp": {"type": "Stamp", "at": aware, "times": mixed}}),
        (
            "seen",
            {
                "seen": [
                    {
                        "type": "Person",
                        "id": person.id,
                        "edge_properties": {"when": aware, "whens": mixed},
                    }
                ]
            },
        ),
    ):
        for fields in ({**fine, **given}, {"id": saved.id, **fine, **given}):
            with pytest.raises(ValidationError, match="not some of each") as refused:
                record(Record, **fields)
            assert any(
                isinstance(error.get("ctx", {}).get("error"), MixedZonesError)
                for error in refused.value.errors()
            ), name
    # (all of one kind is taken: naive, or aware at any offsets)
    record(Record, **{**fine, "ats": [naive, naive]})
    record(Record, **{**fine, "ats": [aware, aware.astimezone(UTC)]})

    # (a bulk load's record is refused before anything is written)
    with pytest.raises(bulk_upload.PanglossBulkRecordError, match="not some of each"):
        bulk_upload.validate(
            [
                (
                    1,
                    {
                        "type": "Record",
                        "label": "r",
                        "ats": ["2024-07-01T03:04:05+02:00", "2024-07-01T03:04:05"],
                        "parts": [],
                        "seen": [],
                        "notedOften": [],
                    },
                )
            ]
        )

    # (and a search's list)
    for where in (
        Record.Where(at=Compare(in_=mixed)),
        Record.Where(at=Compare(between=(naive, aware))),
        Record.Where(ats=Items(contains_any=mixed)),
        Record.Where(ats=Items(contains_all=mixed)),
    ):
        with pytest.raises(PanglossSearchError, match="not some of each"):
            await Record.search(where)
    # (a list of one kind is searched)
    assert [
        item.id
        for item in (
            await Record.search(
                Record.Where(at=Compare(in_=[aware.astimezone(UTC), aware]))
            )
        ).results
    ] == [saved.id]
    assert len(run(db_driver, "MATCH (n:Record) RETURN n")) == 1
