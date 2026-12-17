# Mutation testing 🚧

Written 2026-11-18. What mutation testing has been run on, what it found, what was done about it, how to run it
again, and what to check next. The work is on branch `mutmut-test`.

## Contents

- In short
- What it is, and what the numbers mean
- How to run it
- pangloss-dates
- pangloss-models: search checking and label templates
- pangloss-cypher: the write plan, build_tree, fragments
- pangloss-models: literals, merging, write checks, citations
- pangloss-models: migrations
- pangloss-models: search checking, second round
- pangloss-history
- pangloss-derived: checking rules
- pangloss-rdf
- pangloss-cypher: the search query, against the database
- pangloss-dates: rules and `on_day`, against the database
- pangloss-derived: the query of a rule, against the database
- Traps
- What is left in the two modules
- What to check next
- The interface, with Stryker

## In short

| Module | Mutants | Survived before | Survived after | Score after | Run time |
|---|---|---|---|---|---|
| pangloss-dates (pure modules) | 1626 | 125 | 26 | 98.4% | ~1 min |
| pangloss-models `search.py`, `search_where.py`, `label_templates.py` | 3427 | 789 | 507 | ~84% | ~7 min |
| pangloss-cypher `write_plan.py`, `build_tree.py`, `fragments.py` | 651 | 194 | 20 | 97% | ~10 s |
| pangloss-models `literals.py`, `merging.py`, `write_checks.py`, `citations.py` | 1283 | 229 (+413 with no test) | 132 (+36) | 87% | ~4 min |
| pangloss-models `migrations/` (diff, changes, planner, reverse, affected, state) | 3972 | 926 | 565 | 85% | ~5 min |
| pangloss-models search, second round | 3410 | 500 | 412 | 87% | ~8 min |
| pangloss-history `upgrade`, `diff`, `draft`, `summary`, `view`, `restore`, `store` | 1689 | 312 | 242 | 84% | ~1 min |
| pangloss-derived `check`, `compile`, `declare` | 2431 | 883 | 431 | 80% | ~3 h (with the documents tests) |
| pangloss-rdf `convert`, `uris`, `literals`, `ontology`, `resolve`, `negotiate`, `terms`, `fields` | 2009 | 74 | (tests added after) | 96% | ~40 min |
| pangloss-cypher `search_query.py`, with 13 live conformance files on Memgraph | 630 | 149 | (tests added after) | 76% | under an hour, one mutant at a time |
| pangloss-dates `rules.py`, `query.py`, with the dates' live tests | 239 | 95 (most hidden by a cache) | 14 | 94% | ~10 min, one mutant at a time |
| pangloss-derived `compile.py`, with the derived live tests (and Neo4j by hand) | 368 | 82 (153 "timeouts" rerun by hand) | 57, all equivalent | 85% | ~2.5 h + ~2.5 h of reruns, one mutant at a time |
| interface `schema/clipboard.ts`, `searchForm.ts`, `whereToForm.ts` (Stryker) | 2260 | 441 (+31 with no test) | 360 (+7) | 84% (91%, 92%, 77%) | ~1 to 2.5 min each |

- In **pangloss-dates** the arithmetic was mostly well tested, but by samples. Two slips that are wrong in only a
  few years or days would have passed: one in Gregorian Easter (9 years in 14,800) and one in `from_jdn` (37 days,
  28 February in century years before 1 AD). Every year is now checked. A wrong plural ("Easter + 1 days") was
  found and fixed.
- In **pangloss-models** the checking of search patterns had real gaps:
  - None of the limits that keep a search of a client small was tested at its edge. A mutant that reset the
    count of conditions survived.
  - A field after `$all`, `$any_of` or `$not` could be skipped without a test failing.
  - `$incoming` had no unit test, and has no conformance test against a database.

  Running the live conformance tests of search as well killed only about 13 more mutants, so these gaps are not
  covered elsewhere.
- In the **later modules** (all with no database):
  - **A bug in pangloss-history:** the upgrade of a stored version compared each value's class with
    `AlterRelationTarget.removed`, which the planner writes as option keys (`entity:Person`). Nothing ever matched:
    a version referring to a class a relation can no longer be to was restored with no problem reported. Its unit
    tests built the change by hand, with plain class names. Fixed (commit `c60530bc`).
  - **A bug:** `WithCertainty[str] | None` crashed `initialise()` with a `TypeError` (`AnnotatedValueFieldDefinition`
    has no `optional`). It was then refused with a `PanglossModelError` that said what to write instead; since
    2026-12-16, by the user's decision, it is allowed (`implementation_docs/models.md`, "AnnotatedValue").
  - **A wrong message:** `list[str | None]` was told to write `` `list | None` ``. It now says `` `list[str] | None` ``.
  - **A reversal was checked only on the models' state**, which ignores much of what the data operations use. The
    migration tests now check that undoing the undoing gives back the changes found.
  - **Duplicated code:** the export described literal types itself, in parallel with `literals.export_type`. It now
    calls it, and the demo's export is unchanged byte for byte.
  - **Dead code:** a parameter that was always `True`, a field always `False`, an unused argument passed through
    three functions, a list computed and thrown away.
  - The write plan, the JSON of merges, `@before_create`/`@before_update`, the ownership of a migration's changes
    and what is read after one had no unit tests. They were reached only through the live tests, or not at all.
- **Refusal tests that do not match the message hide missing checks.** Several cases were refused by an earlier
  check, not the one they were meant to test. The refusal tests of both modules now match the message.

## What it is, and what the numbers mean

A tool makes many small changes to the code (a *mutant* each: `>` to `>=`, `and` to `or`, `+ 1` to `+ 2`, a
`continue` to a `break`, an argument to `None`) and runs the tests against each.

