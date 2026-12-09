"""The parts of `typestubs` that write a stub: how types are written, and what is kept of the source"""

import ast
import collections.abc
import enum
import types
import typing

import pytest
from pangloss_models.typestubs import (
    Stubifier,
    TypeRenderer,
    insert_source,
    is_in_environment,
    module_source_path,
    stub_path,
)

T = typing.TypeVar("T")


class Colour(enum.Enum):
    RED = "red"


def renderer(names=None) -> TypeRenderer:
    return TypeRenderer("here", names or {})


# --- types ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("annotation", "written"),
    [
        (None, "None"),
        (type(None), "None"),
        (int, "int"),
        (typing.Any, "typing.Any"),
        (T, "typing.Any"),
        (Ellipsis, "..."),
        (int | None, "int | None"),
        (typing.Optional[str], "str | None"),
        (list[int], "list[int]"),
        (dict[str, list[int]], "dict[str, list[int]]"),
        (tuple[int, ...], "tuple[int, ...]"),
        (typing.Annotated[int, "metadata"], "int"),
        (typing.Literal["a", 1], "typing.Literal['a', 1]"),
        # a list of arguments cannot be written
        (collections.abc.Callable[[int], str], "typing.Any"),
        # what is not found where it says it is cannot be named
        (list[type("Made", (), {})], "typing.Any"),
        (42, "typing.Any"),
    ],
)
def test_types_are_written_as_annotations(annotation, written):
    assert renderer().render(annotation) == written


def test_an_enum_member_in_a_literal_is_written_by_name_and_noted_as_an_import():
    rendered = TypeRenderer("here", {Colour: ("elsewhere", "Colour")})
    assert (
        rendered.render(typing.Literal[Colour.RED])
        == "typing.Literal[elsewhere.Colour.RED]"
    )
    assert "elsewhere" in rendered.imports

    # (one that cannot be named is not written)
    class Local(enum.Enum):
        A = 1

    assert renderer().render(typing.Literal[Local.A]) == "typing.Any"


def test_a_class_of_the_module_itself_is_not_imported():
    rendered = TypeRenderer("here", {Colour: ("here", "Colour")})
    assert rendered.render(Colour) == "Colour"
    assert rendered.imports == {"typing"}


def test_a_generic_alias_of_a_class_made_at_run_time_is_any():
    assert (
        renderer().render(types.GenericAlias(type("Made", (), {}), (int,)))
        == "typing.Any"
    )


def test_the_bases_of_a_class_that_cannot_be_named_are_replaced_by_its_ancestors():
    class Parent:
        pass

    class Made(Parent):
        pass

    rendered = TypeRenderer("here", {Parent: ("here", "Parent")})
    assert rendered.base_names(Made) == ["Parent"]


def test_a_class_made_for_a_use_of_a_generic_is_not_named_and_its_bases_are_written_instead():
    # (`pangloss-derived` makes `ReifiedRelation[T].Template`: `A[B].C` is no type expression)
    class Parent:
        pass

    class Made(Parent):
        pass

    class Child(Made):
        pass

    rendered = TypeRenderer(
        "here",
        {
            Parent: ("here", "Parent"),
            Made: ("here", "ReifiedRelation[TypeVar].Template"),
        },
    )
    assert rendered.class_name(Made) is None
    assert rendered.render(Made) == "typing.Any"
    assert rendered.base_names(Child) == ["Parent"]


def test_a_class_with_no_nameable_base_is_a_base_model():
    class Made:
        pass

    rendered = renderer()
    assert rendered.base_names(Made) == ["pydantic.BaseModel"]
    assert "import pydantic" in rendered.import_lines()


# --- the source of a module ----------------------------------------------------------------------


def stubbed(source: str) -> str:
    stubifier = Stubifier(renderer(), {})
    tree = ast.parse(source)
    return ast.unparse(ast.fix_missing_locations(stubifier.module(tree)))


def test_function_bodies_are_dropped_and_annotated_values_kept_only_if_they_say_something():
    stub = stubbed(
        """
import os
from typing import TypeVar

T = TypeVar("T")
ALIAS = int | None
TIMEOUT = 30

def work(a: int) -> int:
    return a + 1

async def later():
    await something()

class Config:
    name: str = "x"
    size: int = compute()
    field: int = Field(default=3)
    COLOUR = "red"
    other = compute()
    a, b = 1, 2

    def method(self):
        return 1
"""
    )
    assert "import os" in stub
    assert "T = TypeVar('T')" in stub
    assert "ALIAS = int | None" in stub
    assert "TIMEOUT = 30" in stub
    assert "return" not in stub and "await" not in stub
    assert "def work(a: int) -> int:\n    ..." in stub
    assert "async def later():\n    ..." in stub
    assert "name: str = 'x'" in stub
    assert "size: int = ..." in stub
    assert "field: int = Field(default=3)" in stub
    assert "COLOUR = 'red'" in stub
    assert "other = ..." in stub
    assert "a, b" not in stub


