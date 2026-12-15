from typing import no_type_check

import pytest
from pangloss_models import (
    Document,
    Entity,
    PanglossSearchError,
    ReifiedRelation,
    SemanticSpace,
    initialise,
)
from pangloss_models.model_bases.base_models import _ListItems
from pangloss_testing.under_test.database import current
from pangloss_users import see_unpublished

from .helpers import DATABASE_NAME

pytestmark = pytest.mark.asyncio(loop_scope="session")


LABELS = [
    "John Smith ate an Alligator",
    "John Smith ate a Bear",
    "John Smith ate a Cat",
    "John Smith ate a Dog",
    "John Smith ate an Elephant",
    "John Smith ate a Fox",
    "John Smith ate a Giraffe",
    "John Smith ate a Horse",
    "John Smith ate an Iguana",
    "John Smith ate a Jaguar",
    "John Smith ate a Kangaroo",
    "John Smith ate a Lion",
    "John Smith ate a Moose",
    "John Smith ate a Newt",
    "John Smith ate an Octopus",
    "John Smith ate a Penguin",
    "John Smith ate a Quail",
    "John Smith ate a Rabbit",
    "John Smith ate a Snake",
    "John Smith ate a Tiger",
    "John Smith ate an Urchin",
    "John Smith ate a Vulture",
    "John Smith ate a Walrus",
    "John Smith ate a Xenops",
    "John Smith ate a Yak",
    "John Smith ate a Zebra",
]


@no_type_check
async def test_list_basic_and_search(clear_database):

    class Factoid(Document):
        pass

    class SubFactoid(Factoid):
        pass

    initialise()

    for label in LABELS:
        factoid = Factoid.Create(label=label)
        await factoid.save()

        subfactoid = SubFactoid.Create(label=label)
        await subfactoid.save()

    result: _ListItems = await Factoid.list()

    assert result.count == 52
    assert result.page == 1
    assert result.next_page == 2
    assert result.previous_page is None
    assert result.page_size == 50

    # check we have some proper types being return
    assert any(r.type == "SubFactoid" for r in result.results)
    assert any(r.type == "Factoid" for r in result.results)

    assert any(isinstance(r, SubFactoid.ReferenceView) for r in result.results)
    assert any(isinstance(r, Factoid.ReferenceView) for r in result.results)

    # Now try with a search
    result: _ListItems = await Factoid.list("John ebr")
    assert result.count == 2

    result: _ListItems = await SubFactoid.list("John ebr")
    assert result.count == 1

    result: _ListItems = await SubFactoid.list("wank off")
    assert result.count == 0


@no_type_check
async def test_a_plain_list_can_have_the_newest_first(clear_database):
    """A list with no search asked for `order="newest"` is in the order of making, the newest first, page after page,
    and so is the list of only what something refers to (a list of entities is otherwise by the labels:
    test_list_order.py)"""

    class Person(Entity):
        pass

    class Letter(Document):
        to: list[Person]

    initialise()

    # (written in an order that is not the order of the labels)
    made = [
        (await Person.Create(label=label).save()).id
        for label in "delta alpha charlie bravo echo".split()
    ]
    newest_first = list(reversed(made))

    pages = [
        await Person.list(page_size=2, page_number=n, order="newest") for n in (1, 2, 3)
    ]
    assert [r.id for page in pages for r in page.results] == newest_first

    await Letter.Create(
        label="A letter", to=[{"type": "Person", "id": id} for id in made[:4]]
    ).save()
    used = [
        await Person.list(used_only=True, page_size=3, page_number=n, order="newest")
        for n in (1, 2)
    ]
    assert [r.id for page in used for r in page.results] == newest_first[1:]


