import warnings

import pytest
from pangloss_core import settings
from pydantic import ValidationError


class Settings(settings.ClientSettings):
    pass


def test_a_settings_object_that_fails_validation_leaves_the_previous_one():
    good = Settings(INSTALLED_APPS=[], STORAGE="somewhere:storage")
    assert settings.SETTINGS is good

    with pytest.raises(ValidationError):
        Settings(INSTALLED_APPS="not a list")

    assert settings.SETTINGS is good
    assert settings.SETTINGS.STORAGE == "somewhere:storage"


def test_the_storage_backend_is_named_by_storage():
    from pangloss_core import storage

    made = Settings(INSTALLED_APPS=[], STORAGE="pangloss_memgraph:storage")
    assert settings.get_settings() is made
    backend = storage.storage_of(made)
    assert backend.name == "memgraph"
    assert backend.package == "pangloss_memgraph.databases.memgraph"
    assert backend.capabilities.cypher


def test_database_module_is_still_read_with_a_warning():
    from pangloss_core import storage

    with pytest.warns(DeprecationWarning, match="STORAGE"):
        made = Settings(
            INSTALLED_APPS=[], DATABASE_MODULE="pangloss_neo4j.databases.neo4j"
        )
    assert storage.storage_of(made).name == "neo4j"
    # (a module that is not a known backend's is a backend with nothing more than its parts)
    with pytest.warns(DeprecationWarning):
        other = Settings(INSTALLED_APPS=[], DATABASE_MODULE="somewhere.else")
    assert storage.storage_of(other).package == "somewhere.else"
    assert not storage.storage_of(other).capabilities.cypher


def test_settings_without_a_storage_backend_are_refused():
    with pytest.raises(ValidationError, match="STORAGE is required"):
        Settings(INSTALLED_APPS=[])


def test_a_storage_reference_that_is_not_one_says_so():
    from pangloss_core import storage

    for reference, message in [
        ("pangloss_memgraph", "module:attribute"),
        ("pangloss_memgraph:nothing", "Cannot find"),
        ("pangloss_core.storage:Capabilities", "is not a storage backend"),
    ]:
        with pytest.raises(storage.PanglossStorageError, match=message):
            storage.load(reference)


def test_a_refused_setting_is_named_and_its_value_is_not_shown(tmp_path, monkeypatch):
    """Pydantic quotes what it was given in an error, and for a missing field the whole of what was read: the
    `.env` file, with its secret key. The error of settings says which setting, never the value."""
    (tmp_path / ".env").write_text(
        "AUTHJWT_SECRET_KEY=the-secret-key\nZOTERO_API_KEY=the-zotero-key\n"
    )
    monkeypatch.chdir(tmp_path)

    # (neither is declared on `Settings`: each is left out with a warning, which names it and not its value)
    with (
        pytest.raises(ValidationError) as refused,
        pytest.warns(settings.PanglossSettingsWarning) as warned,
    ):
        Settings(STORAGE="somewhere:storage")

    said = str(refused.value)
    assert "INSTALLED_APPS" in said
    assert "the-secret-key" not in said and "the-zotero-key" not in said
    told = " ".join(str(warning.message) for warning in warned)
    assert "AUTHJWT_SECRET_KEY" in told and "ZOTERO_API_KEY" in told
    assert "the-secret-key" not in told and "the-zotero-key" not in told

    # (a project's own settings class, with a `model_config` of its own, and the database's settings, too)
    class Database(settings.DatabaseSettings):
        PASSWORD: int

    class Project(settings.ClientSettings):
        model_config = settings.SettingsConfigDict(env_prefix="")
        DATABASE: Database

    with (
        pytest.raises(ValidationError) as refused,
        pytest.warns(settings.PanglossSettingsWarning) as warned,
    ):
        Project(
            INSTALLED_APPS=[],
            STORAGE="somewhere:storage",
            DATABASE={"PASSWORD": "the-password"},
            AUTHJWT_SECRET_KEY="given-directly",
        )
    assert "the-secret-key" not in " ".join(str(w.message) for w in warned)
    said = str(refused.value)
    assert "PASSWORD" in said
    for secret in ("the-password", "given-directly", "the-secret-key"):
        assert secret not in said


class AddOnSettings(settings.ClientSettings):
    ZOTERO_API_KEY: str | None = None


def test_a_setting_in_env_the_class_does_not_declare_is_a_warning_that_names_it_and_not_its_value(
    tmp_path, monkeypatch
):
    (tmp_path / ".env").write_text(
        "STORAGE=somewhere:storage\n"
        "INSTALLED_APPS=[]\n"
        "ZOTERO_API_KEY=the-zotero-key\n"
        "CALENDAR_FIRST_YEAR=the-first-year\n"
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("CALENDAR_FIRST_YEAR", raising=False)

    with pytest.warns(settings.PanglossSettingsWarning) as warned:
        made = AddOnSettings()

    # (what is declared is read; what is not is not, and the settings are made)
    assert made.ZOTERO_API_KEY == "the-zotero-key"
    assert not hasattr(made, "CALENDAR_FIRST_YEAR")
    assert [str(warning.message) for warning in warned] == [
        "CALENDAR_FIRST_YEAR is set in .env, and AddOnSettings does not declare it, so nothing reads it. If it is a "
        "setting of an installed app, declare it on AddOnSettings (as `CALENDAR_FIRST_YEAR: str | None = None`, "
        "with its own type); otherwise take it out of .env"
    ]
    assert "the-first-year" not in str(warned[0].message)


def test_a_setting_the_class_does_not_declare_is_still_refused_when_given_directly():
    with pytest.raises(ValidationError, match="CALENDAR_FIRST_YEAR"):
        AddOnSettings(
            INSTALLED_APPS=[], STORAGE="somewhere:storage", CALENDAR_FIRST_YEAR=1500
        )


def test_a_setting_the_class_does_not_declare_is_not_read_from_the_environment_and_not_warned_of(
    tmp_path, monkeypatch
):
    """(there is no telling an app's setting from any other variable of the environment: see
    implementation_docs/settings.md)"""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CALENDAR_FIRST_YEAR", "1500")
    with warnings.catch_warnings():
        warnings.simplefilter("error", settings.PanglossSettingsWarning)
        made = AddOnSettings(INSTALLED_APPS=[], STORAGE="somewhere:storage")
    assert not hasattr(made, "CALENDAR_FIRST_YEAR")
