"""The guard of feasibility of `pangloss-library` (implementation_docs/expectations.md, "The guard of feasibility"; the
plan's step 8.2), on the backend under test: a death recorded makes a statement of the dead person after it
impossible, with the death as its ground (by the guard, and in the route's `proposal`); one recorded after an
expectation was written is new evidence; an uncertain death gives "possible"; a denied one, nothing. And: a birth, a
childhood (a period, by the bounds of its start and its end, and only of the classes it names), an entity merged into
another, one of two alternatives, a fictional entity, and a statement with no date."""

import importlib
from types import SimpleNamespace
from typing import no_type_check

import pytest
from pangloss_core import settings as core_settings
from pangloss_models import Cites, Document, Entity, SemanticSpace, initialise

from .test_merge_api import api  # noqa: F401

pytestmark = pytest.mark.asyncio(loop_scope="session")


def models():
    # (the registry was reset, and a module is only run once: the library's models and the dates are declared again)
    import pangloss_dates.models
    import pangloss_library.models

    importlib.reload(pangloss_dates.models)
    importlib.reload(pangloss_library.models)
    library = pangloss_library.models
    Date = pangloss_dates.models.Date
    from pangloss_library import Excludes, ExpectationMeta

    class Person(Entity):
        pass

    class Martian(Entity):
        _expectation_meta = ExpectationMeta(fictional=True)

    class Statement(Document):
        _meta = Document.Meta(abstract=True, create_directly=False)

        date: Date

    class Activity(Statement):
        participants: list[
            Person
            | Martian
            | library.Identification[library.WeightedAlternative[Person]]  # ty: ignore[invalid-type-form]
        ]

    class Office(Statement):
        holder: Person

    class Birth(Statement):
        _expectation_meta = ExpectationMeta(
            excludes=[Excludes(entity="born", when="before")]
        )

        born: Person

    class Death(Statement):
        _expectation_meta = ExpectationMeta(
            excludes=[Excludes(entity="died", when="after")]
        )

        died: Person

    class Childhood(Statement):
        _expectation_meta = ExpectationMeta(
            excludes=[Excludes(entity="child", when="during", what=["Office"])]
        )

        child: Person

    class Not[T](SemanticSpace[T]):
        _meta = SemanticSpace.Meta(logical="not")

    class Factoid(Document):
        statements: list[Statement | Not[Statement]]  # ty: ignore[invalid-type-form]

    class NegativeExpectation(library.Expectation):
        statement: Cites[Statement]  # ty: ignore[invalid-type-form]
        grounds: list[Cites[Statement]]  # ty: ignore[invalid-type-form]

    initialise()
    return SimpleNamespace(
        Person=Person,
        Martian=Martian,
        Factoid=Factoid,
        NegativeExpectation=NegativeExpectation,
    )


@pytest.fixture(autouse=True)
def only_the_guard():
    """The library's proposers, the guard alone (another test may have left its own)"""
    from pangloss_library import expectations, feasibility

    saved = list(expectations.proposers)
    expectations.proposers[:] = [feasibility.guard]
    yield
    expectations.proposers[:] = saved


@pytest.fixture
def library_installed(monkeypatch):
    """(the library's routes are made only for an installed app)"""
    monkeypatch.setattr(core_settings.SETTINGS, "INSTALLED_APPS", ["pangloss_library"])


def day(year: int, month: int | None = None, day: int | None = None) -> dict:
    found: dict = {"type": "ExactDate", "year": year}
    if month is not None:
        found["month"] = month
    if day is not None:
        found["day"] = day
    return found


def ref(kind: str, id) -> dict:
    return {"type": kind, "id": str(id)}


async def person(m, label: str):
    return (await m.Person.Create(label=label).save()).id


@no_type_check
async def factoid(m, label: str, statement: dict, *, denied: bool = False) -> str:
    """A factoid of one statement (in a "not" where `denied`): the statement's id"""
    held = {"type": "Not", "contents": [statement]} if denied else statement
    made = await m.Factoid.Create(label=label, statements=[held]).save(detail=True)
    first = made.statements[0]
    return str(first.contents[0].id if denied else first.id)


