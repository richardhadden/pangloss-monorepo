"""`squashmigrations` and `cleanmigrations` on a database that has had every migration, and in a project of several
apps, where a migration of one app depends on a migration of another that is squashed and deleted (the smoke test of
2026-10-21 covered neither). The fake backend of `test_migrations_cli` is enough: what is applied, pending or listed
is worked out from the files and the record, which the fake keeps. What a real database does with the record of a
squashed migration is in the conformance test `test_migrations_squashed_apps.py`."""

import sys
from pathlib import Path

import pytest
from cli_support import write
from pangloss_models import ModelRegistry
from test_migrations_cli import (
    FAKE_MIGRATION_BACKEND,
    V1,
    V1_NICKNAME,
    V1_NICKNAME_BORN,
    backend,
    invoke,
)


@pytest.fixture(autouse=True)
def clean_registry():
    ModelRegistry._reset()
    yield
    ModelRegistry._reset()


@pytest.fixture(autouse=True)
def data_is_readable(monkeypatch):
    """(the fake database has no data to read: `migrate` reads it with the models after applying)"""
    import pangloss_cli.migrations as module

    async def nothing_to_read(types=None, limit=None, **_):
        from pangloss_models.migrations.check import DataCheck

        return DataCheck()

    monkeypatch.setattr(module, "check_data", nothing_to_read)


@pytest.fixture(autouse=True)
def undoing_takes_the_records_of_what_it_replaces(project: Path):
    """(the fake's `unapply` removes the record of the migration undone only; the real one, `pangloss_cypher.migrations
    .record.unapply`, removes those of the migrations a squashed one replaces too: the record of a database that had
    the originals is theirs)"""
    write(
        project,
        "fakedb/migration_backend.py",
        FAKE_MIGRATION_BACKEND.replace(
            "del APPLIED[migration.key]",
            "for key in (migration.key, *migration.replaces): APPLIED.pop(key, None)",
        ),
    )


LETTERS = """
    from pangloss_models import Document

    from fakeapp.models import Person

    class Letter(Document):
        writer: Person
"""


def set_models(project: Path, fakeapp: str, plainapp: str | None = None) -> None:
    """Change the models of the apps, as editing their models.py between two commands does (the letters of
    `plainapp` import `fakeapp`'s people, so both are read again)"""
    write(project, "fakeapp/models.py", fakeapp)
    if plainapp is not None:
        write(project, "plainapp/models.py", plainapp)
    ModelRegistry._reset()
    for name in list(sys.modules):
        if name.startswith(("fakeapp.models", "plainapp.models")):
            del sys.modules[name]


def files_of(project: Path, app: str) -> list[str]:
    folder = project / app / "migrations"
    return sorted(p.name for p in folder.glob("0*.py")) if folder.exists() else []


def applied_names() -> list[str]:
    return [f"{app}.{name}" for app, name in backend().APPLIED]


@pytest.fixture
def every_migration_applied(project: Path):
    """Three migrations of `fakeapp`, all applied"""
    set_models(project, V1)
    assert invoke("makemigrations")[0] == 0
    set_models(project, V1_NICKNAME)
    assert invoke("makemigrations")[0] == 0
    set_models(project, V1_NICKNAME_BORN)
    assert invoke("makemigrations")[0] == 0
    exit_code, output = invoke("migrate")
    assert exit_code == 0, output
    assert len(backend().APPLIED) == 3
    return project


def test_squashed_and_cleaned_on_a_database_that_had_them_all(
    every_migration_applied: Path,
):
    project = every_migration_applied
    originals = [f[:-3] for f in files_of(project, "fakeapp")]
    assert invoke("squashmigrations", "fakeapp", "0001", "0003")[0] == 0

    exit_code, output = invoke("cleanmigrations", "--yes")
    assert exit_code == 0, output
    assert "Deleted 3 files" in output and "this database is part way" not in output
    squashed = files_of(project, "fakeapp")
    assert len(squashed) == 1 and "0001_squashed_0003" in squashed[0]
    assert "Nothing to delete" in invoke("cleanmigrations")[1]

    # the record is still the originals', and nothing is to be done
    exit_code, output = invoke("migrate")
    assert exit_code == 0 and "Nothing to apply" in output, output
    assert applied_names() == [f"fakeapp.{name}" for name in originals]
    exit_code, output = invoke("showmigrations")
    assert exit_code == 0, output
    assert "[X] 0001_squashed_0003" in output and "no file" not in output
    assert "No changes" in invoke("makemigrations")[1]

    # the next migration follows the squashed one, and is the only one applied
    set_models(
        project,
        V1_NICKNAME_BORN.replace(
            "born: int | None", "born: int | None\n        age: int | None"
        ),
    )
    assert invoke("makemigrations")[0] == 0
    fourth = next(f[:-3] for f in files_of(project, "fakeapp") if f.startswith("0004_"))
    exit_code, output = invoke("migrate")
    assert exit_code == 0, output
    assert applied_names() == [f"fakeapp.{name}" for name in [*originals, fourth]]

    # going back over the squashed one undoes it as one, and takes the originals' records with it
    exit_code, output = invoke("migrate", "fakeapp", "zero", "--plan")
    assert exit_code == 0, output
    assert fourth in output and "0001_squashed_0003" in output
    exit_code, output = invoke("migrate", "fakeapp", "zero", "--no-backup", "--yes")
    assert exit_code == 0, output
    undone = [call[1] for call in backend().CALLS if call[0] == "unapply"]
    assert undone == [fourth, squashed[0][:-3]]
    assert backend().APPLIED == {}

    # (and a new database, or this one now, has the squashed one and the one after)
    assert invoke("migrate")[0] == 0
    assert applied_names() == [f"fakeapp.{squashed[0][:-3]}", f"fakeapp.{fourth}"]


