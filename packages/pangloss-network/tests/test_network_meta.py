"""What a class says of its network graphs (`_network_meta`, `pangloss_network.meta`), and the project's limits
(`pangloss_network.settings`). No database."""

from types import SimpleNamespace
from typing import no_type_check

import pytest
from pangloss_models import Document, Entity, PanglossMetaError, Trait, initialise
from pangloss_models.exceptions import PanglossInitialisationError
from pangloss_network import Edge, EgoNetwork, Kind, NetworkMeta, settings
from pangloss_network.meta import (
    definition_extras,
    kinds_of,
    owner_of,
    view_of,
    views_of,
)
from pangloss_network.walk import Limits


class Made:
    """A source that gives nothing, and keeps what it was checked with"""

    def __init__(self, refuse: str | None = None):
        self.checked: list[type] = []
        self.refuse = refuse

    def check(self, owner: type) -> None:
        self.checked.append(owner)
        if self.refuse:
            raise PanglossMetaError(f"{owner.__name__}: {self.refuse}")

    def kinds(self, owner: type) -> list[Kind]:
        return [Kind("knows", directed=False), Kind("gave")]

    async def edges_at(self, tx, owner, ids, kinds, see_unpublished) -> list[Edge]:
        return []


@no_type_check
def test_a_class_has_its_views_and_a_subclass_its_parent_s():
    source = Made()

    class Person(Entity):
        _network_meta = NetworkMeta(
            views=[
                EgoNetwork("relations", source=source),
                EgoNetwork("gifts", source=source, hops=1),
            ]  # fmt: skip
        )

    class King(Person):
        pass

    class Place(Entity):
        pass

    initialise()
    assert [view.name for view in views_of(Person)] == ["relations", "gifts"]
    assert [view.name for view in views_of("King")] == ["relations", "gifts"]
    assert views_of(Place) == [] and views_of("Nothing") == []
    # (the source is asked with the class that says the view, whichever subclass's item is read)
    assert owner_of(King) is Person and owner_of(Person) is Person
    assert owner_of(Place) is None
    assert source.checked == [Person, Person]
    assert kinds_of(King, view_of(King)) == [Kind("knows", directed=False), Kind("gave")]  # fmt: skip


@no_type_check
def test_a_subclass_that_says_its_own_views_replaces_its_parent_s():
    class Person(Entity):
        _network_meta = NetworkMeta(views=[EgoNetwork("relations", source=Made())])

    class King(Person):
        _network_meta = NetworkMeta(views=[EgoNetwork("court", source=Made())])

    initialise()
    assert [view.name for view in views_of(King)] == ["court"]
    assert owner_of(King) is King


@no_type_check
def test_the_default_view_is_the_one_that_says_so_else_the_first():
    source = Made()

    class Person(Entity):
        _network_meta = NetworkMeta(
            views=[
                EgoNetwork("a", source=source),
                EgoNetwork("b", source=source, default=True),
            ]  # fmt: skip
        )

    class Place(Entity):
        _network_meta = NetworkMeta(
            views=[EgoNetwork("a", source=source), EgoNetwork("b", source=source)]
        )

    initialise()
    assert view_of(Person).name == "b"
    assert view_of(Place).name == "a"
    assert view_of(Person, "a").name == "a"
    assert view_of(Person, "c") is None


@no_type_check
def test_the_interface_is_told_the_views_of_a_class_that_has_some():
    from pangloss_models import hooks

    class Person(Entity):
        _network_meta = NetworkMeta(
            views=[
                EgoNetwork("relations", source=Made()),
                EgoNetwork("gifts", source=Made(), hops=1),
            ]  # fmt: skip
        )

    class Place(Entity):
        pass

    initialise()
    assert definition_extras in hooks.definition_extras
    assert definition_extras(Person) == {
        "network": [
            {"name": "relations", "kind": "ego", "hops": 2, "default": True},
            {"name": "gifts", "kind": "ego", "hops": 1, "default": False},
        ]
    }
    assert definition_extras(Place) == {}


@no_type_check
def test_a_document_may_have_views_too():
    class Letter(Document):
        _network_meta = NetworkMeta(views=[EgoNetwork("letters", source=Made())])

    initialise()
    assert view_of(Letter).name == "letters"


@no_type_check
def test_the_setting_on_a_trait_is_refused():
    class Agent(Trait):
        _network_meta = NetworkMeta(views=[EgoNetwork("relations", source=Made())])

    class Person(Entity, Agent):
        pass

    with pytest.raises(PanglossMetaError, match="a class of entities or documents"):
        initialise()


