"""Weighted joins (implementation_docs/spaces-and-comparison-plan.md, step 8.4): a person's judgement of a statement (an
`Expectation` of `pangloss-library`) in both graph parts. In the graph part a judged statement that is denied or leans
against joins at the weight of the judged step (`FASTRP_LIVENESS_WEIGHTS`), "impossible" not at all; in the second
part what is prescribed joins at the judged step in place of its degree (`FASTRP_DEGREE_WEIGHTS`); the settings, the
signatures, and nothing changed where no class of expectation exists. No database."""

from types import SimpleNamespace
from typing import Any

import pytest
from pangloss_models.exceptions import PanglossInitialisationError
from pangloss_testing.kept_models import kept

from pangloss_fastrp import maths
from pangloss_fastrp.maps import graph_maps
from pangloss_fastrp.maths import Edge, Node
from pangloss_fastrp.part import ACTUAL_PART, PART, _AsIfIn, walk_of
from pangloss_fastrp.settings import (
    DEFAULT_DEGREE_WEIGHTS,
    DEFAULT_LIVENESS_WEIGHTS,
    liveness_weights,
)
from pangloss_fastrp.testing import MemoryReader, oracle
from pangloss_fastrp.walk import Walk

# (the tests share the models of `expected()`: `pangloss_testing.kept_models`)
pytestmark = pytest.mark.kept_models


def expected() -> Any:
    from pangloss_testing.similar_models import declare

    return kept(declare, compared=True, expected=True)


def entry(kind: str, type: str, field: str, id: str = "x", **more: str) -> dict:
    return {"kind": kind, "type": type, "id": id, "field": field, **more}


def under_factoid(*spaces: dict) -> list[dict]:
    return [entry("document", "Factoid", "statements", "f"), *spaces]


def space(type: str, id: str = "s", **more: str) -> dict:
    return entry("space", type, "contents", id, **more)


def ordered(space_type: str) -> list[dict]:
    return under_factoid(
        entry("document", "Order", "thing_ordered", "o"), space(space_type)
    )


DENIED = under_factoid(space("Negative"))
LEANING_AGAINST = under_factoid(space("Reported"), space("Negative"))
REPORTED = under_factoid(space("Reported"))


def structural() -> Walk:
    return Walk(graph_maps(), DEFAULT_DEGREE_WEIGHTS, structural=True)


def actual() -> Walk:
    return Walk(graph_maps(), DEFAULT_DEGREE_WEIGHTS)


# ---------------------------------------------------------------------------
# The graph part: a judged denial at its liveness
# ---------------------------------------------------------------------------

STRUCTURAL = {
    "denied, judged likely": (DENIED, "likely", 0.75),
    "denied, judged impossible: out": (DENIED, "impossible", 0.0),
    "denied, judged expected": (DENIED, "expected", 1.0),
    "leaning against ('perhaps not'), judged unlikely": (
        LEANING_AGAINST,
        "unlikely",
        0.25,
    ),
    "it cannot have been, judged possible": (
        under_factoid(space("Negative"), space("Hypothetical")),
        "possible",
        0.5,
    ),
    "denied, not judged": (DENIED, None, 1.0),
    "asserted, judged (stale): as it is": (under_factoid(), "impossible", 1.0),
    "reported, leaning for, judged: as it is": (REPORTED, "impossible", 1.0),
    "ordered, judged: not denied, as it is": (ordered("Ordered"), "impossible", 1.0),
    "forbidden, judged: prescribed, as it is": (
        ordered("Forbidden"),
        "impossible",
        1.0,
    ),
}


@pytest.mark.parametrize("case", list(STRUCTURAL))
def test_in_the_graph_part_a_judged_denial_weighs_its_liveness_and_nothing_else_changes(
    case,
):
    expected()
    path, judged, weight = STRUCTURAL[case]
    assert structural().weight("Transfer", path, "Factoid", judged) == pytest.approx(
        weight
    )


def test_in_the_graph_part_nothing_unjudged_is_walked_and_entities_and_wrappers_weigh_one():
    expected()
    walk = structural()
    for _ in range(10):
        assert walk.weight("Transfer", DENIED, "Factoid") == 1.0
        assert walk.weight("Factoid", None) == 1.0
    assert walk.weight("Person", DENIED, "Factoid", "impossible") == 1.0
    assert walk.weight("InRole", DENIED, "Factoid", "impossible") == 1.0
    assert walk.shapes == {}


def test_the_liveness_weights_of_the_settings_are_the_graph_part_s():
    expected()
    walk = Walk(
        graph_maps(),
        DEFAULT_DEGREE_WEIGHTS,
        structural=True,
        liveness={**DEFAULT_LIVENESS_WEIGHTS, "likely": 0.1},
    )
    assert walk.weight("Transfer", DENIED, "Factoid", "likely") == pytest.approx(0.1)


# ---------------------------------------------------------------------------
# The second part: a judged prescription at the judged step
# ---------------------------------------------------------------------------

