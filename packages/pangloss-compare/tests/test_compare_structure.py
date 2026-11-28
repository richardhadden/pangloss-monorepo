"""The structure of comparison's own nodes (`structure.py`) is what its migrations make, so that `makemigrations`
leaves nothing for a project to write (steps 6.6 and the mends of step 9)"""

from pangloss_compare import structure
from pangloss_models.migrations import changes as c
from pangloss_models.migrations.files import graph_of


def test_the_migrations_make_every_index_and_constraint_of_the_structure():
    graph = graph_of(["pangloss_compare"])
    changes = [
        change
        for m in graph.order()
        if m.app == "pangloss_compare"
        for change in m.changes
    ]
    made = [
        change.index
        for change in changes
        if isinstance(change, c.AddIndex) and change.index["label"] == "PGCompareModel"
    ]
    constrained = [
        change.constraint for change in changes if isinstance(change, c.AddConstraint)
    ]
    assert made == structure.INDEXES
    assert constrained == structure.CONSTRAINTS


def test_the_fits_have_a_label_index_for_finding_the_one_in_use():
    assert {
        "kind": "label",
        "label": "PGCompareModel",
        "properties": [],
    } in structure.INDEXES
