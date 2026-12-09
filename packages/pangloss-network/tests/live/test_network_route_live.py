"""An ego network over the API, `GET /api/network/{type}/{id}`, of derived edges (`pangloss_network.read`, `api`,
`pangloss_derived.network.DerivedEdges`), on the backend under test: what is in the graph and what is not, parallel
edges as one line, the parameters and their refusals, the 404s, what each reader sees (a document deleted or
unpublished hides at once what it alone justifies; a person merged away is no node), and that nothing is written."""

from typing import Annotated, Any, no_type_check
from uuid import uuid4

import httpx2 as httpx
import pytest
from pangloss_api import create_app
from pangloss_core import backend, storage_of
from pangloss_derived import (
    DerivedEdge,
    Object,
    RuleType,
    Subject,
    SymmetricLabel,
    Var,
    rule,
)
from pangloss_derived.network import DerivedEdges
from pangloss_derived.worker import run_pending_derivations
from pangloss_models import Document, Entity, initialise
from pangloss_network import EgoNetwork, NetworkMeta
from pangloss_testing.live import run
from pangloss_users import service

pytestmark = pytest.mark.asyncio(loop_scope="session")

PASSWORD = "correct horse"


@no_type_check
def models():
    social = RuleType("social", "Who knew whom")

    class Person(Entity):
        _network_meta = NetworkMeta(
            views=[
                EgoNetwork("relations", source=DerivedEdges(types=[social])),
                EgoNetwork(
                    "lords",
                    source=DerivedEdges(classes=["LordOf"]),
                    hops=1,
                    max_nodes=2,
                ),  # fmt: skip
            ]
        )

    class King(Person):
        pass

    class Group(Entity):
        pass

    class MemberOf(Document):
        member: Person
        group: Group

    class Commendation(Document):
        vassal: Person
        lord: Person

    class Factoid(Document):
        statements: list[MemberOf | Commendation]

    class SameGroup(DerivedEdge):
        """Members of the same group"""

        _meta = DerivedEdge.Meta(symmetric=True)
        first: Annotated[Person, SymmetricLabel("member")]
        second: Annotated[Person, SymmetricLabel("member")]
        group: Group

    class LordOf(DerivedEdge):
        """The lord of a man"""

        lord: Annotated[Person, Subject()]
        man: Annotated[Person, Object(reverse_name="man_of")]

    class ExpectedWith(DerivedEdge):
        """A member is expected with the group"""

        member: Annotated[Person, Subject()]
        group: Annotated[Group, Object(reverse_name="expected_members")]

    @rule(types=[social])
    def same_group(a: Var[Person], b: Var[Person], g: Var[Group]):
        """Two people said to be members of one group"""
        return SameGroup.Derive(first=a, second=b, group=g).when(
            MemberOf.Where(member=a, group=g), MemberOf.Where(member=b, group=g)
        )

    @rule(types=[social])
    def lord_of(lord: Var[Person], man: Var[Person]):
        """Someone commended himself to a lord"""
        return LordOf.Derive(lord=lord, man=man).when(
            Commendation.Where(vassal=man, lord=lord)
        )

    @rule(types=[social])
    def expected_with(a: Var[Person], g: Var[Group]):
        """A member is expected with the group"""
        return ExpectedWith.Derive(member=a, group=g).when(
            MemberOf.Where(member=a, group=g)
        )

    initialise()
    return locals()


def members(group, *people) -> list[dict]:
    return [
        {
            "type": "MemberOf",
            "label": f"{who.label} of {group.label}",
            "member": {"type": "Person", "id": who.id},
            "group": {"type": "Group", "id": group.id},
        }
        for who in people
    ]


def commended(vassal, lord) -> list[dict]:
    return [
        {
            "type": "Commendation",
            "label": f"{vassal.label} to {lord.label}",
            "vassal": {"type": "Person", "id": vassal.id},
            "lord": {"type": "Person", "id": lord.id},
        }
    ]


async def world(clear_database) -> tuple[dict, dict, dict]:
    """A and B of two groups; B and C of a third; C and D of a fourth; E the lord of A and of C (E a king). So from
    A: B and E one edge away, C two, D three"""
    m = models()
    n: dict[str, Any] = {}
    for name in "ABCDF":
        n[name] = await m["Person"].Create(label=name).save()
    n["E"] = await m["King"].Create(label="E").save()
    for name in "GHIJ":
        n[name] = await m["Group"].Create(label=name).save()
    f: dict[str, Any] = {}
    said = {
        "AB in G": members(n["G"], n["A"], n["B"]),
        "AB in H": members(n["H"], n["A"], n["B"]),
        "BC in I": members(n["I"], n["B"], n["C"]),
        "CD in J": members(n["J"], n["C"], n["D"]),
        "A to E": commended(n["A"], n["E"]),
        "C to E": commended(n["C"], n["E"]),
    }
    for label, statements in said.items():
        f[label] = await m["Factoid"].Create(label=label, statements=statements).save()
    await run_pending_derivations()
    return m, n, f


