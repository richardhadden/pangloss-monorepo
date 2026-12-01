"""Expectations seen from an entity and from a document (`pangloss_library.absences`; implementation_docs/expectations.md,
"Notable absences, and denials worth recording"; the plan's step 8.5), on the backend under test, with
`pangloss-derived`'s worker: `GET /api/absences/{id}` lists the denied statements naming a person whose positive was
likely or expected (a judged one, one a rule suggests, one judged below likely left out, an asserted, a prescribed and
an unjudged one with nothing proposed left out; one naming an entity merged into the person; one the reader may not
see kept by its id alone; the cap); `GET /api/impossible-denials/{id}` lists the denied statements of a document whose
positive was impossible (the guard's, with its reason and ground, or judged so)."""

import importlib
from types import SimpleNamespace
from typing import Annotated, no_type_check
from uuid import uuid4

import pytest
from pangloss_core import settings as core_settings
from pangloss_models import (
    Cites,
    Document,
    Entity,
    Modal,
    SemanticSpace,
    initialise,
)
from pangloss_testing.live import run

from .test_merge_api import api  # noqa: F401

pytestmark = pytest.mark.asyncio(loop_scope="session")


@no_type_check
def models():
    # (the registry was reset, and a module is only run once: the library's models and the dates are declared again)
    import pangloss_dates.models
    import pangloss_library.models

    importlib.reload(pangloss_dates.models)
    importlib.reload(pangloss_library.models)
    library = pangloss_library.models
    Date = pangloss_dates.models.Date
    from pangloss_derived import DerivedEdge, Object, Subject, Var, rule

    from pangloss_library import Excludes, ExpectationMeta

    class Person(Entity):
        pass

    class Group(Entity):
        pass

    class Statement(Document):
        _meta = Document.Meta(abstract=True, create_directly=False)

        date: Date | None = None

    class Battle(Statement):
        side: Group
        fighters: list[Person]

    class MemberOf(Statement):
        member: Person
        group: Group

    class Feast(Statement):
        guests: list[Person]

    class Death(Statement):
        _expectation_meta = ExpectationMeta(
            excludes=[Excludes(entity="died", when="after")]
        )

        died: Person

    class Not[T](SemanticSpace[T]):
        _meta = SemanticSpace.Meta(logical="not")

    class Ordered[T](SemanticSpace[T]):
        _meta = SemanticSpace.Meta(
            logical=Modal("necessity", "command"), fit="prescribes"
        )

    class Factoid(Document):
        statements: list[Statement | Not[Statement] | Ordered[Statement]]

    class Note(Document):
        text: str

    class NegativeExpectation(library.Expectation):
        statement: Cites[Statement]
        grounds: list[Cites[Statement]]

    class ExpectedWith(DerivedEdge):
        _expectation_meta = ExpectationMeta(expects="expected")

        member: Annotated[Person, Subject()]
        group: Annotated[Group, Object()]

    @rule
    def expected_with(a: Var[Person], g: Var[Group]):
        return ExpectedWith.Derive(member=a, group=g).when(
            MemberOf.Where(member=a, group=g)
        )

    initialise()
    return SimpleNamespace(
        Person=Person,
        Group=Group,
        Factoid=Factoid,
        Note=Note,
        NegativeExpectation=NegativeExpectation,
    )


@pytest.fixture(autouse=True)
def the_library_s_proposers():
    """The library's proposers, the guard and the rules (another test may have left its own); rules compiled afresh"""
    from pangloss_derived import store

    from pangloss_library import expectations, feasibility, rules

    saved = list(expectations.proposers)
    expectations.proposers[:] = [feasibility.guard, rules.by_rules]
    store._compiled.clear()
    yield
    expectations.proposers[:] = saved
    store._compiled.clear()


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


@no_type_check
async def factoid(m, label: str, statement: dict, *, space: str | None = None):
    """A factoid of one statement (in the space `space`, if any): the statement's id and the factoid's"""
    held = statement if space is None else {"type": space, "contents": [statement]}
    made = await m.Factoid.Create(label=label, statements=[held]).save(detail=True)
    first = made.statements[0]
    return str(first.id if space is None else first.contents[0].id), str(made.id)


@no_type_check
async def expect(m, statement: str, how: str, label: str):
    return await m.NegativeExpectation.Create(
        label=label,
        statement=ref("Statement", statement),
        grounds=[],
        how_expected=how,
    ).save()


def feast(label: str, *guests, when: dict | None = None) -> dict:
    return {
        "type": "Feast",
        "label": label,
        "date": when or day(1301),
        "guests": [ref("Person", each) for each in guests],
    }


async def derive() -> None:
    from pangloss_derived.worker import run_pending_derivations

    await run_pending_derivations()


