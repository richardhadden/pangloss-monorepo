"""What the models call to write (create, update, delete, undelete) and what users and review keep: the same for
every Cypher backend. A backend's `exposed_functions` gives these, with its reads."""

import contextlib
import dataclasses
import datetime
from collections.abc import Awaitable, Callable, Generator, Iterable, Mapping, Sequence
from typing import Any, Literal, cast
from uuid import UUID

from pangloss_models import (
    Document,
    Entity,
    ModelRegistry,
    PanglossClassChangeError,
    PanglossConflictError,
    PanglossEntityInUseError,
    PanglossNotFoundError,
    PanglossVersionConflictError,
    PanglossWriteError,
    PanglossWriteRefused,
    WriteEvent,
    hooks,
)
from pangloss_models.computed import has_computed, has_computed_relations
from pangloss_models.creators import (
    Creator,
    ToolchainRun,
    contributors_beside,
    creators_asked,
    requested_creators,
    update_made_by,
    writing_as,
)
from pangloss_models.hooks import emit_write_event
from pangloss_models.label_templates import fill_labels
from pangloss_models.model_bases.document import (
    _DocumentCreateBase,
    _DocumentCreateDBBase,
    _DocumentReferenceViewAPIMeta,
    _DocumentUpdateBase,
    _DocumentUpdateDBBase,
)
from pangloss_models.model_bases.entity import _EntityUpdateBase, _EntityUpdateDBBase
from pangloss_models.model_bases.labels import fulfillable_labels, labels_for_model
from pangloss_models.write_checks import check_before_create, check_before_update
from pangloss_users import UserInDB, current_request_username
from pangloss_users.models import AccessTokenRecord
from pydantic import AnyHttpUrl, ValidationError

from pangloss_models.citations import Acknowledgement, acknowledging, writing_together

from pangloss_cypher import citations, computed, fragments, pending, review, users
from pangloss_cypher.build_update_query import build_replace_head_query
from pangloss_cypher.checks import check_contributors_exist, check_creators_exist
from pangloss_cypher.delete_node import (
    DeletionCheck,
    DeletionResult,
    check_deletion,
    soft_delete,
    undelete,
)
from pangloss_cypher.read_functions import get_document, get_entity
from pangloss_cypher.read_incoming import fetch_incoming_relations
from pangloss_cypher.render_write import Statement, render
from pangloss_cypher.transactions import (
    Transaction,
    current,
    dialect,
    read_transaction,
    refuse_while_migrating,
    write_transaction,
)
from pangloss_cypher.validate_write import (
    ExistingHead,
    StoredState,
    check_ids_available,
    check_entities_on_reference,
    check_references_exist,
    check_urls_available,
    check_user_exists,
    find_existing_entities,
    get_existing_head,
    get_tree_meta,
    replace_urls,
)
from pangloss_cypher.visibility import unpublished_visible
from pangloss_cypher.write_plan import (
    ExistingEntity,
    EntityOnReferenceKey,
    PlannedNode,
    WritePlan,
    get_node_fields_as_writable_dict,
    plan_create,
    plan_update,
)

# A function run inside the transaction of an update, before anything is read or written (to take a lock, and check what
# the lock keeps true: a typology's move). It may raise to stop the update
type BeforeWrite = Callable[[Transaction], Awaitable[None]]


async def run_write_query(tx: Transaction, query: str, params: dict) -> list:
    """Run a query that writes, and get its result"""
    response = await tx.run(query, **params)  # type: ignore
    return await response.value()


async def run_statements(tx: Transaction, statements: list[Statement]) -> None:
    """Run the statements of a write (`render_write`), in order. Each says how many rows it wrote: fewer than it was
    given is a node that was to be written to and was not found, and the write is not made (the transaction is rolled
    back by the error).

    (Not reached by any test: the user, the head and what the plan refers to are checked before, in this transaction,
    so every `MATCH` finds its node. A guard, if one ever does not.)"""
    for statement in statements:
        written = await run_write_query(tx, statement.text, statement.params)
        if not written or written[0] != statement.rows:
            raise PanglossWriteError(
                "Nothing was written: a node that the write is made to was not found"
            )


@write_transaction
async def soft_delete_node(
    tx: Transaction,
    cls: type[Document | Entity],
    id: UUID | AnyHttpUrl,
    expected_version: int | None = None,
) -> DeletionResult:
    result = await soft_delete(tx, cls, id, expected_version)
    if result.deleted and result.id is not None:
        await pending.mark_written(tx, cls, result.id)
        if cls.__metatype__ == "Entity" and has_computed_relations():
            # (what the server computed to be related to it is no reference, and did not keep it: those edges go,
            # and whoever computes them is left to do so again)
            result.marked = await computed.drop_edges_to(tx, result.id)
        await hooks.run_in_write(tx, "delete", cls, result.id)
    return result


@read_transaction
async def check_deletable(
    tx: Transaction, cls: type[Document | Entity], id: UUID | AnyHttpUrl
) -> DeletionCheck:
    """Whether a delete of this would go through, and if not why (nothing is written)"""
    return await check_deletion(tx, cls, id)


def announce(
    op: Literal["create", "update", "delete", "undelete", "merge", "unmerge"],
    model: type,
    id: UUID,
    version: int,
    payload: Any | None = None,
    created_entities: tuple[Any, ...] = (),
    restored_from: int | None = None,
    changed_class_from: type | None = None,
    merge: hooks.MergeNote | None = None,
    user: str | None = None,
) -> None:
    """Tell the listeners (`pangloss_models.hooks`) of a write that has committed. `user`: who made it, if not the
    user of the write (an update a toolchain made, `creators.update_made_by`)"""
    citations.flush_marks()
    emit_write_event(
        WriteEvent(
            op=op,
            model=model,
            id=id,
            version=version,
            user=user or current_request_username.get(),
            at=datetime.datetime.now(datetime.UTC),
            payload=payload,
            created_entities=created_entities,
            restored_from=restored_from,
            changed_class_from=changed_class_from,
            merge=merge,
            contributors=contributors_beside(current_request_username.get())
            if op == "update" and merge is None
            else (),
        )
    )


