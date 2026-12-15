"""A structured search of a `Cites` field by what it cites: `is`/`is_any` names the cited document (a citation is a node of
the citing document, `PGCitation`, whose `target_id` is the document cited), through a wrapper too, a citation that
does not protect too, by `Model.Where`, in `$any` and `$mentions`, and in a search that gives ids; the citation node's
own id still finds it. A pattern of the class cited is of the document cited, and `$incoming` of a document is of
what cites it; a cited basis is found by what was chosen (`via_id`). What is cited is found only if the reader may
see it: never when it is deleted (or its head is), only by a reader who may see what is not published when it is not"""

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
from pangloss_users import see_unpublished

from .helpers import run
from .test_citations_basis import models as basis_models
from .test_citations_basis import resolving  # noqa: F401
from .test_citations_basis import world as basis_world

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

    class Factoid(Document):
        statements: list[Statement]

    initialise()
    return SimpleNamespace(
        Person=Person, Statement=Statement, Note=Note, Part=Part, Factoid=Factoid
    )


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


# --- a pattern of what is cited, and what cites a document ---------------------------------------------------------------


@no_type_check
async def test_a_pattern_of_the_class_cited_is_of_the_document_cited(clear_database):
    m, one, two, three = await written()

    async def find(**where):
        return labels(await m.Note.search(Match(where=where)))

    def statement(**where):
        return {"type": "Statement", "where": where}

    assert await find(evidence=statement(label={"eq": "Two"})) == ["B"]
    assert await find(evidence=statement(label={"eq": "Three"})) == []
    # (a relation of what is cited)
    ann = (await m.Person.search(Match())).results[0]
    assert await find(evidence=statement(person={"is": str(ann.id)})) == ["A", "B"]
    assert await find(see=statement(label={"starts_with": "t"})) == ["A"]
    # (through a wrapper; in a nested document, by a citation that does not protect; any relation)
    assert await find(doubted=statement(label={"eq": "Three"})) == ["C"]
    in_part = {"type": "Part", "where": {"rests_on": statement(label={"eq": "Two"})}}
    assert await find(parts=in_part) == ["C"]
    assert await find(**{"$any": statement(label={"eq": "One"})}) == ["A", "B"]
    assert await find(**{"$not": {"evidence": statement(label={"eq": "One"})}}) == ["C"]
    # (typed, and a pattern of the citation node as it was)
    typed = await m.Note.search(
        m.Note.Where(evidence=m.Statement.Where(label={"eq": "One"}))
    )
    assert labels(typed) == ["A", "B"]
    assert await find(
        evidence={"type": "PGCitation", "where": {"target_id": {"eq": str(two.id)}}}
    ) == ["B"]


@no_type_check
async def test_incoming_of_a_document_is_what_cites_it(clear_database):
    m, one, two, three = await written()

    async def find(**where):
        return labels(await m.Statement.search(Match(where=where)))

    def incoming(**item):
        return {"$incoming": item}

    assert await find(**incoming(type="Note", field="evidence")) == ["One", "Two"]
    assert await find(**incoming(type="Note", field="see")) == ["Two"]
    assert await find(**incoming(type="Note", field="doubted")) == ["Three"]
    assert await find(**incoming(type="Note")) == ["One", "Three", "Two"]
    assert await find(
        **incoming(type="Note", field="evidence", where={"label": {"eq": "A"}})
    ) == ["One"]
    # (by a nested document's citation that does not protect)
    assert await find(**incoming(type="Part")) == ["Two"]
    # (inside a pattern: notes that cite a statement B cites)
    notes = await m.Note.search(
        Match(
            where={
                "evidence": {
                    "type": "Statement",
                    "where": incoming(type="Note", where={"label": {"eq": "B"}}),
                }
            }
        )
    )
    assert labels(notes) == ["A", "B"]


# --- what the reader may see of what is cited ----------------------------------------------------------------------------


