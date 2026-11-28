"""0004_by_label

Label indexes of the fits and of the examples (`structure.py`): finding the fit in use, on every request of the stored
route, and reading every example to learn from, read every node of a Memgraph database without one (measured on
comparison's same read: 92-95 ms at 2.7 million nodes, about 8 ms with the index). On Neo4j nothing is made (its
lookup index of labels serves). Written by hand (these nodes are not models), as `0002_models`.
"""

from pangloss_models.migrations import changes_from_data

dependencies = [["pangloss_reconcile", "0003_suggested"]]

changes = changes_from_data(
    [
        {
            "change": "AddIndex",
            "safety": "safe",
            "index": {"kind": "label", "label": "PGReconcileModel", "properties": []},
        },
        {
            "change": "AddIndex",
            "safety": "safe",
            "index": {"kind": "label", "label": "PGReconcileExample", "properties": []},
        },
    ]
)
