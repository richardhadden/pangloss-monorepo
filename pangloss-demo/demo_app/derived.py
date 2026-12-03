"""What the demo derives from what its factoids say (`pangloss-derived`; see implementation_docs/derived.md).

Most factoids speak of one person at a time ("X was a member of the Lombard army"). The rules here make the relations
between people that follow, so that a network grows as factoids are added: nobody writes "X and Y are of one army",
but two factoids, perhaps from two sources, say it between them. Each derived edge keeps its justifications: the rule,
the factoids, and what they passed through (a negation, a weighted alternative).

Only the rules that join **two documents**, or that need more than one field, are here. An edge that one document
gives by itself is declared on its class, in `models.py` (`_derives`): `GaveTo`, from the giver of a `Transfer` to its
receiver (one for each kind of thing given), and `CoParticipants`, between each two of the participants of an
`Activity`. Those are `DerivedEdge` classes too, made when the models are initialised: `DerivedEdge.named("GaveTo")`.

What the rules show, rule by rule:

| Rule | Shows |
|---|---|
| `same_group` | a symmetric edge with a qualifier (`SymmetricLabel`) |
| `said_not_member_of` | a rule of what sources deny (`status=["denied"]`) |
| `expected_with` | a rule of expectation, defeated by an illness (`ExpectationMeta(expects=, defeated_by=)`) |
| `lord_of` | authority (`ExpectationMeta(authority=True)`), a shortcut edge and a cap (`Meta(shortcut=, max_per_seed=)`) |
| `colleagues` | dates compared (`overlaps`), `distinct` |
| `succeeded` | dates compared (`before`), `same` |
| `named_together` | two statements of one document (`same_document`) |
| `possibly_member_of` | what a source only reports (`status=["reported"]`), through a space that blocks (`allow=[Vision]`) |
| `ordered_to_give` | what was ordered (`status=["prescribed"]`) |
| `received_share` | a value of each justification, from an edge (`PerJustification()`) |
| `siblings` | a derived document, an edge with properties in its template (`Via(a, Certainty.Template(...))`) |
"""

from typing import Annotated

from pangloss_dates import Date, before, overlaps
from pangloss_derived import (
    DerivedEdge,
    Object,
    PerJustification,
    Subject,
    SymmetricLabel,
    Var,
    Via,
    distinct,
    rule,
    same,
    same_document,
    unordered,
)
from pangloss_library import ExpectationMeta
from pangloss_models import Rel

