"""A create over the API that names its toolchain (`POST /api/NAME?toolchain=`, and the with-companions route): the
toolchain is checked as an update's is (`test_update_toolchain_route.py`), so a disabled one is refused with the
same words and status, before anything is written; a disabled person may still be named as a creator (old data is by
people who have left). What is stored is the conformance suite's (`test_creators.py`)"""

import asyncio
from uuid import uuid7

from conftest import PASSWORD
from fastapi.testclient import TestClient
from pangloss_api import create_app
from pangloss_api.routes import models as model_routes
from pangloss_models import Companion, Document, Entity
from pangloss_models.creators import requested_creators
from pangloss_users import service
from test_model_routes import login


def make_models():
    class Person(Entity):
        _meta = Entity.Meta(
            companions=[
                Companion(name="naming", document="Naming", entity_field="named")
            ]
        )

    class Naming(Document):
        named: Person

    return Person, Naming


def saving(monkeypatch) -> list[tuple]:
    """The creators each create is saved under (after the app is made: `initialise()` binds the storage's save)"""
    from pangloss_models.model_bases.entity import _EntityCreateBase

    given: list[tuple] = []

    async def create(self, detail=False, instructions=None):
        given.append(requested_creators.get())
        return self._owner.ReferenceView(id=uuid7(), label=self.label)

    async def heads(*instances, detail=False, instructions=None):
        given.append(requested_creators.get())
        return [
            instance._owner.ReferenceView(
                id=getattr(instance, "id", uuid7()), label="x"
            )
            for instance in instances
        ]

    monkeypatch.setattr(_EntityCreateBase, "save", create)
    monkeypatch.setattr(model_routes, "create_heads", heads)
    return given


def admin(client) -> dict:
    asyncio.run(service.create_user("root", "root@example.com", PASSWORD, admin=True))
    token = client.post(
        "/api/users/token", data={"username": "root", "password": PASSWORD}
    ).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def creates(client, headers, params: dict):
    """The create and the with-companions route, with the query given"""
    return [
        client.post(
            "/api/Person",
            params=params,
            json={"type": "Person", "label": "A"},
            headers=headers,
        ),
        client.post(
            "/api/Person/with-companions",
            params=params,
            json={
                "item": {"type": "Person", "label": "A"},
                "companions": [{"name": "naming", "document": {"label": "A named"}}],
            },
            headers=headers,
        ),
    ]


def test_a_create_naming_a_disabled_toolchain_is_refused_as_an_update_is(
    settings, monkeypatch
):
    make_models()
    client = TestClient(create_app())
    root = admin(client)
    # (one toolchain: the fake storage takes two without an email as the same email)
    asyncio.run(service.create_toolchain("old", "An old toolchain"))
    saved = saving(monkeypatch)

    for done in creates(client, root, {"toolchain": "old"}):
        assert done.status_code == 201, done.text
    assert [[c.username for c in creators] for creators in saved] == [
        ["old"],
        ["old"],
    ]

    asyncio.run(service.set_disabled("old", True))
    for refused in creates(client, root, {"toolchain": "old"}):
        assert refused.status_code == 422, refused.text
        assert refused.json()["error"] == "PanglossWriteRefused"
        assert "The toolchain 'old' is disabled, and cannot be named as one" in str(
            refused.json()["detail"]
        )
    for unknown in creates(client, root, {"toolchain": "nobody"}):
        assert unknown.status_code == 422, unknown.text
        assert "There is no user 'nobody'" in str(unknown.json()["detail"])
    assert len(saved) == 2


def test_a_create_may_name_a_disabled_person_as_its_creator(settings, monkeypatch):
    make_models()
    client = TestClient(create_app())
    root = admin(client)
    login(client, "ann")
    asyncio.run(service.set_disabled("ann", True))
    saved = saving(monkeypatch)

    for done in creates(client, root, {"created_by": "ann"}):
        assert done.status_code == 201, done.text
    assert [[(c.username, c.kind) for c in creators] for creators in saved] == [
        [("ann", "user")],
        [("ann", "user")],
    ]
