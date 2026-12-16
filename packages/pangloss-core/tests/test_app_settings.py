"""The settings an app declares (`pangloss_core.app_settings`): collected from the installed apps, read from the
environment and `.env`, checked against their types, and what no one declares warned of. No database."""

import importlib
import itertools
import sys
import textwrap
import warnings

import pytest
from pangloss_core import settings
from pangloss_core.app_settings import (
    NOT_SHOWN,
    Setting,
    declarations_of,
    hide_secrets,
    looks_like_a_setting,
    markdown,
    rows,
    secret_names,
    told_without_secrets,
)
from pangloss_core.settings import PanglossSettingsError, PanglossSettingsWarning
from pydantic import AnyHttpUrl, Field, SecretStr

SECRET = "sentinel-value-7f3a9c"
_numbers = itertools.count()


class Project(settings.BaseSettings[settings.DatabaseSettings]):
    PROJECT_NAME: str = "Test"
    BACKEND_CORS_ORIGINS: list = []
    INSTALLED_APPS: list[str] = []
    STORAGE: str | None = "somewhere:storage"
    DATABASE: settings.DatabaseSettings = settings.DatabaseSettings()
    AUTHJWT_SECRET_KEY: str = "a secret for the tests, of a decent length"
    ENTITY_BASE_URL: AnyHttpUrl = AnyHttpUrl("http://test.com/")


@pytest.fixture(autouse=True)
def keep_settings(tmp_path, monkeypatch):
    """(the settings are global: put them back) An empty directory, with no `.env`"""
    saved = settings.__dict__.get("SETTINGS")
    monkeypatch.chdir(tmp_path)
    yield
    if saved is None:
        settings.__dict__.pop("SETTINGS", None)
    else:
        settings.SETTINGS = saved
    for name in [name for name in sys.modules if name.startswith("declaring_app_")]:
        del sys.modules[name]


def make_app(tmp_path, monkeypatch, body: str) -> str:
    """An app of its own name, whose `settings.py` is `body`"""
    name = f"declaring_app_{next(_numbers)}"
    package = tmp_path / "apps" / name
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("")
    (package / "settings.py").write_text(
        "from pangloss_core import Setting\n" + textwrap.dedent(body)
    )
    monkeypatch.syspath_prepend(str(tmp_path / "apps"))
    return name


VECTORS = """
    PROFILES = Setting("TESTVEC_PROFILES", dict[str, dict[str, float]], {}, "The profiles")
    EXACT_UP_TO = Setting("TESTVEC_EXACT_UP_TO", int, 20_000, "Up to how many vectors a scan is exact")
    KEY = Setting("TESTVEC_API_KEY", str | None, None, "A key", secret=True)
"""


def test_an_apps_settings_are_its_settings_module_s_own_declarations(
    tmp_path, monkeypatch
):
    app = make_app(tmp_path, monkeypatch, VECTORS)
    other = make_app(
        tmp_path,
        monkeypatch,
        f"from {app}.settings import PROFILES\nOWN = Setting('OTHER_OWN', bool, True, 'Its own')\n",
    )
    assert [s.name for s in declarations_of(app)] == [
        "TESTVEC_PROFILES",
        "TESTVEC_EXACT_UP_TO",
        "TESTVEC_API_KEY",
    ]
    # (what it imports of another app is that app's)
    assert [s.name for s in declarations_of(other)] == ["OTHER_OWN"]
    # (an app that is not there, or has no settings module, declares nothing)
    assert declarations_of("no_such_app_at_all") == []
    assert declarations_of("pangloss_core.storage") == []


def test_a_setting_s_name_is_capitals():
    with pytest.raises(ValueError, match="not a setting's name"):
        Setting("lower_case", int, 1, "")


