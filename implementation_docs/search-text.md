# Searching more than the label ✅

Recommendations, with measurements, written 2026-12-08 on the branch `improve-fulltext`. **Built the same day**,
steps 1 to 6, and what was left of them ("As built" sections at the end, the last of them "the last of what was left";
what is left, the demo's database, is the last section). **Decided the same day: the kept field (design A), not what this page recommended** ("Decided", below, and "The build" after it, which is what was built). The rest of the page stays as it was written.

The need: a search of a class should find an item by text that is not its label.

1. Other text fields of the item itself.
2. Lists of text (`aliases: list[str]`, alternative spellings).
3. Text that other nodes say of it: a `Naming` statement's `first_name`, `family_name` and `title` should find the
   `Person` it names.
4. The same for an `IdentificationFromText`: its `text` ("what the source wrote") should find the person identified.

This is to apply where a class is known: a list page's search, and the quick search once a type is chosen. A search
of everything stays a search of labels.

## The short answer

- **Deep search does not cover this.** It is too wide and too narrow at once (measured below: it gave 66 people where
  6 were right, and 736 where 1 was).
- **Fields of the item itself (1 and 2) need a second text property on the node, written with the node.** Memgraph's
  text index does not index a list at all (measured), so the list has to be joined into one text. Your guess was
  right for this part.
- **Text of related nodes (3 and 4) does not need a field on the person that is kept up to date.** Keep the text on the
  node that says it (the `Naming`, the identification), and let the search follow the edge to the person. Measured on
  800,000 nodes this is 17 to 160 ms for ordinary searches, it is never stale, and it has no worker.
- A field kept on the person (your suggestion) is 2 to 4 times faster still, but it needs a worker, a rebuild
  command, and an answer to "may a reader who is not logged in find a person by a name that only an unpublished
  document gives?". I recommend it only as a later step, if real data shows the first design to be too slow. The
  declaration in the models would be the same for both, so the choice can be changed later without changing a project.

## Why deep search is not the answer

Deep search (`?deep=true`, [deep-search.md](deep-search.md)) looks for the words in the **labels** of every node of a
document, and gives the entities that document refers to. So:

- It reads labels only. A `first_name` is found only if the label template happens to put it in the label (the demo's
  `Naming` does; an `IdentificationFromText` reads as who was identified, so its `text` is in no label).
- It gives **every** entity of the class in the document, not the one the text is about. A factoid with a naming of
  Charlemagne and three other people gives all four for "Karolus".
- An entity nothing refers to is not found at all.
- It cannot see a field of the entity itself (`aliases`).

Measured (the table below): for a surname in 6 people's labels, deep search gave 66 people; for a spelling of the most
named person, 736 where the right answer is 1. It is also the slowest of the four (up to 1.5 s).

Deep search stays what it is: "documents and their entities by anything named in them". This is a different thing:
"this entity, by any of its names".

## What the text indexes can do (measured)

Scratch Memgraph 3.14.0 and Neo4j 2026.10.1 (`notes/fulltext-search/caps.py`).

| | Memgraph (`text_search`) | Neo4j (full-text) |
|---|---|---|
| A property that is a list of text | **Not indexed.** The index is made without error and holds nothing (count 0, no hits) | Indexed, each item |
| One index of several properties | Yes | Yes |
| A search of part of a word (`.*x.*`, `*x*`) in **one** property of several | **No.** `regex_search` reads every property of the index. `search` with `data.prop:` takes whole words only (a wildcard or regex there finds nothing) | Yes (`label:*x*`) |
| Cost of a write | About 3.9 ms a commit **for each text index the commit's nodes are in** (0.3 ms with none, 3.9 with one, 7.8 with two, 11.3 with three). A node that lacks the indexed property does not pay for that index. One index of two properties costs the same as one of one (4.1 ms) | Not measured here |

So on Memgraph a list has to be written as one text property, and "the label alone" against "the label and more"
has to be two indexes, or one index with the hits filtered afterwards (measured below: slower for every label search).

## The two designs for related text

**A: kept on the entity.** Each person has a property with every word said of them (label, aliases, namings,
identifications), distinct. A background worker writes it again when a document that names the person is written,
deleted, published, or the person is merged.

**B: kept where it is said.** Each node that says a name (the person itself, a `Naming`, an identification) has its
own text in the index. The search takes the hits, and for a hit that is not an entity follows the declared edge
(`named`, `target`) to the entity. A person is found if every word typed is found in *some* text of theirs (one word
may be in the label and another in a naming).

### Search times

800,000 nodes: 100,000 people (a fifth with an alias), 300,000 namings in 100,000 factoids, 100,000 identifications
from text, 200,000 other labelled nodes. A third of the namings are of the same hundred people (about 1,300 each).
Median of three runs after a first; the whole result is found, counted and sorted, and a page of 50 returned.
`notes/fulltext-search/load.py`, `measure.py`.

| Search for people | Label only (today) | A: kept on the person | B: by an edge | Deep (today) |
|---|---|---|---|---|
| A surname as in the label (6 people) | 27 ms, 6 | 11 ms, 6 | 18 ms, 6 | 97 ms, **66** |
| A spelling only a naming has | 27 ms, 0 | 11 ms, 4 | 17 ms, 4 | 27 ms, **28** |
| The commonest first name | 120 ms, 12,343 | 33 ms | 157 ms | 1,459 ms, 61,570 |
| A variant of it, only in namings | 43 ms, 0 | 26 ms, 7,633 | 68 ms, 7,633 | 173 ms, 25,205 |
| A word of the label and a word only a naming has | 56 ms, 0 | 22 ms, 1 | 38 ms, 1 | 56 ms, **10** |
| A variant spelling and the surname of the most named person | 56 ms, 0 | 21 ms, 1 | 41 ms, 1 | 62 ms, **736** |
| Three letters that are in very many words (`ber`) | 225 ms, 24,977 | 71 ms | 282 ms | 1,186 ms |
| Two short pieces (`ka ius`) | 345 ms, 70 | 139 ms, 12,918 | 492 ms, **7,715** (cut short) | 1,411 ms |

A and B gave the same people in every case but the last. There B was cut short by `SEARCH_HIT_LIMIT` (100,000):
`ius` is in 253,445 of the texts B indexes, against 81,603 for A, because B has one text for each naming and A one for
each person. With the limit at 1,000,000 B gives the same 12,918, in 942 ms. The list would say `truncated`, as it
does today; it is the weak point of B, and it shows only for pieces of words that are in a great many names.

A is faster than today's label search because its index holds people only; today's index holds every node.

### Write costs

`notes/fulltext-search/writes.py`.

| | A | B |
|---|---|---|
| The commit of a document that says a name | Nothing more in the write (a pending mark, as derived and criteria leave) | 3.9 ms more, if the text is in a second index (7.8 ms against 3.9) |
| Afterwards | The worker works out each person named again: 4.9 ms for a person named twice, 8.0 ms for one named 1,293 times, plus a commit | Nothing |
| Two writes at once that touch one person | If done in the write itself: **"Cannot resolve conflicting transactions"** (measured). So it must be a worker, one writer | Nothing is written to the person |
| A first fill, or a rebuild | 0.7 s for 100,000 people (analytical mode) | Only the nodes' own text, filled by a migration |

### What else differs

| | A | B |
|---|---|---|
| Current | After the worker has run (seconds) | Always |
| A name in an unpublished or deleted document | Either it leaks (a reader not logged in finds the person by it), or two texts are kept for each person, and two indexes | Checked for each reader in the search, as every list does. In the timings above |
| A merge of two entities | Worked out again for the survivor, and again on an undo | Nothing to do: the edges are moved by the merge |
| "Why was this found?" | Only the word | The node that says it (the naming, with its source) |
| Things that can go wrong | A stale text; a worker that is not running; a rebuild forgotten after the declarations change | A very common piece of a word reaches the hit limit sooner |
| New machinery | A worker, a kind of pending work, a status, a rebuild command, a hook for merges and for publishing | The search query, and a property written with each node |

### One index or two (Memgraph)

One index of two properties costs no more to write. But a search of labels alone then has to filter its hits (the
index cannot be asked for one property), and it was slower for every search of labels: 120 → 238 ms and 225 → 365 ms
in the cases above (`notes/fulltext-search/one_index.py`), and its hit limit is used up by text that is not a label.
Searching labels is what every form's autocomplete does, at each keystroke. **Two indexes**: `label_text` as it is,
and a second one for the other text. Only a commit that writes a node with other text pays the 3.9 ms.

## Recommendation

### 1. A marker on the fields, in the core

Search is the core's, so the marker is in `pangloss-models`. A sketch (names to be agreed):

```python
class Person(Entity):
    aliases: Annotated[list[str], Searchable()] = []          # the item's own text; a list is allowed


class Naming(Statement):
    named: Annotated[Person, involves(reverse_name="named_in")]
    title: Annotated[str | None, Searchable(of="named")] = None
    first_name: Annotated[str | None, Searchable(of="named")] = None
    family_name: Annotated[str | None, Searchable(of="named")] = None
```

and in `pangloss-library`, once, for every project:

```python
class IdentificationFromText[T](Identification[T]):
    text: Annotated[str, Searchable(of="target")]
```

It is declared on the side that says the text, because the library cannot know the project's `Person`, and because
that is where the text is. Checked at `initialise()`: the field is text or a list of text; `of` names a relation of the
same class; that relation can reach an entity (through wrappers).

### 2. The text is written with the node

A node with a `Searchable` field gets one more property, the folded words of those fields (and its label, see
below), distinct, in one text. It is written where `label_folded` is written today, in the same write, so it cannot
be stale. Not a field of the model, not in views, not in history. A second text index on it, made by a migration that
also fills it for stored nodes. A change of the declarations is then a migration (`makemigrations` has to see the
marker), which is a small departure from "markers are not data".

On Neo4j the same property is used, for one code path, though its index could read the list itself.

For an entity class with text of its own or text arriving from other classes, the property includes the label, so
that a search of the class asks one index. (The other way, asking both indexes and joining, spares such a class's
entities the second index's 3.9 ms; I would start with the simpler.)

### 3. The search follows the edge (design B)

A search with a class (`GET /api/NAME?q=`, search-everything with `type`, and I suggest autocomplete, which always
has types) asks the second index when the class, or a class that says text of it, has a marker; otherwise it is
today's query. Hits that are entities count for themselves; a hit on another node counts for the entity at the end of
its declared relation, if the reader may see the node's document. The edge types are worked out from the models once.
The shape is the query `B` in `notes/fulltext-search/measure.py`.

A search with no class is unchanged, and so is its speed.

### 4. In the interface

- No new control is needed: a list page's search and a quick search with a type would simply find more. If you want
  it to be a choice, a parameter (`in=label`) and one toggle.
- **Say why an item was found** when the words are not in its label: the matched text beside the chip, small
  ("Karolus", from a naming). Without it a result looks wrong. B gives the node; the API would add it to the item.
- Order: items whose label has the words first, then the rest.

### 5. Keep design A in reserve

If real data shows B too slow, or the hit limit bites, the same markers can feed a kept property and a worker. The
numbers above say it is not needed at this size.

## Decisions for you

1. **A or B.** I recommend B. A if you expect searches of short pieces of very common names to matter, or far more
   data than 800,000 nodes.
2. **Autocomplete in forms** (choosing a person for a field): should "Karolus" offer Charlemagne? I recommend yes,
   with the matched text shown. You named only the list page and the quick search with a type.
3. **A toolchain's suggestion not yet confirmed** (`IdentificationByToolchainFromText`): I recommend its text does
   not count until a person confirms it, as reconciliation and the graph part treat it (`hooks.unconfirmed`).
4. **An identification with several candidates open** (a `WeightedAlternative`): does its text find each candidate?
   I recommend yes: search should lean towards finding.
5. **A naming inside a denied or hypothetical space** ("was not called X"): count it or not? I recommend counting it,
   for the same reason, since the reader sees the naming it came from.
6. **Documents as targets.** `Searchable()` on a document's own field (a `Source.incipit`, a note's text) is the same
   work as for an entity. Text inside a document counting for its *head* is a different question (it is step 5 of
   [deep-search.md](deep-search.md)); not proposed here.

## Not covered

- **Likeness of spelling.** This finds parts of words, not "Karl" for "Carl". That is the name part of similarity
  (`pangloss-names`, `pangloss names search`), which already reads `NamesMeta(fields=["label", "aliases"])`. The two
  declarations overlap: the name part could take its fields from `Searchable` by default. Not designed.
- **Neo4j at size.** Its abilities were checked on four nodes; design B's query was not timed there.
- **Real names.** The test words are made-up syllables. Real names repeat more (many people called "Johannes"), which
  is the case where B does more work for each hit; the commonest-name rows above are the nearest to it.
- **The interface and the API** as they would be changed: not tried.

## To run the measurements again

```sh
docker start pangloss-memgraph-fulltext        # scratch, port 7710, test/test; stopped, data may need loading again
.venv/bin/python notes/fulltext-search/load.py
.venv/bin/python notes/fulltext-search/measure.py
.venv/bin/python notes/fulltext-search/writes.py       # drops and remakes the indexes
.venv/bin/python notes/fulltext-search/one_index.py    # leaves one index of two properties: load again after it
```

`caps.py memgraph|neo4j` are the checks of what each index can do (Neo4j's on a container at 7711, since removed).

## Decided (2026-12-08)

1. **A kept field** (design A), not the edge followed at search.
2. Autocomplete in forms searches the text too.
3. A toolchain's suggestion counts **before** it is confirmed.
4. An identification with several candidates open finds each candidate.
5. A naming in a denied or hypothetical space counts.
6. `Searchable()` is for a document's own fields too.

Choices of mine that follow, **confirmed by the user on 2026-12-08** (with the choices taken in the build: the other
index's scores count not at all in the order, label matches first; the rebuild does not take the worker's lease; a
server whose search text is out of date warns and starts; `reset.sh` runs the rebuild; computed edges are not
followed):

- **What is not published.** The words of a document that is not published are kept apart from the rest, so that a
  reader who is not logged in does not find a person by them, and a reader who is logged in does. One index all the
  same (below). What is deleted counts for no one.
- **An item's own fields are written in the write itself**, not by the worker: they are the node's own data, and a
  document below a head is written again by every update. Only what arrives from other nodes is the worker's.
- **`of=` reaches entities only.** A document has its own fields; text inside a document counting for its head is
  still not proposed.
- **It is in the core** (`pangloss-models`, `pangloss-cypher`, the backends, the API's server, the CLI), not an app:
  search is the core's, and the library needs the marker with nothing else installed. It is the core's first worker.
- **The words shown as why an item was found are folded** (lower case, no accents), as they are kept.

## The build

### What is stored

| Property | On | Written by | Is |
|---|---|---|---|
| `search_folded` | Any node of a class with a `Searchable()` field of its own | The write, with the node (as `label_folded`) | The distinct folded words of those fields, one text. Without the label |
| `search_arriving` | An entity | The worker | The distinct folded words that nodes with `Searchable(of=...)` say of it, from documents not deleted, published or not. Kept by an update of the entity |
| `search_public` | An entity, **only where it differs** from `search_arriving` | The worker | The same from published documents alone |

One more text index, `search_text`, on `PGIndexableNode(search_folded, search_arriving)`: one index of two properties
costs a commit what one costs, and the search of it reads both, which is what is wanted here. `label_text` is not
touched: a node with none of these properties pays nothing new, and a search of labels alone is as it was.

A search of a class asks `label_text` as today and, if the class or any class below it has search text (own or
arriving), `search_text` too; an item is found if each word is found in one or the other. For a reader who does not see
what is unpublished, a hit of `search_text` counts for a word only if `search_folded` has it, or `search_public` is
null and `search_arriving` has it, or `search_public` has it (a `CONTAINS` of the folded word, on the hits alone).

### The worker

A kind of pending work, `search_text`, whose mark keeps what an update took away. Marked by a write (create, update,
delete, undelete, a change of publication or review status, a merge and its undoing) of a head of a class whose tree
can hold a node with `Searchable(of=...)`. For each head claimed: the entities of the target classes that its tree
refers to now, or referred to before; for each, every node that says text of it is read (through wrappers; confirmed
or not; whatever its space), the words folded in Python, and the two properties written, several entities to a
transaction. A merged entity's survivor and the one absorbed are worked out again.

One worker at a time, in the API server, and `pangloss search-text worker`. `pangloss search-text rebuild` writes all
of it again (own text and arriving), `status` says what is pending and whether the declarations have changed since
the last rebuild (a digest of them is kept in the database; the server warns at start when it differs).

### Steps

| | Step | Where |
|---|---|---|
| 1 | `Searchable(of=None)`: the marker, its checks at `initialise()`, what the models say (which classes have own text, which say text of which, which heads can hold such a node), the export | `pangloss-models`, no database |
| 2 | `search_folded` written with every node; the index, made by a migration each backend ships; `search_arriving` and `search_public` kept by an update | `pangloss-cypher`, the backends, conformance |
| 3 | The worker: the pending kind, the recompute, merges and publication, rebuild, status, the digest; the task in the server, the commands | `pangloss-cypher`, `pangloss-api`, `pangloss-cli`, conformance |
| 4 | The searches: a list with `q`, autocomplete, search-everything with a type; `foundBy` on an item whose label does not have every word; the query-cost budgets | `pangloss-cypher`, `pangloss-api`, the SDK, conformance |
| 5 | The interface: the words an item was found by, beside its chip, in the list page, the quick search and a field's picker | `pangloss-interface`, e2e |
| 6 | The library's `text`, the demo's models (`Person.aliases`, `Naming`, a `Source` field), the guide, the reference docs, the skill | |

## As built: step 1 (2026-12-08)

The model layer only (`pangloss-models`); nothing is stored or searched yet.

- **The marker** `Searchable(of=None)` in `pangloss_models.markers`, exported from `pangloss_models`. `of` may be
  given by position (`Searchable("named")`). A field may carry `Searchable()` and `Searchable(of=...)` together.
- **The checks at `initialise()`** are `pangloss_models.initialise_models.check_searchable`, run after the checks of
  `Degree()`. Refused, each naming the class and field: a relation, an embedded object, an annotated value (for now),
  a `Computed()` field, anything that is not text (`str`, `str | None`, `list[str]`; a set or tuple of text and
  `list[str] | None` are taken too, as they are stored as a list; a URL, UUID, email address, enum or `Literal[...]`
  is not text); the same marker twice; `of` naming no field (with "did you mean"), a field that is not a relation, or
  a relation that reaches no entity. A generic wrapper whose marked relation is its type variable
  (`IdentificationFromText[T].target`) is checked for each use: a field that uses it so that the relation reaches no
  entity (`IdentificationFromText[Statement]`) is refused, in the name of that field. A fault a parent class has is
  reported of the parent only.
- **An entity may say text of another entity** (`Horse.owner_name`, `Searchable(of="owner")`): nothing in the model
  layer made it harder, so it is allowed. Such an entity class is a holding head of its own.
- **What the models say** is `pangloss_models.search_text`, worked out once and forgotten with the models (`clear()`,
  where `computed.clear()` is called):
  `own_fields(model)`, `words(texts)`, `own_text(model, values)`, `said_of(model)`, `reach(model, relation)` (a
  `Reach`), `says_of()` (a list of `Says(model, fields, relation, targets)`), `target_classes()`,
  `has_search_text(model)`, `holding_heads()`, `digest()`. The entities a relation reaches are found by the walk that
  makes an entity's incoming relations (`entities_reached`, `recursive_get_target_of_wrappers`); for a generic's type
  variable, by the same walk over what each use of the generic gives it. The walk of what a head can hold is new (the
  one there was is `pangloss-reconcile`'s, for stand-ins).
- **Words are kept whole.** Memgraph's text index keeps no word of 40 bytes or more, so a word that long in a field is
  not found there, as in a label. Neo4j's index keeps words to 255 characters (read from its `search_patterns`, not
  tried).
- **A class's `Says` entry is its own.** A generic's use is written as a node of the generic's type and label
  (`IdentificationFromText`), so the generic has one entry, its targets those of every use. A class below a marked
  class (`Nickname(FullNaming)`) has its own entry; its nodes have the labels of the classes above it (not of a
  generic above it), so a query should take a node by its `type`, once.
- **The export**: the field's `markers` has `{"name": "Searchable", "searchable": true, "of": {name, key} | null}`.
  A list field now says its `markers` too, when it has any. A class a search of which reads more than labels has
  `searchText: true` (absent for the others); `models.ts` has both. `searchText` is left out of the migrations'
  snapshot (`migrations.snapshot.CLASS_KEYS`), as `markers` are, so a marker added or taken away is no migration.
- The kitchen-sink models of the tests have `Person.aliases` and `Transfer.item` marked, so the check of the export
  against the TypeScript types covers both keys.

## As built: step 2 (2026-12-08)

Storage only: nothing reads the new index yet, and no worker writes `search_arriving` or `search_public`.

- **The names** are in `pangloss_cypher.search_text`: `SEARCH_FOLDED`, `SEARCH_ARRIVING`, `SEARCH_PUBLIC` (all three
  `STORED`; the last two `KEPT_BY_UPDATE`), and the index (`INDEX_NAME`, `INDEX_PROPERTIES`, `index_entry()`), which
  steps 3 and 4 extend.
- **`search_folded` is written where a node's properties are made for writing**, once for both backends:
  `write_plan.get_node_fields_as_writable_dict` adds it from the instance (`search_text.own_text_of`, which asks
  `pangloss_models.search_text.own_text` of the class's own fields). Every write of model nodes goes through it: a
  create, an update (the head and everything below it), `create_heads` and companions, `checked_create`, an entity a
  write makes (`create_on_reference`), a change of class, the rewrite helpers, and both backends' bulk loads (which write
  with the models). A class with no marked field, or fields with no words, gives no property; an update replaces a
  head's properties (`SET head = ...`) and writes the nodes below anew, so emptied fields leave nothing behind.
- It is not part of a node's computed basis (`computed._NOT_SAID`) nor of a citation's normal form, so adding a marker
  does not make computed values or citations look changed. No statement or round trip is added to a write.
- **No read gives any of the three**: the views, lists and the API's JSON are made from the fields the models declare
  (pydantic leaves out what it has no field for, as it does `label_folded`); checked for `get`, `get_for_edit`,
  `list`, and the API's item, edit and list routes. History records the payloads and views, so it never sees them.
- **An update keeps `search_arriving` and `search_public`** (`build_update_query.KEPT_PROPERTIES`), a change of class
  too (the same query). A merge, unmerge, relink or restore does not rewrite an entity's properties (a restore is an
  update), so nothing else had to change.
- **The index** `search_text` on `PGIndexableNode(search_folded, search_arriving)`: made by `initialise_database` on
  both backends, and by the shipped migrations `pangloss_memgraph` `0010_addindex` and `pangloss_neo4j`
  `0008_addindex`. On Neo4j a full-text index with the analyzer of `label_text` (`standard-folding`). Both backends'
  `structure()` have the entry, so a fresh database and a migrated one agree. An index entry of the kind `text`
  already took several properties on Memgraph; two fixes were needed for a second text index: Neo4j recognised a
  text index by its label alone (so `search_text` was taken for `label_text`, and a remove could drop the wrong one),
  now by its properties too; and Memgraph's `rebuild_text_indexes` (after a bulk load or a restore) made an index
  again of its first property only.
- **Departure from the plan: the migrations do not fill `search_folded` for stored nodes.** A migration sees the
  snapshot of the models, which has no markers (a marker is not data, `CLASS_KEYS`), so it cannot tell which fields
  are marked; and since adding a marker later is no migration either, stored nodes are given their text by step 3's
  `rebuild` in every case. Until then a node written before has none. (Nothing is lost now: no model in the
  repository's packages or the demo has a `Searchable()` field yet.)
- **What a migration does not keep current**: a change that moves or renames a marked field's values (a field
  removed, `LiteralsToEmbedded`, a wrapper made) leaves `search_folded` as it was, for the same reason; the digest
  that step 3 keeps is what tells that the declarations changed.
- **The demo needs `pangloss migrate`** (the new shipped Memgraph migration); its server will not start until then.
  Not done here.
- Tests: `conformance/test_search_text_stored.py` (both backends); the backends' `test_initialise_database.py`,
  `test_migrations_structure_ddl.py` (a text index of two properties beside another), `test_shipped_migrations.py`
  and `test_bulk_load_cli.py` (a load writes it, and the index is made again of both properties).

## As built: step 3 (2026-12-08)

The worker that keeps `search_arriving` and `search_public`, the rebuild, the status and the digest. No search reads
them yet (step 4). The code is `pangloss_cypher.search_text_worker`; the marks are `pangloss_cypher.search_text`.

- **The kind of pending work `search_text`** (`search_text.KIND`) is the core's own: `pending.mark_written` asks
  `search_text.kinds_of(model)` beside the apps' `hooks.pending_work` (`pending.kinds_of`), so it is not lost when a
  test empties the hooks, and it always keeps what an update took away (`pending.keeps`, `keeps_before`). It is
  given to a head of a class of `holding_heads()`, by every write that calls `mark_written`: a create (and
  `create_heads`, `checked_create`), an update (a restore, a change of class), a delete, an undelete, a change of
  review status or of publication (`review.mark_status_changed`), the heads a merge, its undoing or a relink writes
  (`relink.record_updates`). A computed write (`set_computed`, and the heads whose computed edges a delete or merge
  drops) leaves it out: nothing computed says text. A project with no `Searchable(of=...)` has no holding heads, so a
  write marks nothing, reads no old tree, and runs no statement more (`test_query_costs.py` unchanged).
- **The entities themselves** are marked by a merge (in its transaction, and in each batch of a large merge and its
  second pass), its undoing, and a relink (`search_text.mark_said_of(tx, ids)`: of the ids given, the entities of a
  target class; nothing read without targets). A mark of an entity is a mark like any other (`head_id` is the
  entity's id), so it cannot be lost if the server stops.
- **For each head claimed** the entities worked out again are (`entities_of_heads`): those of a target class that a
  node of the tree refers to now (the head and the nodes with its `head_node_id`, each by an index, and the entities
  at the end of their forward, asserted edges: a wrapper is a node of the tree, so what a wrapper leads to is
  included), those the mark kept of before (`pending.before_of`, filtered to entities of a target class), and the
  head itself if it is of a target class (a merge's mark). A delete keeps the edges, so a deleted head's entities
  are found and lose its words.
- **The recompute** (`recompute(tx, ids)`) reads, in one query for a chunk of entities (`saying_query()`), every node
  that says text of each: from the entity by its id, back along forward edges through any chain of wrappers
  (`Dialect.through_wrappers(..., backwards=True)`), each hop by a field in which a wrapper holds what it is made for
  (`named_entities.held_fields()`) and asserted (not computed), to a node whose `type` is a `Says.model` and whose
  edge of `Says.relation` starts the chain (forward, asserted, of a field). It returns the node's marked fields (a map
  projection of all the `Says` fields), and whether its head is deleted or published (`fragments.head_of`,
  `deleted`, `published`). In Python: the pair `(type, relation)` must be a `Says` and the entity's class one of its
  `targets`; a deleted document says nothing; a node reached twice counts once. The words are folded and made
  distinct by `pangloss_models.search_text.words`, and **sorted**, so the same words are always the same text.
  `search_arriving` is null with no words; `search_public` is null where it equals `search_arriving`, and `""` where
  nothing published says anything. Both are written only for the entities whose stored pair differs (one
  `UNWIND ... SET` for the chunk), with plain Cypher: no `PGUpdate`, no version, no history, no write event.
- The Memgraph text of the query (`saying_query()`, with the models of the conformance test; Neo4j's differs only in
  the walk, a quantified path pattern):

  ```
  UNWIND $ids AS vid
  MATCH (v:PGIndexableNode {id: vid})
  MATCH held = (v)<-[* 0.. (w_edge, w_to | NOT coalesce(w_edge.reverse, false) AND (w_to:SemanticSpace OR w_to:Conjunction OR w_to:ReifiedRelation OR w_to:ReifiedRelationDocument))]-(x)
  WHERE all(hop IN relationships(held) WHERE type(hop) IN $held AND NOT coalesce(hop.computed, false))
  MATCH (x)<-[e]-(s:PGIndexableNode)
  WHERE type(e) IN $relations AND s.type IN $models
    AND NOT coalesce(e.reverse, false) AND NOT coalesce(e.derived, false) AND NOT coalesce(e.computed, false)
  OPTIONAL MATCH (s_head:HeadNode {id: s.head_node_id})
  RETURN vid AS id, s.id AS node, s.type AS type, type(e) AS relation, s {.called, .family_name, .first_name, .text} AS said,
         coalesce(coalesce(s_head, s).deleted, false) AS deleted, coalesce(coalesce(s_head, s).published, true) AS published
  ```

  Not measured at size (the scratch container was not started): its cost is that of the entity's incoming edges
  (each tested once in the walk's first hop and once in the last), and of the saying nodes' heads.
- **The worker** (`Worker`, the process's `worker`): claims up to 200 heads (`pending.claim`, its own transaction);
  reads the entities to do; works them out 100 to a transaction, each transaction taking the backend's lock
  `search_text` first (`backend.lock`), the last also completing the claims (`pending.complete`: a head written
  again meanwhile has a new token and stays pending). On any failure the claims are given back (`pending.release`)
  and the error raised; in the server's loop, the batch is halved and tried again after a growing delay (as vectors'
  worker; the loop is theirs, `pangloss_cypher.worker_loop`). While a migration runs it waits instead, said once, no
  failure counted (2026-12-09). A conflict of Memgraph ("Cannot resolve conflicting transactions", a transient error) makes the driver run
  the transaction again, as for every write of the kit. **One worker at a time** on a database: a lease on
  `PGSearchText {key: "worker"}` (`holder`, `until`, 30 s, renewed between batches); a second worker does nothing
  while it is held (`run_once` gives None). Woken at once by a write of a holding head or a target class
  (`hooks.after_write`, `hooks.work_marked`, listened to only while `run` runs), and looking every 10 s besides.
- **In the server**: `pangloss_api.search_text.add_search_text` adds the `BackgroundTask` `search_text` (the storage's
  `operations.search_text_worker`) only when the models say text of some entity (`search_text_said`) and
  `SEARCH_TEXT_WORKER_IN_SERVER` (a core setting, default True) is not False. `pangloss search-text worker [--once]`
  runs it apart.
- **The rebuild** (`rebuild(progress=None, batch=500)`, `pangloss search-text rebuild`): (a) for each class of
  `pangloss_models.search_text.classes_with_own_fields()` (new, public), the ids of its nodes (by its label and
  `type`), then in batches their stored values of the marked fields, `own_text` in Python, and `search_folded`
  written where it differs, and only if it is still what was read (a write of the node meanwhile wrote it from its
  values); then every node with `search_folded` whose class has no own text now has it taken away (one scan of
  `PGIndexableNode`); (b) every entity of a target class is worked out again as the worker does (100 to a
  transaction, under the lock), and `search_arriving`/`search_public` taken away from every node that is not an
  entity of a target class; (c) the digest is stored on `PGSearchText {key: "state", digest, rebuilt_at}` (seconds
  since the epoch). Each batch is its own transaction; it is safe to run twice, and beside a running worker: **it
  does not take the worker's lease** (a departure from the brief's "excludes the worker"): each transaction of
  either that writes the arriving text takes the lock, so the two never read and write an entity at once, and both
  write what the data says. Marks left pending stay for the worker.
- **The digest rule** (`status()`): a rebuild is due when the stored digest is not today's `digest()`. With none
  stored: a project whose models declare no search text needs none (not due, nothing stored); otherwise, if the
  database has nothing to rebuild (no node of a class concerned, that is with own text, saying text or a target, by
  a label lookup each, and no node with any of the three properties) it counts as rebuilt and today's digest is
  stored at once (so a new project is never told a rebuild is due); else it is due. Known gap: models whose markers
  were all removed before any digest was stored, with properties left behind, are not reported (finding them would
  scan every node at every start of every project).
- **The status** (`status()`, `pangloss search-text status`): marks waiting and claimed and the oldest
  (`pending.count`), whether a worker holds the lease, the digests, `rebuilt_at`, `rebuild_due`. **The server logs a
  warning at start** when a rebuild is due (a startup hook, `pangloss_api.search_text`; a failure of the check is
  logged and does not stop the server). It is deliberately not a refusal to start: searches still work, and find
  less than they should until the rebuild has run.
- **Structure**: `PGSearchText` unique by `key` (with its index), in both backends' `initialise_database` and the
  shipped migrations `pangloss_memgraph` `0011_addindex_addconstraint` and `pangloss_neo4j`
  `0009_addindex_addconstraint`. The lock is a `PGLock` (`ensure_lock("search_text")`).
- **Operations**: `pangloss_cypher.operations` has `search_text_status`, `search_text_rebuild`, `search_text_worker`,
  `search_text_run_pending` and `search_text_said`, which the API and the CLI find by name (they know no database).
- **A bulk load** leaves nothing pending: `pangloss search-text rebuild` after one (as for the other workers).
- **Not done**: no admin job (`pangloss-admin` is an app the core does not know: a job `search_text_rebuild` would
  have to be the admin's or a hook's); no measurement at size; the interface and the searches (steps 4, 5).
- **For step 4**: a reader who is not logged in counts a hit of `search_text` for a word if `search_folded` has it, or
  `search_public IS NULL` and `search_arriving` has it, or `search_public` has it (an empty `search_public` has no
  words: nothing published says anything). The index is on `search_folded` and `search_arriving` only, so a word only
  in `search_public` is always also in `search_arriving`, and a hit is always found through the index. The worker's
  text lags the write by the worker's turn (immediately in the server, woken by the write).
- Tests: `conformance/test_search_text_worker.py` (both backends: arriving words, distinct and folded; two
  documents; an update, and naming another, by the kept `before`; delete and undelete; nesting two levels, a reified
  relation, a denied space, a generic wrapper for one target and each of two candidates; a computed edge not
  followed; no version, no update record; unpublished, published, only unpublished (`""`), deleted; merge and
  unmerge; the lease; claims given back on failure; the rebuild of all three and of stale ones, run twice; status
  and the digest rule; a project with no `of=`); `conformance/test_search_text_cli_live.py` (the three commands);
  `pangloss-api/tests/test_search_text_server.py` (the task only when text is said and the setting lets it; the
  warning at start); `pangloss-models/tests/test_search_text.py` (`classes_with_own_fields`).

## As built: step 4 (2026-12-08)

The searches read the new index. Nothing in the interface yet (step 5), no markers on the demo's or the library's
models (step 6).

- **Which searches.** A list with words (`GET /api/NAME?q=`, `Model.list(search_terms=...)`, not deep), autocomplete
  (`GET /api/autocomplete`, `Entity.autocomplete`) and search-everything with a type (`GET /api/search-everything?type=`)
  read `search_text` beside `label_text` when the class, or one of the types asked for, has search text
  (`pangloss_cypher.search_text.searched`, which asks `pangloss_models.search_text.has_search_text`; decided once per
  call, in Python). Otherwise the query is the one it was, **the same text**: checked by comparing the texts the
  committed code and this code make, on both dialects, for every option of a list (used only, by a user), the
  truncation check, autocomplete, search-everything and most used. Unchanged too: search-everything with no type,
  the deep search, the structured search (`POST /api/search`), and a list or autocomplete of classes none of which has
  search text (conformance: `test_search_text_found.py`).
- **The rule.** An item is found if every word typed is in its label (`label_text`) or in its search text
  (`search_text`); one word may be in the label and another in an alias or a name a document gives. A word found in
  both counts once. For a reader who does not see what is unpublished, a hit of `search_text` counts for a word only if
  `coalesce(search_folded, "") CONTAINS word` or `coalesce(search_public, search_arriving, "") CONTAINS word`
  (`search_text.readable`): the folded word, cut as the pattern cuts it. The pattern and its word travel together:
  `Dialect.search_terms(text)` gives `[{pattern, word}]` (`SearchTerm`), and each backend's `search_patterns` is now
  made from it, so the two cannot drift (Memgraph cuts at `LONGEST_WORD` 40, Neo4j at 256). A word typed twice is asked
  once (`search_text.terms`); the old label-only queries still ask it twice, and then find nothing (a fault of before,
  left as it was). Deleted, merged, published, `used_only`, `by` and the review filters apply to a hit as before.
- **Merged entities (autocomplete).** Every hit goes through the same resolution as a label hit, so an absorbed
  entity found by its own `search_folded` (its aliases) gives the survivor, with `mergedLabel` and `foundBy`. Note that
  a merge with no values chosen gives the survivor the absorbed entity's aliases (the lists are joined), so it is
  then found by them as its own. Of the hits of one entity, the one shown is: a label with every word (its own, then a
  merged one's), then its own text, then a merged one's.
- **The query shape.** Each index is asked per word inside one subquery:

  ```
  UNWIND $terms AS term
  CALL (term) {
    CALL text_search.regex_search("label_text", term.pattern, {limit: $limit}) YIELD node, score
    RETURN node, score, 1 AS inLabel
    UNION ALL
    CALL text_search.regex_search("search_text", term.pattern, {limit: $limit}) YIELD node
    WITH node
    WHERE ($see_unpublished OR coalesce(node.search_folded, "") CONTAINS term.word OR coalesce(node.search_public, node.search_arriving, "") CONTAINS term.word)
    RETURN node, 0.0 AS score, 0 AS inLabel
  }
  WITH node AS n, term.word AS word, max(score) AS wordScore, max(inLabel) AS wordInLabel
  WITH n, count(*) AS matchedWords, sum(wordScore) AS totalScore, sum(wordInLabel) AS labelWords
  WHERE matchedWords = size($terms) AND ...
  ```

  (`search_text.hits`; Neo4j's is the same with `db.index.fulltext.queryNodes`). Memgraph 3.14 and Neo4j both take a
  `UNION ALL` of two procedure calls inside `CALL (term) { ... }` after an `UNWIND`, so `Dialect.text_search` is
  unchanged and no dialect method was needed for it. Also tried: one call with the index name a variable
  (`UNWIND` of `{index, pattern, word}` rows made in Python; Memgraph takes a non-literal index name), measured
  below: no faster. `SEARCH_HIT_LIMIT` is given to each call; `truncated` is true if either index had more hits than
  that for some word (`list_query.text_truncation_query`, every hit of the other text counted, read or not).
- **Order.** List: what has every word in its label first, then the rest; within each by the label index's total
  score, then the tie-break. **The other index's scores count not at all** (Memgraph's regular-expression search scores
  every hit 1.0 anyway), so the label matches are in the order they had. Autocomplete: label matches in their order
  (begins with what was typed, score, alphabetical), then what was found by other text, alphabetical.
  Search-everything with a type: the most connected first, as before; no grouping.
- **`found_by`.** The distinct words of the search text the reader reads (`search_text.visible_text`: `search_folded`,
  then `search_arriving`, or for a reader who does not see the unpublished `coalesce(search_public, search_arriving)`)
  that have a typed word in them, in the order of the text (own words first, then the arriving words, sorted), at most
  five (`FOUND_BY_MOST`), made in Python (`search_text.found_by`); only for an item whose label lacks a word. The query
  gives the visible text only, so nothing the reader may not read reaches Python's answer (the list's `n{.*}` still
  carries the raw properties, which pydantic drops, as since step 2). Where it is:
  - a list: a page-level map `found_by: dict[str, list[str]] | None` on `_ListItems` (JSON `foundBy: {id: [words]}`
    beside `results`), null when every item of the page has every word in its label. A map on the page, not a key on
    each view, so a view sent back is untouched by `extra=forbid`. The list's query collects the items and whether
    each has every word side by side, cuts both to the page, and gives `found: [{id, text}]` for the page's items only;
  - autocomplete and search-everything: `found_by: list[str] | None` on `AutocompleteItem` (JSON `foundBy`), beside
    `merged_label`. Their query puts the visible text together for each hit found by text (before the page is cut: a
    string concatenation), and `found_by` is made in Python for the page's items.
  Typed: `_ListItems`, `AutocompleteItem` (so the OpenAPI responses and the SDK's results, which validate the same
  models), and the interface's `Page.foundBy` and `Summary.foundBy` (`api/types.ts`), with a guard
  (`test_models_match_typescript.py`).
- **Costs.** `test_query_costs.py` has a class with search text (`Scholar`) and two more reads: its list with words
  (1 transaction, 2 statements, as without) and its autocomplete (1, 1); both are in the test that the work does not
  grow with the database. The other budgets did not move.

### Measured

Scratch Memgraph 3.14.0, 800,000 nodes of `notes/fulltext-search/load.py` made what the build stores
(`notes/fulltext-search/built.py prepare`: a person's `search_folded` is its aliases' words, 19,964 people;
`search_arriving` the words of its namings and identifications, 93,094 people; `label_text` on `label_folded`,
`search_text` on both; Pangloss's `HeadNode(id)` index added, without which today's query took 455 ms for a rare
word). The whole list query the kit makes (finding, page of 50 and its enrichment), and autocomplete, imported from
the kit, as a reader who does not see the unpublished (the reader rule evaluated). Median of three runs after a first,
milliseconds and how many found:

| Case | List, labels only (today) | List, labels and text (built) | List, one call (tried) | Autocomplete, today | Autocomplete, built |
|---|---|---|---|---|---|
| A surname as in the label (rare) | 29, 6 | 39, 6 | 39, 6 | 29, 6 | 38, 6 |
| A spelling only a naming has (rare) | 29, 0 | 38, 4 | 38, 4 | 28, 0 | 38, 4 |
| The commonest first name | 175, 12,345 | 233, 12,345 | 243, 12,345 | 180, 12,345 | 245, 12,345 |
| Its variant, only in namings | 46, 0 | 104, 7,633 | 110, 7,633 | 42, 0 | 120, 7,633 |
| A label word and a naming-only word | 57, 0 | 78, 1 | 80, 1 | 57, 0 | 80, 1 |
| A variant and the surname of the most named person | 58, 0 | 82, 1 | 80, 1 | 58, 0 | 78, 1 |
| Three letters in very many words (`ber`) | 275, 31,977 | 387, 31,977 | 409, 31,977 | 357, 31,977 | 483, 31,977 |
| Two short pieces (`ka ius`) | 431, 44 | 790, 10,525 | 928, 10,525 | 414, 44 | 874, 10,525 |

Where both find the same, the built search costs 1.3 to 1.4 times today's; where it finds far more (7,633 or 10,525
where today finds 0 or 44) up to 2.3 times, the cost of what it finds. The one-call form was no faster, so the
`UNION ALL` form is kept. Neo4j was not timed at size.

### Differs from the plan, and what is left

- The other index's scores do not count in the order (the plan left it open).
- Autocomplete had no `$see_unpublished` before; its text form takes it (the label form is unchanged).
- The SDK's async storage has no `search_everything` (the sync one has): not added, as before this step.
- Left: the interface (step 5: the words beside the chip, from `foundBy`), the library's and the demo's markers and the
  demo's migration (step 6), and Neo4j at size.

## As built: steps 5 and 6 (2026-12-08)

### Step 5: the interface

- **"found by".** Where a search of a class lists an item whose label lacks a word, the words it was found by follow
  it, small and muted (`text-xs text-slate-500`), on its line, cut short with "…" and whole in a `title`:
  `Charlemagne  found by "karolus"` (several: `found by "karolus", "karl"`). The text is the slot `found_by`
  ("found by {words}", in German and French too); `foundByWords` (core, `schema/globalSearch.ts`) quotes and joins
  the words. The words go after the chip, never in it, and are read after it.
- **The list page**: `ResultButton` has a prop `foundBy`, drawn after the label inside the row's link, the label then
  no longer taking the rest of the line. Each page of the virtual list carries its own map: `withFoundBy(results,
  page.foundBy)` (core) puts each item's words on it as the page is read (the first, and each the list asks for as it
  is scrolled, with `?at=` or not). The row is as tall as any other.
- **The quick search with a type** (`GlobalSearch`): after the `ReferenceChip` of each item; in a form (the citation
  picker), after the label of the row.
- **A relation's search in a form** (`EntityPicker`, autocomplete): after the label of the option. What is picked is
  the entity (`{type, id, label}`): the field's chip has its label alone.
- **Departure from the brief**: it said that `mergedLabel` is shown in the picker already and that "found by" should
  follow it. It is not shown anywhere in the interface (`TODO.md`, part C of duplicate entities: "the autocomplete
  marking (merged: label)"), so there was no treatment to copy: the muted style is the interface's ordinary one for a
  small note (`text-xs text-slate-500`), and the picker's rows are its rows as they were (a type and a label, not a
  `ReferenceChip`: a change of them was not asked for).
- No new control and no toggle. The list's search box says "Search" (not "search labels"), so it is unchanged. Deep
  search gives no `foundBy` and shows nothing. A model whose `view_card` takes the place of `ResultButton` is not given
  the words.
- Tests: Vitest `schema/globalSearch.test.ts` (the words quoted; a page's map put on its items, another page's ids
  not), `ResultButton.test.tsx`, `GlobalSearch.test.tsx` (the quick search, and in a form), `EntityPicker.test.tsx`
  (shown, and the entity picked without them); browser `e2e/test_found_by.py` and `test_dev_mode.py`
  (`test_what_an_item_was_found_by`). Recorded in [interface-features.md](interface-features.md#why-an-item-was-found-).

### Step 6: the models and the docs

- **The library**: `IdentificationFromText.text` and `IdentificationByToolchainFromText.text` are
  `Annotated[str, Searchable(of="target")]` (its stubs made again). Every use in the repository reaches an entity
  (the demo's `Who`, of `WeightedAlternative[Person]`; the conformance tests' and the library's of `Person`;
  `pangloss-reconcile`'s subclasses in its tests; `RECONCILE_SUGGEST_AS`, a class name, used over the stand-ins'
  places, which take entities), so the per-use check of step 1 refuses nothing, and it was not changed. A project
  that uses one of the two over something that reaches no entity (`IdentificationFromText[Statement]`) is now
  refused at `initialise()`, naming its field: none is known.
- **The demo**: `Person.aliases`, `Group.name`, `Source.siglum` and `Source.incipit` are `Searchable()`;
  `Naming.first_name`, `family_name` and `title` are `Searchable(of="named")` (its label template uses all three).
  A row in the table of features at the top of `models.py`; stubs made again (`pangloss make-stubs`, which reads no
  database). **No migration of the demo's**: `pangloss makemigrations --check` in `pangloss-demo/` (it compares the
  models with the migration files, and connects to no database) says "No changes". `check_demo.py` has a row for a
  person found by an alias (Alcuin, "Albinus") and by a naming's name (Einhard, "Einhardus"), not run;
  `reset.sh` runs `pangloss search-text rebuild` last in its step 8, after the reconcile worker.
- **What the user runs on the demo's database** (not done here): `pangloss migrate` (`pangloss_memgraph`
  `0010_addindex` and `0011_addindex_addconstraint`), then `pangloss search-text rebuild`
  ([demo-setup.md](demo-setup.md#a-demo-made-before-2026-12-08-the-search-text)).
- **The e2e project**: `Person.aliases` (`Searchable()`), and a `Factoid` of `Naming`s (`first_name`, `family_name`,
  `Searchable(of="named")`). Its server runs the worker (the default), which `test_found_by.py` waits for through the
  API before it looks at the page: the first test of the worker in a live server.
- **Docs**: the guide [Finding an item by more than its label](../guide/search/search-text.md); `models.md` (the
  marker); `interface-features.md`; `status.md`; `demo-setup.md`; the index; `TODO.md`; the skill.

## As built: what was left (2026-12-08)

The user confirmed every choice under "Decided" and those the steps took (above). Then:

- **A bulk load ends with the search text built.** `pangloss memgraph bulk-load` and `pangloss neo4j bulk-load`
  leave nothing pending for the worker, so each runs the rebuild's work at its end
  (`pangloss_cypher.search_text_worker.after_bulk_load`, the storage's operation `search_text_after_bulk_load`), when
  the models declare any search text (`declares_anything`, the operation `search_text_declared`): own text, arriving
  text, and the digest stored, so no rebuild is due after it. On Memgraph it runs after the database is back in its
  transactional mode (a rebuild takes the lock `search_text`, which analytical mode has no use for, and writes in
  transactions of its own). The command says it: `Search text built: N nodes of their own text, M entities of what
  others say of them (s)`. A failure of it after the records were written is said ("run `pangloss search-text
  rebuild`"), and the command fails. Tests: both backends' `test_bulk_load_cli.py` (a naming's words arrive at the
  person, the digest is stored, `search-text status` says no rebuild is due); `conformance/test_search_text_worker.py`
  (the operation, and nothing done for models with no search text).
- **`pangloss migrate` says when a rebuild is due**, after it has applied migrations: one line, "The search text is
  out of date with the models: run `pangloss search-text rebuild`", from `search_text_status`
  (`store_if_fresh=False`: it writes nothing). It does not run it: a rebuild of a large database is the user's to
  start. Nothing is said where the storage keeps no search text or the models declare none, nor when nothing was
  applied; a failure to tell is said in yellow and does not fail the migrate (`pangloss_cli.migrations.
  search_text_rebuild_due`). Tests: `pangloss-cli/tests/test_migrations_cli.py`.
- **The admin job `search_text_rebuild`** is `pangloss-admin`'s own: `pangloss_admin/admin.py`, found as any
  installed app's `admin.py` is (`pangloss_admin` is in `INSTALLED_APPS` wherever `/admin` is). It reaches the core
  through `storage_of().operations` by name (`search_text_declared`, `search_text_rebuild`), as the API and the CLI
  do, so the admin knows no database. A job kind may now say whether it is offered (`JobKind(offered=...)`, asked at
  each listing and start); this one is offered only where the storage keeps search text and the models declare some,
  and a kind not offered is not listed and cannot be started (422). Its progress is the rebuild's three stages, its
  counts `nodes`, `folded`, `entities`, `arriving`, its words in `pangloss_admin`'s `ui.jsonc`. **No status line** (pending
  marks, rebuild due): the page lists the kinds from `GET /api/admin/jobs`, which the page's feed asks again and
  again, so a status there would be a read of the database at each poll; there is no cheap place for it.
  Tests: `pangloss-admin/tests/test_admin_jobs.py` (found, offered, run against a storage's operations made up for
  the test), `test_admin_api.py` (a kind not offered), `e2e/test_admin.py` (from the button to "finished").
- **The async SDK's `search_everything`** (`pangloss_sdk.databases.api.exposed_functions`), as the sync one's. Test:
  `pangloss-sdk/tests/test_operations.py` (one request, the answer a page; and the two flavours have the same
  functions).
- **A word typed twice** ("ka ka") is one word everywhere: `Dialect.search_terms` (Memgraph's dialect, Neo4j's
  `search_terms_of`) gives each word once, in the order typed, and `search_patterns` is made from it, so the
  label-only queries (the list's plain and deep search, autocomplete, search-everything, `text_truncation_query`)
  no longer compare a count of distinct words with a count of patterns that has one twice. The query texts are
  unchanged; only the parameters lost the repeat. `search_text.terms` is now the dialect's terms as they are.
  Test: `conformance/test_list.py` (`test_a_word_typed_twice_is_one_word_in_every_search_of_labels`).
- **"merged: label".** Where autocomplete found an entity by the label of one merged into it (`mergedLabel`), the
  field's picker (`EntityPicker`) and the quick search (`GlobalSearch`, its rows in a form and its chips) say it as
  "found by" is said: the same small muted span after the label, `merged: Rex Francorum` (the slot `merged_label`, in
  English, German and French), before "found by" when both are there. `Summary.mergedLabel` in `api/types.ts`, guarded
  by `test_models_match_typescript.py`. Tests: Vitest `EntityPicker.test.tsx`, `GlobalSearch.test.tsx`; browser
  `e2e/test_found_by.py` (a merge, then the field's picker).
- **A model's own `view_card` in a list is given `foundBy`** (`ViewCardProps.foundBy`, with `context: "result"`):
  passing it was the smaller change, and keeps the row as the card draws it. The list draws nothing for a card; a
  card that wants the words shows them as `ResultButton` does (`foundByWords`, the slot `found_by`). Test: Vitest
  `CustomCards.test.tsx`. No browser test: the e2e project has no model with a card of its own in a list.

### Measured at size

**The worker's recompute** (`saying_query()`), on the scratch Memgraph 3.14.0 of step 4 (800,000 nodes of
`notes/fulltext-search/load.py`; `built.py prepare`), the query made by the kit from models that say what that world
holds (a `Naming` whose `first_name` and `family_name` say text of `named`, the library's `IdentificationFromText`):
`notes/fulltext-search/recompute.py`. Median of five runs after a first; "with Python" is the state's read, the
saying query and the words worked out, as the worker does them, without the write; the server's time is the sum of
`PROFILE`'s.

| Entities | Saying nodes | The query, wall clock | With Python | The server's time |
|---|---|---|---|---|
| A chunk of 100 ordinary people (the worker's chunk) | 276 | 14.4 ms | 19.9 ms | 0.8 ms |
| The most named person alone | 1,293 | 38.0 ms | 37.5 ms | 3.0 ms |

Under the 50 ms that was taken as the limit for the most named person. Most of the time is the answer's rows coming
over Bolt to Python (and Docker's network), not the walk.

**The searches on Neo4j** 2026.10.1, a scratch database of 200,000 nodes (`notes/fulltext-search/built_neo4j.py`: the
100,000 people copied from the Memgraph above with their `search_folded` and `search_arriving`, `search_public` left
null, and 100,000 factoids; Pangloss's id indexes, `label_text` on `label` and `search_text` on the two, both
`standard-folding`), the kit's queries for Neo4j, as a reader who does not see the unpublished (the reader rule
evaluated). The namings themselves are not there: the searches read only what the worker wrote on the people. Median
of three runs after a first, milliseconds and how many found. The container was removed after.

| Case | List, labels only | List, labels and text (built) | Autocomplete, labels only | Autocomplete, labels and text (built) |
|---|---|---|---|---|
| A surname as in the label (rare) | 23, 6 | 30, 6 | 7, 6 | 22, 6 |
| A spelling only a naming has (rare) | 18, 0 | 25, 4 | 5, 0 | 19, 4 |
| The commonest first name | 39, 12,345 | 48, 12,345 | 54, 12,345 | 71, 12,345 |
| Its variant, only in namings | 19, 0 | 35, 7,633 | 5, 0 | 56, 7,633 |
| A label word and a naming-only word | 20, 0 | 26, 1 | 6, 0 | 26, 1 |
| A variant and the surname of the most named person | 20, 0 | 25, 1 | 5, 0 | 25, 1 |
| Three letters in very many words (`ber`) | 66, 31,977 | 102, 31,977 | 166, 31,977 | 188, 31,977 |
| Two short pieces (`ka ius`) | 26, 44 | 149, 10,525 | 25, 44 | 173, 10,525 |

The list costs 1.2 to 1.6 times its search of labels where both find the same, more where it finds far more (as on
Memgraph). **Autocomplete costs 3 to 5 times its search of labels for a rare word** (19 to 26 ms against 5 to 7 ms):
past the 2 times taken as the mark of something slow, though small in itself (a keystroke's search stays under 30 ms
there). Looked into and mended afterwards (below, "As built: the last of what was left": a property key the database
never had).

## As built: the last of what was left (2026-12-08)

### Neo4j's autocomplete: a property key the database never had

Autocomplete of a class with search text cost 19 to 26 ms on Neo4j where its search of labels cost 5 to 7 (the table
above). `PROFILE` showed nothing wrong with the plan: a few rows and a few dozen database hits for a rare word, the
server's own time 5 ms (`result_available_after` + `result_consumed_after`) against 3 ms for the labels. The rest was
spent before the first answer of the `RUN`: 14.5 ms against 0.9 ms. Forcing a fresh plan each time (a comment with the
time in it) cost 44 ms, so the query was not being planned from scratch, but it was not served from the cache either.
Taking away either use of `search_public` (in the reader's condition, `readable`, or in the text shown, `visible_text`)
made it as fast as the labels; so did a padding of the text of any length, which showed that it was not the size of
the query; and so did **making the key `search_public` exist** (`CALL db.createProperty('search_public')`), with the
query unchanged. The scratch database had no node with that property (as built: it is written only where something
unpublished says text of an entity, so a project with everything published never has one), and Neo4j warned at every
run that the property does not exist. Not the second index call (both calls together, alone, cost 4 ms of the server's
time), not the `UNION ALL` (planned as a plain `Union` under an `Apply`, 12 rows), not the text put together before
the page is cut (6 rows), not `$see_unpublished` with `CONTAINS` (12 database hits).

**Mended without changing the query**: Neo4j's `initialise_database` and its shipped migration `0010` make the property
keys the queries name that may be on no node yet (`pangloss_neo4j.databases.neo4j.initialise_database.PROPERTY_KEYS`:
`label_folded`, `search_folded`, `search_arriving`, `search_public`; `db.createProperty` makes nothing for a key that
exists). Memgraph's query text is unchanged, so its timings are those of step 4 (not timed again). The same world as
above, the keys made, with `label_folded` stored (below), median of three runs after a first, milliseconds and how many
found (`notes/fulltext-search/built_neo4j.py`, which now makes the keys; the container was removed after):

| Case | List, labels only | List, labels and text (built) | Autocomplete, labels only | Autocomplete, labels and text (built) |
|---|---|---|---|---|
| A surname as in the label (rare) | 20, 6 | 24, 6 | 4, 6 | **6**, 6 |
| A spelling only a naming has (rare) | 22, 0 | 22, 4 | 4, 0 | **6**, 4 |
| The commonest first name | 37, 12,345 | 47, 12,345 | 63, 12,345 | 79, 12,345 |
| Its variant, only in namings | 19, 0 | 36, 7,633 | 4, 0 | 60, 7,633 |
| A label word and a naming-only word | 21, 0 | 22, 1 | 5, 0 | **9**, 1 |
| A variant and the surname of the most named person | 21, 0 | 22, 1 | 5, 0 | **8**, 1 |
| Three letters in very many words (`ber`) | 52, 31,977 | 86, 31,977 | 161, 31,977 | 198, 31,977 |
| Two short pieces (`ka ius`) | 25, 44 | 155, 10,525 | 32, 44 | 184, 10,525 |

Autocomplete with search text now costs 1.2 to 1.6 times its search of labels for a rare word (6 to 9 ms against 4 to
5), as the list does. (A small query that names a key that does not exist, `RETURN coalesce(n.never_seen, n.label)`,
was not slower: the cost is in queries whose planning costs, as these do, some 15 to 25 ms.)

### A migration marks the search text stale

`pangloss migrate`, after it has applied migrations (not with `--fake`), tells the storage
(`search_text_after_migrate`, by name; `pangloss_cypher.search_text_worker.after_migrate(changed)`), where `changed`
is whether any change applied is not of indexes or constraints (`pangloss_cli.migrations.STRUCTURE_ONLY`: a change of
data or of models; which ones move a marked field's values is not told apart, so every such one counts). For models
that declare search text: if the database has nothing to rebuild, today's digest is stored (below); otherwise, if
`changed`, `PGSearchText {key: "state"}` is given `stale: true` (made if absent), which a rebuild takes away. Models
that declare none: nothing at all. `status()` then says `rebuild_due` with a `reason`, and `why` its name: `migrated`
("a migration was applied since the last rebuild") while the mark is there, else `changed` ("the declarations of
search text have changed since the last rebuild") when the digest differs, or `never` ("the search text was never
built, and the database has data"). `migrate`'s line says the reason (`The search text is out of date (a migration
was applied since the last rebuild): run pangloss search-text rebuild`), as do the server's warning at start and
`pangloss search-text status`. A failure to tell is said and does not fail the migrate. Tests: conformance
`test_search_text_worker.py` (a change of data marks it, of indexes alone does not, a rebuild clears it; a project with
no markers is left alone), `test_search_text_cli_live.py`, `pangloss-cli/tests/test_migrations_cli.py` (what
`migrate` tells), `pangloss-api/tests/test_search_text_server.py` (the warning says why).

### The digest's gap closed

The first `migrate` of a project that has markers, on a database with nothing to rebuild, stores the state (the same
`after_migrate`; the server's start already stored it, `status(store_if_fresh=True)`); and `status` compares the
stored digest whatever today's models declare (it did: only the CLI's check skipped models that declare none, and now
asks too). The digest of no markers differs from any digest of some. So a removal of every marker after the state was
stored is a rebuild due (`changed`), and the rebuild takes away the text they left. What stays: markers that never had
a state stored, all removed, with text left behind; for a project migrated with this code that cannot arise, as its
first migrate (or its server's first start) stores the state. Test: conformance
`test_a_first_migrate_stores_the_state_so_markers_all_taken_away_are_a_rebuild_due`. (`initialise_database` does not
store it: a project made by `setup-database` has it stored by its server's first start.)

### The state of the search text on `/admin`

A line in the form of the job "Search text: rebuild" ([admin.md](admin.md)): "Up to date" or "Rebuild due" and why,
"Last rebuilt …" or "Never rebuilt", and how many documents wait for the worker. It reads
`GET /api/admin/search-text` (admin only; `search_text_status(store_if_fresh=False)` by name, writes nothing; 404
where the job is not offered) once when the page is drawn and again each time a job of the kind ends, not with the
kinds, which the page's feed polls. Words in `pangloss_admin`'s `ui.jsonc` (English, German, French). Tests:
`pangloss-admin/tests/test_admin_api.py`; browser `e2e/test_admin.py::test_the_search_text_is_rebuilt_from_its_button`
(shown on load; "Up to date" and "Last rebuilt" after the job), dev build `test_dev_mode.py::test_the_admin_page`.

### A project's own card, in a browser

The e2e project now has an interface module of its own (`e2e/roles_interface/`, copied into the app `roles` by
`conftest.py`) with a card, `roles:CodexCard`, for a model `Codex` with `shelfmarks: Annotated[list[str],
Searchable()]`. Its list's rows are drawn by the card, which says the words with core's `foundByWords` and the slot
`found_by`. Test: `e2e/test_found_by.py::test_a_card_of_the_projects_own_draws_in_a_list_what_an_item_was_found_by`.

### `label_folded` on Neo4j

Not part of this plan, done beside it ([neo4j-implementation.md](neo4j-implementation.md), [large-data.md](large-data.md#the-order-of-a-plain-list-2026-12-07)):
Neo4j keeps the folded label too, so a list in the order of the labels ignores accents there, and autocomplete puts
first what begins with what was typed in its folded form, as on Memgraph. The folding is the kit's
(`pangloss_cypher.folded_label`: `with_folded_label`, `refold`, `refold_in_migration`, `rederive`), which both dialects use;
shipped migration `pangloss_neo4j` 0010 fills it for stored nodes. Neo4j's full-text index stays on `label`.

## What is left

- **The demo's database** is not migrated nor rebuilt: the user's to run ([demo-setup.md](demo-setup.md#a-demo-made-before-2026-12-08-the-search-text)).
- Decided, not left: **the words shown are folded** (lower case, no accents), as they are stored: "karolus" for "Karolus".
- "Rebuild due" and its reasons on `/admin` are not tried in a browser (only "Up to date"); the route is tested.
