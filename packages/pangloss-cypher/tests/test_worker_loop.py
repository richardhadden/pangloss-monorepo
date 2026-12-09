"""The loop of the workers of marks (`pangloss_cypher.worker_loop`) and the search text's worker on it: while a
migration runs (`PanglossReadOnlyError`) a worker waits and says so once, without a traceback, counts no failure and
keeps its batch's size; another failure is counted and halves the batch. No database: the lease and the drain are
stood in for by what they would give or raise"""

import asyncio
import dataclasses
import logging

import pytest
from pangloss_cypher import search_text_worker
from pangloss_cypher.worker_loop import keep_working
from pangloss_models import PanglossReadOnlyError

MIGRATING = "The database is being migrated: it can be read, and not written to, until that is done"


def scripted(outcomes, log: list[str], name: str, value=None):
    """An async function that, called, raises each exception of `outcomes` in turn or gives `value` for a None (and
    for every call after the last); each call is noted in `log`"""
    outcomes = iter(outcomes)

    async def call():
        outcome = next(outcomes, None)
        log.append(f"{name} {'refused' if outcome is not None else 'done'}")
        if outcome is not None:
            raise outcome
        return value

    return call


@dataclasses.dataclass
class Settings:
    batch: int = 40
    idle: float = 0
    paused: float = 0


@dataclasses.dataclass
class Stats:
    failures: int = 0
    paused: int = 0


class Worker:
    def __init__(self, leases, drains, log):
        self.settings = Settings()
        self.stats = Stats()
        self.take_lease = scripted(leases, log, "lease", True)
        self.drain = scripted(drains, log, "drain", 0)


def migrating() -> PanglossReadOnlyError:
    return PanglossReadOnlyError(MIGRATING)


def waits(caplog) -> list[logging.LogRecord]:
    return [r for r in caplog.records if "the worker waits" in r.getMessage()]


def run(coroutine) -> None:
    """(the drains end with `CancelledError`, as the server's cancelling of a background task)"""
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(coroutine)


def test_the_loop_waits_while_a_migration_runs_and_says_so_once(caplog):
    log: list[str] = []
    worker = Worker(
        [migrating(), migrating()],
        [migrating(), None, asyncio.CancelledError()],
        log,
    )
    logger = logging.getLogger("pangloss.test.loop")
    with caplog.at_level(logging.WARNING, logger="pangloss.test.loop"):
        run(keep_working(worker, asyncio.Event(), name="Test", logger=logger))

    assert log == [
        "lease refused",
        "lease refused",
        "lease done",
        "drain refused",
        "lease done",
        "drain done",
        "lease done",
        "drain refused",
    ]
    [said] = waits(caplog)
    assert said.exc_info is None
    assert said.getMessage() == f"Test: the worker waits: {MIGRATING}"
    assert worker.stats.failures == 0
    assert worker.settings.batch == 40


def test_the_loop_says_so_again_for_a_migration_after_a_batch_went_through(caplog):
    log: list[str] = []
    worker = Worker(
        [],
        [migrating(), None, migrating(), asyncio.CancelledError()],
        log,
    )
    logger = logging.getLogger("pangloss.test.loop")
    with caplog.at_level(logging.WARNING, logger="pangloss.test.loop"):
        run(keep_working(worker, asyncio.Event(), name="Test", logger=logger))
    assert len(waits(caplog)) == 2


def test_another_failure_is_counted_and_halves_the_batch_until_one_goes_through(
    caplog, monkeypatch
):
    slept: list[float] = []
    sleep = asyncio.sleep

    async def no_sleep(seconds, *arguments, **keywords):
        slept.append(seconds)
        await sleep(0)

    monkeypatch.setattr(asyncio, "sleep", no_sleep)
    log: list[str] = []
    sizes: list[int] = []
    worker = Worker(
        [], [RuntimeError("a"), RuntimeError("b"), None, asyncio.CancelledError()], log
    )
    drain = worker.drain

    async def noting_size():
        sizes.append(worker.settings.batch)
        return await drain()

    worker.drain = noting_size
    logger = logging.getLogger("pangloss.test.loop")
    with caplog.at_level(logging.WARNING, logger="pangloss.test.loop"):
        run(
            keep_working(
                worker, asyncio.Event(), name="Test", logger=logger, least_batch=15
            )
        )
    assert worker.stats.failures == 2
    assert sizes == [40, 20, 15, 40]
    assert slept[:2] == [1.0, 2.0]
    failed = [r for r in caplog.records if "a batch failed" in r.getMessage()]
    assert len(failed) == 2 and all(r.exc_info for r in failed)
    assert not waits(caplog)


def test_start_is_done_once_after_the_lease_and_again_while_a_migration_refuses_it():
    log: list[str] = []
    worker = Worker([], [None, asyncio.CancelledError()], log)
    start = scripted([migrating()], log, "start")
    run(
        keep_working(
            worker,
            asyncio.Event(),
            name="Test",
            logger=logging.getLogger("pangloss.test.loop"),
            start=start,
        )
    )
    assert log[:5] == [
        "lease done",
        "start refused",
        "lease done",
        "start done",
        "drain done",
    ]
    assert log.count("start done") == 1


def test_a_worker_held_back_looks_again_after_paused_rather_than_idle(monkeypatch):
    waited: list[float] = []

    async def wait_for(awaitable, timeout):
        waited.append(timeout)
        awaitable.close()
        raise TimeoutError

    monkeypatch.setattr(asyncio, "wait_for", wait_for)
    log: list[str] = []
    worker = Worker([], [None, None, asyncio.CancelledError()], log)
    worker.settings.idle, worker.settings.paused = 10, 1
    drain = worker.drain
    turns = iter([True, False])

    async def held_once():
        if next(turns, False):
            worker.stats.paused += 1
        return await drain()

    worker.drain = held_once
    run(
        keep_working(
            worker,
            asyncio.Event(),
            name="Test",
            logger=logging.getLogger("pangloss.test.loop"),
            held_back=lambda: worker.stats.paused,
        )
    )
    assert waited == [1, 10]


def test_the_search_text_worker_waits_while_a_migration_runs_and_says_so_once(
    monkeypatch, caplog
):
    worker = search_text_worker.Worker(search_text_worker.Settings(idle=0, batch=50))
    log: list[str] = []
    monkeypatch.setattr(
        worker, "take_lease", scripted([migrating(), migrating()], log, "lease", True)
    )
    monkeypatch.setattr(
        worker,
        "drain",
        scripted([migrating(), None, asyncio.CancelledError()], log, "drain", 0),
    )
    monkeypatch.setattr(worker, "give_up_lease", scripted([], log, "give up"))

    with caplog.at_level(logging.WARNING, logger="pangloss.search_text"):
        run(worker.run())

    assert log.count("lease refused") == 2
    [said] = waits(caplog)
    assert said.exc_info is None
    assert said.getMessage() == f"Search text: the worker waits: {MIGRATING}"
    assert worker.stats.failures == 0
    assert worker.settings.batch == 50
    assert log[-1] == "give up done"
