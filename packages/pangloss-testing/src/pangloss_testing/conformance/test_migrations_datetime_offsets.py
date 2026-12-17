"""Migrations carry the offsets beside aware datetimes (`born#offset`, `pangloss_models.literals.offset_name`): a field
renamed takes them with it, one removed takes them away, a value given (a default) is given its offset, a datetime made
text is the text it was written as (and its offset goes), a value moved into an annotated value's map and out of it
takes its offset along, and so does another annotated value in a field (`AlterAnnotatedValue`) and a change of an
annotated class's field. On nodes and on the edges of an edge model, at once and in batches. (What is stored is
`test_datetime_offsets.py`)"""

import datetime
from types import SimpleNamespace as ns
from typing import no_type_check

import pytest
from pangloss_models import AnnotatedValue, Document, EdgeModel, Entity, ViaEdge
from pangloss_models.migrations import PossibleRename

from .helpers import native, run
from .migration_support import declare, migrate, with_answers

pytestmark = pytest.mark.asyncio(loop_scope="session")

PLUS_TWO = datetime.timezone(datetime.timedelta(hours=2))
MINUS_FIVE_THIRTY = datetime.timezone(-datetime.timedelta(hours=5, minutes=30))
WRITTEN = datetime.datetime(2024, 7, 1, 3, 4, 5, 250000, tzinfo=PLUS_TWO)
OLD = datetime.datetime(1956, 5, 7, 3, 48, 18, tzinfo=MINUS_FIVE_THIRTY)
UTC = datetime.datetime(2000, 1, 1, 12, tzinfo=datetime.UTC)


def same(read, given):
    assert read == given, (read, given)
    assert read.isoformat() == given.isoformat(), (read, given)


def null_offsets(db_driver, label: str) -> list[str]:
    """Offsets kept as null (in a map of Memgraph's, which keeps a key whose value is null), which there should never be"""
    rows = run(db_driver, f"MATCH (n:{label}) RETURN properties(n) AS p")
    found = []
    for row in rows:
        for name, value in row["p"].items():
            if name.endswith("#offset") and value is None:
                found.append(name)
            if isinstance(value, dict):
                found += [
                    f"{name}.{k}"
                    for k, v in value.items()
                    if k.endswith("#offset") and v is None
                ]
    return found


def offsets_of(db_driver, label: str) -> list[str]:
    """The names of the offsets beside the values of the nodes of a class"""
    rows = run(db_driver, f"MATCH (n:{label}) RETURN properties(n) AS p")
    return sorted({k for row in rows for k in row["p"] if k.endswith("#offset")})


@no_type_check
@pytest.mark.parametrize("batch_size", [None, 1])
async def test_a_renamed_field_takes_its_offsets_and_a_removed_one_takes_them_away(
    db_driver, clear_database, batch_size
):
    def v1():
        class Person(Entity):
            born: datetime.datetime | None = None
            seen: list[datetime.datetime] = []
            died: datetime.datetime | None = None

        return ns(Person=Person)

    def v2():
        class Person(Entity):
            birth: datetime.datetime | None = None
            sightings: list[datetime.datetime] = []

        return ns(Person=Person)

    old_models, old = declare(v1)
    ann = await old_models.Person.Create(
        label="Ann", born=WRITTEN, seen=[OLD, UTC], died=OLD
    ).save()
    bob = await old_models.Person.Create(label="Bob", born=UTC, seen=[UTC]).save()
    new_models, new = declare(v2)

    await migrate(
        old,
        new,
        batch_size=batch_size,
        confirmed=[
            PossibleRename(what="field", scope="Person", old="born", new="birth"),
            PossibleRename(what="field", scope="Person", old="seen", new="sightings"),
        ],
    )
    read = await new_models.Person.get(id=ann.id)
    same(read.birth, WRITTEN)
    for got, given in zip(read.sightings, [OLD, UTC], strict=True):
        same(got, given)
    same((await new_models.Person.get(id=bob.id)).birth, UTC)
    assert offsets_of(db_driver, "Person") == ["birth#offset", "sightings#offset"]


