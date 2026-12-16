"""A change of an annotated value's own class (`WithCertainty` given a field, losing one, a field renamed or of
another type) and of what a field's annotated value is (another class, or `WithCertainty[str]` to
`WithCertainty[int]`, `AlterAnnotatedValue`): the stored values are maps on the nodes that hold them (on Neo4j flat
properties, or JSON text for a list of them), in a single field and in a list, on a head and on a document nested in
it, and on a subclass's nodes through its parent's field. Each is migrated as the backend stores what the models
write, at once and in batches, and read with the new models as written; a dry run counts it; what cannot be done is
refused before anything is changed"""

from types import SimpleNamespace as ns
from typing import no_type_check

import pytest
from pangloss_cypher.migrations import dry_run
from pangloss_models import (
    AnnotatedValue,
    Document,
    Entity,
    PanglossMigrationAnswerNeeded,
)
from pangloss_models.migrations import PossibleRename, diff
from pangloss_testing.under_test.database import current

from .helpers import run
from .migration_support import declare, migrate, with_answers

pytestmark = pytest.mark.asyncio(loop_scope="session")


def annotated(kind: str):
    """The annotated class in one of its versions"""
    if kind == "plain":

        class WithCertainty[T](AnnotatedValue[T]):
            certainty: int

    elif kind == "source":

        class WithCertainty[T](AnnotatedValue[T]):
            certainty: int
            source: str

    elif kind == "sure":

        class WithCertainty[T](AnnotatedValue[T]):
            sure: int

    elif kind == "text":

        class WithCertainty[T](AnnotatedValue[T]):
            certainty: str

    elif kind == "note":

        class WithCertainty[T](AnnotatedValue[T]):
            certainty: int
            note: str | None = None

    elif kind == "other":
        # (another class, with a field of its own and one it shares)

        class WithSource[T](AnnotatedValue[T]):
            certainty: int
            source: str

        return WithSource
    else:
        raise AssertionError(kind)
    return WithCertainty


def models(kind: str = "plain", held: type = str):
    """The models, with the annotated class of `kind` holding values of `held`: a person (and a student, through the
    person's fields) with one and a list of them, and a note with a nested claim that holds one"""

    def version():
        Held = annotated(kind)

        class Person(Entity):
            name: Held[held]
            names: list[Held[held]]

        class Student(Person):
            pass

        class Claim(Document):
            said: Held[held]

        class Note(Document):
            claims: list[Claim]

        return ns(Person=Person, Student=Student, Note=Note)

    return version


def value(text, certainty=3, **more):
    return {"value": text, "certainty": certainty, **more}


@no_type_check
async def written(m):
    """A person, a student (whose values are written through the person's fields) and a note whose nested claim holds
    one: the ids"""
    ann = await m.Person.Create(
        label="Ann", name=value("Ann"), names=[value("Annie", 1), value("Anna", 2)]
    ).save()
    bob = await m.Student.Create(label="Bob", name=value("Bob"), names=[]).save()
    note = await m.Note.Create(
        label="N", claims=[{"type": "Claim", "label": "C", "said": value("so", 4)}]
    ).save()
    return ann.id, bob.id, note.id


@no_type_check
async def read_back(m, ids):
    ann, bob, note = ids
    a = await m.Person.get(id=ann)
    b = await m.Student.get(id=bob)
    n = await m.Note.get(id=note)
    return a, b, n.claims[0]


def dumped(v) -> dict:
    return v.model_dump(exclude={"type"}) if hasattr(v, "model_dump") else v


# ---------------------------------------------------------------------------
# Changes of the annotated value's own class
# ---------------------------------------------------------------------------