@no_type_check
async def test_a_list_can_be_in_the_order_of_what_was_last_made_or_changed(
    clear_database,
):
    """`order="recent"`: what was last written first, an update counting as its creation does; `"oldest"`: the same
    from the other end. A part of a document is where its document is; only what is used can be asked for with it"""

    class Person(Entity):
        pass

    class Note(Document):
        text: str

    class Letter(Document):
        to: list[Person]
        notes: list[Note]

    initialise()

    made = {}
    for label in "alpha bravo charlie delta".split():
        made[label] = (await Person.Create(label=label).save()).id

    async def labels(model=Person, **asked):
        pages = [await model.list(page_size=3, page_number=n, **asked) for n in (1, 2)]
        assert {page.count for page in pages} == {pages[0].count}
        return [r.label for page in pages for r in page.results]

    assert await labels(order="newest") == ["delta", "charlie", "bravo", "alpha"]
    assert await labels(order="recent") == ["delta", "charlie", "bravo", "alpha"]
    assert await labels(order="oldest") == ["alpha", "bravo", "charlie", "delta"]

    # (changed, and changed again: the last change is what counts)
    await Person.Update(id=made["bravo"], label="bravo").save()
    await Person.Update(id=made["alpha"], label="alpha").save()
    await Person.Update(id=made["bravo"], label="bravo").save()
    assert await labels(order="newest") == ["delta", "charlie", "bravo", "alpha"]
    assert await labels(order="recent") == ["bravo", "alpha", "delta", "charlie"]
    assert await labels(order="oldest") == ["charlie", "delta", "alpha", "bravo"]

    # (deleted: not there, whichever way)
    await Person.delete(made["delta"])
    assert await labels(order="recent") == ["bravo", "alpha", "charlie"]

    # (only what something refers to)
    first = await Letter.Create(
        label="First",
        to=[{"type": "Person", "id": made[name]} for name in ("alpha", "charlie")],
        notes=[{"type": "Note", "label": "Note of the first", "text": "a"}],
    ).save()
    assert await labels(order="oldest", used_only=True) == ["charlie", "alpha"]

    # (a part of a document is as new as the document)
    await Letter.Create(
        label="Second",
        to=[],
        notes=[{"type": "Note", "label": "Note of the second", "text": "b"}],
    ).save()
    assert await labels(Note, order="recent") == [
        "Note of the second",
        "Note of the first",
    ]
    await Letter.Update(
        id=first.id,
        label="First",
        to=[],
        notes=[{"type": "Note", "label": "Note of the first", "text": "a"}],
    ).save()
    assert await labels(Note, order="recent") == [
        "Note of the first",
        "Note of the second",
    ]
    assert await labels(Letter, order="oldest") == ["Second", "First"]


@no_type_check
async def test_a_searched_list_is_not_put_in_an_order(clear_database):
    class Person(Entity):
        pass

    initialise()
    await Person.Create(label="Ada").save()

    for asked in (
        {"search_terms": "ada"},
        {"search_terms": "ada", "deep_search": True},
    ):
        with pytest.raises(PanglossSearchError, match="only when it is not searched"):
            await Person.list(order="recent", **asked)
    with pytest.raises(PanglossSearchError, match="'recent' or 'oldest'"):
        await Person.list(order="latest")
    # (words that are no words search for nothing)
    assert (await Person.list("  ", order="recent")).count == 1


@no_type_check
async def test_a_list_can_be_of_what_one_user_made_or_changed(
    clear_database, db_driver
):
    """`by`: only what that user made or has changed (an update of a document counts for its parts), in every kind of
    list, and in a structured search"""
    from pangloss_users import current_request_username

    class Person(Entity):
        pass

    class Note(Document):
        text: str

    class Letter(Document):
        to: list[Person]
        notes: list[Note]

    initialise()
    for name in ("ann", "bob", "cat"):
        db_driver.execute_query(
            "MERGE (:PGUser {username: $username})",
            parameters_={"username": name},
            database=DATABASE_NAME,
        )

    class As:
        def __init__(self, name):
            self.name = name

        def __enter__(self):
            self.token = current_request_username.set(self.name)

        def __exit__(self, *_):
            current_request_username.reset(self.token)

    with As("ann"):
        ada = (await Person.Create(label="Ada Smith").save()).id
        abe = (await Person.Create(label="Abe Smith").save()).id
        letter = await Letter.Create(
            label="Ann's letter",
            to=[{"type": "Person", "id": ada}],
            notes=[{"type": "Note", "label": "Ann's note of smiths", "text": "a"}],
        ).save()
    with As("bob"):
        bea = (await Person.Create(label="Bea Smith").save()).id
        # (bob changes one of ann's)
        await Person.Update(id=abe, label="Abe Smith").save()
        await Letter.Create(
            label="Bob's letter",
            to=[{"type": "Person", "id": bea}],
            notes=[{"type": "Note", "label": "Bob's note", "text": "b"}],
        ).save()

    async def labels(model=Person, *terms, **asked):
        found = await model.list(*terms, **asked)
        assert found.count == len(found.results)
        return [r.label for r in found.results]

    # (a list of entities is by the labels)
    assert await labels() == ["Abe Smith", "Ada Smith", "Bea Smith"]
    assert await labels(by="ann") == ["Abe Smith", "Ada Smith"]
    assert await labels(by="bob") == ["Abe Smith", "Bea Smith"]
    assert await labels(by="bob", order="newest") == ["Bea Smith", "Abe Smith"]
    assert await labels(by="cat") == [] and await labels(by="nobody") == []
    # (a page past the end still counts)
    past = await Person.list(by="ann", page_number=4, page_size=1)
    assert past.results == [] and past.count == 2

    # (with an order, with only what is used, with words, deeply)
    assert await labels(by="ann", order="oldest") == ["Ada Smith", "Abe Smith"]
    assert await labels(by="ann", order="recent") == ["Abe Smith", "Ada Smith"]
    assert await labels(by="ann", used_only=True) == ["Ada Smith"]
    assert sorted(await labels(Person, "smith", by="bob")) == ["Abe Smith", "Bea Smith"]
    assert await labels(Person, "ada", by="bob") == []
    assert await labels(Letter, "smiths", by="ann", deep_search=True) == [
        "Ann's letter"
    ]
    assert await labels(Letter, "smiths", by="bob", deep_search=True) == []
    assert await labels(Person, "letter", by="bob", deep_search=True) == ["Bea Smith"]

    # (a part of a document is its document's)
    assert await labels(Note, by="ann") == ["Ann's note of smiths"]
    assert await labels(Letter, by="bob") == ["Bob's letter"]
    with As("bob"):
        await Letter.Update(
            id=letter.id,
            label="Ann's letter",
            to=[],
            notes=[{"type": "Note", "label": "Ann's note of smiths", "text": "a"}],
        ).save()
    assert sorted(await labels(Note, by="bob")) == [
        "Ann's note of smiths",
        "Bob's note",
    ]
    assert await labels(Letter, by="ann") == ["Ann's letter"]

    # (a structured search)
    pattern = Person.Where(label={"contains": "smith"})
    found = await Person.search(pattern, by="ann")
    assert sorted(r.label for r in found.results) == ["Abe Smith", "Ada Smith"]
    assert found.count == 2
    assert (await Person.search(by="cat")).count == 0
    assert (await Letter.search(by="bob")).count == 2


