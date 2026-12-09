"""`pangloss reconcile ...` while a migration runs: the commands that write say so in one line and a status, not a
traceback (the `pangloss` command's group does it for every command: `pangloss_cli.main.CommandGroup`), and the
worker waits. No database: the connection is stood in for by what the database would raise (the live file
`test_reconcile_learn_command_live.py` holds the migration's lock itself)"""

import asyncio
import logging
from types import SimpleNamespace

import pytest
import typer
from pangloss_cli.main import CommandGroup
from pangloss_models import PanglossReadOnlyError
from pangloss_reconcile import suggesting
from pangloss_reconcile.cli import cli
from pangloss_vectors import cli as vectors_cli
from typer.testing import CliRunner

MIGRATING = (
    "The database is being migrated: it can be read, and not written to, until that is done "
    "(if no migration is running, `pangloss migrate --unlock`)"
)


@pytest.fixture
def migrating(monkeypatch):
    def run_connected(ctx, function):
        function().close()
        raise PanglossReadOnlyError(MIGRATING)

    monkeypatch.setattr(vectors_cli, "run_connected", run_connected)


def as_pangloss_runs_it(*arguments: str):
    """The commands under the `pangloss` command's own group, as `pangloss reconcile ...`"""
    root = typer.Typer(cls=CommandGroup)
    root.add_typer(cli, name="reconcile")
    return CliRunner().invoke(root, ["reconcile", *arguments], obj=SimpleNamespace())


@pytest.mark.parametrize(
    "arguments",
    [
        ["learn"],
        ["learn", "--use", "abc"],
        ["learn", "--use", "none"],
        ["sweep"],
        ["suggest"],
        ["suggest", "--class", "Statement", "--again"],
        ["worker", "--once"],
    ],
    ids=[
        "learn",
        "use",
        "use-none",
        "sweep",
        "suggest",
        "suggest-again",
        "worker-once",
    ],
)
def test_a_command_that_writes_while_a_migration_runs_says_so_in_one_line_and_fails(
    migrating, arguments
):
    result = as_pangloss_runs_it(*arguments)
    assert result.exit_code == 1
    assert result.output.splitlines() == [f"Stopped: {MIGRATING}"]
    assert not isinstance(result.exception, PanglossReadOnlyError)


def test_the_worker_waits_while_a_migration_runs_and_says_so_once(monkeypatch, caplog):
    """(the lease and a batch both meet the migration's lock: the worker waits, without a traceback, counts no
    failure and keeps its batch's size; it goes on when the lock is gone)"""
    worker = suggesting.Worker(suggesting.Settings(idle=0, batch=5))
    leases = iter([PanglossReadOnlyError(MIGRATING), PanglossReadOnlyError(MIGRATING)])
    drains = iter(
        [
            PanglossReadOnlyError(MIGRATING),
            None,
            suggesting.ToolchainRefused("stop the test here"),
        ]
    )
    took: list[str] = []

    async def take_lease() -> bool:
        error = next(leases, None)
        if error is not None:
            took.append("refused")
            raise error
        took.append("taken")
        return True

    async def drain() -> int:
        error = next(drains)
        if error is not None:
            raise error
        return 0

    async def give_up_lease() -> None:
        pass

    monkeypatch.setattr(worker, "take_lease", take_lease)
    monkeypatch.setattr(worker, "drain", drain)
    monkeypatch.setattr(worker, "give_up_lease", give_up_lease)

    with caplog.at_level(logging.WARNING, logger="pangloss.reconcile"):
        asyncio.run(worker.run())

    assert took == ["refused", "refused", "taken", "taken", "taken"]
    waits = [r for r in caplog.records if "the worker waits" in r.getMessage()]
    assert len(waits) == 1
    assert waits[0].exc_info is None
    assert MIGRATING in waits[0].getMessage()
    assert worker.stats.failures == 0
    assert worker.settings.batch == 5
    assert any("the worker stops" in r.getMessage() for r in caplog.records)
