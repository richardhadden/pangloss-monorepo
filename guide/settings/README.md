# Settings: one class for a project

A project's settings are one class, made once. Everything in Pangloss reads them: the server, the commands, the
models, every installed app. This page is how to set them; every setting of the core is in
[the reference](../../implementation_docs/settings.md), and each add-on's are with that add-on ([below](#the-add-ons-settings)).

## The settings file

`pangloss new-project my_site` writes `my_site/settings.py`, and `[tool.pangloss] settings = "my_site.settings"` in
`pyproject.toml`, which is how every command finds it. Shortened:

```python
from typing import Annotated

from pangloss_core import BaseSettings
from pangloss_memgraph import MemgraphDatabaseSettings
from pydantic import AnyHttpUrl
from pydantic_settings import NoDecode


class Settings(BaseSettings[MemgraphDatabaseSettings]):
    PROJECT_NAME: str = "my_site"
    BACKEND_CORS_ORIGINS: Annotated[list[str], NoDecode] = ["http://localhost:5173"]
    INSTALLED_APPS: list[str] = [
        "pangloss_memgraph",
        "pangloss_users",
    ]

    STORAGE: str | None = "pangloss_memgraph:storage"
    DATABASE: MemgraphDatabaseSettings = MemgraphDatabaseSettings(
        DB_URL="bolt://localhost:7687",
        DB_USERNAME="memgraph",
        DB_PASSWORD="memgraph",
        DATABASE_NAME="memgraph",
    )

    INTERFACE_LANGUAGES: list[str] = ["en"]
    ENTITY_BASE_URL: AnyHttpUrl = AnyHttpUrl("http://localhost:8000/entity/")

    # (no default: it is read from the environment or `.env`)
    AUTHJWT_SECRET_KEY: str


Settings()
```

The last line matters: making the settings is what makes them the project's. A script that uses the models imports
this module before it calls `initialise()`.

