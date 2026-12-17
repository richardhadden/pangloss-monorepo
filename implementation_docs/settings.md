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
read, the secret key and passwords of `.env` with it. An installed app declares its own settings, which the project's
class need not declare ([below](#an-apps-settings) ✅). A name in `.env` that neither the class nor an installed app
declares is left out with a `PanglossSettingsWarning` (`pangloss_core`), which names it and never its value; given to
the class directly it is still refused (`extra_forbidden`). A variable of the environment that looks like a setting and
that no one declares is warned of the same way ([the rule](#what-looks-like-a-setting)).

The core's settings (`pangloss settings` lists them with every other, and [the apps' settings](#an-apps-settings) are
below):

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
| `CREATE_HEADS_LIMIT` | `int` (`100`, at least 1) | The most heads one request to `POST /api/create-heads` may make; more is a 422 at `items` that names the setting. All of them are checked and written in one transaction, held while they are. See [companion documents](companion-documents.md#several-heads-over-the-api-) |
| `MIGRATION_CHECK` | `"error"`, `"warn"` or `"off"` (`"error"`) | What the API server does as it starts, if the project has migrations and the database has not had them all, a migration was changed after it was applied, or the models are not what the migrations come to: not start, start and warn, or not look. A project with no migrations is not checked. See [Database migrations](migrations.md) |
| `MIGRATION_WATCH_SECONDS` | number (`10`) | How often a running API server looks whether the database has been migrated since it started. When it has, the server's models are no longer the database's, and every request for `/api` is a 503 that says to restart the server. `0`: it looks only before a write and after a request that failed. Not watched if `MIGRATION_CHECK` is `"off"`. See [Database migrations](migrations.md) |
| `LOG_LEVEL`, `LOG_FORMAT` | `"INFO"`, `"text"` | What is logged under `pangloss`, and whether a line is text or JSON. See [Logging](logging.md) |
| `MIGRATE_WAIT_FOR_WRITES_SECONDS` | `float` (`30`) | How long a migration or a bulk load, once it holds its lock, waits for the writes already running to end; past that it is refused, naming them, and changes nothing. `0` waits for none. See [Migrations](migrations.md) (7.3, "Writes in flight") |
| `SEARCH_TIMEOUT_SECONDS` | `float` (`30`) | The most a structured search, or a list with `q`, may take in the database; a longer one is stopped and answered with a `504` (`PanglossSearchTimeoutError`), and not tried again. `0` is no limit. See [Structured search](structured-search.md#step-5-measured) |
| `SEARCH_HIT_LIMIT` | `int` (`100000`) | The most hits the text index gives for each word of `q` in a list (with or without `deep`); more are not looked at, and the page says `truncated`. The index itself gives 1000 if not asked. A higher limit finds more, and a word that matches nearly everything takes 1 to 2.5 seconds on 640,000 nodes. See [Deep search](deep-search.md) |
| `SEARCH_TEXT_WORKER_IN_SERVER` | `bool` (`True`) | Whether the API server runs the worker that keeps what other nodes say of an entity (`Searchable(of=...)`), as a background task, when the models have any such marker. `False` for a deployment that runs it on its own (`pangloss search-text worker`). See [Search text](search-text.md), "As built: step 3" |
| `MERGE_DIRECTLY` | `"admin"`, `"any"` or `"none"` (`"admin"`) | Who may merge two entities, and undo a merge, without anyone else: admins, every logged-in user, or nobody. Everyone else proposes it, and a second, different user carries it out. A merge over `MERGE_LIMIT` is always an admin's. See [Duplicate entities](entity-identity.md), "As built: part B" |
| `MERGE_LIMIT`, `MERGE_SECOND_PASS_SECONDS` | `int` (`1000`), `float` (the database's: Memgraph `0`, Neo4j `5`) | A merge of two entities that would write more documents and entities than the limit is made only as a large one, in batches; up to it, it is one transaction. And how long after a merge the references that writes under way left on the absorbed entity are looked for again. See [Duplicate entities](entity-identity.md) |
| `SLOW_QUERY_MS`, `SLOW_REQUEST_MS` | `int` (`500`, `2000`) | A database transaction, or a request, that takes longer is logged as a warning. See [Logging](logging.md) |
| `ENTITY_BASE_URL` | `AnyHttpUrl` | The start of the URIs of items in an [RDF export](rdf.md); nothing else reads it |
| `LOGIN_MAX_FAILURES`, `LOGIN_FAILURE_WINDOW_SECONDS` | `int` (`10`, `300`) | Wrong passwords for a username before it is refused (`429`) for the rest of the window. 0 turns it off. Per server process. See [the API](api.md) |

## An app's settings

✅ Built (`pangloss_core.app_settings`). An app lists its settings once, in its `settings.py`: each a `Setting` at the
module's top level, with its name, type, default and a line of description, and `secret=True` if it is or may hold
a secret ([below](#secret-settings)). Its code reads one with `get`, which gives the project's value or else the
declared default; no default is written a second time where a setting is read. Code that reads a setting of the
core's where there may be no settings (or a stand-in) does the same with `core_setting(name, settings)`, or takes the
core's default with `core_default(name)` (`pangloss_core.settings`), not `getattr(settings, name, default)`.

```python
# pangloss_network/settings.py
from pangloss_core import Setting

MAX_NODES = Setting("NETWORK_MAX_NODES", int, 1000, "The most nodes of a graph, the ego among them")

# anywhere in the app
limit = MAX_NODES.get()            # the project's settings
limit = MAX_NODES.get(settings)    # the settings given (a test's stand-in, a `SimpleNamespace`, will do)
```

- **Collected from the installed apps.** The declarations of an app are the `Setting`s at the top level of
  `<app>.settings` that were made in the app's own package (one it imports from another app is that app's). An app
  that is not installed, or not importable, or has no `settings.py`, declares nothing; an error inside a `settings.py`
  that is there is not hidden. A project's settings (`BaseSettings`, `reads_app_settings`) collect them once, when
  first needed: at the start of `initialise()` (`ModelRegistry.finalise`, `check_declared_settings`), or at the first
  read of a setting no field of the class has (`ClientSettings.__getattr__`), or by `declared_settings()`. Not as the
  settings are made: the apps' packages are imported then (Zotero's declares its models), and the settings module
  is imported before them. A client's settings (`ClientSettings` alone, the SDK's) read no app's declarations: the
  server's values of what the models need are given to it (`MODEL_SETTINGS`); its own checks are made as it is made.
- **Read as a field is.** A declared setting that the project's class does not declare is read from the environment
  and then from `.env`, by pydantic-settings, as a field of the class would be (a list or a map is JSON, the class's
  `case_sensitive` and `env_prefix` apply), and is then an attribute of the settings (`settings.NETWORK_MAX_NODES`),
  its default if neither gives it. One the class declares is read as the class says, and its value is checked
  against the declared type. Read once: a change of the environment after that is not seen.
- **Fail early, never show the value.** A value of the wrong type is a `PanglossSettingsError` (a
  `PanglossInitialisationError` from `initialise()`) that names the setting, its app, the type and the kind of fault
  (`int_parsing`), never the value. Every one refused is in the one error, a line each (`3 settings are refused
  (their values are not shown):`, then `- NAME (a setting of APP) is TYPE, ...`), the class's own and those of the
  environment and `.env` alike; its `refused` lists them as (name, app, type). So is a name two installed apps declare
  differently (naming both), a name of the core's (`BaseSettings`) declared by an app, and a declaration whose default
  is not of its own type. Two apps may declare one name alike (the same type, default and `secret`). The app's own
  checks of range and meaning (a whole number of 1 or more, a profile that exists) stay its own, at `initialise()`,
  and may quote the value they refuse (QUESTIONS.md 16), by `Setting.quote(value)`, which shows no secret's.
- **What no one reads is warned of.** `PanglossSettingsWarning` names the setting and never its value: a name in
  `.env` that neither the class nor an installed app declares (with "Did you mean ...?" when a declared name is
  close), and a variable of the environment that looks like a setting. Each is said once, when the declarations are
  read, and kept (`declared_settings().warned`) for `pangloss check`.
- **`pangloss check`** reports the same: an error for a refused setting, a warning for each name nothing reads.
  **`pangloss settings`** lists every setting of the project (the core's, the database's, each installed app's, the
  project's own) with its type, the default the core or the app declares, the app, `secret` for a secret one, and its
  description, and no value of the project's (a project's own setting shows no default, as its default is the
  project's value; a secret's default is shown only if it is `None` or there is none); `--json` (with `"secret"`),
  `--markdown`. The descriptions of the core's settings are their `Field(description=...)`.

### Secret settings

✅ Built (QUESTIONS.md 16). A setting that is, or may hold, a secret is marked: an app's by `Setting(...,
secret=True)`, a class's fields by naming them in its `secret_settings` (a `ClassVar`, gathered from every class above,
so a field a project's class declares again stays secret) or by a pydantic secret type (`SecretStr`, the SDK's). The
value is read as it is given: nothing is made a `SecretStr` that was a `str`. Marked secret now: `AUTHJWT_SECRET_KEY`
(the core), `DB_URL` and `DB_PASSWORD` (both backends' database settings; the address may carry a user and password),
`ZOTERO_API_KEY` (`pangloss_zotero`), and the SDK's `PASSWORD` and `TOKEN` (`SecretStr`). A field of a project's own
whose name is of a secret's form (below) is taken as secret, marked or not.

- **Never shown.** No error, warning or `repr` of the settings machinery shows the value of a secret setting, or of a
  name `.env` gives that no one declares: the `repr` of the settings and of a database's settings shows `(a secret,
  not shown)` in its place (`secret_fields`), a `Setting`'s shows no default, `declared_settings()`'s no values, and an
  app's check of range shows a value only by `Setting.quote`.
- **Whatever an app's check writes.** What a hook of `initialise()` (`ModelRegistry.before_finalise`,
  `after_finalise`: the apps' checks) raises is looked at, with what it was raised from or while: if any of it shows
  one of those values (`secret_values`, `secret_pattern`: one of 8 characters or more wherever it is; a shorter one,
  which would be found inside ordinary words, "test" in "tests/", only where it stands: as a whole token, with no
  letter, digit or `_` against it, quoted (its `repr`, or in double quotes), or after its setting's name,
  `NAME=value`, `NAME: value`, `NAME is value`; so a short secret that is an ordinary word is hidden where that word
  stands alone), it is
  raised again as a `PanglossInitialisationError` with each value replaced by `<NAME: (a secret, not shown)>`, from
  nothing (`told_without_secrets`, `model_registry.running_an_apps_check`). So `pangloss check` and the server's start
  show none either. An accessor an app calls later (in a request) is not wrapped: it is to use `quote`; but see the
  next point.
- **Nor what a request or a log line says** ✅ (2026-12-17). Whatever raises while a request is answered, and however
  its message was written, the answer of an error (a status of 400 or more: an exception handler's `detail`, a
  route's `HTTPException`, a 500, an app's middleware) is passed through `pangloss_api.errors.HideSecrets`, the
  outermost middleware, which hides each value of `secret_values` by the same rule (`hide_current_secrets`; JSON
  string by string, an answer `GZipMiddleware` compressed read and compressed again; an answer below 400 is not
  held or read). Every line the `pangloss` loggers write, its traceback too, is hidden the same way in
  `pangloss_core.logs.redact` (about 18 µs a line, measured 2026-12-17 on the core's own settings). A value under 8
  characters is hidden as everywhere else: only where it stands as a word of its own, quoted, or after its
  setting's name, so that a short secret does not eat ordinary words (inside another word, "aq7xb", it is left).
  Not covered: what uvicorn itself logs (an error in an app's middleware outside the API's own, which uvicorn's
  loggers write) and a client's own logs.
- **An answer below 400 is not read, on purpose** (decided 2026-12-17). It is what a route chose to give, made from
  the data and the models and not from an exception's text, and holding and reading each one would cost every
  request, large reads and the RDF of a whole class most; that no route gives a secret is tested instead, by
  `test_secret_settings.py`, which looks for every secret's value in the OpenAPI document (`pangloss openapi`) and in
  the answer of the one route that gives settings, `GET /api/calendar/settings` (the calendar's default and span;
  no other route gives a setting, and a new path that names settings fails the test until it is listed there).
- **A name of a secret's form is marked.** `LOOKS_SECRET` (`*_KEY`, `*_SECRET*`, `*_PASSWORD*`, `*_TOKEN*`,
  `PASSWORD`, `TOKEN`) is no rule of the settings, but the framework's test
  (`packages/pangloss-cli/tests/test_secret_settings.py`) fails for a setting of the core, a database, the client or a
  framework app of such a name that is not marked secret, unless it is listed there as none, with the reason
  (`AUTH_ACCESS_TOKEN_EXPIRE_MINUTES`, `AUTH_REFRESH_TOKEN_EXPIRE_DAYS`: numbers). The same test sets each secret to a
  made-up value of the right type and of the wrong one and looks for it in everything said: the settings' checks, the
  apps' accessors (the functions of their `settings`, `config` and `checks` modules that take the settings), `repr`s,
  `pangloss check` (with an app whose check quotes secrets), `pangloss settings` in each form, warnings and logs.

### What looks like a setting

The settings have no prefix (`LOG_LEVEL`, not `PANGLOSS_LOG_LEVEL`) and no rule for their names, so a variable of the
environment is taken for a setting only where a declared one says so. The declared names are the fields of the
project's class (the core's among them), those of its database settings, and those of the installed apps. A variable
that is none of them looks like a setting when:

- its name begins as a declared name does, up to the first underscore: its *family* (`VECTORS_PROFILE` when
  `VECTORS_PROFILES` is declared; `LOG_LEVELS` beside `LOG_LEVEL`); or
- it is `PANGLOSS_` and then a declared name (`PANGLOSS_LOG_LEVEL`): someone's guess that settings have a prefix.

So `PATH`, `HOME`, `PYTHONPATH`, `UV_*` and any name with no underscore never warn, nor do the variables the tools and
the tests set (`PANGLOSS_SETTINGS`, `PANGLOSS_TEST_*`, `PANGLOSS_URL`, `PANGLOSS_API_URL`, `PANGLOSS_*_POLL_MS`, ...),
as no declared name is what follows their `PANGLOSS_`. An app that is not installed declares nothing, so its family is
unknown: `ZOTERO_API_KEY` in the environment of a project without `pangloss_zotero` passes without a word. A class with
an `env_prefix` (the SDK's `PANGLOSS_`) reads only variables with it, so only those are looked at, by what follows the
prefix. The core's own families are wide (`DATABASE_`, `DB_`, `LOG_`, `AUTH_`, `SEARCH_`, `MERGE_`, ...): a
`DATABASE_URL` or `DB_HOST` meant for something else is warned of (a warning, not an error), with the nearest declared
name.

### Every app's setting

Made from the declarations of the framework's apps by `packages/pangloss-testing/tests/test_settings_table.py`, which
fails when it differs (run it as a script to write it again). Each app's page says more of its own.

<!-- every app's setting: made by packages/pangloss-testing/tests/test_settings_table.py -->
| Setting | Type | Default | App | Secret | What it is |
|---|---|---|---|---|---|
| `ADMIN_JOBS_DIRECTORY` | `str \| Path \| None` | `'.pangloss/admin-jobs'` | `pangloss_admin` |  | Where the jobs started from /admin keep their state and logs (relative to where the server was started) |
| `CALENDAR_DEFAULT` | `Calendar \| None` | `None` | `pangloss_calendar` |  | The calendar a view is read in; None: DATES_DEFAULT_CALENDAR |
| `CALENDAR_FIRST_YEAR` | `int \| None` | `None` | `pangloss_calendar` |  | The first year of the span days are made for; no default (`seed` refuses to run without it) |
| `CALENDAR_LAST_YEAR` | `int \| None` | `None` | `pangloss_calendar` |  | The last year of the span days are made for; no default |
| `CALENDAR_AUTO_EXTEND` | `bool` | `False` | `pangloss_calendar` |  | Whether the views make the days outside the span when one is asked for |
| `CALENDAR_NARROW_DAYS` | `int` | `7` | `pangloss_calendar` |  | How many days a date may state to be drawn on each of them in a month |
| `CALENDAR_LONG_DAYS` | `int` | `366` | `pangloss_calendar` |  | A period of this many days or more that covers all of what a view shows is counted there and read apart, not listed with the dates of the days |
| `CALENDAR_EXTEND_MARGIN_YEARS` | `int` | `10` | `pangloss_calendar` |  | How far beyond the span the calendar makes days when something is attached or linked there (0: none) |
| `CALENDAR_FIELDS` | `list[str] \| None` | `None` | `pangloss_calendar` |  | The date fields the days list, as "Class.field" (a class's subclasses too); None: every date field |
| `COMPARE_MOST_PAIRS` | `int` | `200` | `pangloss_compare` |  | The most pairs by rule a statement is given |
| `COMPARE_LEARN_FROM` | `int` | `100` | `pangloss_compare` |  | The fewest judgements a fitted model is made of for it to be used |
| `COMPARE_LEARN_MARGIN` | `float` | `1.0` | `pangloss_compare` |  | How far a fitted model may be worse than the hand-set score on held-out judgements and still be used, for chance |
| `COMPARE_PROFILE` | `str \| None` | `None` | `pangloss_compare` |  | The profile of pangloss-vectors near entities are found by; None: reconciliation's, if installed |
| `COMPARE_NEAR_K` | `int` | `5` | `pangloss_compare` |  | How many near entities each identifying entity of a statement is given |
| `COMPARE_NEAR` | `float` | `0.6` | `pangloss_compare` |  | The least score of a near entity (0 to 1) |
| `CRITERIA_MAX_CANDIDATES` | `int` | `50` | `pangloss_criteria` |  | How many candidates of a description are linked as its target |
| `CRITERIA_WORKER_IN_SERVER` | `bool` | `True` | `pangloss_criteria` |  | Whether the API server runs the worker that finds the candidates; False to run it on its own |
| `DATES_DEFAULT_CALENDAR` | `Calendar` | `'gregorian'` | `pangloss_dates` |  | The calendar of a date that does not say: "gregorian" or "julian" |
| `DATES_PADDING_YEARS` | `int` | `1` | `pangloss_dates` |  | The years doubt adds either side of an approximate year |
| `DATES_PADDING_MONTHS` | `int` | `1` | `pangloss_dates` |  | The months doubt adds either side of an approximate month |
| `DATES_PADDING_DAYS` | `int` | `7` | `pangloss_dates` |  | The days doubt adds either side of an approximate day |
| `DATES_OPEN_END_YEAR` | `int` | `1600` | `pangloss_dates` |  | A period or an order with no end, or an end not known, is taken to stop by the end of this year |
| `DATES_EARLIEST_YEAR` | `int` | `1` | `pangloss_dates` |  | A start that is not known is taken to be no earlier than the start of this year |
| `DATES_VECTOR_DIMENSION` | `int` | `128` | `pangloss_dates_vectors` |  | The length of the time part's vectors, the places of the ring the years go round, from 8 to 2048 |
| `DATES_VECTOR_WIDTH` | `float` | `2` | `pangloss_dates_vectors` |  | The years between two places of the time part's ring, and the spread of a date's bump, above 0 and at most 100 |
| `DERIVED_USER` | `str` | `'derived'` | `pangloss_derived` |  | The username the worker writes derived documents as (an empty one is the default) |
| `DERIVED_WORKER_IN_SERVER` | `bool` | `True` | `pangloss_derived` |  | Whether the API server runs the worker that derives; False to run it on its own |
| `FASTRP_STEPS` | `list[float]` | `[0.0, 1.0, 1.0]` | `pangloss_fastrp` |  | The weight of each step of FastRP in the vector, the first step first: 1 to 8 numbers of 0 or more |
| `FASTRP_DIMENSION` | `int` | `128` | `pangloss_fastrp` |  | The length of the graph part's vectors, from 8 to 2048 |
| `FASTRP_REFRESH_CAP` | `int` | `50000` | `pangloss_fastrp` |  | The most nodes a refresh after a write reads around what changed; past it, approximate vectors |
| `FASTRP_DEGREE_WEIGHTS` | `dict[str, float] \| None` | `{'impossible': 0.0, 'unlikely': 0.2, 'possible': 0.4, 'likely': 0.6, 'expected': 0.8, 'none': 0.5}` | `pangloss_fastrp` |  | Of the actual network, the weight at which a document that leans for joins, by its degree, and 'none' |
| `FASTRP_LIVENESS_WEIGHTS` | `dict[str, float] \| None` | `{'impossible': 0.0, 'unlikely': 0.25, 'possible': 0.5, 'likely': 0.75, 'expected': 1.0}` | `pangloss_fastrp` |  | Of the graph part, the weight at which a denied statement a person has judged joins, by the judged step |
| `HISTORY_DB_PATH` | `str \| Path` | `'.pangloss/history.sqlite3'` | `pangloss_history` |  | The SQLite file every version is kept in (relative to the directory the server or command runs in) |
| `HISTORY_EXCLUDE` | `list[str]` | `[]` | `pangloss_history` |  | The classes whose versions are not kept |
| `HISTORY_QUEUE_SIZE` | `int` | `1000` | `pangloss_history` |  | The most versions waiting to be written to the store |
| `HISTORY_BATCH_SIZE` | `int` | `100` | `pangloss_history` |  | The most versions written to the store at once |
| `HISTORY_BATCH_MS` | `int` | `50` | `pangloss_history` |  | How many milliseconds the recorder waits for more versions before it writes a batch |
| `IDENTITY_CLUSTER_WARNING` | `int` | `5` | `pangloss_library` |  | From more entities than this on, the cluster of an entity (joined by claims that two are one) is said to be large |
| `NAMES_DIMENSION` | `int` | `256` | `pangloss_names` |  | The length of the name part's vectors, from 8 to 2048 |
| `NAMES_VARIANTS` | `str \| Path \| None` | `None` | `pangloss_names` |  | A CSV file of name variants (a canonical form and its variants on each line), absolute or from the settings module's directory |
| `NETWORK_MAX_NEIGHBOURS` | `int` | `100` | `pangloss_network` |  | The most nodes of the first hop of an ego network; past it the heaviest are kept |
| `NETWORK_MAX_NODES` | `int` | `1000` | `pangloss_network` |  | The most nodes of a graph, the ego among them |
| `NETWORK_MAX_EDGES` | `int` | `5000` | `pangloss_network` |  | The most edges of a graph |
| `RDF_HTML_URL` | `AnyUrl \| None` | `None` | `pangloss_rdf` |  | Where a browser asking for an item's URI is sent (the interface); None: it is given the RDF |
| `RDF_ONTOLOGY_URL` | `AnyUrl \| None` | `None` | `pangloss_rdf` |  | Where the project's classes and properties are; None: `ontology/` under ENTITY_BASE_URL |
| `RDF_CORE_URL` | `AnyUrl \| None` | `None` | `pangloss_rdf` |  | Where the structural terms (Edge, inSpace...) are, if shared with other projects; None: the project's own, beside its ontology |
| `RDF_PREFIX` | `str \| None` | `None` | `pangloss_rdf` |  | The prefix of the project's ontology; None: made from PROJECT_NAME |
| `RDF_CORE_PREFIX` | `str` | `'core'` | `pangloss_rdf` |  | The prefix of the structural terms |
| `RDF_LICENSE` | `AnyUrl \| None` | `None` | `pangloss_rdf` |  | The licence of the data, said of the dataset |
| `RDF_DUMP_URL` | `AnyUrl \| None` | `None` | `pangloss_rdf` |  | Where a dump of every item can be downloaded, said of the dataset |
| `RDF_EXPOSE_USERS` | `bool` | `True` | `pangloss_rdf` |  | Whether usernames are in the provenance of an item |
| `RDF_REFERENCED_BY_LIMIT` | `int` | `1000` | `pangloss_rdf` |  | The most `core:referencedBy` of an entity, for each incoming field (no more than 500 are read of each) |
| `RECONCILE_PROFILE` | `str \| None` | `None` | `pangloss_reconcile` |  | The profile of pangloss-vectors candidates are found and scored by; None: the one that weighs the most parts that can say what an unknown would be |
| `RECONCILE_FETCH` | `int` | `50` | `pangloss_reconcile` |  | How many candidates each part is asked for (1 to 1,000) |
| `RECONCILE_MOST_UNKNOWNS` | `int` | `20` | `pangloss_reconcile` |  | The most unknowns a document asked about may have; one with more is refused |
| `RECONCILE_REASONS` | `int` | `5` | `pangloss_reconcile` |  | The most entities a candidate is said to share with what is asked about (0: none asked) |
| `RECONCILE_WEIGHTS` | `dict[str, float] \| None` | `{}` | `pangloss_reconcile` |  | The weight of each part (and of `shared`, 1.5 unless given) in a candidate's score, over the profile's |
| `RECONCILE_LEAST_SCORE` | `float` | `0.15` | `pangloss_reconcile` |  | The least score of a candidate either route gives (0 to 1) |
| `RECONCILE_KEEP_DECISIONS` | `bool` | `True` | `pangloss_reconcile` |  | Whether what the stored route offers, and what is chosen of it, is kept as an example |
| `RECONCILE_SHOWN_FOR` | `float` | `30` | `pangloss_reconcile` |  | In minutes, how long what was offered is an example of a decision made of it |
| `RECONCILE_LEARN_FROM` | `int` | `100` | `pangloss_reconcile` |  | The fewest decisions a fit is made of for it to be put in use |
| `RECONCILE_LEARN_FROM_SUGGESTIONS` | `bool` | `True` | `pangloss_reconcile` |  | Whether a fit learns from the examples a person's confirmation of a worker's suggestion made |
| `RECONCILE_NEW_ABOVE` | `float` | `0.5` | `pangloss_reconcile` |  | The likelihood above which the stored route says the one meant is probably none of those offered |
| `RECONCILE_SUGGEST_ABOVE` | `float` | `0.6` | `pangloss_reconcile` |  | The least score of the best candidate for a suggestion to be made (0 to 1) |
| `RECONCILE_SUGGEST_MOST` | `int` | `3` | `pangloss_reconcile` |  | The most alternatives a suggestion has (1 to 10) |
| `RECONCILE_SUGGEST_WITHIN` | `float` | `0.7` | `pangloss_reconcile` |  | The least share of the best candidate's score that another suggested with it scores (0 to 1) |
| `RECONCILE_SUGGEST_ON_SAVE` | `bool` | `False` | `pangloss_reconcile` |  | Whether a save that says nothing of it leaves its document for the worker that suggests |
| `RECONCILE_SUGGEST_AS` | `str` | `'IdentificationByToolchainFromText'` | `pangloss_reconcile` |  | The name of the class the worker writes in a stand-in's place |
| `RECONCILE_TOOLCHAIN` | `str` | `'pangloss-reconcile'` | `pangloss_reconcile` |  | The username the worker writes as, a user of kind toolchain |
| `RECONCILE_WORKER_IN_SERVER` | `bool` | `True` | `pangloss_reconcile` |  | Whether the server runs the worker that suggests; False to run it apart (`pangloss reconcile worker`) |
| `RECONCILE_SUGGEST_WITH` | `str \| None` | `None` | `pangloss_reconcile` |  | A project's judge of the worker's suggestions, as 'package.module:function'; None: no judge |
| `RECONCILE_SUGGEST_TIMEOUT` | `float` | `60` | `pangloss_reconcile` |  | In seconds, how long a project's judge is given for one stand-in |
| `REVIEW_ALLOW_SELF_REVIEW` | `bool` | `True` | `pangloss_review` |  | Whether a user may check a document they created or last edited |
| `SDK_ACCESS` | `str` | `'admin'` | `pangloss_sdk_server` |  | Who may download the SDK: "admin" (administrators), "user" (any logged-in user) or "public" (anyone) |
| `SDK_BUILD` | `str` | `'start'` | `pangloss_sdk_server` |  | When the SDK is built: "start" (as the server starts, if the models changed) or "off" (by `pangloss sdk build`) |
| `SDK_APPS` | `list[str] \| None` | `None` | `pangloss_sdk_server` |  | The apps that ship; None: every installed app that is not a framework package and declares models |
| `SDK_EXCLUDE_APPS` | `list[str]` | `[]` | `pangloss_sdk_server` |  | Apps left out of the SDK |
| `SDK_NAME` | `str \| None` | `None` | `pangloss_sdk_server` |  | The distribution name of the SDK; None: "<PROJECT_NAME>-sdk" |
| `SDK_REQUIREMENT` | `str \| None` | `None` | `pangloss_sdk_server` |  | What the SDK requires of the client library; None: "pangloss-sdk==<this version>" |
| `SDK_EXTRA_REQUIREMENTS` | `list[str]` | `[]` | `pangloss_sdk_server` |  | More requirements of the SDK |
| `SDK_OUTPUT` | `str \| Path` | `'.pangloss/sdk'` | `pangloss_sdk_server` |  | Where the SDK is built (and its bare git repository kept); relative to the project's directory |
| `SDK_TYPECHECK` | `str` | `'auto'` | `pangloss_sdk_server` |  | Whether the stubs are type-checked with `ty` when a build is made: "auto" (if `ty` is installed), "required" or "off" |
| `SDK_STALE_WRITES` | `str` | `'refuse'` | `pangloss_sdk_server` |  | A write from a client whose models are older than the server's: "refuse" (409) or "warn" (let through) |
| `SDK_ROOT` | `str \| Path \| None` | `None` | `pangloss_sdk_server` |  | The project's directory; None: found from the working directory (`[tool.pangloss]` in pyproject.toml) |
| `VECTORS_PROFILES` | `dict[str, dict[str, float]] \| None` | `None` | `pangloss_vectors` |  | A weight for each part, by profile; without it, 'default' is every registered part at its own weight |
| `VECTORS_OVERFETCH` | `int` | `4` | `pangloss_vectors` |  | How many times the hits it wants a search asks the vector index for |
| `VECTORS_EXACT_UP_TO` | `int` | `20000` | `pangloss_vectors` |  | A search of a profile with at most this many vectors is an exact scan, not the vector index (0: always the index) |
| `VECTORS_GRAPH_SEES` | `Literal['everyone', 'logged_in']` | `'everyone'` | `pangloss_vectors` |  | What the graph the vectors are computed from holds: what everyone may see, or all that is not deleted |
| `VECTORS_MIGRATIONS_APP` | `str \| None` | `None` | `pangloss_vectors` |  | The installed app whose migrations make the vector indexes of the profiles (None: the project's app with the most classes) |
| `VECTORS_CLASS_DECAY` | `float` | `0.5` | `pangloss_vectors` |  | How much of a class the class part gives each class above it, from 0 to 1 |
| `VECTORS_WORKER_IN_SERVER` | `bool` | `True` | `pangloss_vectors` |  | Whether the worker that keeps the vectors current runs in the server (False: `pangloss vectors worker`) |
| `VECTORS_REBUILD_AFTER` | `int \| None` | `None` | `pangloss_vectors` |  | How many stale vectors of a part make the worker start its rebuild (None: a rebuild is started by hand) |
| `VECTORS_EXCLUDE` | `list[str] \| None` | `None` | `pangloss_vectors` |  | Classes, by name, whose items (and those of the classes below them) have no vectors |
| `VECTORS_INCLUDE` | `list[str] \| None` | `None` | `pangloss_vectors` |  | The documents that stand in for an entity, by class, that have vectors all the same |
| `VECTORS_ENTITIES_LISTED_FROM` | `float \| None` | `0.95` | `pangloss_vectors` |  | The least similarity at which 'Similar' on an entity's page lists an item (None: no section there) |
| `ZOTERO_API_KEY` | `str \| None` | `None` | `pangloss_zotero` | secret | An API key of Zotero (https://www.zotero.org/settings/keys), secret: in `.env` or the environment |
| `ZOTERO_LIBRARIES` | `list[str]` | `[]` | `pangloss_zotero` |  | The libraries to keep, as "users/N" or "groups/N" |
| `ZOTERO_WATCH` | `bool` | `True` | `pangloss_zotero` |  | Whether the server watches Zotero for changes (when there is a key and a library) |
| `ZOTERO_SKIP_TYPES` | `list[str]` | `['attachment', 'note', 'annotation']` | `pangloss_zotero` |  | The types of Zotero item that are not kept |
| `ZOTERO_SYNC_USER` | `str` | `'zotero_sync'` | `pangloss_zotero` |  | The user a sync writes as |
| `ZOTERO_API_URL` | `str` | `'https://api.zotero.org'` | `pangloss_zotero` |  | The address of Zotero's API |
| `ZOTERO_STREAM_URL` | `str` | `'wss://stream.zotero.org'` | `pangloss_zotero` |  | The address of Zotero's stream of changes |
<!-- end of every app's setting -->

## Database settings

| Class | Package | Fields |
|-------|---------|--------|
| `MemgraphDatabaseSettings` | pangloss-memgraph | `DB_URL`, `DB_USERNAME`, `DB_PASSWORD`, `DATABASE_NAME`, all required (`"memgraph"` for the last) |
| `Neo4jDatabaseSettings` | pangloss-neo4j | `DB_URL`, `DB_USERNAME`, `DB_PASSWORD`, `DATABASE_NAME` (`"neo4j"` if not given) |

A client of the API (the SDK) has `SdkSettings` (a `ClientSettings`, in pangloss-sdk) in place of all this: `URL`;
optional `USERNAME`, `PASSWORD`, `TOKEN`, `TIMEOUT`, `MAX_CONNECTIONS`, `VERIFY_TLS`, `READ_RETRIES`; environment prefix
`PANGLOSS_`. See [the SDK](sdk.md).

The server and the command line make the database from the settings themselves (`setup.create_database(settings)`). A script that uses the models without them makes it and installs it for the process: `install(Database(settings))`, from the backend's `database` module (`pangloss_memgraph.databases.memgraph.database`). The functions of the models use the database that is installed when they are called; `using(database)` uses another for a while. `configure(settings)` makes settings that were made before the project's again, and `get_settings()` gives them, or a clear error if there are none.
