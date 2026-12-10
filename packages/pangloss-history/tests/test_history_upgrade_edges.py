"""The values of edges in a stored version (`edge_properties`), upgraded by the changes to the fields of their edge
model (no database): found by the option of the relation that holds each, through wrappers, in references to entities
and in nested documents"""

from pangloss_history.upgrade import Upgrader, apply_migrations
from pangloss_models.migrations import Migration
from pangloss_models.migrations import changes as c

PERSON_ID = "0194a1b2-0000-7000-8000-000000000001"


def literal(name, type="float", nullable=False):
    return {
        "name": name,
        "kind": "literal",
        "type": {"type": type},
        "nullable": nullable,
        "required": True,
    }


def relation(name, *options, many=True):
    return {
        "name": name,
        "kind": "relation",
        "many": many,
        "nullable": False,
        "required": True,
        "options": list(options),
    }


def entity(type, edge_model=None):
    return {"kind": "entity", "type": type, "edgeModel": edge_model}


def document(type, edge_model=None):
    return {"kind": "document", "type": type, "edgeModel": edge_model}


def wrapper(type, edge_model=None, **params):
    return {
        "kind": "reifiedRelation",
        "type": type,
        "edgeModel": edge_model,
        "params": {
            name: {"typeVar": name, "options": list(options)}
            for name, options in params.items()
        },
    }


def model(name, kind, *fields, labels=None):
    return {
        "name": name,
        "kind": kind,
        "labels": labels or [name, kind],
        "fields": list(fields),
    }


def state():
    return {
        "version": 1,
        "models": {
            "Note": model(
                "Note",
                "Document",
                relation("who", entity("Person", "Certainty")),
                relation("plain", entity("Person")),
                relation("sure", entity("Person", "Sure")),
                # (the values of the edge to what the wrapper holds: from the use)
                relation("roles", wrapper("InRole", T=[entity("Person", "Certainty")])),
                # (the values of the edge into the wrapper)
                relation(
                    "wrapped", wrapper("InRole", "Certainty", T=[entity("Person")])
                ),
                # (the values of the edge to what the wrapper holds: from the wrapper)
                relation("held", wrapper("Holder", T=[entity("Person")])),
                relation("parts", document("Part")),
            ),
            "Part": model(
                "Part", "Document", relation("by", entity("Person", "Certainty"))
            ),
            "InRole": model(
                "InRole",
                "ReifiedRelation",
                relation("target", {"kind": "typeVar", "name": "T", "edgeModel": None}),
            ),
            "Holder": model(
                "Holder",
                "ReifiedRelation",
                relation(
                    "target", {"kind": "typeVar", "name": "T", "edgeModel": "Certainty"}
                ),
            ),
            "Person": model("Person", "Entity"),
            "Author": model("Author", "Entity", labels=["Author", "Person", "Entity"]),
            "Certainty": model("Certainty", "EdgeModel", literal("certainty")),
            "Sure": model(
                "Sure",
                "EdgeModel",
                literal("certainty"),
                literal("why", "str"),
                labels=["Sure", "Certainty", "EdgeModel"],
            ),
        },
        "enums": {},
    }


def person(type="Person", **values):
    return {
        "type": type,
        "id": PERSON_ID,
        "label": None,
        **({"edge_properties": values} if values else {}),
    }


def note(**fields):
    return {"type": "Note", "id": "1", "label": "n", **fields}


EVERY_PLACE = note(
    who=[person(certainty=0.5), person("Author", certainty=0.6)],
    plain=[person()],
    sure=[person(certainty=0.9, why="seen")],
    roles=[{"type": "InRole", "target": [person(certainty=0.4)]}],
    wrapped=[
        {
            "type": "InRole",
            "target": [person()],
            "edge_properties": {"certainty": 0.3},
        }
    ],
    held=[{"type": "Holder", "target": [person(certainty=0.2)]}],
    parts=[{"type": "Part", "label": "p", "by": [person(certainty=0.1)]}],
)


def upgrade(data, *changes):
    migration = Migration(app="letters", name="0002", changes=tuple(changes))
    return apply_migrations(data, state(), [migration])


def test_each_value_of_an_edge_is_found_with_the_edge_model_its_relation_declares():
    found = Upgrader(EVERY_PLACE, state()).edge_values()
    assert sorted(
        (path, model, values["certainty"]) for path, model, values in found
    ) == [
        ("held[0].target[0].edge_properties", "Certainty", 0.2),
        ("parts[0].by[0].edge_properties", "Certainty", 0.1),
        ("roles[0].target[0].edge_properties", "Certainty", 0.4),
        ("sure[0].edge_properties", "Sure", 0.9),
        ("who[0].edge_properties", "Certainty", 0.5),
        # (a value of a class below the option's: the option of its parent)
        ("who[1].edge_properties", "Certainty", 0.6),
        ("wrapped[0].edge_properties", "Certainty", 0.3),
    ]