@no_type_check
async def test_a_citation_of_what_is_deleted_is_not_found(clear_database):
    m, one, two, three = await written()
    ann = {"type": "Person", "id": (await m.Person.search(Match())).results[0].id}
    four = await m.Statement.Create(label="Four", person=ann).save()
    factoid = await m.Factoid.Create(
        label="F", statements=[{"type": "Statement", "label": "Five", "person": ann}]
    ).save(detail=True)
    five = factoid.statements[0]
    # (citations that do not protect, so that what they cite may be deleted)
    await m.Note.Create(
        label="D",
        evidence=[],
        doubted=[],
        parts=[{"type": "Part", "label": "P", "rests_on": [cite(four), cite(five)]}],
    ).save()

    async def find(**where):
        return labels(await m.Note.search(Match(where=where)))

    def part(rests_on):
        return {"parts": {"type": "Part", "where": {"rests_on": rests_on}}}

    for cited in (four, five):
        assert await find(**{"$mentions": {"is": str(cited.id)}}) == ["D"]
        assert await find(**part({"is": str(cited.id)})) == ["D"]
        assert await find(
            **part({"type": "Statement", "where": {"label": {"eq": cited.label}}})
        ) == ["D"]

    await m.Statement.delete(four.id)
    # (a part of a head that is deleted)
    await m.Factoid.delete(factoid.id)
    for cited in (four, five):
        assert await find(**{"$mentions": {"is": str(cited.id)}}) == []
        assert await find(**part({"is": str(cited.id)})) == []
        assert (
            await find(
                **part({"type": "Statement", "where": {"label": {"eq": cited.label}}})
            )
            == []
        )
    found = await storage_of().operations.search_ids(
        m.Note, Match(where={"$mentions": {"is": str(five.id)}})
    )
    assert found.count == 0

    await m.Factoid.undelete(factoid.id)
    assert await find(**part({"is": str(five.id)})) == ["D"]


@no_type_check
async def test_a_citation_of_what_is_not_published_is_found_only_by_who_may_see_it(
    clear_database, db_driver
):
    m, one, two, three = await written()
    run(
        db_driver,
        "MATCH (h:HeadNode {id: $id}) SET h.published = false",
        id=str(one.id),
    )

    async def find(**where):
        return labels(await m.Note.search(Match(where=where)))

    by_id = {"evidence": {"is": str(one.id)}}
    by_pattern = {"evidence": {"type": "Statement", "where": {"label": {"eq": "One"}}}}
    assert await find(**by_id) == ["A", "B"]
    assert await find(**by_pattern) == ["A", "B"]
    token = see_unpublished.set(False)
    try:
        assert await find(**by_id) == []
        assert await find(**by_pattern) == []
        assert await find(**{"$any": {"is": str(one.id)}}) == []
        # (what else they cite is as it was)
        assert await find(evidence={"is": str(two.id)}) == ["B"]
    finally:
        see_unpublished.reset(token)
    for seeing, count in ((True, 2), (False, 0)):
        found = await storage_of().operations.search_ids(
            m.Note, Match(where=by_id), see_unpublished=seeing
        )
        assert found.count == count


# --- a cited basis --------------------------------------------------------------------------------------------------------


@no_type_check
async def test_a_cited_basis_is_found_by_what_was_chosen(
    clear_database,
    resolving,  # noqa: F811
):
    m = basis_models()
    w = await basis_world(m, resolving)
    await m.Argument.Create(label="A", evidence=[cite(w.digest)]).save()
    await m.Argument.Create(label="B", evidence=[cite(w.birth)]).save()

    async def find(**where):
        return labels(await m.Argument.search(Match(where=where)))

    assert await find(evidence={"is": str(w.digest.id)}) == ["A"]
    assert await find(evidence={"is_any": [str(w.digest.id), str(w.birth.id)]}) == [
        "A",
        "B",
    ]
    # (by any relation: a `Digest` is no class `evidence` cites, so not by a pattern of the field)
    assert await find(**{"$any": {"type": "Digest"}}) == ["A"]
    assert await find(**{"$mentions": {"is": str(w.digest.id)}}) == ["A"]
    # (what was chosen is not protected: deleted, the basis does not find it)
    await m.Digest.delete(w.digest.id)
    assert await find(evidence={"is": str(w.digest.id)}) == []
