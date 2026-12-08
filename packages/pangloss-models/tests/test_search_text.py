"""What the models say of search text (`pangloss_models.search_text`, implementation_docs/search-text.md, step 1): the
own fields of a class and the text a node keeps of them, the classes that say text of entities and which entities, the
classes a search of which reads more than labels, the heads that can hold a node that says text, the digest, and the
export. The refusals at `initialise()` are in `test_searchable_marker.py`"""

from typing import Annotated, no_type_check

import pytest
from pangloss_models import (
    Conjunction,
    Document,
    Entity,
    ReifiedRelation,
    Searchable,
    SemanticSpace,
    Trait,
    export_models,
    initialise,
)
from pangloss_models.autocomplete import search_words
from pangloss_models.search_text import (
    Says,
    classes_with_own_fields,
    clear,
    digest,
    has_search_text,
    holding_heads,
    own_fields,
    own_text,
    said_of,
    says_of,
    target_classes,
    words,
)
from pangloss_testing.kept_models import kept

# (the tests share the models of `build()`: `pangloss_testing.kept_models`)
pytestmark = pytest.mark.kept_models


class Names(dict):
    __getattr__ = dict.__getitem__


@no_type_check
def build() -> Names:
    class Agent(Trait):
        pass

    class Vessel(Trait):
        pass

    class Readable(Trait):
        pass

    class Person(Entity, Agent):
        aliases: Annotated[list[str], Searchable()] = []
        nickname: Annotated[str | None, Searchable()] = None

    class Noble(Person):
        title: Annotated[str | None, Searchable()] = None

    class Group(Entity, Agent):
        pass

    class Place(Entity):
        pass

    # (no text of its own, nothing says text of it)
    class Ship(Entity, Vessel):
        pass

    # (a parent with nothing, whose subclass has text of its own)
    class Thing(Entity):
        pass

    class Book(Thing, Readable):
        titles: Annotated[set[str], Searchable()] = set()

    # (an entity that says text of another entity it relates to)
    class Horse(Entity):
        owner: Person | None = None
        owner_name: Annotated[str | None, Searchable(of="owner")] = None

    class InRole[T](ReifiedRelation[T]):
        role: str | None = None

    class IdentificationFromText[T](ReifiedRelation[T]):
        text: Annotated[str, Searchable(of="target")]

    class Alternative[T](Conjunction):
        options: list[T]

    class Denied[T](SemanticSpace[T]):
        pass

    class Source(Document):
        incipit: Annotated[str, Searchable()] = ""

    class Statement(Document):
        pass

    class Naming(Statement):
        named: Person
        title: Annotated[str | None, Searchable(of="named")] = None
        first_name: Annotated[str | None, Searchable(of="named")] = None
        family_name: Annotated[str | None, Searchable(of="named")] = None

    class Appointment(Statement):
        appointee: list[InRole[Person]]
        # (the text of an item itself and of the entity at once: two markers)
        note: Annotated[str | None, Searchable(), Searchable("appointee")] = None

    class Meeting(Statement):
        met: list[Alternative[Group | Place]]
        said: Annotated[str | None, Searchable(of="met")] = None

    # (holds a naming two levels down: a space, then the statement)
    class Report(Document):
        hearsay: list[Denied[Statement]]

    class Archive(Document):
        reports: list[Report]

    class Factoid(Document):
        identified: list[IdentificationFromText[Alternative[Person | Group]]]

    class Letter(Document):
        addressed: list[IdentificationFromText[Place]]

    class Plain(Document):
        text: str = ""

    initialise(bind_database=False)
    return Names(locals())


@pytest.fixture
def m():
    return kept(build)


# --- own text ---------------------------------------------------------------------------------------------------------


