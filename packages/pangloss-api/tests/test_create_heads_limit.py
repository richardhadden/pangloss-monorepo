"""`POST /api/create-heads` makes at most `CREATE_HEADS_LIMIT` heads (a setting of the core's, 100 by default): more is
a 422 at `items`, naming the setting, before anything is checked or written; and its answer has no `ETag` (it is of
several heads, each of which says its version). What is written is the conformance suite's
(`test_create_heads_route_live.py`)"""

from uuid import uuid7

from fastapi.testclient import TestClient
from pangloss_api import create_app
from pangloss_api.routes import heads as heads_route
from pangloss_core.settings import core_default
from pangloss_models import Entity
from test_model_routes import login


def test_more_heads_than_the_setting_allows_are_refused_and_the_answer_has_no_etag(
    settings, monkeypatch
):
    class Person(Entity):
        pass

    assert core_default("CREATE_HEADS_LIMIT") == 100
    monkeypatch.setattr(settings, "CREATE_HEADS_LIMIT", 2)
    client = TestClient(create_app())
    john = login(client)
    written: list[int] = []

    async def heads(*instances, detail=False, instructions=None):
        written.append(len(instances))
        return [
            instance._owner.ReferenceView(id=uuid7(), label=instance.label)
            for instance in instances
        ]

    monkeypatch.setattr(heads_route, "create_heads", heads)

    def sent(count: int):
        items = [{"item": {"type": "Person", "label": f"P{i}"}} for i in range(count)]
        return client.post(heads_route.PATH, json={"items": items}, headers=john)

    many = sent(3)
    assert many.status_code == 422, many.text
    (problem,) = many.json()["detail"]
    assert problem["loc"] == ["body", "items"]
    assert "at most 2" in problem["msg"] and "CREATE_HEADS_LIMIT" in problem["msg"]
    assert written == []

    made = sent(2)
    assert made.status_code == 201, made.text
    assert [item["label"] for item in made.json()["items"]] == ["P0", "P1"]
    assert "etag" not in made.headers
    assert written == [2]
