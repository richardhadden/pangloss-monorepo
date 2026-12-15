"""An edge model put on, changed on or taken off a relation's edges (`AlterEdgeModel`), in a stored version (no
database): the values of the edges (`edge_properties`) follow what the migration does to the edges, on the relation's
own and on what a wrapper it holds holds (`held`). And the values of edges take part in the changes of an enum's
members and in a codec's `migrate`, as the values of nodes do"""

import pytest
from pangloss_history.upgrade import apply_migrations
from pangloss_models import LiteralCodec, ValueNotMigrated, literals
from pangloss_models.migrations import Migration
from pangloss_models.migrations import changes as c

PERSON_ID = "0194a1b2-0000-7000-8000-000000000001"
FORMAT = "test-edge-code"


def literal(name, type="float", nullable=False, **more):
    return {
        "name": name,
        "kind": "literal",
        "type": {"type": type, **more},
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


COLOUR = {
    "name": "Colour",
    "members": [{"name": "RED", "value": "red"}, {"name": "BLUE", "value": "blue"}],
}


def state(who=None, roles=None):
    """`Note.who` to people (with the edge model `who`, or none) and `Note.roles` through an `InRole` (what it holds
    with the edge model `roles`, or none). `Certainty` (`certainty`), `Likelihood` (`certainty` and `why`, required),
    `Optional` (`note`, may be empty), `Coloured` (`colour`, an enum, and `code`, a type whose codec migrates)"""
    return {
        "version": 1,
        "models": {
            "Note": model(
                "Note",
                "Document",
                relation("who", entity("Person", who)),
                relation("roles", wrapper("InRole", T=[entity("Person", roles)])),
            ),
            "InRole": model(
                "InRole",
                "ReifiedRelation",
                relation("target", {"kind": "typeVar", "name": "T", "edgeModel": None}),
            ),
            "Person": model("Person", "Entity"),
            "Certainty": model("Certainty", "EdgeModel", literal("certainty")),
            "Likelihood": model(
                "Likelihood",
                "EdgeModel",
                literal("certainty"),
                literal("why", "str"),
            ),
            "Optional": model(
                "Optional", "EdgeModel", literal("note", "str", nullable=True)
            ),
            "Coloured": model(
                "Coloured",
                "EdgeModel",
                literal("colour", "enum", enum="Colour"),
                literal("code", "str", nullable=True, format=FORMAT),
            ),
        },
        "enums": {"Colour": COLOUR},
    }


def options_of(state_, field):
    return next(
        f["options"] for f in state_["models"]["Note"]["fields"] if f["name"] == field
    )


def person(**values):
    return {
        "type": "Person",
        "id": PERSON_ID,
        "label": None,
        **({"edge_properties": values} if values else {}),
    }


def note(**fields):
    return {"type": "Note", "id": "1", "label": "n", **fields}


def role(*people):
    return {"type": "InRole", "id": "r", "target": list(people)}


def alter(field, old, new, held=(), defaults=None):
    """The `AlterEdgeModel` the planner gives for `Note.<field>` from the edge models `old` to `new`"""
    after = state(**{field: new[0] if new else None})
    return c.AlterEdgeModel(
        model="Note",
        name=field,
        old=old,
        new=new,
        options=options_of(after, field),
        held=list(held),
        defaults=defaults,
    )


def upgrade(data, *changes, before=None):
    migration = Migration(app="letters", name="0002", changes=tuple(changes))
    return apply_migrations(data, before or state(), [migration])


def problems(result):
    return [
        (p.kind, p.path, p.old_value, p.blocking, p.model, p.field)
        for p in result.problems
    ]


def test_an_edge_model_put_on_a_relation_gives_its_edges_the_defaults_or_none():
    data = note(who=[person(), person()])
    result = upgrade(data, alter("who", [], ["Certainty"], defaults={"certainty": 0.5}))
    assert result.problems == []
    assert [p["edge_properties"] for p in result.data["who"]] == [
        {"certainty": 0.5},
        {"certainty": 0.5},
    ]
    # (and the stored version is not changed)
    assert "edge_properties" not in data["who"][0]

    optional = upgrade(data, alter("who", [], ["Optional"]))
    assert optional.problems == []
    assert optional.data["who"][0]["edge_properties"] == {"note": None}


def test_an_edge_model_put_on_a_relation_without_a_default_for_a_required_field_is_a_problem():
    result = upgrade(note(who=[person()]), alter("who", [], ["Certainty"]))
    assert problems(result) == [
        (
            "missing-required",
            "who[0].edge_properties.certainty",
            None,
            True,
            "Certainty",
            "certainty",
        )
    ]
    assert "Note.who" in result.problems[0].message


def test_an_edge_model_changed_keeps_the_values_of_the_fields_both_have_and_asks_for_the_others():
    data = note(who=[person(certainty=0.9)])
    before = state(who="Certainty")
    result = upgrade(
        data,
        alter("who", ["Certainty"], ["Likelihood"], defaults={"why": "seen"}),
        before=before,
    )
    assert result.problems == []
    assert result.data["who"][0]["edge_properties"] == {"certainty": 0.9, "why": "seen"}

    # (and back: what the edges no longer have is taken off, said and not blocking)
    back = upgrade(
        result.data,
        alter("who", ["Likelihood"], ["Certainty"]),
        before=state(who="Likelihood"),
    )
    assert back.data["who"][0]["edge_properties"] == {"certainty": 0.9}
    assert problems(back) == [
        (
            "removed-field",
            "who[0].edge_properties.why",
            "seen",
            False,
            "Likelihood",
            "why",
        )
    ]


def test_an_edge_model_taken_off_takes_the_values_off_and_says_each():
    data = note(who=[person(certainty=0.9), person(certainty=None)])
    result = upgrade(
        data, alter("who", ["Certainty"], []), before=state(who="Certainty")
    )
    assert result.data["who"] == [person(), person()]
    assert problems(result) == [
        (
            "removed-field",
            "who[0].edge_properties.certainty",
            0.9,
            False,
            "Certainty",
            "certainty",
        )
    ]


def test_an_edge_model_put_on_what_a_wrapper_holds_gives_those_edges_the_defaults():
    data = note(roles=[role(person(), person())], who=[person()])
    result = upgrade(
        data,
        alter(
            "roles",
            [],
            ["Certainty"],
            held=["InRole.target"],
            defaults={"certainty": 0.4},
        ),
    )
    assert result.problems == []
    (upgraded,) = result.data["roles"]
    assert [p["edge_properties"] for p in upgraded["target"]] == [
        {"certainty": 0.4},
        {"certainty": 0.4},
    ]
    # (the edge into the wrapper, and another relation, are as they were)
    assert "edge_properties" not in upgraded
    assert result.data["who"] == [person()]

    missing = upgrade(data, alter("roles", [], ["Certainty"], held=["InRole.target"]))
    assert [(p.kind, p.path) for p in missing.problems] == [
        ("missing-required", "roles[0].target[0].edge_properties.certainty"),
        ("missing-required", "roles[0].target[1].edge_properties.certainty"),
    ]


def test_an_edge_model_taken_off_what_a_wrapper_holds_takes_those_values_off():
    data = note(roles=[role(person(certainty=0.4))])
    result = upgrade(
        data,
        alter("roles", ["Certainty"], [], held=["InRole.target"]),
        before=state(roles="Certainty"),
    )
    assert result.data["roles"] == [role(person())]
    assert [(p.kind, p.path, p.old_value, p.blocking) for p in result.problems] == [
        ("removed-field", "roles[0].target[0].edge_properties.certainty", 0.4, False)
    ]


def test_a_value_the_edges_have_already_is_kept():
    """As the migration does: a wrap or unwrap that brought the values leaves nothing to give"""
    data = note(who=[person(certainty=0.7)])
    result = upgrade(data, alter("who", [], ["Certainty"], defaults={"certainty": 0.5}))
    assert result.data["who"][0]["edge_properties"] == {"certainty": 0.7}


def test_a_version_with_nothing_of_the_relation_is_not_a_problem():
    result = upgrade(
        {"type": "Person", "id": PERSON_ID, "label": "Ann"},
        alter("who", [], ["Certainty"]),
    )
    assert result.problems == []


# --- enums and codecs on the values of edges ---------------------------------------------------------------------


def coloured(*values):
    return note(who=[person(**v) for v in values])


def test_the_value_of_a_member_changes_on_the_edges():
    result = upgrade(
        coloured({"colour": "red"}, {"colour": "blue"}),
        c.AlterEnumMemberValue(enum="Colour", member="RED", old="red", new="crimson"),
        before=state(who="Coloured"),
    )
    assert result.problems == []
    assert [p["edge_properties"]["colour"] for p in result.data["who"]] == [
        "crimson",
        "blue",
    ]


def test_a_removed_member_is_replaced_or_said_on_the_edges():
    data = coloured({"colour": "red"})
    replaced = upgrade(
        data,
        c.RemoveEnumMember(enum="Colour", member="RED", replacement="BLUE"),
        before=state(who="Coloured"),
    )
    assert replaced.data["who"][0]["edge_properties"]["colour"] == "blue"

    said = upgrade(
        data,
        c.RemoveEnumMember(enum="Colour", member="RED"),
        before=state(who="Coloured"),
    )
    assert [(p.kind, p.path, p.old_value) for p in said.problems] == [
        ("type-changed", "who[0].edge_properties.colour", "red")
    ]


def migrate(value, change, before):
    """(a codec of the test's own: a value names a model, renamed with it; one it names that goes is wrong)"""
    if isinstance(change, c.RenameModel) and value == change.old:
        return change.new
    if isinstance(change, c.DeleteModel) and value == change.model:
        raise ValueNotMigrated(f"{value} is gone", value, None, "code")
    return value


@pytest.fixture
def codec():
    made = LiteralCodec((), "str", FORMAT, search_kind=None, migrate=migrate)
    literals.register_codec(made)
    yield made
    literals._registered.remove(made)


def test_a_codec_brings_the_values_of_edges_through_a_change(codec):
    data = coloured({"colour": "red", "code": "Person"})
    renamed = upgrade(
        data, c.RenameModel(old="Person", new="Human"), before=state(who="Coloured")
    )
    assert renamed.data["who"][0]["edge_properties"]["code"] == "Human"

    gone = upgrade(
        data,
        c.DeleteModel(model="Person", model_kind="Entity"),
        before=state(who="Coloured"),
    )
    assert ("code", "who[0].edge_properties.code", "Coloured", "code") in [
        (p.kind, p.path, p.model, p.field) for p in gone.problems
    ]
