"""The settings an app declares (implementation_docs/settings.md, "An app's settings").

An app in `INSTALLED_APPS` lists its settings in its `settings.py`, each a `Setting` at the module's top level (name,
type, default, a line of description):

    from pangloss_core import Setting

    DIMENSION = Setting("NAMES_DIMENSION", int, 256, "The length of the name part's vectors")

and reads it with `DIMENSION.get(settings)`: the project's value, or the default declared here. A project's settings
(a `BaseSettings`) collect the declarations of their installed apps once, at `initialise()` or at the first read of
an app's setting, whichever is first (`ClientSettings.declared_settings()`), and then:

- read each one that the project's class does not declare from the environment and `.env`, as pydantic-settings reads
  a field, and check it against its type; a value of the class is checked against the type too. A value of the wrong
  type is a `PanglossSettingsError` that names the setting, its app and the type, never the value;
- refuse a name two apps declare differently, or one the core already has (naming both);
- warn (`PanglossSettingsWarning`, the name and never the value) of a name in `.env` that no one declares, and of a
  variable of the environment that looks like a setting (`looks_like_a_setting`) and that no one declares.

A client (a `ClientSettings` that is not a `BaseSettings`, the SDK's) reads no app's declarations: what it needs of
them is given by the server (`MODEL_SETTINGS`). Its checks are made when it is constructed.
"""

import copy
import difflib
import enum
import importlib
import re
import sys
import typing
import warnings
from collections.abc import Mapping
from dataclasses import dataclass, field

import pydantic
from pydantic_settings import BaseSettings as PydanticBaseSettings
from pydantic_settings import EnvSettingsSource, SettingsConfigDict, SettingsError
from pydantic_settings.sources.utils import parse_env_vars

# What a setting's name is: capitals, digits and underscores, beginning with a capital
SETTING_NAME = re.compile(r"[A-Z][A-Z0-9_]*")

# (a variable of the environment `PANGLOSS_` and then a setting's name is someone's guess that settings have a prefix)
PANGLOSS_PREFIX = "PANGLOSS_"

# (the package said to declare the settings of `ClientSettings` and `BaseSettings`)
CORE = "pangloss_core"


class PanglossSettingsError(ValueError):
    """A setting an app declares is given a value of the wrong type, or two declare one name differently. Names the
    setting, the app and the type, never the value"""


class Setting[T]:
    """A setting of an app, declared once, at the top level of the app's `settings.py`: its name, its type (any type
    pydantic validates: `int`, `str | None`, `dict[str, float]`, `Literal["a", "b"]`), its default and a line that
    says what it is. `get` reads it."""

    __slots__ = ("name", "type", "default", "description", "module", "_adapter")

    def __init__(
        self, name: str, type: typing.Any, default: T, description: str
    ) -> None:
        if not SETTING_NAME.fullmatch(name):
            raise ValueError(
                f"{name!r} is not a setting's name: capitals, digits and underscores, beginning with a capital"
            )
        self.name = name
        self.type = type
        self.default = default
        self.description = description
        # (the module it is declared in: an app's declarations are those made in its own package, not those it imports)
        self.module = sys._getframemodulename(1) or ""
        self._adapter: pydantic.TypeAdapter | None = None

    def get(self, settings: typing.Any = None) -> T:
        """The project's value (of `settings`, or of the project's settings): what its class, the environment or
        `.env` gives, or else the default declared here. Settings that are not a project's (a stand-in of a test, a
        client) are asked for the name, then for it in their `MODEL_SETTINGS`"""
        if settings is None:
            from pangloss_core import settings as core_settings

            settings = core_settings.__dict__.get("SETTINGS")
        if settings is not None:
            try:
                return getattr(settings, self.name)
            except AttributeError:
                given = getattr(settings, "MODEL_SETTINGS", None)
                if isinstance(given, Mapping) and self.name in given:
                    return given[self.name]
        return copy.deepcopy(self.default)

    @property
    def adapter(self) -> pydantic.TypeAdapter:
        if self._adapter is None:
            self._adapter = pydantic.TypeAdapter(self.type)
        return self._adapter

    @property
    def type_name(self) -> str:
        return type_name(self.type)

    def __repr__(self) -> str:
        return f"Setting({self.name!r}, {self.type_name}, {self.default!r})"


