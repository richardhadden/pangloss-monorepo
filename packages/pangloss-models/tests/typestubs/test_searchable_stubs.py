"""`Searchable()` and `Searchable(of=...)` where a type checker reads them: the stub of a module keeps the marker as
it is written and its import, and a type checker takes the stub and the marker"""

import importlib
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest
from pangloss_models import initialise, typestubs

MODELS = """
from typing import Annotated

from pangloss_models import Document, Entity, Searchable


class Person(Entity):
    aliases: Annotated[list[str], Searchable()] = []


class Naming(Document):
    named: Person
    first_name: Annotated[str | None, Searchable(of="named")] = None
"""

USAGE = """
from pangloss_models import Searchable

from searchableapp.models import Naming, Person


def use() -> None:
    print(Naming.first_name, Person.aliases, Searchable(), Searchable("named").of)
    Searchable(of=1)
"""

TY = shutil.which("ty", path=str(Path(sys.executable).parent))


@pytest.fixture
def app(tmp_path, monkeypatch):
    package = tmp_path / "searchableapp"
    package.mkdir()
    (package / "__init__.py").write_text("")
    (package / "models.py").write_text(textwrap.dedent(MODELS))
    monkeypatch.syspath_prepend(str(tmp_path))
    for name in ("searchableapp", "searchableapp.models"):
        sys.modules.pop(name, None)
    importlib.import_module("searchableapp.models")
    initialise(bind_database=False)
    yield tmp_path
    for name in ("searchableapp", "searchableapp.models"):
        sys.modules.pop(name, None)


def test_the_stub_keeps_the_marker_and_its_import(app):
    written, _ = typestubs.write_stubs(app)
    stub = written[0].read_text()
    assert "from pangloss_models import Document, Entity, Searchable" in stub
    assert "aliases: Annotated[list[str], Searchable()]" in stub
    assert "first_name: Annotated[str | None, Searchable(of='named')]" in stub


@pytest.mark.skipif(TY is None, reason="no ty")
def test_a_type_checker_takes_the_marker_and_refuses_what_it_cannot_be(app):
    typestubs.write_stubs(app)
    (app / "usage.py").write_text(textwrap.dedent(USAGE))
    assert TY is not None
    result = subprocess.run(
        [
            TY,
            "check",
            "--python",
            sys.prefix,
            "--output-format",
            "concise",
            "--ignore=unused-type-ignore-comment",
            f"--extra-search-path={app}",
            "usage.py",
            "searchableapp",
        ],
        capture_output=True,
        check=False,
        text=True,
        cwd=app,
    )
    errors = [line for line in result.stdout.splitlines() if "error[" in line]
    # (the module and its stub, and the first use, are taken; only the wrong call is refused)
    assert sorted(int(line.split(":")[1]) for line in errors) == [9], result.stdout
