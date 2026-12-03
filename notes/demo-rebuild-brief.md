# Rebuilding the demo: the brief (2026-12-03)

The user asked: rebuild `pangloss-demo/` "on the same lines, with all features" (tearing down the old one is
allowed), clear the demo database (`:7688`), migrate, and populate it with test data. Branch `refresh-demo-app`.

"On the same lines": the same project (`pangloss_demo`, app `demo_app`), the same domain (a factoid database of
Carolingian sources, about 770 to 830: Charlemagne, Leo III, Pippin, Louis, Grimoald, Irene, Hadrian, Alcuin...),
the same kind of files (`demo_app/models.py` with its table of features at the top, `derived.py`, `populate.py`).
Every feature a project can use from every package is declared somewhere AND shown by data that `populate.py`
writes (or by a setup command), so that a person can find each one in the interface.

## Decisions taken (by main, for the user to see in the report)

- `pangloss_reconcile` is installed, `RECONCILE_PROFILE = "who"`. `pangloss-learn` is a library (no app entry).
- `VECTORS_GRAPH_SEES` stays at its default: instead `populate.py` **publishes a part of the data** (the review
  states: some published, some unchecked, some `errors_found`), so both states show and the graph part sees the
  published part. Unpublished examples that need the worker (reconcile suggestions) stay unpublished.
- Learning is shown: `COMPARE_LEARN_FROM` set low in the demo's settings (e.g. 10) with enough judgements written
  (both answers) that `pangloss compare learn` puts a fit in use. Reconcile learning needs decisions people make in
  the dialog: not faked; `pangloss reconcile learn --dry-run` is enough.
- Users: `demo` (admin, password `demo-password`), a second user `reviewer` (not admin, password
  `reviewer-password`) for review, assignment, comments and editing together, and the toolchain user of
  reconciliation. Self-review stays allowed (default).
- The demo stays on Memgraph. Neo4j, the LSP and live editing need nothing declared: the docs say how.
- Migrations start again: delete `demo_app/migrations/0001..0030`, write one new `0001_initial` (the database is
  made afresh; nothing is carried over, see memory "no data to preserve").
- The benchmark scripts (`*_benchmark.py`, `compare_api.py`, `compare_backends.py`, `bulk_load.py`) move to
  `pangloss-demo/benchmarks/` with a README saying they were written against the old models and are kept for
  reference, not maintained. `add_people.py` is rewritten to work (it adds made-up people for the virtual list).
- `sdk-demo/` is updated to the new models and kept working.

## Features: where each goes (the build must cover every row)

"Have" = the old demo declares it and should keep it; "ADD" = missing, add it; "DATA" = declared but no data shows
it: `populate.py` must write it.

### Core modelling (pangloss-models)
- Have: Document nesting, Entity, abstract base, subclass narrowing (`FieldSubclassing`), `create_directly=False`,
  `create_with_id`/`create_inline`, `SemanticTrait` (`Agent`), `EdgeModel` + `ViaEdge`, `ReifiedRelation`
  (`AtPage`, `InRole`), `default_reified_type`, `FieldBinding` (`Order`), four `SemanticSpace`s with
  `logical/fit/degree/of_not`, `Attribution`, `Ground`, `Conjunction` (`Causes`), `Cites` + `cited_with`,
  companions (`Person`), label templates (join, capitalise, groups), enums, TypedDict, Decimal, constraints.
- ADD: a project `Embedded` (e.g. `Seal` on a charter/`Source`); a plain `Trait` and a `NonHeritableTrait`;
  `AnnotatedValue` actually used (`WithCertainty[str]` single, and `list[WithCertainty[str]]`); `Literal[...]`;
  bool, int, url, email, `list[str]` literals; `Field(pattern=...)` / `AfterValidator`; `DBField` filled by
  `@create_validator`/`@update_validator`; `Computed()`; an optional relation (`X | None`); `Fulfils[...]`;
  `RelationConfig(description=)`; `KeepOnMerge()` on a plain field; `Degree()` on a space (veridical 0);
  a `veridical=1` space ("it is known that"); pydantic `@field_validator`/`@model_validator`; `@before_create`/
  `@before_update` that refuse something sensible (`PanglossWriteRefused`); a method and a `@property` used by
  something; `@server_only`; `Protection(read_only=..., delete_only_if=...)`; `Usage(include_only_when_referenced=
  True)`; `Entity.Meta(merge=MergeRules(label_into="aliases"))` with `Person.aliases: list[str]`; `indexes=`;
  `reference_view_extra_fields`/`view_extra_fields`; `global_search=False`; `require_label=False`;
  `use_in_semantic_space_label=False`; `ReifiedRelation.Meta(label_index=True)`; `LabelTemplate(a, b)`
  alternatives and the formatters not yet used (`each`, `count`, `default`, `first`, `last`, `lower`);
  `Formatter("app:name")` with a registered label formatter for the project's Embedded.