@pytest.fixture
def two_apps(project: Path):
    """`plainapp`'s letters are written by `fakeapp`'s people: its first migration depends on `fakeapp`'s first, which
    a squash of `fakeapp` replaces. All applied."""
    set_models(project, V1)
    assert invoke("makemigrations")[0] == 0
    set_models(project, V1_NICKNAME, LETTERS)
    exit_code, output = invoke("makemigrations")
    assert exit_code == 0, output
    assert len(files_of(project, "fakeapp")) == 2
    assert files_of(project, "plainapp") == ["0001_initial.py"]
    # (the letters depend on the migration that made `Person`, which the squash replaces)
    assert (
        "dependencies = [['fakeapp', '0001_initial']]"
        in (project / "plainapp/migrations/0001_initial.py").read_text()
    )
    set_models(project, V1_NICKNAME_BORN, LETTERS)
    assert invoke("makemigrations")[0] == 0
    assert len(files_of(project, "fakeapp")) == 3
    exit_code, output = invoke("migrate")
    assert exit_code == 0, output
    assert len(backend().APPLIED) == 4
    return project


def test_an_app_squashed_and_cleaned_under_another_that_depends_on_its_originals(
    two_apps: Path,
):
    project = two_apps
    assert invoke("squashmigrations", "fakeapp", "0001", "0003")[0] == 0
    exit_code, output = invoke("cleanmigrations", "fakeapp", "--yes")
    assert exit_code == 0, output
    assert "Deleted 3 files" in output
    squashed = files_of(project, "fakeapp")[0][:-3]
    assert "0001_squashed_0003" in squashed
    assert files_of(project, "plainapp") == ["0001_initial.py"]

    # (`plainapp` still names the original it depends on, which the squashed one stands for)
    exit_code, output = invoke("migrate")
    assert exit_code == 0 and "Nothing to apply" in output, output
    exit_code, output = invoke("showmigrations")
    assert exit_code == 0, output
    assert "[X] 0001_squashed_0003" in output and "[X] 0001_initial" in output
    assert "no file" not in output
    assert "No changes" in invoke("makemigrations")[1]

    # a new database applies the squashed one before what depends on it
    backend().APPLIED.clear()
    exit_code, output = invoke("migrate")
    assert exit_code == 0, output
    assert applied_names() == [f"fakeapp.{squashed}", "plainapp.0001_initial"]

    # going back over the squashed one undoes the letters first
    exit_code, output = invoke("migrate", "fakeapp", "zero", "--no-backup", "--yes")
    assert exit_code == 0, output
    undone = [call[1] for call in backend().CALLS if call[0] == "unapply"]
    assert undone == ["0001_initial", squashed]
    assert backend().APPLIED == {}


def test_a_squash_of_an_app_that_another_depends_on_part_way_keeps_the_originals(
    two_apps: Path,
):
    """(a database that has `fakeapp`'s first two and the letters, but not its third, is part way through the squash:
    nothing is deleted, and it goes on with the originals)"""
    project = two_apps
    third = files_of(project, "fakeapp")[2][:-3]
    del backend().APPLIED[("fakeapp", third)]
    assert invoke("squashmigrations", "fakeapp", "0001", "0003")[0] == 0

    exit_code, output = invoke("cleanmigrations", "--yes")
    assert exit_code == 0, output
    assert "this database is part way" in output and "Nothing to delete" in output
    assert len(files_of(project, "fakeapp")) == 4

    exit_code, output = invoke("migrate")
    assert exit_code == 0, output
    assert applied_names()[-1] == f"fakeapp.{third}"
    # (and once it has them all, they can go)
    exit_code, output = invoke("cleanmigrations", "--yes")
    assert exit_code == 0 and "Deleted 3 files" in output, output


def test_squashing_the_app_that_depends_squashes_only_its_own(two_apps: Path):
    """(a squash of `plainapp` keeps its dependency on `fakeapp`; both can then be squashed and cleaned)"""
    project = two_apps
    set_models(
        project,
        V1_NICKNAME_BORN,
        LETTERS.replace("writer: Person", "writer: Person\n        sent: int | None"),
    )
    assert invoke("makemigrations")[0] == 0
    assert invoke("migrate")[0] == 0
    assert files_of(project, "plainapp")[1].startswith("0002_")

    exit_code, output = invoke("squashmigrations", "plainapp", "0002")
    assert exit_code == 0, output
    assert invoke("squashmigrations", "fakeapp", "0003")[0] == 0
    exit_code, output = invoke("cleanmigrations", "--yes")
    assert exit_code == 0 and "Deleted 5 files" in output, output
    letters = files_of(project, "plainapp")
    assert len(letters) == 1 and "squashed_0002" in letters[0]
    assert "fakeapp" in (project / "plainapp/migrations" / letters[0]).read_text()

    assert "Nothing to apply" in invoke("migrate")[1]
    assert "No changes" in invoke("makemigrations")[1]
    backend().APPLIED.clear()
    assert invoke("migrate")[0] == 0
    assert [name.split(".")[0] for name in applied_names()] == ["fakeapp", "plainapp"]
