"""Helpers of the tests"""

import importlib
import textwrap
from pathlib import Path
from types import SimpleNamespace

from pangloss_models import initialise


def write(root: Path, files: dict[str, str]) -> None:
    for name, source in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(source).lstrip("\n"))


def settings_for(**extra) -> SimpleNamespace:
    return SimpleNamespace(PROJECT_NAME="shop", INSTALLED_APPS=["shop"], **extra)


def declare_library_again() -> None:
    """The library's models declared again (the registry was reset, and a module is only run once), and its root
    too, which a project's models import them from: a root keeps the class it first gave, which may be of a registry
    an earlier test (of this package, or of another, such as pangloss-derived's `test_derived_edge_declaration.py`)
    declared it in and that is gone"""
    import pangloss_library
    import pangloss_library.models

    importlib.reload(pangloss_library.models)
    importlib.reload(pangloss_library)


def load_models(settings=None):

    importlib.import_module("shop.models")
    initialise()


API_TESTS = Path(__file__).parents[2] / "pangloss-api/tests"
