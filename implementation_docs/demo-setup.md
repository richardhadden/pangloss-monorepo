# The demo project

`pangloss-demo/` (in the root of the repository, not one of the packages) is a project made with the
installer, with one app, `demo_app`, which has a small model of **factoids**: what a source says,
at a page of it, as a list of statements about people, groups and places. `populate.py` puts some data in it
(twenty-one factoids of four sources, about the years 796 to 803: [what it shows](#what-the-data-shows)).

This is every command a person runs to make it, in order. (Python names cannot have hyphens, so the
directory is `pangloss-demo`, the project `pangloss_demo`, and the app `demo_app`.)

## 0. Before: the environment and the database

```bash
# In the root of the repository: install every package of the workspace
uv sync --all-packages --all-groups --all-extras

# The Memgraph for the demo. It is a container of its own, `pangloss-memgraph-demo`, with the
# user `test` (password `test`) and the database `memgraph`, on bolt://localhost:7688.
docker ps --format '{{.Names}} {{.Ports}}'
```

> **Port 7688, not 7687.** `7687` is the container that the tests of the packages use
> (`pangloss-memgraph-test`), and the tests **empty it** after each test. The demo's Memgraph is
> the one published on host port `7688` (to `7687` in the container). Use `7687` for the demo only if
> there is nothing else on it.

## 1. Make the project and the app

```bash
mkdir pangloss-demo && cd pangloss-demo

# the `pangloss` command is in the repository's environment
source ../.venv/bin/activate

pangloss new-project pangloss_demo     # settings.py, pyproject.toml, .env, .gitignore
pangloss new-app demo_app              # demo_app/models.py; adds "demo_app" to INSTALLED_APPS
```

## 2. Point it at the database, and declare the models

These are edits, not commands:

- `pangloss_demo/settings.py`: `DATABASE` is `MemgraphDatabaseSettings(DB_URL="bolt://localhost:7688",
  DB_USERNAME="test", DB_PASSWORD="test", DATABASE_NAME="memgraph")`.
- `demo_app/models.py`: the models (a table at the top of the file says which feature each shows).

Then, optionally, type stubs, so that an editor can complete `Factoid.Create(...)` and the like:

```bash
pangloss make-stubs                    # writes demo_app/models.pyi (commit it)
```

## 3. Set up the database, and a user

```bash
pangloss setup-database                # indexes, constraints, the text index and the enums
pangloss users create --username demo --email demo@example.org \
    --password demo-password --full-name "Demo User" --admin
```

What the script writes is recorded as written by the user `demo`.

## 3b. Migrations (optional, and from now on)

The database was set up without migrations, so the first migration is recorded as already applied:

```bash
pangloss makemigrations                # writes demo_app/migrations/0001_initial.py
pangloss migrate --fake                # the database is as it says: record it (the library's migrations too), do not run it
pangloss showmigrations                # [X] 0001_initial (faked)
```

After that, when `demo_app/models.py` changes: `pangloss makemigrations` (it asks about renames and about values for what exists), then `pangloss migrate`. See [Database migrations](migrations.md).

## 4. Put data in it

```bash
pangloss migrate --no-backup           # (answer y: the database is empty of demo data)
pangloss calendar seed                 # the days of 730 to 830 (seconds)
python populate.py                     # run in pangloss-demo/; refuses to run twice
pangloss vectors rebuild               # the vectors of similarity, for the section "Similar" and a search by a name
pangloss names search "Guido of Spoleto" --type Person     # (Wido of Spoleto, by the table of variants)
```

The rebuild is needed once, after `populate.py`: the worker that keeps the vectors current after a save skips a
part that has never been built, so the first vectors come from a rebuild ([the guide](../guide/vectors/README.md)).
After that the server keeps them. (`Factoid` is reviewed, so what `populate.py` writes is unpublished, and with
`VECTORS_GRAPH_SEES` at its default, `"everyone"`, it adds nothing to the graph part until it is published: until
then the demo's "Similar" is by class. The demo does not set `"logged_in"`.)

The derived relations and documents (`demo_app/derived.py`) are written by the worker in the server, once it is
started (step 5); `pangloss derive rebuild` writes them without it. Comparison needs nothing built: the section
"Compared" and the page of two are worked out when they are asked for. (`pangloss compare learn` fits the verdicts to
people's judgements, and does nothing under 100 of them: the demo has one.)

### Making the demo database afresh

A change of what is stored is not carried over to an older database (the plan of semantic spaces, D18): when the
models change that way, the demo database is made again, from an empty Memgraph. This removes everything in the
demo's database, users included, and is not undoable. From `pangloss-demo/`, with the repository's environment
(`source ../.venv/bin/activate`, or `../.venv/bin/pangloss` for `pangloss` and `../.venv/bin/python` for `python`):

```bash
# 1. An empty Memgraph on 7688: the container made again, as it was
docker rm -f pangloss-memgraph-demo
docker run -d --name pangloss-memgraph-demo -p 7688:7687 -p 7445:7444 \
    -e MEMGRAPH_USER=test -e MEMGRAPH_PASSWORD=test \
    memgraph/memgraph-mage:3.14.0 --query-execution-timeout-sec=15 --experimental-enabled=commit-lock-narrowing

# 2. What the database needs, and every migration (the demo's and the packages')
pangloss setup-database
pangloss migrate --no-backup           # it asks "Some of these lose data. Go on?": y (there is nothing to lose)

# 3. The user the data is written as, and the data
pangloss users create --username demo --email demo@example.org \
    --password demo-password --full-name "Demo User" --admin
pangloss calendar seed
python populate.py
pangloss vectors rebuild

# 4. The server (its workers derive what derived.py says, and keep the vectors current)
pangloss dev
```

`populate.py` run a second time says "The database already has the demo data: nothing was written". These steps
were run as written (2026-11-28) against a scratch container of the same image on another port, the database's
address given by the environment (`DATABASE='{"DB_URL": "bolt://localhost:7696", "DB_USERNAME": "test",
"DB_PASSWORD": "test", "DATABASE_NAME": "memgraph"}'`, which `settings.py`'s `DATABASE` is read from before its
default), not against the demo's own.

## 5. Use it (optional)

```bash
pangloss dev                           # the REST API on http://127.0.0.1:8000, restarting on changes
curl http://127.0.0.1:8000/api/Factoid
curl http://127.0.0.1:8000/api/Person/https://example.org/demo/person/charlemagne   # an entity, by its URL
```

## 6. The packages installed

`INSTALLED_APPS` has every package but `pangloss-zotero` (and `pangloss-neo4j`, the other database: the demo
runs on Memgraph): `pangloss_users`, `pangloss_api`, `pangloss_dates` and `pangloss_calendar` (Julian, 730 to 830),
`pangloss_typology` (`OccupationTypology`), `pangloss_review` (`Factoid` is reviewable), `pangloss_history`,
`pangloss_sdk_server` and `pangloss_interface`, and `pangloss_vectors` with `pangloss_fastrp` (similarity: the
section "Similar"; [vectors](vectors.md), [FastRP](fastrp.md)) and `pangloss_names` (the name part, in the profile
`who`, and `pangloss names search`; [names](names.md)) and `pangloss_dates_vectors` (the time part, in the profile
`when`; [the time part](dates-vectors.md)), and `pangloss_compare` (comparison of statements: the section "Compared",
the page of two side by side; [comparison](compare.md)). Dates use the calendar-neutral `Date` of `pangloss_dates.models`, in the Julian calendar by
the setting `DATES_DEFAULT_CALENDAR`: the Julian family classes (`JulianDate`) are models of `pangloss_dates`, and a project that
used them would have `makemigrations` write their migration into the package.

## 7. The web interface (optional)

`pangloss-interface` is installed by adding it to `INSTALLED_APPS` (an edit, in `pangloss_demo/settings.py`):

```python
INSTALLED_APPS: list[str] = [
    "pangloss_memgraph",
    "demo_app",
    "pangloss_interface",
]
```

It adds `pangloss interface …` and the endpoints under `/api/interface`. Then (Node 22.12 or later is needed;
see [The interface](interface.md)):

```bash
pangloss interface build               # copies the interface to .pangloss/interface, exports the
                                       # models of the demo as TypeScript, installs its packages, builds
pangloss interface serve               # the built, server-rendered interface on http://127.0.0.1:3000

# or, for development, in two terminals (the interface passes /api on to the API):
pangloss dev                           # the API, port 8000
pangloss interface dev                 # the interface, port 3000, restarting on changes
```

To work on the interface itself, with the demo's models and your edits to the package showing at once:

```bash
pangloss dev                           # the API, port 8000
pangloss interface dev --link          # runs from packages/pangloss-interface/.../js, not the copy
```

The home page lists the models of the demo (`Factoid`, `Person`, ...) from the exported definitions, and
`/Factoid` and the like list the fields of a model. `.pangloss/interface/` can be committed or ignored (its
own `.gitignore` leaves out `node_modules` and `dist`).

## What the data shows

`Factoid` is reviewed, so everything `populate.py` writes is unpublished: **log in as `demo`** (`demo-password`) to
see it in the interface (`pangloss interface serve`, or the dev server). A statement's page is reached from its
factoid's page (each statement is a chip there), or from a person's.

| To see | Where |
|---|---|
| Two sources that **agree** | The factoid "Charlemagne is crowned emperor" (the Frankish annals): the page of its statement "Leo crowns Charlemagne". Its section **Compared** has "Agrees" with "Leo crowns Charlemagne at St Peter's" (the Liber pontificalis) |
| Two that **disagree**, and a person's **judgement** | The same section: "Disagrees, on Places" with "Leo crowns Charlemagne in the Lateran" (the Lorsch annals), "Judged" by Demo User. The link of the row is the page of the two side by side (`/compare/Activity/{a}/{b}`), with the judgement and its note below, and "Your judgement" to record another |
| **Two events** | "Leo crowns Charlemagne on St Stephen's day" (Lorsch, a day later): a ceremony recurs (`recurs=True`), so another day is another event, and it is not listed (the route has it as `two`) |
| A **contradiction** | "Charlemagne comes to be crowned" (Lorsch) and Einhard's "Charlemagne knew of the coronation", in a `Negative` (the factoid "Charlemagne did not expect to be crowned"); and "Grimoald in the Frankish army", said by Lorsch and denied by the Liber pontificalis (whose denial is also a derived relation, "Said not member of", on Grimoald's page) |
| **Support** ("might have") | "A coronation at Paderborn" (in a `Hypothetical` of the annals) and "Leo meets Charlemagne at Paderborn" (the Liber pontificalis) |
| An order **carried out**, **carried out otherwise**, **done by another**, **not carried out** | The factoid "Charlemagne's orders and prohibitions" (the annals): the pages of what is ordered ("The Avar treasure for the pope", "Horses for the pope", "Grimoald's tribute"), whose section is headed **Carried out?**: Angilbert brought the treasure; Arn gave the horses a month late ("When: late"), and Hildebald gave horses when they were to be given, which is not Arn's doing it; the Lorsch annals deny the tribute was paid |
| A prohibition **breached**, and one **complied with** | The same factoid: "Gifts for Irene" (Grimoald sent gifts all the same) and "Help for Grimoald" (Pippin sent none) |
| One thing made, two makers (**once per**) | "Leo has the triclinium mosaic made" and "Charlemagne has the triclinium mosaic made": one making of the mosaic (`once_per="object_created"`), "Disagrees, on Created by" |
| One person, two genders (a **value** compared) | "Irene: female" (the Lorsch annals) and "Irene: male" (the Liber pontificalis): one gendering of Irene (`once_per="gendered"`), "Disagrees, on Gender" (`CompareMeta(values=["gender"])`; `Transfer` compares its `item` and `quantity` too). Written by `add_comparisons` only on a database that has none of its sources yet |
| "Similar", labelled | The section "Similar" of any of these statements labels each statement it lists with how it stands to this one, with two filters |

## What is in it

| | |
|---|---|
| Entities | `Person` and `Group` (both an `Agent`), `Place`, `Source`: with URLs as ids, and created from the payload of the factoid that mentions them (by their URL, if they do not exist yet; they are still separate entities) |
| Documents | `Factoid` contains `Statement`s (abstract), which are `Activity`, `Transfer` or `Order` |
| Relations | `AtPage[Source]` and `InRole[Agent]` (reified: a relation with fields), `ViaEdge[Agent, Certainty]` (fields on the edge), a field narrowed by a subclass (`carried_out_by` narrows `involves`) |
| Wrappers | `Negative`, `Hypothetical`, `PositiveSubjunctive` and `NegativeSubjunctive` (semantic spaces), `Causes` (a conjunction), and the library's `WeightedAlternative` (`pangloss-library`) |
| Orders | `Order` is a `Statement` whose `thing_ordered` is any other statement, in a `PositiveSubjunctive` or `NegativeSubjunctive` space: wished to happen (or not to), not necessarily done |
| Identifications | `Identification[WeightedAlternative[Person]]` where a statement points to a person (`Order.ordered_by`, `Transfer.given_by` and `given_to`): the source says "Wido" (`identified_by`), and the one `WeightedAlternative` holds the men it could be, each with a `Likelihood` (percent, a slider; they add up to 100) |
| Descriptions | `Person` says `CriteriaMeta(allowed=True)` (`pangloss-criteria`): wherever a person goes, a `MatchesCriteria` may stand, someone described and not named, linked to everyone the description fits. `SamePerson.people` refuses it (`NoCriteria()`). The interface has no editor for the criteria yet |
| Dates, types, review | `Date` (Julian by setting) for `Statement.date` and `Person.born`; `OccupationTypology` for `Person.has_type`; `Factoid` is reviewable |
| Similarity | `Person` and `Statement` are groups (`VectorsMeta(searchable=True)`: "people like this one", "statements like this one"); `Agent` is a `SemanticTrait`, a dimension of the class part; `Negative` says `FastRPMeta(stop=True)`, so the graph part's chain from a factoid ends at it (the denied statement keeps its own joins to the people in it: [FastRP](fastrp.md)). Migration `0024` makes the three vector indexes of `default`. A second profile, `who` (`VECTORS_PROFILES = {"who": {"name": 1, "graph": 0.25}}`, the name part of `pangloss_names` with a little graph), for a search by a name (`pangloss names search "Guido" --type Person`), with a table of given-name variants, `pangloss_demo/name_variants.csv` (`NAMES_VARIANTS`); `default` is not given, so it is as before. Every entity has names by its label (no class says `NamesMeta`). Migration `0025` makes the three vector indexes of `who`. A third profile, `when` (`{"graph": 1, "class": 0.1, "time": 0.5}`: the default's parts and the time part of `pangloss_dates_vectors`), for the other reports of an event; `DATES_VECTOR_WIDTH` and `DATES_VECTOR_DIMENSION` are the defaults. Every kind of `Statement`, `Factoid`, `DerivedFactoid` and `Feast` have dates. Migration `0026` makes the three vector indexes of `when` |
| Values | an embedded `Date`, an annotated `WithCertainty[str]`, enums, a `TypedDict`, `Decimal`, lists, validators |
| Spaces | `Negative` is a "not" (`logical="not"`), `Hypothetical` a possibility (`Modal("possibility", "epistemic")`, degree `"possible"`), `PositiveSubjunctive` a command and `NegativeSubjunctive` a prohibition (`Modal("necessity", "command")`, `of_not=True`; both `fit="prescribes"`); `Order.thing_ordered` says whose order it is and to whom (`Attribution(by="ordered_by", to="ordered_to")`); a `Factoid` is its source's claim (`Ground(by="source")`) ([semantic spaces](semantic-spaces.md)) |
| Comparison | `pangloss_compare` is installed: `CompareMeta` on `Activity`, `Transfer`, `Order` (recurring; `Transfer`'s `item` and `quantity` values compared), `Gendering` (once per person, its `gender` a value compared), `MemberOf` (recurring), `ChildOf`, `Sibling` and `CreationOfPhysicalObject` (once per thing made, and the classes below it); `Naming` and `Inference` are not compared. `StatementJudgement` is the project's judgement (migration `0028`). `COMPARE_PROFILE = "who"`: the demo has no `pangloss_reconcile`, whose profile is the default ([comparison](compare.md)) |

## Found while making it

Making the demo showed two faults in `pangloss-models`, now fixed (with tests):

- an entity with `create_inline` could not be used by a model declared *before* it (an `AttributeError` for
  `Create` or `CreateDB` when initialising the models);
- a field binding (`bind_to_child_field`) failed on a relation to a `list[...]` of documents.

Not supported, and avoided in the demo: an entity cannot be created from a document's payload (by its URL or
UUID) where the relation has properties of its own (`ViaEdge`), so `carried_out_by` refers to entities that already exist.