def test_an_installed_app_s_setting_is_read_from_the_environment_and_dotenv_with_its_default(
    tmp_path, monkeypatch
):
    app = make_app(tmp_path, monkeypatch, VECTORS)
    (tmp_path / ".env").write_text('TESTVEC_PROFILES={"who": {"name": 1}}\n')
    monkeypatch.setenv("TESTVEC_EXACT_UP_TO", "500")
    made = Project(INSTALLED_APPS=[app])

    # (read when first asked for: the class declares none of them)
    assert made.TESTVEC_PROFILES == {"who": {"name": 1.0}}
    assert made.TESTVEC_EXACT_UP_TO == 500
    assert made.TESTVEC_API_KEY is None
    module = sys.modules[f"{app}.settings"]
    assert module.EXACT_UP_TO.get() == 500
    assert module.EXACT_UP_TO.get(made) == 500
    assert made.declared_settings().app_of["TESTVEC_EXACT_UP_TO"] == app
    # (a name no one declares is no attribute)
    assert not hasattr(made, "TESTVEC_NOTHING")


def test_a_setting_s_get_gives_its_default_where_nothing_gives_it(
    tmp_path, monkeypatch
):
    from types import SimpleNamespace

    app = make_app(tmp_path, monkeypatch, VECTORS)
    module = importlib.import_module(f"{app}.settings")
    # (a stand-in of a test, settings without the app, a client's MODEL_SETTINGS, no settings at all)
    assert module.EXACT_UP_TO.get(SimpleNamespace()) == 20_000
    assert module.EXACT_UP_TO.get(SimpleNamespace(TESTVEC_EXACT_UP_TO=3)) == 3
    assert module.EXACT_UP_TO.get(Project()) == 20_000
    assert (
        module.EXACT_UP_TO.get(
            SimpleNamespace(MODEL_SETTINGS={"TESTVEC_EXACT_UP_TO": 7})
        )
        == 7
    )
    settings.__dict__.pop("SETTINGS", None)
    assert module.EXACT_UP_TO.get() == 20_000
    # (a default that can be changed is a copy each time)
    module.PROFILES.get()["x"] = {}
    assert module.PROFILES.get() == {}


def test_the_class_s_own_field_wins_and_is_checked_against_the_declared_type(
    tmp_path, monkeypatch
):
    app = make_app(tmp_path, monkeypatch, VECTORS)
    monkeypatch.setenv("TESTVEC_EXACT_UP_TO", "500")

    class Declaring(Project):
        TESTVEC_EXACT_UP_TO: int = 10

    assert Declaring(INSTALLED_APPS=[app]).TESTVEC_EXACT_UP_TO == 500

    monkeypatch.delenv("TESTVEC_EXACT_UP_TO")

    class Wrong(Project):
        TESTVEC_EXACT_UP_TO: str = SECRET

    made = Wrong(INSTALLED_APPS=[app])
    with pytest.raises(PanglossSettingsError) as refused:
        made.declared_settings()
    said = str(refused.value)
    assert "TESTVEC_EXACT_UP_TO" in said and app in said and "int" in said
    assert SECRET not in said


def test_a_value_of_the_wrong_type_is_an_error_naming_the_setting_and_type_never_the_value(
    tmp_path, monkeypatch
):
    app = make_app(tmp_path, monkeypatch, VECTORS)
    monkeypatch.setenv("TESTVEC_EXACT_UP_TO", SECRET)
    made = Project(INSTALLED_APPS=[app])
    with pytest.raises(PanglossSettingsError) as refused:
        made.declared_settings()
    said = str(refused.value)
    assert said.startswith(f"TESTVEC_EXACT_UP_TO (a setting of {app}) is int")
    assert SECRET not in said
    # (reading one of the app's settings is refused the same)
    with pytest.raises(PanglossSettingsError):
        _ = made.TESTVEC_PROFILES

    # (and from `.env`, a map that is not JSON)
    monkeypatch.delenv("TESTVEC_EXACT_UP_TO")
    (tmp_path / ".env").write_text(f"TESTVEC_PROFILES={SECRET}\n")
    made = Project(INSTALLED_APPS=[app])
    with pytest.raises(PanglossSettingsError) as refused:
        made.declared_settings()
    assert "TESTVEC_PROFILES" in str(refused.value)
    assert SECRET not in str(refused.value)
    assert SECRET not in repr(refused.value)


