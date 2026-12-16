"""Reading the relations *to* an entity: the documents (and entities) that refer
to it, for the `HeadView` of an entity.

For each relation, the `HeadView` has a field named after the reverse relation
(`involves_person_reverse`) holding a list of:

- a `ReferenceView` of the document, for a direct relation, or one through a chain
  of embedded objects (it points to the document that the chain starts from); or
- for a relation through generic wrappers (reified relations, semantic spaces,
  conjunctions), a view of that document containing only its `id`, `type` and
  `meta`, and the field with the chain of wrappers: each with its own values, and
  the next in the chain in the field that holds it (`target` of a reified relation,
  `contents` of a semantic space, `cause` or `result` of a conjunction). At the
  end of the chain are all the targets of the wrapper next to the entity.
"""

import functools
import logging
import typing
import uuid

from pangloss_models.field_definitions import RelationFieldDefinition, RelationToTypeVar
from pangloss_models.initialise_models.initialise_reference_models import (
    reference_view_extra_fields,
)
from pangloss_models import Entity, ModelRegistry

from pangloss_cypher.build_tree import POSITION, edge_model_values
from pangloss_cypher.read_query import (
    WRAPPER_LABELS,
    build_fetch_held_query,
    build_fetch_incoming_query,
)
from pangloss_cypher.transaction import Transaction
from pangloss_cypher.transactions import dialect


def logger() -> logging.Logger:
    """(`pangloss.memgraph.read`, `pangloss.neo4j.read`: by the backend in use)"""
    return logging.getLogger(f"pangloss.{dialect().name}.read")


# (the labels of the generic wrappers: what a relation to an entity can pass through)
WRAPPERS = set(WRAPPER_LABELS)

# Not values of a reified relation
INTERNAL_KEYS = {"_labels", "meta", "head_node_id", "head_node_type"}


@functools.cache
def held_fields(wrapper_name: str) -> dict[str, RelationFieldDefinition]:
    """The fields of a generic wrapper that hold what it is made for (its type variables): `target` of a
    reified relation, `contents` of a semantic space, `cause` and `result` of a conjunction"""
    wrapper = ModelRegistry.all_models().get(wrapper_name)
    if wrapper is None:
        return {}
    return {
        name: definition
        for name, definition in wrapper._meta.fields.relation_fields.items()
        if any(
            isinstance(option, RelationToTypeVar) for option in definition.type_options
        )
    }


def clear_wrapper_fields() -> None:
    """(the models have changed: forget what was worked out from them)"""
    held_fields.cache_clear()
    own_relations.cache_clear()


# (`held_fields` is by the name of a wrapper: models of the same name are declared again after a reset)
ModelRegistry.on_reset.append(clear_wrapper_fields)


def field_leading_to(wrapper_name: str, reverse_edge: str) -> str | None:
    """The field of a wrapper that holds the node a reverse edge comes from"""
    for name, definition in held_fields(wrapper_name).items():
        if definition.reverse_name == reverse_edge:
            return name
    return None


def unlinked(value: dict) -> dict:
    return {k: v for k, v in value.items() if k != "meta"}


def held_value(target: dict) -> dict:
    """What a wrapper holds, with the properties of the edge to it (a `ViaEdge`) as `edge_properties`"""
    value = unlinked(target["node"])
    edge_properties = edge_model_values(target.get("properties") or {})
    if edge_properties is not None:
        value["edge_properties"] = edge_properties
    return value


@functools.cache
def own_relations(wrapper_name: str) -> dict[str, RelationFieldDefinition]:
    """The relations of a generic wrapper that are its own (`InRole.role`), not what it is made to hold"""
    wrapper = ModelRegistry.all_models().get(wrapper_name)
    if wrapper is None:
        return {}
    held = held_fields(wrapper_name)
    return {
        name: definition
        for name, definition in wrapper._meta.fields.relation_fields.items()
        if name not in held
    }


