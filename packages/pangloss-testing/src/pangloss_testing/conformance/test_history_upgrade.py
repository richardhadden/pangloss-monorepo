"""Upgrading a stored version (`pangloss-history`): the document function of each change is
checked against the Cypher operation. The same data is written with the old models, then
(a) migrated in the database and read with the new models, and (b) upgraded as a stored version
and validated as an `Update` of the new models: both must say the same."""

import datetime
import decimal
import json
import random
from enum import Enum
from types import SimpleNamespace as ns
from typing import no_type_check

import pytest
from pangloss_core import backend as core_backend
from pangloss_cypher.migrations.conversion import convert_expression
from pangloss_history.upgrade import apply_migrations
from pangloss_models import (
    AnnotatedValue,
    Document,
    Entity,
    PanglossMigrationNotSupported,
    hooks,
    literals,
)
from pangloss_models.migrations import Migration, PossibleRename, data_view
from pangloss_models.migrations.conversion import convert_value
from pangloss_testing.backends import under_test

from .helpers import DATABASE_NAME
from .migration_support import declare, migrate, with_answers

pytestmark = pytest.mark.asyncio(loop_scope="session")

# (an offset of the aware datetimes converted: a whole number of minutes that is not of hours)
OFFSET = datetime.timedelta(hours=5, minutes=30)


@pytest.fixture
def written():
    """What is written, as JSON, by id (what history stores)"""
    stored: dict[str, dict] = {}

    def keep(event):
        stored[str(event.id)] = json.loads(event.payload.model_dump_json())

    hooks.after_write.append(keep)
    yield stored
    hooks.after_write.remove(keep)


def same(value):
    """A reference is its type and id (a view of it has a label as well)"""
    if isinstance(value, list):
        return [same(v) for v in value]
    if hasattr(value, "id") and hasattr(value, "type"):
        return (value.type, value.id)
    return value


async def both_ways(
    written, old, old_models, new_models, new, saved, model, fields, **migration
):
    """Migrate the database and upgrade the stored version; check that they agree on `fields`.
    Returns the problems of the upgrade."""
    changes = await migrate(old, new, **migration)
    result = apply_migrations(
        written[str(saved.id)],
        data_view(old),
        [Migration(app="t", name="0002_change", changes=tuple(changes))],
    )
    model = getattr(new_models, model)
    read = await model.get(id=saved.id)
    upgraded = model.Update.model_validate(result.data)
    for name in fields:
        assert same(getattr(upgraded, name)) == same(getattr(read, name)), name
    return result.problems


@no_type_check
async def test_a_field_that_is_added_has_the_value_the_migration_gave(
    db_driver, clear_database, written
):
    def v1():
        class Person(Entity):
            name: str

        return ns(Person=Person)

    def v2():
        class Person(Entity):
            name: str
            born: int

        return ns(Person=Person)

    old_models, old = declare(v1)
    saved = await old_models.Person.Create(label="Ann", name="Ann").save()
    new_models, new = declare(v2)

    problems = await both_ways(
        written,
        old,
        old_models,
        new_models,
        new,
        saved,
        "Person",
        ["name", "born"],
        answer=with_answers(AddField={"default": 1900}),
    )
    assert problems == []


@no_type_check
async def test_a_field_that_is_removed_is_dropped_and_said(
    db_driver, clear_database, written
):
    def v1():
        class Person(Entity):
            name: str
            nickname: str | None

        return ns(Person=Person)

    def v2():
        class Person(Entity):
            name: str
            title: str | None

        return ns(Person=Person)

    old_models, old = declare(v1)
    saved = await old_models.Person.Create(label="Ann", name="Ann", nickname="A").save()
    new_models, new = declare(v2)

    problems = await both_ways(
        written,
        old,
        old_models,
        new_models,
        new,
        saved,
        "Person",
        ["name", "title"],
        declined=[
            PossibleRename(what="field", scope="Person", old="nickname", new="title")
        ],
    )
    (problem,) = problems
    assert (problem.kind, problem.path, problem.old_value, problem.blocking) == (
        "removed-field",
        "nickname",
        "A",
        False,
    )


