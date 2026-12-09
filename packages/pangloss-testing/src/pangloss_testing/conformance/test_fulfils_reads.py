"""A node that fulfils a class (`Fulfils`) has that class's labels, so a read of that class finds it: it is given as
the class it was made as (its own `type`), as a node of a subclass is"""

from typing import Annotated, no_type_check

import pytest
from pangloss_models import (
    Document,
    Entity,
    FieldSubclassing,
    Fulfils,
    RelationConfig,
    initialise,
)

pytestmark = pytest.mark.asyncio(loop_scope="session")


def models():
    class Person(Entity):
        pass

    class Place(Entity):
        pass

    class Statement(Document):
        _meta = Document.Meta(abstract=True)

    class PresenceAt(Statement):
        present: Person
        at: Place

    class Coronation(Statement, Fulfils[PresenceAt]):
        crowned: Annotated[
            Person,
            RelationConfig(
                subclasses_parent_fields=[
                    FieldSubclassing("present", field_on_model=PresenceAt)
                ]
            ),
        ]
        title: str

    class Anointing(Coronation):
        pass

    initialise()
    return Person, Place, PresenceAt, Coronation, Anointing


async def written():
    Person, Place, PresenceAt, Coronation, Anointing = models()
    person = await Person.Create(label="Louis").save()
    place = await Place.Create(label="Reims").save()
    who = {"type": "Person", "id": person.id}
    where = {"type": "Place", "id": place.id}
    await PresenceAt.Create(label="Louis at Reims", present=who, at=where).save()
    crowned = await Coronation.Create(
        label="Louis crowned at Reims", crowned=who, at=where, title="king"
    ).save()
    await Coronation.Create(label="Louis crowned", crowned=who, title="king").save()
    anointed = await Anointing.Create(
        label="Louis anointed at Reims", crowned=who, at=where, title="king"
    ).save()
    return PresenceAt, crowned, anointed


@no_type_check
async def test_a_list_of_the_fulfilled_class_gives_what_fulfils_it_as_its_own_type(
    clear_database,
):
    PresenceAt, crowned, anointed = await written()

    found = await PresenceAt.list()

    assert found.count == 3
    assert {(item.type, item.label) for item in found.results} == {
        ("PresenceAt", "Louis at Reims"),
        ("Coronation", "Louis crowned at Reims"),
        ("Anointing", "Louis anointed at Reims"),
    }
    assert {item.id for item in found.results} >= {crowned.id, anointed.id}


@no_type_check
async def test_a_list_by_words_finds_them_too(clear_database):
    PresenceAt, crowned, _ = await written()

    found = await PresenceAt.list(search_terms="crowned")

    assert [(item.type, item.id) for item in found.results] == [
        ("Coronation", crowned.id)
    ]


@no_type_check
async def test_a_search_of_the_fulfilled_class_gives_them_as_their_own_type(
    clear_database,
):
    PresenceAt, _, _ = await written()

    found = await PresenceAt.search()

    assert found.count == 3
    assert {item.type for item in found.results} == {
        "PresenceAt",
        "Coronation",
        "Anointing",
    }


@no_type_check
async def test_a_read_by_the_fulfilled_class_gives_the_node_as_its_own_type(
    clear_database,
):
    PresenceAt, crowned, _ = await written()

    found = await PresenceAt.get(crowned.id)

    assert found.type == "Coronation"
    assert found.title == "king"


@no_type_check
async def test_an_update_at_the_fulfilled_class_route_is_refused_as_at_a_parent_class(
    clear_database,
):
    """`PUT /api/PresenceAt/{id}` of a `Coronation` is a 409 naming the route to use, as an update of a subclass's
    item at its parent's route is, and nothing is written; one of a `PresenceAt` is made"""
    import httpx2 as httpx
    from pangloss_api import create_app
    from pangloss_users import service

    PresenceAt, crowned, _ = await written()
    present = next(
        item for item in (await PresenceAt.list()).results if item.type == "PresenceAt"
    )
    await service.create_user("john", "john@example.com", "correct horse")
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app()), base_url="http://test"
    ) as client:
        token = (
            await client.post(
                "/api/users/token",
                data={"username": "john", "password": "correct horse"},
            )
        ).json()["access_token"]
        headers = {"Authorization": f"Bearer {token}", "If-Match": "*"}

        as_presence = await client.get(
            f"/api/PresenceAt/{present.id}/edit", headers=headers
        )
        body = {**as_presence.json(), "id": str(crowned.id), "label": "Changed"}
        refused = await client.put(
            f"/api/PresenceAt/{crowned.id}", json=body, headers=headers
        )
        assert refused.status_code == 409, refused.text
        assert f"/api/Coronation/{crowned.id}" in refused.json()["detail"]
        assert (await PresenceAt.get(crowned.id)).label == "Louis crowned at Reims"

        made = await client.put(
            f"/api/PresenceAt/{present.id}",
            json={**as_presence.json(), "label": "Louis present at Reims"},
            headers=headers,
        )
        assert made.status_code == 200, made.text
        assert (await PresenceAt.get(present.id)).label == "Louis present at Reims"
