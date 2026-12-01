"""What the demo derives from what its factoids say (`pangloss-derived`; see implementation_docs/derived.md).

Most factoids speak of one person at a time ("X was a member of the Medici"). The rules here make the relations between
people that follow, so that a network grows as factoids are added: nobody writes "X and Y are of one family", but two
factoids, perhaps from two sources, say it between them. Each derived edge keeps its justifications: the rule, the
factoids, and what they passed through (a negation, a weighted alternative).

Only the rules that join **two documents** are here. An edge that one document gives by itself is declared on its
class, in `models.py` (`_derives`): `GaveTo`, from the giver of a `Transfer` to its receiver, and `CoParticipants`,
between each two of the participants of an `Activity`. Those are `DerivedEdge` classes too, made when the models are
initialised: `DerivedEdge.named("GaveTo")`, or `from demo_app.models import GaveTo` once they are.
"""

from typing import Annotated

from pangloss_derived import (
    DerivedEdge,
    Object,
    Subject,
    SymmetricLabel,
    Var,
    rule,
    unordered,
)
from pangloss_library import ExpectationMeta

from demo_app.models import (
    ChildOf,
    DerivedFactoid,
    Group,
    MemberOf,
    Person,
    Sibling,
    family,
    social,
)


class SameGroup(DerivedEdge):
    """Members of the same group (a family, an order, an army)"""

    _meta = DerivedEdge.Meta(symmetric=True)

    first: Annotated[Person, SymmetricLabel("member")]
    second: Annotated[Person, SymmetricLabel("member")]
    group: Group


@rule(types=[family, social])
def same_group(a: Var[Person], b: Var[Person], group: Var[Group]):
    """Two people said (perhaps by different sources) to be members of one group"""
    return SameGroup.Derive(first=a, second=b, group=group).when(
        MemberOf.Where(member=a, group=group),
        MemberOf.Where(member=b, group=group),
    )


class SaidNotMemberOf(DerivedEdge):
    """Said by a source not to have been a member of a group"""

    member: Annotated[Person, Subject()]
    group: Annotated[Group, Object(reverse_name="not_a_member")]


# What sources deny, as relations of their own: a rule takes what is asserted, reported or ordered unless it names the
# statuses it takes (`status=`), and this one takes only what is denied (a `MemberOf` in a `Negative`)
@rule(types=[family])
def said_not_member_of(a: Var[Person], group: Var[Group]):
    """Someone a source says was not a member of a group"""
    return SaidNotMemberOf.Derive(member=a, group=group).when(
        MemberOf.Where(member=a, group=group), status=["denied"]
    )


class ExpectedWith(DerivedEdge):
    """A member of a group is expected in what the group does"""

    # (`pangloss-library`'s rules of expectation: a denied (or ordered) statement that names a member and the group,
    # an activity of the army with him in it said not to have happened, is suggested to have been "expected" ("How
    # expected was it?"), resting on the membership; one of another time does not count. Nothing names what defeats
    # it: the demo has no class of illness or captivity (`defeated_by=[...]`))
    _expectation_meta = ExpectationMeta(expects="expected")

    member: Annotated[Person, Subject()]
    group: Annotated[Group, Object(reverse_name="expected_members")]


@rule(types=[social])
def expected_with(a: Var[Person], group: Var[Group]):
    """Someone said to be a member of a group"""
    return ExpectedWith.Derive(member=a, group=group).when(
        MemberOf.Where(member=a, group=group)
    )


# A rule whose head is a document, not an edge: for each two children of one parent, a `DerivedFactoid` that says
# they are siblings, its sources the factoids that name the parent of each. `unordered(a, b)`: one document for the
# two, not one each way. A statement in a space (denied, supposed, ordered) derives nothing, as no `allow=` is given;
# `block=`: the rule does not read what rules have written.
@rule(types=[family])
def siblings(a: Var[Person], b: Var[Person], parent: Var[Person]):
    """Two children of one parent are siblings"""
    return DerivedFactoid.Derive(
        statements=[Sibling.Template(people=[a, b], places=[])],
    ).when(
        ChildOf.Where(child=a, parent=parent),
        ChildOf.Where(child=b, parent=parent),
        unordered(a, b),
        block=[DerivedFactoid],
    )
