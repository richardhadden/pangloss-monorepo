"""The guard of feasibility (`pangloss_library.feasibility`; the plan's step 8.2): the comparison of a statement's date
with what rules it out (before, after, during; under every reading, under some, under none; a part not known), what
the guard proposes of what it found (a missing date on either side, an alternative, a fictional entity, an entity not
named), which statements count (asserted only), what `what` covers, the marker's checks at `initialise()`, and what
the route says of a proposal. No database: what is read is given."""

import importlib
from typing import no_type_check
from uuid import uuid7

import pytest
from pangloss_core import ClientSettings
from pangloss_core import settings as core_settings
from pangloss_models import (
    Document,
    Entity,
    ModelRegistry,
    PanglossModelError,
    SemanticSpace,
    initialise,
)

from pangloss_library import Excludes, ExpectationMeta
from pangloss_library.expectations import (
    Expectations,
    Proposal,
    Reason,
    Reference,
    Stored,
    new_evidence,
)
from pangloss_library.feasibility import (
    Found,
    Lasting,
    Named,
    Span,
    asserted,
    covers,
    judge,
    lasting_of,
    ruled_out,
    span_of,
    together,
    widest,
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


def dates():
    """The dates of `pangloss_dates` declared again (the registry is reset for each test)"""
    import pangloss_dates.models

    importlib.reload(pangloss_dates.models)
    return pangloss_dates.models


# ---------------------------------------------------------------------------
# The comparison of dates
# ---------------------------------------------------------------------------

# (a death on day 100, known to the day; one in days 100 to 200, a year say; a childhood that starts within 0-10 and
# ends within 100-120)
DAY = Lasting.point(100, 100)
YEAR = Lasting.point(100, 200)
CHILDHOOD = Lasting((0, 10), (100, 120))


@pytest.mark.parametrize(
    "when, statement, by, said",
    [
        # (after a death: later than its latest day under every reading, the same day, earlier)
        ("after", Span(101, 101), DAY, "impossible"),
        ("after", Span(100, 100), DAY, "possible"),
        ("after", Span(50, 99), DAY, None),
        # (a death some day of a year: after the year, within it, before it; a statement that runs over its end)
        ("after", Span(201, 300), YEAR, "impossible"),
        ("after", Span(150, 150), YEAR, "possible"),
        ("after", Span(10, 99), YEAR, None),
        ("after", Span(50, 150), YEAR, "possible"),
        # (before a birth: earlier than its earliest day under every reading, the same day, later)
        ("before", Span(10, 99), DAY, "impossible"),
        ("before", Span(100, 100), DAY, "possible"),
        ("before", Span(101, 300), DAY, None),
        ("before", Span(10, 99), YEAR, "impossible"),
        ("before", Span(150, 150), YEAR, "possible"),
        ("before", Span(201, 250), YEAR, None),
        # (during a childhood: within the part certain under every reading, 11 to 99; over its uncertain start or
        # end; outside it)
        ("during", Span(11, 99), CHILDHOOD, "impossible"),
        ("during", Span(50, 60), CHILDHOOD, "impossible"),
        ("during", Span(10, 50), CHILDHOOD, "possible"),
        ("during", Span(50, 100), CHILDHOOD, "possible"),
        ("during", Span(110, 130), CHILDHOOD, "possible"),
        ("during", Span(121, 130), CHILDHOOD, None),
        # (a date of one moment, marked "during": nothing lies within it under every reading)
        ("during", Span(100, 100), DAY, "possible"),
        ("during", Span(150, 150), YEAR, "possible"),
        ("during", Span(201, 210), YEAR, None),
        # (a part not known: a birth with no known start, a death with no known end; a childhood missing either)
        ("before", Span(0, 1), Lasting(None, (100, 100)), None),
        ("after", Span(500, 500), Lasting((100, 100), None), None),
        ("during", Span(50, 60), Lasting((0, 10), None), None),
        ("during", Span(50, 60), Lasting(None, (100, 120)), None),
    ],
)
def test_a_date_is_ruled_out_under_every_reading_some_or_none(
    when, statement, by, said
):
    assert ruled_out(when, statement, by) == said


def test_a_rule_that_is_none_of_the_three_is_an_error():
    with pytest.raises(ValueError, match="before, after, during"):
        ruled_out("around", Span(1, 2), DAY)


def test_several_dates_are_taken_together_as_widely_as_they_go():
    assert widest([]) is None
    assert widest([Span(10, 20), Span(5, 15)]) == Span(5, 20)
    assert together([]) is None
    assert together([Lasting((0, 10), (100, 120)), Lasting((5, 20), (90, 110))]) == (
        Lasting((0, 20), (90, 120))
    )
    # (one start not known: the start is not known)
    assert together([Lasting(None, (100, 120)), Lasting((5, 20), (90, 110))]) == (
        Lasting(None, (90, 120))
    )


def test_a_statement_s_dates_by_its_fields_and_one_only_unknown_counts_as_none():
    held = {
        "date": ((10, 20), Lasting.point(10, 20)),
        "other": ((5, 30), Lasting((5, 6), (25, 30))),
        "unknown": (None, None),
    }
    assert span_of(held, ["date"]) == Span(10, 20)
    assert span_of(held, ["date", "other"]) == Span(5, 30)
    assert span_of(held, ["unknown"]) is None
    assert span_of(held, []) is None
    assert lasting_of(held, ["other"]) == Lasting((5, 6), (25, 30))
    assert lasting_of(held, ["date", "unknown"]) is None
    assert lasting_of(held, ["nothing"]) is None


# ---------------------------------------------------------------------------
# What the guard proposes of what it found
# ---------------------------------------------------------------------------

HADRIAN = Named("e1", "Person", "Hadrian I")
CHARLES = Named("e2", "Person", "Charlemagne")


def death(id: str, entity: str = "e1", lasting=DAY, **more) -> Found:
    return Found(id, "Death", entity, "after", lasting, **more)


def test_something_ruled_out_under_every_reading_is_impossible_with_what_rules_it_out_as_its_grounds():
    named = {"e1": HADRIAN, "e2": CHARLES}
    found = [death("d1"), death("d2", lasting=YEAR)]
    proposal = judge(Span(101, 101), named, found)
    # (d2 rules it out under some readings only: not a ground of "impossible")
    assert proposal == Proposal("impossible", ("d1",))
    [reason] = proposal.reasons
    assert reason == Reason(
        "e1", "Person", "Hadrian I", "after", ground="d1", ground_type="Death"
    )
    assert reason.certain and reason.as_json() == {
        "entity": {"id": "e1", "type": "Person", "label": "Hadrian I"},
        "when": "after",
        "ground": "d1",
        "certain": True,
        "datesCertain": True,
        "oneOf": False,
        "factClass": None,
        "other": None,
        "direction": None,
        "undated": False,
    }


def test_something_ruled_out_under_some_readings_only_is_possible_with_why():
    proposal = judge(Span(150, 150), {"e1": HADRIAN}, [death("d2", lasting=YEAR)])
    assert proposal == Proposal("possible", ("d2",))
    [reason] = proposal.reasons
    assert (reason.dates_certain, reason.certain) == (False, False)


def test_nothing_is_said_where_nothing_rules_it_out():
    assert judge(Span(50, 60), {"e1": HADRIAN}, [death("d1")]) is None
    assert judge(Span(50, 60), {"e1": HADRIAN}, []) is None


def test_a_missing_date_on_either_side_is_not_judged():
    # (the statement has no date)
    assert judge(None, {"e1": HADRIAN}, [death("d1")]) is None
    # (the death has none, or only an unknown one)
    assert judge(Span(500, 500), {"e1": HADRIAN}, [death("d1", lasting=None)]) is None


def test_what_names_an_entity_the_statement_does_not_name_says_nothing():
    # (a stand-in is never among the entities read, so what rules out an entity it may stand for is not asked)
    assert judge(Span(500, 500), {"e2": CHARLES}, [death("d1")]) is None


def test_an_entity_that_is_one_of_several_alternatives_makes_it_at_most_possible():
    perhaps = Named("e1", "Person", "Hadrian I", one_of=True)
    proposal = judge(Span(500, 500), {"e1": perhaps}, [death("d1")])
    assert proposal == Proposal("possible", ("d1",))
    [reason] = proposal.reasons
    assert (reason.dates_certain, reason.one_of, reason.certain) == (True, True, False)
    # (the death names him as one of several: the same)
    assert judge(
        Span(500, 500), {"e1": HADRIAN}, [death("d1", one_of=True)]
    ) == Proposal("possible", ("d1",))


def test_a_fictional_entity_makes_it_impossible_with_no_ground():
    zarg = Named("e3", "Martian", "Zarglqwargl")
    proposal = judge(None, {"e3": zarg, "e1": HADRIAN}, [], fictional=["e3"])
    assert proposal == Proposal("impossible", ())
    [reason] = proposal.reasons
    assert (reason.when, reason.ground, reason.entity_label) == (
        "fictional",
        None,
        "Zarglqwargl",
    )
    # (one of several it may be: possible)
    perhaps = Named("e3", "Martian", "Zarglqwargl", one_of=True)
    assert judge(None, {"e3": perhaps}, [], fictional=["e3"]).how_expected == (
        "possible"
    )


def test_what_is_certain_decides_and_the_rest_is_left_out():
    found = [death("d2", lasting=YEAR), death("d1")]
    # (after the death of day 100 under every reading, and within the year of the other: that one is left out)
    proposal = judge(Span(150, 150), {"e1": HADRIAN}, found)
    assert proposal == Proposal("impossible", ("d1",))
    assert [r.ground for r in proposal.reasons] == ["d1"]
    proposal = judge(Span(300, 300), {"e1": HADRIAN}, found)
    assert proposal == Proposal("impossible", ("d1", "d2"))
    assert len(proposal.reasons) == 2


def test_the_reasons_are_not_compared_for_new_evidence():
    a = Proposal("impossible", ("d1",), (Reason("e1", "Person", "A", "after", "d1"),))
    b = Proposal("impossible", ("d1",))
    assert a == b
    assert new_evidence("impossible", ["d1"], a) is False


@no_type_check
@pytest.mark.parametrize(
    "path, counts",
    [
        # (a factoid's statement: asserted, it counts)
        ([("document", "Factoid", "statements")], True),
        # (denied, "perhaps", ordered: it does not)
        ([("document", "Factoid", "statements"), ("space", "Not", "contents")], False),
        (
            [("document", "Factoid", "statements"), ("space", "Maybe", "contents")],
            False,
        ),
        (
            [("document", "Factoid", "statements"), ("space", "Ordered", "contents")],
            False,
        ),
        # (a head, by its class)
        ([], True),
    ],
)
def test_only_an_asserted_statement_rules_anything_out(path, counts):
    from pangloss_models import Modal

    class Person(Entity):
        pass

    class Statement(Document):
        _meta = Document.Meta(abstract=True, create_directly=False)

    class Death(Statement):
        died: Person

    class Not[T](SemanticSpace[T]):
        _meta = SemanticSpace.Meta(logical="not")

    class Maybe[T](SemanticSpace[T]):
        _meta = SemanticSpace.Meta(logical=Modal("possibility", "epistemic"))

    class Ordered[T](SemanticSpace[T]):
        _meta = SemanticSpace.Meta(
            logical=Modal("necessity", "command"), fit="prescribes"
        )

    class Factoid(Document):
        statements: list[
            Statement | Not[Statement] | Maybe[Statement] | Ordered[Statement]
        ]

    initialise()
    stored = [
        {"kind": kind, "type": type, "id": str(uuid7()), "field": field}
        for kind, type, field in path
    ]
    assert asserted(stored, "Death") is counts


# ---------------------------------------------------------------------------
# The marker, and its checks at initialise()
# ---------------------------------------------------------------------------


@no_type_check
def marked(excludes=None):
    """A person, a statement class with a date and the marker (the default: a death), a holding of office"""
    Date = dates().Date

    class Person(Entity):
        pass

    class Statement(Document):
        _meta = Document.Meta(abstract=True, create_directly=False)

        date: Date

    class Death(Statement):
        _expectation_meta = ExpectationMeta(
            excludes=excludes
            if excludes is not None
            else [Excludes(entity="died", when="after")]
        )

        died: Person
        text: str = ""

    class HoldingOffice(Statement):
        holder: Person

    class Factoid(Document):
        statements: list[Statement]

    initialise()
    return Person, Death, HoldingOffice


def test_a_marked_class_initialises_and_is_found():
    from pangloss_library.feasibility import (
        expectation_meta,
        fictional_classes,
        marked_classes,
    )

    _, Death, HoldingOffice = marked()
    assert marked_classes() == {"Death": (Excludes(entity="died", when="after"),)}
    assert expectation_meta(HoldingOffice) is None
    assert fictional_classes() == frozenset()
    assert expectation_meta(Death).excludes[0].when == "after"


@no_type_check
def test_a_subclass_has_its_parent_s_marker_and_what_covers_the_classes_below_those_it_names():
    from pangloss_library.feasibility import marked_classes

    Date = dates().Date

    class Person(Entity):
        pass

    class Statement(Document):
        _meta = Document.Meta(abstract=True, create_directly=False)
        date: Date

    class HoldingOffice(Statement):
        holder: Person

    class HoldingHighOffice(HoldingOffice):
        pass

    class Marriage(Statement):
        spouse: Person

    class Childhood(Statement):
        _expectation_meta = ExpectationMeta(
            excludes=[Excludes(entity="child", when="during", what=["HoldingOffice"])]
        )
        child: Person

    class LateChildhood(Childhood):
        pass

    class Factoid(Document):
        statements: list[Statement]

    initialise()
    assert set(marked_classes()) == {"Childhood", "LateChildhood"}
    [rule] = marked_classes()["LateChildhood"]
    assert covers(rule, "HoldingOffice") and covers(rule, "HoldingHighOffice")
    assert not covers(rule, "Marriage")
    assert covers(Excludes(entity="child", when="during"), "Marriage")


@no_type_check
def test_a_fictional_class_of_entities_and_those_below_it():
    from pangloss_library.feasibility import fictional_classes

    class Martian(Entity):
        _expectation_meta = ExpectationMeta(fictional=True)

    class GreenMartian(Martian):
        pass

    class Person(Entity):
        pass

    initialise()
    assert fictional_classes() == {"Martian", "GreenMartian"}


@no_type_check
@pytest.mark.parametrize(
    "excludes, message",
    [
        (
            [Excludes(entity="dead", when="after")],
            r"^Death: Excludes\(entity='dead'\) is not a field of Death\. Did you mean 'died'\?$",
        ),
        (
            [Excludes(entity="text", when="after")],
            r"^Death: Excludes\(entity='text'\) in Death is not a relation\. It names the field of the entity the "
            r"statement is of",
        ),
        (
            [Excludes(entity="died", when="around")],
            r"^Death: Excludes\(when='around'\) is 'before' \(nothing before this, a birth\), 'after' \(nothing after "
            r"this, a death\) or 'during'",
        ),
        (
            [Excludes(entity="died", when="after", what=["HoldingOfice"])],
            r"^Death: Excludes\(what=\.\.\.\) names 'HoldingOfice', which is not a class of statements \(documents\)\. "
            r"Did you mean 'HoldingOffice'\?$",
        ),
        (
            [Excludes(entity="died", when="after", what=["Person"])],
            r"names 'Person', which is not a class of statements",
        ),
        (
            [Excludes(entity="died", when="after", what="HoldingOffice")],
            r"^Death: Excludes\(what=\.\.\.\) is a list of the names of classes of statements",
        ),
        (
            Excludes(entity="died", when="after"),
            r"^Death: ExpectationMeta\(excludes=\.\.\.\) is a list of Excludes\(\.\.\.\), not",
        ),
        (
            ["died"],
            r"^Death: ExpectationMeta\(excludes=\.\.\.\) is a list of Excludes\(\.\.\.\), and it has 'died'$",
        ),
    ],
)
def test_what_a_marker_cannot_mean_is_refused_by_name(excludes, message):
    with pytest.raises(PanglossModelError, match=message):
        marked(excludes)


@no_type_check
def test_a_marked_class_with_no_date_is_refused():
    dates()

    class Person(Entity):
        pass

    class Birth(Document):
        _expectation_meta = ExpectationMeta(
            excludes=[Excludes(entity="born", when="before")]
        )
        born: Person

    with pytest.raises(
        PanglossModelError,
        match=r"^Birth: ExpectationMeta\(excludes=\.\.\.\) rules out by the date of a statement, and Birth has no "
        r"date of pangloss_dates, so it could never rule anything out",
    ):
        initialise()


@no_type_check
def test_a_marked_class_without_pangloss_dates_is_refused():
    class Person(Entity):
        pass

    class Birth(Document):
        _expectation_meta = ExpectationMeta(
            excludes=[Excludes(entity="born", when="before")]
        )
        born: Person

    with pytest.raises(
        PanglossModelError, match="pangloss_dates, which is not installed"
    ):
        initialise()


@no_type_check
def test_excludes_only_on_documents_and_fictional_only_on_entities():
    class Person(Entity):
        _expectation_meta = ExpectationMeta(
            excludes=[Excludes(entity="x", when="after")]
        )

    with pytest.raises(
        PanglossModelError,
        match=r"^Person: ExpectationMeta\(excludes=\.\.\.\) is for a class of statements \(documents\).* Person is a "
        r"class of entities$",
    ):
        initialise()
    ModelRegistry._reset()

    class Letter(Document):
        _expectation_meta = ExpectationMeta(fictional=True)

    with pytest.raises(
        PanglossModelError,
        match=r"^Letter: ExpectationMeta\(fictional=True\) is for a class of entities .* Letter is a class of "
        r"documents$",
    ):
        initialise()


@no_type_check
def test_a_field_narrowed_by_a_subclass_counts_as_the_field_it_narrows():
    from pangloss_models import FieldSubclassing, RelationConfig
    from typing import Annotated

    from pangloss_library.feasibility import holders, marked_classes

    Date = dates().Date

    class Person(Entity):
        pass

    class Statement(Document):
        _meta = Document.Meta(abstract=True, create_directly=False)
        date: Date
        involves: list[Person]

    class Death(Statement):
        _expectation_meta = ExpectationMeta(
            excludes=[Excludes(entity="involves", when="after")]
        )
        died: Annotated[
            Person,
            RelationConfig(
                subclasses_parent_fields=[
                    FieldSubclassing("involves", field_on_model=Statement)
                ]
            ),
        ]

    class Factoid(Document):
        statements: list[Statement]

    initialise()
    assert holders(Death, "involves") == ["died"]
    assert "Death" in marked_classes()


# ---------------------------------------------------------------------------
# The guard, the hook and the route's answer
# ---------------------------------------------------------------------------


def test_the_guard_is_the_first_proposer():
    from pangloss_library import expectations, feasibility

    assert expectations.proposers[0] is feasibility.guard


@pytest.mark.asyncio
async def test_with_no_marker_anywhere_the_guard_reads_nothing_and_says_nothing():
    from pangloss_library.expectations import Asked
    from pangloss_library.feasibility import guard

    class Person(Entity):
        pass

    initialise()
    # (the storage of these tests has no database: a read would fail)
    assert await guard(Asked(str(uuid7()), "Person")) is None


def test_the_route_gives_the_proposal_its_grounds_as_references_and_its_reasons():
    statement = Stored("s1", "Activity", "Hadrian at the coronation", [])
    reason = Reason("e1", "Person", "Hadrian I", "after", "d1", "Death")
    death = Reference("d1", "Death", "Hadrian I died", [], "there", False)
    answer = Expectations(
        statement,
        ("NegativeExpectation",),
        (),
        proposal=Proposal("impossible", ("d1",), (reason,)),
        proposal_grounds=(death,),
    ).as_json()
    assert answer["proposal"] == {
        "howExpected": "impossible",
        "grounds": [death.as_json()],
        "reasons": [reason.as_json()],
        "howDefeated": None,
        "defeaters": [],
    }
    assert Expectations(statement, (), ()).as_json()["proposal"] is None
