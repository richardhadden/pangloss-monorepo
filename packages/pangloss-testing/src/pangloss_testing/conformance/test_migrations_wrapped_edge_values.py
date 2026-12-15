"""The values of an edge model when a relation is wrapped or unwrapped (a reified relation, a semantic space): they go
with the relation to the edge that keeps them as the write puts them, the edge into the wrapper
(`ViaEdge[Identification[Person], Certainty]`) or the wrapper's edge to what it holds
(`Identification[ViaEdge[Person, Certainty]]`), and back; on a single relation and a list, at once and in batches,
and undone. And an edge model taken off what a wrapper holds (`Identification[ViaEdge[Person, Certainty]]` to
`Identification[Person]`) takes its values off those edges"""

from types import SimpleNamespace as ns
from typing import no_type_check

import pytest
from pangloss_models import (
    Document,
    EdgeModel,
    Entity,
    PanglossMigrationAnswerNeeded,
    ReifiedRelation,
    SemanticSpace,
    ViaEdge,
)
from pangloss_models.migrations import data_view
from pangloss_models.migrations.reverse import reverse_changes
from pangloss_cypher.migrations import apply_changes
from pangloss_testing.under_test.database import current

from .helpers import run
from .migration_support import declare, migrate, with_answers

pytestmark = pytest.mark.asyncio(loop_scope="session")


def models(kind: str):
    """`about` (single) and `others` (a list) to people, with `Certainty` on the edge: directly (`plain`), on the edge
    into a wrapper (`outer`, `space outer`), on the wrapper's edge to the person (`inner`, `space inner`), or through
    a wrapper with no edge model (`wrapped`)"""

    def version():
        class Certainty(EdgeModel):
            level: int

        class Person(Entity):
            pass

        class Identification[T](ReifiedRelation[T]):
            pass

        class Doubted[T](SemanticSpace[T]):
            pass

        if kind == "plain":

            class Statement(Document):
                about: ViaEdge[Person, Certainty]
                others: list[ViaEdge[Person, Certainty]]

        elif kind == "outer":

            class Statement(Document):
                about: ViaEdge[Identification[Person], Certainty]
                others: list[ViaEdge[Identification[Person], Certainty]]

        elif kind == "inner":

            class Statement(Document):
                about: Identification[ViaEdge[Person, Certainty]]
                others: list[Identification[ViaEdge[Person, Certainty]]]

        elif kind == "wrapped":

            class Statement(Document):
                about: Identification[Person]
                others: list[Identification[Person]]

        elif kind == "space outer":

            class Statement(Document):
                about: ViaEdge[Doubted[Person], Certainty]
                others: list[ViaEdge[Doubted[Person], Certainty]]

        elif kind == "space inner":

            class Statement(Document):
                about: Doubted[ViaEdge[Person, Certainty]]
                others: list[Doubted[ViaEdge[Person, Certainty]]]

        else:
            raise AssertionError(kind)

        return ns(Person=Person, Statement=Statement)

    return version


async def people(m):
    ann = await m.Person.Create(label="Ann").save()
    bob = await m.Person.Create(label="Bob").save()
    return ann, bob


def to(person, level):
    return {
        "type": "Person",
        "id": person.id,
        "edge_properties": {"level": level},
    }


async def written_plain(m):
    """A statement with the levels 1 (`about`, Ann), 2 and 3 (`others`, Ann and Bob) on its edges"""
    ann, bob = await people(m)
    return await m.Statement.Create(
        label="S", about=to(ann, 1), others=[to(ann, 2), to(bob, 3)]
    ).save()


async def written_inner(m):
    """The same statement, each relation through an `Identification` with the level on its edge to the person"""
    ann, bob = await people(m)

    def wrapped(person, level):
        return {"type": "Identification", "target": [to(person, level)]}

    return await m.Statement.Create(
        label="S",
        about=wrapped(ann, 1),
        others=[wrapped(ann, 2), wrapped(bob, 3)],
    ).save()


def levels(db_driver) -> list[tuple]:
    """For each edge with a `level` (forward and reverse): its type, the level, the edge model it says, and the class
    and label of the node at each end, in order"""
    rows = run(
        db_driver,
        """
        MATCH (a)-[e]->(b) WHERE e.level IS NOT NULL
        RETURN type(e) AS type, e.level AS level, e.pg_edge_model AS model,
               coalesce(a.label, a.type) AS a, coalesce(b.label, b.type) AS b, e.pg_position AS position
        """,
    )
    return sorted(
        (r["type"], r["level"], r["model"], r["a"], r["b"], r["position"]) for r in rows
    )