def test_a_field_renamed_in_an_edge_model_is_renamed_in_every_value_of_its_edges():
    result = upgrade(
        EVERY_PLACE, c.RenameField(model="Certainty", old="certainty", new="level")
    )
    data = result.data
    assert result.problems == []
    assert data["who"][0]["edge_properties"] == {"level": 0.5}
    assert data["who"][1]["edge_properties"] == {"level": 0.6}
    assert data["roles"][0]["target"][0]["edge_properties"] == {"level": 0.4}
    assert data["wrapped"][0]["edge_properties"] == {"level": 0.3}
    assert data["held"][0]["target"][0]["edge_properties"] == {"level": 0.2}
    assert data["parts"][0]["by"][0]["edge_properties"] == {"level": 0.1}
    # (an edge of the edge model below it is its own: its change is another)
    assert data["sure"][0]["edge_properties"] == {"certainty": 0.9, "why": "seen"}
    # (and the stored version is not changed)
    assert EVERY_PLACE["who"][0]["edge_properties"] == {"certainty": 0.5}


def test_a_field_added_to_an_edge_model_takes_the_default_or_none_or_blocks():
    added = c.AddField(
        model="Certainty",
        name="source",
        field_kind="literal",
        needs_value=True,
        definition=literal("source", "str"),
        default="unknown",
    )
    data = note(who=[person(certainty=0.5)], plain=[person()])
    result = upgrade(data, added)
    assert result.problems == []
    assert result.data["who"][0]["edge_properties"] == {
        "certainty": 0.5,
        "source": "unknown",
    }
    # (a relation without the edge model has no values to give it)
    assert "edge_properties" not in result.data["plain"][0]

    optional = c.AddField(
        model="Certainty",
        name="note",
        field_kind="literal",
        needs_value=False,
        definition=literal("note", "str", nullable=True),
    )
    assert upgrade(data, optional).data["who"][0]["edge_properties"] == {
        "certainty": 0.5,
        "note": None,
    }

    required = c.AddField(
        model="Certainty",
        name="source",
        field_kind="literal",
        needs_value=True,
        definition=literal("source", "str"),
    )
    result = upgrade(data, required)
    assert [
        (p.kind, p.path, p.blocking, p.model, p.field) for p in result.problems
    ] == [
        (
            "missing-required",
            "who[0].edge_properties.source",
            True,
            "Certainty",
            "source",
        )
    ]


def test_a_field_removed_from_an_edge_model_is_taken_from_its_values_and_said_without_blocking():
    result = upgrade(
        EVERY_PLACE,
        c.RemoveField(model="Certainty", name="certainty", field_kind="literal"),
    )
    assert result.data["roles"][0]["target"][0]["edge_properties"] == {}
    assert result.data["sure"][0]["edge_properties"]["certainty"] == 0.9
    problems = {(p.path, p.old_value, p.blocking) for p in result.problems}
    assert ("roles[0].target[0].edge_properties.certainty", 0.4, False) in problems
    assert len(problems) == 6
    assert {p.kind for p in result.problems} == {"removed-field"}


def test_a_field_of_an_edge_model_converted_or_made_required_acts_on_the_values():
    converted = upgrade(
        note(who=[person(certainty="0.5"), person(certainty="high")]),
        c.AlterLiteralType(
            model="Certainty",
            name="certainty",
            old={"type": "str"},
            new={"type": "float"},
        ),
    )
    assert converted.data["who"][0]["edge_properties"] == {"certainty": 0.5}
    assert [(p.kind, p.path, p.old_value) for p in converted.problems] == [
        ("type-changed", "who[1].edge_properties.certainty", "high")
    ]

    empty = note(who=[person(certainty=None)])
    required = c.AlterNullability(model="Certainty", name="certainty", nullable=False)
    assert [(p.kind, p.path) for p in upgrade(empty, required).problems] == [
        ("missing-required", "who[0].edge_properties.certainty")
    ]
    given = c.AlterNullability(
        model="Certainty", name="certainty", nullable=False, default=0.0
    )
    assert upgrade(empty, given).data["who"][0]["edge_properties"] == {"certainty": 0.0}


def test_the_change_of_a_subclass_edge_model_reaches_only_its_own_edges():
    result = upgrade(EVERY_PLACE, c.RenameField(model="Sure", old="why", new="reason"))
    assert result.data["sure"][0]["edge_properties"] == {
        "certainty": 0.9,
        "reason": "seen",
    }
    assert result.data["who"][0]["edge_properties"] == {"certainty": 0.5}
