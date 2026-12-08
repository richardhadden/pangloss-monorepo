"""`Searchable()` and `Searchable(of=...)` (`pangloss_models.markers`) checked at `initialise()`
(`initialise_models.check_searchable`): each refusal by its message, what is taken, and the digest of
`pangloss_models.search_text` changing with the declarations. What the models say is in `test_search_text.py`"""

import enum
from typing import Annotated, Literal, no_type_check
from uuid import UUID

import pytest
from annotated_types import MinLen
from pangloss_models import (
    AnnotatedValue,
    Computed,
    Conjunction,
    Document,
    Embedded,
    Entity,
    ModelRegistry,
    PanglossModelError,
    ReifiedRelation,
    Searchable,
    initialise,
)
from pangloss_models.search_text import digest, says_of
from pydantic import AnyHttpUrl


def refused(match: str) -> PanglossModelError:
    with pytest.raises(PanglossModelError, match=match) as raised:
        initialise(bind_database=False)
    return raised.value


@no_type_check
def declare_people():
    class Person(Entity):
        pass

    class Statement(Document):
        pass

    return Person, Statement


# --- the field ---------------------------------------------------------------------------------------------------------


@no_type_check
def test_text_a_list_of_text_and_optional_text_are_taken():
    Person, _ = declare_people()

    class Naming(Document):
        named: Person
        a: Annotated[str, Searchable(of="named")]
        b: Annotated[str | None, Searchable("named")] = None
        c: Annotated[list[str], Searchable()] = []
        d: Annotated[str, MinLen(2), Searchable()] = "xx"
        e: Annotated[list[str] | None, Searchable()] = None

    initialise(bind_database=False)
    assert Searchable("named") == Searchable(of="named")
    assert repr(Searchable()) == "Searchable()"
    assert repr(Searchable("named")) == "Searchable(of='named')"
    (says,) = says_of()
    assert says.fields == ("a", "b")


@no_type_check
def test_a_relation_is_refused():
    Person, _ = declare_people()

    class Naming(Document):
        named: Annotated[Person, Searchable()]

    refused(r"Naming\.named: Searchable is for a field of text .* this is a relation")


@no_type_check
def test_an_embedded_object_is_refused():
    class Date(Embedded):
        text: str = ""

    class Event(Document):
        when: Annotated[Date, Searchable()]

    refused(
        r"Event\.when: .* holds an embedded object\. Put it on the fields of text of Date"
    )


@no_type_check
def test_a_computed_field_is_refused():
    class Event(Document):
        summary: Annotated[str, Computed(), Searchable()] = ""

    refused(r"Event\.summary: Searchable is not for a field the server computes")


@no_type_check
def test_an_annotated_value_is_refused_for_now():
    class WithCertainty[T](AnnotatedValue[T]):
        certainty: int = 1

    class Event(Document):
        called: Annotated[WithCertainty[str], Searchable()]

    refused(r"Event\.called: Searchable is not supported on an annotated value")


class Colour(enum.Enum):
    RED = "red"


@pytest.mark.parametrize(
    "annotation",
    [int, UUID, AnyHttpUrl, Colour, Literal["a", "b"], list[int], bool | None],
    ids=["int", "uuid", "url", "enum", "literal", "list-of-int", "optional-bool"],
)
@no_type_check
def test_what_is_not_text_is_refused(annotation):
    class Event(Document):
        value: Annotated[annotation, Searchable()]

    refused(
        r"Event\.value: Searchable is for a field of text .* Take Searchable off it"
    )


@no_type_check
def test_the_same_marker_twice_is_refused():
    Person, _ = declare_people()

    class Naming(Document):
        named: Person
        name: Annotated[str, Searchable(of="named"), Searchable(of="named")]

    refused(r"Naming\.name is marked Searchable\(of='named'\) twice")


# --- what `of` names ---------------------------------------------------------------------------------------------------


@no_type_check
def test_of_a_field_the_class_has_not_is_refused_with_the_closest_name():
    Person, _ = declare_people()

    class Naming(Document):
        named: Person
        name: Annotated[str, Searchable(of="naemd")]

    error = refused(r"Naming has no field 'naemd'.* Did you mean 'named'\?")
    assert error.at_string is not None
    assert error.at_string.value == "naemd"
    assert "named" in error.at_string.candidates


@no_type_check
def test_of_a_field_that_is_not_a_relation_is_refused():
    class Naming(Document):
        other: str = ""
        name: Annotated[str, Searchable(of="other")]

    refused(r"Naming\.other is not a relation")


@no_type_check
def test_of_a_relation_to_documents_alone_is_refused():
    _, Statement = declare_people()

    class Note(Document):
        about: list[Statement]
        text: Annotated[str, Searchable(of="about")]

    refused(r"Note\.about reaches no entity \(only documents\)")


@no_type_check
def test_of_an_inherited_relation_is_taken_and_a_class_below_has_its_own_entry():
    Person, Statement = declare_people()

    class Naming(Statement):
        named: Person

    class FullNaming(Naming):
        name: Annotated[str, Searchable(of="named")]

    class Nickname(FullNaming):
        pass

    initialise(bind_database=False)
    assert [(s.model, s.relation) for s in says_of()] == [
        ("FullNaming", "named"),
        ("Nickname", "named"),
    ]


@no_type_check
def test_an_entity_may_say_text_of_another_entity():
    Person, _ = declare_people()

    class Horse(Entity):
        owner: Person | None = None
        owner_name: Annotated[str | None, Searchable(of="owner")] = None

    initialise(bind_database=False)
    assert [s.model for s in says_of()] == ["Horse"]


# --- a generic wrapper ------------------------------------------------------------------------------------------------


@no_type_check
def test_a_use_of_a_generic_wrapper_whose_marked_relation_reaches_no_entity_is_refused():
    Person, Statement = declare_people()

    class IdentificationFromText[T](ReifiedRelation[T]):
        text: Annotated[str, Searchable(of="target")]

    class Alternative[T](Conjunction):
        options: list[T]

    class Factoid(Document):
        fine: list[IdentificationFromText[Alternative[Person]]]
        wrong: list[IdentificationFromText[Statement]]

    refused(
        r"Factoid\.wrong: the IdentificationFromText of this field reaches no entity through its `target`, and "
        r"IdentificationFromText\.text is Searchable\(of='target'\)"
    )


@no_type_check
def test_a_generic_wrapper_no_class_uses_says_nothing():
    class IdentificationFromText[T](ReifiedRelation[T]):
        text: Annotated[str, Searchable(of="target")]

    initialise(bind_database=False)
    assert says_of() == []


# --- the digest -------------------------------------------------------------------------------------------------------


@no_type_check
def declare_for_digest(marked: bool) -> None:
    class Person(Entity):
        pass

    class Naming(Document):
        named: Person
        first: Annotated[str | None, Searchable(of="named")] = None
        if marked:
            last: Annotated[str | None, Searchable(of="named")] = None
        else:
            last: str | None = None

    initialise(bind_database=False)


def test_the_digest_changes_when_a_marker_is_added_and_is_the_same_otherwise():
    declare_for_digest(marked=False)
    before = digest()
    ModelRegistry._reset()
    declare_for_digest(marked=False)
    assert digest() == before
    ModelRegistry._reset()
    declare_for_digest(marked=True)
    assert digest() != before