def client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app()), base_url="http://test"
    )


async def bearer(api, username: str = "reader") -> dict:
    await service.create_user(username, f"{username}@example.com", PASSWORD)
    response = await api.post(
        "/api/users/token", data={"username": username, "password": PASSWORD}
    )
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def labels(answer: dict) -> dict[str, int]:
    """Each node's label and hop"""
    return {node["label"]: node["hop"] for node in answer["nodes"]}


def lines(answer: dict) -> set[tuple[str, str, str]]:
    """Each edge as (kind, source's label, target's label), the two of an edge with no direction in order"""
    name = {node["id"]: node["label"] for node in answer["nodes"]}
    found = set()
    for edge in answer["edges"]:
        ends = [name[edge["source"]], name[edge["target"]]]
        found.add((edge["kind"], *(ends if edge["directed"] else sorted(ends))))
    return found


WHOLE = {
    ("SameGroup", "A", "B"),
    ("LordOf", "E", "A"),
    ("SameGroup", "B", "C"),
    ("LordOf", "E", "C"),
}


@no_type_check
async def test_the_ego_network_of_a_person_two_hops_out(clear_database):
    m, n, f = await world(clear_database)
    async with client() as api:
        response = await api.get(f"/api/network/Person/{n['A'].id}")
    assert response.status_code == 200, response.text
    answer = response.json()
    assert answer["ego"] == str(n["A"].id) and answer["type"] == "Person"
    assert answer["view"] == "relations" and answer["hops"] == 2
    # (D is three away; no group is a node, and no edge from a person to a group is there)
    assert labels(answer) == {"A": 0, "B": 1, "E": 1, "C": 2}
    assert lines(answer) == WHOLE
    assert {node["type"] for node in answer["nodes"]} == {"Person", "King"}
    assert answer["kinds"] == [
        {"name": "LordOf", "directed": True, "source": "derived"},
        {"name": "SameGroup", "directed": False, "source": "derived"},
    ]
    assert answer["cut"] == {"neighbours": None, "nodes": None, "edges": None}
    assert answer["limits"] == {"neighbours": 100, "nodes": 1000, "edges": 5000}
    by_label = {node["label"]: node for node in answer["nodes"]}
    # (in the whole graph: B has A and C, E has A and C; C, of the last hop, was not asked)
    assert [by_label[x]["degree"] for x in "ABEC"] == [2, 2, 2, None]


@no_type_check
async def test_two_edges_of_one_class_between_two_people_are_one_line(
    clear_database, db_driver
):
    m, n, f = await world(clear_database)
    async with client() as api:
        answer = (await api.get(f"/api/network/Person/{n['A'].id}")).json()
    (line,) = [
        e
        for e in answer["edges"]
        if e["kind"] == "SameGroup"
        and {e["source"], e["target"]} == {str(n["A"].id), str(n["B"].id)}
    ]
    # (of the two groups they share: two stored edges, each of one justification)
    assert line["count"] == 2 and line["weight"] == 2
    assert line["directed"] is False and line["status"] == "asserted"
    stored = run(db_driver, "MATCH (d:PGDerived:SameGroup) RETURN d.key AS key")  # fmt: skip
    assert len(line["ids"]) == 2 and set(line["ids"]) <= {row["key"] for row in stored}
    (lord,) = [e for e in answer["edges"] if e["target"] == str(n["A"].id) and e["kind"] == "LordOf"]  # fmt: skip
    assert lord["source"] == str(n["E"].id) and lord["directed"] is True
    assert lord["id"] == f"LordOf:{n['E'].id}:{n['A'].id}"


