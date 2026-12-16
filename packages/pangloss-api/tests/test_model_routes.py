"""Routes made from the models, with the database functions replaced"""

import asyncio
import datetime
from uuid import uuid7

import pytest
from conftest import PASSWORD
from pangloss_api import create_app
from pangloss_models import (
    Document,
    Entity,
    PanglossConflictError,
    PanglossEntityInUseError,
    PanglossNotDeletableError,
    PanglossNotDeletedError,
    PanglossNotFoundError,
    PanglossReferenceError,
    PanglossWriteError,
)
from pangloss_users import service

META = {
    "created_by": "john",
    "created_when": datetime.datetime(2020, 1, 1),
    "updated_by": None,
    "updated_when": None,
}


def make_models():
    class Place(Entity):
        pass

    class Person(Entity):
        born_in: Place

    class Statement(Document):
        text: str
        about: Person

    return Place, Person, Statement


def login(client, username="john") -> dict:
    asyncio.run(service.create_user(username, f"{username}@example.com", PASSWORD))
    token = client.post(
        "/api/users/token", data={"username": username, "password": PASSWORD}
    ).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def stub(monkeypatch, model, name, function):
    """Replace a function the backend binds to a model (as a class method)"""
    monkeypatch.setattr(model, name, classmethod(function))


# ---------------------------------------------------------------------------
# Which routes there are
# ---------------------------------------------------------------------------


def test_routes_are_made_for_concrete_documents_and_entities(settings):
    class Person(Entity):
        pass

    class Poet(Person):
        pass

    class Base(Document):
        _meta = Document.Meta(abstract=True)

    class Statement(Base):
        pass

    from fastapi.testclient import TestClient

    client = TestClient(create_app())
    paths = set(client.get("/openapi.json").json()["paths"])

    # (no matter whether they are entities or documents; an entity is found by its
    # id or a URL)
    for name, item in (("Person", "ref"), ("Poet", "ref"), ("Statement", "id")):
        assert f"/api/{name}" in paths
        assert f"/api/{name}/{{{item}}}" in paths
        assert f"/api/{name}/{{{item}}}/edit" in paths
        assert f"/api/{name}/{{{item}}}/undelete" in paths
    # (an abstract class can only be read: see the test below)
    assert {path for path in paths if "Base" in path} == {
        "/api/Base",
        "/api/Base/{id}",
    }

    # The kind of the model is not in the path
    assert client.get("/api/entities/Person").status_code in (404, 422)
    assert client.get("/api/documents/Statement").status_code in (404, 422)
    # (the users' routes are still there)
    assert "/api/users/me" in paths


def test_an_abstract_class_can_be_read_but_not_changed(settings, monkeypatch):
    from fastapi.testclient import TestClient

    class Agent(Entity):
        _meta = Entity.Meta(abstract=True)

    class Poet(Agent):
        pass

    class Guild(Agent):
        pass

    client = TestClient(create_app())
    paths = client.get("/openapi.json").json()["paths"]
    # (an entity is found by an id or a URL, hence the `ref`)
    assert {
        (path, method)
        for path, methods in paths.items()
        if path.startswith("/api/Agent")
        for method in methods
    } == {
        ("/api/Agent", "get"),
        ("/api/Agent/{ref}", "get"),
        # (what refers to an entity, by field and a page at a time: reads)
        ("/api/Agent/{ref}/incoming", "get"),
        ("/api/Agent/{ref}/incoming/{field}", "get"),
        # (merging two of its entities, which may be of different subclasses, is not a change of an `Agent` as
        # such: implementation_docs/entity-identity.md)
        ("/api/Agent/{ref}/merge", "post"),
        ("/api/Agent/{ref}/merge/preview", "post"),
        ("/api/Agent/{ref}/merge/propose", "post"),
        ("/api/Agent/{ref}/merges", "get"),
    }
    headers = {"Authorization": "Bearer nothing"}
    assert client.post("/api/Agent", json={}, headers=headers).status_code == 405
    assert client.put(f"/api/Agent/{uuid7()}", json={}).status_code in (404, 405)
    assert client.delete(f"/api/Agent/{uuid7()}").status_code in (404, 405)
    assert client.get(f"/api/Agent/{uuid7()}/edit").status_code in (404, 422)

    poet_id, guild_id = uuid7(), uuid7()

    async def list_(cls, **kwargs):
        # (the items of the subclasses, as their own reference views)
        return {
            "results": [
                Poet.ReferenceView(id=poet_id, label="Homer"),
                Guild.ReferenceView(id=guild_id, label="Weavers"),
            ],
            "count": 2,
            "page": 1,
            "page_size": 25,
            "next_page": None,
            "previous_page": None,
        }

    async def get(cls, id):
        return Poet.HeadView(id=poet_id, label="Homer", meta=META)

    stub(monkeypatch, Agent, "list", list_)
    stub(monkeypatch, Agent, "get", get)

    listed = client.get("/api/Agent")
    assert listed.status_code == 200
    assert [(r["type"], r["label"]) for r in listed.json()["results"]] == [
        ("Poet", "Homer"),
        ("Guild", "Weavers"),
    ]
    found = client.get(f"/api/Agent/{poet_id}")
    assert found.status_code == 200
    # (the view of the subclass, which says where the item is)
    assert found.json()["type"] == "Poet"
    assert found.headers["Content-Location"] == f"/api/Poet/{poet_id}"