def test_two_apps_declaring_one_name_differently_is_an_error_naming_both(
    tmp_path, monkeypatch
):
    first = make_app(
        tmp_path, monkeypatch, "A = Setting('SHARED_LIMIT', int, 5, 'A limit')\n"
    )
    same = make_app(
        tmp_path, monkeypatch, "A = Setting('SHARED_LIMIT', int, 5, 'The limit')\n"
    )
    other = make_app(
        tmp_path, monkeypatch, "A = Setting('SHARED_LIMIT', float, 5, 'A limit')\n"
    )

    # (declared the same: one setting)
    assert Project(INSTALLED_APPS=[first, same]).SHARED_LIMIT == 5

    with pytest.raises(PanglossSettingsError) as refused:
        Project(INSTALLED_APPS=[first, other]).declared_settings()
    assert first in str(refused.value) and other in str(refused.value)

    # (nor may an app declare a setting of the core)
    core = make_app(
        tmp_path, monkeypatch, "A = Setting('LOG_LEVEL', str, 'INFO', 'The level')\n"
    )
    with pytest.raises(PanglossSettingsError, match="pangloss_core"):
        Project(INSTALLED_APPS=[core]).declared_settings()

    # (nor give a default that is not of its own type)
    wrong = make_app(
        tmp_path, monkeypatch, "A = Setting('WRONG_DEFAULT', int, 'five', 'A limit')\n"
    )
    with pytest.raises(PanglossSettingsError, match="its own default"):
        Project(INSTALLED_APPS=[wrong]).declared_settings()


def test_an_app_s_setting_in_dotenv_is_no_longer_undeclared(tmp_path, monkeypatch):
    app = make_app(tmp_path, monkeypatch, VECTORS)
    (tmp_path / ".env").write_text(
        f"TESTVEC_API_KEY={SECRET}\nNOT_DECLARED_ANYWHERE={SECRET}\nTESTVEC_PROFILE={SECRET}\n"
    )
    made = Project(INSTALLED_APPS=[app])
    with pytest.warns(PanglossSettingsWarning) as warned:
        made.declared_settings()
    assert made.TESTVEC_API_KEY == SECRET
    told = [str(w.message) for w in warned]
    assert len(told) == 2
    assert told[0].startswith(
        "NOT_DECLARED_ANYWHERE is set in .env, and neither Project nor an installed app declares it"
    )
    assert told[1].endswith("Did you mean TESTVEC_PROFILES?")
    assert all(SECRET not in message for message in told)
    # (said once: the declarations are read once)
    with warnings.catch_warnings():
        warnings.simplefilter("error", PanglossSettingsWarning)
        made.declared_settings()
        assert made.TESTVEC_API_KEY == SECRET

    # (with the app not installed, its setting in `.env` is undeclared, as before)
    made = Project(INSTALLED_APPS=[])
    with pytest.warns(PanglossSettingsWarning) as warned:
        made.declared_settings()
    assert any(
        str(w.message).startswith("TESTVEC_API_KEY is set in .env") for w in warned
    )


def test_initialise_reads_the_declarations(tmp_path, monkeypatch):
    """(`pangloss_models.initialise()` asks for them first: the warning of `.env` comes then, not as the settings are
    made, when the installed apps may not be importable yet)"""
    app = make_app(tmp_path, monkeypatch, VECTORS)
    (tmp_path / ".env").write_text(f"NOT_DECLARED_ANYWHERE={SECRET}\n")
    with warnings.catch_warnings():
        warnings.simplefilter("error", PanglossSettingsWarning)
        made = Project(INSTALLED_APPS=[app])
    with pytest.warns(PanglossSettingsWarning):
        made.declared_settings()


