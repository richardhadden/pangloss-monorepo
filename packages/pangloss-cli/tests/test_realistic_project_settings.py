"""A project's settings shaped like the demo's (`pangloss-demo/pangloss_demo/settings.py`: the same fields and apps, with
made-up values; the demo itself is only read, with `ast`, to hold this to it), with a `.env` and every framework app
installed: making them says nothing, and the models are initialised (`pangloss check`, as the server does at its
start) with no error and no warning of the settings but the one for a name in `.env` that no one declares, which
names the name and not its value.

No database: the command runs as a process of its own."""

import ast
import json
import os
import subprocess
import sys
import warnings
from pathlib import Path

from cli_support import write
from pangloss_core import PanglossSettingsWarning
from pangloss_core import settings as core_settings

ROOT = Path(__file__).resolve().parents[3]
DEMO_SETTINGS = ROOT / "pangloss-demo" / "pangloss_demo" / "settings.py"
PACKAGES = ROOT / "packages"
PANGLOSS = Path(sys.executable).parent / "pangloss"

UNDECLARED = "fake-undeclared-3b9d"
FAKES = "fake-realistic-3b9d"

# Every app of the framework: the packages with models, settings, commands or routes of their own, as a project lists
# them (the demo's, and those it leaves out)
APPS = [
    "pangloss_memgraph",
    "pangloss_users",
    "pangloss_api",
    "pangloss_dates",
    "pangloss_calendar",
    "pangloss_typology",
    "pangloss_review",
    "pangloss_derived",
    "pangloss_library",
    "pangloss_criteria",
    "pangloss_vectors",
    "pangloss_fastrp",
    "pangloss_names",
    "pangloss_reconcile",
    "pangloss_dates_vectors",
    "pangloss_compare",
    "pangloss_network",
    "realistic_app",
    "pangloss_interface",
    "pangloss_history",
    "pangloss_sdk_server",
    "pangloss_zotero",
    "pangloss_rdf",
    "pangloss_admin",
]

SETTINGS = f"""
    from typing import Annotated

    from pangloss_core import BaseSettings
    from pangloss_memgraph import MemgraphDatabaseSettings
    from pydantic import AnyHttpUrl
    from pydantic_settings import NoDecode


    class Settings(BaseSettings[MemgraphDatabaseSettings]):
        PROJECT_NAME: str = "realistic"
        BACKEND_CORS_ORIGINS: Annotated[list[str], NoDecode] = ["http://localhost:5173"]
        INSTALLED_APPS: list[str] = {APPS!r}
        STORAGE: str | None = "pangloss_memgraph:storage"
        DATABASE: MemgraphDatabaseSettings = MemgraphDatabaseSettings(
            DB_URL="bolt://localhost:1",
            DB_USERNAME="user",
            DB_PASSWORD="{FAKES}-password",
            DATABASE_NAME="memgraph",
        )
        DATES_DEFAULT_CALENDAR: str = "julian"
        DATES_EARLIEST_YEAR: int = 700
        DATES_OPEN_END_YEAR: int = 900
        CALENDAR_DEFAULT: str = "julian"
        CALENDAR_FIRST_YEAR: int = 730
        CALENDAR_LAST_YEAR: int = 830
        CALENDAR_FIELDS: list[str] | None = ["Statement.date", "Source.written"]
        DERIVED_USER: str = "realistic-derived"
        VECTORS_PROFILES: dict[str, dict[str, float]] = {{
            "who": {{"name": 1, "graph": 0.25}},
            "when": {{"graph": 1, "class": 0.1, "time": 0.5}},
            "what_happened": {{"actual": 1, "class": 0.1}},
        }}
        VECTORS_EXCLUDE: list[str] = ["ResearchNote"]
        VECTORS_INCLUDE: list[str] = ["Unreconciled"]
        NAMES_VARIANTS: str | None = "name_variants.csv"
        RECONCILE_PROFILE: str | None = "who"
        RECONCILE_SUGGEST_WITH: str | None = "realistic_app.judges:judge"
        COMPARE_PROFILE: str | None = "who"
        COMPARE_LEARN_FROM: int = 10
        INTERFACE_LANGUAGES: list[str] = ["en", "de", "fr"]
        ENTITY_BASE_URL: AnyHttpUrl = AnyHttpUrl("http://example.org/entity/")
        RDF_HTML_URL: AnyHttpUrl | None = AnyHttpUrl("http://localhost:5173")
        RDF_LICENSE: AnyHttpUrl | None = AnyHttpUrl("https://creativecommons.org/licenses/by/4.0/")
        RDF_PREFIX: str | None = "real"
        AUTHJWT_SECRET_KEY: str
        ZOTERO_API_KEY: str | None = None
        ZOTERO_LIBRARIES: list[str] = []


    Settings()
"""