@no_type_check
async def test_a_default_given_is_stored_in_utc_with_its_offset(
    db_driver, clear_database
):
    def v1():
        class Person(Entity):
            met: datetime.datetime | None = None

        return ns(Person=Person)

    def v2():
        class Person(Entity):
            met: datetime.datetime
            listed: datetime.datetime

        return ns(Person=Person)

    old_models, old = declare(v1)
    ann = await old_models.Person.Create(label="Ann").save()
    bob = await old_models.Person.Create(label="Bob", met=UTC).save()
    new_models, new = declare(v2)

    # (a value written in the migration file is text)
    await migrate(
        old,
        new,
        answer=with_answers(
            AlterNullability={"default": "2024-07-01T03:04:05.250000+02:00"},
            AddField={"default": "1956-05-07T03:48:18-05:30"},
        ),
    )
    read = await new_models.Person.get(id=ann.id)
    same(read.met, WRITTEN)
    same(read.listed, OLD)
    same((await new_models.Person.get(id=bob.id)).met, UTC)
    (row,) = run(
        db_driver,
        "MATCH (n:Person {label: 'Ann'}) RETURN n.met AS met, n.`met#offset` AS o",
    )
    assert native(row["met"]).utcoffset() == datetime.timedelta(0)
    assert row["o"] == 7200


@no_type_check
@pytest.mark.parametrize("batch_size", [None, 1])
async def test_a_datetime_made_text_is_the_text_it_was_written_as(
    db_driver, clear_database, batch_size
):
    def v1():
        class WithCertainty[T](AnnotatedValue[T]):
            certainty: int
            noted: datetime.datetime | None = None

        class Seen(EdgeModel):
            when: datetime.datetime

        class Person(Entity):
            pass

        class Record(Document):
            at: datetime.datetime | None = None
            ats: list[datetime.datetime] = []
            seen: list[ViaEdge[Person, Seen]]
            sure: WithCertainty[datetime.datetime] | None = None

        return ns(Person=Person, Record=Record)

    def v2():
        class WithCertainty[T](AnnotatedValue[T]):
            certainty: int
            noted: str | None = None

        class Seen(EdgeModel):
            when: str

        class Person(Entity):
            pass

        class Record(Document):
            at: str | None = None
            ats: list[str] = []
            seen: list[ViaEdge[Person, Seen]]
            sure: WithCertainty[str] | None = None

        return ns(Person=Person, Record=Record)

    old_models, old = declare(v1)
    person = await old_models.Person.Create(label="P").save()
    saved = await old_models.Record.Create(
        label="r",
        at=WRITTEN,
        ats=[OLD, UTC],
        seen=[{"type": "Person", "id": person.id, "edge_properties": {"when": OLD}}],
        sure={"value": WRITTEN, "certainty": 1, "noted": OLD},
    ).save()
    new_models, new = declare(v2)

    await migrate(old, new, batch_size=batch_size)
    read = await new_models.Record.get(id=saved.id)
    assert read.at == "2024-07-01T03:04:05.250000+02:00"
    assert read.ats == ["1956-05-07T03:48:18-05:30", "2000-01-01T12:00:00Z"]
    assert read.seen[0].edge_properties.when == "1956-05-07T03:48:18-05:30"
    assert read.sure.value == "2024-07-01T03:04:05.250000+02:00"
    assert read.sure.noted == "1956-05-07T03:48:18-05:30"
    # (the offsets went with what they were of)
    assert offsets_of(db_driver, "Record") == []
    edge = run(db_driver, "MATCH ()-[e:seen]->() RETURN properties(e) AS e")[0]["e"]
    assert not [k for k in edge if k.endswith("#offset")]
    stored = run(db_driver, "MATCH (n:Record) RETURN n")[0]["n"]["sure"]
    assert not [k for k in stored if k.endswith("#offset")]


@no_type_check
async def test_a_value_moved_into_an_annotated_value_and_out_takes_its_offset(
    db_driver, clear_database
):
    def v1():
        class Person(Entity):
            born: datetime.datetime | None = None

        return ns(Person=Person)

    def v2():
        class WithCertainty[T](AnnotatedValue[T]):
            certainty: int

        class Person(Entity):
            born: WithCertainty[datetime.datetime] | None = None

        return ns(Person=Person)

    old_models, old = declare(v1)
    ann = await old_models.Person.Create(label="Ann", born=WRITTEN).save()
    bob = await old_models.Person.Create(label="Bob", born=UTC).save()
    new_models, new = declare(v2)

    await migrate(
        old,
        new,
        answer=with_answers(LiteralToAnnotatedValue={"defaults": {"certainty": 3}}),
    )
    same((await new_models.Person.get(id=ann.id)).born.value, WRITTEN)
    same((await new_models.Person.get(id=bob.id)).born.value, UTC)
    assert offsets_of(db_driver, "Person") in ([], ["born.value#offset"])
    # (an offset that is none is no key: not a key whose value is null, in Memgraph's map)
    assert null_offsets(db_driver, "Person") == []

    await migrate(new, old)
    same((await old_models.Person.get(id=ann.id)).born, WRITTEN)
    same((await old_models.Person.get(id=bob.id)).born, UTC)
    assert offsets_of(db_driver, "Person") == ["born#offset"]


