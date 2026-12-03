"""Whose work an update is: it is made by the user of the request (`meta.updated_by`), who may name the others whose
changes it writes (`pangloss_models.creators.writing_with`): `meta.updated_with`, in the order named. Several people
edit one draft together in the interface, and one of them saves it"""

import datetime
from typing import no_type_check
from uuid import uuid7

import httpx2 as httpx
import jwt
import pytest
from pangloss_api import create_app, tokens
from pangloss_core import settings as core_settings
from pangloss_core import storage_of
from pangloss_models import Document, Entity, PanglossWriteRefused, hooks, initialise
from pangloss_models.creators import writing_with
from pangloss_users import current_request_username, service

from .helpers import DATABASE_NAME, run

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def people_and_a_toolchain(db_driver) -> None:
    for name in ("ann", "bob", "cy"):
        db_driver.execute_query(
            "MERGE (:PGUser {username: $username})",
            parameters_={"username": name},
            database=DATABASE_NAME,
        )
    await service.create_toolchain("extractor", "The extractor")


def models():
    class Person(Entity):
        pass

    class Note(Document):
        text: str

    class Letter(Document):
        about: list[Person]
        notes: list[Note]

    initialise()
    return Person, Note, Letter


def letter(Letter, made, text: str):
    return Letter.Update(
        id=made.id, label="L", about=[], notes=[{"label": text, "text": text}]
    )


@no_type_check
async def test_an_update_names_the_others_whose_changes_it_writes(
    clear_database, db_driver
):
    Person, _, Letter = models()
    await people_and_a_toolchain(db_driver)
    made = await Letter.Create(label="L", about=[], notes=[]).save()
    read = await Letter.get(made.id)
    assert (read.meta.updated_by, read.meta.updated_with) == (None, [])

    events = []
    hooks.after_write.append(events.append)
    try:
        # (the saver is not with themselves, and no one is named twice)
        with writing_with(["cy", "pangloss_default_user", "bob", "cy"]):
            answered = await letter(Letter, made, "one").save(expected_version=1)
    finally:
        hooks.after_write.remove(events.append)
    assert answered.meta.updated_by == "pangloss_default_user"
    assert answered.meta.updated_with == ["cy", "bob"]
    assert [(e.op, e.user, e.contributors) for e in events] == [
        ("update", "pangloss_default_user", ("cy", "bob"))
    ]

    read = await Letter.get(made.id)
    assert read.meta.updated_by == "pangloss_default_user"
    assert read.meta.updated_with == ["cy", "bob"]
    state = await storage_of().operations.head_state(made.id)
    assert (state.updated_by, state.updated_with) == (
        "pangloss_default_user",
        ["cy", "bob"],
    )
    rows = run(
        db_driver,
        """
        MATCH (:Letter)<-[:is_update_of]-(u:PGUpdate)-[e:updated_with]->(other:PGUser)
        RETURN other.username AS username, e.position AS position ORDER BY position
        """,
    )
    assert [(r["username"], r["position"]) for r in rows] == [("cy", 0), ("bob", 1)]

    # The next update is its own: made by one person, it is with no one
    token = current_request_username.set("ann")
    try:
        await letter(Letter, made, "two").save(expected_version=2)
    finally:
        current_request_username.reset(token)
    read = await Letter.get(made.id)
    assert (read.meta.updated_by, read.meta.updated_with) == ("ann", [])
    assert (await storage_of().operations.head_state(made.id)).updated_with == []


@no_type_check
async def test_an_entity_is_updated_with_others_too(clear_database, db_driver):
    Person, _, Letter = models()
    await people_and_a_toolchain(db_driver)
    person = await Person.Create(label="John").save()
    with writing_with(["bob"]):
        await Person.Update(id=person.id, label="John Smith").save(expected_version=1)
    read = await Person.get(person.id)
    assert read.meta.updated_with == ["bob"]
    # (what refers to it says so of itself, not of the entity)
    made = await Letter.Create(
        label="L", about=[{"type": "Person", "id": person.id}], notes=[]
    ).save()
    with writing_with(["ann", "bob"]):
        await Letter.Update(
            id=made.id,
            label="L",
            about=[{"type": "Person", "id": person.id}],
            notes=[],
        ).save(expected_version=1)
    read = await Person.get(person.id)
    assert read.about_reverse[0].meta.updated_with == ["ann", "bob"]


