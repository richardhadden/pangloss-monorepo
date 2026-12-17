import json
import os
import re
import typing
import warnings
from contextvars import ContextVar
from pathlib import Path

import pydantic
import pydantic_settings
from pydantic import AnyHttpUrl, Field, PrivateAttr, field_validator, model_validator
from pydantic_settings import BaseSettings as PydanticBaseSettings
from pydantic_settings import (
    DotEnvSettingsSource,
    EnvSettingsSource,
    NoDecode,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
)

from pangloss_core.app_settings import (
    NOT_SHOWN,
    SETTING_NAME,
    Declared,
    PanglossSettingsError,
    Setting,
    collect,
    secret_fields,
    secret_names,
)

# An origin is a scheme, host and (maybe) port, and no more
CORS_ORIGIN = re.compile(r"^https?://[^/\s?#]+$")


def normalise_cors_origins(value: typing.Any) -> list[str]:
    """The origins that may use the API from a browser, from a list or a string of
    them (comma separated, or a JSON list): as a browser sends them, without a
    trailing `/`. `*` allows any."""
    if isinstance(value, str):
        value = value.strip()
        value = json.loads(value) if value.startswith("[") else value.split(",")
    if not isinstance(value, list | tuple | set):
        raise ValueError(f"Not a list of origins: {value!r}")

    origins = []
    for item in value:
        origin = str(item).strip().rstrip("/").lower()
        if not origin:
            continue
        if origin != "*" and not CORS_ORIGIN.match(origin):
            raise ValueError(
                f"'{item}' is not an origin: it should be like 'https://example.com' "
                "or 'http://localhost:5173' (no path), or '*'"
            )
        origins.append(origin)
    return origins


class PanglossSettingsWarning(UserWarning):
    """A setting is given where nothing reads it: in `.env`, a name that neither the project's settings class nor an
    installed app declares; in the environment, a variable that looks like a setting and that no one declares
    (`pangloss_core.app_settings`). It names the setting, never its value"""


def undeclared_setting(name: str, settings_class: type, where: str) -> str:
    """What is said of a setting given in `where` that `settings_class` does not declare"""
    return (
        f"{name} is set in {where}, and {settings_class.__name__} does not declare it, so nothing reads it. "
        f"If it is a setting of an installed app, declare it on {settings_class.__name__} "
        f"(as `{name}: str | None = None`, with its own type); otherwise take it out of {where}"
    )


NOT_THE_CALLER = (
    str(Path(pydantic.__file__).parent),
    str(Path(pydantic_settings.__file__).parent),
    __file__,
    str(Path(__file__).parent / "app_settings.py"),
)


class _DotEnvLeavingOutUndeclared(DotEnvSettingsSource):
    """`.env` as pydantic-settings reads it, but a name the class does not declare is left out (pydantic would refuse
    it, `extra_forbidden`). A client's settings warn of it at once (`PanglossSettingsWarning`); a project's keep it
    (`left_out`), as an installed app may declare it, and say so when the apps' declarations are read
    (`ClientSettings.declared_settings`)"""

    left_out: dict[str, str | None]
    where: str

    def __call__(self) -> dict[str, typing.Any]:
        data = super().__call__()
        # (the file's variables read field by field, as the environment's are: what `super()` gives beyond that is
        # what no field takes)
        declared = EnvSettingsSource.__call__(self)
        files = (
            self.env_file
            if isinstance(self.env_file, list | tuple)
            else [self.env_file]
        )
        self.where = (
            ", ".join(str(file) for file in files if file is not None) or ".env"
        )
        self.left_out = {}
        reads_apps = getattr(self.settings_cls, "reads_app_settings", False)
        for name in [name for name in data if name not in declared]:
            value = data.pop(name)
            if reads_apps:
                # (by the name as it is in the file, which is what a source of pydantic-settings looks for)
                key = name if name in self.env_vars else f"{self.env_prefix}{name}"
                self.left_out[key] = self.env_vars.get(key, value)
                continue
            warnings.warn(
                undeclared_setting(name, self.settings_cls, self.where),
                PanglossSettingsWarning,
                # (said of the line that made the settings, not of pydantic's)
                skip_file_prefixes=NOT_THE_CALLER,
            )
        _dotenv_read.set(self)
        return data