async def delete_document(
    cls: type[Document],
    id: UUID,
    acknowledge_citations: Acknowledgement | bool = None,
    expected_version: int | None = None,
) -> None:
    """Delete a head document (it is flagged, not removed). A document that is nested
    in another cannot be deleted, nor one that a published document cites (`PanglossCitedError`), unless an admin
    overrides that (`acknowledge_citations="removals"`). With `expected_version`, only if that is its version now
    (`PanglossVersionConflictError`), as an update."""
    with acknowledging(acknowledge_citations):
        result = await soft_delete_node(cls, id, expected_version)
    if result.id is not None:
        announce("delete", cls, result.id, result.version)


async def delete_entity(
    cls: type[Entity], id: UUID | AnyHttpUrl, expected_version: int | None = None
) -> None:
    """Delete an entity that nothing refers to (it is flagged, not removed).

    If something does, it is not deleted, but marked for deletion
    (`meta.marked_for_deletion`), and a `PanglossEntityInUseError` is raised. With `expected_version`, only if that
    is its version now (`PanglossVersionConflictError`, and nothing marked)."""
    result = await soft_delete_node(cls, id, expected_version)
    if result.deleted and result.id is not None:
        announce("delete", cls, result.id, result.version)
        for model in result.marked:
            hooks.emit_work_marked(model)
    if not result.deleted:
        raise PanglossEntityInUseError(
            f"{cls.__name__} {id} is referred to by {result.reference_count} "
            f"object{'s' if result.reference_count != 1 else ''}, so cannot be "
            "deleted. It has been marked for deletion",
            entity_id=id,
            referenced_by=result.referenced_by,
        )


@write_transaction
async def undelete_node(
    tx: Transaction,
    cls: type[Document | Entity],
    id: UUID | AnyHttpUrl,
    expected_version: int | None = None,
) -> tuple[UUID, int]:
    node_id, version = await undelete(tx, cls, id, expected_version)
    await pending.mark_written(tx, cls, node_id)
    await hooks.run_in_write(tx, "undelete", cls, node_id)
    return node_id, version


async def undelete_document(
    cls: type[Document], id: UUID, expected_version: int | None = None
) -> None:
    """Restore a deleted head document. `PanglossNotDeletedError` is raised if it has
    not been deleted; `PanglossVersionConflictError` if `expected_version` is given and is not its version."""
    node_id, version = await undelete_node(cls, id, expected_version)
    announce("undelete", cls, node_id, version)


async def undelete_entity(
    cls: type[Entity], id: UUID | AnyHttpUrl, expected_version: int | None = None
) -> None:
    """Restore a deleted entity (by id or URL). `PanglossNotDeletedError` is raised if
    it has not been deleted; `PanglossVersionConflictError` if `expected_version` is given and is not its version."""
    node_id, version = await undelete_node(cls, id, expected_version)
    announce("undelete", cls, node_id, version)


@write_transaction
async def write_head_node(
    tx: Transaction,
    db_instance: _DocumentCreateDBBase,
    instructions: Mapping[str, str] | None = None,
) -> tuple[tuple[Any, ...], StoredState]:
    """Write a new head node. Gives the entities that the write made as well (named in
    the document, and not there before), and what it stored of whether the head is published (`StoredState`).
    `instructions`: what the create said (checked), for the marks of pending work (`hooks.instructed_work`)"""

    await _check_writer(tx)
    return await _write_new_head(tx, db_instance, instructions)


async def _check_writer(tx: Transaction) -> None:
    """What a write checks first, in its transaction: the user it is made as, and those it names as the creators
    (the create's, and `checked_create`'s)"""
    await check_user_exists(tx)
    await check_creators_exist(tx)


async def _check_new_head(
    tx: Transaction, db_instance: _DocumentCreateDBBase
) -> tuple[WritePlan, dict[EntityOnReferenceKey, ExistingEntity]]:
    """The plan of a new head, and the checks made of it before anything is written (the create's, and
    `checked_create`'s): reads only. Gives the plan and the entities it names to be made that exist"""
    plan = plan_create(db_instance)
    if has_computed():
        computed.give_bases(
            plan, get_node_fields_as_writable_dict(db_instance, is_head_node=True)
        )
    existing = await checked_plan(tx, plan)
    # (what it cites outside itself, checked before anything is written: see `citations.check_before`)
    await citations.check_before(tx, db_instance, _own_ids(plan, existing))
    return plan, existing


def _own_ids(
    plan: WritePlan, existing: dict[EntityOnReferenceKey, ExistingEntity]
) -> set[str]:
    """The ids of the nodes a write plan writes: the head's own parts, which a citation in it may name"""
    return {plan.head.id} | {
        relation.target.id
        for _, relation, _ in plan.walk(existing)
        if isinstance(relation.target, PlannedNode)
    }


async def _write_new_head(
    tx: Transaction,
    db_instance: _DocumentCreateDBBase,
    instructions: Mapping[str, str] | None = None,
) -> tuple[tuple[Any, ...], StoredState]:
    plan, existing = await _check_new_head(tx, db_instance)

    # (the time of its record of creation, chosen here so that what `save()` gives says what a read will)
    created_when = datetime.datetime.now(datetime.UTC)
    await run_statements(tx, render(plan, existing, created_when))
    await citations.record(tx, db_instance)
    await citations.check_bases(tx, db_instance)
    created = plan.created_entities(existing)
    # (a create is asked what its instructions say, `{}` if none)
    await pending.mark_written(
        tx, db_instance._owner, db_instance.id, created, instructions=instructions or {}
    )
    await hooks.run_in_write(tx, "create", db_instance._owner, db_instance.id)
    # (what the plan put on the head is what was written: `published` and the review status an app asked for,
    # `hooks.properties_for_new_head`; no read is needed)
    stored = StoredState.of(plan.head.properties)
    return created, dataclasses.replace(stored, created_when=created_when)