def death(label: str, who, when: dict) -> dict:
    return {"type": "Death", "label": label, "date": when, "died": ref("Person", who)}


def at_coronation(*participants: dict, when: dict | None = None) -> dict:
    return {
        "type": "Activity",
        "label": "At the coronation",
        "date": when or day(800, 12, 25),
        "participants": list(participants),
    }


async def proposed(id: str):
    from pangloss_library.expectations import Asked
    from pangloss_library.feasibility import guard

    return await guard(Asked(id, "Activity"))


# ---------------------------------------------------------------------------
# A death
# ---------------------------------------------------------------------------


@no_type_check
async def test_a_death_recorded_makes_a_statement_of_the_dead_after_it_impossible_with_the_death_as_its_ground(
    library_installed,
    api,  # noqa: F811
):
    m = models()
    client, _ = await api()
    hadrian = await person(m, "Hadrian I")
    died = await factoid(
        m, "Annals: Hadrian dies", death("Hadrian dies", hadrian, day(795, 12, 25))
    )
    denied = await factoid(
        m,
        "Not at the coronation",
        at_coronation(ref("Person", hadrian)),
        denied=True,
    )

    proposal = await proposed(denied)
    assert (proposal.how_expected, proposal.grounds) == ("impossible", (died,))
    [reason] = proposal.reasons
    assert (reason.entity, reason.entity_label, reason.when, reason.certain) == (
        str(hadrian),
        "Hadrian I",
        "after",
        True,
    )

    found = (await client.get(f"/api/expectations/Activity/{denied}")).json()
    assert found["proposal"]["howExpected"] == "impossible"
    [ground] = found["proposal"]["grounds"]
    assert (ground["id"], ground["type"], ground["label"], ground["state"]) == (
        died,
        "Death",
        "Hadrian dies",
        "there",
    )
    assert [entry["type"] for entry in ground["path"]] == ["Factoid"]
    assert found["proposal"]["reasons"] == [
        {
            "entity": {"id": str(hadrian), "type": "Person", "label": "Hadrian I"},
            "when": "after",
            "ground": died,
            "certain": True,
            "datesCertain": True,
            "oneOf": False,
            "factClass": None,
            "other": None,
            "direction": None,
            "undated": False,
        }
    ]

    # (kept with an expectation written now, and so no new evidence)
    made = await m.NegativeExpectation.Create(
        label="Not expected",
        statement=ref("Activity", denied),
        grounds=[],
        how_expected="impossible",
    ).save()
    read = await m.NegativeExpectation.get(made.id)
    assert (read.computed_how_expected, read.computed_grounds) == (
        "impossible",
        [died],
    )
    [shown] = (await client.get(f"/api/expectations/Activity/{denied}")).json()[
        "expectations"
    ]
    assert shown["newEvidence"] is False


@no_type_check
async def test_a_ground_a_reader_may_not_see_is_hidden_in_the_reasons_too(
    library_installed,
    db_driver,
    api,  # noqa: F811
):
    """(the guard reads as the server sees it; a reader who may not see the death is given it as a citation of
    something hidden is given: its id, not its label or its place, as `Reference` does everywhere)"""
    from pangloss_testing.live import run

    m = models()
    client, headers = await api()
    hadrian = await person(m, "Hadrian I")
    died = await factoid(
        m, "Annals: Hadrian dies", death("Hadrian dies", hadrian, day(795, 12, 25))
    )
    denied = await factoid(
        m,
        "Not at the coronation",
        at_coronation(ref("Person", hadrian)),
        denied=True,
    )
    run(db_driver, "MATCH (f:Factoid {label: 'Annals: Hadrian dies'}) SET f.published = false")  # fmt: skip

    anyone = (await client.get(f"/api/expectations/Activity/{denied}")).json()
    assert anyone["proposal"]["howExpected"] == "impossible"
    [ground] = anyone["proposal"]["grounds"]
    assert (ground["id"], ground["label"], ground["path"], ground["state"]) == (died, None, [], "hidden")  # fmt: skip
    assert "Hadrian dies" not in str(anyone["proposal"])

    ann = (
        await client.get(f"/api/expectations/Activity/{denied}", headers=headers["ann"])
    ).json()
    [seen] = ann["proposal"]["grounds"]
    assert (seen["label"], seen["state"]) == ("Hadrian dies", "there")


