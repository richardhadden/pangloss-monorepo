# Benchmarks (kept for reference, not maintained)

The scripts here measured Pangloss at size: bulk loading (`bulk_load.py`), Memgraph against Neo4j (`compare_api.py`,
`compare_backends.py`), structured search (`search_benchmark.py`), matches criteria (`criteria_benchmark.py`,
`criteria_anchor_benchmark.py`, `head_condition_benchmark.py`, `edge_visible_benchmark.py`) and derived relations
(`derived_documents_benchmark.py`, `shortcut_edges_benchmark.py`). Their numbers are in `implementation_docs/`
(`large-data.md`, `backend-comparison.md`, `backend-profiling.md`, `structured-search.md`, `matches-criteria.md`,
`derived.md`).

They were written against the demo's **old models** (before the rebuild of 2026-12-03), and are kept so that the
measurements can be read alongside the code that made them. They are not maintained: most will not run against the
current `demo_app/models.py` without changes. Never run one against the demo's own database (`:7688`) or the tests'
(`:7687`): they were run from a copy of the demo pointed at a scratch Memgraph.
