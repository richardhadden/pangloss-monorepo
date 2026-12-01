"""Liveness in the verdict over the route, `GET /api/compare/{type}/{ref}` (implementation_docs/spaces-and-comparison-
plan.md, step 6.7), on the backend under test: a denied statement's liveness read from a person's judgement (an
`Expectation` of `pangloss-library`) and from what the library's proposers give; "Grimoald was not with the army at
Capua", expected, a notable absence of the army's taking of Capua on its comparison; below likely, a contradiction
weighed; a project with no class of expectation as before. A world of its own, small: an activity of an army."""

import importlib
from types import SimpleNamespace
from typing import no_type_check

import httpx2 as httpx
import pytest
from pangloss_api import create_app

pytestmark = pytest.mark.asyncio(loop_scope="session")


@no_type_check
def declare(expectation: bool = True) -> SimpleNamespace:
    """An army's activity (compared by who carried it out, again and again), with its participants and places; a
    "not"; a factoid; and, with `expectation`, a class of `Expectation` of the activities"""
    import pangloss_compare.models
    import pangloss_library.models
    from pangloss_compare import CompareMeta
    from pangloss_models import (
        Cites,
        Document,
        Entity,
        ModelRegistry,
        SemanticSpace,
        initialise,
    )

    ModelRegistry._reset()
    importlib.reload(pangloss_library.models)
    importlib.reload(pangloss_compare.models)

    class Person(Entity):
        pass

    class Group(Entity):
        pass

    class Place(Entity):
        pass

    class Statement(Document):
        _meta = Document.Meta(abstract=True, create_directly=False)

    class Activity(Statement):
        _compare_meta = CompareMeta(identifying=["carried_out_by"], recurs=True)

        carried_out_by: Group
        participants: list[Person]
        places: list[Place]

    class Not[T](SemanticSpace[T]):
        _meta = SemanticSpace.Meta(logical="not")

    class Factoid(Document):
        statements: list[Statement | Not[Statement]]

    if expectation:

        class NegativeExpectation(pangloss_library.models.Expectation):
            statement: Cites[Statement]
            grounds: list[Cites[Statement]]

    initialise()
    return SimpleNamespace(**locals())


def client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app()), base_url="http://test"
    )


@pytest.fixture
def proposed():
    """The library's proposers replaced by one that proposes, of a statement by its id, the step in `steps` (and
    nothing of any other); put back after"""
    from pangloss_library import expectations

    steps: dict[str, str] = {}

    async def by_hand(asked):
        found = steps.get(asked.id)
        return None if found is None else expectations.Proposal(found)

    saved = list(expectations.proposers)
    expectations.proposers[:] = [by_hand]
    yield steps
    expectations.proposers[:] = saved


@no_type_check
async def capua(m) -> dict[str, str]:
    """The Frankish army took Capua (asserted, in one factoid); Grimoald was not with the army at Capua (denied, in
    another): the ids by name"""

    def ref(id, type):
        return {"type": type, "id": str(id)}

    army = ref((await m.Group.Create(label="The Frankish army").save()).id, "Group")
    grimoald = (await m.Person.Create(label="Grimoald").save()).id
    town = ref((await m.Place.Create(label="Capua").save()).id, "Place")
    took = {
        "type": "Activity",
        "label": "The army takes Capua",
        "carried_out_by": army,
        "participants": [],
        "places": [town],
    }
    without = {
        **took,
        "label": "Grimoald with the army at Capua",
        "participants": [ref(grimoald, "Person")],
    }
    one = await m.Factoid.Create(label="The Franks at Capua", statements=[took]).save()
    other = await m.Factoid.Create(
        label="Grimoald not at Capua",
        statements=[{"type": "Not", "contents": [without]}],
    ).save()
    one = await m.Factoid.get(one.id)
    other = await m.Factoid.get(other.id)
    return {
        "took": str(one.statements[0].id),
        "without": str(other.statements[0].contents[0].id),
        "grimoald": str(grimoald),
    }


