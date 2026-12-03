import typing

import pytest
from pangloss_core import BaseSettings, DatabaseSettings
from pangloss_core.settings import configure
from pydantic import AnyHttpUrl, create_model
from pangloss_testing.kept_models import registry_for

# (the apps `pangloss_testing.similar_models` is declared with, as the name part's tests)
APPS = ["pangloss_derived", "pangloss_library", "pangloss_criteria"]


def make_settings(**more: typing.Any) -> typing.Any:
    """Settings for the models alone (the SDK database module needs no connection), with more of them as a project's
    settings module would give"""
    fields: dict[str, typing.Any] = {
        "PROJECT_NAME": (str, "Test"),
        "BACKEND_CORS_ORIGINS": (list[typing.Any], []),
        "INSTALLED_APPS": (list[str], APPS),
        "STORAGE": (str | None, "pangloss_sdk.storage:api"),
        "DATABASE": (DatabaseSettings, DatabaseSettings()),
        "INTERFACE_LANGUAGES": (list[str], ["en"]),
        "DEFAULT_INTERFACE_LANGUAGE": (str, "en"),
        "AUTHJWT_SECRET_KEY": (str, "asdf"),
        "ENTITY_BASE_URL": (AnyHttpUrl, AnyHttpUrl("http://test.com/")),
    }
    fields |= {name: (typing.Any, value) for name, value in more.items()}
    Settings: typing.Any = create_model("Settings", __base__=BaseSettings, **fields)
    return Settings()


@pytest.fixture(autouse=True)
def reset_models(request):
    # (and after: a class a test means to fail is not left for a test of another package in this worker)
    # (unless the test is marked `kept_models`: `pangloss_testing.kept_models`)
    yield from registry_for(request)


@pytest.fixture(scope="module", autouse=True)
def settings():
    yield make_settings()


@pytest.fixture
def project_settings(settings):
    """Makes settings with more in them the project's, and gives the tests' settings back after"""
    yield make_settings
    configure(settings)