MODELS = """
    from pangloss_dates import Date
    from pangloss_models import Document, Entity


    class Person(Entity):
        pass


    class Source(Entity):
        written: Date | None = None


    class Statement(Document):
        _meta = Document.Meta(abstract=True)
        date: Date | None = None
        person: Person


    class Birth(Statement):
        pass


    class ResearchNote(Document):
        text: str
"""


def demo_class() -> tuple[list[str], set[str]]:
    """The demo's INSTALLED_APPS and the names of the fields its class declares, read from the source"""
    tree = ast.parse(DEMO_SETTINGS.read_text(encoding="utf-8"))
    settings = next(
        node
        for node in tree.body
        if isinstance(node, ast.ClassDef) and node.name == "Settings"
    )
    fields: set[str] = set()
    apps: list[str] = []
    for statement in settings.body:
        if isinstance(statement, ast.AnnAssign) and isinstance(
            statement.target, ast.Name
        ):
            fields.add(statement.target.id)
            if statement.target.id == "INSTALLED_APPS" and statement.value is not None:
                apps = ast.literal_eval(statement.value)
    return apps, fields


def write_project(root: Path) -> None:
    write(root, "realistic_project/__init__.py", "")
    write(root, "realistic_project/settings.py", SETTINGS)
    write(root, "realistic_project/name_variants.csv", "Johannes,Hans,Jan\n")
    write(root, "realistic_app/__init__.py", "")
    write(root, "realistic_app/models.py", MODELS)
    write(root, "realistic_app/judges.py", "def judge(asked):\n    return None\n")
    write(
        root,
        "pyproject.toml",
        '[tool.pangloss]\nsettings = "realistic_project.settings"\n',
    )
    write(
        root,
        ".env",
        f"AUTHJWT_SECRET_KEY={FAKES}-jwt-key-of-a-decent-length\n"
        f"ZOTERO_API_KEY={FAKES}-zotero\n"
        f"NOT_DECLARED_BY_ANYONE={UNDECLARED}\n",
    )


def test_the_shape_is_the_demo_s():
    apps, fields = demo_class()
    assert set(apps) - {"demo_app"} <= set(APPS)
    written = {
        line.strip().split(":", 1)[0]
        for line in SETTINGS.splitlines()
        if line.startswith("    " * 2) and ":" in line and line.strip()[:1].isupper()
    }
    assert fields <= written, fields - written
    # (every framework package with settings of its own is installed)
    with_settings = {
        path.parent.name
        for path in PACKAGES.glob("*/src/*/settings.py")
        if path.parent.name not in {"pangloss_core", "pangloss_sdk"}
    }
    assert with_settings <= set(APPS), with_settings - set(APPS)


def test_the_settings_are_made_and_read_with_one_warning_at_initialise(
    workdir, monkeypatch
):
    write_project(workdir)
    sys.path.insert(0, str(workdir))
    for name in list(os.environ):
        if name in {"AUTHJWT_SECRET_KEY", "ZOTERO_API_KEY"} or name.startswith(
            ("ZOTERO_", "DB_", "DATABASE_")
        ):
            monkeypatch.delenv(name)
    with warnings.catch_warnings():
        # (made: nothing said, nothing refused)
        warnings.simplefilter("error")
        import realistic_project.settings  # noqa: F401

    from pangloss_models.model_registry import check_declared_settings

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        # (what `initialise()` does first)
        check_declared_settings()
    told = [str(w.message) for w in caught]
    assert [w.category for w in caught] == [PanglossSettingsWarning]
    assert told[0].startswith("NOT_DECLARED_BY_ANYONE is set in .env")
    assert UNDECLARED not in told[0] and FAKES not in told[0]
    made = core_settings.get_settings()
    # (read as given)
    assert made.ZOTERO_API_KEY == f"{FAKES}-zotero"
    assert made.CALENDAR_FIRST_YEAR == 730


def test_the_models_are_initialised_with_every_app_and_only_that_warning(tmp_path):
    write_project(tmp_path)
    done = subprocess.run(
        [str(PANGLOSS), "check", "--json"],
        cwd=tmp_path,
        env={"PATH": os.environ.get("PATH", ""), "HOME": str(tmp_path)},
        capture_output=True,
        text=True,
        timeout=300,
    )
    said = done.stdout + done.stderr
    assert done.returncode == 0, said
    found = json.loads(done.stdout.strip().rsplit("\n", 1)[-1])["diagnostics"]
    errors = [d["message"] for d in found if d["severity"] == "error"]
    assert errors == []
    # (the rest are what no migration has made yet: this project has none)
    warned = [
        d["message"]
        for d in found
        if d["severity"] == "warning"
        and not d["message"].startswith("Not in a migration yet")
    ]
    assert len(warned) == 1, warned
    assert warned[0].startswith("NOT_DECLARED_BY_ANYONE is set in .env")
    assert UNDECLARED not in said and FAKES not in said
