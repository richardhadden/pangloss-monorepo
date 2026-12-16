"""The search text a node keeps beside its label (`pangloss_cypher.search_text`, implementation_docs/search-text.md,
step 2): `search_folded`, the folded words of the fields of its class marked `Searchable()`, written with the node by
every write; `search_arriving` and `search_public`, which a worker writes on an entity, kept by an update of it. None
of them is a field: no read gives them. The text index `search_text` is on `search_folded` and `search_arriving`."""

from typing import Annotated, no_type_check
from uuid import uuid7

import httpx2 as httpx
import pytest
from pangloss_api import create_app
from pangloss_cypher import search_text
from pangloss_cypher.transactions import dialect
from pangloss_models import (
    Document,
    Embedded,
    Entity,
    ReifiedRelation,
    Searchable,
    initialise,
)
from pangloss_testing.kept_models import kept
from pangloss_users import service

from pangloss_testing.backends import under_test

from .helpers import run

pytestmark = pytest.mark.asyncio(loop_scope="session")

PASSWORD = "correct horse"


class Names(dict):
    __getattr__ = dict.__getitem__


@no_type_check
def declare() -> Names:
    class Person(Entity):
        aliases: Annotated[list[str], Searchable()] = []
        nickname: Annotated[str | None, Searchable()] = None

    # (a class below it, with more text of its own: what a change of class goes to)
    class Ruler(Person):
        title: Annotated[str | None, Searchable()] = None

    # (no text of its own)
    class Place(Entity):
        pass

    class Page(Embedded):
        transcription: Annotated[str, Searchable()]

    class InRole[T](ReifiedRelation[T]):
        role: Annotated[str | None, Searchable()] = None

    class Naming(Document):
        named: Person
        written: Annotated[str | None, Searchable()] = None

    class Factoid(Document):
        namings: list[Naming]
        people: list[InRole[Person]]
        page: Page | None = None
        place: Place | None = None

    initialise()
    return Names(locals())


def stored(db_driver, id) -> dict:
    """The properties of a node as they are stored"""
    rows = run(db_driver, "MATCH (n {id: $id}) RETURN properties(n) AS p", id=str(id))
    assert len(rows) == 1, f"no node {id}"
    return rows[0]["p"]


def folded(db_driver, id) -> str | None:
    return stored(db_driver, id).get(search_text.SEARCH_FOLDED)


def no_search_text(value) -> bool:
    """Whether a read (a view, a list, JSON), at any depth, has none of the search text"""
    names = {*search_text.STORED, "searchFolded", "searchArriving", "searchPublic"}
    text = str(value.model_dump() if hasattr(value, "model_dump") else value)
    return not any(name in text for name in names)


async def logged_in(client) -> dict:
    if await service.get_user("john") is None:
        await service.create_user("john", "john@example.com", PASSWORD)
    response = await client.post(
        "/api/users/token", data={"username": "john", "password": PASSWORD}
    )
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def found(db_driver, words: str) -> set[str]:
    """The ids of the nodes the text index `search_text` finds for every word, asked as the backend asks it"""
    cypher = dialect()
    ids: set[str] | None = None
    for pattern in cypher.search_patterns(words):
        rows = run(
            db_driver,
            f"CALL {cypher.text_search(search_text.INDEX_NAME, '$pattern', '{limit: 1000}')} "
            "YIELD node RETURN node.id AS id",
            pattern=pattern,
        )
        hits = {row["id"] for row in rows}
        ids = hits if ids is None else ids & hits
    return ids or set()


async def a_factoid(m, person, **more):
    return await m.Factoid.Create(
        label="A factoid",
        namings=[
            {
                "type": "Naming",
                "label": "Named",
                "named": {"type": "Person", "id": person.id},
                "written": "Karolus Imperator",
            }
        ],
        people=[
            {
                "type": "InRole",
                "role": "Rex Francorum",
                "target": [{"type": "Person", "id": person.id}],
            }
        ],
        page={"type": "Page", "transcription": "Hic iacet Karolus"},
        **more,
    ).save()


@pytest.mark.kept_models
@no_type_check
async def test_an_entity_keeps_the_folded_distinct_words_of_its_marked_fields(
    db_driver, clear_database
):
    m = kept(declare)
    person = await m.Person.Create(
        label="Charlemagne",
        aliases=["Karl der Große", "Carolus Magnus", "Karl"],
        nickname="Le Grand",
    ).save()
    place = await m.Place.Create(label="Aachen").save()

    # (in the order of the fields, then of the words; the label is not in it)
    assert folded(db_driver, person.id) == "karl der grosse carolus magnus le grand"
    # (a class with no marked field has none)
    assert search_text.SEARCH_FOLDED not in stored(db_driver, place.id)


