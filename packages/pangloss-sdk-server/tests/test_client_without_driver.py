"""A client of an SDK has no database driver (`neo4j`) and no backend: what its models import, and `initialise()` as a
client, must not need one. Each app of the workspace that a client may have is imported (its root, every public name
but those that are the server's, its `models`), models are declared with what the apps check at `initialise()` (a
network view of derived edges, which once asked `pangloss_derived.read`, which imports the driver), and the models are
made, in a process where the driver cannot be imported"""

import subprocess
import sys
from pathlib import Path

PACKAGES = Path(__file__).resolve().parents[2]

# (the apps a client may have, whose models a project's models may import)
CLIENT_APPS = [
    "pangloss_calendar",
    "pangloss_compare",
    "pangloss_criteria",
    "pangloss_dates",
    "pangloss_dates_vectors",
    "pangloss_derived",
    "pangloss_fastrp",
    "pangloss_learn",
    "pangloss_library",
    "pangloss_names",
    "pangloss_network",
    "pangloss_rdf",
    "pangloss_reconcile",
    "pangloss_review",
    "pangloss_typology",
    "pangloss_vectors",
    "pangloss_zotero",
    "pangloss_core",
    "pangloss_models",
    "pangloss_sdk",
]

# (packages only a server has, or that are not imported by models: `pangloss_sdk_server.closure.SERVER_ONLY` and the
# like. A new package goes in one list or the other)
NOT_ON_A_CLIENT = {
    "pangloss_admin",
    "pangloss_api",
    "pangloss_cli",
    "pangloss_cypher",
    "pangloss_framework",
    "pangloss_history",
    "pangloss_interface",
    "pangloss_lsp",
    "pangloss_memgraph",
    "pangloss_neo4j",
    "pangloss_sdk_server",
    "pangloss_testing",
    "pangloss_users",
    "pydantic_meta_kit",
}

# (public names that are the server's: the workers and what runs them, never asked by models)
SERVER_NAMES = {
    "pangloss_criteria": {
        "CriteriaWorkerBusy",
        "Rebuilt",
        "idle",
        "rebuild",
        "rewrite",
        "run_pending",
    },
    "pangloss_vectors": {"idle", "run_pending"},
}

SCRIPT = """
import importlib, sys
from typing import Annotated

DRIVERS = {"neo4j", "gqlalchemy", "pangloss_memgraph", "pangloss_neo4j"}


class Blocker:
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] in DRIVERS:
            raise ImportError("a client does not have " + name)


sys.meta_path.insert(0, Blocker())

from pangloss_core import ClientSettings

ClientSettings(INSTALLED_APPS=APPS, STORAGE="pangloss_sdk.storage:api")
for app in APPS:
    root = importlib.import_module(app)
    for name in getattr(root, "__all__", ()):
        if name not in SERVER_NAMES.get(app, ()):
            getattr(root, name)
    try:
        importlib.import_module(app + ".models")
    except ModuleNotFoundError as error:
        if error.name != app + ".models":
            raise

from pangloss_derived import DerivedEdge, Object, Subject, Var, rule
from pangloss_derived.network import DerivedEdges
from pangloss_models import Document, Entity, initialise
from pangloss_network import EgoNetwork, NetworkMeta


class Person(Entity):
    _network_meta = NetworkMeta(
        views=[EgoNetwork("relations", source=DerivedEdges(classes=["LordOf"]))]
    )


class Commendation(Document):
    vassal: Person
    lord: Person


class LordOf(DerivedEdge):
    lord: Annotated[Person, Subject()]
    man: Annotated[Person, Object(reverse_name="man_of")]


@rule()
def lord_of(lord: Var[Person], man: Var[Person]):
    return LordOf.Derive(lord=lord, man=man).when(Commendation.Where(vassal=man, lord=lord))


initialise()
assert not [m for m in sys.modules if m.split(".")[0] in DRIVERS]
print("fine")
"""


def test_every_package_is_said_to_be_a_client_s_or_not():
    found = {
        path.name.replace("-", "_")
        for path in PACKAGES.iterdir()
        if (path / "pyproject.toml").exists()
    }
    assert found - set(CLIENT_APPS) - NOT_ON_A_CLIENT == set()


def test_the_apps_and_initialise_need_no_database_driver_on_a_client(tmp_path):
    script = f"APPS = {CLIENT_APPS!r}\nSERVER_NAMES = {SERVER_NAMES!r}\n" + SCRIPT
    result = subprocess.run(
        [sys.executable, "-I", "-c", script],
        capture_output=True,
        text=True,
        cwd=tmp_path,
    )
    assert result.returncode == 0, result.stderr[-3000:]
    assert result.stdout.strip() == "fine"
