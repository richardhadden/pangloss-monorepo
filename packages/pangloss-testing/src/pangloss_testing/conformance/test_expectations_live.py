"""`Expectation` of `pangloss-library`: a person's judgement of how expected a denied (or prescribed) statement's
positive was (implementation_docs/expectations.md; the plan's step 8.1), on the backend under test. Written by the
models and over the API; refused for a statement that is plainly asserted; edited, with what the proposers give kept
again; the route `GET /api/expectations/{type}/{ref}` (each with its grounds as references, newest first, what the
reader may see, the 404s); "changed since cited" when a ground changes; and "new evidence" when what a proposer gives
changes after the expectation was judged."""

import importlib
from types import SimpleNamespace
from typing import no_type_check
from uuid import uuid4

import pytest
from pangloss_core import settings as core_settings
from pangloss_models import (
    Cites,
    Document,
    Entity,
    Modal,
    PanglossWriteRefused,
    SemanticSpace,
    initialise,
)
from pangloss_testing.live import run

from .test_merge_api import api  # noqa: F401

pytestmark = pytest.mark.asyncio(loop_scope="session")


def models():
    # (the registry was reset, and a module is only run once: the library's models are declared again)
    import pangloss_library.models

    importlib.reload(pangloss_library.models)
    Expectation = pangloss_library.models.Expectation

    class Person(Entity):
        pass

    class Group(Entity):
        pass

    class Statement(Document):
        _meta = Document.Meta(abstract=True, create_directly=False)

    class MemberOf(Statement):
        member: Person
        group: Group

    class Not[T](SemanticSpace[T]):
        _meta = SemanticSpace.Meta(logical="not")

    class Ordered[T](SemanticSpace[T]):
        _meta = SemanticSpace.Meta(
            logical=Modal("necessity", "command"), fit="prescribes"
        )

    class Factoid(Document):
        statements: list[Statement | Not[Statement] | Ordered[Statement]]  # ty: ignore[invalid-type-form]

    # (no expectation may cite one)
    class Note(Document):
        text: str

    class NegativeExpectation(Expectation):
        statement: Cites[Statement]  # ty: ignore[invalid-type-form]
        grounds: list[Cites[Statement]]  # ty: ignore[invalid-type-form]

    initialise()
    return SimpleNamespace(
        Person=Person,
        Group=Group,
        Factoid=Factoid,
        Note=Note,
        NegativeExpectation=NegativeExpectation,
    )


@pytest.fixture(autouse=True)
def proposers():
    """The library's proposers, emptied for the test (a test appends its own)"""
    from pangloss_library import expectations

    saved = list(expectations.proposers)
    expectations.proposers.clear()
    yield expectations.proposers
    expectations.proposers[:] = saved


@pytest.fixture
def library_installed(monkeypatch):
    """(the library's routes are made only for an installed app)"""
    monkeypatch.setattr(core_settings.SETTINGS, "INSTALLED_APPS", ["pangloss_library"])


def member(label: str, person, group) -> dict:
    return {
        "type": "MemberOf",
        "label": label,
        "member": {"type": "Person", "id": person},
        "group": {"type": "Group", "id": group},
    }


@no_type_check
async def world(m) -> SimpleNamespace:
    """Grimoald in the Frankish army by one source, never among them by another, and ordered to serve by a third: the
    ids of the three statements and their factoids"""
    grimoald = (await m.Person.Create(label="Grimoald").save()).id
    army = (await m.Group.Create(label="The Frankish army").save()).id
    among = await m.Factoid.Create(
        label="Lorsch: among the Franks",
        statements=[member("Grimoald in the army", grimoald, army)],
    ).save(detail=True)
    never = await m.Factoid.Create(
        label="Liber pontificalis: never among the Franks",
        statements=[
            {
                "type": "Not",
                "contents": [member("Grimoald in the army, not", grimoald, army)],
            }
        ],
    ).save(detail=True)
    ordered = await m.Factoid.Create(
        label="Charlemagne's order",
        statements=[
            {
                "type": "Ordered",
                "contents": [member("Grimoald to serve", grimoald, army)],
            }
        ],
    ).save(detail=True)
    return SimpleNamespace(
        among=among,
        never=never,
        asserted=str(among.statements[0].id),
        denied=str(never.statements[0].contents[0].id),
        prescribed=str(ordered.statements[0].contents[0].id),
    )


def cite(id: str) -> dict:
    return {"type": "MemberOf", "id": id}


