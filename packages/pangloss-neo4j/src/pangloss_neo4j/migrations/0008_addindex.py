"""0008_addindex

The text a search of a class reads beside labels (`pangloss_cypher.search_text`, implementation_docs/search-text.md): a
text index `search_text` on `search_folded` (the words of a node's fields marked `Searchable()`, written with the node)
and `search_arriving` (what other nodes say of an entity). Stored nodes are not given `search_folded` here: which fields
are marked is not in the snapshot a migration sees (a marker is not data), so a marker added later is no migration
either; what is stored is written again by
`pangloss search-text rebuild` (step 3 of the plan).
"""

from pangloss_models.migrations import changes_from_data

dependencies = []

changes = changes_from_data(
    [
        {
            "change": "AddIndex",
            "safety": "safe",
            "index": {
                "kind": "text",
                "label": "PGIndexableNode",
                "properties": ["search_folded", "search_arriving"],
                "name": "search_text",
            },
        }
    ]
)
