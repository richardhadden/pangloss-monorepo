"""The walk out from an item (`pangloss_network.walk`), with a made-up source and no database: the hops, which edges
are in the graph, the limits and what each says it cut, that a node cut does not come back, degrees, and nodes taken
out afterwards."""

import asyncio

import pytest
from pangloss_network.source import Edge, degrees_at
from pangloss_network.walk import Limits, walk

WIDE = Limits(neighbours=100, nodes=1000, edges=5000)


def knows(a: str, b: str, weight: float = 1, kind: str = "knows", directed=False):
    return Edge(source=a, target=b, kind=kind, directed=directed, weight=weight)


class Graph:
    """A source of the edges given: what is asked of it is kept, to say what the walk asked"""

    def __init__(self, *edges: Edge):
        self.edges = list(edges)
        self.asked: list[list[str]] = []

    async def at(self, ids: list[str]) -> list[Edge]:
        self.asked.append(sorted(ids))
        return [e for e in self.edges if e.source in ids or e.target in ids]


def walked(
    graph: Graph,
    hops: int = 2,
    limits: Limits = WIDE,
    ego: str = "ego",
    ties: bool = False,
):
    return asyncio.run(walk(ego, hops, limits, graph.at, ties))


def pairs(found) -> set[tuple[str, str]]:
    return {tuple(sorted((e.source, e.target))) for e in found.edges}


# The graph most tests walk: ego - a - c - e, ego - b - d, a - b, and c - d (two at the second hop)
def chain() -> Graph:
    return Graph(
        knows("ego", "a"),
        knows("ego", "b"),
        knows("a", "b"),
        knows("a", "c"),
        knows("b", "d"),
        knows("c", "d"),
        knows("c", "e"),
    )


def test_one_hop_is_the_ego_and_what_it_has_an_edge_to():
    found = walked(chain(), hops=1)
    assert found.hop == {"ego": 0, "a": 1, "b": 1}
    # (the edge between a and b is not read: the edges at the last hop's nodes are never asked for)
    assert pairs(found) == {("a", "ego"), ("b", "ego")}


def test_with_ties_the_edges_among_the_last_hop_are_there_and_nothing_further():
    graph = chain()
    found = walked(graph, hops=1, ties=True)
    # (a - b, between two of the last hop, is read; c and d, which they lead to, are counted and not kept)
    assert found.hop == {"ego": 0, "a": 1, "b": 1}
    assert pairs(found) == {("a", "ego"), ("b", "ego"), ("a", "b")}
    assert graph.asked == [["ego"], ["a", "b"]]
    assert found.degree == {"ego": 2, "a": 3, "b": 3}
    assert found.cut == {"neighbours": None, "nodes": None, "edges": None}


def test_ties_are_among_the_nodes_kept_and_not_those_a_limit_cut():
    graph = Graph(
        knows("ego", "a", 3),
        knows("ego", "b", 2),
        knows("ego", "c", 1),
        knows("a", "b"),
        knows("a", "c"),
    )
    found = walked(
        graph, hops=1, limits=Limits(neighbours=2, nodes=1000, edges=5000), ties=True
    )
    assert found.hop == {"ego": 0, "a": 1, "b": 1}
    assert pairs(found) == {("a", "ego"), ("b", "ego"), ("a", "b")}
    assert found.cut["neighbours"] == {"shown": 2, "of": 3}


def test_two_hops_have_the_edges_at_the_ego_and_at_the_first_hop_only():
    graph = chain()
    found = walked(graph)
    assert found.hop == {"ego": 0, "a": 1, "b": 1, "c": 2, "d": 2}
    assert pairs(found) == {
        ("a", "ego"),
        ("b", "ego"),
        ("a", "b"),
        ("a", "c"),
        ("b", "d"),
    }
    # (c - d, between two of the second hop, is not there; nor is e, three away)
    assert graph.asked == [["ego"], ["a", "b"]]


def test_three_hops_read_the_edges_at_the_second_hop_too():
    found = walked(chain(), hops=3)
    assert found.hop["e"] == 3
    assert ("c", "d") in pairs(found)


@pytest.mark.parametrize("hops", [0, 4, -1])
def test_a_walk_is_of_one_to_three_hops(hops):
    with pytest.raises(ValueError):
        walked(chain(), hops=hops)


def test_an_item_with_no_edges_is_a_graph_of_itself():
    found = walked(Graph())
    assert found.hop == {"ego": 0}
    assert found.edges == []
    assert found.cut == {"neighbours": None, "nodes": None, "edges": None}


def test_the_same_pair_found_from_each_end_is_one_edge():
    found = walked(Graph(knows("ego", "a"), knows("a", "ego")))
    assert len(found.edges) == 1


def test_a_directed_edge_each_way_is_two_edges():
    gave = [
        knows("ego", "a", kind="gave", directed=True),
        knows("a", "ego", kind="gave", directed=True),
    ]
    assert len(walked(Graph(*gave)).edges) == 2


def test_two_kinds_between_one_pair_are_two_edges():
    found = walked(Graph(knows("ego", "a"), knows("ego", "a", kind="lord")))
    assert sorted(e.kind for e in found.edges) == ["knows", "lord"]


def test_an_edge_from_a_node_to_itself_is_left_out():
    found = walked(Graph(knows("ego", "ego"), knows("ego", "a")))
    assert pairs(found) == {("a", "ego")}