async def compared(id: str) -> dict:
    async with client() as api:
        response = await api.get(f"/api/compare/Activity/{id}")
    assert response.status_code == 200, response.text
    return response.json()


def the_pair(answer: dict, other: str) -> dict:
    [pair] = [p for p in answer["pairs"] if p["other"]["id"] == other]
    return pair


@no_type_check
async def test_a_judged_expectation_makes_the_denial_a_notable_absence_of_the_asserted_event(
    clear_database, proposed
):
    m = declare()
    ids = await capua(m)
    # (nothing judged, nothing proposed: a contradiction, as before, and no liveness)
    before = the_pair(await compared(ids["took"]), ids["without"])
    assert before["relation"] == "contradiction"
    assert before["other"]["liveness"] is None
    assert before["strength"] == pytest.approx(before["likelihood"])

    await m.NegativeExpectation.Create(
        label="Grimoald was expected with the army",
        statement={"type": "Activity", "id": ids["without"]},
        how_expected="expected",
        grounds=[],
    ).save()

    answer = await compared(ids["took"])
    pair = the_pair(answer, ids["without"])
    assert pair["relation"] == pair["workedOut"]["relation"] == "notable_absence"
    assert (pair["fields"], pair["how"]) == (["participants"], {"participants": "absent"})  # fmt: skip
    assert pair["likelihood"] >= 0.5
    assert pair["strength"] == pytest.approx(pair["likelihood"])
    assert pair["other"]["liveness"] == {"howExpected": "expected", "judged": True}
    assert pair["other"]["says"] == "denies"
    assert answer["statement"]["liveness"] is None
    # (and from the denial's side, the same)
    back = await compared(ids["without"])
    assert back["statement"]["liveness"] == {"howExpected": "expected", "judged": True}
    assert the_pair(back, ids["took"])["relation"] == "notable_absence"
    # (the pair asked for by itself, as the page of two side by side asks it)
    async with client() as api:
        asked = (await api.get(f"/api/compare/Activity/{ids['took']}", params={"other": ids["without"]})).json()  # fmt: skip
    assert asked["pairs"][0]["relation"] == "notable_absence"
    assert asked["pairs"][0]["other"]["liveness"]["judged"] is True


@no_type_check
async def test_a_proposed_liveness_counts_where_no_one_has_judged_and_a_judgement_overrides_it(
    clear_database, proposed
):
    m = declare()
    ids = await capua(m)
    proposed[ids["without"]] = "likely"
    pair = the_pair(await compared(ids["took"]), ids["without"])
    assert pair["relation"] == "notable_absence"
    assert pair["other"]["liveness"] == {"howExpected": "likely", "judged": False}
    assert pair["strength"] == pytest.approx(pair["likelihood"] * 0.9)

    # (proposed impossible: no absence; the contradiction weighed down)
    proposed[ids["without"]] = "impossible"
    pair = the_pair(await compared(ids["took"]), ids["without"])
    assert pair["relation"] == "contradiction"
    assert pair["other"]["liveness"] == {"howExpected": "impossible", "judged": False}
    assert pair["strength"] == pytest.approx(pair["likelihood"] * 0.1)

    # (a person's judgement, below likely, is taken before what is proposed)
    await m.NegativeExpectation.Create(
        label="Hardly expected",
        statement={"type": "Activity", "id": ids["without"]},
        how_expected="possible",
        grounds=[],
    ).save()
    proposed[ids["without"]] = "expected"
    pair = the_pair(await compared(ids["took"]), ids["without"])
    assert pair["relation"] == "contradiction"
    assert pair["other"]["liveness"] == {"howExpected": "possible", "judged": True}
    assert pair["strength"] == pytest.approx(pair["likelihood"] * 0.7)


@no_type_check
async def test_with_no_class_of_expectation_nothing_has_a_liveness(
    clear_database, proposed
):
    m = declare(expectation=False)
    ids = await capua(m)
    proposed[ids["without"]] = "expected"
    pair = the_pair(await compared(ids["took"]), ids["without"])
    assert pair["relation"] == "contradiction"
    assert pair["other"]["liveness"] is None
