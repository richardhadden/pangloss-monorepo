"""The Cypher that every part of similarity and the worker share (`pangloss_vectors.items`): text only, no database"""

from pangloss_cypher import fragments
from pangloss_vectors.items import below_query, shown


def test_an_item_shown_is_one_whose_head_is_there_not_deleted_and_not_merged():
    said = shown(fragments)
    assert said.startswith("((n.head_node_id IS NULL OR h IS NOT NULL) AND ")
    head = str(fragments.head_of("n", "h"))
    assert fragments.not_deleted(head) in said
    # (of the head, not of the node: what is nested in a merged entity is not shown either)
    assert fragments.not_merged(head) in said


def test_the_node_and_head_can_be_named():
    said = shown(fragments, "d", "top")
    assert "d.head_node_id IS NULL OR top IS NOT NULL" in said
    assert fragments.not_merged(str(fragments.head_of("d", "top"))) in said


def test_what_is_below_heads_with_a_condition_or_without():
    assert below_query() == (
        "UNWIND $ids AS id\n"
        "MATCH (n:PGIndexableNode {head_node_id: id})\n"
        "RETURN n.id AS id\n"
    )
    assert "WHERE n.type IN $types\nRETURN n.id AS id" in below_query(
        "n.type IN $types"
    )
