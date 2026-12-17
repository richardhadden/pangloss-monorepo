# The packages, and where each is explained

Pangloss is a [uv workspace](https://docs.astral.sh/uv/concepts/projects/workspaces/) of packages under `packages/`.
Some are always needed; the rest are **optional apps**: you add their name to `INSTALLED_APPS` and they add models,
routes, commands or interface pages. Python 3.15 is required throughout.

## Always

| Package | What it is for | Guide |
|---|---|---|
| `pangloss-core` | Settings and logging shared by everything | [Settings](settings/README.md), [Logging](logging/README.md) |
| `pangloss-models` | The base classes (`Document`, `Entity`, …), the generated models, export, type stubs, the migration planner | [Getting started](getting-started/README.md), [Checking data and methods](validation/README.md), [Migrations](migrations/README.md) |
| `pangloss-memgraph` **or** `pangloss-neo4j` | The database | [Choosing and running a database](backends/README.md) |
| `pangloss-cypher` | What the two database packages share. Installed with either; nothing to set | [The database abstraction](../implementation_docs/database-abstraction.md) |
| `pangloss-users` and `pangloss-api` | Users, logins, tokens and the REST API | [Users, logins and the API](accounts/README.md) |
| `pangloss-cli` | The `pangloss` command | [The command line](cli.md): every command, by package |

## Optional apps

| Package | `INSTALLED_APPS` | What it adds | Guide |
|---|---|---|---|
| `pangloss-sdk-server` | `pangloss_sdk_server` | Builds and serves a package of your models for scripts | [The SDK](sdk/README.md) |
| `pangloss-history` | `pangloss_history` | Every version, diffs, restore | [History](history/README.md) |
| `pangloss-review` | `pangloss_review` | Documents are checked before they are published; comments | [Review](review/README.md) |
| `pangloss-dates` | (import its types) | Uncertain dates, ranges, periods, recurrence; Julian and Gregorian | [Dates](dates/README.md) |
| `pangloss-calendar` | `pangloss_calendar` | What is on a day, a month, a year; feasts and Easter | [Calendar](calendar/README.md) |
| `pangloss-typology` | `pangloss_typology` | Vocabularies of types in a hierarchy | [Typology](typology/README.md) |
| `pangloss-derived` | `pangloss_derived` | Rules that derive relations (person-to-person networks) from documents, kept up to date in the background | [Derived relations](derived/README.md) |
| `pangloss-zotero` | `pangloss_zotero` | A Zotero library kept as sources and subjects | [Zotero](zotero/README.md) |
| `pangloss-rdf` | `pangloss_rdf` | Every item as RDF, an ontology made from the models, mixins for CIDOC-CRM | [Exporting as RDF](rdf/README.md) |
| `pangloss-criteria` | `pangloss_criteria` | Matches criteria, being built: `MatchesCriteria[T]`, someone a source describes and does not name, as a stored search linked to everyone it fits; `CriteriaMeta(allowed=True)` on an entity class offers it wherever such an entity goes | [Matches criteria](../implementation_docs/matches-criteria.md) (reference: its "As built" says how far) |
| `pangloss-vectors` | `pangloss_vectors` | Similar items: a vector for each document and entity, the section "Similar" on every item's page, `GET /api/NAME/{id}/similar`, a worker that keeps the vectors current | [Similar items](vectors/README.md) |
| `pangloss-fastrp` | `pangloss_fastrp` | The graph part of similar items (with `pangloss-vectors`): alike by what an item is connected to. Needs numpy and scipy | [Similar items](vectors/README.md) |
| `pangloss-names` | `pangloss_names` | The name part of similar items (with `pangloss-vectors`): alike by name, spellings and variants of a name near each other; a search by a name (`pangloss names search`). In a profile only if the profile weighs it (`{"name": 1, "graph": 0.25}`). Needs numpy | [Finding people by name](vectors/names.md) |
| `pangloss-dates-vectors` | `pangloss_dates_vectors` | The time part of similar items (with `pangloss-vectors` and `pangloss-dates`): alike by when, dates that overlap near each other and dates years apart not. In a profile only if the profile weighs it (`{"graph": 1, "class": 0.1, "time": 0.5}`). Needs numpy | [Finding the other reports of an event](vectors/time.md) |
| `pangloss-reconcile` | `pangloss_reconcile` | Who an unidentified person in a document may be (with `pangloss-vectors` and its parts): the people a mention may be, best first, scored by name and by the company it keeps, over the API for a user logged in (`POST /api/reconcile/candidates`, `GET /api/reconcile/candidates/{id}`), with the people each candidate is named with in the same documents; in review's reconcile dialog, the best of them under "Suggested", each with Choose. Learns from what people choose (`pangloss reconcile learn`). Pangloss's own toolchain: a worker that puts a suggestion of who a mention is in its place in an unpublished document, for a person to confirm in review (off unless `RECONCILE_SUGGEST_ON_SAVE` or a save's `?suggest=true` says so; `pangloss reconcile suggest` for what is stored), with your own function to decide if you set one (`RECONCILE_SUGGEST_WITH`). The worker needs `pangloss-library` for the suggestions it writes (or a class of your own with the same fields, `RECONCILE_SUGGEST_AS`). Three migrations (`pangloss migrate`). Being built: not yet measured at size | [Reconciliation](vectors/reconcile.md), [reference](../implementation_docs/reconcile.md) |
| `pangloss-network` | `pangloss_network` | Network graphs: the ego network of an item (it, what is one connection away, what is two) on a page of its own, drawn with Sigma.js, from the link "Network" in the item's console. `NetworkMeta(views=[EgoNetwork(...)])` on a class says which; the edges come from a source, of which there is one, `pangloss_derived.network.DerivedEdges` (derived relations). Read live, nothing stored; `GET /api/network/{type}/{id}`. Needs a Cypher database. No migrations | [Network graphs](network/README.md), [reference](../implementation_docs/network.md) |
| `pangloss-compare` | `pangloss_compare` | Comparison of statements: for a statement, the others that tell of the same event and how each stands to it (agrees, contradicts, carried out, breached...), read through their semantic spaces; `CompareMeta` on a class says which fields say which event; `GET /api/compare/{type}/{id}`; the section "Compared" on a statement's page, the page of two side by side, "Similar" labelled by relation; people's judgements (your class below `EventJudgement`), and learning from them (`pangloss compare learn`). Pairs through near entities with `pangloss-vectors` and `pangloss-names`. Needs a Cypher database. Four migrations (`pangloss migrate`). Being built: not yet measured at size | [Where sources agree and where they do not](compare/README.md), [reference](../implementation_docs/compare.md) |
| `pangloss-library` | `pangloss_library` | Ready-made models: `WeightedAlternative`, `Likelihood` (alternatives whose shares add up to 100); `Identification` and a toolchain's suggestion, `IdentificationByToolchain`, which review lists until a person confirms it; `IdentificationFromText` and `IdentificationByToolchainFromText`, which keep the name as the source wrote it (`text`); `SameEntity` (two entities said to be one). Five migrations (`pangloss migrate`); a field that takes `Identification[...]` takes the classes below it, so adding or upgrading the library gives your own app a migration too | [Shares](../implementation_docs/shares-plan.md), [duplicate entities](../implementation_docs/entity-identity.md) (reference) |
| `pangloss-interface` | `pangloss_interface` | The web interface | [The interface](interface/README.md) |
| `pangloss-admin` | `pangloss_admin` | The page `/admin`, for admins: users, and long-running jobs such as an RDF dump | [The admin page and its jobs](admin/README.md), [reference](../implementation_docs/admin.md) |

## Libraries other packages use

| Package | What it is for | Guide |
|---|---|---|
| `pangloss-learn` | Fits a weighted model from people's decisions (a logistic regression in numpy) and compares it with a hand-set score. Not an app: nothing to add to `INSTALLED_APPS`; `pangloss-reconcile` and `pangloss-compare` depend on it | [Learning](../implementation_docs/learn.md) (reference) |

## Used from outside a project

| Package | What it is for | Guide |
|---|---|---|
| `pangloss-sdk` | The client: your models' functions as requests to a server. Needs no database driver and no web framework | [The SDK](sdk/README.md) |

## In your editor

| Package | What it is for | Guide |
|---|---|---|
| `pangloss-lsp` | The language server: a mistake in a model shown at its line, quick fixes, completion of the `Meta` options, hover. Extensions for Zed and VS Code | [Finding mistakes in your models](language-server/README.md), [reference](../implementation_docs/language-server.md) |

## For people building packages

What an app or an add-on can hook into, with an example from a real package for each: [Extending Pangloss](extending/README.md).

| Package | |
|---|---|
| `pangloss-testing` | Fixtures for an add-on's tests that need a live database, on Memgraph or Neo4j. [Backends](backends/README.md#tests-of-add-on-packages) |
| `pydantic-meta-kit` | A separate repository, cloned here for reference and excluded from the workspace. `pangloss_models.meta_kit` is the copy Pangloss uses |

## Across packages

[Searching](search/README.md) (lists, autocomplete, structured search) is built into the models and the API, and works the
same over the SDK.

The dependency picture is in [Packages](../implementation_docs/packages.md).