def test_a_variable_that_looks_like_a_setting_and_is_declared_by_no_one_is_a_warning(
    tmp_path, monkeypatch
):
    app = make_app(tmp_path, monkeypatch, VECTORS)
    for name in [
        "TESTVEC_PROFILE",
        "PANGLOSS_LOG_LEVEL",
        "LOG_LEVELS",
    ]:
        monkeypatch.setenv(name, SECRET)
    for name in [
        # (ordinary variables, the harness's and the tools', an app that is not installed)
        "PATH",
        "HOME",
        "PYTHONPATH",
        "UV_CACHE_DIR",
        "PANGLOSS_TEST_BACKEND",
        "PANGLOSS_SETTINGS",
        "PANGLOSS_EDIT_POLL_MS",
        "ZOTERO_API_KEY",
        "TESTVEC_EXACT_UP_TO",
    ]:
        monkeypatch.setenv(name, "1" if name == "TESTVEC_EXACT_UP_TO" else SECRET)

    made = Project(INSTALLED_APPS=[app])
    with pytest.warns(PanglossSettingsWarning) as warned:
        made.declared_settings()
    told = sorted(str(w.message) for w in warned)
    assert len(told) == 3, told
    assert told[0].startswith(
        "LOG_LEVELS is set in the environment and looks like a setting (of the family LOG_)"
    )
    assert told[0].endswith("Did you mean LOG_LEVEL?")
    assert told[1] == (
        "PANGLOSS_LOG_LEVEL is set in the environment, and nothing reads it: the settings of Pangloss have no "
        "prefix. Did you mean LOG_LEVEL?"
    )
    assert told[2].startswith("TESTVEC_PROFILE is set in the environment")
    assert told[2].endswith("Did you mean TESTVEC_PROFILES?")
    assert all(SECRET not in message for message in told)
    assert made.declared_settings().warned == [str(w.message) for w in warned]


def test_the_rule_for_a_variable():
    declared = {"VECTORS_PROFILES", "LOG_LEVEL", "STORAGE"}
    families = {"VECTORS", "LOG"}
    assert looks_like_a_setting("VECTORS_PROFILE", declared, families, "")
    assert looks_like_a_setting("PANGLOSS_STORAGE", declared, families, "")
    for quiet in [
        "PATH",
        "STORAGES",
        "UV_INDEX",
        "PANGLOSS_URL",
        "PANGLOSS_TEST_WIPE",
        "ZOTERO_API_KEY",
    ]:
        assert looks_like_a_setting(quiet, declared, families, "") is None
    # (a class with a prefix reads only what has it)
    assert (
        looks_like_a_setting(
            "VECTORS_X", {"VECTORS_PROFILES"}, {"VECTORS"}, "PANGLOSS_"
        )
        is None
    )
    assert looks_like_a_setting(
        "PANGLOSS_VECTORS_X", {"VECTORS_PROFILES"}, {"VECTORS"}, "PANGLOSS_"
    )


def test_a_client_checks_its_environment_as_it_is_made_and_reads_no_app(
    tmp_path, monkeypatch
):
    app = make_app(tmp_path, monkeypatch, VECTORS)

    class Client(settings.ClientSettings):
        model_config = settings.SettingsConfigDict(
            env_prefix="PANGLOSS_", extra="ignore"
        )
        URL: str = "http://localhost"
        MAX_CONNECTIONS: int = 10

    monkeypatch.setenv("PANGLOSS_MAX_CONNECTION", SECRET)
    monkeypatch.setenv("PANGLOSS_TEST_BACKEND", SECRET)
    monkeypatch.setenv("TESTVEC_EXACT_UP_TO", "5")
    with pytest.warns(PanglossSettingsWarning) as warned:
        made = Client(INSTALLED_APPS=[app], STORAGE="somewhere:storage")
    assert [str(w.message) for w in warned] == [
        "PANGLOSS_MAX_CONNECTION is set in the environment and looks like a setting (of the family "
        "PANGLOSS_MAX_), but nothing declares it, so nothing reads it. Did you mean PANGLOSS_MAX_CONNECTIONS?"
    ]
    assert not hasattr(made, "TESTVEC_EXACT_UP_TO")
    assert made.declared_settings().by_name == {}


