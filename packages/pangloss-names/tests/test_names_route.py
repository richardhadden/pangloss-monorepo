"""`GET /api/names/search` without a database: what it refuses before it reads anything, each as a 422 whose `error`
names the refusal (`pangloss_names.by_name.NameSearchRefused`). What it finds is in `tests/live/test_names_api_live.py`"""

from types import SimpleNamespace
from typing import no_type_check

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pangloss_models import Entity, initialise


@no_type_check
@pytest.fixture
def http(project_settings, monkeypatch):
    import pangloss_core.backend
    from pangloss_names import api

    class Person(Entity):
        pass

    initialise()
    project_settings(VECTORS_PROFILES={"who": {"name": 1}, "plain": {"class": 1}})
    # (no backend: nothing here may read the database)
    monkeypatch.setattr(
        pangloss_core.backend,
        "current",
        lambda: SimpleNamespace(unpublished_visible=lambda: False),
    )
    app = FastAPI()
    app.include_router(api.router)
    api.configure_app(app, None)
    return TestClient(app)


def refusal(response) -> tuple[int, str]:
    return response.status_code, response.json()["error"]


@pytest.mark.parametrize("k", [0, -1, 101])
def test_k_out_of_range_is_refused(http, k):
    answer = http.get("/api/names/search", params={"text": "John", "k": k})
    assert refusal(answer) == (422, "KOutOfRange")
    assert "1 to 100" in answer.json()["detail"]


def test_a_profile_that_is_not_there_or_does_not_weigh_names_is_refused(http):
    unknown = http.get("/api/names/search", params={"text": "John", "profile": "nope"})
    assert refusal(unknown) == (422, "UnknownProfile")
    plain = http.get("/api/names/search", params={"text": "John", "profile": "plain"})
    assert refusal(plain) == (422, "NoNameProfile")
    assert "does not weigh the name part" in plain.json()["detail"]


def test_with_no_profile_that_weighs_names_a_search_is_refused(http, project_settings):
    project_settings(VECTORS_PROFILES={"plain": {"class": 1}})
    answer = http.get("/api/names/search", params={"text": "John"})
    assert refusal(answer) == (422, "NoNameProfile")
    assert "VECTORS_PROFILES" in answer.json()["detail"]


def test_a_type_that_is_no_class_is_refused(http):
    answer = http.get("/api/names/search", params={"text": "John", "type": "Nope"})
    assert refusal(answer) == (422, "UnknownType")
    assert "'Nope' is not a class" in answer.json()["detail"]


def test_the_text_is_needed(http):
    assert http.get("/api/names/search").status_code == 422
