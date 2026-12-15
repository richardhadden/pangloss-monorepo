"""Matches criteria for Pangloss (an app: `INSTALLED_APPS += ["pangloss_criteria"]`): someone a source describes and
does not name, stored as a search and linked to everyone it fits. implementation_docs/matches-criteria.md"""

from typing import Any

from pangloss_models import ModelRegistry, hooks

lazy from pangloss_criteria.access import (
    BrokenDescription,
    BrokenPage,
    Candidate,
    CandidatesPage,
    Mention,
    MentionsPage,
    Preview,
    Reference,
    Resolved,
    ShareFailed,
    SharedDescription,
    SharedListed,
    SharedPage,
    ShareResult,
    Similar,
    broken,
    candidates,
    preview,
    resolve,
    settled,
    share,
    shared,
    shared_mentions,
    similar,
)
lazy from pangloss_criteria.evaluate import Evaluation, evaluate
lazy from pangloss_criteria.maintenance import CriteriaWorkerBusy, Rebuilt, rebuild
lazy from pangloss_criteria.meta import CriteriaMeta, NoCriteria
lazy from pangloss_criteria.migrating import rewrite
lazy from pangloss_criteria.models import Description, MatchesCriteria
lazy from pangloss_criteria.pattern import (
    SearchPattern,
    check_stored,
    combined,
    resolve_merged,
)
lazy from pangloss_criteria.worker import idle, run_pending

__all__ = [
    "BrokenDescription",
    "BrokenPage",
    "Candidate",
    "CandidatesPage",
    "CriteriaMeta",
    "CriteriaWorkerBusy",
    "Description",
    "Evaluation",
    "MatchesCriteria",
    "Mention",
    "MentionsPage",
    "NoCriteria",
    "Preview",
    "Rebuilt",
    "Reference",
    "Resolved",
    "SearchPattern",
    "ShareFailed",
    "ShareResult",
    "SharedDescription",
    "SharedListed",
    "SharedPage",
    "Similar",
    "broken",
    "candidates",
    "check_stored",
    "combined",
    "evaluate",
    "idle",
    "preview",
    "rebuild",
    "requires",
    "resolve",
    "resolve_merged",
    "rewrite",
    "run_pending",
    "settled",
    "share",
    "shared",
    "shared_mentions",
    "similar",
]

# (the worker reads the descriptions of the heads it claims with Cypher of its own, and claims them from the kit's
# queue: checked at start-up, see `pangloss_core.storage.check_requirements`)
requires = {"cypher"}


def pending_work_of(model: type) -> list[str]:
    """(`hooks.pending_work`) a write of a head that can hold a description, or that the criteria of one could
    reach, leaves work for the worker"""
    from pangloss_criteria import holders

    return holders.pending_work_of(model)


def wake_worker(event: hooks.WriteEvent) -> None:
    """(`hooks.after_write`) wake the worker of this process, if it runs; and forget what the save read of the shared
    descriptions it cites (`effective.in_write` checked it again in the write)"""
    from pangloss_criteria import effective
    from pangloss_criteria.worker import worker

    effective.forget_read(event.id)
    worker.listen(event)


async def in_write(tx: Any, op: str, model: type, id: Any) -> None:
    """(`hooks.in_write`) a write of a shared description works out again the criteria of the mentions that cite it,
    in its transaction (`effective.in_write`)"""
    if not described():
        return
    from pangloss_criteria import effective

    await effective.in_write(tx, op, model, id)


def wake_for_marked(model: type) -> None:
    """(`hooks.work_marked`) wake the worker of this process, if it runs"""
    from pangloss_criteria.worker import worker

    worker.marked(model)


def described() -> bool:
    """Whether the models have descriptions at all (the app's class is declared once its models are imported, as
    those of an installed app are): a project without them has no criteria to keep"""
    return "MatchesCriteria" in ModelRegistry.all_models()


async def rewrite_in_migration(tx: Any, step: hooks.MigrationStep) -> None:
    """(`hooks.migration_changes`) the stored criteria brought through a change of a migration, in its transaction"""
    if not described():
        return
    from pangloss_criteria import migrating

    await migrating.in_migration(tx, step)


async def check_after_migrate(migrated: hooks.Migrated) -> None:
    """(`hooks.after_migrate`) the stored criteria checked against the models, once they describe the data"""
    if not described():
        return
    from pangloss_criteria import migrating

    await migrating.after_migrate(migrated)


def forget_models() -> None:
    """(`ModelRegistry.on_reset`) what was worked out of the models is of the models before. (Only of the modules
    that are loaded: loading `holders` would load `models`, which declares the class in the registry just reset)"""
    import sys

    for name in ("pangloss_criteria.holders", "pangloss_criteria.analysis"):
        module = sys.modules.get(name)
        if module is not None:
            module.forget()


def check_no_other_description() -> None:
    """(`ModelRegistry.before_finalise`) a project's class named `Description` beside the app's shared descriptions
    would take its place by name (in the registry, the labels of the database, the API's routes and the interface),
    and the app reads and writes its descriptions by that name: refused, naming both"""
    from pangloss_models import PanglossModelError

    ours = "pangloss_criteria.models"
    named = [m for m in ModelRegistry._models if m.__name__ == "Description"]
    others = [m for m in named if m.__module__ != ours]
    if not others or len(others) == len(named):
        return
    raise PanglossModelError(
        f"{others[0].__module__}.{others[0].__qualname__} has the name of pangloss_criteria's shared descriptions "
        f"({ours}.Description): two classes cannot share a name, and the app finds its own by it. Rename the "
        "project's class (to `SourceDescription`, say)"
    )


def _install() -> None:
    # (nothing of the database is imported here: a client of the SDK imports this package with the models)
    if pending_work_of in hooks.pending_work:
        return
    ModelRegistry.before_finalise.append(check_no_other_description)
    hooks.pending_work.append(pending_work_of)
    # (the mark of an update keeps what the document named and was before it: `pangloss_cypher.pending`)
    hooks.pending_keeps_before.add("criteria")
    hooks.after_write.append(wake_worker)
    hooks.work_marked.append(wake_for_marked)
    # (a write of a shared description changes the criteria of the mentions that cite it: `effective`)
    hooks.in_write.append(in_write)
    # (what a migration does to the criteria: `pangloss_criteria.migrating`)
    hooks.migration_changes.append(rewrite_in_migration)
    hooks.after_migrate.append(check_after_migrate)
    ModelRegistry.on_reset.append(forget_models)


_install()
