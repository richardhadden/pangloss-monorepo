"""What the server does of the search text a storage keeps (`pangloss_api.search_text`): the worker as a background
task, only when the models say text of an entity and the setting lets it; a warning at start when a rebuild is due"""

import asyncio
from types import SimpleNamespace

import pytest
from conftest import Settings
from fake_api_db import exposed_functions
from pangloss_api import create_app


def names(app) -> list[str]:
    return [task.name for task in app.state.background_tasks]


@pytest.fixture
def storage_with_search_text(monkeypatch):
    """The fake storage, with the operations of a storage that keeps search text"""
    state = {"said": True, "due": False}

    async def worker(settings):
        await asyncio.sleep(3600)

    async def check():
        return SimpleNamespace(
            rebuild_due=state["due"],
            reason="a migration was applied since the last rebuild"
            if state["due"]
            else None,
        )

    monkeypatch.setattr(exposed_functions, "search_text_worker", worker, raising=False)
    monkeypatch.setattr(exposed_functions, "search_text_status", check, raising=False)
    monkeypatch.setattr(
        exposed_functions, "search_text_said", lambda: state["said"], raising=False
    )
    return state


def test_the_worker_runs_in_the_server_only_when_the_models_say_text_of_something(
    settings, storage_with_search_text
):
    assert "search_text" in names(create_app())

    storage_with_search_text["said"] = False
    assert "search_text" not in names(create_app())


def test_the_setting_keeps_the_worker_out_of_the_server(
    settings, storage_with_search_text
):
    Settings(SEARCH_TEXT_WORKER_IN_SERVER=False)
    assert "search_text" not in names(create_app())


def test_a_storage_that_keeps_no_search_text_has_neither(settings):
    app = create_app()
    assert "search_text" not in names(app)
    assert not any(hook.__name__ == "warn_if_due" for hook in app.state.startup_hooks)


def test_the_server_warns_at_start_when_a_rebuild_is_due(
    settings, storage_with_search_text, caplog
):
    app = create_app()
    (check,) = [h for h in app.state.startup_hooks if h.__name__ == "warn_if_due"]
    with caplog.at_level("WARNING", logger="pangloss.api.search_text"):
        asyncio.run(check())
    assert "search-text rebuild" not in caplog.text

    storage_with_search_text["due"] = True
    with caplog.at_level("WARNING", logger="pangloss.api.search_text"):
        asyncio.run(check())
    assert "pangloss search-text rebuild" in caplog.text
    # (and why)
    assert "a migration was applied since the last rebuild" in caplog.text
