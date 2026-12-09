"""Identifications that keep what the source wrote (`IdentificationFromText`, `IdentificationByToolchainFromText`), and
the checks at `initialise()` that a class of suggestion can become the class it names"""

import importlib
import warnings
from pathlib import Path
from uuid import uuid7

import pytest
from pangloss_core import ClientSettings
from pangloss_core import settings as core_settings
from pangloss_models import (
    Document,
    Entity,
    ModelRegistry,
    PanglossModelError,
    PanglossModelWarning,
    initialise,
)


@pytest.fixture(autouse=True)
def clear_registry():
    # (models initialised with a database module that needs no database)
    saved = core_settings.__dict__.get("SETTINGS")
    ClientSettings(INSTALLED_APPS=[], STORAGE="pangloss_sdk.storage:api")
    ModelRegistry._reset()
    yield
    ModelRegistry._reset()
    if saved is None:
        core_settings.__dict__.pop("SETTINGS", None)
    else:
        core_settings.SETTINGS = saved


def library():
    # (the registry was reset, and a module is only run once)
    import pangloss_library.models

    return importlib.reload(pangloss_library.models)


def initialised() -> list[warnings.WarningMessage]:
    """`initialise()`, and the warnings of the models it gave"""
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", PanglossModelWarning)
        initialise()
    return [w for w in caught if issubclass(w.category, PanglossModelWarning)]


def test_the_two_classes_are_generated_and_keep_the_text():
    lib = library()

    class Person(Entity):
        pass

    class Statement(Document):
        by: lib.Identification[Person]  # ty: ignore[invalid-type-form]

    assert not initialised()
    john = {"type": "Person", "id": uuid7()}
    made = Statement.Create(
        label="S",
        by={"type": "IdentificationFromText", "text": "Jon", "target": [john]},
    )
    assert (made.by.type, made.by.text) == ("IdentificationFromText", "Jon")
    suggested = Statement.Create(
        label="S",
        by={
            "type": "IdentificationByToolchainFromText",
            "text": "Jon",
            "target": [john],
            "identified_by": "extractor",
        },
    )
    assert (suggested.by.type, suggested.by.text) == (
        "IdentificationByToolchainFromText",
        "Jon",
    )
    view = lib.IdentificationByToolchainFromText.View
    assert view.model_fields["text"].annotation is str
    assert lib.IdentificationFromText.View.model_fields["text"].annotation is str
    # (the text is needed)
    with pytest.raises(ValueError, match="text"):
        Statement.Create(
            label="S", by={"type": "IdentificationFromText", "target": [john]}
        )

    # confirmed, a suggestion with text becomes an identification with text
    assert (
        lib.confirmed_class_name(lib.IdentificationByToolchainFromText)
        == "IdentificationFromText"
    )
    # (each class of suggestion is read by its own label)
    from pangloss_models.indexes import indexed_classes

    assert {"IdentificationByToolchain", "IdentificationByToolchainFromText"} <= {
        model.__name__ for model in indexed_classes()
    }

    # the text of a suggestion is not changed in a form (the module shows it); a person's is a field of it
    from pangloss_interface.meta import export_definitions

    models = export_definitions()["models"]
    hidden = models["IdentificationByToolchainFromText"]["interfaceMeta"]["hideOnForms"]
    assert "text" in hidden
    assert (
        "text" not in models["IdentificationFromText"]["interfaceMeta"]["hideOnForms"]
    )


def test_a_confirmed_class_that_needs_a_field_the_suggestion_lacks_is_refused():
    lib = library()

    class Reading[T](lib.Identification[T]):
        folio: str

    class SuggestedReading[T](lib.IdentificationByToolchain[T]):
        confirmed_as = Reading

    with pytest.raises(
        PanglossModelError,
        match=r"SuggestedReading: a confirmed SuggestedReading becomes a Reading, whose field 'folio' has no "
        r"default and is not a field of SuggestedReading .*give SuggestedReading the field 'folio', or give "
        r"Reading.folio a default",
    ):
        initialise()


def test_a_field_the_two_type_differently_is_refused():
    lib = library()

    class Reading[T](lib.Identification[T]):
        note: str | None = None

    class SuggestedReading[T](lib.IdentificationByToolchain[T]):
        confirmed_as = Reading
        note: int | None = None

    with pytest.raises(
        PanglossModelError,
        match=r"SuggestedReading: the field 'note' is `int \| None` in SuggestedReading and `str \| None` in "
        r"Reading, .*declare 'note' with the same type in both",
    ):
        initialise()


