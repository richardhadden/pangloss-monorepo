"""0005_fits_by_label

A label index of the fits (`structure.py`): finding the fit in use, on every request of the route, read every node of
a Memgraph database without one (92-95 ms at 2.7 million nodes; about 8 ms with it). On Neo4j nothing is made (its
lookup index of labels serves). Written by hand (these nodes are not models), as `0002_models`.
"""

from pangloss_models.migrations import changes_from_data

dependencies = [["pangloss_compare", "0004_verdicts"]]

changes = changes_from_data(
    [
        {
            "change": "AddIndex",
            "safety": "safe",
            "index": {"kind": "label", "label": "PGCompareModel", "properties": []},
        },
    ]
)