@no_type_check
async def test_a_list_says_which_semantic_spaces_an_item_is_in(clear_database):

    class Negative[T](SemanticSpace[T]):
        pass

    class Factoid(Document):
        statements: list[Statement | Negative[Statement]]

    class Statement(Document):
        pass

    initialise()

    await Factoid.Create(
        label="A Factoid",
        statements=[
            {"type": "Statement", "label": "Plain"},
            {
                "type": "Negative",
                "contents": [{"type": "Statement", "label": "Denied"}],
            },
        ],
    ).save()

    result: _ListItems = await Statement.list()
    by_label = {r.label: r for r in result.results}

    assert by_label["Plain"].meta.semantic_spaces == []
    assert by_label["Denied"].meta.semantic_spaces == ["Negative"]

    # the document it is in
    factoid = (await Factoid.list()).results[0]
    # (and the path, from the head down: a list of a nested document says where it is)
    assert by_label["Plain"].meta.path == [
        {
            "kind": "document",
            "type": "Factoid",
            "id": str(factoid.id),
            "field": "statements",
        }
    ]
    [denied_path_head, denied_path_space] = by_label["Denied"].meta.path
    assert denied_path_head == {
        "kind": "document",
        "type": "Factoid",
        "id": str(factoid.id),
        "field": "statements",
    }
    assert (
        denied_path_space["kind"],
        denied_path_space["type"],
        denied_path_space["field"],
    ) == (
        "space",
        "Negative",
        "contents",
    )
    assert by_label["Plain"].meta.is_head_node is False
    assert by_label["Plain"].meta.head_node_id == factoid.id
    assert by_label["Plain"].meta.head_node_type == "Factoid"
    assert factoid.meta.is_head_node is True


@no_type_check
async def test_list_deep_search(clear_database):

    class Factoid(Document):
        statements: list[Statement]

    class Statement(Document):
        pass

    class Order(Statement):
        thing_ordered: Action

    class Action(Statement):
        action_carried_out_by: Person

    class Person(Entity):
        pass

    initialise()

    p = Person.Create(label="John Smith")
    john_smith = await p.save()
    assert john_smith

    f = Factoid.Create(
        label="A Factoid",
        statements=[
            Order.Create(
                label="An Order",
                thing_ordered=Action.Create(
                    label="An Action",
                    action_carried_out_by=Person.ReferenceSet(id=john_smith.id),
                ),
            )
        ],
    )

    await f.save()

    res = await Person.list(search_terms="act john", deep_search=True)

    assert res.count == 1
    assert res.results[0].id == john_smith.id


@no_type_check
async def test_a_deep_search_past_the_end_still_counts_what_was_found(clear_database):
    class Action(Document):
        carried_out_by: Person

    class Person(Entity):
        pass

    initialise()

    john = await Person.Create(label="John Smith").save()
    await Action.Create(
        label="An Action", carried_out_by=Person.ReferenceSet(id=john.id)
    ).save()

    first = await Person.list(search_terms="act john", deep_search=True)
    assert first.count == 1
    assert [r.id for r in first.results] == [john.id]

    past = await Person.list(
        search_terms="act john", deep_search=True, page_number=4, page_size=1
    )
    assert past.results == []
    assert past.count == 1
    assert past.page == 4
    assert past.previous_page == 3

    # (and Documents are listed the same way)
    past = await Action.list(search_terms="act", deep_search=True, page_number=4)
    assert past.results == []
    assert past.count == 1


