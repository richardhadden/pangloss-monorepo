"""An SDK client installs an add-on's models without the server (TODO, "From the smoke test of 2026-11-06", point 1):
the add-ons have `pangloss-api` as an extra (`server`), not a dependency, and what a client imports of them (the
package, its public names, its `models`) never imports `pangloss_api`. Checked in a process where `pangloss_api`
cannot be imported, as `test_client_without_driver.py` checks the database driver"""

import subprocess
import sys
import tomllib
from pathlib import Path

PACKAGES = Path(__file__).resolve().parents[2]

# (the add-ons whose `pangloss-api` is the extra `server`: only their `api.py` imports it)
API_AS_AN_EXTRA = [
    "pangloss-admin",
    "pangloss-calendar",
    "pangloss-criteria",
    "pangloss-derived",
    "pangloss-history",
    "pangloss-rdf",
    "pangloss-review",
    "pangloss-typology",
    "pangloss-vectors",
    "pangloss-zotero",
]

# (add-ons that never depended on it themselves; nor do `pangloss-derived` and `pangloss-vectors`, which
# `pangloss-library` and `pangloss-names` depend on, since 2026-12-17)
NEVER_DEPENDED = [
    "pangloss-compare",
    "pangloss-dates",
    "pangloss-library",
    "pangloss-names",
    "pangloss-network",
]

SCRIPT = """
import importlib, sys


class Blocker:
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] == "pangloss_api":
            raise ImportError("a client does not have " + name)


sys.meta_path.insert(0, Blocker())

from pangloss_core import ClientSettings

ClientSettings(INSTALLED_APPS=APPS, STORAGE="pangloss_sdk.storage:api")
for app in APPS:
    root = importlib.import_module(app)
    for name in getattr(root, "__all__", ()):
        getattr(root, name)
    try:
        importlib.import_module(app + ".models")
    except ModuleNotFoundError as error:
        if error.name != app + ".models":
            raise

from pangloss_models import initialise

initialise()
assert "pangloss_api" not in sys.modules
print("imported without the API")
"""


def pyproject(distribution: str) -> dict:
    with open(PACKAGES / distribution / "pyproject.toml", "rb") as file:
        return tomllib.load(file)["project"]


def names(requirements: list[str]) -> set[str]:
    return {r.split("[")[0].split(">")[0].split("=")[0].strip() for r in requirements}


def test_the_api_is_an_extra_of_the_add_ons_not_a_dependency():
    for distribution in API_AS_AN_EXTRA:
        project = pyproject(distribution)
        assert "pangloss-api" not in names(project["dependencies"]), distribution
        assert project["optional-dependencies"]["server"] == ["pangloss-api"], (
            distribution
        )
    for distribution in NEVER_DEPENDED:
        assert "pangloss-api" not in names(pyproject(distribution)["dependencies"]), (
            distribution
        )


def test_a_client_imports_the_add_ons_models_without_the_api():
    apps = [d.replace("-", "_") for d in [*API_AS_AN_EXTRA, *NEVER_DEPENDED]]
    done = subprocess.run(
        [sys.executable, "-c", f"APPS = {apps!r}\n{SCRIPT}"],
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert done.returncode == 0, done.stderr
    assert "imported without the API" in done.stdout
