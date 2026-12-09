"""`save(published=..., review_status=...)`: what the SDK sends with a create or update"""

from types import SimpleNamespace
from urllib.parse import parse_qs
from uuid import uuid4

import pytest
from pangloss_core import ClientSettings
from pangloss_models import Entity, ModelRegistry, initialise
from pangloss_sdk import protocol
from pangloss_sdk.databases.api import exposed_functions as api
from pangloss_sdk.databases.api_sync import exposed_functions as sync_api
from sdk_support import FakeServer, async_client, reference_json, sync_client


class Letter:
    pass


def instance():
    return SimpleNamespace(
        _owner=Letter,
        id=uuid4(),
        model_dump=lambda **_: {"type": "Letter"},
    )


@pytest.mark.parametrize(
    ("kwargs", "params"),
    [
        ({}, None),
        ({"detail": True}, {"detail": "true"}),
        ({"published": True}, {"review_status": "published"}),
        ({"published": False}, {"review_status": "unchecked"}),
        ({"review_status": "errors_found"}, {"review_status": "errors_found"}),
        (
            {"detail": True, "published": True},
            {"detail": "true", "review_status": "published"},
        ),
    ],
)
def test_a_create_and_an_update_say_the_status_in_the_query(kwargs, params):
    assert protocol.create(instance(), **kwargs).params == params
    assert protocol.update(instance(), **kwargs).params == params
    assert protocol.create_with_companions(instance(), {}, **kwargs).params == params


def test_a_create_with_companions_says_whom_it_is_assigned_to_as_a_create_does():
    assert protocol.create(instance(), review_assigned_to="ann").params == {
        "review_assigned_to": "ann"
    }
    assert protocol.create_with_companions(
        instance(), {}, review_assigned_to="ann", published=False
    ).params == {"review_assigned_to": "ann", "review_status": "unchecked"}


def test_published_and_a_status_may_not_both_be_given():
    with pytest.raises(ValueError):
        protocol.create(instance(), published=True, review_status="published")
    with pytest.raises(ValueError):
        protocol.create_with_companions(
            instance(), {}, published=True, review_status="published"
        )


def made_with_companions(request):
    return (201, {"item": reference_json(label="Ada"), "companions": []})


def review_query_of(server) -> list[dict[str, list[str]]]:
    return [
        {
            key: value
            for key, value in parse_qs(request.url.query.decode()).items()
            if key.startswith("review_")
        }
        for request in server.requests
        if request.url.path.endswith("/with-companions")
    ]


@pytest.mark.asyncio
async def test_the_async_save_with_companions_sends_the_status_and_the_reviewer():
    ModelRegistry._reset()

    class Person(Entity):
        pass

    initialise()
    server = FakeServer(made_with_companions)
    async_client(server, USERNAME="ada", PASSWORD="secret")
    await api.save_with_companions(
        Person.Create(label="Ada"), {}, published=True, review_assigned_to="ann"
    )
    assert review_query_of(server) == [
        {"review_status": ["published"], "review_assigned_to": ["ann"]}
    ]


def test_the_blocking_save_with_companions_sends_the_status_and_the_reviewer():
    ModelRegistry._reset()
    ClientSettings(INSTALLED_APPS=[], STORAGE="pangloss_sdk.storage:api_sync")

    class Person(Entity):
        pass

    initialise()
    server = FakeServer(made_with_companions)
    sync_client(server, USERNAME="ada", PASSWORD="secret")
    sync_api.save_with_companions(
        Person.Create(label="Ada"),
        {},
        review_status="errors_found",
        review_assigned_to="ann",
    )
    assert review_query_of(server) == [
        {"review_status": ["errors_found"], "review_assigned_to": ["ann"]}
    ]
