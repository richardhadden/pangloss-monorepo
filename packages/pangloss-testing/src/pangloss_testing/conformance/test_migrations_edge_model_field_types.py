"""A field of an edge model that changes its type or may no longer be null: an edge model has no nodes, its values are
properties of the edges that say they are of it (`pg_edge_model`), both edges of each pair, so the change is made on
those edges, on a single relation and a list, at once or in batches, counted by a dry run, refused where a value does
not convert, and undone. An edge model cannot have an annotated value (`initialise()` refuses one), so a change to or
from one is refused. (`test_migrations_edge_model_fields.py` has the fields added, removed and renamed)"""

from types import SimpleNamespace as ns
from typing import no_type_check

import pytest
from pangloss_models import (
    Document,
    EdgeModel,
    Entity,
    PanglossMigrationAnswerNeeded,
    PanglossMigrationNotSupported,
    ViaEdge,
)
from pangloss_models.migrations import (
    AnnotatedValueToLiteral,
    LiteralToAnnotatedValue,
    data_view,
    diff,
)
from pangloss_models.migrations.reverse import reverse_changes
from pangloss_cypher.migrations import apply_changes, dry_run
from pangloss_testing.under_test.database import current

from .helpers import run
from .migration_support import declare, migrate, with_answers

pytestmark = pytest.mark.asyncio(loop_scope="session")


def models(kind: str):
    """The models with `Certainty` an edge model of one field, `level`, of the kind named, on a single relation and a
    list"""

    def version():
        if kind == "text":

            class Certainty(EdgeModel):
                level: str

        elif kind == "number":

            class Certainty(EdgeModel):
                level: int

        elif kind == "optional number":

            class Certainty(EdgeModel):
                level: int | None = None

        elif kind == "optional text":

            class Certainty(EdgeModel):
                level: str | None = None

        elif kind == "texts":

            class Certainty(EdgeModel):
                level: list[str]

        elif kind == "numbers":

            class Certainty(EdgeModel):
                level: list[int]

        else:
            raise AssertionError(kind)

        class Person(Entity):
            pass

        class Statement(Document):
            about: ViaEdge[Person, Certainty]
            others: list[ViaEdge[Person, Certainty]]

        return ns(Person=Person, Statement=Statement, Certainty=Certainty)

    return version


async def written(m, about, first, second):
    """A statement whose three edges to people (one in `about`, two in `others`) have the values of `level` given"""
    ann = await m.Person.Create(label="Ann").save()
    bob = await m.Person.Create(label="Bob").save()

    def to(person, level):
        properties = {} if level is None else {"level": level}
        return {"type": "Person", "id": person.id, "edge_properties": properties}

    return await m.Statement.Create(
        label="S", about=to(ann, about), others=[to(ann, first), to(bob, second)]
    ).save()


def levels(db_driver) -> list[tuple[str, object]]:
    """The `level` of every edge of the relations, forward and reverse, in order"""
    rows = run(
        db_driver,
        """
        MATCH ()-[e]->() WHERE type(e) IN ['about', 'about_reverse', 'others', 'others_reverse']
        RETURN type(e) AS type, properties(e) AS p, coalesce(e.pg_position, 0) AS position
        ORDER BY type, position
        """,
    )
    found = []
    for row in rows:
        properties = row["p"]
        assert properties.get("pg_edge_model") == "Certainty", properties
        found.append((row["type"], properties.get("level")))
    return sorted(found, key=repr)


def each_pair(values) -> list:
    """What `levels` gives when the forward and the reverse edge of each pair have the values given"""
    about, first, second = values
    return sorted(
        [
            ("about", about),
            ("about_reverse", about),
            ("others", first),
            ("others", second),
            ("others_reverse", first),
            ("others_reverse", second),
        ],
        key=repr,
    )


async def read_levels(m, statement) -> list:
    read = await m.Statement.get(id=statement.id)
    return [read.about.edge_properties.level] + [
        other.edge_properties.level for other in read.others
    ]


@no_type_check
@pytest.mark.parametrize("batch_size", [None, 1, 2])
async def test_a_type_of_a_field_of_an_edge_model_is_converted_on_both_edges(
    db_driver, clear_database, batch_size
):
    old_models, old = declare(models("text"))
    statement = await written(old_models, "1", "2", "3")
    new_models, new = declare(models("number"))
    changes = await migrate(old, new, batch_size=batch_size)
    assert [change.kind for change in changes] == ["AlterLiteralType"]

    assert levels(db_driver) == each_pair([1, 2, 3])
    assert await read_levels(new_models, statement) == [1, 2, 3]


