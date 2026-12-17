"""Secret settings (QUESTIONS.md 16; implementation_docs/settings.md, "Secret settings"): every setting of the core,
the databases, the client and the framework's apps whose name is of a secret's form is marked secret (or listed here as
no secret, with the reason), and the value of a secret setting, or of a name no one declares, is in nothing the settings
machinery, an app's check, `pangloss check` or `pangloss settings` says: no error (nor what it was raised from), no
warning, no log line, no `repr`.

No database: the commands run as processes of their own, in a project of a temporary directory with every framework app
installed."""

import dataclasses
import json
import importlib
import inspect
import logging
import os
import subprocess
import sys
import textwrap
import warnings
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pydantic
import pytest
from pangloss_core import settings as core_settings
from pangloss_core.app_settings import (
    LOOKS_SECRET,
    PanglossSettingsError,
    Setting,
    declarations_of,
    markdown,
    rows,
    secret_names,
)
from pangloss_memgraph import MemgraphDatabaseSettings
from pangloss_neo4j import Neo4jDatabaseSettings
from pangloss_sdk.settings import SdkSettings

PACKAGES = Path(__file__).resolve().parents[2]
PANGLOSS = Path(sys.executable).parent / "pangloss"

# Settings of a secret's name that are no secret, and why
NOT_SECRET = {
    "AUTH_ACCESS_TOKEN_EXPIRE_MINUTES": "how many minutes an access token lasts: a number",
    "AUTH_REFRESH_TOKEN_EXPIRE_DAYS": "how many days a refresh token lasts: a number",
}

# (each made of the setting's name, so that a value found says whose it is)
MARK = "fake-7c41e9"


def fake(name: str) -> str:
    return f"{MARK}-{name.lower().replace('_', '-')}"


def framework_apps() -> list[str]:
    """Every package of the framework that may declare settings (as the docs' table of them is made)"""
    return sorted(
        path.parent.name
        for path in PACKAGES.glob("*/src/*/settings.py")
        if path.parent.name not in {"pangloss_core", "pangloss_sdk"}
    )


DATABASES = [MemgraphDatabaseSettings, Neo4jDatabaseSettings]


def every_setting() -> Iterator[tuple[str, str, bool]]:
    """(name, whose, secret) of every setting the framework has"""
    core = {
        **core_settings.ClientSettings.model_fields,
        **core_settings.BaseSettings.model_fields,
    }
    secret = secret_names(core_settings.BaseSettings)
    for name in core:
        yield name, "pangloss_core", name in secret
    for database in [*DATABASES, SdkSettings]:
        secret = secret_names(database)
        for name in database.model_fields:
            yield name, database.__name__, name in secret
    for app in framework_apps():
        for setting in declarations_of(app):
            yield setting.name, app, setting.secret


def test_every_setting_named_as_a_secret_is_marked_secret():
    """(a new `*_KEY`, `*_SECRET*`, `*_PASSWORD*` or `*_TOKEN*` cannot be forgotten: mark it `secret=True`, name it
    in `secret_settings`, or list it in NOT_SECRET with the reason)"""
    found = list(every_setting())
    unmarked = sorted(
        f"{name} ({whose})"
        for name, whose, secret in found
        if LOOKS_SECRET.search(name) and not secret and name not in NOT_SECRET
    )
    assert unmarked == []
    # (what NOT_SECRET lists is there, of a secret's name, and not marked secret after all)
    names = {name: secret for name, _, secret in found}
    for name in NOT_SECRET:
        assert name in names and LOOKS_SECRET.search(name) and not names[name]
    # (the walk finds what it is for)
    secret = {name for name, _, is_secret in found if is_secret}
    assert {
        "AUTHJWT_SECRET_KEY",
        "DB_PASSWORD",
        "DB_URL",
        "ZOTERO_API_KEY",
        "PASSWORD",
        "TOKEN",
    } <= secret


