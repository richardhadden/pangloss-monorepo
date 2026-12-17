# Database migrations 🚧

**Status: built, with a few gaps (marked ⏳).** It describes how changes to the models are applied to data that is already in the database, and what that needs. Sections 1 to 11 are the design as it was written, with an **As built** note under each part where the code differs; where a name, a command or a flag was simply wrong it has been corrected in place. Section 12 has the detail of what each change does to the data, what was measured, and what was found while building. **For how to use it, read the [user guide](../guide/migrations/README.md).**

## 1. The problem

The models are Python classes; the data is a graph that was written *by an earlier version of them*. When a model changes, three things can stop agreeing:

1. **The data and the new models.** A field was renamed, a type narrowed, a relation wrapped in a new object. The old data can no longer be read (`HeadView(**data)` fails), or can be read but is wrong.
2. **The database's own structure**: indexes, uniqueness constraints, the text indexes and any vector index an app asks for (`memgraph.md`). (Enums are not part of it: they are stored as the values of their members. They were Memgraph's native enums until 2026-10-21; sections 5.6 and 11 say why that was given up.)
3. **Derived data** that is stored, not computed: `head_node_id`/`head_node_type`, `meta.path`/`meta.semantic_spaces` (the nodes a node is nested in, and the spaces among them: [semantic spaces](semantic-spaces.md)), the `PGUrl` nodes, the reverse edges, the name of the edge model each edge's values are of (`pg_edge_model`), and on Memgraph the folded copy of a `label` that its text index is on (`label_folded`). A structural change has to keep these true.

A migration is a recorded, ordered, repeatable change that takes the database from one version of the models to the next.

**Goals**

- Most changes are *detected* from the models and written as a reviewable migration file, as in Django.
- Changes that are not safe or not obvious (a rename, a lossy conversion, a new required value) ask a person, and the answer is kept in the file.
- A migration is **code in version control**, run in order, once, and recorded in the database.
- It works on the graph as a graph: whole-database, set-based Cypher, not a load-and-resave of every document through the models.
- Large databases: resumable, batched, with a dry run and a backup.

**Non-goals (for a first version)**: zero downtime (the API is stopped, or put into read-only, while a migration runs); migrating *between* database backends; an "undo" for lossy changes (only what can be reversed is reversible).

**As built**: all five goals are met, on Memgraph and Neo4j alike (`pangloss_cypher.migrations`). The API need not be stopped: while a migration runs every write is refused and reads go on (7.3), and a server that was running answers 503 once a migration it did not have is applied, until it is restarted. A backup (`--backup`) is Memgraph's only: Neo4j Community has no online snapshot (7.4).

## 2. What is stored, and so what a change touches

A change to a model is a change to one of these. (From `memgraph.md`, confirmed against the demo database.)

| In the model | In the graph |
|--------------|--------------|
| A class | Labels on its nodes: its name, every parent class and trait name, its kind (`Document`, `Entity`, `Embedded`, `ReifiedRelation`, ...), `PGIndexableNode`; `HeadNode` on top-level nodes. Property `type` is the class name |
| A `str`/`int`/`float`/`bool`/`date`/`datetime`/`time`/`timedelta`/list literal | A node property of the field's name (absent when `None`); an aware `datetime` (or a list with one) not in UTC has the offset it was written at beside it, `name#offset` ([relations.md](relations.md#dates-and-times--2026-12-17)) |
| `Decimal`; a `UUID`, a URL, an email address, an IP address, a path, a regular expression, a fraction | A string property. The snapshot records the format (`{"type": "str", "format": "uuid"}`); a change between two types stored the same (`UUID` to `str`, a `Literal` of strings to `str`, a list to a set) is `StateOnly`: nothing is done to the data |
| A `Literal["a", "b"]` | The value, as a property of the type of the values |
| An `Enum` | The **value** of the member (a string or a number), as a plain property; nothing is made in the database for the enum |
| A `TypedDict` | A map property |
| An `AnnotatedValue[T]` | A map property `{value: ..., <extra fields>}` on the node |
| A relation to an Entity | A forward edge `(a)-[:field]->(b)` and a reverse edge `(b)-[:field_reverse {reverse: true}]->(a)`; the reverse name is `RelationConfig.reverse_name` or derived |
| A relation to a Document | The same pair of edges, to a node that is part of the same document: it has `head_node_id`/`head_node_type` |
| An `Embedded` field | A node (`Date`, labels `Embedded`, ...) joined by the same edge pair, with its literals as properties |
| A `ReifiedRelation[T]` field | A node of the relation class (`AtPage`, labels `ReifiedRelation`) with its own literals; edges `(a)-[:field]->(r)` (and `field_reverse` back) and `(r)-[:target]->(b)` (and `(b)-[:target_reverse]->(r)`) |
| A `SemanticSpace[T]` / `Conjunction` | A node, joined to its contents by `contents` (or the slots `cause`, `result`...). Everything below it has it on its `meta.path`, and a space in its `meta.semantic_spaces` |
| `ViaEdge[T, Edge]` | The edge model's fields as properties of **both** edges of the pair, and the name of the edge model as `pg_edge_model` on both, so that a change of the edge model finds its values wherever they are |
| A field that narrows a parent's field (`subclasses_parent_fields`) | The edge pair is written **again for each parent field**: `carried_out_by` and `involves` both exist, with the same properties |
| `create_with_id` + `accept_url_as_id` | `PGUrl {url}` nodes, linked by `has_url`, with a uniqueness constraint |
| `Fulfils[...]`, traits | Extra labels on the node |
| `label` | A property, and the text index `label_text` over every `PGIndexableNode` (on Memgraph over a folded copy, `label_folded`, which the backend writes beside it; on Neo4j over `label`) |

On Neo4j, which has no map properties, a `TypedDict`, an annotated value and a node's `meta` are kept as flat properties (`date.value`) or JSON text (`meta.path#json`): the migrations ask the backend's `MigrationDialect` wherever the two store a thing differently (§12).

Not changed by a model change, and so never migrated: `PGCreation`, `PGUpdate`, `PGDeletion` and `PGUndeletion` (they record who and when, not the content), `PGUser`. There is **no stored history of the content of a document** (`PGUpdate` is an audit record, not a version), so a migration does not have older versions to rewrite.

**As built**: with `pangloss-history` installed, every version's content *is* kept. Migrations do not rewrite it: a stored version is brought through the migrations since it was written when it is read (`pangloss_history/upgrade.py`, [history](history.md)).

Two consequences shape everything below:

- **A model is identified by its class name.** Labels and `type` are the class name, and the registry is keyed by name. A renamed class is a different class unless a migration says it is the same; two apps may not have models of the same name.
- **A field is a name in a model, and the name is the edge type or property key.** A rename is a rename of data, and cannot be told from "remove one, add another" by looking at the models alone.

## 3. Keeping track of the previous state

A migration compares *what the models were* with *what they are*. The old Python classes are gone, so the old state has to be kept as data.

### 3.1 The schema snapshot

A **schema snapshot** is a plain, JSON-serialisable description of the models, as they are stored. `pangloss_models.export.export_models()` (made for the interface, and described in `interface.md`) is the start of it: every model, its kind, parent, concrete subtypes, fields with their kind, types, validators, the types a relation can be to (through reified relations, semantic spaces and conjunctions), the reverse names, and the enums.

It has to hold *what is needed to write migrations*, which is more than what the interface needs. Add:

| Add to the export | Why |
|-------------------|-----|
| **Labels** of each model (class, parents, traits, `Fulfils`, kind) | to find its nodes, and to see that a label changed |
| **Storage** of each field: `property`, `map_property`, `edge`, `embedded_node`, `reified_node`, ... | what to rewrite |
| **Edge type names**: the forward name, the reverse name, and the extra edges of a narrowed parent field (`subclasses_parent_fields`) | edges are renamed, and removed, by name |
| The **edge model** and its fields | properties on edges |
| **`create_with_id`, `accept_url_as_id`** | `PGUrl` nodes |
| **Declaration order** (it is used to resolve generics) | to compare like with like |
| **Resolved generics**: the concrete type options of each parameter (`IdentifiedAs[Person]` is `IdentifiedAs` with `Target = {Person, Student}`) | a change of `Person` to `Person | Group` changes what edges may point at |
| A stable **model identity** and **field identity** (see 5.3) | renames |
| A **hash** of the whole snapshot | cheap "has anything changed" |

Not stored: validators that do not change data (`Ge(0)`, `MaxLen`) are kept for reporting, but are not in the hash that decides whether a migration is needed (changing them is a *check*, see 4.4). Nor is what a semantic space says of its contents (`veridical`, `fit`, `logical`, `unary`, `degree`) or a field's `attribution`: a change of them makes no migration ([semantic spaces](semantic-spaces.md#exported-and-not-data-)).

