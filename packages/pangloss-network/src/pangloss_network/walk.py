"""The walk out from an item: hop by hop, within limits, saying what it cut. Pure: it is given a function that
answers "the edges at these nodes" and knows nothing of a database or of what the edges are
(implementation_docs/network.md, "The walk").

At each hop the edges at the nodes found last are asked for, once for all of them. The nodes at their other ends are
the next hop, the heaviest kept first (by the weight of the edges that lead to them, then by id, so that the same
graph is cut the same way every time): the first hop to `limits.neighbours`, the whole graph to `limits.nodes`. The
edges kept are those between two kept nodes; since the edges at the last hop's nodes are never asked for, an edge
between two of them is not in the graph (a decision: such edges cost ten times the read and make a ball of the
drawing). Last, the edges are cut to `limits.edges`, those nearest the ego first, then the heaviest, and a node left
with no edge goes with them.

`degree` is how many different nodes a node has an edge to in the whole graph, before any cut: known for the nodes
whose edges were asked for (the ego and every hop but the last), so that a node drawn with two edges can say it has
two hundred.

With `ties`, the edges at the last hop's nodes are asked for as well, and those between two kept nodes are kept
(nothing new is found by them): the ties among what one node is connected to, which is what is added to a graph
already drawn when one of its nodes is opened. The degree of every node is then known."""

import dataclasses
from collections.abc import Awaitable, Callable, Sequence
from typing import Any

from pangloss_network.source import Edge

__all__ = ["Limits", "Walked", "walk"]

MOST_HOPS = 3


@dataclasses.dataclass(frozen=True)
class Limits:
    neighbours: int
    """The most nodes of the first hop"""
    nodes: int
    """The most nodes in all, the ego among them"""
    edges: int
    """The most edges in all"""

    def as_json(self) -> dict[str, int]:
        return dataclasses.asdict(self)


@dataclasses.dataclass
class Walked:
    ego: str
    hops: int
    hop: dict[str, int]
    """Each node kept, with how many edges it is from the ego"""
    degree: dict[str, int]
    edges: list[Edge]
    cut: dict[str, dict[str, int] | None]
    """For each limit that cut something (`neighbours`, `nodes`, `edges`): how many are `shown`, `of` how many"""

    def without(self, gone: set[str]) -> None:
        """Take nodes out, with their edges (those whose labels the reader may not read), and then every node that
        is left with no way to the ego"""
        if self.ego in gone:
            self.hop, self.edges = {}, []
            return
        nodes = set(self.hop) - gone
        edges = [e for e in self.edges if e.source in nodes and e.target in nodes]
        reached = _reached(self.ego, edges)
        self.hop = {node: hop for node, hop in self.hop.items() if node in reached}
        self.edges = [e for e in edges if e.source in reached and e.target in reached]


def _reached(ego: str, edges: Sequence[Edge]) -> set[str]:
    """The nodes joined to the ego by the edges, in either direction"""
    beside: dict[str, set[str]] = {}
    for edge in edges:
        beside.setdefault(edge.source, set()).add(edge.target)
        beside.setdefault(edge.target, set()).add(edge.source)
    reached, waiting = {ego}, [ego]
    while waiting:
        for other in beside.get(waiting.pop(), ()):
            if other not in reached:
                reached.add(other)
                waiting.append(other)
    return reached


def _said(shown: int, of: int) -> dict[str, int] | None:
    return {"shown": shown, "of": of} if shown < of else None


async def walk(
    ego: str,
    hops: int,
    limits: Limits,
    edges_at: Callable[[list[str]], Awaitable[Sequence[Edge]]],
    ties: bool = False,
) -> Walked:
    """The ego network of `ego`: `hops` hops out (1 to 3), within `limits`; with `ties`, with the edges among the
    nodes of the last hop too"""
    if not 1 <= hops <= MOST_HOPS:
        raise ValueError(f"a walk is of 1 to {MOST_HOPS} hops, not {hops!r}")
    hop: dict[str, int] = {ego: 0}
    found: dict[tuple[str, str, str], Edge] = {}
    degree: dict[str, int] = {}
    cut: dict[str, Any] = {"neighbours": None, "nodes": None, "edges": None}
    # (a node a limit left out stays out: it does not come back a hop later by way of another node)
    dropped: set[str] = set()
    left_out = 0
    frontier = [ego]
    for step in range(1, hops + 1):
        if not frontier:
            break
        asked = set(frontier)
        beside: dict[str, set[str]] = {node: set() for node in frontier}
        weight: dict[str, float] = {}
        for edge in await edges_at(list(frontier)):
            # (an edge from a node to itself is not drawn, and one at neither node asked was not asked for)
            if edge.source == edge.target or not {edge.source, edge.target} & asked:
                continue
            # (an edge found a hop ago comes again from its other end: it still counts for that end's degree)
            new = edge.key not in found
            found.setdefault(edge.key, edge)
            for here, there in (
                (edge.source, edge.target),
                (edge.target, edge.source),
            ):
                if here not in asked:
                    continue
                beside[here].add(there)
                if new and there not in hop and there not in dropped:
                    weight[there] = weight.get(there, 0) + edge.weight
        for node, others in beside.items():
            degree[node] = len(others)
        ranked = sorted(weight, key=lambda node: (-weight[node], node))
        if step == 1 and len(ranked) > limits.neighbours:
            cut["neighbours"] = _said(limits.neighbours, len(ranked))
            dropped.update(ranked[limits.neighbours :])
            ranked = ranked[: limits.neighbours]
        room = max(0, limits.nodes - len(hop))
        left_out += max(0, len(ranked) - room)
        dropped.update(ranked[room:])
        frontier = ranked[:room]
        for node in frontier:
            hop[node] = step
    cut["nodes"] = _said(len(hop), len(hop) + left_out)
    if ties and frontier:
        asked = set(frontier)
        beside = {node: set() for node in frontier}
        for edge in await edges_at(list(frontier)):
            if edge.source == edge.target or not {edge.source, edge.target} & asked:
                continue
            for here, there in (
                (edge.source, edge.target),
                (edge.target, edge.source),
            ):
                if here in asked:
                    beside[here].add(there)
            # (the nodes are settled: an edge that leads out of them is counted, and not kept)
            if edge.source in hop and edge.target in hop:
                found.setdefault(edge.key, edge)
        for node, others in beside.items():
            degree[node] = len(others)

    edges = [e for e in found.values() if e.source in hop and e.target in hop]
    # (those nearest the ego first, then the heaviest: the edges of the ego are the last to go)
    edges.sort(
        key=lambda e: (
            min(hop[e.source], hop[e.target]),
            max(hop[e.source], hop[e.target]),
            -e.weight,
            e.key,
        )
    )
    if len(edges) > limits.edges:
        cut["edges"] = _said(limits.edges, len(edges))
        edges = edges[: limits.edges]
        reached = _reached(ego, edges)
        hop = {node: at for node, at in hop.items() if node in reached}
        edges = [e for e in edges if e.source in reached and e.target in reached]
    return Walked(ego=ego, hops=hops, hop=hop, degree=degree, edges=edges, cut=cut)