def test_a_document_that_cannot_be_made_directly_has_no_create_route(settings):
    from fastapi.testclient import TestClient

    class Statement(Document):
        _meta = Document.Meta(create_directly=False)

    # (it is inherited: a kind of statement cannot be made on its own either)
    class Activity(Statement):
        pass

    class Factoid(Document):
        statements: list[Statement]

    client = TestClient(create_app())
    paths = client.get("/openapi.json").json()["paths"]
    for name in ("Statement", "Activity"):
        assert set(paths[f"/api/{name}"]) == {"get"}
        # (what there is of it can still be read, edited, updated, deleted and undeleted)
        assert set(paths[f"/api/{name}/{{id}}"]) == {"get", "put", "delete"}
        assert f"/api/{name}/{{id}}/edit" in paths
        assert f"/api/{name}/{{id}}/undelete" in paths
    assert set(paths["/api/Factoid"]) == {"get", "post"}
    headers = {"Authorization": "Bearer nothing"}
    assert client.post("/api/Activity", json={}, headers=headers).status_code == 405


def test_no_models_no_model_routes(settings):
    from fastapi.testclient import TestClient

    paths = set(TestClient(create_app()).get("/openapi.json").json()["paths"])
    assert all(
        path.startswith(
            (
                "/api/users",
                "/api/autocomplete",
                "/api/references",
                "/api/search",
                "/api/merges",
                # (several heads of any classes: there with no model)
                "/api/create-heads",
            )
        )
        for path in paths
    )


# ---------------------------------------------------------------------------
# Who can do what
# ---------------------------------------------------------------------------


def test_reading_is_open_and_changing_needs_a_login(settings, monkeypatch):
    from fastapi.testclient import TestClient

    _, Person, Statement = make_models()
    client = TestClient(create_app())

    async def get(cls, id):
        return None

    async def list_(cls, **kwargs):
        raise AssertionError("called")

    some_id = str(uuid7())
    stub(monkeypatch, Person, "get", get)
    stub(monkeypatch, Statement, "get", get)

    # Reading does not ask who you are (the 404 is from the stub)
    assert client.get(f"/api/Person/{some_id}").status_code == 404
    assert client.get(f"/api/Statement/{some_id}").status_code == 404

    # Changing does, and nothing has been called without it
    for method, url, body in (
        ("POST", "/api/Person", {"type": "Person", "label": "x"}),
        ("POST", "/api/Statement", {"type": "Statement", "label": "x"}),
        ("GET", f"/api/Person/{some_id}/edit", None),
        ("GET", f"/api/Statement/{some_id}/edit", None),
        ("PUT", f"/api/Person/{some_id}", {"type": "Person", "id": some_id}),
        ("DELETE", f"/api/Person/{some_id}", None),
        ("POST", f"/api/Person/{some_id}/undelete", None),
        ("DELETE", f"/api/Statement/{some_id}", None),
        ("POST", f"/api/Statement/{some_id}/undelete", None),
    ):
        response = client.request(method, url, json=body)
        assert response.status_code == 401, (method, url)
        assert response.headers["www-authenticate"] == "Bearer"


# ---------------------------------------------------------------------------
# What is passed on
# ---------------------------------------------------------------------------


def test_list_parameters(settings, monkeypatch):
    from fastapi.testclient import TestClient

    _, Person, _ = make_models()
    client = TestClient(create_app())
    seen = []

    async def list_(cls, **kwargs):
        seen.append(kwargs)
        return {
            "results": [],
            "count": 0,
            "page": kwargs["page_number"] or 1,
            "page_size": kwargs["page_size"] or 50,
            "next_page": None,
            "previous_page": None,
        }

    stub(monkeypatch, Person, "list", list_)

    assert client.get("/api/Person").status_code == 200
    assert seen[-1] == {
        "search_terms": None,
        "page_number": None,
        "page_size": None,
        "deep_search": False,
        "published": None,
        "review_status": None,
        "used_only": False,
        "use_counts": False,
    }

    response = client.get(
        "/api/Person",
        params={"q": "smith", "deep": "true", "page": 2, "page_size": 10},
    )
    assert response.status_code == 200
    assert seen[-1] == {
        "search_terms": "smith",
        "page_number": 2,
        "page_size": 10,
        "deep_search": True,
        "published": None,
        "review_status": None,
        "used_only": False,
        "use_counts": False,
    }
    assert response.json()["page"] == 2

    # (an order is passed on only when it is asked for; one there is not is refused here)
    for order in ("label", "newest", "recent", "oldest"):
        assert client.get("/api/Person", params={"order": order}).status_code == 200
        assert seen[-1]["order"] == order and seen[-1]["search_terms"] is None
    assert (
        client.get("/api/Person", params={"order": "alphabetical"}).status_code == 422
    )
    assert client.get("/api/Person", params={"order": "oldest"}).status_code == 200
    assert client.get("/api/Person", params={"by": "ann", "q": "a"}).status_code == 200
    assert seen[-1]["by"] == "ann" and "order" not in seen[-1]
    assert "order" not in seen[-1] or seen[-1]["order"] == "oldest"

    assert (
        client.get(
            "/api/Person", params={"published": "false", "review_status": "unchecked"}
        ).status_code
        == 200
    )
    assert seen[-1]["published"] is False and seen[-1]["review_status"] == "unchecked"

    for bad in ({"page": 0}, {"page_size": 0}, {"page_size": 100000}, {"page": "x"}):
        assert client.get("/api/Person", params=bad).status_code == 422


