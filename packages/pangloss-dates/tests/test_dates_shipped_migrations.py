"""The Julian and Gregorian families are apps of their own (`pangloss_dates.julian`, `pangloss_dates.gregorian`), turned
on in `INSTALLED_APPS`: a project that turns none on has none of their classes, and one that turns them on has them from
the families' own migrations. Either way, `makemigrations` writes nothing into `pangloss_dates`, a family or
`pangloss_calendar`, only into the project's app"""

import json
import subprocess
import sys
import textwrap

import pytest

# (run alone: the models of this test session are not those of a project. The structure is Memgraph's, made without
# a connection, as `pangloss_memgraph`'s `test_shipped_migrations.py` makes it)
CHECK = textwrap.dedent(
    """
    import importlib, json, sys
    from types import ModuleType

    from pangloss_core import BaseSettings
    from pangloss_memgraph import MemgraphDatabaseSettings
    from pangloss_memgraph.databases.memgraph import migration_backend
    from pangloss_memgraph.databases.memgraph.database import Database
    from pangloss_models import Document, initialise
    from pangloss_models.exceptions import PanglossMigrationError
    from pangloss_models.migrations import build_snapshot
    from pangloss_models.migrations.files import graph_of
    from pangloss_models.migrations.planner import plan
    from pangloss_models.migrations.startup import structure_of

    from pangloss_dates import models

    apps, used = json.loads(sys.argv[1]), json.loads(sys.argv[2])

    class Settings(BaseSettings[MemgraphDatabaseSettings]):
        PROJECT_NAME: str = "Dates"
        BACKEND_CORS_ORIGINS: list = []
        INSTALLED_APPS: list[str] = apps
        STORAGE: str | None = "pangloss_memgraph:storage"
        DATABASE: MemgraphDatabaseSettings = MemgraphDatabaseSettings(
            DB_URL="bolt://localhost:1", DB_USERNAME="x", DB_PASSWORD="x", DATABASE_NAME="x"
        )
        INTERFACE_LANGUAGES: list[str] = []
        DEFAULT_INTERFACE_LANGUAGE: str = "en"
        AUTHJWT_SECRET_KEY: str = "a secret for the tests, of a decent length"
        ENTITY_BASE_URL: str = "http://test.com/"

    Database(settings=Settings())  # (it does not connect)
    for app in apps:  # (as `pangloss` imports them)
        try:
            importlib.import_module(f"{app}.models")
        except ModuleNotFoundError:
            pass

    # (a project's app, with a field of every date class of the modules it uses)
    sources = [models, *(importlib.import_module(name).models for name in used)]
    classes = [
        getattr(source, name)
        for source in sources
        for name in dir(source)
        if isinstance(getattr(source, name), type)
        and issubclass(getattr(source, name), models.Date)
        and getattr(source, name).__module__ == source.__name__
    ]
    project = ModuleType("datesproject")
    project.__path__ = []
    sys.modules["datesproject"] = project
    module = ModuleType("datesproject.models")
    sys.modules["datesproject.models"] = module
    annotations = {f"when_{cls.__name__.lower()}": cls | None for cls in classes}
    module.Dated = type(
        "Dated",
        (Document,),
        {"__module__": "datesproject.models", "__annotations__": annotations, **{n: None for n in annotations}},
    )

    apps = [*apps, "datesproject"]
    initialise()
    snapshot = build_snapshot(structure_of(migration_backend))
    fields = {f["name"]: f for f in snapshot["models"]["Dated"]["fields"]}
    try:
        result = plan(graph_of(apps), snapshot, apps)
    except PanglossMigrationError as error:
        print(json.dumps({"error": str(error)}))
        raise SystemExit
    print(json.dumps({
        "classes": len(classes),
        "into": sorted({m.app for m in result.migrations}),
        "changes": [c.describe() for m in result.migrations for c in m.changes if m.app != "datesproject"],
        "date_takes": sorted(fields["when_date"]["types"]),
        "models": sorted(snapshot["models"]),
    }))
    """
)

BASE = ["pangloss_memgraph", "pangloss_dates"]


def planned(tmp_path, apps: list[str], used: list[str]) -> dict:
    script = tmp_path / "check.py"
    script.write_text(CHECK)
    done = subprocess.run(
        [sys.executable, str(script), json.dumps(apps), json.dumps(used)],
        capture_output=True,
        text=True,
        cwd=tmp_path,
        check=False,
    )
    assert done.returncode == 0, done.stderr[-2000:]
    return json.loads(done.stdout.strip().splitlines()[-1])


PLAIN = [
    "DateRange",
    "EDTFDate",
    "ExactDate",
    "OngoingDate",
    "Period",
    "Recurrence",
    "UnknownDate",
]


def test_a_project_without_a_family_has_none_of_its_classes(tmp_path):
    found = planned(tmp_path, BASE, [])
    assert found["classes"] == 8
    assert found["into"] == ["datesproject"], found
    # (a date field takes the plain kinds only)
    assert found["date_takes"] == PLAIN
    assert not [m for m in found["models"] if m.startswith(("Julian", "Gregorian"))]


@pytest.mark.parametrize(
    "families",
    [["julian"], ["gregorian"], ["julian", "gregorian"]],
    ids=["julian", "gregorian", "both"],
)
def test_a_family_turned_on_comes_from_its_own_migrations(tmp_path, families):
    apps = [*BASE, *(f"pangloss_dates.{family}" for family in families)]
    found = planned(tmp_path, apps, [f"pangloss_dates.{f}" for f in families])
    assert found["classes"] == 8 * (len(families) + 1)
    # (nothing is written into the package, a family, or any app but the project's)
    assert found["into"] == ["datesproject"], found
    assert found["changes"] == []
    # (a plain date field takes the family's kinds too, as subclasses of its own)
    for family in families:
        name = family.capitalize()
        assert f"{name}ExactDate" in found["date_takes"]


def test_with_the_calendar_nothing_is_written_into_it_either(tmp_path):
    apps = [
        *BASE,
        "pangloss_dates.julian",
        "pangloss_dates.gregorian",
        "pangloss_calendar",
    ]
    found = planned(
        tmp_path, apps, ["pangloss_dates.julian", "pangloss_dates.gregorian"]
    )
    assert found["into"] == ["datesproject"], found


def test_a_family_used_but_not_turned_on_is_said(tmp_path):
    found = planned(tmp_path, BASE, ["pangloss_dates.julian"])
    assert "error" in found, found
    assert "pangloss_dates.julian" in found["error"]
    assert "INSTALLED_APPS" in found["error"]