- **Killed:** a test failed. The tests would notice that mistake.
- **Survived:** every test passed. No test checks that behaviour.
- **No tests:** no test that was run reaches the code. Here that is usually code tested by another package's tests,
  which were not in the run.

A survivor is one of three things:

- **A real gap:** worth a test.
- **Equivalent:** the change makes no difference to any input (`(x - 15) % 30` and `(x + 15) % 30`). Nothing to do.
- **Wording only:** the text of an error message. Worth catching only where the message is what a user reads, or
  where matching it is what proves the right check refused.

Line coverage says the code ran. Mutation testing says whether a test would notice it being wrong.

## How to run it

The tool is **mutmut** (3.10; the trial was on 3.8.1), a dev dependency of the workspace (the root `pyproject.toml`'s
group `dev`), so `uv sync --all-packages --all-groups --all-extras` installs it. It runs on Python 3.15 (it needs
`libcst`, which has wheels). It is **not** part of `run_tests.sh`, and is run by hand.

Each package tried has its configuration as `[tool.mutmut]` in its own `pyproject.toml` (pangloss-dates, -models,
-cypher, -derived, -history, -rdf), in mutmut's current keys: `source_paths = ["src"]` (copied whole into `mutants/`),
`only_mutate` (the modules mutated), `pytest_add_cli_args_test_selection` (the tests) and `pytest_add_cli_args`. Each
holds the run with no database (the first of the package's groups below); the others are changed in by hand, from
this page (mutmut reads one configuration, and takes no file of it on its command line). Run from the package's
directory:

```
rm -rf mutants
../../.venv/bin/mutmut run --max-children 8
../../.venv/bin/mutmut run "pangloss_dates.easter*"     # only some mutants (the run of every test is still made first)
../../.venv/bin/mutmut results          # the mutants and what became of each
../../.venv/bin/mutmut show <name>      # the change a mutant made
../../.venv/bin/mutmut browse           # all of it, interactively
```

mutmut copies the package into `mutants/`, changes the copy, and runs pytest there. `mutants/` is ignored by git, by
ruff and ty (which follow `.gitignore`) and by pytest (`norecursedirs`), but **delete it before running
`run_tests.sh`** all the same: it is a whole copy of the package.

Tried on 2026-12-16 with mutmut 3.10.0, from `packages/pangloss-dates`: `mutmut run --max-children 8
"pangloss_dates.easter*"` made 1635 mutants of the ten files configured, ran the 266 tests that need no database once
(in about 17 s in all), and of the 118 mutants of `easter.py` 115 were killed and 3 survived (among them `(b + 8) //
25` to `(b + 9) // 25`, which this page counts as equivalent).

The configuration of pangloss-dates (the modules `julian.py` and `gregorian.py` of the trial are now the packages
`julian/` and `gregorian/`, the opt-in apps of each family):

```toml
[tool.mutmut]
source_paths = ["src"]
only_mutate = [
    "src/pangloss_dates/julian/__init__.py",
    "src/pangloss_dates/julian/models.py",
    "src/pangloss_dates/gregorian/__init__.py",
    "src/pangloss_dates/gregorian/models.py",
    "src/pangloss_dates/easter.py",
    "src/pangloss_dates/bounds.py",
    "src/pangloss_dates/calendar.py",
    "src/pangloss_dates/recurrence.py",
    "src/pangloss_dates/edtf.py",
    "src/pangloss_dates/labels.py",
]
pytest_add_cli_args_test_selection = ["tests"]
pytest_add_cli_args = ["--ignore=tests/live", "-p", "no:cacheprovider", "-q"]
```

The runs of the trial that are not the configured ones, to put in place of a package's `[tool.mutmut]` (the keys not
given stay as they are):

- pangloss-dates, against the database: `only_mutate = ["src/pangloss_dates/rules.py", "src/pangloss_dates/query.py"]`,
  `pytest_add_cli_args_test_selection = ["tests/live"]`, `pytest_add_cli_args = ["-p", "no:cacheprovider", "-q"]`, run
  with `--max-children 1`.
- pangloss-derived, against the database: `only_mutate = ["src/pangloss_derived/compile.py"]`,
  `pytest_add_cli_args_test_selection = ["tests/live"]`, at `--max-children 1` (and `timeout_multiplier`: see Traps).
- pangloss-cypher, the search query against the database: `only_mutate = ["src/pangloss_cypher/search_query.py"]`,
  `also_copy = ["conformance"]` with the symlink below, and `pytest_add_cli_args_test_selection` the files
  `conformance/test_search_live.py`, `test_search_edges_live.py`, `test_search_incoming_live.py`,
  `test_search_wrappers_live.py`, `test_search_everything_live.py`, `test_list.py`, `test_optional_objects.py`,
  `test_literal_types.py`, `test_unpublished_live.py`, `test_published_without_review.py`, `test_query_costs.py`,
  `test_creators.py`, `test_write_checks_live.py` (each as `conformance/<name>`).
- pangloss-models, the other groups (literals, merging, write checks, citations; the migrations): `only_mutate` their
  modules, `pytest_add_cli_args_test_selection` the test folders named in their sections below.

**With tests that need a database.** mutmut does not take a test file by its absolute path (the test ids come out
as `::test_...` and the run stops at once). To run conformance tests, re-export them from a folder in the package.
The scratch folder `packages/pangloss-models/mm_live/` (untracked) has a `conftest.py` with
`from pangloss_testing.conformance.conftest import *` and, for each test file, a `test_mm_<name>.py` with
`from pangloss_testing.conformance.test_<name> import *`. Add `mm_live` to `also_copy` and the files to `pytest_add_cli_args_test_selection`.

