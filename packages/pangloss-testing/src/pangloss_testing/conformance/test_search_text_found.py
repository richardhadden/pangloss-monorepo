"""The searches of a class read its search text (implementation_docs/search-text.md, "As built: step 4"): a list with
words, autocomplete, and search-everything with a type find an item when each word is in its label or in the text
it has beside it (its own fields marked `Searchable()`, what documents say of it by `Searchable(of=...)`), for what
the reader may read; what has every word in its label first; `found_by` says what else it was found by. A search of
classes with no search text, search-everything with no type, the deep search and the structured search are as they
were. The worker is run by `run_pending`, at once."""

from typing import Annotated, no_type_check

import httpx2 as httpx
import pytest
from pangloss_api import create_app
from pangloss_core import storage_of
from pangloss_cypher.autocomplete_query import autocomplete_query
from pangloss_cypher.list_query import build_generic_list_query
from pangloss_cypher.search_text_worker import run_pending
from pangloss_cypher.transactions import dialect
from pangloss_models import Document, Entity, Searchable, initialise
from pangloss_models.autocomplete import search_everything
from pangloss_testing.kept_models import kept
from pangloss_testing.under_test.database import current
from pangloss_users import see_unpublished

pytestmark = pytest.mark.asyncio(loop_scope="session")


class Names(dict):
    __getattr__ = dict.__getitem__


@no_type_check
def declare() -> Names:
    # (a parent of a class with search text and of one without)
    class Agent(Entity):
        pass

    class Person(Agent):
        aliases: Annotated[list[str], Searchable()] = []

    class Ruler(Person):
        pass

    # (no text of its own, and nothing says text of it)
    class Group(Agent):
        pass

    class Place(Entity):
        pass

    class Naming(Document):
        named: Person
        first_name: Annotated[str | None, Searchable(of="named")] = None
        family_name: Annotated[str | None, Searchable(of="named")] = None

    class Passage(Document):
        quote: Annotated[str | None, Searchable()] = None

    class Source(Document):
        incipit: Annotated[str | None, Searchable()] = None
        passages: list[Passage] = []

    class Factoid(Document):
        statements: list[Naming]
        at: Place | None = None

    initialise()
    return Names(locals())


def ref(item) -> dict:
    return {"type": type(item)._owner.__name__, "id": item.id}


async def factoid(m, *names):
    """A factoid of namings: `(person, first_name)` each"""
    return await m.Factoid.Create(
        label="A factoid",
        statements=[
            {
                "type": "Naming",
                "label": "Named",
                "named": ref(person),
                "first_name": first,
            }
            for person, first in names
        ],
    ).save()


async def done() -> None:
    assert await run_pending() is not None


async def listed(model, typed: str, **more):
    return await model.list(search_terms=typed, **more)


def labels(found) -> list[str]:
    return [item.label for item in found.results]


async def everywhere(m, typed: str, model=None) -> dict[str, list[str]]:
    """The labels a list, autocomplete and search-everything with the type find"""
    model = model or m.Person
    return {
        "list": labels(await listed(model, typed)),
        "autocomplete": labels(await Entity.autocomplete(typed, types=[model])),
        "everything": labels(await search_everything(typed, types=[model])),
    }


def all_three(*found: str) -> dict[str, list[str]]:
    return {"list": list(found), "autocomplete": list(found), "everything": list(found)}


async def found_by_everywhere(m, typed: str, item) -> dict[str, list[str] | None]:
    """What each search says `item` was found by"""
    page = await listed(m.Person, typed)
    completed = await Entity.autocomplete(typed, types=[m.Person])
    everything = await search_everything(typed, types=[m.Person])

    def of(results):
        (found,) = [i for i in results.results if i.id == item.id]
        return found.found_by

    return {
        "list": (page.found_by or {}).get(str(item.id)),
        "autocomplete": of(completed),
        "everything": of(everything),
    }


# --- what finds an item -----------------------------------------------------------------------------------------------