def test_get_returns_the_head_view_in_camel_case(settings, monkeypatch):
    from fastapi.testclient import TestClient

    Place, Person, _ = make_models()
    client = TestClient(create_app())
    place_id, person_id = uuid7(), uuid7()

    async def get(cls, id):
        assert id == person_id
        return Person.HeadView(
            id=person_id,
            label="John",
            meta=META,
            born_in=[{"type": "Place", "id": place_id, "label": "Paris"}],
        )

    stub(monkeypatch, Person, "get", get)
    response = client.get(f"/api/Person/{person_id}")
    assert response.status_code == 200
    body = response.json()
    assert body["bornIn"]["label"] == "Paris"
    assert [c["username"] for c in body["meta"]["createdBy"]] == ["john"]
    assert "born_in" not in body
    assert "created_by" not in body["meta"]

    def keys(value):
        if isinstance(value, dict):
            for key, item in value.items():
                yield key
                yield from keys(item)
        elif isinstance(value, list):
            for item in value:
                yield from keys(item)

    assert not [key for key in keys(body) if "_" in key]


def test_an_entity_is_read_apart_from_what_refers_to_it(settings, monkeypatch):
    """`?incoming_limit=0` reads the entity alone (`incomingCounts` null), `?extras=false` leaves out what installed
    apps add, and `GET .../incoming` reads the first of every incoming field with the counts"""
    from fastapi.testclient import TestClient
    from pangloss_core import storage_of
    from pangloss_models import hooks

    Place, Person, Statement = make_models()
    client = TestClient(create_app())
    place_id, person_id, statement_id = uuid7(), uuid7(), uuid7()
    asked: list[tuple] = []

    async def without_incoming(cls, id):
        asked.append(("without", cls, id))
        return Person.HeadView(
            id=person_id,
            label="John",
            meta=META,
            born_in=[{"type": "Place", "id": place_id, "label": "Paris"}],
        )

    async def incoming_fields(cls, id, limit):
        asked.append(("fields", cls, id, limit))
        operations = storage_of().operations
        return operations.IncomingFields(
            model=Person,
            counts={"about_reverse": 3},
            fields={
                "about_reverse": [
                    Statement.ReferenceView(
                        id=statement_id, label="A statement", meta=META
                    )
                ]
            },
        )

    operations = storage_of().operations
    monkeypatch.setattr(
        operations, "get_entity_without_incoming", without_incoming, raising=False
    )
    monkeypatch.setattr(
        operations, "get_incoming_fields", incoming_fields, raising=False
    )
    from pangloss_cypher.read_functions import IncomingFields

    monkeypatch.setattr(operations, "IncomingFields", IncomingFields, raising=False)

    async def extra(owner, view):
        return {"_extra": owner.__name__}

    monkeypatch.setattr(hooks, "head_view_extras", [extra])

    # the entity alone, with the apps' extras
    response = client.get(f"/api/Person/{person_id}?incoming_limit=0")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["label"] == "John" and body["aboutReverse"] == []
    assert body["incomingCounts"] is None and body["_extra"] == "Person"
    # and without them
    body = client.get(f"/api/Person/{person_id}?incoming_limit=0&extras=false").json()
    assert "_extra" not in body and body["incomingCounts"] is None
    assert asked == [("without", Person, person_id)] * 2

    # what refers to it, by field
    response = client.get(f"/api/Person/{person_id}/incoming?limit=25")
    assert response.status_code == 200, response.text
    assert response.json() == {
        "limit": 25,
        "counts": {"aboutReverse": 3},
        "fields": {
            "aboutReverse": [
                {
                    "id": str(statement_id),
                    "type": "Statement",
                    "label": "A statement",
                    "meta": response.json()["fields"]["aboutReverse"][0]["meta"],
                }
            ]
        },
    }
    assert asked[-1] == ("fields", Person, person_id, 25)
    # (a document has no such route; a limit must be given within bounds)
    assert client.get(f"/api/Statement/{statement_id}/incoming").status_code == 404
    assert client.get(f"/api/Person/{person_id}/incoming?limit=0").status_code == 422


