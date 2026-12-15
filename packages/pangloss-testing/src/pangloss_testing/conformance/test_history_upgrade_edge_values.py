"""Upgrading a stored version (`pangloss-history`) where an edge model is put on, changed on or taken off a relation's
edges (`AlterEdgeModel`): the same data is written with the old models, then (a) migrated in the database and read
with the new models, and (b) upgraded as a stored version and validated as an `Update` of the new models; the values
of the edges must be the same. (`test_history_upgrade.py` does the same for the values of nodes.)"""

import json
from types import SimpleNamespace as ns
from typing import no_type_check

import pytest
from pangloss_history.upgrade import apply_migrations
from pangloss_models import (
    Document,
    EdgeModel,
    Entity,
    ReifiedRelation,
    ViaEdge,
    hooks,
)
from pangloss_models.migrations import Migration, data_view

from .migration_support import declare, migrate, with_answers

pytestmark = pytest.mark.asyncio(loop_scope="session")


@pytest.fixture
def written():
    """What is written, as JSON, by id (what history stores)"""
    stored: dict[str, dict] = {}

    def keep(event):
        stored[str(event.id)] = json.loads(event.payload.model_dump_json())

    hooks.after_write.append(keep)
    yield stored
    hooks.after_write.remove(keep)


def version(edge: str | None, held: bool = False):
    """`about`, a list of people, its edges of the edge model `edge` or of none; with `held`, each person through an
    `Identification`, whose edge to the person has the edge model (`Identification[ViaEdge[Person, Certainty]]`).
    Every edge model is declared in each version, so that only the relation changes"""

    def declare_it():
        class Certainty(EdgeModel):
            level: int

        class Likelihood(EdgeModel):
            level: int
            note: str

        class Person(Entity):
            pass

        class Identification[T](ReifiedRelation[T]):
            pass

        edge_model = {"Certainty": Certainty, "Likelihood": Likelihood}.get(edge)
        person = ViaEdge[Person, edge_model] if edge_model else Person
        if held:
            person = Identification[person]

        class Statement(Document):
            about: list[person]

        return ns(Person=Person, Statement=Statement)

    return declare_it


def edge_values(items, held: bool) -> list:
    """The values of the edges of each, by the person (none where its edge has no edge model); with `held`, of the
    edge from each wrapper to the person"""
    found = []
    for item in items:
        if held:
            item = item.target[0]
        values = getattr(item, "edge_properties", None)
        found.append(
            (str(item.id), values.model_dump() if values is not None else None)
        )
    return sorted(found, key=lambda pair: pair[0])


@no_type_check
@pytest.mark.parametrize(
    "before, after, defaults, removed",
    [
        # (put on: the default given to every edge)
        (None, "Certainty", {"level": 3}, []),
        # (changed: the values of the fields both have kept, the other given)
        ("Certainty", "Likelihood", {"note": "seen"}, []),
        # (taken off: the values gone, and said)
        ("Certainty", None, None, ["level", "level"]),
    ],
)
@pytest.mark.parametrize("held", [False, True], ids=["own edges", "held"])
async def test_the_values_of_edges_are_upgraded_as_the_migration_leaves_them(
    db_driver, clear_database, written, before, after, defaults, removed, held
):
    old_models, old = declare(version(before, held))
    ann = await old_models.Person.Create(label="Ann").save()
    bob = await old_models.Person.Create(label="Bob").save()

    def to(person, level):
        reference = {"type": "Person", "id": person.id}
        if before:
            reference["edge_properties"] = {"level": level}
        if held:
            return {"type": "Identification", "target": [reference]}
        return reference

    saved = await old_models.Statement.Create(
        label="S", about=[to(ann, 1), to(bob, 2)]
    ).save()
    new_models, new = declare(version(after, held))

    answer = with_answers(AlterEdgeModel={"defaults": defaults}) if defaults else None
    changes = await migrate(old, new, answer=answer)
    assert [tuple(c.held) for c in changes if c.kind == "AlterEdgeModel"] == [
        ("Identification.target",) if held else ()
    ]
    result = apply_migrations(
        written[str(saved.id)],
        data_view(old),
        [Migration(app="t", name="0002_edges", changes=tuple(changes))],
    )

    read = await new_models.Statement.get(id=saved.id)
    upgraded = new_models.Statement.Update.model_validate(result.data)
    assert edge_values(upgraded.about, held) == edge_values(read.about, held)
    assert [p.field for p in result.problems if p.kind == "removed-field"] == removed
    assert not [p for p in result.problems if p.blocking]