@pytest.mark.kept_models
@no_type_check
async def test_an_alias_finds_by_a_word_of_it_by_a_part_of_a_word_and_without_accents(
    clear_database,
):
    m = kept(declare)
    karl = await m.Person.Create(
        label="Charlemagne", aliases=["Karolus Magnus", "Lord of Zürich"]
    ).save()
    await m.Person.Create(label="Pippin").save()

    for typed in ("karolus", "magnus", "arolu", "zurich", "ZÜRICH", "karolus magnus"):
        assert await everywhere(m, typed) == all_three("Charlemagne"), typed
    assert await found_by_everywhere(m, "zurich", karl) == {
        "list": ["zurich"],
        "autocomplete": ["zurich"],
        "everything": ["zurich"],
    }
    assert await found_by_everywhere(m, "magnus karolus", karl) == {
        "list": ["karolus", "magnus"],
        "autocomplete": ["karolus", "magnus"],
        "everything": ["karolus", "magnus"],
    }


@pytest.mark.kept_models
@no_type_check
async def test_a_name_a_document_gives_finds_the_person_once_the_worker_has_run(
    clear_database,
):
    m = kept(declare)
    karl = await m.Person.Create(label="Charlemagne").save()
    await factoid(m, (karl, "Carolus"))

    assert await everywhere(m, "carolus") == all_three()
    await done()
    assert await everywhere(m, "carolus") == all_three("Charlemagne")
    assert await found_by_everywhere(m, "carol", karl) == {
        "list": ["carolus"],
        "autocomplete": ["carolus"],
        "everything": ["carolus"],
    }


@pytest.mark.kept_models
@no_type_check
async def test_one_word_may_be_in_the_label_and_another_in_other_text_but_each_must_be_somewhere(
    clear_database,
):
    m = kept(declare)
    karl = await m.Person.Create(label="Charlemagne", aliases=["Karolus"]).save()
    await factoid(m, (karl, "Carolus"))
    await done()

    assert await everywhere(m, "charle karolus") == all_three("Charlemagne")
    assert await everywhere(m, "charle carolus") == all_three("Charlemagne")
    assert await everywhere(m, "karolus carolus") == all_three("Charlemagne")
    assert await everywhere(m, "charle nowhere") == all_three()
    # (the stored words of the words not in the label)
    assert (await found_by_everywhere(m, "charle carolus", karl))["list"] == ["carolus"]


@pytest.mark.kept_models
@no_type_check
async def test_what_has_every_word_in_its_label_comes_first_each_item_once_and_counted(
    clear_database,
):
    m = kept(declare)
    by_alias = await m.Person.Create(label="Charlemagne", aliases=["Karolus"]).save()
    await m.Person.Create(label="Karolus Rex").save()
    both = await m.Person.Create(label="Karolus Primus", aliases=["Karolus"]).save()

    page = await listed(m.Person, "karolus")
    assert page.count == 3
    assert sorted(labels(page)[:2]) == ["Karolus Primus", "Karolus Rex"]
    assert labels(page)[2] == "Charlemagne"
    # (said only of what lacks a word in its label: one found by both has none)
    assert page.found_by == {str(by_alias.id): ["karolus"]}

    first = await listed(m.Person, "karolus", page_size=2)
    second = await listed(m.Person, "karolus", page_size=2, page_number=2)
    assert (first.count, second.count) == (3, 3)
    assert sorted(labels(first)) == ["Karolus Primus", "Karolus Rex"]
    assert first.found_by is None
    assert labels(second) == ["Charlemagne"]
    assert second.found_by == {str(by_alias.id): ["karolus"]}

    completed = await Entity.autocomplete("karolus", types=[m.Person])
    assert completed.count == 3
    assert labels(completed)[2] == "Charlemagne"
    assert [i.found_by for i in completed.results] == [None, None, ["karolus"]]
    assert [i.id for i in completed.results].count(both.id) == 1

    everything = await search_everything("karolus", types=[m.Person])
    assert sorted(labels(everything)) == [
        "Charlemagne",
        "Karolus Primus",
        "Karolus Rex",
    ]
    assert {i.label: i.found_by for i in everything.results} == {
        "Charlemagne": ["karolus"],
        "Karolus Primus": None,
        "Karolus Rex": None,
    }