def test_the_names_of_a_secret_s_form():
    for name in [
        "ZOTERO_API_KEY",
        "AUTHJWT_SECRET_KEY",
        "DB_PASSWORD",
        "PASSWORD",
        "TOKEN",
        "A_TOKEN_URL",
    ]:
        assert LOOKS_SECRET.search(name), name
    for name in ["KEYS_USED", "MONKEY", "DB_USERNAME", "VECTORS_PROFILES", "LOG_LEVEL"]:
        assert not LOOKS_SECRET.search(name), name


@dataclasses.dataclass
class Secret:
    """A secret setting, and where a project gives it"""

    name: str
    # "core" (the class), "database" (the database's class), "app" (an installed app's)
    kind: str
    setting: Setting | None = None


def secrets(database: type) -> list[Secret]:
    found = [
        Secret(name, "core")
        for name in sorted(secret_names(core_settings.BaseSettings))
    ]
    found += [Secret(name, "database") for name in sorted(secret_names(database))]
    for app in framework_apps():
        found += [Secret(s.name, "app", s) for s in declarations_of(app) if s.secret]
    return found


# ---------------------------------------------------------------------------------------------------------------------
# In this process: the settings, their checks, the apps' accessors


def told(error: BaseException) -> str:
    """All an error says: itself, and what it was raised from or while, as text and as `repr`"""
    said: list[str] = []
    seen: list[BaseException] = []
    pending: list[BaseException | None] = [error]
    while pending:
        link = pending.pop()
        if link is None or link in seen:
            continue
        seen.append(link)
        said += [str(link), repr(link)]
        pending += [link.__cause__, link.__context__]
    return "\n".join(said)


def accessors(app: str) -> list[Any]:
    """An app's functions that read its settings from a settings object: those of its `settings`, `config` and `checks`
    modules whose one parameter is `settings`"""
    found = []
    for part in ["settings", "config", "checks"]:
        try:
            module = importlib.import_module(f"{app}.{part}")
        except ModuleNotFoundError:
            continue
        for name, value in vars(module).items():
            if (
                inspect.isfunction(value)
                and value.__module__ == module.__name__
                and not name.startswith("_")
                and not inspect.iscoroutinefunction(value)
                # (its parameters, without evaluating its annotations, some of which are only for a type checker)
                and value.__code__.co_varnames[: value.__code__.co_argcount]
                == ("settings",)
                and not value.__code__.co_kwonlyargcount
            ):
                found.append(value)
    return found


@pytest.fixture
def in_a_project(tmp_path, monkeypatch):
    """An empty directory with the settings put back afterwards, and the environment without a variable of a
    setting's name"""
    saved = core_settings.__dict__.get("SETTINGS")
    monkeypatch.chdir(tmp_path)
    for name in list(os.environ):
        if any(
            name == s or name.startswith(s.split("_", 1)[0] + "_")
            for s, _, _ in every_setting()
        ):
            monkeypatch.delenv(name)
    yield tmp_path
    if saved is None:
        core_settings.__dict__.pop("SETTINGS", None)
    else:
        core_settings.SETTINGS = saved


def project_class(database_class: type, **fields: Any) -> type:
    annotations = {name: Any for name in fields}
    return type(
        "Project",
        (core_settings.BaseSettings[database_class],),
        {
            "__annotations__": {
                "PROJECT_NAME": str,
                "BACKEND_CORS_ORIGINS": list,
                "INSTALLED_APPS": list[str],
                "STORAGE": str | None,
                "DATABASE": database_class,
                "ENTITY_BASE_URL": pydantic.AnyHttpUrl,
                **annotations,
            },
            "__module__": __name__,
            "PROJECT_NAME": "Secrets",
            "BACKEND_CORS_ORIGINS": [],
            "INSTALLED_APPS": framework_apps(),
            "STORAGE": "somewhere:storage",
            "DATABASE": database_class(
                DB_URL=f"bolt://user:{fake('DB_URL')}@localhost:1",
                DB_USERNAME="user",
                DB_PASSWORD=fake("DB_PASSWORD"),
                DATABASE_NAME="graph",
            ),
            "ENTITY_BASE_URL": pydantic.AnyHttpUrl("http://example.org/"),
            **fields,
        },
    )


