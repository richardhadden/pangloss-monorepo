"""Meta slots: a setting that an optional package keeps on a model class (`pangloss_models.meta_slots`)"""

import warnings
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar

import pytest
from pangloss_models import (
    Conjunction,
    Document,
    EdgeModel,
    Embedded,
    Entity,
    PanglossMetaError,
    PanglossModelWarning,
    ReifiedRelation,
    SemanticSpace,
    initialise,
    meta_slots,
    register_meta_slot,
)
from pangloss_models.diagnostics import FIXES
from pangloss_models.meta_slots import declared_slots


@dataclass(frozen=True)
class ColourMeta:
    colour: str = "none"


@dataclass(frozen=True)
class OtherMeta:
    size: int = 0


@pytest.fixture(autouse=True)
def slots():
    before = dict(meta_slots._slots)
    yield
    meta_slots._slots.clear()
    meta_slots._slots.update(before)


def test_a_slot_set_on_a_class_is_the_object_on_the_class():
    register_meta_slot("_colour_meta", ColourMeta)
    value = ColourMeta("red")

    class Person(Entity):
        _colour_meta = value

    assert Person._colour_meta is value
    assert declared_slots(Person) == {"_colour_meta"}


def test_a_subclass_inherits_the_nearest_parents_and_may_replace_it():
    register_meta_slot("_colour_meta", ColourMeta)

    class Person(Entity):
        _colour_meta = ColourMeta("red")

    class Student(Person):
        pass

    class Postgraduate(Student):
        pass

    class Teacher(Person):
        _colour_meta = ColourMeta("blue")

    class Governor(Teacher):
        pass

    assert Student._colour_meta == ColourMeta("red")
    assert Postgraduate._colour_meta == ColourMeta("red")
    assert Teacher._colour_meta == ColourMeta("blue")
    assert Governor._colour_meta == ColourMeta("blue")
    # (only the class that says it declares it)
    assert declared_slots(Student) == frozenset()
    assert declared_slots(Postgraduate) == frozenset()
    assert declared_slots(Teacher) == {"_colour_meta"}
    assert declared_slots(Governor) == frozenset()


def test_a_parent_with_no_value_does_not_hide_another_parents():
    register_meta_slot("_colour_meta", ColourMeta)

    class PhysicalObject(Entity):
        pass

    class Text(Entity):
        _meta = Entity.Meta(abstract=True)
        _colour_meta = ColourMeta("red")

    class Book(PhysicalObject, Text):
        pass

    assert Book._colour_meta == ColourMeta("red")
    assert declared_slots(Book) == frozenset()


def test_a_class_with_no_value_anywhere_has_none():
    register_meta_slot("_colour_meta", ColourMeta)

    class Place(Entity):
        pass

    assert Place._colour_meta is None
    assert declared_slots(Place) == frozenset()


def test_a_subclass_of_an_inheriting_class_that_repeats_the_same_value_declares_it():
    register_meta_slot("_colour_meta", ColourMeta)
    value = ColourMeta("red")

    class Person(Entity):
        _colour_meta = value

    class Student(Person):
        _colour_meta = value

    assert declared_slots(Student) == {"_colour_meta"}


def test_a_slot_written_as_a_class_variable_is_the_classs_own():
    register_meta_slot("_colour_meta", ColourMeta)
    value = ColourMeta("red")

    class Person(Entity):
        _colour_meta: ClassVar[ColourMeta] = value

    class Student(Person):
        pass

    class Teacher(Person):
        _colour_meta: ClassVar[ColourMeta] = ColourMeta("blue")

    class Governor(Teacher):
        _colour_meta = ColourMeta("green")

    assert Person._colour_meta is value
    assert Student._colour_meta is value
    assert Teacher._colour_meta == ColourMeta("blue")
    assert Governor._colour_meta == ColourMeta("green")
    assert declared_slots(Person) == {"_colour_meta"}
    assert declared_slots(Student) == frozenset()
    assert declared_slots(Teacher) == {"_colour_meta"}
    assert declared_slots(Governor) == {"_colour_meta"}

    # (applying the slot again, as registering it again does, keeps each class's own and inherited values)
    register_meta_slot("_colour_meta", ColourMeta)
    assert Person._colour_meta is value
    assert Student._colour_meta is value
    assert declared_slots(Student) == frozenset()


