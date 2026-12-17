"""Every key the export puts in a snapshot is either compared by the diff or declared not data (`snapshot.KEYS`).

A key that is in the data view but that `diff` does not compare is a fault that nothing else finds: `makemigrations`
finds no change of it, and the start-up check says the models are not what the migrations come to (it was so for
`writtenByPeople`, after a class was added to `hooks.not_written_by_people`). So:

- every key of every place of the snapshots of worlds with every feature on is in `KEYS` (a new key of the export fails
  here until it is classified);
- for every key `KEYS` says is data, a change of it alone (made as the models would make it) is found by `diff`, and
  the changes found replay to the new snapshot;
- for every key it says is not data, a change of it is no change;
- for pairs of worlds, `replay(old, diff(old, new)) == data_view(new)`.

(The keys `pangloss_interface.meta.export_definitions` adds for the interface are held to the TypeScript types and
kept out of the snapshot in `pangloss-interface/tests/test_snapshot_keys_typescript.py`.)"""

import contextlib
import copy
from collections.abc import Callable
from typing import Annotated, Any, no_type_check

import kitchen_sink
import pytest
from pangloss_models import (
    Attribution,
    Cites,
    Document,
    Entity,
    ModelRegistry,
    SemanticSpace,
    hooks,
    initialise,
)
from pangloss_models.migrations import build_snapshot, data_view, diff, replay
from pangloss_models.migrations.snapshot import (
    KEYS,
    differences,
    places,
    unclassified,
)

STRUCTURE = {
    "indexes": [
        {"kind": "label", "label": "Person", "app": "people"},
        {"kind": "label+property", "label": "Person", "properties": ["id"]},
        {
            "kind": "text",
            "name": "label_text",
            "label": "PGIndexableNode",
            "properties": ["label"],
        },
        {
            "kind": "vector",
            "name": "similar",
            "label": "PGVector",
            "properties": ["vector"],
            "dimension": 8,
            "metric": "cos",
            "capacity": 100,
            "quantization": False,
        },
    ],
    "constraints": [{"kind": "unique", "label": "PGUrl", "properties": ["url"]}],
}


@no_type_check
def declare_extras() -> None:
    """What the kitchen sink has not: a class people do not write, a label template, an attribution, a stand-in, a
    citation, one that does not protect, head fields cited with the parts, a typed dict whose fields are named as keys that are not data"""
    from typing import TypedDict

    class Shape(TypedDict):
        description: str
        default: int

    class Placeholder(Document):
        _meta = Document.Meta(create_directly=False)

    class Person(Entity):
        shape: Shape | None = None

    class Ordered[T](SemanticSpace[T]):
        pass

    class RestsOn[Target](Cites[Target]):
        protect = False

    class Letter(Document):
        text: str

    class Statement(Document):
        _meta = Document.Meta(label_template="{text}", cited_with=["text"])
        text: str
        who: Person
        ordered_by: Person | None = None
        thing_ordered: Annotated[
            Ordered[Letter] | None, Attribution(by="ordered_by")
        ] = None
        evidence: list[Cites[Letter]]
        sources: list[RestsOn[Letter]]


@contextlib.contextmanager
def extra_hooks(not_written: bool = True):
    """A class people do not write, and a stand-in for people (only while the extras are declared)"""
    written = lambda model: not_written and model.__name__ == "Placeholder"  # noqa: E731
    stand_in = hooks.StandIn(
        document="Placeholder", stands_for=lambda model: model.__name__ == "Person"
    )
    hooks.not_written_by_people.append(written)
    hooks.stand_ins.append(stand_in)
    try:
        yield
    finally:
        hooks.not_written_by_people.remove(written)
        hooks.stand_ins.remove(stand_in)


def snapshot_of(declare: Callable[[], None]) -> dict:
    ModelRegistry._reset()
    declare()
    initialise()
    return build_snapshot(STRUCTURE)


