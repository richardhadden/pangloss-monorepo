"""Whether a process that runs beside the database still has its models: the check that background work asks.

The API server makes one `SameMigrations` when it starts (`pangloss_api.migration_watch.MigrationWatch.same`) and
sets it here (`server_migrations`) around starting its background tasks, which copy it with their context. The
background workers of marks (`pangloss_cypher.worker_loop`) and Zotero's watch (`pangloss_zotero.watch`) ask
`project_check()`, which gives that one in a server: a task the server starts again after a migration compares with
the migrations applied, and the migration files there were, when the server started, so it does not take the
migrated database as its own start and write with old models. Outside a server (a worker run from the command line)
a check is made when the work starts, as before. Here, not in the API or a backend, so that both can reach it
"""

import contextvars
from typing import TYPE_CHECKING, Any, Protocol

from pangloss_models.exceptions import PanglossModelsChanged

if TYPE_CHECKING:
    # (only when asked for: a worker's module imports this, and the planner's modules need not come with it)
    from pangloss_models.migrations.startup import SameMigrations


class MigrationsCheck(Protocol):
    """What background work asks of the migrations (`SameMigrations`): `start` notes those applied now, `changed`
    says what has been migrated since"""

    async def start(self) -> None: ...

    async def changed(self) -> str | None: ...


# The server's check, started when the server started (`pangloss_api.app` sets it around starting the background
# tasks). Unset outside a server
server_migrations: contextvars.ContextVar["SameMigrations | None"] = (
    contextvars.ContextVar("server_migrations", default=None)
)


class StartedCheck:
    """A check started before the work that asks it (the server's): its `start` leaves what it noted as it is, and
    nothing has been read for this work yet, so the work looks before it writes anything"""

    def __init__(self, check: MigrationsCheck) -> None:
        self.check = check

    async def start(self) -> None:
        return None

    async def changed(self) -> str | None:
        return await self.check.changed()


def project_check(settings: Any = None) -> MigrationsCheck | None:
    """The check of the project's migrations: in a server, the server's own (`server_migrations`, already started);
    elsewhere one made now, as the server's is (`MIGRATION_CHECK`, `INSTALLED_APPS`, the storage's
    `migration_backend`, of `settings` or else the project's), to be started. None when the check is off or the
    storage has no migrations"""
    shared = server_migrations.get()
    if shared is not None:
        return StartedCheck(shared)
    from pangloss_core import get_settings, storage_of
    from pangloss_core.settings import core_setting
    from pangloss_models.migrations.startup import SameMigrations

    settings = settings if settings is not None else get_settings()
    if core_setting("MIGRATION_CHECK", settings) == "off":
        return None
    backend = storage_of(settings).migration_backend
    if backend is None:
        return None
    return SameMigrations(backend, list(settings.INSTALLED_APPS))


def models_changed(name: str, what: str) -> PanglossModelsChanged:
    """The error that stops background work whose models are not the database's any more"""
    return PanglossModelsChanged(
        f"{name}: the database has been migrated since the worker started ({what}), so its models are not the "
        "database's any more: start it again (in a server, restart the server)"
    )
