"""An ego network read from the database: the item, the walk out from it over the edges of a view's source, and the
labels of the nodes found, in one read transaction, as the reader may see them
(implementation_docs/network.md, "The read"). Nothing is written, and nothing is kept: a graph is as the data is
when it is asked for.

A node is in the graph only if the reader may read its label (`fragments.listed`: not deleted, not merged into
another, and published unless the reader is logged in); an edge to one that is not goes with it."""

from collections.abc import Sequence
from typing import Any

from pangloss_core import Transaction, backend
from pangloss_models import ModelRegistry

from pangloss_network.meta import owner_of
from pangloss_network.source import Edge, Kind, degrees_at
from pangloss_network.walk import Limits, walk

__all__ = ["ego_network", "last_degrees"]


def _nodes_query() -> str:
    fragments = backend.current().fragments
    return f"""
    UNWIND $ids AS id
    MATCH (n:PGIndexableNode {{id: id}})
    WHERE {fragments.listed("n")}
    RETURN n.id AS id, n.type AS type, n.label AS label
    """


async def _nodes(
    tx: Transaction, ids: Sequence[str], see_unpublished: bool
) -> dict[str, dict[str, Any]]:
    result = await tx.run(
        _nodes_query(), {"ids": list(ids), "see_unpublished": see_unpublished}
    )
    return {
        str(row["id"]): {"type": row["type"], "label": row["label"]}
        async for row in result
    }


async def ego_network(
    asked: type,
    id: str,
    view: Any,
    hops: int,
    limits: Limits,
    kinds: Sequence[Kind],
    see_unpublished: bool,
    available: Sequence[Kind] | None = None,
    ties: bool = False,
) -> dict[str, Any] | None:
    """The ego network of the item `id` by a view of its class, `hops` out, of the `kinds` of edge given (a view's
    own, `available`, or some of them); None where the reader sees no such item of the class `asked` (or one below
    it); with `ties`, with the edges among the nodes of the last hop too"""
    owner = owner_of(asked)
    if owner is None:
        return None
    names = [kind.name for kind in kinds]
    db = backend.current().database()

    @db.read_transaction
    async def read(tx: Transaction) -> dict[str, Any] | None:
        ego = (await _nodes(tx, [id], see_unpublished)).get(id)
        own = None if ego is None else ModelRegistry._model_dict.get(ego["type"])
        if ego is None or not isinstance(own, type) or not issubclass(own, asked):
            return None

        async def edges_at(ids: list[str]) -> Sequence[Edge]:
            if not names:
                return []
            return await view.source.edges_at(tx, owner, ids, names, see_unpublished)

        walked = await walk(id, hops, limits, edges_at, ties)
        others = [node for node in walked.hop if node != id]
        known = {id: ego, **(await _nodes(tx, others, see_unpublished))}
        walked.without(set(walked.hop) - set(known))
        nodes = [
            {
                "id": node,
                "type": known[node]["type"],
                "label": known[node]["label"],
                "hop": hop,
                "degree": walked.degree.get(node),
            }
            for node, hop in walked.hop.items()
        ]
        nodes.sort(key=lambda n: (n["hop"], str(n["label"] or "").lower(), n["id"]))
        return {
            "ego": id,
            "type": ego["type"],
            "view": view.name,
            "hops": hops,
            "nodes": nodes,
            "edges": [edge.as_json() for edge in walked.edges],
            "kinds": [kind.as_json() for kind in kinds],
            "available": [
                kind.as_json() for kind in (kinds if available is None else available)
            ],
            "cut": walked.cut,
            "limits": limits.as_json(),
        }

    return await read()


async def last_degrees(
    asked: type,
    id: str,
    view: Any,
    hops: int,
    limits: Limits,
    kinds: Sequence[Kind],
    see_unpublished: bool,
) -> dict[str, int] | None:
    """For each node of the ego network of `id` whose `degree` the network does not say (the last hop's: their edges
    are not read), how many different nodes it has an edge to in the whole graph, of the `kinds` given. The same
    walk as `ego_network` with the same arguments, then one count for those nodes; None where the reader sees no
    such item. Asked by the page once the graph is drawn, so that it does not wait for it."""
    owner = owner_of(asked)
    if owner is None:
        return None
    names = [kind.name for kind in kinds]
    db = backend.current().database()

    @db.read_transaction
    async def read(tx: Transaction) -> dict[str, int] | None:
        ego = (await _nodes(tx, [id], see_unpublished)).get(id)
        own = None if ego is None else ModelRegistry._model_dict.get(ego["type"])
        if ego is None or not isinstance(own, type) or not issubclass(own, asked):
            return None
        if not names:
            return {}

        async def edges_at(ids: list[str]) -> Sequence[Edge]:
            return await view.source.edges_at(tx, owner, ids, names, see_unpublished)

        walked = await walk(id, hops, limits, edges_at)
        unknown = [node for node in walked.hop if node not in walked.degree]
        if not unknown:
            return {}
        found = await degrees_at(
            view.source, tx, owner, unknown, names, see_unpublished
        )
        # (one with no edge that the count sees has none: it is said, so that the page knows it was asked)
        return {node: int(found.get(node, 0)) for node in unknown}

    return await read()