def test_own_fields_are_those_marked_searchable_with_those_inherited(m):
    assert own_fields(m.Person) == ("aliases", "nickname")
    assert own_fields(m.Noble) == ("aliases", "nickname", "title")
    assert own_fields(m.Book) == ("titles",)
    assert own_fields(m.Appointment) == ("note",)
    # (text said of an entity is not the item's own)
    assert own_fields(m.Naming) == ()
    assert own_fields(m.Plain) == ()


def test_the_classes_with_own_fields_are_the_node_classes_that_have_some(m):
    # (by name; a parent with none, and a trait, are not among them)
    assert classes_with_own_fields() == [
        m.Appointment,
        m.Book,
        m.Noble,
        m.Person,
        m.Source,
    ]


def test_own_text_is_the_distinct_folded_words_of_the_fields_in_the_order_met(m):
    assert (
        own_text(
            m.Noble,
            {
                "aliases": ["Zürich", "Karl der Große"],
                "nickname": "ZURICH, karl!",
                "title": "Graf von Straße",
            },
        )
        == "zurich karl der grosse graf von strasse"
    )


def test_own_text_reads_lists_sets_and_none_and_leaves_out_other_fields(m):
    assert own_text(m.Person, {"aliases": [], "nickname": None}) is None
    assert own_text(m.Person, {}) is None
    assert own_text(m.Person, {"label": "Somebody", "aliases": ["Hans"]}) == "hans"
    assert own_text(m.Book, {"titles": {"Liber"}}) == "liber"
    assert own_text(m.Plain, {"text": "anything"}) is None
    # (punctuation only: no word)
    assert own_text(m.Person, {"nickname": "--- ?!"}) is None


def test_a_value_that_is_not_text_is_an_error_not_a_word(m):
    with pytest.raises(TypeError, match="nickname"):
        own_text(m.Person, {"nickname": 12})


def test_words_are_cut_as_a_search_cuts_them_so_a_search_finds_each(m):
    long = "a" * 60
    text = own_text(
        m.Person, {"aliases": ["O'Brien-Smith", "Ærø", f"{long} x"], "nickname": None}
    )
    assert text == f"o brien smith aero {long} x"
    # (kept whole: Memgraph's index keeps no word of 40 bytes or more, as for a label)
    assert long in text.split(" ")
    # (the words a search of the text itself would look for are the words kept)
    assert text is not None and search_words(text) == text.split(" ")


def test_words_are_distinct_in_the_order_first_met():
    assert words(["Karl der Große", "karl", "", "Der Kahle"]) == [
        "karl",
        "der",
        "grosse",
        "kahle",
    ]


# --- text said of entities --------------------------------------------------------------------------------------------


def test_says_of_lists_each_class_and_relation_with_the_entities_it_reaches(m):
    assert says_of() == [
        Says("Appointment", ("note",), "appointee", ("Noble", "Person")),
        Says("Horse", ("owner_name",), "owner", ("Noble", "Person")),
        Says(
            "IdentificationFromText",
            ("text",),
            "target",
            ("Group", "Noble", "Person", "Place"),
        ),
        Says("Meeting", ("said",), "met", ("Group", "Place")),
        Says(
            "Naming",
            ("title", "first_name", "family_name"),
            "named",
            ("Noble", "Person"),
        ),
    ]


def test_a_plain_statement_says_text_of_what_its_relation_names(m):
    (naming,) = [s for s in says_of() if s.model == "Naming"]
    assert naming.relation == "named"
    assert naming.fields == ("title", "first_name", "family_name")
    # (a subclass of the class it names is a target too)
    assert naming.targets == ("Noble", "Person")


def test_through_a_reified_relation_and_through_a_conjunction(m):
    by_model = {s.model: s for s in says_of()}
    assert by_model["Appointment"].targets == ("Noble", "Person")
    assert by_model["Meeting"].targets == ("Group", "Place")