@no_type_check
async def test_a_death_recorded_after_an_expectation_was_written_is_new_evidence(
    library_installed,
    api,  # noqa: F811
):
    m = models()
    client, _ = await api()
    hadrian = await person(m, "Hadrian I")
    denied = await factoid(
        m, "Not at the coronation", at_coronation(ref("Person", hadrian)), denied=True
    )
    found = (await client.get(f"/api/expectations/Activity/{denied}")).json()
    assert found["proposal"] is None
    await m.NegativeExpectation.Create(
        label="Expected there",
        statement=ref("Activity", denied),
        grounds=[],
        how_expected="expected",
    ).save()
    [shown] = (await client.get(f"/api/expectations/Activity/{denied}")).json()[
        "expectations"
    ]
    assert shown["newEvidence"] is False

    # (the death is recorded later: it counts at once)
    died = await factoid(
        m, "Annals: Hadrian dies", death("Hadrian dies", hadrian, day(795, 12, 25))
    )
    found = (await client.get(f"/api/expectations/Activity/{denied}")).json()
    assert found["proposal"]["howExpected"] == "impossible"
    assert [g["id"] for g in found["proposal"]["grounds"]] == [died]
    assert found["expectations"][0]["newEvidence"] is True


@no_type_check
async def test_an_uncertain_death_gives_possible_and_a_denied_one_nothing(
    clear_database,
):
    m = models()
    hadrian = await person(m, "Hadrian I")
    denied = await factoid(
        m, "Not at the coronation", at_coronation(ref("Person", hadrian)), denied=True
    )
    # (a death denied: nothing)
    await factoid(
        m,
        "Never died then",
        death("Hadrian dies", hadrian, day(795, 12, 25)),
        denied=True,
    )
    assert await proposed(denied) is None
    # (a death some day of the year 800: the coronation may be after it, or not)
    died = await factoid(
        m, "Annals: Hadrian dies", death("Hadrian dies in 800", hadrian, day(800))
    )
    proposal = await proposed(denied)
    assert (proposal.how_expected, proposal.grounds) == ("possible", (died,))
    [reason] = proposal.reasons
    assert (reason.dates_certain, reason.certain) == (False, False)
    # (a death the next year: nothing)
    other = await person(m, "Leo III")
    leo = await factoid(
        m, "Not at the coronation", at_coronation(ref("Person", other)), denied=True
    )
    await factoid(m, "Leo dies", death("Leo dies", other, day(816, 6, 12)))
    assert await proposed(leo) is None


# ---------------------------------------------------------------------------
# A birth, a childhood
# ---------------------------------------------------------------------------


