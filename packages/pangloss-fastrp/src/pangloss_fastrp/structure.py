"""The indexes of the graph part's own nodes (not models): read by the database package
(`pangloss_models.indexes.installed_app_structure`), which puts them in the snapshot that migrations are made from, so
that `makemigrations` knows `migrations/0001_initial.py` makes them.

- `PGJudgedStatements`: what an expectation judged when it was last written (`judged.RECORD`, one for each
  expectation), found by its `expectation` (the id of its head) at each write of an expectation and each change of its
  review status (`judged.mark_judged`). Without the index Memgraph reads every node with the label for it.
"""

INDEXES = [
    {
        "kind": "label+property",
        "label": "PGJudgedStatements",
        "properties": ["expectation"],
    },
]

CONSTRAINTS: list[dict] = []