def test_conditions_and_alternative_imports_are_kept_as_they_are():
    stub = stubbed(
        """
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from a import B
else:
    B = None

try:
    import fast
except ImportError:
    import slow
else:
    import extra

print("not a declaration")
x.y = 1
"""
    )
    assert "if TYPE_CHECKING:\n    from a import B" in stub
    assert "import fast" in stub and "import slow" in stub and "import extra" in stub
    assert "print" not in stub
    assert "x.y" not in stub


def test_an_if_with_nothing_to_keep_is_given_an_ellipsis():
    assert "if flag:\n    ..." in stubbed("if flag:\n    print(1)\n")


def test_a_class_with_nothing_in_it_has_an_ellipsis():
    assert "class Empty:\n    ..." in stubbed("class Empty:\n    pass\n")


def test_source_is_put_in_place_of_a_line_that_is_only_its_placeholder():
    code = "class A:\n    x: int\n    __here__\n    y: int"
    assert insert_source(code, "__here__", "def f(): ...\n\nz: str") == (
        "class A:\n    x: int\n    def f(): ...\n\n    z: str\n    y: int"
    )
    with pytest.raises(ValueError, match="No place"):
        insert_source(code, "__nowhere__", "x")


def test_a_module_with_no_python_source_has_no_stub(tmp_path):
    module = types.ModuleType("nowhere")
    with pytest.raises(ValueError, match="no Python source"):
        module_source_path(module)
    module.__file__ = str(tmp_path / "compiled.so")
    with pytest.raises(ValueError, match="no Python source"):
        stub_path(module)
    module.__file__ = str(tmp_path / "real.py")
    assert stub_path(module) == tmp_path / "real.pyi"


def test_no_stub_is_written_in_an_environment(tmp_path):
    (tmp_path / "project" / "pkg").mkdir(parents=True)
    (tmp_path / "project" / ".venv" / "lib" / "site-packages" / "lib").mkdir(
        parents=True
    )
    (tmp_path / "project" / "venv2").mkdir()
    (tmp_path / "project" / "venv2" / "pyvenv.cfg").write_text("")
    root = tmp_path / "project"
    assert not is_in_environment(root, root / "pkg" / "models.py")
    assert is_in_environment(
        root, root / ".venv" / "lib" / "site-packages" / "lib" / "m.py"
    )
    assert is_in_environment(root, root / "venv2" / "m.py")


def test_save_of_a_document_can_say_what_review_status_to_write_and_save_of_an_entity_cannot():
    from pangloss_models.typestubs import save_methods

    document = "\n".join(save_methods("Letter", "Update", "async", is_document=True))
    assert "published: bool | None = None, review_status: str | None = None" in document
    assert "expected_version: int | None = None" in document
    entity = "\n".join(save_methods("Person", "Create", "async"))
    assert "published" not in entity and "review_status" not in entity


def test_the_create_of_a_document_that_cannot_be_made_on_its_own_has_no_save_in_its_stub():
    from pangloss_models import Document, initialise
    from pangloss_models.typestubs import nested_classes_of

    class Statement(Document):
        _meta = Document.Meta(create_directly=False)

    class Factoid(Document):
        statements: list[Statement]

    initialise()

    def save_in(model, nested: str) -> bool:
        source = nested_classes_of(
            TypeRenderer("here", {}), model, "async", model.__name__
        )
        block = source.split(f"class {nested}(", 1)[1].split("\nclass ", 1)[0]
        return "def save(" in block

    assert save_in(Factoid, "Create") and save_in(Factoid, "Update")
    assert not save_in(Statement, "Create")
    # (what there is of one can still be changed)
    assert save_in(Statement, "Update")


def test_a_model_with_operations_has_search_in_its_stub_taking_its_where_or_a_match():
    from pangloss_models import Entity, initialise
    from pangloss_models.typestubs import operations_source

    class Ship(Entity):
        pass

    initialise()

    for mode, define in (("async", "async def"), ("sync", "def")):
        source = operations_source(Ship, "Ship", mode)
        assert (
            f"{define} search(cls, pattern: Ship.Where | _PgMatch | None = None, "
            "page_number: int | None = None, page_size: int | None = None, *, "
            "order_by: _pg_builtins.list[Ship.Order | _pg_typing.Literal['label']] | None = None, "
            "used_only: bool = False, use_counts: bool = False, "
            "review_status: str | None = None, by: str | None = None) "
            "-> _PgListItems[Ship.ReferenceView]"
        ) in source
        # (a list takes an order, and whose it is)
        assert (
            "used_only: bool = False, use_counts: bool = False, "
            "order: _pg_typing.Literal['label', 'newest', 'recent', 'oldest'] | None = None, "
            "by: str | None = None) "
            "-> _PgListItems[Ship.ReferenceView]"
        ) in source


