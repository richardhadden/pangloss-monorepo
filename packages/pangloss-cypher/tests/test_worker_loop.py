"""The loop of the workers of marks (`pangloss_cypher.worker_loop`) and the search text's worker on it: while a
migration runs (`PanglossReadOnlyError`) a worker waits and says so once, without a traceback, counts no failure and
keeps its batch's size; another failure is counted and halves the batch; after a migration, a worker whose models are
not the database's any more stops (`PanglossModelsChanged`); `stops_on` stops it too. No database: the lease, the
drain and the record of migrations are stood in for by what they would give or raise"""

import asyncio
import dataclasses
import logging

import pytest
from pangloss_cypher import search_text_worker, worker_loop
from pangloss_cypher.worker_loop import keep_working
from pangloss_models import PanglossModelsChanged, PanglossReadOnlyError

MIGRATING = "The database is being migrated: it can be read, and not written to, until that is done"


# (the function itself, before the fixture below stands in for it)
PROJECT_MIGRATIONS = worker_loop.project_migrations


@pytest.fixture(autouse=True)
def no_project_migrations(monkeypatch):
    """(no project here: a loop given no `migrations` looks at none, unless a test gives it its own)"""
    monkeypatch.setattr(worker_loop, "project_migrations", lambda: None)


class Migrations:
    """The record of migrations, stood in for: `changed` gives each of `answers` in turn (None after the last); each
    look is noted in `log`"""

    def __init__(self, answers, log: list[str]):
        self.answers = iter(answers)
        self.log = log

    async def start(self) -> None:
        self.log.append("migrations noted")

    async def changed(self) -> str | None:
        answer = next(self.answers, None)
        self.log.append(f"migrations {'changed' if answer else 'same'}")
        return answer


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


def test_after_waiting_through_a_migration_that_changed_the_models_the_loop_stops():
    log: list[str] = []
    worker = Worker([], [migrating(), None], log)
    migrations = Migrations(["app.0002_more applied"], log)
    with pytest.raises(PanglossModelsChanged) as stopped:
        asyncio.run(
            keep_working(
                worker,
                asyncio.Event(),
                name="Test",
                logger=logging.getLogger("pangloss.test.loop"),
                migrations=lambda: migrations,
            )
        )
    # (the first drain: looked at less than a second after the start, so not looked at; after the wait, at once)
    assert log == [
        "migrations noted",
        "lease done",
        "drain refused",
        "lease done",
        "migrations changed",
    ]
    assert str(stopped.value) == (
        "Test: the database has been migrated since the worker started (app.0002_more applied), so its models are "
        "not the database's any more: start it again (in a server, restart the server)"
    )
    assert worker.stats.failures == 0


def test_after_waiting_through_a_migration_the_models_still_fit_and_the_loop_goes_on():
    log: list[str] = []
    worker = Worker([], [migrating(), None, asyncio.CancelledError()], log)
    migrations = Migrations([], log)
    run(
        keep_working(
            worker,
            asyncio.Event(),
            name="Test",
            logger=logging.getLogger("pangloss.test.loop"),
            migrations=lambda: migrations,
        )
    )
    assert log == [
        "migrations noted",
        "lease done",
        "drain refused",
        "lease done",
        "migrations same",
        "drain done",
        "lease done",
        "drain refused",
    ]


def test_a_migration_begun_and_ended_between_two_looks_is_found_before_the_next_drain(
    monkeypatch,
):
    """(no `PanglossReadOnlyError` was seen: the loop looks before each drain, if its last look is older than
    `FRESH`)"""
    monkeypatch.setattr(worker_loop, "FRESH", 0.0)
    log: list[str] = []
    worker = Worker([], [None, None], log)
    migrations = Migrations([None, "app.0002_more applied"], log)
    with pytest.raises(PanglossModelsChanged, match="app.0002_more applied"):
        asyncio.run(
            keep_working(
                worker,
                asyncio.Event(),
                name="Test",
                logger=logging.getLogger("pangloss.test.loop"),
                migrations=lambda: migrations,
            )
        )
    assert log == [
        "migrations noted",
        "lease done",
        "migrations same",
        "drain done",
        "lease done",
        "migrations changed",
    ]


def test_drains_less_than_a_second_apart_do_not_look_at_the_migrations_each_time():
    log: list[str] = []
    worker = Worker([], [None, None, None, asyncio.CancelledError()], log)
    migrations = Migrations([], log)
    run(
        keep_working(
            worker,
            asyncio.Event(),
            name="Test",
            logger=logging.getLogger("pangloss.test.loop"),
            migrations=lambda: migrations,
        )
    )
    assert log.count("migrations same") == 0
    assert log.count("drain done") == 3


