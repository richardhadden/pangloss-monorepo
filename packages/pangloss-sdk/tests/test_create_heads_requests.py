"""`create_heads(...)` over the SDK (`POST /api/create-heads`): what is sent for a `Create` and for a `CreateDB` made of
one (its id beside it), the query of a create, and the views given back in order; awaited with the async storage, not
with the blocking one"""

import json
from urllib.parse import parse_qs

import pytest
from pangloss_core import ClientSettings
from pangloss_models import Document, Entity, create_heads, initialise
from pangloss_sdk import protocol
from sdk_support import FakeServer, async_client, reference_json, sync_client


def declare():
    class Person(Entity):
        pass

    class Note(Document):
        about: Person

    initialise()
    return Person, Note


def made_heads(request):
    sent = json.loads(request.content)["items"]
    return (
        201,
        {
            "items": [
                {
                    "type": head["item"]["type"],
                    "id": head.get("id") or reference_json()["id"],
                    "label": head["item"].get("label") or "made",
                }
                for head in sent
            ]
        },
    )


def sent_to(server) -> list[tuple[dict, dict]]:
    return [
        (parse_qs(request.url.query.decode()), json.loads(request.content))
        for request in server.requests
        if request.url.path == "/api/create-heads"
    ]


@pytest.mark.asyncio
async def test_each_head_is_sent_as_its_create_and_one_made_into_its_db_model_with_its_id():
    Person, Note = declare()
    server = FakeServer(made_heads)
    async_client(server, USERNAME="ada", PASSWORD="secret")
    person = Person.Create(label="Ada")._to_db_model()
    note = Note.Create(label="N", about={"type": "Person", "id": person.id})

    made = await create_heads(person, note, published=True, created_by=["bea"])

    ((query, body),) = sent_to(server)
    assert body == {
        "items": [
            {"item": {"type": "Person", "label": "Ada", "urls": []}, "id": str(person.id)},
            {"item": note.model_dump(mode="json", by_alias=True)},
        ]
    }  # fmt: skip
    assert query == {"review_status": ["published"], "created_by": ["bea"]}
    assert [type(m) for m in made] == [Person.ReferenceView, Note.ReferenceView]  # type: ignore[attr-defined]
    assert made[0].id == person.id


def test_a_db_model_not_made_of_a_create_is_not_sent():
    Person, _ = declare()
    made_by_hand = Person.CreateDB(label="Ada")  # type: ignore[attr-defined]
    with pytest.raises(TypeError, match="was not made from one"):
        protocol.create_heads([made_by_hand])


def test_the_blocking_storage_makes_them_without_an_await():
    ClientSettings(INSTALLED_APPS=[], STORAGE="pangloss_sdk.storage:api_sync")
    Person, _ = declare()
    server = FakeServer(made_heads)
    sync_client(server, USERNAME="ada", PASSWORD="secret")

    made = create_heads(
        Person.Create(label="Ada"), Person.Create(label="Bea"), detail=False
    )

    assert [m.label for m in made] == ["Ada", "Bea"]
    ((query, body),) = sent_to(server)
    assert query == {} and [h["item"]["label"] for h in body["items"]] == ["Ada", "Bea"]