@no_type_check
async def test_a_birth_rules_out_what_is_before_it_and_a_childhood_what_it_names_while_it_lasts(
    clear_database,
):
    from pangloss_library.expectations import Asked
    from pangloss_library.feasibility import guard

    m = models()
    pippin = await person(m, "Pippin of Italy")
    born = await factoid(
        m,
        "Pippin born",
        {
            "type": "Birth",
            "label": "Pippin born",
            "date": day(777),
            "born": ref("Person", pippin),
        },
    )
    childhood = await factoid(
        m,
        "Pippin a child",
        {
            "type": "Childhood",
            "label": "Pippin a child",
            "date": {"type": "Period", "start": day(777), "end": day(791)},
            "child": ref("Person", pippin),
        },
    )
    before = await factoid(
        m,
        "Not at the council",
        at_coronation(ref("Person", pippin), when=day(770)),
        denied=True,
    )
    proposal = await guard(Asked(before, "Activity"))
    assert (proposal.how_expected, proposal.grounds) == ("impossible", (born,))
    assert proposal.reasons[0].when == "before"

    # (an office in 785 lies within the part of the childhood certain under every reading, 31 Dec 777 to 1 Jan 791)
    office = await factoid(
        m,
        "No office",
        {
            "type": "Office",
            "label": "Pippin holds office",
            "date": day(785),
            "holder": ref("Person", pippin),
        },
        denied=True,
    )
    proposal = await guard(Asked(office, "Office"))
    assert (proposal.how_expected, proposal.grounds) == ("impossible", (childhood,))
    assert proposal.reasons[0].when == "during"
    # (in 791, the year the childhood ends: possible)
    late = await factoid(
        m,
        "No office then",
        {
            "type": "Office",
            "label": "Pippin holds office in 791",
            "date": day(791),
            "holder": ref("Person", pippin),
        },
        denied=True,
    )
    proposal = await guard(Asked(late, "Office"))
    assert (proposal.how_expected, proposal.grounds) == ("possible", (childhood,))
    # (an activity in 785: the childhood rules out offices only)
    activity = await factoid(
        m,
        "Not at a meeting",
        at_coronation(ref("Person", pippin), when=day(785)),
        denied=True,
    )
    assert await guard(Asked(activity, "Activity")) is None


# ---------------------------------------------------------------------------
# Merged, alternatives, fictional, undated
# ---------------------------------------------------------------------------


@no_type_check
async def test_a_death_of_an_entity_merged_into_the_one_named_counts(clear_database):
    m = models()
    hadrian = await person(m, "Hadrian I")
    pope = await person(m, "Pope Hadrian")
    died = await factoid(
        m, "Annals: the pope dies", death("The pope dies", pope, day(795, 12, 25))
    )
    denied = await factoid(
        m, "Not at the coronation", at_coronation(ref("Person", hadrian)), denied=True
    )
    assert await proposed(denied) is None
    await m.Person.merge(absorb=pope, into=hadrian)
    proposal = await proposed(denied)
    assert (proposal.how_expected, proposal.grounds) == ("impossible", (died,))
    assert proposal.reasons[0].entity == str(hadrian)


@no_type_check
async def test_one_of_two_alternatives_dead_is_only_possible(clear_database):
    m = models()
    hadrian = await person(m, "Hadrian I")
    leo = await person(m, "Leo III")
    await factoid(m, "Hadrian dies", death("Hadrian dies", hadrian, day(795, 12, 25)))
    identified = {
        "type": "Identification",
        "target": [
            {
                "type": "WeightedAlternative",
                "alternatives": [
                    {
                        "type": "Person",
                        "id": str(id),
                        "edge_properties": {"percent": percent},
                    }
                    for id, percent in ((hadrian, 60), (leo, 40))
                ],
            }
        ],
    }
    denied = await factoid(
        m, "Not the pope at the coronation", at_coronation(identified), denied=True
    )
    proposal = await proposed(denied)
    assert proposal.how_expected == "possible"
    [reason] = proposal.reasons
    assert (reason.dates_certain, reason.one_of) == (True, True)


@no_type_check
async def test_a_fictional_entity_makes_it_impossible_and_a_statement_with_no_date_is_otherwise_not_judged(
    clear_database,
):
    m = models()
    hadrian = await person(m, "Hadrian I")
    zarg = (await m.Martian.Create(label="Zarglqwargl").save()).id
    await factoid(m, "Hadrian dies", death("Hadrian dies", hadrian, day(795, 12, 25)))
    martian = await factoid(
        m, "No Martian there", at_coronation(ref("Martian", zarg)), denied=True
    )
    proposal = await proposed(martian)
    assert (proposal.how_expected, proposal.grounds) == ("impossible", ())
    assert [(r.when, r.entity_label) for r in proposal.reasons] == [
        ("fictional", "Zarglqwargl")
    ]
    # (no date known: the death says nothing)
    undated = await factoid(
        m,
        "Not there, some time",
        at_coronation(ref("Person", hadrian), when={"type": "UnknownDate"}),
        denied=True,
    )
    assert await proposed(undated) is None
