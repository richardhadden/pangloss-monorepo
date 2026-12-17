"""`pangloss openapi` writes the API's OpenAPI document without a database: the app is made, not started, so
nothing connects and the migrations are not checked"""

import json
import sys
from pathlib import Path

import pytest
from cli_support import write
from pangloss_cli.main import build_app
from pangloss_models import ModelRegistry
from typer.testing import CliRunner

runner = CliRunner()

MODELS = """
    from pangloss_models import Document, Entity


    class Person(Entity):
        pass


    class Statement(Document):
        about: Person
"""


@pytest.fixture(autouse=True)
def clean_registry():
    ModelRegistry._reset()
    yield
    ModelRegistry._reset()


def openapi(*args: str):
    result = runner.invoke(build_app(argv=[], environment={}), ["openapi", *args])
    return result.exit_code, result.stdout, result.stderr


def test_the_document_is_printed_without_connecting(project: Path):
    write(project, "fakeapp/models.py", MODELS)
    code, out, err = openapi()
    assert code == 0, err
    document = json.loads(out)
    assert document["openapi"].startswith("3.1")
    assert {"/api/Person", "/api/Statement/{id}"} <= set(document["paths"])
    assert document["paths"]["/api/Person"]["get"]["operationId"] == "list_Person"
    # (the app was made, never started: the backend made its database object and did not connect)
    assert set(sys.modules["fakedb.setup"].CALLS) == {"create_database"}


def test_the_document_is_written_to_a_file(project: Path):
    write(project, "fakeapp/models.py", MODELS)
    code, out, err = openapi("--output", "api.json")
    assert code == 0, err
    assert "Wrote api.json" in out
    document = json.loads((project / "api.json").read_text())
    assert "/api/Statement" in document["paths"]


def test_models_that_cannot_be_initialised_are_said_in_a_line(project: Path):
    write(
        project,
        "fakeapp/models.py",
        """
        from pangloss_models import Entity


        class Person(Entity):
            anything: dict[str, str]
        """,
    )
    code, out, err = openapi()
    assert code == 1
    assert "Cannot initialise the models" in err and "Person.anything" in err
    assert out == ""
