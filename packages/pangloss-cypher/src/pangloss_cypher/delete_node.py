"""Deleting (and undeleting) a head document or an entity.

Nothing is removed from the database. A deleted node has `deleted: true`, and a
`PGDeletion` record of who deleted it and when (as `PGCreation` and `PGUpdate` record
those of creating and updating it). Everything that reads the database leaves out
deleted nodes: a nested node is deleted with its head document, and has no flag of
its own.

- Only head documents can be deleted, not the documents nested in them.
- An entity can only be deleted if nothing refers to it: no document, and no other
  entity, that has not been deleted itself. If something does, it is not deleted, but
  is marked (`marked_for_deletion`, in its `meta`), so that it is known that someone
  wanted it gone.
- A deleted node can be undeleted: the flag is removed, and a `PGUndeletion` record is
  added (the `PGDeletion` record is kept, as history).
"""

import dataclasses
import datetime
import typing
import uuid
from uuid import UUID

from pangloss_models import (
    Document,
    Entity,
    PanglossNotDeletableError,
    PanglossNotDeletedError,
    PanglossNotFoundError,
    PanglossVersionConflictError,
)
from pangloss_users import current_request_username
from pydantic import AnyHttpUrl

from pangloss_cypher.heads import VERSION_OF_HEAD
from pangloss_cypher.transaction import Transaction
from pangloss_cypher.lookup import resolve_id
from pangloss_cypher.checks import check_user_exists
from pangloss_cypher.validate_write import merged_error
from pangloss_cypher import citations, fragments
from pangloss_cypher.transactions import dialect

# How many of the things that refer to an entity are reported
MAX_REFERENCES_REPORTED = 10


@dataclasses.dataclass
class DeletionResult:
    deleted: bool
    # The version of the head node (a delete changes no content, so it is the one it had)
    version: int = 1
    # The id of the node (an entity may have been named by a URL)
    id: UUID | None = None
    # (if not deleted) what refers to the entity: dicts with `id`, `type` and `label`
    referenced_by: list[dict[str, typing.Any]] = dataclasses.field(default_factory=list)
    reference_count: int = 0
    # The classes of the heads that were marked as written because a computed relation of theirs led to the entity
    # (`pangloss_cypher.computed.drop_edges_to`): `hooks.work_marked` is told of them after the commit
    marked: list[type] = dataclasses.field(default_factory=list)


FIND_QUERY = f"""
    MATCH (node:PGIndexableNode {{id: $id}})
    WHERE $type IN labels(node)
    OPTIONAL MATCH (head:HeadNode {{id: node.head_node_id}})
    RETURN node:HeadNode AS is_head_node,
           node.merged_into AS merged_into,
           {fragments.deleted("node")} AS deleted,
           {fragments.deleted("head")} AS head_deleted
"""


# What refers to an entity: the reverse edges leading out of it go to the nodes that
# hold each relation (possibly inside a document), whose head documents or entities
# count, unless they have been deleted
# (not what a class whose references do not count holds: `hooks.references_not_counted`; nor a relation the server
# computes, `fragments.asserted`: being computed to be related to something keeps nothing from being deleted)
def references_query() -> str:
    return f"""
    MATCH (entity:PGIndexableNode {{id: $id}})-[reverse_edge]->(referrer)
    WHERE coalesce(reverse_edge.reverse, false){fragments.reference("reverse_edge")}
    OPTIONAL MATCH (head:HeadNode {{id: referrer.head_node_id}})
    WITH entity,
         CASE WHEN referrer:Entity THEN referrer ELSE coalesce(head, referrer) END AS holder
    WHERE {fragments.not_deleted("holder")} AND holder <> entity{fragments.counted("holder")}
    RETURN DISTINCT holder.id AS id, holder.type AS type, holder.label AS label
    ORDER BY id
"""


MARK_QUERY = """
    MATCH (entity:PGIndexableNode {id: $id})
    SET entity.marked_for_deletion = true,
        entity.marked_for_deletion_by = $username,
        entity.marked_for_deletion_when = $when
"""

VERSION_QUERY = f"""
    MATCH (head:HeadNode {{id: $id}})
    RETURN {VERSION_OF_HEAD} AS version
"""