@no_type_check
async def test_a_deep_search_is_ordered_by_the_label_of_what_is_found(clear_database):
    class Action(Document):
        carried_out_by: Person

    class Person(Entity):
        pass

    initialise()

    # (written in an order that is neither the order of the labels nor one that ids would give)
    people = {
        label: await Person.Create(label=label).save()
        for label in ("Zed Smith", "adam Smith", "Mary Smith")
    }
    for label in ("Beta Action", "alpha Action", "Gamma Action"):
        await Action.Create(
            label=label, carried_out_by=Person.ReferenceSet(id=people["Zed Smith"].id)
        ).save()
    for person in people.values():
        await Action.Create(
            label="Delta Action", carried_out_by=Person.ReferenceSet(id=person.id)
        ).save()

    found = await Person.list(search_terms="action smith", deep_search=True)
    assert [r.label for r in found.results] == ["adam Smith", "Mary Smith", "Zed Smith"]

    found = await Action.list(search_terms="action", deep_search=True)
    assert [r.label for r in found.results] == [
        "alpha Action",
        "Beta Action",
        "Delta Action",
        "Delta Action",
        "Delta Action",
        "Gamma Action",
    ]


"""
// DOCUMENT QUERY
// $tokens: list of tokenised search words
// $targetType: e.g. "Document"
// $page: page number (1-indexed)
// $page_size: results per page

UNWIND $tokens AS token
CALL text_search.search_all("label_text", token) YIELD node AS matchedNode
CALL {
  WITH matchedNode
  WITH matchedNode
  WHERE NOT "Entity" IN labels(matchedNode)
  RETURN coalesce(matchedNode.head_node_id, matchedNode.id) AS treeRootId
  UNION
  WITH matchedNode
  WHERE "Entity" IN labels(matchedNode)
  MATCH (matchedNode)--(neighbor:PGIndexableNode)
  WHERE NOT "Entity" IN labels(neighbor)
  RETURN coalesce(neighbor.head_node_id, neighbor.id) AS treeRootId
}
WITH collect({token: token, matchedNode: matchedNode, treeRootId: treeRootId}) AS matches

// --- qualifying trees: every token matched somewhere in the tree ---
UNWIND matches AS m
WITH matches, m.treeRootId AS treeRootId, m.token AS token
WITH matches, treeRootId, collect(DISTINCT token) AS treeTokens
WHERE size(treeTokens) = size($tokens)
WITH matches, collect(DISTINCT treeRootId) AS qualifyingRoots

// --- score: distinct tokens matched directly on the node's own label ---
UNWIND matches AS m
WITH qualifyingRoots, m.matchedNode AS scoredNode, m.token AS token
WITH qualifyingRoots, scoredNode, size(collect(DISTINCT token)) AS score
WITH qualifyingRoots, collect({node: scoredNode, score: score}) AS nodeScores

// --- candidates via indexed point-lookups on qualifying roots ---
UNWIND qualifyingRoots AS rootId
CALL {
  WITH rootId, $targetType AS targetType
  MATCH (n:PGIndexableNode {id: rootId})
  WHERE targetType IN labels(n)
  RETURN n
  UNION
  WITH rootId, $targetType AS targetType
  MATCH (n:PGIndexableNode {head_node_id: rootId})
  WHERE targetType IN labels(n)
  RETURN n
}
WITH DISTINCT n, nodeScores

WITH n, [x IN nodeScores WHERE x.node = n | x.score] AS scoreList
WITH n, CASE WHEN size(scoreList) > 0 THEN scoreList[0] ELSE 0 END AS matchScore

// --- capture total before paging ---
WITH collect({n: n, matchScore: matchScore}) AS allResults
WITH allResults, size(allResults) AS total

UNWIND allResults AS r
WITH r.n AS n, r.matchScore AS matchScore, total
ORDER BY matchScore DESC, n.id
SKIP ($page - 1) * $page_size
LIMIT $page_size

// --- creation/user info via each node's headnode (or itself, if it is one) ---
OPTIONAL MATCH (hn:HeadNode {id: n.head_node_id})
WITH n, matchScore, total, coalesce(hn, n) AS headnode
MATCH (headnode)<-[:is_creation_of]-(creation:PGCreation)
MATCH (creation)-[:created_by]->(user:PGUser)

WITH total, collect(n{.*, meta: {
    created_by: user.username,
    created_when: creation.created_when,
    updated_by: null,
    updated_when: null,
    semantic_spaces: coalesce(n.meta.semantic_spaces, []),
    path: n.meta.path,
    head_node_id: n.head_node_id,
    head_node_type: n.head_node_type,
    is_head_node: n:HeadNode
}}) AS results

RETURN {
  results: results,
  count: total,
  page: $page,
  page_size: $page_size,
  page_count: toInteger(ceil(toFloat(total) / $page_size)),
  previous_page: CASE WHEN $page > 1 THEN $page - 1 ELSE null END,
  next_page: CASE WHEN $page < toInteger(ceil(toFloat(total) / $page_size)) THEN $page + 1 ELSE null END
} AS response
"""


