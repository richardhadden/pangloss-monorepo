"""Where a head node stands (`operations.head_state`, `GET /api/NAME/{id}/version`): what an open form asks every
few seconds, to learn that something else wrote to what it edits. It reads the head alone, and, unlike every other
read, finds one that is deleted or merged and says so"""

import datetime
from typing import no_type_check
from uuid import uuid7

import httpx2 as httpx
import pytest
from pangloss_api import create_app
from pangloss_core import storage_of
from pangloss_models import Document, Entity, initialise
from pangloss_users import see_unpublished, service

pytestmark = pytest.mark.asyncio(loop_scope="session")

PASSWORD = "correct horse"


def models():
    class Person(Entity):
        pass

    class Citation(Document):
        page: int

    class Draft(Document):
        text: str

    class Statement(Draft):
        about: Person | None = None
        citations: list[Citation]

    initialise()
    return Person, Citation, Draft, Statement


@no_type_check
async def test_the_state_of_a_head_follows_its_updates(db_driver, clear_database):
    Person, Citation, Draft, Statement = models()
    state = storage_of().operations.head_state
    person = await Person.Create(label="John").save()
    statement = await Statement.Create(
        label="S", text="one", citations=[{"label": "p. 1", "page": 1}]
    ).save(detail=True)

    found = await state(statement.id)
    assert (found.type, found.version, found.deleted) == ("Statement", 1, False)
    # (never updated: nobody updated it)
    assert (found.updated_by, found.updated_when, found.merged_into) == (
        None,
        None,
        None,
    )
    assert (await state(person.id)).type == "Person"

    before = datetime.datetime.now(datetime.UTC)
    await Statement.Update(id=statement.id, label="S", text="two", citations=[]).save()
    await Statement.Update(
        id=statement.id, label="S", text="three", citations=[]
    ).save()
    found = await state(statement.id)
    read = await Statement.get(statement.id)
    assert found.version == read.meta.version == 3
    assert found.updated_by == read.meta.updated_by
    assert found.updated_when == read.meta.updated_when >= before
    # (the entity's version is its own)
    assert (await state(person.id)).version == 1

    # only a head node has a state: not a document nested in one, nor an id of nothing
    assert await state(statement.citations[0].id) is None
    assert await state(uuid7()) is None


@no_type_check
async def test_a_deleted_head_is_found_and_said_to_be_deleted(
    db_driver, clear_database
):
    Person, Citation, Draft, Statement = models()
    state = storage_of().operations.head_state
    person = await Person.Create(label="John").save()
    statement = await Statement.Create(label="S", text="one", citations=[]).save()

    await Statement.delete(statement.id)
    await Person.delete(person.id)
    assert await Statement.get(statement.id) is None
    found = await state(statement.id)
    assert (found.deleted, found.version) == (True, 1)
    assert (await state(person.id)).deleted is True

    await Statement.undelete(statement.id)
    assert (await state(statement.id)).deleted is False


@no_type_check
async def test_a_merged_entity_says_what_it_was_merged_into(db_driver, clear_database):
    Person, Citation, Draft, Statement = models()
    state = storage_of().operations.head_state
    kept = await Person.Create(label="John Smith").save()
    absorbed = await Person.Create(label="Jon Smyth").save()

    await Person.merge(absorb=absorbed.id, into=kept.id)

    found = await state(absorbed.id)
    assert found.merged_into == kept.id
    assert found.deleted is False
    assert (await state(kept.id)).merged_into is None


@no_type_check
async def test_a_head_whose_class_was_changed_is_of_the_class_it_is_now(
    db_driver, clear_database
):
    Person, Citation, Draft, Statement = models()
    state = storage_of().operations.head_state
    draft = await Draft.Create(label="D", text="one").save()

    await Statement.Update(id=draft.id, label="D", text="one", citations=[]).save(
        changing_class_from=Draft
    )

    found = await state(draft.id)
    assert (found.type, found.version) == ("Statement", 2)


@no_type_check
async def test_an_unpublished_document_has_a_state_only_for_who_may_see_it(
    db_driver, clear_database
):
    Person, Citation, Draft, Statement = models()
    operations = storage_of().operations
    statement = await Statement.Create(label="S", text="one", citations=[]).save()
    await operations.set_published_in_db(Statement, statement.id, False)

    assert (await operations.head_state(statement.id)).version == 1
    token = see_unpublished.set(False)
    try:
        assert await operations.head_state(statement.id) is None
    finally:
        see_unpublished.reset(token)


@no_type_check
async def test_the_version_route_says_who_updated_it_and_needs_a_login(
    db_driver, clear_database
):
    Person, Citation, Draft, Statement = models()
    for name in ("ann", "bob"):
        await service.create_user(name, f"{name}@example.com", PASSWORD)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app()), base_url="http://test"
    ) as client:
        users = {}
        for name in ("ann", "bob"):
            token = (
                await client.post(
                    "/api/users/token", data={"username": name, "password": PASSWORD}
                )
            ).json()["access_token"]
            users[name] = {"Authorization": f"Bearer {token}"}

        made = await client.post(
            "/api/Statement",
            json={"label": "S", "text": "one", "citations": []},
            headers=users["ann"],
        )
        assert made.status_code == 201, made.text
        at = f"/api/Statement/{made.json()['id']}"

        assert (await client.get(f"{at}/version")).status_code == 401
        first = await client.get(f"{at}/version", headers=users["ann"])
        assert first.status_code == 200, first.text
        assert first.headers["ETag"] == '"1"'
        assert first.json() == {
            "type": "Statement",
            "version": 1,
            "updatedBy": None,
            "updatedWith": [],
            "updatedWhen": None,
            "deleted": False,
            "mergedInto": None,
        }

        updated = await client.put(
            at,
            json={
                "id": made.json()["id"],
                "label": "S",
                "text": "two",
                "citations": [],
            },
            headers={**users["bob"], "If-Match": '"1"'},
        )
        assert updated.status_code == 200, updated.text
        second = await client.get(f"{at}/version", headers=users["ann"])
        assert second.headers["ETag"] == '"2"'
        body = second.json()
        assert (body["version"], body["updatedBy"]) == (2, "bob")
        edit = await client.get(f"{at}/edit", headers=users["ann"])
        assert body["updatedWhen"] == edit.json()["meta"]["updatedWhen"]

        # a deleted one is no longer read, but still says where it stands
        assert (await client.delete(at, headers=users["bob"])).status_code == 204
        assert (await client.get(at, headers=users["ann"])).status_code == 404
        gone = await client.get(f"{at}/version", headers=users["ann"])
        assert gone.status_code == 200 and gone.json()["deleted"] is True

        nothing = await client.get(
            f"/api/Statement/{uuid7()}/version", headers=users["ann"]
        )
        assert nothing.status_code == 404