@pytest.mark.kept_models
@no_type_check
async def test_found_by_gives_at_most_five_words(clear_database):
    m = kept(declare)
    karl = await m.Person.Create(
        label="Charlemagne", aliases=["kara karb karc kard kare karf karg"]
    ).save()
    assert (await found_by_everywhere(m, "kar", karl))["list"] == [
        "kara",
        "karb",
        "karc",
        "kard",
        "kare",
    ]


# --- which classes ----------------------------------------------------------------------------------------------------


@pytest.mark.kept_models
@no_type_check
async def test_a_parent_finds_the_marked_class_by_its_text_and_the_unmarked_one_by_its_label(
    clear_database,
):
    m = kept(declare)
    await m.Ruler.Create(label="Charlemagne", aliases=["Karolus"]).save()
    await m.Group.Create(label="Karolus Society").save()
    await m.Place.Create(label="Karolustown").save()

    agents = await listed(m.Agent, "karolus")
    assert sorted(labels(agents)) == ["Charlemagne", "Karolus Society"]
    assert labels(agents)[0] == "Karolus Society"
    assert sorted(labels(await Entity.autocomplete("karolus", types=[m.Agent]))) == [
        "Charlemagne",
        "Karolus Society",
    ]
    assert sorted(labels(await search_everything("karolus", types=[m.Agent]))) == [
        "Charlemagne",
        "Karolus Society",
    ]
    # (a subclass of a marked class is found by it)
    assert labels(await listed(m.Ruler, "karolus")) == ["Charlemagne"]
    assert labels(await listed(m.Group, "karolus")) == ["Karolus Society"]

    # (search-everything with no type reads labels only)
    assert sorted(labels(await search_everything("karolus"))) == [
        "Karolus Society",
        "Karolustown",
    ]


@pytest.mark.kept_models
@no_type_check
async def test_a_class_with_no_search_text_is_searched_by_the_query_it_had(
    clear_database,
):
    m = kept(declare)
    for model in (m.Place, m.Group, m.Factoid):
        query, params = build_generic_list_query(model, "karolus")
        assert "search_text" not in query and "terms" not in params, model
    for model in (m.Person, m.Agent, m.Ruler, m.Source, m.Passage):
        query, params = build_generic_list_query(model, "karolus")
        assert "search_text" in query and "terms" in params, model
    # (the deep search reads labels, whatever the class)
    query, _ = build_generic_list_query(m.Person, "karolus", deep_search=True)
    assert "search_text" not in query
    assert "search_text" not in autocomplete_query(dialect())


@pytest.mark.kept_models
@no_type_check
async def test_a_documents_own_text_finds_it_and_a_nested_documents_finds_that(
    clear_database,
):
    m = kept(declare)
    source = await m.Source.Create(
        label="Gospel",
        incipit="In principio erat verbum",
        passages=[{"type": "Passage", "label": "A passage", "quote": "Fiat lux"}],
    ).save()

    found = await listed(m.Source, "principio")
    assert labels(found) == ["Gospel"]
    assert found.found_by == {str(source.id): ["principio"]}
    assert labels(await search_everything("principio", types=[m.Source])) == ["Gospel"]

    passages = await listed(m.Passage, "lux")
    assert labels(passages) == ["A passage"]
    assert list(passages.found_by.values()) == [["lux"]]
    assert labels(await search_everything("lux", types=[m.Passage])) == ["A passage"]


# --- what is not found ------------------------------------------------------------------------------------------------


@pytest.mark.kept_models
@no_type_check
async def test_a_deleted_item_is_not_found_by_its_text(clear_database):
    m = kept(declare)
    karl = await m.Person.Create(label="Charlemagne", aliases=["Karolus"]).save()
    source = await m.Source.Create(
        label="Gospel", incipit="In principio", passages=[]
    ).save()
    await m.Person.delete(karl.id)
    await m.Source.delete(source.id)

    assert await everywhere(m, "karolus") == all_three()
    assert labels(await listed(m.Source, "principio")) == []


