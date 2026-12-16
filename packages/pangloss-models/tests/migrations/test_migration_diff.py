"""What changed between two versions of the models, and what is asked about it"""

import dataclasses
import datetime
import uuid
from enum import Enum
from typing import Annotated, no_type_check

import pytest
from annotated_types import Ge
from migration_support import changes, snapshot_of
from pangloss_models import (
    AnnotatedValue,
    Attribution,
    Conjunction,
    Degree,
    DegreeStep,
    Document,
    EdgeModel,
    Embedded,
    Entity,
    FieldSubclassing,
    Modal,
    NonHeritableTrait,
    ReifiedRelation,
    RelationConfig,
    SemanticNonHeritableTrait,
    SemanticSpace,
    SemanticTrait,
    Trait,
    ViaEdge,
)
from pangloss_models.migrations import (
    AddEnumMember,
    AddField,
    AlterAnnotatedValue,
    AlterCardinality,
    AlterEdgeModel,
    AlterEnumMemberValue,
    AlterLiteralType,
    AlterModelKind,
    AlterModelLabels,
    AlterModelOption,
    AlterNullability,
    AlterParentFields,
    AlterRelationTarget,
    AlterReverseName,
    AnnotatedValueToLiteral,
    ChangeFieldKind,
    CreateEnum,
    CreateModel,
    DeleteModel,
    LiteralToAnnotatedValue,
    PossibleRename,
    RemoveEnumMember,
    RenameEnum,
    RenameEnumMember,
    RenameField,
    RenameModel,
    UnwrapRelation,
    WrapRelation,
    change_from_dict,
    data_view,
    diff,
    snapshot_hash,
)
from pangloss_models.migrations.reverse import reverse_changes


def kinds(result) -> list[str]:
    return [c.kind for c in result.changes]


def one(result, cls):
    found = [c for c in result.changes if isinstance(c, cls)]
    assert len(found) == 1, (cls.__name__, result.changes)
    return found[0]


# ---------------------------------------------------------------------------
# The snapshot
# ---------------------------------------------------------------------------


@no_type_check
def test_the_snapshot_says_how_models_are_stored():
    def declare():
        class Agent(Trait):
            pass

        class Place(Entity):
            pass

        class Person(Entity, Agent):
            pass

        class Date(Embedded):
            when: datetime.date

        class Statement(Document):
            involves: list[Agent]
            places: list[Place]
            date: Date

        class Action(Statement):
            carried_out_by: Annotated[
                Person,
                RelationConfig(
                    reverse_name="carried_out",
                    subclasses_parent_fields=[
                        FieldSubclassing("involves", field_on_model=Statement)
                    ],
                ),
            ]

    snapshot = snapshot_of(declare)
    action = snapshot["models"]["Action"]

    # the labels of its nodes
    assert action["labels"] == ["Action", "Statement", "Document"]
    assert snapshot["models"]["Person"]["labels"] == ["Person", "Agent", "Entity"]

    fields = {f["name"]: f for f in action["fields"]}
    # a relation is an edge pair, and a pair more for each parent field it narrows
    assert fields["carried_out_by"]["storage"] == {
        "kind": "edge",
        "edges": [["carried_out_by", "carried_out"], ["involves", "involves_reverse"]],
    }
    assert fields["places"]["storage"] == {
        "kind": "edge",
        "edges": [["places", "places_reverse"]],
    }
    assert fields["date"]["storage"] == {
        "kind": "embedded_node",
        "edges": [["date", "date_reverse"]],
    }
    when = {f["name"]: f for f in snapshot["models"]["Date"]["fields"]}["when"]
    assert when["storage"] == {"kind": "property"}


@no_type_check
def test_a_snapshot_can_be_written_and_read_back():
    import json

    def declare():
        class Colour(Enum):
            RED = "red"

        class Person(Entity):
            colour: Colour

    snapshot = snapshot_of(declare)
    assert json.loads(json.dumps(snapshot)) == snapshot
    assert snapshot["version"] == 1
    # (what was read back compares as the same)
    assert diff(snapshot, json.loads(json.dumps(snapshot))).changes == []


@no_type_check
def test_the_hash_is_of_what_is_stored():
    def declare(description="", max_value=10, order=False):
        def declare_it():
            class Person(Entity):
                if description:
                    __doc__ = description
                age: Annotated[int, Ge(0)] if max_value == 10 else int
                name: str

        return declare_it

    base = snapshot_hash(snapshot_of(declare()))
    # the same declarations: the same hash
    assert snapshot_hash(snapshot_of(declare())) == base
    # a docstring and a validator are not stored
    assert snapshot_hash(snapshot_of(declare(description="A person"))) == base
    assert snapshot_hash(snapshot_of(declare(max_value=11))) == base

    # the order of the fields is not stored either
    def reordered():
        class Person(Entity):
            name: str
            age: Annotated[int, Ge(0)]

    assert snapshot_hash(snapshot_of(reordered)) == base

    # but a type is
    def retyped():
        class Person(Entity):
            age: float
            name: str

    assert snapshot_hash(snapshot_of(retyped)) != base


# ---------------------------------------------------------------------------
# No change, and the order of changes
# ---------------------------------------------------------------------------


@no_type_check
def test_the_same_models_have_no_changes():
    def declare():
        class Person(Entity):
            name: str

    result = changes(declare, declare)
    assert result.changes == []
    assert result.is_final


@no_type_check
def test_changes_come_in_the_order_they_can_be_applied():
    def before():
        class Person(Entity):
            old: str

    def after():
        class Colour(Enum):
            RED = "red"

        class Place(Entity):
            pass

        class Person(Entity):
            colour: Colour
            home: Place

    result = changes(before, after)
    order = kinds(result)
    # what others need is made first; what is gone, last
    assert order.index("CreateEnum") < order.index("AddField")
    assert order.index("CreateModel") < order.index("AddField")
    assert order.index("AddField") < order.index("RemoveField")


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------


@no_type_check
def test_models_added_and_removed():
    def before():
        class Old(Entity):
            pass

    def after():
        class New(Entity):
            pass

    result = changes(before, after)
    assert one(result, CreateModel).model == "New"
    assert one(result, DeleteModel).model == "Old"
    assert one(result, DeleteModel).safety == "lossy"
    # (both were asked about: they might be one model renamed)
    assert [q.what for q in result.questions] == ["model"]


