"""The first migration of an app follows the first migration of the database backend's app (its indexes and
constraints are there before any app's migration relies on them), without a file naming the backend's app: a project
may run on either backend"""

import importlib
import sys

import pytest
from pangloss_models.migrations import Migration
from pangloss_models.migrations import changes as c
from pangloss_models.migrations.files import (
    MigrationGraph,
    graph_of,
    is_backend_app,
    squash,
)
from pangloss_models.migrations.history import pending, problems, to_unapply

INDEX = {"kind": "label+property", "label": "Thing", "properties": ["id"]}


def migration(app: str, name: str, *dependencies: tuple[str, str]) -> Migration:
    return Migration(app=app, name=name, changes=(), dependencies=dependencies)


def keys(migrations) -> list[str]:
    return [str(m) for m in migrations]


def graph(*migrations: Migration, backends=("db",)) -> MigrationGraph:
    return MigrationGraph.of(list(migrations), backends=backends)


def test_the_first_migration_of_every_app_follows_the_backends_first():
    found = graph(
        migration("aaa", "0001_initial"),
        migration("aaa", "0002_more"),
        migration("zzz", "0001_initial"),
        migration("db", "0001_initial"),
        migration("db", "0002_index"),
    )
    order = keys(found.order())
    # (without the rule, `aaa` sorts before `db`)
    assert order.index("db.0001_initial") < order.index("aaa.0001_initial")
    assert order.index("db.0001_initial") < order.index("zzz.0001_initial")
    # (only the first: the backend's later migrations are not put before the apps')
    assert found.parents(found.migrations[("aaa", "0002_more")]) == [
        ("aaa", "0001_initial")
    ]
    assert found.parents(found.migrations[("aaa", "0001_initial")]) == [
        ("db", "0001_initial")
    ]
    # (what the files say: nothing)
    assert found.parents(found.migrations[("aaa", "0001_initial")], declared=True) == []
    assert found.parents(found.migrations[("db", "0001_initial")]) == []


def test_without_a_backends_app_nothing_is_added():
    found = graph(
        migration("aaa", "0001_initial"), migration("zzz", "0001_initial"), backends=()
    )
    assert keys(found.order()) == ["aaa.0001_initial", "zzz.0001_initial"]
    # (a backend's app that is named but has no migrations here)
    found = graph(migration("aaa", "0001_initial"), backends=("db",))
    assert found.parents(found.migrations[("aaa", "0001_initial")]) == []


def test_a_dependency_the_file_names_is_kept_beside_it():
    found = graph(
        migration("aaa", "0001_initial", ("zzz", "0001_initial")),
        migration("zzz", "0001_initial"),
        migration("db", "0001_initial"),
    )
    assert found.parents(found.migrations[("aaa", "0001_initial")]) == [
        ("zzz", "0001_initial"),
        ("db", "0001_initial"),
    ]
    assert keys(found.order()) == [
        "db.0001_initial",
        "zzz.0001_initial",
        "aaa.0001_initial",
    ]


def test_a_squashed_first_migration_of_the_backend_is_followed():
    squashed = Migration(
        app="db",
        name="0001_squashed_0002_index",
        changes=(),
        replaces=(("db", "0001_initial"), ("db", "0002_index")),
    )
    found = graph(migration("aaa", "0001_initial"), squashed)
    assert found.parents(found.migrations[("aaa", "0001_initial")]) == [squashed.key]


def test_pending_migrations_come_in_that_order():
    found = graph(
        migration("aaa", "0001_initial"),
        migration("db", "0001_initial"),
    )
    assert keys(pending(found, {})) == ["db.0001_initial", "aaa.0001_initial"]


def test_an_app_migrated_before_the_backends_is_not_a_fault():
    """(a database whose app's first migration was applied before the backend's app was installed, or before its
    first migration was put first: `migrate` applies the backend's, and nothing is said to be wrong)"""
    found = graph(
        migration("aaa", "0001_initial"),
        migration("db", "0001_initial"),
    )
    applied = {("aaa", "0001_initial"): {"status": "applied", "checksum": None}}
    assert problems(found, applied) == []
    assert keys(pending(found, applied)) == ["db.0001_initial"]


def test_undoing_the_backends_first_undoes_the_apps_that_follow_it():
    found = graph(
        migration("aaa", "0001_initial"),
        migration("db", "0001_initial"),
    )
    applied = {
        key: {"status": "applied", "checksum": None}
        for key in (("aaa", "0001_initial"), ("db", "0001_initial"))
    }
    assert keys(to_unapply(found, applied, "db", None)) == [
        "aaa.0001_initial",
        "db.0001_initial",
    ]


def test_a_squashed_run_from_an_apps_start_does_not_name_the_backend():
    add = c.AddIndex(index=INDEX)
    remove = c.RemoveIndex(index=INDEX)
    found = graph(
        Migration(app="aaa", name="0001_initial", changes=(add,)),
        Migration(app="aaa", name="0002_drop", changes=(remove,)),
        migration("db", "0001_initial"),
    )
    squashed = squash(found, "aaa", "0001", "0002")
    assert squashed.dependencies == ()


@pytest.fixture
def apps(tmp_path, monkeypatch):
    """Two importable apps with a migration each: `firstdb`, which says it is a backend's, and `laterapp`"""
    for app, says in (("firstdb", "BACKEND = True\n"), ("laterapp", "")):
        package = tmp_path / app
        (package / "migrations").mkdir(parents=True)
        (package / "__init__.py").write_text("")
        (package / "migrations" / "__init__.py").write_text(says)
        (package / "migrations" / "0001_initial.py").write_text(
            "from pangloss_models.migrations import changes_from_data\n\n"
            "dependencies = []\nschema_hash = ''\nchanges = changes_from_data([])\n"
        )
    monkeypatch.syspath_prepend(str(tmp_path))
    importlib.invalidate_caches()
    yield
    for name in [n for n in sys.modules if n.split(".")[0] in ("firstdb", "laterapp")]:
        del sys.modules[name]


def test_an_app_says_it_is_a_backends_in_its_migrations_package(apps):
    assert is_backend_app("firstdb")
    assert not is_backend_app("laterapp")
    assert not is_backend_app("an_app_that_is_not_there")
    # (whatever the order of INSTALLED_APPS)
    found = graph_of(["laterapp", "firstdb"])
    assert found.backends == ("firstdb",)
    assert keys(found.order()) == ["firstdb.0001_initial", "laterapp.0001_initial"]


@pytest.mark.parametrize("backend", ["pangloss_memgraph", "pangloss_neo4j"])
def test_the_shipped_backends_come_before_the_library_packages(backend):
    """(`pangloss_library` and `pangloss_dates`, as they are on disk: their first migrations name no backend, and
    follow either's)"""
    assert is_backend_app(backend)
    found = graph_of(["pangloss_dates", "pangloss_library", backend])
    order = keys(found.order())
    first = f"{backend}.0001_initial"
    assert order[0] == first
    for app in ("pangloss_dates", "pangloss_library"):
        initial = found.migrations[(app, "0001_initial")]
        assert initial.dependencies == ()
        assert found.parents(initial) == [(backend, "0001_initial")]