def wrapper_view(
    chain: list[dict],
    index: int,
    edge_types: list[str],
    edge_properties: list[dict],
    held: dict[str, list[dict]],
) -> dict:
    """The view of the wrapper at `chain[index]`: its own values and relations, the values of the edge into it (a
    `ViaEdge` of a wrapper), and its fields that hold what it is made for. In the one that leads down the chain is
    the next wrapper; the others hold their targets (for the one next to the entity, that is every target of it, the
    entity itself and any others)."""
    node = {k: v for k, v in chain[index].items() if k not in INTERNAL_KEYS}
    holds = held.get(node["id"], [])
    leading = (
        field_leading_to(node["type"], edge_types[index - 1]) if index > 0 else None
    )

    # (the edge into this wrapper, from the node above it: the reverse edge out of it has the same values)
    into = edge_model_values(
        edge_properties[index] if index < len(edge_properties) else {}
    )
    if into is not None:
        node["edge_properties"] = into

    for name, definition in own_relations(node["type"]).items():
        values = [held_value(t) for t in holds if t["edge"] == name]
        node[name] = values if definition.wrapper else (values[0] if values else None)

    for name, definition in held_fields(node["type"]).items():
        if name == leading:
            child = wrapper_view(chain, index - 1, edge_types, edge_properties, held)
            node[name] = definition.wrapper([child]) if definition.wrapper else child
            continue
        targets = [t for t in holds if t["edge"] == name]
        if index > 0 and any("Entity" not in t["labels"] for t in targets):
            # (only an entity can be shown for a part that is not on the way down to this one)
            raise UnrepresentableChain(node["type"], name)
        values = [held_value(t) for t in targets]
        node[name] = values if definition.wrapper else (values[0] if values else None)
    return node


class UnrepresentableChain(Exception):
    """A relation to an entity that cannot be shown from the entity: a wrapper above the one next to the
    entity has another part that is not an entity (a conjunction of the entity's relation and a
    document)"""

    def __init__(self, wrapper: str, field: str):
        super().__init__(f"{wrapper}.{field} holds something that is not an entity")


def holder_meta(holder: dict, creation_meta: dict) -> dict:
    """The `meta` of a `ReferenceView`, by the rule every reference view follows (`fragments.reference_meta`;
    implementation_docs/models.md): `head_node_id` and `head_node_type` its head's for a nested node and null for a
    head, whether its head is published and its review status. Here also the latest update of its head; and the node's
    own record of who created it, if it has one (a nested node), otherwise that of the document it is the head of"""
    own_meta = holder.get("meta") or {}
    is_head = "HeadNode" in holder["_labels"]
    return {
        "is_head_node": is_head,
        "head_node_id": None if is_head else creation_meta["head_node_id"],
        "head_node_type": None if is_head else creation_meta["head_node_type"],
        "semantic_spaces": own_meta.get("semantic_spaces") or [],
        "path": own_meta.get("path") or [],
        "created_by": own_meta.get("created_by") or creation_meta["created_by"],
        "uploaded_by": creation_meta.get("uploaded_by"),
        "created_when": own_meta.get("created_when") or creation_meta["created_when"],
        "updated_by": creation_meta["updated_by"],
        "updated_with": creation_meta.get("updated_with"),
        "updated_when": creation_meta["updated_when"],
        "published": creation_meta.get("published"),
        "review_status": creation_meta.get("review_status"),
    }


async def fetch_held(tx: Transaction, node_ids: list[str]) -> dict[str, list[dict]]:
    """What each of the wrappers holds, by the name of the field: `{"edge": ..., "node": {...}}`"""
    if not node_ids:
        return {}
    query, params = build_fetch_held_query(sorted(set(node_ids)))
    result = await tx.run(query, **params)  # ty: ignore[invalid-argument-type]
    # (in the order they were written in: a database gives the edges of a node in any order)
    return {
        row["id"]: sorted(
            (held for held in row["held"] if held is not None),
            key=lambda held: (held.get("properties") or {}).get(POSITION) or 0,
        )
        for row in await result.data()
    }