def test_delete_and_undelete_in_the_stubs_take_the_version_they_are_based_on():
    """As the functions the backends and the SDK bind do (`If-Match` over the API); a document's delete takes
    `acknowledge_citations` too"""
    from pangloss_models import Document, Entity, initialise
    from pangloss_models.typestubs import operations_source

    class Galley(Entity):
        pass

    class Logbook(Document):
        pass

    initialise()

    entity = "_pg_uuid.UUID | _pg_pydantic.AnyHttpUrl"
    for mode, define in (("async", "async def"), ("sync", "def")):
        source = operations_source(Galley, "Galley", mode)
        assert (
            f"{define} delete(cls, id: {entity}, expected_version: int | None = None) -> None"
            in source
        )
        assert (
            f"{define} undelete(cls, id: {entity}, expected_version: int | None = None) -> None"
            in source
        )
        source = operations_source(Logbook, "Logbook", mode)
        assert (
            f"{define} delete(cls, id: _pg_uuid.UUID, "
            "acknowledge_citations: _pg_typing.Literal['changes', 'removals'] | bool | None = None, "
            "expected_version: int | None = None) -> None"
        ) in source
        assert (
            f"{define} undelete(cls, id: _pg_uuid.UUID, expected_version: int | None = None) -> None"
            in source
        )


def test_a_generic_pydantic_class_with_its_parameters_is_written_as_the_generic_and_them():
    import datetime

    from pangloss_models import Compare, Items, Text

    rendered = TypeRenderer("here", {})
    assert (
        rendered.render(Compare[datetime.date] | None)
        == "pangloss_models.search_where.Compare[datetime.date] | None"
    )
    assert rendered.render(Items[str]) == "pangloss_models.search_where.Items[str]"
    assert rendered.render(Text) == "pangloss_models.search_where.Text"
    assert {"datetime", "pangloss_models.search_where"} <= rendered.imports


def test_a_model_with_the_name_of_a_class_made_for_it_is_called_by_another_name_in_its_own_functions(
    tmp_path, monkeypatch
):
    """`Order.Order` is what a search of orders is ordered by: in the body of `class Order` the name is that class,
    so `get` and `list`, which are written there, name the model by an alias at the top of the module"""
    import importlib
    import sys

    from pangloss_models import initialise
    from pangloss_models.typestubs import stub_for_module

    (tmp_path / "ordersapp.py").write_text(
        "from pangloss_models import Document\n\n\n"
        "class Order(Document):\n    text: str\n\n\n"
        "class Letter(Document):\n    text: str\n"
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    sys.modules.pop("ordersapp", None)
    module = importlib.import_module("ordersapp")
    initialise()

    stub = stub_for_module(module, [module.Order, module.Letter], None, "async")

    assert "-> _pg_model_Order.HeadView | None" in stub
    assert "-> _PgListItems[_pg_model_Order.ReferenceView]" in stub
    assert stub.rstrip().endswith("_pg_model_Order = Order")
    # (the others are called by their own names, and there is no alias for them)
    assert "-> Letter.HeadView | None" in stub
    assert "_pg_model_Letter" not in stub
    # (without the functions there is nothing to call it by)
    assert "_pg_model_" not in stub_for_module(module, [module.Order, module.Letter])
    sys.modules.pop("ordersapp", None)


def test_what_is_read_back_through_a_wrapper_is_a_class_of_the_stub_that_can_be_completed():
    from pangloss_models import Document, Entity, ReifiedRelation, initialise
    from pangloss_models.typestubs import incoming_classes, nested_classes_of

    class Place(Entity):
        pass

    class Shown[T](ReifiedRelation[T]):
        how: str

    class Letter(Document):
        shows: list[Shown[Place]]

    initialise()

    ((made, stub_name),) = incoming_classes(Place).items()
    assert made.__name__ == "LetterView.from.Place.shows_reverse"
    assert stub_name == "_Letter_shows_reverse_incoming"

    # (the models of a test are local, so what the registry would find is given by hand)
    names = {
        Place: ("here", "Place"),
        Letter: ("here", "Letter"),
        Letter.View: ("here", "Letter.View"),
        made: ("here", f"Place.{stub_name}"),
    }
    source = nested_classes_of(TypeRenderer("here", names), Place, "async", "Place")
    # (a class of its own, a subclass of the view of the document, held by the field of the head view)
    assert "class _Letter_shows_reverse_incoming(Letter.View):" in source
    assert "shows_reverse: list[Place._Letter_shows_reverse_incoming]" in source