@pytest.fixture(scope="module")
def worlds(initialise_database) -> dict[str, dict]:
    with extra_hooks():
        extras = snapshot_of(declare_extras)
    made = {
        "kitchen sink": snapshot_of(kitchen_sink.declare),
        "extras": extras,
        "empty": snapshot_of(lambda: None),
    }
    ModelRegistry._reset()
    return made


# --- every key is classified ---------------------------------------------------------------------


def test_every_key_of_a_snapshot_is_said_to_be_data_or_not(worlds):
    for name, snapshot in worlds.items():
        assert unclassified(snapshot) == [], name


def test_the_worlds_have_every_key_that_is_classified(worlds):
    """So that the tests below change each of them in a real snapshot (a key never met is one the export no longer
    writes, and is taken out of `KEYS`)"""
    seen = {
        (place, key)
        for snapshot in worlds.values()
        for place, _, entry in places(snapshot)
        for key in entry
    }
    missing = [
        (place, key)
        for place, keys in KEYS.items()
        for key in keys
        if (place, key) not in seen
    ]
    assert missing == []


def test_a_key_that_is_not_classified_is_kept_and_named(worlds):
    old = worlds["kitchen sink"]
    new = copy.deepcopy(old)
    new["models"]["Person"]["somethingNew"] = True
    assert unclassified(new) == [("model", "somethingNew", "Person")]
    # (kept as data: the models are then not what the migrations come to, and what differs is named)
    assert data_view(new) != data_view(old)
    assert differences(old, new) == [
        "The model Person: 'somethingNew' is true in the models, and not in the migrations"
    ]


def test_the_keys_of_the_indexes_the_backends_ship_are_classified():
    from pangloss_models.migrations import changes as c
    from pangloss_models.migrations.files import discover

    found: set[str] = set()
    for app in ("pangloss_memgraph", "pangloss_neo4j"):
        for migration in discover(app):
            for change in migration.changes:
                if isinstance(change, (c.AddIndex, c.RemoveIndex)):
                    found |= set(change.index)
                if isinstance(change, (c.AddConstraint, c.RemoveConstraint)):
                    found |= set(change.constraint)
    assert found
    assert found <= set(KEYS["structure"])


# --- what is not data is no change ------------------------------------------------------------------


@pytest.mark.parametrize("world", ["kitchen sink", "extras"])
def test_a_change_of_what_is_not_data_is_no_change(worlds, world):
    old = worlds[world]
    new = copy.deepcopy(old)
    changed = 0
    for place, _, entry in places(new):
        for key in list(entry):
            if key in KEYS[place] and KEYS[place][key] is not None:
                entry[key] = ["something else", entry[key]]
                changed += 1
    assert changed
    assert data_view(new) == data_view(old)
    assert diff(old, new).changes == []


def test_a_typed_dict_s_fields_are_data_whatever_they_are_called(worlds):
    """(`description` and `default` are not data as keys of a field, and were left out of a `TypedDict` too)"""
    old = worlds["extras"]
    new = copy.deepcopy(old)
    shape = next(f for f in new["models"]["Person"]["fields"] if f["name"] == "shape")
    shape["type"]["fields"]["description"] = {"type": "int"}
    found = diff(old, new).changes
    assert [type(c).__name__ for c in found] == ["AlterLiteralType"]
    assert replay(old, found) == data_view(new)


# --- what is data is a change that replays ----------------------------------------------------------


def entry_of(snapshot: dict, model: str, field: str) -> dict:
    return next(f for f in snapshot["models"][model]["fields"] if f["name"] == field)


def option_of(snapshot: dict, model: str, field: str, type_name: str) -> dict:
    return next(
        o
        for o in entry_of(snapshot, model, field)["options"]
        if o.get("type") == type_name or o.get("name") == type_name
    )


def flip(entry: dict, key: str) -> None:
    entry[key] = not entry[key]


def rename_field(s: dict) -> None:
    entry = entry_of(s, "Person", "nickname")
    entry["name"], entry["key"] = "byname", "byname"


