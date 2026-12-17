# The demo project

`pangloss-demo/` (in the root of the repository, not one of the packages) is a project made with the installer, with
one app, `demo_app`: a factoid database of Carolingian sources, about 770 to 830. A **factoid** is what a source says,
at a page of it, as a list of statements about people, groups, places and offices. Between them the models use every
feature a project can use from every package, and `populate.py` writes data that shows each one (the table at the end
says where to see it). (Python names cannot have hyphens, so the directory is `pangloss-demo`, the project
`pangloss_demo`, the app `demo_app`.)

| File | What |
|---|---|
| `demo_app/models.py` | The models; the table at its top says where each feature is declared |
| `demo_app/derived.py` | The rules of `pangloss-derived` that join two documents |
| `demo_app/judges.py` | The project's judge of the reconcile worker's suggestions (`RECONCILE_SUGGEST_WITH`) |
| `demo_app/admin.py` | The project's job on `/admin`, `demo_counts` |
| `demo_app/interface_config.py`, `demo_app/interface/`, `pages/` | What the demo tells the interface; its interface module; its pages (the tour, `pages/10-Tour.tsx`, links to the lists of the types it names: `packages/pangloss-testing/tests/test_demo_tour.py` holds each name to a class of `demo_app/models*.py` or a typology's `TypologyMeta(name=...)`, read with `ast`, nothing imported; the page warns of an unknown name in development) |
| `demo_app/typologies/occupations.jsonc` | The typology of occupations, loaded by `pangloss typology load` |
| `demo_app/migrations/0001_initial.py` | One migration: the database is made afresh, nothing is carried over |
| `pangloss_demo/settings.py`, `pangloss_demo/name_variants.csv` | The settings; the table of given-name variants of the name part |
| `reset.sh`, `populate.py`, `check_demo.py` | Make the database afresh and fill it; check that every feature shows |
| `add_people.py` | 2000 made-up people, so that a list is long enough to scroll (optional) |
| `benchmarks/` | Scripts written against the old models, kept for reference, not maintained |

## Making it

From `pangloss-demo/`, with the repository's environment installed (`uv sync --all-packages --all-groups
--all-extras` in the root) and Docker running:

```bash
./reset.sh            # asks first; --yes does not
../.venv/bin/python check_demo.py
```

`reset.sh` **removes the container `pangloss-memgraph-demo` and everything in it (users too) and
`.pangloss/history.sqlite3`**, and makes them again. It took about five minutes on 2026-12-03. It runs, in order:

| Step | Command | Why |
|---|---|---|
| 1 | `docker rm -f pangloss-memgraph-demo`; `docker run -d --name pangloss-memgraph-demo -p 7688:7687 -p 7445:7444 -e MEMGRAPH_USER=test -e MEMGRAPH_PASSWORD=test memgraph/memgraph-mage:3.15.0 --query-execution-timeout-sec=15 --experimental-enabled=commit-lock-narrowing` | An empty Memgraph on 7688 (port 7687 is the tests', which they empty) |
| 2 | `rm -f .pangloss/history.sqlite3` | History is kept apart from the database, and is not cleared with it |
| 3 | `pangloss setup-database`, `pangloss migrate --no-backup --yes` | Indexes and constraints; every migration, the demo's and the packages' |
| 4 | `pangloss users create` for `demo` (admin, `demo-password`) and `reviewer` (not admin, `reviewer-password`), with `--admin`/`--no-admin` and `< /dev/null`; `pangloss users create-toolchain pangloss-reconcile` | Who the data is written by, who reviews it, and the toolchain the reconcile worker writes as |
| 5 | `pangloss calendar seed`; `pangloss typology load OccupationType demo_app/typologies/occupations.jsonc --user demo` | The days of 730 to 830; the occupations, with German and French labels |
| 6 | `python populate.py` | The data (its sections are listed in its docstring). It brings derived facts and descriptions' candidates up to date itself, before the expectations and the description it resolves. Run again, it says "already has the demo data: nothing written" |
| 7 | `pangloss calendar link`; `pangloss derive rebuild`; `pangloss criteria rebuild`; `pangloss derive rebuild` | Feasts on their days; derived facts; the candidates of descriptions; derived again, as rules read candidates |
| 8 | `pangloss vectors rebuild`; `python populate.py --vectors-pending`; `pangloss reconcile suggest`; `pangloss reconcile worker --once`; `pangloss compare learn`; `pangloss search-text rebuild` | Similarity; the vectors of what was written (the reconcile worker waits for them); the worker's suggestions for the mentions not identified; a fit of the judgements; the search text (what namings and identifications say of each person, the worker's suggestions too) |
| 9 | `pangloss history baseline`; `pangloss rdf check`; `pangloss sdk build` | History of what has none; the RDF names checked; the SDK. A failure of the last two is reported at the end, after the rest is made |

To try it without touching the demo's database, copy the directory and give a port: `./reset.sh --yes --port 7696`
makes and fills `pangloss-memgraph-scratch-7696` instead (the settings' `DATABASE` is given by the environment,
`DATABASE='{"DB_URL": "bolt://localhost:7696", ...}'`, which `check_demo.py` and every command then need too). The
history file is the directory's own, so try it in a copy (`rsync` without `.pangloss`, and a link `../.venv` to the
repository's environment): that is how it was tried before the demo's own was made (2026-12-03).

Then the server and the interface:

```bash
../.venv/bin/pangloss dev                  # the API on http://127.0.0.1:8000, with its workers
../.venv/bin/pangloss interface dev        # the interface on http://127.0.0.1:3000
```

Log in as `demo` (`demo-password`) to see what is not published, or as `reviewer` to review. **`.env` holds the
user's own Zotero key**: with it the server syncs a real library. Nothing here writes to it.

## The packages installed

`INSTALLED_APPS` (in `pangloss_demo/settings.py`) has every app of the repository but `pangloss-neo4j` (the demo runs
on Memgraph; [Neo4j](neo4j.md) says how to run a project on it) and the libraries that are no app (`pangloss-learn`):
`pangloss_memgraph`, `pangloss_users`, `pangloss_api`, `pangloss_dates` and `pangloss_calendar` (Julian, 730 to 830,
`DATES_OPEN_END_YEAR` 900), `pangloss_typology`, `pangloss_review`, `pangloss_derived` (`DERIVED_USER = "demo-derived"`),
`pangloss_library`, `pangloss_criteria`, `pangloss_vectors`, `pangloss_fastrp`, `pangloss_names`, `pangloss_reconcile`
(`RECONCILE_PROFILE = "who"`, the judge `demo_app.judges:judge`), `pangloss_dates_vectors`, `pangloss_compare`
(`COMPARE_PROFILE = "who"`, `COMPARE_LEARN_FROM = 10`), `demo_app`, `pangloss_interface` (English, German, French),
`pangloss_history`, `pangloss_sdk_server`, `pangloss_zotero`, `pangloss_rdf` (`RDF_HTML_URL`, `RDF_LICENSE`,
`RDF_PREFIX = "carol"`) and `pangloss_admin`. The profiles of similarity are `default`, `who` (name 1, graph 0.25),
`when` (graph 1, class 0.1, time 0.5) and `what_happened` (actual 1, class 0.1). The language server and live editing
need nothing declared: [the language server](language-server.md), [live editing](live-editing-plan.md).

Dates use the calendar-neutral `Date` of `pangloss_dates`, Julian by `DATES_DEFAULT_CALENDAR`: the Julian family
classes (`JulianDate`) are models of `pangloss_dates`, and a project that used them would have `makemigrations` write
their migration into the package.

## Every feature, and where to see it

Most factoids are published (by `reviewer`); those that wait for the reconcile worker, and a few others, are not: log
in as `demo` to see everything. "A person's page" is reached from `/Person`; a statement's page from its factoid's
page, where each statement is a chip. `check_demo.py` asks for the data of each row and prints ✓ or ✗.

| Feature | Class or setting | Where to see it | The data that shows it |
|---|---|---|---|
| **Core modelling** | | | |
| Documents nested; entities referred to | `Factoid` → `Statement`s; `Person`, `Group`, `Place`, `Source`, `Office` | `/Factoid`, `/Person`, ... | About 55 factoids of 13 sources |
| Ids that are URLs; entities made in the write that names them | `Person`, `Source` (`create_with_id`, `create_on_reference`) | `/Person/https://example.org/demo/person/charlemagne` | Every named person; the Annales Sancti Amandi and Sturmi, made by the factoid that names them |
| Subclasses, an abstract base, a field narrowed | `Statement` → `Activity`, `Transfer` → `Grant`; `carried_out_by` narrows `involves` | A person's page: each statement under its most exact field | Every kind of statement has one |
| A semantic trait; a plain trait; a non-heritable trait | `Agent`; `Dedicated`; `HasNote` | A search of `Dedicated` finds the monastery and the monks | Saint-Denis, Fulda, the monks of Saint-Denis; the annals' editorial note |
| A class that is also another (`Fulfils`) | `Coronation` is a `PresenceAt` | `/PresenceAt` lists the coronations | Charlemagne's and Louis's coronations |
| Reified relations; the type a form puts a found entity in | `AtPage`, `InRole` (`label_index`), `Witness`; `Activity.participants` | A factoid's source; an activity's participants; a grant's witnesses | Every factoid; the coronation; the grant to Fulda |
| The project's embedded object, labelled by a formatter | `Seal` (`demo_app:seal`) | The charter for Fulda | A wax seal, broken |
| Edge models; annotated values | `Certainty`, `Share`; `WithCertainty[str]` | Activities' `carried_out_by`; the Divisio; a person's epithets, an illness | Every activity; shares 40/30/30; Charlemagne's epithets; Pippin the Hunchback's fever |
| Every kind of literal, constraints, validators, a database field, a computed field | `Source` | The Annales regni Francorum | Every field filled; `title_key` worked out on write; `factoid_count` by the admin job |
| Write checks that refuse; protection | `Source` (`@before_create`, `Protection`) | Editing a source: the siglum is read-only | A forged charter, withdrawn and so deleted |
| An optional relation; a relation's description and reverse name | `Source.held_at`, `Coronation.crowned_by` | The annals: held at St Gall | Louis's coronation has no one who crowned him |
| Merge rules; a relation kept on merge | `Person` (`label_into="aliases"`); `ResearchNote.about` | `/merges`; Charlemagne's aliases | "Carolus Magnus" merged into Charlemagne; "Alchuine" merged into Alcuin and undone |
| Entities of interest only when referred to | `Place` (`Usage`) | `/Place`: Tours and Reims appear with "Show all" | Three places no statement names |
| Indexes, extra fields in references and views | `Source.siglum`, `Group.name` | A source's chip shows its siglum | Every source |
| Text a search reads besides the label (`Searchable`) | `Person.aliases`, `Group.name`, `Source.siglum`, `Source.incipit`; `Naming` (`first_name`, `family_name`, `title`, `of="named"`); the library's `IdentificationFromText.text` | `/Person?q=Albinus` and `/Person?q=Einhardus`: each person with "found by" after the row; the same in the quick search with the type Person, and in a field's search of a person | Alcuin's alias "Albinus"; a naming calls Einhard "Einhardus". Needs `pangloss search-text rebuild` (reset.sh step 8) |
| Left out of "search everything"; no label | `Feast`, `ResearchNote` | The homepage's search does not find them | Two research notes, with no label |
| Label templates (paths, groups, formatters, alternatives) | `Activity`, `Grant`, `Partition`, `Coronation`, ... | Every label: none is written by hand | "Charlemagne divided the realm among 3 heirs, from Charles the Younger to Louis the Pious" |
| A field binding; a field that holds a statement | `Order.thing_ordered` (`FieldBinding`) | An order's form: who receives it gives what is ordered | The chain of orders of 803 |
| Conjunctions | `Causes`; `OneOf` (`exclusive="mention"`) | The coronation factoid; "A reward went to one of the two counts" | |
| Semantic spaces, a degree, attribution, the ground | `Negative`, `Hypothetical` (`how_likely`), `Known`, `Vision`, `PositiveSubjunctive`, `NegativeSubjunctive`, `Permitted`, `Confirmed`; `Order`, `Confirmation` (`Attribution`); `Factoid` (`Ground`) | The bands round what a space holds | One of each at least |
| Citations, changed since cited | `Inference.evidence` (`Cites`), `Factoid` (`cited_with`) | "Charlemagne meant to be crowned": one citation "changed since cited" | The Lorsch statement corrected after it was cited |
| A companion document | `Person` (`Companion`) | A new person in the interface offers a naming and a gendering | (offered in the form; no data needed) |
| Shares that add up to 100, with sliders | `Partition.heirs` (`SumsTo`, `Slider`) | The Divisio regnorum's form | 40/30/30 |
| **Interface** | `InterfaceMeta` on the classes; `interface_config.py`; `demo_app/interface/`; `pages/` | Navigation sections "Research", "Sources", "Offices"; bands; collapsed witnesses and plain participants; the project's cards and pages | (see the table in `models.py`, and `demo_app/interface/README.md`) |
| **Dates and calendar** | | | |
| Every kind of date | `Statement.date` (`Dateable`), `Birth` (`SingleDateable`), `HoldingOffice`, `Childhood` (`PeriodDateable`), `Source.written` (`SortDefault`) | A statement's page; a person's timeline | Exact, a range (Alcuin's letter), EDTF (Charlemagne's birth), a period with an unknown start, one ongoing, a weekly recurrence (Alcuin's teaching) |
| Several dated documents of one person | | Charlemagne's timeline | More than 50 |
| Feasts of every kind | `Feast` | `/calendar` | Christmas (a fixed day), Pentecost (from Easter), Saint Martin's fair (the 2nd Sunday of November), the Council of Frankfurt (a range), the Synod of Aachen (a day), Lent of 800 (a period), the day the Avar treasure came (no rule, attached by hand) |
| **Typology** | `OccupationTypology` (`Person.has_type`); `OfficeTypology` (`also=Office`, `concrete`, `defaults`, `languages`) | `/OccupationType`, `/OfficeType`, in de and fr too | 15 occupations from the file; four types of office, "Abbot of Fulda" held as it is |
| **Review** | `Factoid` (`ReviewMeta`); `Person` (`allow_unreconciled`); `SamePerson.people` (`NoUnreconciled`) | `/review`, `/review/reconciliations`, `/review/identifications` | 43 published, 2 errors found, the rest unchecked; "Charlemagne meant to be crowned" assigned to `reviewer`; comments; five mentions in Alcuin's letters (two "Arn of Salzburg"); a toolchain's identifications, and the worker's |
| **History** | `pangloss_history` | An item's "History" panel; `/:type/:id/history` | Charlemagne in four versions; a factoid deleted and undeleted |
| **Zotero** | `Letter` (`ZoteroMeta(item_types=["letter"])`); `Book` | `/Letter`, `/Book` | Two letters and a book made by hand |
| **RDF** | `RDFMeta`, `RDFField`, `RDF_*` settings | `pangloss rdf check`, `pangloss rdf dump` | `Source` as "Text"; `Source.shelfmarks` in order; `Source.incipit` in Latin |
| **Admin** | `demo_app/admin.py` (`demo_counts`) | `/admin` | Run by `populate.py` with "store on sources" |
| **Derived** | `derived.py`; `_derives` on `Activity`, `Transfer`; `DerivedFactoid` | A person's derived relations; `pangloss derive graph social` | Every rule has a fact (`check_demo.py`); three derived factoids of siblings |
| **Network graphs** | `Person._network_meta` (`EgoNetwork("relations", source=DerivedEdges(types=[family, social, exchange, office]))`) | "Network" in the console of a person's page; `/network/Person/{id}` | Charlemagne: more than one kind of relation, and people two steps away |
| **Identity** | `SameEntity[Person]`, `SamePerson` | A person's "Said to be the same as" | Plain, denied, supposed; Charlemagne, Karolus and Carolus imperator a cluster of three |
| **Expectations** | `NegativeExpectation`; `Birth`, `Death`, `Childhood` (`Excludes`); `LegendaryFigure` (`fictional`); `ExpectedWith` (`defeated_by`), `LordOf` (`authority`) | "How expected was it?" on a denied statement | "Impossible" suggested of Louis before his birth, in his childhood, Hadrian after his death, Ganelon; "expected" of Grimoald at Capua; Grimoald's denial judged by two users; one excused by an illness, one whose ground failed |
| **Descriptions** | `MatchesCriteria` (`Person` allows it); `Description` | A description's card and its candidates | "the count of the March" (a shared description cited twice), "the abbot of Saint-Denis" in two places (`same_one`), "the pope" resolved to Leo III. (`$document` and `$derived` in stored criteria are not built) |
| **Comparison** | `CompareMeta` on the statements; `Vision` (`compared=False`), `Confirmed` (`orientation="before"`); `StatementJudgement` | A statement's "Compared"; "Carried out?"; `/compare/Activity/{a}/{b}` | Agree, disagree, contradiction, support, notable absence; carried out, otherwise, done not carried out, not carried out, breach, complied, permission used |
| Judgements learnt from | `COMPARE_LEARN_FROM = 10` | `pangloss compare status` | 20 judged pairs of assemblies; a change of mind on the coronation |
| Near pairs | `COMPARE_PROFILE = "who"` | "If these are the same person" on "Wido met the king's son at Pavia" | Guido of Spoleto, never merged |
| **Similarity and reconciliation** | `VectorsMeta`, `FastRPMeta`, `NamesMeta`, `VECTORS_*`, the profiles; `judges.py` | "Similar" on every page; `pangloss names search "Guido" --type Person`; "Suggested" in the reconcile dialog | The worker's suggestions in Alcuin's letters (none for Ganelon: the judge leaves him) |

## A demo made before 2026-12-08: the search text

The demo's models have `Searchable` markers since 2026-12-08 ([search-text.md](search-text.md)). The markers are no
migration of the demo's (`pangloss makemigrations --check` says "No changes"), but the core ships two migrations for
the new index and its state (`pangloss_memgraph` `0010_addindex` and `0011_addindex_addconstraint`), and the stored
nodes have no search text yet. On a database made before then, from `pangloss-demo/`, with the server stopped:

```bash
../.venv/bin/pangloss migrate              # the two shipped migrations; the server does not start before
../.venv/bin/pangloss search-text rebuild  # the aliases, sigla, incipits, and what namings and identifications say of each person
../.venv/bin/python check_demo.py          # the row "A person found by an alias and by a naming's name"
```

A database made by `reset.sh` since then has both.

## Found while making it

Making the demo of 2026-12-03 showed these, not fixed in the demo:

- *Mended 2026-12-07 (a1f1c3b2, `tagged_union.py`).* A factoid whose source is a `Source` could not be written
  again from what a read gives: the reference view of an entity with `reference_view_extra_fields` (`siglum`) that
  a document may name to be made (`create_on_reference`) was taken as its `Create` in the update's union, and refused. `populate.py` now writes its
  updates from the read as it is (its workaround, `for_update`, is gone). The factoids that wait for "This is..."
  and the reconcile worker still cite a `Letter` (`Alcuini epistolae`), as they did when that was needed: the data
  was left as it is.
- `pangloss sdk build` refuses the SDK: the client's `Factoid.Update` schema is not the server's (the numbered
  `$defs` of bound models come out in another order).