@write_transaction
async def write_head_nodes(
    tx: Transaction,
    db_instances: list[_DocumentCreateDBBase],
    instructions: Mapping[str, str] | None = None,
) -> list[tuple[tuple[Any, ...], StoredState]]:
    """Write new head nodes in one transaction, in order: each is checked against what is written before it, so a later
    one may refer to an earlier. Gives what `write_head_node` gives, for each. `instructions`: as `write_head_node`'s,
    for each. A refusal of one says which (`item_index`, as `create_heads` says of a `@before_create`'s)"""
    await _check_writer(tx)
    written = []
    for index, db_instance in enumerate(db_instances):
        with _about_item(index):
            written.append(await _write_new_head(tx, db_instance, instructions))
    return written


async def checked_plan(
    tx: Transaction, plan: WritePlan
) -> dict[EntityOnReferenceKey, ExistingEntity]:
    """Check that a write can be made, before anything is written: the entities it names to be made are the ones there are,
    if they exist; what it refers to exists; no id or URL it gives is taken. Gives the entities it names to be made that
    exist (the query is different for them)"""
    existing: dict[EntityOnReferenceKey, ExistingEntity] = {}
    if plan.entities_on_reference:
        existing = await find_existing_entities(tx, plan.entities_on_reference)
        check_entities_on_reference(plan.entities_on_reference, existing)
    await check_references_exist(tx, plan, existing)
    await check_ids_available(tx, plan, existing)
    await check_urls_available(tx, plan, existing)
    return existing


# How many times a write is tried, if it loses a race to write the same id or URL
WRITE_ATTEMPTS = 3


async def write_with_retries(write, *args):
    """Run a write, again if it breaks a uniqueness constraint when it commits.

    That is an id or URL that another write used at the same moment, after this one
    had checked that it was free. Running it again checks again: if the other write
    made an entity that this one also writes, this one now finds it and uses it; if
    it is something that cannot be shared, it is a conflict."""
    for attempt in range(1, WRITE_ATTEMPTS + 1):
        try:
            return await write(*args)
        except PanglossConflictError:
            # (on a database that reads what is committed, a conflict found by a check may be a race that was lost:
            # run again, and it is found as what it is. See `Dialect.retry_on_check_conflict`)
            if not dialect().retry_on_check_conflict or attempt == WRITE_ATTEMPTS:
                raise
        except Exception as error:
            if not dialect().is_unique_violation(error):
                raise
            if attempt == WRITE_ATTEMPTS:
                raise PanglossConflictError(
                    "An id or URL in this write was used by other writes at the "
                    "same time"
                ) from error


@read_transaction
async def read_labels(tx: Transaction, ids: list[str]) -> dict[str, str]:
    """The labels of the items with these ids (for `fill_labels`: what a label template names by reference)"""
    result = await tx.run(
        """
        UNWIND $ids AS id
        MATCH (node:PGIndexableNode {id: id})
        RETURN node.id AS id, node.label AS label
        """,
        ids=ids,
    )
    return {
        record["id"]: record["label"]
        async for record in result
        if isinstance(record["label"], str)
    }


def to_db_model(instance: Any) -> Any:
    """The model that is written (`CreateDB`, `UpdateDB`), made from what was given. A `@create_validator` or
    `@update_validator` of a class that raises refuses the write: said as `PanglossWriteRefused` (a 422 over the
    API), with where in the document what it refused is, not as the error of a model the caller never made"""
    try:
        return instance._to_db_model()
    except ValidationError as error:
        first = error.errors()[0]
        # (the path in the document: without the names of the models a union was read as)
        path = tuple(
            part
            for part in first["loc"]
            if not isinstance(part, str)
            or not ("[" in part or part.endswith(("CreateDB", "UpdateDB")))
        )
        message = str(first["msg"]).removeprefix("Value error, ")
        refused = PanglossWriteRefused(message)
        refused.path = path
        raise refused from error


async def _get_head_view(cls: type[Document | Entity], id: UUID):
    if cls.__metatype__ == "Entity":
        return await get_entity(cast(type[Entity], cls), id)
    return await get_document(cast(type[Document], cls), id)


async def _prepare_create(
    instance: _DocumentCreateBase, creators: Sequence[Creator] | None
) -> _DocumentCreateDBBase:
    """What a create does before its transaction (the create's, and `checked_create`'s): the model for the database,
    made as `creators`, with its labels, after the `@before_create`s of the classes in it"""
    # (a citation of something that cannot itself be cited becomes citations of what it rests on)
    await citations.resolve(instance)
    with writing_as(creators):
        db_instance: _DocumentCreateDBBase = cast(
            _DocumentCreateDBBase, to_db_model(instance)
        )
    # (implementation_docs/label-templates.md: before the checks, which may read the labels)
    await fill_labels(db_instance, read_labels)
    await check_before_create(db_instance)
    return db_instance


@contextlib.contextmanager
def _asking(
    published: bool | None,
    review_status: str | None,
    creators: Sequence[Creator] | None,
    review_assigned_to: str | None,
) -> Generator[None]:
    """What the transaction of a create runs under: the review status and the reviewer asked for, and the creators
    (read by the plan, `hooks.properties_for_new_head`, and the checks)"""
    with (
        hooks.requesting_review_status(
            hooks.review_status_asked(published, review_status)
        ),
        writing_as(creators),
        hooks.requesting_review_assignee(review_assigned_to),
    ):
        yield


