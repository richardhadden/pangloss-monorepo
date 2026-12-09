"""Derived edges as a source (`pangloss_derived.network.DerivedEdges`): which derived classes a view draws, and what
is refused at `initialise()`. No database."""

from typing import Annotated, no_type_check

import pytest
from pangloss_derived import (
    DerivedEdge,
    Object,
    RuleType,
    Subject,
    SymmetricLabel,
    Var,
    rule,
)
from pangloss_derived.network import DerivedEdges
from pangloss_models import Document, Entity, PanglossMetaError, initialise
from pangloss_network import EgoNetwork, Kind, NetworkMeta
from pangloss_network.meta import kinds_of, view_of


@no_type_check
def declare(source, on: str = "Person"):
    """People and groups, three derived classes between people (two of the type `social`, one of `office`) and one
    from a person to a group (`social`), with the view on `on`"""
    meta = NetworkMeta(views=[EgoNetwork("relations", source=source)])
    social = RuleType("social", "Who knew whom")
    office = RuleType("office", "Offices")

    class Person(Entity):
        _network_meta = meta if on == "Person" else NetworkMeta()

    class Group(Entity):
        _network_meta = meta if on == "Group" else NetworkMeta()

    class MemberOf(Document):
        member: Person
        group: Group

    class Commendation(Document):
        vassal: Person
        lord: Person

    class SameGroup(DerivedEdge):
        _meta = DerivedEdge.Meta(symmetric=True)
        first: Annotated[Person, SymmetricLabel("member")]
        second: Annotated[Person, SymmetricLabel("member")]
        group: Group

    class LordOf(DerivedEdge):
        lord: Annotated[Person, Subject()]
        man: Annotated[Person, Object(reverse_name="man_of")]

    class Served(DerivedEdge):
        man: Annotated[Person, Subject()]
        lord: Annotated[Person, Object(reverse_name="served_by")]

    class ExpectedWith(DerivedEdge):
        member: Annotated[Person, Subject()]
        group: Annotated[Group, Object(reverse_name="expected_members")]

    @rule(types=[social])
    def same_group(a: Var[Person], b: Var[Person], g: Var[Group]):
        """Two members of one group"""
        return SameGroup.Derive(first=a, second=b, group=g).when(
            MemberOf.Where(member=a, group=g), MemberOf.Where(member=b, group=g)
        )

    @rule(types=[social, office])
    def lord_of(lord: Var[Person], man: Var[Person]):
        """A lord and his man"""
        return LordOf.Derive(lord=lord, man=man).when(
            Commendation.Where(vassal=man, lord=lord)
        )

    @rule(types=[office])
    def served(lord: Var[Person], man: Var[Person]):
        """A man and his lord"""
        return Served.Derive(man=man, lord=lord).when(
            Commendation.Where(vassal=man, lord=lord)
        )

    @rule(types=[social])
    def expected_with(a: Var[Person], g: Var[Group]):
        """A member is expected with the group"""
        return ExpectedWith.Derive(member=a, group=g).when(
            MemberOf.Where(member=a, group=g)
        )

    initialise()
    return locals()


def kinds(m, on: str = "Person") -> list[Kind]:
    found = kinds_of(m[on], view_of(m[on]))
    assert all(kind.source == "derived" for kind in found)
    # (compared without it below)
    return [Kind(kind.name, kind.directed) for kind in found]


def test_types_of_rule_give_the_classes_between_two_of_the_view_s_class():
    m = declare(DerivedEdges(types=["social"]))
    # (not `ExpectedWith`, from a person to a group, nor `Served`, of another type; a symmetric class has no direction)
    assert kinds(m) == [Kind("LordOf"), Kind("SameGroup", directed=False)]


def test_a_type_of_rule_may_be_given_itself():
    m = declare(DerivedEdges(types=[RuleType("office", "Offices")]))
    assert kinds(m) == [Kind("LordOf"), Kind("Served")]


def test_classes_are_given_by_name_and_added_to_those_of_the_types():
    m = declare(DerivedEdges(classes=["Served"]))
    assert kinds(m) == [Kind("Served")]
    from pangloss_models import ModelRegistry

    ModelRegistry._reset()
    m = declare(DerivedEdges(types=["social"], classes=["Served"]))
    assert [kind.name for kind in kinds(m)] == ["LordOf", "SameGroup", "Served"]


def test_with_nothing_named_every_class_between_two_of_the_view_s_class_is_drawn():
    m = declare(DerivedEdges())
    assert [kind.name for kind in kinds(m)] == ["LordOf", "SameGroup", "Served"]


def test_a_class_that_is_not_a_derived_class_is_refused_with_the_nearest_name():
    with pytest.raises(PanglossMetaError) as refusal:
        declare(DerivedEdges(classes=["SameGrop"]))
    message = str(refusal.value)
    assert "names 'SameGrop', which is not a derived class" in message
    assert "Did you mean 'SameGroup'?" in message


def test_a_class_named_that_is_not_between_two_of_the_view_s_class_is_refused():
    with pytest.raises(
        PanglossMetaError,
        match="ExpectedWith, which is not an edge between two items of Person",
    ):
        declare(DerivedEdges(classes=["ExpectedWith"]))


def test_a_type_of_rule_that_is_not_one_is_refused():
    with pytest.raises(
        PanglossMetaError, match="names 'socal', which is not a type of rule"
    ):
        declare(DerivedEdges(types=["socal"]))


def test_a_view_left_with_no_class_is_refused():
    # (no derived class is an edge between two groups)
    with pytest.raises(
        PanglossMetaError,
        match="gives no derived class that is an edge between two items of Group",
    ):
        declare(DerivedEdges(types=["social"]), on="Group")


def test_one_name_in_place_of_a_list_is_refused():
    with pytest.raises(PanglossMetaError, match="are lists, not one name"):
        declare(DerivedEdges(types="social"))
