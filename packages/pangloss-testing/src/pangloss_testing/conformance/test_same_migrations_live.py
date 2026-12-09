"""Whether the database is still the one a process loaded its models for (`SameMigrations`, which the background
workers and the API server's watch ask): a migration applied since it started that its code did not have, or one it
started with that is taken back, is said; one its code has is not"""

import pytest
from pangloss_models.migrations import Migration
from pangloss_models.migrations.files import EMPTY_SNAPSHOT
from pangloss_models.migrations.startup import SameMigrations
from pangloss_testing.under_test import migration_backend as backend

pytestmark = pytest.mark.asyncio(loop_scope="session")


def migration(name: str) -> Migration:
    return Migration(app="sameapp", name=name, changes=())


async def test_a_migration_applied_or_taken_back_since_the_start_is_said(
    db_driver, clear_database
):
    await backend.ensure_ready()
    first = migration("0001_initial")
    await backend.apply([first], EMPTY_SNAPSHOT, fake=True)

    same = SameMigrations(backend, [])
    await same.start()
    assert same.at_start == {("sameapp", "0001_initial")}
    assert await same.changed() is None

    # (newer code applies a migration this process's code does not have)
    second = migration("0002_more")
    await backend.apply([second], EMPTY_SNAPSHOT, fake=True)
    assert await same.changed() == "sameapp.0002_more applied"

    # (and takes the first back)
    await backend.unapply([second, first], EMPTY_SNAPSHOT, fake=True)
    assert await same.changed() == "sameapp.0001_initial taken back"


async def test_a_migration_the_code_has_is_not_a_change(db_driver, clear_database):
    """(a process started with a migration pending, which is then applied: its models are already that)"""
    await backend.ensure_ready()
    same = SameMigrations(backend, [])
    same.known = frozenset({("sameapp", "0001_initial")})
    await same.start()
    assert same.at_start == frozenset()
    await backend.apply([migration("0001_initial")], EMPTY_SNAPSHOT, fake=True)
    assert await same.changed() is None