def _created_meta(
    creators: Sequence[Creator] | None, state: StoredState
) -> _DocumentReferenceViewAPIMeta:
    """The `meta` of the reference view a create gives (the rule: implementation_docs/models.md, "What a reference's
    `meta` holds"): a head, made by those it names or the user of the write, at the time of the save (the server's
    clock: the time of the record of its creation, `state.created_when`, as a read gives it); never updated; published
    or not, and its review status, as the write stored them (`state`)"""
    return _DocumentReferenceViewAPIMeta(
        is_head_node=True,
        created_by=creators or current_request_username.get(),
        uploaded_by=current_request_username.get() if creators else None,
        created_when=state.created_when or datetime.datetime.now(datetime.UTC),
        published=state.published,
        review_status=state.review_status,
    )


async def create_head_node(
    instance: _DocumentCreateBase,
    detail: bool = False,
    published: bool | None = None,
    review_status: str | None = None,
    created_by: Iterable[str] | str | None = None,
    toolchain: ToolchainRun | str | None = None,
    review_assigned_to: str | None = None,
    instructions: Mapping[str, Any] | None = None,
):
    """Create a Document or Entity. Returns its `ReferenceView`, or, if `detail`, its
    `HeadView`.

    `instructions`: what this write says about the work that follows it, by the names the installed apps declare
    (`hooks.declare_write_instruction`; `{"suggest": False}`); checked before anything is written
    (`PanglossInstructionError`), and read by `hooks.instructed_work` where the head is marked pending.

    `created_by` (usernames) and `toolchain` (a `ToolchainRun`, or the name of one): those the item is recorded as
    made by, instead of the user of the write, who is recorded as having uploaded it (`pangloss_models.creators`).
    Each must be a user, the toolchain one of kind `toolchain`. (Over the API only an admin may.)

    `review_assigned_to`: with `pangloss-review`, the user who is to review the new document.

    With `pangloss-review`, a new document of a reviewed class is `unchecked` (not published) unless
    `published=True` (it is `checked`) or a `review_status` is given."""
    # (what the call names, or what is asked around it: `writing_as`, as the API does. Known while the model for the
    # database is made: a validator of a class may say who wrote a part, as the library's `Identification` does)
    said = hooks.checked_instructions(instructions)
    creators = creators_asked(created_by, toolchain) or requested_creators.get()
    db_instance = await _prepare_create(instance, creators)
    with _asking(published, review_status, creators, review_assigned_to):
        created_entities, state = await write_with_retries(
            write_head_node, db_instance, said
        )

    owner = cast(type[Document | Entity], instance._owner)
    announce("create", owner, db_instance.id, 1, db_instance, created_entities)
    if detail:
        return await _get_head_view(owner, db_instance.id)
    return owner.ReferenceView(
        **db_instance.model_dump(), meta=_created_meta(creators, state)
    )


async def checked_create(
    instance: _DocumentCreateBase,
    *,
    created_by: Iterable[str] | str | None = None,
    toolchain: ToolchainRun | str | None = None,
    published: bool | None = None,
    review_status: str | None = None,
    review_assigned_to: str | None = None,
    instructions: Mapping[str, Any] | None = None,
) -> tuple[
    _DocumentCreateDBBase, WritePlan, dict[EntityOnReferenceKey, ExistingEntity]
]:
    """What a create (`instance.save(...)`, with these options) does before it writes, and nothing after: the model
    for the database, its plan, and the entities it names to be made that exist. Raises what the create would raise, by
    the same code. Nothing is written, nothing is announced, nothing is marked: for a package that must refuse a
    payload as a write would, and then works from its plan.

    It runs what the create runs before its statements, in the same order: the check of the `instructions`
    (`hooks.checked_instructions`), the refusal of a document that cannot be
    made on its own; `citations.resolve`, which replaces in `instance` itself (as the create does) a citation of
    what cannot be cited by one of what that rests on; the model for the database, as the creators; its templated
    labels (read in a read transaction of their own, as the create reads them); the `@before_create`s of the
    classes in it, which are the project's code and may read the database (one that wrote would write here as it
    does before a create); then, in one read transaction, the migration lock, the user and the creators, the plan
    (with what the apps put on a new head, `hooks.properties_for_new_head`, as these options ask), and its checks
    (`checked_plan`, `citations.check_before`).

    What a create checks only after it has written is not checked: a citation of a part of the document itself
    (`citations.record`), the cited bases it is given (`citations.check_bases`), what the apps run in the
    transaction of the write (`hooks.in_write`: `pangloss-derived` refuses there a derived document made by anyone
    but its worker), and a uniqueness constraint broken by another write at the same moment"""
    from pangloss_models.model_bases.document import refuse_unless_created_directly

    hooks.checked_instructions(instructions)
    # (as `Document.Create.save` refuses before it calls the create)
    refuse_unless_created_directly(instance._owner)
    creators = creators_asked(created_by, toolchain) or requested_creators.get()
    db_instance = await _prepare_create(instance, creators)
    with _asking(published, review_status, creators, review_assigned_to):
        plan, existing = await _checked_new_head(db_instance)
    return db_instance, plan, existing


@read_transaction
async def _checked_new_head(
    tx: Transaction, db_instance: _DocumentCreateDBBase
) -> tuple[WritePlan, dict[EntityOnReferenceKey, ExistingEntity]]:
    """(`checked_create`) the checks of the transaction of a create, in a read transaction"""
    # (a write is refused while a migration runs, before anything else: `Database.run_write`)
    if not current().bulk_loading:
        await refuse_while_migrating(tx)
    await _check_writer(tx)
    return await _check_new_head(tx, db_instance)


