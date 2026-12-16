"""0001_initial

The index of what an expectation judged when it was last written (`PGJudgedStatements(expectation)`, `structure.py`):
found by its expectation at each write of one (`judged.mark_judged`), which without it reads every node with the
label (implementation_docs/fastrp.md, "Weighted joins: a person's judgement"); and its unique key, so that two writes
at once leave one (added 2026-12-16 in this migration, which no database had applied). Written by hand (these nodes
are not models).
"""

from pangloss_models.migrations import changes_from_data

dependencies = []

changes = changes_from_data(
    [
        {
            "change": "AddIndex",
            "safety": "safe",
            "index": {
                "kind": "label+property",
                "label": "PGJudgedStatements",
                "properties": ["expectation"],
            },
        },
        {
            "change": "AddConstraint",
            "safety": "additive",
            "constraint": {
                "kind": "unique",
                "label": "PGJudgedStatements",
                "properties": ["expectation"],
            },
        },
    ]
)