def test_a_class_variable_slot_registered_after_the_class_is_applied_to_it():
    class Person(Entity):
        _colour_meta: ClassVar[ColourMeta] = ColourMeta("red")

    class Student(Person):
        pass

    class Negative[T](SemanticSpace[T]):
        _colour_meta: ClassVar[ColourMeta] = ColourMeta("grey")

    register_meta_slot("_colour_meta", ColourMeta)

    assert Person._colour_meta == ColourMeta("red")
    assert Student._colour_meta == ColourMeta("red")
    assert declared_slots(Person) == {"_colour_meta"}
    assert declared_slots(Student) == frozenset()
    assert Negative[Person]._colour_meta == ColourMeta("grey")
    assert declared_slots(Negative[Person]) == frozenset()


def test_a_class_variable_of_the_wrong_type_is_refused():
    register_meta_slot("_colour_meta", ColourMeta)
    with pytest.raises(
        PanglossMetaError, match="Person._colour_meta must be a ColourMeta"
    ):

        class Person(Entity):
            _colour_meta: ClassVar[str] = "red"


def test_a_value_of_the_wrong_type_is_refused_when_the_class_is_made():
    register_meta_slot("_colour_meta", ColourMeta)
    with pytest.raises(
        PanglossMetaError, match="Person._colour_meta must be a ColourMeta"
    ):

        class Person(Entity):
            _colour_meta = "red"  # type: ignore[assignment]


def test_a_slot_registered_after_models_exist_is_applied_to_them():
    class Person(Entity):
        _colour_meta = ColourMeta("red")

    class Student(Person):
        pass

    class Place(Entity):
        pass

    register_meta_slot("_colour_meta", ColourMeta)

    assert Person._colour_meta == ColourMeta("red")
    assert Student._colour_meta == ColourMeta("red")
    assert Place._colour_meta is None
    assert declared_slots(Person) == {"_colour_meta"}
    assert declared_slots(Student) == frozenset()


def test_an_unregistered_slot_is_left_alone():
    class Person(Entity):
        _colour_meta = ColourMeta("red")

    assert declared_slots(Person) == frozenset()
    assert Person.__private_attributes__["_colour_meta"].default == ColourMeta("red")


def test_two_slots_are_independent():
    register_meta_slot("_colour_meta", ColourMeta)
    register_meta_slot("_size_meta", OtherMeta)

    class Person(Entity):
        _colour_meta = ColourMeta("red")

    class Student(Person):
        _size_meta = OtherMeta(3)

    assert Student._colour_meta == ColourMeta("red")
    assert Student._size_meta == OtherMeta(3)
    assert Person._size_meta is None
    assert declared_slots(Student) == {"_size_meta"}


def test_a_generic_parametrisation_inherits_the_slot():
    from pangloss_models import SemanticSpace

    register_meta_slot("_colour_meta", ColourMeta)

    class Negative[T](SemanticSpace[T]):
        _colour_meta = ColourMeta("grey")

    class Person(Entity):
        pass

    assert Negative[Person]._colour_meta == ColourMeta("grey")
    assert declared_slots(Negative[Person]) == frozenset()


@pytest.mark.parametrize("kind", [Document, Entity, Embedded, EdgeModel, Conjunction])
def test_every_kind_of_class_takes_a_slot(kind):
    register_meta_slot("_colour_meta", ColourMeta)

    class Thing(kind):  # type: ignore[valid-type, misc]
        _colour_meta = ColourMeta("red")

    class Sub(Thing):
        pass

    assert Thing._colour_meta == ColourMeta("red")
    assert Sub._colour_meta == ColourMeta("red")


def test_generic_kinds_take_a_slot():
    register_meta_slot("_colour_meta", ColourMeta)

    class Relation[T](ReifiedRelation[T]):
        _colour_meta = ColourMeta("red")

    class Space[T](SemanticSpace[T]):
        _colour_meta = ColourMeta("blue")

    assert Relation._colour_meta == ColourMeta("red")
    assert Space._colour_meta == ColourMeta("blue")


@pytest.mark.parametrize("name", ["colour", "_colour", "colour_meta", "_meta"])
def test_a_name_that_is_not_a_slot_name_is_refused(name):
    with pytest.raises(PanglossMetaError):
        register_meta_slot(name, ColourMeta)


def test_a_name_used_by_another_class_is_refused_but_repeating_it_is_not():
    register_meta_slot("_colour_meta", ColourMeta)
    register_meta_slot("_colour_meta", ColourMeta)
    with pytest.raises(PanglossMetaError, match="already used"):
        register_meta_slot("_colour_meta", OtherMeta)


def test_slots_are_kept_when_the_registry_is_reset():
    from pangloss_models import ModelRegistry

    register_meta_slot("_colour_meta", ColourMeta)
    ModelRegistry._reset()
    assert "_colour_meta" in meta_slots.meta_slots()