@no_type_check
async def expect(
    m,
    statement: str,
    *grounds: str,
    how="expected",
    label="Expected among the Franks",
    **more,
):
    return await m.NegativeExpectation.Create(
        label=label,
        statement=cite(statement),
        grounds=[cite(g) for g in grounds],
        how_expected=how,
        **more,
    ).save(detail=True)


# ---------------------------------------------------------------------------
# Written, refused, edited
# ---------------------------------------------------------------------------


@no_type_check
async def test_an_expectation_of_a_denied_statement_is_written_and_read_with_what_it_cites(
    clear_database,
):
    m = models()
    w = await world(m)
    made = await expect(
        m, w.denied, w.asserted, how_defeated="not_said", note="He was a hostage there"
    )
    read = await m.NegativeExpectation.get(made.id)
    assert (read.how_expected, read.how_defeated, read.note) == (
        "expected",
        "not_said",
        "He was a hostage there",
    )
    assert str(read.statement.target_id) == w.denied
    assert [str(g.target_id) for g in read.grounds] == [w.asserted]
    # (no proposer: nothing was proposed, and nothing kept)
    assert (read.computed_how_expected, read.computed_grounds) == (None, [])


@no_type_check
async def test_an_expectation_of_a_prescribed_statement_is_written_too(clear_database):
    m = models()
    w = await world(m)
    made = await expect(m, w.prescribed, how="likely", label="Likely carried out")
    assert made.how_expected == "likely"


@no_type_check
async def test_an_expectation_of_a_plainly_asserted_statement_is_refused_in_words(
    clear_database,
):
    m = models()
    w = await world(m)
    with pytest.raises(PanglossWriteRefused) as refused:
        await expect(m, w.asserted)
    message = str(refused.value)
    assert "An expectation is of a statement that is denied" in message
    assert "the MemberOf “Grimoald in the army” is asserted as it stands" in message


@no_type_check
async def test_a_ground_that_is_the_statement_itself_is_refused(clear_database):
    m = models()
    w = await world(m)
    with pytest.raises(PanglossWriteRefused, match="among its grounds"):
        await expect(m, w.denied, w.asserted, w.denied)


@no_type_check
async def test_an_expectation_may_be_edited_and_cannot_be_moved_to_an_asserted_statement(
    clear_database,
):
    m = models()
    w = await world(m)
    made = await expect(m, w.denied, w.asserted)
    data = (await m.NegativeExpectation.get(made.id)).model_dump(
        mode="json", exclude={"meta"}
    )
    data |= {
        "how_expected": "likely",
        "how_defeated": "exception",
        "note": "Ill that year",
    }
    await m.NegativeExpectation.Update(**data).save()
    again = await m.NegativeExpectation.get(made.id)
    assert (again.how_expected, again.how_defeated, again.note) == (
        "likely",
        "exception",
        "Ill that year",
    )
    assert again.meta.version == 2

    data = again.model_dump(mode="json", exclude={"meta"})
    # (the citation of the statement made to cite the asserted one)
    data["statement"] |= {"target_id": w.asserted, "target_type": "MemberOf"}
    data["grounds"] = []
    with pytest.raises(PanglossWriteRefused, match="is asserted as it stands"):
        await m.NegativeExpectation.Update(**data).save()


@no_type_check
async def test_what_the_proposers_give_is_kept_on_every_write_whatever_was_sent(
    clear_database, proposers
):
    from pangloss_library.expectations import Asked, Proposal

    m = models()
    w = await world(m)
    said = {"how": "likely", "grounds": (w.asserted,)}
    asked = []

    async def made_up(statement: Asked):
        asked.append(statement)
        return Proposal(said["how"], said["grounds"])

    proposers.append(made_up)
    made = await expect(
        m,
        w.denied,
        computed_how_expected="impossible",
        computed_grounds=["from the client"],
    )
    read = await m.NegativeExpectation.get(made.id)
    assert (read.computed_how_expected, read.computed_grounds) == (
        "likely",
        [w.asserted],
    )
    assert asked == [Asked(w.denied, "MemberOf")]

    # (an update keeps what is proposed then)
    said["how"] = "expected"
    data = read.model_dump(mode="json", exclude={"meta"})
    data["note"] = "looked again"
    await m.NegativeExpectation.Update(**data).save()
    assert (
        await m.NegativeExpectation.get(made.id)
    ).computed_how_expected == "expected"


# ---------------------------------------------------------------------------
# The route
# ---------------------------------------------------------------------------


