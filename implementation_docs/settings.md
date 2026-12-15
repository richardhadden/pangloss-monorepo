# Settings

How to set them, with the environment and `.env`, is [the guide](../guide/settings/README.md).

Defined in `pangloss_core.settings`. Create **one** `BaseSettings` subclass for your project and instantiate it before calling `initialise()`: construction stores the instance in `pangloss_core.settings.SETTINGS` (once it is valid: a construction that fails leaves the settings before), which the rest of Pangloss reads.

```python
from typing import Annotated

from pangloss_core import BaseSettings
from pangloss_memgraph import MemgraphDatabaseSettings
from pydantic import AnyHttpUrl
from pydantic_settings import NoDecode


class Settings(BaseSettings[MemgraphDatabaseSettings]):
    PROJECT_NAME: str = "My project"
    BACKEND_CORS_ORIGINS: Annotated[list[str], NoDecode] = []
    INSTALLED_APPS: list[str] = []
    STORAGE: str = "pangloss_memgraph:storage"
    DATABASE: MemgraphDatabaseSettings = MemgraphDatabaseSettings(
        DB_URL="bolt://localhost:7687",
        DB_USERNAME="...",
        DB_PASSWORD="...",
        DATABASE_NAME="memgraph",
    )
    INTERFACE_LANGUAGES: list[str] = ["en"]
    AUTHJWT_SECRET_KEY: str = "change me"
    ENTITY_BASE_URL: AnyHttpUrl = AnyHttpUrl("https://example.org/")


Settings()
```

