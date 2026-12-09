"""`Update.save(toolchain=...)` through the SDK: the toolchain an admin's update is recorded as made by is
`?toolchain=` of the `PUT`, with its version and date, as a create sends it"""

import datetime
from types import SimpleNamespace
from urllib.parse import parse_qs
from uuid import uuid4, uuid7

import pytest
from pangloss_core import ClientSettings
from pangloss_models import Entity, ModelRegistry, ToolchainRun, initialise
from pangloss_sdk import protocol
from pangloss_sdk.databases.api import exposed_functions as api
from sdk_support import FakeServer, async_client, reference_json, sync_client


class Letter:
    pass


def instance():
    return SimpleNamespace(
        _owner=Letter, id=uuid4(), model_dump=lambda **_: {"type": "Letter"}
    )


RUN = ToolchainRun("extractor", version="1.2", date=datetime.date(2026, 11, 1))


def test_the_toolchain_is_in_the_query_of_the_update():
    assert protocol.update(instance(), toolchain="extractor").params == {
        "toolchain": "extractor"
    }
    assert protocol.update(instance(), detail=True, toolchain=RUN).params == {
        "detail": "true",
        "toolchain": "extractor",
        "toolchain_version": "1.2",
        "toolchain_date": "2026-11-01",
    }
    assert protocol.update(instance()).params is None


def puts(server):
    return [r for r in server.requests if r.method == "PUT"]


@pytest.mark.asyncio
async def test_the_async_update_sends_it():
    ModelRegistry._reset()

    class Person(Entity):
        pass

    initialise()
    server = FakeServer(lambda request: (200, reference_json(label="Ada")))
    async_client(server, USERNAME="ada", PASSWORD="secret")
    await api.update_head_node(Person.Update(id=uuid7(), label="Ada"), toolchain=RUN)
    (sent,) = puts(server)
    assert parse_qs(sent.url.query.decode()) == {
        "toolchain": ["extractor"],
        "toolchain_version": ["1.2"],
        "toolchain_date": ["2026-11-01"],
    }


def test_the_blocking_update_sends_it():
    ModelRegistry._reset()
    ClientSettings(INSTALLED_APPS=[], STORAGE="pangloss_sdk.storage:api_sync")

    class Person(Entity):
        pass

    initialise()
    server = FakeServer(lambda request: (200, reference_json(label="Ada")))
    sync_client(server, USERNAME="ada", PASSWORD="secret")
    Person.Update(id=uuid7(), label="Ada").save(toolchain="extractor")
    (sent,) = puts(server)
    assert parse_qs(sent.url.query.decode()) == {"toolchain": ["extractor"]}