- DATA: `Source` entities with every literal filled (not only ZoteroObjects), `Inference` (citing statements; then
  a cited statement changed with `acknowledge_citations` so "changed since cited" shows, and a refused delete is
  described in the docs), `Naming` factoids, `Birth`, `CreationOfPainting`/`Painting`, `Book`, `SameEntity`
  (plain, in a `Negative`, in a `Hypothetical`), a cluster of three (A=B by SamePerson, B=C by SameEntity), a
  merge done (`Entity.merge`), one undone (`unmerge`), unreferenced entities (so "Show all" of `Usage` shows),
  documents with no label.

### Interface (pangloss-interface)
- ADD `InterfaceMeta` options: `nav_section`, `collapse=True`, `Collapse(...)`, `collapse="demo_app:rule"`,
  `hide_on_forms`, `list_used_only`, `band=`, `help` (if it exists), `list_page`/`item_page`/`view_card`/
  `edit_card` = `"demo_app:Component"`.
- ADD `demo_app/interface_config.py` (`InterfaceConfig`: `nav` with `NavModel`/`NavLink`, `sections`, `disabled`,
  `space_bands`).
- ADD a small project interface module `demo_app/interface/` (package.json, `src/index.ts` manifest) with the
  components named above (a view card, an edit card, an item page section, a collapse rule) and its strings as
  `t()` slots with translations; `pangloss interface check` passes.
- ADD `pages/index.tsx` (a homepage: `pangloss interface new-homepage`), keep `About.tsx`, add a numbered page
  (`NN-Name.tsx`) and a `_Draft.tsx`.
- Translations: `pangloss interface translations generate`, then fill `models.jsonc`/`ui.jsonc` in en, de, fr.

### Dates and calendar
- ADD `PeriodDateable` (an `Office` held, a date range) and `SingleDateable`; `SortDefault` on an entity's date
  field; settings `DATES_OPEN_END_YEAR` (about 900), padding settings left at defaults.
- DATA: one date of each kind (`ExactDate`, `DateRange`, `EDTFDate`, `OngoingDate`, `UnknownDate`, `Period`,
  `Recurrence`); several dated documents of one person (timeline).
- DATA `Feast`s: a fixed day (Christmas), an Easter offset (Pentecost), an nth weekday, a council (ExactDate or
  DateRange), a Period (Lent of one year), a `NoRule` feast attached by hand. `pangloss calendar link` after.
  `CALENDAR_FIELDS` set to the dated fields.

### Typology
- ADD `Person.occupations: list[Typed[OccupationTypology]]` (data: types assigned), a second typology with
  `TypologyMeta(also=..., concrete=..., defaults=..., languages=...)` used by a field; German and French labels;
  load one typology from a file with `pangloss typology load` (a `.jsonc` in the demo).

### Review
- DATA: factoids in each status (`unchecked`, `errors_found`, `published`), an assignment to `reviewer`, comments,
  `Unreconciled` mentions (several of one source, so "reconcile together" shows), toolchain identifications
  written as the toolchain user (`/review/identifications`). ADD `NoUnreconciled()` on a field.

### History
- DATA: updates (several versions of some items), a delete and an undelete. Delete `.pangloss/history.sqlite3`
  with the database. `pangloss history baseline` in the setup.

### Zotero
- ADD a class that claims Zotero item types (`ZoteroMeta(item_types=[...])`, e.g. `Letter`), keep `Book` (by hand).
- DATA: a `Book` made by hand. The real Zotero key in `.env` is the user's: do not change it.

