"""What a source of edges is: the one thing a package writes to have its kind of graph drawn
(implementation_docs/network.md, "A source").

A source is declared in a view (`EgoNetwork("relations", source=DerivedEdges(...))`) and knows one kind of graph. It
is asked three things, each with the class the view was declared on (`owner`):

- `check(owner)`, at `initialise()`: raise `PanglossMetaError` where what it was given cannot be (a class that does
  not exist, none that can hold `owner`);
- `kinds(owner)`: the kinds of edge it gives, in the order they are listed in;
- `edges_at(tx, owner, ids, kinds, see_unpublished)`: the edges at these nodes, of these kinds (a subset of its own,
  by name), as that reader may see them, in the open read transaction.

What `edges_at` answers is **one `Edge` for each pair of nodes and kind, complete**: every stored edge of that kind
between the two, whichever of them was asked. The walk relies on it: the same pair found from each of its ends is
one edge, not two. Each end is the id of a node the source means to be drawn; one it does not (another class, a
deleted item) is left out there, in the query."""

import dataclasses
from collections.abc import Sequence
from typing import Any, Protocol, runtime_checkable

from pangloss_core import Transaction

__all__ = ["Edge", "Kind", "Source"]


@dataclasses.dataclass(frozen=True)
class Kind:
    """A kind of edge a source gives: its name (what `Edge.kind` says, and the interface translates as the name of a
    model where it is one) and whether its edges have a direction"""

    name: str
    directed: bool = True
    source: str = ""
    """Which source it is of, in a word (`"derived"`): what an interface module that draws something for an edge of
    its own kind tells its edges by (the place `networkEdge`)"""

    def as_json(self) -> dict[str, Any]:
        return {"name": self.name, "directed": self.directed, "source": self.source}


@dataclasses.dataclass(frozen=True)
class Edge:
    """One line of the graph: every stored edge of one kind between two nodes"""

    source: str
    target: str
    kind: str
    directed: bool = True
    count: int = 1
    """How many stored edges it stands for (two people in three groups: 3)"""
    weight: float = 1
    """How much it counts: what the walk keeps the heaviest by, and the interface draws the width from"""
    status: str | None = None
    """What the source says of it in a word, or None (derived edges: `asserted`, `contested`, `reported`...)"""
    ids: tuple[str, ...] = ()
    """The stored edges themselves, the first few: what the interface asks the source's own route of ("why")"""

    @property
    def key(self) -> tuple[str, str, str]:
        """What makes it one edge: its kind and its two ends, in either order where it has no direction"""
        if self.directed:
            return (self.kind, self.source, self.target)
        first, second = sorted((self.source, self.target))
        return (self.kind, first, second)

    @property
    def id(self) -> str:
        return ":".join(self.key)

    def as_json(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "source": self.source,
            "target": self.target,
            "kind": self.kind,
            "directed": self.directed,
            "count": self.count,
            "weight": self.weight,
            "status": self.status,
            "ids": list(self.ids),
        }


async def degrees_at(
    source: Any,
    tx: Transaction,
    owner: type,
    ids: Sequence[str],
    kinds: Sequence[str],
    see_unpublished: bool,
) -> dict[str, int]:
    """How many different nodes each of these nodes has an edge to, of the kinds given: by the source's own
    `degrees_at` where it has one (a count, with no edge sent), else counted from its `edges_at`. A node with no
    edge is not in the answer."""
    own = getattr(source, "degrees_at", None)
    if own is not None:
        return dict(await own(tx, owner, ids, kinds, see_unpublished))
    asked = set(ids)
    beside: dict[str, set[str]] = {}
    for edge in await source.edges_at(tx, owner, ids, kinds, see_unpublished):
        if edge.source == edge.target:
            continue
        for here, there in ((edge.source, edge.target), (edge.target, edge.source)):
            if here in asked:
                beside.setdefault(here, set()).add(there)
    return {node: len(others) for node, others in beside.items()}


@runtime_checkable
class Source(Protocol):
    """What a view's edges come from. A source may also have `degrees_at`, with the arguments of `edges_at`: for
    each node asked, how many different nodes it has an edge to (`{id: count}`), which the page asks of the last
    hop's nodes after the graph is drawn; without it they are counted from `edges_at`."""

    def check(self, owner: type) -> None: ...

    def kinds(self, owner: type) -> Sequence[Kind]: ...

    async def edges_at(
        self,
        tx: Transaction,
        owner: type,
        ids: Sequence[str],
        kinds: Sequence[str],
        see_unpublished: bool,
    ) -> Sequence[Edge]: ...