@no_type_check
@pytest.mark.parametrize("batch_size", [None, 1])
async def test_another_annotated_value_and_a_changed_class_keep_the_offsets(
    db_driver, clear_database, batch_size
):
    def v1():
        class WithCertainty[T](AnnotatedValue[T]):
            certainty: int
            checked: datetime.datetime | None = None

        class WithSource[T](AnnotatedValue[T]):
            source: str

        class Person(Entity):
            born: WithCertainty[datetime.datetime] | None = None
            seen: list[WithCertainty[datetime.datetime]] = []

        return ns(Person=Person)

    def v2():
        class WithCertainty[T](AnnotatedValue[T]):
            certainty: int
            looked: datetime.datetime | None = None

        class WithSource[T](AnnotatedValue[T]):
            source: str

        class Person(Entity):
            born: WithSource[datetime.datetime] | None = None
            seen: list[WithCertainty[datetime.datetime]] = []

        return ns(Person=Person)

    old_models, old = declare(v1)
    ann = await old_models.Person.Create(
        label="Ann",
        born={"value": WRITTEN, "certainty": 1},
        seen=[
            {"value": OLD, "certainty": 2, "checked": WRITTEN},
            {"value": UTC, "certainty": 3},
        ],
    ).save()
    new_models, new = declare(v2)

    await migrate(
        old,
        new,
        batch_size=batch_size,
        confirmed=[
            PossibleRename(
                what="field", scope="WithCertainty", old="checked", new="looked"
            )
        ],
        answer=with_answers(AlterAnnotatedValue={"defaults": {"source": "a book"}}),
    )
    read = await new_models.Person.get(id=ann.id)
    same(read.born.value, WRITTEN)
    assert read.born.source == "a book"
    same(read.seen[0].value, OLD)
    same(read.seen[0].looked, WRITTEN)
    same(read.seen[1].value, UTC)
    assert read.seen[1].looked is None


@no_type_check
@pytest.mark.parametrize("batch_size", [None, 1])
async def test_a_field_of_an_edge_model_renamed_or_removed_takes_its_offsets(
    db_driver, clear_database, batch_size
):
    def v1():
        class Seen(EdgeModel):
            when: datetime.datetime
            until: datetime.datetime | None = None

        class Person(Entity):
            pass

        class Record(Document):
            seen: list[ViaEdge[Person, Seen]]

        return ns(Person=Person, Record=Record)

    def v2():
        class Seen(EdgeModel):
            at: datetime.datetime

        class Person(Entity):
            pass

        class Record(Document):
            seen: list[ViaEdge[Person, Seen]]

        return ns(Person=Person, Record=Record)

    old_models, old = declare(v1)
    person = await old_models.Person.Create(label="P").save()
    saved = await old_models.Record.Create(
        label="r",
        seen=[
            {
                "type": "Person",
                "id": person.id,
                "edge_properties": {"when": WRITTEN, "until": OLD},
            }
        ],
    ).save()
    new_models, new = declare(v2)

    await migrate(
        old,
        new,
        batch_size=batch_size,
        confirmed=[PossibleRename(what="field", scope="Seen", old="when", new="at")],
    )
    same((await new_models.Record.get(id=saved.id)).seen[0].edge_properties.at, WRITTEN)
    for row in run(db_driver, "MATCH ()-[e:seen]-() RETURN properties(e) AS e"):
        assert sorted(k for k in row["e"] if k.endswith("#offset")) == ["at#offset"]


