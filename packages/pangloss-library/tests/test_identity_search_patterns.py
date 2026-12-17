"""`$same_as` in the search form: offered for the classes of entity a statement may say are the same as another, and
for no other (implementation_docs/entity-identity.md, "Clusters and `$same_as`")"""

import pytest
from pangloss_core import ClientSettings
from pangloss_core import settings as core_settings
from pangloss_models import Document, Entity, ModelRegistry, initialise
from pangloss_models.search_where import export_search_patterns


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


def make_models():
    # (imported here: the registry was reset, and a module is only run once)
    import importlib

    import pangloss_library.models

    importlib.reload(pangloss_library.models)
    SameEntity = pangloss_library.models.SameEntity

    class Person(Entity):
        pass

    class Saint(Person):
        pass

    class Place(Entity):
        pass

    class Factoid(Document):
        statements: list[SameEntity[Person]]  # ty: ignore[invalid-type-form]
        places: list[Place]

    initialise()
    return export_search_patterns(ModelRegistry.all_models().values())


def test_same_as_is_offered_for_the_entities_a_claim_of_identity_can_name_and_those_below():
    patterns = make_models()
    assert patterns["Person"]["widens"] == ["$same_as"]
    assert patterns["Saint"]["widens"] == ["$same_as"]
    # (no statement says that one place is another: nothing to widen by)
    assert "widens" not in patterns["Place"]
    assert "widens" not in patterns["Factoid"]
    # (it is no yes-or-no filter)
    assert "flags" not in patterns["Person"]


def test_same_as_is_offered_for_an_entity_a_claim_names_only_through_a_wrapper():
    """(`clusters` follows a claim through wrappers to its entity: the search form offers the key for that class too)"""
    from typing import Annotated

    from annotated_types import MaxLen, MinLen
    from pangloss_library.identity import IdentityClaim
    from pangloss_models import ReifiedRelation

    class Person(Entity):
        pass

    class Ruler(Entity):
        pass

    class Place(Entity):
        pass

    class InRole[T](ReifiedRelation[T]):
        role: str = ""

    class Alias(Document):
        entities: Annotated[
            list[Person | InRole[Ruler]],  # ty: ignore[invalid-type-form]
            MinLen(2),
            MaxLen(2),
            IdentityClaim(),
        ]
        places: list[InRole[Place]]  # ty: ignore[invalid-type-form]

    initialise()
    patterns = export_search_patterns(ModelRegistry.all_models().values())
    assert patterns["Person"]["widens"] == ["$same_as"]
    assert patterns["Ruler"]["widens"] == ["$same_as"]
    assert "widens" not in patterns["Place"]
