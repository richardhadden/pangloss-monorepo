"""The indexes and unique keys of reconciliation's own nodes (not models): read by the database package
(`pangloss_models.indexes.installed_app_structure`), which puts them in the snapshot that migrations are made from, so
that `makemigrations` knows `migrations/0001_initial.py` makes them (`decisions.py`; step 11.4 of
implementation_docs/similarity-build-plan.md).

- `PGReconcileShown`: what the stored route offered, one for each stand-in and user (unique on both: the `MERGE` of a
  second request finds the first's); found by its stand-in when it is resolved (the index of `stand_in`);
- `PGReconcileExample`: what was offered and what was chosen of it, one for each stand-in (unique). Indexed by
  `stand_in` too, for the `MERGE` that replaces an earlier one: Memgraph's unique constraints make no index. Reading
  them all is a read of the label's nodes: on Memgraph by a label index (`migrations/0004_by_label.py`), without
  which it reads every node of the database; on Neo4j by its lookup index of labels. **The key `stand_in` is not always
  a stand-in's id**: an example made of a person's confirmation of one of the worker's suggestions (`via:
  "suggestion"`, `decisions.confirmed`, step 10.5f) is kept by **the suggestion's id** (a suggestion has a new id,
  not its stand-in's), which is the id of the confirmed identification's node; the sweep's rules tell the two apart by
  `via`;
- `PGReconcileModel`: a fit of the decisions (`fits.py`, step 11.5), one for each fit written, none deleted: unique
  by its `id`, and indexed by it (`pangloss reconcile learn --use ID`). Finding the one in use reads the label's nodes
  (a fit is written by hand, now and then: few of them), on every request of the stored route since step 11.6
  (`fits.in_use()`): on Memgraph by a label index (`0004_by_label`; without one every node of the database is read,
  measured on comparison's same read, 92-95 ms at 2.7 million nodes), on Neo4j by its lookup index of labels. No
  index of `in_use`, which would save a scan of so few.

- `PGReconcileSuggested`: what the worker saw when it wrote a suggestion (`suggesting.py`, step 10.5d), one for each
  suggestion, by its id (unique, and indexed: the listener of a confirmation finds it by the suggestion's id, 10.5f);
- `PGReconcileTried`: a stand-in the worker left, with the digest of what it was decided by, one for each stand-in
  (unique, and indexed: the worker asks for those of a head's stand-ins on each head it claims).

`migrations/0002_models.py` makes those of `PGReconcileModel`, `migrations/0003_suggested.py` those of the last two.
"""

INDEXES = [
    {"kind": "label+property", "label": "PGReconcileShown", "properties": ["stand_in"]},
    {
        "kind": "label+property",
        "label": "PGReconcileExample",
        "properties": ["stand_in"],
    },
    {"kind": "label+property", "label": "PGReconcileModel", "properties": ["id"]},
    {"kind": "label+property", "label": "PGReconcileSuggested", "properties": ["id"]},
    {"kind": "label+property", "label": "PGReconcileTried", "properties": ["stand_in"]},
    # (label indexes: nothing to make on Neo4j)
    {"kind": "label", "label": "PGReconcileModel", "properties": []},
    {"kind": "label", "label": "PGReconcileExample", "properties": []},
]

CONSTRAINTS = [
    {
        "kind": "unique",
        "label": "PGReconcileShown",
        "properties": ["stand_in", "user"],
    },
    {"kind": "unique", "label": "PGReconcileExample", "properties": ["stand_in"]},
    {"kind": "unique", "label": "PGReconcileModel", "properties": ["id"]},
    {"kind": "unique", "label": "PGReconcileSuggested", "properties": ["id"]},
    {"kind": "unique", "label": "PGReconcileTried", "properties": ["stand_in"]},
]