@no_type_check
def test_a_parent_class_or_trait_changes_the_labels():
    def before():
        class Agent(Trait):
            pass

        class Person(Entity):
            pass

    def after():
        class Agent(Trait):
            pass

        class Person(Entity, Agent):
            pass

    change = one(changes(before, after), AlterModelLabels)
    assert change.model == "Person"
    assert change.added == ["Agent"]
    assert change.removed == []


@no_type_check
def test_a_trait_that_becomes_a_semantic_trait_is_not_a_change_of_data():
    """A semantic trait is stored as a trait (the same labels): making one of a plain trait, or the other way, asks
    for no migration"""

    def declare(trait_base, non_heritable_base):
        def declare_it():
            class Agent(trait_base):
                pass

            class Named(non_heritable_base):
                pass

            class Person(Entity, Agent, Named):
                pass

            class Group(Entity, Agent):
                pass

        return declare_it

    plain = declare(Trait, NonHeritableTrait)
    semantic = declare(SemanticTrait, SemanticNonHeritableTrait)
    assert changes(plain, semantic).changes == []
    assert changes(semantic, plain).changes == []
    assert snapshot_hash(snapshot_of(semantic)) == snapshot_hash(snapshot_of(plain))


@no_type_check
@pytest.mark.parametrize(
    "before, after",
    [
        ({}, {"veridical": 1}),
        ({"veridical": 0}, {"veridical": -1}),
        ({}, {"logical": Modal("necessity", "command")}),
        (
            {"logical": Modal("necessity", "command")},
            {"logical": Modal("possibility", "epistemic")},
        ),
        ({}, {"fit": "prescribes"}),
        ({}, {"unary": True}),
        ({}, {"degree": "likely"}),
        ({"degree": "likely"}, {"degree": "possible"}),
    ],
    ids=[
        "veridical",
        "veridical-again",
        "logical",
        "logical-again",
        "fit",
        "unary",
        "degree",
        "degree-again",
    ],
)
def test_what_a_space_says_of_its_contents_is_not_a_change_of_data(before, after):
    """`veridical`, `fit`, `logical`, `unary` and `degree` of a semantic space are in the export but not data: a
    change of one asks for no migration, and leaves the hash as it was"""

    def declare(**meta):
        def declare_it():
            class Person(Entity):
                pass

            class Said[T](SemanticSpace[T]):
                _meta = SemanticSpace.Meta(**meta)

            class Statement(Document):
                about: Said[Person]

        return declare_it

    old, new = declare(**before), declare(**after)
    assert changes(old, new).changes == []
    assert changes(new, old).changes == []
    assert snapshot_hash(snapshot_of(old)) == snapshot_hash(snapshot_of(new))
    # (the export has them; the snapshot made from it keeps them, and the comparison leaves them out)
    assert {"veridical", "fit", "logical", "unary", "degree"} <= set(
        snapshot_of(new)["models"]["Said"]
    )


@no_type_check
@pytest.mark.parametrize(
    "before, after",
    [
        (None, {"by": "ordered_by"}),
        ({"by": "ordered_by"}, {"by": "ordered_by", "to": "ordered_to"}),
        ({"by": "ordered_by"}, {"by": "ordered_to"}),
    ],
    ids=["added", "to-added", "another-field"],
)
def test_whose_a_space_is_is_not_a_change_of_data(before, after):
    """`Attribution(by=..., to=...)` on a relation is in the export (`attribution`) but not data: added, removed or
    naming another field, it asks for no migration, and leaves the hash as it was"""

    def declare(attribution):
        def declare_it():
            class Person(Entity):
                pass

            class Ordered[T](SemanticSpace[T]):
                pass

            class Statement(Document):
                pass

            marked = (
                Ordered[Statement]
                if attribution is None
                else Annotated[Ordered[Statement], Attribution(**attribution)]
            )

            class Order(Document):
                ordered_by: Person
                ordered_to: list[Person]
                thing_ordered: marked

        return declare_it

    old, new = declare(before), declare(after)
    assert changes(old, new).changes == []
    assert changes(new, old).changes == []
    assert snapshot_hash(snapshot_of(old)) == snapshot_hash(snapshot_of(new))
    # (the export has it; the snapshot made from it keeps it, and the comparison leaves it out)
    (field,) = [
        f
        for f in snapshot_of(new)["models"]["Order"]["fields"]
        if f["name"] == "thing_ordered"
    ]
    assert "attribution" in field


@no_type_check
@pytest.mark.parametrize("marked_before", [False, True], ids=["added", "removed"])
def test_the_degree_marker_alone_is_not_a_change_of_data(marked_before):
    """`Degree()` on a space's field that is there already is in the export (the field's `markers`) but not data:
    put on or taken off, it asks for no migration, and leaves the hash as it was. (The field itself is data: adding
    it is an `AddField`, below)"""

    def declare(marked):
        def declare_it():
            class Person(Entity):
                pass

            annotation = (
                Annotated[DegreeStep | None, Degree()] if marked else DegreeStep | None
            )

            class Hypothetical[T](SemanticSpace[T]):
                _meta = SemanticSpace.Meta(logical=Modal("possibility", "epistemic"))
                how_likely: annotation = None

            class Statement(Document):
                about: Hypothetical[Person]

        return declare_it

    old, new = declare(marked_before), declare(not marked_before)
    assert changes(old, new).changes == []
    assert snapshot_hash(snapshot_of(old)) == snapshot_hash(snapshot_of(new))


@no_type_check
def test_a_degree_field_added_to_a_space_is_an_added_field():
    def before():
        class Hypothetical[T](SemanticSpace[T]):
            pass

        class Statement(Document):
            about: Hypothetical[Statement] | None = None

    def after():
        class Hypothetical[T](SemanticSpace[T]):
            how_likely: Annotated[DegreeStep | None, Degree()] = None

        class Statement(Document):
            about: Hypothetical[Statement] | None = None

    added = one(changes(before, after), AddField)
    assert (added.model, added.name, added.needs_value) == (
        "Hypothetical",
        "how_likely",
        False,
    )