@pytest.mark.kept_models
@no_type_check
async def test_an_entity_merged_into_another_gives_the_survivor_when_its_alias_finds_it(
    clear_database,
):
    m = kept(declare)
    karl = await m.Person.Create(label="Charlemagne").save()
    carolus = await m.Person.Create(label="Carolus", aliases=["Karolus"]).save()
    # (values chosen so that the survivor does not take the aliases, as a merge would by default)
    await m.Person.merge(
        absorb=carolus.id,
        into=karl.id,
        values={"type": "Person", "label": "Charlemagne", "aliases": []},
    )
    await done()

    # (as a label does: autocomplete gives the one it was merged into, saying by what)
    completed = await Entity.autocomplete("karolus", types=[m.Person])
    assert [(i.id, i.merged_label, i.found_by) for i in completed.results] == [
        (karl.id, "Carolus", ["karolus"])
    ]
    by_label = await Entity.autocomplete("carolus", types=[m.Person])
    assert [(i.id, i.merged_label, i.found_by) for i in by_label.results] == [
        (karl.id, "Carolus", None)
    ]
    # (a list leaves out what was merged; search-everything, as autocomplete, gives the one it was merged into, saying
    # by what, and by the text of the one merged)
    assert labels(await listed(m.Person, "karolus")) == []
    everything = await search_everything("karolus", types=[m.Person])
    assert [(i.id, i.merged_label, i.found_by) for i in everything.results] == [
        (karl.id, "Carolus", ["karolus"])
    ]
    by_label = await search_everything("carolus", types=[m.Person])
    assert [(i.id, i.merged_label, i.found_by) for i in by_label.results] == [
        (karl.id, "Carolus", None)
    ]
    # (its own label finds it as itself)
    itself = await search_everything("charlemagne", types=[m.Person])
    assert [(i.id, i.merged_label) for i in itself.results] == [(karl.id, None)]


@pytest.mark.kept_models
@no_type_check
async def test_a_merge_by_default_gives_the_survivor_the_aliases_which_find_it_as_its_own(
    clear_database,
):
    m = kept(declare)
    karl = await m.Person.Create(label="Charlemagne").save()
    carolus = await m.Person.Create(label="Carolus", aliases=["Karolus"]).save()
    await m.Person.merge(absorb=carolus.id, into=karl.id)
    await done()

    completed = await Entity.autocomplete("karolus", types=[m.Person])
    assert [(i.id, i.merged_label, i.found_by) for i in completed.results] == [
        (karl.id, None, ["karolus"])
    ]
    assert labels(await listed(m.Person, "karolus")) == ["Charlemagne"]


# --- who reads it -----------------------------------------------------------------------------------------------------


@pytest.mark.kept_models
@no_type_check
async def test_a_name_only_an_unpublished_document_gives_finds_the_person_only_for_who_sees_it(
    clear_database,
):
    m = kept(declare)
    operations = storage_of().operations
    karl = await m.Person.Create(label="Charlemagne").save()
    await factoid(m, (karl, "Karl"))
    hidden = await factoid(m, (karl, "Karlmann"), (karl, "Carolus"))
    assert await operations.set_published_in_db(m.Factoid, hidden.id, False)
    await done()

    assert await everywhere(m, "carolus") == all_three("Charlemagne")
    assert await found_by_everywhere(m, "karl", karl) == {
        "list": ["karl", "karlmann"],
        "autocomplete": ["karl", "karlmann"],
        "everything": ["karl", "karlmann"],
    }

    token = see_unpublished.set(False)
    try:
        assert await everywhere(m, "carolus") == all_three()
        assert await everywhere(m, "karlmann") == all_three()
        # (a word said in both is found; what it was found by leaves out what the reader does not see)
        assert await everywhere(m, "karl") == all_three("Charlemagne")
        assert await found_by_everywhere(m, "karl", karl) == {
            "list": ["karl"],
            "autocomplete": ["karl"],
            "everything": ["karl"],
        }
    finally:
        see_unpublished.reset(token)