"""
// ENTITY QUERY
// $tokens: list of tokenised search words
// $targetType: label to filter results by, e.g. "Person"
// $page: page number (1-indexed)
// $page_size: results per page

UNWIND $tokens AS token
CALL text_search.search_all("label_text", token) YIELD node AS matchedNode
CALL {
  WITH matchedNode
  WITH matchedNode
  WHERE NOT "Entity" IN labels(matchedNode)
  RETURN coalesce(matchedNode.head_node_id, matchedNode.id) AS treeRootId
  UNION
  WITH matchedNode
  WHERE "Entity" IN labels(matchedNode)
  MATCH (matchedNode)--(neighbor:PGIndexableNode)
  WHERE NOT "Entity" IN labels(neighbor)
  RETURN coalesce(neighbor.head_node_id, neighbor.id) AS treeRootId
}
WITH collect({token: token, matchedNode: matchedNode, treeRootId: treeRootId}) AS matches

UNWIND matches AS m
WITH matches, m.treeRootId AS treeRootId, m.token AS token
WITH matches, treeRootId, collect(DISTINCT token) AS treeTokens
WHERE size(treeTokens) = size($tokens)
WITH matches, collect(DISTINCT treeRootId) AS qualifyingRoots

UNWIND matches AS m
WITH qualifyingRoots, m.matchedNode AS scoredNode, m.token AS token
WITH qualifyingRoots, scoredNode, size(collect(DISTINCT token)) AS score
WITH qualifyingRoots, collect({node: scoredNode, score: score}) AS nodeScores

UNWIND qualifyingRoots AS rootId
CALL {
  WITH rootId
  MATCH (t:PGIndexableNode {id: rootId})
  RETURN t
  UNION
  WITH rootId
  MATCH (t:PGIndexableNode {head_node_id: rootId})
  RETURN t
}
WITH DISTINCT t, nodeScores
MATCH (t)--(n:Entity)
WHERE $targetType IN labels(n)
WITH DISTINCT n, nodeScores

WITH n, [x IN nodeScores WHERE x.node = n | x.score] AS scoreList
WITH n, CASE WHEN size(scoreList) > 0 THEN scoreList[0] ELSE 0 END AS matchScore

WITH collect({n: n, matchScore: matchScore}) AS allResults
WITH allResults, size(allResults) AS total

UNWIND allResults AS r
WITH r.n AS n, r.matchScore AS matchScore, total
ORDER BY matchScore DESC, n.id
SKIP ($page - 1) * $page_size
LIMIT $page_size

OPTIONAL MATCH (hn:HeadNode {id: n.head_node_id})
WITH n, matchScore, total, coalesce(hn, n) AS headnode
MATCH (headnode)<-[:is_creation_of]-(creation:PGCreation)
MATCH (creation)-[:created_by]->(user:PGUser)

WITH total, collect(n{.*, meta: {
    created_by: user.username,
    created_when: creation.created_when,
    updated_by: null,
    updated_when: null,
    semantic_spaces: coalesce(n.meta.semantic_spaces, []),
    path: n.meta.path,
    head_node_id: n.head_node_id,
    head_node_type: n.head_node_type,
    is_head_node: n:HeadNode
}}) AS results

RETURN {
  results: results,
  count: total,
  page: $page,
  page_size: $page_size,
  page_count: toInteger(ceil(toFloat(total) / $page_size)),
  previous_page: CASE WHEN $page > 1 THEN $page - 1 ELSE null END,
  next_page: CASE WHEN $page < toInteger(ceil(toFloat(total) / $page_size)) THEN $page + 1 ELSE null END
} AS response
"""


@no_type_check
async def test_list_with_nothing_in_it_or_a_page_past_the_end(clear_database):
    class Person(Entity):
        pass

    initialise()

    empty = await Person.list()
    assert empty.results == []
    assert empty.count == 0
    assert empty.page == 1
    assert empty.next_page is None
    assert empty.previous_page is None

    for label in ("One", "Two", "Three"):
        await Person.Create(label=label).save()

    past_the_end = await Person.list(page_number=5, page_size=2)
    assert past_the_end.results == []
    assert past_the_end.count == 3
    assert past_the_end.page == 5
    assert past_the_end.previous_page == 4
    assert past_the_end.next_page is None

    # (a deleted one is not counted)
    one = next(r for r in (await Person.list()).results if r.label == "One")
    await Person.delete(one.id)
    assert (await Person.list(page_number=9)).count == 2

    # With search terms, nothing found is nothing ...
    assert (await Person.list("nothing like this")).count == 0

    # ... and a page past the end of what was found still says how much there was
    found = await Person.list("T", page_size=1)  # (Two, Three: One was deleted)
    assert found.count == 2
    past = await Person.list("T", page_number=7, page_size=1)
    assert past.results == []
    assert past.count == 2
    assert past.previous_page == 6
    assert past.next_page is None