@no_type_check
@pytest.mark.parametrize("batch_size", [None, 1])
async def test_values_moved_into_an_embedded_object_and_out_take_their_offsets(
    db_driver, clear_database, batch_size
):
    """`LiteralsToEmbedded` and `EmbeddedToLiterals`: the fields become those of an embedded node, and back"""
    from pangloss_models import Embedded

    def literals():
        class Statement(Document):
            when: datetime.datetime
            whens: list[datetime.datetime] = []
            text: str

        return ns(Statement=Statement)

    def embedded():
        class Dating(Embedded):
            when: datetime.datetime
            whens: list[datetime.datetime] = []

        class Statement(Document):
            dating: Dating
            text: str

        return ns(Statement=Statement)

    old_models, old = declare(literals)
    one = await old_models.Statement.Create(
        label="S", when=WRITTEN, whens=[OLD, UTC], text="t"
    ).save()
    two = await old_models.Statement.Create(label="T", when=UTC, text="u").save()
    new_models, new = declare(embedded)

    changes = await migrate(old, new, batch_size=batch_size)
    assert "LiteralsToEmbedded" in [c.kind for c in changes]
    read = await new_models.Statement.get(id=one.id)
    same(read.dating.when, WRITTEN)
    for got, given in zip(read.dating.whens, [OLD, UTC], strict=True):
        same(got, given)
    same((await new_models.Statement.get(id=two.id)).dating.when, UTC)
    assert offsets_of(db_driver, "Statement") == []
    assert offsets_of(db_driver, "Dating") == ["when#offset", "whens#offset"]

    changes = await migrate(new, old, batch_size=batch_size)
    assert "EmbeddedToLiterals" in [c.kind for c in changes]
    read = await old_models.Statement.get(id=one.id)
    same(read.when, WRITTEN)
    for got, given in zip(read.whens, [OLD, UTC], strict=True):
        same(got, given)
    same((await old_models.Statement.get(id=two.id)).when, UTC)
    assert offsets_of(db_driver, "Statement") == ["when#offset", "whens#offset"]
    assert null_offsets(db_driver, "Statement") == []


def wrapped(kind: str):
    """`about` to a person through the edge model `Seen` (a datetime and a list of them): on the edge (`plain`), on
    the edge into an `Identification` (`outer`), on the edges of an `Identification` (`inner`) or an `Attested`
    (`attested inner`)"""

    def version():
        from pangloss_models import ReifiedRelation

        class Seen(EdgeModel):
            when: datetime.datetime
            whens: list[datetime.datetime] = []

        class Person(Entity):
            pass

        class Identification[T](ReifiedRelation[T]):
            pass

        class Attested[T](ReifiedRelation[T]):
            pass

        annotation = {
            "plain": lambda: ViaEdge[Person, Seen],
            "outer": lambda: ViaEdge[Identification[Person], Seen],
            "inner": lambda: Identification[ViaEdge[Person, Seen]],
            "attested inner": lambda: Attested[ViaEdge[Person, Seen]],
            "attested outer": lambda: ViaEdge[Attested[Person], Seen],
        }[kind]()

        class Statement(Document):
            about: annotation  # ty: ignore[invalid-type-form]

        return ns(Person=Person, Statement=Statement)

    return version


def seen_values(read, kind: str):
    """The edge model's values of `about`, wherever the models of `kind` keep them"""
    about = read.about
    if kind == "plain" or "outer" in kind:
        return about.edge_properties
    (target,) = about.target
    return target.edge_properties


@no_type_check
@pytest.mark.parametrize(
    "before, after",
    [
        ("plain", "inner"),
        ("inner", "plain"),
        ("outer", "attested inner"),
        ("inner", "attested outer"),
    ],
)
async def test_values_of_an_edge_model_moved_by_a_wrapper_take_their_offsets(
    db_driver, clear_database, before, after
):
    """A relation wrapped and unwrapped (`WrapRelation`, `UnwrapRelation`), and one wrapper made another with the
    values changing their place (`ChangeWrapper`: from the edge into the wrapper to its edges to what it holds, and
    back)"""
    old_models, old = declare(wrapped(before))
    person = await old_models.Person.Create(label="Ann").save()
    values = {"when": WRITTEN, "whens": [OLD, UTC]}
    to = {"type": "Person", "id": person.id}
    wrapper = "Attested" if before.startswith("attested") else "Identification"
    about = (
        {**to, "edge_properties": values}
        if before == "plain"
        else (
            {"type": wrapper, "target": [to], "edge_properties": values}
            if "outer" in before
            else {"type": wrapper, "target": [{**to, "edge_properties": values}]}
        )
    )
    saved = await old_models.Statement.Create(label="S", about=about).save()
    new_models, new = declare(wrapped(after))

    await migrate(old, new)
    moved = seen_values(await new_models.Statement.get(id=saved.id), after)
    same(moved.when, WRITTEN)
    for got, given in zip(moved.whens, [OLD, UTC], strict=True):
        same(got, given)
    # (every edge that has a value has its offsets beside it, and none that has not)
    rows = run(
        db_driver,
        "MATCH ()-[e]->() RETURN e.when IS NOT NULL AS has, properties(e) AS p",
    )
    for row in rows:
        offsets = sorted(k for k in row["p"] if k.endswith("#offset"))
        assert offsets == (["when#offset", "whens#offset"] if row["has"] else []), row