def test_a_field_with_a_default_that_the_suggestion_lacks_is_accepted():
    lib = library()

    class Person(Entity):
        pass

    class Reading[T](lib.Identification[T]):
        folio: str | None = None
        checked: bool = False

    class SuggestedReading[T](lib.IdentificationByToolchain[T]):
        confirmed_as = Reading
        # (of the suggestion only: not kept, and not compared)
        model: int | None = None

    class Statement(Document):
        by: Reading[Person] | SuggestedReading[Person]  # ty: ignore[invalid-type-form]

    assert not initialised()
    assert lib.confirmed_class_name(SuggestedReading) == "Reading"


def test_a_field_that_takes_a_suggestion_and_not_what_it_becomes_is_warned_of_once():
    lib = library()

    class Person(Entity):
        pass

    class Statement(Document):
        only_suggested: lib.IdentificationByToolchain[Person]  # ty: ignore[invalid-type-form]
        both: Person | lib.Identification[Person]  # ty: ignore[invalid-type-form]
        # (the two that keep the text: what it becomes is taken)
        from_text: (
            lib.IdentificationFromText[Person]  # ty: ignore[invalid-type-form]
            | lib.IdentificationByToolchainFromText[Person]  # ty: ignore[invalid-type-form]
        )

    class Longer(Statement):
        pass

    caught = initialised()
    assert len(caught) == 1, [str(w.message) for w in caught]
    warning = caught[0].message
    assert isinstance(warning, PanglossModelWarning)
    assert str(warning) == (
        "Statement.only_suggested takes a suggestion that it does not take once it is confirmed "
        "(IdentificationByToolchain becomes Identification; IdentificationByToolchainFromText becomes "
        "IdentificationFromText): confirming one would be refused. Add Identification to what 'only_suggested' "
        "takes"
    )
    # (at the field, for the language server)
    assert (warning.model, warning.member) == (Statement, "only_suggested")


def test_a_suggestion_inside_a_wrapper_is_checked_where_it_is():
    lib = library()

    class Person(Entity):
        pass

    class Statement(Document):
        suspect: lib.WeightedAlternative[  # ty: ignore[invalid-type-form]
            lib.IdentificationByToolchainFromText[Person]  # ty: ignore[invalid-type-form]
        ]

    (caught,) = initialised()
    assert "Add IdentificationFromText to what 'suspect' takes" in str(caught.message)


# What the language server is given for these: each refusal at what it is about, and its fix where there is one
# (each class here has a name of its own: the fixes find the class in this file by its name)


def _diagnostics() -> list:
    from pangloss_models.diagnostics import check_models

    return check_models()


def _line(number: int) -> str:
    return Path(__file__).read_text().splitlines()[number - 1]


def test_a_misspelt_confirmed_as_is_underlined_with_the_names_it_could_be():
    lib = library()

    class FolioReading[T](lib.Identification[T]):
        pass

    class SuggestedFolioReading[T](lib.IdentificationByToolchain[T]):
        confirmed_as = "FolioReadng"

    with pytest.raises(
        PanglossModelError,
        match=r"SuggestedFolioReading: confirmed_as names 'FolioReadng', which is not a model: name a subclass of "
        r"Identification\. Did you mean 'FolioReading'\?",
    ) as raised:
        initialise()
    assert raised.value.at_string.value == "FolioReadng"


def test_the_misspelt_name_is_underlined_and_the_closest_offered():
    lib = library()

    class LeafReading[T](lib.Identification[T]):
        pass

    class SuggestedLeafReading[T](lib.IdentificationByToolchain[T]):
        confirmed_as = "LeafReadng"

    (diagnostic,) = _diagnostics()
    assert _line(diagnostic.line)[diagnostic.column : diagnostic.end_column] == (
        '"LeafReadng"'
    )
    (fix,) = diagnostic.fixes
    assert fix.title == 'Change to "LeafReading"'
    (edit,) = fix.edits
    assert (edit.old_text, edit.new_text) == ('"LeafReadng"', '"LeafReading"')