def refused(view_or_views, match: str) -> None:
    views = view_or_views if isinstance(view_or_views, list) else [view_or_views]

    @no_type_check
    def declare():
        class Person(Entity):
            _network_meta = NetworkMeta(views=views)

    declare()
    with pytest.raises(PanglossMetaError, match=match):
        initialise()


@pytest.mark.parametrize("name", ["Relations", "two words", "", "-x", "a/b", 3])
def test_a_view_s_name_is_what_an_address_can_hold(name):
    refused(EgoNetwork(name, source=Made()), "the name of a view is in its address")


def test_two_views_of_one_name_are_refused():
    refused(
        [EgoNetwork("a", source=Made()), EgoNetwork("a", source=Made())],
        "two views are called 'a'",
    )


def test_two_default_views_are_refused():
    refused(
        [
            EgoNetwork("a", source=Made(), default=True),
            EgoNetwork("b", source=Made(), default=True),
        ],
        "one view is the default, not 2",
    )


@pytest.mark.parametrize("hops", [0, 4, True, 2.0, "2"])
def test_hops_out_of_range_are_refused(hops):
    refused(EgoNetwork("a", source=Made(), hops=hops), "reads 1 to 3 hops out")


@pytest.mark.parametrize("limit", ["max_neighbours", "max_nodes", "max_edges"])
@pytest.mark.parametrize("value", [0, -5, True, 1.5])
def test_a_limit_that_is_not_a_whole_number_of_1_or_more_is_refused(limit, value):
    refused(
        EgoNetwork("a", source=Made(), **{limit: value}),
        f"has {limit}=.*a limit is a whole number of 1 or more",
    )


@pytest.mark.parametrize("source", [None, "derived", Made, object()])
def test_a_source_that_is_not_one_is_refused(source):
    refused(EgoNetwork("a", source=source), "is not a source of edges")


def test_views_that_hold_something_else_are_refused():
    refused(["relations"], "holds views")


def test_views_that_are_not_a_list_are_refused():
    @no_type_check
    def declare():
        class Place(Entity):
            _network_meta = NetworkMeta(views="relations")

    declare()
    with pytest.raises(PanglossMetaError, match="is a list of views"):
        initialise()


def test_what_the_source_refuses_is_refused():
    refused(EgoNetwork("a", source=Made(refuse="no such edges")), "no such edges")


# --- the limits -----------------------------------------------------------------------------------------------


def test_the_limits_are_the_defaults_unless_the_settings_say():
    assert settings.limits(SimpleNamespace()) == Limits(100, 1000, 5000)
    said = SimpleNamespace(NETWORK_MAX_NEIGHBOURS=5, NETWORK_MAX_NODES=50, NETWORK_MAX_EDGES=70)  # fmt: skip
    assert settings.limits(said) == Limits(5, 50, 70)


@pytest.mark.parametrize(
    "name", ["NETWORK_MAX_NEIGHBOURS", "NETWORK_MAX_NODES", "NETWORK_MAX_EDGES"]
)
@pytest.mark.parametrize("value", [0, -1, 2.0, True, "100", None])
def test_a_limit_of_the_settings_that_is_not_a_whole_number_of_1_or_more_is_refused(
    name, value
):
    with pytest.raises(
        PanglossInitialisationError, match=f"{name} is a whole number of 1 or more"
    ):
        settings.limits(SimpleNamespace(**{name: value}))


def test_a_view_s_own_limit_is_used_in_place_of_the_project_s():
    view = EgoNetwork("a", source=Made(), max_nodes=20)
    assert settings.limits_of(view, SimpleNamespace()) == Limits(100, 20, 5000)


@no_type_check
def test_a_project_with_the_app_installed_has_its_limits_checked_at_initialise():
    import importlib.util
    from pathlib import Path

    # (by its path: a `conftest` of another package may be the one imported by that name)
    spec = importlib.util.spec_from_file_location("network_conftest", Path(__file__).parent / "conftest.py")  # fmt: skip
    here = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(here)
    APPS, make_settings = here.APPS, here.make_settings

    def declare():
        class Person(Entity):
            pass

        initialise()

    make_settings(NETWORK_MAX_NODES=0)
    try:
        with pytest.raises(PanglossInitialisationError, match="NETWORK_MAX_NODES"):
            declare()
        # (and without the app, it is not read)
        from pangloss_models import ModelRegistry

        ModelRegistry._reset()
        make_settings(INSTALLED_APPS=[a for a in APPS if a != "pangloss_network"], NETWORK_MAX_NODES=0)  # fmt: skip
        declare()
    finally:
        make_settings()