@no_type_check
async def test_a_renamed_field_keeps_its_value(db_driver, clear_database, written):
    def v1():
        class Person(Entity):
            born: int

        return ns(Person=Person)

    def v2():
        class Person(Entity):
            birth_year: int

        return ns(Person=Person)

    old_models, old = declare(v1)
    saved = await old_models.Person.Create(label="Ann", born=1900).save()
    new_models, new = declare(v2)

    problems = await both_ways(
        written,
        old,
        old_models,
        new_models,
        new,
        saved,
        "Person",
        ["birth_year"],
        confirmed=[
            PossibleRename(what="field", scope="Person", old="born", new="birth_year")
        ],
    )
    assert problems == []


@no_type_check
@pytest.mark.parametrize(
    "age, answer, expected",
    [
        ("42", {}, 42),
        ("forty", {"on_failure": "default", "default": -1}, -1),
        ("forty", {"on_failure": "null"}, None),
    ],
)
async def test_a_value_is_converted_as_the_database_converts_it(
    db_driver, clear_database, written, age, answer, expected
):
    def v1():
        class Person(Entity):
            age: str | None

        return ns(Person=Person)

    def v2():
        class Person(Entity):
            age: int | None

        return ns(Person=Person)

    old_models, old = declare(v1)
    saved = await old_models.Person.Create(label="Ann", age=age).save()
    new_models, new = declare(v2)

    problems = await both_ways(
        written,
        old,
        old_models,
        new_models,
        new,
        saved,
        "Person",
        ["age"],
        answer=with_answers(AlterLiteralType=answer),
    )
    assert problems == []
    assert (await new_models.Person.get(id=saved.id)).age == expected


def migration_dialect():
    return core_backend.current(under_test().storage).dialect.migrations


@no_type_check
@pytest.mark.parametrize(
    "kind, value",
    [
        (datetime.date, datetime.date(800, 12, 25)),
        (datetime.datetime, datetime.datetime(2024, 1, 2, 3, 4, 5)),
        (datetime.datetime, datetime.datetime(2024, 1, 2, 3, 4, 5, 250000)),
        (datetime.datetime, datetime.datetime(2024, 1, 2, 3, 4, 5, 7)),
        # (at the offset it was written at, which is kept beside the instant: the text of both is that offset's)
        (
            datetime.datetime,
            datetime.datetime(
                2024,
                1,
                2,
                3,
                4,
                5,
                tzinfo=datetime.timezone(datetime.timedelta(hours=2)),
            ),
        ),
        (
            datetime.datetime,
            datetime.datetime(
                1956, 5, 7, 3, 48, 18, 250000, tzinfo=datetime.timezone(-OFFSET)
            ),
        ),
        (datetime.time, datetime.time(3, 4, 5)),
        (datetime.time, datetime.time(3, 4, 5, 250000)),
        (datetime.timedelta, datetime.timedelta(days=1, hours=2)),
        (datetime.timedelta, datetime.timedelta(0)),
        (datetime.timedelta, datetime.timedelta(hours=-1)),
        (datetime.timedelta, datetime.timedelta(days=400, seconds=3.5)),
        (bool, True),
        (int, 42),
        (float, 1.5),
        (float, 1e20),
        (float, 3.0),
        (decimal.Decimal, decimal.Decimal("1.10")),
    ],
)
async def test_a_value_becomes_the_same_text_in_the_database_and_in_a_version(
    db_driver, clear_database, written, kind, value
):
    """(`pangloss_models.migrations.conversion` and `pangloss_cypher.migrations.conversion`: both write a date, a time,
    a duration and a float as Python does. Memgraph cannot write a float so: there the change is refused)"""

    def v1():
        class Thing(Entity):
            value: kind | None

        return ns(Thing=Thing)

    def v2():
        class Thing(Entity):
            value: str | None

        return ns(Thing=Thing)

    old_models, old = declare(v1)
    saved = await old_models.Thing.Create(label="A thing", value=value).save()
    new_models, new = declare(v2)
    if kind is float and migration_dialect().float_text("x") is None:
        with pytest.raises(PanglossMigrationNotSupported, match="float to str"):
            await migrate(old, new)
        return
    problems = await both_ways(
        written, old, old_models, new_models, new, saved, "Thing", ["value"]
    )
    assert problems == []


