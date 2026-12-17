# Memgraph backend

Package: `pangloss-memgraph` (module `pangloss_memgraph.databases.memgraph`). Select it with `STORAGE = "pangloss_memgraph:storage"` and a `MemgraphDatabaseSettings`. Since 2026-10-31 the code that Memgraph and Neo4j share (the transactions, the write path, delete, users, review, and since 2026-11-01 the reads: list, search, autocomplete and read) is in `pangloss-cypher`; this package keeps its `MemgraphDialect` (`dialect.py`), DDL, bulk load, snapshots and migrations. See [the plan](database-abstraction.md).

Requirements: a Memgraph server with text search (the `text_search` module), started with `--storage-properties-on-edges=true`. (MAGE's `map` functions are used by migrations to change a value inside a stored map.)

## Modules

| Module | Role |
|--------|------|
| `database.py` | `Database` class: holds settings and a `neo4j.AsyncDriver`; provides `read_transaction` and `write_transaction` decorators |
| `exposed_functions.py` | The functions bound to the models (`Storage.operations`): `pangloss_cypher.operations`, re-exported. The reads are in `pangloss_cypher.read_functions` (`list_items`, `search`, `autocomplete`, `get_document`, `get_entity`), the writes in `write_functions` |
| `write_plan.py`, `render_write.py` (in `pangloss-cypher`, since 2026-11-01) | A `CreateDB` (or `UpdateDB`) instance becomes a `WritePlan` (`plan_create`, `plan_update`: nodes, relations, references, entities made on reference, URLs; no database, no Cypher), and the plan a few Cypher statements, each over a list of rows (`render`: the head, the nodes of the document, the edges; since 2026-11-06, see [large data](large-data.md#writing-a-large-document)). It replaced `build_create_query.py` |
| `build_update_query.py` | The queries for an update: find the head node, collect `meta` of its tree, replace the head node and delete its tree, (the new version is written by `write_plan.plan_update`, in `write_functions.py`) |
| `read_incoming.py` (in `pangloss-cypher`) | Reads the relations *to* an entity, for `get_entity` |
| `delete_node.py` | Deleting (flagging) a head document or an entity, or marking an entity that is referred to |
| `lookup.py` | `resolve_id`: the id of a node, given its id or a URL |
| `build_tree.py` | Makes the nodes and edges returned by the read query into a nested dict |
| `validate_write.py` | Checks made inside a write transaction before anything is written (user, references, ids, the document being updated) |
| `read_query.py`, `list_query.py`, `search_query.py`, `autocomplete_query.py` (in `pangloss-cypher`, since 2026-11-01; were `build_*_query.py` here) | The read of a document or entity (`build_fetch_document_query`), the list (`build_generic_list_query`: pagination, text search, deep search), the structured search (`Compiler`, `build_search_query`) and autocomplete. Where Memgraph differs, `MemgraphDialect` says: `text_search.regex_search`, regular-expression patterns, `label_folded`, `id(n)`, `collect(type, nodes)`, BFS walks |
| `settings.py` | `MemgraphDatabaseSettings` |
| `migrations/` | Applying the changes that `pangloss_models.migrations` finds, to the data and to the enums: see [Database migrations](migrations.md#12-progress) |
| `indexes.py` | Empty. ⏳ Index creation is currently done in the test fixtures |

## Graph schema

**Everything that is not a literal value is stored as a node**: documents, entities, embedded objects, reified relations, semantic spaces and conjunctions alike. Only literal fields (see [Literal fields](relations.md#literal-fields)) are stored as node properties; every other field becomes a relation to such a node. Embedded objects are nodes too, joined by an edge pair named like a relation's (`<field>` and `<field>_reverse`). An annotated value is the exception: it is a map property on the node it belongs to (`name: {value: "John", certainty: 2}`), because it holds only literals.

| Element | Meaning |
|---------|---------|
| Node labels | Class name, each parent class name, the kind (`Document`, `Entity`, ...), plus `PGIndexableNode` on everything and `HeadNode` on the top-level node |
| Node properties | `id`, `type`, `label`, the literal fields that are not `None`, `meta` (`created_by`, `created_when`, `updated_*`, and below a head `semantic_spaces` and `path`, a list of maps: [semantic spaces](semantic-spaces.md); times are UTC), and on non-head nodes `head_node_id` / `head_node_type`. Annotated values are stored as map properties, named after their field. Not fields, never read: `label_folded` (the label folded, below), `search_folded` (on a node of a class with fields marked `Searchable()`: their folded words, written with the node) and, on an entity, `search_arriving` / `search_public` (what other nodes say of it, kept by an update): [search text](search-text.md#as-built-step-2-2026-12-08) |
| Relation edges | `(a)-[:field_name]->(b)` and `(a)<-[:reverse_name {reverse: true}]-(b)`; edge properties from a `ViaEdge` are added to both, and the `reverse: true` marker is kept |
| `(:PGCreation)` | One per head node, with `id` and `created_when` (and `uploaded_by`, when an admin wrote it in the name of others); linked `(creation)-[:is_creation_of]->(head)` and `(creation)-[:created_by]->(:PGUser)`, one edge for each who made it (since 2026-11-10: several people, and a toolchain, with `position` on each edge and the toolchain's `version` and `date`; one edge with no position is one creator, as all data had before). Read as a list: `fragments.creators` ([users](users.md#toolchains-and-who-made-an-item-)) |
| `(:PGUpdate)` | One for each update of a head node, with `id` and `updated_when`; linked `(update)-[:is_update_of]->(head)` and `(update)-[:updated_by]->(:PGUser)`; and `(update)-[:updated_with {position}]->(:PGUser)` for each of the others whose changes the update wrote (a draft several people edited together, saved by one: `pangloss_models.creators.writing_with`). `get_document` reports the latest as `meta.updated_by` / `meta.updated_with` / `meta.updated_when` |
| `(:PGUrl {url})` | A URL of an entity (from a URL given as its `id`), linked `(entity)-[:has_url]->(url)`. It is a node, not a property, so that it can have a **uniqueness constraint**: a URL cannot belong to two entities, even if they are written at the same moment. It is not part of what an entity owns or contains: reading an entity gives its URLs as `urls`, an update leaves the URLs alone unless it gives `urls` (then they are replaced: `replace_urls`), and a deleted entity keeps them (so the URL stays taken) |
| `(:PGDeletion)` | One for each deletion of a head document or an entity, with `id` and `deleted_when`; linked `(deletion)-[:is_deletion_of]->(node)` and `(deletion)-[:deleted_by]->(:PGUser)`. The node itself has `deleted: true` |
| `(:PGUndeletion)` | One for each undeletion, with `id` and `undeleted_when`; linked `(undeletion)-[:is_undeletion_of]->(node)` and `(undeletion)-[:undeleted_by]->(:PGUser)`. The node's `deleted` flag is removed; its `PGDeletion` records are kept |
| `(:PGUser {username})` | Must already exist: a write as a user with no node raises `PanglossUserNotFoundError`, and as a disabled user `PanglossUserDisabledError`. Users made with `create_user` also have `email`, `full_name`, `admin`, `disabled`, `created_when` and `hashed_password`; `username` and `email` are unique. See [Users](users.md). (The tests `MERGE` a bare one) |

### Property values

Values are converted by `convert_type_for_writing`: UUIDs and URLs become strings, `Decimal` becomes a string, and sets, tuples, lists and dicts (including `TypedDict`s) are converted recursively. `None` is never written. Edge properties are converted in the same way.

**Enums** are stored as the *value* of the member (`Colour.RED = "red"` is stored as `"red"`; a number if the value is one), as an ordinary property, in a list, in a `TypedDict`, in an annotated value or on an edge. There is no Memgraph enum to make, and nothing is read back but a string or a number, which the models' `Enum` field validates as it does a value from the API. The values of an enum must be strings or numbers (checked when the models are initialised). Renaming a member in Python, with the same value, changes nothing stored; changing a value is a data migration.

### Setting up the database

`initialise_database()` (in `initialise_database.py`) sets up a database for Pangloss. Run it once, and again after changing the models (it is safe to repeat: what exists is left alone). Call `pangloss_models.initialise()` first, as the enums it creates come from the models.

```python
from pangloss_memgraph.databases.memgraph.initialise_database import initialise_database

setup = await initialise_database()  # uses the default Database, or give one
setup.created, setup.already_present  # lists of what it did and what was there
```

It creates:

| What | Why |
|------|-----|
| An index and a uniqueness constraint on `id` of `PGIndexableNode`, `PGCreation` and `PGUpdate` | Ids are UUIDs, and are how nodes are found. A second node with the same id fails when it is committed |
| An index on `PGIndexableNode(id, head_node_id)` | Finding a node of a particular document |
| An index on `HeadNode(id)` | Reads and updates look up the head node by id |
| An index of the label of **each class of document and entity** (`:Person`; abstract classes too), and a label-and-property index for each field a class names in `Meta(indexes=[...])` (`:Factoid(year)`) | A search of a class starts at the nodes with its label: without an index that is every node of the database. See [Structured search](structured-search.md#step-5-measured) |
| The text index `label_text` on `PGIndexableNode(label)` | Listing and searching (`text_search.regex_search("label_text", ...)`) |
| The text index `search_text` on `PGIndexableNode(search_folded, search_arriving)` (since 2026-12-08; shipped migration `0010`) | What a search of a class reads beside labels ([search text](search-text.md)); nothing reads it yet |

**Enums** are not made: they are stored as values (see above).

Indexes and constraints cannot be changed inside a transaction, so each statement is run on its own.

### Vector indexes and query modules ✅ (2026-11-20)

**A vector index** is a kind of index of the migrations (`{"kind": "vector", ...}`, which an app lists in its
`structure.INDEXES`: [migrations](migrations.md), "indexes and constraints are changes"). Memgraph 3.14 makes nothing,
and says nothing, when `CREATE VECTOR INDEX` is given a name or a label and property that has one already, whatever
differs, and does not list a vector index in `SHOW INDEX INFO`: so `AddIndex` reads `SHOW VECTOR INDEX INFO` before
and after, and refuses, by name, an index of the name with other settings or one that was not made. (Memgraph 3.15.0, checked
2026-12-17: a second `CREATE VECTOR INDEX` of the same name with another dimension, or of another name on the same label
and property, still makes nothing and says nothing; a vector index is now listed in `SHOW INDEX INFO` too, as
`label+property_vector`, without its settings. Every reader of that list in Pangloss asks for its own types, `label`,
`label+property` or `label_text`, so the new rows change nothing; `AddIndex` still reads `SHOW VECTOR INDEX INFO`,
which has the settings, and must.) `capacity` is where
the index starts (1,024 if not given), not a limit: it grows as nodes are added. `pangloss memgraph info` lists the
vector indexes too.

**The search** (`MemgraphDialect.vector_search`, [the abstraction](database-abstraction.md)) has two traps of
Memgraph's. A node deleted since it was indexed is still given by `vector_search.search`, until the database collects
it (`FREE MEMORY` does), and reading a property or the labels of it fails the whole query ("Trying to get a property
from a deleted object"): the hit is matched again by its id (`MATCH (node) WHERE id(node) = pg_hit_id`, a
`ScanAllById` in the plan), which drops it. Such a node takes one of the `k` places, so fewer than `k` come, or none
when many were deleted (a test that deletes its nodes runs `FREE MEMORY` first); an index made after nodes were
deleted takes them in too. And its `similarity` is the size of the cosine (a vector pointing the opposite way has
`similarity` 1), so the score is `1 - distance`, which is the cosine. Both still so on 3.15.0 (2026-12-17: a node deleted is
given, its `id` read and its property not, "Trying to get a property from a deleted object"; the opposite vector has
`similarity` 1.0 and `distance` 2.0), so the match by id and the score stay. **Its index does not find items whose
vectors repeat** ([vectors.md](vectors.md)): still so on 3.15.0, measured the same way (`lost_in_index_sized.py`,
2,000 nodes, 2026-12-17): with half sharing one vector the index gave a node among the 21 nearest its own vector 16
times in 300 written once and 48 written twice (3.14: 16 and 43); with none shared, 29 and 53 (3.14: 31 and 66); an
exact scan 300 every time. The exact scan below `VECTORS_EXACT_UP_TO` stays.

**Query modules**: `backend.install_query_module(name, source, expects=(), library=False)` (only on this backend:
`Capabilities.query_modules`) puts the Python text `source` into the database as the module `name` (no `.py`), with
`mg.create_module_file`, or `mg.update_module_file` if the file is there and its text (`mg.get_module_file`) differs;
the same text again writes nothing and gives False. Each call is in a transaction of its own: Memgraph refuses these
procedures among other commands. A module may import another installed beside it, and sees a change to it at once.
Then it is checked: a module that fails to import is left with no procedures and Memgraph says why only in its log, so
the module must have a procedure or function (`mg.procedures()`, `mg.functions()`), unless it is a `library` (helpers
another module imports), and every name of `expects`; otherwise `PanglossStorageError`, naming the module and what is
missing, and saying where the reason is. Tested in `tests/test_query_modules_live.py`.

## Performance: the plan of a query

Memgraph keeps the plan of a query by its **text**. A query with a different text is planned again, which for the read query took ~118 ms, against 1 to 2 ms to run it. So the text of a query that is run often must not change between calls: parameters have fixed names (`$document_id`), and anything that varies is a parameter. The read of a document (`build_fetch_document_query`) is that way, and a test checks it. The queries that write used to be built with a name made at random for each variable and parameter, so each was planned each time. The names are counted now (`x1`, `x2`... in `QueryParams.new_identifier`), so a write of the same shape has the same text, and a test checks it. Measured on a local Memgraph: an update went from ~23 ms to ~15 ms (it runs several queries); a create is ~11 to 12 ms either way, so what is left of a create is not the plan.

## Operations

All are `async`.

### `create_head_node(instance, detail=False)` ✅

Called by `.save()`. Converts the `Create` instance to `CreateDB`, builds the statements of the write (`CREATE` for the head and its creation record; one `MERGE` over the rows of the nested documents, keyed on `id`, their labels a list in each row; one statement over the rows of the edges, each a `MATCH` of its two ends and a `CREATE` of the pair, to existing entities restricted to the field's allowed types), checks it (see [Checks before writing](#checks-before-writing)), and runs it in a write transaction.

- **Existing nodes** are matched on `id`, or, if the reference gives a URL, through the `PGUrl` node of the URL. A write is all-or-nothing: if anything it refers to is missing, nothing is written, and the error says which reference.
- **Generic wrappers** (reified relations, semantic spaces, conjunctions): the allowed types of their contents (such as `target: list[T]`) come from the field that uses the wrapper, e.g. `Proxy[Person]`.
- **Entities the document names to be made** (with `create_new`) are entities of their own. Before the query is built, those that exist are looked up (by `id`, or by `PGUrl`, if given a URL) in the same transaction, and the query is built again: an existing one is `MATCH`ed like a reference, and a new one is `CREATE`d as `Entity.Create` creates it (head node, `PGCreation` record, its own relations). One that appears twice in a document is one entity. A conflict with what exists raises `PanglossConflictError`. A URL, like an id, has a uniqueness constraint. If another write creates the entity at the same moment, after this one checked that it was not there, this one fails when it commits and is run again (up to 3 times): it then finds the entity and uses it. For something that cannot be shared, such as a document id, the second attempt reports a `PanglossConflictError`.

- By default `.save()` returns the `ReferenceView` straight from the in-memory object, with `meta.created_by` set from `current_request_username` (or those the write names: a list of creators).
- `detail=True` re-reads the node and returns the full `HeadView` (`get_document` or `get_entity`).

### `checked_create(instance, *, created_by, toolchain, published, review_status, review_assigned_to)` ✅ (2026-11-22)

What a create does before it writes, and nothing after: for a package that is given a `Create` payload, must refuse
it exactly as a write would, and then works from its plan without writing (reconciliation, `similarity-build-plan.md`
10.2). A function of the operations (`storage_of().operations.checked_create`), not a method of the models. It gives
the `CreateDB`, its `WritePlan` and the entities it names to be made that exist, and raises what the create of the same
payload with the same options raises, by the same code: the create and it share the part before the transaction
(`_prepare_create`: `citations.resolve`, the model for the database as its creators, the templated labels, the
`@before_create`s), the context the transaction runs under (`_asking`: the review status and reviewer asked for,
the creators, which `hooks.properties_for_new_head` reads into the plan's head), and the checks in it
(`_check_writer`, `_check_new_head`: the user and creators, `plan_create`, `computed.give_bases`, `checked_plan`,
`citations.check_before`). Its checks run in a read transaction, with the migration lock first, as a write's do. It
writes nothing, announces nothing and marks nothing (`test_checked_create.py`). What a create checks only after its
statements is not checked: a citation of a part of the document itself (`citations.record`), the cited bases given
(`citations.check_bases`), what the apps run in the write (`hooks.in_write`), and a uniqueness constraint broken by a
write at the same moment. `citations.resolve` replaces, in the caller's `Create` itself, a citation of what cannot be
cited (as the create does); the labels are filled in the `CreateDB`, not the `Create`.

### `update_head_node(instance, detail=False, expected_version=None)` ✅

Called by `.save()` on a `Document.Update` or `Entity.Update`. **An update is a full replacement of the document, not a patch**: anything left out of the payload is removed. It does not work out what has changed; it deletes the tree and writes the new one, in one transaction:

1. **Check**, before anything is deleted: the user exists; the head node exists and has the given type (`PanglossNotFoundError`); if `expected_version` is given, it is the version of the head node now (`PanglossVersionConflictError`, with `current_version`; see below); everything referred to exists (`PanglossReferenceError`); no id in the payload belongs to a node outside this document (`PanglossConflictError`). If any check fails, nothing has changed.
2. **Collect `meta`** of every node already below the head node, so that nodes given again keep `created_by` and `created_when`. Their `updated_by` and `updated_when` are set.
3. **Replace the head node**: delete every node below it, except entities, and delete the edges it owns; then replace its properties. (Its URLs are kept: they are `PGUrl` nodes, which it does not own.) The head node itself is kept, with its `PGCreation`.
4. **Write the new tree**, with the same code as a creation, and add a `PGUpdate` node.

What is deleted, and what is not:
- Nodes are found by walking forward edges from the head node, without entering entities. These are the nested documents, embedded objects, semantic spaces, conjunctions and reified relations. (Annotated values are properties of those nodes, so go with them.)
- **Entities are never deleted**: they are not part of the document, including those created on reference in the same write (`create_new`), each a head node with its own history. An update only removes and re-creates the *edges* to them. An entity an update names to be created on reference is found, or created, as in a creation.
- A node owns its outgoing edges that are **not** marked `reverse: true`, and the incoming edges that are. So when an entity is updated, the edges from documents *to* it are kept, and only its own relations are replaced.
- Nodes given with an existing `id` keep that id (and so can be referred to), nodes given without one get a new id, and nodes left out are gone.

`detail` is as for creation; by default `.save()` returns the `ReferenceView` with `meta.created_by`, `created_when`, `updated_by` and `updated_when`.

**Versions.** The version of a head node is 1 and one more for each update of it, worked out from its `PGUpdate` records (`1 + count`), so nothing more is stored and nodes made before it have a version. It is `meta.version` of the `HeadView` and `EditView`. `Update(...).save(expected_version=3)` writes only if the version now is 3, and raises `PanglossVersionConflictError` otherwise, with nothing written. The check is made in the transaction of the update: two updates at once both read the version, but both write to the head node, so the database makes the second run again, and it then finds the new version and is refused. Without `expected_version` the update is made whatever the version. A delete or undelete is not an update, so does not change it. Nor does a change of what refers to an entity.

### `delete_document(cls, id)` and `delete_entity(cls, id)` ✅

Both are in one write transaction (`soft_delete` in `delete_node.py`), after checking that the user exists. Nothing is removed: the node gets `deleted: true`, and a `PGDeletion` record is added.

- **Documents.** The node must exist (and not be deleted, nor be in a deleted document), and be a `HeadNode`; if it is nested in another document, `PanglossNotDeletableError` is raised.
- **Entities** (by id or URL). The query follows the reverse edges out of the entity to whatever holds each relation, then takes the head document of that (or the entity itself, if it is one). Those that are not deleted are the references. If there are none the entity is deleted, and any mark cleared. If there are, the entity gets `marked_for_deletion` (with `marked_for_deletion_by` and `marked_for_deletion_when`), the transaction **commits**, and `delete_entity` then raises `PanglossEntityInUseError`. (Raising inside the transaction would roll the mark back.)

**What deletion hides.** `get_document` and `get_entity` do not find a deleted node, or a node of a deleted document; all four `list` queries (also the count and the pages) leave them out, as do the searches, and the incoming relations of an entity; `update` raises `PanglossNotFoundError`; and a write that refers to a deleted entity raises `PanglossReferenceError` ("has been deleted"). A deleted node keeps its `id`, so it cannot be used again. For an entity the `deleted` flag is its own; for any other node it is that of its head document.

### `undelete_document(cls, id)` and `undelete_entity(cls, id)`

Restore a deleted head document or entity (`undelete` in `delete_node.py`), in one write transaction: the `deleted` flag is removed and a `PGUndeletion` record added. `PanglossNotFoundError` if there is no such node, `PanglossNotDeletableError` if the document is nested in another, and `PanglossNotDeletedError` if it has not been deleted. (A document nested in a deleted document comes back with its head document.)

### Checks before writing

`validate_write.py` runs these in the write transaction, so that a write that cannot succeed raises a `PanglossWriteError` subclass rather than silently doing nothing (or, for an update, deleting data and writing nothing):
- the user exists;
- each reference to an existing entity exists, and has one of the types allowed in that field;
- the URLs of new entities are not taken (`check_urls_available`);
- the ids of new nodes are free: for a creation, the head id and the ids of all nested documents; for an update, they may also belong to the document being updated, but not to any other node. (Entities the document names to be made are not checked here: they are found by id or URL, or created.)

### `get_entity(cls, id)` ✅

Reads an entity (by id, or by one of its URLs) with the same query as `get_document` for its own values, `meta` and relations, and a second query, in the same transaction, for the relations *to* it (`build_fetch_incoming_query`, assembled by `read_incoming.py`). Returns `cls.HeadView`, or `None` if not found.

Each relation is stored as a forward edge and a reverse edge marked `reverse: true`, so the relations to an entity are the reverse edges leading out of it. For each one, the query follows the chain of generic wrappers (reified relations, semantic spaces, conjunctions) and embedded objects up (each has one reverse edge to what contains it) to the node that holds the relation, and returns the chain with it. A second query reads what the wrappers in the chains hold (their forward edges: `target`, `contents`, `cause`, `result`). (The labels are tested as a list, `ANY(label IN labels(node) WHERE label IN $chain_labels)`: written as a long `a:X OR a:Y` chain, this server returned the wrong path for a chain of more than one node.) Python then decides which incoming field the relation belongs to, drops sources the models do not allow for that field (the subclassed relations), and builds the view of each. See [Reading an entity](models.md#reading-an-entity) for what each contains.

It takes 100–130 ms to read an entity with 400 incoming relations, and the time hardly grows with the number. The incoming relations are not paginated.

### `get_entity_for_edit(cls, id)` ✅

Reads an entity as `get_entity` does, but without the second query for the relations *to* it, and returns `cls.EditView`: the entity's own values, `meta` and outgoing relations. It is for editing: what refers to an entity is changed in the documents that hold it. The result can be changed and sent back as an update (`Person.Update(**edit.model_dump())`).

### `get_document(cls, id)` ✅

Matches `PGIndexableNode` by `id` and type label, then builds the document as a tree and adds `meta`. Returns `cls.HeadView`, or `None` if not found. (See `get_entity` for entities.)

The query returns the root node and the edges of the tree below it, and `build_tree` makes them into nested dicts (a node's field names hold lists of what it is related to; the properties of a `ViaEdge` edge become `edge_properties`). The edges are made from three sets of paths:
- every path from the root through **forward** edges (reverse edges marked `reverse: true` are not followed), without entering entities, which reaches all nested documents, embedded objects, semantic spaces, conjunctions and reified relations at any depth;
- the edges from each of those nodes to **entities**; and
- the edges from the root to entities.

An entity appears as a reference (its `id`, `label` and so on): its own relations are not part of the document. A relation with no items has no edges, so reads back as an empty list; an optional literal that was `None` was never stored, so reads back as `None`. `neo4j` date, time and datetime values are converted to Python values.

### `list_items(cls, search_terms=None, page_number=None, page_size=None, deep_search=False)` ✅

Returns `_ListItems` of `ReferenceView`s of all concrete subtypes of `cls`. Default page size 50.

- Without `search_terms`: plain pagination.
- With `search_terms`: label search through the text index.
- With `deep_search=True`: each space-separated token is regex-searched (`.*token.*`); a hit on a nested node resolves to its head node, and a hit on an Entity resolves to the documents that reference it.

### Transactions

`Database.read_transaction` / `write_transaction` open a session per call. If a write function raises, its transaction is rolled back and the exception propagates (the checks above rely on this to leave data untouched). Transient conflicts, such as two updates of the same document at once, are retried by the driver for up to `max_transaction_retry_time` (10 seconds); an update that says which version it is based on (`expected_version`) is then refused if it is no longer the latest, and one that does not says nothing: the last write wins.

## Faults to report to Memgraph

Found while building, with the smallest case that shows each. Not yet reported (no network from where they were found).

### A datetime before 1970 through Bolt (Memgraph 3.14.0 and 3.15.0, Python driver `neo4j` 6.2.0; found 2026-12-16)

Measured 2026-12-17 against the test Memgraph (`memgraph/memgraph-mage:3.14.0`), each value in a connection of its
own:

- **A naive datetime before 1970 with a time of day, sent as a parameter, drops the connection.** Bolt sends a
  `LocalDateTime` as seconds and nanoseconds since 1970 (`0 <= nanoseconds < 10⁹`). Memgraph's decoder refuses every
  value whose seconds are below 0 and not a whole number of days: `1956-05-07T03:48:18`, `1969-12-31T23:59:59`,
  `1969-12-30T23:59:59`, `0001-01-01T00:00:01` all end with "Failed to read from defunct connection" (the driver
  tries again for ten seconds and gives up, `ServiceUnavailable`; the server logs "Exception was thrown while
  processing event in Bolt session"). Midnight is taken (`1969-12-31T00:00:00`, `1800-01-01T00:00:00.000001`, the
  seconds a whole number of days); an aware datetime (`DateTime` with an offset) is taken at any time, and so is the
  same value made in Cypher (`localDateTime('1956-05-07T03:48:18')`).
- **A datetime before 1970 with a fraction of a second is sent back in a form Bolt does not allow.** Memgraph rounds
  the seconds towards 0 and makes the fraction negative: `localDateTime('1800-01-01T00:00:00.000001')` comes as
  `(-5364662399, -999999000)`, where Bolt has `(-5364662400, 1000)`, and the driver refuses the record
  (`BrokenRecordError`, "Nanosecond out of range"). Naive and aware alike; whole seconds are sent rightly
  (`1969-12-31T23:59:59` as `(-1, 0)`). The value is stored rightly: `toString` gives it.

The smallest case:

```python
import datetime
from neo4j import GraphDatabase

driver = GraphDatabase.driver("bolt://localhost:7687", auth=("", ""))
with driver.session() as session:
    # 1. the connection is dropped (ServiceUnavailable after the driver's retries)
    session.run("RETURN $v AS v", v=datetime.datetime(1969, 12, 31, 23, 59, 59)).consume()
with driver.session() as session:
    # 2. BrokenRecordError: Memgraph sends (-5364662399, -999999000)
    session.run("RETURN localDateTime('1800-01-01T00:00:00.000001') AS v").single()["v"]
```

How Pangloss goes round them, in `pangloss_memgraph.databases.memgraph.temporal`: a query whose parameters hold a
naive datetime before 1970 is sent with that value as its ISO text, and the parameter in the query is replaced by an
expression that makes the value again (`localDateTime(...)`), only at the places of the parameter that hold one
(rows of one shape share an expression); a query without one is sent as it is. This is done by the transaction the
dialect gives (`MemgraphDialect.wrap_transaction`), so every write, search and migration has it. The driver's
reading of a datetime is mended when the package is imported (`temporal.install`: a fraction below 0 is taken as
Memgraph means it), for every connection made after. The driver's own `neo4j.time.DateTime` (what a read gives, and a
migration may send again) is caught as Python's `datetime` is (since 2026-12-17; its nanoseconds cut to the
microseconds Memgraph keeps). The driver (6.2.0) has no public way to add a reader of a type: the mend replaces
`hydrate_datetime` in its private modules `neo4j._codec.hydration.v1.temporal` and `.v2.temporal`, which each Bolt
version's handler (v1, v2 and v3) reads when a connection opens. `pangloss-memgraph/tests/test_memgraph_temporal.py`
(`test_the_driver_still_has_the_private_readers_the_mend_replaces`) fails, naming the driver's version and what to
change, if a new driver moves them or a handler takes a reader the mend did not replace. An aware datetime is stored
in UTC with its offset beside it on both backends ([relations.md](relations.md#dates-and-times--2026-12-17)), so
only naive values go this way. Measured 2026-12-17 on the test Memgraph, 20 nodes of 10
properties with three datetimes each (`CREATE ... SET node = row.properties`, median of 200): 2.1 ms with dates after
1970 sent as they are, 1.0 ms with the same dates before 1970 sent as text and made in the query (the driver's packing
of a datetime costs more than Memgraph's `localDateTime`); looking for such a value costs about 30 µs a write of 20
rows where there is none. Memgraph 3.15.0 has both faults still (the smallest case run against it, 2026-12-17), as 3.13.1 has.

## Known rough edges

- A list with nothing in it, or a page past the end, has no rows in the query: `list_items` then gives an empty page, with the real count (worked out by running the query for the first page).
- `initialise_database` is run by `pangloss setup-database` (see [Command line](cli.md)), or can be called from code.
- Nothing yet removes deleted nodes for good.
- The process has one database in use: `install(database)` sets it (the server and the command line do, through `setup.create_database(settings)`), `current()` gives it, and `using(database)` uses another for a while. The transactions of `exposed_functions` find it when they are called, so the module can be imported before there is a database. `Database(settings)` itself has no side effects; its driver is made on first use (`ensure_driver()`).
- **Limits of the text index** (Tantivy), found by the smoke test and handled since 2026-11-06: a search gives 1,000 hits unless told (`text_search(..., "{limit: $limit}")`: every search passes `SEARCH_HIT_LIMIT`); a pattern for a very long word is refused by the index ("Compiled regex exceeds size limit"), so `MemgraphDialect` cuts a word at `LONGEST_WORD`, 40 characters; and the index **keeps no word of 40 bytes or more**, so an entity cannot be found by such a word in its label at all (not fixed: it is the index's tokeniser). All three still so on Memgraph 3.15.0 (run 2026-12-17 on a text index of its own: 1,500 nodes with a word gave 1,000 hits without a `limit` and 1,500 with `{limit: 5000}`; a word of 39 bytes was found by itself, of 40 or 41 not; a pattern of 2,000 characters was refused, "Unable to create regex search query"), so the limit, the cut and the note stay.
- Search folds accents (since 2026-11-01): `zurich`, `ZURICH` and `Zürich` find "Zürich", and `strasse` finds "Straße", as on Neo4j. Memgraph's text index does not fold, so it is on `label_folded`, which the models write beside every `label` (`MemgraphDialect.encode_properties`, with `pangloss_models.text.fold`); the words of a search are folded the same way. The shipped migration `0006` moves the index and fills `label_folded` for what was there (`initialise_database` does the same for an index left on `label`). A migration writes the folded copies again after a change that may have set labels, a `RunCypher` or `RunPython` too (since phase 10 of the abstraction plan: `MemgraphMigrations.rederive`). Only a label set by a query of your own, outside the models and the migrations, has no folded copy until `pangloss memgraph refold` (deprecated) is run.
- **A pattern from a node named by a list predicate gives a wrong answer, silently** (Memgraph 3.14, found
  2026-11-20 by the conformance tests of [`via`](structured-search.md#the-way-in-order-via-built-2026-11-20)): inside
  `any(nd IN [nodes(p)[i]] WHERE …)`, an `EXISTS { MATCH (nd)-[…]->(…) }`, a pattern comprehension or
  `exists(pattern)` is not tested of that node (it held for a wrapper it is not true of). An `EXISTS` that uses the
  *index* of a list predicate is an error ("Expected to generate all filters"). What is right on both backends: name
  the place by `UNWIND` inside one subquery, `EXISTS { UNWIND range(1, size(nodes(p)) - 2) AS i WITH nodes(p)[i] AS
  nd WHERE … EXISTS { MATCH (nd)-[:role]->(w) WHERE … } RETURN 1 AS found }` (`Compiler.step_with_relations`,
  `Compiler.way_test`). The compiler uses it only where a wrapper's own relation is asked. Still so on Memgraph 3.15.0 (2026-12-17), the smallest case: a path `(:S)-[:t]->(a:W)-[:t]->(:E)`, `a` with a
  role to an `R` that is not `ok`, and another `W` off the path with one that is; `MATCH p=(s:S)-[:t*2]->(e:E) WHERE
  any(i IN range(1, size(nodes(p)) - 2) WHERE any(nd IN [nodes(p)[i]] WHERE EXISTS { MATCH (nd)-[:role]->(r:R) WHERE
  r.ok = true })) RETURN count(p)` gives 1, where the answer is 0; so do `exists((nd)-[:role]->(:R {ok: true}))` and
  a pattern comprehension in its place; with the index (`WHERE x = nodes(p)[i]`) it is still "Expected to generate all
  filters"; the `UNWIND` form gives 0. The `UNWIND` form stays.

The same layer for Neo4j is `pangloss-neo4j`: see [Neo4j backend](neo4j-implementation.md).