def test_a_confirmed_as_that_is_no_identification_is_at_the_attribute_with_no_fix():
    lib = library()

    class SuggestedPlainReading[T](lib.IdentificationByToolchain[T]):
        confirmed_as = "WeightedAlternative"

    (diagnostic,) = _diagnostics()
    assert "which a confirmed suggestion cannot become" in diagnostic.message
    assert _line(diagnostic.line).strip() == 'confirmed_as = "WeightedAlternative"'
    assert _line(diagnostic.line)[diagnostic.column : diagnostic.end_column] == (
        "confirmed_as"
    )
    assert diagnostic.fixes == ()


def test_a_field_the_suggestion_lacks_is_fixed_by_adding_it_as_the_confirmed_class_has_it():
    lib = library()

    class ShelfReading[T](lib.Identification[T]):
        shelf: str

    class SuggestedShelfReading[T](lib.IdentificationByToolchain[T]):
        confirmed_as = ShelfReading

    (diagnostic,) = _diagnostics()
    assert "whose field 'shelf' has no default" in diagnostic.message
    # (at the class: it has no such field)
    assert "class SuggestedShelfReading" in _line(diagnostic.line)
    (fix,) = diagnostic.fixes
    assert fix.title == "Add `shelf: str`, as ShelfReading declares it"
    (edit,) = fix.edits
    assert _line(edit.line).strip() == "confirmed_as = ShelfReading"
    assert (edit.column, edit.end_line, edit.end_column) == (
        len(_line(edit.line)),
        edit.line,
        len(_line(edit.line)),
    )
    assert (edit.old_text, edit.new_text) == ("", "\n        shelf: str")


def test_a_field_typed_differently_is_fixed_by_the_type_of_the_confirmed_class():
    lib = library()

    class NoteReading[T](lib.Identification[T]):
        note: str | None = None

    class SuggestedNoteReading[T](lib.IdentificationByToolchain[T]):
        confirmed_as = NoteReading
        note: int | None = None

    (diagnostic,) = _diagnostics()
    assert _line(diagnostic.line).strip() == "note: int | None = None"
    (fix,) = diagnostic.fixes
    assert fix.title == "Change to `str | None`, as NoteReading declares it"
    (edit,) = fix.edits
    assert (edit.old_text, edit.new_text) == ("int | None", "str | None")


def test_a_field_with_a_name_the_suggestions_module_lacks_has_no_fix():
    lib = library()

    class PersonOfReading(Entity):
        pass

    class WitnessReading[T](lib.Identification[T]):
        # (a class declared in this function: the suggestion's module cannot import it)
        witness: PersonOfReading

    class SuggestedWitnessReading[T](lib.IdentificationByToolchain[T]):
        confirmed_as = WitnessReading

    (diagnostic,) = _diagnostics()
    assert "whose field 'witness' has no default" in diagnostic.message
    assert diagnostic.fixes == ()


def test_a_field_that_takes_a_suggestion_alone_is_fixed_by_adding_what_it_becomes():
    lib = library()

    class Writer(Entity):
        pass

    class Letter(Document):
        written_by: lib.IdentificationByToolchain[Writer]  # ty: ignore[invalid-type-form]

    (diagnostic,) = _diagnostics()
    assert diagnostic.severity == "warning"
    (fix,) = diagnostic.fixes
    assert fix.title == "Add Identification"
    (edit,) = fix.edits
    assert _line(edit.line)[: edit.column].endswith(
        "written_by: lib.IdentificationByToolchain[Writer]"
    )
    assert (edit.old_text, edit.new_text) == ("", " | lib.Identification[Writer]")


def test_what_the_added_field_needs_is_imported_by_the_fix():
    lib = library()

    class SuggestedTextReading[T](lib.IdentificationByToolchain[T]):
        confirmed_as = "IdentificationFromText"

    (diagnostic,) = _diagnostics()
    (fix,) = diagnostic.fixes
    assert fix.title == (
        'Add `text: Annotated[str, Searchable(of="target")]`, as IdentificationFromText declares it'
    )
    imports, edit = fix.edits
    # (at the start of the line after the last import of this file)
    assert (imports.column, imports.end_line, imports.old_text) == (0, imports.line, "")
    assert _line(imports.line - 1) == ")" and _line(imports.line) == ""
    assert imports.new_text == (
        "from typing import Annotated\nfrom pangloss_models import Searchable\n"
    )
    assert edit.new_text == '\n        text: Annotated[str, Searchable(of="target")]'
