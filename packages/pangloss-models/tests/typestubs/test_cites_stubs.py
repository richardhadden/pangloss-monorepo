"""A `Cites[...]` field in the stubs (`pangloss make-stubs`): the classes of its nodes are declared in a function, so no
module has them by a name, and the stub of a module that uses them declares them itself (`_PGCitation`, with its
`Create`, `View`, `Where`...). A `Create` takes a citation or a reference to what it cites
(`CitedReference`), an `Update` only a citation; a read's citations are typed, so a type checker sees `target_id` and refuses what is not there"""

import importlib
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest
from pangloss_models import initialise, typestubs

MODELS = """
from pangloss_models import Cites, Document


class Statement(Document):
    text: str


class Inference(Document):
    evidence: list[Cites[Statement]] = []
    main: Cites[Statement] | None = None
"""

USAGE = """
import uuid

from citesapp.models import Inference, Statement


def use(read: Inference.View, statement: Statement.View) -> uuid.UUID:
    Inference.Create(label="Why", evidence=[{"type": "Statement", "id": statement.id}])
    Inference.Where(evidence=Statement.Where())
    if read.main is not None:
        print(read.main.cited_version)
    return read.evidence[0].target_id


def careless(read: Inference.View) -> str:
    return read.evidence[0].no_such_field
"""

TY = shutil.which("ty", path=str(Path(sys.executable).parent))


@pytest.fixture
def app(tmp_path, monkeypatch):
    package = tmp_path / "citesapp"
    package.mkdir()
    (package / "__init__.py").write_text("")
    (package / "models.py").write_text(textwrap.dedent(MODELS))
    monkeypatch.syspath_prepend(str(tmp_path))
    for name in ("citesapp", "citesapp.models"):
        sys.modules.pop(name, None)
    importlib.import_module("citesapp.models")
    initialise(bind_database=False)
    yield tmp_path
    for name in ("citesapp", "citesapp.models"):
        sys.modules.pop(name, None)


def field_line(stub: str, cls: str, field: str) -> str:
    """The line of a field in a nested class of `Inference`"""
    after = stub.split("\nclass Inference(", 1)[1].split(f"    class {cls}(", 1)[1]
    return next(
        line.strip()
        for line in after.splitlines()
        if line.strip().startswith(f"{field}:")
    )


def test_each_generated_model_names_the_citation_class_the_stub_declares(app):
    written, _ = typestubs.write_stubs(app)
    stub = written[0].read_text()
    assert "typing.Any" not in field_line(stub, "Create", "evidence")
    assert field_line(stub, "Create", "evidence") == (
        "evidence: list[_PGCitation.Create | pangloss_models.citations.CitedReference]"
    )
    # (an update refuses a reference: a new citation is sent there in its create form)
    update = field_line(stub, "Update", "evidence")
    assert "_PGCitation.Update" in update and "_PGCitation.Create" in update
    assert "CitedReference" not in update
    assert field_line(stub, "View", "main") == "main: _PGCitation.View | None = ..."
    assert "_PGCitation.Where" in stub and "Statement.Where" in stub
    # (declared once, at the end, with the classes made for it)
    assert stub.count("\nclass _PGCitation(") == 1
    declared = stub.split("\nclass _PGCitation(", 1)[1]
    for nested in ("Create", "Update", "View", "Where"):
        assert f"    class {nested}(" in declared, nested
    assert "target_id: uuid.UUID" in declared


@pytest.mark.skipif(TY is None, reason="no ty")
def test_a_type_checker_takes_a_reference_and_reads_a_citation_typed(app):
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
            "citesapp",
        ],
        capture_output=True,
        check=False,
        text=True,
        cwd=app,
    )
    errors = [line for line in result.stdout.splitlines() if "error[" in line]
    # (only the read of a field a citation does not have is refused)
    assert sorted(int(line.split(":")[1]) for line in errors) == [16], result.stdout