def rename_model(s: dict) -> None:
    model = s["models"].pop("Office")
    model["name"] = "Post"
    model["labels"] = [
        "Post" if label == "Office" else label for label in model["labels"]
    ]
    s["models"]["Post"] = model


def kind_of_model(s: dict) -> None:
    model = s["models"]["Place"]
    model["kind"] = "Document"
    model["labels"] = [
        "Document" if label == "Entity" else label for label in model["labels"]
    ]


def kind_of_field(s: dict) -> None:
    entry = entry_of(s, "Person", "nickname")
    entry["kind"] = "list"
    entry["item"] = entry.pop("type")


def storage_of_field(s: dict) -> None:
    entry = entry_of(s, "Transfer", "given_to")
    entry["storage"]["edges"].append(["involves", "involves_reverse"])


def reverse_name(s: dict) -> None:
    entry = entry_of(s, "Note", "about")
    entry["reverseName"] = "noted_in"
    entry["storage"]["edges"][0][1] = "noted_in"


def remove_fulfilment(s: dict) -> None:
    s["models"]["Grant"]["fulfils"][0]["fields"].pop("office")


def wrapper_params(s: dict) -> None:
    option = option_of(s, "Activity", "participants", "InRole")
    option["params"]["T"]["options"] = [
        o for o in option["params"]["T"]["options"] if o["type"] != "Group"
    ]


def rename_enum(s: dict) -> None:
    enum = s["enums"].pop("Role")
    enum["name"] = "Part"
    s["enums"]["Part"] = enum


def index_key(key: str, value: Any) -> Callable[[dict], None]:
    def change(s: dict) -> None:
        s["indexes"][3][key] = value

    return change