def test_the_first_hop_is_cut_to_the_heaviest_and_says_so():
    graph = Graph(
        knows("ego", "a", 1),
        knows("ego", "b", 5),
        knows("ego", "c", 3),
        knows("c", "x"),
        knows("a", "y"),
    )
    found = walked(graph, limits=Limits(neighbours=2, nodes=1000, edges=5000))
    assert found.hop == {"ego": 0, "b": 1, "c": 1, "x": 2}
    assert found.cut["neighbours"] == {"shown": 2, "of": 3}
    # (the neighbour left out is not asked of)
    assert graph.asked == [["ego"], ["b", "c"]]


def test_a_neighbour_cut_does_not_come_back_a_hop_later():
    # (a is cut from the first hop; b, which is kept, has an edge to it)
    graph = Graph(knows("ego", "a", 1), knows("ego", "b", 5), knows("a", "b", 9))
    found = walked(graph, limits=Limits(neighbours=1, nodes=1000, edges=5000))
    assert found.hop == {"ego": 0, "b": 1}
    assert pairs(found) == {("b", "ego")}


def test_equal_weights_are_cut_the_same_way_every_time():
    graph = Graph(*(knows("ego", name) for name in "dcba"))
    found = walked(graph, limits=Limits(neighbours=2, nodes=1000, edges=5000))
    assert sorted(found.hop) == ["a", "b", "ego"]


def test_the_nodes_in_all_are_cut_to_the_heaviest_of_the_last_hop_and_say_so():
    graph = Graph(
        knows("ego", "a"),
        knows("a", "x", 1),
        knows("a", "y", 7),
        knows("a", "z", 3),
    )
    found = walked(graph, limits=Limits(neighbours=100, nodes=4, edges=5000))
    assert found.hop == {"ego": 0, "a": 1, "y": 2, "z": 2}
    assert found.cut["nodes"] == {"shown": 4, "of": 5}
    assert found.cut["neighbours"] is None


def test_a_node_reached_by_two_edges_counts_the_weight_of_both():
    graph = Graph(
        knows("ego", "a"),
        knows("ego", "b"),
        knows("a", "x", 2),
        knows("b", "x", 2),
        knows("a", "y", 3),
    )
    found = walked(graph, limits=Limits(neighbours=100, nodes=4, edges=5000))
    assert "x" in found.hop and "y" not in found.hop


def test_the_edges_are_cut_from_the_far_and_light_ones_and_a_node_left_alone_goes():
    graph = Graph(
        knows("ego", "a", 1),
        knows("ego", "b", 1),
        knows("a", "b", 9),
        knows("a", "x", 5),
        knows("b", "y", 2),
    )
    found = walked(graph, limits=Limits(neighbours=100, nodes=1000, edges=4))
    # (the ego's two edges, then the one between two neighbours, then the heavier of those to the second hop)
    assert pairs(found) == {("a", "ego"), ("b", "ego"), ("a", "b"), ("a", "x")}
    assert found.cut["edges"] == {"shown": 4, "of": 5}
    assert "y" not in found.hop


def test_degree_is_of_the_whole_graph_and_only_of_nodes_that_were_asked():
    graph = Graph(
        knows("ego", "a"),
        knows("ego", "b"),
        knows("a", "x"),
        knows("a", "y"),
        knows("a", "z"),
        knows("x", "far"),
    )
    found = walked(graph, limits=Limits(neighbours=100, nodes=4, edges=5000))
    # (a has four edges, though the graph shows two of them; x was not asked, so it has none said)
    assert found.degree == {"ego": 2, "a": 4, "b": 1}


def test_nodes_taken_out_take_their_edges_and_what_only_they_led_to():
    found = walked(chain())
    found.without({"a"})
    assert found.hop == {"ego": 0, "b": 1, "d": 2}
    assert pairs(found) == {("b", "ego"), ("b", "d")}


def test_with_the_ego_taken_out_nothing_is_left():
    found = walked(chain())
    found.without({"ego"})
    assert found.hop == {} and found.edges == []


def test_an_edge_at_neither_node_asked_is_not_taken():
    class Loose(Graph):
        async def at(self, ids):
            return self.edges

    found = walked(Loose(knows("ego", "a"), knows("p", "q")), hops=1)
    assert pairs(found) == {("a", "ego")}


class Counted:
    """A source with no count of its own, and one with: what `degrees_at` asks of each"""

    def __init__(self, graph: Graph):
        self.graph = graph

    async def edges_at(self, tx, owner, ids, kinds, see_unpublished):
        return await self.graph.at(list(ids))


class Counting(Counted):
    async def degrees_at(self, tx, owner, ids, kinds, see_unpublished):
        return {id: 7 for id in ids}


def test_degrees_are_counted_from_the_edges_of_a_source_with_no_count_of_its_own():
    graph = Graph(*chain().edges, knows("c", "c"), knows("a", "c", kind="other"))
    found = asyncio.run(
        degrees_at(Counted(graph), None, object, ["c", "e", "lone"], ["knows"], True)
    )  # ty: ignore[invalid-argument-type]
    # (c has a, d and e, a by two kinds once, and itself not at all; one with no edge is not said)
    assert found == {"c": 3, "e": 1}


def test_a_source_s_own_count_is_used_where_it_has_one():
    found = asyncio.run(
        degrees_at(Counting(chain()), None, object, ["c"], ["knows"], True)
    )  # ty: ignore[invalid-argument-type]
    assert found == {"c": 7}