def test_create_passes_detail_and_accepts_either_naming(settings, monkeypatch):
    from fastapi.testclient import TestClient
    from pangloss_models.model_bases.entity import _EntityCreateBase

    Place, Person, _ = make_models()
    client = TestClient(create_app())
    headers = login(client)
    saved = []
    place_id = str(uuid7())

    async def save(self, detail=False):
        saved.append((self, detail))
        return Person.ReferenceView(id=uuid7(), label=self.label)

    monkeypatch.setattr(_EntityCreateBase, "save", save)

    for key in ("born_in", "bornIn"):
        response = client.post(
            "/api/Person",
            json={
                "type": "Person",
                "label": "John",
                key: {"type": "Place", "id": place_id},
            },
            headers=headers,
        )
        assert response.status_code == 201, response.text
        assert response.json()["label"] == "John"

    assert [detail for _, detail in saved] == [False, False]
    assert str(saved[0][0].born_in.id) == place_id

    # (what is not valid never gets to the database)
    for body in (
        {"type": "Person"},
        {"type": "Person", "label": "x", "born_in": {"type": "Person", "id": place_id}},
        {"type": "Statement", "label": "x"},
    ):
        response = client.post("/api/Person", json=body, headers=headers)
        assert response.status_code == 422
    assert len(saved) == 2


def test_update_needs_the_same_id_in_the_path_and_the_body(settings, monkeypatch):
    from fastapi.testclient import TestClient
    from pangloss_models.model_bases.entity import _EntityUpdateBase

    _, Person, _ = make_models()
    client = TestClient(create_app())
    headers = login(client)
    saved = []

    async def save(self, detail=False, expected_version=None):
        saved.append((self.id, detail, expected_version))
        return Person.ReferenceView(id=self.id, label=self.label)

    monkeypatch.setattr(_EntityUpdateBase, "save", save)

    person_id = uuid7()
    body = {
        "type": "Person",
        "id": str(person_id),
        "label": "John",
        "bornIn": {"type": "Place", "id": str(uuid7())},
    }

    response = client.put(
        f"/api/Person/{person_id}",
        json=body,
        headers={**headers, "If-Match": '"2"'},
    )
    assert response.status_code == 200, response.text
    assert saved == [(person_id, False, 2)]

    response = client.put(
        f"/api/Person/{uuid7()}", json=body, headers={**headers, "If-Match": '"2"'}
    )
    assert response.status_code == 400
    assert len(saved) == 1


def test_an_item_of_a_fulfilling_class_is_not_updated_at_the_fulfilled_class_route(
    settings, monkeypatch
):
    """A `Coronation` that fulfils `PresenceAt` is found by a read of `PresenceAt`, as an item of a subclass is: an
    update of it at `/api/PresenceAt/{id}` is a 409, as at a parent class's route; one of a `PresenceAt` is made"""
    from types import SimpleNamespace

    from fastapi.testclient import TestClient
    from pangloss_models import Fulfils
    from pangloss_models.model_bases.document import _DocumentUpdateBase

    class Person(Entity):
        pass

    class PresenceAt(Document):
        present: Person

    class Coronation(Document, Fulfils[PresenceAt]):
        present: Person
        title: str

    client = TestClient(create_app())
    headers = {**login(client), "If-Match": '"1"'}
    stored: dict = {}
    saved = []

    async def get(cls, id):
        return SimpleNamespace(id=id, type=stored[id])

    async def save(self, detail=False, expected_version=None, **kwargs):
        saved.append(self.id)
        return PresenceAt.ReferenceView(id=self.id, label=self.label)

    stub(monkeypatch, PresenceAt, "get", get)
    monkeypatch.setattr(_DocumentUpdateBase, "save", save)

    def body(id):
        return {
            "type": "PresenceAt",
            "id": str(id),
            "label": "Louis at Reims",
            "present": {"type": "Person", "id": str(uuid7())},
        }

    crowned, present = uuid7(), uuid7()
    stored.update({crowned: "Coronation", present: "PresenceAt"})

    refused = client.put(
        f"/api/PresenceAt/{crowned}", json=body(crowned), headers=headers
    )
    assert refused.status_code == 409, refused.text
    assert f"/api/Coronation/{crowned}" in refused.json()["detail"]
    assert saved == []

    made = client.put(f"/api/PresenceAt/{present}", json=body(present), headers=headers)
    assert made.status_code == 200, made.text
    assert saved == [present]


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("error", "status_code"),
    [
        (PanglossNotFoundError("gone"), 404),
        (PanglossConflictError("clash"), 409),
        (PanglossNotDeletedError("not deleted"), 409),
        (PanglossReferenceError("no such entity"), 422),
        (PanglossNotDeletableError("nested"), 400),
        (PanglossWriteError("rejected"), 400),
    ],
)
def test_errors_from_the_database_become_statuses(
    settings, monkeypatch, error, status_code
):
    from fastapi.testclient import TestClient

    _, Person, _ = make_models()
    client = TestClient(create_app())
    headers = login(client)

    async def delete(cls, id):
        raise error

    stub(monkeypatch, Person, "delete", delete)
    response = client.delete(f"/api/Person/{uuid7()}", headers=headers)
    assert response.status_code == status_code
    assert response.json() == {"detail": str(error), "error": type(error).__name__}


