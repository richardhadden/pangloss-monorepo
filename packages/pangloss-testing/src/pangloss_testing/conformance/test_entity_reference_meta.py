"""An entity's `ReferenceView` has `meta`, of the same shape as a document's (one shape for clients). What is in it is
what the read has of the entity: a save, a list, a search and what refers to an entity give its record of creation; a
reference in a document or in an entity is read from the entity's node alone, so its `meta` says only that it is a head
node (no creator, no times)."""

from typing import no_type_check

import pytest
from pangloss_models import Document, Entity, Match, initialise

pytestmark = pytest.mark.asyncio(loop_scope="session")

DEFAULT_USER = "pangloss_default_user"


def creators(meta) -> list[str]:
    return [creator.username for creator in meta.created_by]


@no_type_check
async def test_what_a_save_gives_of_an_entity_has_its_meta(clear_database):
    class Person(Entity):
        pass

    initialise()

    saved = await Person.Create(label="Ann Smith").save()
    assert saved.meta.is_head_node is True
    assert creators(saved.meta) == [DEFAULT_USER]

    changed = await Person.Update(id=saved.id, label="Ann Jones").save(
        expected_version=1
    )
    assert changed.meta.is_head_node is True
    assert changed.meta.updated_by == DEFAULT_USER
    assert changed.meta.updated_when is not None


@no_type_check
async def test_an_entity_listed_or_found_has_its_record_of_creation(clear_database):
    class Person(Entity):
        pass

    initialise()

    await Person.Create(label="Ann Smith").save()

    for listed in (
        await Person.list(),
        await Person.list(order="newest"),
        await Person.list("ann"),
        await Person.search(Match()),
    ):
        [item] = listed.results
        assert isinstance(item, Person.ReferenceView)
        assert creators(item.meta) == [DEFAULT_USER], listed
        assert item.meta.created_when is not None
        assert item.meta.is_head_node is True
        assert item.meta.head_node_id is None
        assert item.meta.published is True


@no_type_check
async def test_an_entity_in_the_deep_search_has_its_record_of_creation(
    clear_database,
):
    class Person(Entity):
        pass

    class Letter(Document):
        sent_to: Person

    initialise()

    person = await Person.Create(label="Ann Smith").save()
    await Letter.Create(
        label="A letter to Ann", sent_to=Person.ReferenceSet(id=person.id)
    ).save()

    [item] = (await Person.list("letter", deep_search=True)).results
    assert creators(item.meta) == [DEFAULT_USER]
    assert item.meta.is_head_node is True


@no_type_check
async def test_an_entity_that_refers_to_an_entity_has_its_record_of_creation(
    clear_database,
):
    class Place(Entity):
        pass

    class Person(Entity):
        lives_in: list[Place]

    initialise()

    place = await Place.Create(label="Vienna").save()
    person = await Person.Create(
        label="Ann Smith", lives_in=[{"type": "Place", "id": place.id}]
    ).save()

    [holder] = (await Place.get(id=place.id)).lives_in_reverse
    assert holder.id == person.id
    assert isinstance(holder, Person.ReferenceView)
    assert creators(holder.meta) == [DEFAULT_USER]
    assert holder.meta.created_when is not None
    assert holder.meta.is_head_node is True


@no_type_check
async def test_an_entity_referred_to_in_a_document_is_a_head_with_nothing_read(
    clear_database,
):
    """(Its record of creation is not read for a reference: it would be a read of more nodes for each)"""

    class Person(Entity):
        pass

    class Place(Entity):
        pass

    class Statement(Document):
        about: Person
        at: list[Place]

    initialise()

    person = await Person.Create(label="Ann Smith").save()
    place = await Place.Create(label="Vienna").save()
    statement = await Statement.Create(
        label="Ann was in Vienna",
        about={"type": "Person", "id": person.id},
        at=[{"type": "Place", "id": place.id}],
    ).save()

    read = await Statement.get(statement.id)
    for reference in (read.about, *read.at):
        assert reference.meta.is_head_node is True
        assert reference.meta.created_by == []
        assert reference.meta.created_when is None
        assert reference.meta.updated_when is None

    # (and what is read is sent back as it is: the `meta` of each reference is left out)
    await Statement.Update.model_validate(read.model_dump()).save(expected_version=1)
    again = await Statement.get(statement.id)
    assert again.about.id == person.id
    assert [p.id for p in again.at] == [place.id]