# What `initialise()` says of a name shaped like a slot that no slot is registered for


def _slot_warnings() -> list[PanglossModelWarning]:
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", PanglossModelWarning)
        initialise()
    return [w.message for w in caught if isinstance(w.message, PanglossModelWarning)]


def test_a_misspelt_slot_is_warned_of_at_initialise_with_the_nearest_name():
    register_meta_slot("_colour_meta", ColourMeta)

    class MisspeltPerson(Entity):
        _colur_meta = ColourMeta("red")

    (warning,) = _slot_warnings()
    assert str(warning) == (
        "MisspeltPerson._colur_meta is shaped like a meta slot, but no slot of that name is registered, so nothing "
        "reads it (it is a test_meta_slots.ColourMeta). Did you mean '_colour_meta'? If it is the setting of an "
        "app, the app may not be installed (INSTALLED_APPS) or not imported before initialise()"
    )
    assert (warning.model, warning.member, warning.fix) == (
        MisspeltPerson,
        "_colur_meta",
        "meta_slot_name",
    )


def test_the_fix_renames_the_attribute_to_the_slot():
    register_meta_slot("_colour_meta", ColourMeta)

    class RenamedPerson(Entity):
        _colur_meta = ColourMeta("red")

    (warning,) = _slot_warnings()
    fix = FIXES["meta_slot_name"](RenamedPerson, warning.member)
    assert fix is not None and fix.title == "Change to `_colour_meta`"
    (edit,) = fix.edits
    assert edit.file == __file__
    assert (edit.old_text, edit.new_text) == ("_colur_meta", "_colour_meta")
    line = Path(__file__).read_text().splitlines()[edit.line - 1]
    assert line[edit.column : edit.end_column] == "_colur_meta"


def test_the_slot_whose_class_the_value_is_comes_first_whatever_its_name():
    register_meta_slot("_colour_meta", ColourMeta)
    register_meta_slot("_size_meta", OtherMeta)

    class SizedPerson(Entity):
        _sise_meta = ColourMeta("red")

    (warning,) = _slot_warnings()
    assert "Did you mean '_colour_meta' or '_size_meta'?" in str(warning)


def test_a_name_close_to_no_slot_has_no_fix_and_says_the_app_may_not_be_installed():
    register_meta_slot("_colour_meta", ColourMeta)

    class UninstalledPerson(Entity):
        _widget_meta = OtherMeta(3)

    (warning,) = _slot_warnings()
    assert "Did you mean" not in str(warning)
    assert "the app may not be installed (INSTALLED_APPS)" in str(warning)
    assert warning.fix is None
    assert FIXES["meta_slot_name"](UninstalledPerson, warning.member) is None


def test_an_unregistered_slot_is_warned_of_once_at_the_class_that_sets_it():
    class Parent(Entity):
        _meta = Entity.Meta(abstract=True)
        _colour_meta = ColourMeta("red")

    class Child(Parent):
        pass

    class Grandchild(Child):
        pass

    class Space[T](SemanticSpace[T]):
        _colour_meta = ColourMeta("blue")

    class Holder(Document):
        thing: Space[Child]  # ty: ignore[invalid-type-form]

    found = _slot_warnings()
    assert sorted((w.model.__name__, w.member) for w in found) == [
        ("Parent", "_colour_meta"),
        ("Space", "_colour_meta"),
    ]


def test_an_unregistered_slot_written_as_a_class_variable_is_warned_of_once():
    register_meta_slot("_colour_meta", ColourMeta)

    class ClassVarPerson(Entity):
        _colur_meta: ClassVar[ColourMeta] = ColourMeta("red")

    class ClassVarStudent(ClassVarPerson):
        pass

    (warning,) = _slot_warnings()
    assert (warning.model, warning.member) == (ClassVarPerson, "_colur_meta")
    assert "Did you mean '_colour_meta'?" in str(warning)


def test_a_registered_slot_and_a_slot_registered_before_initialise_are_not_warned_of():
    register_meta_slot("_colour_meta", ColourMeta)

    class Person(Entity):
        _colour_meta = ColourMeta("red")
        # (not shaped like a slot)
        _private = 3

    class Place(Entity):
        _size_meta = OtherMeta(1)

    # (an app imported after the class, but before `initialise()`)
    register_meta_slot("_size_meta", OtherMeta)

    assert _slot_warnings() == []
    assert Place._size_meta == OtherMeta(1)
