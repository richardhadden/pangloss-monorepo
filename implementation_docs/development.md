# Development

## Setup

Requires Python 3.15 (`.python-version`; the models use `lazy import`, PEP 810) and [uv](https://docs.astral.sh/uv/).

```sh
uv sync            # installs all workspace packages into .venv
```

`pangloss-models` contains its own copy of `pydantic-meta-kit` (`pangloss_models.meta_kit`, with its tests in `tests/meta_kit`); the separate clone in `packages/pydantic-meta-kit` is no longer used.

## Tests

```sh
./run_tests.sh     # the whole suite: its header says what each run is
```

**A database for each worker** (2026-11-12). The tests that use the test database are marked `database`
(`pangloss_testing.live.mark_database_tests`, and the backend packages' own conftests). Run as usual (`uv run pytest -n
auto`), they share the one database and are put in one xdist group, `db`, so they run one after the other on one
worker. With `PANGLOSS_TEST_DATABASE_PER_WORKER=1` each xdist worker has a database of its own: `gw0` the usual one
(Memgraph 7687, Neo4j 7693), `gwN` the one on 7710 + N (Memgraph) or 7740 + N (Neo4j), started in Docker if it is not
there and stopped at the end (`pangloss_testing.backends`); the two ranges (7711-7729, 7741-7759) are apart, a run of
more than 20 workers is refused (`MOST_SHARDS`), and a port held by a container of the other backend, or on a shard's
port by anything but the container the harness starts there, is an error that names it (`check_port`); the tests are grouped by module instead (a module that
shares something else names its group: the bulk load tests share the Memgraph on 7691, `DATABASE_GROUP`).
`run_tests.sh` runs `-m database` that way on four workers (Memgraph) and two (Neo4j), beside `-m "not database"` on
every core. The browser tests run the same way on four workers, each with its own e2e project and servers
(`e2e/README.md`): 8:08 one after the other, 2:36 on four. Measured on an 18-core Mac whose Docker has 8 CPUs: the Memgraph tests that use the database took 175 s
one after the other and 58 s on four databases (six were no faster: Docker's CPUs are the limit); the Neo4j runs went
from 163 s to 83 s on two. Docker's memory is the other limit (a Memgraph is about 0.8 GB, a Neo4j 1 to 3 GB), so the
Memgraph and Neo4j shards are not run at the same time. A run that was killed can leave its containers:
`docker rm -f $(docker ps -q --filter name=pangloss-test-)`.

**Models built once for the tests that share them** (2026-12-03, `pangloss_testing.kept_models`). Every test starts
from an empty `ModelRegistry`, and most declare and initialise their models: measured with a plugin that timed each
`initialise()`, it took 1,014 s of the 1,647 s of the tests without a database and 1,219 s of the 2,115 s of those with
one, four fifths of it on models the same file had already built (one of `similar_models.declare`'s worlds takes about
three seconds alone, up to fourteen on a busy machine; the live tests that make an application built theirs twice,
the second time in `create_app()`). A test marked `kept_models` (a module may be marked as a whole) asks for its models
with `kept(build, *args)`, built only when the registry is not still what the last `kept` left (the same classes and
settings object, nothing declared, reset or initialised since); an `initialise()` of them, unchanged, is not done
again during the test; the marked tests of a module are kept on one xdist worker (the root `conftest.py`). The
module's docstring says what a marked test must not do (change the models, or monkeypatch a setting that
`initialise()` reads: the settings object is compared, not its content). About 40 files are marked; after:
`initialise()` 534 s and 481 s, the run without a database 1:48 → 1:25, the one with a database on four workers 9:08
→ 5:52, the same 7,769 tests. What is left is mostly tests that each build a world of their own
(`test_derived_documents.py` declares its classes inside each test).

**What the operations cost** (`conformance/test_query_costs.py`, both backends, 2026-11-12): the transactions and
statements of each common read and write, against a budget of what they take now (every read is one transaction of one
or two statements; a create seven statements, an update ten, eleven on Neo4j, a delete five, whatever the size of the
document), and the work (`PROFILE`: rows touched) of each read with the item alone and among 600 other items, which
must not grow by more than 60 rows (a scan of one kind of them is 200). They are exact counts, not times, so they do not depend on how busy the machine
is. The plans are made again before each measure (`db.prepareForReplanning()`, `ANALYZE GRAPH`), and on Memgraph also
measured with the plans made when the item was alone, which it keeps: on a new Neo4j database, plans made before its
index statistics are sampled scanned (the list's head lookup, the start of the incoming query), and that is not what
the queries do once they are. A read changed to scan instead of starting from an index fails (measured: 210 rows of
work become 810 on Memgraph, 249 become 1,448 on Neo4j).

**No warnings** (2026-11-12). Every run ends without a warning, and a new one is something to fix, not to filter.
pytest hides `ResourceWarning`s (a driver, file, pipe or connection left open) unless asked:
`uv run pytest -W default::ResourceWarning` shows them, and all the runs of `run_tests.sh` and e2e were clean with it.
The one filter, in `pyproject.toml`, is for rdflib 7.6's deprecations of itself: its own TriG, N-Quads and JSON-LD
code calls what it has deprecated (`pangloss_rdf` does not).

- `pangloss-models/tests`: model-initialisation tests. They need no database: the fixtures use the SDK's `pangloss_sdk.storage:api` as `STORAGE`.
- `pangloss-memgraph/tests`: integration tests. They need Docker or a Memgraph instance on `bolt://localhost:7687` (user/password `test`/`test`). If none is found, the fixture starts a `memgraph/memgraph-mage:3.15.0` container (with `--experimental-enabled=commit-lock-narrowing`), runs `initialise_database` (indexes, constraints, the `label_text` text index) and creates a `PGUser` for the default username, and clears the data after tests that request `clear_database`. The wipe (`pangloss_testing.live.clear`) is given 120 s: held up longer by another transaction, it fails with `DatabaseNotCleared`, naming the transactions running then (`SHOW TRANSACTIONS`), rather than waiting for ever; and what an async test leaves running on its event loop is cancelled when it ends, with a warning naming it (`live.end_tasks_left`: on Neo4j a writer left by a `gather` whose sibling raised held its locks, and the next wipe waited for ever, 2026-12-17). Tests run in the `db` xdist group so that they run serially (or each worker on its own database: above). **The tests empty that database.** As a guard, a run stops (exit code 3) if the database has more than 20,000 nodes, more than a test run ever leaves: it looks like a project's data (`pangloss_testing.live.refuse_to_empty_real_data`). `PANGLOSS_TEST_WIPE=1` goes ahead. A small project database on the same port is not told from test data, so give a project its own port.
  - `test_create.py`: writing; `test_update.py`: updating; `test_read.py`, `test_read_entity.py` and `test_list.py`: reading and listing; `test_initialise_database.py`: setting up the database. Shared helpers are in `helpers.py`.
- `pangloss-api/tests`: the user endpoints and tokens, with users kept in memory by a fake backend; `pangloss-memgraph/tests/test_api.py` runs them against Memgraph.
- `pangloss-cli/tests`: the command line, using a fake database backend and fake apps in a temporary directory (no database needed); `pangloss-users/tests`: passwords and user models (the stored users are tested in `pangloss-memgraph/tests/test_users.py`).
- `pangloss-sdk/tests`: checks that the synchronous database-module binding works, using the hard-coded `get_document` stub.

Tests for known bugs and missing features are written as the behaviour we want and marked `@pytest.mark.xfail(strict=True, reason=...)`, so they pass the suite while the bug exists and fail (XPASS) once it is fixed, at which point the marker should be removed. `grep -rn "xfail" packages` lists them.

The root `pyproject.toml` sets `testpaths = ["packages"]` and the session-scoped asyncio loop.

Line coverage of `pangloss_models` (the Python must be one `coverage` supports: 3.15.1 or later):

```bash
uv run coverage run -m pytest packages && uv run coverage report    # fails below 94% (pyproject.toml)
```

Every package at once, over the xdist workers and the Neo4j runs: `.coveragerc-all`, with the commands in the
[README](../README.md#test-coverage).

The tests of `pangloss-models` are in `tests/initialisation/` (declaring and initialising models), `tests/generated_models/` (the models made, with the snapshot), `tests/migrations/`, `tests/export/` and `tests/typestubs/`; the helpers they share (`kitchen_sink`, `sample_data`, ...) are in `tests/support/`.

## CI

`.github/workflows/tests.yml.disabled` (written 2026-12-17; kept under a name GitHub does not run until the user says to turn it on: rename it to `tests.yml`) runs what `./run_tests.sh` runs, in five jobs on `ubuntu-latest`
with Python 3.15 (uv, `uv sync --all-packages --all-groups --all-extras` with the lock as it is, `UV_LOCKED=1`) and
Node 22: **checks** (ruff, ty, the skill, the packages' stubs); **without a database** (every package's tests that need
none, the JavaScript's typecheck, tests and layers among them, through `test_javascript.py`, after `npm ci`);
**Memgraph** (the database tests, four workers, a database each); **Neo4j** (`pangloss-neo4j`, then the conformance suite
and the add-ons' live tests on two workers); **browser** (`e2e/`, with Playwright's Chromium and its system packages).
The tests start their databases in Docker as they do here; the images are pulled first by the names in
`pangloss_testing.backends` (`scripts/test_images.py` prints them; the two conftests that start their own containers
read them from there too), so no tag is written twice. Not `services:`: a service cannot be given the flags the tests
start Memgraph with.

**It has not yet run on GitHub** (it was checked here with `yaml.safe_load` and `actionlint`, nothing more; nothing
is enabled or pushed by writing it). On its first run, look at:

- that Python 3.15 is found by `setup-uv` (`python-version`), and that `uv sync` agrees with `uv.lock`;
- that the database tests ran and did not **skip**: `pangloss_testing.live.database_running` skips a test when there
  is no database and no Docker, so a run with Docker unavailable would be green and empty (count the passed tests
  against a local run);
- memory: four Memgraphs, or two Neo4js (with their heap limits, `shard_environment`), on a runner of 16 GB;
- the times against the timeouts (20, 30, 60, 90 and 60 minutes), the browser job's first build of the interface
  above all;
- that `npm ci` in `packages/pangloss-interface/src/pangloss_interface/js` installs what `test_javascript.py` and
  the e2e builds need (here that directory was installed by hand once; whether anything else is needed on a clean
  machine has not been tried);
- that `docker` from Python (`docker.from_env()`) reaches the runner's daemon, and that the ports the tests use are
  free there;
- the Playwright traces, uploaded as `playwright-results` when the browser job fails.

## Repository layout

```
.
├── implementation_docs/                   this documentation
├── notes/modelling.md      design notes on modelling roles
├── packages/
│   ├── pangloss-api/       the REST API
│   ├── pangloss-cli/       the `pangloss` command
│   ├── pangloss-core/      settings
│   ├── pangloss-models/    model base classes and initialisation
│   ├── pangloss-memgraph/  Memgraph backend
│   ├── pangloss-sdk/       API-as-database client (stub)
│   └── pangloss-users/     users, passwords, request-user context variable
├── pyproject.toml          uv workspace + pytest config
└── run_tests.sh
```

## For agents: the Pangloss skill

`.claude/skills/pangloss/` is a skill for Claude (an "Agent skill"): what Pangloss is, the design principles, a map of
the repository, and references on modelling, the architecture, the interface and working here. Claude Code finds it
by itself in this repository. It is kept as the code is: **a change that makes it wrong corrects it in the same
commit** (its last section says when, and what not to put in it). `./run_tests.sh` runs
`.claude/skills/pangloss/scripts/check_skill.py`, which fails if the skill names a path, module or name that is no
longer there, or does not mention a package of `packages/`.

## Tips

- Tests call `ModelRegistry._reset()` before each test (through `pangloss_testing.kept_models.registry_for`), so classes defined inside a test function do not leak into others, unless the test is marked `kept_models` (above, under Tests). Do the same in scratch scripts if you re-define classes.
- To set the acting user for a write, use the context variable: `current_request_username.set("john_smith")`. The `PGUser` node must exist in the database.