def type_name(annotation: typing.Any) -> str:
    """A type as a person writes it: `int`, `str | None`, `dict[str, float]`, `Literal['a', 'b']`"""
    if isinstance(annotation, type) and not typing.get_args(annotation):
        return annotation.__name__
    return re.sub(r"\b(?:[a-z_][a-z0-9_]*\.)+(?=[A-Za-z_])", "", repr(annotation))


def shown(default: typing.Any) -> str:
    """A declared default as the list of settings shows it: as it would be written in the settings (an enum's member
    as its value)"""
    if isinstance(default, enum.Enum):
        return repr(default.value)
    return repr(default)


def declarations_of(app: str) -> list[Setting]:
    """The settings `app` declares: each `Setting` at the top level of its `settings.py` that was made in its own
    package. Nothing if the app, or its `settings.py`, is not there (an app that is not installed declares nothing);
    an error inside a module that is there is not hidden"""
    name = f"{app}.settings"
    try:
        module = importlib.import_module(name)
    except ModuleNotFoundError as error:
        if error.name and (name == error.name or name.startswith(f"{error.name}.")):
            return []
        raise
    own = (app, f"{app}.")
    found: list[Setting] = []
    for value in vars(module).values():
        if isinstance(value, Setting) and (
            value.module == app or value.module.startswith(own[1])
        ):
            if value not in found:
                found.append(value)
    return found


@dataclass
class Declared:
    """What a project's settings know of every setting: the apps' declarations (`by_name`, and the app of each), the
    values of those the project's class does not declare (`values`: given, or the default), and what was warned of"""

    by_name: dict[str, Setting] = field(default_factory=dict)
    app_of: dict[str, str] = field(default_factory=dict)
    values: dict[str, typing.Any] = field(default_factory=dict)
    warned: list[str] = field(default_factory=list)


@dataclass
class Row:
    """A setting as `pangloss settings` lists it: never a value of the project's"""

    name: str
    type: str
    default: str
    app: str
    description: str


REQUIRED = "(required)"


def _core_fields() -> dict[str, typing.Any]:
    from pangloss_core.settings import BaseSettings, ClientSettings

    return {**ClientSettings.model_fields, **BaseSettings.model_fields}


def _default_of(info: typing.Any) -> str:
    if info.is_required():
        return REQUIRED
    if info.default_factory is not None:
        return repr(info.default_factory())
    return repr(info.default)


def _case(name: str, case_sensitive: bool) -> str:
    return name if case_sensitive else name.upper()


def _database_class(settings: typing.Any) -> type[PydanticBaseSettings] | None:
    """The class of the project's database settings, if it reads the environment itself"""
    database = settings.__dict__.get("DATABASE")
    return type(database) if isinstance(database, PydanticBaseSettings) else None


def closest(name: str, names: typing.Iterable[str]) -> str | None:
    """The declared name most like `name`, if one is like it"""
    found = difflib.get_close_matches(name, sorted(set(names)), n=1, cutoff=0.75)
    return found[0] if found else None