### RDF
- ADD `RDFMeta(dump=..., exclude=..., class_name=...)`, `RDFField(name=, exclude=, ordered=, language=)`, settings
  `RDF_HTML_URL`, `RDF_LICENSE`, `RDF_PREFIX`. `pangloss rdf check` passes.

### Admin and users
- ADD `demo_app/admin.py` with a project job (`JobKind` with a `Flag` and a `Choice`), its strings in `ui.jsonc`.
- Users as above (`demo`, `reviewer`, the toolchain user).

### Derived
- Have: `RuleType`s, `DerivedEdge` rules (`SameGroup`, `SaidNotMemberOf`, `ExpectedWith`), `DerivesEdge`
  (`CoParticipants`, `GaveTo`), `DerivedDocument` + `DerivedFrom` (`siblings`), `DerivedMeta` transparent and
  exclusive.
- ADD: `DerivedEdge.Meta(shortcut=True)` and `max_per_seed`; `PerJustification()`; `.when(..., allow=[...])`;
  constraints `distinct`, `same`, `same_document`, date comparisons; statuses `reported`, `prescribed`;
  `DerivedMeta(derivation="block")` and `"qualify"`, `exclusive="field"`; `Via(a, Certainty.Template(...))`;
  `DerivesEdge(qualifiers=...)`; `DerivedDocumentMeta(max_per_seed=, converts_to=)`; `DERIVED_USER`.

### Library, criteria, compare, identity (see the inventory in this session)
- ADD `IdentificationFromText`, `IdentificationByToolchainFromText` in unions; `Illness` (for
  `ExpectationMeta(defeated_by=...)`); an `authority=True` derived edge (e.g. `LordOf` from an office/membership);
  `Excludes(when="during", what=[...])` on a lasting class (`Childhood` or the `Office`); `ExpectationMeta(
  fictional=True)` on an entity class (`LegendaryFigure`); `CompareMeta(compared=False)` and
  `CompareMeta(orientation="before")` on a space; a permissive Modal space (permission) so `permission_used`
  shows; a project field of its own with `SumsTo` + `Slider`.