@no_type_check
async def test_a_page_of_documents_that_refer_to_entities_is_one_page(
    db_driver, clear_database
):
    """(the facets were worked out for each document, and a page of them came back as many)"""

    class Person(Entity):
        pass

    class Statement(Document):
        about: Person

    initialise()

    people = [await Person.Create(label=f"P{i}").save() for i in range(3)]
    for i in range(5):
        await Statement.Create(
            label=f"S{i}", about={"type": "Person", "id": people[i % 3].id}
        ).save()

    page = await Statement.list(page_number=1, page_size=100)
    assert page.count == 5
    assert sorted(r.label for r in page.results) == [f"S{i}" for i in range(5)]
    assert page.next_page is None


@no_type_check
async def test_a_search_with_more_hits_than_the_limit_says_it_was_truncated(
    clear_database, monkeypatch
):

    class Action(Document):
        carried_out_by: Person

    class Person(Entity):
        pass

    initialise()
    # (a deep search finds an entity by the documents that refer to it)
    for label in [f"Smith {number}" for number in range(5)] + ["Jones"]:
        person = await Person.Create(label=label).save()
        await Action.Create(
            label="An Action", carried_out_by=Person.ReferenceSet(id=person.id)
        ).save()

    # (the limit is for each word; with room for all, nothing is left out)
    for deep in (False, True):
        found = await Person.list(search_terms="smith", deep_search=deep)
        assert (found.count, found.truncated) == (5, False)

    monkeypatch.setattr(current().settings, "SEARCH_HIT_LIMIT", 3, raising=False)
    for deep in (False, True):
        found = await Person.list(search_terms="smith", deep_search=deep)
        assert found.truncated is True
        assert found.count < 5

    # (a word with few hits does not truncate; neither does a list with no search)
    assert not (await Person.list(search_terms="jones")).truncated
    assert not (await Person.list()).truncated
    # (and a search that finds nothing, because of a word with no hits, is not truncated by the other word)
    assert not (await Person.list(search_terms="nobody", deep_search=True)).truncated


@no_type_check
async def test_a_word_typed_twice_is_one_word_in_every_search_of_labels(
    clear_database, monkeypatch
):
    """("ka ka": the searches count the words found against the patterns asked for, so a word asked twice found
    nothing: `Dialect.search_terms` gives each word once, in the order typed)"""
    from pangloss_models.autocomplete import search_everything
    from pangloss_cypher.transactions import dialect

    class Action(Document):
        carried_out_by: Person

    class Person(Entity):
        pass

    initialise()
    assert [
        term["word"] for term in dialect().search_terms("Smith jones SMITH smíth")
    ] == [
        "smith",
        "jones",
    ]
    for label in [f"Smith {number}" for number in range(5)] + ["Jones"]:
        person = await Person.Create(label=label).save()
        await Action.Create(
            label="An Action", carried_out_by=Person.ReferenceSet(id=person.id)
        ).save()

    for deep in (False, True):
        found = await Person.list(search_terms="smith Smith", deep_search=deep)
        assert (found.count, found.truncated) == (5, False)
    assert (await Person.autocomplete("smith smith")).count == 5
    assert len((await search_everything("smith SMITH", [Person])).results) == 5
    assert len((await search_everything("smith SMITH")).results) == 5
    # (the truncation check counts the word once too)
    monkeypatch.setattr(current().settings, "SEARCH_HIT_LIMIT", 3, raising=False)
    assert (await Person.list(search_terms="smith smith")).truncated is True


@no_type_check
async def test_a_space_at_the_end_of_a_search_is_not_a_word(clear_database):
    class Action(Document):
        carried_out_by: Person

    class Person(Entity):
        pass

    initialise()
    for label in ("Smith", "Jones"):
        person = await Person.Create(label=label).save()
        await Action.Create(
            label="An Action", carried_out_by=Person.ReferenceSet(id=person.id)
        ).save()

    for deep in (False, True):
        found = await Person.list(search_terms="smith ", deep_search=deep)
        assert [r.label for r in found.results] == ["Smith"]
        # (and nothing but spaces is no search)
        assert (await Person.list(search_terms="  ", deep_search=deep)).count == 2


