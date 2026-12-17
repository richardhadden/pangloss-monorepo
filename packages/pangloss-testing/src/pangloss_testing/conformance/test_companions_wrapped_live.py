"""A companion whose parts hold the new entity through a wrapper, or are held in a semantic space
(implementation_docs/companion-documents.md, "Through wrappers"): the entity is written inside the wrapper the place
declares (`entity_way`), with the wrapper's own fields as sent, and a part in its space; over the API a refusal of
what the declaration does not allow is a 422 at its place, and nothing is written"""

from typing import no_type_check

import httpx2 as httpx
import pytest
from pangloss_api import create_app
from pangloss_models import (
    Companion,
    CompanionPart,
    Conjunction,
    Document,
    Entity,
    ReifiedRelation,
    SemanticSpace,
    initialise,
)
from pangloss_users import service

from .helpers import run

pytestmark = pytest.mark.asyncio(loop_scope="session")

PASSWORD = "correct horse"


@no_type_check
def declare():
    class Person(Entity):
        _meta = Entity.Meta(
            companions=[
                Companion(
                    name="facts",
                    document="Factoid",
                    field="statements",
                    parts=[
                        CompanionPart(type="Meeting", entity_field="met_by"),
                        CompanionPart(
                            type="Naming", entity_field="named", space="Negative"
                        ),
                        CompanionPart(type="Witnessing", entity_field="witness"),
                    ],
                )
            ]
        )

    class InRole[T](ReifiedRelation[T]):
        role: str

    class OneOf[T](Conjunction):
        alternatives: list[T]

    class Identification[T](ReifiedRelation[T]):
        pass

    class Negative[T](SemanticSpace[T]):
        pass

    class Meeting(Document):
        met_by: list[InRole[Person]]

    class Naming(Document):
        named: Person
        first_name: str | None = None

    class Witnessing(Document):
        witness: Identification[OneOf[Person]]

    class Factoid(Document):
        statements: list[Meeting | Naming | Witnessing | Negative[Naming]]

    initialise()
    return Person, Factoid


def heads(db_driver) -> list[str]:
    return sorted(
        r["type"] for r in run(db_driver, "MATCH (n:HeadNode) RETURN n.type AS type")
    )


@no_type_check
async def test_the_entity_is_written_in_its_wrappers_and_a_part_in_its_space(
    db_driver, clear_database
):
    Person, Factoid = declare()

    person, (factoid,) = await Person.Create(label="John").save_with_companions(
        {
            "facts": {
                "label": "Facts",
                "statements": [
                    {
                        "type": "Meeting",
                        "label": "A meeting",
                        "met_by": [{"type": "InRole", "role": "host"}],
                    },
                    {
                        "type": "Negative",
                        "contents": [
                            {"type": "Naming", "label": "Not named", "first_name": "J"}
                        ],
                    },
                    {"type": "Witnessing", "label": "A witnessing"},
                ],
            }
        }
    )

    meeting, negative, witnessing = (await Factoid.get(factoid.id)).statements
    (in_role,) = meeting.met_by
    assert in_role.role == "host"
    assert [t.id for t in in_role.target] == [person.id]
    (naming,) = negative.contents
    assert naming.named.id == person.id and naming.first_name == "J"
    (alternatives,) = witnessing.witness.target
    assert [a.id for a in alternatives.alternatives] == [person.id]


def client_for(app) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    )


async def logged_in(client, username="john") -> dict:
    if await service.get_user(username) is None:
        await service.create_user(username, f"{username}@example.com", PASSWORD)
    response = await client.post(
        "/api/users/token", data={"username": username, "password": PASSWORD}
    )
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@no_type_check
async def test_over_the_api_the_wrapper_is_sent_without_the_entity_and_written_with_it(
    db_driver, clear_database
):
    _, Factoid = declare()
    async with client_for(create_app()) as client:
        response = await client.post(
            "/api/Person/with-companions",
            json={
                "item": {"type": "Person", "label": "Katherine"},
                "companions": [
                    {
                        "name": "facts",
                        "document": {
                            "label": "Facts",
                            "statements": [
                                {
                                    "type": "Meeting",
                                    "label": "A meeting",
                                    "metBy": [{"type": "InRole", "role": "guest"}],
                                }
                            ],
                        },
                    }
                ],
            },
            headers=await logged_in(client),
        )

    assert response.status_code == 201, response.text
    answer = response.json()
    (factoid,) = answer["companions"]
    (meeting,) = (await Factoid.get(factoid["id"])).statements
    assert [str(t.id) for t in meeting.met_by[0].target] == [answer["item"]["id"]]


@no_type_check
async def test_over_the_api_a_part_not_in_its_space_is_refused_at_it_and_nothing_written(
    db_driver, clear_database
):
    declare()
    async with client_for(create_app()) as client:
        response = await client.post(
            "/api/Person/with-companions",
            json={
                "item": {"type": "Person", "label": "Katherine"},
                "companions": [
                    {
                        "name": "facts",
                        "document": {
                            "label": "Facts",
                            "statements": [
                                {"type": "Naming", "label": "Named", "firstName": "K"}
                            ],
                        },
                    }
                ],
            },
            headers=await logged_in(client),
        )

    assert response.status_code == 422, response.text
    (problem,) = response.json()["detail"]
    assert "held in a Negative" in problem["msg"]
    assert problem["loc"] == [
        "body",
        "companions",
        0,
        "document",
        "statements",
        0,
        "type",
    ]
    assert heads(db_driver) == []