@contextlib.contextmanager
def _about_item(index: int):
    """A refusal of one of the heads of `create_heads` says which (`item_index`, in the order given)"""
    try:
        yield
    except PanglossWriteError as error:
        error.item_index = index  # type: ignore[attr-defined]
        raise


async def create_heads(
    *instances: Any,
    detail: bool = False,
    published: bool | None = None,
    review_status: str | None = None,
    created_by: Iterable[str] | str | None = None,
    toolchain: ToolchainRun | str | None = None,
    review_assigned_to: str | None = None,
    instructions: Mapping[str, Any] | None = None,
) -> list[Any]:
    """Create several Documents and Entities in one transaction (`pangloss_models.create_heads`): all of them, or none.
    Each is a `Create`, or the `CreateDB` it makes (so that a later one can refer to it by its id, which the `CreateDB`
    has). They are written in the order given, and a later one may refer to an earlier one; the labels of the earlier
    ones are known to the label templates of the later ones. Each `@before_create` is run before anything is written,
    so one that reads the database does not see the others. Gives the `ReferenceView` of each, or, if `detail`, its
    `HeadView`. The options are those of `create_head_node`, for all of them (`instructions` too: asked for each head)"""
    from pangloss_models.model_bases.base_models import _CreateDBBase
    from pangloss_models.model_bases.document import refuse_unless_created_directly

    said = hooks.checked_instructions(instructions)
    if not instances:
        return []
    creators = creators_asked(created_by, toolchain) or requested_creators.get()
    db_instances: list[_DocumentCreateDBBase] = []
    with writing_as(creators):
        for instance in instances:
            refuse_unless_created_directly(instance._owner)
            db_instances.append(
                cast(
                    _DocumentCreateDBBase,
                    instance
                    if isinstance(instance, _CreateDBBase)
                    else to_db_model(instance),
                )
            )

    # (the labels of what is made before: not in the database yet when the templates are worked out)
    known: dict[str, str] = {}

    async def labels(ids: list[str]) -> dict[str, str]:
        found = {i: known[i] for i in ids if i in known}
        rest = [i for i in ids if i not in known]
        return {**found, **(await read_labels(rest) if rest else {})}

    for index, db_instance in enumerate(db_instances):
        with _about_item(index):
            await fill_labels(db_instance, labels)
        if isinstance(getattr(db_instance, "label", None), str):
            known[str(db_instance.id)] = db_instance.label
    # (a check of what a citation names among them reads the class each is made as: `citations.made_together`)
    with writing_together(db_instances):
        for index, db_instance in enumerate(db_instances):
            with _about_item(index):
                await check_before_create(db_instance)

    with (
        hooks.requesting_review_status(
            hooks.review_status_asked(published, review_status)
        ),
        writing_as(creators),
        hooks.requesting_review_assignee(review_assigned_to),
    ):
        created = await write_with_retries(write_head_nodes, db_instances, said)

    made = []
    for db_instance, (entities, _) in zip(db_instances, created, strict=True):
        owner = cast(type[Document | Entity], db_instance._owner)
        announce("create", owner, db_instance.id, 1, db_instance, entities)
    for db_instance, (_, state) in zip(db_instances, created, strict=True):
        owner = cast(type[Document | Entity], db_instance._owner)
        if detail:
            made.append(await _get_head_view(owner, db_instance.id))
        else:
            made.append(
                owner.ReferenceView(
                    **db_instance.model_dump(), meta=_created_meta(creators, state)
                )
            )
    return made


type Referrers = set[tuple[str, str, str]]


async def referrers(tx: Transaction, cls: type[Entity], id: UUID) -> Referrers:
    """What refers to an entity, read as being of `cls`: (the name of the relation, the type and id of what holds it)"""
    incoming, _ = await fetch_incoming_relations(tx, cls, id)
    return {
        (name, str(item["type"]), str(item["id"]))
        for name, items in incoming.items()
        for item in items
    }


async def check_class_change(
    tx: Transaction, db_instance: _DocumentUpdateDBBase | _EntityUpdateDBBase, old: type
) -> Referrers:
    """That the head is an entity, or a document, of exactly the class `old`, which it is to be changed from. Gives
    what refers to it (an entity; a document is not referred to, and what cites it is checked after the write:
    `citations.check_class_held`)"""
    new = db_instance._owner
    kinds = {getattr(old, "__metatype__", None), new.__metatype__}
    if kinds not in ({"Entity"}, {"Document"}):
        raise PanglossClassChangeError(
            f"An entity becomes an entity of another class, and a document a document: not a {old.__name__} a "
            f"{new.__name__}"
        )
    result = await tx.run(
        "MATCH (head:HeadNode {id: $id}) RETURN head.type AS type",
        id=str(db_instance.id),
    )
    found = await result.value()
    if not found:
        raise PanglossNotFoundError(
            f"There is no {old.__name__} with id {db_instance.id}"
        )
    if found[0] != old.__name__:
        raise PanglossClassChangeError(
            f"{db_instance.id} is a {found[0]}, not a {old.__name__}, so its class cannot be changed from "
            f"{old.__name__}"
        )
    if new.__metatype__ != "Entity":
        return set()
    return await referrers(tx, cast(type[Entity], old), db_instance.id)


async def check_references_kept(
    tx: Transaction, db_instance: _EntityUpdateDBBase, before: Referrers
) -> None:
    """After a change of class, in its transaction: that everything that referred to the entity still does, read as
    the new class (a relation that cannot hold it is not read). Raises, so that nothing is changed, if not"""
    new = cast(type[Entity], db_instance._owner)
    lost = before - await referrers(tx, new, db_instance.id)
    if lost:
        which = ", ".join(
            f"{type_name} {id} ({name})" for name, type_name, id in sorted(lost)
        )
        raise PanglossClassChangeError(
            f"{db_instance.id} cannot become a {new.__name__}: it is referred to by a relation that cannot hold "
            f"a {new.__name__}: {which}"
        )