All mutants then share the one test database, so they must run one at a time (`--max-children 1`). That took an hour
for the 3427 mutants of pangloss-models. Nothing else may use `:7687` meanwhile: no database tests and no e2e.

**The TypeScript side.** The tests of an interface module (`pangloss_dates/interface`) have no `node_modules` of their
own. Copy the module to a scratch folder, symlink `node_modules` to `pangloss-demo/.pangloss/interface/node_modules`,
and run `./node_modules/.bin/vitest run` and `./node_modules/.bin/tsc --noEmit -p tsconfig.json` there. For Stryker,
see "The interface, with Stryker" below.

**Sorting the survivors.** Hundreds of survivors cannot be read one by one. A short script (it was in `/tmp`, not
kept) dumped `mutmut show` for each survivor and sorted them into wording-only changes (only a string literal
differs) and changes of logic, counted by function. That gives the list to work through.

## pangloss-dates

Mutated: `julian`, `gregorian`, `easter`, `bounds`, `calendar`, `recurrence`, `edtf`, `labels`, against the 219 tests
that need no database (under a second). Left out: `models`, `dateable`, `rules`, `query` (slow, or need the database).

Found, and now tested:

- **Gregorian Easter** (`easter.py`): `// 451` → `// 452` is wrong in 9 years of the range (−3770, −3743, …, 3165).
  Now checked against Knuth's method (*The Art of Computer Programming*, 1.3.2, exercise 14) in every year from
  −4799 to 9999. The two are worked out differently and agree in every year.
- **`from_jdn`** (`calendar.py`): `274277` → `274278` is wrong on 37 days (28 February read as 29 in century years
  such as −4700). The round trip was sampled every 997 days. Now 1 January, 28 February, the last day of February,
  1 March and 31 December of every year are checked, in both calendars, in under a second.
- **`Bounds.contains`**: neither end was tested as inside.
- **Recurrence:**
  - Every test used `interval=2`, which cannot tell `year - anchor` from `year + anchor`. Now intervals of 3 and 5.
  - The anchor's year and month are read in the rule's calendar (1 January 1501 Gregorian is still 1500 in the
    Julian).
  - The weeks counted from the end of a month count in its own calendar (Julian February 1500 has 29 days).
  - The ends of the accepted ranges (`month=12`, `nth=±5`, `leap_shift` on the 28th).
  - A rule on Easter with weekdays was never refused for that reason.
- **EDTF:**
  - What is not read: negative years with unspecified digits, open-ended sets, Level 2 seasons.
  - Level 2 intervals.
  - The precision of unspecified digits and of sets, and `uncertain` on a set.
  - Padding carried into the members of a set and the ends of an interval.
  - The error for an interval with a day its calendar does not have.
- **Labels:**
  - Plurals ("every 2 weeks"), negative Easter offsets, lists of weekdays.
  - A month alone, values out of range, a recurrence that names no day.
  - The same cases are in `interface/src/format.test.ts` (the two are kept in step by hand), and both give the
    same.
- **Fixed:** "Easter + 1 days" is now "Easter + 1 day", in Python and in the interface. There is a new key,
  `date_from_easter_one_day`, in en/de/fr, as `date_unit_week`/`date_unit_weeks` are kept apart.

The 26 left:

- About 10 are wording only.
- About 8 are equivalent. For example `n >= 0` in `nth_weekday`, where 0 is refused first; `(b + 9) // 25` in
  Easter, which gives the same Easter in every year of the range; `getattr(x, "negative", True)` where the
  attribute is always there.
- About 8 are code that cannot be reached. python-edtf 5 parses `15XX-03` and `1500-XX-03` as
  `PartialUnspecified`, so two branches of `_unspecified` and the empty-set check never run. They are kept, in case
  a later python-edtf parses these forms differently.

## pangloss-models: search checking and label templates

Mutated: `search.py` (the checking of a search pattern against the models: what keeps names that are not fields
of the models out of the Cypher text), `search_where.py` (the `Where` classes and what the interface is told of
patterns), `label_templates.py`. They were run against the five search and label test files, which take under 5
seconds together.

| Run | Tests | Killed | Survived | No tests |
|---|---|---|---|---|
| 1 | the unit tests | 2409 | 789 | 224 |
| 2 | and the live conformance tests of search and label templates | 2434 | 776 | 212 |
| 4 | the unit tests, with the new tests | 2696 | 507 | 217 |

767 of the 776 survivors of run 2 had survived run 1. The live tests do not cover these gaps.

Found, and now tested (commit `c565fd10`):

- **The limits, on both sides of each:**
  - nesting depth (`MAX_DEPTH` 50, counted through `$not`, `$all` and `$any_of`);
  - the lists of `$all`, `$any_of`, `$somewhere` and `$incoming` (one to `MAX_VALUES` 100);
  - `$spaces`;
  - fields in one pattern (`MAX_CONDITIONS` 20);
  - conditions in a whole search (`MAX_EXPRESSIONS` 500);
  - patterns for what a relation points at (`MAX_PATTERNS` 50).

  The conditions of a step of `through` count as conditions; only an edge counts as a pattern.
- **Fields after a combinator:** `continue` → `break` after `$all`, `$any_of` or `$not` survived. Such a field would
  have been left out of the search. Now each combinator is followed by a field that must be checked.
- **Where a field is named:** a field inside `$all`, `$any_of` or `$not` is named as it is in the error. The head
  properties (`published`, `review_status`) can be asked inside a combinator.