def test_a_generic_wrapper_says_text_of_what_each_use_gives_its_type_variable(m):
    (identification,) = [s for s in says_of() if s.model == "IdentificationFromText"]
    assert identification.relation == "target"
    # (from `Factoid`, through an alternative, and from `Letter`)
    assert identification.targets == ("Group", "Noble", "Person", "Place")
    assert said_of(m.IdentificationFromText) == {"target": ("text",)}


def test_a_field_with_both_markers_is_own_text_and_text_said_of_an_entity(m):
    assert "note" in own_fields(m.Appointment)
    assert said_of(m.Appointment) == {"appointee": ("note",)}


def test_target_classes_are_every_entity_class_text_is_said_of(m):
    assert target_classes() == {"Group", "Noble", "Person", "Place"}


# --- which classes a search of reads more than labels -----------------------------------------------------------------


def test_has_search_text_for_a_class_with_own_text_or_one_text_is_said_of(m):
    assert has_search_text(m.Person)
    assert has_search_text(m.Noble)
    assert has_search_text(m.Group)
    assert has_search_text(m.Place)
    assert has_search_text(m.Source)
    assert not has_search_text(m.Ship)
    assert not has_search_text(m.Plain)
    # (a statement says text of others, and has none of its own)
    assert not has_search_text(m.Naming)


def test_has_search_text_for_a_parent_or_a_trait_whose_class_below_has_it(m):
    assert has_search_text(m.Thing)
    assert has_search_text(m.Readable)
    assert has_search_text(m.Agent)
    assert has_search_text(m.Statement)  # (`Appointment.note`)
    assert not has_search_text(m.Vessel)


# --- which heads can hold what says text of an entity -----------------------------------------------------------------


def test_holding_heads_are_the_heads_whose_tree_can_hold_a_node_that_says_text(m):
    assert holding_heads() == {
        # (a statement that says it, as a head)
        "Naming",
        "Appointment",
        "Meeting",
        # (an entity that says it of another)
        "Horse",
        # (a space, then a naming: two levels down; and a report below that)
        "Report",
        "Archive",
        # (a generic wrapper that says it, and one through an alternative)
        "Factoid",
        "Letter",
    }


# --- the digest -------------------------------------------------------------------------------------------------------


def test_the_digest_is_the_same_for_the_same_models(m):
    first = digest()
    assert len(first) == 64
    clear()
    assert digest() == first


# --- the export -------------------------------------------------------------------------------------------------------


def fields_of(exported: dict, name: str) -> dict:
    return {field["name"]: field for field in exported["models"][name]["fields"]}


def test_the_marker_is_exported_among_the_markers_of_its_field(m):
    exported = export_models()
    assert fields_of(exported, "Naming")["first_name"]["markers"] == [
        {
            "name": "Searchable",
            "searchable": True,
            "of": {"name": "named", "key": "named"},
        }
    ]
    assert fields_of(exported, "Appointment")["note"]["markers"] == [
        {"name": "Searchable", "searchable": True, "of": None},
        {
            "name": "Searchable",
            "searchable": True,
            "of": {"name": "appointee", "key": "appointee"},
        },
    ]
    # (a list says it too)
    assert fields_of(exported, "Person")["aliases"]["markers"] == [
        {"name": "Searchable", "searchable": True, "of": None}
    ]


def test_a_class_a_search_of_which_reads_more_than_labels_says_so(m):
    exported = export_models()["models"]
    # (a trait is not exported as a model)
    for name in ("Person", "Noble", "Group", "Place", "Thing", "Statement", "Source"):
        assert exported[name]["searchText"] is True, name
    for name in ("Ship", "Plain", "Naming"):
        assert "searchText" not in exported[name], name


def test_search_text_is_not_in_the_data_of_the_migrations_snapshot(m):
    from pangloss_models.migrations.snapshot import build_snapshot, data_view

    view = data_view(build_snapshot())
    assert all("searchText" not in model for model in view["models"].values())
    assert all(
        "markers" not in field
        for model in view["models"].values()
        for field in model["fields"]
    )