@pytest.mark.kept_models
@no_type_check
async def test_a_name_only_unpublished_documents_give_finds_no_one_for_who_does_not_see_them(
    clear_database,
):
    m = kept(declare)
    operations = storage_of().operations
    karl = await m.Person.Create(label="Charlemagne", aliases=["Rex"]).save()
    hidden = await factoid(m, (karl, "Carolus"))
    assert await operations.set_published_in_db(m.Factoid, hidden.id, False)
    await done()

    token = see_unpublished.set(False)
    try:
        assert await everywhere(m, "carolus") == all_three()
        # (its own text is the reader's all the same)
        assert await everywhere(m, "rex") == all_three("Charlemagne")
    finally:
        see_unpublished.reset(token)


# --- the limit --------------------------------------------------------------------------------------------------------


@pytest.mark.kept_models
@no_type_check
async def test_a_list_is_truncated_when_the_other_text_had_more_hits_than_were_looked_at(
    clear_database, monkeypatch
):
    m = kept(declare)
    for number in range(3):
        await m.Person.Create(label=f"Person {number}", aliases=["Smithson"]).save()

    found = await listed(m.Person, "smith")
    assert (found.count, found.truncated) == (3, False)

    monkeypatch.setattr(current().settings, "SEARCH_HIT_LIMIT", 2, raising=False)
    found = await listed(m.Person, "smith")
    assert found.truncated is True
    assert found.count < 3


# --- the other searches are as they were ------------------------------------------------------------------------------


@pytest.mark.kept_models
@no_type_check
async def test_the_deep_search_and_the_structured_search_read_no_search_text(
    clear_database,
):
    m = kept(declare)
    karl = await m.Person.Create(label="Charlemagne", aliases=["Karolus"]).save()
    await factoid(m, (karl, "Carolus"))
    await done()

    assert labels(await listed(m.Person, "karolus", deep_search=True)) == []
    assert labels(await listed(m.Person, "charle", deep_search=True)) == ["Charlemagne"]
    where = m.Person.Where(label={"contains": "karolus"})
    assert labels(await m.Person.search(where)) == []
    where = m.Person.Where(label={"contains": "charle"})
    assert labels(await m.Person.search(where)) == ["Charlemagne"]


# --- over the API -----------------------------------------------------------------------------------------------------


@pytest.mark.kept_models
@no_type_check
async def test_the_json_of_the_three_searches_says_what_each_item_was_found_by(
    clear_database,
):
    m = kept(declare)
    operations = storage_of().operations
    karl = await m.Person.Create(label="Charlemagne", aliases=["Karolus"]).save()
    rex = await m.Person.Create(label="Karolus Rex").save()
    hidden = await factoid(m, (karl, "Karolinus"))
    assert await operations.set_published_in_db(m.Factoid, hidden.id, False)
    await done()

    # (not logged in: the unpublished name is not read)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app()), base_url="http://test"
    ) as client:
        listed_ = (await client.get("/api/Person", params={"q": "karol"})).json()
        completed = (
            await client.get(
                "/api/autocomplete", params={"q": "karol", "type": "Person"}
            )
        ).json()
        everything = (
            await client.get(
                "/api/search-everything", params={"q": "karol", "type": "Person"}
            )
        ).json()
        plain = (await client.get("/api/Person", params={"q": "rex"})).json()

    assert [i["label"] for i in listed_["results"]] == ["Karolus Rex", "Charlemagne"]
    assert listed_["foundBy"] == {str(karl.id): ["karolus"]}
    assert [(i["label"], i.get("foundBy")) for i in completed["results"]] == [
        ("Karolus Rex", None),
        ("Charlemagne", ["karolus"]),
    ]
    assert {i["id"]: i["foundBy"] for i in everything["results"]} == {
        str(rex.id): None,
        str(karl.id): ["karolus"],
    }
    assert plain["foundBy"] is None
    for answer in (listed_, completed, everything):
        assert "found_text" not in str(answer) and "foundText" not in str(answer)
        assert "karolinus" not in str(answer)
