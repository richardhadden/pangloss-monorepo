"""Review's middleware (`RequestedStatus`) reads `?review_status=` only on a model's create and update routes, and
passes every other request on untouched. With a dummy app in place of the API: no database"""

import asyncio
from types import SimpleNamespace

import pytest
from pangloss_models import hooks
from pangloss_review.api import RequestedStatus


@pytest.fixture
def middleware(monkeypatch):
    """The middleware over an app that records the query string it was given and the status asked while it ran"""
    import pangloss_api.routes.models as model_routes

    monkeypatch.setattr(
        model_routes,
        "routable_models",
        lambda: [
            SimpleNamespace(__name__="Letter"),
            SimpleNamespace(__name__="Person"),
        ],
    )
    seen: list[tuple[bytes, str | None]] = []

    async def app(scope, receive, send):
        seen.append((scope["query_string"], hooks.requested_review_status.get()))
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    return RequestedStatus(app), seen


def call(middleware, method: str, path: str, query: str) -> int:
    sent: list[dict] = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        sent.append(message)

    scope = {
        "type": "http",
        "method": method,
        "path": path,
        "query_string": query.encode(),
        "headers": [],
    }
    asyncio.run(middleware(scope, receive, send))
    return sent[0]["status"]


@pytest.mark.parametrize(
    "method, path",
    [
        ("POST", "/api/Letter"),
        ("POST", "/api/Person/with-companions"),
        # (several heads at once, of any classes)
        ("POST", "/api/create-heads"),
        ("PUT", "/api/Letter/0e2d6c3a-62a4-4a7e-8f0e-8d1f2b6c9a11"),
        # (an entity is updated at one of its URLs too)
        ("PUT", "/api/Person/https://example.org/person/1"),
    ],
)
def test_a_models_create_or_update_has_the_status_read_and_taken_out(
    middleware, method, path
):
    status_asked, seen = middleware
    assert (
        call(status_asked, method, path, "review_status=published&detail=true") == 200
    )
    assert seen == [(b"detail=true", "published")]


@pytest.mark.parametrize(
    "method, path",
    [
        # (other packages' routes, and the API's own)
        ("POST", "/api/criteria/resolve"),
        ("POST", "/api/reconcile/candidates"),
        ("POST", "/api/Person/0e2d6c3a-62a4-4a7e-8f0e-8d1f2b6c9a11/merge"),
        ("POST", "/api/merges/0e2d6c3a-62a4-4a7e-8f0e-8d1f2b6c9a11/verify"),
        ("POST", "/api/search"),
        ("POST", "/api/review/0e2d6c3a-62a4-4a7e-8f0e-8d1f2b6c9a11/status"),
        # (a model's routes other than create and update)
        ("POST", "/api/Letter/0e2d6c3a-62a4-4a7e-8f0e-8d1f2b6c9a11/undelete"),
        ("PUT", "/api/Letter"),
        ("GET", "/api/Letter"),
        # (no model of that name)
        ("POST", "/api/Nothing"),
        ("PUT", "/api/Nothing/0e2d6c3a-62a4-4a7e-8f0e-8d1f2b6c9a11"),
        ("POST", "/Letter"),
        ("GET", "/api/create-heads"),
        ("POST", "/api/create-heads/more"),
    ],
)
def test_any_other_request_is_passed_on_untouched(middleware, method, path):
    status_asked, seen = middleware
    query = "review_status=nonsense&review_assigned_to=ann"
    assert call(status_asked, method, path, query) == 200
    assert seen == [(query.encode(), None)]


def test_a_status_that_is_not_one_is_refused_on_a_models_route(middleware):
    status_asked, seen = middleware
    assert call(status_asked, "POST", "/api/Letter", "reviewStatus=great") == 422
    assert seen == []
