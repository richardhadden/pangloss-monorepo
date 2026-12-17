"""`pangloss check --database`: the checks an installed app declares in its `checks.py` (`database_checks`) that read the
database, made only when asked, with a fake backend"""

import json
import sys
from pathlib import Path

import pytest
from cli_support import write
from pangloss_cli.main import build_app
from pangloss_models import ModelRegistry
from typer.testing import CliRunner

runner = CliRunner()

CHECKS = """
    from pangloss_models.diagnostics import Diagnostic
    from fakedb.setup import CALLS

    async def says_a_string():
        # (the database is connected when a check is made)
        assert CALLS[-1] == "connect"
        return ["fakeapp: the index is behind"]

    async def cannot_read():
        raise RuntimeError("no such label")

    async def says_an_error():
        return [Diagnostic("error", "fakeapp: nothing fits")]

    async def says_nothing():
        return []

    database_checks = [says_a_string, cannot_read, says_an_error, says_nothing]
"""


@pytest.fixture(autouse=True)
def clean_registry():
    ModelRegistry._reset()
    yield
    ModelRegistry._reset()


def check(*args: str):
    app = build_app(argv=[], environment={})
    result = runner.invoke(app, ["check", *args])
    return result.exit_code, result.stdout, result.stderr


def diagnostics(out: str) -> list[dict]:
    return json.loads(out.strip().rsplit("\n", 1)[-1])["diagnostics"]


def calls() -> list[str]:
    return list(sys.modules["fakedb.setup"].CALLS)


def test_without_the_option_no_check_of_an_app_is_imported_nor_the_database_reached(
    project: Path,
):
    write(project, "fakeapp/checks.py", CHECKS)

    code, out, _ = check("--json")

    assert code == 0
    assert diagnostics(out) == []
    assert "fakeapp.checks" not in sys.modules
    assert "connect" not in calls()


def test_with_the_option_each_check_is_made_with_the_database_connected(
    project: Path,
):
    write(project, "fakeapp/checks.py", CHECKS)

    code, out, _ = check("--json", "--database")

    found = [(d["severity"], d["message"]) for d in diagnostics(out)]
    assert found[0] == ("warning", "fakeapp: the index is behind")
    # (one that raises is an error naming it, and the checks after it are still made)
    assert found[1][0] == "error"
    assert "fakeapp.checks.cannot_read" in found[1][1]
    assert "no such label" in found[1][1]
    assert found[2] == ("error", "fakeapp: nothing fits")
    assert len(found) == 3
    assert code == 1
    assert calls()[-2:] == ["connect", "disconnect"]


def test_a_warning_alone_does_not_fail_and_the_text_form_says_it(project: Path):
    write(
        project,
        "fakeapp/checks.py",
        """
        async def behind():
            return ["fakeapp: the index is behind"]

        database_checks = [behind]
        """,
    )

    code, _, err = check("--database")

    assert code == 0
    assert "warning: fakeapp: the index is behind" in err


def test_a_database_that_cannot_be_reached_is_an_error(project: Path):
    write(project, "fakeapp/checks.py", CHECKS)
    write(
        project,
        "fakedb/setup.py",
        """
        CALLS = []

        def create_database(settings):
            pass

        async def connect():
            raise ConnectionError("refused")

        async def disconnect():
            CALLS.append("disconnect")
        """,
    )

    code, out, _ = check("--json", "--database")

    [said] = diagnostics(out)
    assert said["severity"] == "error"
    assert "cannot be reached" in said["message"] and "refused" in said["message"]
    assert code == 1


def test_an_app_with_no_database_checks_needs_no_database(project: Path):
    code, out, _ = check("--json", "--database")

    assert code == 0
    assert diagnostics(out) == []
    assert "connect" not in calls()