@pytest.mark.kept_models
@no_type_check
async def test_an_update_writes_it_again_and_emptying_the_fields_takes_it_away(
    db_driver, clear_database
):
    m = kept(declare)
    person = await m.Person.Create(label="Charlemagne", aliases=["Karl"]).save()

    await m.Person.Update(
        id=person.id, label="Charlemagne", aliases=["Carolus", "Charles"]
    ).save()
    assert folded(db_driver, person.id) == "carolus charles"
    assert found(db_driver, "karl") == set()
    assert found(db_driver, "carol") == {str(person.id)}

    await m.Person.Update(id=person.id, label="Charlemagne", aliases=[]).save()
    assert search_text.SEARCH_FOLDED not in stored(db_driver, person.id)
    assert found(db_driver, "carol") == set()


@pytest.mark.kept_models
@no_type_check
async def test_every_node_below_a_head_has_its_own_and_an_update_of_the_head_writes_them_again(
    db_driver, clear_database
):
    m = kept(declare)
    person = await m.Person.Create(label="Charlemagne").save()
    factoid = await a_factoid(m, person)

    def below() -> dict[str, str | None]:
        return {
            row["type"]: row["text"]
            for row in run(
                db_driver,
                "MATCH (n {head_node_id: $id}) RETURN n.type AS type, n.search_folded AS text",
                id=str(factoid.id),
            )
        }

    # a nested document, a reified relation, an embedded object
    assert below() == {
        "Naming": "karolus imperator",
        "InRole": "rex francorum",
        "Page": "hic iacet karolus",
    }
    # (the head, of a class with no marked field, has none)
    assert search_text.SEARCH_FOLDED not in stored(db_driver, factoid.id)

    read = await m.Factoid.get(factoid.id)
    update = read.model_dump(mode="json", exclude={"meta"})
    update["namings"][0]["written"] = "Carolus"
    update["people"][0]["role"] = None
    await m.Factoid.Update(**update).save(expected_version=read.meta.version)

    assert below() == {
        "Naming": "carolus",
        "InRole": None,
        "Page": "hic iacet karolus",
    }


@pytest.mark.kept_models
@no_type_check
async def test_the_text_index_finds_a_node_by_a_word_of_its_marked_fields(
    db_driver, clear_database
):
    m = kept(declare)
    person = await m.Person.Create(label="Charlemagne", aliases=["Karolus"]).save()
    await m.Person.Create(label="Pippin", aliases=["Pipinus"]).save()
    factoid = await a_factoid(m, person)
    naming = (await m.Factoid.get(factoid.id)).namings[0]

    # (folded as a search's words are: accents and case do not matter)
    assert found(db_driver, "KAROLUS") == {str(person.id), str(naming.id)} | {
        row["id"]
        for row in run(
            db_driver,
            "MATCH (n:Page {head_node_id: $id}) RETURN n.id AS id",
            id=str(factoid.id),
        )
    }
    assert found(db_driver, "imperator") == {str(naming.id)}
    # (not the label: that is `label_text`'s)
    assert found(db_driver, "charlemagne") == set()


@pytest.mark.kept_models
@no_type_check
async def test_no_read_gives_the_search_text(db_driver, clear_database):
    m = kept(declare)
    person = await m.Person.Create(label="Charlemagne", aliases=["Karolus"]).save()
    factoid = await a_factoid(m, person)
    # (what the worker would write, by hand)
    run(
        db_driver,
        "MATCH (n {id: $id}) SET n.search_arriving = 'karolus imperator', n.search_public = 'karolus'",
        id=str(person.id),
    )

    assert no_search_text(await m.Person.get(person.id))
    assert no_search_text(await m.Person.get_for_edit(person.id))
    assert no_search_text(await m.Factoid.get(factoid.id))
    assert no_search_text(await m.Person.list())
    assert no_search_text(await m.Person.list(search_terms="charlemagne"))
    assert no_search_text(await m.Factoid.list())

    app = create_app()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        john = await logged_in(client)
        for url in (
            f"/api/Person/{person.id}",
            f"/api/Person/{person.id}/edit",
            "/api/Person",
            "/api/Person?q=charlemagne",
            f"/api/Factoid/{factoid.id}",
            f"/api/Factoid/{factoid.id}/edit",
            "/api/Factoid",
        ):
            response = await client.get(url, headers=john)
            assert response.status_code == 200, url
            assert no_search_text(response.json()), url


