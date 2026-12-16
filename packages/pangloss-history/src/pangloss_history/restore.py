"""Restoring a version: the old content is written again as a **new** version (history is never
rewritten). See implementation_docs/history.md, "Restoring".

What is done, in order, and nothing is written until the checks have passed:

1. the version must have been recorded;
2. it is upgraded to the models of now (`upgrade.py`), and what is then wrong with it (a problem that
   needs someone's decision, or content that is not a valid `Update`) stops the restore;
3. the entities it refers to must exist: ones that were deleted since are undeleted (an undeletion
   writes no content, and is harmless if the restore then fails); one that is gone is a problem;
   (an entity that was merged into another is written as that other, as in every write, and is not touched);
4. a deleted head node is undeleted, and the update is made conditional on the version it has;
5. the update is made, and told to listeners as a `restore` of the version. Its citations are written as they were
   recorded (`citations.as_recorded`): one of a document that has changed class since is not refused for naming the
   class it had, and the class now is recorded.

Incoming relations are not touched: they belong to other documents.

An entity that is part of a merge that stands cannot be put back by a restore (the problem `merged`): not the
absorbed entity at all, which would be brought back with none of its references; and not the survivor to a version
from before the merge, which would take away the fields the merge gave it and leave it the references. The merge is
undone instead (implementation_docs/entity-identity.md, risk 1).
"""

import inspect
from collections.abc import Iterator
from typing import Any
from uuid import UUID

from pangloss_models import (
    Entity,
    ModelRegistry,
    PanglossConflictError,
    PanglossMergedError,
    PanglossNotFoundError,
    PanglossServerOnly,
)

from pangloss_models.citations import as_recorded

from pangloss_history.draft import make_draft
from pangloss_history.store import HistoryStore


class PanglossRestoreError(PanglossConflictError):
    """A version cannot be restored as it is. `problems` says why, each as `{kind, message, ...}`"""

    def __init__(self, problems: list[dict[str, Any]]):
        self.problems = problems
        super().__init__("; ".join(p["message"] for p in problems))


async def called(value: Any) -> Any:
    return await value if inspect.isawaitable(value) else value


def entity_references(
    data: Any, entities: set[str], skip: UUID
) -> Iterator[tuple[str, UUID]]:
    """The `(type, id)` of each reference to an entity in a snapshot (not the head node itself)"""
    if isinstance(data, dict):
        if (
            data.get("type") in entities
            and data.get("id")
            and str(data["id"]) != str(skip)
        ):
            yield data["type"], UUID(str(data["id"]))
        for value in data.values():
            yield from entity_references(value, entities, skip)
    elif isinstance(data, list):
        for item in data:
            yield from entity_references(item, entities, skip)


async def bring_back_entities(data: Any, head_id: UUID) -> list[dict[str, Any]]:
    """Undelete the entities that the content refers to and that were deleted. Gives the
    problems: those that cannot be found at all"""
    models = ModelRegistry.all_models()
    entities = {
        name
        for name, m in models.items()
        if isinstance(m, type) and issubclass(m, Entity)
    }
    problems = []
    for type_name, id in dict.fromkeys(entity_references(data, entities, head_id)):
        model: Any = models[type_name]
        if await called(model.get(id)) is not None:
            continue
        try:
            await called(model.undelete(id))
        except PanglossMergedError as error:
            problems.append(
                {
                    "kind": "reference-missing",
                    "oldValue": {"type": type_name, "id": str(id)},
                    "message": f"{type_name} {id} was merged into {error.merged_into}, which has been deleted: "
                    "undelete that one first",
                }
            )
        except PanglossNotFoundError:
            problems.append(
                {
                    "kind": "reference-missing",
                    "oldValue": {"type": type_name, "id": str(id)},
                    "message": f"{type_name} {id} no longer exists",
                }
            )
    return problems


async def merged_problems(model: Any, id: UUID, version: int) -> list[dict[str, Any]]:
    """Why a version of an entity cannot be put back while a merge it is part of stands: it is the one absorbed, or
    the version is from before it absorbed another"""
    if not (isinstance(model, type) and issubclass(model, Entity)):
        return []
    try:
        merges = await called(model.merges(id))
    except PanglossServerOnly:
        return []
    problems = []
    for merge in merges:
        if not merge.stands:
            continue
        when = f" on {merge.when:%Y-%m-%d}" if merge.when else ""
        if merge.absorbed == id:
            message = (
                f"This {model.__name__} was merged into {merge.survivor_type} {merge.survivor}"
                f"{when}: undo the merge, and then a version of it can be put back"
            )
        elif merge.survivor_version is not None and version < merge.survivor_version:
            message = (
                f"Version {version} is from before this {model.__name__} absorbed "
                f"{merge.absorbed_label or merge.absorbed}{when} (its version {merge.survivor_version}): undo the "
                "merge, and then a version from before it can be put back"
            )
        else:
            continue
        problems.append({"kind": "merged", "message": message, "merge": str(merge.id)})
    return problems


async def restore(
    store: HistoryStore,
    model: Any,
    id: UUID,
    version: int,
    expected_version: int | None = None,
) -> int:
    """Put version `version` back as a new version. Gives the new version number.

    `expected_version` is the version that the person saw (as `If-Match`): if the head node
    has changed since, `PanglossVersionConflictError`. Without it, the version at the time is used."""
    record = store.get(id, version)
    records = store.versions(id)
    if record is None or not records or records[-1].model != model.__name__:
        raise PanglossNotFoundError(
            f"Version {version} of {model.__name__} {id} was not recorded"
        )
    if record.model != model.__name__:
        raise PanglossRestoreError(
            [
                {
                    "kind": "class-changed",
                    "message": f"Version {version} was a {record.model}, and this is a {model.__name__} now: "
                    "a version from before its class was changed cannot be put back",
                }
            ]
        )

    merged = await merged_problems(model, id, version)
    if merged:
        raise PanglossRestoreError(merged)

    draft = make_draft(record, model)
    if draft.blocking:
        raise PanglossRestoreError([p.to_dict() for p in draft.blocking])
    data = draft.data

    problems = await bring_back_entities(data, id)
    if problems:
        raise PanglossRestoreError(problems)

    update = model.Update.model_validate(data)

    if await called(model.get(id)) is None:
        # (deleted, or not there at all, which `undelete` says)
        await called(model.undelete(id))
    current = (await called(model.get(id))).meta.version
    based_on = expected_version if expected_version is not None else current

    # (its citations as they were recorded: what one cites may have changed class since, and the class now is
    # recorded, as it would have been then. `citations.as_recorded`)
    with as_recorded():
        await called(update.save(expected_version=based_on, restored_from=version))
    return based_on + 1