# (the `.env` source of the settings being made: what it left out is kept by them, `ClientSettings.__init__`)
_dotenv_read: ContextVar[_DotEnvLeavingOutUndeclared | None] = ContextVar(
    "_dotenv_read", default=None
)


class _NotShown:
    """What the `repr` of settings shows in place of a secret's value"""

    def __repr__(self) -> str:
        return NOT_SHOWN


def _repr_args_hiding_secrets(
    hidden: set[str], args: typing.Iterable[tuple[str | None, typing.Any]]
) -> typing.Iterator[tuple[str | None, typing.Any]]:
    for name, value in args:
        yield name, (_NotShown() if name in hidden and value is not None else value)


class DatabaseSettings(PydanticBaseSettings):
    # A refused setting is named, never shown: the values are passwords and keys (see `ClientSettings`)
    model_config = SettingsConfigDict(hide_input_in_errors=True)

    # The fields that are, or may hold, a secret (a password; an address that may carry one): not in the `repr`,
    # "secret" in `pangloss settings`. A backend's class names its own (`pangloss_core.app_settings.secret_names`)
    secret_settings: typing.ClassVar[frozenset[str]] = frozenset()

    def __repr_args__(self):  # (the values of secret fields not shown)
        return _repr_args_hiding_secrets(
            secret_names(type(self)), super().__repr_args__()
        )