@no_type_check
async def test_fewer_hops_other_views_and_some_kinds_may_be_asked(clear_database):
    m, n, f = await world(clear_database)
    path = f"/api/network/Person/{n['A'].id}"
    async with client() as api:
        one = (await api.get(path, params={"hops": 1})).json()
        assert labels(one) == {"A": 0, "B": 1, "E": 1}
        assert lines(one) == {("SameGroup", "A", "B"), ("LordOf", "E", "A")}
        assert one["hops"] == 1

        # (with the ties among those one away: the edges at B and E are read too, so how many each is connected to
        # is known; they have none to each other, and C, which both lead to, is no node)
        tied = (await api.get(path, params={"hops": 1, "ties": "true"})).json()
        assert labels(tied) == {"A": 0, "B": 1, "E": 1} and lines(tied) == lines(one)
        assert {node["label"]: node["degree"] for node in tied["nodes"]} == {"A": 2, "B": 2, "E": 2}  # fmt: skip
        assert {node["label"]: node["degree"] for node in one["nodes"]} == {"A": 2, "B": None, "E": None}  # fmt: skip

        lords = (await api.get(path, params={"view": "lords"})).json()
        assert lords["view"] == "lords" and lords["hops"] == 1
        assert lines(lords) == {("LordOf", "E", "A")}
        assert [kind["name"] for kind in lords["kinds"]] == ["LordOf"]
        # (the view's own limit, in place of the project's)
        assert lords["limits"]["nodes"] == 2

        groups = (await api.get(path, params={"kinds": "SameGroup"})).json()
        assert labels(groups) == {"A": 0, "B": 1, "C": 2}
        assert [kind["name"] for kind in groups["kinds"]] == ["SameGroup"]
        # (and what else the view has, for a page to offer)
        assert [kind["name"] for kind in groups["available"]] == ["LordOf", "SameGroup"]

        # (a parameter's name in either case, as everywhere in the API)
        cut = (await api.get(path, params={"maxNeighbours": 1})).json()
        assert cut["cut"]["neighbours"] == {"shown": 1, "of": 2}
        # (B, of two justifications, is kept before E, of one)
        assert labels(cut) == {"A": 0, "B": 1, "C": 2}


@no_type_check
async def test_the_degrees_of_the_last_hop_are_read_apart(clear_database):
    m, n, f = await world(clear_database)
    path = f"/api/network/Person/{n['A'].id}/degrees"
    async with client() as api:
        response = await api.get(path)
        assert response.status_code == 200, response.text
        answer = response.json()
        assert answer["ego"] == str(n["A"].id) and answer["view"] == "relations"
        # (two hops from A: only C is of the last hop, and it has B, D and E, of which D is not in the graph)
        assert answer["degrees"] == {str(n["C"].id): 3}
        # (one hop: B and E are the last, each with A and C)
        one = (await api.get(path, params={"hops": 1})).json()
        assert one["degrees"] == {str(n["B"].id): 2, str(n["E"].id): 2}
        # (of one kind only: E is no node of that graph, and C has B and D by it)
        groups = (await api.get(path, params={"kinds": "SameGroup"})).json()
        assert groups["degrees"] == {str(n["C"].id): 2}
        # (someone with no edges: nothing to count)
        alone = await api.get(f"/api/network/Person/{n['F'].id}/degrees")
        assert alone.status_code == 200 and alone.json()["degrees"] == {}
        # (refused as the network is)
        assert (await api.get(path, params={"hops": 3})).status_code == 422
        assert (await api.get(path, params={"kinds": "Friends"})).status_code == 422
        assert (
            await api.get(f"/api/network/Group/{n['G'].id}/degrees")
        ).status_code == 404
        missing = "01900000-0000-7000-8000-000000000000"
        assert (
            await api.get(f"/api/network/Person/{missing}/degrees")
        ).status_code == 404


@no_type_check
async def test_what_a_view_does_not_allow_is_a_422(clear_database):
    m, n, f = await world(clear_database)
    path = f"/api/network/Person/{n['A'].id}"
    async with client() as api:
        for params, said in [
            ({"hops": 3}, "hops is at most 2 for this view"),
            ({"hops": 0}, None),
            ({"max_nodes": 1001}, "max_nodes is at most 1000"),
            ({"view": "lords", "max_nodes": 3}, "max_nodes is at most 2"),
            ({"kinds": "SameGroup,Friends"}, "has no kind of edge called 'Friends'"),
            ({"kinds": "ExpectedWith"}, "has no kind of edge called 'ExpectedWith'"),
            ({"depth": 2}, None),
        ]:
            response = await api.get(path, params=params)
            assert response.status_code == 422, (params, response.text)
            if said:
                assert said in response.json()["detail"], params


@no_type_check
async def test_there_is_no_network_of_what_is_not_there_or_has_no_view(clear_database):
    m, n, f = await world(clear_database)
    async with client() as api:
        for path in [
            f"/api/network/Person/{uuid4()}",
            # (a class with no view; an id of another class; a class that is not one; a view the class has not)
            f"/api/network/Group/{n['G'].id}",
            f"/api/network/Person/{n['G'].id}",
            f"/api/network/Nothing/{n['A'].id}",
            f"/api/network/Person/{n['A'].id}?view=friends",
            # (a person who is no king)
            f"/api/network/King/{n['A'].id}",
        ]:
            response = await api.get(path)
            assert response.status_code == 404, (path, response.text)
            assert "There is no network of a" in response.json()["detail"]
        assert (await api.get("/api/network/Person/not-an-id")).status_code == 422
        # (a king is a person: asked as either, answered as what it is, by the view its parent declares)
        for asked in ("Person", "King"):
            answer = (await api.get(f"/api/network/{asked}/{n['E'].id}")).json()
            assert answer["type"] == "King"
            assert labels(answer) == {"E": 0, "A": 1, "C": 1, "B": 2, "D": 2}


