"""The criteria worker while a migration runs (`PanglossReadOnlyError` from its lease or a batch): it waits and says
so once, without a traceback, counts no failure and keeps its batch's size (`pangloss_cypher.worker_loop`). No
database: the lease and the drain are stood in for by what they would give or raise"""

import asyncio
import logging

import pytest
from pangloss_criteria import worker as criteria_worker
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


def test_the_criteria_worker_waits_while_a_migration_runs_and_says_so_once(
    monkeypatch, caplog
):
    worker = criteria_worker.Worker(criteria_worker.Settings(idle=0, batch=50))
    migrating = PanglossReadOnlyError(MIGRATING)
    log: list[str] = []
    monkeypatch.setattr(
        worker, "take_lease", scripted([migrating, migrating], log, "lease", True)
    )
    monkeypatch.setattr(
        worker,
        "drain",
        scripted([migrating, None, asyncio.CancelledError()], log, "drain", 0),
    )
    monkeypatch.setattr(worker, "give_up_lease", scripted([], log, "give up"))

    with caplog.at_level(logging.WARNING, logger="pangloss.criteria.worker"):
        with pytest.raises(asyncio.CancelledError):
            asyncio.run(worker.run())

    assert log == [
        "lease refused",
        "lease refused",
        "lease done",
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
    assert waits[0].getMessage() == f"Criteria: the worker waits: {MIGRATING}"
    assert worker.stats.failures == 0
    assert worker.settings.batch == 50
