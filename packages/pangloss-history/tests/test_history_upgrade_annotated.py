"""The upgrade of a stored version through changes to an annotated value's class, `AlterAnnotatedValue` and an
`AlterEmbedded` that stops allowing a class (no database)"""

from pangloss_history.upgrade import apply_migrations
from pangloss_models.migrations import Migration
from pangloss_models.migrations import changes as c


def literal(name, type="str", nullable=False):
    return {
        "name": name,
        "kind": "literal",
        "type": {"type": type},
        "nullable": nullable,
        "required": True,
    }


def annotated_class(name, *fields, value="str"):
    return {
        "name": name,
        "kind": "AnnotatedValue",
        "labels": [name],
        "fields": [literal("value", value), *fields],
    }


def holder(model="Sure"):
    return {
        "name": "Person",
        "kind": "Entity",
        "labels": ["Person", "Entity"],
        "fields": [
            {"name": "name", "kind": "annotatedValue", "model": model},
            {"name": "names", "kind": "annotatedValue", "model": model, "many": True},
        ],
    }


def state(*models):
    return {"version": 1, "models": {m["name"]: m for m in models}, "enums": {}}


def migration(*changes):
    return Migration(app="letters", name="0002", changes=tuple(changes))


SURE = annotated_class("Sure", literal("certainty", "int"))
VERSION = {
    "type": "Person",
    "id": "1",
    "label": "Ann",
    "name": {"value": "Ann", "certainty": 3},
    "names": [{"value": "Annie", "certainty": 1}, {"value": "An", "certainty": 2}],
}


def test_a_field_added_renamed_and_removed_on_the_class_changes_each_value_held():
    result = apply_migrations(
        VERSION,
        state(SURE, holder()),
        [
            migration(
                c.AddField(
                    model="Sure",
                    name="by",
                    field_kind="literal",
                    needs_value=True,
                    definition=literal("by"),
                    default="me",
                ),
                c.RenameField(model="Sure", old="certainty", new="sureness"),
                c.RemoveField(model="Sure", name="by", field_kind="literal"),
            )
        ],
    )
    assert result.data["name"] == {"value": "Ann", "sureness": 3}
    assert result.data["names"] == [
        {"value": "Annie", "sureness": 1},
        {"value": "An", "sureness": 2},
    ]


def test_another_class_keeps_the_shared_fields_drops_the_rest_and_takes_the_defaults():
    other = annotated_class(
        "Sourced", literal("source"), literal("note", nullable=True)
    )
    result = apply_migrations(
        VERSION,
        state(SURE, other, holder()),
        [
            migration(
                c.AlterAnnotatedValue(
                    model="Person",
                    name="names",
                    old_model="Sure",
                    new_model="Sourced",
                    old_value_type={"type": "str"},
                    new_value_type={"type": "str"},
                    defaults={"source": "unknown"},
                )
            )
        ],
    )
    assert result.data["name"] == VERSION["name"]
    assert result.data["names"][0] == {
        "value": "Annie",
        "source": "unknown",
        "note": None,
    }
    # (a field the new class has not is in history, said and not blocking)
    assert {(p.kind, p.path, p.blocking) for p in result.problems} == {
        ("removed-field", "names[0].certainty", False),
        ("removed-field", "names[1].certainty", False),
    }


def test_a_required_field_with_no_default_and_a_value_that_does_not_convert_are_problems():
    other = annotated_class("Counted", literal("source"), value="int")
    version = {**VERSION, "name": {"value": "12", "certainty": 3}}
    change = c.AlterAnnotatedValue(
        model="Person",
        name="name",
        old_model="Sure",
        new_model="Counted",
        old_value_type={"type": "str"},
        new_value_type={"type": "int"},
    )
    result = apply_migrations(
        version, state(SURE, other, holder()), [migration(change)]
    )
    assert result.data["name"]["value"] == 12
    assert ("missing-required", "name.source") in {
        (p.kind, p.path) for p in result.problems
    }

    version = {**VERSION, "name": {"value": "Ann", "certainty": 3}}
    result = apply_migrations(
        version, state(SURE, other, holder()), [migration(change)]
    )
    assert ("type-changed", "name.value") in {(p.kind, p.path) for p in result.problems}
    defaulted = c.AlterAnnotatedValue(
        **{
            **change.__dict__,
            "on_failure": "default",
            "default": 0,
            "defaults": {"source": "x"},
        }
    )
    result = apply_migrations(
        version, state(SURE, other, holder()), [migration(defaulted)]
    )
    assert result.data["name"] == {"value": 0, "source": "x"}
    assert [p.kind for p in result.problems if p.blocking] == []


def embedded(name):
    return {
        "name": name,
        "kind": "Embedded",
        "labels": [name, "Embedded"],
        "fields": [],
    }


EVENT = {
    "name": "Event",
    "kind": "Document",
    "labels": ["Event", "Document"],
    "fields": [
        {"name": "date", "kind": "embedded", "types": ["ExactDate", "UnknownDate"]},
    ],
}
NARROWED = c.AlterEmbedded(
    model="Event",
    name="date",
    old_model=None,
    new_model=None,
    removed_types=["UnknownDate"],
    types=["ExactDate"],
)


def test_an_embedded_object_of_a_class_no_longer_allowed_is_a_problem_or_removed():
    models = state(EVENT, embedded("ExactDate"), embedded("UnknownDate"))
    unknown = {"type": "Event", "id": "1", "date": {"type": "UnknownDate", "id": "2"}}
    exact = {"type": "Event", "id": "1", "date": {"type": "ExactDate", "id": "2"}}

    result = apply_migrations(unknown, models, [migration(NARROWED)])
    assert [(p.kind, p.path, p.blocking) for p in result.problems] == [
        ("reference-not-allowed", "date", True)
    ]

    removing = c.AlterEmbedded(**{**NARROWED.__dict__, "on_narrowing": "remove"})
    result = apply_migrations(unknown, models, [migration(removing)])
    assert result.data["date"] is None
    assert [(p.kind, p.blocking) for p in result.problems] == [("removed-field", False)]

    result = apply_migrations(exact, models, [migration(NARROWED)])
    assert result.data == exact and result.problems == []