@no_type_check
async def test_a_person_with_no_edges_is_a_graph_of_one(clear_database):
    m, n, f = await world(clear_database)
    async with client() as api:
        answer = (await api.get(f"/api/network/Person/{n['F'].id}")).json()
    assert labels(answer) == {"F": 0} and answer["edges"] == []


@no_type_check
async def test_a_deleted_factoid_hides_at_once_what_it_alone_justifies(clear_database):
    m, n, f = await world(clear_database)
    await m["Factoid"].delete(f["A to E"].id)
    # (the worker has not run: the stored edge is still there)
    async with client() as api:
        answer = (await api.get(f"/api/network/Person/{n['A'].id}")).json()
    assert labels(answer) == {"A": 0, "B": 1, "C": 2}
    assert lines(answer) == {("SameGroup", "A", "B"), ("SameGroup", "B", "C")}
    # (one of the two factoids of A and B gone: the line stands for one edge)
    await m["Factoid"].delete(f["AB in H"].id)
    async with client() as api:
        answer = (await api.get(f"/api/network/Person/{n['A'].id}")).json()
    (line,) = [e for e in answer["edges"] if str(n["A"].id) in (e["source"], e["target"])]  # fmt: skip
    assert line["count"] == 1


@no_type_check
async def test_an_unpublished_factoid_s_edges_are_for_a_reader_logged_in_only(
    clear_database,
):
    m, n, f = await world(clear_database)
    operations = storage_of().operations
    assert await operations.set_published_in_db(m["Factoid"], f["BC in I"].id, False)
    path = f"/api/network/Person/{n['A'].id}"
    async with client() as api:
        anyone = (await api.get(path)).json()
        # (C is still two away, through E)
        assert lines(anyone) == WHOLE - {("SameGroup", "B", "C")}
        headers = await bearer(api)
        logged_in = (await api.get(path, headers=headers)).json()
        assert lines(logged_in) == WHOLE


@no_type_check
async def test_a_person_merged_into_another_is_no_node(clear_database):
    m, n, f = await world(clear_database)
    await m["Person"].merge(absorb=n["B"].id, into=n["F"].id)
    path = f"/api/network/Person/{n['A'].id}"
    async with client() as api:
        # (before the worker has run: B's edges are of someone who is no longer there)
        before = (await api.get(path)).json()
        assert "B" not in labels(before) and "F" not in labels(before)
        assert lines(before) == {("LordOf", "E", "A"), ("LordOf", "E", "C")}
        await run_pending_derivations()
        after = (await api.get(path)).json()
        assert labels(after) == {"A": 0, "E": 1, "F": 1, "C": 2}
        assert ("SameGroup", "A", "F") in lines(after)
        # (and asked of the one merged away, there is none)
        assert (await api.get(f"/api/network/Person/{n['B'].id}")).status_code == 404


@no_type_check
async def test_a_group_is_a_qualifier_of_an_edge_and_not_an_end(clear_database):
    m, n, f = await world(clear_database)
    source = DerivedEdges(types=["social"])
    db = backend.current().database()

    @db.read_transaction
    async def read(tx, ids):
        return await source.edges_at(tx, m["Person"], ids, ["SameGroup", "LordOf"], True)  # fmt: skip

    # (asked of a group: none of the edges it qualifies, nor those from a member to it)
    assert await read([str(n["G"].id)]) == []
    found = await read([str(n["A"].id)])
    assert sorted(e.kind for e in found) == ["LordOf", "SameGroup"]
    # (and a kind it does not have is not read)
    assert await read([]) == []


@no_type_check
async def test_reading_a_network_writes_nothing(clear_database, db_driver):
    m, n, f = await world(clear_database)
    count = "MATCH (n) OPTIONAL MATCH (n)-[r]->() RETURN count(DISTINCT n) AS nodes, count(r) AS edges"
    (before,) = run(db_driver, count)
    async with client() as api:
        for _ in range(2):
            assert (await api.get(f"/api/network/Person/{n['A'].id}")).status_code == 200  # fmt: skip
    assert run(db_driver, count) == [before]
