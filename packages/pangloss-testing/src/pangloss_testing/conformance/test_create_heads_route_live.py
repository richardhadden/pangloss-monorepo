"""Several heads over the API (`POST /api/create-heads`, implementation_docs/companion-documents.md, "Several heads over
the API"): written in the order sent, in one transaction, a later one naming an earlier one by the id the request gives
it; what one of them does not pass is refused at its place in the body (`["body", "items", i, "item", ...]`) and
nothing is written; a head is refused as its own create would be (a class with no create of its own, a field kept by
something else); at most `CREATE_HEADS_LIMIT` (a core setting); logged in only; an id beside an item only from an
admin"""

from typing import no_type_check
from uuid import uuid4, uuid7

import httpx2 as httpx
import pytest
from pangloss_api import create_app
from pangloss_api.routes.heads import PATH
from pangloss_core.settings import core_setting
from pangloss_models import (
    Document,
    Entity,
    PanglossWriteRefused,
    before_create,
    initialise,
)
from pangloss_users import service

from .helpers import run

pytestmark = pytest.mark.asyncio(loop_scope="session")

PASSWORD = "correct horse"


@no_type_check
def declare():
    class Person(Entity):
        pass

    class Naming(Document):
        named: Person
        first_name: str
        _meta = Document.Meta(label_template="{named} named {first_name}")

        @before_create
        async def refuse_a_bad_name(self):
            if self.first_name == "refused":
                raise PanglossWriteRefused("not a name", field="first_name")

    class Part(Document):
        """Only ever part of another"""

        _meta = Document.Meta(create_directly=False)
        text: str

    class Whole(Document):
        parts: list[Part]

    initialise()
    return Person, Naming


def heads(db_driver) -> list[str]:
    return sorted(
        r["label"] for r in run(db_driver, "MATCH (n:HeadNode) RETURN n.label AS label")
    )


def client_for(app) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    )


async def logged_in(client, username="john", admin=False) -> dict:
    if await service.get_user(username) is None:
        await service.create_user(
            username, f"{username}@example.com", PASSWORD, admin=admin
        )
    response = await client.post(
        "/api/users/token", data={"username": username, "password": PASSWORD}
    )
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@no_type_check
async def test_the_heads_are_made_in_order_and_a_later_one_names_an_earlier_one_by_the_id_given(
    db_driver, clear_database
):
    Person, Naming = declare()
    given = uuid7()
    body = {
        "items": [
            {"item": {"type": "Person", "label": "John of Gaunt"}, "id": str(given)},
            {
                "item": {
                    "type": "Naming",
                    "named": {"type": "Person", "id": str(given)},
                    "firstName": "John",
                }
            },
            {"item": {"type": "Person", "label": "Blanche"}},
        ]
    }
    async with client_for(create_app()) as client:
        assert (await client.post(PATH, json=body)).status_code == 401
        # (an id beside an item: an admin's)
        john = await logged_in(client, "admin", admin=True)
        response = await client.post(
            PATH, json=body, params={"detail": "true"}, headers=john
        )
        # (an id some head has already: refused by the write's own check of ids, as any create's)
        again = await client.post(
            PATH,
            json={"items": [{"item": {"type": "Person", "label": "Again"}, "id": str(given)}]},
            headers=john,
        )  # fmt: skip

    assert response.status_code == 201, response.text
    made = response.json()["items"]
    assert [m["type"] for m in made] == ["Person", "Naming", "Person"]
    assert made[0]["id"] == str(given)
    # (the label of the person, not in the database when the naming's was worked out)
    assert made[1]["label"] == "John of Gaunt named John"
    # (`detail`: the views)
    assert made[1]["meta"]["version"] == 1
    assert made[1]["named"]["id"] == str(given)
    assert (await Naming.get(made[1]["id"])).named.id == given
    # (no `ETag`: each head says its version in its own `meta`)
    assert "ETag" not in response.headers
    assert again.status_code == 409, again.text
    assert again.json()["error"] == "PanglossConflictError"
    assert heads(db_driver) == ["Blanche", "John of Gaunt", "John of Gaunt named John"]


