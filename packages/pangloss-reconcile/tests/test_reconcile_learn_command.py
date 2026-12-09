"""`pangloss reconcile learn` while a migration runs: one line and a status, not a traceback. No database: the
connection is stood in for by what the database would raise (the live file `test_reconcile_learn_command_live.py`
holds the migration's lock itself)"""

from types import SimpleNamespace

import pytest
from pangloss_models import PanglossReadOnlyError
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


@pytest.mark.parametrize(
    "arguments,said",
    [
        (["learn"], "Not learnt"),
        (["learn", "--use", "abc"], "Not put in use"),
        (["learn", "--use", "none"], "Not put in use"),
    ],
    ids=["learn", "use", "use-none"],
)
def test_learn_while_a_migration_runs_says_so_in_one_line_and_fails(
    migrating, arguments, said
):
    result = CliRunner().invoke(cli, arguments, obj=SimpleNamespace())
    assert result.exit_code == 1
    assert result.output.splitlines() == [f"{said}: {MIGRATING}"]
    assert not isinstance(result.exception, PanglossReadOnlyError)