@write_transaction
async def replace_head_node(
    tx: Transaction,
    db_instance: _DocumentUpdateDBBase | _EntityUpdateDBBase,
    expected_version: int | None = None,
    before_write: BeforeWrite | None = None,
    changing_class_from: type | None = None,
    instructions: Mapping[str, str] | None = None,
) -> tuple[ExistingHead, tuple[Any, ...]]:
    """`replace_head_in`, in a transaction of its own"""
    return await replace_head_in(
        tx,
        db_instance,
        expected_version,
        before_write,
        changing_class_from,
        instructions=instructions,
    )


async def replace_head_in(
    tx: Transaction,
    db_instance: _DocumentUpdateDBBase | _EntityUpdateDBBase,
    expected_version: int | None = None,
    before_write: BeforeWrite | None = None,
    changing_class_from: type | None = None,
    *,
    instructions: Mapping[str, str] | None = None,
) -> tuple[ExistingHead, tuple[Any, ...]]:
    """Replace everything below a head node, and its properties, with the new
    version. All checks are made before anything is deleted, and if anything
    fails the transaction is rolled back.

    If `expected_version` is given, the update is only made if that is the version
    of the head node now. (Two updates at once are safe: both read the version, but
    both write to the head node, so the second is made to run again by the
    database, and then finds the new version.)

    `before_write` is run first, in the transaction.

    `changing_class_from`: the class of the entity now, which becomes the class of `db_instance` (see
    `update_head_node`).

    `instructions`: given (checked; `{}` if none were said) only by an update of a head (`update_head_node`), for
    `hooks.instructed_work`; `None`, its default, for every other write made with this (a merge's), which is not
    asked.

    In the transaction given: an update is `replace_head_node`; a merge of entities writes the survivor with this,
    among its other writes."""

    await check_user_exists(tx)
    # (a toolchain the update names makes it, as a user would: it may not be disabled)
    await check_creators_exist(tx, refuse_disabled=True, field="toolchain")
    await check_contributors_exist(tx)
    if before_write is not None:
        await before_write(tx)
    referred_by: Referrers = set()
    head_type = db_instance.type
    if changing_class_from is not None:
        if (
            has_computed_relations()
            and getattr(changing_class_from, "__metatype__", None) == "Entity"
        ):
            # (what the server computed to be related to it was computed of the class it was, and is no reference
            # that could keep it one: those edges go, as when it is deleted or merged, and whoever computes them is
            # left to do so again)
            await computed.drop_edges_to(tx, db_instance.id)
        referred_by = await check_class_change(tx, db_instance, changing_class_from)
        head_type = changing_class_from.__name__
    await dialect().before_replace(tx, db_instance.id)
    existing_head = await get_existing_head(tx, db_instance.id, head_type)
    if expected_version is not None and existing_head.version != expected_version:
        raise PanglossVersionConflictError(
            f"{db_instance.type} {db_instance.id} is at version "
            f"{existing_head.version}, not {expected_version}: it has been updated "
            "since it was read",
            current_version=existing_head.version,
        )
    previous_meta = await get_tree_meta(tx, db_instance.id)
    # (what cites this, and what those parts are before the write)
    cited = (
        await citations.before_change(tx, db_instance.id, head_type)
        if citations.any_citations()
        else None
    )
    cites = await citations.previous(tx, db_instance.id)
    bases = await citations.previous_bases(tx, db_instance.id)

    plan = plan_update(db_instance, previous_meta)
    # (what the server computed for the tree that is about to go, and what each node of the new one says: a node
    # that is the same one saying the same thing keeps what was computed for it. `pangloss_cypher.computed`)
    computed_before: dict[str, computed.Kept] = {}
    computed_bases: dict[str, str] = {}
    if has_computed():
        computed_bases = computed.give_bases(
            plan, get_node_fields_as_writable_dict(db_instance, is_head_node=True)
        )
        if computed_bases:
            computed_before = await computed.before_replace(tx, db_instance.id)
    existing = await checked_plan(tx, plan)
    # (what it cites outside itself, checked before anything is removed: see `citations.check_before`)
    await citations.check_before(tx, db_instance, _own_ids(plan, existing), cites)
    # (what the tree is before it goes, for a worker whose mark asks: nothing else would say what this update took
    # away. `pangloss_cypher.pending`)
    before = (
        await pending.tree_before(tx, db_instance.id)
        if pending.keeps_before(
            db_instance._owner, changing_class_from, instructions=instructions
        )
        else None
    )

    replace_query, replace_params = build_replace_head_query(
        db_instance,
        also={computed.BASIS: computed_bases[plan.head.id]}
        if plan.head.id in computed_bases
        else None,
        # (the labels of the class it was, and of every class that one could fulfil)
        remove_labels={
            *labels_for_model(changing_class_from, changing_class_from.__metatype__),
            *fulfillable_labels(changing_class_from),
        }
        if changing_class_from is not None
        else (),
    )

    # (a guard, as in `run_statements`: the head was read above, in this transaction)
    replaced = await (await tx.run(replace_query, **replace_params)).data()  # ty: ignore[invalid-argument-type]
    if not replaced:
        raise PanglossWriteError("Nothing was updated")
    # (what the update leaves of whether it is published: what `save()` says. `StoredState`)
    existing_head.written = StoredState.of(replaced[0])

    # (the URLs of an entity are nodes it does not own, so they are replaced apart)
    urls = getattr(db_instance, "urls", None)
    if urls is not None:
        await replace_urls(tx, db_instance.id, [str(url) for url in urls])

    await run_statements(tx, render(plan, existing))
    if computed_before:
        await computed.carry_over(tx, computed_before, computed_bases)
    await citations.record(tx, db_instance, cites)
    await citations.check_bases(tx, db_instance, bases)
    if cited is not None:
        # (it is read again as the class it is now)
        cited.head_type = db_instance.type
    await citations.after_change(tx, cited)

    if changing_class_from is not None and db_instance._owner.__metatype__ == "Entity":
        await check_references_kept(
            tx, cast(_EntityUpdateDBBase, db_instance), referred_by
        )
    elif changing_class_from is not None:
        await citations.check_class_held(tx, db_instance.id, db_instance._owner)

    created = plan.created_entities(existing)
    await pending.mark_written(
        tx,
        db_instance._owner,
        db_instance.id,
        created,
        before=before,
        instructions=instructions,
    )
    if changing_class_from is not None:
        # (`instructed_work` is asked for the class it becomes alone: one answer for each kind of the one head)
        # (what the installed apps worked out from it as the class it was is worked out again)
        await pending.mark_written(
            tx, changing_class_from, db_instance.id, before=before
        )
    await hooks.run_in_write(
        tx, "update", db_instance._owner, db_instance.id, changing_class_from
    )
    if changing_class_from is not None and hooks.in_write:
        # (an app may put right whether it is published for the class it becomes, in `in_write`: review does)
        existing_head.written = await _head_state(tx, db_instance.id)
    return existing_head, created