def through_wrapper(wrapper: str, held: str, outer: bool) -> list[tuple]:
    """What `levels` gives for the statement wrapped in `wrapper` (its field `held`), the levels on the edges into it
    (`outer`) or on its edges to the people"""
    found = []
    for field, level, person, position in (
        ("about", 1, "Ann", 0),
        ("others", 2, "Ann", 0),
        ("others", 3, "Bob", 1),
    ):
        if outer:
            found += [
                (field, level, "Certainty", "S", wrapper, position),
                (f"{field}_reverse", level, "Certainty", wrapper, "S", None),
            ]
        else:
            found += [
                (held, level, "Certainty", wrapper, person, 0),
                (f"{held}_reverse", level, "Certainty", person, wrapper, None),
            ]
    return sorted(found)


PLAIN = sorted(
    [
        ("about", 1, "Certainty", "S", "Ann", 0),
        ("about_reverse", 1, "Certainty", "Ann", "S", None),
        ("others", 2, "Certainty", "S", "Ann", 0),
        ("others", 3, "Certainty", "S", "Bob", 1),
        ("others_reverse", 2, "Certainty", "Ann", "S", None),
        ("others_reverse", 3, "Certainty", "Bob", "S", None),
    ]
)


@no_type_check
@pytest.mark.parametrize(
    "kind, wrapper, held, outer",
    [
        ("outer", "Identification", "target", True),
        ("inner", "Identification", "target", False),
        ("space outer", "Doubted", "contents", True),
        ("space inner", "Doubted", "contents", False),
    ],
)
@pytest.mark.parametrize("batch_size", [None, 1])
async def test_a_relation_wrapped_keeps_its_edge_values_where_the_write_puts_them(
    db_driver, clear_database, kind, wrapper, held, outer, batch_size
):
    old_models, old = declare(models("plain"))
    statement = await written_plain(old_models)
    new_models, new = declare(models(kind))
    changes = await migrate(old, new, batch_size=batch_size)
    assert "WrapRelation" in [change.kind for change in changes]

    assert levels(db_driver) == through_wrapper(wrapper, held, outer)
    read = await new_models.Statement.get(id=statement.id)
    if outer:
        assert read.about.edge_properties.level == 1
        assert [o.edge_properties.level for o in read.others] == [2, 3]
    else:
        assert getattr(read.about, held)[0].edge_properties.level == 1
        assert [getattr(o, held)[0].edge_properties.level for o in read.others] == [
            2,
            3,
        ]

    # ... and unwrapped again, by the migration that undoes it
    reversal = reverse_changes(changes, data_view(old))
    await apply_changes(current(), new, reversal.changes)
    assert levels(db_driver) == PLAIN
    old_models, _ = declare(models("plain"))
    read = await old_models.Statement.get(id=statement.id)
    assert read.about.edge_properties.level == 1
    assert [o.edge_properties.level for o in read.others] == [2, 3]


@no_type_check
@pytest.mark.parametrize("batch_size", [None, 1])
async def test_a_relation_unwrapped_takes_the_values_from_the_wrappers_edge(
    db_driver, clear_database, batch_size
):
    old_models, old = declare(models("inner"))
    statement = await written_inner(old_models)
    new_models, new = declare(models("plain"))
    changes = await migrate(old, new, batch_size=batch_size)
    assert [change.kind for change in changes] == [
        "UnwrapRelation",
        "AlterEdgeModel",
        "UnwrapRelation",
        "AlterEdgeModel",
    ]
    # (no value asked for: every edge has the one it had)
    assert levels(db_driver) == PLAIN
    read = await new_models.Statement.get(id=statement.id)
    assert read.about.edge_properties.level == 1
    assert [o.edge_properties.level for o in read.others] == [2, 3]


@no_type_check
@pytest.mark.parametrize("batch_size", [None, 1])
async def test_a_relation_wrapped_where_no_edge_has_an_edge_model_loses_the_values(
    db_driver, clear_database, batch_size
):
    old_models, old = declare(models("plain"))
    statement = await written_plain(old_models)
    new_models, new = declare(models("wrapped"))
    await migrate(old, new, batch_size=batch_size)
    assert levels(db_driver) == []
    read = await new_models.Statement.get(id=statement.id)
    assert [o.target[0].label for o in read.others] == ["Ann", "Bob"]


