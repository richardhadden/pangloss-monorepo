"""Whether the database and the models agree with the migrations, for a server to check as it
starts (`implementation_docs/migrations.md` 3.3).

A project that has migrations promises that its database is what they say and its models are what
they come to. Three things break that: migrations not applied yet, a migration that was changed
or lost after it was applied, and models that have changed since the migrations were written. A
project with no migrations makes no promise, and is not checked.
"""

from pangloss_core import Storage
from types import ModuleType
from typing import Any

from pangloss_models.migrations.files import discover, graph_of
from pangloss_models.migrations.history import pending, problems
from pangloss_models.migrations.snapshot import build_snapshot, data_view, differences


def migration_backend_of(storage: Storage) -> ModuleType | None:
    """The `migration_backend` of a storage backend, if it has one"""
    return storage.migration_backend


def structure_of(backend: ModuleType | None) -> dict[str, Any] | None:
    """The indexes and constraints the database needs (for the snapshot), if it says"""
    return backend.structure() if hasattr(backend, "structure") else None


async def migration_problems(
    apps: list[str], backend: ModuleType, snapshot: dict[str, Any] | None = None
) -> list[str]:
    """What is wrong, as sentences (none: all is well, or the project has no migrations).
    `snapshot` is of the initialised models; it is made if it is not given."""
    if not graph_of(apps).migrations:
        return []

    applied = await backend.applied()
    graph = graph_of(apps, applied)
    applied = graph.reconcile(applied)
    found = problems(graph, applied)

    todo = pending(graph, applied)
    if todo:
        names = ", ".join(str(m) for m in todo[:5]) + (", ..." if len(todo) > 5 else "")
        found.append(
            f"{len(todo)} migrations have not been applied ({names}): run `pangloss migrate`"
        )

    if snapshot is None:
        snapshot = build_snapshot(structure_of(backend))
    state = graph.state() if not todo else None
    if state is not None and state != data_view(snapshot):
        found.append(not_what_migrations_come_to(state, snapshot))
    return found


def not_what_migrations_come_to(state: dict[str, Any], snapshot: dict[str, Any]) -> str:
    """The sentence of the start-up check when the models are not what the migrations come to (`state`): what differs,
    by model, field and key (`snapshot.differences`). If `pangloss makemigrations` finds no change of what differs, the
    key is one that `diff` does not compare and `snapshot.KEYS` does not say is not data: a fault of Pangloss"""
    lines = "\n".join(f"  - {line}" for line in differences(state, snapshot))
    return (
        "The models are not what the migrations come to: run `pangloss makemigrations`. What differs:\n"
        + lines
    )


# --- migrated since a process started ---------------------------------------------------------------------------

type Key = tuple[str, str]


def applied_of(records: dict[Key, dict[str, Any]]) -> frozenset[Key]:
    """The migrations the record (`backend.applied()`) says are applied"""
    return frozenset(
        key for key, record in records.items() if record.get("status") == "applied"
    )


def listed(keys: set[Key] | frozenset[Key]) -> str:
    names = sorted(f"{app}.{name}" for app, name in keys)
    return ", ".join(names[:5]) + (", ..." if len(names) > 5 else "")


def changed_since(
    at_start: frozenset[Key], known: frozenset[Key], now: frozenset[Key]
) -> str | None:
    """What has been migrated since a process started (`"app.0003_x applied"`, `"... taken back"`), or None: a
    migration applied that the code did not have (one among `known`, as one pending when it started, its models
    already are), or one applied when it started that no longer is"""
    new = now - at_start - known
    gone = at_start - now
    if not (new or gone):
        return None
    return " and ".join(
        part
        for part in (
            f"{listed(new)} applied" if new else "",
            f"{listed(gone)} taken back" if gone else "",
        )
        if part
    )


class SameMigrations:
    """Whether the database is still the one a process loaded its models for: the migrations applied when it
    started (`start`), and those its code has, against those applied now (`changed`: one read of the record of
    migrations). The API server's watch (`pangloss_api.migration_watch`) and the background workers
    (`pangloss_cypher.worker_loop`) both ask this"""

    def __init__(self, backend: ModuleType, apps: list[str]) -> None:
        self.backend = backend
        self.known: frozenset[Key] = frozenset(
            migration.key for app in apps for migration in discover(app)
        )
        self.at_start: frozenset[Key] = frozenset()

    async def start(self) -> None:
        self.at_start = applied_of(await self.backend.applied())

    async def changed(self) -> str | None:
        """What has been migrated since `start` (see `changed_since`), or None"""
        return changed_since(
            self.at_start, self.known, applied_of(await self.backend.applied())
        )