@no_type_check
@pytest.mark.parametrize("batch_size", [None, 1])
async def test_a_field_added_to_the_class_is_given_to_every_stored_value(
    db_driver, clear_database, batch_size
):
    old_models, old = declare(models())
    ids = await written(old_models)
    new_models, new = declare(models("source"))

    with pytest.raises(PanglossMigrationAnswerNeeded, match="value for"):
        await migrate(old, new)
    await migrate(
        old,
        new,
        answer=with_answers(AddField={"default": "unknown"}),
        batch_size=batch_size,
    )

    a, b, claim = await read_back(new_models, ids)
    assert dumped(a.name) == value("Ann", source="unknown")
    assert [dumped(v) for v in a.names] == [
        value("Annie", 1, source="unknown"),
        value("Anna", 2, source="unknown"),
    ]
    assert dumped(b.name) == value("Bob", source="unknown")
    assert b.names == []
    assert dumped(claim.said) == value("so", 4, source="unknown")


@no_type_check
@pytest.mark.parametrize("batch_size", [None, 1])
async def test_a_field_removed_from_the_class_is_taken_from_every_stored_value(
    db_driver, clear_database, batch_size
):
    old_models, old = declare(models("source"))
    ann = await old_models.Person.Create(
        label="Ann",
        name=value("Ann", source="a"),
        names=[value("Annie", 1, source="b")],
    ).save()
    new_models, new = declare(models())

    await migrate(old, new, batch_size=batch_size)

    read = await new_models.Person.get(id=ann.id)
    assert dumped(read.name) == value("Ann")
    assert [dumped(v) for v in read.names] == [value("Annie", 1)]
    (props,) = [
        row["p"] for row in run(db_driver, "MATCH (p:Person) RETURN properties(p) AS p")
    ]
    assert "source" not in props["name"]
    assert all("source" not in item for item in props["names"])


@no_type_check
@pytest.mark.parametrize("batch_size", [None, 1])
async def test_a_field_of_the_class_renamed_keeps_its_values(
    db_driver, clear_database, batch_size
):
    old_models, old = declare(models())
    ids = await written(old_models)
    new_models, new = declare(models("sure"))

    rename = PossibleRename(
        what="field", scope="WithCertainty", old="certainty", new="sure"
    )
    await migrate(old, new, confirmed=[rename], batch_size=batch_size)

    a, b, claim = await read_back(new_models, ids)
    assert dumped(a.name) == {"value": "Ann", "sure": 3}
    assert [dumped(v) for v in a.names] == [
        {"value": "Annie", "sure": 1},
        {"value": "Anna", "sure": 2},
    ]
    assert dumped(b.name) == {"value": "Bob", "sure": 3}
    assert dumped(claim.said) == {"value": "so", "sure": 4}


@no_type_check
@pytest.mark.parametrize("batch_size", [None, 1])
async def test_a_field_of_the_class_of_another_type_is_converted(
    db_driver, clear_database, batch_size
):
    old_models, old = declare(models())
    ids = await written(old_models)
    new_models, new = declare(models("text"))

    await migrate(old, new, batch_size=batch_size)

    a, b, claim = await read_back(new_models, ids)
    assert dumped(a.name) == value("Ann", "3")
    assert [dumped(v) for v in a.names] == [value("Annie", "1"), value("Anna", "2")]
    assert dumped(claim.said) == value("so", "4")


@no_type_check
async def test_a_field_of_the_class_that_does_not_convert_is_refused_before_anything_is_changed(
    db_driver, clear_database
):
    old_models, old = declare(models("text"))
    ann = await old_models.Person.Create(
        label="Ann", name=value("Ann", "3"), names=[value("Annie", "high")]
    ).save()
    new_models, new = declare(models())

    with pytest.raises(PanglossMigrationAnswerNeeded, match="1 values"):
        await migrate(old, new)
    assert dumped((await old_models.Person.get(id=ann.id)).name) == value("Ann", "3")

    await migrate(
        old,
        new,
        answer=with_answers(AlterLiteralType={"on_failure": "default", "default": 0}),
    )
    read = await new_models.Person.get(id=ann.id)
    assert dumped(read.name) == value("Ann", 3)
    assert [dumped(v) for v in read.names] == [value("Annie", 0)]


