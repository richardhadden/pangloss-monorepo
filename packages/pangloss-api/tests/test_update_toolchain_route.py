"""An update over the API made by a toolchain (`PUT /api/NAME/{id}?toolchain=`): only an admin may say so, the name
must be of a toolchain that is not disabled, and the save is then made as that toolchain (`creators.writing_as`, as a
create's creators). What is stored is the conformance suite's (`test_update_by_toolchain.py`)"""

import asyncio
import datetime
from uuid import uuid7

from conftest import PASSWORD
from fastapi.testclient import TestClient
from pangloss_api import create_app
from pangloss_models import Entity
from pangloss_models.creators import requested_creators
from pangloss_users import service
from test_model_routes import login


def make_models():
    class Person(Entity):
        pass

    return Person


def saving(monkeypatch) -> list[tuple]:
    """The creators each update is saved under (after the app is made: `initialise()` binds the storage's save)"""
    from pangloss_models.model_bases.entity import _EntityUpdateBase

    given: list[tuple] = []

    async def update(self, detail=False, expected_version=None, instructions=None):
        given.append(requested_creators.get())
        return self._owner.ReferenceView(id=self.id, label=self.label)

    monkeypatch.setattr(_EntityUpdateBase, "save", update)
    return given


def admin(client) -> dict:
    asyncio.run(service.create_user("root", "root@example.com", PASSWORD, admin=True))
    token = client.post(
        "/api/users/token", data={"username": "root", "password": PASSWORD}
    ).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def put(client, headers, params: dict):
    person_id = uuid7()
    return client.put(
        f"/api/Person/{person_id}",
        params=params,
        json={"type": "Person", "id": str(person_id), "label": "A"},
        headers={**headers, "If-Match": '"1"'},
    )


def test_an_admin_updates_as_a_toolchain(settings, monkeypatch):
    make_models()
    client = TestClient(create_app())
    root = admin(client)
    asyncio.run(service.create_toolchain("extractor", "The extractor"))
    saved = saving(monkeypatch)

    done = put(
        client,
        root,
        {
            "toolchain": "extractor",
            "toolchainVersion": "1.2",
            "toolchain_date": "2026-11-01",
        },
    )
    assert done.status_code == 200, done.text
    (creators,) = saved
    assert [(c.username, c.kind, c.version, c.date) for c in creators] == [
        ("extractor", "toolchain", "1.2", datetime.date(2026, 11, 1))
    ]
    # (without it, as the user of the request: nothing is asked)
    assert put(client, root, {}).status_code == 200
    assert saved[1] is None


def test_only_an_admin_names_the_toolchain_of_an_update(settings, monkeypatch):
    make_models()
    client = TestClient(create_app())
    ann = login(client, "ann")
    asyncio.run(service.create_toolchain("extractor", "The extractor"))
    saved = saving(monkeypatch)

    refused = put(client, ann, {"toolchain": "extractor"})
    assert refused.status_code == 403, refused.text
    assert "Only an admin" in refused.json()["detail"]
    assert saved == []


def test_the_toolchain_must_be_a_toolchain_user_that_is_not_disabled(
    settings, monkeypatch
):
    make_models()
    client = TestClient(create_app())
    root = admin(client)
    login(client, "ann")
    # (one toolchain: the fake storage takes two without an email as the same email)
    asyncio.run(service.create_toolchain("old", "An old toolchain"))
    saved = saving(monkeypatch)

    unknown = put(client, root, {"toolchain": "nobody"})
    assert unknown.status_code == 422, unknown.text
    assert unknown.json()["error"] == "PanglossWriteRefused"
    assert "There is no user 'nobody'" in str(unknown.json()["detail"])

    person = put(client, root, {"toolchain": "ann"})
    assert person.status_code == 422, person.text
    assert "'ann' is a user, and cannot be named as a toolchain" in str(
        person.json()["detail"]
    )

    asyncio.run(service.set_disabled("old", True))
    disabled = put(client, root, {"toolchain": "old"})
    assert disabled.status_code == 422, disabled.text
    assert "'old' is disabled" in str(disabled.json()["detail"])

    # (a version or date of no toolchain, and people, which an update does not take)
    orphan = put(client, root, {"toolchainVersion": "1"})
    assert orphan.status_code == 422, orphan.text
    people = put(client, root, {"created_by": "ann"})
    assert people.status_code == 422, people.text
    assert saved == []