async def _head_state(tx: Transaction, id: Any) -> StoredState:
    """Whether a head is published, and its review status, as it is now in the transaction"""
    result = await tx.run(
        f"""
        MATCH (head:HeadNode {{id: $id}})
        RETURN {fragments.published("head")} AS published, head.review_status AS review_status
        """,
        id=str(id),
    )
    rows = await result.data()
    return StoredState.of(rows[0] if rows else {})


async def update_head_node(
    instance: _DocumentUpdateBase | _EntityUpdateBase,
    detail: bool = False,
    expected_version: int | None = None,
    restored_from: int | None = None,
    published: bool | None = None,
    review_status: str | None = None,
    before_write: BeforeWrite | None = None,
    changing_class_from: type | None = None,
    acknowledge_citations: Acknowledgement | bool = None,
    instructions: Mapping[str, Any] | None = None,
    toolchain: ToolchainRun | str | None = None,
):
    """Replace a Document or Entity (and, for a Document, everything nested in it)
    with the given version.

    `toolchain` (a `ToolchainRun`, or the name of one; or a toolchain named by `creators.writing_as` around the
    call): the update is recorded as made by it (`meta.updated_by`, the version history keeps, the user of the write
    event), and the user of the write as having uploaded it (`uploaded_by` on the record of the update). It must be
    a user of kind `toolchain` that is not disabled, or the update is refused (`PanglossWriteRefused`). What the update
    makes is made by it, as in a create that names it. (Over the API only an admin may.)

    `acknowledge_citations`: a change to a part that other documents cite (`Cites[...]`) is refused
    (`PanglossCitedError`) unless this is given; with it the write goes ahead and each citation is marked
    `changed_since_cited`. `"removals"` is an admin's override, which lets a cited part be removed as well.

    With `pangloss-review`, an update leaves the review state as it is unless `published` (`True` is `checked`,
    `False` is `unchecked`) or `review_status` is given.

    `instructions`: as for a create (`create_head_node`): checked before anything is written, and read by
    `hooks.instructed_work`; asked with `{}` when none are said (a restore says none).

    `restored_from` is only for what listens to writes (history): that this update puts
    back that earlier version.

    `expected_version` is the `meta.version` that the new version was made from:
    if someone has updated it since, `PanglossVersionConflictError` is raised and
    nothing is written. Without it, the update is made whatever the version.

    `before_write` is run inside the transaction, before anything is read (see `BeforeWrite`).

    `changing_class_from`: the entity is now of that class, and becomes one of this class, in place: it keeps its id,
    its URLs and what refers to it. Refused (`PanglossClassChangeError`) if it is not of that class, or if something
    refers to it by a relation that cannot hold this class.

    A document (a head, not one inside another) changes class in the same way: it keeps its id, its history, whether
    it is published and what cites it; everything in it is written again, as in any update. The change is one to what
    is cited, as any other (`acknowledge_citations`), and it is refused if a citation of the document is in a field
    that cannot hold this class."""
    said = hooks.checked_instructions(instructions)
    # (as a create takes its creators: what the call names, or what is asked around it. Known while the model for the
    # database is made: the library's suggestion says which toolchain made it)
    creators = creators_asked(None, toolchain) or requested_creators.get()
    with writing_as(creators):
        await citations.resolve(instance)
        db_instance = cast(
            _DocumentUpdateDBBase | _EntityUpdateDBBase, to_db_model(instance)
        )
        await fill_labels(db_instance, read_labels)
        # (as it is now: read before the write's transaction; one made meanwhile is refused by `expected_version`)
        await check_before_update(
            db_instance,
            lambda: _get_head_view(
                changing_class_from or cast(type[Document | Entity], instance._owner),
                db_instance.id,
            ),
        )
        with (
            hooks.requesting_review_status(
                hooks.review_status_asked(published, review_status)
            ),
            acknowledging(acknowledge_citations),
        ):
            existing_head, created_entities = await write_with_retries(
                replace_head_node,
                db_instance,
                expected_version,
                before_write,
                changing_class_from,
                said,
            )
        made_by = update_made_by(current_request_username.get()).username

    owner = cast(type[Document | Entity], instance._owner)
    written = existing_head.written or StoredState()
    announce(
        "update",
        owner,
        db_instance.id,
        existing_head.version + 1,
        db_instance,
        created_entities,
        restored_from,
        changing_class_from,
        user=made_by,
    )
    if detail:
        return await _get_head_view(owner, db_instance.id)
    return owner.ReferenceView(
        **db_instance.model_dump(),
        meta=_DocumentReferenceViewAPIMeta(
            is_head_node=True,
            created_by=existing_head.created_by,
            uploaded_by=existing_head.uploaded_by,
            created_when=existing_head.created_when,
            published=written.published,
            review_status=written.review_status,
            updated_by=made_by,
            updated_with=list(contributors_beside(current_request_username.get())),
            updated_when=datetime.datetime.now(datetime.UTC),
        ),
    )


