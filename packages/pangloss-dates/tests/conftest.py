import typing

from pangloss_core import BaseSettings, DatabaseSettings
from pydantic import AnyHttpUrl
from pytest import fixture
from pangloss_testing.kept_models import registry_for


@fixture(scope="function", autouse=True)
def reset_model_registry(request):
    yield from registry_for(request, after=False)


@fixture(scope="module", autouse=True)
def initialise_database():
    """Settings for testing, with the SDK's api module so that no database is needed"""

    class Settings(BaseSettings):
        PROJECT_NAME: str = "Test"
        BACKEND_CORS_ORIGINS: list[typing.Any] = []
        INSTALLED_APPS: list[str] = []
        STORAGE: str | None = "pangloss_sdk.storage:api"
        DATABASE: DatabaseSettings = DatabaseSettings()
        INTERFACE_LANGUAGES: list[str] = []
        DEFAULT_INTERFACE_LANGUAGE: str = "en"
        AUTHJWT_SECRET_KEY: str = "asdf"
        ENTITY_BASE_URL: AnyHttpUrl = AnyHttpUrl("http://test.com/")

    Settings()
    yield
