<div align="center">

# Pangloss

**Prosopography and Network Graph Labyrinth Orientation System ☀︎**

Describe your research data as Python classes. Get validated models, a graph-database store, a REST API and a web interface.

![Python 3.15+](https://img.shields.io/badge/python-3.15%2B-3776AB?logo=python&logoColor=white)
![Memgraph](https://img.shields.io/badge/graph-Memgraph%20%7C%20Neo4j-FB6E00)
![FastAPI](https://img.shields.io/badge/API-FastAPI-009688?logo=fastapi&logoColor=white)
![Pydantic v2](https://img.shields.io/badge/models-Pydantic%20v2-E92063)
![Coverage 95%](https://img.shields.io/badge/coverage-95%25-brightgreen)
![Licence MIT](https://img.shields.io/badge/licence-MIT-blue)
![Status](https://img.shields.io/badge/status-in%20development-orange)

[All guides](guide/README.md) ·
[Getting started](guide/getting-started/README.md) ·
[Tutorial](guide/tutorial/README.md) ·
[Every command](guide/cli.md) ·
[Implementation docs](implementation_docs/README.md) ·
[Migrations guide](guide/migrations/README.md) ·
[SDK guide](guide/sdk/README.md) ·
[Status and roadmap](implementation_docs/status.md)

</div>

---

Pangloss v3 is a modular rewrite of the original Pangloss. It is for projects that model people, sources, statements,
events and places, and the many ways they relate: the kind of data that fits a graph better than a table.

## What it does

You declare the model once:

```python
from pangloss_models import Document, Entity, initialise


class Person(Entity):
    pass


class Statement(Document):
    text: str
    was_carried_out_by: Person


initialise()
```

and Pangloss generates, for every class:

- **Pydantic models** for each job: `Statement.Create`, `Statement.Update`, `Statement.HeadView`, `Statement.EditView`, and the reference
  models used when something points at it.
- **Storage** in a graph database, written and read with single Cypher statements, with ids, labels, versions
  and the reverse edge of every relation handled for you.
- **A REST API**: CRUD routes for every document and entity, token and session login, personal access tokens, users and admins.
- **A web interface**: lists, search, item pages and forms, drawn from an export of the same models.

```python
statement = await Statement.Create(
    label="A statement",
    text="…",
    was_carried_out_by={"type": "Person", "id": some_uuid},
).save()

loaded = await Statement.get(statement.id)        # a Statement.HeadView
```

## Features

| | |
|---|---|
| 🧬 **Rich modelling** | Documents, entities, embedded objects, traits, reified relations, edge models, semantic spaces, and the path of each nested node; labels worked out from a template, documents made with a new entity, your own checks before a write. [Defining models](implementation_docs/models.md), [Labels](guide/labels/README.md), [Companions](guide/companions/README.md), [Checking data](guide/validation/README.md) |
| 🗣️ **What a source says, and how** | Semantic spaces for what is denied, possible, reported or ordered, with whose claim it is; how expected a denial was. [Spaces](guide/spaces/README.md), [for people entering data](guide/spaces/entering-data.md) |
| 🪪 **Identity and citation** | Duplicate entities merged, and a merge undone; claims that two entities are the same; a document citing a statement of another as evidence, protected from silent change. [Merging](guide/merging/README.md), [Citations](guide/citations/README.md) |
| 🕸️ **Graph storage** | Memgraph or Neo4j; relations are real edges, with a text index for search. [Choosing a database](guide/backends/README.md) |
| 🌐 **REST API** | FastAPI app built from your models, with optimistic locking (`If-Match`) and CORS for a frontend. [REST API](implementation_docs/api.md) |
| 🔐 **Users and auth** | JWT tokens or cookie sessions, revocation, login throttling, long-lived personal access tokens. [Users](implementation_docs/users.md) |
| 🚚 **Migrations** | `makemigrations` / `migrate` for changes to the models, with a dry run, batches, snapshots and undo. [Migrations guide](guide/migrations/README.md) |
| 📦 **Generated SDK** | `pangloss sdk build` makes an installable, type-stubbed package of your models that talks to the API: the same `Person.get(...)` code in your own scripts, over HTTP, with no database access. [SDK guide](guide/sdk/README.md) |
| 🔎 **Search** | Lists, autocomplete, and structured search by a JSON pattern across documents, entities and reverse relations. [Searching](guide/search/README.md) |
| ✅ **Review, history** | Documents unpublished until checked, with comments; mentions of people not yet identified, reconciled later; every version kept, with diffs and restore. [Review](guide/review/README.md), [History](guide/history/README.md) |
| 📅 **Dates and calendar** | Uncertain dates, periods, recurrence, feasts and Easter, in the Julian or Gregorian calendar. [Dates](guide/dates/README.md), [Calendar](guide/calendar/README.md) |
| 🌳 **Typology, Zotero** | Hierarchical vocabularies; a Zotero library kept as sources. [Typology](guide/typology/README.md), [Zotero](guide/zotero/README.md) |
| 🧮 **Derived relations** | Rules that make networks (person to person) from what documents say, each with its justification, kept up to date in the background. [Derived](guide/derived/README.md) |
| 🧭 **Similarity** | "Items like this one" on every page and over the API, by class, by what an item is connected to, by name (other spellings and variants) and by date; suggestions of who an unidentified person may be, learning from what people choose. [Similar items](guide/vectors/README.md), [By name](guide/vectors/names.md), [By date](guide/vectors/time.md), [Reconciliation](guide/vectors/reconcile.md) |
| ⚖️ **Comparison** | Where sources agree and where they do not: statements of the same event side by side (agreement, contradiction, an order carried out or breached), people's judgements recorded over what is worked out. [Comparison](guide/compare/README.md) |
| 🕸️ **Network graphs** | The network of a person on a page of its own: who they are connected to by derived relations, and who those are connected to, drawn as a graph you can filter and click through, each line with the documents it rests on. Read live, as its reader may see it. [Network graphs](guide/network/README.md) |
| 🎯 **Matches criteria** | Someone described and not named, as a stored search linked to everyone it fits, kept up to date in the background (partly built). [Matches criteria](implementation_docs/matches-criteria.md) |
| 🖥️ **Interface** | A Solid 2.0 web interface: lists, search and a structured search form, item pages, forms to make and edit items (checked before saving, with a clipboard and a stash of unsaved work), several people editing one item together, review, history, calendar pages, a typology tree, an admin page with long-running jobs, and your own components as interface modules. [Guide](guide/interface/README.md), [Editing together](implementation_docs/live-editing.md) |
| 🕊️ **RDF export** | Every document and entity as RDF, an ontology made from the models, alignment to CIDOC-CRM and the like. [Exporting as RDF](guide/rdf/README.md) |
| ✏️ **In your editor** | `pangloss check` and a language server: a mistake in a model at its line, with a fix; type stubs for the generated classes. [Language server](implementation_docs/language-server.md) |
| 🔭 **Observability** | Structured, secret-safe logging with request ids, audit lines for logins and writes, and slow-query warnings. [Logging](implementation_docs/logging.md) |
| ⌨️ **A command line** | `pangloss new-project`, `run`, `dev`, `setup-database`, `users`, `make-stubs`, `check-data` and more. [Every command, by package](guide/cli.md) |

## Quick start

You need **Python 3.15** (the models use lazy imports, PEP 810), [uv](https://docs.astral.sh/uv/) and a running
[Memgraph](https://memgraph.com/) (Docker is easiest). [Neo4j](guide/backends/README.md#neo4j) works too.

```bash
git clone https://github.com/richardhadden/pangloss-monorepo
cd pangloss-monorepo
uv sync --all-packages --all-groups --all-extras

# a graph database to talk to
docker run -d --name pangloss-memgraph -p 7687:7687 memgraph/memgraph-mage:3.14.0

# a project with one app
mkdir my-project && cd my-project
source ../.venv/bin/activate
pangloss new-project my_project
pangloss new-app my_app          # edit my_app/models.py to declare your models

pangloss setup-database          # indexes, constraints, the text index
pangloss users create --admin
pangloss dev                     # the API on http://127.0.0.1:8000, reloading as you edit
```

The [getting started guide](guide/getting-started/README.md) goes through this step by step, the
[tutorial](guide/tutorial/README.md) builds a whole application and says why as well as how, and
[`pangloss-demo/`](implementation_docs/demo-setup.md) is a finished project (factoids about people, groups and places, using nearly every feature) you can run.

## Using your data from a script

The server builds a package of your models (`pangloss sdk build`, or as it starts, with `pangloss_sdk_server` in
`INSTALLED_APPS`). A script installs it, with only the light client library and no database driver, and writes the code it would
write on the server:

```python
import pangloss_my_project_sdk as sdk

sdk.connect("https://pangloss.example.org")      # PANGLOSS_TOKEN or a kept login supplies the credentials
from my_app.models import Person

ada = await Person.Create(label="Ada").save()    # a request to the API
found = await Person.list(search_terms="ada")
```

See [the SDK guide](guide/sdk/README.md) and the worked example in [`sdk-demo/`](sdk-demo).

## Repository layout

This is a [uv workspace](https://docs.astral.sh/uv/concepts/projects/workspaces/); each directory under `packages/` is a
separate distributable package.

| Package | |
|---|---|
| [`pangloss-core`](packages/pangloss-core) | Settings and logging shared by every package |
| [`pangloss-models`](packages/pangloss-models) | The base classes, model initialisation, export, type stubs and the migration planner |
| [`pangloss-memgraph`](packages/pangloss-memgraph) · [`-neo4j`](packages/pangloss-neo4j) | The database backends: query builders, database functions, migrations |
| [`pangloss-cypher`](packages/pangloss-cypher) | What the two Cypher backends share |
| [`pangloss-users`](packages/pangloss-users) | User models, passwords, access tokens |
| [`pangloss-api`](packages/pangloss-api) | The FastAPI application |
| [`pangloss-cli`](packages/pangloss-cli) | The `pangloss` command |
| [`pangloss-sdk`](packages/pangloss-sdk) · [`-sdk-server`](packages/pangloss-sdk-server) | The client of the API, and the builder and server of it |
| [`pangloss-history`](packages/pangloss-history) · [`-review`](packages/pangloss-review) | Versions of everything written, and restoring them; checking before publishing |
| [`pangloss-dates`](packages/pangloss-dates) · [`-calendar`](packages/pangloss-calendar) · [`-typology`](packages/pangloss-typology) | Uncertain dates; days, feasts and Easter; hierarchical vocabularies |
| [`pangloss-zotero`](packages/pangloss-zotero) | A Zotero library kept in the database, as sources and subjects of factoids |
| [`pangloss-derived`](packages/pangloss-derived) | Relations derived from documents by rules, kept up to date in the background |
| [`pangloss-rdf`](packages/pangloss-rdf) | Every item as RDF, an ontology made from the models, mixins for CIDOC-CRM |
| [`pangloss-admin`](packages/pangloss-admin) | The page `/admin`, and long-running jobs in a process of their own |
| [`pangloss-criteria`](packages/pangloss-criteria) | Someone described and not named: a stored search, linked to everyone it fits |
| [`pangloss-vectors`](packages/pangloss-vectors) | Similarity: parts that other packages register, profiles that weigh them, "Similar" on every page |
| [`pangloss-fastrp`](packages/pangloss-fastrp) · [`-names`](packages/pangloss-names) · [`-dates-vectors`](packages/pangloss-dates-vectors) | The parts of similarity: what an item is connected to, its name, its dates |
| [`pangloss-reconcile`](packages/pangloss-reconcile) | Who an unidentified person may be: candidates, suggestions written by a toolchain, learning from people's choices |
| [`pangloss-compare`](packages/pangloss-compare) | Statements of the same event compared, and people's judgements of them |
| [`pangloss-network`](packages/pangloss-network) | Network graphs: an item's ego network over edges other packages supply (derived relations), read live and drawn with Sigma.js |
| [`pangloss-learn`](packages/pangloss-learn) | A small library with no database in it: the fitting that reconciliation and comparison learn with |
| [`pangloss-library`](packages/pangloss-library) | Ready-made models built from the primitives: weighted alternatives, identifications and suggestions of them, `SameEntity`, `Expectation` |
| [`pangloss-lsp`](packages/pangloss-lsp) | A language server: what `initialise()` refuses at the line, fresh stubs, what a field means |
| [`pangloss-interface`](packages/pangloss-interface) | The web interface (Solid 2.0) |
| [`pangloss-testing`](packages/pangloss-testing) | Live-database fixtures for the tests of add-ons, on either backend; the conformance suite a backend passes |
| [`pangloss-framework`](packages/pangloss-framework) | Pangloss in one install: no code of its own, only dependencies on the others |

The guide to each is listed in [the packages guide](guide/packages.md), and the commands each adds in
[the command line](guide/cli.md).

```
pangloss-memgraph / -neo4j ──► pangloss-models ──► pangloss-core
pangloss-api / pangloss-cli ──► pangloss-models, pangloss-users, pangloss-core
pangloss-sdk ──► pangloss-models, pangloss-core      (no database driver, no web framework)
```

Also here: [`pangloss-demo/`](pangloss-demo) (a project made with the installer), [`sdk-demo/`](sdk-demo) (a script using
the generated SDK), [`e2e/`](e2e) (browser tests of the interface), [`implementation_docs/`](implementation_docs/README.md) (the reference: the design of each part, what is built, measurements) and
[`guide/`](guide/README.md) (tutorials and how-tos).

## Development

```bash
uv sync --all-packages --all-groups --all-extras    # all three flags, always
./run_tests.sh                    # ruff, ty, the packages on Memgraph, Neo4j, the browser tests
./run_tests.sh --no-neo4j --no-e2e
uv run ty check                   # types
uv run ruff check --select F,B packages && uv run ruff format packages    # packages/ only
```

The interface has Playwright tests in [`e2e/`](e2e). The add-on packages' live tests run on Memgraph and Neo4j
(`PANGLOSS_TEST_BACKEND`). The Memgraph tests need Docker, or a Memgraph on `bolt://localhost:7687` (user and password `test`); the fixtures start a
container if there is none. **The tests empty that database**, so don't point them at one you care about.
See [Development](implementation_docs/development.md) for the test layout, coverage and conventions.

### Test coverage

About 7,980 Python tests (176 of them the Neo4j package's own; the conformance suite and the add-ons' live tests run a
second time on Neo4j), 450 browser tests (Playwright) and 99 files of unit tests of the interface (Vitest), with more
in each interface module, which the browser suite runs too (counted on 2026-12-08).

Line coverage of the Python packages was **95%** when last measured (31,752 statements, 2026-11-12, with the runs
below; the code of `pangloss-testing` is left out, as it is mostly tests). The packages added since
(`pangloss-criteria`, `-vectors`, `-fastrp`, `-names`, `-dates-vectors`, `-reconcile`, `-compare`, `-learn`) are not in
the table, nor yet in `.coveragerc-all`:

| Package | Statements | Covered | | Package | Statements | Covered |
|---|--:|--:|---|---|--:|--:|
| `pangloss-admin` | 360 | 90% | | `pangloss-library` | 106 | 100% |
| `pangloss-api` | 1,252 | 98% | | `pangloss-lsp` | 624 | 94% |
| `pangloss-calendar` | 918 | 96% | | `pangloss-memgraph` | 736 | 97% |
| `pangloss-cli` | 1,130 | 93% | | `pangloss-models` | 8,813 | 95% |
| `pangloss-core` | 260 | 95% | | `pangloss-neo4j` | 807 | 97% |
| `pangloss-cypher` | 3,326 | 97% | | `pangloss-rdf` | 1,917 | 97% |
| `pangloss-dates` | 983 | 98% | | `pangloss-review` | 1,253 | 96% |
| `pangloss-derived` | 1,951 | 92% | | `pangloss-sdk` | 1,151 | 91% |
| `pangloss-history` | 1,110 | 95% | | `pangloss-sdk-server` | 1,016 | 96% |
| `pangloss-interface` (Python) | 1,888 | 94% | | `pangloss-typology` | 779 | 97% |
| | | | | `pangloss-users` | 219 | 97% |
| | | | | `pangloss-zotero` | 1,153 | 91% |

To measure it again (with the test Memgraph and Neo4j as for `./run_tests.sh`; `.coveragerc-all` names the packages
measured and follows the xdist workers):

```bash
export COVERAGE_RCFILE=.coveragerc-all
uv run coverage run -m pytest --dist=loadgroup -n auto --ignore=packages/pangloss-neo4j -m "not database"
PANGLOSS_TEST_DATABASE_PER_WORKER=1 uv run coverage run -m pytest --dist=loadgroup -n 4 --ignore=packages/pangloss-neo4j -m database
uv run coverage run -m pytest packages/pangloss-neo4j
PANGLOSS_TEST_BACKEND=neo4j PANGLOSS_TEST_DATABASE_PER_WORKER=1 uv run coverage run -m pytest --dist=loadgroup -n 2 \
    packages/pangloss-testing/src/pangloss_testing/conformance \
    packages/pangloss-{typology,calendar,dates,zotero,rdf,derived,criteria,vectors,fastrp,names,dates-vectors,reconcile,compare,network}/tests/live
uv run coverage combine && uv run coverage report
```

(A process a test starts is measured if it ends of itself: the language server's tests shut it down for that. The
browser tests' servers are not measured.)

What the browser tests cover, feature by feature, is in [`e2e/COVERAGE.md`](e2e/COVERAGE.md).

## Status

Pangloss is in active development and **not yet released**: nothing is published to PyPI (the release script,
`scripts/release.py`, is written and has not been used), and the APIs may change. Until then it is used from a checkout
of this repository.

The model layer with semantic spaces, the Memgraph and Neo4j backends, REST API, users, migrations, history, review,
search, dates, calendar, typology, derived relations, citations and the SDK work and are tested; Zotero is tested
against a fake Zotero only; merging, similarity, reconciliation, comparison, matches criteria, label templates, the RDF
export and the admin page are partly built, each with its gaps said. The interface reads, searches and edits, with several people in one form,
in the languages a project sets. Permissions finer than logged in / admin are still to come. Each feature in the docs is
marked ✅ implemented, 🚧 partial or ⏳ planned, and [Status and roadmap](implementation_docs/status.md) has the full
list.

## Licence

[MIT](LICENCE.txt).