@no_type_check
async def test_a_contributor_must_be_a_user_and_a_person(clear_database, db_driver):
    _, _, Letter = models()
    await people_and_a_toolchain(db_driver)
    made = await Letter.Create(label="L", about=[], notes=[]).save()
    with pytest.raises(PanglossWriteRefused, match="no user 'nobody'"):
        with writing_with(["bob", "nobody"]):
            await letter(Letter, made, "one").save(expected_version=1)
    with pytest.raises(PanglossWriteRefused, match="toolchain"):
        with writing_with(["extractor"]):
            await letter(Letter, made, "one").save(expected_version=1)
    # (nothing was written)
    assert (await Letter.get(made.id)).meta.version == 1


@no_type_check
async def test_a_create_names_no_contributors(clear_database, db_driver):
    _, _, Letter = models()
    await people_and_a_toolchain(db_driver)
    events = []
    hooks.after_write.append(events.append)
    try:
        with writing_with(["bob"]):
            made = await Letter.Create(label="L", about=[], notes=[]).save()
    finally:
        hooks.after_write.remove(events.append)
    assert [e.contributors for e in events] == [()]
    assert (await Letter.get(made.id)).meta.updated_with == []


@no_type_check
async def test_an_update_made_with_someone_is_among_what_they_changed(
    clear_database, db_driver
):
    _, _, Letter = models()
    await people_and_a_toolchain(db_driver)
    made = await Letter.Create(label="L", about=[], notes=[]).save()
    assert (await service.list_user_items("bob")).count == 0
    with writing_with(["bob"]):
        await letter(Letter, made, "one").save(expected_version=1)
    bob = await service.list_user_items("bob")
    assert [(i.label, i.action) for i in bob.results] == [("L", "modified")]


PASSWORD = "correct horse"


async def logged_in(client, *names) -> dict[str, dict[str, str]]:
    users = {}
    for name in names:
        await service.create_user(name, f"{name}@example.com", PASSWORD)
        token = (
            await client.post(
                "/api/users/token", data={"username": name, "password": PASSWORD}
            )
        ).json()["access_token"]
        users[name] = {"Authorization": f"Bearer {token}"}
    return users


def api_models():
    class Person(Entity):
        pass

    class Letter(Document):
        text: str

    initialise()
    return Person, Letter


def letter_body(id: str, text: str) -> dict:
    return {"id": id, "label": "L", "text": text}


@no_type_check
async def test_the_api_names_those_whose_notes_an_update_is_sent_with(
    db_driver, clear_database
):
    api_models()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app()), base_url="http://test"
    ) as client:
        users = await logged_in(client, "ann", "bob", "cy")
        made = await client.post(
            "/api/Letter", json={"label": "L", "text": "one"}, headers=users["ann"]
        )
        assert made.status_code == 201, made.text
        id = made.json()["id"]
        at = f"/api/Letter/{id}"

        # A note is asked by the one it names, logged in
        assert (await client.post(f"{at}/contribution")).status_code == 401
        notes = {}
        for name in ("ann", "bob", "cy"):
            given = await client.post(f"{at}/contribution", headers=users[name])
            assert given.status_code == 200, given.text
            assert given.json()["version"] == 1
            expires = datetime.datetime.fromisoformat(given.json()["expires"])
            assert expires > datetime.datetime.now(datetime.UTC)
            notes[name] = given.json()["note"]
        claims = tokens.decode_contribution(notes["bob"])
        assert (claims.username, str(claims.head), claims.version) == ("bob", id, 1)
        # (it is no login)
        as_login = await client.get(
            f"{at}/version", headers={"Authorization": f"Bearer {notes['bob']}"}
        )
        assert as_login.status_code == 401

        # Ann saves what Cy and Bob changed too (her own note, and a note twice, name no one more)
        updated = await client.put(
            at,
            json=letter_body(id, "two"),
            headers={
                **users["ann"],
                "If-Match": '"1"',
                "Pangloss-Contributors": ", ".join(
                    [notes["cy"], notes["ann"], notes["bob"], notes["cy"]]
                ),
            },
        )
        assert updated.status_code == 200, updated.text
        assert updated.json()["meta"]["updatedBy"] == "ann"
        assert updated.json()["meta"]["updatedWith"] == ["cy", "bob"]
        version = (await client.get(f"{at}/version", headers=users["ann"])).json()
        assert (version["version"], version["updatedBy"], version["updatedWith"]) == (
            2,
            "ann",
            ["cy", "bob"],
        )
        edit = (await client.get(f"{at}/edit", headers=users["ann"])).json()
        assert edit["meta"]["updatedWith"] == ["cy", "bob"]
        # (a note from version 1 is good for a later update, while it lasts: the draft's base moves on)
        again = await client.put(
            at,
            json=letter_body(id, "three"),
            headers={
                **users["bob"],
                "If-Match": '"2"',
                "Pangloss-Contributors": notes["cy"],
            },
        )
        assert again.status_code == 200, again.text
        # An update with no notes is its user's alone
        alone = await client.put(
            at,
            json=letter_body(id, "four"),
            headers={**users["bob"], "If-Match": '"3"'},
        )
        assert alone.status_code == 200, alone.text
        version = (await client.get(f"{at}/version", headers=users["ann"])).json()
        assert (version["updatedBy"], version["updatedWith"]) == ("bob", [])