# For each key that is data, a change of it alone, as the models would make it (other keys follow where the models
# have them follow: a model's labels its kind, a field's storage its reverse name)
CHANGES: dict[tuple[str, str], Callable[[dict], None]] = {
    ("snapshot", "models"): lambda s: s["models"].pop("Doubt"),
    ("snapshot", "enums"): lambda s: s["enums"].__setitem__(
        "Mood", {"name": "Mood", "members": [{"name": "GLAD", "value": "glad"}]}
    ),
    ("snapshot", "indexes"): lambda s: s["indexes"].pop(0),
    ("snapshot", "constraints"): lambda s: s["constraints"].pop(0),
    ("model", "name"): rename_model,
    ("model", "kind"): kind_of_model,
    ("model", "abstract"): lambda s: flip(s["models"]["Place"], "abstract"),
    ("model", "parent"): lambda s: s["models"]["Place"].__setitem__("parent", "Source"),
    ("model", "typeParameters"): lambda s: s["models"]["AtPage"][
        "typeParameters"
    ].append("U"),
    ("model", "createWithId"): lambda s: flip(s["models"]["Place"], "createWithId"),
    ("model", "acceptUrlAsId"): lambda s: flip(s["models"]["Place"], "acceptUrlAsId"),
    ("model", "requireLabel"): lambda s: flip(s["models"]["Place"], "requireLabel"),
    ("model", "useInSemanticSpaceLabel"): lambda s: flip(
        s["models"]["Place"], "useInSemanticSpaceLabel"
    ),
    ("model", "labels"): lambda s: s["models"]["Place"]["labels"].append("Marker"),
    ("model", "fields"): lambda s: s["models"]["Place"]["fields"].clear(),
    ("model", "fulfils"): lambda s: s["models"]["Grant"].pop("fulfils"),
    ("field", "name"): rename_field,
    ("field", "kind"): kind_of_field,
    ("field", "nullable"): lambda s: flip(
        entry_of(s, "Person", "nickname"), "nullable"
    ),
    ("field", "storage"): storage_of_field,
    ("field", "type"): lambda s: entry_of(s, "Person", "nickname").__setitem__(
        "type", {"type": "int"}
    ),
    ("field", "item"): lambda s: entry_of(s, "Person", "aliases").__setitem__(
        "item", {"type": "int"}
    ),
    ("field", "model"): lambda s: entry_of(s, "Person", "known_as").__setitem__(
        "model", "WithSource"
    ),
    ("field", "valueType"): lambda s: entry_of(s, "Person", "known_as").__setitem__(
        "valueType", {"type": "int"}
    ),
    ("field", "many"): lambda s: flip(entry_of(s, "Note", "about"), "many"),
    ("field", "types"): lambda s: entry_of(s, "Person", "born")["types"].append(
        "OtherDate"
    ),
    ("field", "reverseName"): reverse_name,
    ("field", "options"): lambda s: entry_of(s, "Note", "about")["options"].append(
        {"kind": "entity", "type": "Group", "edgeModel": None}
    ),
    ("option", "kind"): lambda s: option_of(s, "Note", "about", "Person").__setitem__(
        "kind", "document"
    ),
    ("option", "type"): lambda s: option_of(s, "Note", "about", "Person").__setitem__(
        "type", "Group"
    ),
    ("option", "name"): lambda s: option_of(s, "AtPage", "target", "T").__setitem__(
        "name", "U"
    ),
    ("option", "edgeModel"): lambda s: option_of(
        s, "Note", "about", "Person"
    ).__setitem__("edgeModel", "Weight"),
    ("option", "params"): lambda s: option_of(
        s, "Activity", "participants", "InRole"
    ).__setitem__("params", {}),
    ("parameter", "options"): wrapper_params,
    ("fulfilment", "class"): lambda s: s["models"]["Grant"]["fulfils"][0].__setitem__(
        "class", "Statement"
    ),
    ("fulfilment", "fields"): remove_fulfilment,
    ("enum", "name"): rename_enum,
    ("enum", "members"): lambda s: s["enums"]["Role"]["members"].pop(),
    ("member", "name"): lambda s: s["enums"]["Role"]["members"][0].__setitem__(
        "name", "HEAD"
    ),
    ("member", "value"): lambda s: s["enums"]["Role"]["members"][0].__setitem__(
        "value", "head"
    ),
    ("structure", "kind"): index_key("kind", "text"),
    ("structure", "label"): index_key("label", "PGOther"),
    ("structure", "properties"): index_key("properties", ["other"]),
    ("structure", "name"): index_key("name", "alike"),
    ("structure", "dimension"): index_key("dimension", 16),
    ("structure", "metric"): index_key("metric", "cos"),
    ("structure", "capacity"): index_key("capacity", 200),
    ("structure", "quantization"): index_key("quantization", True),
}


def test_every_key_that_is_data_has_a_change_here():
    data = {
        (place, key)
        for place, keys in KEYS.items()
        for key, why in keys.items()
        if why is None
    }
    assert set(CHANGES) == data


@pytest.mark.parametrize("place_key", sorted(CHANGES), ids=lambda pk: ".".join(pk))
def test_a_change_of_what_is_data_is_found_and_replays(worlds, place_key):
    old = worlds["kitchen sink"]
    new = copy.deepcopy(old)
    CHANGES[place_key](new)
    if data_view(new) == data_view(old):
        # (the value the change gave is the one it had: `metric` has one value)
        assert place_key == ("structure", "metric")
        return
    result = diff(old, new)
    result = diff(old, new, declined=result.questions)
    assert result.changes, place_key
    assert replay(old, result.changes) == data_view(new), place_key


# --- pairs of worlds ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "before, after",
    [
        ("kitchen sink", "extras"),
        ("extras", "kitchen sink"),
        ("empty", "kitchen sink"),
        ("kitchen sink", "empty"),
        ("empty", "extras"),
    ],
)
def test_the_changes_between_two_worlds_replay_to_the_second(worlds, before, after):
    old, new = worlds[before], worlds[after]
    result = diff(old, new)
    result = diff(old, new, declined=result.questions)
    assert replay(old, result.changes) == data_view(new)