def test_an_entity_in_use_says_what_refers_to_it(settings, monkeypatch):
    from fastapi.testclient import TestClient

    _, Person, _ = make_models()
    client = TestClient(create_app())
    headers = login(client)
    referrer = uuid7()

    async def delete(cls, id):
        raise PanglossEntityInUseError(
            "in use",
            entity_id=id,
            referenced_by=[{"id": referrer, "type": "Statement", "label": "S"}],
        )

    stub(monkeypatch, Person, "delete", delete)
    response = client.delete(f"/api/Person/{uuid7()}", headers=headers)
    assert response.status_code == 409
    assert response.json() == {
        "detail": "in use",
        "error": "PanglossEntityInUseError",
        "referencedBy": [{"id": str(referrer), "type": "Statement", "label": "S"}],
    }


def test_deletable_says_whether_and_why_not(settings, monkeypatch):
    from fastapi.testclient import TestClient
    from pangloss_cypher.delete_node import DeletionCheck

    from fake_api_db import exposed_functions

    _, Person, _ = make_models()
    client = TestClient(create_app())
    headers = login(client)
    referrer = uuid7()
    asked = []

    async def check_deletable(cls, id):
        asked.append((cls.__name__, id))
        return DeletionCheck(
            deletable=False,
            reason="in use",
            referenced_by=[{"id": referrer, "type": "Statement", "label": "S"}],
            reference_count=1,
        )

    monkeypatch.setattr(exposed_functions, "check_deletable", check_deletable)
    person_id = uuid7()
    assert client.get(f"/api/Person/{person_id}/deletable").status_code == 401
    response = client.get(f"/api/Person/{person_id}/deletable", headers=headers)
    assert response.status_code == 200
    assert response.json() == {
        "deletable": False,
        "reason": "in use",
        "referencedBy": [{"id": str(referrer), "type": "Statement", "label": "S"}],
        "referenceCount": 1,
    }
    assert asked == [("Person", person_id)]


def test_version_says_where_an_item_stands(settings, monkeypatch):
    import datetime

    from fastapi.testclient import TestClient
    from pangloss_cypher.read_functions import HeadState

    from fake_api_db import exposed_functions

    _, Person, _ = make_models()
    client = TestClient(create_app())
    headers = login(client)
    survivor = uuid7()
    when = datetime.datetime(2026, 12, 2, 10, 30, tzinfo=datetime.UTC)
    asked = []

    async def head_state(id):
        asked.append(id)
        if len(asked) > 1:
            return None
        return HeadState(
            type="Person",
            version=3,
            updated_by="ann",
            updated_when=when,
            deleted=False,
            merged_into=survivor,
        )

    monkeypatch.setattr(exposed_functions, "head_state", head_state)
    person_id = uuid7()
    assert client.get(f"/api/Person/{person_id}/version").status_code == 401
    response = client.get(f"/api/Person/{person_id}/version", headers=headers)
    assert response.status_code == 200
    assert response.headers["ETag"] == '"3"'
    assert response.json() == {
        "type": "Person",
        "version": 3,
        "updatedBy": "ann",
        "updatedWith": [],
        "updatedWhen": "2026-12-02T10:30:00Z",
        "deleted": False,
        "mergedInto": str(survivor),
    }
    assert asked == [person_id]
    # (no head of that id)
    assert (
        client.get(f"/api/Person/{person_id}/version", headers=headers).status_code
        == 404
    )
    # (only at an id, as every route that is not the read)
    assert (
        client.get(
            "/api/Person/https://example.com/people/john/version", headers=headers
        ).status_code
        == 400
    )


def test_delete_and_undelete_give_no_content(settings, monkeypatch):
    from fastapi.testclient import TestClient

    _, _, Statement = make_models()
    client = TestClient(create_app())
    headers = login(client)
    calls = []

    async def delete(cls, id):
        calls.append(("delete", id))

    async def undelete(cls, id):
        calls.append(("undelete", id))

    stub(monkeypatch, Statement, "delete", delete)
    stub(monkeypatch, Statement, "undelete", undelete)

    document_id = uuid7()
    response = client.delete(f"/api/Statement/{document_id}", headers=headers)
    assert response.status_code == 204
    assert response.content == b""
    response = client.post(f"/api/Statement/{document_id}/undelete", headers=headers)
    assert response.status_code == 204
    assert calls == [("delete", document_id), ("undelete", document_id)]