@no_type_check
async def test_an_entity_s_notable_absences_are_its_denied_statements_judged_or_suggested_likely_or_expected(
    library_installed,
    db_driver,
    api,  # noqa: F811
):
    m = models()
    client, users = await api()
    ann = (await m.Person.Create(label="Ann").save()).id
    bob = (await m.Person.Create(label="Bob").save()).id
    anne = (await m.Person.Create(label="Anne").save()).id
    army = (await m.Group.Create(label="The army").save()).id

    # (a rule suggests it: Ann was a member of the army that fought)
    await factoid(
        m,
        "Ann in the army",
        {
            "type": "MemberOf",
            "label": "Ann in the army",
            "date": day(1300),
            "member": ref("Person", ann),
            "group": ref("Group", army),
        },
    )
    battle, _ = await factoid(
        m,
        "Ann not in the battle",
        {
            "type": "Battle",
            "label": "The battle, with Ann",
            "date": day(1300, 5, 3),
            "side": ref("Group", army),
            "fighters": [ref("Person", ann)],
        },
        space="Not",
    )
    # (judged: likely; with Bob)
    wedding, _ = await factoid(
        m, "Not at the wedding", feast("The wedding", ann, bob), space="Not"
    )
    judged = await expect(m, wedding, "likely", "Ann was likely at the wedding")
    # (judged below likely: left out, though a later judgement counts over an earlier one)
    fair, _ = await factoid(m, "Not at the fair", feast("The fair", ann), space="Not")
    await expect(m, fair, "expected", "Expected at the fair")
    await expect(m, fair, "unlikely", "Unlikely at the fair, on second thoughts")
    # (denied, and nothing proposed or judged: left out)
    await factoid(m, "Not at the market", feast("The market", ann), space="Not")
    # (asserted, and ordered: left out, whatever is judged of them)
    await factoid(m, "At the feast", feast("The feast", ann))
    ordered, _ = await factoid(
        m, "Ordered to the council", feast("The council", ann), space="Ordered"
    )
    await expect(m, ordered, "expected", "Expected at the council")
    # (naming Anne, merged into Ann later: counts as Ann)
    synod, _ = await factoid(
        m, "Not at the synod", feast("The synod", anne), space="Not"
    )
    await expect(m, synod, "expected", "Anne was expected at the synod")
    await m.Person.merge(absorb=anne, into=ann)
    await derive()

    answer = await client.get(f"/api/absences/{ann}")
    assert answer.status_code == 200, answer.text
    found = answer.json()
    assert found["entity"] == {"id": str(ann), "type": "Person", "label": "Ann"}
    rows = {row["statement"]["id"]: row for row in found["absences"]}
    assert set(rows) == {battle, wedding, synod}
    # (expected first, then likely)
    assert [row["howExpected"] for row in found["absences"]] == [
        "expected",
        "expected",
        "likely",
    ]
    assert found["absences"][-1]["statement"]["id"] == wedding
    assert (found["considered"], found["notConsidered"]) == (5, 0)

    suggested = rows[battle]
    assert (
        suggested["howExpected"],
        suggested["judged"],
        suggested["expectation"],
    ) == (
        "expected",
        False,
        None,
    )
    statement = suggested["statement"]
    assert (statement["type"], statement["label"], statement["state"]) == (
        "Battle",
        "The battle, with Ann",
        "there",
    )
    assert [entry["type"] for entry in statement["path"]] == ["Factoid", "Not"]
    assert suggested["others"] == [
        {"id": str(army), "type": "Group", "label": "The army"}
    ]

    by_a_person = rows[wedding]
    assert (by_a_person["howExpected"], by_a_person["judged"]) == ("likely", True)
    assert by_a_person["expectation"] == {
        "id": str(judged.id),
        "type": "NegativeExpectation",
        "label": "Ann was likely at the wedding",
    }
    assert by_a_person["others"] == [{"id": str(bob), "type": "Person", "label": "Bob"}]
    assert rows[synod]["judged"] is True and rows[synod]["others"] == []

    # (Bob: the wedding is his too)
    bobs = (await client.get(f"/api/absences/{bob}")).json()
    [row] = bobs["absences"]
    assert row["statement"]["id"] == wedding
    assert row["others"] == [{"id": str(ann), "type": "Person", "label": "Ann"}]

    # (not an entity, not there, merged into another, not a UUID)
    note = (await m.Note.Create(label="A note", text="nothing").save()).id
    for id in (note, uuid4(), anne):
        assert (await client.get(f"/api/absences/{id}")).status_code == 404, id
    assert (await client.get("/api/absences/nothing")).status_code == 422

    # (a statement the reader may not see: kept by its id, with no label, path or other entities; and a judgement
    # the reader may not see does not count)
    run(
        db_driver,
        "MATCH (f:Factoid {label: 'Not at the wedding'}) SET f.published = false",
    )
    anonymous = (await client.get(f"/api/absences/{ann}")).json()
    [hidden] = [r for r in anonymous["absences"] if r["statement"]["id"] == wedding]
    assert hidden["statement"]["state"] == "hidden"
    assert (hidden["statement"]["label"], hidden["statement"]["path"]) == (None, [])
    assert hidden["others"] == []
    logged_in = (await client.get(f"/api/absences/{ann}", headers=users["ann"])).json()
    [seen] = [r for r in logged_in["absences"] if r["statement"]["id"] == wedding]
    assert seen["statement"]["label"] == "The wedding"
    run(db_driver, "MATCH (f:Factoid) SET f.published = true")
    run(
        db_driver,
        "MATCH (x:NegativeExpectation {label: 'Anne was expected at the synod'}) SET x.published = false",
    )
    anonymous = (await client.get(f"/api/absences/{ann}")).json()
    assert synod not in {r["statement"]["id"] for r in anonymous["absences"]}


