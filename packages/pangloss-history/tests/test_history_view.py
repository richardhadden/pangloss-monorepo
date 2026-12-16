"""A version in the read form (as the interface shows it), and what changed in each version (the list's summary)"""

import asyncio
from uuid import uuid7

from history_support import record
from pangloss_history.summary import field_changes, summarise
from pangloss_history.view import Merged, labels_of, to_view

ENTITIES = {"Person", "Place"}

WRITTEN = {
    "id": "s1",
    "type": "Statement",
    "label": "S",
    "context_path": [],
    "semantic_spaces": [],
    "carried_out_by": {
        "id": "p1",
        "type": "Person",
        "label": None,
        "edge_properties": {"how_sure": 1},
    },
    "places": [{"id": "p2", "type": "Place", "label": None}],
    "parts": [
        {
            "id": "a",
            "type": "Part",
            "create_new": False,
            "page_number": 3,
            "db_labels": ["Part"],
        }
    ],
}


def test_the_read_form_has_camel_case_keys_and_no_bookkeeping():
    view = to_view(WRITTEN, {"p1": "John", "p2": None}, ENTITIES, WRITTEN)
    assert set(view) == {"id", "type", "label", "carriedOutBy", "places", "parts"}
    assert view["parts"] == [{"id": "a", "type": "Part", "pageNumber": 3}]
    assert view["carriedOutBy"] == {
        "id": "p1",
        "type": "Person",
        "label": "John",
        "edgeProperties": {"howSure": 1},
    }
    # (an entity that is not there now)
    assert view["places"] == [
        {"id": "p2", "type": "Place", "label": None, "missing": True}
    ]


def test_an_entity_deleted_since_has_the_label_it_last_had_and_is_marked():
    async def nobody(type_name: str, id: str) -> str | None:
        return None

    # (the history remembers the person, not the place)
    labels = asyncio.run(
        labels_of([WRITTEN], nobody, ENTITIES, {"p1": "John, as he was"}.get)
    )
    view = to_view(WRITTEN, labels, ENTITIES, WRITTEN)
    assert view["carriedOutBy"] == {
        "id": "p1",
        "type": "Person",
        "label": "John, as he was",
        "deleted": True,
        "edgeProperties": {"howSure": 1},
    }
    assert view["places"] == [
        {"id": "p2", "type": "Place", "label": None, "missing": True}
    ]


def test_an_entity_merged_into_another_since_has_its_own_label_and_the_others_id():
    async def look_up(type_name: str, id: str) -> str | Merged | None:
        return Merged(label="John Smyth", into="p9") if id == "p1" else "Paris"

    labels = asyncio.run(labels_of([WRITTEN], look_up, ENTITIES))
    view = to_view(WRITTEN, labels, ENTITIES, WRITTEN)
    # (as a reference read in a document has it: the interface's chip says "merged into" and the other's chip)
    assert view["carriedOutBy"] == {
        "id": "p1",
        "type": "Person",
        "label": "John Smyth",
        "mergedInto": "p9",
        "edgeProperties": {"howSure": 1},
    }
    assert view["places"] == [{"id": "p2", "type": "Place", "label": "Paris"}]


def test_an_entity_that_is_there_is_not_looked_back_for():
    asked = []

    async def found(type_name: str, id: str) -> str | None:
        return "Now"

    def back(id: str) -> str | None:
        asked.append(id)
        return "Then"

    labels = asyncio.run(labels_of([WRITTEN], found, ENTITIES, back))
    assert asked == [] and labels == {"p1": "Now", "p2": "Now"}


def test_the_head_node_keeps_its_own_label_when_it_is_an_entity():
    person = {
        "id": "p1",
        "type": "Person",
        "label": "John then",
        "known_as": [{"id": "x", "type": "Person", "label": None}],
    }
    view = to_view(person, {"x": "Jim"}, ENTITIES, person)
    assert view["label"] == "John then" and view["knownAs"][0]["label"] == "Jim"


def test_a_citation_is_given_what_it_cites_is_called_now():
    """The write form keeps a citation as the id and class of what it cites: the view names it, as the interface
    shows a citation as what it cites; one that is gone, or that the reader may not see, is left without"""
    gloss = {
        "id": "g1",
        "type": "Gloss",
        "label": "Gloss",
        "cites": [
            {
                "id": "c1",
                "type": "PGCitation",
                "target_id": "s1",
                "target_type": "Provision",
                "target_label": None,
            },
            {
                "id": "c2",
                "type": "PGCitation",
                "target_id": "s2",
                "target_type": "Provision",
                "target_label": None,
            },
        ],
    }

    async def look_up(type_name, id):
        return {("Provision", "s1"): "The mill is granted"}.get((type_name, id))

    labels = asyncio.run(labels_of([gloss], look_up, ENTITIES))
    view = to_view(gloss, labels, ENTITIES, gloss)
    assert [each["targetLabel"] for each in view["cites"]] == [
        "The mill is granted",
        None,
    ]
    # (a citation is not an entity gone missing)
    assert "missing" not in view["cites"][1] and "label" not in view["cites"][1]


def test_each_entity_is_looked_up_once_for_all_versions():
    asked = []

    async def look_up(type_name, id):
        asked.append((type_name, id))
        return id.upper()

    second = {**WRITTEN, "places": [{"id": "p3", "type": "Place", "label": None}]}
    labels = asyncio.run(labels_of([WRITTEN, second, WRITTEN], look_up, ENTITIES))
    assert labels == {"p1": "P1", "p2": "P2", "p3": "P3"}
    assert sorted(asked) == [("Person", "p1"), ("Place", "p2"), ("Place", "p3")]


def test_the_changes_of_a_version_are_by_field_of_the_head_node():
    before = {
        "label": "S",
        "text": "one",
        "parts": [{"id": "a", "n": 1}],
        "places": [{"id": "p"}],
        "year": 1,
    }
    after = {
        "label": "S",
        "text": "two",
        "parts": [{"id": "a", "n": 2}, {"id": "b", "n": 1}],
        "places": [],
        "new_field": 1,
        "semantic_spaces": ["X"],
    }
    changes = {c["key"]: (c["kind"], c["count"]) for c in field_changes(before, after)}
    assert changes == {
        "text": ("changed", 1),
        "parts": ("changed", 2),  # (one changed, one added)
        "places": ("removed", 1),
        "year": ("removed", 1),
        "newField": ("added", 1),
    }


def test_a_summary_compares_each_version_with_content_to_the_one_before():
    id = uuid7()
    records = [
        record(id, 1, content={"label": "One", "text": "a"}, seq=1),
        record(id, 2, "update", content={"label": "Two", "text": "a"}, seq=2),
        record(id, 2, "delete", seq=3),
        record(id, 3, "restore", content={"label": "One", "text": "a"}, seq=4),
    ]
    by_seq = {r.seq: r for r in records}
    summary = summarise(records, lambda r: by_seq[r.seq].data())
    assert summary == {
        1: {"label": "One", "changes": []},
        2: {
            "label": "Two",
            "changes": [{"key": "label", "kind": "changed", "count": 1}],
        },
        4: {
            "label": "One",
            "changes": [{"key": "label", "kind": "changed", "count": 1}],
        },
    }