- **`$incoming`** (new file `tests/test_search_incoming.py`):
  - what it is checked to;
  - by any relation that can point at the entity, or by one;
  - an abstract class by the relations of its kinds;
  - wrapped or not, and `through`;
  - each refusal, with its message;
  - the limit.
- **Values:**
  - `starts_with` is lowercased (`.lower()` → `.upper()` survived);
  - `contains` needs text;
  - a bad value, or an empty or too long list, is named where it is (`pages.in`, `sender.is_any`);
  - the items of a `list[Decimal]` are compared as floats.
- **Relations:** every checked condition of a relation names its field and carries `through` and the steps;
  `$any` can pass through wrappers.
- **`export_search_patterns`** (what the interface makes its TypeScript types of patterns from) is compared exactly
  for a small set of models, and the yes-or-no keys an app adds (`flag`, `offered_for`) are named for the right
  classes.
- **Label templates:**
  - each filter, and each on nothing;
  - values as text (whole floats as JavaScript writes them, true/false, an annotated `{value, certainty}`);
  - a written label before what a thing holds;
  - a reified relation without a template as what it holds;
  - formatters (registered, missing, giving nothing);
  - escapes, inside and outside the text of a filter;
  - more templates that cannot be read;
  - `LabelTemplate()` and `Formatter("bad")` refused;
  - a root that looks like a reference is still worked out;
  - the schema made again for other models and kept for the same;
  - the path of a nested label that its template gives nothing for.

## pangloss-cypher: the write plan, build_tree, fragments

Mutated: `write_plan.py`, `build_tree.py`, `fragments.py`, against their three test files (0.5 s). Commit `6d5f18b2`.

Found, and now tested:

- **The write plan:**
  - embedded objects;
  - annotated values (one, and a list);
  - generic wrappers whose type variable the field gives (`Proxy[Place] | Identification[Person]`);
  - `KeepOnMerge` on a reference and on an entity a document names to be made;
  - the `meta` of a nested node (who made it, who updated it, when, kept on an update);
  - what installed apps put on a new head node, with the review status the document asks for;
  - an entity's URLs, in order;
  - a reference matched once but checked each time;
  - an entity's own tree, written only where it is new.
- **`build_tree`:** the order of a list by `pg_position`, and `GraphFragment`.
- **`fragments`:** the conditions that installed apps add (`counted`, `counted_edge`), `listed` and `only_used`.

Removed, as dead code: the `is_new` parameter (always true), `NodeToWrite.is_entity` (always false), and the edge
properties of an embedded object (it has no edge model).

The 20 left: `getattr` defaults, `typing.cast`, and one that depends on the order of a set (`resolve_type_var_options`).
The Cypher text of `fragments` is checked only by the live tests.

## pangloss-models: literals, merging, write checks, citations

Mutated: `literals.py`, `merging.py`, `write_checks.py`, `citations.py`, against `tests/initialisation`,
`tests/migrations`, `tests/export` and the files of the three others. Commits `f5be137b`, `aad02278`, `bff823ae`.

