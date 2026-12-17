"""Two different classes of one name are refused as the second is declared (`model_registry.refuse_a_second_class_of_one_name`):
a class's name is what its nodes are stored and found by. The one declaration made again is not a second class: a
module imported twice, under two names; a class declared again in the same place (a test run twice, a module run
again); a parametrisation of a generic made again"""

import importlib
import sys
import textwrap

import pytest
from pangloss_models import Document, Entity, ModelRegistry
from pangloss_models.exceptions import PanglossModelError


def write_module(folder, name: str, source: str) -> None:
    (folder / f"{name}.py").write_text(textwrap.dedent(source))


@pytest.fixture
def modules(tmp_path, monkeypatch):
    """A folder of modules on the path, each forgotten after"""
    monkeypatch.syspath_prepend(str(tmp_path))
    before = set(sys.modules)
    yield tmp_path
    for name in set(sys.modules) - before:
        sys.modules.pop(name, None)


def test_an_edge_model_of_a_name_another_package_has_is_refused_naming_both(modules):
    write_module(
        modules,
        "installed_library",
        """
        from pangloss_models import EdgeModel

        class Likelihood(EdgeModel):
            weight: float
        """,
    )
    write_module(
        modules,
        "the_project",
        """
        from pangloss_models import EdgeModel

        class Likelihood(EdgeModel):
            reason: str
        """,
    )
    importlib.import_module("installed_library")
    with pytest.raises(PanglossModelError) as refused:
        importlib.import_module("the_project")
    message = str(refused.value)
    assert "Two classes are named Likelihood" in message
    assert "EdgeModel installed_library.Likelihood" in message
    assert "EdgeModel the_project.Likelihood" in message
    assert ModelRegistry._model_dict["Likelihood"].__module__ == "installed_library"


def test_two_kinds_of_one_name_are_refused(modules):
    class Place(Entity):
        pass

    with pytest.raises(PanglossModelError, match="Two classes are named Place"):

        class Place(Document):  # noqa: F811
            pass


def test_a_module_imported_twice_under_two_names_is_one_class(modules):
    package = modules / "project"
    package.mkdir()
    (package / "__init__.py").write_text("")
    write_module(
        package,
        "models",
        """
        from pangloss_models import Entity

        class Person(Entity):
            pass
        """,
    )
    first = importlib.import_module("project.models").Person
    sys.path.insert(0, str(package))
    try:
        second = importlib.import_module("models").Person
    finally:
        sys.path.remove(str(package))
    assert first is not second
    assert ModelRegistry._model_dict["Person"] is second


def test_a_class_declared_again_in_the_same_place_is_one_class(modules):
    def declare():
        class Person(Entity):
            pass

        return Person

    assert declare() is not declare()

    write_module(
        modules,
        "run_again",
        """
        from pangloss_models import Entity

        class Witness(Entity):
            pass
        """,
    )
    importlib.reload(importlib.import_module("run_again"))


def test_a_parametrisation_made_again_is_one_class(modules):
    class Person(Entity):
        pass

    from pangloss_models import ReifiedRelation

    class Holder[T](ReifiedRelation[T]):
        pass

    Holder[Person]
    Holder[Person]