@no_type_check
def test_a_change_of_kind_is_left_to_a_person():
    def before():
        class Thing(Entity):
            pass

    def after():
        class Thing(Document):
            pass

    result = changes(before, after)
    change = one(result, AlterModelKind)
    assert (change.old, change.new) == ("Entity", "Document")
    assert change.safety == "manual"


@no_type_check
def test_model_options():
    def before():
        class Thing(Entity):
            pass

    def after():
        class Thing(Entity):
            _meta = Entity.Meta(create_with_id=True, abstract=True)

    options = {
        c.option: (c.old, c.new)
        for c in changes(before, after).changes
        if isinstance(c, AlterModelOption)
    }
    assert options == {"abstract": (False, True), "createWithId": (False, True)}


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------


@no_type_check
def test_enums_and_their_members():
    def before():
        class Colour(Enum):
            RED = "red"
            GREEN = "green"

        class Thing(Entity):
            colour: Colour

    def after():
        class Colour(Enum):
            RED = "red"
            BLUE = "blue"

        class Size(Enum):
            SMALL = "small"

        class Thing(Entity):
            colour: Colour
            size: Size

    result = changes(before, after)
    assert one(result, CreateEnum).enum == "Size"
    assert one(result, AddEnumMember).member == "BLUE"
    removed = one(result, RemoveEnumMember)
    assert (removed.enum, removed.member) == ("Colour", "GREEN")
    # (GREEN went and BLUE came: a member renamed, or not?)
    assert [(q.what, q.old, q.new) for q in result.questions] == [
        ("enum_member", "GREEN", "BLUE")
    ]


@no_type_check
def test_a_member_renamed_with_the_same_value_is_not_a_question():
    def before():
        class Colour(Enum):
            RED = "red"
            GREEN = "green"

        class Thing(Entity):
            colour: Colour

    def after():
        class Colour(Enum):
            RED = "red"
            LIME = "green"

        class Thing(Entity):
            colour: Colour

    # (an enum is stored as the values: the same value is the same member, whatever it is called)
    result = changes(before, after)
    assert result.is_final
    assert kinds(result) == ["RenameEnumMember"]
    renamed = one(result, RenameEnumMember)
    assert (renamed.enum, renamed.old, renamed.new) == ("Colour", "GREEN", "LIME")
    assert renamed.safety == "safe"


@no_type_check
def test_a_member_whose_value_changes_changes_the_data():
    def before():
        class Colour(Enum):
            RED = "red"
            GREEN = "green"

        class Thing(Entity):
            colour: Colour

    def after():
        class Colour(Enum):
            RED = "red"
            GREEN = "verde"

        class Thing(Entity):
            colour: Colour

    result = changes(before, after)
    assert kinds(result) == ["AlterEnumMemberValue"]
    altered = one(result, AlterEnumMemberValue)
    assert (altered.member, altered.old, altered.new) == ("GREEN", "green", "verde")
    assert altered.safety == "transforming"


@no_type_check
def test_a_member_renamed_and_given_another_value_is_asked_about_and_then_both():
    def before():
        class Colour(Enum):
            RED = "red"
            GREEN = "green"

        class Thing(Entity):
            colour: Colour

    def after():
        class Colour(Enum):
            RED = "red"
            LIME = "lime"

        class Thing(Entity):
            colour: Colour

    question = changes(before, after).questions[0]
    assert (question.what, question.old, question.new) == (
        "enum_member",
        "GREEN",
        "LIME",
    )
    result = changes(before, after, confirmed=[question])
    assert kinds(result) == ["RenameEnumMember", "AlterEnumMemberValue"]
    assert result.is_final

    # (declined: GREEN goes, and LIME comes)
    declined = changes(before, after, declined=[question])
    assert sorted(kinds(declined)) == ["AddEnumMember", "RemoveEnumMember"]


@no_type_check
def test_a_renamed_enum_is_only_the_name():
    def before():
        class Colour(Enum):
            RED = "red"

        class Thing(Entity):
            colour: Colour

    def after():
        class Hue(Enum):
            RED = "red"

        class Thing(Entity):
            colour: Hue

    question = changes(before, after).questions[0]
    result = changes(before, after, confirmed=[question])
    assert kinds(result) == ["RenameEnum"]
    assert one(result, RenameEnum).safety == "safe"


# ---------------------------------------------------------------------------
# Literal fields
# ---------------------------------------------------------------------------


@no_type_check
def test_adding_an_optional_and_a_required_field():
    def before():
        class Person(Entity):
            name: str

    def after():
        class Person(Entity):
            name: str
            nickname: str | None
            born: int

    added = {
        c.name: c for c in changes(before, after).changes if isinstance(c, AddField)
    }
    assert added["nickname"].needs_value is False
    assert added["nickname"].safety == "safe"
    assert added["born"].needs_value is True
    assert added["born"].safety == "additive"


@no_type_check
def test_type_and_nullability_of_a_literal():
    def before():
        class Person(Entity):
            age: str
            height: float | None

    def after():
        class Person(Entity):
            age: int
            height: float

    result = changes(before, after)
    retyped = one(result, AlterLiteralType)
    assert (retyped.name, retyped.old, retyped.new) == (
        "age",
        {"type": "str"},
        {"type": "int"},
    )
    nullability = one(result, AlterNullability)
    assert nullability.name == "height"
    assert nullability.nullable is False
    # (as found it gives nothing yet: `safe`; given the value for the nodes that have none, `additive`)
    assert nullability.safety == "safe"
    assert dataclasses.replace(nullability, default=1.0).safety == "additive"


@no_type_check
def test_a_validator_or_a_docstring_is_not_a_change():
    def before():
        class Person(Entity):
            age: int

    def after():
        class Person(Entity):
            """A person"""

            age: Annotated[int, Ge(0)]

    assert changes(before, after).changes == []


@no_type_check
def test_a_literal_that_becomes_an_annotated_value_and_back():
    def plain():
        class Person(Entity):
            name: str

    def annotated():
        class WithCertainty[T](AnnotatedValue[T]):
            certainty: int

        class Person(Entity):
            name: WithCertainty[str]

    wrapped = changes(plain, annotated)
    assert one(wrapped, LiteralToAnnotatedValue).annotated_model == "WithCertainty"
    assert one(wrapped, LiteralToAnnotatedValue).name == "name"
    unwrapped = changes(annotated, plain)
    assert one(unwrapped, AnnotatedValueToLiteral).safety == "lossy"


