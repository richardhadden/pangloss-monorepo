---
name: pangloss
description: How Pangloss is designed and how to work on it. Pangloss is the framework in this repository that turns research data models declared as Python classes (Document, Entity, Embedded, Trait, ReifiedRelation, SemanticSpace, Conjunction) into generated Pydantic models, graph storage (Memgraph or Neo4j), a REST API, migrations, an SDK and a Solid 2.0 web interface. Read this before any non-trivial work in the pangloss-monorepo or in a project built with Pangloss - declaring or changing models, the model layer and initialise(), backends and Cypher, the API, migrations, the add-on packages (history, review, dates, calendar, typology, derived, zotero), the interface and its modules, tests, e2e, docs - and before reviewing Pangloss code or answering how or why Pangloss does something, even if the user does not name the skill.
---

# Pangloss

Pangloss (v3; *Prosopography and Network Graph Labyrinth Orientation System*) is a framework for research databases
about people, sources, statements, events and places: data that fits a graph better than a table. The model is declared
once, as Python classes, and everything else is made from it.

It is in active development and not published, so its APIs still move. **Where this skill and the code or `implementation_docs/`
disagree, the code is right**: follow it, and then correct the skill (see the last section).

## The idea

```python
from pangloss_models import Document, Entity, initialise   # public names come from a package's root


class Person(Entity):
    pass


class Statement(Document):
    text: str
    was_carried_out_by: Person      # a relation to an entity


initialise()                        # after every class is declared

saved = await Statement.Create(
    label="A statement", text="…", was_carried_out_by={"type": "Person", "id": some_uuid}
).save()
loaded = await Statement.get(saved.id)      # a Statement.HeadView
```

From the classes Pangloss makes: a family of Pydantic models for each (`Create`, `Update`, `View`, `HeadView`,
`ReferenceView`, `Where`, …); storage in a graph database through a backend named in the settings; CRUD routes, login
and search in a FastAPI application; migrations when the classes change; an installable SDK that runs the same code
over HTTP; type stubs; and a web interface built from an export of the models.

## What is true everywhere

These are the facts that most mistakes come from not knowing.

1. **Declared classes and generated classes.** You write `Statement`; `initialise()` makes `Statement.Create` and the
   rest. Nothing is generated, and no database function is bound, until `initialise()` has run, and it needs a settings
   object to exist first (it reads `STORAGE`). A type checker cannot see the generated classes: that is what
   `pangloss make-stubs` is for, and why `pyproject.toml` relaxes `ty` for tests and model-making code.
2. **Documents contain; entities are referred to.** A `Document` is a unit of research data and nests other documents,
   which are written with it and belong to it. An `Entity` is a real-world thing that documents point at by
   `{"type", "id"}`. An entity is **never part of a document**. There are no "inline entities": `create_on_reference` only
   lets a payload name an entity by a UUID or URL so that batches can be uploaded; the entity is still its own head
   node with its own history. Do not write "inline", "embedded" or "nested" of an entity.
   A document names another document without containing it only by **citing** it: `evidence: list[Cites[Statement]]`
   (a `PGCitation` node of the citing document, with the id; `implementation_docs/entity-identity.md`, part 3). What is cited
   cannot be changed without `acknowledge_citations`, nor removed (the form locks it: no ✕ or ✂, and asks before a save
   that changes it). Any other relation to a document is containment.
3. **Everything that is not a literal is a node.** Documents, entities, embedded objects, reified relations, semantic
   spaces and conjunctions are nodes; literals are properties. Every relation is two edges: `field_name` forward and a
   reverse edge with `reverse: true`. The top-level document or entity is the *head node*; what is nested in it
   carries `head_node_id`.
4. **An update replaces the whole document.** There is no patch. Everything below the head is deleted and written
   again (entities are never touched), after all checks have passed. So each head has a `meta.version`, and the API
   refuses an update that does not say which version it is based on (`If-Match`; 412 if stale, 428 if absent).
5. **Nothing is deleted for good.** Delete sets a flag and records who and when; reads leave flagged nodes out. An
   entity that something refers to is marked, not deleted. Two entities that are one are merged (`Entity.merge`): the
   absorbed one is kept, marked `merged_into`, its id leads to the survivor, and the merge can be undone
   (`implementation_docs/entity-identity.md`). Unpublished documents (`pangloss-review`) are hidden in the
   same way from readers who are not logged in. Any query you write over model data has to apply these rules (there
   are helpers: see the architecture reference).
