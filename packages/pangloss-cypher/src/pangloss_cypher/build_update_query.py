"""Queries for updating an existing head node (a Document or Entity).

An update replaces the whole tree below the head node, rather than working out
what has changed:

1. `build_replace_head_query` deletes every node below the head node, except
   entities, which belong to no document; deletes the edges the head node owns;
   and replaces the head node's properties.
2. `write_plan.plan_update` (in `write_functions.replace_head_node`) then writes the new tree in the same way as a
   creation, and records the update with a `PGUpdate` node.

Edges are always written in pairs: a forward edge, and a reverse edge marked
`{reverse: true}`. A node owns its outgoing edges that are not reverse edges, and
the reverse edges pointing back at it. Edges from documents *to* an entity (which
the entity does not own) are therefore left alone when an entity is updated.
"""

import typing
import uuid

from pangloss_models import hooks
from pangloss_models.model_bases.document import _DocumentUpdateDBBase
from pangloss_models.model_bases.entity import _EntityUpdateDBBase
from pangloss_models.model_bases.labels import fulfillable_labels

from pangloss_cypher.params import QueryParams
from pangloss_cypher.render_write import PropertyAssignments
from pangloss_cypher.search_text import KEPT_BY_UPDATE
from pangloss_cypher.write_plan import (
    get_node_fields_as_writable_dict,
)
from pangloss_cypher.heads import VERSION_OF_HEAD
from pangloss_cypher.transactions import dialect
from pangloss_cypher import fragments

# Walks forward edges from the head node, without entering entities
# (The URLs of an entity are not part of what it owns)


# Properties of a head node that are not part of what is written, and so are kept by an update: whether it is
# published and its review state (see implementation_docs/review.md). Without them an update of an unpublished document
# would publish it
KEPT_PROPERTIES = (
    "published",
    "review_status",
    "reviewed_by",
    "reviewed_at",
    "review_assigned_to",
    "review_assigned_by",
    "review_assigned_at",
    # (when something last cited it or a part of it: `pangloss_cypher.citations`)
    "pg_cited",
    # (what other nodes say of an entity, which a worker writes: `pangloss_cypher.search_text`)
    *KEPT_BY_UPDATE,
)


def kept_map(written: typing.Container[str]) -> str:
    """The map of what an update keeps of the head: `KEPT_PROPERTIES`, and what the installed apps name
    (`hooks.kept_head_properties`) unless the update writes a property of that name (`written`)"""
    names = [
        *KEPT_PROPERTIES,
        *(
            name
            for name in hooks.kept_head_properties
            if name not in written and name not in KEPT_PROPERTIES
        ),
    ]
    return "{" + ", ".join(f"{name}: head.{name}" for name in names) + "}"


def build_head_query(head_id: uuid.UUID) -> tuple[str, dict[str, typing.Any]]:
    """Find a head node, and get what is needed to check an update to it"""
    return (
        f"""
        MATCH (head:PGIndexableNode:HeadNode {{id: $head_id}})
        OPTIONAL MATCH (head)<-[:is_creation_of]-(creation:PGCreation)
        RETURN labels(head) AS labels,
               creation.created_when AS created_when,
               {fragments.creators("creation")} AS created_by,
               {fragments.deleted("head")} AS deleted,
               {VERSION_OF_HEAD} AS version,
               head.merged_into AS merged_into,
               creation.uploaded_by AS uploaded_by
        """,
        {"head_id": str(head_id)},
    )


def build_tree_meta_query(head_id: uuid.UUID) -> tuple[str, dict[str, typing.Any]]:
    """Get `meta` of every node below a head node, to keep its creation info"""
    cypher = dialect()
    return (
        f"""
        MATCH {cypher.tree_below("(head:HeadNode {id: $head_id})", "(node)")}
        WHERE {cypher.has_meta("node")}
        RETURN node.id AS id, {cypher.meta_of("node")} AS meta
        """,
        {"head_id": str(head_id)},
    )


def build_replace_head_query(
    instance: _DocumentUpdateDBBase | _EntityUpdateDBBase,
    remove_labels: typing.Iterable[str] = (),
    also: dict[str, typing.Any] | None = None,
) -> tuple[str, dict[str, typing.Any]]:
    """Delete everything the head node owns, and replace its properties. `remove_labels`: those of the class it was,
    when its class is changed. `also`: properties the write gives the head besides its fields. It gives the head's id,
    and whether it is published and its review status as the update leaves them (`validate_write.StoredState`)"""
    params = QueryParams()
    head_id_identifier = params.add(str(instance.id))
    data = get_node_fields_as_writable_dict(instance, is_head_node=True)
    data.update(also or {})
    assignments = PropertyAssignments(params, data)
    # (what an installed app asks to be put on the head node by this update, over what it keeps)
    with hooks.requesting_review_status(getattr(instance, "review_status", None)):
        asked = hooks.properties_for_updated_head(instance._owner)
    set_asked = f"SET head += ${params.add(asked)}\n        " if asked else ""
    # the classes it fulfils now, by what it holds: their labels are put on, and those of the
    # classes it could fulfil and does not are taken off
    labels = instance._labels
    gone = sorted((fulfillable_labels(instance) | set(remove_labels)) - set(labels))
    relabel = "".join(
        [
            f"SET head{''.join(':' + label for label in labels)}\n        "
            if labels
            else "",
            f"REMOVE head{''.join(':' + label for label in gone)}\n        "
            if gone
            else "",
        ]
    )
    return (
        f"""
        MATCH (head:HeadNode {{id: ${head_id_identifier}}})
        OPTIONAL MATCH {dialect().tree_below("(head)", "(node)")}
        WITH head, collect(DISTINCT node) AS tree
        OPTIONAL MATCH (head)-[owned_out]->()
        WHERE {fragments.forward("owned_out")} AND type(owned_out) <> 'has_url'
        WITH head, tree, collect(owned_out) AS owned_out_edges
        OPTIONAL MATCH ()-[owned_in]->(head)
        WHERE coalesce(owned_in.reverse, false)
        WITH head, tree, owned_out_edges,
             collect(owned_in) AS owned_in_edges, {kept_map(data)} AS kept
        FOREACH (edge IN owned_out_edges + owned_in_edges | DELETE edge)
        FOREACH (node IN tree | DETACH DELETE node)
        SET {assignments.set_items("head", replace=True)}
        SET head += kept
        {set_asked}{relabel}RETURN head.id AS id, {fragments.published("head")} AS published,
               head.review_status AS review_status
        """,
        dict(params),
    )
