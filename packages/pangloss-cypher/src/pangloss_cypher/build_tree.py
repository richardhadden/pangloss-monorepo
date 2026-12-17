"""Building a document as a tree, from the nodes and edges that the read query returns.

A relation is stored as a node's forward edge (named after the field) to the
related node, so a document is a tree: each node has, under the name of each of its
fields, a list of what it is related to, in the order it was written (`pg_position` on
the edge). The read query returns the root node and
the forward edges of the tree:

    {"source": <id>, "type": <field name>, "properties": {...},
     "target": {...properties of the node}, "target_labels": [...]}

`build_tree` makes these into nested dicts, as the `View` models of Pangloss expect.
(Entities are not expanded: they are references.)

What a read gives is a `GraphFragment`: the root, its labels, the edges and the `meta`. Nothing of it is Cypher: it is
what a backend of another kind would give as well.
"""

import dataclasses
import typing

from pangloss_models import EdgeModel, ModelRegistry

# The edge property of a value's place in the list of its field, from 0: written on the forward edges (`render_write`,
# and by the migrations that make edges), and read here to put each list in its order
POSITION = "pg_position"

# The edge property that says which edge model the values of an edge are of (the name of the class): written on both
# edges of a relation that has one (`write_plan`), since two edge models can have fields of the same names and a
# search of one must not find an edge of the other
EDGE_MODEL = "pg_edge_model"

# Properties of an edge that are not those of an `EdgeModel` (`computed`, `seen_by`: of a relation the server
# computes, `pangloss_models.computed`)
INTERNAL_EDGE_PROPERTIES = {"reverse", POSITION, EDGE_MODEL, "computed", "seen_by"}


def edge_model_values(
    properties: dict[str, typing.Any],
) -> dict[str, typing.Any] | None:
    """The values of an edge's edge model (a `ViaEdge`), as its `edge_properties` is read: None for an edge with
    none. A database keeps no null property, and every field of the edge model is written, so a field of the edge
    model the edge says (`pg_edge_model`) that it does not keep was null: it is given as `None`. (Without this, an
    edge whose values were all null was read as having no edge model, and a field `level: int | None` with no
    default as missing)"""
    values = {
        key: value
        for key, value in properties.items()
        if key not in INTERNAL_EDGE_PROPERTIES
    }
    name = properties.get(EDGE_MODEL)
    if name is None:
        return values or None
    model = ModelRegistry._model_dict.get(name)
    if isinstance(model, type) and issubclass(model, EdgeModel):
        return {**dict.fromkeys(model.model_fields), **values}
    return values


def _list_order(edge: dict[str, typing.Any]) -> tuple[bool, int, str]:
    """Where an edge's value goes in the list of its field: by its place as written (`pg_position`); one written
    before there were places, after those, by the id of what it is to (ids are made in time order, so the nodes of a
    document made at once are in the order they were in)"""
    position = edge["properties"].get(POSITION)
    return (
        position is None,
        position if isinstance(position, int) else 0,
        str(edge["target"].get("id", "")),
    )


class NodeRemovedWhileRead(Exception):
    """A node of the tree came back with no properties: it was removed by a write that committed while the read ran
    (Neo4j reads what is committed as each part of a query runs, not one snapshot: seen 2026-12-17, a document read
    while another transaction updated it). The transaction is to be run again (`transactions.logging_queries` makes it
    an error the driver retries)"""


def build_tree(
    root: dict[str, typing.Any],
    root_labels: list[str],
    edges: list[dict[str, typing.Any]],
) -> dict[str, typing.Any]:
    edges_from: dict[str, list[dict[str, typing.Any]]] = {}
    for edge in edges:
        edges_from.setdefault(edge["source"], []).append(edge)
    # (the query gives the edges in no order: each list in the order it was written)
    for outgoing in edges_from.values():
        outgoing.sort(key=_list_order)

    def build(properties: dict[str, typing.Any], labels: list[str]) -> dict:
        node = dict(properties)
        if "Entity" in labels and properties is not root:
            return node
        if "id" not in properties:
            raise NodeRemovedWhileRead(
                f"a node with the labels {labels} and no id in the tree of {root.get('id')}"
            )

        for edge in edges_from.get(properties["id"], []):
            child = build(edge["target"], edge["target_labels"])

            # The properties of an edge (ViaEdge) are those of the model
            edge_properties = edge_model_values(edge["properties"])
            if edge_properties is not None:
                child["edge_properties"] = edge_properties

            node.setdefault(edge["type"], []).append(child)
        return node

    return build(root, root_labels)


@dataclasses.dataclass(frozen=True)
class GraphFragment:
    """What a read of a document or an entity gives: the root node's properties and labels, the forward edges of the
    tree below it (as `build_tree` takes them), and its `meta`"""

    root: dict[str, typing.Any]
    labels: list[str]
    edges: list[dict[str, typing.Any]]
    meta: dict[str, typing.Any]

    @classmethod
    def from_record(cls, record: dict[str, typing.Any]) -> "GraphFragment":
        """From a row of the read query (`read_query.build_fetch_document_query`)"""
        return cls(
            root=record["root"],
            labels=record["root_labels"],
            edges=record["edges"],
            meta=record["meta"],
        )

    def tree(self) -> dict[str, typing.Any]:
        """The document, as the `View` models take it"""
        tree = build_tree(self.root, self.labels, self.edges)
        tree["meta"] = self.meta
        # (when it was last cited: for the database, not part of what it says)
        tree.pop("pg_cited", None)
        return tree
