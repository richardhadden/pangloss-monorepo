"""Derived edges as a source of `pangloss-network`'s graphs (implementation_docs/network.md, "Derived edges"):

    from pangloss_derived.network import DerivedEdges

    class Person(Entity):
        _network_meta = NetworkMeta(views=[EgoNetwork("relations", source=DerivedEdges(types=[social, family]))])

Imported only by a project that draws such graphs: `pangloss-network` is not a dependency of this package (its extra
`network`), and knows nothing of this one.

The edges are those of the derived classes named, between two items of the class the view is declared on (and its
subclasses): a view on `Person` draws persons, and an edge from a person to a group is not in it.

- `classes=["SameGroup", LordOf]`: these classes (by name, as the models' module cannot import the `derived.py` that
  declares them, or the class itself). Each must exist and have both ends able to hold the view's class, or it is
  refused.
- `types=[social, family]`: every class a rule of one of these types derives (a `RuleType` or its name), of those
  both of whose ends can hold the view's class; the others (person to group) are passed over.
- both: the two together. Neither: every derived class both of whose ends can hold the view's class.

Refused at `initialise()` where nothing is left. A kind of edge is a derived class, by its name; it has a direction
unless the class is symmetric.

What a reader sees is the one rule every read of derived edges has (`fragments.derived_visible`), so a document
deleted or unpublished takes what it alone justifies out of the graph at once. An edge's `weight` is its stored
number of justifications and its `status` the stored one, as a list of derived edges shows them; several edges of one
class between two people (two people in three groups) are one line, their statuses summed (`status.summed`)."""

import dataclasses
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from pangloss_derived.declare import DerivedEdge

from pangloss_core import Transaction
from pangloss_models import PanglossMetaError
from pangloss_models.exceptions import did_you_mean
from pangloss_network import Edge, Kind
from pangloss_network import meta as network_meta

from pangloss_derived.registry import DerivedRegistry

__all__ = ["DerivedEdges"]

# (how many of the stored edges a line names: what its panel lists, and asks "why" of)
MOST_IDS = 10


def _name(item: Any) -> str:
    return item if isinstance(item, str) else getattr(item, "__name__", str(item))


def _type_name(item: Any) -> str:
    return item if isinstance(item, str) else getattr(item, "name", str(item))


