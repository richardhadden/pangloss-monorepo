"""0010_runpython_runpython

A list in the order of the labels ignores accents, as on Memgraph ("élan" between "eagle" and "ember"): every node with
a label is given `label_folded`, its label folded (`pangloss_models.text.fold`), which the models write from now on
(`pangloss_cypher.folded_label`). The full-text index stays on `label`, which its analyzer folds itself.

And the property keys the queries name that may be on no node yet are made (`create_property_keys`): a query that names
a key the database has never had is planned again at every run.
"""

from pangloss_models.migrations import changes_from_data

dependencies = []

changes = changes_from_data(
    [
        {
            "change": "RunPython",
            "safety": "transforming",
            "function": "pangloss_cypher.folded_label:refold_in_migration",
            "affects": [],
            "note": "the folded label of every node that has a label",
        },
        {
            "change": "RunPython",
            "safety": "safe",
            "function": "pangloss_neo4j.databases.neo4j.initialise_database:create_property_keys",
            "affects": [],
            "note": "the property keys the queries name that may be on no node yet",
        },
    ]
)
