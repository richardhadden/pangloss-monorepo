"""The indexes and unique keys of the graph part's own nodes (not models): read by the database package
(`pangloss_models.indexes.installed_app_structure`), which puts them in the snapshot that migrations are made from, so
that `makemigrations` knows `migrations/0001_initial.py` makes them.

- `PGJudgedStatements`: what an expectation judged when it was last written (`judged.RECORD`, one for each
  expectation), found by its `expectation` (the id of its head) at each write of an expectation and each change of its
  review status (`judged.mark_judged`). Without the index Memgraph reads every node with the label for it. Unique by
  `expectation` (decided 2026-12-16), as reconciliation's like nodes are, so that two writes at once cannot make two
  (`MERGE` alone does not stop that): on Neo4j the second waits and finds the first's; on Memgraph one of them is
  refused at its commit. The index stays beside it: Memgraph's unique constraints make no index (on Neo4j the
  constraint's own index takes its place, `MigrationDialect.add_constraint`).
"""

INDEXES = [
    {
        "kind": "label+property",
        "label": "PGJudgedStatements",
        "properties": ["expectation"],
    },
]

CONSTRAINTS = [
    {"kind": "unique", "label": "PGJudgedStatements", "properties": ["expectation"]},
]