DELETE_QUERY = """
    MATCH (user:PGUser {username: $username})
    MATCH (node:PGIndexableNode {id: $id})
    CREATE (deletion:PGDeletion)
    SET deletion = $deletion
    CREATE (deletion)-[:is_deletion_of]->(node)
    CREATE (deletion)-[:deleted_by]->(user)
    SET node.deleted = true
    REMOVE node.marked_for_deletion,
           node.marked_for_deletion_by,
           node.marked_for_deletion_when
    RETURN node.id AS id
"""


async def version_of(tx: Transaction, node_id: str) -> int:
    """The version of a head node (1 if it is not one)"""
    result = await tx.run(VERSION_QUERY, id=node_id)
    records = await result.values()
    return records[0][0] if records else 1


async def check_version(
    tx: Transaction, cls: type, node_id: str, expected_version: int | None
) -> None:
    """Refuse a delete or undelete based on a version that is not the latest (`If-Match`), in its own transaction,
    before anything is written: as an update's `expected_version`. None: whatever the version is"""
    if expected_version is None:
        return
    # (the head node's lock first, where a database needs it, as an update takes it: `Dialect.before_replace`)
    await dialect().before_replace(tx, node_id)
    version = await version_of(tx, node_id)
    if version != expected_version:
        raise PanglossVersionConflictError(
            f"{cls.__name__} {node_id} is at version {version}, not {expected_version}: it has been updated "
            "since it was read",
            current_version=version,
        )


@dataclasses.dataclass
class DeletionCheck:
    deletable: bool
    # (if not) why, in a sentence for a person
    reason: str | None = None
    # (if it is an entity that is referred to) what refers to it: dicts with `id`, `type` and `label`
    referenced_by: list[dict[str, typing.Any]] = dataclasses.field(default_factory=list)
    reference_count: int = 0


async def check_deletion(
    tx: Transaction, cls: type[Document | Entity], id: UUID | AnyHttpUrl
) -> DeletionCheck:
    """Whether a delete of this would go through, and if not why: the checks of `soft_delete`, writing nothing (an
    entity that is referred to is not marked)"""

    is_entity = cls.__metatype__ == "Entity"
    resolved_id = await resolve_id(tx, id) if is_entity else id
    if resolved_id is None:
        raise PanglossNotFoundError(f"There is no {cls.__name__} with id {id}")
    node_id = str(resolved_id)

    result = await tx.run(FIND_QUERY, id=node_id, type=cls.__name__)  # ty: ignore[invalid-argument-type]
    found = await result.data()
    if not found or found[0]["deleted"] or (not is_entity and found[0]["head_deleted"]):
        raise PanglossNotFoundError(f"There is no {cls.__name__} with id {id}")

    if found[0]["merged_into"] is not None:
        return DeletionCheck(
            deletable=False,
            reason=f"This was merged into {found[0]['merged_into']}: undo the merge first.",
        )

    if not is_entity and not found[0]["is_head_node"]:
        return DeletionCheck(
            deletable=False,
            reason="This is part of another document, so it can only be deleted by removing it from that document.",
        )

    if not is_entity:
        cited = [
            row for row in await citations.cited_by(tx, node_id) if row["published"]
        ]
        if cited:
            holders = {row["id"]: row for row in cited}
            count = len(holders)
            return DeletionCheck(
                deletable=False,
                reason=(
                    "One document cites this, or a part of it, as evidence."
                    if count == 1
                    else f"{count} documents cite this, or parts of it, as evidence."
                )
                + " Change the citations first, then it can be deleted.",
                referenced_by=[
                    {"id": row["id"], "type": row["type"], "label": row["label"]}
                    for row in list(holders.values())[:MAX_REFERENCES_REPORTED]
                ],
                reference_count=count,
            )

    if is_entity:
        result = await tx.run(references_query(), id=node_id)  # ty: ignore[invalid-argument-type]
        references = await result.data()
        if references:
            count = len(references)
            return DeletionCheck(
                deletable=False,
                reason="One thing still refers to this. Remove that reference first, then it can be deleted."
                if count == 1
                else f"{count} things still refer to this. Remove those references first, then it can be deleted.",
                referenced_by=references[:MAX_REFERENCES_REPORTED],
                reference_count=count,
            )

    return DeletionCheck(deletable=True)