@no_type_check
@pytest.mark.parametrize("deep", [False, True])
async def test_punctuation_in_a_search_is_not_read_as_a_pattern(clear_database, deep):
    class Action(Document):
        carried_out_by: Person

    class Person(Entity):
        pass

    initialise()
    for label in ("Tony Blair", "C++ Programmer"):
        person = await Person.Create(label=label).save()
        await Action.Create(
            label="An Action", carried_out_by=Person.ReferenceSet(id=person.id)
        ).save()

    async def labels(search: str) -> list[str]:
        found = await Person.list(search_terms=search, deep_search=deep)
        return sorted(r.label for r in found.results)

    # (no error, and no word: as if nothing was searched for)
    assert await labels("(") == ["C++ Programmer", "Tony Blair"]
    assert await labels("[a") == ["C++ Programmer", "Tony Blair"]
    # (`.` is not "any character")
    assert await labels("blair.") == ["Tony Blair"]
    assert await labels("C++ prog") == ["C++ Programmer"]
    assert await labels("(tony)") == ["Tony Blair"]


@no_type_check
async def test_a_list_search_that_takes_too_long_is_stopped(
    clear_database, db_driver, monkeypatch
):
    import time

    import pytest
    from pangloss_models import PanglossSearchTimeoutError
    from pangloss_cypher import read_functions

    class Person(Entity):
        pass

    initialise()
    with db_driver.session() as session:
        session.run("UNWIND range(1, 400) AS x CREATE (:Filler {id: x})").consume()
    # (a query that cannot end in the time: 64 million combinations, each tested; a bare count of them Neo4j works out
    # without looking at them)
    slow = (
        "MATCH (a:Filler), (b:Filler), (c:Filler) WHERE (a.id * b.id + c.id) % 7 = 3 WITH count(*) AS c "
        "RETURN {results: [], count: c, page: 1, page_size: 25} AS response"
    )
    monkeypatch.setattr(
        read_functions, "build_generic_list_query", lambda *a, **k: (slow, {})
    )
    monkeypatch.setattr(
        current().settings, "SEARCH_TIMEOUT_SECONDS", 0.5, raising=False
    )

    started = time.monotonic()
    with pytest.raises(PanglossSearchTimeoutError, match="more specific"):
        await Person.list(search_terms="smith", deep_search=True)
    assert time.monotonic() - started < 3


@no_type_check
async def test_a_read_of_another_package_that_takes_too_long_raises_the_search_timeout(
    clear_database, db_driver, monkeypatch
):
    """The backend translates the timeout, so a package that writes its own query (typology, calendar) catches no driver error"""
    import time

    from pangloss_testing.under_test.database import (
        Transaction,
        timeout_from_setting,
    )
    from pangloss_models import PanglossSearchTimeoutError

    with db_driver.session() as session:
        session.run("UNWIND range(1, 400) AS x CREATE (:Filler {id: x})").consume()
    monkeypatch.setattr(
        current().settings, "SEARCH_TIMEOUT_SECONDS", 0.5, raising=False
    )

    @current().read_transaction
    @timeout_from_setting("SEARCH_TIMEOUT_SECONDS", 30)
    async def slow(tx: Transaction):
        result = await tx.run(
            "MATCH (a:Filler), (b:Filler), (c:Filler) WHERE (a.id * b.id + c.id) % 7 = 3 RETURN count(*) AS c"
        )
        return await result.single()

    started = time.monotonic()
    with pytest.raises(PanglossSearchTimeoutError):
        await slow()
    assert time.monotonic() - started < 3


@no_type_check
async def test_a_timed_read_that_fails_otherwise_raises_the_drivers_error(
    clear_database,
):
    """Only a timeout is made a `PanglossSearchTimeoutError`: any other error of the database reaches the caller as it
    was"""
    import neo4j
    from pangloss_models import PanglossSearchTimeoutError
    from pangloss_testing.under_test.database import (
        Transaction,
        timeout_from_setting,
    )

    @current().read_transaction
    @timeout_from_setting("SEARCH_TIMEOUT_SECONDS", 30)
    async def broken(tx: Transaction):
        result = await tx.run("MATCH (n RETURN n")
        return await result.single()

    with pytest.raises(neo4j.exceptions.Neo4jError) as raised:
        await broken()
    assert not isinstance(raised.value, PanglossSearchTimeoutError)


