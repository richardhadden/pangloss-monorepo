"""Liveness in the verdict (`pangloss_compare.maths`; implementation_docs/spaces-and-comparison-plan.md, step 6.7): a
contradiction or a tension weighed by how expected the denied statement's positive was (`Told.liveness`,
`maths.LIVENESS`), and "expected, and did not", a relation of its own (`notable_absence`). No database."""

import dataclasses

import pytest
from pangloss_compare import maths
from pangloss_compare.maths import Rules, verdict

from test_compare_maths import (
    ASSERTED,
    DENIED,
    REPORTED,
    REPORTED_NOT,
    RULES,
    day,
    gathering,
    told,
)


def denied(statement: maths.Told, liveness: str | None) -> maths.Told:
    return dataclasses.replace(statement, liveness=liveness)


# -- a contradiction weighed --


@pytest.mark.parametrize("liveness", ["impossible", "unlikely", "possible", "likely", "expected"])  # fmt: skip
def test_a_contradiction_is_weighed_by_the_denial_s_liveness_and_stays_a_contradiction(liveness):  # fmt: skip
    plain = verdict(gathering(), gathering(DENIED), RULES)
    weighed = verdict(gathering(), denied(gathering(DENIED), liveness), RULES)
    assert weighed.relation == plain.relation == "contradiction"
    assert weighed.likelihood == plain.likelihood
    assert weighed.strength == pytest.approx(plain.strength * maths.LIVENESS[liveness])
    # (either way round)
    other_way = verdict(denied(gathering(DENIED), liveness), gathering(), RULES)
    assert other_way.strength == pytest.approx(weighed.strength)


def test_the_weights_of_liveness_rise_with_it_and_unjudged_is_as_before():
    steps = ["impossible", "unlikely", "possible", "likely", "expected"]
    weights = [maths.LIVENESS[step] for step in steps]
    assert weights == sorted(weights) and weights[-1] == 1.0
    assert maths.LIVENESS[None] == 1.0
    # (no one has judged it, nothing proposes: the strength is what it was)
    plain = verdict(gathering(), gathering(DENIED), RULES)
    assert plain.strength == pytest.approx(plain.likelihood)
    unjudged = verdict(gathering(), denied(gathering(DENIED), None), RULES)
    assert (unjudged.relation, unjudged.strength) == (
        "contradiction",
        pytest.approx(unjudged.likelihood),
    )


def test_a_denial_of_the_impossible_comes_after_one_of_the_expected():
    impossible = verdict(gathering(), denied(gathering(DENIED), "impossible"), RULES)
    expected = verdict(gathering(), denied(gathering(DENIED), "expected"), RULES)
    assert impossible.strength < expected.strength


def test_a_tension_is_weighed_by_the_side_that_denies_or_leans_against():
    against = verdict(gathering(), denied(gathering(REPORTED_NOT), "unlikely"), RULES)
    plain = verdict(gathering(), gathering(REPORTED_NOT), RULES)
    assert against.relation == plain.relation == "tension"
    assert against.strength == pytest.approx(plain.strength * maths.LIVENESS["unlikely"])  # fmt: skip
    # (a denial, and a report that it happened: the denial's)
    weighed = verdict(denied(gathering(DENIED), "possible"), gathering(REPORTED), RULES)
    plain = verdict(gathering(DENIED), gathering(REPORTED), RULES)
    assert weighed.relation == "tension"
    assert weighed.strength == pytest.approx(plain.strength * maths.LIVENESS["possible"])  # fmt: skip
    # (a liveness on the side that reports it happened weighs nothing)
    assert verdict(gathering(DENIED), denied(gathering(REPORTED), "impossible"), RULES).strength == pytest.approx(plain.strength)  # fmt: skip


def test_what_is_not_a_contradiction_nor_a_tension_is_not_weighed():
    for first, second in ((DENIED, DENIED), (DENIED, REPORTED_NOT)):
        plain = verdict(gathering(first), gathering(second), RULES)
        weighed = verdict(denied(gathering(first), "impossible"), denied(gathering(second), "impossible"), RULES)  # fmt: skip
        assert weighed.relation == plain.relation
        assert weighed.strength == pytest.approx(plain.strength)


# -- expected, and did not --

# (the demo's: an activity of an agent, again and again, that names its participants and places beside)
ACTIVITY = {"Activity": Rules(("carried_out_by",), recurs=True)}


def capua(signature=ASSERTED, people=(), liveness=None, when=None, place="capua", **more):  # fmt: skip
    """The Frankish army at Capua in 787 (a year), with these participants (`people`), each statement its own
    factoid and source"""
    found = told(
        "Activity",
        signature,
        day(787) if when is None else when,
        carried_out_by="army",
        **({"participants": people} if people else {}),
        **({"places": place} if place else {}),
        **more,
    )
    return dataclasses.replace(found, head=found.id, source=f"source of {found.id}", liveness=liveness)  # fmt: skip


@pytest.mark.parametrize("liveness", ["likely", "expected"])
def test_the_denial_of_someone_expected_at_an_asserted_event_is_a_notable_absence(liveness):  # fmt: skip
    """The army took Capua; "Grimoald was not with the army at Capua", and he was expected there"""
    took = capua()
    without = capua(DENIED, ["grimoald"], liveness)
    found = verdict(took, without, ACTIVITY)
    assert found.relation == "notable_absence"
    assert (found.fields, found.how) == (("participants",), {"participants": "absent"})
    assert found.likelihood >= 0.5
    assert found.strength == pytest.approx(found.likelihood * maths.LIVENESS[liveness])
    assert found.one_event
    # (either way round)
    assert verdict(without, took, ACTIVITY).relation == "notable_absence"
    assert verdict(without, took, ACTIVITY).strength == pytest.approx(found.strength)