# ---------------------------------------------------------------------------
# Another annotated value in a field (`AlterAnnotatedValue`)
# ---------------------------------------------------------------------------


@no_type_check
@pytest.mark.parametrize("batch_size", [None, 1])
async def test_the_type_of_the_value_held_is_converted(
    db_driver, clear_database, batch_size
):
    old_models, old = declare(models())
    ann = await old_models.Person.Create(
        label="Ann", name=value("12"), names=[value("13", 1)]
    ).save()
    bob = await old_models.Student.Create(
        label="Bob", name=value("14"), names=[]
    ).save()
    new_models, new = declare(models(held=int))

    await migrate(old, new, batch_size=batch_size)

    read = await new_models.Person.get(id=ann.id)
    assert dumped(read.name) == value(12)
    assert [dumped(v) for v in read.names] == [value(13, 1)]
    # (stored as numbers: a read alone would take the text for one)
    (props,) = [
        row["p"]
        for row in run(
            db_driver, "MATCH (p:Person) WHERE NOT p:Student RETURN properties(p) AS p"
        )
    ]
    assert props["name"]["value"] == 12
    assert [item["value"] for item in props["names"]] == [13]
    # (a student once: through its own change, not the person's too)
    assert dumped((await new_models.Student.get(id=bob.id)).name) == value(14)


@no_type_check
async def test_a_value_held_that_does_not_convert_is_refused_or_given_the_default(
    db_driver, clear_database
):
    old_models, old = declare(models())
    ann = await old_models.Person.Create(
        label="Ann", name=value("Ann"), names=[value("13", 1)]
    ).save()
    new_models, new = declare(models(held=int))

    with pytest.raises(PanglossMigrationAnswerNeeded, match="on_failure"):
        await migrate(old, new)
    await migrate(
        old,
        new,
        answer=with_answers(
            AlterAnnotatedValue={"on_failure": "default", "default": 0}
        ),
    )
    read = await new_models.Person.get(id=ann.id)
    assert dumped(read.name) == value(0)
    assert [dumped(v) for v in read.names] == [value(13, 1)]


@no_type_check
@pytest.mark.parametrize("batch_size", [None, 1])
async def test_another_annotated_class_keeps_the_fields_it_shares_and_is_given_its_own(
    db_driver, clear_database, batch_size
):
    old_models, old = declare(models("note"))
    ids = await written(old_models)
    new_models, new = declare(models("other"))
    # (not a rename of the class: another one)
    not_a_rename = PossibleRename(what="model", old="WithCertainty", new="WithSource")

    with pytest.raises(PanglossMigrationAnswerNeeded, match="source"):
        await migrate(old, new, declined=[not_a_rename])
    await migrate(
        old,
        new,
        declined=[not_a_rename],
        answer=with_answers(AlterAnnotatedValue={"defaults": {"source": "unknown"}}),
        batch_size=batch_size,
    )

    a, b, claim = await read_back(new_models, ids)
    assert dumped(a.name) == value("Ann", source="unknown")
    assert [dumped(v) for v in a.names] == [
        value("Annie", 1, source="unknown"),
        value("Anna", 2, source="unknown"),
    ]
    assert dumped(b.name) == value("Bob", source="unknown")
    assert dumped(claim.said) == value("so", 4, source="unknown")


@no_type_check
async def test_a_dry_run_counts_what_a_change_of_the_class_would_set(
    db_driver, clear_database
):
    old_models, old = declare(models())
    await written(old_models)
    _, new = declare(models("source"))
    changes = with_answers(AddField={"default": "unknown"})(diff(old, new).changes)

    reports, _ = await dry_run(current(), old, changes)

    (report,) = reports
    assert report.status == "counted", report
    assert report.counts.get("properties_set", 0) > 0
    # (nothing was changed)
    (props,) = [
        row["p"]
        for row in run(
            db_driver, "MATCH (p:Person) WHERE NOT p:Student RETURN properties(p) AS p"
        )
    ]
    assert "source" not in props["name"]
