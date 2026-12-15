"""A relation with an edge model whose values are all null: the edge keeps no value at all (a database stores no null
property), only which edge model it is of. What is read gives the edge model with every field `None` (a field with no
default too), at each place an edge model can be (directly, on the edge into a wrapper, on a wrapper's edge to what it
holds), in the read of the document and in what an entity reads back of what refers to it (whole, and a page at a
time); and saved again as it was read, it is the same"""

from types import SimpleNamespace as ns
from typing import no_type_check

import pytest
from pangloss_core import storage_of
from pangloss_models import Document, EdgeModel, Entity, ReifiedRelation, ViaEdge

from .helpers import run
from .migration_support import declare

pytestmark = pytest.mark.asyncio(loop_scope="session")


def models():
    class Certainty(EdgeModel):
        # (one with no default, which a write has to give, if only as null; one that may be left out)
        level: int | None
        note: str | None = None

    class Person(Entity):
        pass

    class Identification[T](ReifiedRelation[T]):
        pass

    class Statement(Document):
        about: ViaEdge[Person, Certainty]
        others: list[ViaEdge[Person, Certainty]]
        # (on the edge into a wrapper, and on the wrapper's edge to the person)
        outer: list[ViaEdge[Identification[Person], Certainty]]
        inner: list[Identification[ViaEdge[Person, Certainty]]]

    return ns(Person=Person, Statement=Statement)


def to(person, **values):
    return {"type": "Person", "id": person.id, "edge_properties": values}


async def written(m):
    """A statement whose every edge model has every value null (`note` left out)"""
    values = {"level": None}
    ann = await m.Person.Create(label="Ann").save()
    bob = await m.Person.Create(label="Bob").save()
    statement = await m.Statement.Create(
        label="S",
        about=to(ann, **values),
        others=[to(ann, **values), to(bob, **values)],
        outer=[
            {
                "type": "Identification",
                "target": [{"type": "Person", "id": bob.id}],
                "edge_properties": values,
            }
        ],
        inner=[{"type": "Identification", "target": [to(ann, **values)]}],
    ).save()
    return ns(ann=ann, bob=bob, statement=statement)


def edge_values(read) -> list:
    """The values of every edge model of a read statement, as dicts, in the order of the fields"""
    found = [read.about, *read.others, *read.outer, *[i.target[0] for i in read.inner]]
    return [
        (type(f.edge_properties).__name__, f.edge_properties.model_dump())
        for f in found
    ]


NULL = {"level": None, "note": None}


def stored(db_driver) -> list[tuple]:
    rows = run(
        db_driver,
        """
        MATCH (a)-[e]->(b) WHERE e.pg_edge_model IS NOT NULL AND e.reverse IS NULL
        RETURN type(e) AS type, e.pg_edge_model AS model, e.level AS level, e.note AS note
        """,
    )
    return sorted((r["type"], r["model"], r["level"], r["note"]) for r in rows)


@no_type_check
async def test_an_edge_model_with_every_value_null_is_read_with_its_fields_none(
    db_driver, clear_database
):
    m, _ = declare(models)
    data = await written(m)
    # (the edges have no value, only the edge model they are of)
    assert stored(db_driver) == sorted(
        [
            ("about", "Certainty", None, None),
            ("others", "Certainty", None, None),
            ("others", "Certainty", None, None),
            ("outer", "Certainty", None, None),
            ("target", "Certainty", None, None),
        ]
    )

    read = await m.Statement.get(data.statement.id)
    assert edge_values(read) == [("Certainty", NULL)] * 5


@no_type_check
async def test_what_an_entity_reads_back_through_a_wrapper_has_the_edge_model(
    db_driver, clear_database
):
    m, _ = declare(models)
    data = await written(m)

    # (Ann: in `inner`, by a wrapper whose edge to her has the edge model; Bob: in `outer`, by a wrapper the edge into
    # which has it)
    ann = await m.Person.get(data.ann.id)
    (through,) = ann.inner_reverse
    assert through.inner[0].target[0].edge_properties.model_dump() == NULL
    bob = await m.Person.get(data.bob.id)
    (through,) = bob.outer_reverse
    assert through.outer[0].edge_properties.model_dump() == NULL

    # (and read a page at a time)
    operations = storage_of().operations
    page = await operations.get_incoming(m.Person, data.ann.id, "inner_reverse")
    assert page.items == ann.inner_reverse


@no_type_check
async def test_saved_again_as_it_was_read_it_is_the_same(db_driver, clear_database):
    m, _ = declare(models)
    data = await written(m)
    before = stored(db_driver)

    read = await m.Statement.get(data.statement.id)
    await m.Statement.Update(**read.model_dump(exclude={"meta"})).save()
    assert stored(db_driver) == before
    assert (
        edge_values(await m.Statement.get(data.statement.id))
        == [("Certainty", NULL)] * 5
    )

    # (a value given, and taken away again)
    read = await m.Statement.get(data.statement.id)
    payload = read.model_dump(exclude={"meta"})
    payload["about"]["edge_properties"] = {"level": 3, "note": None}
    await m.Statement.Update(**payload).save()
    read = await m.Statement.get(data.statement.id)
    assert read.about.edge_properties.level == 3
    payload = read.model_dump(exclude={"meta"})
    payload["about"]["edge_properties"] = {"level": None, "note": None}
    await m.Statement.Update(**payload).save()
    assert stored(db_driver) == before
    assert (
        edge_values(await m.Statement.get(data.statement.id))
        == [("Certainty", NULL)] * 5
    )