def values_to_write(kind: str) -> list:
    """Values of a type, the awkward ones and many made at random (the same each run)"""
    chance = random.Random(kind)
    if kind == "datetime":
        # (Memgraph drops the connection for some datetimes before 1970, as a parameter: not a conversion's fault)
        return (
            [
                datetime.datetime(2024, 1, 2, 3, 4, 5),
                datetime.datetime(2024, 1, 2, 3, 4, 5, 250000),
                datetime.datetime(2024, 1, 2, 3, 4, 5, 7),
                datetime.datetime(1, 1, 1),
                datetime.datetime(800, 12, 25),
                datetime.datetime(9999, 12, 31, 23, 59, 59, 999999),
                datetime.datetime(2024, 1, 2, 3, 4, 5, tzinfo=datetime.UTC),
                datetime.datetime(
                    2024,
                    1,
                    2,
                    3,
                    4,
                    5,
                    120,
                    tzinfo=datetime.timezone(datetime.timedelta(hours=-5, minutes=-30)),
                ),
                # (aware ones are stored in UTC with the offset beside them: the text is at that offset)
                datetime.datetime(
                    1956, 5, 7, 3, 48, 18, 250000, tzinfo=datetime.timezone(-OFFSET)
                ),
                datetime.datetime(1, 1, 1, 12, tzinfo=datetime.timezone(OFFSET)),
                datetime.datetime(
                    9999,
                    12,
                    31,
                    1,
                    tzinfo=datetime.timezone(datetime.timedelta(hours=-12)),
                ),
                datetime.datetime(
                    2024,
                    12,
                    31,
                    23,
                    59,
                    tzinfo=datetime.timezone(datetime.timedelta(hours=14)),
                ),
            ]
            + [
                (
                    datetime.datetime(1, 1, 2, tzinfo=datetime.UTC)
                    + datetime.timedelta(microseconds=chance.randrange(6 * 10**16))
                ).astimezone(
                    datetime.timezone(
                        datetime.timedelta(minutes=chance.randrange(-720, 841))
                    )
                )
                for _ in range(30)
            ]
            + [
                datetime.datetime(1970, 1, 1, 0, 0, 1)
                + datetime.timedelta(microseconds=chance.randrange(4 * 10**15))
                for _ in range(30)
            ]
        )
    if kind == "time":
        return [
            datetime.time(3, 4, 5),
            datetime.time(0, 0),
            datetime.time(23, 59, 59, 999999),
            datetime.time(3, 4, 5, 250000),
        ] + [
            datetime.time(
                chance.randrange(24),
                chance.randrange(60),
                chance.randrange(60),
                chance.choice([0, chance.randrange(10**6)]),
            )
            for _ in range(30)
        ]
    if kind == "duration":
        return [
            datetime.timedelta(0),
            datetime.timedelta(days=1, hours=2),
            datetime.timedelta(hours=-1),
            datetime.timedelta(days=400, seconds=3.5),
            datetime.timedelta(days=-1, seconds=30),
            datetime.timedelta(microseconds=1),
            datetime.timedelta(microseconds=-1),
            datetime.timedelta(days=365),
            datetime.timedelta(days=-800, microseconds=5),
            datetime.timedelta(days=100000, seconds=59),
            datetime.timedelta(seconds=3600.5),
            datetime.timedelta(days=3, microseconds=-5),
        ] + [
            datetime.timedelta(
                days=chance.randrange(-(10**6), 10**6),
                seconds=chance.randrange(86400),
                microseconds=chance.choice([0, chance.randrange(10**6)]),
            )
            for _ in range(40)
        ]
    if kind == "float":
        return [
            1e20,
            1.5,
            0.1,
            1e-7,
            3.0,
            -0.0,
            0.0,
            0.1 + 0.2,
            1e300,
            1.2345678901234567e-300,
            123456789012345680.0,
            1e16,
            1e15,
            9999999999999998.0,
            0.0001,
            1e-5,
            2e-3,
            1e7,
            12345678.9,
            -1e22,
            1e23,
            2.2250738585072014e-308,
            1.7976931348623157e308,
            float("nan"),
            float("inf"),
            float("-inf"),
        ] + [chance.random() * 10 ** chance.randrange(-30, 30) for _ in range(60)]
    return [
        datetime.date(800, 12, 25),
        datetime.date(1, 1, 1),
        datetime.date(9999, 12, 31),
    ]