**Which keys are data** ✅ (2026-12-16): `snapshot.KEYS` lists every key the snapshot can have at each place in it (the whole, a model, a field, a relation's option, a wrapper's parameter, a fulfilment, an enum, a member, an index or constraint), each either data (compared by `diff`) or not, with why. `data_view` leaves out what is not data at its place only, never wherever the key is met (before, a key such as `description` or `default` was left out at every depth, and so was a `TypedDict`'s field of that name); a type, a field's `storage` and a model's `labels` are compared whole. A key at a place `KEYS` does not list is kept, as data. The fault this mends: `writtenByPeople` (from `hooks.not_written_by_people`) was in the data view and compared by nothing, so `makemigrations` found no change while the start-up check refused the models; it is not data now, nor are `standsInFor` and `protects` of a relation's option, a field's `key` and `typeVar`, and the snapshot's `version`. `pangloss-models/tests/migrations/test_migration_snapshot_keys.py` holds it: every key of snapshots with every feature on is in `KEYS` (a new key of the export fails until it is classified); for each key that is data, a change of it alone is found and replays to the new snapshot; a change of all that is not data is no change; and `replay(old, diff(old, new)) == data_view(new)` for pairs of worlds. `pangloss-interface/tests/test_snapshot_keys_typescript.py` holds every key the TypeScript types allow (the optional ones too) to `KEYS`, or to what only the interface's export adds (`extras`, from `hooks.definition_extras`, `interfaceMeta`, `readOnly`, `searchPatterns`, `edgePatterns`, ...), which a snapshot never has. A field of kind `typeVar` that comes to name another of its class's type parameters is not compared: what is stored is the values of the class's uses, whose parameters are.

**As built** (`pangloss_models.migrations.snapshot`): `build_snapshot(structure)` is `export_models()` plus each model's `labels` and each field's `storage` (`property`, `map_property`, `embedded_node`, `edge`, with the edge types and the extra pair of each parent field a relation narrows), what a model fulfils (`fulfils`), and the database's `indexes` and `constraints` when the backend says what it needs. `snapshot_hash()` is of `data_view()`, what is stored. There is **no identity apart from the name**: a model or field is matched by its name, and a rename is a change that a person confirmed (5.3).

### 3.2 Where it lives

**In the repository, per app**, as migration files, like Django: the state is not a file of its own, it is the result of replaying the migrations.

```
demo_app/
  models.py
  migrations/
    __init__.py
    0001_initial.py          # creates every model as they were
    0002_identified_as.py    # WrapInReified(...)
    0003_...py
```

Each migration file has:

```python
class Migration(MigrationBase):
    dependencies = [("demo_app", "0001_initial")]  # also other apps' migrations
    operations = [
        operations.WrapInReified(
            model="Statement",
            field="person",
            wrapper="IdentifiedAs",
            defaults={"certainty": 3},
        ),
    ]
```

Each **operation** describes a change in *both* worlds: `state_forwards(state)` changes the snapshot, and `database_forwards(tx, state)` changes the data. So replaying the operations from `0001` gives the snapshot as it was after any migration, without the old classes. A migration also stores the **hash of the snapshot it leaves**, as a check that replay and the operations agree.

> Why not store a full snapshot per migration? It is simpler to read and to diff, but a second source of truth that can disagree with the operations. The hash gives most of its checking for none of the duplication. A tool may *also* write `0002.snapshot.json` for review.

**As built** (`pangloss_models.migrations.files`): a migration is a module with no class in it. It has `dependencies` (lists of app and name, its own app's earlier one among them), `schema_hash`, and `changes = changes_from_data([...])`, the changes as plain data (`{"change": "AddField", "safety": ..., ...}`), with the answers a person gave filled in; it may also have `atomic = False`, `batch_size = N` and, when squashed, `replaces`. Its name is made from its changes (`0002_addfield_migperson_born`) unless `--name` gives one. A change is a record (`pangloss_models.migrations.changes`), not an operation with methods: `state.replay` applies it to a snapshot, and `pangloss_cypher.migrations.operations.apply_change` applies it to the data (7.1). No `.snapshot.json` is written. Two dependencies are never written in a file, as they are always there: the migration before in the app, and, for the first migration of an app, the first migration of the database backend's app (8, "the backend's app comes first").

### 3.3 What the database records

The graph says which migrations have been applied, and guards against two running at once:

| Node | Properties |
|------|------------|
| `(:PGMigration)` | `app`, `name`, `applied_when`, `applied_by`, `checksum` (of the operations as written), `schema_hash` (the snapshot after it), `status` (`running`, `applied`, `failed`), `cursor` (for a resumable one), `duration` |
| `(:PGMigrationLock)` | one; created with a uniqueness constraint, so a second `migrate` fails at once |

At start-up `pangloss run`/`dev` compare, for each app, **the hash of the current models' snapshot** with the `schema_hash` of the last applied migration. If they differ the server **refuses to start** (or starts read-only, a setting): either a migration is pending or the models have changed without one. This is the safety that stops a new model reading old data.

**As built**: `PGMigration` has `app`, `name`, `status` (`running`, `applied`, `failed`), `checksum`, `schema_hash`, `applied_when`, `applied_by`, `fake`, `duration`, `error` and `cursor` (`pangloss_cypher.migrations.record`); the lock is one `PGMigrationLock` (`id`, `acquired_when`, `acquired_by`). The check at start-up is in the lifespan of `pangloss-api` (`pangloss_models.migrations.startup`), so every way of starting the server has it. It looks only when the project has migrations, and finds three things: migrations not applied, one changed or lost after it was applied, and models that are not what the migrations come to (it then names what differs, by model, field and key, at most ten: `snapshot.differences`). `MIGRATION_CHECK` says what to do: `"error"` (the default) does not start, `"warn"` starts and warns, `"off"` does not look. There is no read-only start. A server that has started also watches for migrations applied after it (`MIGRATION_WATCH_SECONDS`, 7.3).

## 4. Finding what changed

`pangloss makemigrations` loads the current models (`initialise()`, no database), builds the snapshot, replays the existing migrations to get the old one, and **diffs** them into a list of operations.

### 4.1 The diff

Nodes of the comparison are models and fields, matched by their identity (5.3). For each pair:

1. **Models** only in the new: `CreateModel`. Only in the old: `DeleteModel`. In both: compare kind, parents, traits, abstract.
2. **Fields** of a model, matched by name: only in the new, `AddField`; only in the old, `RemoveField`; in both, compare storage, type and options, and emit the operation for what differs.
3. **Database structure** (indexes, constraints, the text index) is derived from the snapshot, and diffed the same way, so `initialise_database()` and a migration cannot disagree.

Then the operations are **ordered** (create models and enums before fields that use them; add before wrapping; remove last) and **merged** where one change is several differences (a rename seen as a removal and an addition, 4.2; a parent field and the field that narrows it, 5.4).

**As built** (`pangloss_models.migrations.diff`): `diff(old, new, confirmed, declined)` gives changes and questions (`PossibleRename`). Each change has a `phase` that orders it: renames first, then what others need (models, enums, indexes and constraints made, and a text or vector index dropped, 5.6), alterations, fields added, fields removed, what is gone, and last `RecomputeFulfils`. A model is compared by its kind, its labels, the options of 5.1, its fields and what it fulfils; a field by what 5.2 to 5.5 list. `planner.plan` shares the changes among the apps (a model or enum belongs to the app its class is in, or else the app whose migration made it) and checks that replaying them gives the models.

### 4.2 What cannot be known from the models

| Ambiguity | Why | Resolved by |
|-----------|-----|-------------|
| Renamed, or removed and added? | the names differ; so may be nothing else | **Always asked, on the command line.** `makemigrations` never infers a rename. When a field (or model) disappears and one of a compatible type appears in the same model, it asks `Was 'born' renamed to 'birth_date'? [y/N]`; a *no* is a removal and an addition (which loses the data). An explicit hint in the models, `Annotated[int, RenamedFrom("born")]` or `Entity.Meta(renamed_from="Human")`, is also an answer, and is also confirmed on the command line. In a non-interactive run a possible rename is an error (`--rename old=new` gives the answer) |
| A class moved to another module or app | identity is the name | none needed if the name is kept; a rename needs the hint |
| What value to give existing nodes for a new required field | the model has no default for the *old* data | **Ask**, or `Field(migration_default=...)`; written into the migration |
| How to convert a changed type | `str` to `int` may not parse | **Ask** for the conversion, or choose "fail on a value that does not convert" / "set to null" / "drop" |
| What a new object wrapping a relation should contain | `IdentifiedAs.certainty` has no value for old edges | **Ask** for the `defaults` |
| Which one to keep when a list becomes a single value | there may be several | **Ask**: the first of the list, or fail |

`makemigrations` is interactive in a terminal, takes answers on the command line, and refuses to guess in a non-interactive run. Nothing is written until the person has seen the operations.

**As built**: there are no hints in the models (`RenamedFrom`, `Meta(renamed_from=...)`, `Field(migration_default=...)`) and no `--rename`. A possible rename (a field removed and one of the same shape added in the same model; a model removed and one added that is like it, sharing at least half of all their fields; an enum removed and one added that share a member; a member of an enum removed and one added) is a question, `In 'Person', was the field 'born' renamed to 'birth_year'? [y/N]`. The values a change needs are asked in turn (`questions.answers_needed`) and written into the file, where they can also be filled in by hand. `--noinput` (and `--check`) never asks: a possible rename is then an error; an answer that may be left out (a value for the nodes that exist) is left out, and `makemigrations` says so (applying the migration fails only if the model has nodes); any other is an error. Some answers are never asked and are written into the file by hand when wanted: a type that does not convert fails unless the change's `on_failure` says `null` or `default` (with `default`), an enum converted to another follows `mapping` where the names differ, a list that becomes one value keeps the first (`keep: "first"`) or fails, and a narrowed relation's edges to what is no longer allowed fail or are removed (`on_narrowing: "remove"`).

### 4.3 Operations are written for the model, not for one place

A field is declared once, but used wherever its model is: a field of `Statement` is on `Activity` and `Transfer` too (they are `Statement`s, and so have the label `Statement`); a field of an `Embedded` `Date` is on every node of that class, wherever it hangs. So operations address **a model and a field** (`Statement.person`) and select by **label** (`MATCH (n:Statement)`), not by path through a document. That keeps one operation for one declaration, however deep or often it is nested, and it keeps the operation independent of which classes exist now.

The current classes **are not imported by a migration.** It is run against the snapshot (`state`) as it was at that point: `state.model("Statement").labels`, `.field("person").edge_type`. This is what lets old migrations keep working after the models have moved on.

### 4.4 Changes that need no data change, but a check

A change of **validators** (`Ge(0)`, `MaxLen(10)`, `Annotated[str, MinLen(5)]`), of `require_label`, or of a description changes no data but may make existing data invalid. These produce no operation. `pangloss check-data` (a new command; also run by `migrate`) reads every head node through its current `HeadView`, and reports each document that fails and why. It is the verification step after every migration, too.

**As built**: `pangloss check-data [--type T]… [--limit N] [--parallel N] [--move-merged --user U]` reads every Document and Entity not deleted (a nested document on its own as well as in its head; 16 at once by default), and also reports references left on an entity that was merged into another (`--move-merged` moves them, written as `--user`), merges that stopped part way, and citations that cite nothing now. `migrate` reads afterwards only the models the migrations could have made unreadable (`affected.affected_models`; `--check-all` reads all, `--no-check` none). As a change of validators makes no migration, `migrate` reads nothing for it: run `check-data`. Without a database, `pangloss check` (and the language server) warns of each change of the models not yet in a migration; when it finds none but the models are not what the migrations come to (a key of the export the diff does not compare: a fault of Pangloss), it warns of that, naming what differs, and so do `makemigrations` (which then exits with 1 under `--check`) and `migrate`'s warning afterwards.

## 5. The kinds of change

For each: how it is **detected** (from the diff), what it does to **data**, and how safe it is.

| Safety | Meaning |
|--------|---------|
| **S** safe | no data change; or only structure (an index) |
| **A** additive | data is added; needs a value |
| **T** transforming | data is rewritten; reversible if the information is kept |
| **L** lossy | data is removed, or cannot be converted back |
| **M** manual | needs a decision, or hand-written code (`RunCypher`/`RunPython`) |

A migration that loses data is asked about before it is applied (`--yes` to go on without asking), and wants
`--backup` or `--no-backup`. If the project has citations (`Cites[T]`, [duplicate entities](entity-identity.md)
part 3), `migrate` refuses a migration that deletes a class whose nodes are cited, naming how many citations and
which, unless `--acknowledge-citations` is given; with it, they are named before it asks, and after the migration the
citations that cite nothing now and did not before are named too: they say "removed since cited" until someone
changes them (`pangloss check-data` lists them too). A migration that deletes a class is refused while a merge of
entities of that class stands (done, or still running), whatever is given: undo the merge first (`pangloss unmerge`);
and so is a migration written by hand that makes an entity class another kind, or another kind an entity
(`StateOnly` with an `AlterModelKind`).
Both are asked of the database going forwards and going back, and not for `--fake`, `--plan` or `--dry-run`.

### 5.1 Models

| Change | Detected as | Data | |
|--------|-------------|------|---|
| Add a model | in new only | none (maybe indexes, enums) | S |
| Remove a model | in old only | `DETACH DELETE` its nodes, and the reverse edges that point at them; every field that referred to it must be gone first (the diff orders this). Documents hold the nodes of their tree, so removing a *nested* model changes the documents that contain it | L |
| Rename a model | hint, or asked | change the label and `type` on every node; work out again the paths (and semantic spaces) of the documents that have it on a path; edge types are unchanged | T |
| Add or remove a **parent class** or **trait** | parents/traits differ | add or remove the label on every node of the model (and so what a query for the parent finds) | T |
| Change the **kind** (Document to Entity, Embedded to Document...) | kind differs | **M**. A Document is nested in its head and an Entity is not: the node gains or loses `head_node_id`, `HeadNode`, its own `PGCreation`, and a parent that held it by edge keeps it by reference. Written by hand | M |
| `abstract` on or off | meta differs | none (it decides what can be written, and what a relation to the parent allows) | S |
| `create_with_id`, `accept_url_as_id` | meta differs | removing `accept_url_as_id` leaves `PGUrl` nodes (kept, or dropped by choice) | S |
| `create_on_reference` | not compared | none: no migration. It is not data (it says only what a payload may ask for, and nothing stored depends on it), as the interface's settings are not | |
| `require_label` on | meta differs | existing nodes with no label need one: **ask** (a default, or a field to copy) | A |
| Add/remove the **text index** or an index (including the label index of each class of document and entity, and the fields named in `Meta(indexes=...)`; the app of the model makes them) | derived | DDL | S |

**As built**: a renamed model is found only by asking (4.2). A change of **kind** is not allowed: `AlterModelKind` is found by the diff, and `makemigrations` refuses it with `PanglossMigrationNotSupported` (a new model, and the data moved by hand). `abstract`, `create_with_id`, `accept_url_as_id`, `require_label`, `use_in_semantic_space_label`, the type parameters and the parent are `AlterModelOption`s, which change nothing in the data: nothing is asked for `require_label`, and the `PGUrl` nodes are kept when `accept_url_as_id` goes. These are all the options the diff compares (`diff.MODEL_OPTIONS`); `indexes`, and a reified relation's `label_index`, are compared as the indexes they make (5.6). No other option of a `Meta` is compared, and none of them makes a migration: `create_on_reference`, `create_directly`, `global_search`, `label_template`, `companions`, `merge`, `ground`, `cited_with`, `review_status`, `view_extra_fields` and `reference_view_extra_fields` (those exported are in `snapshot.NOT_DATA_KEYS` or `HEAD_KEYS`, the others are not in the snapshot), and a semantic space's options (above). A parent's or trait's labels are `AlterModelLabels`.

### 5.2 Literal fields

| Change | Data |
|--------|------|
| **Add**, optional | none: an absent property is `None` | S |
| **Add**, required | set the property on every node of the model (and its subtypes) to the given default. Batched | A |
| **Remove** | `REMOVE n.field`. Reversible only if the values are saved | L |
| **Rename** | `SET n.new = n.old REMOVE n.old` | T |
| **Optional to required** | ask for a default for nodes without it, then as "add, required" | A |
| **Required to optional** | none | S |
| **Move up** to a parent class | none (the label of the parent is already on the nodes) | S |
| **Type**, widening (`int` to `float`, `str` to `list[str]`) | convert in place: `SET n.f = toFloat(n.f)`; `[n.f]` | T |
| **Type**, narrowing or incompatible (`str` to `int`, `float` to `int`, to a `date`) | per node conversion with `toInteger`, `date(...)`; a value that does not convert fails the migration, or is set to null/default (a choice, written in the migration) | T / L |
| **To or from `Decimal`** | stored as a string: convert to `toString(...)` / `toFloat(...)` | T |
| **A `datetime`, `time` or `timedelta` to `str`** | the text Python writes (as built, §5.2: not `toString`), a datetime at the offset it was written at (its `#offset`, which then goes); the other way, and between these, is written by hand | T |
| **Add**, with a default the class declares | the nodes that exist get the default: nothing is asked | A |
| **To an `Enum`** | `SET n.f = $map[toString(n.f)]` from the text of the old value to the value of the member: a string that is the value of a member stays; anything else is `null`, which fails, or is set to `on_failure` / `default`. From another enum, by the name of the member or a `mapping` of names. From another enum or a float, by value, not text (since 2026-12-17: a float's text is the database's own, `1` for `1.0` on Memgraph, `1.0E20` on Neo4j), and so are the values a change of a member's value or a removed member moves (`operations.enum_value_in`, `enum_value_changed`); an enum to `str` gives each member's text as Python writes it |
| **From an `Enum`** | to a string: `toString(n.f)`. Any other type is refused (by hand) |
| **List item type** | as above, applied with `[x IN n.f | convert(x)]` | T |
| **`TypedDict` shape** | rewrite the map: add keys (default), remove keys, rename keys | T / L |
| **Add a member to an `Enum`** | nothing to the data (state only) |
| **Rename a member** | the name only: nothing is stored of it, so nothing to the data (state only). If the *value* changes, `AlterEnumMemberValue`: every stored value of the old is set to the new, wherever the enum is kept (a field, a list, a `TypedDict`, an annotated value or a list of them, an edge). On Neo4j a list of `TypedDict`s or of annotated values (on a node or an edge) is JSON text, which Cypher cannot change a part of: since 2026-12-17 such a property is rewritten in Python, a page of 500 at a time in the order of the database's ids, only the nodes or edges whose value changes written again as the backend writes the value (`operations.kept_as_text`, `rewrite_enum_in_text`); counted first for a `RemoveEnumMember` with no `replacement`, as the Cypher counts, in batches with a `limit` (since 2026-12-17 each batch goes on from where the one before stopped: the place reached, the database id of the last row handled, is kept in a `PGMigrationCursor` node written in the batch's own transaction and removed when the holder is done, so each row is read about once rather than again from the start by every batch; a dry run and a rewrite at once keep no place; `test_a_rewrite_of_lists_of_maps_in_batches_goes_on_from_where_the_last_batch_stopped` counts the rows read), and a dry run counts the properties set as Memgraph's does for the same data. History's upgrade maps the values at the same places (`pangloss_history.upgrade.enum_mapped`: a literal, a list, a `TypedDict`, an annotated value, a list of either; before 2026-12-17 it mapped only a field or a list of the enum). Nothing of an enum's values is refused on Neo4j now. `conformance/test_migrations_enums.py` (forward, in batches, back, the dry run), `test_history_upgrade.py`. A removed and an added member with the same value are taken for a rename without asking |
| **Remove a member** | the values that have it are moved to the member that `replacement` names (asked), or it fails if any have it. Nothing is left in the database |
| **Rename an enum class** | nothing to the data: the enum's name is not stored (state only) |
| **Plain literal to annotated value** (`name: str` to `name: WithCertainty[str]`) | `SET n.name = {value: n.name, certainty: $default}` | T |
| **Annotated value to plain** | `SET n.name = n.name.value` | L (the extra fields) |
| **Add or remove a field of an annotated value** | rewrite the map property on every node that has it | A / L |

**As built**: a literal that becomes a list (`str` to `list[str]`), or the other way, is a change of the kind of the field (`ChangeFieldKind`), which `makemigrations` refuses, as it refuses a literal that becomes a relation; so is a single annotated value that becomes a list of them. The changes are `AddField`, `RemoveField`, `RenameField`, `AlterNullability`, `AlterLiteralType`, `AlterListItemType`, `LiteralToAnnotatedValue`, `AnnotatedValueToLiteral` and `AlterAnnotatedValue`, and for enums `CreateEnum`, `AddEnumMember`, `RenameEnumMember`, `AlterEnumMemberValue`, `RemoveEnumMember`, `RenameEnum` and `RemoveEnum`. What a removal loses is not saved (`keep=True` will not be built: §12); going back gives the field again without its values. A field moved up to a parent is no change of the subclass (its fields are all it has, inherited or not): the parent's `AddField` gives a value only to the nodes that have none.

The conversions built (`pangloss_cypher.migrations.conversion`): `str` to `int`, `float`, `bool` (`"true"`/`"false"`), `decimal`, `date`; `int` to `float`, `str`, `decimal`, `bool`; `float` to `int`, `str`, `decimal`; `bool` to `str`, `int`; `decimal` to `str`, `float`, `int`; `date`, `datetime`, `time` and `timedelta` to `str`; a string to an enum and an enum to `str` or another enum. Between two types stored the same (`UUID` and `str`, a `Literal` of strings and `str`) the change is written as a `StateOnly` and nothing is done. Any other pair is refused when applied ("Converting `X` to `Y` is not supported: write it by hand"). The same conversions in Python (`pangloss_models.migrations.conversion`, `CONVERSIONS`), for a version that history upgrades and the values of a stored search pattern; a type taken as it is stored first, as the Cypher does (2026-12-16: `datetime`, `time` and `duration` to `str`, and a `Literal` of strings taken as a `str`, were missing). `pangloss-history/tests/test_history_conversions.py` fails when a pair is converted on one side only. A value made text is **one text**, in Python and on both databases: the text Python writes for it, which is how a version in history keeps it. A datetime or a time as pydantic writes it (`isoformat()`: `2024-01-02T03:04:05`, `2024-01-02T03:04:05.250000`, `Z` for UTC, an offset but no name of a zone), a duration as pydantic's ISO 8601 (`P1DT2H`, `PT0S`, `-PT1H`, a year of 365 days: `P1Y35DT3.5S`), a float as Python's `str` (`1e+20`, `3.0`, `nan`), to `str` and to `decimal` alike. Neither database's `toString` writes these (measured 2026-12-16: Memgraph `2024-01-02T03:04:05.000000`, `03:04:05.000000`, `P1DT2H0M0.000000S`, `P0DT-1H0M0.000000S`, `100000000000000000000`, `3`; Neo4j `2024-01-02T03:04:05.25`, `P-1DT23H`, `1.0E20`, `NaN`), so the Cypher builds it (`pangloss_cypher.migrations.conversion`): a datetime's and a time's from the database's text, the same Cypher on both; a duration's from its seconds and microseconds, which the backend gives (`MigrationDialect.duration_parts`); a float's from the backend (`MigrationDialect.float_text`). Neo4j writes a float's shortest digits (Java's), written again as Python does; of a subnormal float (below `2.2250738585072014e-308`) Java may write two digits where Python writes one, so such a value does not convert there (it is counted and dealt with as `on_failure` says, not changed silently). **Memgraph cannot**: its `toString` of a float loses digits (`0.30000000000000004` is `0.3`, `1e-300` is `0`, `12345678.9` is `12345678.900000000372529`), so on Memgraph `float` to `str` and to `decimal` are refused when applied ("not supported on this database ... write it by hand"; a `RunPython` can). `pangloss_testing/conformance/test_history_upgrade.py` holds the three to the same text on both backends: the migration against history's upgrade for each type, and the very expression against `convert_value` for some 30 to 90 values of each (fractions of a second, offsets, negative and long durations, floats from `1e-300` to `1e300`, `nan`, `inf`). A datetime with a named zone and a `time` with an offset are not stored (an aware datetime is stored with a fixed offset, and a time with an offset is refused when validated: [relations.md, "Dates and times"](relations.md#dates-and-times--2026-12-17)).