ACTUAL = {
    "ordered (expected), judged unlikely": (ordered("Ordered"), "unlikely", 0.2),
    "ordered, judged impossible: out": (ordered("Ordered"), "impossible", 0.0),
    "permitted (no degree), judged likely": (ordered("Permitted"), "likely", 0.6),
    "ordered, not judged: its degree": (ordered("Ordered"), None, 0.8),
    "forbidden (leaning against), judged expected: out whatever is judged": (
        ordered("Forbidden"),
        "expected",
        0.0,
    ),
    "denied, judged expected: out whatever is judged": (DENIED, "expected", 0.0),
    "reported (not prescribed), judged: its own degree": (REPORTED, "unlikely", 0.6),
    "asserted, judged: as it is": (under_factoid(), "impossible", 1.0),
}


@pytest.mark.parametrize("case", list(ACTUAL))
def test_in_the_second_part_a_judged_prescription_joins_at_the_judged_step_and_a_denial_stays_out(
    case,
):
    expected()
    path, judged, weight = ACTUAL[case]
    assert actual().weight("Transfer", path, "Factoid", judged) == pytest.approx(weight)


def test_the_second_part_reads_a_judged_prescription_by_the_degree_weights_of_the_settings():
    expected()
    walk = Walk(graph_maps(), {**DEFAULT_DEGREE_WEIGHTS, "unlikely": 0.05})
    assert walk.weight(
        "Transfer", ordered("Ordered"), "Factoid", "unlikely"
    ) == pytest.approx(0.05)


# ---------------------------------------------------------------------------
# The joins
# ---------------------------------------------------------------------------


def judged_graph(walk: Walk | None, judged: dict[str, str]) -> MemoryReader:
    """A factoid: Ann gave to Bob (asserted); Ann did not give to Cy (denied); Ann ordered Fay to give to Dee"""
    paths = {
        "f": None,
        "to bob": under_factoid(),
        "no": under_factoid(),
        "to cy": DENIED,
        "order": under_factoid(),
        "ordered": under_factoid(entry("document", "Order", "thing_ordered", "o")),
        "to dee": ordered("Ordered"),
    }
    types = {"f": "Factoid", "no": "Negative", "order": "Order", "ordered": "Ordered"}
    nodes = [Node(p, "Person") for p in ("ann", "bob", "cy", "dee", "fay")]
    for id, path in paths.items():
        node = Node(id, types.get(id, "Transfer"))
        nodes.append(
            node
            if walk is None
            else walk.weighed(node, path, "Factoid", judged.get(id))
        )
    edges = [
        Edge("f", "to bob", "statements"),
        Edge("f", "no", "statements"),
        Edge("no", "to cy", "contents"),
        Edge("f", "order", "statements"),
        Edge("order", "ann", "ordered_by"),
        Edge("order", "fay", "ordered_to"),
        Edge("order", "ordered", "thing_ordered"),
        Edge("ordered", "to dee", "contents"),
    ]
    for statement, by, to in (
        ("to bob", "ann", "bob"),
        ("to cy", "ann", "cy"),
        ("to dee", "fay", "dee"),
    ):
        edges += [Edge(statement, by, "given_by"), Edge(statement, to, "given_to")]
    return MemoryReader(nodes, edges)


def test_a_judged_denial_s_joins_are_weighed_by_its_liveness_and_impossible_joins_nothing():
    expected()
    graph = graph_maps()
    plain = maths.joins(judged_graph(None, {}), graph)
    unjudged = maths.joins(judged_graph(structural(), {}), graph)
    assert unjudged == plain
    unlikely = maths.joins(judged_graph(structural(), {"to cy": "unlikely"}), graph)
    for key, weight in plain.items():
        if "to cy" in key:
            assert unlikely[key] == pytest.approx(0.25 * weight), key
        else:
            assert unlikely[key] == pytest.approx(weight), key
    impossible = judged_graph(structural(), {"to cy": "impossible"})
    joined = maths.joins(impossible, graph)
    assert not any("to cy" in key for key in joined)
    assert ("ann", "to cy") in plain and ("cy", "to cy") in plain
    # (the empty end has no vector; Cy, joined only by it, none either)
    vectors = oracle(impossible, graph)
    assert "to cy" not in vectors and "cy" not in vectors and "to bob" in vectors


def test_a_judged_prescription_s_joins_in_the_second_part_are_at_the_judged_step():
    expected()
    graph = graph_maps()
    plain = maths.joins(judged_graph(None, {}), graph)
    by_degree = maths.joins(judged_graph(actual(), {}), graph)
    judged = maths.joins(judged_graph(actual(), {"to dee": "unlikely"}), graph)
    key = ("dee", "to dee")
    assert by_degree[key] == pytest.approx(0.8 * plain[key])
    assert judged[key] == pytest.approx(0.2 * plain[key])
    # (the denial is out of the second part, judged or not)
    out = maths.joins(judged_graph(actual(), {"to cy": "expected"}), graph)
    assert not any("to cy" in key for key in out)