@pytest.mark.kept_models
@no_type_check
async def test_an_update_of_an_entity_keeps_what_the_worker_wrote(
    db_driver, clear_database
):
    m = kept(declare)
    person = await m.Person.Create(label="Charlemagne", aliases=["Karl"]).save()
    run(
        db_driver,
        "MATCH (n {id: $id}) SET n.search_arriving = 'karolus imperator', n.search_public = 'karolus'",
        id=str(person.id),
    )

    await m.Person.Update(id=person.id, label="Charlemagne", aliases=[]).save()

    after = stored(db_driver, person.id)
    assert after[search_text.SEARCH_ARRIVING] == "karolus imperator"
    assert after[search_text.SEARCH_PUBLIC] == "karolus"
    assert search_text.SEARCH_FOLDED not in after
    # (the index is on what arrives too)
    assert found(db_driver, "imperat") == {str(person.id)}
    assert no_search_text(await m.Person.get(person.id))


@pytest.mark.kept_models
@no_type_check
async def test_a_change_of_class_keeps_what_the_worker_wrote_and_writes_its_own_text_anew(
    db_driver, clear_database
):
    m = kept(declare)
    person = await m.Person.Create(label="Charlemagne", aliases=["Karl"]).save()
    run(
        db_driver,
        "MATCH (n {id: $id}) SET n.search_arriving = 'karolus', n.search_public = 'carolus'",
        id=str(person.id),
    )
    edit = await m.Person.get_for_edit(person.id)

    await m.Ruler.Update(
        id=person.id, label="Charlemagne", aliases=["Karl"], title="Imperator"
    ).save(expected_version=edit.meta.version, changing_class_from=m.Person)

    after = stored(db_driver, person.id)
    assert after["type"] == "Ruler"
    assert after[search_text.SEARCH_FOLDED] == "karl imperator"
    assert after[search_text.SEARCH_ARRIVING] == "karolus"
    assert after[search_text.SEARCH_PUBLIC] == "carolus"
    assert no_search_text(await m.Ruler.get(person.id))


@no_type_check
async def test_an_entity_a_document_makes_has_its_search_text(
    db_driver, clear_database
):
    """(`create_on_reference`: the entity is a head of its own, written by the document's write)"""

    class Person(Entity):
        _meta = Entity.Meta(create_on_reference=True, create_with_id=True)
        aliases: Annotated[list[str], Searchable()] = []

    class Note(Document):
        about: Person

    initialise()

    person_id = uuid7()
    await Note.Create(
        label="A note",
        about={
            "type": "Person",
            "id": person_id,
            "label": "Charlemagne",
            "create_new": True,
            "aliases": ["Karolus"],
        },
    ).save()

    assert folded(db_driver, person_id) == "karolus"


async def test_the_index_is_there_on_both_properties(db_driver):
    """(on a database the tests' set-up made, as a new one is made)"""
    with db_driver.session(database=under_test().database) as session:
        if under_test().name == "neo4j":
            rows = session.run(
                "SHOW INDEXES YIELD name, type, labelsOrTypes, properties "
                "WHERE name = $name RETURN *",
                name=search_text.INDEX_NAME,
            ).data()
            assert [(r["type"], r["labelsOrTypes"], r["properties"]) for r in rows] == [
                ("FULLTEXT", ["PGIndexableNode"], ["search_folded", "search_arriving"])
            ]
        else:
            rows = [
                r
                for r in session.run("SHOW INDEX INFO").data()
                if r["index type"] == f"label_text (name: {search_text.INDEX_NAME})"
            ]
            assert [(r["label"], r["property"]) for r in rows] == [
                ("PGIndexableNode", ["search_folded", "search_arriving"])
            ]


@pytest.mark.kept_models
@no_type_check
async def test_a_payload_read_back_and_sent_again_is_taken(db_driver, clear_database):
    """(a read gives no search text, so an edit sent back as it was read has none to be refused for)"""
    m = kept(declare)
    person = await m.Person.Create(label="Charlemagne", aliases=["Karl"]).save()
    app = create_app()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        john = await logged_in(client)
        edit = await client.get(f"/api/Person/{person.id}/edit", headers=john)
        response = await client.put(
            f"/api/Person/{person.id}",
            json=edit.json(),
            headers={**john, "If-Match": edit.headers["etag"]},
        )
        assert response.status_code == 200, response.text
    assert folded(db_driver, person.id) == "karl"