def test_the_list_of_every_setting_shows_no_value_of_the_project_s(
    tmp_path, monkeypatch
):
    app = make_app(tmp_path, monkeypatch, VECTORS)

    class Own(Project):
        MY_OWN_SETTING: str = Field(SECRET, description="The project's own")

    monkeypatch.setenv("TESTVEC_API_KEY", SECRET)
    made = Own(INSTALLED_APPS=[app], AUTHJWT_SECRET_KEY=SECRET)
    listed = rows(made)
    by_name = {row.name: row for row in listed}
    assert by_name["TESTVEC_EXACT_UP_TO"].app == app
    assert by_name["TESTVEC_EXACT_UP_TO"].default == "20000"
    assert by_name["TESTVEC_EXACT_UP_TO"].type == "int"
    assert by_name["TESTVEC_API_KEY"].type == "str | None"
    assert by_name["TESTVEC_PROFILES"].type == "dict[str, dict[str, float]]"
    assert by_name["LOG_LEVEL"].app == "pangloss_core"
    assert by_name["LOG_LEVEL"].description
    assert by_name["AUTHJWT_SECRET_KEY"].default == "(required)"
    assert by_name["MY_OWN_SETTING"].app == __name__
    assert by_name["MY_OWN_SETTING"].default == ""
    assert by_name["MY_OWN_SETTING"].description == "The project's own"
    table = markdown(listed)
    assert "| `TESTVEC_EXACT_UP_TO` | `int` | `20000` |" in table
    assert SECRET not in table


def test_a_class_that_is_not_case_sensitive_reads_an_app_s_setting_as_it_reads_its_own(
    tmp_path, monkeypatch
):
    app = make_app(tmp_path, monkeypatch, VECTORS)
    (tmp_path / ".env").write_text("testvec_exact_up_to=7\n")

    class AnyCase(Project):
        model_config = settings.SettingsConfigDict(case_sensitive=False)

    made = AnyCase(INSTALLED_APPS=[app])
    with warnings.catch_warnings():
        warnings.simplefilter("error", PanglossSettingsWarning)
        assert made.TESTVEC_EXACT_UP_TO == 7


def test_every_value_of_the_wrong_type_is_refused_in_one_error(tmp_path, monkeypatch):
    app = make_app(tmp_path, monkeypatch, VECTORS)
    monkeypatch.setenv("TESTVEC_EXACT_UP_TO", SECRET)
    (tmp_path / ".env").write_text(f"TESTVEC_PROFILES={SECRET}\n")

    class Wrong(Project):
        TESTVEC_API_KEY: object = [SECRET]

    made = Wrong(INSTALLED_APPS=[app])
    with pytest.raises(PanglossSettingsError) as refused:
        made.declared_settings()
    said = str(refused.value)
    lines = said.splitlines()
    assert lines[0] == "3 settings are refused (their values are not shown):"
    assert sorted(lines[1:]) == [
        f"- TESTVEC_API_KEY (a setting of {app}) is str | None, and the value Wrong gives it is not one "
        "(string_type)",
        f"- TESTVEC_EXACT_UP_TO (a setting of {app}) is int, and the value in the environment or .env is not one "
        "(int_parsing)",
        f"- TESTVEC_PROFILES (a setting of {app}) is dict[str, dict[str, float]], and the value in the environment "
        "or .env is not one (it is not JSON)",
    ]
    assert refused.value.refused == [
        ("TESTVEC_API_KEY", app, "str | None"),
        ("TESTVEC_PROFILES", app, "dict[str, dict[str, float]]"),
        ("TESTVEC_EXACT_UP_TO", app, "int"),
    ]
    assert SECRET not in said and SECRET not in repr(refused.value)
    assert refused.value.__cause__ is None and refused.value.__suppress_context__