def everything_said(made: Any) -> list[str]:
    """What the settings, their checks and the apps' accessors say of `made`: reprs, rows, and the text of every
    error raised"""
    said = [repr(made), str(made), repr(made.DATABASE), str(made.DATABASE)]
    try:
        declared = made.declared_settings()
    except Exception as error:
        said.append(told(error))
    else:
        said += [repr(declared), *declared.warned]
        said += [repr(setting) for setting in declared.by_name.values()]
        listed = rows(made)
        said += [repr(listed), markdown(listed)]
    for app in framework_apps():
        for read in accessors(app):
            try:
                read(made)
            except Exception as error:
                said.append(told(error))
    return said


@pytest.mark.parametrize("database", DATABASES, ids=lambda d: d.__name__)
def test_no_value_of_a_secret_is_said_in_the_process(
    in_a_project, monkeypatch, caplog, database
):
    found = secrets(database)
    assert {s.name for s in found} >= {
        "AUTHJWT_SECRET_KEY",
        "DB_PASSWORD",
        "DB_URL",
        "ZOTERO_API_KEY",
    }
    caplog.set_level(logging.DEBUG)
    # (a name no one declares, in `.env` and in the environment)
    (in_a_project / ".env").write_text(
        f"NOT_DECLARED_ANYWHERE={fake('NOT_DECLARED_ANYWHERE')}\n"
    )
    monkeypatch.setenv("ZOTERO_API_KEYS", fake("ZOTERO_API_KEYS"))

    said: list[str] = []
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")

        # Each of the right type
        for secret in found:
            if secret.kind == "app":
                monkeypatch.setenv(secret.name, fake(secret.name))
        made = project_class(database)(AUTHJWT_SECRET_KEY=fake("AUTHJWT_SECRET_KEY"))
        said += everything_said(made)
        # (read as given: a secret is not made into something else)
        assert made.AUTHJWT_SECRET_KEY == fake("AUTHJWT_SECRET_KEY")
        assert made.DATABASE.DB_PASSWORD == fake("DB_PASSWORD")
        for secret in found:
            if secret.kind == "app":
                assert secret.setting is not None
                assert secret.setting.get(made) == fake(secret.name)
                said.append(repr(secret.setting))
        assert any(
            "NOT_DECLARED_ANYWHERE" in w for w in made.declared_settings().warned
        )
        assert any("ZOTERO_API_KEYS" in w for w in made.declared_settings().warned)

        # Each of the wrong type, one at a time (an app's given by the class: the environment would win)
        for secret in found:
            if secret.kind == "app":
                monkeypatch.delenv(secret.name)
        for secret in found:
            wrong = [fake(secret.name)]
            if secret.kind == "core":
                with pytest.raises(pydantic.ValidationError) as refused:
                    project_class(database)(**{secret.name: wrong})
                said.append(told(refused.value))
                assert secret.name in str(refused.value)
            elif secret.kind == "database":
                given = {
                    "DB_URL": "bolt://localhost:1",
                    "DB_USERNAME": "u",
                    "DB_PASSWORD": "p",
                    "DATABASE_NAME": "g",
                }
                with pytest.raises(pydantic.ValidationError) as refused:
                    database(**{**given, secret.name: wrong})
                said.append(told(refused.value))
                assert secret.name in str(refused.value)
            else:
                made = project_class(database, **{secret.name: wrong})(
                    AUTHJWT_SECRET_KEY="x" * 32
                )
                with pytest.raises(PanglossSettingsError) as refused:
                    made.declared_settings()
                said.append(told(refused.value))
                assert secret.name in str(refused.value)
                said += everything_said(made)

    said += [str(w.message) for w in caught]
    said += [record.getMessage() for record in caplog.records]
    for text in said:
        assert MARK not in text, text


# ---------------------------------------------------------------------------------------------------------------------
# The commands, as processes of their own


