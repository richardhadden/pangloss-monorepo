"""A structured search of a `Cites` field by what it cites: `is`/`is_any` names the cited document (a citation is a node of
the citing document, `PGCitation`, whose `target_id` is the document cited), through a wrapper too, a citation that
does not protect too, by `Model.Where`, in `$any` and `$mentions`, and in a search that gives ids; the citation node's
own id still finds it"""

from types import SimpleNamespace
from typing import no_type_check

import pytest
from pangloss_core import storage_of
from pangloss_models import (
    Cites,
    Document,
    Entity,
    Match,
    Rel,
    SemanticSpace,
    initialise,
)

pytestmark = pytest.mark.asyncio(loop_scope="session")


def models():
    class Person(Entity):
        pass

    class Statement(Document):
        person: Person

    class Doubted[T](SemanticSpace[T]):
        pass

    class RestsOn[Target](Cites[Target]):
        protect = False

    class Part(Document):
        rests_on: list[RestsOn[Statement]]  # ty: ignore[invalid-type-form]

    class Note(Document):
        evidence: list[Cites[Statement]]  # ty: ignore[invalid-type-form]
        see: Cites[Statement] | None = None  # ty: ignore[invalid-type-form]
        doubted: list[Doubted[Cites[Statement]]]  # ty: ignore[invalid-type-form]
        parts: list[Part]

    initialise()
    return SimpleNamespace(Person=Person, Statement=Statement, Note=Note)


def cite(node) -> dict:
    return {"type": node.type, "id": node.id}


def labels(found) -> list[str]:
    return sorted(item.label for item in found.results)


@no_type_check
async def written():
    m = models()
    ann = await m.Person.Create(label="Ann").save()
    one = await m.Statement.Create(
        label="One", person={"type": "Person", "id": ann.id}
    ).save()
    two = await m.Statement.Create(
        label="Two", person={"type": "Person", "id": ann.id}
    ).save()
    three = await m.Statement.Create(
        label="Three", person={"type": "Person", "id": ann.id}
    ).save()
    await m.Note.Create(
        label="A", evidence=[cite(one)], see=cite(two), doubted=[], parts=[]
    ).save()
    await m.Note.Create(
        label="B", evidence=[cite(one), cite(two)], doubted=[], parts=[]
    ).save()
    await m.Note.Create(
        label="C",
        evidence=[],
        doubted=[{"type": "Doubted", "contents": [cite(three)]}],
        parts=[{"type": "Part", "label": "P", "rests_on": [cite(two)]}],
    ).save()
    return m, one, two, three


@no_type_check
async def test_an_is_on_a_cites_field_finds_what_cites_the_document_named(
    clear_database,
):
    m, one, two, three = await written()

    async def find(**where):
        return labels(await m.Note.search(Match(where=where)))

    assert await find(evidence={"is": str(one.id)}) == ["A", "B"]
    assert await find(evidence={"is": str(two.id)}) == ["B"]
    assert await find(see={"is": str(two.id)}) == ["A"]
    assert await find(see={"is": str(one.id)}) == []
    assert await find(evidence={"is_any": [str(two.id), str(three.id)]}) == ["B"]
    # (through a wrapper)
    assert await find(doubted={"is": str(three.id)}) == ["C"]
    assert await find(**{"$any": {"is": str(two.id)}}) == ["A", "B"]
    assert await find(**{"$not": {"evidence": {"is": str(one.id)}}}) == ["C"]
    # (a citation that does not protect, in a nested document: `$mentions` is of any node of the document)
    assert await find(**{"$mentions": {"is": str(two.id)}}) == ["A", "B", "C"]
    assert await find(**{"$mentions": {"is": str(three.id)}}) == ["C"]
    # (the citation's own id is still that of something the field holds)
    a = next(n for n in (await m.Note.search(Match())).results if n.label == "A")
    held = (await m.Note.get(id=a.id)).evidence[0]
    assert await find(evidence={"is": str(held.id)}) == ["A"]


@no_type_check
async def test_model_where_and_a_search_for_ids_take_the_cited_document(
    clear_database,
):
    m, one, two, three = await written()

    typed = await m.Note.search(m.Note.Where(evidence=Rel(is_=one)))
    assert labels(typed) == ["A", "B"]
    typed = await m.Note.search(m.Note.Where(see=Rel(is_any=[one, two])))
    assert labels(typed) == ["A"]
    found = await storage_of().operations.search_ids(
        m.Note, Match(where={"evidence": {"is": str(two.id)}})
    )
    assert found.count == 1 and [item["label"] for item in found.items] == ["B"]
