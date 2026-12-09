"""The derived worker while a migration runs (`PanglossReadOnlyError` from its lease, the rules' sync or a batch): it
waits and says so once, without a traceback, counts no failure and keeps its batch's size
(`pangloss_cypher.worker_loop`); the rules are brought up to date once, when the database takes writes. No database:
the lease, the sync and the drain are stood in for by what they would give or raise"""

import asyncio
import logging

import pytest
from pangloss_derived import worker as derived_worker
from pangloss_models import PanglossReadOnlyError

MIGRATING = "The database is being migrated: it can be read, and not written to, until that is done"


def scripted(outcomes, log: list[str], name: str, value=None):
    """An async function that raises each exception of `outcomes` in turn, or gives `value` for a None and after"""
    outcomes = iter(outcomes)

    async def call():
        outcome = next(outcomes, None)
        log.append(f"{name} {'refused' if outcome is not None else 'done'}")
        if outcome is not None:
            raise outcome
        return value

    return call


def test_the_derived_worker_waits_while_a_migration_runs_and_says_so_once(
    monkeypatch, caplog
):
    worker = derived_worker.Worker(derived_worker.Settings(idle=0, batch=50))
    migrating = PanglossReadOnlyError(MIGRATING)
    log: list[str] = []
    monkeypatch.setattr(worker, "take_lease", scripted([migrating], log, "lease", True))
    monkeypatch.setattr(worker, "sync_rules", scripted([migrating], log, "sync", {}))
    monkeypatch.setattr(
        worker,
        "drain",
        scripted([migrating, None, asyncio.CancelledError()], log, "drain", 0),
    )
    monkeypatch.setattr(worker, "give_up_lease", scripted([], log, "give up"))

    with caplog.at_level(logging.WARNING, logger="pangloss.derived.worker"):
        with pytest.raises(asyncio.CancelledError):
            asyncio.run(worker.run())

    assert log == [
        "lease refused",
        "lease done",
        "sync refused",
        "lease done",
        "sync done",
        "drain refused",
        "lease done",
        "drain done",
        "lease done",
        "drain refused",
        "give up done",
    ]
    waits = [r for r in caplog.records if "the worker waits" in r.getMessage()]
    assert len(waits) == 1
    assert waits[0].exc_info is None
    assert waits[0].getMessage() == f"Derived: the worker waits: {MIGRATING}"
    assert worker.stats.failures == 0
    assert worker.settings.batch == 50
