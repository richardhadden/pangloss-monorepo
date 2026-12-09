"""The version of a head node: 1, and 1 more for each update. An update can say which
version it was made from, and is refused if that is not the latest."""

import asyncio
from typing import no_type_check

import pytest
from pangloss_models import Document, Entity, PanglossVersionConflictError, initialise

from .helpers import count_nodes

pytestmark = pytest.mark.asyncio(loop_scope="session")


@no_type_check
async def test_the_version_starts_at_one_and_goes_up_with_each_update(
    db_driver, clear_database
):
    class Person(Entity):
        pass

    class Statement(Document):
        text: str

    initialise()

    person = await Person.Create(label="John").save()
    statement = await Statement.Create(label="S", text="one").save()

    assert (await Person.get(person.id)).meta.version == 1
    assert (await Person.get_for_edit(person.id)).meta.version == 1
    assert (await Statement.get(statement.id)).meta.version == 1

    for number in (2, 3, 4):
        await Person.Update(id=person.id, label=f"John {number}").save()
        await Statement.Update(id=statement.id, label="S", text=str(number)).save()
        assert (await Person.get(person.id)).meta.version == number
        assert (await Person.get_for_edit(person.id)).meta.version == number
        assert (await Statement.get(statement.id)).meta.version == number

    # (a delete and an undelete are not updates)
    await Statement.delete(statement.id)
    await Statement.undelete(statement.id)
    assert (await Statement.get(statement.id)).meta.version == 4


@no_type_check
async def test_an_update_from_the_latest_version_is_made(db_driver, clear_database):
    class Statement(Document):
        text: str

    initialise()
    saved = await Statement.Create(label="S", text="one").save()

    await Statement.Update(id=saved.id, label="S", text="two").save(expected_version=1)
    await Statement.Update(id=saved.id, label="S", text="three").save(
        expected_version=2
    )
    read = await Statement.get(saved.id)
    assert read.text == "three"
    assert read.meta.version == 3


@no_type_check
async def test_an_update_from_an_old_version_is_refused_and_writes_nothing(
    db_driver, clear_database
):
    class Statement(Document):
        text: str

    initialise()
    saved = await Statement.Create(label="S", text="one").save()
    await Statement.Update(id=saved.id, label="S", text="two").save()

    with pytest.raises(PanglossVersionConflictError) as error:
        await Statement.Update(id=saved.id, label="S", text="mine").save(
            expected_version=1
        )
    assert error.value.current_version == 2
    assert "version 2, not 1" in str(error.value)

    # (a version ahead of the latest is no better)
    with pytest.raises(PanglossVersionConflictError):
        await Statement.Update(id=saved.id, label="S", text="mine").save(
            expected_version=3
        )

    read = await Statement.get(saved.id)
    assert read.text == "two"
    assert read.meta.version == 2
    assert count_nodes(db_driver, "PGUpdate") == 1


@no_type_check
async def test_without_an_expected_version_the_update_is_made_whatever_it_is(
    db_driver, clear_database
):
    class Statement(Document):
        text: str

    initialise()
    saved = await Statement.Create(label="S", text="one").save()
    for text in ("two", "three"):
        await Statement.Update(id=saved.id, label="S", text=text).save()
    assert (await Statement.get(saved.id)).meta.version == 3


@no_type_check
async def test_two_updates_from_the_same_version_at_once_only_one_is_made(
    db_driver, clear_database
):
    """(Shown 2026-11-01 on Neo4j: with the dialect's `before_replace` (the head node's lock) doing nothing, more than one
    update was made. On Memgraph the mechanism is the database's own: the second of two writers to the head node is
    made to run again, and it cannot be taken out)"""

    class Statement(Document):
        text: str

    initialise()
    saved = await Statement.Create(label="S", text="one").save()

    results = await asyncio.gather(
        *[
            Statement.Update(id=saved.id, label="S", text=f"from {n}").save(
                expected_version=1
            )
            for n in range(4)
        ],
        return_exceptions=True,
    )

    conflicts = [r for r in results if isinstance(r, PanglossVersionConflictError)]
    made = [r for r in results if not isinstance(r, BaseException)]
    assert len(made) == 1, results
    assert len(conflicts) == 3, results
    assert (await Statement.get(saved.id)).meta.version == 2
    assert count_nodes(db_driver, "PGUpdate") == 1


@no_type_check
async def test_updating_something_that_is_not_there_is_not_found_not_a_conflict(
    db_driver, clear_database
):
    from uuid import uuid7

    from pangloss_models import PanglossNotFoundError

    class Statement(Document):
        text: str

    initialise()
    with pytest.raises(PanglossNotFoundError):
        await Statement.Update(id=uuid7(), label="S", text="x").save(expected_version=1)


@no_type_check
async def test_a_delete_or_undelete_given_a_version_is_refused_if_it_is_not_the_latest(
    db_driver, clear_database
):
    """`expected_version` on a delete and an undelete (the API's optional `If-Match`): checked in the write's own
    transaction; a stale one changes nothing, and without one it is made whatever the version is"""

    class Person(Entity):
        pass

    class Statement(Document):
        text: str
        about: list[Person]

    initialise()
    statement = await Statement.Create(label="S", text="one", about=[]).save()
    await Statement.Update(id=statement.id, label="S", text="two", about=[]).save()

    with pytest.raises(PanglossVersionConflictError) as error:
        await Statement.delete(statement.id, expected_version=1)
    assert error.value.current_version == 2
    assert count_nodes(db_driver, "PGDeletion") == 0
    await Statement.delete(statement.id, expected_version=2)
    assert count_nodes(db_driver, "PGDeletion") == 1

    with pytest.raises(PanglossVersionConflictError):
        await Statement.undelete(statement.id, expected_version=3)
    assert count_nodes(db_driver, "PGUndeletion") == 0
    await Statement.undelete(statement.id, expected_version=2)
    assert (await Statement.get(statement.id)).meta.version == 2

    # An entity: a stale delete neither deletes it nor marks it for deletion
    person = await Person.Create(label="John").save()
    await Person.Update(id=person.id, label="John Smith").save()
    with pytest.raises(PanglossVersionConflictError):
        await Person.delete(person.id, expected_version=1)
    used = await Person.Create(label="Ann").save()
    await Statement.Create(
        label="T", text="x", about=[{"type": "Person", "id": used.id}]
    ).save()
    with pytest.raises(PanglossVersionConflictError):
        await Person.delete(used.id, expected_version=5)
    assert not (await Person.get(used.id)).meta.marked_for_deletion
    await Person.delete(person.id, expected_version=2)
    with pytest.raises(PanglossVersionConflictError):
        await Person.undelete(person.id, expected_version=1)
    await Person.undelete(person.id, expected_version=2)

    # (without a version, as before)
    await Statement.delete(statement.id)
    await Statement.undelete(statement.id)