@no_type_check
@pytest.mark.parametrize("batch_size", [None, 1])
async def test_an_edge_model_taken_off_what_a_wrapper_holds_takes_its_values_off(
    db_driver, clear_database, batch_size
):
    old_models, old = declare(models("inner"))
    statement = await written_inner(old_models)
    new_models, new = declare(models("wrapped"))
    changes = await migrate(old, new, batch_size=batch_size)
    assert {change.kind for change in changes} == {
        "AlterRelationTarget",
        "AlterEdgeModel",
    }
    assert {
        tuple(change.held) for change in changes if change.kind == "AlterEdgeModel"
    } == {("Identification.target",)}

    assert levels(db_driver) == []
    edge_models = run(
        db_driver,
        "MATCH ()-[e]->() WHERE e.pg_edge_model IS NOT NULL RETURN count(e) AS n",
    )
    assert edge_models == [{"n": 0}]
    read = await new_models.Statement.get(id=statement.id)
    assert [o.target[0].label for o in read.others] == ["Ann", "Bob"]


@no_type_check
@pytest.mark.parametrize("batch_size", [None, 1])
async def test_an_edge_model_put_on_what_a_wrapper_holds_asks_for_its_values(
    db_driver, clear_database, batch_size
):
    old_models, old = declare(models("wrapped"))
    ann, bob = await people(old_models)

    def wrapped(person):
        return {
            "type": "Identification",
            "target": [{"type": "Person", "id": person.id}],
        }

    statement = await old_models.Statement.Create(
        label="S", about=wrapped(ann), others=[wrapped(ann), wrapped(bob)]
    ).save()
    new_models, new = declare(models("inner"))
    with pytest.raises(PanglossMigrationAnswerNeeded, match="level"):
        await migrate(old, new)
    changes = await migrate(
        old,
        new,
        answer=with_answers(AlterEdgeModel={"defaults": {"level": 4}}),
        batch_size=batch_size,
    )
    assert {
        tuple(change.held) for change in changes if change.kind == "AlterEdgeModel"
    } == {("Identification.target",)}

    # (the value answered, on the wrapper's edges to the people, both of each pair, and nowhere else)
    assert levels(db_driver) == sorted(
        [
            (name, 4, "Certainty", "Identification", person, position)
            for person in ("Ann", "Ann", "Bob")
            for name, position in (("target", 0),)
        ]
        + [
            ("target_reverse", 4, "Certainty", person, "Identification", None)
            for person in ("Ann", "Ann", "Bob")
        ]
    )
    read = await new_models.Statement.get(id=statement.id)
    assert read.about.target[0].edge_properties.level == 4
    assert [o.target[0].edge_properties.level for o in read.others] == [4, 4]


@no_type_check
@pytest.mark.xfail(
    strict=True,
    reason="the reversal (`reverse_changes`) puts the AlterEdgeModel(old=[Certainty], new=[]) of the relation's own "
    "edges before the WrapRelation that undoes the unwrap: it takes the values off before the wrap would carry them",
)
async def test_an_unwrap_undone_gives_the_values_back_to_the_wrappers_edges(
    db_driver, clear_database
):
    old_models, old = declare(models("inner"))
    statement = await written_inner(old_models)
    before = levels(db_driver)
    _, new = declare(models("plain"))
    changes = await migrate(old, new)

    reversal = reverse_changes(changes, data_view(old))
    await apply_changes(current(), new, reversal.changes)
    assert levels(db_driver) == before
    old_models, _ = declare(models("inner"))
    read = await old_models.Statement.get(id=statement.id)
    assert read.about.target[0].edge_properties.level == 1


@no_type_check
@pytest.mark.xfail(
    strict=True,
    reason="the reversal (`reverse_changes`) puts the held AlterEdgeModel(new=[Certainty]) before the "
    "AlterRelationTarget that puts the edge model back on what the wrapper holds: no edge at that path is of "
    "Certainty yet, so no value is asked for, and none given",
)
async def test_an_edge_model_taken_off_what_a_wrapper_holds_undone_asks_for_its_values_again(
    db_driver, clear_database
):
    old_models, old = declare(models("inner"))
    statement = await written_inner(old_models)
    _, new = declare(models("wrapped"))
    changes = await migrate(old, new)

    reversal = reverse_changes(changes, data_view(old))
    assert reversal.lossy
    with pytest.raises(PanglossMigrationAnswerNeeded, match="level"):
        await apply_changes(current(), new, reversal.changes)
    answered = with_answers(AlterEdgeModel={"defaults": {"level": 5}})(reversal.changes)
    await apply_changes(current(), new, answered)
    old_models, _ = declare(models("inner"))
    read = await old_models.Statement.get(id=statement.id)
    assert [o.target[0].edge_properties.level for o in read.others] == [5, 5]
