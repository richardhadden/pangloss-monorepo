"""Expectations by rules of `pangloss-library` (implementation_docs/expectations.md, "Expectations by rules"; the plan's
step 8.3), on the backend under test, with `pangloss-derived`'s worker: a membership written makes a denied battle of
the member's group "expected", resting on the membership (by the rules, and in the route's `proposal`); one written
after an expectation is new evidence; an illness at the time is shown as what defeats it, without lowering it; a death
before the battle still makes it "impossible" (the guard wins); a fact of another time, or a membership denied, counts
for nothing; and authority raises or lowers the degree of an order between one who reports to another and the other,
or says it is contested."""

import importlib
from types import SimpleNamespace
from typing import Annotated, no_type_check

import pytest
from pangloss_core import settings as core_settings
from pangloss_models import (
    Attribution,
    Cites,
    Document,
    Entity,
    Modal,
    SemanticSpace,
    initialise,
)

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

    # (what the group did, and who was there)
    class Battle(Statement):
        side: Group
        fighters: list[Person]

    class MemberOf(Statement):
        member: Person
        group: Group

    class Illness(Statement):
        sufferer: Person

    class Death(Statement):
        _expectation_meta = ExpectationMeta(
            excludes=[Excludes(entity="died", when="after")]
        )

        died: Person

    # (one who reports to another: the other has authority over them)
    class ReportsTo(Statement):
        reporter: Person
        superior: Person

    class Errand(Statement):
        runner: Person

    class Not[T](SemanticSpace[T]):
        _meta = SemanticSpace.Meta(logical="not")

    class Ordered[T](SemanticSpace[T]):
        _meta = SemanticSpace.Meta(
            logical=Modal("necessity", "command"), fit="prescribes", degree="possible"
        )

    class Order(Statement):
        given_by: Person
        given_to: Person
        ordered: Annotated[
            Ordered[Statement], Attribution(by="given_by", to="given_to")
        ]

    class Factoid(Document):
        statements: list[Statement | Not[Statement]]

    class NegativeExpectation(library.Expectation):
        statement: Cites[Statement]
        grounds: list[Cites[Statement]]

    class ExpectedWith(DerivedEdge):
        """A member of a group is expected in what the group does"""

        _expectation_meta = ExpectationMeta(expects="expected", defeated_by=["Illness"])

        member: Annotated[Person, Subject()]
        group: Annotated[Group, Object()]

    class HasAuthorityOver(DerivedEdge):
        _expectation_meta = ExpectationMeta(authority=True)

        superior: Annotated[Person, Subject()]
        inferior: Annotated[Person, Object()]

    @rule
    def expected_with(a: Var[Person], g: Var[Group]):
        return ExpectedWith.Derive(member=a, group=g).when(
            MemberOf.Where(member=a, group=g)
        )

    @rule
    def authority(a: Var[Person], b: Var[Person]):
        return HasAuthorityOver.Derive(superior=a, inferior=b).when(
            ReportsTo.Where(reporter=b, superior=a)
        )

    initialise()
    return SimpleNamespace(
        Person=Person,
        Group=Group,
        Factoid=Factoid,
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
async def factoid(m, label: str, statement: dict, *, denied: bool = False) -> str:
    """A factoid of one statement (in a "not" where `denied`): the statement's id"""
    held = {"type": "Not", "contents": [statement]} if denied else statement
    made = await m.Factoid.Create(label=label, statements=[held]).save(detail=True)
    first = made.statements[0]
    return str(first.contents[0].id if denied else first.id)


async def derive() -> None:
    from pangloss_derived.worker import run_pending_derivations

    await run_pending_derivations()


async def proposed(id: str, kind: str = "Battle"):
    from pangloss_library.expectations import Asked, propose

    return await propose(Asked(id, kind))


@no_type_check
async def world(m):
    ann = (await m.Person.Create(label="Ann").save()).id
    army = (await m.Group.Create(label="The army").save()).id
    battle = await factoid(
        m,
        "Ann not in the battle",
        {
            "type": "Battle",
            "label": "The battle, with Ann",
            "date": day(1300, 5, 3),
            "side": ref("Group", army),
            "fighters": [ref("Person", ann)],
        },
        denied=True,
    )
    return ann, army, battle


def membership(ann, army, when: dict | None = None) -> dict:
    found = {
        "type": "MemberOf",
        "label": "Ann in the army",
        "member": ref("Person", ann),
        "group": ref("Group", army),
    }
    if when is not None:
        found["date"] = when
    return found


@no_type_check
async def test_a_membership_makes_a_denied_battle_of_the_group_expected_with_the_membership_as_its_ground(
    library_installed,
    api,  # noqa: F811
):
    m = models()
    client, _ = await api()
    ann, army, battle = await world(m)
    await derive()
    assert await proposed(battle) is None

    member = await factoid(
        m, "Muster roll", membership(ann, army, {"type": "ExactDate", "year": 1300})
    )
    await derive()
    proposal = await proposed(battle)
    assert (proposal.how_expected, proposal.grounds, proposal.how_defeated) == (
        "expected",
        (member,),
        None,
    )
    [reason] = proposal.reasons
    assert (
        reason.when,
        reason.fact_class,
        reason.entity,
        reason.other,
        reason.ground,
        reason.certain,
    ) == ("expects", "ExpectedWith", str(ann), str(army), member, True)

    found = (await client.get(f"/api/expectations/Battle/{battle}")).json()
    assert found["proposal"]["howExpected"] == "expected"
    [ground] = found["proposal"]["grounds"]
    assert (ground["id"], ground["type"], ground["label"]) == (
        member,
        "MemberOf",
        "Ann in the army",
    )
    [shown] = found["proposal"]["reasons"]
    assert (shown["factClass"], shown["entity"]["label"], shown["other"]) == (
        "ExpectedWith",
        "Ann",
        {"id": str(army), "type": "Group", "label": "The army"},
    )
    assert (found["proposal"]["howDefeated"], found["proposal"]["defeaters"]) == (
        None,
        [],
    )


@no_type_check
async def test_a_membership_of_another_time_or_denied_counts_for_nothing(
    library_installed,
    api,  # noqa: F811
):
    m = models()
    await api()
    ann, army, battle = await world(m)
    await factoid(m, "Earlier roll", membership(ann, army, day(1250)))
    await factoid(m, "Not a member", membership(ann, army), denied=True)
    await derive()
    assert await proposed(battle) is None


@no_type_check
async def test_a_membership_written_after_an_expectation_is_new_evidence(
    library_installed,
    api,  # noqa: F811
):
    m = models()
    client, _ = await api()
    ann, army, battle = await world(m)
    await m.NegativeExpectation.Create(
        label="Not expected",
        statement=ref("Battle", battle),
        grounds=[],
        how_expected="unlikely",
    ).save()
    [made] = (await client.get(f"/api/expectations/Battle/{battle}")).json()[
        "expectations"
    ]
    assert made["newEvidence"] is False

    # (no date: it counts, uncertain)
    member = await factoid(m, "Muster roll", membership(ann, army))
    await derive()
    found = (await client.get(f"/api/expectations/Battle/{battle}")).json()
    [made] = found["expectations"]
    assert made["newEvidence"] is True
    assert [g["id"] for g in found["proposal"]["grounds"]] == [member]
    assert found["proposal"]["reasons"][0]["certain"] is False


@no_type_check
async def test_an_illness_at_the_time_is_shown_as_what_defeats_it_and_does_not_lower_it(
    library_installed,
    api,  # noqa: F811
):
    m = models()
    client, _ = await api()
    ann, army, battle = await world(m)
    member = await factoid(m, "Muster roll", membership(ann, army, day(1300)))
    ill = await factoid(
        m,
        "Ann ill",
        {
            "type": "Illness",
            "label": "Ann ill",
            "date": day(1300, 5),
            "sufferer": ref("Person", ann),
        },
    )
    # (one of another year, and one denied: nothing)
    await factoid(
        m,
        "Ann ill before",
        {
            "type": "Illness",
            "label": "Ann ill before",
            "date": day(1290),
            "sufferer": ref("Person", ann),
        },
    )
    await factoid(
        m,
        "Ann not ill",
        {
            "type": "Illness",
            "label": "Ann not ill",
            "date": day(1300, 5, 3),
            "sufferer": ref("Person", ann),
        },
        denied=True,
    )
    await derive()
    proposal = await proposed(battle)
    assert (proposal.how_expected, proposal.grounds) == ("expected", (member,))
    assert (proposal.how_defeated, proposal.defeaters) == ("exception", (ill,))
    [defeated] = [r for r in proposal.reasons if r.when == "defeated_by"]
    # (the illness is of May 1300, the battle of a day in it: the battle is within it, by every reading)
    assert (defeated.entity, defeated.ground, defeated.certain) == (
        str(ann),
        ill,
        True,
    )

    found = (await client.get(f"/api/expectations/Battle/{battle}")).json()
    assert found["proposal"]["howDefeated"] == "exception"
    [shown] = found["proposal"]["defeaters"]
    assert (shown["id"], shown["type"], shown["label"], shown["state"]) == (
        ill,
        "Illness",
        "Ann ill",
        "there",
    )


@no_type_check
async def test_a_death_before_the_battle_still_makes_it_impossible(
    library_installed,
    api,  # noqa: F811
):
    m = models()
    await api()
    ann, army, battle = await world(m)
    await factoid(m, "Muster roll", membership(ann, army, day(1300)))
    died = await factoid(
        m,
        "Ann dies",
        {
            "type": "Death",
            "label": "Ann dies",
            "date": day(1299),
            "died": ref("Person", ann),
        },
    )
    await derive()
    proposal = await proposed(battle)
    assert (proposal.how_expected, proposal.grounds) == ("impossible", (died,))


@no_type_check
async def order(m, by, to, runner) -> str:
    """An order from `by` to `to` that `runner` run an errand: the errand's id"""
    made = await m.Factoid.Create(
        label="An order",
        statements=[
            {
                "type": "Order",
                "label": "The order",
                "date": day(1300),
                "given_by": ref("Person", by),
                "given_to": ref("Person", to),
                "ordered": {
                    "type": "Ordered",
                    "contents": [
                        {
                            "type": "Errand",
                            "label": "The errand",
                            "runner": ref("Person", runner),
                        }
                    ],
                },
            }
        ],
    ).save(detail=True)
    return str(made.statements[0].ordered.contents[0].id)


async def reports(m, reporter, superior, when: dict | None = None) -> str:
    found = {
        "type": "ReportsTo",
        "label": "Reports",
        "reporter": ref("Person", reporter),
        "superior": ref("Person", superior),
    }
    if when is not None:
        found["date"] = when
    return await factoid(m, "Reports", found)


@no_type_check
async def test_authority_raises_or_lowers_an_order_s_degree_or_is_contested(
    library_installed,
    api,  # noqa: F811
):
    m = models()
    client, _ = await api()
    king = (await m.Person.Create(label="The king").save()).id
    reeve = (await m.Person.Create(label="The reeve").save()).id
    down = await order(m, king, reeve, reeve)
    up = await order(m, reeve, king, king)
    await derive()
    # (no fact between the two: the degree stands, nothing proposed)
    assert await proposed(down, "Errand") is None

    # (the reeve reports to the king, in another year: nothing)
    await reports(m, reeve, king, day(1250))
    await derive()
    assert await proposed(down, "Errand") is None

    reporting = await reports(m, reeve, king, day(1300))
    await derive()
    raised = await proposed(down, "Errand")
    assert (raised.how_expected, raised.grounds) == ("likely", (reporting,))
    [reason] = raised.reasons
    assert (reason.when, reason.direction, reason.entity, reason.other) == (
        "authority",
        "over",
        str(king),
        str(reeve),
    )
    lowered = await proposed(up, "Errand")
    assert (lowered.how_expected, lowered.grounds) == ("unlikely", (reporting,))
    assert {r.direction for r in lowered.reasons} == {"under"}
    found = (await client.get(f"/api/expectations/Errand/{down}")).json()
    assert found["proposal"]["howExpected"] == "likely"
    assert found["proposal"]["reasons"][0]["direction"] == "over"

    # (the king reports to the reeve as well: contested, nothing proposed)
    await reports(m, king, reeve)
    await derive()
    assert await proposed(down, "Errand") is None