@no_type_check
def test_a_field_that_changes_kind_is_left_to_a_person():
    def before():
        class Place(Entity):
            pass

        class Person(Entity):
            home: str

    def after():
        class Place(Entity):
            pass

        class Person(Entity):
            home: Place

    change = one(changes(before, after), ChangeFieldKind)
    assert (change.old, change.new) == ("literal", "relation")


@no_type_check
def test_the_type_of_an_annotated_value():
    def before():
        class WithCertainty[T](AnnotatedValue[T]):
            certainty: int

        class Person(Entity):
            name: WithCertainty[str]

    def after():
        class WithCertainty[T](AnnotatedValue[T]):
            certainty: int

        class Person(Entity):
            name: WithCertainty[int]

    change = one(changes(before, after), AlterAnnotatedValue)
    assert change.old_value_type == {"type": "str"}
    assert change.new_value_type == {"type": "int"}


# ---------------------------------------------------------------------------
# Renames are asked, never assumed
# ---------------------------------------------------------------------------


@no_type_check
def test_a_removed_and_an_added_field_is_a_question():
    def before():
        class Person(Entity):
            born: int

    def after():
        class Person(Entity):
            birth_year: int

    result = changes(before, after)
    # not assumed: it is a removal and an addition, and a question
    assert sorted(kinds(result)) == ["AddField", "RemoveField"]
    assert result.questions == [
        PossibleRename(what="field", scope="Person", old="born", new="birth_year")
    ]
    assert not result.is_final
    assert "Person" in result.questions[0].question()


@no_type_check
def test_a_field_of_another_type_is_not_asked_about():
    def before():
        class Person(Entity):
            born: int

    def after():
        class Person(Entity):
            nickname: str

    assert changes(before, after).questions == []


@no_type_check
def test_a_confirmed_rename_is_a_rename_and_not_a_removal():
    def before():
        class Person(Entity):
            born: int

    def after():
        class Person(Entity):
            birth_year: int

    question = changes(before, after).questions[0]
    result = changes(before, after, confirmed=[question])
    assert kinds(result) == ["RenameField"]
    renamed = one(result, RenameField)
    assert (renamed.model, renamed.old, renamed.new) == ("Person", "born", "birth_year")
    assert result.is_final


@no_type_check
def test_a_declined_rename_is_not_asked_again():
    def before():
        class Person(Entity):
            born: int

    def after():
        class Person(Entity):
            birth_year: int

    question = changes(before, after).questions[0]
    result = changes(before, after, declined=[question])
    assert sorted(kinds(result)) == ["AddField", "RemoveField"]
    assert result.is_final


@no_type_check
def test_a_renamed_field_that_also_changed_is_not_suggested_but_can_be_confirmed():
    def before():
        class Person(Entity):
            born: str

    def after():
        class Person(Entity):
            birth_year: int

    result = changes(before, after)
    # (a different type: not alike enough to ask)
    assert result.questions == []
    assert sorted(kinds(result)) == ["AddField", "RemoveField"]

    # ... but a person who says it is a rename (by name) gets the rename, and the retyping
    by_hand = PossibleRename(what="field", scope="Person", old="born", new="birth_year")
    result = changes(before, after, confirmed=[by_hand])
    assert sorted(kinds(result)) == ["AlterLiteralType", "RenameField"]
    retyped = one(result, AlterLiteralType)
    assert retyped.name == "birth_year"
    assert (retyped.old, retyped.new) == ({"type": "str"}, {"type": "int"})


@no_type_check
def test_a_renamed_relation_keeps_its_reverse_edge_name_in_step():
    def before():
        class Place(Entity):
            pass

        class Person(Entity):
            home: Place

    def after():
        class Place(Entity):
            pass

        class Person(Entity):
            residence: Place

    question = changes(before, after).questions[0]
    result = changes(before, after, confirmed=[question])
    # (`home_reverse` became `residence_reverse` with it: that is part of the rename)
    assert kinds(result) == ["RenameField"]


@no_type_check
def test_a_renamed_model():
    def before():
        class Human(Entity):
            name: str
            born: int

        class Statement(Document):
            about: Human

    def after():
        class Person(Entity):
            name: str
            born: int

        class Statement(Document):
            about: Person

    first = changes(before, after)
    assert [(q.what, q.old, q.new) for q in first.questions] == [
        ("model", "Human", "Person")
    ]

    result = changes(before, after, confirmed=first.questions)
    # the relation to it is the same relation, to the model under its new name
    assert kinds(result) == ["RenameModel"]
    renamed = one(result, RenameModel)
    assert (renamed.old, renamed.new) == ("Human", "Person")


@no_type_check
def test_models_that_are_not_alike_are_not_asked_about():
    def before():
        class Human(Entity):
            name: str

    def after():
        class Place(Entity):
            latitude: float

    assert changes(before, after).questions == []


# ---------------------------------------------------------------------------
# Relations
# ---------------------------------------------------------------------------


@no_type_check
def test_what_a_relation_can_be_to_widens_and_narrows():
    def before():
        class Person(Entity):
            pass

        class Group(Entity):
            pass

        class Statement(Document):
            about: Person

    def widened():
        class Person(Entity):
            pass

        class Group(Entity):
            pass

        class Statement(Document):
            about: Person | Group

    wide = one(changes(before, widened), AlterRelationTarget)
    assert wide.added == ["entity:Group"]
    assert wide.removed == []
    assert wide.safety == "safe"

    narrow = one(changes(widened, before), AlterRelationTarget)
    assert narrow.removed == ["entity:Group"]
    # (as found it fails where an edge is to a group; with `on_narrowing: "remove"` it removes them)
    assert narrow.safety == "safe"
    assert dataclasses.replace(narrow, on_narrowing="remove").safety == "lossy"