def looks_like_a_setting(
    variable: str, declared: set[str], families: set[str], prefix: str
) -> str | None:
    """Why a variable of the environment that no one declares looks like a setting, or None if it does not.

    The settings of the core, of the installed apps and of the project's class have no rule for their names, so a
    variable is taken for a setting only where a declared one says so: when its name begins as a declared name does,
    to the first underscore (its family: `VECTORS_` of `VECTORS_PROFILES`, so `VECTORS_PROFILE`), or when it is
    `PANGLOSS_` and then a declared name (`PANGLOSS_LOG_LEVEL`: settings have no prefix). A variable with no
    underscore, or of a family no one declares (`PATH`, `HOME`, `UV_CACHE_DIR`, `PANGLOSS_TEST_BACKEND`, the
    `ZOTERO_` of an app that is not installed), does not look like one. A class with an `env_prefix` (the SDK's
    `PANGLOSS_`) reads only variables with the prefix, so only those are looked at, without it"""
    if prefix:
        if not variable.startswith(prefix):
            return None
        rest = variable[len(prefix) :]
    else:
        rest = variable
        if (
            rest.startswith(PANGLOSS_PREFIX)
            and rest[len(PANGLOSS_PREFIX) :] in declared
        ):
            return (
                f"{variable} is set in the environment, and nothing reads it: the settings of Pangloss have no "
                f"prefix. Did you mean {rest[len(PANGLOSS_PREFIX) :]}?"
            )
    if "_" not in rest or rest.split("_", 1)[0] not in families:
        return None
    family = rest.split("_", 1)[0]
    like = closest(rest, declared)
    return (
        f"{variable} is set in the environment and looks like a setting (of the family {prefix}{family}_), but "
        "nothing declares it, so nothing reads it"
        + (f". Did you mean {prefix}{like}?" if like else "")
    )


def _warn(declared: Declared, message: str) -> None:
    from pangloss_core.settings import NOT_THE_CALLER, PanglossSettingsWarning

    declared.warned.append(message)
    warnings.warn(message, PanglossSettingsWarning, skip_file_prefixes=NOT_THE_CALLER)


def check_environment(
    settings: typing.Any,
    declared: Declared,
    names: set[str],
    environment: Mapping[str, str],
) -> None:
    """Warn of each variable of the environment that looks like a setting (`looks_like_a_setting`) and is not one
    of `names`, the declared names"""
    config = type(settings).model_config
    sensitive = bool(config.get("case_sensitive", False))
    prefix = _case(str(config.get("env_prefix") or ""), sensitive)
    plain = {_case(name, sensitive) for name in names}
    families = {name.split("_", 1)[0] for name in plain if "_" in name}
    database = _database_class(settings)
    taken = {_case(prefix + name, sensitive) for name in plain}
    if database is not None:
        own = str(database.model_config.get("env_prefix") or "")
        taken |= {_case(own + name, sensitive) for name in database.model_fields}
    for variable in sorted(environment):
        normal = _case(variable, sensitive)
        if normal in taken:
            continue
        if why := looks_like_a_setting(normal, plain, families, prefix):
            _warn(declared, why)


def undeclared_in_dotenv(
    name: str, settings_class: type, where: str, apps: bool, names: set[str]
) -> str:
    """What is said of a setting given in `where` (`.env`) that no one declares"""
    from pangloss_core.settings import undeclared_setting

    like = closest(name, names - {name})
    if not apps:
        said = undeclared_setting(name, settings_class, where)
    else:
        said = (
            f"{name} is set in {where}, and neither {settings_class.__name__} nor an installed app declares it, so "
            f"nothing reads it. If it is a setting of an app, put the app in INSTALLED_APPS; otherwise take it out "
            f"of {where}"
        )
    return said + (f". Did you mean {like}?" if like else "")


def _refused(
    setting: Setting, app: str, where: str, error: pydantic.ValidationError
) -> PanglossSettingsError:
    kinds = sorted(
        {
            str(detail["type"])
            for detail in error.errors(include_input=False, include_url=False)
        }
    )
    return PanglossSettingsError(
        f"{setting.name} (a setting of {app}) is {setting.type_name}, and the value {where} is not one "
        f"({', '.join(kinds)})"
    )


