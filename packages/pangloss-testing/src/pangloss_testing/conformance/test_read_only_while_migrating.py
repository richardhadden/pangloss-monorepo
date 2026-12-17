"""While `pangloss migrate` runs (it holds a lock) the database can be read and not written to"""

import asyncio
from typing import no_type_check

import pytest
from pangloss_models import (
    Document,
    Entity,
    PanglossReadOnlyError,
    PanglossWriteError,
    initialise,
)
from pangloss_testing.under_test import migration_backend as backend

from .helpers import count_nodes

pytestmark = pytest.mark.asyncio(loop_scope="session")


@no_type_check
async def test_nothing_is_written_while_the_lock_is_held_and_all_can_be_read(
    db_driver, clear_database
):
    class Person(Entity):
        name: str

    class Statement(Document):
        text: str

    initialise()
    person = await Person.Create(label="Ann", name="Ann").save()
    statement = await Statement.Create(label="S", text="t").save()

    await backend.ensure_ready()
    await backend.lock("someone")
    try:
        # reading is as usual
        assert (await Person.get(id=person.id)).name == "Ann"
        assert (await Statement.list(page_number=1, page_size=10)).count == 1

        # ... writing is not, whichever way
        with pytest.raises(PanglossReadOnlyError, match="being migrated"):
            await Person.Create(label="Bob", name="Bob").save()
        with pytest.raises(PanglossReadOnlyError):
            await Statement.Update(id=statement.id, label="S", text="changed").save()
        with pytest.raises(PanglossReadOnlyError):
            await Statement.delete(id=statement.id)
        assert isinstance(PanglossReadOnlyError("x"), PanglossWriteError)
        assert count_nodes(db_driver, "Person") == 1
        assert (await Statement.get(id=statement.id)).text == "t"
    finally:
        await backend.unlock()

    # once it is released, as before
    await Person.Create(label="Bob", name="Bob").save()
    assert count_nodes(db_driver, "Person") == 2


OUTSIDER: dict = {"model": None, "refused": []}


async def try_to_write(tx, state):
    """(a change of a migration, that has something else write while it runs)"""
    try:
        await OUTSIDER["model"].Create(label="Intruder", name="x").save()
    except PanglossReadOnlyError as error:
        OUTSIDER["refused"].append(error)


@no_type_check
async def test_a_migration_that_is_running_holds_the_lock(db_driver, clear_database):
    """What `pangloss migrate` does (the lock, then `apply`): a write made by a change in the middle of
    it, by something else, is refused"""
    from pangloss_models.migrations import Migration
    from pangloss_models.migrations import changes as c
    from pangloss_models.migrations.files import EMPTY_SNAPSHOT

    class Person(Entity):
        name: str

    initialise()
    OUTSIDER.update(model=Person, refused=[])

    migration = Migration(
        app="locked", name="0001_initial", changes=(c.RunPython(function=try_to_write),)
    )
    await backend.ensure_ready()
    await backend.lock()
    try:
        await backend.apply([migration], EMPTY_SNAPSHOT)
    finally:
        await backend.unlock()
    assert len(OUTSIDER["refused"]) == 1
    assert count_nodes(db_driver, "Person") == 0


class Held:
    """A write of Pangloss's (`Database.run_write`, so tagged as one) that makes a node and is held open until `go`"""

    def __init__(self) -> None:
        self.started = asyncio.Event()
        self.go = asyncio.Event()

    async def held_write(self, tx) -> None:
        await (await tx.run("CREATE (:HeldWrite {n: 1})")).consume()
        self.started.set()
        await self.go.wait()

    async def start(self) -> asyncio.Task:
        from pangloss_cypher.transactions import current

        task = asyncio.create_task(current().run_write(self.held_write))
        await asyncio.wait_for(self.started.wait(), 10)
        return task


SEEN: list[int] = []


async def count_held(tx, state):
    """(a change of a migration: how many nodes the held write made, as the migration sees them)"""
    record = await (await tx.run("MATCH (n:HeldWrite) RETURN count(n) AS n")).single()
    SEEN.append(record["n"])


def locks(db_driver) -> int:
    return count_nodes(db_driver, "PGMigrationLock")


@no_type_check
async def test_a_write_already_running_when_the_lock_is_taken_is_waited_for_and_then_the_migration_applies(
    db_driver, clear_database
):
    from pangloss_models.migrations import Migration
    from pangloss_models.migrations import changes as c
    from pangloss_models.migrations.files import EMPTY_SNAPSHOT

    SEEN.clear()
    await backend.ensure_ready()
    held = Held()
    write = await held.start()
    locking = asyncio.create_task(backend.lock("someone", wait_for=30))
    await asyncio.sleep(1)
    try:
        assert not locking.done(), "the lock was taken without waiting for the write"
        assert locks(db_driver) == 1
        held.go.set()
        await write
        await asyncio.wait_for(locking, 10)
        migration = Migration(
            app="waited",
            name="0001_initial",
            changes=(c.RunPython(function=count_held),),
        )
        await backend.apply([migration], EMPTY_SNAPSHOT)
    finally:
        held.go.set()
        await backend.unlock()
    assert SEEN == [1]
    assert count_nodes(db_driver, "HeldWrite") == 1


@no_type_check
async def test_a_write_that_does_not_end_within_the_bound_refuses_the_migration_by_name_and_frees_the_lock(
    db_driver, clear_database
):
    from pangloss_models import PanglossMigrationError

    await backend.ensure_ready()
    held = Held()
    write = await held.start()
    try:
        with pytest.raises(PanglossMigrationError, match="held_write") as refused:
            await backend.lock("someone", wait_for=1)
        assert "1 write(s)" in str(refused.value)
        assert locks(db_driver) == 0
    finally:
        held.go.set()
        await write
    # (the write was let through: nothing held it back, and the lock is there to be taken again)
    assert count_nodes(db_driver, "HeldWrite") == 1
    await backend.lock("someone", wait_for=1)
    await backend.unlock()


@no_type_check
async def test_with_no_write_running_the_lock_is_taken_at_once(
    db_driver, clear_database
):
    import time

    await backend.ensure_ready()
    started = time.monotonic()
    await backend.lock("someone")
    try:
        assert time.monotonic() - started < 1
        assert locks(db_driver) == 1
    finally:
        await backend.unlock()
