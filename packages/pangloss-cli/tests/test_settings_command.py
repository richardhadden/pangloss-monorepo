"""`pangloss settings`, and what `pangloss check` says of the settings the installed apps declare. No database."""

import json
import sys
from pathlib import Path

import pytest
from cli_support import write
from pangloss_cli.main import build_app
from pangloss_models import ModelRegistry
from typer.testing import CliRunner

runner = CliRunner()

SECRET = "sentinel-value-5d1e0b"

DECLARED = """
    from pangloss_core import Setting

    LIMIT = Setting("FAKE_LIMIT", int, 20, "The most fakes there are")
    KEY = Setting("FAKE_API_KEY", str | None, None, "The key of the fake service", secret=True)
"""


@pytest.fixture(autouse=True)
def clean_registry():
    ModelRegistry._reset()
    yield
    ModelRegistry._reset()


def run(*args: str):
    # (as a new process would: the settings made again)
    sys.modules.pop("myproject.settings", None)
    app = build_app(argv=[], environment={})
    result = runner.invoke(app, list(args))
    return result.exit_code, result.stdout, result.stderr


def test_the_settings_of_every_installed_app_are_listed_with_no_value(
    project: Path, monkeypatch
):
    write(project, "fakeapp/settings.py", DECLARED)
    monkeypatch.setenv("FAKE_API_KEY", SECRET)

    code, out, _ = run("settings", "--json")
    assert code == 0
    listed = {row["name"]: row for row in json.loads(out)}
    assert listed["FAKE_LIMIT"] == {
        "name": "FAKE_LIMIT",
        "type": "int",
        "default": "20",
        "app": "fakeapp",
        "description": "The most fakes there are",
        "secret": False,
    }
    assert listed["FAKE_API_KEY"]["type"] == "str | None"
    assert listed["FAKE_API_KEY"]["secret"] is True
    assert listed["SLOW_QUERY_MS"]["app"] == "pangloss_core"
    # (the secret key the project's class gives is not shown, nor the key in the environment)
    assert listed["AUTHJWT_SECRET_KEY"]["default"] == "(required)"
    assert SECRET not in out and "a secret for the tests" not in out

    code, out, _ = run("settings")
    assert code == 0
    assert (
        "FAKE_LIMIT" in out and "[fakeapp]" in out and "The most fakes there are" in out
    )
    assert "str | None = None  [fakeapp]  secret" in out
    assert SECRET not in out

    code, out, _ = run("settings", "--markdown")
    assert (
        "| `FAKE_LIMIT` | `int` | `20` | `fakeapp` |  | The most fakes there are |"
        in out
    )


def test_check_says_what_is_wrong_with_the_settings(project: Path, monkeypatch):
    write(project, "fakeapp/settings.py", DECLARED)
    monkeypatch.setenv("FAKE_LIMITS", SECRET)
    (project / ".env").write_text(
        f"NOBODY_DECLARES_THIS={SECRET}\nFAKE_API_KEY={SECRET}\n"
    )

    code, out, err = run("check", "--json")
    assert code == 0
    found = json.loads(out.strip().rsplit("\n", 1)[-1])["diagnostics"]
    said = [(d["severity"], d["message"]) for d in found]
    assert (
        "warning",
        next(m for s, m in said if m.startswith("NOBODY_DECLARES_THIS")),
    ) in said
    assert any(
        s == "warning"
        and m.startswith("FAKE_LIMITS is set in the environment")
        and m.endswith("FAKE_LIMIT?")
        for s, m in said
    )
    # (the app's key in `.env` is the app's: no warning)
    assert not any(m.startswith("FAKE_API_KEY") for _, m in said)
    assert SECRET not in out and SECRET not in err

    monkeypatch.setenv("FAKE_LIMIT", SECRET)
    code, out, err = run("check")
    assert code == 1
    assert "error: FAKE_LIMIT (a setting of fakeapp) is int" in err
    assert SECRET not in out and SECRET not in err

    # (and the list stops with the same)
    code, out, err = run("settings")
    assert code == 1
    assert "FAKE_LIMIT (a setting of fakeapp) is int" in err
    assert SECRET not in out and SECRET not in err