@pytest.mark.parametrize(
    "kind, to",
    [
        ("date", "str"),
        ("datetime", "str"),
        ("time", "str"),
        ("duration", "str"),
        ("float", "str"),
        ("float", "decimal"),
    ],
)
async def test_the_database_makes_the_text_python_makes(db_driver, kind, to):
    """The very expression of a migration, for many values: the text the database makes is the text Python makes; or
    the backend refuses the change, or (Neo4j, a subnormal float) says the value does not convert"""
    dialect = migration_dialect()
    old, new = {"type": kind}, {"type": to}
    if kind == "float" and dialect.float_text("x") is None:
        with pytest.raises(PanglossMigrationNotSupported):
            convert_expression(old, new, "$value", {}, dialect=dialect)
        return
    # (a datetime as it is stored: its instant in UTC, and the offset it was written at beside it)
    expression, params = convert_expression(
        old,
        new,
        "$value",
        {},
        dialect=dialect,
        offset="$offset" if kind == "datetime" else None,
    )
    differ = []
    for value in values_to_write(kind):
        stored = {"value": value}
        if kind == "datetime":
            stored = {
                "value": literals.to_storage(value),
                "offset": literals.offsets_beside(value),
            }
        records, _, _ = db_driver.execute_query(
            f"RETURN {expression} AS text",
            parameters_={**params, **stored},
            database_=DATABASE_NAME,
        )
        text = records[0]["text"]
        if text != convert_value(old, new, value, {}):
            differ.append((value, text, convert_value(old, new, value, {})))
    assert differ == []
    subnormal = 5e-324
    if kind == "float":
        records, _, _ = db_driver.execute_query(
            f"RETURN {expression} AS text",
            parameters_={**params, "value": subnormal},
            database_=DATABASE_NAME,
        )
        assert records[0]["text"] is None


@no_type_check
async def test_a_value_that_cannot_be_converted_is_a_problem_when_the_migration_would_fail(
    db_driver, clear_database, written
):
    def v1():
        class Person(Entity):
            age: str

        return ns(Person=Person)

    def v2():
        class Person(Entity):
            age: int

        return ns(Person=Person)

    old_models, old = declare(v1)
    saved = await old_models.Person.Create(label="Ann", age="forty").save()
    new_models, new = declare(v2)
    # (the migration is not applied to the database; only its changes are used)
    from pangloss_models.migrations import diff

    changes = diff(old, new).changes
    result = apply_migrations(
        written[str(saved.id)],
        data_view(old),
        [Migration(app="t", name="0002", changes=tuple(changes))],
    )
    (problem,) = result.problems
    assert (problem.kind, problem.path, problem.old_value, problem.blocking) == (
        "type-changed",
        "age",
        "forty",
        True,
    )
    assert result.data["age"] == "forty"  # (left as it was, for the person to decide)


def shade(**members):
    return Enum("Shade", members)


def shade_models(enum):
    class Person(Entity):
        favourite: enum
        others: list[enum]

    return ns(Person=Person)


@no_type_check
async def test_enum_values_are_mapped_when_a_member_changes_value_or_goes(
    db_driver, clear_database, written
):
    old_enum = shade(RED="red", GREEN="green", BLUE="blue")
    old_models, old = declare(lambda: shade_models(old_enum))
    saved = await old_models.Person.Create(
        label="Ann", favourite=old_enum.GREEN, others=[old_enum.GREEN, old_enum.BLUE]
    ).save()

    new_enum = shade(RED="red", GREEN="verde", BLUE="blue")
    new_models, new = declare(lambda: shade_models(new_enum))
    problems = await both_ways(
        written,
        old,
        old_models,
        new_models,
        new,
        saved,
        "Person",
        ["favourite", "others"],
    )
    assert problems == []