- DATA: `Birth` with an earlier denied statement ("impossible"); expectations (`how_defeated="exception"`,
  `"ground_failed"`, two of one statement by two users); MatchesCriteria mentions (`$incoming`, `$document`,
  `same_one`, a shared `Description` cited by two mentions, one resolved "This is…", `$derived`); judgements of both
  answers (enough to learn from), a change of mind; near pairs (an unmerged duplicate whose name the name part
  matches, with a statement mirroring the other's, not naming both); "done, not carried out".

### Similarity and reconciliation
- ADD `VectorsMeta(include=False)` on a class; `VECTORS_EXCLUDE`/`VECTORS_INCLUDE`; a profile weighing `actual`
  (e.g. `"what_happened": {"actual": 1, "class": 0.1}`); `FastRPMeta(weight=..., weights=..., own=False,
  include=False)`; `NamesMeta(fields=["label", "aliases"])` on `Person`, `NamesMeta(fields=["label","name"])` on
  `Group`, `NamesMeta(include=False)` on `Place` or `Feast`; reconcile settings (`RECONCILE_PROFILE`, and a demo
  judge `demo_app/judges.py` named by `RECONCILE_SUGGEST_WITH`, a small rule).
- DATA: unpublished factoids with `Unreconciled` in identification-taking fields whose best candidate scores
  above 0.6, so the worker suggests (`pangloss reconcile suggest` then `worker --once` in the setup).

## Setup, after the build (from `pangloss-demo/`, repository venv)

A script `pangloss-demo/reset.sh` runs these in order (it asks before it removes anything unless given `--yes`):
recreate the container (as in `implementation_docs/demo-setup.md`), remove `.pangloss/history.sqlite3`,
`setup-database`, `migrate --no-backup`, users (`demo`, `reviewer`, the toolchain), `calendar seed`,
`typology load ...`, `python populate.py`, `calendar link`, `derive rebuild`, criteria rebuild/run pending,
`derive rebuild` again if criteria read derived, `vectors rebuild`, `reconcile suggest` + `reconcile worker --once`,
`compare learn`, `history baseline`, `rdf check`, `sdk build`.

## Done means

- `pangloss makemigrations --check` "No changes"; `pangloss check` clean; `pangloss interface check` passes;
  `pangloss rdf check` passes; stubs made again (`../.venv/bin/pangloss make-stubs`); `ty` and ruff clean as
  `run_tests.sh` checks them (never `ruff format` the demo).
- `reset.sh --yes` runs from start to end against `:7688`, and a final check script (`pangloss-demo/check_demo.py`)
  asks the API for each row of the table below and prints ✓/✗.
- `implementation_docs/demo-setup.md` rewritten: the commands, and a table "every feature, where to see it" (one
  row per feature: the class, and the page or command that shows it). The docstring table of `models.py` agrees.
- `sdk-demo/` runs against the new demo (`run.sh`).
- The skill's line on `pangloss-demo/` still true.

## Traps found by the inventories

- `create_inline` needs `create_with_id`; an entity named inline cannot go where the relation has edge properties.
- InterfaceMeta kinds are checked at export: `collapse` only on a ReifiedRelation or Conjunction; `headless` only on
  a ReifiedRelation/SemanticSpace that is a field's only, single, required type; `band` on a SemanticSpace;
  `list_used_only` on an Entity; `hide_on_forms`/`Collapse` names must be real fields (not the held `target`).
- `Slider` needs an int/float with a lower and an upper bound. `Computed()` fields must be able to be empty.
- Spaces: `logical="not"` with `veridical=1` refused; `Degree()` only where veridical is 0, at most one per class; a
  unary space refuses a second item. Ground: `by` must be a relation to an entity.
- Refused at `initialise()`: optional list of relations, list of embedded, plain dict, bytes, pydantic model, Flag
  enum, `list[X | None]`, a bool in a label template, reserved model names.
- `Identification.identified_by` is the username the server sets: the old populate put the source's word there. Use
  `IdentificationFromText.text` for the word.
- Expectation writes are refused unless the cited statement is denied or prescribed by its path; a ground cannot be
  the statement itself. Run derivations (`run_pending_derivations()`) before writing an Expectation, or it shows
  "new evidence".
- Criteria candidates need the criteria worker (`pangloss_criteria.run_pending()` / `pangloss criteria rebuild`)
  after the data and after derived (order: derive → criteria → derive). `same_one` must point to a first place in
  the same head; removing that place is refused. A `Description` is cited: editing needs acknowledgement.
- Near pairs need `pangloss vectors rebuild`; do not merge the pair used for near pairs; the duplicate must not be
  named together with the other in one statement. Toolchain suggestions count for nothing until confirmed.
- Reconcile: `RECONCILE_PROFILE` must be set (default and `who` both weigh two parts); worker marks only unpublished
  heads; best score must be ≥ 0.6; the suggestion lands in `/review/identifications`. Toolchain identifications must
  be written as a toolchain user. An `Update` from a view whose nested documents are `create_with_id` is refused.
- History records script writes (listener drained at exit); `.pangloss/history.sqlite3` is NOT cleared with the
  database: delete it.
- Calendar: `seed` needs FIRST/LAST_YEAR; `calendar link` after feasts change; a `Recurrence` cannot repeat a span;
  a feast must be inside span + margin.
- Julian family classes (`JulianDate`) make makemigrations write into pangloss_dates: keep plain `Date`.
- Zotero: the real key in `.env` makes the server sync a real library: leave `.env` alone; `already_populated()`
  must not key off something Zotero can make.
- Derived: rules write only when the worker runs; a rule head that is a document derives through a `Negative` only
  if the space is in `allow=`; `status` must be a list.
- Admin job labels come from `ui.jsonc` (`{kind}_title`, `{kind}_option_{name}`).
- Everything Factoid is unpublished unless reviewed: RDF dump without `include_unpublished` and the graph part see
  only published data.
- `pangloss users create` prompts unless `--admin/--no-admin`; run with `< /dev/null`. Run `pangloss` as
  `../.venv/bin/pangloss` from `pangloss-demo/`. Never `ruff format pangloss-demo`.
- The `:7687` Memgraph belongs to the tests (they empty it). For trial runs of `reset.sh` before the real one, use a
  scratch container on another port with `DATABASE='{"DB_URL": "bolt://localhost:7696", ...}'` in the environment.
