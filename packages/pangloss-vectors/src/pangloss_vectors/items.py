"""What the parts of similarity and the worker say alike of the nodes they read: whether one is an item a reader could
be shown, and what is nested in heads. Written once here (the class part, the name part, the time part and the worker
had a copy each). Cypher text only, with no database in it"""

from typing import Any


def shown(fragments: Any, node: str = "n", head: str = "h") -> str:
    """An expression: `node`, whose head was looked for as `head` (`fragments.head_of(node, head)`, matched before), is
    one a reader could be shown: its head (`node` itself, if it is one) there, not deleted, and not merged into another.
    (Whether it is published is the search's: it depends on the reader.) Only an entity is merged, and an entity is
    always a head: so what is nested in a merged entity (a date it holds) is not shown either"""
    of = str(fragments.head_of(node, head))
    return (
        f"(({node}.head_node_id IS NULL OR {head} IS NOT NULL) "
        f"AND {fragments.not_deleted(of)} AND {fragments.not_merged(of)})"
    )


def below_query(where: str | None = None) -> str:
    """The query of the nodes nested in the heads `$ids` (by the index of `PGIndexableNode(head_node_id)`), each a row
    `id`: those that meet `where`, a condition on `n`, or all of them"""
    condition = f"WHERE {where}\n" if where else ""
    return (
        "UNWIND $ids AS id\n"
        "MATCH (n:PGIndexableNode {head_node_id: id})\n"
        f"{condition}"
        "RETURN n.id AS id\n"
    )