@no_type_check
async def test_what_one_head_does_not_pass_is_refused_at_its_place_and_nothing_is_written(
    db_driver, clear_database
):
    declare()
    person = {"item": {"type": "Person", "label": "Katherine"}, "id": str(uuid7())}

    def naming(**fields) -> dict:
        return {
            "item": {
                "type": "Naming",
                "named": {"type": "Person", "id": person["id"]},
                "firstName": "K",
                **fields,
            }
        }

    async with client_for(create_app()) as client:
        john = await logged_in(client, "admin", admin=True)

        async def sent(*items, **extra):
            return await client.post(
                PATH, json={"items": list(items), **extra}, headers=john
            )

        # (not valid for its model)
        invalid = await sent(person, naming(firstName=None))
        # (refused by its `@before_create`)
        before = await sent(person, naming(firstName="refused"))
        # (refused by the write's own checks, in its transaction: a person that is not there)
        missing = await sent(
            person,
            # (labelled by hand: the template could not name a person that is not there)
            naming(label="By hand", named={"type": "Person", "id": str(uuid4())}),
        )
        # (a class with no create of its own, and one there is not)
        part = await sent({"item": {"type": "Part", "label": "P", "text": "t"}})
        nothing = await sent({"item": {"type": "Nothing"}})
        # (an id given twice, in the request; and a key the body does not have)
        twice = await sent(person, {**naming(), "id": person["id"]})
        unknown = await sent(person, nope=1)
        # (none, and too many)
        empty = await sent()
        many = await sent(
            *[
                {"item": {"type": "Person", "label": f"P{i}"}}
                for i in range(core_setting("CREATE_HEADS_LIMIT") + 1)
            ]
        )

    assert invalid.status_code == 422, invalid.text
    (problem,) = invalid.json()["detail"]
    assert problem["loc"] == ["body", "items", 1, "item", "firstName"]

    assert before.status_code == 422, before.text
    assert before.json()["error"] == "PanglossWriteRefused"
    assert before.json()["detail"][0]["loc"] == [
        "body",
        "items",
        1,
        "item",
        "firstName",
    ]

    assert missing.status_code == 422, missing.text
    assert missing.json()["error"] == "PanglossReferenceError"
    assert missing.json()["detail"][0]["loc"][:4] == ["body", "items", 1, "item"]

    assert part.status_code == 422, part.text
    assert part.json()["detail"][0]["loc"] == ["body", "items", 0, "item", "type"]
    assert "not created by itself" in part.json()["detail"][0]["msg"]
    assert nothing.status_code == 422
    assert nothing.json()["detail"][0]["loc"] == ["body", "items", 0, "item", "type"]

    assert twice.status_code == 422, twice.text
    assert twice.json()["detail"][0]["loc"] == ["body", "items", 0, "id"]
    assert unknown.status_code == 422
    assert empty.status_code == 422
    assert empty.json()["detail"][0]["loc"] == ["body", "items"]
    assert many.status_code == 422
    assert many.json()["detail"][0]["loc"] == ["body", "items"]
    assert "CREATE_HEADS_LIMIT" in many.json()["detail"][0]["msg"]

    assert heads(db_driver) == []


@no_type_check
async def test_an_admin_names_who_made_them_and_others_may_not(
    db_driver, clear_database
):
    declare()
    body = {"items": [{"item": {"type": "Person", "label": "Ada"}}]}
    async with client_for(create_app()) as client:
        john = await logged_in(client)
        refused = await client.post(
            PATH, json=body, params={"created_by": "bea"}, headers=john
        )
        await service.create_user("ann", "ann@example.com", PASSWORD, admin=True)
        await service.create_user("bea", "bea@example.com", PASSWORD)
        made = await client.post(
            PATH,
            json=body,
            params={"created_by": "bea", "detail": "true"},
            headers=await logged_in(client, "ann"),
        )

    assert refused.status_code == 403
    assert made.status_code == 201, made.text
    (person,) = made.json()["items"]
    assert [c["username"] for c in person["meta"]["createdBy"]] == ["bea"]


@no_type_check
async def test_only_an_admin_gives_an_id_beside_an_item_and_anyone_may_give_one_a_create_with_id_class_takes(
    db_driver, clear_database
):
    """Decided 2026-12-16 (QUESTIONS.md 19): an id beside an item is an admin's; anyone else is refused with a 403 at
    that item, and nothing is written. An id inside the item, of a class with `create_with_id`, is allowed to anyone
    logged in, as `POST /api/NAME` allows it"""

    class Person(Entity):
        pass

    class Place(Entity):
        _meta = Entity.Meta(create_with_id=True)

    initialise()
    given = uuid7()
    with_id_beside = {
        "items": [
            {"item": {"type": "Person", "label": "Ada"}},
            {"item": {"type": "Person", "label": "Bo"}, "id": str(given)},
        ]
    }
    place_id = uuid7()
    with_id_inside = {
        "items": [
            {
                "item": {
                    "type": "Place",
                    "label": "Kent",
                    "id": str(place_id),
                    "create_new": True,
                }
            }
        ]
    }
    async with client_for(create_app()) as client:
        john = await logged_in(client)
        refused = await client.post(PATH, json=with_id_beside, headers=john)
        inside = await client.post(PATH, json=with_id_inside, headers=john)
        # (the same id inside the item by a single create, for the same user)
        single = await client.post(
            "/api/Place",
            json={
                "type": "Place",
                "label": "Sussex",
                "id": str(uuid7()),
                "create_new": True,
            },
            headers=john,
        )
        admin = await logged_in(client, "admin", admin=True)
        made = await client.post(PATH, json=with_id_beside, headers=admin)

    assert refused.status_code == 403, refused.text
    (problem,) = refused.json()["detail"]
    assert problem["loc"] == ["body", "items", 1, "id"]
    assert "only an admin" in problem["msg"]
    assert inside.status_code == 201, inside.text
    assert inside.json()["items"][0]["id"] == str(place_id)
    assert single.status_code == 201, single.text
    assert made.status_code == 201, made.text
    assert made.json()["items"][1]["id"] == str(given)
    # (the refused request wrote nothing: one Ada, the admin's)
    assert heads(db_driver) == ["Ada", "Bo", "Kent", "Sussex"]