- **Literals:**
  - `codec_for_value` is exact for the natives (a `ByteSize` is stored as an `int`; a date is not taken by the
    decimal's codec);
  - a package's codec is asked first;
  - the refusals of `Literal[...]`;
  - `storage_descriptor` and `python_type_of_storage`.

  `Exporter.describe_type` was a second copy of `export_type`. It is now one function, given a callback for the
  enums it meets.
- **Merging:**
  - `to_wire` and `from_wire` had no test. They now go round for every result, with payloads in camelCase, payloads
    no longer of their class, and a wire without a field.
  - The label and lists of one side only, `DBField`s, what makes two items of a list the same (bare references,
    maps, wrappers, `meta`), abstract survivors, the order of the classes that are both.
  - `related` in `survivor_class` could not change the result, and is removed.
- **Write checks:** `nodes_of`, `check_before_create` and `check_before_update` with no database: the order, the
  previous version, where a refusal is, one read of the head.
- **Citations:** generic documents cited by their base, a citation with `protect = False`.

Left: mostly `getattr` defaults, and the field defaults of the citation node classes, which the live tests use.

## pangloss-models: migrations

Mutated: `diff`, `changes`, `planner`, `reverse`, `affected`, `state`, against `tests/migrations` (4 s). Commit
`0900eb35`.

- **The biggest gain was one check, not many tests.** `changes()` in `tests/support/migration_support.py` replays
  each change found, and its reversal, on the snapshot. The snapshot ignores much of what the database operations
  use, such as the labels an `AlterModelLabels` adds and removes, or the edges of an `AlterParentFields`. A reversal
  could get those wrong and pass. Now **undoing the undoing must give the changes found**, except for the answers a
  person gives (`default`, `keep`, `on_narrowing`), which a reversal fills with the careful choice.
- **Changes of a field:**
  - one annotated value or a list of them;
  - a list's items;
  - an embedded field's union and its `| None`;
  - literals moved into an embedded object only if they keep their type, and only from the same model.
- **Renames:** confirmed renames that no longer fit the models are left out (each kind).
- **Narrowed fields:** a field that another comes to narrow is absorbed; one no longer narrowed comes back.
- **What is read after a migration:** what holds an annotated value, a union of embedded objects or a wrapped
  document; the entities of each changed relation; hand-written steps that say what they touch.
- **The app a change belongs to:** `owner_of`, `structure_owner`, `app_of_module`.
- **Indexes and constraints in the state:** the snapshots of the tests have none.
- **Removed:** `uncovered_required` (computed and discarded), and an argument passed through three functions and
  never used.

Left, 565 (406 change logic):

- `_replace_back`, `_add_structure` and `_remove_structure` (52) are made when `INVERSES` and `HANDLERS` are built at
  import, so their mutants never take effect (see Traps).
- `planner.split_app` (22) and `split` (9): the two-step migrations of apps whose new models need each other.
- `affected_models` (24): mostly defaults of `.get`, and `continue` → `break` where only one change is given.
- The inverses of `RunCypher`, `RunPython` and `ChangeWrapper` (25): changes made by hand, which `changes()` never
  finds.
- The rest are wording, and `.get` defaults.

## pangloss-models: search checking, second round

Commit `a49052d6`. The `continue` → `break` gap of the first round was also after `$any`, `$mentions`, `$somewhere`,
`$incoming` and an app's key: a field after one of them is now checked in a test. Also: an app's key is given where
it is and refused for other kinds; `$spaces` accepted; the depth limit through `$all` and `$any_of` at its edge; the
fields an app adds to the `Where` classes; the message for a class that is never searched. New shared label cases
(Python and the interface's Vitest, which agree): paths through a reified relation and a semantic space, annotated
values. `parse_where` checked `isinstance(value, Condition)` before `Condition.model_validate`, which returns an
instance as it is: removed.

Left: mostly rule variables (`Var`, `$is`), tested in pangloss-derived.

## pangloss-history

Mutated: `upgrade`, `diff`, `draft`, `summary`, `view`, `restore`, `store`, against the tests that need no database
(0.1 s). Commits `c60530bc`, `6da6f032`.

- **The bug above** (narrowed relations). The upgrade now decides as the database's migration does: a value stays if
  one of its class's labels is among the classes the change's `options` allow.
- **The problems an upgrade reports were checked by kind and path only, on one node.** New tests use a document with
  nested nodes and a reference, and compare each problem whole (model, field, path, old value, message), for added,
  removed and narrowed fields, removed enum members, cardinality and type changes.
- `restore.merged_problems` and `migrations_after` with a squashed migration had no unit test.

Left: `view` (24), and the log lines of `apply_migrations`.

## pangloss-derived: checking rules

Mutated: `check.py`, `compile.py`, `declare.py`, against the tests that need no database. Commit `ceb8ec0f`.

- Without `test_derived_documents.py` (23 s, which makes the run take hours) 883 survived. With it, and the new
  tests, 431: the documents tests cover the sources and cycles of derived documents.
- **Each refusal of a rule now has a test with its whole message**: no head and body, an abstract class, no pattern,
  a variable not of the rule, a value of the wrong class in the head, a pattern that is no model's `Where` or cannot
  be read, a variable in no pattern, `unordered` of values or of one variable. Also the warning for a variable used
  once, and a body that is not the same swapped because of a filter on one end.
- **Dead code:** the refusal of a head relation given no variable could not be reached (`Derive` refuses it first, as
  "the head is not right"). Removed.

Left: `compile.py` (the Cypher of a rule, tested by the live tests: see "the query of a rule" below) and wording.

## pangloss-rdf

Mutated: `convert`, `uris`, `literals`, `ontology`, `resolve`, `negotiate`, `terms`, `fields` (1.4 s of tests). Only 74
survived. The gaps were in the ontology: the properties of embedded objects, annotated values and maps (`TypedDict`,
and one inside another), a property's comment, and the ontology's own `versionInfo`; and a browser sent to the text
of the ontology and the dataset. Tests added.

## pangloss-cypher: the search query, against the database

Mutated: `search_query.py`, the Cypher of a structured search, which only the live tests reach. The tests were the
conformance files that search (the five `test_search_*_live.py`, and `test_list`, `test_optional_objects`,
`test_literal_types`, `test_unpublished_live`, `test_published_without_review`, `test_query_costs`, `test_creators`,
`test_write_checks_live`: 108 tests, 19 s), on the test Memgraph, at `--max-children 1`. 630 mutants, 149 survived,
in under an hour: a mutant the tests kill stops at its first failure (`-x`), so only survivors cost the whole run.

- **A bug:** `Rel(exists=True, edge=...)` of a relation through wrappers counted an edge *into a wrapper* inside the
  last one. "Kate identified, likely" (an alternative whose option is an identification of Kate, with a share of 90)
  was found by `exists` with `Share.Where(percent >= 60)`, while `is_=kate` with the same edge was rightly not: the
  edge that reaches Kate is the identification's. The path's end is now refused if it is a wrapper, as the other
  operators' tests of the target already did (both backends: Neo4j's compiler uses the same `reaching` for
  `exists`). The test of it was the one survivor that looked equivalent and was not.
- **The order of the results was never checked.** The one test of `order_by` asked for an order the label gives too,
  so dropping the order, descending, the lower-casing of text and the path into an embedded object all survived.
  `test_the_order_of_the_results` now orders by text (whatever its case), a number, a field of an embedded object,
  each both ways, with nodes without a value last, and by two keys.
- **`starts_with` could have been `contains`** (the one test's word was at the start of the only title that had it),
  and **searching by `published`** (with its "no property is published") had no test. Both added.

What is left is equivalent: the names of Cypher variables (`e3`, `XXeXX3` and `None3` are all names), the case of
keywords (`AND`, `and`), the joins between lines, and which label a head node is matched by (an entity is a
`HeadNode` too). Also `backwards`, which only Neo4j's compiler and derived rules use, and an extension's own Cypher
(`$dateable` and the like), whose live tests are in their packages.

**How it was run** (it is not the way the other modules are):

- The tests must be *inside* the package mutmut runs from. Given as absolute paths to `pangloss-testing`, the tests
  were recorded with no file (`::test_name`), pytest refused every command mutmut made from them, and **every mutant
  counted as killed**: 630 of 630, in 20 minutes. A score of 100% is a reason to check one harmless mutant by hand.
- So a symlink, `packages/pangloss-cypher/conformance` → `../pangloss-testing/src/pangloss_testing/conformance`, given
  in `also_copy` and as `conformance/test_...py` in `pytest_add_cli_args_test_selection`. Delete it before `run_tests.sh`, which would collect
  the conformance tests twice.
- `PYTHONPATH=packages/pangloss-models/tests/support` (absolute), for `kitchen_sink`, which `test_sdk_contract.py`
  imports and the models' own `conftest.py` usually puts on the path.
- Nothing else may use the test database while it runs, and it cannot run on more than one child (see Traps).

## pangloss-dates: rules and `on_day`, against the database

Mutated: `rules.py` (the date constraints of derived rules: `overlaps`, `before`, `after`, `during`, `within`) and
`query.py` (`on_day`, "everything on this day"), against `tests/live` of the package (5 s), at `--max-children 1`.

- **A cache hid every mutant of a rule's Cypher.** pangloss-derived keeps each rule's compiled query in
  `store._compiled`, by the rule's name and hash. mutmut runs every test once (to learn which tests reach which
  function) and then forks each mutant's run from that process, so the rules were already compiled from the code
  that was not mutated: `a, b = None` in `Before.cypher` survived. By hand, in a fresh process, it failed. An autouse
  fixture now empties the cache before each test (`compile_rules_afresh`, in the tests of pangloss-derived and the
  live tests of the dates); it also keeps one test's rules from being reused by the next. 95 survived before it, 14
  after it and the new tests.
- **`on_day` was tested by one scenario**: Julian, fuzzy, one page, no feasts, no limit. Now also: strictly (an
  "about 1510" date might hold 31 December 1509, but is not stated to), by a feast (the key the caller passes), page
  after page (with a page size of 2), up to a limit, sorted whatever the case of the labels, and in the Gregorian
  calendar (a rule on 15 March is not on the Julian 15th).
- **`after` had no test**: the live rules are symmetric, which cannot tell `after(a, b)` from `before(a, b)`. A test
  of what each constraint says of itself (`describe`), refuses (`check`: `within` with negative or fractional days, a
  variable that is not a date, a class merely named `Date`) and compiles to (`cypher`, each strictly) covers it.

What is left is equivalent: defaults `on_day` always passes, a page size or number left to the search's default,
`None` for a flag tested only for truth, and the tie-break by id.

## pangloss-derived: the query of a rule, against the database

Mutated: `compile.py` (the Cypher a rule is compiled to), against the live tests of the package but the worker's and
the CLI's, at `--max-children 1` with `timeout_multiplier=2`, on Memgraph. 368 mutants.

- **mutmut's "timeout" was mostly survival.** At the default multiplier (15) the limit is about 28 minutes a mutant:
  49 mutants in two hours. At 2 it ran through (214 killed, 153 timeouts, 1 survived), but the limit was too tight:
  rerun one at a time by hand (`MUTANT_UNDER_TEST`, every live test but the worker's and the CLI's, 5 minutes each),
  81 of the 153 passed every test, 69 failed, and 3 hung for good (a loop of `build` that never ends: caught). So
  82 survived, not 1.
- **Coverage said where to look.** `coverage run` of the same tests left six lines of `compile.py` that no live rule
  reached. Each is now reached by a new test, but one (below):
  - a condition with no variable on a pattern (`office=Office.Where(label=Text(eq="Notary"))`), a variable of a
    field of one value met by a second pattern that only that value joins to the first (matched on its own, then
    compared), a constraint on an item of a list (`y > 1400` after the `UNWIND`), and a literal in the head:
    `test_a_fixed_value_a_value_shared_by_two_patterns_and_a_constant_in_the_head`;
  - a variable met on the way of two relations (the share of an alternative and a witness's certainty), which must be
    the same on both: `test_a_value_met_on_the_way_of_two_relations_must_be_the_same_on_both`;
  - a rule that blocks two document classes (`block=[DerivedFactoid, Hearsay]`: joined wrongly, the `AND NOT`s were
    one invalid clause);
  - a deleted entity matched by its own fields (aliases): its facts go, now and on a rebuild. (The `NOT deleted` of an
    entity in the rule's query is a second guard: a mutant without it still passes.)
  - the order the relations are joined in from each seed (`join_order`, with no database): walked from what is found,
    backwards along a shared relation, not by matching every node of the other pattern's class.
- **The derived live tests were never run on Neo4j by `run_tests.sh`**, and the Neo4j compiler makes something
  Memgraph's does not: a prelude (a subquery before the rest) for a relation to what fits a pattern. No rule of the
  tests had one, so `compile_rule`'s handling of preludes had no test anywhere. The new test has one; on Neo4j it
  kills the mutants that drop or garble it. They pass on Neo4j (153 tests, ~2 min), and `run_tests.sh` runs them in
  its Neo4j pass now.
- Line 275 of `build` (a condition left until after the last clause) cannot be reached: everything that makes a
  variable known is followed by a `WHERE` that takes the conditions then ready. It is a safety net; its 9 mutants
  survive.

What is left (57) is equivalent: the names of query variables (17), keyword case (7), a `WHERE` never empty (2),
`kind == "entity"` tests whose other branch gives the same for an entity (no spaces, its own head; 10), where a
ready condition is put (3), bindings and conditions repeated or dropped where another already holds (4), the unreachable
line (9), the paths of an edge with no wrapper (2), two preludes at once (1) and a leading newline (1), and one choice
of the node to match when nothing joins it (1).

## Traps

- **Code run when a module is imported** is invisible to mutmut, which switches a mutant on after the tests are
  collected. `RULES` in `test_dates_recurrence.py` is a list built at import, so the check of `nth=5` it made was
  never counted. Build the values at the edges inside a test.
- **The number of survivors varies by one or two between runs.**
- **A refusal test without `match=` proves only that something refused.** Match the whole message (`^...$`).
- **mutmut's state is reset by a run that fails at once.** A run given absolute test paths reset every result to
  "not checked". Keep a copy of the survivors' diffs before trying anything new.
- **`run_tests.sh` sees `mutants/`.** Delete it first, or pass `--exclude` to ruff.
- **A function that makes a function, called at import** (`_replace_back(kind)` in the table `INVERSES`): the
  closure is made before mutmut switches the mutant on, so every mutant of it survives. Such factories have to be
  checked by reading them, or made plain functions.
- **A cache that outlives a test hides mutants.** mutmut forks each mutant's run from a process that has run every
  test once. Anything a module keeps between calls (pangloss-derived's compiled rules) was made from the code that
  was not mutated. If a mutant that must crash survives, run it by hand (`MUTANT_UNDER_TEST=<name>` in `mutants/`),
  and look for a cache.
- **A mutant whose tests cannot even be started counts as killed.** Tests outside the package (absolute paths) are
  recorded with no file, every run of them is refused, and every mutant is "killed" (see the search query above).
- **mutmut's timeouts are not kills when its limit is tight.** With a lowered `timeout_multiplier`, most "timeouts"
  were mutants that pass every test (see derived `compile.py`). Rerun them by hand with a generous limit before
  counting them as caught.
- **The test database is shared.** A run with database tests and `--max-children` above 1, or any other database
  test or e2e run at the same time, clears the database under the run.

## What is left in the two modules

pangloss-dates: nothing worth a test (see above).

pangloss-models: 507 survivors. 186 are wording only and 321 change logic. About 63 of those 321 are rule variables,
extensions and `$is`, which are tested in pangloss-derived and pangloss-library, outside this run. That leaves about
258. By function:

| Function | Logic | Wording | What it is |
|---|---|---|---|
| `search.check_where` | 29 | 1 | most pass `path` or `top` on to `$somewhere`, `$any`, `$spaces` and the rule keys |
| `search.check_relation` | 29 | 11 | mostly the variable of a rule; `steps` and `through` of a `match` |
| `search_where.initialise_where_models` | 26 | 22 | making the `Where` classes; their errors |
| `search.parse_where` | 15 | 9 | taking `Condition` and `Incoming` objects as they are; the depth of nested `$all` |
| `search.check_incoming` | 15 | 1 | through wrappers on the way; the subclasses' relations |
| `search_where.variable_classes` | 14 | 5 | the classes a `Var` can stand for |
| `search.never_a_head_message` | 11 | 6 | the message for a class that can never be searched |
| `search.check_spaces` | 11 | 13 | `$spaces` |
| `search_where.aliased` | 11 | 0 | the JSON keys of a field as well as its Python name (`AliasChoices`) |
| `label_templates.fill_labels` | 11 | 19 | what is read, and what is put back, on a write |
| `label_templates._step`, `text_of` | 20 | 0 | paths through wrappers and annotated values |

217 mutants have no test in this run. They are in code that other packages' tests reach:

- `check_field_types`, through the list query in pangloss-cypher;
- `check_extension` and `register_extension`, through `$same_as` in pangloss-library and the dates query;
- the comparisons of `Var`, through pangloss-derived.

A run with those packages' tests would show whether they are really covered.

(`$incoming` against a database is tested by the conformance suite's `test_search_incoming_live.py`: the run of
`search_query.py` below left only the names of its variables. This page once said it had no such test: that was
wrong.)

## What to check next

In order of what I expect them to find against what they cost. The times are for the module's own tests. (The
write plan, `fragments`, `build_tree`, literals, merging, write checks, citations, the migrations,
`search_query.py`, the dates' rules and `on_day`, and derived's `compile.py` are done: see above.)

| Module | Size | Its tests | Why |
|---|---|---|---|
| the rest of `search.py` and `search_where.py` | | | the 258 above |
| the rest of the migrations | | `tests/migrations`, 4 s | `split_app`, and the inverses of the changes made by hand (above) |
| the interface, with Stryker (installed: above) | | Vitest | `interface-core/src/schema/` (`labelTemplate.ts`, `collapse.ts`, `fillEmbedded.ts`; `clipboard.ts`, `searchForm.ts` and `whereToForm.ts` are done, below), the valibot form checks, `pangloss_dates/interface/src/format.ts` and `dating.ts` |

**Other modules only the live tests reach** (the list query, the write
and read queries of pangloss-cypher) can be run as `search_query.py` was: the tests linked into the package, one
mutant at a time. Run `coverage` of the same tests first: the lines they never reach are where the survivors will
be, and a test for each is cheaper than reading the mutants. A database for each mutmut child would make them faster: `PANGLOSS_TEST_DATABASE_PER_WORKER` gives
each xdist worker one, but a mutmut child is not an xdist worker, and that is not built.

## The interface, with Stryker

**Stryker** 10 (`@stryker-mutator/core`, `@stryker-mutator/vitest-runner`) is a dev dependency of the interface's
JavaScript workspace in the source (`pangloss_interface/js/package.json`; installed with the rest by `npm install`
there). It is **not** in a project: the copy that `pangloss interface` makes in `.pangloss/interface` has a
`package.json` without Stryker's packages and its `mutation` script, and neither configuration
(`workspace.workspace_package_json`, `STRYKER_CONFIGURATIONS`; since 2026-12-17), so a project's `npm install` does not
fetch it. (The copied `package-lock.json` still lists it; `npm install` leaves it out, as it does any package no
`package.json` asks for.) The interface keeps its logic out of components in `interface-core/src/schema/`
and the modules' `src/`. That is what can be tested this way; the components are tested by e2e. It is not part of
`run_tests.sh`.

Two configurations, in `pangloss_interface/js/`, both with Vitest as the runner, coverage by test and the report in
the terminal:

- `stryker.config.json`, for `interface-core/src/schema/` (but the tests), **run from `js/`**: `npm run mutation`, or
  for one file `npx stryker run stryker.config.json --mutate "interface-core/src/schema/collapse.ts"`. Its scratch copy
  is `packages/pangloss-interface/src/.stryker-tmp/` (`tempDirName: "../../.stryker-tmp"`), removed at the end of a
  run. **Why there:** Stryker runs the tests in a copy two folders below its `tempDirName`, and `labelTemplate.test.ts`
  and `spaces.test.ts` read the cases they share with Python (`pangloss-models/tests/label_cases.json`,
  `space_cases.json`) by a path relative to themselves. With the copy at the depth of the original those paths still
  reach the files; with the copy inside `interface-core/.stryker-tmp/` the first run of the tests fails ("Something
  went wrong in the initial test run", `ENOENT`) as soon as one of the two files is mutated. The copy of `js/` also
  keeps `node_modules` (a link), which the tests resolve from.
- `stryker.module.config.json`, for a module's `src/` (but the tests). A module has no `node_modules` of its own, and
  a project has no Stryker: run it on a copy of the module in a scratch directory whose `node_modules` is a link to
  `js/node_modules` (where `@pangloss/interface-core` is a link to the source), with the configuration two folders up:

  ```sh
  JS=packages/pangloss-interface/src/pangloss_interface/js   # (absolute paths below)
  mkdir -p /tmp/mutate/modules && ln -s $JS/node_modules /tmp/mutate/node_modules
  cp $JS/stryker.module.config.json /tmp/mutate/
  rsync -a --exclude node_modules packages/pangloss-admin/src/pangloss_admin/interface/ /tmp/mutate/modules/pangloss_admin/
  cd /tmp/mutate/modules/pangloss_admin && $JS/node_modules/.bin/stryker run ../../stryker.module.config.json --mutate "src/jobs.ts"
  ```

  What it mutates is the copy; a test added goes into the module's package. Tried on 2026-12-17 on `pangloss_admin`'s
  `src/jobs.ts`: 49 mutants in about 2 seconds, 38 killed, 1 timed out, 10 survived (the rounding of `formatSize`:
  `unit === 0 ||` and `size >= 100` to `false` or `>`, and the units' names, which no test reads).

`.stryker-tmp/` is ignored by git. Tried on 2026-12-16 (Stryker 10.1.1, Vitest 5): `npx stryker run stryker.config.json
--mutate "interface-core/src/schema/listOrder.ts"` from `js/` ran the tests of `interface-core` once (620, 49 s), then
the 39 mutants of `listOrder.ts` in about two seconds: 38 killed, 1 survived (`value ?? ""` to `value ?? "Stryker was
here!"`, the same: neither text is an order). 5 of the 39 were *static* (made when the module is loaded) and run with
every test. `npm run mutation -- --dryRunOnly` (the 33 files of `schema/`, no mutant run) ran 1073 tests, those of the
shared cases among them, and passed.

**The search form and the clipboard (2026-12-17).** One bounded run of each file, then tests for the survivors that
showed a real gap, then a second run:

| File | Mutants | Score before | Survived (no test) before | Score after | Survived (no test) after |
|---|---|---|---|---|---|
| `clipboard.ts` | 266 | 82.7% | 44 (2) | 91.4% | 23 (0) |
| `searchForm.ts` | 757 | 85.7% | 95 (13) | 92.1% | 57 (3) |
| `whereToForm.ts` | 1237 | 74.3% | 302 (16) | 77.0% | 280 (4) |

No bug was found. The gaps were untested edges, now tested in `clipboard.test.ts`, `searchForm.test.ts` and
`whereToForm.test.ts`:

- **The clipboard:** a field of one taking a list; a list where only some items fit; an id met twice, or not a
  text, in `forPaste` and `nodeIds`; where `outline` stops (an entity, an unknown class, the depth).
- **The search form:** the operators of each kind of field; `widensOf`, `compileOrder`, `orderFieldsOf` and
  `documentTypesOf`, which had no direct test; an empty `in`; a single alternative not written as `$any_of`; words
  split on runs of spaces.
- **Reading a pattern back (`whereToForm`):**
  - a nested form of the second target of a relation, or of a subclass that cannot be searched;
  - a relation asked of only by its `through` (a `match` with nothing in it);
  - `between`, `in` and `is_any` with values the form cannot hold;
  - a malformed `$all`;
  - no `where` at all;
  - the ids and labels of entities picked under `$incoming`, `$somewhere` and a nested form.

**What survives is mostly equivalent:**

- **`whereToForm`:** 217 of its 280 survivors are a guard that returns `null` early: a mutant turning it to
  `if (false)` or loosening its test. The function ends by compiling the form back and comparing it with the
  pattern it was given, and returns `null` when they differ. A pattern a guard should have refused is refused there
  instead. Those guards only save work.
- **The other two:** the survivors are `?? []` and optional-chaining defaults ("Stryker was here"), and props that
  are `undefined` either way.

**Whether to run it regularly.** It is too slow for every commit. On the pure modules it is fast enough to run by
hand after a change to them (1 to 7 minutes). mutmut and Stryker are dev dependencies, and each package tried has its
configuration (2026-12-16, the user's decision of 2026-11-18).
