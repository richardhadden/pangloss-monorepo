"""0006_addindex_createmodel_expectation

Made by `pangloss makemigrations`; the answers a change needs may be filled in here.
"""

from pangloss_models.migrations import changes_from_data

dependencies = []
schema_hash = "ccbaffcd908df6927a1da5c96b09bbb2dc3c1af118beeeadef75fa35cb61ea48"

changes = changes_from_data(
    [
        {
            "change": "AddIndex",
            "safety": "safe",
            "index": {"kind": "label", "label": "Expectation", "properties": []},
        },
        {
            "change": "CreateModel",
            "safety": "safe",
            "model": "Expectation",
            "model_kind": "Document",
            "definition": {
                "name": "Expectation",
                "kind": "Document",
                "abstract": True,
                "parent": None,
                "typeParameters": [],
                "createWithId": False,
                "acceptUrlAsId": False,
                "requireLabel": True,
                "useInSemanticSpaceLabel": True,
                "fields": [
                    {
                        "name": "computed_grounds",
                        "key": "computedGrounds",
                        "nullable": False,
                        "kind": "list",
                        "item": {"type": "str"},
                        "storage": {"kind": "property"},
                    },
                    {
                        "name": "computed_how_expected",
                        "key": "computedHowExpected",
                        "nullable": True,
                        "kind": "literal",
                        "type": {
                            "type": "literal",
                            "values": [
                                "impossible",
                                "unlikely",
                                "possible",
                                "likely",
                                "expected",
                            ],
                        },
                        "storage": {"kind": "property"},
                    },
                    {
                        "name": "how_defeated",
                        "key": "howDefeated",
                        "nullable": False,
                        "kind": "literal",
                        "type": {
                            "type": "literal",
                            "values": ["ground_failed", "exception", "not_said"],
                        },
                        "storage": {"kind": "property"},
                    },
                    {
                        "name": "how_expected",
                        "key": "howExpected",
                        "nullable": False,
                        "kind": "literal",
                        "type": {
                            "type": "literal",
                            "values": [
                                "impossible",
                                "unlikely",
                                "possible",
                                "likely",
                                "expected",
                            ],
                        },
                        "storage": {"kind": "property"},
                    },
                    {
                        "name": "note",
                        "key": "note",
                        "nullable": False,
                        "kind": "literal",
                        "type": {"type": "str"},
                        "storage": {"kind": "property"},
                    },
                ],
                "labels": ["Document", "Expectation"],
            },
        },
    ]
)