def test_a_statement_out_by_its_weight_is_taken_as_in_to_find_its_neighbours():
    """(`part.changed_stops`: what a statement judged impossible was joined to is refreshed)"""
    expected()
    graph = graph_maps()
    reader = judged_graph(structural(), {"to cy": "impossible"})
    assert maths.joins(reader, graph, ["to cy"]) == {}
    found = maths.joins(_AsIfIn(reader, ["to cy"]), graph, ["to cy"])
    assert {i for key in found for i in key} >= {"ann", "cy", "to cy"}


# ---------------------------------------------------------------------------
# The setting
# ---------------------------------------------------------------------------


def test_the_liveness_weights_default_to_the_user_s_with_every_step_named():
    from pangloss_models import DEGREE_STEPS

    assert liveness_weights(SimpleNamespace()) == DEFAULT_LIVENESS_WEIGHTS
    assert set(DEFAULT_LIVENESS_WEIGHTS) == set(DEGREE_STEPS)
    assert DEFAULT_LIVENESS_WEIGHTS == {
        "impossible": 0.0,
        "unlikely": 0.25,
        "possible": 0.5,
        "likely": 0.75,
        "expected": 1.0,
    }
    given = {**DEFAULT_LIVENESS_WEIGHTS, "likely": 1}
    assert liveness_weights(SimpleNamespace(FASTRP_LIVENESS_WEIGHTS=given)) == {
        k: float(v) for k, v in given.items()
    }


@pytest.mark.parametrize(
    "value, said",
    [
        ({k: v for k, v in DEFAULT_LIVENESS_WEIGHTS.items() if k != "likely"}, "leaves out 'likely'"),
        ({**DEFAULT_LIVENESS_WEIGHTS, "none": 0.5}, "names 'none', which is no step"),
        ({**DEFAULT_LIVENESS_WEIGHTS, "likely": 1.5}, "not"),
        ({**DEFAULT_LIVENESS_WEIGHTS, "likely": -0.1}, "not"),
        ({**DEFAULT_LIVENESS_WEIGHTS, "likely": True}, "not"),
        ([0.8, 0.6], "not"),
    ],
)  # fmt: skip
def test_liveness_weights_that_do_not_name_every_step_with_a_number_from_0_to_1_are_refused(
    value, said
):
    with pytest.raises(
        PanglossInitialisationError,
        match="FASTRP_LIVENESS_WEIGHTS is a weight from 0 to 1",
    ) as raised:
        liveness_weights(SimpleNamespace(FASTRP_LIVENESS_WEIGHTS=value))
    assert said in str(raised.value)


def test_bad_liveness_weights_are_refused_at_initialise_when_the_app_is_installed(
    project_settings,
):
    import pangloss_core.settings as core_settings

    apps = list(core_settings.SETTINGS.INSTALLED_APPS)
    bad = {**DEFAULT_LIVENESS_WEIGHTS, "likely": 2}
    project_settings(FASTRP_LIVENESS_WEIGHTS=bad)
    expected()
    project_settings(
        INSTALLED_APPS=[*apps, "pangloss_fastrp"], FASTRP_LIVENESS_WEIGHTS=bad
    )
    with pytest.raises(PanglossInitialisationError, match="FASTRP_LIVENESS_WEIGHTS"):
        expected()


# ---------------------------------------------------------------------------
# What is read, and the signatures
# ---------------------------------------------------------------------------


def test_with_no_class_of_expectation_the_graph_part_has_no_walk_and_its_signature_is_the_maps():
    from pangloss_testing.similar_models import declare

    from pangloss_fastrp.maps import signature

    kept(declare, compared=True)
    graph = graph_maps()
    assert walk_of(graph, False) is None
    assert walk_of(graph, True).judgeable == frozenset()
    assert PART.signature() == signature()


def test_with_one_the_graph_part_walks_the_judgeable_classes_and_its_signature_takes_in_the_liveness_weights(
    project_settings,
):
    from pangloss_fastrp.maps import signature

    expected()
    graph = graph_maps()
    walk = walk_of(graph, False)
    assert walk is not None and walk.structural
    assert {"Transfer", "Activity", "Attendance", "Order"} <= walk.judgeable
    assert "Factoid" not in walk.judgeable and "Person" not in walk.judgeable
    assert walk_of(graph, True).judgeable == walk.judgeable
    judging = PART.signature()
    assert judging != signature()
    actual_judging = ACTUAL_PART.signature()
    project_settings(
        FASTRP_LIVENESS_WEIGHTS={**DEFAULT_LIVENESS_WEIGHTS, "likely": 0.5}
    )
    assert PART.signature() != judging
    # (the second part weighs a prescription by the degree weights, already in its signature)
    assert ACTUAL_PART.signature() == actual_judging


def test_both_signatures_take_in_whether_judgements_are_read(monkeypatch):
    """(the same models: only whether the library's judgements are read differs)"""
    from pangloss_fastrp import judged

    expected()
    reading = PART.signature(), ACTUAL_PART.signature()
    monkeypatch.setattr(judged, "judgeable", lambda: frozenset())
    from pangloss_fastrp.maps import signature

    not_reading = PART.signature(), ACTUAL_PART.signature()
    assert not_reading[0] == signature()
    assert reading[0] != not_reading[0] and reading[1] != not_reading[1]