A setting is a class attribute with a type and, usually, a default. **An installed app's settings are its own**: each
app declares its settings (name, type, default), so you set one in the environment or `.env` without touching the
class, or put it on the class to keep it with the code: to keep history somewhere else, add
`HISTORY_DB_PATH: str = "/var/lib/my_site/history.sqlite3"` to the class. Either way its value is checked against the
type the app declares. `pangloss settings` lists every setting the project has ([below](#every-setting-pangloss-settings)).

## The environment and `.env`

A value can also come from an environment variable of the same name, or from the file `.env` in the project's
directory (beside `pyproject.toml`). The order, first wins:

1. an environment variable;
2. a line of `.env`;
3. the default in the class.

```sh
SLOW_QUERY_MS=100 pangloss run           # for this run only
```

```sh
# .env (not for git: `pangloss new-project` writes it with a new secret key, and puts it in .gitignore)
AUTHJWT_SECRET_KEY=...
LOG_FORMAT=json
```

- **Names are case sensitive**: `LOG_LEVEL`, not `log_level` (which is ignored).
- **A list, or the whole database setting, is JSON**: `INSTALLED_APPS='["pangloss_memgraph", "pangloss_users"]'`.
  `BACKEND_CORS_ORIGINS` may also be separated by commas,
  `BACKEND_CORS_ORIGINS=https://edition.example.org,http://localhost:5173`, as long as the class declares it with
  `NoDecode`, as a new project's does (declared as a plain `list`, only the JSON form is read).
- **A name no one declares** (not the class, not an installed app) is not read. In `.env` it is left out with a
  `PanglossSettingsWarning` that names it (never its value), with the nearest declared name if one is close. In the
  environment it is warned of the same way when it looks like a setting: when it begins as a declared name does, up
  to the first underscore (`VECTORS_PROFILE` beside `VECTORS_PROFILES`), or is `PANGLOSS_` and then a setting's name
  (`PANGLOSS_LOG_LEVEL`: settings have no prefix). Other variables (`PATH`, `HOME`, `UV_...`) are left alone, and so is
  a setting of an app that is not installed. The warnings come when the models are initialised, and from
  `pangloss check` ([the rule](../../implementation_docs/settings.md#what-looks-like-a-setting)).
- Commands and the server read `.env` from the project's directory, wherever they are started from.

## When a setting is wrong

The command, or the server, stops and names the setting and what is wrong with it:

```
error: Cannot load the settings 'my_site.settings': 1 validation error for Settings
LOG_LEVEL
  Input should be 'DEBUG', 'INFO', 'WARNING', 'ERROR' or 'CRITICAL' [type=literal_error]
```

```
error: Cannot load the settings 'my_site.settings': 1 validation error for Settings
AUTHJWT_SECRET_KEY
  Field required [type=missing]
```

An installed app's setting of the wrong type stops the models from being initialised (the server, the commands,
`pangloss check`), with the app and the type:

```
error: Cannot initialise the models: NETWORK_MAX_NODES (a setting of pangloss_network) is int, and the value in the environment or .env is not one (int_parsing)
```

Every setting of the wrong type is in that one error, a line each:

```
error: Cannot initialise the models: 2 settings are refused (their values are not shown):
- NETWORK_MAX_NODES (a setting of pangloss_network) is int, and the value in the environment or .env is not one (int_parsing)
- VECTORS_PROFILES (a setting of pangloss_vectors) is dict[str, dict[str, float]] | None, and the value in the environment or .env is not one (it is not JSON)
```

**It never shows the value**, neither the one it refused nor anything else it read (the secret key and the passwords of
`.env` among them), so an error can be pasted into an issue as it is. An app's own check of a number's range may say
what it was given (`NETWORK_MAX_NODES is a whole number of 1 or more ..., not 0`), but never the value of a secret
setting: the secret key, the database's address and password, Zotero's key, and a setting of your own class whose name
ends in `_KEY` or has `_SECRET`, `_PASSWORD` or `_TOKEN` in it. To mark another of your own fields secret, name it in
the class's `secret_settings`:

```python
from typing import ClassVar


class Settings(BaseSettings[MemgraphDatabaseSettings]):
    secret_settings: ClassVar[frozenset[str]] = frozenset({"MAPS_CREDENTIALS"})
    MAPS_CREDENTIALS: str | None = None
```

## Every setting: `pangloss settings`

`pangloss settings` lists every setting the project has: the core's, the database's, each installed app's and the
class's own, with its type, the default the core or the app declares, the app it belongs to, `secret` for one that is
or may hold a secret, and a line on what it is. It shows no value of the project's (a setting may be a password). `--markdown` gives a table, `--json` a list for
tools. `pangloss check` says what is wrong with the settings beside what is wrong with the models.

## The database

`STORAGE` names the backend, and `DATABASE` how to reach it. The class in the brackets of `BaseSettings[...]` is the
backend's.

| Backend | `STORAGE` | `DATABASE` | Its fields |
|---|---|---|---|
| Memgraph | `"pangloss_memgraph:storage"` | `MemgraphDatabaseSettings`, from `pangloss_memgraph` | `DB_URL`, `DB_USERNAME`, `DB_PASSWORD`, `DATABASE_NAME`, all required (`"memgraph"` for the last) |
| Neo4j | `"pangloss_neo4j:storage"` | `Neo4jDatabaseSettings`, from `pangloss_neo4j` | The same; `DATABASE_NAME` is `"neo4j"` if not given |

Put the backend's app in `INSTALLED_APPS` too (`"pangloss_memgraph"` or `"pangloss_neo4j"`), for its commands.
[Choosing and running a database](../backends/README.md) says which to choose and how to run each. A script that
talks to another Pangloss server over HTTP, through its SDK, has other settings: see [the SDK](../sdk/README.md).

**Keeping the password out of the settings file.** Two ways, both tried:

- Leave `DB_PASSWORD=...` out of the call, and set the environment variable `DB_PASSWORD`. It is read from the
  environment only, **not from `.env`** (the database settings do not read that file).
- Or give the whole of `DATABASE` as JSON, in the environment or in `.env`; it then replaces what the file says, so all
  four fields are needed:

  ```sh
  DATABASE={"DB_URL": "bolt://db:7687", "DB_USERNAME": "pangloss", "DB_PASSWORD": "...", "DATABASE_NAME": "memgraph"}
  ```

**The port 7687 of this machine** is the one the tests of Pangloss itself use, and empty. If you run them here, give
your own database another port.

## The settings most projects change

| Setting | Default | |
|---|---|---|
| `PROJECT_NAME` | none | The project's name: the API's title, in its log, given to the interface, and in the name of an RDF dump's file |
| `INSTALLED_APPS` | none | The packages and your own apps whose models, commands, routes and interface modules are used. `pangloss new-app` adds to it |
| `STORAGE`, `DATABASE` | none | The database ([above](#the-database)) |
| `AUTHJWT_SECRET_KEY` | none | Signs login tokens: 32 characters or more, secret, in `.env` or the environment |
| `BACKEND_CORS_ORIGINS` | none | The addresses of web pages on another site that may use the API from a browser (`https://edition.example.org`, no path); `*` for any. The interface itself does not need to be listed: it passes `/api` on to the API |
| `ENTITY_BASE_URL` | none | The start of the URIs of items in an [RDF export](../rdf/README.md); nothing else reads it |
| `INTERFACE_LANGUAGES`, `DEFAULT_INTERFACE_LANGUAGE` | `[]`, `"en"` | The languages of the interface's texts ([the interface](../interface/README.md)) |
| `AUTH_COOKIE_SECURE` | `False` | `True` when the site is served over HTTPS ([users, logins and the API](../accounts/README.md)) |
| `AUTH_ACCESS_TOKEN_EXPIRE_MINUTES`, `AUTH_REFRESH_TOKEN_EXPIRE_DAYS` | `30`, `14` | How long a login lasts |
| `MIGRATION_CHECK` | `"error"` | What the server does at start if migrations are pending: not start (`"error"`), start and warn (`"warn"`), not look (`"off"`) ([migrations](../migrations/README.md)) |
| `LOG_LEVEL`, `LOG_FORMAT`, `SLOW_QUERY_MS`, `SLOW_REQUEST_MS` | `"INFO"`, `"text"`, `500`, `2000` | [Logging](../logging/README.md) |
| `MERGE_DIRECTLY` | `"admin"` | Who may merge two entities without a second person ([merging](../merging/README.md)) |
| `MIGRATE_WAIT_FOR_WRITES_SECONDS` | `30` | How long `migrate` waits for the writes already running when it takes its lock ([migrations](../migrations/04-safety.md)) |
| `SEARCH_TIMEOUT_SECONDS` | `30` | The longest a search may take in the database before it is stopped with a `504` ([searching](../search/README.md)) |

"None" is no default: the setting has to be given. Every other setting of the core (the limit on wrong passwords, the
search's limits, the merges', how often a running server looks for a migration) is in
[the reference](../../implementation_docs/settings.md).

## The add-ons' settings

Each add-on's settings are described with the add-on, and declared by it (every one is in
[the reference's table](../../implementation_docs/settings.md#every-apps-setting), and `pangloss settings` lists those
of your installed apps). Set one on the class, in the environment or in `.env`. An add-on uses its own default for a
setting that is not given, except where its page says one is needed (the calendar's span of years, Zotero's key and
libraries).

| App | Its settings | Described in |
|---|---|---|
| `pangloss_admin` | `ADMIN_JOBS_DIRECTORY` | [The admin page](../admin/README.md#set-up) |
| `pangloss_history` | `HISTORY_*` | [History](../history/README.md#settings) |
| `pangloss_review` | `REVIEW_ALLOW_SELF_REVIEW` | [Review](../review/README.md#what-happens) |
| `pangloss_dates` | `DATES_*` | [Dates](../dates/README.md#settings) |
| `pangloss_calendar` | `CALENDAR_*` | [Calendar](../calendar/README.md#set-up) |
| `pangloss_derived` | `DERIVED_USER`, `DERIVED_WORKER_IN_SERVER` | [Derived relations](../../implementation_docs/derived.md) (reference) |
| `pangloss_criteria` | `CRITERIA_MAX_CANDIDATES`, `CRITERIA_WORKER_IN_SERVER` | [Matches criteria](../../implementation_docs/matches-criteria.md) (reference) |
| `pangloss_zotero` | `ZOTERO_*` | [Zotero](../zotero/README.md#set-up) |
| `pangloss_rdf` | `RDF_*`, `ENTITY_BASE_URL` | [Exporting as RDF](../rdf/README.md#all-the-settings) |
| `pangloss_sdk_server` | `SDK_*` | [The SDK](../sdk/01-server.md#settings) |
| `pangloss_vectors` | `VECTORS_*` | [Similar items](../vectors/README.md), and [the reference](../../implementation_docs/vectors.md#the-settings) |
| `pangloss_fastrp` | `FASTRP_*` | [The reference](../../implementation_docs/fastrp.md#the-settings) |
| `pangloss_names` | `NAMES_*` | [Finding people by name](../vectors/names.md), and [the reference](../../implementation_docs/names.md#the-settings) |
| `pangloss_dates_vectors` | `DATES_VECTOR_*` | [Finding the other reports of an event](../vectors/time.md#6-the-two-settings) |
| `pangloss_reconcile` | `RECONCILE_*` | [Who an unidentified person may be](../vectors/reconcile.md#4-settings-and-panglosss-own-toolchain) |
| `pangloss_compare` | `COMPARE_*` | [The reference](../../implementation_docs/compare.md#the-settings) |
| `pangloss_network` | `NETWORK_MAX_*` | [Network graphs](../network/README.md#large-networks) |
| `pangloss_library` | `IDENTITY_CLUSTER_WARNING` | [The reference](../../implementation_docs/settings.md) |