def test_a_class_people_do_not_write_is_no_change():
    """The fault that this file was written for: `writtenByPeople` was in the data view, and no change found it"""
    with extra_hooks(not_written=False):
        before = snapshot_of(declare_extras)
    with extra_hooks():
        after = snapshot_of(declare_extras)
    assert "writtenByPeople" not in before["models"]["Placeholder"]
    assert after["models"]["Placeholder"]["writtenByPeople"] is False
    assert data_view(before) == data_view(after)
    assert diff(before, after).changes == []


# --- what was written before ----------------------------------------------------------------------------------------

# A migration written before 2026-12-16: its model's definition has keys that are no longer data (a field's `key`, a
# model's `writtenByPeople`, an option's `standsInFor`), as `makemigrations` wrote them then
WRITTEN_BEFORE = [
    {
        "change": "CreateModel",
        "safety": "safe",
        "model": "Person",
        "model_kind": "Entity",
        "definition": {
            "name": "Person",
            "kind": "Entity",
            "abstract": False,
            "parent": None,
            "typeParameters": [],
            "createWithId": False,
            "acceptUrlAsId": False,
            "requireLabel": True,
            "useInSemanticSpaceLabel": True,
            "writtenByPeople": False,
            "labels": ["Entity", "Person"],
            "fields": [
                {
                    "name": "friend",
                    "key": "friend",
                    "kind": "relation",
                    "nullable": True,
                    "many": False,
                    "reverseName": "friend_reverse",
                    "options": [
                        {
                            "kind": "entity",
                            "type": "Person",
                            "edgeModel": None,
                            "standsInFor": ["Person"],
                        }
                    ],
                    "storage": {
                        "kind": "edge",
                        "edges": [["friend", "friend_reverse"]],
                    },
                }
            ],
        },
    },
    {"change": "RemoveEnum", "safety": "transforming", "enum": "Mood"},
]
# Its checksum, as the record of a database that applied it keeps it: of the changes as written then, with their
# ratings (`RemoveEnum` was "transforming"), computed by the code of then
CHECKSUM_BEFORE = "3105c8fe2e62e264fa69118ae6c31d157cf1d0359f95109a37db5804d561dfe5"


def test_a_migration_applied_before_is_still_what_its_record_says():
    from pangloss_models.migrations import Migration, change_from_dict
    from pangloss_models.migrations.files import EMPTY_SNAPSHOT, MigrationGraph
    from pangloss_models.migrations.history import problems

    changes = (
        {
            "change": "CreateEnum",
            "safety": "safe",
            "enum": "Mood",
            "definition": {"name": "Mood", "members": []},
        },
        *WRITTEN_BEFORE,
    )
    migration = Migration(
        app="people",
        name="0001_initial",
        changes=tuple(change_from_dict(c) for c in changes),
    )
    graph = MigrationGraph.of([migration])
    record = {"status": "applied", "checksum": CHECKSUM_BEFORE}
    assert problems(graph, {migration.key: record}) == []
    # (one applied since has the checksum without the ratings; another is an edit)
    assert migration.checksum != CHECKSUM_BEFORE
    record = {"status": "applied", "checksum": migration.checksum}
    assert problems(graph, {migration.key: record}) == []
    record = {"status": "applied", "checksum": "0" * 64}
    assert len(problems(graph, {migration.key: record})) == 1
    # (the state it comes to has none of what is not data, whatever the file says; as a snapshot of the models
    # with the keys of then has not either)
    state = graph.state()
    person = state["models"]["Person"]
    assert "writtenByPeople" not in person and "version" not in state
    assert "key" not in person["fields"][0]
    assert "standsInFor" not in person["fields"][0]["options"][0]
    old_snapshot = {
        **EMPTY_SNAPSHOT,
        "models": {"Person": WRITTEN_BEFORE[0]["definition"]},
    }
    assert data_view(old_snapshot) == state