SETTINGS = """
    from typing import Any

    from pangloss_core import BaseSettings
    from {database_module} import {database}
    from pydantic import AnyHttpUrl


    class Settings(BaseSettings[{database}]):
        PROJECT_NAME: str = "Secrets"
        BACKEND_CORS_ORIGINS: list = []
        INSTALLED_APPS: list[str] = {apps}
        STORAGE: str | None = "{database_module}:storage"
        DATABASE: {database} = {database}(
            DB_URL={url!r}, DB_USERNAME="user", DB_PASSWORD={password!r}, DATABASE_NAME="graph"
        )
        ENTITY_BASE_URL: AnyHttpUrl = AnyHttpUrl("http://example.org/")
        AUTHJWT_SECRET_KEY: str
        {fields}


    Settings({given})
"""

# An app whose check, at `initialise()`, quotes a secret's value (and is raised from an error that quotes another):
# what it says is told without them
LEAKY = """
    from pangloss_core import get_settings
    from pangloss_models import ModelRegistry
    from pangloss_models.exceptions import PanglossInitialisationError


    def check():
        settings = get_settings()
        try:
            raise ValueError(f"inner: {settings.AUTHJWT_SECRET_KEY!r}")
        except ValueError as error:
            raise PanglossInitialisationError(
                f"LEAKY_CHECK: the key {settings.ZOTERO_API_KEY!r} and {settings.DATABASE.DB_PASSWORD} are wrong"
            ) from error


    ModelRegistry.after_finalise.append(check)
"""


def write_project(
    root: Path,
    database: type,
    *,
    password: Any = None,
    url: Any = None,
    fields: str = "",
    given: str = "",
    leaky: bool = False,
) -> None:
    def write(name: str, text: str) -> None:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(text))

    apps = [*framework_apps(), *(["leakyapp"] if leaky else [])]
    write("secrets_project/__init__.py", "")
    write(
        "secrets_project/settings.py",
        SETTINGS.format(
            database_module=database.__module__.split(".", 1)[0],
            database=database.__name__,
            apps=apps,
            url=url if url is not None else f"bolt://user:{fake('DB_URL')}@localhost:1",
            password=password if password is not None else fake("DB_PASSWORD"),
            fields=fields,
            given=given,
        ),
    )
    if leaky:
        write("leakyapp/__init__.py", "")
        write("leakyapp/models.py", LEAKY)
    write("pyproject.toml", '[tool.pangloss]\nsettings = "secrets_project.settings"\n')
    write(
        ".env",
        f"AUTHJWT_SECRET_KEY={fake('AUTHJWT_SECRET_KEY')}\nNOT_DECLARED_ANYWHERE={fake('NOT_DECLARED_ANYWHERE')}\n",
    )


def run(root: Path, *args: str, environment: dict[str, str]) -> tuple[int, str]:
    """`pangloss ...` in `root`, as a process of its own, with only `environment` and a path: its exit code and all it
    printed"""
    done = subprocess.run(
        [str(PANGLOSS), *args],
        cwd=root,
        env={"PATH": os.environ.get("PATH", ""), "HOME": str(root), **environment},
        capture_output=True,
        text=True,
        timeout=300,
    )
    return done.returncode, done.stdout + done.stderr


def app_secrets(database: type) -> dict[str, str]:
    return {s.name: fake(s.name) for s in secrets(database) if s.kind == "app"}