6. **What the models cannot do is an error, not a guess.** An annotation `initialise()` does not understand raises
   `PanglossModelError` naming the model, field and the alternative; an option a `Meta` or a meta slot's class does
   not have, a `PanglossMetaError` when the class is declared (`pangloss_models.meta_options`). A single relation, embedded
   object or annotated value may be optional (`Person | None`, `Date | None`, `WithCertainty[str] | None`: no edge,
   node or map when there is none). Not supported: lists of embedded objects (a list of annotated values,
   `list[WithCertainty[str]]`, is allowed: a list of maps), `list[Person] | None` (a list may already be empty), plain
   `dict` (use a `TypedDict`). What a literal is, and how it is stored, is said once in `pangloss_models.literals`
   (pydantic's standard types included: a `UUID` or a URL is text with a format); anything in `Annotated` that is
   neither pydantic's nor Pangloss's is an error, and a `model_config` or `@computed_field` on a declared class a
   `PanglossModelWarning`. A class's methods are on its generated models; its pydantic validators run once, on
   `Create`/`Update`; `@create_validator`/`@update_validator` on the DB models, `@before_create`/`@before_update`
   (async, may refuse) before a write (a node an update gives an id the head did not have is new: its `@before_create` runs, given its `UpdateDB`). Writes that cannot succeed raise typed `PanglossWriteError`s.
7. **Python is `snake_case`, JSON is `camelCase`.** The API and the interface see `bornIn`; requests accept either.
   Every generated model has a `type` field, the discriminator of unions.
8. **`Create` wants everything that has no default.** `X | None` and a field with a default (`count: int = 0`,
   `tags: list[str] = []`) may be left out, as in pydantic; every other list and every relation has to be given
   (`[]` will do). A key a `Create`, `Update` or `ReferenceSet` has no field for is **refused** (a 422 over the
   API), except what a read itself gives (`meta`, incoming relations, `DBField`s), which may be sent back as it is.
9. **A project is settings plus apps.** One `BaseSettings` subclass; `STORAGE` names the backend
   (`"pangloss_memgraph:storage"`, `"pangloss_neo4j:storage"`, or the SDK's `"pangloss_sdk.storage:api"`);
   `INSTALLED_APPS` lists the packages whose models, routes, commands, migrations and interface modules are used. An
   app declares its own settings once, as `Setting(name, type, default, description)` at the top of its
   `settings.py` (`secret=True` for a key, password or token), and reads them with `X.get(settings)` (a core setting
   with `core_setting(name, settings)`; never `getattr` with a default of its own); they are read from the environment
   and `.env`, and checked against their types, at `initialise()`. No message shows a secret's value: quote a value
   with `X.quote(value)` (`implementation_docs/settings.md`, "An app's settings", "Secret settings"; `pangloss
   settings` lists them); as a last guard a log line (`logs.redact`, uvicorn's by `RedactFilter`) and an API error response (`HideSecrets`) hide
   any secret's value whatever raised.
10. **A changed model with data behind it is a migration** (`pangloss makemigrations`, then `pangloss migrate`). The
    API will not start with migrations pending. What is not data (field bindings, markers, interface settings) is not
    seen by migrations.

## Design principles

When a design question comes up, these are how it has been answered so far. Follow them, or say that you are departing
from one and why.

- **Declare once, generate the rest.** If two things have to be kept in step by hand (a model and its form, a model and
  its TypeScript type), the answer is to generate one from the other. The interface is driven by `export_models()`;
  the SDK is the same model code with HTTP behind it.
- **The model layer knows no database.** `pangloss-models` describes data; a backend stores it. Abstract at the level
  of *operations* ("create this head document"), not queries. There is deliberately **no Cypher query builder or AST**:
  the two Cypher backends share one implementation (`pangloss-cypher`) that asks a `Dialect` at the few named points
  where they differ. Query text is chosen for each planner and measured, so it must stay visible.
- **Behaviour is defined by a test suite, once.** The conformance suite (`pangloss_testing/conformance/`) is what a
  backend must pass; a fix to storage behaviour gets a test there, not in one backend's tests.
- **The core knows nothing of the optional packages.** History, review, dates, calendar, typology, derived, Zotero,
  similarity and network graphs are apps that attach through general hooks: meta slots on a model class, write events, routes and background tasks
  from an app's `api.py`, commands from its `cli.py`, an interface module with a manifest. If a package needs
  something of the core, add a general hook and let the package use it; do not put the package's name, fields or UI
  in the core. (The timeline belongs to `pangloss-dates`, not to `interface-core`.)
- **Add-ons run on any backend.** They go through the models, or through `pangloss_core.backend.current()`, never
  `import pangloss_memgraph`. One that runs its own Cypher says `requires = {"cypher"}`.
- **Fail early and loudly.** Mistakes in models are found at `initialise()`, in interface modules by
  `pangloss interface check`, in a deployment at server start (pending migrations, requirements not met). A silent
  fallback is a bug.
- **Nothing is lost quietly.** Flags instead of deletion, a version on every head, every version kept by
  `pangloss-history`, updates checked before anything is removed.
- **Measure before deciding.** Performance claims in the docs come with numbers on a database of about 640,000 nodes
  (`implementation_docs/large-data.md`, `implementation_docs/backend-profiling.md`, `implementation_docs/backend-comparison.md`). A test on an empty database says
  nothing about a query plan.
- **Say what is built and what is not.** Every doc marks features ✅ built, 🚧 partial, ⏳ planned. A plan stays as
  written and gets "As built" sections where the code differs. Do not describe a plan as if it existed.

## The repository

A uv workspace; Python 3.15 (the models use `lazy import`). Each directory of `packages/` is a package of its own.

| Where | What |
|---|---|
| `packages/pangloss-core` | Settings, logging, the `Storage` object, the backend loader for add-ons |
| `packages/pangloss-models` | The base classes, `initialise()`, generated models, export, type stubs, search patterns, the migration planner, hooks and meta slots. The main package |
| `packages/pangloss-cypher` | The one implementation of storage for Cypher databases: write plan, reads, search, delete, users, review, migrations, the `Dialect` |
| `packages/pangloss-memgraph`, `packages/pangloss-neo4j` | The backends: dialect, connection, DDL, bulk load, their own CLI |
| `packages/pangloss-users`, `packages/pangloss-api`, `packages/pangloss-cli` | Users and passwords; the FastAPI application; the `pangloss` command |
| `packages/pangloss-sdk`, `packages/pangloss-sdk-server` | The client (models over HTTP); building and serving a project's SDK |
| `packages/pangloss-history`, `packages/pangloss-review` | Every version, diffs, restore; documents checked before they are published, mentions (`Unreconciled`) reconciled, a toolchain's suggestions confirmed as they are or "as this one" entity (`POST /api/review/identifications/{id}/confirm`, or in a form and saved), raising `hooks.resolved` and `hooks.confirmed`; confirming by a save is told to no one and gives no URIs when a toolchain user saves (or an admin's update names a toolchain), and a restore is told to no one (its URIs are given as for any save); the route, giving the same to others and "as this one" do not check the user |
| `packages/pangloss-dates`, `packages/pangloss-calendar` | Uncertain dates in the Julian and Gregorian calendars; days, feasts, Easter |
| `packages/pangloss-typology`, `packages/pangloss-derived`, `packages/pangloss-zotero` | Vocabularies in a hierarchy; rules that derive relations from documents; a Zotero library as sources |
| `packages/pangloss-rdf` | RDF export of every item, a generated ontology, mixins for CIDOC-CRM and the like (`implementation_docs/rdf.md`) |
| `packages/pangloss-admin` | The admin-only page `/admin` and long-running jobs in their own process; apps add jobs in `admin.py` and parts of the page through the manifest's `slots` (`implementation_docs/admin.md`) |
| `packages/pangloss-criteria` | Matches criteria, being built (`implementation_docs/matches-criteria.md`, "As built"): `MatchesCriteria[T]`, a reified relation whose `criteria` is a stored search (`SearchPattern`) and whose `target` is computed by a background worker (after a write of its own document, or of any class its criteria could reach: `analysis.py` says what a pattern is, `evaluate.evaluate_many` evaluates among the entities written or from an entity the criteria name, `maintenance.py` has `rebuild`/`explain`/`check`; `migrating.py` rewrites the criteria in each change of a migration and marks what it cannot as `broken`; a mention may cite a shared `Description`, a document, and add conditions: `effective.py`), offered wherever an entity of a class with `CriteriaMeta(allowed=True)` goes; an interface module (the card on a page, which follows the worker; in a form a card whose pencil opens the criteria in a dialog with the search form; "This is…", which puts a candidate in its place, `resolve`; `same_one`, a mark shared by the places of one document that describe the same one, of which one holds the criteria and all get the same candidates; on a candidate's page "identified as candidate"; `describeCriteria`, the one summary); `requires = {"cypher"}` |
| `packages/pangloss-vectors` | Similarity (`implementation_docs/vectors.md`, how to use it `guide/vectors/`; the plan `implementation_docs/similarity-build-plan.md`): parts that other packages register (`register_part`, the `Part` protocol), profiles that weigh them (`VECTORS_PROFILES`, checked at `initialise()`), which classes have none (`meta.included`: `VECTORS_EXCLUDE`, a class's `VectorsMeta`, and the stand-ins' documents unless `VECTORS_INCLUDE`; still in the joined graph), generations and a switch (with what a part keeps with its generation, `Part.kept`, `store.keep`), the class part (the hierarchy of the models as a vector), `nearest` (an exact scan of a profile of at most `VECTORS_EXACT_UP_TO` vectors, 20,000, the vector index above that unless `exact=True`: Memgraph's index does not find items whose vectors repeat), what each part says a stand-in of a write plan would be as an entity (`unknowns_of`, the optional `Part.unknown`), a rebuild under a lease and its status (`pangloss vectors rebuild`, `status`), `GET /api/NAME/{id}/similar`, what every part's Cypher says of an item a reader could be shown and of what is nested in heads, once (`items.py`: `shown`, `below_query`; a part does not write its own), the worker that keeps vectors current after writes (`worker.py`: a mark of the kind `vectors`, only when the app is installed; it and a rebuild exclude each other; `pangloss vectors worker`); the graph part is `pangloss-fastrp`'s, the name part `pangloss-names`', the time part `pangloss-dates-vectors`'; an interface module (the section "Similar" after every item's contents, read by itself, with menus of profile and type, its list `"similar"` labelled and filtered by any module through core's `listLabels`; on an entity's page it lists only what is at least `VECTORS_ENTITIES_LISTED_FROM` similar (0.95; a class's `VectorsMeta(listed_from=...)`; the answer's `listedFrom`), and is not there with nothing to list; on `/admin` the state of the vectors and Rebuild, the admin job, followed by a `live()` feed); `requires = {"cypher", "vector_index"}` |
| `packages/pangloss-fastrp` | The graph parts of similarity (`implementation_docs/fastrp.md`): FastRP over the joined graph, in Python on both backends; `maths.py` is the whole of the computing with no database in it, `maps.py` its rules as plain data worked out of the models (`_fastrp_meta = FastRPMeta(...)`, `FASTRP_STEPS`, `FASTRP_DIMENSION`; a class of `hooks.unconfirmed`, the library's suggestions, ends a chain until confirmed, which is in the signature), `cypher_reader.py` what it reads of the database (a sync `maths.Reader` over one read transaction: the maths runs in a thread and each read goes back to the loop), `part.py` the part `"graph"` and a second, `"actual"` (the same, a document weighed by what the walk says of its path, `walk.py`, `maths.Node.weight`, `FASTRP_DEGREE_WEIGHTS`; weight 0, idle while no profile weighs it), both weighing a person's judgement where `pangloss-library` is installed and has a class of `Expectation` (`judged.py`, step 8.4: in `"graph"` a judged denial at its liveness, `FASTRP_LIVENESS_WEIGHTS`, "impossible" out; in `"actual"` a judged prescription at the judged step; judgements only, never the proposers; an expectation's write marks the heads of what it judges, now and before, for the worker, through `hooks.in_write`, and a change of its review status through `hooks.status_changed`; what it judged when last written is kept on `PGJudgedStatements`, indexed and unique by expectation, by the package's migration) (rebuild, refresh, overlay; a refresh needs `Changed.before` to catch a reference an update dropped, which the worker gives it from the mark; a batch past `FASTRP_REFRESH_CAP` refreshed in halves, exactly, on a reader that reads each id once, `RememberingReader`; approximate vectors, `approximate.py`, counted stale, only for a head past it alone), `testing.py` the oracle its tests compare against. The first package to depend on numpy and scipy |
| `packages/pangloss-names` | The name part of similarity (`implementation_docs/names.md`, how to use it `guide/vectors/names.md`): `maths.py` is the whole of the computing with no database in it (words folded, trigrams, rarity by the word, hashed), `meta.py` which classes have names and which fields (`_names_meta = NamesMeta(fields=["label"], include=True)`: entities have their label, documents none, unless a class says), `part.py` the part `"name"` at weight 0 (in a profile only if it weighs it), whose rebuild keeps its table of rarity with the generation (`kept()`) and whose refresh and overlay weigh by that table; `settings.py` (`NAMES_DIMENSION`; `NAMES_VARIANTS`, a CSV table of name variants checked at `initialise()` by the line, in the signature by its content); `by_name.py` (`vector_of`, `search` through `nearest(vector=...)`, by the first profile that weighs `name`; a hit's score is the names' cosine × `sqrt(w_name / Σ w of the parts the hit has)`; `pangloss names search`; `GET /api/names/search`, `api.py`, refusals typed as `NameSearchRefused`'s classes, no interface, not in the SDK). The demo's profile `who` is name 1, graph 0.25. Depends on numpy |
| `packages/pangloss-dates-vectors` | The time part of similarity (`implementation_docs/dates-vectors.md`, how to use it `guide/vectors/time.md`): `maths.py` is the whole of the computing with no database in it (a date's four bounds a soft bump along the years, read at places a width apart that the years go round, `Ring`; a date longer than the ring is alike at every place), `part.py` the part `"time"` at weight 0 (in a profile only if it weighs it): a date counts for the document or entity that holds it and for its head, a date held by a wrapper for the head only, an end of a range or a period, a date only unknown and one of a statement the walk says is denied for nothing; nothing kept with a generation, a refresh exact; `settings.py` (`DATES_VECTOR_DIMENSION` 128, `DATES_VECTOR_WIDTH` 2 years, checked at `initialise()`). An entity has no span from the documents that name it (decided, 9.4). The demo's profile `when` is graph 1, class 0.1, time 0.5. `pangloss-dates` knows nothing of it. Depends on numpy |
| `packages/pangloss-reconcile` | Reconciliation, being built (`implementation_docs/reconcile.md`): for each stand-in of a document (an unknown, `unknowns_of`: review's `Unreconciled`), the entities it may be, found by each part alone (`nearest(exact=True)` by `RECONCILE_PROFILE`, `RECONCILE_FETCH` each) and scored part by part (`score.py`, `RECONCILE_WEIGHTS`) and by `shared` (the payload's entities it is named with in stored documents, `reasons.py`: one query for every candidate found, before the cut to `limit`; the lead part's cosine, the name's, × n / (n + 2) at weight 1.5, not a part; nothing below a class of `hooks.unconfirmed`, a suggestion no person has confirmed), those under `RECONCILE_LEAST_SCORE` left out, as the reader may see them (`candidates_of`); `POST /api/reconcile/candidates` (a `Create` payload refused as its create, `checked_create`, nothing written) and `GET /api/reconcile/candidates/{id}` (a stored stand-in, planned as an update without writing), both login-only, each candidate with the first `RECONCILE_REASONS` of what it shares; an interface module (in review's reconcile dialog, review's place `reconcileCandidates`, above the picker: "Suggested", the best five of a saved mention, each a chip, a bar of its score and Choose, with whom it is also named). Decisions kept (step 11.4, `decisions.py`): the stored route writes, when its answer is `ok`, what it offered (`PGReconcileShown`, by stand-in and user: `Found.best`, the ten best by the hand-set score before any cut, each part's cosine, the count shared, `displayed`, and the signatures and weights; ids and numbers only); `decisions.heard`, a listener of `hooks.resolved`, makes `PGReconcileExample` (one for each stand-in, `taken` the row chosen or null) only of a `direct` resolution by that user within `RECONCILE_SHOWN_FOR`, and removes the shown records; `RECONCILE_KEEP_DECISIONS = False` writes nothing; `structure.py` + `migrations/0001_initial.py`; `pangloss reconcile sweep`; what makes rows comparable is one function, `decisions.today` (the profile, signatures, weights, `FEATURES`, the least score). Retraining (step 11.5): `learning.py` (pure: the ranking model's examples, a row each; the "none of these" model's, `head_features` over the displayed rows), `fits.py` (`learn`, `use`; not `models.py`, which an app's models are imported from): `pangloss reconcile learn [--dry-run] [--use ID|none]` and the admin job `reconcile_learn` fit both with `pangloss-learn`, compare them, and write a `PGReconcileModel` (none deleted, at most one `in_use`, `migrations/0002_models.py`), in use only when its "none of these" model is of `RECONCILE_LEARN_FROM` (100) decisions or more and no worse than the commoner answer. "None of these" (step 11.6): the stored route reads the fit in use
(`fits.in_use()`, one read) and answers `model` (`null`, or `{id, at, decisions, used}`; `used` is `fits.usable`:
`of_today` and a "none of these" model) and, on each unknown with candidates when used, `new` (`learning.none_likelihood`
of the candidates as answered) and `probablyNew` (above `RECONCILE_NEW_ABOVE`, 0.5), otherwise both keys absent; the
interface draws "Probably not in the database yet" under "Suggested"; the ranking stays hand-set, the payload route's
answer unchanged. **Pangloss's own toolchain** (step 10.5): what to suggest is `suggest.decide_for` on the
dialog's list (`candidates.DISPLAYED`, 5, the interface's `LIMIT`; it reads the settings and gives them to the pure
`suggest.decide`): nothing under `RECONCILE_SUGGEST_ABOVE` (0.6) or when `learning.probably_new` says so, else at
most `RECONCILE_SUGGEST_MOST` (3) of those scoring at least `RECONCILE_SUGGEST_WITHIN` (0.7) times the best's score,
as whole percentages. Candidates are asked in groups of at most `RECONCILE_MOST_UNKNOWNS` (20) stand-ins, so a head
with more is not left. The worker (`suggesting.py`; in the server unless
`RECONCILE_WORKER_IN_SERVER` is False, else `pangloss reconcile worker [--once]`) takes marks of the kind `reconcile`:
left by a create or update of a `Document` class people write that can hold a stand-in, when the write's instruction
`suggest=true|false` or else `RECONCILE_SUGGEST_ON_SAVE` (False) says (`marking.py`); or by `mark_stored` for what
is already stored (`pangloss reconcile suggest [--class] [--again]`, `POST /api/reconcile/suggest` (admin), the admin
job `reconcile_suggest`: each head not deleted, unpublished, holding a stand-in, and with no mark of the kind, is
marked; one with a mark keeps it, its token and claim, `pending.mark_unmarked`; `--again` first forgets what was
tried, and marks a marked head anew, a new token, its claim taken off). It touches only an
unpublished head with nothing cited in what it would change; for each stand-in whose place takes a suggestion (by
trial, `rewriting.prepare_rewrite`) and not tried with today's digest, it writes one update as the toolchain user
`RECONCILE_TOOLCHAIN`: a `RECONCILE_SUGGEST_AS` (`IdentificationByToolchainFromText`) with a new id, `text` the
stand-in's label, its URIs. In that update's transaction: `before_write=still_mine` (still unpublished, the mark's
token unchanged, or nothing written), the mark taken off, `PGReconcileTried` and the rows it saw (`PGReconcileSuggested`,
none with `RECONCILE_KEEP_DECISIONS` off; migration 0003). A version conflict keeps the mark; a refusal
(`PanglossWriteError`) completes the mark at once, logged; a failure that is not a refusal gives the claims back and
raises, and at the third in a row for a head (`FAILURES`) the head is taken as refused (logged at error, its mark
completed, nothing noted as tried). The toolchain user is checked before each batch: made if absent (kind
`toolchain`), and the worker stopped (`ToolchainRefused`) if `RECONCILE_TOOLCHAIN` names a person or a disabled
user. No batch while the profile is not `ok`, and it waits for a rebuild and older vectors
marks. Status: `pangloss reconcile status`, `GET /api/reconcile/suggest`. A project's judge (step 10.5c',
`judging.py`, `RECONCILE_SUGGEST_WITH = "package.module:function"`, `RECONCILE_SUGGEST_TIMEOUT` 60): asked of each
stand-in after the decision, outside any transaction, as the toolchain (not admin), with copies of plain data
(`Asked`; answers `Unchanged`, `Leave`, `Suggest`), a sync judge in `judging.Threads` (4); a `Suggest` is tried by
the write's own checks in a copy of the context; a failure or timeout leaves that mention untried, the built-in
decision not used; the record is `judged` when the judge changed what was written, `displayed` stays the worker's.
**Learning only from a person** (step 10.5f): `decisions.confirmed`, a listener of `hooks.confirmed`, makes a
`PGReconcileExample` (`via: "suggestion"`, keyed by the suggestion's id) when the user is a person (kind `user`, not
disabled, not the default user), from the worker's record (`PGReconcileSuggested`) or, with none, from the example
an earlier confirmation made (the suggestion restored and confirmed again); neither (an outside toolchain's
suggestion): nothing. One entity confirmed: the example made, replacing an earlier one, and the record removed;
several rows merged since into that entity: no example, the earlier one and the record removed; several entities
(alternatives open): no example, the record left, an earlier example removed only when there is no record. `learn` counts these apart, `RECONCILE_LEARN_FROM_SUGGESTIONS` (True) can leave them
out. Imports no part and not review; the two routes agree only for the same ids (the graph part starts from them); `requires = {"cypher", "vector_index"}` |
| `packages/pangloss-learn` | A library, not an app, with no database and nothing of Pangloss in it (`implementation_docs/learn.md`): `fit` (a logistic regression in numpy with a ridge; the same examples in any order give the same model), `Model` (plain data, `score`, JSON), `compare` (a fitted model against a score set by hand, on decisions held out), `compare_calls` (a yes-or-no model against always answering the commoner or a score set by hand; options to deal the folds by the answer and to count the calls that differ, `CallsCompared.within(margin)`), `Unfittable`. Used by `pangloss-reconcile`'s retraining (`fits.py`) and `pangloss-compare`'s |
| `packages/pangloss-compare` | Comparison of statements, being built (`implementation_docs/compare.md`; phase 6 of `implementation_docs/spaces-and-comparison-plan.md`): so far `CompareMeta` (`meta.py`: the fields that say which event a statement tells of, `once_per`, `recurs`, `values` (plain fields compared, each in `Told.fields` as one made-up member `"=value"`; none by default), `compared`, a space's `orientation`), its checks at `initialise()` and readers (`compared_classes`, `identifying_fields`, `related`); `maths.py`, the verdict on two statements as plain data, with no database in it (`verdict`: the relation by the two signatures, one event or two, what answers a prescription), `rules.py` each class's rules for it; `reading.py`, stored statements read as that data (`read(tx, ids)`: entities by field through wrappers' held fields only, never a stand-in, a computed relation or what is below an unconfirmed suggestion, a merged entity as the one kept; dates, signature, head, source, `prescribed` from the holder's `Attribution`); `pairs.py`, the pairs by rule (`by_rule`, `pairs_of`: statements of related classes naming an identifying entity in the same field, or of a prescription naming its addressee in any; visible to the reader; at most `COMPARE_MOST_PAIRS`; the query from each entity by id, `UNION` of direct and through wrappers, the class tested after the match; `pairs_in` the same in an open transaction); `models.py`, `EventJudgement` (abstract, no type parameter: the project's class below it declares `statement: Cites[Statement]` and `other: Cites[Statement]`, checked at `initialise()`; `verdict` (ten, each named as the maths' relation it says, but `two_events`; not checked against the kind of pair), `fields`, `note`; written by the ordinary `POST`, refused (`@before_create`) when it cites one statement twice or names a field neither statement's class has; **never updated** (`@before_update` refuses every update: a new judgement is a change of mind); `fields` (`FieldName`: Python's name in Python and the store, camelCase in all JSON, a literal codec) resolved against the two classes and stored by the name the verdict gives it, and every field name the route gives is camelCase; no class may hold a judgement as a part of it; the app's migration 0001), `judgements.py` (a pair's judgements in either order, visible to the reader, newest first, with creators and "changed since cited" from the citations' mark), `compare.py` (`compare(id, see_unpublished)`: pairs, verdicts, `settled`, judgements and labels in one read transaction; the newest judgement overrides `relation` and `fields`, `workedOut` keeps the maths'), `api.py` (`GET /api/compare/{type}/{ref}`, a 404 the same for each, writes nothing; with the fit in use, `model`); learning (6.6: `learning.py` pure, the newest judgement of each pair an example of "one event or two" or "does this answer that", or left out by a named reason, the hand-set score's log odds `by_hand` among the features, compared with that score on judgements held out; `fits.py` as reconcile's, a `PGCompareModel` for each fit, `migrations/0002_models.py`, each model used past `COMPARE_LEARN_FROM` unless worse than the hand-set score by more than `COMPARE_LEARN_MARGIN` × √(held-out judgements the two call differently), over folds dealt by the answer (`pangloss_learn.compare_calls(stratified=, count_differences=)`), and only of today's signature; a fit that would lose a model the one in use has is written, not in use; nothing written when nothing is new since the newest fit (judgements, counts and a digest of the examples); `model`'s counts only to a reader logged in; `pangloss compare learn`/`status`, the admin job `compare_learn`); the pairs through near entities (6.4: `near.py`, `compare_near`, `?near=true` on the route, `pairs` then only those, and `near: {profile, k, floor, state}`): for each identifying entity X, the entities X′ `nearest` X by `COMPARE_PROFILE` (default reconciliation's; none without `pangloss-vectors`, which with `pangloss-reconcile` is imported only when installed), `COMPARE_NEAR_K`, above `COMPARE_NEAR` (a `COMPARE_PROFILE` refused at `initialise()` unless it weighs a part of `pangloss-names`; reconciliation's choice without one gives no such pairs), then the rule with X′ in X's place (`pairs.naming`), less the pairs by rule, the places below `COMPARE_MOST_PAIRS` shared among the near entities in turn, none through an X′ either statement names beside X, the verdict with X′ read as X (the other's fields and what it prescribes, either's source), only where neither `two` nor `nothing`; each statement in the route's JSON with its `source` and `prescribes`; an interface module (`itemSections.Compared`, asked only of classes it marks `extras.compared` through `hooks.definition_extras`; the page of two side by side; `listLabels.Similar`, each statement "Similar" lists labelled with its relation, from `?others=ID,...`, one transaction for all, never "superseded" there); a denial's liveness (6.7: its `Expectation`, else the library's proposers, `reading.judged_in`/`liveness`, only with `pangloss_library` installed, not a dependency) weighs a contradiction or tension, and a denial of someone likely or expected at an asserted event is `notable_absence`; `requires = {"cypher"}` |
| `packages/pangloss-network` | Network graphs (`implementation_docs/network.md`, how to use it `guide/network/`): the ego network of an item, read when asked for, nothing stored. `_network_meta = NetworkMeta(views=[EgoNetwork(name, source=, hops=)])` on a class of entities or documents, checked at `initialise()`, exported as `extras.network`; a view's edges come from a source (`Source`: `check`, `kinds`, `edges_at`, each given the class the view is declared on; one `Edge` for each pair and kind), which the package that owns the data supplies: `pangloss_derived.network.DerivedEdges(types=, classes=)`, the derived edges between two items of the view's class (`pangloss-derived[network]`; neither package's root imports the other; the source's module calls `pangloss_network.meta.install()` so that the views are checked after the derived classes are made); `walk.py` the hops, the limits and what they cut, with no database in it; `read.py` one read transaction; `GET /api/network/{type}/{id}` and `.../degrees` (how many each node of the last hop is connected to, which the page asks after the graph is drawn; a source's optional `degrees_at`); `NETWORK_MAX_NEIGHBOURS`, `NETWORK_MAX_NODES`, `NETWORK_MAX_EDGES`; an interface module (the link "Network" in an item's console, the page `/network/:type/:id` drawn with Sigma.js 4, the same graph as a list, a node's own network added by the button beside a selected node with a plus, and kept in `?open=`, the place `networkEdge` for what the edges' own module says of a line), the first with npm dependencies of its own; `requires = {"cypher"}` |
| `packages/pangloss-library` | Ready-made models (`WeightedAlternative`, `Likelihood`, `Identification`, `IdentificationByToolchain`, `IdentificationFromText`, `IdentificationByToolchainFromText` (`text`, what the source wrote, `Searchable(of="target")`, so a search of the class identified finds it by that, confirmed or not; the suggestion reads as it, `label_template="{text}"`), `SameEntity`; a class of suggestion is checked at `initialise()` against the class it becomes, `confirmed_as` (`check_confirmed_classes`; a field that takes a suggestion and not what it becomes is a warning, `check_fields_take_confirmed`), and is registered in `hooks.unconfirmed`), the marker `IdentityClaim()`, and the cluster of entities such claims join (`clusters`, `$same_as`); `Expectation` (`implementation_docs/expectations.md`: abstract, the project's class below it cites `statement` and `grounds`; only a statement its path denies or prescribes; editable; `expectations.proposers`, an app's functions whose proposal is kept with it, `computed_*`, and compared on read, "new evidence"; the first of them the library's guard of feasibility (`feasibility.py`: the marker `ExpectationMeta(excludes=[Excludes(entity, when, what)], fictional=)`, "impossible" only under every reading of the dates, "possible" under some, missing data not judged, stand-ins not judged, nothing counts years); the rules of expectation (`rules.py`: the same marker on a `DerivedEdge` class, `expects=`/`defeated_by=`, or `authority=True` over an order's degree; every proposer asked, `expectations.pick`: the guard's "impossible", else a rule's, else the guard's "possible"); `GET /api/expectations/{type}/{ref}` with the `proposal`; the section "How expected was it?", "Suggested" with its reasons as chips and "Judge as suggested", `extras.expectedBy`; seen from elsewhere, `absences.py`: an entity's notable absences, `GET /api/absences/{id}` and the section "Expected, and not there", and a document's denials of what could not have happened, `GET /api/impossible-denials/{id}` and the notice "Is it worth recording?") |
| `packages/pangloss-lsp` | The language server (diagnostics, quick fixes, completion, hover, hints, references, pending migrations), on `pangloss check`; its Zed and VS Code extensions (`implementation_docs/language-server.md`). A new refusal should name its `fix=` |
| `packages/pangloss-interface` | The web interface: a Python package holding a JavaScript workspace (`interface-core`, `interface-app`) |
| `packages/pangloss-framework` | Pangloss in one install (`pip install pangloss-framework`): no code of its own, only dependencies on the other packages, released with them at one version |
| `packages/pangloss-testing` | Live-database fixtures for either backend, the conformance suite, and the suite every part of similarity passes (`pangloss_testing.parts.PartSuite`, `implementation_docs/vectors.md`) |
| `packages/pydantic-meta-kit` | A clone of another repository, outside the workspace and **not used**: the copy in use is `pangloss_models.meta_kit` |
| `pangloss-demo/`, `sdk-demo/` | A finished project (a factoid model that uses nearly every feature); a script that uses its SDK |
| `e2e/` | Playwright tests of the built interface against a real API and database |
| `implementation_docs/` | The reference: design, status, measurements. Start at `implementation_docs/README.md` |
| `guide/` | Tutorials and how-tos for people using Pangloss. Start at `guide/README.md` |
| `TODO.md`, `implementation_docs/status.md` | What is outstanding; what works |

## Read the reference for the work in hand

Each is short and points on into `implementation_docs/`. Read the one that fits before you start; they hold the detail this page
leaves out.

| You are about to… | Read |
|---|---|
| Declare or change models, write payloads, search, write a migration, or use Pangloss in a project | [references/modelling.md](references/modelling.md) |
| Touch the model layer, a backend, Cypher, the API, the SDK, or write or change an add-on package | [references/architecture.md](references/architecture.md) |
| Touch anything under `packages/pangloss-interface`, an app's `interface/` module, or `e2e/` | [references/interface.md](references/interface.md) |
| Run anything: tests, servers, databases, uv, linters; or write docs or commits | [references/development.md](references/development.md) |

For the interface, the `solidjs-v2` skills in `.claude/skills/` hold the Solid 2.0 API; the interface reference here
holds what is particular to Pangloss.

## Rules that prevent the usual accidents

- **The tests empty the database on port 7687.** Never point a project you care about at it. The demo's data is on
  7688: do not run tests or experiments against it. For scratch work start a container on another port
  (`implementation_docs/large-data.md` shows how).
- **`uv sync --all-packages --all-groups --all-extras`**, always with all three: plain `uv sync` removes the other
  workspace members from `.venv`.
- **Stop a server by the process on its port** (`lsof -tiTCP:<port>`), never by a broad `pkill`: the user may have
  their own servers running.
- **Run `ruff format` on `packages/` only.** Formatting `pangloss-demo/` moves the `# type: ignore` of its generated
  stubs and rewrites its migrations.
- **Solid 2.0 only, Tailwind only** in the interface: no Solid 1.x or React idioms, no hand-written CSS.
- **An item shown as a reference in the interface is a `ReferenceChip`**, everywhere, unless the user says otherwise.
- **Do not edit `.pangloss/interface/` in a project**: every command writes over it. The source is in the package.

## Before a change is finished

- `./run_tests.sh` passes (ruff, `ty`, the packages on Memgraph, Neo4j, e2e), or the part you ran and the part you
  did not are both stated. `--no-neo4j` and `--no-e2e` skip those runs; other arguments go to pytest.
- A change to how storage behaves has a conformance test, and works on both backends.
- The docs say what is now true: the page of the feature (with its marker), `implementation_docs/status.md`, the guide if what a user
  types changed, `TODO.md` if an item is done.
- An interface change has its row in `e2e/COVERAGE.md`, its fixed text as `t()` slots with translations, and has been
  loaded in the dev build (`e2e/test_dev_mode.py`), which stops on errors the production build lets through.
- A change to the demo's models has a migration, and its stubs made again (`../.venv/bin/pangloss make-stubs`, from
  `pangloss-demo/`).
- **This skill still tells the truth** (next section).

## Keeping this skill current

This skill is part of the repository (`.claude/skills/pangloss/`) and is kept as the code is: a change that makes it
wrong is not finished until the skill is corrected, in the same commit.

Update it when a change is one a newcomer would need to be told about:

- a package is added, removed, renamed or changes its job;
- a new kind of model, field, `Meta` option or hook, or one of the "not supported" things becomes supported;
- a design decision is made or reversed (how backends are abstracted, what the core may know, how apps attach);
- a convention changes (commands, ports, test layout, the docs' markers, the interface's stack or rules);
- something here turned out to be wrong, or a trap cost real time and will catch the next agent too.

Do not add: the status of work in progress, the history of how something came to be, or detail that a page of `implementation_docs/`
already holds (link to the page instead). The skill should stay short enough to read before starting work: prefer
replacing a sentence to adding one, and put detail in a reference file, not in this page.

After editing it, and whenever packages or docs are added, moved or renamed, run the check, which finds paths that no
longer exist and packages the skill does not mention (`./run_tests.sh` runs it too):

```sh
python3 .claude/skills/pangloss/scripts/check_skill.py
```
