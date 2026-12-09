"""The loop of a background worker of marks (`pending`): the search text's here, and those of `pangloss-vectors`,
`pangloss-criteria` and `pangloss-derived`.

Each worker holds a lease, drains what is pending (`drain`), and waits to be woken or for `idle` seconds. A batch that
fails is counted (`stats.failures`), the batch size halved, and it is tried again after a delay that doubles up to a
minute; the size comes back after a batch that goes through.

**While a migration runs** the database takes no writes, and taking the lease or a batch raises
`PanglossReadOnlyError`. That is no fault of the batch: the worker says so once (a warning, no traceback), counts no
failure, keeps its batch's size, waits `idle` seconds and tries again; it says so again only after a batch has gone
through. A claim that could not be given back meanwhile runs out. (`pangloss-reconcile`'s worker does the same in its
own loop.)
"""

import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable
from typing import Any, Protocol

from pangloss_models import PanglossReadOnlyError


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
) -> None:
    """(A worker's `run`) take the lease, then drain, wait and take it again, until cancelled. `name` begins what is
    logged ("Vectors: a batch failed..."). `start`: done once, after the lease is first taken (and done again while a
    migration refuses it). `held_back`: a count that grows when a drain was held back by other work; then the next look
    is after `settings.paused` seconds rather than `idle`"""
    settings = worker.settings
    migrating = False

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
            await worker.drain()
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