def test_a_secret_setting_is_never_shown(tmp_path, monkeypatch):
    app = make_app(tmp_path, monkeypatch, VECTORS)
    module = importlib.import_module(f"{app}.settings")
    key = module.KEY
    assert key.secret and not module.EXACT_UP_TO.secret
    assert key.quote(SECRET) == NOT_SHOWN
    assert module.EXACT_UP_TO.quote(5) == "5"
    assert repr(key) == "Setting('TESTVEC_API_KEY', str | None, secret=True)"

    monkeypatch.setenv("TESTVEC_API_KEY", SECRET)
    made = Project(INSTALLED_APPS=[app], AUTHJWT_SECRET_KEY=SECRET + "-jwt")
    assert key.get(made) == SECRET
    for said in [repr(made), str(made), repr(made.declared_settings())]:
        assert SECRET not in said
    assert "AUTHJWT_SECRET_KEY=" + NOT_SHOWN in repr(made)
    listed = {row.name: row for row in rows(made)}
    assert listed["TESTVEC_API_KEY"].secret and listed["AUTHJWT_SECRET_KEY"].secret
    assert not listed["TESTVEC_EXACT_UP_TO"].secret
    assert (
        "| `TESTVEC_API_KEY` | `str \\| None` | `None` | `" + app + "` | secret |"
        in markdown(list(listed.values()))
    )


def test_a_field_named_secret_stays_secret_when_a_project_declares_it_again():
    class Database(settings.DatabaseSettings):
        secret_settings = frozenset({"DB_PASSWORD"})
        DB_PASSWORD: str = SECRET
        DB_NAME: str = "plain"

    class Again(settings.BaseSettings[Database]):
        PROJECT_NAME: str = "Test"
        BACKEND_CORS_ORIGINS: list = []
        INSTALLED_APPS: list[str] = []
        STORAGE: str | None = "somewhere:storage"
        ENTITY_BASE_URL: AnyHttpUrl = AnyHttpUrl("http://test.com/")
        AUTHJWT_SECRET_KEY: str = SECRET + "-jwt"
        OWN_TOKEN: SecretStr = SecretStr(SECRET + "-own")
        DATABASE: Database = Database()

    assert {"AUTHJWT_SECRET_KEY", "OWN_TOKEN"} <= secret_names(Again)
    assert secret_names(Database) == {"DB_PASSWORD"}
    made = Again()
    assert SECRET not in repr(made) and "DB_NAME='plain'" in repr(made)
    # (the value itself is read as it was: no `SecretStr` where the field is a `str`)
    assert made.AUTHJWT_SECRET_KEY == SECRET + "-jwt"
    assert made.DATABASE.DB_PASSWORD == SECRET
    listed = {row.name: row for row in rows(made)}
    assert listed["DB_PASSWORD"].secret and listed["DB_PASSWORD"].default == NOT_SHOWN