@no_type_check
async def test_what_does_not_convert_on_an_edge_is_refused_and_nothing_is_changed(
    db_driver, clear_database
):
    old_models, old = declare(models("text"))
    statement = await written(old_models, "1", "two", "3")
    before = levels(db_driver)
    new_models, new = declare(models("number"))

    # (one value, though it is on two edges)
    with pytest.raises(
        PanglossMigrationAnswerNeeded, match="1 values of Certainty.level"
    ):
        await migrate(old, new)
    with pytest.raises(
        PanglossMigrationAnswerNeeded, match="1 values of Certainty.level"
    ):
        await migrate(old, new, batch_size=1)
    assert levels(db_driver) == before

    await migrate(
        old,
        new,
        answer=with_answers(AlterLiteralType={"on_failure": "default", "default": -1}),
        batch_size=1,
    )
    assert levels(db_driver) == each_pair([1, -1, 3])
    assert await read_levels(new_models, statement) == [1, -1, 3]


@no_type_check
@pytest.mark.parametrize("batch_size", [None, 1])
async def test_what_does_not_convert_on_an_edge_can_be_dropped(
    db_driver, clear_database, batch_size
):
    old_models, old = declare(models("optional text"))
    await written(old_models, "1", "two", "3")
    _, new = declare(models("optional number"))
    await migrate(
        old,
        new,
        answer=with_answers(AlterLiteralType={"on_failure": "null"}),
        batch_size=batch_size,
    )
    # (on the edges: a `ViaEdge` whose values are all null is not read back, `edge_properties` missing from its view)
    assert levels(db_driver) == each_pair([1, None, 3])


@no_type_check
@pytest.mark.parametrize("batch_size", [None, 1])
async def test_the_items_of_a_list_of_an_edge_model_are_converted(
    db_driver, clear_database, batch_size
):
    old_models, old = declare(models("texts"))
    statement = await written(old_models, ["1", "2"], [], ["3"])
    new_models, new = declare(models("numbers"))
    changes = await migrate(old, new, batch_size=batch_size)
    assert [change.kind for change in changes] == ["AlterListItemType"]

    assert levels(db_driver) == each_pair([[1, 2], [], [3]])
    assert await read_levels(new_models, statement) == [[1, 2], [], [3]]


@no_type_check
@pytest.mark.parametrize("batch_size", [None, 1])
async def test_a_field_of_an_edge_model_that_may_no_longer_be_null_is_given_a_value(
    db_driver, clear_database, batch_size
):
    old_models, old = declare(models("optional number"))
    statement = await written(old_models, 1, None, 3)
    new_models, new = declare(models("number"))

    with pytest.raises(PanglossMigrationAnswerNeeded, match="default"):
        await migrate(old, new)
    await migrate(
        old,
        new,
        answer=with_answers(AlterNullability={"default": 0}),
        batch_size=batch_size,
    )
    assert levels(db_driver) == each_pair([1, 0, 3])
    assert await read_levels(new_models, statement) == [1, 0, 3]


@no_type_check
async def test_a_change_of_type_of_a_field_of_an_edge_model_is_undone(
    db_driver, clear_database
):
    old_models, old = declare(models("optional text"))
    statement = await written(old_models, "1", None, "3")
    before = levels(db_driver)
    _, new = declare(models("number"))
    forward = await migrate(
        old, new, answer=with_answers(AlterNullability={"default": 0})
    )
    assert sorted(change.kind for change in forward) == [
        "AlterLiteralType",
        "AlterNullability",
    ]
    assert levels(db_driver) == each_pair([1, 0, 3])

    reversal = reverse_changes(forward, data_view(old))
    await apply_changes(current(), new, reversal.changes)
    # (the number given where there was none stays: a text now)
    assert levels(db_driver) == sorted(
        [(t, "0") if v is None else (t, v) for t, v in before], key=repr
    )
    old_models, _ = declare(models("optional text"))
    assert await read_levels(old_models, statement) == ["1", "0", "3"]


@no_type_check
async def test_a_dry_run_counts_the_edges_a_change_of_type_would_touch(
    db_driver, clear_database
):
    old_models, old = declare(models("text"))
    await written(old_models, "1", "2", "3")
    before = levels(db_driver)
    _, new = declare(models("number"))

    reports, _ = await dry_run(current(), old, diff(old, new).changes)
    (report,) = reports
    assert report.status == "counted"
    assert report.counts["properties_set"] == 6
    assert levels(db_driver) == before

    await written(old_models, "1", "two", "3")
    reports, _ = await dry_run(current(), old, diff(old, new).changes)
    (report,) = reports
    assert report.status == "error" and "1 values of Certainty.level" in report.message


@no_type_check
async def test_an_annotated_value_on_an_edge_model_is_refused(
    db_driver, clear_database
):
    """(the models cannot make such a change: one written by hand is refused, not guessed at)"""
    old_models, old = declare(models("text"))
    await written(old_models, "1", "2", "3")
    before = levels(db_driver)
    for change in (
        LiteralToAnnotatedValue(
            model="Certainty", name="level", annotated_model="WithSource"
        ),
        AnnotatedValueToLiteral(
            model="Certainty", name="level", annotated_model="WithSource"
        ),
    ):
        with pytest.raises(PanglossMigrationNotSupported, match="edge model"):
            await apply_changes(current(), old, [change])
    assert levels(db_driver) == before
