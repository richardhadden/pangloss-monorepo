"""`pangloss record-edge-models`: the edge model of every edge, by the models of the code (for a project whose own
migrations do not make them), with a dry run, refused while migrations are to be applied"""

import sys
from pathlib import Path

import pytest
from cli_support import write
from pangloss_cli.main import build_app
from pangloss_models import ModelRegistry
from typer.testing import CliRunner

runner = CliRunner()

FAKE_MIGRATION_BACKEND = """
    APPLIED = {}
    CALLS = []
    # (what the fake database would change: by edge model, None for those taken off)
    TO_CHANGE = {"Certainty": 4, None: 2}
    LOCKED = False

    async def ensure_ready():
        CALLS.append("ensure_ready")

    async def applied():
        return dict(APPLIED)

    async def lock(who=None):
        from pangloss_models import PanglossMigrationError

        if LOCKED:
            raise PanglossMigrationError("Another migrate is running")
        CALLS.append("lock")

    async def unlock():
        CALLS.append("unlock")

    async def apply(migrations, state, fake=False, progress=None, batch_size=None):
        for migration in migrations:
            APPLIED[migration.key] = {"status": "applied", "checksum": migration.checksum}
        return state

    async def record_edge_models_of(state, dry_run=False, batch_size=None):
        CALLS.append(("record", sorted(state["models"]), dry_run, batch_size))
        found = dict(TO_CHANGE)
        if not dry_run:
            TO_CHANGE.clear()
        return found
"""

WITHOUT_RECORDING = """
    async def ensure_ready():
        pass

    async def applied():
        return {}
"""

MODELS = """
    from pangloss_models import Document, EdgeModel, Entity, ViaEdge

    class Certainty(EdgeModel):
        value: int

    class Person(Entity):
        pass

    class Doc(Document):
        who: list[ViaEdge[Person, Certainty]]
"""


@pytest.fixture(autouse=True)
def clean_registry():
    ModelRegistry._reset()
    yield
    ModelRegistry._reset()


@pytest.fixture
def edges_project(project: Path):
    write(project, "fakedb/migration_backend.py", FAKE_MIGRATION_BACKEND)
    write(project, "fakeapp/models.py", MODELS)
    return project


def invoke(*args: str, input: str | None = None):
    app = build_app(argv=[], environment={})
    result = runner.invoke(app, list(args), input=input)
    return result.exit_code, result.output + result.stderr


def backend():
    return sys.modules["fakedb.migration_backend"]


def recorded() -> list[tuple]:
    return [call for call in backend().CALLS if isinstance(call, tuple)]


def test_a_dry_run_counts_and_changes_nothing(edges_project: Path):
    exit_code, output = invoke("record-edge-models", "--dry-run")
    assert exit_code == 0, output
    assert "Would give 4 edges the edge model Certainty" in output
    assert "Would take the edge model off 2 edges" in output
    assert "Nothing was changed" in output
    # (by the models of the code: the project has no migrations that make them)
    assert recorded() == [("record", ["Certainty", "Doc", "Person"], True, None)]
    assert "The migrations do not make the models as they are now" in output
    assert "lock" not in backend().CALLS
    assert backend().TO_CHANGE == {"Certainty": 4, None: 2}


def test_it_records_them_under_the_lock_and_a_second_run_has_nothing_to_do(
    edges_project: Path,
):
    exit_code, output = invoke("record-edge-models", "--batch-size", "500")
    assert exit_code == 0, output
    assert "Gave 4 edges the edge model Certainty" in output
    assert "Took the edge model off 2 edges" in output
    assert "Done" in output
    assert recorded() == [("record", ["Certainty", "Doc", "Person"], False, 500)]
    calls = backend().CALLS
    record = calls.index(recorded()[0])
    assert calls.index("lock") < record < calls.index("unlock")

    exit_code, output = invoke("record-edge-models")
    assert exit_code == 0, output
    assert "there is nothing to do" in output


def test_it_is_refused_while_migrations_are_to_be_applied(edges_project: Path):
    assert invoke("makemigrations")[0] == 0
    exit_code, output = invoke("record-edge-models")
    assert exit_code == 1
    assert "1 migrations have not been applied (fakeapp.0001_initial)" in output
    assert "pangloss migrate" in output
    assert recorded() == []

    # (applied: the models are what the migrations come to, and it goes on)
    assert invoke("migrate")[0] == 0
    exit_code, output = invoke("record-edge-models", "--dry-run")
    assert exit_code == 0, output
    assert "The migrations do not make the models" not in output
    assert len(recorded()) == 1


def test_it_is_refused_when_the_record_of_migrations_disagrees(edges_project: Path):
    invoke("showmigrations")  # (imports the fake backend)
    backend().APPLIED[("fakeapp", "0001_gone")] = {"status": "applied"}
    exit_code, output = invoke("record-edge-models")
    assert exit_code == 1
    assert "there is no such migration" in output
    assert recorded() == []


def test_a_lock_that_is_held_is_said(edges_project: Path):
    invoke("showmigrations")
    backend().LOCKED = True
    exit_code, output = invoke("record-edge-models")
    assert exit_code == 1
    assert "Another migrate is running" in output
    assert "Traceback" not in output


def test_a_backend_that_keeps_no_edge_models_says_so(project: Path):
    write(project, "fakedb/migration_backend.py", WITHOUT_RECORDING)
    write(project, "fakeapp/models.py", MODELS)
    exit_code, output = invoke("record-edge-models")
    assert exit_code == 1
    assert "The storage backend 'fakedb' keeps no edge models" in output