@no_type_check
async def test_the_route_gives_a_statement_s_expectations_newest_first_with_their_references(
    db_driver,
    library_installed,
    api,  # noqa: F811
):
    m = models()
    client, users = await api()
    w = await world(m)
    first = await expect(m, w.denied, w.asserted, note="A hostage there", label="First")
    second = await expect(
        m, w.denied, how="possible", how_defeated="ground_failed", label="Second"
    )

    answer = await client.get(f"/api/expectations/MemberOf/{w.denied}")
    assert answer.status_code == 200, answer.text
    found = answer.json()
    assert found["classes"] == ["NegativeExpectation"] and found["expectable"] is True
    assert (found["statement"]["id"], found["statement"]["type"]) == (
        w.denied,
        "MemberOf",
    )
    assert found["statement"]["label"] == "Grimoald in the army, not"
    # (the path, for the mark of what it says)
    assert [entry["type"] for entry in found["statement"]["path"]] == ["Factoid", "Not"]
    assert [x["id"] for x in found["expectations"]] == [str(second.id), str(first.id)]
    older = found["expectations"][1]
    assert older["type"] == "NegativeExpectation" and older["label"] == "First"
    assert (older["howExpected"], older["howDefeated"], older["note"]) == (
        "expected",
        "not_said",
        "A hostage there",
    )
    assert (
        older["statement"]["id"] == w.denied and older["statement"]["state"] == "there"
    )
    [ground] = older["grounds"]
    assert (ground["id"], ground["type"], ground["label"], ground["state"]) == (
        w.asserted,
        "MemberOf",
        "Grimoald in the army",
        "there",
    )
    assert [entry["type"] for entry in ground["path"]] == ["Factoid"]
    assert older["changedSinceCited"] is False and older["newEvidence"] is False
    assert older["createdBy"][0]["username"]
    assert found["expectations"][0]["grounds"] == []

    # (asked by a class above its own; and of a statement with none, an empty list)
    assert (await client.get(f"/api/expectations/Statement/{w.denied}")).json() == found
    none = (await client.get(f"/api/expectations/MemberOf/{w.prescribed}")).json()
    assert none["expectations"] == [] and none["classes"] == ["NegativeExpectation"]
    assert none["expectable"] is True
    # (one that is asserted has none, and none may be written of it)
    asserted = (await client.get(f"/api/expectations/MemberOf/{w.asserted}")).json()
    assert asserted["expectations"] == [] and asserted["expectable"] is False

    # (a document no expectation may cite, a class that is not there or not its own, an id that is not there)
    note = (await m.Note.Create(label="A note", text="nothing").save()).id
    for path in (
        f"/api/expectations/Note/{note}",
        f"/api/expectations/Nothing/{w.denied}",
        f"/api/expectations/Note/{w.denied}",
        f"/api/expectations/Person/{w.denied}",
        f"/api/expectations/MemberOf/{uuid4()}",
    ):
        assert (await client.get(path)).status_code == 404, path
    assert (await client.get("/api/expectations/MemberOf/nothing")).status_code == 422

    # (what is not published, only for someone logged in: an expectation, and a statement)
    run(
        db_driver,
        "MATCH (x:NegativeExpectation {label: 'First'}) SET x.published = false",
    )
    anonymous = (await client.get(f"/api/expectations/MemberOf/{w.denied}")).json()
    assert [x["label"] for x in anonymous["expectations"]] == ["Second"]
    logged_in = (
        await client.get(f"/api/expectations/MemberOf/{w.denied}", headers=users["ann"])
    ).json()
    assert [x["label"] for x in logged_in["expectations"]] == ["Second", "First"]
    run(db_driver, "MATCH (x:NegativeExpectation) SET x.published = true")
    run(
        db_driver,
        "MATCH (f:Factoid {label: 'Lorsch: among the Franks'}) SET f.published = false",
    )
    hidden = (await client.get(f"/api/expectations/MemberOf/{w.denied}")).json()
    [ground] = hidden["expectations"][1]["grounds"]
    assert (ground["state"], ground["label"], ground["path"]) == ("hidden", None, [])
    run(
        db_driver,
        "MATCH (f:Factoid {label: 'Liber pontificalis: never among the Franks'}) SET f.published = false",
    )
    assert (
        await client.get(f"/api/expectations/MemberOf/{w.denied}")
    ).status_code == 404
    assert (
        await client.get(f"/api/expectations/MemberOf/{w.denied}", headers=users["ann"])
    ).status_code == 200