def shown_relations(entity_class: type[Entity]) -> list[str]:
    """What can be on the other end of each incoming field, according to the models: `name|Holder|1` for a relation
    of that name from the class `Holder`, through a wrapper (`1`) or not (`0`). A relation that a subclass narrows
    (`carried_out_by` for `concerns_person`) is stored under both names, but only appears under the narrower one,
    and so the model does not allow the subclass under the wider one. (The query keeps only these.)"""
    return sorted(
        {
            f"{name}|{definition.source.__name__}|{int(definition.via_reified)}"
            for name, definitions in entity_class._meta.field_definitions.incoming_fields.items()
            for definition in definitions
        }
    )


async def fetch_incoming_relations(
    tx: Transaction,
    entity_class: type[Entity],
    entity_id: uuid.UUID,
    *,
    field: str | None = None,
    skip: int = 0,
    limit: int | None = None,
) -> tuple[dict[str, list[dict[str, typing.Any]]], dict[str, int]]:
    """Get what refers to an entity, as the values of the incoming fields of its `HeadView`, and how many there are
    in each. All of it; or, with `limit`, that many of each field from `skip`, by the label of what refers (the
    counts are still of all); with `field`, that field alone."""

    incoming_definitions = entity_class._meta.field_definitions.incoming_fields

    query, params = build_fetch_incoming_query(
        entity_class,
        entity_id,
        shown_relations(entity_class),
        field=field,
        skip=skip,
        limit=limit,
    )
    result = await tx.run(query, **params)  # ty: ignore[invalid-argument-type]
    records = await result.data()
    counts: dict[str, int] = {record["name"]: record["total"] for record in records}
    # (a field of which nothing is in the slice has a row for its count, and no chain)
    records = [record for record in records if record["chain"] is not None]

    # What the wrappers next to the entity hold (their targets), for those that come to it through one
    held = await fetch_held(
        tx,
        [
            node["id"]
            for record in records
            for node in record["chain"]
            if set(node["_labels"]) & WRAPPERS
        ],
    )

    incoming: dict[str, list[dict[str, typing.Any]]] = {}
    for record in records:
        chain: list[dict] = record["chain"]
        edge_types: list[str] = record["chain_edge_types"]
        edge_properties: list[dict] = record["chain_edge_properties"]
        holder = chain[-1]
        # The name of the relation (as seen from the entity) is the reverse edge that the chain of wrappers, if
        # any, ends with, or else the first reverse edge: worked out by the query, which counts and cuts by it
        name = record["name"]
        via_reified = record["wrappers"] > 0
        reified_run = record["wrappers"] - 1

        definitions = [
            definition
            for definition in incoming_definitions.get(name, [])
            if definition.source.__name__ == holder["type"]
            and definition.via_reified == via_reified
        ]
        if not definitions:
            continue

        meta = holder_meta(holder, record["creation_meta"])

        if via_reified:
            field_definition = definitions[0].field_definition
            try:
                relation = wrapper_view(
                    chain, reified_run, edge_types, edge_properties, held
                )
            except UnrepresentableChain as error:
                logger().warning(
                    "A relation to %s %s from %s %s is not shown: %s",
                    entity_class.__name__,
                    entity_id,
                    holder["type"],
                    holder["id"],
                    error,
                )
                counts[name] -= 1
                continue
            item = {
                "id": holder["id"],
                "type": holder["type"],
                # (what the document is called, so that it can be shown by name, not only by its type)
                "label": holder.get("label"),
                "meta": meta,
                # (what its reference view adds: a dateable document's date)
                **{
                    name: holder[name]
                    for name in reference_view_extra_fields(definitions[0].source)
                    if name in holder
                },
                # (the field of the document, which may be a list of reified relations)
                field_definition.field_name: (
                    field_definition.wrapper([relation])
                    if field_definition.wrapper
                    else relation
                ),
            }
        else:
            item = {
                **{k: v for k, v in holder.items() if k not in INTERNAL_KEYS},
                "meta": meta,
            }
        incoming.setdefault(name, []).append(item)

    return incoming, {name: count for name, count in counts.items() if count > 0}