@no_type_check
def test_a_kind_added_to_what_a_wrapper_holds_is_an_addition_not_a_removal():
    # (a wrapper is compared by what it holds: adding a kind of statement to the models made every `Negative[...]`
    # an option removed and another added, "LOSES DATA", in a text naming every kind)
    def before():
        class Negative[T](SemanticSpace[T]):
            pass

        class Statement(Document):
            _meta = Document.Meta(abstract=True)

        class Birth(Statement):
            pass

        class Factoid(Document):
            statements: list[Statement | Negative[Statement]]

    def after():
        class Negative[T](SemanticSpace[T]):
            pass

        class Statement(Document):
            _meta = Document.Meta(abstract=True)

        class Birth(Statement):
            pass

        class Death(Statement):
            pass

        class Factoid(Document):
            statements: list[Statement | Negative[Statement]]

    wide = one(changes(before, after), AlterRelationTarget)
    assert wide.added == ["document:Death", "semanticSpace:Negative holding Death"]
    assert wide.removed == []
    assert wide.safety == "safe"
    assert (
        wide.describe()
        == "Factoid.statements: now also document:Death, semanticSpace:Negative holding Death"
    )

    narrow = one(changes(after, before), AlterRelationTarget)
    assert narrow.added == []
    assert narrow.removed == ["document:Death", "semanticSpace:Negative holding Death"]
    assert dataclasses.replace(narrow, on_narrowing="remove").safety == "lossy"


@no_type_check
def test_cardinality_and_the_reverse_name():
    def before():
        class Person(Entity):
            pass

        class Statement(Document):
            about: Person

    def after():
        class Person(Entity):
            pass

        class Statement(Document):
            about: Annotated[list[Person], RelationConfig(reverse_name="is_subject_of")]

    result = changes(before, after)
    assert one(result, AlterCardinality).many is True
    assert one(result, AlterCardinality).safety == "safe"
    reverse = one(result, AlterReverseName)
    assert (reverse.old, reverse.new) == ("about_reverse", "is_subject_of")
    # (one of a list: it fails where a node has several, unless `keep: "first"` removes the others)
    narrowed = one(changes(after, before), AlterCardinality)
    assert narrowed.safety == "safe"
    assert dataclasses.replace(narrowed, keep="first").safety == "lossy"


@no_type_check
def test_a_list_that_becomes_a_required_single_relation_is_marked_required():
    def listed():
        class Person(Entity):
            pass

        class Statement(Document):
            about: list[Person]

    def single():
        class Person(Entity):
            pass

        class Statement(Document):
            about: Person

    def optional():
        class Person(Entity):
            pass

        class Statement(Document):
            about: Person | None

    required = one(changes(listed, single), AlterCardinality)
    assert required.required is True
    assert "each must have" in required.describe()
    assert required.to_dict()["required"] is True
    assert change_from_dict(required.to_dict()) == required

    # (an optional single value may be absent; a list may be empty)
    assert one(changes(listed, optional), AlterCardinality).required is False
    assert one(changes(single, listed), AlterCardinality).required is False
    # (not written when it is not required, so the checksum of a file written before it is the same)
    assert "required" not in one(changes(listed, optional), AlterCardinality).to_dict()

    # (undone: required where the single value was)
    undone = reverse_changes(
        changes(single, listed).changes, data_view(snapshot_of(single))
    )
    assert one(undone, AlterCardinality).required is True
    undone = reverse_changes(
        changes(optional, listed).changes, data_view(snapshot_of(optional))
    )
    assert one(undone, AlterCardinality).required is False


@no_type_check
def test_properties_on_an_edge():
    def before():
        class Person(Entity):
            pass

        class Statement(Document):
            about: Person

    def after():
        class Certainty(EdgeModel):
            level: int

        class Person(Entity):
            pass

        class Statement(Document):
            about: ViaEdge[Person, Certainty]

    result = changes(before, after)
    change = one(result, AlterEdgeModel)
    assert (change.old, change.new) == ([], ["Certainty"])
    assert change.safety == "additive"
    assert one(result, CreateModel).model == "Certainty"


@no_type_check
def test_an_edge_model_moved_from_where_a_wrapper_is_used_into_the_wrapper():
    """`Alternative[ViaEdge[Person, Certainty]]` to `Alternative[Person]`, with the edge model on
    `Alternative.alternatives`: the edges are the same, and the field that uses the wrapper is
    written differently (nothing to do to its own edges)"""

    def before():
        class Certainty(EdgeModel):
            level: int

        class Person(Entity):
            pass

        class Alternative[T](Conjunction):
            alternatives: list[T]

        class Statement(Document):
            about: Alternative[ViaEdge[Person, Certainty]]

    def after():
        class Certainty(EdgeModel):
            level: int

        class Person(Entity):
            pass

        class Alternative[T](Conjunction):
            alternatives: list[ViaEdge[T, Certainty]]

        class Statement(Document):
            about: Alternative[Person]

    result = changes(before, after)
    moved = one(result, AlterEdgeModel)
    assert (moved.model, moved.name) == ("Alternative", "alternatives")
    assert (moved.old, moved.new) == ([], ["Certainty"])
    rewritten = one(result, AlterRelationTarget)
    assert (rewritten.model, rewritten.name) == ("Statement", "about")
    assert (rewritten.added, rewritten.removed) == ([], [])
    assert rewritten.safety == "safe"


@no_type_check
def test_narrowing_a_parent_field_is_a_change_of_the_edges_written():
    def before():
        class Person(Entity):
            pass

        class Statement(Document):
            involves: list[Person]

        class Action(Statement):
            carried_out_by: Person

    def after():
        class Person(Entity):
            pass

        class Statement(Document):
            involves: list[Person]

        class Action(Statement):
            carried_out_by: Annotated[
                Person,
                RelationConfig(
                    subclasses_parent_fields=[
                        FieldSubclassing("involves", field_on_model=Statement)
                    ]
                ),
            ]

    change = one(changes(before, after), AlterParentFields)
    assert (change.model, change.name) == ("Action", "carried_out_by")
    assert change.added == ["involves"]
    assert change.safety == "additive"


# ---------------------------------------------------------------------------
# Wrapping a relation in a node
# ---------------------------------------------------------------------------