def test_start_after_a_migration_is_not_done_with_models_that_no_longer_fit():
    log: list[str] = []
    worker = Worker([], [None], log)
    start = scripted([migrating()], log, "start")
    migrations = Migrations(["app.0002_more applied"], log)
    with pytest.raises(PanglossModelsChanged):
        asyncio.run(
            keep_working(
                worker,
                asyncio.Event(),
                name="Test",
                logger=logging.getLogger("pangloss.test.loop"),
                start=start,
                migrations=lambda: migrations,
            )
        )
    assert log == [
        "migrations noted",
        "lease done",
        "start refused",
        "lease done",
        "migrations changed",
    ]


def test_an_exception_of_stops_on_stops_the_loop_said_at_error(caplog):
    class Refused(Exception):
        pass

    log: list[str] = []
    worker = Worker([], [None, Refused("no toolchain")], log)
    logger = logging.getLogger("pangloss.test.loop")
    with caplog.at_level(logging.WARNING, logger="pangloss.test.loop"):
        asyncio.run(
            keep_working(
                worker, asyncio.Event(), name="Test", logger=logger, stops_on=(Refused,)
            )
        )
    [said] = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert said.getMessage() == "Test: the worker stops: no toolchain"
    assert said.exc_info is None
    assert worker.stats.failures == 0


def test_the_project_check_follows_the_settings(monkeypatch):
    import types

    import pangloss_core
    from pangloss_models.migrations.startup import SameMigrations

    settings = types.SimpleNamespace(MIGRATION_CHECK="error", INSTALLED_APPS=[])
    backend = types.ModuleType("migration_backend")
    storage = types.SimpleNamespace(migration_backend=backend)
    monkeypatch.setattr(pangloss_core, "get_settings", lambda: settings)
    monkeypatch.setattr(pangloss_core, "storage_of", lambda given: storage)

    made = PROJECT_MIGRATIONS()
    assert isinstance(made, SameMigrations) and made.backend is backend
    # (a storage with no migrations, or the check turned off, as the server's: none)
    storage.migration_backend = None
    assert PROJECT_MIGRATIONS() is None
    storage.migration_backend = backend
    settings.MIGRATION_CHECK = "off"
    assert PROJECT_MIGRATIONS() is None


def test_in_a_server_the_check_is_the_server_s_own_and_is_not_started_again(
    monkeypatch,
):
    from pangloss_models.migrations.running import server_migrations

    log: list[str] = []
    servers = Migrations([None, "app.0002_more applied"], log)
    token = server_migrations.set(servers)
    try:
        made = PROJECT_MIGRATIONS()
        assert isinstance(made, worker_loop.StartedCheck) and made.check is servers
        asyncio.run(made.start())
        assert asyncio.run(made.changed()) is None
        assert asyncio.run(made.changed()) == "app.0002_more applied"
    finally:
        server_migrations.reset(token)
    # (what the server noted when it started is kept: nothing started it again)
    assert log == ["migrations same", "migrations changed"]
    # (outside a server, as before: one made of the settings)
    import types

    import pangloss_core

    settings = types.SimpleNamespace(MIGRATION_CHECK="off", INSTALLED_APPS=[])
    monkeypatch.setattr(pangloss_core, "get_settings", lambda: settings)
    assert PROJECT_MIGRATIONS() is None


def test_a_run_started_again_after_a_migration_stops_before_its_first_drain():
    """(the server starts a task again after a failure: that run compares with the server's start, and looks before
    it drains anything, not a second later)"""
    log: list[str] = []
    servers = Migrations(["app.0002_more applied"], log)

    def server_check():
        return worker_loop.StartedCheck(servers)

    worker = Worker([], [None], log)
    with pytest.raises(PanglossModelsChanged, match="app.0002_more applied"):
        asyncio.run(
            keep_working(
                worker,
                asyncio.Event(),
                name="Test",
                logger=logging.getLogger("pangloss.test.loop"),
                migrations=server_check,
            )
        )
    assert log == ["lease done", "migrations changed"]


def test_a_check_of_its_own_still_looks_a_second_after_it_started():
    """(a worker from the command line makes its own check, which has just read the record: no second read before
    the first drain)"""
    log: list[str] = []
    worker = Worker([], [None, asyncio.CancelledError()], log)
    migrations = Migrations([], log)
    run(
        keep_working(
            worker,
            asyncio.Event(),
            name="Test",
            logger=logging.getLogger("pangloss.test.loop"),
            migrations=lambda: migrations,
        )
    )
    assert log[:3] == ["migrations noted", "lease done", "drain done"]