@no_type_check
async def test_what_has_no_record_of_its_creation_is_listed_all_the_same(
    clear_database, db_driver
):
    """A head node without a `PGCreation` (bulk data, a migration that stopped part of the way) is on its page of every kind
    of list, as it is in the count, with no creator. (The plain and the deep lists once left it off the page, and counted
    it)"""

    class Letter(Document):
        sent_to: Person

    class Person(Entity):
        pass

    initialise()

    person = await Person.Create(label="Ann Smith").save()
    await Letter.Create(
        label="A letter to Ann", sent_to=Person.ReferenceSet(id=person.id)
    ).save()
    with db_driver.session() as session:
        session.run(
            "MATCH (c:PGCreation)-[:is_creation_of]->(:HeadNode) DETACH DELETE c"
        ).consume()

    for listed in (
        await Person.list(),
        await Letter.list(),
        await Person.list("ann"),
        await Letter.list("ann"),
        await Person.list("letter", deep_search=True),
        await Letter.list("ann", deep_search=True),
    ):
        assert listed.count == 1
        [item] = listed.results
        # (a document's `meta`, and an entity's, which has the same shape)
        assert item.meta.created_by == []
        assert item.meta.created_when is None


@no_type_check
def used_models():
    class Source(Entity):
        pass

    class Mention[T](ReifiedRelation[T]):
        pass

    class Citing(Document):
        cites: list[Source]

    class Wrapping(Document):
        cites_through: list[Mention[Source]]

    initialise()
    return Source, Citing, Wrapping, Mention


@no_type_check
async def make_uses():
    Source, Citing, Wrapping, Mention = used_models()
    twice = await Source.Create(label="Alpha cited").save()
    once = await Source.Create(label="Beta cited").save()
    never = await Source.Create(label="Gamma alone").save()
    ref = lambda s: {"type": "Source", "id": s.id}  # noqa: E731
    await Citing.Create(label="c1 words", cites=[ref(twice), ref(once)]).save()
    await Wrapping.Create(
        label="c2",
        cites_through=[{"type": "Mention", "target": [ref(twice)]}],
    ).save()
    gone = await Citing.Create(label="c3", cites=[ref(never)]).save()
    await Citing.delete(gone.id)
    return Source, Citing, twice, once, never


@no_type_check
async def test_a_list_can_have_only_what_something_refers_to_with_the_counts(
    clear_database,
):
    Source, _Citing, twice, once, never = await make_uses()

    every = await Source.list()
    assert every.count == 3 and every.use_counts is None

    used = await Source.list(used_only=True, use_counts=True)
    assert {r.label for r in used.results} == {"Alpha cited", "Beta cited"}
    assert used.count == 2
    assert used.use_counts == {str(twice.id): 2, str(once.id): 1}

    # (what only a deleted document refers to has no uses, and shows that when everything is listed)
    counted = await Source.list(use_counts=True)
    assert counted.count == 3 and counted.use_counts[str(never.id)] == 0


@no_type_check
async def test_only_what_is_used_works_with_every_kind_of_search(clear_database):
    Source, *_rest = await make_uses()

    found = await Source.list("cited", used_only=True)
    assert found.count == 2
    assert (await Source.list("gamma", used_only=True)).count == 0
    assert (await Source.list("gamma")).count == 1

    pattern = Source.Where(label={"contains": "a"})
    assert (await Source.search(pattern)).count == 3
    searched = await Source.search(pattern, used_only=True, use_counts=True)
    assert searched.count == 2 and len(searched.use_counts) == 2

    # (a deep search finds an entity through what refers to it)
    deep = await Source.list("words", deep_search=True, used_only=True)
    assert {r.label for r in deep.results} == {"Alpha cited", "Beta cited"}


@no_type_check
async def test_pages_of_what_is_used_add_up(clear_database):
    Source, Citing, Wrapping, Mention = used_models()
    sources = [await Source.Create(label=f"S{i}").save() for i in range(5)]
    await Source.Create(label="Unused").save()
    await Citing.Create(
        label="All", cites=[{"type": "Source", "id": s.id} for s in sources]
    ).save()

    first = await Source.list(used_only=True, page_size=2, page_number=1)
    last = await Source.list(used_only=True, page_size=2, page_number=3)
    past = await Source.list(used_only=True, page_size=2, page_number=9)
    assert (first.count, last.count, past.count) == (5, 5, 5)
    assert len(first.results) == 2 and len(last.results) == 1 and past.results == []


@no_type_check
async def test_what_a_reader_cannot_see_does_not_count_as_a_use(
    clear_database, db_driver
):
    Source, Citing, Wrapping, Mention = used_models()
    source = await Source.Create(label="Cited").save()
    draft = await Citing.Create(
        label="Draft", cites=[{"type": "Source", "id": source.id}]
    ).save()
    db_driver.execute_query(
        "MATCH (n:HeadNode {id: $id}) SET n.published = false",
        parameters_={"id": str(draft.id)},
        database=DATABASE_NAME,
    )

    assert (await Source.list(used_only=True)).count == 1
    token = see_unpublished.set(False)
    try:
        hidden = await Source.list(used_only=True, use_counts=True)
        assert hidden.count == 0 and hidden.use_counts == {}
        listed = await Source.list(use_counts=True)
        assert listed.use_counts == {str(source.id): 0}
    finally:
        see_unpublished.reset(token)