@no_type_check
def test_a_relation_wrapped_in_a_reified_relation():
    """`person: Person` becomes `person: IdentifiedAs[Person]`: a node is inserted on each
    edge, and not the field removed and added"""

    def before():
        class Person(Entity):
            pass

        class Statement(Document):
            person: Person

    def after():
        class IdentifiedAs[T](ReifiedRelation[T]):
            certainty: int

        class Person(Entity):
            pass

        class Statement(Document):
            person: IdentifiedAs[Person]

    result = changes(before, after)
    assert kinds(result) == ["CreateModel", "WrapRelation"]
    assert one(result, CreateModel).model == "IdentifiedAs"
    assert one(result, CreateModel).model_kind == "ReifiedRelation"
    wrap = one(result, WrapRelation)
    assert (wrap.model, wrap.name) == ("Statement", "person")
    assert (wrap.wrapper, wrap.wrapper_kind) == ("IdentifiedAs", "reifiedRelation")
    assert wrap.safety == "transforming"
    assert result.is_final

    # ... and back: the node (and what it holds) is lost
    unwrapped = changes(after, before)
    assert kinds(unwrapped) == ["UnwrapRelation", "DeleteModel"]
    assert one(unwrapped, UnwrapRelation).safety == "lossy"


@no_type_check
def test_a_wrapped_relation_in_a_subclass_and_a_union():
    def before():
        class Person(Entity):
            pass

        class Student(Person):
            pass

        class Group(Entity):
            pass

        class Statement(Document):
            person: Person | Group

    def after():
        class IdentifiedAs[T](ReifiedRelation[T]):
            certainty: int

        class Person(Entity):
            pass

        class Student(Person):
            pass

        class Group(Entity):
            pass

        class Statement(Document):
            person: IdentifiedAs[Person | Group]

    result = changes(before, after)
    assert kinds(result) == ["CreateModel", "WrapRelation"]


@no_type_check
def test_wrapping_that_also_widens():
    def before():
        class Person(Entity):
            pass

        class Group(Entity):
            pass

        class Statement(Document):
            person: Person

    def after():
        class IdentifiedAs[T](ReifiedRelation[T]):
            certainty: int

        class Person(Entity):
            pass

        class Group(Entity):
            pass

        class Statement(Document):
            person: IdentifiedAs[Person | Group]

    result = changes(before, after)
    assert "WrapRelation" in kinds(result)
    target = one(result, AlterRelationTarget)
    assert target.added == ["Group"]
    assert "RemoveField" not in kinds(result)


@no_type_check
def test_a_relation_wrapped_in_a_semantic_space():
    def before():
        class Action(Document):
            pass

        class Factoid(Document):
            has_statement: Action

    def after():
        class Negative[T](SemanticSpace[T]):
            pass

        class Action(Document):
            pass

        class Factoid(Document):
            has_statement: Negative[Action]

    wrap = one(changes(before, after), WrapRelation)
    assert (wrap.wrapper, wrap.wrapper_kind) == ("Negative", "semanticSpace")


@no_type_check
def test_adding_a_wrapped_alternative_is_only_a_new_option():
    """`Statement` becomes `Statement | Negative[Statement]`: the old edges are as they were"""

    def before():
        class Statement(Document):
            pass

        class Factoid(Document):
            has_statement: list[Statement]

    def after():
        class Negative[T](SemanticSpace[T]):
            pass

        class Statement(Document):
            pass

        class Factoid(Document):
            has_statement: list[Statement | Negative[Statement]]

    result = changes(before, after)
    assert "WrapRelation" not in kinds(result)
    target = one(result, AlterRelationTarget)
    assert target.added == ["semanticSpace:Negative[T=document:Statement]"]
    assert target.removed == []


# ---------------------------------------------------------------------------
# One wrapper for another, and literals that become an embedded object
# ---------------------------------------------------------------------------


@no_type_check
def test_a_relation_that_changes_its_wrapper():
    from pangloss_models.migrations import ChangeWrapper

    def before():
        class IdentifiedAs[T](ReifiedRelation[T]):
            certainty: int

        class Person(Entity):
            pass

        class Statement(Document):
            person: IdentifiedAs[Person]

    def after():
        class ProxyFor[T](ReifiedRelation[T]):
            certainty: int
            note: str | None

        class Person(Entity):
            pass

        class Statement(Document):
            person: ProxyFor[Person]

    result = changes(before, after)
    change = one(result, ChangeWrapper)
    assert (change.old_wrapper, change.new_wrapper) == ("IdentifiedAs", "ProxyFor")
    assert change.wrapper_kind == "reifiedRelation"
    assert "RemoveField" not in kinds(result)


@no_type_check
def test_literals_that_become_an_embedded_object_and_back():
    from pangloss_models.migrations import EmbeddedToLiterals, LiteralsToEmbedded

    def literals():
        class Statement(Document):
            when: str
            precision: int
            text: str

    def embedded():
        class Date(Embedded):
            when: str
            precision: int

        class Statement(Document):
            date: Date
            text: str

    wrapped = changes(literals, embedded)
    change = one(wrapped, LiteralsToEmbedded)
    assert (change.model, change.name, change.embedded_model) == (
        "Statement",
        "date",
        "Date",
    )
    assert change.fields == ["precision", "when"]
    # (the data is moved: not removed, and written again)
    assert "RemoveField" not in kinds(wrapped) and "AddField" not in kinds(wrapped)

    back = changes(embedded, literals)
    unwrapped = one(back, EmbeddedToLiterals)
    assert unwrapped.fields == ["precision", "when"]
    assert unwrapped.safety == "lossy"
    assert "RemoveField" not in kinds(back)


def test_an_embedded_model_widened_to_a_union_that_has_it_loses_nothing():
    from pangloss_models.migrations import AlterEmbedded

    widened = AlterEmbedded(
        model="DateRange",
        name="not_after",
        old_model="ExactDate",
        new_model=None,
        added_types=["UnknownDate"],
        types=["ExactDate", "UnknownDate"],
    )
    assert widened.safety == "safe" and not widened.narrows
    assert "ExactDate | UnknownDate" in widened.describe()
    # (another model, or one taken away, narrows it: lossy when what is in the way is removed, `on_narrowing:
    # "remove"`; otherwise it fails where there is any)
    for narrowed in (
        AlterEmbedded(model="M", name="f", old_model="A", new_model="B"),
        AlterEmbedded(
            model="M",
            name="f",
            old_model="A",
            new_model=None,
            types=["B", "C"],
            added_types=["B", "C"],
            removed_types=["A"],
        ),
    ):
        assert narrowed.narrows and narrowed.safety == "safe"
        assert dataclasses.replace(narrowed, on_narrowing="remove").safety == "lossy"