def test_delete_and_undelete_pass_down_a_version_only_when_given_one(
    settings, monkeypatch
):
    """`If-Match` is optional on a delete and an undelete (no 428): given, the version is checked in the write's
    transaction, and a stale one is a 412 as an update's is"""
    from fastapi.testclient import TestClient
    from pangloss_models import PanglossVersionConflictError

    _, _, Statement = make_models()
    client = TestClient(create_app())
    headers = login(client)
    calls = []

    async def written(op, id, expected_version=None):
        calls.append((op, expected_version))
        if expected_version is not None and expected_version != 3:
            raise PanglossVersionConflictError(
                f"{id} is at version 3, not {expected_version}", current_version=3
            )

    async def delete(cls, id, **kwargs):
        await written("delete", id, **kwargs)

    async def undelete(cls, id, **kwargs):
        await written("undelete", id, **kwargs)

    stub(monkeypatch, Statement, "delete", delete)
    stub(monkeypatch, Statement, "undelete", undelete)

    document_id = uuid7()
    for op, send in (
        ("delete", lambda h: client.delete(f"/api/Statement/{document_id}", headers=h)),
        (
            "undelete",
            lambda h: client.post(f"/api/Statement/{document_id}/undelete", headers=h),
        ),
    ):
        calls.clear()
        assert send(headers).status_code == 204
        assert send({**headers, "If-Match": "*"}).status_code == 204
        assert send({**headers, "If-Match": '"3"'}).status_code == 204
        stale = send({**headers, "If-Match": '"2"'})
        assert stale.status_code == 412
        assert stale.json()["currentVersion"] == 3
        assert stale.headers["ETag"] == '"3"'
        assert calls == [(op, None), (op, None), (op, 3), (op, 2)]
        # (one that is not a version is refused before anything is asked)
        assert send({**headers, "If-Match": 'W/"3"'}).status_code == 400
        assert send({**headers, "If-Match": "three"}).status_code == 400
        assert len(calls) == 4


def test_a_synchronous_backend_works_too(settings, monkeypatch):
    """(the database functions of the SDK stubs are not async)"""
    from fastapi.testclient import TestClient

    _, Person, _ = make_models()
    client = TestClient(create_app())
    headers = login(client)
    deleted = []

    def delete(cls, id):
        deleted.append(id)

    stub(monkeypatch, Person, "delete", delete)
    person_id = uuid7()
    response = client.delete(f"/api/Person/{person_id}", headers=headers)
    assert response.status_code == 204
    assert deleted == [person_id]


def test_entities_are_found_by_url_as_well_as_by_id(settings, monkeypatch):
    from fastapi.testclient import TestClient

    Place, Person, Statement = make_models()
    client = TestClient(create_app())
    headers = login(client)
    person_id, place_id = uuid7(), uuid7()
    url = "http://example.com/people/john"
    asked = []

    def head_view():
        return Person.HeadView(
            id=person_id,
            label="John",
            meta=META,
            born_in=[{"type": "Place", "id": place_id, "label": "Paris"}],
        )

    async def get(cls, id):
        asked.append(("get", id))
        return head_view() if str(id) in (url, str(person_id)) else None

    async def get_for_edit(cls, id):
        asked.append(("edit", id))
        return Person.EditView(
            id=person_id,
            label="John",
            meta=META,
            born_in=[{"type": "Place", "id": place_id, "label": "Paris"}],
        )

    async def delete(cls, id):
        asked.append(("delete", id))

    async def undelete(cls, id):
        asked.append(("undelete", id))

    stub(monkeypatch, Person, "get", get)
    stub(monkeypatch, Person, "get_for_edit", get_for_edit)
    stub(monkeypatch, Person, "delete", delete)
    stub(monkeypatch, Person, "undelete", undelete)

    # By the URL, as it is: no login, as for reading by id
    response = client.get(f"/api/Person/{url}")
    assert response.status_code == 200, response.text
    assert response.json()["id"] == str(person_id)
    assert response.json()["bornIn"]["label"] == "Paris"
    # (what is passed on is a URL, which is what tells the database not to use an id)
    kind, passed = asked[-1]
    assert str(passed) == url
    assert not isinstance(passed, str | type(person_id))

    # By the id, as before
    assert client.get(f"/api/Person/{person_id}").status_code == 200
    assert asked[-1] == ("get", person_id)

    # A server may have merged the slashes of "http://"
    assert client.get("/api/Person/http:/example.com/people/john").status_code == 200
    assert str(asked[-1][1]) == url
    assert client.get("/api/Person/HTTP://example.com/people/john").status_code == 200

    # A URL with a query string: it is the URL's
    client.get(f"/api/Person/{url}?id=5&x=y")
    assert str(asked[-1][1]) == f"{url}?id=5&x=y"

    # Not found
    missing = client.get("/api/Person/http://example.com/people/jane")
    assert missing.status_code == 404
    assert "URL http://example.com/people/jane" in missing.json()["detail"]
    assert "with id" in client.get(f"/api/Person/{uuid7()}").json()["detail"]

    # Neither an id nor a URL
    for bad in ("john", "ftp://example.com/john", "http://"):
        assert client.get(f"/api/Person/{bad}").status_code == 422, bad

    # Loading to edit, and changes, are only ever at an id: at a URL they are refused
    # (and nothing is called), at the id they are done
    body = {
        "type": "Person",
        "id": str(person_id),
        "label": "John",
        "bornIn": {"type": "Place", "id": str(place_id)},
    }
    before = len(asked)
    for method, suffix, json in (
        ("GET", "/edit", None),
        ("PUT", "", body),
        ("DELETE", "", None),
        ("POST", "/undelete", None),
    ):
        path = f"/api/Person/{url}{suffix}"
        assert client.request(method, path, json=json).status_code == 401
        response = client.request(method, path, json=json, headers=headers)
        assert response.status_code == 400, (method, suffix)
        assert "at the id of an entity" in response.json()["detail"]
    assert len(asked) == before

    for method, suffix, expected in (
        ("GET", "/edit", "edit"),
        ("DELETE", "", "delete"),
        ("POST", "/undelete", "undelete"),
    ):
        path = f"/api/Person/{person_id}{suffix}"
        response = client.request(method, path, headers=headers)
        assert response.status_code in (200, 204), (method, suffix)
        assert asked[-1] == (expected, person_id)

    # (what is neither is not valid)
    assert client.delete("/api/Person/john", headers=headers).status_code == 422

    # A document is found by its id only
    assert client.get(f"/api/Statement/{url}").status_code == 404
    assert client.get("/api/Statement/not-an-id").status_code == 422