# ---------------------------------------------------------------------------
# Users (see `pangloss_users.service`)
# ---------------------------------------------------------------------------


@write_transaction
async def create_user_in_db(tx: Transaction, user: UserInDB) -> None:
    await users.create_user(tx, user)


@read_transaction
async def get_user_in_db(tx: Transaction, username: str) -> UserInDB | None:
    return await users.get_user(tx, username)


@read_transaction
async def get_user_in_db_by_email(tx: Transaction, email: str) -> UserInDB | None:
    return await users.get_user_by_email(tx, email)


@read_transaction
async def list_users_in_db(tx: Transaction) -> list[UserInDB]:
    return await users.list_users(tx)


@read_transaction
async def list_user_items_in_db(
    tx: Transaction, username: str, page: int, page_size: int
) -> dict[str, Any]:
    return await users.list_user_items(
        tx, username, page, page_size, unpublished_visible()
    )


@write_transaction
async def update_user_in_db(
    tx: Transaction, username: str, changes: dict[str, Any]
) -> UserInDB:
    return await users.update_user(tx, username, changes)


@write_transaction
async def revoke_session_in_db(
    tx: Transaction, jti: str, expires: datetime.datetime
) -> None:
    await users.revoke_session(tx, jti, expires)


@read_transaction
async def is_session_revoked_in_db(tx: Transaction, jti: str) -> bool:
    return await users.is_session_revoked(tx, jti)


@write_transaction
async def create_access_token_in_db(tx: Transaction, record: AccessTokenRecord) -> None:
    await users.create_access_token(tx, record)


@read_transaction
async def get_access_token_in_db_by_hash(
    tx: Transaction, token_hash: str
) -> AccessTokenRecord | None:
    return await users.get_access_token_by_hash(tx, token_hash)


@read_transaction
async def list_access_tokens_in_db(
    tx: Transaction, username: str
) -> list[AccessTokenRecord]:
    return await users.list_access_tokens(tx, username)


@write_transaction
async def delete_access_token_in_db(tx: Transaction, username: str, id: str) -> bool:
    return await users.delete_access_token(tx, username, id)


@write_transaction
async def touch_access_token_in_db(
    tx: Transaction, id: str, when: datetime.datetime
) -> None:
    await users.touch_access_token(tx, id, when)


# Review (`pangloss-review`)


@read_transaction
async def get_review_state_in_db(tx: Transaction, id: UUID) -> dict[str, Any] | None:
    return await review.get_review_state(tx, id)


@write_transaction
async def _set_review_status(
    tx: Transaction, id: UUID, status: str, published: bool, user: str
) -> dict[str, Any] | None:
    return await review.set_review_status(tx, id, status, published, user)


def _tell_work_marked(type_name: str | None) -> None:
    model = ModelRegistry._model_dict.get(type_name) if type_name else None
    if model is not None:
        hooks.emit_work_marked(model)


async def set_review_status_in_db(
    id: UUID, status: str, published: bool, user: str
) -> dict[str, Any] | None:
    """Set the review status of a document. The head is marked with the work that follows a write of it (in the
    transaction), and what listens for marked work is told (after it)"""
    changed = await _set_review_status(id, status, published, user)
    if changed:
        _tell_work_marked(changed.get("type"))
    return changed


@write_transaction
async def _set_published(
    tx: Transaction, cls: type[Document], id: UUID, published: bool
) -> bool:
    return await review.set_published(tx, cls.__name__, id, published)


async def set_published_in_db(cls: type[Document], id: UUID, published: bool) -> bool:
    """Set whether a document is published, without a review status (`review.set_published`): for a class that is
    not reviewed. Gives whether anything changed"""
    changed = await _set_published(cls, id, published)
    if changed:
        hooks.emit_work_marked(cls)
    return changed


@write_transaction
async def add_review_comment_in_db(
    tx: Transaction, id: UUID, username: str, text: str, target_id: UUID | None
) -> dict[str, Any] | str | None:
    return await review.add_review_comment(tx, id, username, text, target_id)


@read_transaction
async def list_review_comments_in_db(
    tx: Transaction, id: UUID, include_resolved: bool
) -> list[dict[str, Any]]:
    return await review.list_review_comments(tx, id, include_resolved)


@write_transaction
async def resolve_review_comment_in_db(
    tx: Transaction, id: UUID, comment_id: UUID, user: str
) -> dict[str, Any] | None:
    return await review.resolve_review_comment(tx, id, comment_id, user)


@read_transaction
async def review_queue_in_db(
    tx: Transaction,
    statuses: list[str],
    type: str | None,
    page: int,
    page_size: int,
    assigned_to: str | None = None,
    words: list[str] | None = None,
    commented: bool = False,
) -> dict[str, Any]:
    return await review.review_queue(
        tx, statuses, type, page, page_size, assigned_to, words, commented
    )


@write_transaction
async def assign_review_in_db(
    tx: Transaction, id: UUID, assignee: str | None, by: str
) -> dict[str, Any] | str | None:
    return await review.assign_review(tx, id, assignee, by)