def test_no_value_of_a_secret_is_said_by_the_commands(tmp_path):
    database = MemgraphDatabaseSettings
    environment = {**app_secrets(database), "ZOTERO_API_KEYS": fake("ZOTERO_API_KEYS")}

    # Each of the right type, and an app's check that quotes them
    write_project(tmp_path, database, leaky=True)
    code, said = run(tmp_path, "check", environment=environment)
    assert code == 1, said
    assert "LEAKY_CHECK: the key <ZOTERO_API_KEY: " in said
    assert MARK not in said, said
    code, said = run(tmp_path, "check", "--json", environment=environment)
    assert code == 1 and "LEAKY_CHECK" in said and MARK not in said, said

    write_project(tmp_path, database)
    code, said = run(tmp_path, "check", environment=environment)
    assert code == 0, said
    assert "NOT_DECLARED_ANYWHERE" in said and "ZOTERO_API_KEYS" in said
    assert MARK not in said, said
    for form in [[], ["--json"], ["--markdown"]]:
        code, said = run(tmp_path, "settings", *form, environment=environment)
        assert code == 0, said
        assert "ZOTERO_API_KEY" in said and MARK not in said, said
    _, said = run(tmp_path, "settings", environment=environment)
    for name in ["AUTHJWT_SECRET_KEY", "DB_PASSWORD", "DB_URL", "ZOTERO_API_KEY"]:
        line = next(line for line in said.splitlines() if line.startswith(f"{name} "))
        assert line.endswith("  secret"), line

    # Each of the wrong type, one at a time
    wrong: list[dict[str, Any]] = [
        {"given": f"AUTHJWT_SECRET_KEY=[{fake('AUTHJWT_SECRET_KEY')!r}]"},
        {"password": [fake("DB_PASSWORD")]},
        {"url": [fake("DB_URL")]},
        *(
            {"fields": f"{name}: Any = [{value!r}]"}
            for name, value in app_secrets(database).items()
        ),
    ]
    # (an app's given by the class: the environment would win)
    environment = {"ZOTERO_API_KEYS": fake("ZOTERO_API_KEYS")}
    for given in wrong:
        write_project(tmp_path, database, **given)
        for command in [["check"], ["settings", "--json"]]:
            code, said = run(tmp_path, *command, environment=environment)
            assert code != 0, (given, said)
            assert MARK not in said, (given, said)
    # (where the type is refused, the setting is named)
    assert "ZOTERO_API_KEY (a setting of pangloss_zotero) is str | None" in said


# What the API gives: its OpenAPI document, and the routes that give settings. (An answer below 400 is not passed
# through `HideSecrets`, implementation_docs/settings.md: this is what says none has a secret to hide)
ROUTES_GIVING_SETTINGS = {"/api/calendar/settings"}

ASK_THE_API = """
    import json, sys
    from fastapi.testclient import TestClient
    from pangloss_api.app import create_app

    app = create_app()
    # (not started: nothing connects; a route that gives settings reads none of the database)
    client = TestClient(app)
    paths = sys.argv[1:]
    told = {path: client.get(path) for path in paths}
    print(json.dumps({
        "document": app.openapi(),
        "answers": {path: [answer.status_code, answer.text] for path, answer in told.items()},
    }))
"""


def test_no_value_of_a_secret_is_given_by_the_api_s_document_nor_a_route_that_gives_settings(
    tmp_path,
):
    database = MemgraphDatabaseSettings
    environment = {**app_secrets(database), "ZOTERO_API_KEYS": fake("ZOTERO_API_KEYS")}
    # (a key long enough for the server to start with)
    key = fake("AUTHJWT_SECRET_KEY") + "-long-enough"
    write_project(tmp_path, database, given=f"AUTHJWT_SECRET_KEY={key!r}")

    code, said = run(tmp_path, "openapi", environment=environment)
    assert code == 0, said
    assert MARK not in said, said
    # (what was printed is the document, then the warnings)
    paths = set(json.JSONDecoder().raw_decode(said)[0]["paths"])
    # (the routes that give settings are those whose path says so; one more is to be looked at, and listed above)
    assert {p for p in paths if "settings" in p.lower()} == ROUTES_GIVING_SETTINGS

    (tmp_path / "ask_the_api.py").write_text(textwrap.dedent(ASK_THE_API))
    done = subprocess.run(
        [sys.executable, "ask_the_api.py", *sorted(ROUTES_GIVING_SETTINGS)],
        cwd=tmp_path,
        env={
            "PATH": os.environ.get("PATH", ""),
            "HOME": str(tmp_path),
            "PANGLOSS_SETTINGS": "secrets_project.settings",
            "PYTHONPATH": str(tmp_path),
            **environment,
        },
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert done.returncode == 0, done.stderr
    assert MARK not in done.stdout + done.stderr
    answers = json.loads(done.stdout.strip().rsplit("\n", 1)[-1])["answers"]
    for path, (status, _) in answers.items():
        assert status == 200, (path, answers[path])