def test_a_route_at_an_entity_names_the_parameters_that_are_its_own_and_not_the_url_s():
    """`reference_from`, which an app's route at an entity uses with its own parameters (the similar route of
    pangloss-vectors): the rest of the query string is the URL's"""
    from fastapi import HTTPException
    from pangloss_api.routes.models import OWN_PARAMETERS, reference_from
    from starlette.requests import Request

    def request(query: str) -> Request:
        return Request(
            {
                "type": "http",
                "scheme": "http",
                "server": ("test", 80),
                "path": "/api/Person/x",
                "query_string": query.encode(),
                "headers": [],
            }
        )

    url = "http://example.com/people/john"
    own = {"profile", "type", "limit"}
    asked = request("id=7&limit=3&profile=default")
    assert str(reference_from(asked, url, own)) == f"{url}?id=7"
    assert str(reference_from(request("limit=3"), url, own)) == url
    # (another route's own parameters are the URL's here)
    assert str(reference_from(request("limit=3"), url, OWN_PARAMETERS)) == (
        f"{url}?limit=3"
    )
    # (merged slashes, as `parse_reference`)
    assert str(reference_from(request(""), "http:/example.com/p", own)) == (
        "http://example.com/p"
    )
    # An id is an id, whatever the query
    person_id = uuid7()
    assert reference_from(asked, str(person_id), own) == person_id
    # Neither
    with pytest.raises(HTTPException) as refused:
        reference_from(asked, "john", own)
    assert refused.value.status_code == 422


@pytest.mark.parametrize("name", ["users", "Users", "docs", "Docs", "redoc"])
def test_a_model_cannot_have_the_name_of_other_routes(settings, name):
    from pangloss_models import PanglossInitialisationError

    type(name, (Entity,), {"__module__": __name__})
    with pytest.raises(PanglossInitialisationError, match="cannot be called"):
        create_app()


# ---------------------------------------------------------------------------
# Versions
# ---------------------------------------------------------------------------


def person_body(person_id):
    return {
        "type": "Person",
        "id": str(person_id),
        "label": "John",
        "bornIn": {"type": "Place", "id": str(uuid7())},
    }


def test_an_update_must_say_which_version_it_is_based_on(settings, monkeypatch):
    from fastapi.testclient import TestClient
    from pangloss_models.model_bases.entity import _EntityUpdateBase

    _, Person, _ = make_models()
    client = TestClient(create_app())
    headers = login(client)
    saved = []

    async def save(self, detail=False, expected_version=None):
        saved.append(expected_version)
        return Person.ReferenceView(id=self.id, label=self.label)

    monkeypatch.setattr(_EntityUpdateBase, "save", save)
    person_id = uuid7()
    url = f"/api/Person/{person_id}"

    # Without it: refused, and nothing is called
    response = client.put(url, json=person_body(person_id), headers=headers)
    assert response.status_code == 428
    assert "If-Match" in response.json()["detail"]
    assert saved == []

    # The ETag of the edit view, in quotes or not
    for header, expected in (('"1"', 1), ('"12"', 12), ("3", 3), (' "4" ', 4)):
        response = client.put(
            url, json=person_body(person_id), headers={**headers, "If-Match": header}
        )
        assert response.status_code == 200, (header, response.text)
        assert saved[-1] == expected

    # `*` updates whatever the version is
    response = client.put(
        url, json=person_body(person_id), headers={**headers, "If-Match": "*"}
    )
    assert response.status_code == 200
    assert saved[-1] is None

    # Not a version
    before = len(saved)
    for header in ('"x"', '"0"', '"-1"', '"1', 'W/"1"', '"1", "2"', ""):
        response = client.put(
            url, json=person_body(person_id), headers={**headers, "If-Match": header}
        )
        assert response.status_code == 400, header
    assert len(saved) == before