async def soft_delete(
    tx: Transaction,
    cls: type[Document | Entity],
    id: UUID | AnyHttpUrl,
    expected_version: int | None = None,
) -> DeletionResult:
    """Delete a head document or entity, or, if it is an entity that is referred to,
    mark it. (An entity cannot be marked and then rejected inside a transaction: the
    caller raises the error, after the transaction has committed.) With `expected_version`, only if that is its
    version now (`PanglossVersionConflictError`, nothing marked)."""

    is_entity = cls.__metatype__ == "Entity"

    await check_user_exists(tx)

    resolved_id = await resolve_id(tx, id) if is_entity else id
    if resolved_id is None:
        raise PanglossNotFoundError(f"There is no {cls.__name__} with id {id}")
    node_id = str(resolved_id)

    result = await tx.run(FIND_QUERY, id=node_id, type=cls.__name__)  # ty: ignore[invalid-argument-type]
    found = await result.data()
    # (a document nested in a deleted document is gone with it)
    if not found or found[0]["deleted"] or (not is_entity and found[0]["head_deleted"]):
        raise PanglossNotFoundError(f"There is no {cls.__name__} with id {id}")

    if found[0]["merged_into"] is not None:
        raise merged_error(cls.__name__, node_id, found[0]["merged_into"])

    if not is_entity and not found[0]["is_head_node"]:
        raise PanglossNotDeletableError(
            f"{cls.__name__} {id} is part of another document, and cannot be deleted "
            "on its own: only documents that are not nested in another can be deleted"
        )

    await check_version(tx, cls, node_id, expected_version)

    if not is_entity:
        await citations.check_removal(tx, node_id)

    if is_entity:
        result = await tx.run(references_query(), id=node_id)  # ty: ignore[invalid-argument-type]
        references = await result.data()
        if references:
            await tx.run(
                MARK_QUERY,
                id=node_id,
                username=current_request_username.get(),
                when=datetime.datetime.now(datetime.UTC),
            )
            return DeletionResult(
                deleted=False,
                referenced_by=references[:MAX_REFERENCES_REPORTED],
                reference_count=len(references),
            )

    result = await tx.run(
        DELETE_QUERY,
        id=node_id,
        username=current_request_username.get(),
        deletion={
            "id": str(uuid.uuid7()),
            "deleted_when": datetime.datetime.now(datetime.UTC),
        },
    )
    await result.consume()
    return DeletionResult(
        deleted=True, version=await version_of(tx, node_id), id=UUID(node_id)
    )


UNDELETE_QUERY = """
    MATCH (user:PGUser {username: $username})
    MATCH (node:PGIndexableNode {id: $id})
    CREATE (undeletion:PGUndeletion)
    SET undeletion = $undeletion
    CREATE (undeletion)-[:is_undeletion_of]->(node)
    CREATE (undeletion)-[:undeleted_by]->(user)
    REMOVE node.deleted
    RETURN node.id AS id
"""


async def undelete(
    tx: Transaction,
    cls: type[Document | Entity],
    id: UUID | AnyHttpUrl,
    expected_version: int | None = None,
) -> tuple[UUID, int]:
    """Restore a deleted head document or entity. Gives its id, and its version. With `expected_version`, only if
    that is its version now (`PanglossVersionConflictError`)"""

    is_entity = cls.__metatype__ == "Entity"

    await check_user_exists(tx)

    resolved_id = await resolve_id(tx, id) if is_entity else id
    if resolved_id is None:
        raise PanglossNotFoundError(f"There is no {cls.__name__} with id {id}")
    node_id = str(resolved_id)

    result = await tx.run(FIND_QUERY, id=node_id, type=cls.__name__)  # ty: ignore[invalid-argument-type]
    found = await result.data()
    if not found:
        raise PanglossNotFoundError(f"There is no {cls.__name__} with id {id}")

    if found[0]["merged_into"] is not None:
        raise merged_error(cls.__name__, node_id, found[0]["merged_into"])

    if not is_entity and not found[0]["is_head_node"]:
        raise PanglossNotDeletableError(
            f"{cls.__name__} {id} is part of another document, and cannot be "
            "deleted or undeleted on its own"
        )

    if not found[0]["deleted"]:
        raise PanglossNotDeletedError(f"{cls.__name__} {id} has not been deleted")

    await check_version(tx, cls, node_id, expected_version)

    result = await tx.run(
        UNDELETE_QUERY,
        id=node_id,
        username=current_request_username.get(),
        undeletion={
            "id": str(uuid.uuid7()),
            "undeleted_when": datetime.datetime.now(datetime.UTC),
        },
    )
    await result.consume()
    return UUID(node_id), await version_of(tx, node_id)