**The offset beside an aware datetime (2026-12-17).** An aware datetime is stored in UTC with the offset it was written at in the property beside it, `name#offset` (a list of them for a list; a key `value#offset` in an annotated value's map, flat `note.value#offset` on Neo4j). Every operation that moves, copies or drops a value does the same to what is beside it (`operations.beside`, `taken_off`, `offsets_copied`, `offsets_off`; `migration_dialect.map_key` in maps): a field renamed, removed, made optional, given a default (the default's offset is written with it), the type of a field or a list's items changed, an edge model's field renamed or removed, an annotated value's class changed (`AlterAnnotatedValue`, which pages values through Python and writes the offsets again, `offsets_written`), a literal made an annotated value and back (Memgraph's map is given its `value#offset` key only when there is an offset: `MemgraphMigrationDialect.set_map`), values moved into and out of an embedded object or a wrapper. A datetime made text is the text it was written as (`conversion.written_text`: the UTC value with the offset added, then the offset's text, `+05:30`; Memgraph's dry run counts a `SET` of null as a change, so an offset is taken away with `REMOVE` and copied with a `FOREACH` that writes nothing for none). `conformance/test_migrations_datetime_offsets.py` holds each of these on both backends, at once and in batches, including the moves into and out of an embedded object (`LiteralsToEmbedded`, `EmbeddedToLiterals`) and an edge model's values moved by a wrapper (wrapped, unwrapped, `ChangeWrapper` either way; since 2026-12-17), and `test_history_upgrade.py` the text against history's upgrade (a version keeps the text as written, so the two agree). A value written before 2026-12-17 has nothing beside it and is converted as stored.