from demo_app.models import (
    Certainty,
    ChildOf,
    Commendation,
    DerivedFactoid,
    Group,
    HoldingOffice,
    MemberOf,
    Naming,
    Office,
    Partition,
    Person,
    Share,
    Sibling,
    Transfer,
    Vision,
    exchange,
    family,
    office,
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
    # expected was it?"), resting on the membership; one of another time does not count. An asserted `Illness` of the
    # member at the time defeats it, and is shown as what does)
    _expectation_meta = ExpectationMeta(expects="expected", defeated_by=["Illness"])

    member: Annotated[Person, Subject()]
    group: Annotated[Group, Object(reverse_name="expected_members")]


@rule(types=[social])
def expected_with(a: Var[Person], group: Var[Group]):
    """Someone said to be a member of a group"""
    return ExpectedWith.Derive(member=a, group=group).when(
        MemberOf.Where(member=a, group=group)
    )


class LordOf(DerivedEdge):
    """The lord of a man who commended himself to him"""

    # (authority, `pangloss-library`: an order from the lord to his man is suggested more likely carried out than its
    # space says, one from the man to his lord less. `shortcut`: an edge `LordOf` from the lord to the man is kept as
    # well, for paths written in Cypher; at most 500 from one factoid)
    _meta = DerivedEdge.Meta(shortcut=True, max_per_seed=500)
    _expectation_meta = ExpectationMeta(authority=True)

    lord: Annotated[Person, Subject()]
    man: Annotated[Person, Object(reverse_name="man_of")]


@rule(types=[office, social])
def lord_of(lord: Var[Person], man: Var[Person]):
    """Someone commended himself to a lord"""
    return LordOf.Derive(lord=lord, man=man).when(
        Commendation.Where(vassal=man, lord=lord)
    )


class Colleagues(DerivedEdge):
    """Held the same office at times that may overlap (two counts of one march, two missi of one district)"""

    _meta = DerivedEdge.Meta(symmetric=True)

    first: Annotated[Person, SymmetricLabel("colleague")]
    second: Annotated[Person, SymmetricLabel("colleague")]
    office: Office


@rule(types=[office])
def colleagues(
    a: Var[Person], b: Var[Person], o: Var[Office], d1: Var[Date], d2: Var[Date]
):
    """Two people who held one office, at dates that may overlap (allowing for doubt)"""
    return Colleagues.Derive(first=a, second=b, office=o).when(
        HoldingOffice.Where(holder=a, office=o, date=d1),
        HoldingOffice.Where(holder=b, office=o, date=d2),
        overlaps(d1, d2),
        distinct(a, b),
    )


class Succeeded(DerivedEdge):
    """Held an office after someone else held it"""

    successor: Annotated[Person, Subject()]
    predecessor: Annotated[Person, Object(reverse_name="succeeded_by")]
    office: Office


@rule(types=[office])
def succeeded(
    a: Var[Person],
    b: Var[Person],
    o1: Var[Office],
    o2: Var[Office],
    d1: Var[Date],
    d2: Var[Date],
):
    """Someone who held an office that someone else held before (even allowing for doubt of the dates)"""
    return Succeeded.Derive(successor=b, predecessor=a, office=o1).when(
        HoldingOffice.Where(holder=a, office=o1, date=d1),
        HoldingOffice.Where(holder=b, office=o2, date=d2),
        same(o1, o2),
        before(d1, d2),
        distinct(a, b),
    )


class NamedTogether(DerivedEdge):
    """Named by one source in one passage: two namings of one factoid"""

    _meta = DerivedEdge.Meta(symmetric=True)

    first: Annotated[Person, SymmetricLabel("named_with")]
    second: Annotated[Person, SymmetricLabel("named_with")]


@rule(types=[social])
def named_together(a: Var[Person], b: Var[Person], s1: Var[Naming], s2: Var[Naming]):
    """Two people whom one factoid names"""
    return NamedTogether.Derive(first=a, second=b).when(
        Naming.Where(is_=s1, named=a),
        Naming.Where(is_=s2, named=b),
        same_document(s1, s2),
    )


class PossiblyMemberOf(DerivedEdge):
    """Said, as a possibility or in a vision, to have been a member of a group"""

    member: Annotated[Person, Subject()]
    group: Annotated[Group, Object(reverse_name="possible_members")]


# What sources only report (a `MemberOf` in a `Hypothetical`), and what a vision tells, which derives nothing unless
# a rule allows it (`Vision` blocks: `DerivedMeta(derivation="block")`)
@rule(types=[family])
def possibly_member_of(a: Var[Person], group: Var[Group]):
    """Someone a source says may have been a member of a group, or was seen as one in a vision"""
    return PossiblyMemberOf.Derive(member=a, group=group).when(
        MemberOf.Where(member=a, group=group),
        status=["reported"],
        allow=[Vision],
    )


class OrderedToGive(DerivedEdge):
    """Was ordered to give something to someone (whether or not they did)"""

    giver: Annotated[Person, Subject()]
    receiver: Annotated[Person, Object(reverse_name="to_be_given_by")]


@rule(types=[exchange])
def ordered_to_give(a: Var[Person], b: Var[Person]):
    """A gift ordered (a `Transfer` in a `PositiveSubjunctive`)"""
    return OrderedToGive.Derive(giver=a, receiver=b).when(
        Transfer.Where(given_by=a, given_to=b), status=["prescribed"]
    )


class ReceivedShare(DerivedEdge):
    """Was given a share of a realm divided: the share is a value of each division that says so, not of the edge"""

    heir: Annotated[Person, Subject()]
    divider: Annotated[Person, Object(reverse_name="divided_among")]
    percent: Annotated[int, PerJustification()]


@rule(types=[family])
def received_share(heir: Var[Person], ruler: Var[Person], p: Var[int]):
    """An heir of a division, with the share the division gives them"""
    return ReceivedShare.Derive(heir=heir, divider=ruler, percent=p).when(
        Partition.Where(divided_by=ruler, heirs=Rel(is_=heir, edge=Share.Where(percent=p)))
    )


# A rule whose head is a document, not an edge: for each two children of one parent, a `DerivedFactoid` that says
# they are siblings, its sources the factoids that name the parent of each, and each sibling at certainty 2 (on the
# edge: `Via`), less than a source that says so. `unordered(a, b)`: one document for the two, not one each way. A
# statement in a space (denied, supposed, ordered) derives nothing, as no `allow=` is given; `block=`: the rule does
# not read what rules have written.
@rule(types=[family])
def siblings(a: Var[Person], b: Var[Person], parent: Var[Person]):
    """Two children of one parent are siblings"""
    return DerivedFactoid.Derive(
        statements=[
            Sibling.Template(
                people=[
                    Via(a, Certainty.Template(level=2)),
                    Via(b, Certainty.Template(level=2)),
                ],
                places=[],
            )
        ],
    ).when(
        ChildOf.Where(child=a, parent=parent),
        ChildOf.Where(child=b, parent=parent),
        unordered(a, b),
        block=[DerivedFactoid],
    )
