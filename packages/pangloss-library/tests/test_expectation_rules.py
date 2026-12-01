"""Expectations by rules (`pangloss_library.rules`; the plan's step 8.3): which proposal is taken of several (the
guard's "impossible", a rule's, the guard's "possible"), which facts match a statement (both ends among its entities,
in either order, merged ones as kept), which justifications count by their status and dates, what defeats an
expectation (shown, not lowering it, uncertain), what authority does to an order's degree (raises, lowers, contested,
nothing, kept within the steps), how the rules' two answers are put together, the marker's checks at `initialise()`
on a `DerivedEdge` class, and what the route says. No database: what is read is given."""

from typing import Annotated
from uuid import uuid7

import pytest
from pangloss_core import ClientSettings
from pangloss_core import settings as core_settings
from pangloss_models import (
    Document,
    Entity,
    ModelRegistry,
    PanglossModelError,
    initialise,
)

from pangloss_library import ExpectationMeta
from pangloss_library.expectations import (
    Expectations,
    Proposal,
    Reason,
    Reference,
    Stored,
    new_evidence,
    pick,
)
from pangloss_library.feasibility import Named, Span
from pangloss_library.rules import (
    Authority,
    Defeater,
    Fact,
    Justification,
    Said,
    counted,
    ends_among,
    judge_authority,
    judge_expects,
    overlap,
    step_by,
    together,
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


# ---------------------------------------------------------------------------
# Which proposal is taken
# ---------------------------------------------------------------------------

IMPOSSIBLE = Proposal("impossible", ("death",))
POSSIBLE = Proposal("possible", ("death",), defers=True)
RULE = Proposal("expected", ("membership",))
OTHER_RULE = Proposal("likely", ("office",))


@pytest.mark.parametrize(
    "answers, taken",
    [
        ([], None),
        ([POSSIBLE], POSSIBLE),
        ([RULE], RULE),
        ([IMPOSSIBLE, RULE], IMPOSSIBLE),
        ([RULE, IMPOSSIBLE], IMPOSSIBLE),
        ([POSSIBLE, RULE], RULE),
        ([POSSIBLE, OTHER_RULE, RULE], OTHER_RULE),
    ],
)
def test_the_guard_s_impossible_wins_then_a_rule_then_the_guard_s_possible(
    answers, taken
):
    assert pick(answers) is taken


@pytest.mark.asyncio
async def test_every_proposer_is_asked_and_one_answer_taken():
    from pangloss_library import expectations
    from pangloss_library.expectations import Asked

    saved = list(expectations.proposers)
    asked = []

    def proposer(name, answer):
        async def propose(on):
            asked.append(name)
            return answer

        return propose

    try:
        expectations.proposers[:] = [
            proposer("guard", POSSIBLE),
            proposer("nothing", None),
            proposer("rule", RULE),
        ]
        assert await expectations.propose(Asked("s", "Activity")) is RULE
        assert asked == ["guard", "nothing", "rule"]
    finally:
        expectations.proposers[:] = saved


def test_the_rules_are_asked_after_the_guard():
    from pangloss_library import expectations, feasibility, rules

    assert expectations.proposers[:2] == [feasibility.guard, rules.by_rules]


def test_how_defeated_and_the_defeaters_are_not_compared_for_new_evidence():
    kept = Proposal("expected", ("m",))
    now = Proposal("expected", ("m",), how_defeated="exception", defeaters=("ill",))
    assert now == kept
    assert not new_evidence("expected", ["m"], now)
    with pytest.raises(ValueError, match="ground_failed, exception, not_said"):
        Proposal("expected", how_defeated="ill")


# ---------------------------------------------------------------------------
# Which facts match
# ---------------------------------------------------------------------------


def test_a_fact_matches_where_both_its_ends_are_named_in_either_order():
    rows = [
        ("f1", "ExpectedWith", "ann", "army"),
        ("f2", "ExpectedWith", "army", "ann"),
        ("f3", "ExpectedWith", "ann", "navy"),
        ("f4", "SameGroup", "ann", "ann"),
    ]
    assert ends_among(rows, {}, ["ann", "army"]) == [
        ("f1", "ExpectedWith", "ann", "army"),
        ("f2", "ExpectedWith", "army", "ann"),
    ]


def test_a_symmetric_fact_matches_whichever_end_is_first():
    # (stored with its ends in order of id)
    rows = [("f1", "Comrades", "b", "a")]
    assert ends_among(rows, {}, ["a", "b"]) == [("f1", "Comrades", "b", "a")]
    assert ends_among(rows, {}, ["a", "c"]) == []


def test_an_end_merged_into_a_named_entity_counts_as_it():
    rows = [
        ("f1", "ExpectedWith", "old ann", "army"),
        ("f2", "ExpectedWith", "x", "army"),
    ]
    assert ends_among(rows, {"old ann": "ann"}, ["ann", "army"]) == [
        ("f1", "ExpectedWith", "ann", "army")
    ]
    # (merged into the other end: one entity, no fact between two)
    assert ends_among([("f1", "E", "a2", "a")], {"a2": "a"}, ["a"]) == []


# ---------------------------------------------------------------------------
# Which justifications count
# ---------------------------------------------------------------------------

S = Span(100, 110)


@pytest.mark.parametrize(
    "other, found",
    [
        (Span(100, 110), "certain"),
        (Span(0, 200), "certain"),
        (Span(105, 300), "uncertain"),
        (Span(0, 100), "uncertain"),
        (Span(111, 200), None),
        (Span(0, 99), None),
        (None, "uncertain"),
    ],
)
def test_two_dates_overlap_certainly_perhaps_or_not(other, found):
    assert overlap(S, other) == found


def test_an_undated_statement_overlaps_anything_uncertainly():
    assert overlap(None, Span(0, 1)) == "uncertain"


def said(span=None, id="m1"):
    return Said(id, "MemberOf", span)


@pytest.mark.parametrize(
    "span, status, statements, found",
    [
        # (dates that overlap under every reading; under some; not at all)
        (S, "asserted", (said(Span(0, 200)),), True),
        (S, "reported", (said(Span(105, 200)),), False),
        (S, "asserted", (said(Span(200, 300)),), None),
        # (a statement with no date counts, uncertain; of two, one apart is enough to leave it out)
        (S, "asserted", (said(),), False),
        (S, "asserted", (said(Span(0, 200)), said(Span(200, 300), "m2")), None),
        # (the statement asked about has no date: it counts, uncertain)
        (None, "asserted", (said(Span(200, 300)),), False),
        # (what does not stand does not count)
        (S, "denied", (said(Span(0, 200)),), None),
        (S, "prescribed", (said(Span(0, 200)),), None),
        (S, "nothing", (said(Span(0, 200)),), None),
    ],
)
def test_a_justification_counts_by_its_status_and_dates(
    span, status, statements, found
):
    assert counted(span, Justification("j", status, statements)) is found


ANN = Named("ann", "Person", "Ann")
ARMY = Named("army", "Group", "The army")
NAVY = Named("navy", "Group", "The navy")
EXPECTED = {
    "ExpectedWith": ExpectationMeta(expects="expected", defeated_by=["Illness"])
}


def fact(*justifications, key="f1", kind="ExpectedWith", subject=ANN, object_=ARMY):
    return Fact(key, kind, subject, object_, tuple(justifications))


WIDE = Span(0, 200)


def membership(id="m1", span=WIDE, status="asserted"):
    return Justification(f"j-{id}", status, (Said(id, "MemberOf", span),))


def test_a_fact_that_stands_proposes_its_step_resting_on_its_statements():
    proposal = judge_expects(
        S, [fact(membership("m1"), membership("m2", Span(105, 120)))], EXPECTED
    )
    assert proposal is not None
    assert (proposal.how_expected, proposal.grounds, proposal.how_defeated) == (
        "expected",
        ("m1", "m2"),
        None,
    )
    assert not proposal.defers
    first, second = proposal.reasons
    assert (first.when, first.fact_class, first.entity, first.other, first.ground) == (
        "expects",
        "ExpectedWith",
        "ann",
        "army",
        "m1",
    )
    assert (first.certain, second.certain, second.ground) == (True, False, "m2")
    assert first.as_json()["other"] == {
        "id": "army",
        "type": "Group",
        "label": "The army",
    }


def test_a_fact_with_no_justification_left_counts_for_nothing():
    assert judge_expects(S, [fact(membership(span=Span(300, 400)))], EXPECTED) is None
    assert judge_expects(S, [fact(membership(status="denied"))], EXPECTED) is None
    assert judge_expects(S, [fact()], EXPECTED) is None


def test_an_undated_statement_is_proposed_for_with_its_date_said_to_be_unknown():
    proposal = judge_expects(None, [fact(membership(span=Span(300, 400)))], EXPECTED)
    assert proposal is not None
    [reason] = proposal.reasons
    assert (reason.undated, reason.certain) == (True, False)


def test_of_several_facts_the_highest_step_is_taken_with_its_grounds():
    marked = {
        "ExpectedWith": ExpectationMeta(expects="likely"),
        "Sworn": ExpectationMeta(expects="expected"),
    }
    proposal = judge_expects(
        S,
        [fact(membership("m1")), fact(membership("oath"), key="f2", kind="Sworn")],
        marked,
    )
    assert proposal is not None
    assert (proposal.how_expected, proposal.grounds) == ("expected", ("oath",))


def test_a_class_not_marked_proposes_nothing():
    assert judge_expects(S, [fact(membership(), kind="SameGroup")], EXPECTED) is None


# ---------------------------------------------------------------------------
# What defeats it
# ---------------------------------------------------------------------------


def test_what_defeats_it_is_shown_and_does_not_lower_the_step():
    ill = Defeater("ill", "Illness", "ann", Span(100, 110))
    elsewhere = Defeater("ill2", "Illness", "ann", Span(500, 600))
    other_class = Defeater("trip", "Voyage", "ann", Span(100, 110))
    of_another = Defeater("ill3", "Illness", "bob", Span(100, 110))
    proposal = judge_expects(
        S, [fact(membership())], EXPECTED, [ill, elsewhere, other_class, of_another]
    )
    assert proposal is not None
    assert (proposal.how_expected, proposal.grounds) == ("expected", ("m1",))
    assert (proposal.how_defeated, proposal.defeaters) == ("exception", ("ill",))
    [defeated] = [r for r in proposal.reasons if r.when == "defeated_by"]
    assert (
        defeated.entity,
        defeated.ground,
        defeated.ground_type,
        defeated.fact_class,
        defeated.certain,
    ) == (
        "ann",
        "ill",
        "Illness",
        "ExpectedWith",
        True,
    )


def test_a_defeater_at_either_end_with_dates_that_only_may_overlap_or_none_is_uncertain():
    army_ill = Defeater("plague", "Plague", "army", Span(105, 300))
    undated = Defeater("ill", "Illness", "ann", None)
    covers = {"ExpectedWith": frozenset({"Illness", "Plague"})}
    proposal = judge_expects(
        S, [fact(membership())], EXPECTED, [army_ill, undated], covers
    )
    assert proposal is not None
    defeated = {r.ground: r for r in proposal.reasons if r.when == "defeated_by"}
    assert set(defeated) == {"plague", "ill"}
    assert not defeated["plague"].certain and defeated["plague"].entity == "army"
    assert not defeated["ill"].certain


def test_with_nothing_that_defeats_it_none_is_said():
    proposal = judge_expects(
        S,
        [fact(membership())],
        {"ExpectedWith": ExpectationMeta(expects="likely")},
        [Defeater("ill", "Illness", "ann", S)],
    )
    assert proposal is not None
    assert (proposal.how_defeated, proposal.defeaters) == (None, ())


# ---------------------------------------------------------------------------
# Authority
# ---------------------------------------------------------------------------

KING = Named("king", "Person", "The king")
REEVE = Named("reeve", "Person", "The reeve")


def office(subject, object_, *, key="o1", span=WIDE):
    return fact(
        membership(f"appointed-{key}", span),
        key=key,
        kind="Over",
        subject=subject,
        object_=object_,
    )


@pytest.mark.parametrize(
    "degree, facts, step, direction",
    [
        # (an order from the addressee's superior: a step above the degree)
        ("possible", [office(KING, REEVE)], "likely", "over"),
        # (an order to one's superior: a step below)
        ("possible", [office(REEVE, KING)], "unlikely", "under"),
        # (no degree: from "possible")
        (None, [office(KING, REEVE)], "likely", "over"),
        # (kept within the steps: never "impossible", never past "expected")
        ("expected", [office(KING, REEVE)], "expected", "over"),
        ("unlikely", [office(REEVE, KING)], "unlikely", "under"),
        ("impossible", [office(REEVE, KING)], "unlikely", "under"),
    ],
)
def test_authority_raises_or_lowers_the_degree_by_a_step(
    degree, facts, step, direction
):
    found = judge_authority(degree, S, ["king"], ["reeve"], facts)
    assert found.proposal is not None
    assert found.proposal.how_expected == step
    assert found.proposal.grounds == ("appointed-o1",)
    assert {r.direction for r in found.proposal.reasons} == {direction}
    assert {r.when for r in found.proposal.reasons} == {"authority"}


def test_authority_both_ways_is_contested_and_proposes_nothing():
    found = judge_authority(
        "possible",
        S,
        ["king"],
        ["reeve"],
        [office(KING, REEVE), office(REEVE, KING, key="o2")],
    )
    assert found.proposal is None
    assert {r.direction for r in found.contested} == {"contested"}
    assert len(found.contested) == 2


def test_authority_with_no_fact_between_the_two_or_none_that_stands_proposes_nothing():
    assert judge_authority("possible", S, ["king"], ["reeve"], []) == Authority()
    stranger = Named("other", "Person", "Someone")
    assert (
        judge_authority("possible", S, ["king"], ["reeve"], [office(KING, stranger)])
        == Authority()
    )
    assert (
        judge_authority(
            "possible",
            S,
            ["king"],
            ["reeve"],
            [office(KING, REEVE, span=Span(500, 600))],
        )
        == Authority()
    )


@pytest.mark.parametrize(
    "start, by, step",
    [
        ("likely", 1, "expected"),
        ("likely", -1, "possible"),
        ("likely", -9, "unlikely"),
        ("expected", 1, "expected"),
        ("impossible", 1, "unlikely"),
    ],
)
def test_a_step_is_moved_within_unlikely_and_expected(start, by, step):
    assert step_by(start, by) == step


def test_the_rules_answer_is_the_one_that_proposes_or_the_higher():
    expects = Proposal("likely", ("m1",))
    raised = Proposal("expected", ("o1",))
    lowered = Proposal("unlikely", ("o1",))
    assert together(None, Authority()) is None
    assert together(expects, Authority()) is expects
    assert together(None, Authority(raised)) is raised
    assert together(expects, Authority(raised)) is raised
    assert together(expects, Authority(lowered)) is expects
    contest = Reason(
        "king", "Person", "The king", "authority", "o1", direction="contested"
    )
    joined = together(expects, Authority(contested=(contest,)))
    assert joined is not None
    assert (joined.how_expected, joined.grounds, joined.reasons) == (
        "likely",
        ("m1",),
        (contest,),
    )
    # (a contest alone proposes nothing)
    assert together(None, Authority(contested=(contest,))) is None


# ---------------------------------------------------------------------------
# The marker on a DerivedEdge class, at initialise()
# ---------------------------------------------------------------------------


def declared(meta, *, symmetric=False):
    from pangloss_derived import DerivedEdge, Object, Subject, SymmetricLabel

    class Person(Entity):
        pass

    class Group(Entity):
        pass

    class Illness(Document):
        sufferer: Person

    if symmetric:

        class Comrades(DerivedEdge):
            _meta = DerivedEdge.Meta(symmetric=True)
            _expectation_meta = meta

            first: Annotated[Person, SymmetricLabel("comrade")]
            second: Annotated[Person, SymmetricLabel("comrade")]

    else:

        class ExpectedWith(DerivedEdge):
            _expectation_meta = meta

            member: Annotated[Person, Subject()]
            group: Annotated[Group, Object()]

    initialise()


def test_a_marked_derived_class_initialises_and_is_found():
    from pangloss_library.rules import authority_classes, expecting_classes

    declared(ExpectationMeta(expects="likely", defeated_by=["Illness"]))
    assert expecting_classes() == {
        "ExpectedWith": ExpectationMeta(expects="likely", defeated_by=["Illness"])
    }
    assert authority_classes() == []


def test_a_class_of_authority_initialises_and_is_found():
    from pangloss_library.rules import authority_classes, expecting_classes

    declared(ExpectationMeta(authority=True))
    assert authority_classes() == ["ExpectedWith"]
    assert expecting_classes() == {}


@pytest.mark.parametrize(
    "meta, symmetric, message",
    [
        (
            ExpectationMeta(expects="impossible"),
            False,
            "ExpectedWith: ExpectationMeta(expects='impossible') is one of 'unlikely', 'possible', 'likely', "
            "'expected'",
        ),
        (
            ExpectationMeta(expects="expected", defeated_by=["Ilness"]),
            False,
            "ExpectedWith: ExpectationMeta(defeated_by=...) names 'Ilness', which is not a class of statements "
            "(documents). Did you mean 'Illness'?",
        ),
        (
            ExpectationMeta(expects="expected", defeated_by=["Person"]),
            False,
            "names 'Person', which is not a class of statements",
        ),
        (
            ExpectationMeta(expects="expected", defeated_by="Illness"),
            False,
            "ExpectationMeta(defeated_by=...) is a list of the names of classes of statements",
        ),
        (
            ExpectationMeta(defeated_by=["Illness"]),
            False,
            "ExpectedWith: ExpectationMeta(defeated_by=...) names what defeats an expectation, and the marker says "
            "none: give `expects=`",
        ),
        (
            ExpectationMeta(authority=True),
            True,
            "Comrades: ExpectationMeta(authority=True) says that the subject of a fact has authority over its "
            "object, and Comrades is symmetric",
        ),
        (
            ExpectationMeta(fictional=True),
            False,
            "ExpectedWith: ExpectationMeta(fictional=...) is for a class of entities, and ExpectedWith is a "
            "DerivedEdge class",
        ),
    ],
)
def test_what_a_marker_on_a_derived_class_cannot_mean_is_refused_by_name(
    meta, symmetric, message
):
    with pytest.raises(PanglossModelError, match=_escaped(message)):
        declared(meta, symmetric=symmetric)


def _escaped(message: str) -> str:
    import re

    return re.escape(message)


def test_the_options_of_a_rule_on_a_model_class_are_refused():
    class Illness(Document):
        _expectation_meta = ExpectationMeta(expects="expected")

    with pytest.raises(
        PanglossModelError,
        match=_escaped(
            "Illness: ExpectationMeta(expects=...) is for a DerivedEdge class of pangloss_derived"
        ),
    ):
        initialise()


@pytest.mark.asyncio
async def test_with_no_marked_class_the_rules_read_nothing_and_say_nothing():
    from pangloss_library.expectations import Asked
    from pangloss_library.rules import by_rules

    class Person(Entity):
        pass

    initialise()
    # (the storage of these tests has no database: a read would fail)
    assert await by_rules(Asked(str(uuid7()), "Person")) is None


# ---------------------------------------------------------------------------
# The route's answer
# ---------------------------------------------------------------------------


def test_the_route_gives_a_rule_s_reasons_its_defeaters_and_how_it_was_defeated():
    statement = Stored("s1", "Activity", "Ann not at the battle", [])
    reason = Reason(
        "ann",
        "Person",
        "Ann",
        "expects",
        "m1",
        "MemberOf",
        fact_class="ExpectedWith",
        other="army",
        other_type="Group",
        other_label="The army",
    )
    defeat = Reason(
        "ann",
        "Person",
        "Ann",
        "defeated_by",
        "ill",
        "Illness",
        dates_certain=False,
        fact_class="ExpectedWith",
    )
    membership_ = Reference(
        "m1", "MemberOf", "Ann, member of the army", [], "there", False
    )
    illness = Reference("ill", "Illness", "Ann ill", [], "there", False)
    answer = Expectations(
        statement,
        ("NegativeExpectation",),
        (),
        proposal=Proposal(
            "expected",
            ("m1",),
            (reason, defeat),
            how_defeated="exception",
            defeaters=("ill",),
        ),
        proposal_grounds=(membership_,),
        proposal_defeaters=(illness,),
    ).as_json()
    assert answer["proposal"] == {
        "howExpected": "expected",
        "grounds": [membership_.as_json()],
        "reasons": [reason.as_json(), defeat.as_json()],
        "howDefeated": "exception",
        "defeaters": [illness.as_json()],
    }
    assert answer["proposal"]["reasons"][0] == {
        "entity": {"id": "ann", "type": "Person", "label": "Ann"},
        "when": "expects",
        "ground": "m1",
        "certain": True,
        "datesCertain": True,
        "oneOf": False,
        "factClass": "ExpectedWith",
        "other": {"id": "army", "type": "Group", "label": "The army"},
        "direction": None,
        "undated": False,
    }
    assert answer["proposal"]["reasons"][1]["certain"] is False
