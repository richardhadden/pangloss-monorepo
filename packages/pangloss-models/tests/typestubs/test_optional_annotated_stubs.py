"""An optional annotated value (`WithCertainty[str] | None`) in the stubs: every generated model has it as `... | None`
with a default, so a type checker takes a `Create` without it and makes the code that reads it check for `None`"""

import importlib
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest
from pangloss_models import initialise, typestubs

MODELS = """
from pangloss_models import AnnotatedValue, Document


class WithCertainty[T](AnnotatedValue[T]):
    certainty: int


class Naming(Document):
    name: WithCertainty[str]
    nickname: WithCertainty[str] | None = None
"""

USAGE = """
from optionalapp.models import Naming, WithCertainty


def use(read: Naming.View) -> str:
    Naming.Create(label="A naming", name=WithCertainty[str](value="Ann", certainty=3))
    if read.nickname is not None:
        return read.nickname.value
    return read.name.value


def careless(read: Naming.View) -> str:
    return read.nickname.value
"""

TY = shutil.which("ty", path=str(Path(sys.executable).parent))


@pytest.fixture
def app(tmp_path, monkeypatch):
    package = tmp_path / "optionalapp"
    package.mkdir()
    (package / "__init__.py").write_text("")
    (package / "models.py").write_text(textwrap.dedent(MODELS))
    monkeypatch.syspath_prepend(str(tmp_path))
    for name in ("optionalapp", "optionalapp.models"):
        sys.modules.pop(name, None)
    importlib.import_module("optionalapp.models")
    initialise(bind_database=False)
    yield tmp_path
    for name in ("optionalapp", "optionalapp.models"):
        sys.modules.pop(name, None)


def test_the_stub_has_it_optional_in_every_model_and_the_required_one_not(app):
    written, _ = typestubs.write_stubs(app)
    stub = written[0].read_text()
    # (Create, Update and View)
    assert stub.count("        nickname: WithCertainty[str] | None = ...") == 3
    assert stub.count("        name: WithCertainty[str]\n") == 3


@pytest.mark.skipif(TY is None, reason="no ty")
def test_a_type_checker_takes_a_create_without_it_and_wants_none_checked(app):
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
            "optionalapp",
        ],
        capture_output=True,
        check=False,
        text=True,
        cwd=app,
    )
    errors = [line for line in result.stdout.splitlines() if "error[" in line]
    # (only the read that does not check for None is refused)
    assert sorted(int(line.split(":")[1]) for line in errors) == [13], result.stdout
