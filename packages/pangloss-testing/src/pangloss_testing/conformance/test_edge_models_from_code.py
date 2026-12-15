"""`pangloss record-edge-models` at the database (`pangloss_cypher.migrations.record.record_edge_models_of`): the edges
of a database written before edges said which edge model they are of are given it by the models of the code, as the
shipped migration `RecordEdgeModels` gives it by the models of the migrations; counted in a dry run that changes
nothing, in batches or at once, and a second run has nothing to do"""

from types import SimpleNamespace as ns
from typing import no_type_check

import pytest
from pangloss_cypher.migrations.record import record_edge_models_of
from pangloss_models import Document, EdgeModel, Entity, ReifiedRelation, ViaEdge
from pangloss_testing.under_test.database import current

from .helpers import run
from .migration_support import declare

pytestmark = pytest.mark.asyncio(loop_scope="session")

KEY = "pg_edge_model"


def models():
    class Certainty(EdgeModel):
        value: int

    class Likelihood(EdgeModel):
        value: int

    class Person(Entity):
        pass

    class Place(Entity):
        pass

    class InRole[T](ReifiedRelation[T]):
        pass

    class Doc(Document):
        who: list[ViaEdge[Person, Certainty] | ViaEdge[Place, Likelihood]]
        plainly: list[Person]
        roles: list[InRole[ViaEdge[Person, Certainty]]]

    return ns(**locals())


def ref(item, **edge):
    made = {"type": item.type, "id": item.id}
    if edge:
        made["edge_properties"] = edge
    return made


def edges(db_driver) -> list[tuple]:
    rows = run(
        db_driver,
        f"""
        MATCH (a)-[e]->(b)
        WHERE type(e) IN ['who', 'who_reverse', 'plainly', 'plainly_reverse', 'target', 'target_reverse']
        RETURN a.type AS source, type(e) AS type, b.type AS target, e.{KEY} AS model
        """,
    )
    return sorted((r["source"], r["type"], r["target"], r["model"]) for r in rows)


@no_type_check
async def populated(m) -> None:
    john = await m.Person.Create(label="John").save()
    rome = await m.Place.Create(label="Rome").save()
    await m.Doc.Create(
        label="d",
        who=[ref(john, value=2), ref(rome, value=9)],
        plainly=[ref(john)],
        roles=[{"type": "InRole", "target": [ref(john, value=5)]}],
    ).save()


AS_WRITTEN = [
    ("Doc", "plainly", "Person", None),
    ("Doc", "who", "Person", "Certainty"),
    ("Doc", "who", "Place", "Likelihood"),
    ("InRole", "target", "Person", "Certainty"),
    ("Person", "plainly_reverse", "Doc", None),
    ("Person", "target_reverse", "InRole", "Certainty"),
    ("Person", "who_reverse", "Doc", "Certainty"),
    ("Place", "who_reverse", "Doc", "Likelihood"),
]


@pytest.mark.parametrize("batch_size", [None, 1])
@no_type_check
async def test_the_edges_are_given_the_edge_models_of_the_code(
    db_driver, clear_database, batch_size
):
    m, snapshot = declare(models)
    await populated(m)
    assert edges(db_driver) == AS_WRITTEN
    # (as a database written before edges said it: none says it, and one says it of an edge with no edge model)
    run(db_driver, f"MATCH ()-[e]->() WHERE e.{KEY} IS NOT NULL SET e.{KEY} = null")
    run(db_driver, f"MATCH (:Doc)-[e:plainly]->() SET e.{KEY} = 'Certainty'")
    before = edges(db_driver)

    # (counted, and nothing changed)
    counted = await record_edge_models_of(snapshot, dry_run=True, database=current())
    assert counted == {"Certainty": 4, "Likelihood": 2, None: 1}
    assert edges(db_driver) == before

    done = await record_edge_models_of(
        snapshot, batch_size=batch_size, database=current()
    )
    assert done == counted
    assert edges(db_driver) == AS_WRITTEN

    # (again: there is nothing to do)
    assert await record_edge_models_of(snapshot, database=current()) == {}
    assert await record_edge_models_of(snapshot, dry_run=True, database=current()) == {}
    assert edges(db_driver) == AS_WRITTEN
