"""The indexes and unique keys of comparison's own nodes (not models): read by the database package
(`pangloss_models.indexes.installed_app_structure`), which puts them in the snapshot that migrations are made from, so
that `makemigrations` knows `migrations/0002_models.py` and `migrations/0005_fits_by_label.py` make them (step 6.6).

- `PGCompareModel`: a fit of people's judgements (`fits.py`), one for each fit written, none deleted: unique by its
  `id`, and indexed by it (`pangloss compare learn --use ID`; Memgraph's unique constraints make no index). Finding
  the one in use (`fits.in_use_in`, on every request of the route, of `compare_pairs` and `compare_near`) reads the
  label's nodes, of which there are few: on Neo4j by its lookup index of labels, which every database has; on
  Memgraph only by a label index, without which it reads every node of the database (92-95 ms a request at 2.7
  million nodes, 2026-11-28; about 8 ms with the index). No index of `in_use`, which would save a scan of so few.
"""

INDEXES = [
    {"kind": "label+property", "label": "PGCompareModel", "properties": ["id"]},
    # (a label index: nothing to make on Neo4j, `pangloss_neo4j.databases.neo4j.schema.create_index_statement`)
    {"kind": "label", "label": "PGCompareModel", "properties": []},
]

CONSTRAINTS = [
    {"kind": "unique", "label": "PGCompareModel", "properties": ["id"]},
]