@dataclasses.dataclass(frozen=True)
class DerivedEdges:
    types: Sequence[Any] = ()
    """Types of rule (`RuleType`s or their names): the classes their rules derive"""
    classes: Sequence[Any] = ()
    """Derived classes, by name or themselves"""

    def _selected(self, owner: type, said: str) -> list[type[DerivedEdge]]:
        # (not from `read`, which imports the database driver: this runs at `initialise()`, on an SDK's client too)
        from pangloss_derived.check import can_hold

        known = DerivedRegistry.concrete_classes()

        def holds(model: type[DerivedEdge]) -> bool:
            fields = model._fields
            return all(can_hold(fields[end], owner) for end in model._ends)

        found: dict[str, type[DerivedEdge]] = {}
        for item in self.classes:
            name = _name(item)
            model = known.get(name)
            if model is None:
                raise PanglossMetaError(
                    f"{said}: DerivedEdges(classes=...) names {name!r}, which is not a derived class."
                    f"{did_you_mean(name, known)} The derived classes are: {', '.join(sorted(known)) or 'none'}"
                )
            if not holds(model):
                subject, object_ = model._ends
                raise PanglossMetaError(
                    f"{said}: DerivedEdges(classes=...) names {name}, which is not an edge between two items of "
                    f"{owner.__name__}: its ends are {subject} and {object_}, and both must be able to hold one"
                )
            found[name] = model
        if self.types:
            names = {_type_name(item) for item in self.types}
            for name in sorted(names):
                if name not in DerivedRegistry.types:
                    raise PanglossMetaError(
                        f"{said}: DerivedEdges(types=...) names {name!r}, which is not a type of rule."
                        f"{did_you_mean(name, DerivedRegistry.types)} The types are: "
                        f"{', '.join(sorted(DerivedRegistry.types)) or 'none'}"
                    )
            for rule in DerivedRegistry.checked.values():
                model = rule.model
                if (
                    names & set(rule.type_names)
                    and model.__name__ in known
                    and holds(model)
                ):
                    found.setdefault(model.__name__, model)
        if not self.classes and not self.types:
            found = {name: model for name, model in known.items() if holds(model)}
        if not found:
            raise PanglossMetaError(
                f"{said}: DerivedEdges(...) gives no derived class that is an edge between two items of "
                f"{owner.__name__}. Name the classes (`classes=[...]`) or types of rule (`types=[...]`) of such edges"
            )
        return [found[name] for name in sorted(found)]

    def check(self, owner: type) -> None:
        """(`pangloss_network.Source`) at `initialise()`, after the derived classes and rules have been made"""
        said = f"{owner.__name__}, a view of its network"
        if isinstance(self.types, (str, bytes)) or isinstance(
            self.classes, (str, bytes)
        ):
            raise PanglossMetaError(
                f"{said}: DerivedEdges(types=..., classes=...) are lists, not one name"
            )
        if not DerivedRegistry.initialised:
            raise PanglossMetaError(
                f"{said}: DerivedEdges(...) is read once the derived classes are made, and they are not: is "
                "pangloss_derived among INSTALLED_APPS?"
            )
        self._selected(owner, said)

    def kinds(self, owner: type) -> list[Kind]:
        """(`pangloss_network.Source`) the derived classes of the view, each a kind of edge"""
        return [
            Kind(
                name=model.__name__,
                directed=not model._meta.symmetric,
                source="derived",
            )
            for model in self._selected(owner, owner.__name__)
        ]

    async def edges_at(
        self,
        tx: Transaction,
        owner: type,
        ids: Sequence[str],
        kinds: Sequence[str],
        see_unpublished: bool,
    ) -> list[Edge]:
        """(`pangloss_network.Source`) the derived edges at these items, one for each pair and class"""
        from pangloss_cypher import fragments

        from pangloss_derived.status import summed
        from pangloss_derived.store import FACT

        directed = {kind.name: kind.directed for kind in self.kinds(owner)}
        classes = [name for name in kinds if name in directed]
        if not classes or not ids:
            return []
        label = fragments.label(owner.__name__)
        # (from each node in hand to the facts it is an end of, never a qualifier of: `pg_subject` and `pg_object`
        # name the two fields that are the edge. Measured on 1.96 million nodes: implementation_docs/network.md)
        result = await tx.run(
            f"""
            UNWIND $ids AS id
            MATCH (n:PGIndexableNode {{id: id}})<-[r]-(d:{FACT})
            WHERE type(r) IN [d.pg_subject, d.pg_object] AND d.type IN $classes
            WITH DISTINCT d
            WHERE {fragments.derived_visible("d")}
            MATCH (d)-[rs]->(s:{label}) WHERE type(rs) = d.pg_subject
            MATCH (d)-[ro]->(o:{label}) WHERE type(ro) = d.pg_object
            WITH s.id AS source, o.id AS target, d.type AS kind, d ORDER BY d.key
            RETURN source, target, kind, count(d) AS count, sum(coalesce(d.justifications, 1)) AS weight,
                   collect(DISTINCT d.status) AS statuses, collect(d.key)[..$most] AS ids
            """,
            {
                "ids": [str(id) for id in ids],
                "classes": classes,
                "see_unpublished": see_unpublished,
                "most": MOST_IDS,
            },
        )
        return [
            Edge(
                source=str(row["source"]),
                target=str(row["target"]),
                kind=row["kind"],
                directed=directed[row["kind"]],
                count=row["count"],
                weight=row["weight"],
                status=summed(row["statuses"]),
                ids=tuple(row["ids"]),
            )
            async for row in result
        ]

    async def degrees_at(
        self,
        tx: Transaction,
        owner: type,
        ids: Sequence[str],
        kinds: Sequence[str],
        see_unpublished: bool,
    ) -> dict[str, int]:
        """(`pangloss_network.Source`, optional) how many different items each of these has a derived edge to: the
        count of what `edges_at` would find at each, with no edge sent"""
        from pangloss_cypher import fragments

        from pangloss_derived.store import FACT

        known = {kind.name for kind in self.kinds(owner)}
        classes = [name for name in kinds if name in known]
        if not classes or not ids:
            return {}
        label = fragments.label(owner.__name__)
        # (the other end's class is asked after it is reached, not in the pattern: with the label in the pattern
        # Memgraph starts from every node of the class, and 51 nodes took 178 s on 1.96 million; so, 8 ms)
        result = await tx.run(
            f"""
            UNWIND $ids AS id
            MATCH (n:PGIndexableNode {{id: id}})<-[r]-(d:{FACT})
            WHERE type(r) IN [d.pg_subject, d.pg_object] AND d.type IN $classes
            WITH id, d
            WHERE {fragments.derived_visible("d")}
            MATCH (d)-[ro]->(o)
            WHERE type(ro) IN [d.pg_subject, d.pg_object] AND o.id <> id AND o:{label}
            RETURN id, count(DISTINCT o) AS degree
            """,
            {
                "ids": [str(id) for id in ids],
                "classes": classes,
                "see_unpublished": see_unpublished,
            },
        )
        return {str(row["id"]): int(row["degree"]) async for row in result}


# (the views are checked after this package has made its classes at `initialise()`: `pangloss_network.meta`)
network_meta.install()