@no_type_check
async def test_a_note_that_is_not_good_refuses_the_update(db_driver, clear_database):
    api_models()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app()), base_url="http://test"
    ) as client:
        users = await logged_in(client, "ann", "bob")
        ids = []
        for _ in range(2):
            made = await client.post(
                "/api/Letter", json={"label": "L", "text": "one"}, headers=users["ann"]
            )
            ids.append(made.json()["id"])
        id, other = ids
        at = f"/api/Letter/{id}"

        async def save(note: str, version: int = 1):
            return await client.put(
                at,
                json=letter_body(id, "two"),
                headers={
                    **users["ann"],
                    "If-Match": f'"{version}"',
                    "Pangloss-Contributors": note,
                },
            )

        secret = core_settings.SETTINGS.AUTHJWT_SECRET_KEY
        now = datetime.datetime.now(datetime.UTC)

        def signed(key: str = secret, **claims) -> str:
            return jwt.encode(
                {
                    "sub": "bob",
                    "type": "contribution",
                    "exp": now + datetime.timedelta(hours=1),
                    "head": id,
                    "ver": 1,
                    **claims,
                },
                key,
                algorithm="HS256",
            )

        # (one made as the API makes it is taken: the others differ from it in one thing each)
        for note, why, answer in (
            ("bob", "not valid", 400),
            (signed(key="x" * 40), "not valid", 400),
            (signed(exp=now - datetime.timedelta(minutes=1)), "not valid", 400),
            (signed(type="access"), "not valid", 400),
            (signed(head=other), "another item", 400),
            # (the item had version 2 when it was given, so an update based on 1 is stale)
            (signed(ver=2), "has been updated since", 412),
        ):
            refused = await save(note)
            assert refused.status_code == answer, refused.text
            assert why in refused.json()["detail"], refused.text
        assert (await client.get(f"{at}/version", headers=users["ann"])).json()[
            "version"
        ] == 1
        # (the access token of a login is no note)
        assert (await save(users["bob"]["Authorization"].split()[1])).status_code == 400
        assert (await save(signed())).status_code == 200

        # No note is given for what is not there, or is deleted
        missing = await client.post(
            f"/api/Letter/{uuid7()}/contribution", headers=users["bob"]
        )
        assert missing.status_code == 404
        assert (await client.delete(at, headers=users["ann"])).status_code == 204
        assert (
            await client.post(f"{at}/contribution", headers=users["bob"])
        ).status_code == 404


@no_type_check
async def test_a_note_for_an_entity(db_driver, clear_database):
    api_models()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app()), base_url="http://test"
    ) as client:
        users = await logged_in(client, "ann", "bob")
        made = await client.post(
            "/api/Person", json={"label": "John"}, headers=users["ann"]
        )
        id = made.json()["id"]
        note = (
            await client.post(f"/api/Person/{id}/contribution", headers=users["bob"])
        ).json()["note"]
        updated = await client.put(
            f"/api/Person/{id}",
            json={"id": id, "label": "John Smith"},
            headers={**users["ann"], "If-Match": '"1"', "Pangloss-Contributors": note},
        )
        assert updated.status_code == 200, updated.text
        read = (await client.get(f"/api/Person/{id}", headers=users["ann"])).json()
        assert (read["meta"]["updatedBy"], read["meta"]["updatedWith"]) == (
            "ann",
            ["bob"],
        )
