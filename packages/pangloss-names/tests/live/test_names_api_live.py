"""`GET /api/names/search` on the backend under test (`pangloss_names.api`): the reference views of the items nearest a
name with their scores, as the reader may see them, and the refusals that need the database to be found. The world is
`test_names_search_live`'s (the profile `who`, `{"name": 1, "graph": 0.25}`)"""

from typing import no_type_check

import httpx
import pytest
import pytest_asyncio
from pangloss_api import create_app
from pangloss_testing.parts import one_turn
from pangloss_users import service
import test_names_search_live as search_live

pytestmark = pytest.mark.asyncio(loop_scope="session")

# (the search's own fixtures and world)
database = search_live.database
factoids_with_names = search_live.factoids_with_names
built = search_live.built

PASSWORD = "correct horse"


@pytest_asyncio.fixture(loop_scope="session")
async def client(database):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app()), base_url="http://test"
    ) as client:
        yield client


async def bearer(client) -> dict:
    await service.create_user("root", "root@example.com", PASSWORD, admin=True)
    response = await client.post(
        "/api/users/token", data={"username": "root", "password": PASSWORD}
    )
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@no_type_check
async def test_the_route_gives_reference_views_with_scores_nearest_first(
    database, client
):
    _, ids = await built(database)
    answer = await client.get(
        "/api/names/search", params={"text": "John Smith", "type": "Person"}
    )
    assert answer.status_code == 200, answer.text
    found = answer.json()
    assert (found["status"], found["profile"]) == ("ok", "who")
    results = found["results"]
    assert {r["id"] for r in results[:2]} == {ids["john"], ids["namesake"]}
    assert results[2]["id"] == ids["variant"]
    assert [round(r["score"], 6) for r in results[:2]] == [1.0, 1.0]
    assert all(r["type"] == "Person" and r["label"] for r in results)
    scores = [r["score"] for r in results]
    assert scores == sorted(scores, reverse=True)
    two = await client.get("/api/names/search", params={"text": "Smith", "k": 2})
    assert len(two.json()["results"]) == 2


@no_type_check
async def test_an_unpublished_document_only_for_a_reader_logged_in(
    database, client, factoids_with_names
):
    m, _ = await built(database, reviewed=True)
    letter = await m.Factoid.Create(label="John Smith's letter", statements=[]).save()
    await one_turn(database)
    asked = {"text": "John Smith's letter", "type": "Factoid"}
    anyone = await client.get("/api/names/search", params=asked)
    assert anyone.json()["results"] == []
    logged_in = await client.get(
        "/api/names/search", params=asked, headers=await bearer(client)
    )
    assert [r["id"] for r in logged_in.json()["results"]] == [str(letter.id)]


@no_type_check
async def test_a_text_with_no_name_in_it_is_refused(database, client):
    await built(database)
    answer = await client.get("/api/names/search", params={"text": "-- !"})
    assert answer.status_code == 422
    assert answer.json()["error"] == "NoName"


@no_type_check
async def test_before_any_rebuild_the_answer_is_pending(database, client):
    from pangloss_testing import kept_models
    from pangloss_testing.similar_models import declare

    m = kept_models.kept(declare)
    await m.Person.Create(label="John Smith").save()
    answer = await client.get("/api/names/search", params={"text": "John Smith"})
    assert answer.status_code == 200
    assert answer.json() == {"status": "pending", "profile": "who", "results": []}


@no_type_check
async def test_refusals_over_http_are_typed(database, client):
    await built(database)
    for params, error in (
        ({"text": "John", "k": 0}, "KOutOfRange"),
        ({"text": "John", "k": 101}, "KOutOfRange"),
        ({"text": "John", "profile": "nope"}, "UnknownProfile"),
        ({"text": "John", "profile": "default"}, "NoNameProfile"),
        ({"text": "John", "type": "Nope"}, "UnknownType"),
    ):
        answer = await client.get("/api/names/search", params=params)
        assert (answer.status_code, answer.json()["error"]) == (422, error), params