Values can also come from environment variables or a `.env` file (`pydantic-settings`, case sensitive). An error
for a refused or missing setting names the setting and never shows a value (`hide_input_in_errors`, on
`ClientSettings` and `DatabaseSettings` and so on every project's settings): pydantic would otherwise quote what it
read, the secret key and passwords of `.env` with it. A name in `.env` that the class does not declare is left out
with a `PanglossSettingsWarning` (`pangloss_core`), which names it and never its value; given to the class directly it
is still refused (`extra_forbidden`). In the environment such a name is neither read nor warned of: the add-ons declare
no list of their settings (they read them with `getattr` and a default), so nothing tells one from any other variable.

| Setting | Type | Used by |
|---------|------|---------|
| `PROJECT_NAME` | `str` | Informational |
| `BACKEND_CORS_ORIGINS` | `list` | The origins of the frontends that may use the API from a browser, such as `http://localhost:5173`. A comma-separated string is accepted in the class, and in the environment or `.env` where the field keeps core's `NoDecode` (declared as `Annotated[list[str], NoDecode]`, as a project made by `pangloss new-project` does, or not declared again); a field declared again as a plain `list` takes only a JSON list from there. See [REST API](api.md#cors-using-the-api-from-a-frontend) |
| `INSTALLED_APPS` | `list[str]` | Packages whose `cli.py` adds commands to `pangloss`, and whose `models` are imported by `pangloss setup-database`. See [Command line](cli.md) |
| `STORAGE` | `str` | The storage backend, as `module:attribute`: `"pangloss_memgraph:storage"`, `"pangloss_neo4j:storage"`, or the SDK's `"pangloss_sdk.storage:api"`. It names a `pangloss_core.storage.Storage`, which says what the backend can do (`capabilities`) and where its parts are; `initialise()` binds the models to its `operations`. See [Command line](cli.md#what-a-database-backend-supplies) |
| `DATABASE_MODULE` | `str` | **Replaced by `STORAGE`** (2026-10-31). Still read, with a `DeprecationWarning`: the dotted path of the backend package, taken as that backend |
| `DATABASE` | `DatabaseSettings` subclass | Backend connection details |
| `INTERFACE_LANGUAGES` | `list[str]` | The languages besides the default that the translation files (`pangloss interface translations`) and typology labels (`label_<code>`) are made for. The navigation bar offers them to the reader (a flag and the name of each, when the bar is open), and the choice is kept in the browser |
| `DEFAULT_INTERFACE_LANGUAGE` | `str` (`"en"`) | The default language of those texts |
| `AUTHJWT_SECRET_KEY` | `str` | Signs the API's tokens (use 32 characters or more) |
| `AUTH_ACCESS_TOKEN_EXPIRE_MINUTES`, `AUTH_REFRESH_TOKEN_EXPIRE_DAYS` | `int` (`30`, `14`) | How long tokens last |
| `AUTH_COOKIE_SAMESITE`, `AUTH_COOKIE_SECURE` | `"lax"`, `False` | How the session cookies are set. See [REST API](api.md#authentication) |
| `MIGRATION_CHECK` | `"error"`, `"warn"` or `"off"` (`"error"`) | What the API server does as it starts, if the project has migrations and the database has not had them all, a migration was changed after it was applied, or the models are not what the migrations come to: not start, start and warn, or not look. A project with no migrations is not checked. See [Database migrations](migrations.md) |
| `MIGRATION_WATCH_SECONDS` | number (`10`) | How often a running API server looks whether the database has been migrated since it started. When it has, the server's models are no longer the database's, and every request for `/api` is a 503 that says to restart the server. `0`: it looks only before a write and after a request that failed. Not watched if `MIGRATION_CHECK` is `"off"`. See [Database migrations](migrations.md) |
| `LOG_LEVEL`, `LOG_FORMAT` | `"INFO"`, `"text"` | What is logged under `pangloss`, and whether a line is text or JSON. See [Logging](logging.md) |
| `SEARCH_TIMEOUT_SECONDS` | `float` (`30`) | The most a structured search, or a list with `q`, may take in the database; a longer one is stopped and answered with a `504` (`PanglossSearchTimeoutError`), and not tried again. `0` is no limit. See [Structured search](structured-search.md#step-5-measured) |
| `SEARCH_HIT_LIMIT` | `int` (`100000`) | The most hits the text index gives for each word of `q` in a list (with or without `deep`); more are not looked at, and the page says `truncated`. The index itself gives 1000 if not asked. A higher limit finds more, and a word that matches nearly everything takes 1 to 2.5 seconds on 640,000 nodes. See [Deep search](deep-search.md) |
| `SEARCH_TEXT_WORKER_IN_SERVER` | `bool` (`True`) | Whether the API server runs the worker that keeps what other nodes say of an entity (`Searchable(of=...)`), as a background task, when the models have any such marker. `False` for a deployment that runs it on its own (`pangloss search-text worker`). See [Search text](search-text.md), "As built: step 3" |
| `MERGE_DIRECTLY` | `"admin"`, `"any"` or `"none"` (`"admin"`) | Who may merge two entities, and undo a merge, without anyone else: admins, every logged-in user, or nobody. Everyone else proposes it, and a second, different user carries it out. A merge over `MERGE_LIMIT` is always an admin's. See [Duplicate entities](entity-identity.md), "As built: part B" |
| `IDENTITY_CLUSTER_WARNING` | `int` (`5`) | (`pangloss-library`) From more entities than this on, the cluster of an entity (those joined to it by statements that two entities are one) is said to be large, on its page and in what the API gives. A project that wants another number declares the setting. See [Duplicate entities](entity-identity.md), "As built: reading through identities" |
| `MERGE_LIMIT`, `MERGE_SECOND_PASS_SECONDS` | `int` (`1000`), `float` (the database's: Memgraph `0`, Neo4j `5`) | A merge of two entities that would write more documents and entities than the limit is made only as a large one, in batches; up to it, it is one transaction. And how long after a merge the references that writes under way left on the absorbed entity are looked for again. See [Duplicate entities](entity-identity.md) |
| `CALENDAR_FIRST_YEAR`, `CALENDAR_LAST_YEAR`, `CALENDAR_DEFAULT`, `CALENDAR_EXTEND_MARGIN_YEARS`, `CALENDAR_NARROW_DAYS`, `CALENDAR_LONG_DAYS`, `CALENDAR_FIELDS`, `CALENDAR_AUTO_EXTEND` | no default, no default, `DATES_DEFAULT_CALENDAR`, `10`, `7`, `366`, all, off | `pangloss_calendar` (optional; read from the settings if set): the span that days are made for, the calendar a view is read in, how many years beyond the span days are made when a rule or an attachment needs them, how many days a date may state to be drawn on each of them in a month, how many days a period that covers all of what a view shows must last to be counted there and read apart rather than listed with the dates of the days, the date fields looked in, and whether the views make the days they are asked for. See [Calendar](../guide/calendar/README.md) |
| `DATES_DEFAULT_CALENDAR`, `DATES_PADDING_YEARS`, `DATES_PADDING_MONTHS`, `DATES_PADDING_DAYS`, `DATES_OPEN_END_YEAR`, `DATES_EARLIEST_YEAR` | `"gregorian"`, `1`, `1`, `7`, `1600`, `1` | `pangloss_dates` (optional; read from the settings if set): the calendar of a date that does not say, what doubt adds either side of a year, a month and a day, the year an open or unknown end is taken to stop by, and the year an unknown start is taken to be no earlier than. See [Dates](../guide/dates/README.md#settings) |
| `REVIEW_ALLOW_SELF_REVIEW` | `True` | `pangloss_review` (optional): whether a user may check a document they created or last edited. See [Review](../guide/review/README.md) |
| `SLOW_QUERY_MS`, `SLOW_REQUEST_MS` | `int` (`500`, `2000`) | A database transaction, or a request, that takes longer is logged as a warning. See [Logging](logging.md) |
| `ZOTERO_API_KEY`, `ZOTERO_LIBRARIES`, `ZOTERO_WATCH`, `ZOTERO_SKIP_TYPES`, `ZOTERO_SYNC_USER`, `ZOTERO_API_URL`, `ZOTERO_STREAM_URL` | `pangloss_zotero` (optional; read from the settings if set). See [Zotero](zotero.md#commands-and-settings) |
| `ENTITY_BASE_URL` | `AnyHttpUrl` | The start of the URIs of items in an [RDF export](rdf.md); nothing else reads it |
| `LOGIN_MAX_FAILURES`, `LOGIN_FAILURE_WINDOW_SECONDS` | `int` (`10`, `300`) | Wrong passwords for a username before it is refused (`429`) for the rest of the window. 0 turns it off. Per server process. See [the API](api.md) |
| `SDK_TYPECHECK` | `"auto"`, `"required"` or `"off"` (`"auto"`) | `pangloss_sdk_server` (read from the settings if set): the stubs of the SDK are type-checked with `ty` when a build is made if `ty` is installed beside the server (and a note says if it is not); `"required"` fails the build without it; `"off"` does not look. See [the SDK](sdk.md) |

## Database settings

| Class | Package | Fields |
|-------|---------|--------|
| `MemgraphDatabaseSettings` | pangloss-memgraph | `DB_URL`, `DB_USERNAME`, `DB_PASSWORD`, `DATABASE_NAME`, all required (`"memgraph"` for the last) |
| `Neo4jDatabaseSettings` | pangloss-neo4j | `DB_URL`, `DB_USERNAME`, `DB_PASSWORD`, `DATABASE_NAME` (`"neo4j"` if not given) |

A client of the API (the SDK) has `SdkSettings` (a `ClientSettings`, in pangloss-sdk) in place of all this: `URL`;
optional `USERNAME`, `PASSWORD`, `TOKEN`, `TIMEOUT`, `MAX_CONNECTIONS`, `VERIFY_TLS`, `READ_RETRIES`; environment prefix
`PANGLOSS_`. See [the SDK](sdk.md).

The server and the command line make the database from the settings themselves (`setup.create_database(settings)`). A script that uses the models without them makes it and installs it for the process: `install(Database(settings))`, from the backend's `database` module (`pangloss_memgraph.databases.memgraph.database`). The functions of the models use the database that is installed when they are called; `using(database)` uses another for a while. `configure(settings)` makes settings that were made before the project's again, and `get_settings()` gives them, or a clear error if there are none.
