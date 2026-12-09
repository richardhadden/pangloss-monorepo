"""The loop of a background worker of marks (`pending`): the search text's here, and those of `pangloss-vectors`,
`pangloss-criteria` and `pangloss-derived`.

Each worker holds a lease, drains what is pending (`drain`), and waits to be woken or for `idle` seconds. A batch that
fails is counted (`stats.failures`), the batch size halved, and it is tried again after a delay that doubles up to a
minute; the size comes back after a batch that goes through.

**While a migration runs** the database takes no writes, and taking the lease or a batch raises
`PanglossReadOnlyError`. That is no fault of the batch: the worker says so once (a warning, no traceback), counts no
failure, keeps its batch's size, waits `idle` seconds and tries again; it says so again only after a batch has gone
through. A claim that could not be given back meanwhile runs out. (`pangloss-reconcile`'s worker does the same in its
**After a migration** the worker's models may not be the database's: it loaded its classes when it started, and a
migration applied by newer code changes the data under them. So, as the API server does (`pangloss_api.migration_watch`),
the loop remembers which migrations were applied when it started, and looks again (`SameMigrations`, one read of
the record of migrations) after waiting through a migration, and before each drain if it has not looked for a second
(a migration may begin and end between two looks). If a migration is applied that its code did not have, or one it
started with is taken back, it stops with `PanglossModelsChanged`: a command (`pangloss vectors worker`) says so in
one line and fails (`pangloss_cli.main.CommandGroup`); the server stops the task and does not start it again
(`pangloss_api.background`), as it answers 503 to every request until it is restarted. With `MIGRATION_CHECK = "off"`,
or a storage with no migrations, nothing is looked at.

`stops_on`: exceptions of a batch that stop the worker (said at error, no traceback), as `pangloss-reconcile`'s
`ToolchainRefused`.
"""

import asyncio
import contextlib
import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any, Protocol

from pangloss_models import PanglossModelsChanged, PanglossReadOnlyError

# (before a drain, the loop looks whether the database has been migrated if its last look is older than this:
# seconds, as the server's watch before a write)
FRESH = 1.0


class MigrationsCheck(Protocol):
    """What the loop asks of the migrations (`pangloss_models.migrations.startup.SameMigrations`)"""

    async def start(self) -> None: ...

    async def changed(self) -> str | None: ...


def project_migrations() -> MigrationsCheck | None:
    """The check of the project's migrations, as the server's (`MIGRATION_CHECK`, `INSTALLED_APPS`, the storage's
    `migration_backend`): None when the check is off or the storage has no migrations"""
    from pangloss_core import get_settings, storage_of
    from pangloss_models.migrations.startup import SameMigrations

    settings = get_settings()
    if getattr(settings, "MIGRATION_CHECK", "error") == "off":
        return None
    backend = storage_of(settings).migration_backend
    if backend is None:
        return None
    return SameMigrations(backend, list(settings.INSTALLED_APPS))


def models_changed(name: str, what: str) -> PanglossModelsChanged:
    return PanglossModelsChanged(
        f"{name}: the database has been migrated since the worker started ({what}), so its models are not the "
        "database's any more: start it again (in a server, restart the server)"
    )


class LoopWorker(Protocol):
    """What the loop needs of a worker: its settings (`batch`, `idle`, and `paused` if it is held back), its stats
    (`failures`), its lease and `drain`"""

    settings: Any
    stats: Any

    async def take_lease(self) -> bool: ...

    async def drain(self) -> int: ...


async def keep_working(
    worker: LoopWorker,
    wake: asyncio.Event,
    *,
    name: str,
    logger: logging.Logger,
    least_batch: int = 10,
    start: Callable[[], Awaitable[object]] | None = None,
    held_back: Callable[[], int] | None = None,
    stops_on: tuple[type[Exception], ...] = (),
    migrations: Callable[[], MigrationsCheck | None] | None = None,
) -> None:
    """(A worker's `run`) take the lease, then drain, wait and take it again, until cancelled, or until the database
    is migrated under it (`PanglossModelsChanged`, raised) or a drain raises one of `stops_on` (logged, and it
    returns). `name` begins what is logged ("Vectors: a batch failed..."). `start`: done once, after the lease is
    first taken (and done again while a migration refuses it). `held_back`: a count that grows when a drain was held
    back by other work; then the next look is after `settings.paused` seconds rather than `idle`. `migrations`: what
    makes the check of the migrations (by default `project_migrations`)"""
    settings = worker.settings
    migrating = False
    check = (migrations or project_migrations)()
    if check is not None:
        await check.start()
    looked = time.monotonic()

    async def still_the_same(now: bool) -> None:
        """Raise `PanglossModelsChanged` if the database has been migrated since the worker started: looked at `now`
        (after waiting through a migration), else if the last look is older than `FRESH`"""
        nonlocal looked
        if check is None or (not now and time.monotonic() - looked < FRESH):
            return
        what = await check.changed()
        looked = time.monotonic()
        if what is not None:
            raise models_changed(name, what)

    def while_migrating(error: PanglossReadOnlyError) -> None:
        nonlocal migrating
        if not migrating:
            logger.warning("%s: the worker waits: %s", name, error)
        migrating = True

    async def lease() -> None:
        while True:
            try:
                if await worker.take_lease():
                    return
            except PanglossReadOnlyError as error:
                while_migrating(error)
            await asyncio.sleep(settings.idle)

    await lease()
    while start is not None:
        try:
            await still_the_same(migrating)
            await start()
            break
        except PanglossReadOnlyError as error:
            while_migrating(error)
            await asyncio.sleep(settings.idle)
            await lease()
    batch, delay = settings.batch, 1.0
    while True:
        wake.clear()
        held = held_back() if held_back is not None else 0
        try:
            await still_the_same(migrating)
            await worker.drain()
        except PanglossModelsChanged:
            raise
        except stops_on as error:
            logger.error("%s: the worker stops: %s", name, error)
            return
        except PanglossReadOnlyError as error:
            # (no fault of the batch: not counted as a failure, its size kept)
            while_migrating(error)
            await asyncio.sleep(settings.idle)
            await lease()
            continue
        except Exception:
            # (the claims were given back. Smaller batches meet fewer writes; the size grows back as they go)
            worker.stats.failures += 1
            settings.batch = max(least_batch, settings.batch // 2)
            logger.warning(
                "%s: a batch failed; trying again in %.0f s, %s heads at a time",
                name,
                delay,
                settings.batch,
                exc_info=True,
            )
            await asyncio.sleep(delay)
            delay = min(delay * 2, 60.0)
            continue
        delay, migrating = 1.0, False
        settings.batch = batch
        # (while held back, look again soon: nothing wakes the worker when the other work ends)
        wait = (
            settings.paused
            if held_back is not None and held_back() > held
            else settings.idle
        )
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(wake.wait(), wait)
        await lease()


def give_back_failed(error: BaseException, what: str, logger: logging.Logger) -> None:
    """(In the `except` of giving back a failed batch's claims) a database that takes no writes while a migration
    runs cannot take them back: they run out, and the loop says why once. Anything else is logged with its traceback"""
    if isinstance(error, PanglossReadOnlyError):
        logger.debug("Could not give back the claims of %s: %s", what, error)
    else:
        logger.error("Could not give back the claims of %s", what, exc_info=error)
