"""A field of an edge model added, removed or renamed: an edge model has no nodes, its values are properties of the
edges that say they are of it (`pg_edge_model`), both edges of each pair, so the change is made on those edges, on a
single relation and a list, at once or in batches, counted by a dry run, and undone"""

from types import SimpleNamespace as ns
from typing import no_type_check

import pytest
from pangloss_models import (
    Document,
    EdgeModel,
    Entity,
    PanglossMigrationAnswerNeeded,
    ViaEdge,
)
from pangloss_models.migrations import PossibleRename, data_view, diff
from pangloss_models.migrations.reverse import reverse_changes
from pangloss_cypher.migrations import apply_changes, dry_run
from pangloss_testing.under_test.database import current

from .helpers import run
from .migration_support import declare, migrate, with_answers

pytestmark = pytest.mark.asyncio(loop_scope="session")


def models(fields: str):
    """The models with `Certainty` an edge model of the `fields` named (`level`, `level+note`, ...), on a single
    relation and a list"""

    def version():
        if fields == "level":

            class Certainty(EdgeModel):
                level: int

        elif fields == "level+note":

            class Certainty(EdgeModel):
                level: int
                note: str

        elif fields == "level+optional note":

            class Certainty(EdgeModel):
                level: int
                note: str | None = None

        elif fields == "grade":

            class Certainty(EdgeModel):
                grade: int

        elif fields == "grade+note":

            class Certainty(EdgeModel):
                grade: int
                note: str

        elif fields == "level+gone":

            class Certainty(EdgeModel):
                level: int
                gone: str

        else:
            raise AssertionError(fields)

        class Person(Entity):
            pass

        class Statement(Document):
            about: ViaEdge[Person, Certainty]
            others: list[ViaEdge[Person, Certainty]]

        return ns(Person=Person, Statement=Statement, Certainty=Certainty)

    return version


async def written(m, **edge_properties):
    """A statement whose three edges to people (one in `about`, two in `others`) have the edge properties given"""
    ann = await m.Person.Create(label="Ann").save()
    bob = await m.Person.Create(label="Bob").save()

    def to(person, level):
        return {
            "type": "Person",
            "id": person.id,
            "edge_properties": {"level": level, **edge_properties},
        }

    return await m.Statement.Create(
        label="S", about=to(ann, 1), others=[to(ann, 2), to(bob, 3)]
    ).save()


def edges(db_driver) -> list[tuple]:
    """The properties of every edge of the relations, forward and reverse, without the position"""
    rows = run(
        db_driver,
        """
        MATCH ()-[e]->() WHERE type(e) IN ['about', 'about_reverse', 'others', 'others_reverse']
        RETURN type(e) AS type, properties(e) AS p
        """,
    )
    return sorted(
        (
            row["type"],
            tuple(sorted((k, v) for k, v in row["p"].items() if k != "position")),
        )
        for row in rows
    )


@no_type_check
@pytest.mark.parametrize("batch_size", [None, 1])
async def test_a_required_field_added_to_an_edge_model_is_given_on_every_edge(
    db_driver, clear_database, batch_size
):
    old_models, old = declare(models("level"))
    statement = await written(old_models)
    new_models, new = declare(models("level+note"))

    with pytest.raises(PanglossMigrationAnswerNeeded, match="edges that exist"):
        await migrate(old, new)
    await migrate(
        old,
        new,
        answer=with_answers(AddField={"default": "given"}),
        batch_size=batch_size,
    )

    found = edges(db_driver)
    assert len(found) == 6  # (three pairs)
    for _, properties in found:
        assert ("note", "given") in properties
        assert ("pg_edge_model", "Certainty") in properties
    read = await new_models.Statement.get(id=statement.id)
    assert read.about.edge_properties.note == "given"
    assert [o.edge_properties.note for o in read.others] == ["given", "given"]
    assert [o.edge_properties.level for o in read.others] == [2, 3]