@no_type_check
async def test_a_member_that_goes_gives_its_values_to_the_replacement(
    db_driver, clear_database, written
):
    old_enum = shade(RED="red", GREEN="green", BLUE="blue")
    old_models, old = declare(lambda: shade_models(old_enum))
    saved = await old_models.Person.Create(
        label="Ann", favourite=old_enum.GREEN, others=[old_enum.GREEN, old_enum.BLUE]
    ).save()

    new_enum = shade(RED="red", BLUE="blue")
    new_models, new = declare(lambda: shade_models(new_enum))
    problems = await both_ways(
        written,
        old,
        old_models,
        new_models,
        new,
        saved,
        "Person",
        ["favourite", "others"],
        answer=with_answers(RemoveEnumMember={"replacement": "RED"}),
    )
    assert problems == []


@no_type_check
async def test_a_field_that_may_no_longer_be_null_is_given_the_default(
    db_driver, clear_database, written
):
    def v1():
        class Person(Entity):
            born: int | None

        return ns(Person=Person)

    def v2():
        class Person(Entity):
            born: int

        return ns(Person=Person)

    old_models, old = declare(v1)
    saved = await old_models.Person.Create(label="Ann", born=None).save()
    new_models, new = declare(v2)

    problems = await both_ways(
        written,
        old,
        old_models,
        new_models,
        new,
        saved,
        "Person",
        ["born"],
        answer=with_answers(AlterNullability={"default": 1900}),
    )
    assert problems == []


@no_type_check
async def test_a_renamed_model_is_renamed_in_the_document_and_in_what_refers_to_it(
    db_driver, clear_database, written
):
    def v1():
        class Place(Entity):
            pass

        class Statement(Document):
            text: str
            where: Place

        return ns(Place=Place, Statement=Statement)

    def v2():
        class Location(Entity):
            pass

        class Statement(Document):
            text: str
            where: Location

        return ns(Location=Location, Statement=Statement)

    old_models, old = declare(v1)
    place = await old_models.Place.Create(label="Rome").save()
    saved = await old_models.Statement.Create(
        label="S", text="t", where={"type": "Place", "id": place.id}
    ).save()
    new_models, new = declare(v2)

    problems = await both_ways(
        written,
        old,
        old_models,
        new_models,
        new,
        saved,
        "Statement",
        ["text", "where"],
        confirmed=[PossibleRename(what="model", old="Place", new="Location")],
    )
    assert problems == []


@no_type_check
async def test_a_list_that_becomes_a_single_value_keeps_the_one(
    db_driver, clear_database, written
):
    def v1():
        class Place(Entity):
            pass

        class Statement(Document):
            where: list[Place]

        return ns(Place=Place, Statement=Statement)

    def v2():
        class Place(Entity):
            pass

        class Statement(Document):
            where: Place

        return ns(Place=Place, Statement=Statement)

    old_models, old = declare(v1)
    place = await old_models.Place.Create(label="Rome").save()
    saved = await old_models.Statement.Create(
        label="S", where=[{"type": "Place", "id": place.id}]
    ).save()
    new_models, new = declare(v2)

    problems = await both_ways(
        written,
        old,
        old_models,
        new_models,
        new,
        saved,
        "Statement",
        [],
        answer=with_answers(AlterCardinality={"keep": "first"}),
    )
    assert problems == []