def test_etags_are_the_versions(settings, monkeypatch):
    from fastapi.testclient import TestClient
    from pangloss_models.model_bases.entity import _EntityCreateBase, _EntityUpdateBase

    Place, Person, Statement = make_models()
    client = TestClient(create_app())
    headers = login(client)
    person_id = uuid7()

    async def get_for_edit(cls, id):
        return Person.EditView(
            id=person_id,
            label="John",
            meta={**META, "version": 7},
            born_in=[{"type": "Place", "id": uuid7(), "label": "Paris"}],
        )

    async def get_statement(cls, id):
        return Statement.HeadView(
            id=id,
            label="S",
            text="x",
            about=[{"type": "Person", "id": person_id, "label": "John"}],
            meta={**META, "version": 3},
        )

    async def save_new(self, detail=False):
        return Person.ReferenceView(id=person_id, label=self.label)

    async def save_update(self, detail=False, expected_version=None):
        if detail:
            return Person.HeadView(
                id=person_id,
                label=self.label,
                meta={**META, "version": 99},
                born_in=[{"type": "Place", "id": uuid7(), "label": "Paris"}],
            )
        return Person.ReferenceView(id=person_id, label=self.label)

    stub(monkeypatch, Person, "get_for_edit", get_for_edit)
    stub(monkeypatch, Statement, "get", get_statement)
    monkeypatch.setattr(_EntityCreateBase, "save", save_new)
    monkeypatch.setattr(_EntityUpdateBase, "save", save_update)

    # The edit view says the version it has (of an entity, or of a document)
    response = client.get(f"/api/Person/{person_id}/edit", headers=headers)
    assert response.headers["etag"] == '"7"'
    assert response.json()["meta"]["version"] == 7
    response = client.get(f"/api/Statement/{uuid7()}/edit", headers=headers)
    assert response.headers["etag"] == '"3"'

    # A new one is at version 1
    response = client.post(
        "/api/Person",
        json={
            "type": "Person",
            "label": "J",
            "bornIn": {"type": "Place", "id": str(uuid7())},
        },
        headers=headers,
    )
    assert response.status_code == 201
    assert response.headers["etag"] == '"1"'

    # An update gives the version it made, to go on from
    url = f"/api/Person/{person_id}"
    response = client.put(
        url, json=person_body(person_id), headers={**headers, "If-Match": '"7"'}
    )
    assert response.headers["etag"] == '"8"'
    # ... from the whole thing, if that is returned
    response = client.put(
        url,
        json=person_body(person_id),
        params={"detail": "true"},
        headers={**headers, "If-Match": '"7"'},
    )
    assert response.headers["etag"] == '"99"'
    # ... and not known after an update of whatever version it was
    response = client.put(
        url, json=person_body(person_id), headers={**headers, "If-Match": "*"}
    )
    assert response.status_code == 200
    assert "etag" not in response.headers


def test_an_update_of_an_old_version_is_refused_with_the_new_one(settings, monkeypatch):
    from fastapi.testclient import TestClient
    from pangloss_models import PanglossVersionConflictError
    from pangloss_models.model_bases.entity import _EntityUpdateBase

    _, Person, _ = make_models()
    client = TestClient(create_app())
    headers = login(client)

    async def save(self, detail=False, expected_version=None):
        raise PanglossVersionConflictError("it has been updated", current_version=5)

    monkeypatch.setattr(_EntityUpdateBase, "save", save)
    person_id = uuid7()
    response = client.put(
        f"/api/Person/{person_id}",
        json=person_body(person_id),
        headers={**headers, "If-Match": '"4"'},
    )
    assert response.status_code == 412
    assert response.json() == {
        "detail": "it has been updated",
        "error": "PanglossVersionConflictError",
        "currentVersion": 5,
    }
    assert response.headers["etag"] == '"5"'


def test_a_list_that_cannot_be_put_in_the_order_asked_for_is_a_422(
    settings, monkeypatch
):
    from fastapi.testclient import TestClient
    from pangloss_models import PanglossSearchError

    _, Person, _ = make_models()
    client = TestClient(create_app())

    async def list_(cls, **kwargs):
        raise PanglossSearchError("a list is put in order only when it is not searched")

    stub(monkeypatch, Person, "list", list_)
    response = client.get("/api/Person", params={"q": "smith", "order": "recent"})
    assert response.status_code == 422
    assert "only when it is not searched" in response.json()["detail"]