@no_type_check
async def test_an_optional_field_added_to_an_edge_model_changes_no_edge(
    db_driver, clear_database
):
    old_models, old = declare(models("level"))
    statement = await written(old_models)
    before = edges(db_driver)
    new_models, new = declare(models("level+optional note"))
    await migrate(old, new)
    assert edges(db_driver) == before
    read = await new_models.Statement.get(id=statement.id)
    assert read.about.edge_properties.note is None


@no_type_check
@pytest.mark.parametrize("batch_size", [None, 1])
async def test_a_field_removed_from_an_edge_model_is_taken_off_both_edges(
    db_driver, clear_database, batch_size
):
    old_models, old = declare(models("level+note"))
    statement = await written(old_models, note="n")
    new_models, new = declare(models("level"))
    await migrate(old, new, batch_size=batch_size)

    found = edges(db_driver)
    assert len(found) == 6
    assert all(name != "note" for _, properties in found for name, _ in properties)
    read = await new_models.Statement.get(id=statement.id)
    assert [o.edge_properties.level for o in read.others] == [2, 3]


@no_type_check
@pytest.mark.parametrize("batch_size", [None, 1])
async def test_a_field_of_an_edge_model_renamed_moves_on_both_edges(
    db_driver, clear_database, batch_size
):
    old_models, old = declare(models("level"))
    statement = await written(old_models)
    new_models, new = declare(models("grade"))
    rename = PossibleRename(what="field", scope="Certainty", old="level", new="grade")
    await migrate(old, new, batch_size=batch_size, confirmed=[rename])

    found = edges(db_driver)
    assert len(found) == 6
    assert all(name != "level" for _, properties in found for name, _ in properties)
    # (forward and reverse in step)
    grades = sorted(dict(properties)["grade"] for _, properties in found)
    assert grades == [1, 1, 2, 2, 3, 3]
    read = await new_models.Statement.get(id=statement.id)
    assert read.about.edge_properties.grade == 1
    assert [o.edge_properties.grade for o in read.others] == [2, 3]


@no_type_check
async def test_each_change_to_an_edge_model_s_fields_is_undone(
    db_driver, clear_database
):
    """(added and removed, renamed and renamed back: what the models before read again, the edges as they were)"""
    old_models, old = declare(models("level+gone"))
    statement = await written(old_models, gone="g")
    before = edges(db_driver)
    _, new = declare(models("grade+note"))
    rename = PossibleRename(what="field", scope="Certainty", old="level", new="grade")
    forward = await migrate(
        old,
        new,
        confirmed=[rename],
        declined=[
            PossibleRename(what="field", scope="Certainty", old="gone", new="note")
        ],
        answer=with_answers(AddField={"default": "given"}),
    )
    assert {change.kind for change in forward} == {
        "AddField",
        "RemoveField",
        "RenameField",
    }

    reversal = reverse_changes(forward, data_view(old))
    assert reversal.lossy
    # (a field that comes back is required: its value is asked for, as a new one's)
    answered = with_answers(AddField={"default": "g"})(reversal.changes)
    await apply_changes(current(), new, answered)

    assert edges(db_driver) == before
    old_models, _ = declare(models("level+gone"))
    read = await old_models.Statement.get(id=statement.id)
    assert (read.about.edge_properties.level, read.about.edge_properties.gone) == (
        1,
        "g",
    )


@no_type_check
async def test_a_dry_run_counts_the_edges_a_change_to_an_edge_model_would_touch(
    db_driver, clear_database
):
    old_models, old = declare(models("level"))
    await written(old_models)
    before = edges(db_driver)
    _, new = declare(models("level+note"))
    changes = with_answers(AddField={"default": "given"})(diff(old, new).changes)

    reports, _ = await dry_run(current(), old, changes)
    (report,) = reports
    assert report.status == "counted"
    assert report.counts["properties_set"] == 6
    assert edges(db_driver) == before