@no_type_check
async def test_the_statements_considered_are_capped_and_those_left_counted(
    library_installed,
    api,  # noqa: F811
):
    from pangloss_library.absences import notable_absences

    m = models()
    await api()
    ann = (await m.Person.Create(label="Ann").save()).id
    denied = []
    for n in range(4):
        statement, _ = await factoid(
            m, f"Not at feast {n}", feast(f"Feast {n}", ann), space="Not"
        )
        denied.append(statement)
    # (one judged: considered first)
    await expect(m, denied[3], "expected", "Expected at feast 3")

    found = await notable_absences(str(ann), True, most=2)
    assert (found.considered, found.not_considered) == (2, 2)
    assert [a.statement.id for a in found.absences] == [denied[3]]
    everything = await notable_absences(str(ann), True)
    assert (everything.considered, everything.not_considered) == (4, 0)


@no_type_check
async def test_a_document_s_denials_of_what_could_not_have_happened_are_worth_recording(
    library_installed,
    db_driver,
    api,  # noqa: F811
):
    m = models()
    client, users = await api()
    hadrian = (await m.Person.Create(label="Hadrian I").save()).id
    ann = (await m.Person.Create(label="Ann").save()).id
    died, _ = await factoid(
        m,
        "Annals: Hadrian dies",
        {
            "type": "Death",
            "label": "Hadrian dies",
            "date": day(795, 12, 25),
            "died": ref("Person", hadrian),
        },
    )
    coronation, annals = await factoid(
        m,
        "Not at the coronation",
        feast("The coronation", hadrian, when=day(800, 12, 25)),
        space="Not",
    )
    # (judged impossible, with nothing proposed)
    moon, judged_doc = await factoid(
        m, "Not on the moon", feast("On the moon", ann), space="Not"
    )
    judged = await expect(m, moon, "impossible", "Ann could not be on the moon")
    # (impossible, but asserted: nothing to say; judged likely: nothing either)
    _, plain = await factoid(
        m,
        "At the coronation",
        feast("The coronation, again", hadrian, when=day(800, 12, 25)),
    )
    wedding, likely = await factoid(
        m, "Not at the wedding", feast("The wedding", ann), space="Not"
    )
    await expect(m, wedding, "likely", "Likely at the wedding")

    answer = await client.get(f"/api/impossible-denials/{annals}")
    assert answer.status_code == 200, answer.text
    found = answer.json()
    assert found["document"]["id"] == annals
    [denial] = found["denials"]
    assert denial["statement"]["id"] == coronation
    assert denial["statement"]["label"] == "The coronation"
    assert (denial["judged"], denial["expectation"]) == (False, None)
    [reason] = denial["reasons"]
    assert (reason["entity"]["id"], reason["when"], reason["ground"]) == (
        str(hadrian),
        "after",
        died,
    )
    [ground] = denial["grounds"]
    assert (ground["id"], ground["label"], ground["state"]) == (
        died,
        "Hadrian dies",
        "there",
    )
    # (asked of the statement's own page: it is in itself)
    assert [
        d["statement"]["id"]
        for d in (await client.get(f"/api/impossible-denials/{coronation}")).json()[
            "denials"
        ]
    ] == [coronation]

    by_a_person = (await client.get(f"/api/impossible-denials/{judged_doc}")).json()
    [denial] = by_a_person["denials"]
    assert (denial["judged"], denial["expectation"]["id"], denial["reasons"]) == (
        True,
        str(judged.id),
        [],
    )
    for nothing in (plain, likely, died):
        assert (await client.get(f"/api/impossible-denials/{nothing}")).json()[
            "denials"
        ] == [], nothing

    # (an entity, nothing there, one the reader may not see)
    for id in (hadrian, uuid4()):
        assert (await client.get(f"/api/impossible-denials/{id}")).status_code == 404
    run(
        db_driver,
        "MATCH (f:Factoid {label: 'Not at the coronation'}) SET f.published = false",
    )
    assert (await client.get(f"/api/impossible-denials/{annals}")).status_code == 404
    assert (
        await client.get(f"/api/impossible-denials/{annals}", headers=users["ann"])
    ).status_code == 200