class _Given(EnvSettingsSource):
    """The names of `.env` that the project's class does not declare, as pydantic-settings reads a variable"""

    def __init__(
        self, settings_cls: type[PydanticBaseSettings], given: Mapping[str, str | None]
    ) -> None:
        self._given = dict(given)
        super().__init__(settings_cls)

    def _load_env_vars(self) -> Mapping[str, str | None]:
        # (as the class's own sources read them: the names in lower case unless the class is case sensitive)
        return parse_env_vars(
            self._given,
            self.case_sensitive,
            self.env_ignore_empty,
            self.env_parse_none_str,
        )


def _read(
    settings: typing.Any,
    wanted: dict[str, Setting],
    app_of: dict[str, str],
    dotenv: Mapping[str, str | None],
) -> dict[str, typing.Any]:
    """The values of `wanted` from the environment, then from what `.env` gave that the class does not declare, as
    pydantic-settings reads a field of the class (a list or a map is JSON, and so on), checked against their types"""
    if not wanted:
        return {}
    config = type(settings).model_config
    given = dict(dotenv)

    class Read(PydanticBaseSettings):
        model_config = SettingsConfigDict(
            case_sensitive=config.get("case_sensitive", False),
            env_prefix=config.get("env_prefix", ""),
            env_nested_delimiter=config.get("env_nested_delimiter"),
            env_parse_none_str=config.get("env_parse_none_str"),
            env_ignore_empty=config.get("env_ignore_empty", False),
            env_file=None,
            extra="ignore",
            hide_input_in_errors=True,
        )

        @classmethod
        def settings_customise_sources(
            cls,
            settings_cls,
            init_settings,
            env_settings,
            dotenv_settings,
            file_secret_settings,
        ):
            return env_settings, _Given(settings_cls, given)

    fields: dict[str, typing.Any] = {
        name: (
            setting.type,
            pydantic.Field(default_factory=lambda s=setting: copy.deepcopy(s.default)),
        )
        for name, setting in wanted.items()
    }
    model = pydantic.create_model("InstalledAppsSettings", __base__=Read, **fields)
    try:
        made = model()
    except SettingsError as error:
        # (a list or a map that is not JSON: pydantic-settings names the field, and the error it was given is not
        # kept, as it may quote the value)
        said = str(error)
        for name, setting in wanted.items():
            if f'"{name}"' in said:
                raise PanglossSettingsError(
                    f"{name} (a setting of {app_of[name]}) is {setting.type_name}, and the value in the environment "
                    "or .env is not one (it is not JSON)"
                ) from None
        raise PanglossSettingsError(
            "A setting of an installed app is refused (its value is not shown)"
        ) from None
    except pydantic.ValidationError as error:
        first = error.errors(include_input=False)[0]
        name = str(first["loc"][0]) if first["loc"] else ""
        setting = wanted.get(name)
        if setting is None:
            raise PanglossSettingsError(
                "A setting of an installed app is refused (its value is not shown)"
            ) from None
        raise _refused(
            setting, app_of[name], "in the environment or .env", error
        ) from None
    return {name: getattr(made, name) for name in wanted}