# ---------------------------------------------------------------------------
# Changes of a field found by mutation testing to have no test
# ---------------------------------------------------------------------------


def _with_certainty(name="WithCertainty"):
    class WithCertainty[T](AnnotatedValue[T]):
        certainty: int

    WithCertainty.__name__ = WithCertainty.__qualname__ = name
    return WithCertainty


@no_type_check
def test_one_annotated_value_or_a_list_of_them_is_a_change_of_kind():
    def one_value():
        WithCertainty = _with_certainty()

        class Person(Entity):
            name: WithCertainty[str]

    def a_list():
        WithCertainty = _with_certainty()

        class Person(Entity):
            name: list[WithCertainty[str]]

    def plain():
        class Person(Entity):
            name: str

    listed = one(changes(one_value, a_list), ChangeFieldKind)
    assert (listed.model, listed.name, listed.old, listed.new) == (
        "Person",
        "name",
        "annotatedValue",
        "annotatedValue list",
    )
    assert listed.definition["many"] is True
    single = one(changes(a_list, one_value), ChangeFieldKind)
    assert (single.old, single.new) == ("annotatedValue list", "annotatedValue")
    # (a list of them is no single literal, either way)
    unlisted = one(changes(a_list, plain), ChangeFieldKind)
    assert (unlisted.old, unlisted.new) == ("annotatedValue", "literal")
    assert one(changes(plain, a_list), ChangeFieldKind).new == "annotatedValue"
    unwrapped = one(changes(one_value, plain), AnnotatedValueToLiteral)
    assert (unwrapped.model, unwrapped.name, unwrapped.annotated_model) == (
        "Person",
        "name",
        "WithCertainty",
    )
    assert unwrapped.definition["kind"] == "literal"


@no_type_check
def test_another_annotated_value_class_is_a_change_of_its_model():
    def before():
        WithCertainty = _with_certainty()

        class Person(Entity):
            name: WithCertainty[str]

    def after():
        WithConfidence = _with_certainty("WithConfidence")

        class Person(Entity):
            name: WithConfidence[str]

    found = changes(before, after)
    change = one(found, AlterAnnotatedValue)
    assert (change.model, change.name, change.old_model, change.new_model) == (
        "Person",
        "name",
        "WithCertainty",
        "WithConfidence",
    )
    assert change.old_value_type == change.new_value_type == {"type": "str"}


def test_another_annotated_value_class_asks_for_the_fields_only_it_has_and_may_go_without():
    from pangloss_models.migrations.questions import answers_needed

    def literal(name, nullable=False):
        return {
            "name": name,
            "kind": "literal",
            "type": {"type": "str"},
            "nullable": nullable,
            "required": True,
        }

    def annotated(name, *fields):
        return {
            "name": name,
            "kind": "AnnotatedValue",
            "fields": [literal("value"), *fields],
        }

    state = {
        "models": {
            "Sure": annotated("Sure", literal("by")),
            "Sourced": annotated(
                "Sourced", literal("by"), literal("source"), literal("note", True)
            ),
        },
        "enums": {},
    }
    change = AlterAnnotatedValue(
        model="Person",
        name="name",
        old_model="Sure",
        new_model="Sourced",
        old_value_type={"type": "str"},
        new_value_type={"type": "str"},
    )
    (question,) = answers_needed(change, state)
    # (a field both have keeps its values; one that may be empty needs none; with no answer, existing values fail)
    assert (question.field, question.optional) == ("defaults.source", True)
    answered = AlterAnnotatedValue(**{**change.__dict__, "defaults": {"source": "x"}})
    assert answers_needed(answered, state) == []
    # (an answer is written in the file only when given)
    assert "defaults" not in change.to_dict() and answered.to_dict()["defaults"] == {
        "source": "x"
    }


@no_type_check
def test_the_items_of_a_list_change_type_or_only_their_rule():
    from pangloss_models.migrations import AlterListItemType, StateOnly

    def strings():
        class Person(Entity):
            names: list[str]

    def numbers():
        class Person(Entity):
            names: list[int]

    def uuids():
        class Person(Entity):
            names: set[uuid.UUID]

    change = one(changes(strings, numbers), AlterListItemType)
    assert (change.model, change.name, change.old, change.new) == (
        "Person",
        "names",
        {"type": "str"},
        {"type": "int"},
    )
    # (a UUID is stored as text: only the models change)
    only = one(changes(strings, uuids), StateOnly)
    [inner] = only.changes
    assert isinstance(inner, AlterListItemType)
    assert inner.new == {"type": "str", "format": "uuid"}


@no_type_check
def test_the_classes_an_embedded_field_takes_and_whether_it_may_be_absent():
    from pangloss_models.migrations import AlterEmbedded

    def declare(kinds: str, optional: bool):
        def models():
            class Exact(Embedded):
                day: int

            class Span(Embedded):
                days: int

            class Other(Embedded):
                day: int

            by = {"E": Exact, "S": Span, "O": Other}
            annotation = by[kinds[0]]
            for name in kinds[1:]:
                annotation = annotation | by[name]
            if optional:
                annotation = annotation | None

            class Event(Document):
                __annotations__ = {"when": annotation}

        return models

    widened = one(changes(declare("E", False), declare("ES", False)), AlterEmbedded)
    assert (widened.model, widened.name) == ("Event", "when")
    assert widened.added_types == ["Span"] and widened.removed_types == []
    assert sorted(widened.types) == ["Exact", "Span"]
    narrowed = one(changes(declare("ES", False), declare("E", False)), AlterEmbedded)
    assert narrowed.removed_types == ["Span"] and narrowed.added_types == []
    assert narrowed.types == ["Exact"]
    other = one(changes(declare("E", False), declare("O", False)), AlterEmbedded)
    assert (other.old_model, other.new_model) == ("Exact", "Other")

    optional = one(changes(declare("E", False), declare("E", True)), AlterNullability)
    assert (optional.model, optional.name, optional.nullable) == ("Event", "when", True)
    assert (
        one(changes(declare("E", True), declare("E", False)), AlterNullability).nullable
        is False
    )