@no_type_check
async def test_an_annotated_value_changed_is_the_same_in_the_database_and_in_a_version(
    db_driver, clear_database, written
):
    """`AlterAnnotatedValue`: another class (a field kept, one lost, one given by default) holding another type (an
    aware datetime made text, at the offset it was written at), in one value and in a list of them"""

    def v1():
        class WithCertainty[T](AnnotatedValue[T]):
            certainty: int
            note: str | None = None

        class Person(Entity):
            met: WithCertainty[datetime.datetime]
            meetings: list[WithCertainty[datetime.datetime]]

        return ns(Person=Person)

    def v2():
        class WithSource[T](AnnotatedValue[T]):
            certainty: int
            source: str

        class Person(Entity):
            met: WithSource[str]
            meetings: list[WithSource[str]]

        return ns(Person=Person)

    at = datetime.timezone(OFFSET)
    old_models, old = declare(v1)
    saved = await old_models.Person.Create(
        label="Ann",
        met={
            "value": datetime.datetime(1956, 5, 7, 3, 48, 18, tzinfo=at),
            "certainty": 3,
            "note": "so",
        },
        meetings=[
            {
                "value": datetime.datetime(2024, 7, 1, 12, 0, 0, 500000, tzinfo=at),
                "certainty": 1,
            },
            {
                "value": datetime.datetime(2024, 7, 1, 12, tzinfo=datetime.UTC),
                "certainty": 2,
            },
        ],
    ).save()
    new_models, new = declare(v2)

    not_a_rename = PossibleRename(what="model", old="WithCertainty", new="WithSource")
    changes = await migrate(
        old,
        new,
        declined=[not_a_rename],
        answer=with_answers(AlterAnnotatedValue={"defaults": {"source": "unknown"}}),
    )
    assert "AlterAnnotatedValue" in [change.kind for change in changes]
    result = apply_migrations(
        written[str(saved.id)],
        data_view(old),
        [Migration(app="t", name="0002_change", changes=tuple(changes))],
    )
    read = await new_models.Person.get(id=saved.id)
    upgraded = new_models.Person.Update.model_validate(result.data)

    def plain(value):
        return value.model_dump(exclude={"type"})

    assert (
        plain(upgraded.met)
        == plain(read.met)
        == {
            "value": "1956-05-07T03:48:18+05:30",
            "certainty": 3,
            "source": "unknown",
        }
    )
    assert [plain(v) for v in upgraded.meetings] == [plain(v) for v in read.meetings]
    assert [v.value for v in read.meetings] == [
        "2024-07-01T12:00:00.500000+05:30",
        "2024-07-01T12:00:00Z",
    ]
    # (the note the new class has not is said, and not blocking)
    assert [(p.kind, p.old_value, p.blocking) for p in result.problems] == [
        ("removed-field", "so", False)
    ]


@no_type_check
async def test_enum_values_in_lists_of_maps_are_the_same_in_the_database_and_in_a_version(
    db_driver, clear_database, written
):
    """A list of annotated values and a list of `TypedDict`s (JSON text on Neo4j, rewritten in Python there,
    `operations.rewrite_enum_in_text`)"""
    from .test_migrations_enums import in_lists

    old_enum = shade(RED="red", GREEN="green", BLUE="blue")
    new_enum = shade(RED="red", BLUE="blue")
    old_models, old = declare(in_lists(old_enum))
    saved = await old_models.Item.Create(
        label="i",
        notes=[{"value": "green", "shade": old_enum.GREEN}],
        sizes=[
            {
                "shade": old_enum.BLUE,
                "shades": [old_enum.GREEN, old_enum.BLUE],
                "other": "green",
            }
        ],
        about=[],
    ).save()
    new_models, new = declare(in_lists(new_enum))
    changes = await migrate(
        old, new, answer=with_answers(RemoveEnumMember={"replacement": "RED"})
    )
    result = apply_migrations(
        written[str(saved.id)],
        data_view(old),
        [Migration(app="t", name="0002_change", changes=tuple(changes))],
    )
    read = await new_models.Item.get(id=saved.id)
    upgraded = new_models.Item.Update.model_validate(result.data)
    assert [n.model_dump(exclude={"type"}) for n in upgraded.notes] == [
        n.model_dump(exclude={"type"}) for n in read.notes
    ]
    assert upgraded.sizes == read.sizes
    assert read.notes[0].shade is new_enum.RED
    assert read.sizes[0]["shades"] == [new_enum.RED, new_enum.BLUE]
    assert result.problems == []