def collect(
    settings: typing.Any,
    *,
    apps: bool,
    dotenv: Mapping[str, str | None],
    dotenv_where: str,
    environment: Mapping[str, str],
) -> Declared:
    """Every check of the settings that needs what the installed apps declare (the module's docstring). `apps`: read
    the declarations of the installed apps (a project's settings), or none (a client's). `dotenv`: what `.env` gave
    that the class does not declare, by name"""
    declared = Declared()
    cls = type(settings)
    fields = cls.model_fields
    core = _core_fields()

    if apps:
        for app in list(getattr(settings, "INSTALLED_APPS", None) or []):
            for setting in declarations_of(app):
                name = setting.name
                if name in core:
                    raise PanglossSettingsError(
                        f"{app} declares the setting {name}, which is a setting of {CORE}: an app may not declare it "
                        "again"
                    )
                known = declared.by_name.get(name)
                if known is not None:
                    if (
                        known.type_name != setting.type_name
                        or known.default != setting.default
                    ):
                        raise PanglossSettingsError(
                            f"The setting {name} is declared by {declared.app_of[name]} ({known.type_name}, "
                            f"{known.default!r}) and by {app} ({setting.type_name}, {setting.default!r}): an app's "
                            "setting is declared once"
                        )
                    continue
                try:
                    setting.adapter.validate_python(copy.deepcopy(setting.default))
                except pydantic.ValidationError as error:
                    raise PanglossSettingsError(
                        f"{app} declares {name} as {setting.type_name}, and its own default is not one"
                    ) from error
                declared.by_name[name] = setting
                declared.app_of[name] = app

        for name, setting in declared.by_name.items():
            if name not in fields:
                continue
            try:
                setting.adapter.validate_python(settings.__dict__[name])
            except pydantic.ValidationError as error:
                raise _refused(
                    setting, declared.app_of[name], f"{cls.__name__} gives it", error
                ) from None

        wanted = {
            name: setting
            for name, setting in declared.by_name.items()
            if name not in fields
        }
        declared.values = _read(settings, wanted, declared.app_of, dotenv)

    names = set(fields) | set(declared.by_name)
    sensitive = bool(cls.model_config.get("case_sensitive", False))
    known = {_case(name, sensitive) for name in declared.by_name}
    for name in dotenv:
        if _case(name, sensitive) in known:
            continue
        _warn(declared, undeclared_in_dotenv(name, cls, dotenv_where, apps, names))

    check_environment(settings, declared, names, environment)
    return declared


def rows(settings: typing.Any) -> list[Row]:
    """Every setting a project's settings know: the core's, the database's, each installed app's, and the project's
    own (those its class declares beyond these). A default is the one the core or the app declares; a setting of the
    project's own has none shown, as its default is the project's value"""
    core = _core_fields()
    cls = type(settings)
    found: list[Row] = []
    for name, info in core.items():
        if name in cls.model_fields:
            found.append(
                Row(
                    name,
                    type_name(info.annotation),
                    _default_of(info),
                    CORE,
                    info.description or "",
                )
            )
    database = _database_class(settings)
    if database is not None:
        package = database.__module__.split(".", 1)[0]
        for name, info in database.model_fields.items():
            found.append(
                Row(
                    name,
                    type_name(info.annotation),
                    _default_of(info),
                    package,
                    info.description or "",
                )
            )
    declared = settings.declared_settings()
    for name, setting in declared.by_name.items():
        found.append(
            Row(
                name,
                setting.type_name,
                shown(setting.default),
                declared.app_of[name],
                setting.description,
            )
        )
    project = cls.__module__
    for name, info in cls.model_fields.items():
        if name in core or name in declared.by_name:
            continue
        found.append(
            Row(name, type_name(info.annotation), "", project, info.description or "")
        )
    return found


def app_rows(apps: list[str]) -> list[Row]:
    """The settings `apps` declare, as `rows` lists them, with no project's settings (the docs' table of every
    setting of the framework's apps)"""
    return [
        Row(
            setting.name,
            setting.type_name,
            shown(setting.default),
            app,
            setting.description,
        )
        for app in apps
        for setting in declarations_of(app)
    ]


def markdown(found: list[Row]) -> str:
    """A table of settings, for the docs"""

    def cell(text: str) -> str:
        return text.replace("|", "\\|").replace("\n", " ")

    lines = ["| Setting | Type | Default | App | What it is |", "|---|---|---|---|---|"]
    for row in found:
        default = f"`{cell(row.default)}`" if row.default else ""
        lines.append(
            f"| `{row.name}` | `{cell(row.type)}` | {default} | `{row.app}` | {cell(row.description)} |"
        )
    return "\n".join(lines) + "\n"


__all__ = [
    "Declared",
    "PanglossSettingsError",
    "Row",
    "Setting",
    "app_rows",
    "closest",
    "collect",
    "declarations_of",
    "looks_like_a_setting",
    "markdown",
    "rows",
    "type_name",
]
