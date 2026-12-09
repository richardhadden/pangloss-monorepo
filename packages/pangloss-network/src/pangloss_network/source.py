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


@runtime_checkable
class Source(Protocol):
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