class ClientSettings(PydanticBaseSettings):
    """What the models need of the settings: which apps declare them, and which storage
    backend `save`, `get` and so on are bound to. A client of the API (the SDK) has no
    more than this; the server's `BaseSettings` adds the rest.

    Making settings makes them the project's (`SETTINGS`), once they are valid: `configure`
    does the same for settings that were made before.

    The settings the installed apps declare (`pangloss_core.app_settings`) are read by a project's settings
    (`BaseSettings`, `reads_app_settings`) when first needed: at `initialise()`, or the first read of one
    (`declared_settings`). A client's are checked as they are made, and read no app's."""

    INSTALLED_APPS: typing.Annotated[
        list[str],
        Field(
            description=(
                "The apps whose models, commands, routes, migrations and interface modules are used"
            )
        ),
    ]
    STORAGE: typing.Annotated[
        str | None,
        Field(
            description=(
                'The storage backend, as `module:attribute`: "pangloss_memgraph:storage" (see '
                "`pangloss_core.storage`)"
            )
        ),
    ] = None
    DATABASE_MODULE: typing.Annotated[
        str | None,
        Field(
            description=(
                "(what came before `STORAGE`: the module path of the backend. Still read, with a warning)"
            )
        ),
    ] = None
    MODEL_SETTINGS: typing.Annotated[
        dict[str, typing.Any],
        Field(
            description=(
                "The server's values of the settings that the models are made from (`model_settings`), for a "
                "client that has not got the server's settings: the SDK of a project fills it in"
            )
        ),
    ] = {}

    # `hide_input_in_errors`: pydantic's error for a refused setting quotes what was given, and for a missing one
    # the whole of what was read, which is the `.env` file with its secret key and passwords. An error says
    # which setting and why, and never the value. A field's `description` is what `pangloss settings` says of it
    model_config = SettingsConfigDict(
        case_sensitive=True, env_file=".env", hide_input_in_errors=True
    )

    # Whether the settings the installed apps declare are read (a project's), or none (a client's)
    reads_app_settings: typing.ClassVar[bool] = False

    # The fields that are, or may hold, a secret, besides those of pydantic's secret types (`SecretStr`): never in a
    # `repr` or an error, "secret" in `pangloss settings` (`pangloss_core.app_settings.secret_names`). A name here
    # stays secret when a project's class declares the field again; a project's class may name its own
    secret_settings: typing.ClassVar[frozenset[str]] = frozenset()

    # (what `.env` gave that the class does not declare, by name, and where it was read; the apps' declarations once
    # read)
    _left_out: dict[str, str | None] = PrivateAttr(default_factory=dict)
    _dotenv_where: str = PrivateAttr(".env")
    _declared: Declared | None = PrivateAttr(None)
    _collecting: bool = PrivateAttr(False)

    def __init__(self, *args, **kwargs):
        token = _dotenv_read.set(None)
        try:
            super().__init__(*args, **kwargs)
            read = _dotenv_read.get()
        finally:
            _dotenv_read.reset(token)
        if read is not None:
            self._left_out = dict(read.left_out)
            self._dotenv_where = read.where
        if not self.reads_app_settings:
            # (a client declares nothing more than its class: everything can be checked now)
            self.declared_settings()
        configure(self)

    def declared_settings(self) -> Declared:
        """The settings the installed apps declare, read and checked once (`pangloss_core.app_settings.collect`): a
        value of the wrong type, or a name declared twice differently, is a `PanglossSettingsError`; what `.env` and
        the environment give that no one declares is warned of"""
        if self._declared is not None:
            return self._declared
        self._collecting = True
        try:
            self._declared = collect(
                self,
                apps=self.reads_app_settings,
                dotenv=self._left_out,
                dotenv_where=self._dotenv_where,
                environment=os.environ,
            )
        finally:
            self._collecting = False
        return self._declared

    if not typing.TYPE_CHECKING:

        def __getattr__(self, name: str) -> typing.Any:
            # (a setting an installed app declares, that the class does not: its value, or its default)
            if self.reads_app_settings and SETTING_NAME.fullmatch(name):
                try:
                    private = object.__getattribute__(self, "__pydantic_private__")
                except AttributeError:
                    private = None
                if private is not None and not private.get("_collecting"):
                    values = self.declared_settings().values
                    if name in values:
                        return values[name]
            return super().__getattr__(name)

    def __repr_args__(self):  # (the values of secret fields not shown)
        return _repr_args_hiding_secrets(secret_fields(self), super().__repr_args__())

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[PydanticBaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        # A name in `.env` the class does not declare is a warning, not an error (`PanglossSettingsWarning`). The
        # source pydantic-settings made is kept, with all it was given, and only its class changed: making another
        # would mean copying each of its options. What is given to the class directly is still checked as before
        if type(dotenv_settings) is DotEnvSettingsSource:
            dotenv_settings.__class__ = _DotEnvLeavingOutUndeclared
        return init_settings, env_settings, dotenv_settings, file_secret_settings

    @model_validator(mode="after")
    def storage_is_named(self) -> typing.Self:
        if not self.STORAGE and not self.DATABASE_MODULE:
            raise ValueError(
                "STORAGE is required: the storage backend, like 'pangloss_memgraph:storage'"
            )
        if not self.STORAGE and self.DATABASE_MODULE:
            from pangloss_core.storage import warn_database_module

            warn_database_module(self.DATABASE_MODULE)
        return self


class BaseSettings[TDatabaseSettings: DatabaseSettings](ClientSettings):
    reads_app_settings: typing.ClassVar[bool] = True
    secret_settings: typing.ClassVar[frozenset[str]] = frozenset({"AUTHJWT_SECRET_KEY"})

    PROJECT_NAME: typing.Annotated[
        str,
        Field(
            description=(
                "The project's name: the API's title, in its log, given to the interface, and in the name of an "
                "RDF dump"
            )
        ),
    ]
    BACKEND_CORS_ORIGINS: typing.Annotated[
        list[typing.Any],
        NoDecode,
        Field(
            description=(
                "The origins (`http://localhost:5173`) of the frontends that may use the API from a browser. A "
                "comma-separated string is accepted too, as is `*` (see the API)"
            )
        ),
    ]
    DATABASE: typing.Annotated[
        TDatabaseSettings,
        Field(
            description="How to reach the database: the backend's own settings class"
        ),
    ]

    INTERFACE_LANGUAGES: typing.Annotated[
        list[str],
        Field(
            description=(
                "The languages besides the default that the interface's texts and typology's labels are made for"
            )
        ),
    ] = []
    DEFAULT_INTERFACE_LANGUAGE: typing.Annotated[
        str, Field(description="The default language of the interface's texts")
    ] = "en"

    AUTHJWT_SECRET_KEY: typing.Annotated[
        str,
        Field(
            description="Signs login tokens: 32 characters or more, secret, in `.env` or the environment"
        ),
    ]

    # Authentication: how long tokens last, and how the session cookies are set
    AUTH_ACCESS_TOKEN_EXPIRE_MINUTES: typing.Annotated[
        int, Field(description="How many minutes an access token lasts")
    ] = 30
    AUTH_REFRESH_TOKEN_EXPIRE_DAYS: typing.Annotated[
        int, Field(description="How many days a refresh token (a login) lasts")
    ] = 14
    AUTH_COOKIE_SAMESITE: typing.Annotated[
        typing.Literal["lax", "strict", "none"],
        Field(description="The `SameSite` of the session cookies"),
    ] = "lax"
    AUTH_COOKIE_SECURE: typing.Annotated[
        bool, Field(description="Whether the session cookies are sent over HTTPS only")
    ] = False

    LOGIN_MAX_FAILURES: typing.Annotated[
        int,
        Field(
            description=(
                "After this many wrong passwords for a username within the window, it is refused (`429`) until "
                "they are out of it. 0 turns it off. Kept per server process"
            )
        ),
    ] = 10
    LOGIN_FAILURE_WINDOW_SECONDS: typing.Annotated[
        int, Field(description="The window, in seconds, of `LOGIN_MAX_FAILURES`")
    ] = 300

    ENTITY_BASE_URL: typing.Annotated[
        AnyHttpUrl, Field(description="The start of the URIs of items in an RDF export")
    ]

    # Logging (see `pangloss_core.logs`)
    LOG_LEVEL: typing.Annotated[
        typing.Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"],
        Field(description="What is logged under `pangloss`"),
    ] = "INFO"
    LOG_FORMAT: typing.Annotated[
        typing.Literal["text", "json"],
        Field(description="Whether a line of the log is text or JSON"),
    ] = "text"
    SLOW_QUERY_MS: typing.Annotated[
        int,
        Field(
            description="A database transaction that takes longer than this is logged as a warning"
        ),
    ] = 500
    SLOW_REQUEST_MS: typing.Annotated[
        int,
        Field(
            description="A request that takes longer than this is logged as a warning"
        ),
    ] = 2000

    MIGRATE_WAIT_FOR_WRITES_SECONDS: typing.Annotated[
        float,
        Field(
            description=(
                "How long a migration (or a bulk load), once it holds its lock, waits for the writes already running"
                " to end; past that it is refused, naming them, and changes nothing. 0 waits for none"
            ),
            ge=0,
        ),
    ] = 30

    SEARCH_TIMEOUT_SECONDS: typing.Annotated[
        float,
        Field(
            description=(
                "The most a structured search (`/api/search`) may take, in the database; one that takes longer is"
                " stopped and answered with a `504`, and is not tried again. 0 is no limit"
            )
        ),
    ] = 30
    SEARCH_HIT_LIMIT: typing.Annotated[
        int,
        Field(
            description=(
                "The most hits the text index gives for each word of a search of a list (`?q=`, with or without "
                "`deep`): more than this are not looked at, and the page says `truncated`. (The index gives 1000 "
                "unless asked for more)"
            )
        ),
    ] = 100_000
    SEARCH_TEXT_WORKER_IN_SERVER: typing.Annotated[
        bool,
        Field(
            description=(
                "Whether the API server runs the worker that keeps the text other nodes say of an entity "
                "(`Searchable(of=...)`), when the models have any; False to run it on its own (`pangloss search-"
                "text worker`)"
            )
        ),
    ] = True

    MERGE_LIMIT: typing.Annotated[
        int,
        Field(
            description=(
                "A merge of two entities that would write more documents and entities than this is made only when"
                " asked for as a large one (by an admin), in batches; up to it, a merge is one transaction"
            )
        ),
    ] = 1000
    MERGE_SECOND_PASS_SECONDS: typing.Annotated[
        float | None,
        Field(
            description=(
                "How many seconds after a merge the references that writes under way left on the absorbed entity "
                "are looked for again (0: not again). None: what the database needs (Memgraph 0, Neo4j 5)"
            )
        ),
    ] = None
    MERGE_DIRECTLY: typing.Annotated[
        typing.Literal["admin", "any", "none"],
        Field(
            description=(
                'Who may merge two entities, and undo a merge, without anyone else: "admin" (admins), "any" '
                '(every logged-in user) or "none" (nobody). Everyone else proposes it, and a second, different '
                "user carries it out"
            )
        ),
    ] = "admin"

    CREATE_HEADS_LIMIT: typing.Annotated[
        int,
        Field(
            description=(
                "The most heads one request to `POST /api/create-heads` may make (more is a 422): all are checked "
                "and written in one transaction, held while they are"
            ),
            ge=1,
        ),
    ] = 100

    MIGRATION_CHECK: typing.Annotated[
        typing.Literal["error", "warn", "off"],
        Field(
            description=(
                "What the server does at start-up if the project has migrations and the database is not what they"
                ' say, or the models are not what they come to: "error" does not start, "warn" starts and says '
                'so, "off" does not look'
            )
        ),
    ] = "error"
    MIGRATION_WATCH_SECONDS: typing.Annotated[
        float,
        Field(
            description=(
                "How often (seconds) a running server looks whether the database has been migrated under it, "
                "after which it answers 503 until it is restarted; 0: only before a write and after a failure"
            )
        ),
    ] = 10.0

    @field_validator("BACKEND_CORS_ORIGINS", mode="before")
    @classmethod
    def assemble_cors_origins(cls, v: typing.Any) -> list[str]:
        return normalise_cors_origins(v)


__all__ = [
    "BaseSettings",
    "ClientSettings",
    "DatabaseSettings",
    "PanglossSettingsError",
    "PanglossSettingsWarning",
    "Setting",
    "configure",
    "core_default",
    "core_setting",
    "get_settings",
    "model_setting",
    "model_settings",
]

# (a client has only the `ClientSettings` part: the server code that uses the rest runs
# only where there is a `BaseSettings`)
SETTINGS: BaseSettings


def configure(settings: ClientSettings) -> None:
    """Make these the project's settings"""
    global SETTINGS
    SETTINGS = typing.cast("BaseSettings", settings)


# The names of the settings that change what the models are, not only how a server runs (the languages that a type of
# `pangloss-typology` has a label in). A package that reads one while the models are made adds its name here and reads
# it with `model_setting`: the SDK of a project is built with their values, so that a client makes the server's models
model_settings: set[str] = set()


def model_setting(name: str, default: typing.Any = None) -> typing.Any:
    """A setting that the models are made from: the project's, or on a client what its SDK says the server's is"""
    settings = globals().get("SETTINGS")
    if settings is None:
        return default
    if hasattr(settings, name):
        return getattr(settings, name)
    return settings.MODEL_SETTINGS.get(name, default)


def get_settings() -> BaseSettings:
    """The project's settings: an error that says so if there are none yet"""
    settings = globals().get("SETTINGS")
    if settings is None:
        raise RuntimeError(
            "There are no settings yet: import the project's settings module (which makes them) first"
        )
    return settings


def core_default(name: str) -> typing.Any:
    """The default the core declares for its setting `name` (`SEARCH_TIMEOUT_SECONDS`: 30): what is read where there
    are no settings, written once, on the field. A `KeyError` for a name that is no setting of the core's, or one
    with no default"""
    info = {**ClientSettings.model_fields, **BaseSettings.model_fields}.get(name)
    if info is None:
        raise KeyError(f"{name} is not a setting of pangloss_core")
    if info.is_required():
        raise KeyError(f"{name} is a setting of pangloss_core with no default")
    return info.get_default(call_default_factory=True)


def core_setting(name: str, settings: typing.Any = None) -> typing.Any:
    """A setting of the core's: of `settings` (or the project's), or else the default the core declares
    (`core_default`), as an app's `Setting.get` is. For code that may run with no settings, or a stand-in's"""
    if settings is None:
        settings = globals().get("SETTINGS")
    if settings is not None:
        try:
            return getattr(settings, name)
        except AttributeError:
            pass
    return core_default(name)
