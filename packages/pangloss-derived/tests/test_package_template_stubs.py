"""`Template` in the stub of a package's models (`pangloss_testing.framework_stubs`).

A project's stub names the `Template` of a class of a package (`pangloss_dates.models.DateRange.Template`), which
`pangloss-derived` makes in the project for the classes its derived documents can hold. The package's own stub is made
with no project, so no derived document: `make_templates_of` gives it `Template` for each class one could hold, so that
the project's stub type-checks against it. And a `Template` is not one of the models made from the declared class: it
has none of the class's methods, and its stub says so"""

import importlib
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest
from pangloss_derived.templates import make_templates_of
from pangloss_models import initialise, typestubs

MODELS = """
from pangloss_models import Document, Embedded


class When(Embedded):
    year: int

    @classmethod
    def describe(cls) -> str:
        return "when"


class Note(Document):
    text: str
    when: When
"""

USAGE = """
from pangloss_models import Var
from packageapp.models import Note, When


def use(y: Var[int]) -> None:
    Note.Template(label="a note", text="it", when=When.Template(year=y))
    When.Template(year="no")
"""

TY = shutil.which("ty", path=str(Path(sys.executable).parent))


@pytest.fixture
def app(tmp_path, monkeypatch):
    package = tmp_path / "packageapp"
    package.mkdir()
    (package / "__init__.py").write_text("")
    (package / "models.py").write_text(textwrap.dedent(MODELS))
    monkeypatch.syspath_prepend(str(tmp_path))
    for name in ("packageapp", "packageapp.models"):
        sys.modules.pop(name, None)
    models = importlib.import_module("packageapp.models")
    initialise(bind_database=False)
    yield tmp_path, models
    for name in ("packageapp", "packageapp.models"):
        sys.modules.pop(name, None)


def test_with_no_derived_document_a_class_has_no_template_until_it_is_given_one(app):
    _, models = app
    assert "Template" not in vars(models.When)
    make_templates_of([models.Note])
    # (and what it holds)
    assert "Template" in vars(models.Note) and "Template" in vars(models.When)
    assert "Derive" not in vars(models.Note)


def test_the_stub_has_the_template_and_not_the_methods_it_does_not_have(app):
    tmp_path, models = app
    make_templates_of([models.Note])
    written, _ = typestubs.write_stubs(tmp_path)
    stub = written[0].read_text()
    when = stub.split("class When(Embedded):", 1)[1].split("\nclass Note", 1)[0]
    nested = {part.split("(", 1)[0]: part for part in when.split("\n    class ")[1:]}
    assert "Template" in nested
    assert "def describe" not in nested["Template"]
    assert "def describe" not in nested["Where"]
    # (the models made from the class have it)
    assert "def describe" in nested["Create"]
    assert hasattr(models.When.Create, "describe")
    assert not hasattr(models.When.Template, "describe")


@pytest.mark.skipif(TY is None, reason="no ty")
def test_a_template_of_the_stub_type_checks(app):
    tmp_path, models = app
    make_templates_of([models.Note])
    typestubs.write_stubs(tmp_path)
    (tmp_path / "usage.py").write_text(textwrap.dedent(USAGE))
    assert TY is not None
    result = subprocess.run(
        [
            TY,
            "check",
            "--python",
            sys.prefix,
            "--output-format",
            "concise",
            f"--extra-search-path={tmp_path}",
            "usage.py",
        ],
        capture_output=True,
        text=True,
        cwd=tmp_path,
    )
    lines = sorted(
        {
            line.split("usage.py:", 1)[1].split(":", 1)[0]
            for line in result.stdout.splitlines()
            if "usage.py:" in line
        },
        key=int,
    )
    # (7 is right; 8: a str for an int)
    assert lines == ["8"], result.stdout