def test_where_the_assertion_names_who_was_there_the_denial_must_name_them_too():
    """Who was there is said: a denial that names them all and him beside is a notable absence; one that names him
    in their place is of another thing (a "not" whose fields differ: `nothing`), however expected he was"""
    took = capua(people=["arichis"])
    with_him = capua(DENIED, ["arichis", "grimoald"], "expected")
    found = verdict(took, with_him, ACTIVITY)
    assert (found.relation, found.fields) == ("notable_absence", ("participants",))
    assert maths.absent_from(took, with_him) == {
        "participants": frozenset({"grimoald"})
    }
    in_their_place = capua(DENIED, ["grimoald"], "expected")
    assert verdict(took, in_their_place, ACTIVITY).relation == "nothing"
    assert maths.absent_from(took, in_their_place) == {}


def test_a_notable_absence_of_what_only_leans_against_is_weighed_by_its_degree_too():
    found = verdict(capua(), capua(REPORTED_NOT, ["grimoald"], "likely"), ACTIVITY)
    assert found.relation == "notable_absence"
    assert found.strength == pytest.approx(found.likelihood * maths.DEGREES["likely"] * maths.LIVENESS["likely"])  # fmt: skip


@pytest.mark.parametrize("liveness", [None, "impossible", "unlikely", "possible"])
def test_below_likely_it_is_no_notable_absence_and_stays_as_it_was(liveness):
    # (the assertion silent on who took part: a contradiction, as before, weighed)
    silent = verdict(capua(), capua(DENIED, ["grimoald"], liveness), ACTIVITY)
    plain = verdict(capua(), capua(DENIED, ["grimoald"]), ACTIVITY)
    assert silent.relation == plain.relation == "contradiction"
    assert silent.strength == pytest.approx(plain.strength * maths.LIVENESS[liveness])
    # (the assertion naming others: nothing)
    assert verdict(capua(people=["arichis"]), capua(DENIED, ["grimoald"], liveness), ACTIVITY).relation == "nothing"  # fmt: skip


def test_a_denial_naming_nothing_the_assertion_does_not_is_a_contradiction():
    """The same fields: what is denied is what is asserted, however expected it was"""
    took = capua(people=["grimoald"])
    found = verdict(took, capua(DENIED, ["grimoald"], "expected"), ACTIVITY)
    assert found.relation == "contradiction"
    assert found.strength == pytest.approx(found.likelihood)
    # (one that names fewer: also what is asserted, denied)
    assert verdict(capua(people=["grimoald", "arichis"]), capua(DENIED, ["grimoald"], "expected"), ACTIVITY).relation == "contradiction"  # fmt: skip
    # (and a denial of the same, place left out, the same)
    assert verdict(took, capua(DENIED, ["grimoald"], "expected", place=None), ACTIVITY).relation == "contradiction"  # fmt: skip


def test_no_notable_absence_where_anything_else_differs_or_the_event_is_another():
    expected = "expected"
    # (another place, another year: another event, or said nothing of)
    assert verdict(capua(), capua(DENIED, ["grimoald"], expected, place="benevento"), ACTIVITY).relation in ("nothing", "two")  # fmt: skip
    # (a place the assertion does not name, beside its own: still one event, with more said of it)
    assert verdict(capua(), capua(DENIED, ["grimoald"], expected, place=["capua", "the camp"]), ACTIVITY).relation == "notable_absence"  # fmt: skip
    assert verdict(capua(), capua(DENIED, ["grimoald"], expected, when=day(790)), ACTIVITY).relation in ("nothing", "two")  # fmt: skip
    # (no identifying entity both name: another army)
    other = dataclasses.replace(capua(DENIED, ["grimoald"], expected), fields={"carried_out_by": frozenset({"lombards"}), "participants": frozenset({"grimoald"})})  # fmt: skip
    assert verdict(capua(), other, ACTIVITY).relation in ("two", "nothing")


def test_two_denials_or_two_assertions_are_never_a_notable_absence():
    assert verdict(capua(DENIED, liveness="expected"), capua(DENIED, ["grimoald"], "expected"), ACTIVITY).relation != "notable_absence"  # fmt: skip
    assert verdict(capua(), capua(people=["grimoald"]), ACTIVITY).relation == "agree"


def test_a_plain_value_that_differs_is_no_absence():
    rules = {
        "Activity": Rules(("carried_out_by",), recurs=True, values=("activity_type",))
    }
    took = capua(activity_type=maths.value_member("battle"))
    without = capua(
        DENIED, ["grimoald"], "expected", activity_type=maths.value_member("siege")
    )
    assert verdict(took, without, rules).relation == "nothing"
    assert maths.absent_from(took, without) == {"participants": frozenset({"grimoald"})}


def test_the_relation_is_one_of_the_table_and_the_how_is_absent():
    assert "notable_absence" in maths.RELATIONS
    assert maths.ABSENT == "absent"
    assert maths.NOTABLE == ("likely", "expected")