@no_type_check
async def test_an_expectation_is_written_over_the_api_and_one_of_an_asserted_statement_refused(
    library_installed,
    api,  # noqa: F811
):
    m = models()
    client, users = await api()
    w = await world(m)
    body = {
        "type": "NegativeExpectation",
        "label": "Expected",
        "statement": cite(w.denied),
        "grounds": [cite(w.asserted)],
        "howExpected": "expected",
    }
    made = await client.post(
        "/api/NegativeExpectation", json=body, headers=users["ann"]
    )
    assert made.status_code == 201, made.text
    refused = await client.post(
        "/api/NegativeExpectation",
        json={**body, "statement": cite(w.asserted), "grounds": []},
        headers=users["ann"],
    )
    assert refused.status_code == 422, refused.text
    assert "is asserted as it stands" in refused.text


@no_type_check
async def test_a_ground_changed_since_it_was_cited_is_said_of_the_expectation_and_the_ground(
    library_installed,
    api,  # noqa: F811
):
    from pangloss_models.exceptions import PanglossCitedError

    m = models()
    client, _ = await api()
    w = await world(m)
    await expect(m, w.denied, w.asserted)

    # (the ground now names another army: refused unless the citations are acknowledged)
    franks = (await m.Group.Create(label="The Lombards").save()).id
    data = w.among.model_dump(mode="json", exclude={"meta"})
    data["statements"][0]["group"] = {"type": "Group", "id": str(franks)}
    with pytest.raises(PanglossCitedError):
        await m.Factoid.Update(**data).save()
    await m.Factoid.Update(**data).save(acknowledge_citations=True)

    [found] = (await client.get(f"/api/expectations/MemberOf/{w.denied}")).json()[
        "expectations"
    ]
    assert found["changedSinceCited"] is True
    assert found["statement"]["changedSinceCited"] is False
    assert found["grounds"][0]["changedSinceCited"] is True


@no_type_check
async def test_the_statement_itself_changed_since_it_was_cited_is_said_too(
    library_installed,
    api,  # noqa: F811
):
    m = models()
    client, _ = await api()
    w = await world(m)
    await expect(m, w.denied)
    data = w.never.model_dump(mode="json", exclude={"meta"})
    data["statements"][0]["contents"][0]["label"] = "Grimoald never in the army"
    await m.Factoid.Update(**data).save(acknowledge_citations=True)
    [found] = (await client.get(f"/api/expectations/MemberOf/{w.denied}")).json()[
        "expectations"
    ]
    assert (
        found["changedSinceCited"] is True
        and found["statement"]["changedSinceCited"] is True
    )
    assert found["statement"]["label"] == "Grimoald never in the army"


@no_type_check
async def test_new_evidence_is_said_when_what_a_proposer_gives_changes_after_it_was_judged(
    library_installed,
    proposers,
    api,  # noqa: F811
):
    from pangloss_library.expectations import Proposal

    m = models()
    client, _ = await api()
    w = await world(m)
    # (a made-up proposer, as a rule of expectation would be: it has found the membership, until it finds more)
    said = {"proposal": Proposal("likely", (w.asserted,))}

    async def made_up(statement):
        return said["proposal"] if statement.id == w.denied else None

    proposers.append(made_up)
    await expect(m, w.denied, w.asserted)

    async def new_evidence() -> bool:
        [found] = (await client.get(f"/api/expectations/MemberOf/{w.denied}")).json()[
            "expectations"
        ]
        return found["newEvidence"]

    assert await new_evidence() is False
    # (a statement written after the judgement that the proposer reads: it now proposes more, on more)
    said["proposal"] = Proposal("expected", (w.asserted, w.prescribed))
    assert await new_evidence() is True
    # (the same again, the grounds in another order: nothing new)
    said["proposal"] = Proposal("likely", (w.asserted,))
    assert await new_evidence() is False
    # (it has nothing to say now)
    said["proposal"] = None
    assert await new_evidence() is True
    # (and an expectation judged while it had nothing to say: new evidence once it has)
    proposers.clear()
    await expect(m, w.prescribed, label="Of the order", how="likely")
    proposers.append(lambda statement: _proposing(Proposal("unlikely")))
    [found] = (await client.get(f"/api/expectations/MemberOf/{w.prescribed}")).json()[
        "expectations"
    ]
    assert found["newEvidence"] is True


async def _proposing(proposal):
    return proposal
