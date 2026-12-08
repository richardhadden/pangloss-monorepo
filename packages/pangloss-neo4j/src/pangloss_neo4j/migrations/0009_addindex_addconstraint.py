"""0009_addindex_addconstraint

What the worker of search text keeps (`pangloss_cypher.search_text_worker`, implementation_docs/search-text.md, "As built:
step 3"): `PGSearchText` nodes, one for the worker's lease (`key: "worker"`) and one for what the last rebuild left
(`key: "state"`: the digest of the declarations and when), unique by their key.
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
                "label": "PGSearchText",
                "properties": ["key"],
            },
        },
        {
            "change": "AddConstraint",
            "safety": "additive",
            "constraint": {
                "kind": "unique",
                "label": "PGSearchText",
                "properties": ["key"],
            },
        },
    ]
)