@no_type_check
def test_an_answer_about_a_rename_that_no_longer_fits_the_models_is_left_out():
    """(an answer is kept with the migration's questions: it may name what is no longer there)"""

    def before():
        class Kind(Enum):
            A = "a"

        class Person(Entity):
            name: str
            kind: Kind

    def after():
        class Kind(Enum):
            B = "b"

        class Human(Entity):
            title: str
            kind: Kind

    def stale(what, old, new, scope=None):
        return PossibleRename(what=what, scope=scope, old=old, new=new)

    for answer in (
        stale("model", "Gone", "Human"),
        stale("model", "Person", "Gone"),
        stale("enum", "Gone", "Kind"),
        stale("enum", "Kind", "Gone"),
        stale("field", "name", "title"),  # (no scope)
        stale("field", "name", "title", "Gone"),
        stale("field", "gone", "title", "Person"),
        stale("field", "name", "gone", "Person"),
        stale("enum_member", "A", "B"),  # (no scope)
        stale("enum_member", "A", "B", "Gone"),
        stale("enum_member", "Z", "B", "Kind"),
        stale("enum_member", "A", "Z", "Kind"),
    ):
        result = changes(before, after, confirmed=[answer])
        assert not [
            c for c in result.changes if type(c).__name__.startswith("Rename")
        ], answer
    # (and those that fit are made)
    fitting = changes(
        before,
        after,
        confirmed=[
            stale("model", "Person", "Human"),
            stale("field", "name", "title", "Human"),
            stale("enum_member", "A", "B", "Kind"),
        ],
    )
    assert [
        type(c).__name__
        for c in fitting.changes
        if type(c).__name__.startswith("Rename")
    ] == [
        "RenameModel",
        "RenameField",
        "RenameEnumMember",
    ]


@no_type_check
def test_only_literals_of_the_same_type_are_moved_into_an_embedded_object_or_out_of_one():
    from pangloss_models.migrations import EmbeddedToLiterals, LiteralsToEmbedded

    def literals():
        class Place(Entity):
            pass

        class Statement(Document):
            when: str
            precision: str
            at: Place

    def embedded():
        class Place(Entity):
            pass

        class Note(Embedded):
            remark: str | None = None

        class Date(Embedded):
            when: str
            precision: int
            at: str | None = None

        # (the first embedded field takes none of them: the next is still looked at)
        class Statement(Document):
            note: Note
            date: Date

    wrapped = changes(literals, embedded)
    change = one(wrapped, LiteralsToEmbedded)
    assert (change.name, change.embedded_model) == ("date", "Date")
    # (`precision` was text and is a number in the embedded object; `at` was a relation)
    assert change.fields == ["when"]
    assert sorted(c.name for c in wrapped.changes if c.kind == "RemoveField") == [
        "at",
        "precision",
    ]

    back = changes(embedded, literals)
    unwrapped = one(back, EmbeddedToLiterals)
    assert (unwrapped.model, unwrapped.name, unwrapped.embedded_model) == (
        "Statement",
        "date",
        "Date",
    )
    assert unwrapped.fields == ["when"]
    assert [d["name"] for d in unwrapped.definitions] == ["when"]


@no_type_check
def test_a_field_that_another_comes_to_narrow_is_absorbed_and_one_no_longer_narrowed_comes_back():
    def separate():
        class Person(Entity):
            pass

        class Statement(Document):
            concerns: list[Person]

        class Action(Statement):
            carried_out_by: list[Person]

    def narrowing():
        class Person(Entity):
            pass

        class Statement(Document):
            concerns: list[Person]

        class Action(Statement):
            carried_out_by: Annotated[
                list[Person],
                RelationConfig(
                    subclasses_parent_fields=[
                        FieldSubclassing(
                            field_name="concerns", field_on_model=Statement
                        )
                    ]
                ),
            ]

    absorbed = changes(separate, narrowing)
    removed = [c for c in absorbed.changes if c.kind == "RemoveField"]
    assert [(c.model, c.name, c.absorbed, c.safety) for c in removed] == [
        ("Action", "concerns", True, "safe")
    ]
    back = changes(narrowing, separate)
    added = [c for c in back.changes if c.kind == "AddField"]
    assert [(c.model, c.name, c.from_narrowing, c.safety) for c in added] == [
        ("Action", "concerns", True, "safe")
    ]


@no_type_check
def test_literals_removed_from_one_model_are_not_moved_into_another_models_embedded_object():
    from pangloss_models.migrations import LiteralsToEmbedded

    def before():
        class Letter(Document):
            when: str

        class Statement(Document):
            text: str

    def after():
        class Date(Embedded):
            when: str

        class Letter(Document):
            pass

        class Statement(Document):
            text: str
            date: Date

    found = changes(before, after)
    assert not [c for c in found.changes if isinstance(c, LiteralsToEmbedded)]
    assert ("Letter", "when") in [
        (c.model, c.name) for c in found.changes if c.kind == "RemoveField"
    ]


@no_type_check
def test_a_new_class_below_a_wrapper_widens_the_fields_that_name_the_wrapper():
    """(a field takes the classes below the wrapper it names:
    implementation_docs/reified-relation-inheritance-plan.md)"""

    def before():
        class Person(Entity):
            pass

        class InRole[T](ReifiedRelation[T]):
            pass

        class Statement(Document):
            who: list[InRole[Person]]

    def with_a_class_below():
        class Person(Entity):
            pass

        class InRole[T](ReifiedRelation[T]):
            pass

        class Finer[T](InRole[T]):
            fine: int = 0

        class Statement(Document):
            who: list[InRole[Person]]

    wide = one(changes(before, with_a_class_below), AlterRelationTarget)
    assert (wide.model, wide.name) == ("Statement", "who")
    assert wide.added == ["reifiedRelation:Finer[T=entity:Person]"]
    assert wide.removed == []
    assert wide.safety == "safe"