def test_what_an_app_s_check_says_is_told_without_a_secret(tmp_path, monkeypatch):
    app = make_app(tmp_path, monkeypatch, VECTORS)
    (tmp_path / ".env").write_text(f"NOT_DECLARED_ANYWHERE={SECRET}-undeclared\n")
    monkeypatch.setenv("TESTVEC_API_KEY", SECRET)
    made = Project(INSTALLED_APPS=[app], AUTHJWT_SECRET_KEY=SECRET + "-jwt")
    with pytest.warns(PanglossSettingsWarning):
        made.declared_settings()

    try:
        try:
            raise ValueError(f"inner {SECRET!r}")
        except ValueError:
            raise RuntimeError(
                f"TESTVEC_API_KEY is not {SECRET}, nor {SECRET}-undeclared"
            ) from None
    except RuntimeError as error:
        told = told_without_secrets(error, made)
    assert told is not None and SECRET not in told
    assert told.startswith("TESTVEC_API_KEY is not <TESTVEC_API_KEY: ")

    # (what was raised from it, or while it, is looked at too, and not kept)
    try:
        try:
            raise ValueError(f"inner {SECRET}-jwt")
        except ValueError as inner:
            raise RuntimeError("outer, with nothing of it") from inner
    except RuntimeError as error:
        assert told_without_secrets(error, made) == "outer, with nothing of it"
    # (nothing of a secret: nothing to tell again)
    assert told_without_secrets(RuntimeError("TESTVEC_API_KEY is wrong"), made) is None
    assert hide_secrets("plain", made) == "plain"


def test_a_short_secret_is_hidden_where_it_stands_and_not_inside_other_words(
    tmp_path, monkeypatch
):
    """A secret under `SHORTEST_HIDDEN` characters (`test`) is hidden where it stands as a whole token, quoted, or after
    its setting's name, and left where it is inside a longer word ("tests/", "contest", "test_one", "testing")"""
    from pangloss_core.app_settings import SHORTEST_HIDDEN

    app = make_app(tmp_path, monkeypatch, VECTORS)
    monkeypatch.setenv("TESTVEC_API_KEY", "test")
    made = Project(INSTALLED_APPS=[app])
    made.declared_settings()
    assert len("test") < SHORTEST_HIDDEN
    hidden = "<TESTVEC_API_KEY: (a secret, not shown)>"

    words = "tests/test_one.py: the contest of testing, retested"
    assert hide_secrets(words, made) == words
    assert told_without_secrets(RuntimeError(words), made) is None

    said = (
        f"{words}: the key test is refused; TESTVEC_API_KEY=test, TESTVEC_API_KEY: test, TESTVEC_API_KEY is test; "
        "given 'test' and \"test\" (test)"
    )
    assert hide_secrets(said, made) == (
        f"{words}: the key {hidden} is refused; TESTVEC_API_KEY={hidden}, TESTVEC_API_KEY: {hidden}, "
        f"TESTVEC_API_KEY is {hidden}; given {hidden} and {hidden} ({hidden})"
    )
    told = told_without_secrets(ValueError(said), made)
    assert told is not None and told.startswith(words) and " test " not in told
    # (a repr, as a check that writes `{value!r}` shows it, is found too)
    assert told_without_secrets(ValueError(f"not {'test'!r}"), made) == f"not {hidden}"
    # (a long one is hidden wherever it is, inside a word too)
    monkeypatch.setenv("TESTVEC_API_KEY", SECRET)
    longer = Project(INSTALLED_APPS=[app])
    longer.declared_settings()
    assert hide_secrets(f"x{SECRET}y", longer) == f"x{hidden}y"


def test_a_setting_of_the_core_s_is_read_with_its_one_default():
    from types import SimpleNamespace

    assert settings.core_default("SEARCH_TIMEOUT_SECONDS") == 30
    assert settings.core_default("LOG_LEVEL") == "INFO"
    assert settings.core_setting("LOG_LEVEL", SimpleNamespace()) == "INFO"
    assert (
        settings.core_setting("LOG_LEVEL", SimpleNamespace(LOG_LEVEL="DEBUG"))
        == "DEBUG"
    )
    assert settings.core_setting("SLOW_REQUEST_MS", Project(SLOW_REQUEST_MS=7)) == 7
    with pytest.raises(KeyError, match="no default"):
        settings.core_default("AUTHJWT_SECRET_KEY")
    with pytest.raises(KeyError, match="not a setting"):
        settings.core_default("NOT_A_SETTING")