**An annotated value's own class is migrated in the data** ✅ (2026-12-16). A field added to, removed from, renamed on or given another type on the class of an annotated value (`WithCertainty` given `source: str`) is found as an `AddField`, `RemoveField`, `RenameField`, `AlterNullability`, `AlterLiteralType` or `AlterListItemType` of that class, and a change of what a field's annotated value is (another class, or `WithCertainty[str]` to `WithCertainty[int]`) as an `AlterAnnotatedValue`. An annotated value is a map on the node that holds it (in Neo4j flat properties, `name.value`, or for a list JSON text, `name#json`), not a node of that class, so these rewrite the maps of every node whose field holds that class, single or in a list (`operations.annotated_class_change`, `alter_annotated_value`): read as the backend decodes them, changed in Cypher on parameters, and written encoded again, a page of `ANNOTATED_PAGE` nodes at a time and in batches with `--batch-size` (a dry run counts what would be set). A field added takes its `default` as a node's field does (asked the same way; a list takes `[]`; one that may be empty, `null`), and with none fails if any value exists; a type changed uses the conversions below, with the same `on_failure`/`default`. `AlterAnnotatedValue` to another class keeps the fields both classes have, drops those only the old has, and gives those only the new has their `defaults` (asked for each required literal, and may be left out: it then fails if any value exists); its `value` is converted when the value type differs (`on_failure`, `default` in the file). Refused when applied (`PanglossMigrationNotSupported`): a field both classes have with another type, and a change of the class's fields other than these (an annotated value's fields are literals). [History](history.md) upgrades its stored versions through the same changes (`pangloss_history.upgrade`: `holders_of` gives the maps, `alter_annotated_value`). Conformance: `test_migrations_annotated_classes.py`.

### 5.3 Identity (the rename problem)

Every model and field has a **stable identity**, which starts as its name and is kept in the snapshot. A rename is an operation that says "the field that was called `a` is now `b`", and from then on identity follows the name `b`. `makemigrations` resolves the ambiguity of 4.2 by **always asking on the command line**; it never infers a rename silently. (As built, the identity is the name itself: nothing else is kept, and there are no hints in the models, 4.2.)

The identity of a *relation* is the pair `(model, field)` and so also names its two edge types. A change of `reverse_name` alone renames the reverse edge type and nothing else.

### 5.4 Relations

| Change | Data |
|--------|------|
| **Add**, a list or otherwise optional | none | S |
| **Add**, a required single relation | there is nothing to point at: **ask** for an entity (by id/URL) or fail; usually the field should be made a list or declared in two steps | A / M |
| **Remove** | delete the forward and reverse edges named for it, and the **nodes it owned** when it is a relation to a Document (they are part of the tree): a delete of a subtree. Entities are only referred to, so are kept | L |
| **Rename** | rename the forward edge type and the reverse edge type (`field` and `field_reverse`), and the edges of every parent field it narrows. There is no in-place rename of an edge type in Memgraph; it is a replacement, either `refactor.rename_type` (MAGE) or plain Cypher (5.8), and both **keep the properties** (including `reverse: true`) and run in a transaction | T |
| **Change `reverse_name`** | as a rename, for the reverse edges only | T |
| **Target widened** (`Person` to `Person | Group`, a new subclass, a trait gaining an implementer) | none | S |
| **Target narrowed** (`Person | Group` to `Person`, `Agent` to `Person`) | **check** the edges: those that point at a label that is no longer allowed make the migration fail, or are removed (a choice) | L |
| **Single to list** | none: one edge is a list of one | S |
| **List to single** | nodes with more than one edge need a choice: keep the first of the list (✅ since 2026-11-08 by its position; it had been by the database's edge id, which Neo4j reuses), keep by a property, or fail. Others' edges are removed | L |
| **Entity target to Document target** (or the reverse) | **M**: the target stops being a thing that is referred to and becomes part of the document (or the reverse); the node needs `head_node_id`, and entities have an identity of their own. Written by hand | M |
| **Relation to an embedded object, or to literals** | **M** (see 5.5) | M |
| **Add or remove `ViaEdge[T, Edge]`** | set `Edge`'s fields on both edges of every pair (defaults, asked); or remove those properties | A / L |
| **Edge model field changed** | as for literal fields, on edges: `SET e.f = ...` | T |
| **Narrow a parent field** (`subclasses_parent_fields` added) | write the second edge pair for the parent field beside each existing one (copying properties); removed: delete the extra pair | A / L |
| **Wrap in a reified relation** (`person: Person` to `person: IdentifiedAs[Person]`) | **insert a node**: see section 6 | T |
| **Unwrap** | the reverse: rewire edges to the target and **drop the relation node and its fields** | L |
| **Change a reified relation's fields** | literal-field rules, on the relation's nodes (by its label) | A / L / T |
| **Change what a reified relation's parameter allows** (`IdentifiedAs[Person]` to `IdentifiedAs[Person | Group]`) | as widening or narrowing, on the `target` edges | S / L |
| **Wrap or unwrap in a semantic space** (`Statement` to `Negative[Statement]`) | insert (or remove) the space node between the parent and the contents, **and recompute** `meta.path` and `meta.semantic_spaces` for everything below it | T |
| **Conjunction**: add, remove, or change a slot | as a reified relation: a node with one edge per slot. **Decided: not generated.** Wrapping a relation in a conjunction has several slots and nothing says which one an existing node fills, so it is always written by hand (`RunCypher` / `RunPython`, then `StateOnly`) | M |

**As built**: a relation is added, removed and renamed by the same `AddField`, `RemoveField` and `RenameField` as a literal (there are no `AddRelation`, `RemoveRelation` or `RenameRelation`); the rest are `AlterRelationTarget`, `AlterCardinality`, `AlterReverseName`, `AlterParentFields`, `AlterEdgeModel`, `WrapRelation` and `UnwrapRelation` (for a reified relation and for a semantic space alike), and `ChangeWrapper` (one reified relation for another). Edge types are renamed with plain Cypher (5.8). A field of an edge model added, removed, renamed, converted or made required is changed on the edges, and wrapping or unwrapping a relation keeps the values on its edges (both ✅ 2026-12-10, §12).

Differences from the table:

- **A required single relation added** asks nothing and writes nothing (there is nothing to point at): the nodes that exist cannot be read until they have one, and the check after `migrate` lists them. A single relation may be optional (`Person | None`): made optional, or required again, it is an `AlterNullability`; made required, the migration checks that every node has one and fails, before changing anything, naming how many have not. A list made a required single value (`list[Person]` to `Person`) is checked the same way (`AlterCardinality(required=True)`).
- **An edge model** put on, changed on or taken off a relation's own edges is `AlterEdgeModel(old=[...], new=[...])`; on the edges of what a wrapper the relation holds holds (`Identification[Person]` to `Identification[ViaEdge[Person, Certainty]]`), where the wrapper is there before and after, it is `AlterEdgeModel(..., held=["Identification.target"])`, a step for each wrapper's field from the relation inwards (2026-12-15). The values of the new edge model's required fields are asked, for those the edges had none of. A wrap or unwrap carries the values itself, and gives no `AlterEdgeModel`.
- **An entity target to a document target** (or back) is not told apart: it is an `AlterRelationTarget` that removes one class and adds another, so the edges to the old target fail the migration (or are removed, with `on_narrowing: "remove"`), and nothing is made of them. The data is moved by hand first. **A relation to an embedded object or to literals** is a change of the kind of the field: refused (`ChangeFieldKind`).
- **A conjunction** is found (`WrapRelation` with `wrapper_kind` `conjunction`), and refused when applied, as decided.

### 5.5 Embedded objects

| Change | Data |
|--------|------|
| **Literals to an embedded object** (`when: date; precision: str` to `date: Date`) | create one `Date` node per owner with the old properties moved into it; remove them from the owner. The edge pair is `date` / `date_reverse` | T |
| **Embedded to literals** | copy the properties back, delete the node | T / L |
| **Field of an embedded model** | literal-field rules, on nodes **by the embedded label**: they are wherever it is used | any |
| **Embedded subtype added** | none | S |
| **Embedded to a reified relation, or to a Document** | **M** | M |

**Embedded subtypes** (2026-12-15): an embedded field's `types` are compared (in `data_view`) as the classes it
names, a class that is a subclass of another among them left out (`snapshot.named_types`, by the models' labels). A
subclass declared anywhere, by the same app, another app (the calendar families `pangloss_dates.julian`,
`pangloss_dates.gregorian`) or a project, is held by every field that names its parent without that field changing: its
`CreateModel` is in the migration of its own app, and nothing is written into the app of the field. A subclass taken
away is a `DeleteModel` (lossy: its nodes go). What a change to a subclass makes unreadable reaches the fields that name
its parent (`affected`, by the labels). Before, the subclass widened each such field, and `makemigrations` wrote an
`AlterEmbedded` into the field's app, a package among them.

`AlterEmbedded` (a field that names other classes, or one class for another) that only widens changes nothing in the
database. One that stops naming a class acts as `AlterRelationTarget`'s narrowing (lossy, `[LOSES DATA]`, only when it is told to remove)
(`operations.alter_embedded`, 2026-12-16): while any node of the field is of a class it no longer allows (none of its
labels is one the field names), the migration fails, saying how many, unless the file says `on_narrowing: "remove"`,
which deletes them with what they own (in batches with `--batch-size`). The answer is in the file, not asked; going back
gives `on_narrowing: "fail"`. One embedded class for another that is not a widening (`date: ExactDate` to
`date: OtherDate`) is the same. History follows it (`pangloss_history.upgrade.alter_embedded`: removed, not blocking,
or a problem). Conformance: `test_migrations_embedded_narrowed.py`.

**As built**, for the rest of the table: literals to an embedded object and back are `LiteralsToEmbedded` and
`EmbeddedToLiterals` (found when an embedded field is added and literal fields of the same name and type as its fields
are removed, or the other way); an embedded field added that is not made of literals is an `AddField` that makes a node
for each owner (`add_embedded`), asking the values of its required fields (`default.<field>`, which may be left out),
and refused, when the model has nodes, if the field can hold several classes. An embedded field that becomes a reified
relation or a document is a change of the kind of the field: refused.

**An app inside an app**: a package within an installed app that has `migrations` of its own is an app of its own
(`pangloss_dates.julian`), with an app name that has a dot. Its models belong to it only when it is installed; a model
of it used while it is not is refused by the planner, saying what to add to `INSTALLED_APPS` (`planner.app_not_installed`).

### 5.6 Database structure

Indexes, constraints and the text index are derived from the snapshot and diffed like fields; the operations are `AddIndex`, `RemoveIndex`, `AddConstraint` and `RemoveConstraint`. A text index, like a vector index, has a name, so one whose property changes under the same name is a remove and an add: its `RemoveIndex` is in the phase of what is made and comes first (2026-12-09; before, the add found the name there and made nothing, and the remove then dropped it, on both backends). Tested on both: `conformance/test_text_index_migration.py`. After this is done, `setup-database` is only for a database that has no migrations yet.

**As built**: an index entry has a `kind`: `label`, `label+property`, `text` (with a `name`; `label_text` and `search_text`, which has two properties) or `vector` (§12); a constraint is `unique`. They are the database package's (`migration_backend.structure()`), the models' (the label index of each class of document and entity, `Meta(indexes=...)`, a reified relation's `label_index`), and what an installed app's `structure` module asks for. Each is made by the migration of the app it names (`app`; not stored), which is the backend's app for its own (`pangloss_memgraph/migrations`, `pangloss_neo4j/migrations`: the shipped migrations include the text index dropped and made again, Memgraph's `0006`). Not tried by `migrate --dry-run`.

**DDL is not transactional.** Memgraph refuses index and constraint changes inside an explicit transaction, so each runs on its own, in an auto-commit session, and is idempotent (checked against `SHOW INDEX INFO` / `SHOW CONSTRAINT INFO` first). Neo4j's are made the same way, between the migration's transactions (`IF NOT EXISTS`, `IF EXISTS`). Do not use `execute_query` or a transaction function for them: the driver treats Memgraph's *Not yet implemented* as a transient error and retries it with backoff for minutes.

**Why enums are not Memgraph enums.** They were, until 2026-10-21, and they cost: `CREATE ENUM` and `ALTER ENUM ADD VALUE` work, but removing a member and dropping or renaming an enum are *not implemented*, DDL cannot be in a transaction, the driver retried the error for minutes, a replaced enum stayed in the database for ever, and an enum value cannot be a query parameter or be handled by MAGE's `to_tree`. Storing the value of the member as a plain property removes all of it, and costs only the database no longer checking the value (the models do, and `check-data` finds a bad one).


### 5.7 Derived data a structural change must keep true

Any operation that adds, removes or moves nodes must also keep:

- `head_node_id` and `head_node_type` on every new node: the head of the node it is inserted beside (`coalesce(s.head_node_id, s.id)`);
- `meta` of a new node: `created_by`, `created_when` copied from its neighbour (a migration is not a user's edit); its `path` and `semantic_spaces`, and those of everything below it, **worked out again** for the document (`recompute_contexts`), since a node put on or taken off the way changes the path of all that follows;
- the **reverse** edge of every forward edge, with `reverse: true`;
- the labels (class, parents, traits, kind, `PGIndexableNode`);
- the extra edge pairs of narrowed parent fields;
- `PGUrl` nodes and their uniqueness;
- soft-deleted nodes: **they are migrated too** (they can be undeleted).

A shared set of helpers (`insert_between(...)`, `copy_meta(...)`, `add_reverse(...)`, `relabel(...)`) implements these once, and operations are written with them.

**As built**: there are no helpers of those names. The operations are functions of `pangloss_cypher.migrations.operations`, one for each kind of change, which keep these rules themselves; what is shared is `recompute_contexts` (the paths and semantic spaces of the documents touched, worked out again by the models' own `propagate_context`), the `meta` of an inserted node (who and when only: its path comes from the recomputation), the edge model an edge's values are of (`pg_edge_model`, written by every change that moves or makes edges with values), and the backend's `MigrationDialect` for what the two databases store differently (a `meta`, an annotated value, a `TypedDict`). After any change that may set a `label` (a field called `label` added, removed, renamed or converted; a `RunCypher` or `RunPython`), the backend writes again what it derives from it (`MigrationDialect.rederive`: Memgraph's `label_folded`).

### 5.8 Renaming edge types

There is no in-place rename: an edge's type is fixed when it is created, and `refactor.set_type` does not exist. What was tested (Memgraph 3.13.1 with MAGE; see 11):

| | |
|---|---|
| `CALL refactor.rename_type(old, new, rels)` (MAGE) | works on a list of edges, in either direction (so for `field` and `field_reverse` alike); **keeps all properties**, including `reverse: true` and a `ViaEdge`'s fields; the edges get **new ids** (it is a replacement); it works inside an explicit transaction, and a rollback undoes it |
| Plain Cypher `MATCH (a)-[e:old]->(b) CREATE (a)-[n:new]->(b) SET n = properties(e) DELETE e` | the same result, and the same speed (50,000 edges: 0.11 s either way) |

So "replace all of them" is what happens either way; the procedure only saves writing it. **The plain Cypher is the default**, because it needs no MAGE (the backend is plain Memgraph), is as fast, and is one code path; `rename_type` could be an optimisation. (As built, it is the only way, and the same on Neo4j.) For a large graph it is run in batches (`WITH a, e, b LIMIT $batch`; the next batch finds only what is left), each its own transaction, the old type being the cursor.

`refactor.extract_node` and `refactor.collapse_node` (MAGE) were looked at for wrapping and unwrapping a relation (section 6) and **not used**: `extract_node` makes the node from the edge and gives it the *edge's properties as its own*, cannot be followed by a `SET` in the same statement (*Update clause can't be put after calling a writeable procedure*), and does not make the reverse edges, ids, `head_node_id` or `meta`; `collapse_node` needs exactly one edge in and one out, and the real node has the reverse edges too. Plain Cypher does all of it in one statement.

## 6. Worked example: wrapping a relation in a reified relation

```python
# before
class Statement(Document):
    person: Person


# after
class IdentifiedAs[T](ReifiedRelation[T]):
    certainty: int


class Statement(Document):
    person: IdentifiedAs[Person]
```

### Detection

The snapshots differ in two places: a **new model** `IdentifiedAs` (kind `ReifiedRelation`, field `certainty: int`, parameter `T`), and **the type of `Statement.person`** changed from `entity: Person` to `reified: IdentifiedAs{T: Person}`. `makemigrations`:

1. emits `CreateModel("IdentifiedAs")` first (a model, so a new label; no data);
2. notices that the old target set (`{Person}`) equals the new parameter's, and the field name is the same, and proposes **`WrapInReified`** instead of "remove the field, add a field" (which would lose every edge);
3. needs a value for `certainty`, which old edges have no equivalent of: **asks** (`IdentifiedAs.certainty has no value for existing relations. Value (or Enter to fail):`), and writes the answer in the operation.

```python
operations = [
    CreateModel(
        "IdentifiedAs",
        kind="ReifiedRelation",
        parameters=["T"],
        fields=[("certainty", "int")],
    ),
    WrapInReified(
        model="Statement",
        field="person",
        wrapper="IdentifiedAs",
        defaults={"certainty": 3},
    ),
]
```

### The data

Before, for one `Statement` (a nested node of some head document, or a head itself):

```
(s:Statement)-[:person]->(p:Person)
(p)-[:person_reverse {reverse: true}]->(s)
```

After (as `AtPage` is stored in the demo database):

```
(s)-[:person]->(r:IdentifiedAs:ReifiedRelation:PGIndexableNode {certainty: 3, ...})
(r)-[:person_reverse {reverse: true}]->(s)
(r)-[:target]->(p)
(p)-[:target_reverse {reverse: true}]->(r)
```

and the old `(p)-[:person_reverse]->(s)` is gone: the reverse of the entity now leads to the relation node, and the document is found from there (that is how `Person.get` reads `person_reverse` through reified relations). In Cypher, run in batches (a page of `$ids` of new nodes, made in Python: UUIDs are `uuid7`, as elsewhere):

```cypher
MATCH (s:Statement)-[old:person]->(p)
WHERE NOT p:IdentifiedAs                        // idempotent: skip what is done
WITH s, old, p ORDER BY s.id, p.id LIMIT $batch // one batch
OPTIONAL MATCH (p)-[old_reverse:person_reverse]->(s)
WITH collect({s: s, old: old, p: p, old_reverse: old_reverse}) AS rows
UNWIND range(0, size(rows) - 1) AS i
WITH rows[i].s AS s, rows[i].old AS old, rows[i].p AS p,
     rows[i].old_reverse AS old_reverse, $new_ids[i] AS new_id   // uuid7s, made in Python
CREATE (r:PGIndexableNode:ReifiedRelation:IdentifiedAs {
    id: new_id, type: 'IdentifiedAs', certainty: $certainty,
    head_node_id: coalesce(s.head_node_id, s.id),
    head_node_type: coalesce(s.head_node_type, s.type),
    meta: s.meta })        // creator and times of its neighbour; the paths are worked out again after
CREATE (s)-[:person]->(r)
CREATE (r)-[:person_reverse {reverse: true}]->(s)
CREATE (r)-[:target]->(p)
CREATE (p)-[:target_reverse {reverse: true}]->(r)
DELETE old, old_reverse
```

The ids of the new nodes are given as a parameter, so that they are `uuid7` as everywhere else. The statement is repeated until the `WHERE` finds nothing. (This is a sketch of the shape; the real one is checked against Memgraph in the operation's tests.)

### What the complexity of the model adds

The same operation has to cope with:

- **Subclasses.** `MATCH (s:Statement)` finds `Activity` and `Transfer` too, as they carry the label. Nothing per subclass is written.
- **Narrowed parent fields.** If `Activity.carried_out_by` narrows `Statement.person`, the graph has *two* edge pairs (`carried_out_by` and `person`) to the same entity. The operation is **expanded** to every field in the chain, and the wrapper node is shared: one relation node, with *both* names for the edge to the statement. (The diff reports this as one change and the generator does the expansion from the snapshot's `edge_types`.) A narrowed field must itself become `IdentifiedAs[...]`, as the model validation requires: if only the parent changed, the models would not initialise.
- **Edge properties.** If the old relation was `ViaEdge[Person, Certainty]`, its properties are on the old edges: they are **moved** to the new relation node (if the wrapper has fields of those names) or fail, or are dropped by choice.
- **Where it is.** `s` may be a head, nested in another document, inside an `Embedded`, under a `Negative[...]` or a `Causes` slot. `head_node_id` is copied from `s`; the new node's path and semantic spaces, and those below it, are worked out again for the document afterwards, so the new node is on the path of what it holds.
- **Deleted documents.** Soft-deleted nodes match too, and are migrated.
- **A union.** `person: Person | Group` to `IdentifiedAs[Person | Group]`: the same operation; the `WHERE` just does not name the target label. If the target set changed as well, the target-narrowing check (5.4) runs.
- **Volume.** Repeated batches, each its own transaction, with the `WHERE NOT p:IdentifiedAs` as the cursor, so the operation can be **stopped and restarted**.

### Reversing

`UnwrapReified` runs the same in the other direction (`MATCH (s)-[:person]->(r:IdentifiedAs)-[:target]->(p)`), re-creates the direct edges and **deletes `r` and its `certainty`**. It is reversible as a graph but not as data: `certainty` is lost, so the migration is marked **lossy** and `migrate --backwards` asks for confirmation (`--backup` keeps what is lost; so does [history](history.md), if it is installed: the earlier versions have it).

### As built

The changes are `CreateModel` and `WrapRelation` (with `wrapper_kind` `reifiedRelation`; the reverse is `UnwrapRelation`), and the values for the wrapper's fields are its `defaults`, asked for each required literal of the wrapper (`IdentifiedAs.certainty for the relations of Statement.person that exist`, `questions.answers_needed`). Two points differ from the sketch above: the values on the old edges (a `ViaEdge`'s) are not moved to the new node, but to the edge that keeps them as the write puts them, the edge into the wrapper or the wrapper's edge to what it holds (§12, the rows of `WrapRelation`; before 2026-12-10 they were dropped); and a batch takes `N` relations at a time, those done being no longer there to wrap. There is no `migrate --backwards`: a migration is undone by `pangloss migrate <app> <target>`, going back to an earlier migration of the app (undoing what follows it, in every app), or `pangloss migrate <app> zero` to undo them all. The reversal is worked out from the snapshot (`migrations/reverse.py`); one that loses data wants `--backup` or `--no-backup`, and `--yes` or a confirmation, as going forwards does (§12, "going backwards").

## 7. How operations are run

### 7.1 Operations

```python
class Operation:
    reversible: bool
    lossy: bool

    def state_forwards(self, state): ...  # change the snapshot
    def database_forwards(self, tx, state): ...  # change the data; state is *before*
    def database_backwards(self, tx, state): ...  # optional
    def describe(self) -> str: ...  # for --plan
```

A migration is a list of operations; `RunCypher` and `RunPython` (which gets the `state`, a transaction and the helpers of 5.7, **not** the model classes) are for what the generator cannot do, such as a change of kind. Hand-written ones are reviewed like any code, and `makemigrations --empty` makes a file to put them in.

**As built**: there is no `Operation` class. A change is a frozen record (`pangloss_models.migrations.changes`) with a `safety` (`safe`, `additive`, `transforming`, `lossy`, `manual`), a `phase` and `describe()`; `state.replay` is its `state_forwards`, `pangloss_cypher.migrations.operations.apply_change(tx, change, state)` its `database_forwards` (`run_ddl` for an index or constraint, outside a transaction), and going back is not a method: `migrations/reverse.reverse_changes` works out the inverse changes from the snapshot. The design's table of operations named some that were never made (`AlterField`, `AddRelation`, `RemoveRelation`, `RenameRelation`, `WrapInReified`, `UnwrapReified`, `WrapInSemanticSpace`, `UnwrapSemanticSpace`; `convert=`); these are the changes there are, all 43. **Asked** is what `makemigrations` asks (`questions.answers_needed`), and is written into the file; **in the file** is an answer that is never asked, set by editing the migration. What each does to the data, in detail, is in the table of §12. **The rating says what the change does to the data as it is written, with its answers** (stated once, with a row for every change, in `pangloss-cypher/tests/test_migration_ratings.py`, which fails for a change with no row): `safe`, nothing stored is changed (nothing, the database's structure, or a check that fails the migration where something is in the way); `additive`, values given only where there were none; `transforming`, what is stored rewritten and none of it lost; `lossy`, something stored removed or written over; `manual`, refused. It agrees with the data handler (a change that only checks fails before it writes anything) and with `reverse.loses_information` (undoing an `additive` or `transforming` change may still not bring back what was there: a value converted, nulls given a value; the undoing of a `lossy` one is lossy by its rating). Only `lossy` changes what a command does (`[LOSES DATA]` where `makemigrations`, `migrate` and `migrate --plan` list the changes, and a migration with one needs `--backup` or `--no-backup` and `--yes` or a confirmation; going back, the same for a reversal that is lossy). The rating is not part of a migration's checksum (`files.checksum_of` leaves `safety` out, since 2026-12-16), so correcting one does not change the checksum of a migration applied before; a record whose checksum was of the changes with their ratings, before, is still accepted (`files.checksums_of`, the ratings as they were in `RATED_BEFORE`; `test_migration_snapshot_keys.py`). The `"safety"` a file has written in it is not read.

Corrected 2026-12-16: `RemoveEnum` is `safe` (it was `transforming`, though nothing is done to the data), and `AlterEdgeModel` is `lossy` when an edge model is taken off (it was `additive` whenever a new one was given, though the fields of the old are taken off the edges). Then, by the rule: `AddConstraint` is `safe` (DDL only; it was `additive`); `RemoveEnumMember` is `lossy` with a `replacement` (the values merged into another member's cannot be told apart again) and `safe` without (it only fails where a value has it; it was `transforming`); `AlterNullability` to required is `additive` with a `default` and `safe` without (a relation or an embedded object is only checked; it was `additive`); `ChangeWrapper` is `lossy` (the values of the fields the new wrapper has not are taken off; it was `transforming`); `AlterLiteralType` and `AlterListItemType` are `lossy` with `on_failure` `null` or `default`, or a `mapping` that gives two values one (they were `transforming`); `AlterAnnotatedValue` is `lossy` when the old class has fields the new has not (`dropped`, which `diff` fills in) or with `on_failure` `null` or `default`; `AlterEmbedded`, `AlterRelationTarget` and `AlterCardinality` are `lossy` only when their answer removes what is in the way (`on_narrowing: "remove"`, `keep: "first"`), and `safe` when they only fail on it (they were `lossy` whenever they narrowed). What changes for a user: those now `lossy` are marked `[LOSES DATA]` and need the backup flag and the confirmation, forwards and when undone; a narrowing as `makemigrations` writes it (no answer: it fails if anything is in the way) is no longer marked, and is marked once the file says to remove; undoing an enum member removed without a replacement, or a relation or embedded object made required, no longer asks for them; undoing an `AlterAnnotatedValue` that converts the value does (as one of a literal's type did). A handler that decided by the rating no longer does: `AlterEmbedded` and history's upgrade ask `narrows`. No shipped migration's checksum changed.

| Change | Found when | Data | Asked / in the file |
|---|---|---|---|
| `CreateModel` | a model is new | nothing | |
| `DeleteModel` (lossy) | a model is gone | its nodes, what they own, their creation and update records | |
| `RenameModel` | a model gone and one like it new, confirmed (4.2) | labels, `type`, `head_node_type`, paths that name it | the rename |
| `AlterModelLabels` | a parent or trait added or removed | labels added or removed | |
| `AlterModelOption` | an option of `diff.MODEL_OPTIONS` changed (5.1) | nothing | |
| `AlterModelKind` (manual) | the kind of a model changed | refused by `makemigrations` | |
| `RecomputeFulfils` | what a model fulfils changed (§12) | the labels of what each node fulfils | |
| `AddField` | a field is new | a required literal: the value on the nodes that exist; an embedded object: a node for each owner; a field of an edge model: on its edges; a relation: nothing | asked: `default` (may be left out), `default.<field>` for an embedded object; none for a field with a declared default |
| `RemoveField` (lossy) | a field is gone | the property, or the edges and the nodes it owned | |
| `RenameField` | a field gone and one of the same shape new, confirmed | the property moved, or the edge types replaced | the rename |
| `AlterNullability` (additive with a `default`) | a field made optional or required | required: `default` where there is none; a relation or embedded object: checked that each has one | asked: `default` (literals; an annotated value's is its map, written in the file) |
| `AlterLiteralType`, `AlterListItemType` (lossy with `on_failure` `null` or `default`, or a many-to-one `mapping`) | the type of a literal, or of a list's items, changed | converted in place (5.2); between two types stored the same, written as a `StateOnly` | in the file: `on_failure` (`fail`, `null`, `default`), `default`, `mapping` |
| `LiteralToAnnotatedValue` | a literal made an annotated value | the value wrapped in a map | asked: `defaults` (the extra fields) |
| `AnnotatedValueToLiteral` (lossy) | the other way | the value taken out | |
| `AlterAnnotatedValue` (lossy when the old class has fields the new has not, `dropped`, or with `on_failure` `null` or `default`) | another annotated class, or value type | each stored map rewritten: shared fields kept, the old's own dropped, the new's own given `defaults`, the value converted (5.2) | asked: `defaults` (may be left out: fails if any exist); in the file: `on_failure`, `default` |
| `ChangeFieldKind` (manual) | a field of another kind | refused by `makemigrations` | |
| `AlterEmbedded` (lossy with `on_narrowing: "remove"`) | an embedded field names other classes | widening: nothing; narrowing: the nodes of a class no longer allowed fail or are removed (5.5) | in the file: `on_narrowing` (`fail`, `remove`) |
| `LiteralsToEmbedded`, `EmbeddedToLiterals` (lossy) | literal fields became an embedded object's, or back | a node made with the values, or the values copied out and the node deleted | asked: `defaults` (`LiteralsToEmbedded`); in the file: `embedded_type` |
| `AlterRelationTarget` (lossy with `on_narrowing: "remove"`) | what a relation can be to changed | widening: nothing; narrowing: the edges to what is no longer allowed fail or are removed | in the file: `on_narrowing` (`fail`, `remove`) |
| `AlterCardinality` (lossy with `keep: "first"`) | a list made one, or one a list | list to one: fails where a node has several, or keeps the first; checked that each has one when `required` | in the file: `keep` (`fail`, `first`) |
| `AlterReverseName` | `reverse_name` changed | the reverse edges replaced | |
| `AlterParentFields` | the parent fields a relation narrows changed | the extra edge pair written, or deleted | |
| `AlterEdgeModel` (lossy when an edge model is taken off) | the edge models of a relation's edges changed, or (`held`) of what a wrapper it holds holds | the old edge model's fields taken off, the new one's given values | asked: `defaults` (the fields the edges had none of) |
| `WrapRelation`, `UnwrapRelation` (lossy) | a relation to `T` is now to `Wrapper[T]`, or back | a node inserted on each edge, or removed; a semantic space's paths worked out again; edge values carried; a conjunction refused | asked: `defaults` (a reified relation's required fields) |
| `ChangeWrapper` (lossy) | one reified relation for another | the nodes relabelled; fields added, removed | asked: `defaults` (the fields the old had not) |
| `CreateEnum`, `AddEnumMember`, `RenameEnumMember`, `RenameEnum`, `RemoveEnum` | as named; a member renamed with the same value is not asked | nothing: an enum is stored as its values | the rename (of an enum, or a member whose value changed too) |
| `AlterEnumMemberValue` | a member's value changed | every stored value of the old set to the new | |
| `RemoveEnumMember` (lossy with a `replacement`) | a member is gone | the values that have it moved | asked: `replacement` (may be left out: fails if any have it) |
| `AddIndex`, `RemoveIndex`, `AddConstraint`, `RemoveConstraint` | the structure the database needs changed (5.6) | DDL, outside a transaction | |
| `RecordEdgeModels` | never: the backends ship it | every edge given the edge model it is of | |
| `RunCypher`, `RunPython` | written by hand | a query or a function, in the migration's transaction | in the file: `dialect` (`RunCypher`), `lossy`, `affects`, `reverse_query` / `reverse_function` |
| `StateOnly` | written by hand | nothing: the changes it holds are made to the snapshot only | |

Found, and refused when applied (`PanglossMigrationNotSupported`, and `WOULD FAIL` in a dry run): a wrap in a conjunction or an unwrap from one, an embedded object added that can be of several classes when the model has nodes, a conversion of type that is not built (5.2), a field that two annotated classes share with different types in an `AlterAnnotatedValue` (5.2), and an annotated value in an edge model's field (which `initialise()` refuses anyway). A change that needs an answer and has none fails too, saying which. Such a change is written by hand: a `RunCypher` or `RunPython` that moves the data, then a `StateOnly` of the refused change (§12, the last rows of its table).

### 7.2 The commands

The commands, as built (`packages/pangloss-cli/src/pangloss_cli/migrations.py`; every option is also in [`guide/cli.md`](../guide/cli.md)). The design had `--plan` give counts of what each change would match, and a `--backwards`; the counts come from `--dry-run`, and going back is a target.

| Command | |
|---------|--|
| `pangloss makemigrations [app] [--name N] [--dry-run] [--check] [--noinput]` | finds the changes, asks (4.2), shows each migration with `[LOSES DATA]` and `[NEEDS CODE]` marks, and writes `<app>/migrations/NNNN_<name>.py` (the name made from the changes unless `--name`). With an app, only its migrations and those of other apps they need, asking only about those. `--check` writes nothing and exits 1 if the models have changed since the migrations (for CI); `--noinput` never asks (4.2) |
| `pangloss makemigrations --empty <app> [--name N]` | a migration with no changes and a hint, for changes written by hand (the app must have a migration already) |
| `pangloss migrate [app] [--plan] [--dry-run] [--check] [--fake] [--yes] [--backup \| --no-backup] [--batch-size N] [--no-check] [--check-all]` | applies what is pending, in order (with an app, its migrations and what they need). `--plan` lists the changes of each migration and applies nothing; `--dry-run` tries them in a transaction that is rolled back and gives the counts (7.4); `--check` applies nothing and exits 1 if anything is to be applied; `--fake` records them as applied without running them; `--yes` does not ask before changes that lose data; `--backup` takes a snapshot first (Memgraph only, 7.4), `--no-backup` says there is one, and a migration that loses data needs one of the two; `--batch-size N` makes it in batches (§12); `--no-check` and `--check-all` read nothing, or everything, afterwards (4.4) |
| `pangloss migrate <app> <target>` | goes to that migration of the app (its name, number, or the start of its name; `zero` for none): forwards if it is not applied, **backwards** if it is, undoing what follows it in every app. The same options; with `--fake` the records are removed and the data left |
| `pangloss migrate --unlock` | removes the lock of a run that was stopped |
| `pangloss showmigrations` | `[X]` applied, `[ ]` not, `[!]` failed, `[~]` running, `(faked)`; then what is wrong with the record (`history.problems`) |
| `pangloss check-data [--type T]… [--limit N] [--parallel N] [--move-merged --user U]` | 4.4 |
| `pangloss squashmigrations <app> <first> [last] [--name N] [--no-optimize] [--dry-run]` | one migration for a run of the app's (§12); `first` alone is the last of a run from the app's first migration |
| `pangloss cleanmigrations [app] [--yes]` | deletes the files a squashed migration replaces, unless the database it is pointed at is part way through them (§12) |
| `pangloss backups`, `pangloss restore PATH [--yes]` | lists the server's snapshots; puts the database back to one (Memgraph only; §12) |
| `pangloss record-edge-models [--dry-run] [--batch-size N]` | gives every edge the edge model the models of the code say it is of, not as a migration (§12, `RecordEdgeModels`) |

`pangloss setup-database` makes the database's structure as the code is now, outside migrations: it is for a project without them, and warns on one that has them.

### 7.3 Running one

1. Take the **lock** (`PGMigrationLock`); fail if someone has it. Then wait for the writes already running to end
   (below, "Writes in flight"); fail, giving the lock up, if some are still running after
   `MIGRATE_WAIT_FOR_WRITES_SECONDS`.
2. Check the applied migrations match the files (`checksum`); refuse if an applied migration was edited.
3. For each pending migration in order, with the snapshot *before* it:
   - write `(:PGMigration {status: 'running'})`;
   - run the operations. **Default: one transaction** for the migration, so it either happens or does not. For a large database `atomic = False` runs each operation in batches, each its own transaction, using the operation's *own idempotent condition* as the cursor (as the `WHERE NOT p:IdentifiedAs` above), and saves progress in `cursor`;
   - DDL runs outside transactions, in its own steps;
   - set `status: 'applied'` and `schema_hash`.
4. Run `check-data` unless told not to. Release the lock.

A failed non-atomic migration is `failed`, and the next `migrate` **resumes** it. An atomic one has changed nothing.

**As built**: so it runs, with these differences. Step 2 is `history.problems` (an applied migration that was edited, one that is gone, one applied before what it follows), and `migrate` refuses before taking the lock. Before step 1, a migration with a change that loses data needs `--backup` or `--no-backup`, and `--yes` or a confirmation, and, with citations in the project, the cited nodes of the classes it deletes are named (5); `--backup` takes the snapshot after the lock. A migration is one transaction unless it is made in batches (`--batch-size`, or `atomic = False` / `batch_size` in the file); a change made in batches is given to the installed apps once, after its last batch (7.3a). After the lock is released, in order: the installed apps are told (`hooks.after_migrate`, 7.3a); the citations that cite nothing now and did not before are named; a warning if the models have changed since the migrations; step 4, which reads only the models the migrations could have affected (4.4); the storage's search text is marked stale if a migration changed anything but indexes and constraints, and `migrate` says when `pangloss search-text rebuild` is due ([search-text.md](search-text.md)); and a warning if the database has already dropped the backup it took. Going back (`migrate <app> <target>`) takes the lock and the backup, makes the inverse changes (§12, "going backwards"), tells the installed apps (`undone`), and reads what it could have affected (saying that the code is now ahead of the database); since 2026-12-16 it also names the cited nodes of the classes it deletes before it asks, names the citations that cite nothing now, and marks the search text stale and says when a rebuild is due, as going forwards does (`go_backwards`; not with `--fake`).

While it runs the database is **read-only**: the lock a running `migrate` holds is checked in the transaction of every write (`Database.write_transaction`), and a write is refused with `PanglossReadOnlyError` (a `PanglossWriteError`; the API answers `503` with `Retry-After`; a `pangloss` command that writes stops with one line and exit code 1,
`pangloss_cli.main.CommandGroup`). The background workers of marks (search text, `pangloss-vectors`, `pangloss-criteria`, `pangloss-derived`, `pangloss-reconcile`: all on `pangloss_cypher.worker_loop.keep_working`) wait: said once at warning with no traceback, no failure counted, the batch's size kept, `idle` seconds between tries, a claim that could not be given back left to run out (2026-12-09). **After the wait** a worker may hold models the migration changed, which would write in the old shape: so it remembers which migrations were applied when it started, and looks again (one small read, `pangloss_models.migrations.startup.SameMigrations`, the same check as the server's watch below) after waiting through a migration and before each drain if it has not looked for a second (a migration may begin and end between two looks). A migration applied that its code did not have, or one it started with taken back, stops it with `PanglossModelsChanged`: a worker command says `Stopped: ...` in one line and exits with 1 (`CommandGroup`); in the server the task is stopped, said once at error and not started again (`pangloss_api/background.py`), while the server answers 503 until it is restarted. With `MIGRATION_CHECK = "off"`, or a storage with no migrations, nothing is looked at ✅ (2026-12-09). Not covered: a migration that begins and ends inside one batch, between its reads and its writes (as for a request), and Zotero's watch, which is not one of these workers, asks the same question before each sync and stops in the same way. Reads are as usual. `pangloss run` also refuses to start with pending migrations (3.3). **Writes in flight** (2026-12-17): a write already running when the lock is taken is waited for. Every write
transaction of Pangloss (`Database.run_write`) carries the driver's metadata `{pangloss_write: "<module>.<function>"}`
(`pangloss_cypher.dialect.WRITE_TAG`); once `lock()` holds the lock it reads the tagged transactions running
(`Dialect.running_writes`, by `SHOW TRANSACTIONS`: Memgraph gives `metadata`, Neo4j `metaData` when yielded, kept to
the project's database) and waits, looking every 0.2 s, until those it saw first have all ended. A write that begins
after the lock is refused at once (`refuse_while_migrating`), so the first look is all that is waited for; a write
the driver runs again is a new transaction and is refused. If some are still running after
`MIGRATE_WAIT_FOR_WRITES_SECONDS` (30; 0 waits for none) `lock()` gives the lock up and raises
`PanglossMigrationError` naming their functions: nothing has been changed (`migrate`, going backwards and the bulk
load all take the lock this way). Conformance: `test_read_only_while_migrating.py` (a write held open is waited for
and the migration then sees what it wrote; one that does not end refuses the migration by its name, the lock freed).
Not tagged, so not waited for: what is written outside `run_write` (a migration's own sessions, `session.run` in
scripts by hand).

### 7.3a What an installed app keeps ✅

An app may keep data that names classes and fields (`pangloss-criteria`: the stored search pattern of a
description). Two hooks of `pangloss_models.hooks` (2026-11-20; [matches criteria](matches-criteria.md), "As built",
step 10):

- `migration_changes`: a function `async (tx, MigrationStep)` is awaited **in the transaction of each change of the
  data**, with the change, the snapshots before and after it, the migration's name, and whether it is being undone or
  only tried (`--dry-run`). So what the app rewrites is rewritten if and only if the change is made, although a
  migration is not always one transaction (indexes and constraints are made between transactions; batches). A change
  made in batches is given once, after its last batch; an index or constraint is not given. It may be given the same
  change twice, and one that raises fails the migration. The classes of the code are those of the end of the
  migrations: it reads the snapshots.
- `after_migrate`: awaited by `pangloss migrate` when it is done, going forwards or back, with the migrations, their
  changes, the models they could have altered, `complete` (the database is now where the code's models are) and
  `undone`. One that raises is reported, and nothing is taken back.

`pangloss-criteria` is the one app that uses both (`pangloss_criteria/migrating.py`): in each change it brings every
stored search pattern through the change, and marks one the change makes wrong as `broken`; after the migrations, if
they are `complete`, it checks every description's criteria again and marks the documents to be worked out again.

`pangloss_models.migrations.patterns.upgrade` brings a stored search pattern through one change. A `LiteralCodec`
with `migrate` has its stored values brought through each change when history upgrades an old version.

### 7.4 Safety

- **Always** a dry run first in CI, on a copy.
- A **backup** (`--backup`) before applying; Memgraph's snapshot is the unit. Lossy operations require it (or `--no-backup`).
- A lossy operation prints what it will lose (a count) and needs `--yes` or an interactive confirmation.
- Migrations never import the current models, so an old migration still runs when the models have changed since.
- The checksum stops an applied migration being edited; a fix is a new migration.

**As built**: a lossy change is marked `[LOSES DATA]` (and one that needs code `[NEEDS CODE]`) where `makemigrations` and `migrate` list the changes; no count is given there. The counts come from `migrate --dry-run` (the statements' own, from the database: properties set, nodes and edges made or deleted, labels added or removed; indexes and constraints are not tried). One `--yes` covers the whole run. Nothing runs a dry run in CI by itself. A backup is Memgraph's `CREATE SNAPSHOT`, on the server (§12); on Neo4j `--backup` is refused ("This database cannot take a backup"), as are `pangloss backups` and `restore`: Neo4j Community has no online snapshot, and its backup is `neo4j-admin database dump` with the database stopped, so `--no-backup` is the flag to give there.

## 8. Other parts that depend on the models

- **The interface** gets its definitions from the snapshot export, built from the current models at build time. A migration changes data only; nothing there changes except that the interface and the data have to be of the same version (the same hash check, in `pangloss interface build`).
- **The REST API**: `ETag`/`If-Match` is the count of `PGUpdate` nodes. A migration adds none (it is not a user's edit), so a page that was loaded before a migration and sent after it would be accepted by the version check; it is rejected by validation as its shape is the old one. Stopping the API (7.3) makes this moot.
- **Apps and the dependency graph.** Models in one app refer to another's. A migration may depend on another app's (`dependencies = [("people", "0003")]`), and an operation that changes a model used by other apps (a rename) is the one to carry the change into theirs, with the others' dependent migrations written after it. Cycles between apps' models need the models of an app to be in one initial migration with later ones split.
- **Installed library apps** (`pangloss_users`, `pangloss_memgraph`): their data (`PGUser` and the like) is migrated by their own migrations, with the same machinery, so a Pangloss upgrade can bring migrations.

**As built**: `pangloss interface build` makes no hash check: the interface is built from the models as they are, and nothing compares it with the database. The version an update is checked against is the number of `PGUpdate`s of the head plus one (`meta.version`); a migration makes none. The API does not have to be stopped: while a migration runs, writes are refused by its lock, and a server running beside it answers 503 once a migration it did not have is applied, until it is restarted (7.3, §12). `pangloss_users` has no migrations; the indexes and constraints of `PGUser` and the other records are made by the backend's own app (`pangloss_memgraph/migrations`, `pangloss_neo4j/migrations`). Library apps with models or structure of their own ship migrations: `pangloss_calendar`, `pangloss_compare`, `pangloss_criteria`, `pangloss_dates` (and its families `pangloss_dates.julian` and `pangloss_dates.gregorian`, apps of their own that a project installs to use them, 5.5), `pangloss_derived`, `pangloss_fastrp` (an index of its own nodes, since 2026-12-16), `pangloss_library`, `pangloss_reconcile`, `pangloss_review`, `pangloss_vectors` and `pangloss_zotero`. **The backend's app comes first** (2026-12-15): the first migration of every other app follows the first migration of the backend's app, an app whose `migrations` package says `BACKEND = True` (`pangloss_memgraph`, `pangloss_neo4j`; `files.is_backend_app`), so that its indexes and constraints are there before an app's migration relies on them. The dependency is not written in a file, as a project may run on either backend: `MigrationGraph.parents` adds it, as it adds the migration before in the app, so `order()`, `pending()`, `closure()` and `to_unapply()` follow it; `problems()` and `squash()` go by what the files say (`parents(declared=True)`), so an app migrated before the backend's app was installed is not a fault (`migrate` applies the backend's then) and a squashed migration does not name the backend. The shipped first migrations were not changed.

## 9. A way to build it

Each phase is usable by itself.

1. **Snapshot and drift check.** Extend `export_models()` to the storage-aware snapshot (3.1); store its hash and `PGMigration`/`PGMigrationLock`; `pangloss run` refuses to start if the models differ from the applied hash. No operations yet: this alone prevents a silent mismatch.
2. **Migration files and DDL.** `Operation`, the file format, `migrate`, `showmigrations`, `makemigrations` for adding and removing models, indexes, constraints and enums (`initialise_database()` becomes "the operations that make the initial state").
3. **Literal fields.** Add, remove, rename, nullability, type and enum conversions, with the ask-for-a-value flow and `check-data`.
4. **Relations.** Rename, cardinality, target narrowing with checks, reverse names, edge models, narrowed parent fields (the edge-pair expansion).
5. **Structural operations.** `WrapInReified`/`Unwrap`, embedded to and from literals, semantic space wrapping with recomputed paths, parents/traits, on the shared helpers of 5.7. Resumable batches.
6. **Detection polish.** Rename hints, the interactive questions, `squashmigrations`, `--backwards`, `--plan` with counts.

**As built**: all six phases are built (§12), with these differences: there are no rename hints (a rename is only asked, 4.2); going back is `pangloss migrate <app> <target>` or `zero`, not `--backwards`; `--plan` lists the changes without counts, which `--dry-run` gives; there is no `Operation` and no shared helpers of those names (5.7, 7.1). Tests: the diff and the planner without a database (`pangloss-models/tests/migrations/`, `replay(old, diff(old, new).changes) == data_view(new)` for every case), the changes on both backends in the conformance suite (`pangloss_testing/conformance/test_migrations_*.py`: old graph, new models, same result as a native write; batches against the whole; reversals), and the commands (`pangloss-cli/tests/test_migrations_cli.py`). For every key of the snapshot that is data, a change of it alone replays (`test_migration_snapshot_keys.py`, 3.1); ⏳ no property test of the data over every field kind in every position.

### Testing

- **Operation tests** against a real Memgraph, as the backend's tests are: build a graph in the *old* shape with the old models, run the operation, then read it with the *new* models (`HeadView`) and compare with data written the new way. This "old graph, new models, same result" is the main property.
- **Round trips** where an operation is reversible.
- **Detection tests**: pairs of snapshots to the operations expected (no database).
- **Idempotency**: running an operation twice, and after an interruption, changes nothing the second time.
- A **property test** over the demo models: every field kind, in every position (a head, a nested document, an embedded object, a semantic space).

## 10. Open questions

- ~~**Rename detection**~~ Decided: always asked on the command line, never inferred (4.2).
- **Field identity beyond the name**: a stable id in the declaration (`Field(id="...")`) would make renames exact, at the cost of noise in the models. (Not built: the identity is the name.)
- ~~**How lossy is allowed by default**~~ As built: one `--yes` per run, and `--backup` or `--no-backup` (7.4).
- ~~**Read-only mode** while migrating~~ Decided and built: every write is refused while the lock is held (7.3).
- **Multiple databases / environments** whose migrations diverge (a branch that migrates the demo database differently): Django's merge migrations, or a linear history only? (As it is: an app's migrations are in the order of their numbers, and there are no merge migrations.)
- **Memgraph limits** — now tested (11): edge types are replaced (not altered), DDL is outside transactions. A snapshot (`--backup`) can be taken from a client. Still to check: the size of a transaction on large graphs.
- ~~**History**~~ As built: `pangloss-history` keeps the content of every version. Migrations do not rewrite it: a stored version is upgraded through the migrations since it was written when it is read (`pangloss_history/upgrade.py`, [history](history.md)).

## 11. What was tested

Run against the demo database (Memgraph **3.13.1**, `memgraph/memgraph-mage`) on scratch labels and enums, to see what is possible before specifying it. (The enum rows are history: enums are no longer Memgraph enums, which is what these found.)

| Tried | Result |
|-------|--------|
| `CREATE ENUM`; store a member in a property and in a list | works; `toString(n.f)` gives `Enum::MEMBER` for a single value (it does not accept a list) |
| `ALTER ENUM E ADD VALUE X` | works |
| `ALTER ENUM E UPDATE VALUE OLD TO NEW` | works; **a node that had `OLD` now compares equal to `E::NEW`** |
| `ALTER ENUM E REMOVE VALUE X` | `Not yet implemented: Alter enum remove value` |
| `DROP ENUM E` (unused, and in use) | `Not yet implemented: Drop enum` |
| `ALTER ENUM ... RENAME`, `RENAME ENUM` | syntax errors: do not exist |
| Convert to another enum | `SET n.c2 = ToEnum('E2', split(toString(n.c), '::')[1])`, and `[x IN n.c | ToEnum(...)]` for lists: works |
| Enum DDL in an explicit transaction | refused: *not allowed in multicommand transactions* |
| The driver, with a *Not yet implemented* error | treated as transient and retried with growing waits (~1 minute and more): use auto-commit sessions for DDL |
| `refactor.rename_type` | keeps properties, new edge ids, works in both directions and in a transaction, undone by a rollback |
| `refactor.set_type` | does not exist |
| `refactor.extract_node`, `collapse_node` | work, but not suited (5.8) |
| 50,000 edges renamed | 0.11 s by `rename_type`, 0.11 s by `CREATE`+`DELETE`; a batch of 10,000 by `LIMIT` works |


## 12. Progress

Where the work stands, so that it can be picked up.

**Done: the specification and the Memgraph facts it rests on**

- This specification (sections 1 to 10), and the Memgraph behaviour it depends on, tested (section 11).
- Decisions: a rename is **always asked on the command line**, never inferred (4.2); enums are stored as the values of their members (5.6); edge types are renamed with plain Cypher (5.8).

**Done: finding what changed** (`pangloss_models.migrations`; no database, no files)

| Module | |
|--------|-|
| `snapshot.py` | `build_snapshot()`: `export_models()` plus each model's `labels` (`labels_for_model` in `model_bases/labels.py`, the one function the write path uses too) and each field's `storage` (`property`, `map_property`, `embedded_node`, `edge`, with the edge types, including the extra pair for each parent field a relation narrows). `snapshot_hash()` is of what is *stored* (`data_view()` leaves out descriptions, validators, whether a field has a default, derived data, and the order of fields, labels and enum members) |
| `changes.py` | 43 changes (7.1), immutable records with a `safety`, a `describe()`, a `phase` that orders them (renames first, then what others need, alterations, fields added, fields removed, what is gone), and `to_dict()` / `change_from_dict()`. Each carries what is needed to apply it to a snapshot (a model or field definition, the options a relation has now), and, for some, fields for an **answer** that only a person can give (`default`, `defaults`, `on_failure`, `mapping`, `keep`, `on_narrowing`, `replacement`): `None` as `diff` finds it; the change cannot be applied to a database until it is filled in |
| `diff.py` | `diff(old, new, confirmed=(), declined=())` returns `changes` and `questions` (`PossibleRename`s, each with a `question()` for the command line). A field that another narrows is "absorbed" (`RemoveField.absorbed`, `AddField.from_narrowing`): it is no longer a field of the model but its edges are still written |
| `state.py` | `replay(old, changes)`: the snapshot after the changes, with a handler for every kind of change (a test fails if one is added without it) |

The property that makes it complete is tested on every case in the diff tests: **`replay(old, diff(old, new).changes) == data_view(new)`**.

**Done: applying changes to the database** (`pangloss_cypher.migrations`, for both backends; since 2026-11-01. Where the backends store something differently, the operations ask the backend's `MigrationDialect`: a `meta` and an annotated value, which Neo4j keeps flat, the values of an enum in a `TypedDict`, the walk to what a node owns, and the indexes and constraints, which each backend makes with its own statements, in `databases/<backend>/migration_dialect.py`)

`apply_change(tx, change, state)` for a change to the data, in a transaction; `run_ddl(database, change, state)` for indexes and constraints, outside one and safe to repeat; `apply_changes(database, state, changes)` runs a list in order (the data changes that come together in one transaction, index and constraint changes on their own between them, the snapshot followed through so each change is given the state before it). `state` is the snapshot: nothing needs the classes of the models.

| Change | Data |
|--------|------|
| `CreateEnum`, `AddEnumMember`, `RenameEnumMember`, `RenameEnum`, `RemoveEnum` | nothing to do to the data: an enum is stored as the values of its members, and the name of an enum or of a member is not stored |
| `AlterEnumMemberValue` | every stored value of the old is set to the new, in every place the enum is kept: a field, a list, inside a `TypedDict` or an annotated value (with MAGE's `map.set_key`), and the properties of an edge. A value that is not the enum's (the text `"green"` in a `str` field) is not touched |
| `RemoveEnumMember` | the values that have the member are moved to `replacement` (an answer; fails, saying where, if some have it and there is none) |
| `AddField` | a required literal gets `default` on the nodes that exist (an answer that may be left out: it fails, saying so, only if the model has nodes); optional fields and relations need nothing. An annotated value (`{value, certainty}`), or a list of them, is given its `default` as the backend stores one the models write (`Dialect.encode_properties`: a map on Memgraph, flat properties or JSON text on Neo4j, which refused a map as a property before) ✅ (2026-12-15, `operations.where_none_set`, `test_migrations_annotated_defaults.py`). A field of an **edge model**: on the edges that say they are of it (`pg_edge_model`), both of each pair, in batches of edges ✅ (2026-12-10) |
| `RemoveField` | the property, or the edges of the relation and the nodes it owned (the subtree below, not entering entities); not on the nodes of a model below it that still has the field at that point (`kept_below`: a subclass that declares it itself keeps its data; one that does not has a `RemoveField` of its own). `pangloss-history` upgrades stored versions by the same rule. A field of an **edge model**: taken off the edges of it, both of each pair (an edge model below it is named on its own edges, and keeps it) ✅ (2026-12-10) |
| `RenameField` | the property moved, or the edge types (forward and reverse) replaced; for a relation, the paths of the documents it is in worked out again (the field is on the path of what it holds). A field of an **edge model**: the property moved on its edges, both of each pair ✅ (2026-12-10) |
| `AlterNullability` | to non-null: `default` where there is none (an annotated value as for `AddField`: a map, `{value, certainty}`). A field of an **edge model**: on the edges of it that have none, both of each pair, in batches of edges ✅ (2026-12-10) |
| `AlterLiteralType`, `AlterListItemType` | converted in place (`str`, `int`, `float`, `bool`, `decimal`, `date`; an enum from a string, or from another enum by the name of the member or a `mapping` of names); what does not convert fails unless `on_failure` is `null` or `default`. A field of an **edge model**: on its edges, both of each pair, what does not convert counted once for each pair and refused before anything is changed, as for nodes; in batches by the nodes that hold the relations (`"window"`, each node's forward edges and the reverse edges back to it: a converted value may look like one still to convert, so what is done is told by the place of its node) ✅ (2026-12-10, `operations.convert_edge_property`) |
| `LiteralToAnnotatedValue`, `AnnotatedValueToLiteral` | the value wrapped in (with `defaults` for the extra fields) or taken out of the map. Refused for a field of an **edge model** (`PanglossMigrationNotSupported`): `initialise()` refuses an annotated value in an edge model ("an edge model cannot hold an annotated value"), so no models make such a change (2026-12-10) |
| `AlterCardinality` | list to one: `keep: "first"` or it fails when a node has several; to one that is required (`required: True`, set by the planner) it fails, before anything is changed, when a node has none (`pangloss-history` upgrades a stored version with none to the blocking problem `missing-required`) |
| `AlterRelationTarget` | narrowing: the edges to what is no longer allowed fail, or are removed (`on_narrowing: "remove"`). A wrapper (`Negative[Statement]`) that is in the field before and after is compared by what it holds (`options_difference`, 2026-11-07): a kind of statement added is "now also semanticSpace:Negative holding Death", safe; before, the whole wrapper counted as removed and added, "LOSES DATA" |
| `AlterReverseName`, `AlterParentFields`, `AlterEdgeModel` | reverse edges replaced; the edge pair of a parent field written or deleted; properties (with `defaults`) set on, or removed from, both edges of each pair, which then say the edge model they are of now (`pg_edge_model`; so does `AlterRelationTarget`, for an edge model inside a wrapper). `AlterEdgeModel` goes by its own `old` and `new` (since 2026-12-10: a `WrapRelation`, `UnwrapRelation` or `AlterRelationTarget` before it in the migration has already given the field its new options in the snapshot, which hid the old edge model); a value is given on the edges whose edge model is one of `new` (`edge_model_places`, the field's own edges), and asked for only if one of them has none (a relation unwrapped has brought its values). `AlterRelationTarget` takes off the values of an edge model that an edge inside a wrapper no longer has (`Identification[ViaEdge[Person, Certainty]]` to `Identification[Person]`; `clear_changed_edge_values`) ✅ (2026-12-10). An edge model put on, changed on or taken off what a wrapper holds, where the wrapper is there before and after, is also an **`AlterEdgeModel` with `held`** (2026-12-15: the steps from the relation to those edges, each a wrapper's field, `["Identification.target"]`; `old`/`new` the edge models of the edges there, the use's or else the one the wrapper's field declares; `diff.held_edge_models`): its values are asked for as for a relation's own (only the fields the edges had none of: not those of an edge model in `old`, nor, after an unwrap, those of the edge model whose values it brought, `questions.carried_edge_models`), it goes into a file only when there is a `held`, and `pangloss-history` follows it. One that moves from the use to the wrapper's declaration, or back, is none; a wrap or unwrap gives none (it carries the values itself). The database's `alter_edge_model` acts on the edges at the end of the path `held` names (`edge_model_places(..., held=...)`, whatever they are to): the fields gone taken off, and the values of those added asked for and given on the places whose edge model is one of `new` ✅ (2026-12-15, `test_migrations_wrapped_edge_values.py`, `test_history_upgrade_edge_values.py`; taking them off is also done by the `AlterRelationTarget` before it, for a migration written before `held`). ⏳ Undone, two orders of `reverse_changes` are wrong (strict xfails in `test_migrations_wrapped_edge_values.py`): an unwrap undone runs the reversed `AlterEdgeModel(old=[Certainty], new=[])` of the relation's own edges before the wrap that would carry the values, which are lost; a held `AlterEdgeModel` that took an edge model off, undone, runs before the `AlterRelationTarget` that puts it back, so no value is asked for |
| `RecordEdgeModels` (2026-11-20; not found by a diff: the backends ship it) | every edge of every relation is given the name of the edge model the models say it is of at that point, or loses one it should not have (`operations.record_edge_models`, `edge_model_places`); in batches; nothing a stored document says changes, so `pangloss-history` passes it by. It goes by the models the migrations make, so a project with no migrations of its own is given nothing by it: `pangloss record-edge-models [--dry-run] [--batch-size N]` (2026-12-15) does the same by the models of the code (`record.record_edge_models_of`, which each backend's `migration_backend` names), not recorded as a migration, refused while migrations are pending, under the lock of `migrate` |
| `WrapRelation`, `UnwrapRelation` (reified relations) | a node inserted on each edge (labels, `head_node_id`, and the `meta` the models would give: creator and times; then the paths and semantic spaces of the document worked out again, `recompute_contexts`, so the new node is on the path of what it holds), with `defaults` for its fields; a field that narrows the wrapped one shares the one node; unwrapping removes the node. Tested to give **the same graph the new models write**. The values of an edge model on the old edge (all its properties but `reverse` and `pg_position`) go to the edges that keep them as the write puts them (`values_held_at`): the pair into the wrapper when its use has an edge model (`ViaEdge[Identification[Person], Certainty]`), the wrapper's `target` pair when what it holds has one (`Identification[ViaEdge[Person, Certainty]]`), none when neither has; unwrapping takes them from that edge, if the relation has an edge model after ✅ (2026-12-10, `test_migrations_wrapped_edge_values.py`). Values go by the names of their fields, as `AlterEdgeModel` keeps them: one of a field the edge model at the new place has not is not carried there (`not_carried`; `ViaEdge[Person, Certainty]` to `Identification[ViaEdge[Person, Likelihood]]`, and back) ✅ (2026-12-15, `test_migrations_rewrapped_edge_values.py`). ⏳ A required field of the edge model inside the wrapper that the relation's had not is not asked for on a wrap (the planner gives a wrap no held `AlterEdgeModel`, and `WrapRelation.defaults` are the wrapper's fields: a strict xfail there) |
| `WrapRelation`, `UnwrapRelation` (semantic spaces) | a node for the space on each edge, between the node and what it holds (`contents`); then the **path and semantic spaces of every node of the document are written again** (`recompute_contexts`), by the models' own algorithm (`propagate_context`): a child's path is its parent's path and the parent, embedded objects included. Tested equal to a document written natively, for a statement that holds a nested document. The values of an edge model go as for a reified relation, by `contents` ✅ (2026-12-10) |
| `ChangeWrapper` | a relation to one reified relation that is now to another: the nodes relabelled and given the new `type`; the fields the new has not are given `defaults`, those the old had and the new has not are removed; then the paths of the documents worked out again. The values of an edge model stay where they are, or, when the new use keeps them in the other place (`ViaEdge[Identification[Person], Certainty]` to `Attested[ViaEdge[Person, Certainty]]`, or back), move there, the fields the edge model there has, and leave the old place (`move_wrapper_values`). A wrapper that holds several with different values cannot give them to its one edge: refused (`PanglossMigrationNotSupported`), before anything is changed ✅ (2026-12-15, `test_migrations_rewrapped_edge_values.py`) |
| `LiteralsToEmbedded`, `EmbeddedToLiterals` | the literal fields of a model become the fields of an embedded object (a node for each node that has them, the values moved into it, `defaults` for what else it needs) and back (the values copied out, the node deleted; its other fields are lost); literals to an embedded object (and `add_embedded`, a new one) then work out the paths of the documents again: the new node has a path |
| `AlterModelLabels`, `RenameModel`, `DeleteModel` | labels added or removed; relabelled (and `type`, `head_node_type`, and the paths of every document that has the class on a path, found by `meta_mentions`: for a renamed head class, every document of it); the nodes, what they own, and their creation and update records |
| `CreateModel`, `AlterModelOption`, an `AlterEmbedded` that only widens | nothing to do to the data |
| `AlterAnnotatedValue`, and a change to an annotated value's class | the maps that hold it rewritten, in pages of `ANNOTATED_PAGE` (500) nodes (by `id`, then by the backend's own id of the node), the checks (a value with no default, one that does not convert) counted over all of them first, so nothing is written when they fail (5.2) |
| `AlterEmbedded` that no longer allows a class | counted and refused, or (`on_narrowing: "remove"`) the nodes deleted with what they own, as `AlterRelationTarget` (5.5) |
| `RunCypher`, `RunPython`, `StateOnly` | **By hand.** `RunCypher(query, dialect, parameters, lossy, affects, note)` runs a query in the migration's transaction (not DDL: Memgraph refuses it there). A query is written for one backend's Cypher, which `dialect` names (`"memgraph"`, `"neo4j"`): the backends store a `meta` or an annotated value differently, so a query for one can do something else on the other. `makemigrations --empty` fills in the backend installed in its hint. A backend refuses a migration with a `RunCypher` for another, before anything is done ("this migration was written for Memgraph; give a Neo4j version with `RunCypher(..., dialect="neo4j")` next to it"), unless a `RunCypher` for it is next to it: of `RunCypher`s next to each other, the one for the backend in use runs and the others are skipped (`changes.check_dialects`). A `RunCypher` without a `dialect` (a file written before there was one; its checksum is the same) is taken as written for the backend that applies it, with a warning, once. A backend that runs no Cypher refuses every `RunCypher`: write it as a `RunPython`. `RunPython(function, ...)` calls `function(tx, state)` (it may be `async`; given as `"package.module:name"` or as the function, which is kept as its name, so the checksum does not notice an edit to its body) with `state` the snapshot before it. Neither changes what the models are. `StateOnly(changes=(...))` does the opposite: the changes are made to the snapshot only. So a `[NEEDS CODE]` change is written as a `RunCypher` / `RunPython` that moves the data, then a `StateOnly` of the refused change. `lossy=True` makes the confirmation before applying apply to it; `affects` names the models to read afterwards (all, if not given). Work in `--dry-run` (counted) and in batches (each as one transaction). After a change that may set `label` (a field called `label` added, removed, renamed, converted; a `RunCypher` or `RunPython`, for the models of its `affects`, or every node), the backend writes again what it derives from it (`MigrationDialect.rederive`): on Memgraph, the folded copy the text index is on (`label_folded`), where it differs; so a label set by hand is found by its folded words (see [memgraph.md](memgraph.md)) |
| `AddField` of an embedded object that is not made of literals that were there, wrapping in a conjunction (it has several slots to fill: by hand, always) | refused with `PanglossMigrationNotSupported` when applied: to be written by hand |
| `AlterModelKind`, `ChangeFieldKind` | **not allowed**: the planner refuses them (`refuse_kind_changes`) before anything is written; `diff` still finds them, so that it can say what changed |

Tested in `pangloss_testing/conformance/test_migrations_literals.py`, `test_migrations_relations.py` and the other `test_migrations_*.py` there, on both backends: data written with the old models, migrated, and read with the new ones. Memgraph found three things the specification had not:

- **The read lost one of two edges to a node.** A field that narrows another is stored as two edges to the same node (`carried_out_by` and `person`); the read finds each node once, along one edge, so which it read depended on the order they were stored in, and a narrowed relation to a node (a reified relation, a document) could not be read. `build_read_query.py` now adds the other edges between the same two nodes.
- **The first label of a node is its class** (the reader takes `labels[0]`): a node that is inserted has its own label first and `PGIndexableNode` last.
- **A head node has no `meta`**; so the `meta` of an inserted node is built from the creation record, or the neighbour's (`INSERTED_NODE_META`, who and when only: its path comes from the recomputation).

**Done: migration files, planning and the commands**

| Piece | |
|-------|-|
| `migrations/files.py` | A migration is a Python module in the app's `migrations/` package (`dependencies`, `schema_hash`, `changes = changes_from_data([...])`), written by `write()` and read by `load()` / `discover()`. `checksum` is of the changes as written. `MigrationGraph` orders migrations (each app's in order, and what they depend on), finds the leaf of an app, replays them to the **state** without the classes of the models, and says which app made each model (`owners()`) |
| `migrations/planner.py` | `plan(graph, snapshot, apps, confirmed, declined, answer)`: the changes since the migrations, shared among the apps (a model or enum belongs to the app its class is in, or that made it), each migration depending on those of the other apps whose models it mentions; it checks that applying the migrations in that order gives the models, and refuses to write them if models of two apps need each other |
| `migrations/questions.py` | What is asked: `answers_needed(change, state)` (a value for a new required field, for a field that may no longer be null, the fields of a wrapper, the extra fields of an annotated value, the fields of an edge model the edges had none of, the member to give the values of a member that goes), `with_answer`, `parse_value` (typed answers, kept as data: a date as ISO text, a decimal as text) |
| `migrations/history.py` | `pending(graph, applied)` and `problems(graph, applied)`: an applied migration that was edited, one that is not there, one applied before what it follows |
| `pangloss_cypher.migrations.record` | The part of `migration_backend` that is the same for every Cypher database, written once (since 2026-11-10; each backend had a copy): `applied`, `has_data`, `lock` / `unlock`, `apply`, `unapply`, `dry_run`. It logs to the backend's own logger (`pangloss.memgraph.migrations`) |
| `pangloss_memgraph.databases.memgraph.migration_backend` | What the commands need of a backend: `ensure_ready` (the uniqueness constraints of the record and of the lock; the indexes are the migrations'), `applied`, `lock` / `unlock` (a `PGMigrationLock` node with a uniqueness constraint), and `apply`, which records each migration as `running`, then `applied` (with its checksum, schema hash, who and how long) or `failed` (with the error), and stops at a failure |
| `pangloss makemigrations` | The command and its options: 7.2. It asks each possible rename (`In 'Person', was the field 'born' renamed to 'birth_year'? [y/N]`) and the answers the changes need (4.2) |
| `pangloss migrate` | The command and its options: 7.2; what it does in order: 7.3. Refuses if the record and the files disagree (`history.problems`) |
| `pangloss migrate --dry-run` | Tries the changes in **one transaction that is rolled back**, and says for each what it did: `3 properties set`, `2 nodes made, 4 edges deleted`, or `WOULD FAIL: <why>` (a value that is needed and was not given, data that does not convert). After a failure the rest are `not tried`, as the transaction cannot go on. A change of an index or constraint is not tried (`changes the database itself (an index or constraint: not tried)`); enum changes are tried, as they are changes of data (since 2026-10-21). Changes nothing, and needs no lock. The counts are the statements' own, from the database |
| `pangloss check-data` | Reads each Document and Entity with the model of its own `type` and reports what cannot be read, with the first errors (`Person 01a1… (Ann): born: Field required`). Exit 1 if any. `pangloss_models.migrations.check.check_data`; the options: 4.4 |

Tried for real against Memgraph (a project of its own): `makemigrations` writes `0001_initial`, `migrate` applies it; a model gets a required field, `makemigrations` asks `A value for MigPerson.born on the nodes that exist`, writes `0002_addfield_migperson_born` with `'default': 1900`, and `migrate` gives the existing node the value. The demo project has its `0001_initial`, recorded with `migrate --fake` as its database was made before there were migrations.

**Also done: the start-up check** (`migrations/startup.py`, called from the lifespan of `pangloss-api`; what it finds and `MIGRATION_CHECK`: 3.3). Tried on the demo: it starts; with its migration marked not applied it refuses and says `pangloss migrate`.

**Also done: a server that is running when the database is migrated** ✅ (`pangloss_api/migration_watch.py`). A server's models are those of its code when it started, and `pangloss migrate`, run beside it from newer code, changes the data under it: in the smoke test the old server then answered 500 to a document it could no longer read, until someone thought to restart it, and it could have written in the old shape. So the server remembers which migrations were applied when it started, and looks again every `MIGRATION_WATCH_SECONDS` (10; one small read), before a write and after a request that failed (if it has not looked for a second). Once a migration is applied that its code did not have, or one it started with has been taken back, every request for `/api` is a 503 whose `detail` names the migration and says to restart the server, and that is logged once as an error. It stays so: only a restart loads the models again. A migration that the server's code already had (one pending when it was started with `MIGRATION_CHECK = "warn"`) is not a change, and with `MIGRATION_CHECK = "off"` nothing is watched. The server's own background workers look by themselves, with the same check, and stop (above, "read-only"). While a migration runs, as before, writes are refused by its lock and reads go on. Tried on the smoke test's database (337,000 nodes): an empty migration applied beside the running server, and six seconds later the server answered 503 with its name.

**Also done: `migrate --dry-run` and `check-data`.** On the demo's data, with a required field added to `Place` (and then undone): `makemigrations` asked for a value, `migrate --dry-run` said `3 properties set` (its three places) and changed nothing, and `check-data` read all 20 nodes.

**How long `check-data` takes.** It reads one node at a time (a page of the list, then a `get` for each). Measured on a local Memgraph: **about 1.5 ms a node** for simple nodes (1000 nodes in 1.5 s), and about 7 ms a node for the demo's documents, which have ~15 nodes each. So 100,000 nodes of that size is roughly 3 to 12 minutes, and it scales with the size of each document's tree; `--type` and `--limit` read part. It is sequential; reading several at once is the obvious way to make it faster. Finding this showed two faults in reads, fixed:

- **A read planned its query afresh each time** (~118 ms): the query text had parameter names made for each call, and Memgraph keeps the plan of a query by its text. With fixed names a read is 1 to 2 ms (the same `get`, 118 ms before). Writes still build their queries with made-up names, so each is planned each time (a create is ~10 ms).
- **`list` returned one row for a page of documents that refer to entities**: the facets were worked out for each document, so such a page came back as many rows and only the first was read (`count` 40, `results` 1). `check-data` had been skipping those nodes.

**Also done: the check after `migrate` reads only what could be affected** (`migrations/affected.py`, `affected_models(changes, snapshot)`). Adding a model, an enum, an enum member or an optional field (or a list) changes nothing that exists, so nothing is read. Otherwise the models read are: those a change names (and their subclasses); those that **hold** them (a Document is read with the Documents nested in it, its embedded objects, reified relations and semantic spaces); the **entities** on the other end of a relation that changed (an entity is read with the documents that refer to it); and the models that use an enum that changed. Adding a single required relation reads the model that has it, but not the entity it is to (it only gets an empty reverse relation). An **edge model** has no items to read: in its place are read the models with a relation whose options (a wrapper's parameters and a wrapper's own relations included) have edges of it or of an edge model below it, and the entities those relations are to (2026-12-10). `pangloss check-data` on its own still reads everything.

**Also done: resumable batches.** `pangloss migrate --batch-size N`, or `atomic = False` in a migration file (batches of 5000), makes a migration in batches, each its own transaction (`apply_changes_in_batches`):

- a change to a literal field (add, remove, rename, make not null, change the type or the items' type, wrap in or take out of an annotated value) and a change of labels are made **`N` nodes at a time, in the order of their ids**, and a wrapped relation (a reified relation) **`N` relations at a time** (those done are no longer there to be wrapped, so the next batch finds the next); the other changes that touch data are made `N` of what is left at a time (see "batches for every change that touches data" below); an index or constraint is made on its own, outside a transaction;
- **how far it has got is saved in the same transaction as each batch** (`cursor` on the `PGMigration` record: the changes before `change` are done, and `change` is done for ids up to `after`); a run that stops or fails leaves the record `running` or `failed` with it, and the next `migrate` goes on from there (`going on from change 3`), after `--unlock` if the lock was left;
- what must hold before anything is changed is checked **once, before the first batch**: that every value converts (or `on_failure` says what to do), that the answers a change needs are given;
- the result is the same as for the whole migration (the tests run the same changes both ways, and a wrapped relation is what the new models write, and wrapped once, even when stopped half way through).

A batch that is retried by the driver after a transient error runs again, so a change in batches should be one that can be run twice over the same nodes: the keyset (`id` after the last) means it normally is not.

**Also done: `migrate --backup`.** `CREATE SNAPSHOT` through the backend's `backup()`, taken after the lock and before anything is applied (a failure to take it stops the run, and unlocks). Not for `--fake`, `--plan` or `--dry-run`. A migration with a change that loses data needs `--backup` or `--no-backup` (as well as `--yes`, or the confirmation). The snapshot is Memgraph's own, **on the server**, and the server keeps only the newest few (`--storage-snapshot-retention-count`, 3 by default), so copy one away that must be kept. Restoring is Memgraph's (`RECOVER SNAPSHOT`, or recovery on start-up); not tried here.

**Also done: going backwards** (`migrations/reverse.py`, `history.py`, `migration_backend.unapply`, `pangloss migrate <app> <target>`).

- `reverse_changes(changes, state)` gives the changes that undo a migration's: each change's inverse worked out from the snapshot before it, the last first. They are ordinary changes, so a database applies them as it applies any (`RenameField` back, `WrapRelation` to `UnwrapRelation`, `AddField` to `RemoveField`, a type converted back, a created model deleted, a deleted one made again...). Nothing new is written for the database.
- **Every reversal is checked**: applied to the snapshot after the migration it must give the snapshot before, or the migration is refused as irreversible. The diff tests check it for every case that finds changes.
- **`lossy`**: a reversal is lossy if the migration's changes were (a removed field's values do not come back), if undoing removes what the migration added (the values written since), or if a conversion may not return the same value. It needs `--backup` or `--no-backup`, and `--yes` or a confirmation, as going forwards does.
- **Answers**: what an inverse needs that only a person can give (a value for a required field that comes back, the fields of a wrapper that comes back) is asked when it runs. One that cannot be asked fails.
- **Cannot be undone**: a `RunCypher` / `RunPython` unless it has `reverse_query` / `reverse_function`. Each says which change and why.
- A migration is undone in **one transaction** (index and constraint changes aside, which are not in one): one that fails has changed nothing and stays recorded as applied. Its record is removed when it is undone, so it is pending again. Tested against Memgraph: a renamed relation, a wrapped relation (the graph is what it was), a converted type, with what was written since.

**Also done: squashing** (`files.squash`, `files.choose`, `pangloss squashmigrations`). (Corrected 2026-11-06: a run from an app's first migration was not shortened if an app it needs had an index: the two states that decide it were compared with their indexes in different orders. The smoke test's "220 changes in 2 migrations -> 220 changes" is now 218.)

- A squashed migration has `replaces` (the originals) and is numbered as the last of them, so what follows it keeps its numbers. Its dependencies are those its run had outside the app.
- **Its changes**: if the run begins the app and none of it is by hand, the changes *between* the models before it and after it (`diff`, no renames: a rename is a removal and an addition, as there is no data), checked by replaying them: a model that was made and then given fields is made with them. Otherwise (a run in the middle, where data is, or one with `RunCypher` / `RunPython` / `StateOnly`) the changes are the originals', in order. `--no-optimize` always keeps them.
- **Which is used**, by the record of the database (`MigrationGraph.of(migrations, applied)`): a database that has had **all** of the originals, or **none**, uses the squashed migration (`reconcile` reads the originals' records as its own, so a database whose originals were deleted from disk is not said to have lost them); one **part way** (or with one failed) uses the originals, which must then be on disk (an error says so). Without a database (`makemigrations`) the squashed one is used. A dependency on an original is carried to whichever is used.
- Undoing a squashed migration removes the records of its originals too.
- The originals are kept when squashing, and are to be deleted by hand once every database has applied them. A squashed migration cannot be squashed again with the originals still there (delete them first).

**Also done: indexes and constraints are changes** (`AddIndex`, `RemoveIndex`, `AddConstraint`, `RemoveConstraint`).

- The snapshot has `indexes` and `constraints` when the database package says what it needs: `migration_backend.structure()` (for Memgraph, the lists `initialise_database` makes: ids unique, the text indexes `label_text` and `search_text`, and so on; an entry of the kind `text` has a `name` and one property or more, as `search_text` has two, which both backends make as one index). `build_snapshot(structure)`, the commands and the server's check all pass it; without one, the snapshot has none. Which app makes an entry is its `app` (not stored: it is not in the hash); for Memgraph that is `pangloss_memgraph`, which ships `pangloss_memgraph/migrations/0001_initial.py` for them. A project that does not install it has them made by the migrations of its first app. One that is dropped is dropped by the app that made it.
- **What an installed app asks for** (`pangloss_models.indexes.installed_app_structure`, which both database packages' `structure()` call): an app with a `structure` module lists entries in `INDEXES` and `CONSTRAINTS`, for nodes that are not models (the calendar's days), and may have functions `indexes()` and `constraints()` that give more, called then (after `initialise()`), for structure that follows the project's models or settings (the vector indexes of `pangloss-vectors`) ✅ (2026-11-21). Each entry is stamped with the app, whose migrations make it, unless it names an installed app of its own (`"app"`): so a library can ask for an index that belongs in the project's migrations. One that names an app that is not installed is refused.
- `makemigrations` finds a change to the list (a newer Pangloss that wants another index) as it finds a change to a model; `migrate` makes it. DDL: outside a transaction, only if it is not there already (`SHOW INDEX INFO` / `SHOW CONSTRAINT INFO`), so a database made by `setup-database` has them already and is not disturbed; a unique constraint the data already breaks fails and says so. Undone by the opposite. Not tried in `--dry-run`.
- `ensure_ready` no longer makes the indexes: the migrations do. `setup-database` warns when the project has migrations (it makes the indexes as they are now): it is for a project without.
- **A vector index** ✅ (2026-11-20) is an entry `{"kind": "vector", "name", "label", "properties": [one], "dimension", "metric": "cos", "capacity", "quantization"}` (`capacity` and `quantization` may be left out), which an installed app lists in its `structure.INDEXES` or gives from its `structure.indexes()` (no model makes one). **`quantization`** (True or False, 2026-11-21): `False` makes the index on Neo4j with `` `vector.quantization.enabled`: false `` in its `indexConfig` (Neo4j lists it as `vector.quantization.type: 'NONE'`); without the key, or with `True`, Neo4j quantizes, its default. Measured on 100,000 items (notes/similarity-evaluation/README.md): a profile's index found the true nearest with a recall of 0.05 to 0.7 quantized and 0.98 not, so `pangloss-vectors` asks for `False`. Memgraph has no such setting and makes the index as it would without the key. A change of it is a remove and an add, as any setting is. `AddIndex` and `RemoveIndex` refuse an entry without a `name`, `label`, `dimension` or `metric`, with other than one property, with a metric other than `"cos"`, or a `quantization` that is not True or False, naming what is wrong (`changes.check_index_entry`). Two entries are the same index only if every key but `app` is the same (`state.same_structure`), so one with another `dimension` (or `capacity`) is a remove and an add; and as a vector index is known by its name, its `RemoveIndex` is in the phase of what is made (`RemoveIndex.phase`) and comes first, so the old one is gone before the new is made, forwards and undone. On Memgraph it is `CREATE VECTOR INDEX name ON :Label(property) WITH CONFIG {"dimension": D, "capacity": C, "metric": "cos"}` (capacity 1024 if none: where the index starts, not a limit) and `DROP VECTOR INDEX name`; it is read from `SHOW VECTOR INDEX INFO` (it is not in `SHOW INDEX INFO`), and `pangloss memgraph info` lists it. On Neo4j it is `CREATE VECTOR INDEX name IF NOT EXISTS FOR (n:Label) ON (n.property) OPTIONS {indexConfig: {`vector.dimensions`: D, `vector.similarity_function`: 'cosine'}}`, then `db.awaitIndexes`, and `DROP INDEX name IF EXISTS`; read from `SHOW INDEXES ... WHERE type = 'VECTOR'`. Both databases make nothing, and say nothing, when an index of that name or on that label and property is there already: so an index of the name with another label, property, dimension or metric (on Neo4j, or quantization: read from its options as `vector.quantization.type`, or `vector.quantization.enabled`, and not compared when they say neither) is refused naming both, and one that was not made (another name on the same label and property) is refused naming the other. Tested on both: `conformance/test_vector_index_live.py`.
- The demo's database was made before this: `pangloss migrate` (or `--fake` for the library's first migration) is needed before its server will start.

**Also done: models of different apps that need each other.** Where the new models of two apps refer to each other's, the planner makes one of them in two steps (`split_app`): the first migration makes its models without the fields that refer to the other app's new models, the second (numbered after, depending on the other's first) adds those fields as `AddField`s. Apps are split one at a time until the circle is broken, so only as many as are needed are. A model that moves to another app is not a change (the app is not stored), and a later change to it is its new app's migration, depending on the old. A cycle through a model's parents or labels (not a field) is still refused.

**Also done: smaller things.**

- `makemigrations <app>` writes the migrations of one app and those of other apps that they need (a migration cannot be written without what it depends on); only questions about what those hold are asked. The others are named, and left for a plain `makemigrations`.
- `migrate` says when the database has data and no record of any migration (`backend.has_data()`): a database made before migrations needs `--fake`. Data is a node the models wrote (`PGIndexableNode`, which every one has) or a user (as before: a database with users and no documents counts); what the framework and its apps keep beside it (`PGLock`, marks of pending work, leases, the search text's state, vectors, fits) does not, where before every node but the record and its lock did ✅ (2026-12-10).
- A migration file may say `batch_size = N` (batches of that many nodes; implies not atomic). `migrate --batch-size` wins over it.
- Batches (`"edges"`) also for **renaming** a relation (edges `N` at a time, forward and reverse) and **removing** one (the nodes it owns, `N` relations' worth, with what they own; then its edges). Both go on from where they stopped; tested with a stop part way.
- `check_data(concurrency=N)` / `check-data --parallel N`: reads `N` at once, 16 by default (`migrate` too). On a small database it was slower (1.8 times, with 8), because the time was in building small models; on 30,000 factoids with nested statements, 16 at once was four times as fast as one (410 a second against 103). See [Large data](large-data.md).
- `test_migrations_context.py`: working the paths and semantic spaces out again for a document the models wrote changes nothing, so `propagate_context` and the models' own agree.

**Also done: enums stored as values** (2026-10-21). An `Enum` field is the member's value, a plain property (see 5.6 for why). The write path converts a member to its value (`convert_type_for_writing`) and reads need no conversion (the models validate the value as they do one from the API); `read_enums.py`, `ToEnum`, `CREATE ENUM` and `initialise_database`'s enums are gone. The values of an enum must be strings or numbers (checked at `initialise()`). In migrations the enum changes became data changes: a member renamed with the same value is a rename of the name only (not asked, nothing to do); a changed value is `AlterEnumMemberValue`; `RemoveEnumMember` moves the values; `RenameEnum` is the name only, and so is reversible; the three enum conversions are `str` to and from an enum and one enum to another. Enum changes can be tried in `--dry-run`, and the only changes made outside a transaction are indexes and constraints. No old data is converted: the demo's database is repopulated.

**Also done: batches for every change that touches data.** What was left to make at once (wrapping in a semantic space, unwrapping, a wrapper changed for another, literals to and from an embedded object, a model renamed or deleted, a reverse name changed, a list made a single value, a relation narrowed, the parent fields a field narrows, properties on edges, the values of an enum) is now made in batches too, as `"edges"` batches (`batch_kind`, `apply_edges`): a call does `N` of what is left and returns how many, and **what is done is no longer there to be found** (the old label, the old property, the edge to the wrapper), so the next call finds the next, a stop is gone on from by calling again, and a change that is repeated is harmless. A few take several steps (a model rename: relabel, then `type`, then `head_node_type`, then the contexts): a call does the first step that has anything left and says there is more (returns `N`) until nothing is. **Tested by equivalence** (`test_migration_batch_equivalence.py`): each case is run whole, in batches of 2 (and checked to be several), and in batches with the second batch failing and the migration run again from the start; the three graphs (every node's labels, properties and context, every edge) are the same. What is still made in one transaction: hand-written changes (`RunCypher`, `RunPython`), and the recomputing of the contexts of every document that a rename or a semantic-space change touched (it is the last step, over all of them).

**Also done (2026-11-20): `RenameModel` of an edge model** renames it on the edges whose values are of it (there are no nodes of an edge model; before, nothing in the data said which it was). A field of an edge model added, removed or renamed is made on its edges ✅ (2026-12-10: `operations.is_edge_model`, `add_edge_field`, `remove_edge_field`, `rename_edge_field`; the edges are those whose `pg_edge_model` names it, forward and reverse alike, whatever relation or wrapper they are of; in batches as `"edges"`, counted by a dry run, undone by the inverse changes; `test_migrations_edge_model_fields.py`). A value of an edge model below the one its relation declares (a `Strong(Certainty)` where the relation says `Certainty`) is refused at the write (2026-12-15): `PanglossWriteRefused` names the model, the field, the edge model given and the one declared, with the path to the value (`refuse_edge_models_below`, at `_to_db_model` and before every save, so nothing is written; a dict with the fields of the one below is refused by validation, as keys the declared one does not have, and the message says which class has them). Before, the write took it as the declared one and dropped the fields of the one below silently. Where the relation declares the one below, it is written as that one. So every edge names the edge model its relation declares, and a migration of that one reaches all its values. `conformance/test_edge_model_types_live.py`, `test_edge_models_below.py`. The other changes to such a field are made on its edges too ✅ (2026-12-10: `AlterNullability`, as `"edges"`; `AlterLiteralType` and `AlterListItemType`, by a window of the nodes that hold the relations; an annotated value is refused, as an edge model cannot have one; `test_migrations_edge_model_field_types.py`), and wrapping and unwrapping a relation keep the values of its edges, an edge model taken off what a wrapper holds takes its values off (§12, the rows of `WrapRelation` and `AlterEdgeModel`; `test_migrations_wrapped_edge_values.py`). ✅ (2026-12-10) `pangloss-history` brings a stored version's edge values (`edge_properties`, in references to entities too) through an edge model's added, removed and renamed fields, a change of type and a field made required (`Upgrader.edge_values`, by the edge model of the option that holds each value), and (2026-12-15) through an `AlterEdgeModel` (`held` too), the changes of an enum's members and a codec's `migrate` (`history.md`, "As built (phase 3)"); the check after `migrate` reads the classes whose relations use an edge model, not the edge model; the questions for a new required field and for one that may no longer be empty say "on the edges of Certainty that exist".

**Also done: `Fulfils`** (`fulfils.py`, `RecomputeFulfils`). Finding that it needed writes first: `Fulfils[X]` was one shared class (so with two fulfilling classes the last one won for all), `labels_for_model` raised on it (so a class that fulfils could not be written to Memgraph), and the labels of a fulfilled class were never written, by create or by update. Now:

- `Fulfils[X]` is a class of its own for each use, and `_labels` of an instance includes the labels of the classes it fulfils (`get_labels_for_db_classes`), so a create, a nested document and an update all give them; an update puts the labels of what the head now fulfils on it and takes off those of the classes it could fulfil and no longer does (`build_replace_head_query`).
- The snapshot has `fulfils` for a model that fulfils anything: `[{"class": "X", "fields": {"x_field": "own_field"}}]` (which of `X`'s fields the model's own stand in for); a model that fulfils nothing has no such key, so existing states are unchanged. A model's subclasses have it too (they fulfil what it does).
- `RecomputeFulfils(model, fulfils, before, after)` is found for a model whose fulfilment changed: what it fulfils, which fields stand in, what a fulfilled class requires, or its labels. `before` and `after` are resolved from the snapshots, for each class its `labels` and what a node `needs` (a `property` or an `edge`, or `never`), so the change needs nothing but itself. It is the last change of a migration, and it is its own inverse (`before` and `after` swapped).
- Applied, to the nodes whose `type` is exactly the model (a subclass has its own change): each label the classes give is looked at by itself, and a node has it if it is one of the model's own or it fulfils a class that gives it (so a label two classes give is not taken off by one and put back by the other). Done `N` at a time, and what is done is not found again, so it is in batches (tested whole, in batches, and after a stop, as the others).
- Tested against native writes: after migrating, a node has the labels a new write gives it, for adding `Fulfils`, removing it, a fulfilled class that requires more, and a subclass. What a node needs is a presence check (a property that is not null, an edge): a Python validator on a field of the fulfilled class is not run.

**Also done: the kind of a model or a field cannot be changed** (decided). An `Entity` that becomes a `Document`, or a plain field that becomes a relation, is stored differently, and nothing can be made of one from the other. `makemigrations` (and `--check`) fail with `PanglossMigrationNotSupported` listing them and saying to keep the kind or to make a new model or field and move the data by hand. The change classes remain (`diff` reports them), and one in a hand-written file is refused when applied.

**Also done: read-only while migrating** (7.3). Everything that writes goes through `Database.write_transaction`, so the API, scripts and a shell are all refused, and reads are not. A lock left by a killed run keeps writes refused until `migrate --unlock`; `--plan`, `--dry-run` and `--check` take no lock. Cost: one small query a write. A `RunPython` has to write through `tx`.

**Also done: the context recompute after a model rename is in batches.** The documents to work out again are those with a node that still has the old name in its semantic spaces or on its path (`meta_mentions`); once done they do not (and a check that they do not stops it from never ending), so each call takes the next `N`. Wrapping and unwrapping in a semantic space already did their own documents each batch. Nothing that touches data is made in one go now except what is written by hand.

**Also done: the migration TODO list.** Written after the work above; what each was, and what came of it.

- **One algorithm for the context.** `pangloss_models.context.propagate_context` is the one function the models (for an instance they write) and a migration (for stored nodes) use, each through a small view of its nodes (`ContextView`). `test_migrations_context.py` checks that the two views agree.
- **Writes are planned once.** The names in a write query are counted (`x1`, `x2`...) so that the text of a query depends on its shape only; Memgraph keeps plans by text. An update went from ~23 to ~15 ms; a create is unchanged at ~11 ms.
- **A new embedded object** (`AddField` of an embedded object, with the values it requires asked as `default.<field>`): a node of it for each owner, as for literals that become one, with no literals to move (`add_embedded`). Refused only when the field can be any of several kinds and the model has nodes; with none, nothing is asked or made. In batches.
- **Going back**: in batches (`--batch-size`, or the migration's `batch_size` / `atomic = False`; one that stops is run again from the start, which is harmless); a migration that `failed` or was left `running` is undone like an applied one (`begun`); `--plan` lists what will be asked and does not ask, and `--dry-run` asks.
- **Squashing a squash.** A run may include a squashed migration. The new one's `replaces` is everything: the old one and what went into it. A database's record is read both ways (`expanded`): that a squashed migration was applied means its originals were, and that all its originals were means it was. So a database that had the old squash, the originals, or neither uses the right one. The name begins at the first original (`0001_squashed_0010_...`).
- **`pangloss cleanmigrations`** deletes the files a squashed migration replaces. It looks at the database it is pointed at only (it keeps the originals if that one is part way through them), and asks.
- **Backups**: `pangloss backups` lists the server's snapshots and `pangloss restore PATH` puts the database back to one (`RECOVER SNAPSHOT ... FORCE`, only for a snapshot the server lists). **Found when trying it:** a recovered snapshot has the text indexes but not their files, so every write to a node they cover failed; `restore` makes them again. And `--backup` says how long the snapshot will last from the server's settings (`SHOW CONFIG`): Memgraph's own timer (300 s) and retention (3) can remove a backup in about 15 minutes.
- **Apps**: the model of a cycle through inheritance is split too (a model is made without the parent from another new app, and given its `parent` and label in the second step, with `AlterModelOption` and `AlterModelLabels`), and a cycle that cannot be split is an error, not an endless loop (the loop was found to be one, writing it). A model that fulfils a class of another app depends on that app (tested with two apps).

**Limits that are not going to change** (they were on the list):

- A squashed run in the middle of an app keeps all its changes: data may exist at that point, and what was done to it must still be done.
- `--dry-run` is one transaction as large as the migration. It is a rollback of everything, and that is what it is.
- The layers of an app made for a cycle are numbered in the order they are made, not by what is cheapest: they are two, and cheapness does not come into it.
- A backup cannot be copied off the server by Pangloss: the file is on the server.
- `check-data` reads a node at a time because the models' `get` does (several transactions each). A batched read is a change to the read layer, not to migrations; `--parallel` (16 by default) reads several at once, which is about four times faster on a large database ([Large data](large-data.md)).
- A migration decides that a node fulfils a class by what it has, not by running the class's Python validators.
- `keep=True` (saving what a lossy change would remove, so that going back can restore it) is **not built, and will not be**: `--backup` keeps what a migration would lose, and [history](history.md) has the earlier versions of every document.

**Next**

Everything that is left is listed in [`TODO.md`](../TODO.md), under "Database migrations" (commands and safety, changes that cannot be applied yet, batches and speed, code to tidy). In order of use:

1. See `TODO.md`: what cannot be applied yet, speed, and tidying.
