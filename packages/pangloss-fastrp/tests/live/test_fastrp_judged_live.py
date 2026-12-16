"""Weighted joins (implementation_docs/spaces-and-comparison-plan.md, step 8.4), on the backend under test: a person's
judgement (an `Expectation` of `pangloss-library`, `declare(expected=True)`) read by both graph parts at a rebuild,
and the vectors of what it judges brought up to date by the worker after it is written, changed, moved to another
statement and deleted, and (where the graph sees only what is published) published and taken back by review. Each time
the stored vectors of both parts are compared with the slow way: the graph read as before 8.4 (the graph part's with no
walk, the second part's walked as in 5.4, neither reading a judgement), and the judged statement's weight set by hand
from what the test wrote. One small world, for every test."""

import dataclasses
from typing import Any, no_type_check

import pytest
from pangloss_testing.parts import differences, one_turn, stored
from pangloss_testing.parts.suite import drop_vector_indexes

from pangloss_fastrp.cypher_reader import load_all
from pangloss_fastrp.maps import graph_maps
from pangloss_fastrp.settings import (
    DEFAULT_DEGREE_WEIGHTS,
    DEFAULT_LIVENESS_WEIGHTS,
    degree_weights,
)
from pangloss_fastrp.testing import MemoryReader, oracle
from pangloss_fastrp.walk import Walk

pytestmark = pytest.mark.asyncio(loop_scope="session")

PROFILES = {
    "default": {"graph": 1, "class": 0.1},
    "who_met": {"actual": 1, "class": 0.1},
}


@pytest.fixture
def database(db_driver, clear_database, settings, monkeypatch):
    """An empty database with no vector index, and a profile that weighs the second part"""
    monkeypatch.setattr(settings, "VECTORS_PROFILES", PROFILES)
    drop_vector_indexes(db_driver)
    yield db_driver
    drop_vector_indexes(db_driver)


def ref(item: Any, type: str = "Person") -> dict:
    return {"type": type, "id": str(item.id)}


def transfer(label: str, by: Any, to: Any) -> dict:
    return {
        "type": "Transfer",
        "label": label,
        "given_by": ref(by),
        "given_to": ref(to),
    }


@no_type_check
async def world(m, published: bool | None = None) -> dict[str, str]:
    """A factoid: Ada gave to Ben; Ada did not give to Cy; Ada did not give to Eve. Another: Gil ordered Fay to give
    to Dee (a head of its own, and none of the same people, so that a judgement moved from one to the other has two
    heads to refresh, neither within reach of the other). `published`: given to each factoid's `save` (with
    `declare(reviewed=True)`). The ids of the statements by name"""
    saved = {} if published is None else {"published": published}
    people = {
        name: await m.Person.Create(label=name).save()
        for name in ("Ada", "Ben", "Cy", "Dee", "Eve", "Fay", "Gil")
    }
    made = await m.Factoid.Create(
        label="What Ada did",
        statements=[
            transfer("to Ben", people["Ada"], people["Ben"]),
            {
                "type": "Negative",
                "contents": [transfer("to Cy", people["Ada"], people["Cy"])],
            },
            {
                "type": "Negative",
                "contents": [transfer("to Eve", people["Ada"], people["Eve"])],
            },
        ],
    ).save(**saved)
    order = await m.Factoid.Create(
        label="What Ada ordered",
        statements=[
            {
                "type": "Order",
                "label": "Gil's order",
                "ordered_by": ref(people["Gil"]),
                "ordered_to": [ref(people["Fay"])],
                "thing_ordered": {
                    "type": "Ordered",
                    "contents": [transfer("to Dee", people["Fay"], people["Dee"])],
                },
            },
        ],
    ).save(**saved)
    made = await m.Factoid.get(made.id)
    order = await m.Factoid.get(order.id)
    return {
        "to ben": str(made.statements[0].id),
        "to cy": str(made.statements[1].contents[0].id),
        "to eve": str(made.statements[2].contents[0].id),
        "to dee": str(order.statements[0].thing_ordered.contents[0].id),
    }


@no_type_check
async def judge(m, statement: str, how: str):
    return await m.StatementExpectation.Create(
        label=f"How expected: {how}",
        statement={"type": "Transfer", "id": statement},
        grounds=[],
        how_expected=how,
    ).save()


@no_type_check
async def rejudge(m, made, judges: str | None = None, **changed) -> None:
    """The expectation updated: `changed`, and with `judges`, of another statement (its citation, kept by its id)"""
    data = (await m.StatementExpectation.get(made.id)).model_dump(
        mode="json", exclude={"meta"}
    )
    if judges is not None:
        changed["statement"] = {**data["statement"], "target_id": judges}
    await m.StatementExpectation.Update(**(data | changed)).save()


async def slow_way(
    graph_weights: dict[str, float], actual_weights: dict[str, float]
) -> tuple[dict[str, Any], dict[str, Any]]:
    """What a whole rebuild of each part would give: the graph read as before step 8.4 (no judgement read), and the
    weights of the judged set by hand"""
    maps = graph_maps()

    def weighed(reader: MemoryReader, weights: dict[str, float]) -> MemoryReader:
        return MemoryReader(
            [
                dataclasses.replace(n, weight=weights.get(n.id, n.weight))
                for n in reader.node.values()
            ],
            [e for edges in reader.out.values() for e in edges],
        )

    plain = await load_all(maps)
    walked = await load_all(maps, walk=Walk(maps, degree_weights()))
    return (
        oracle(weighed(plain, graph_weights), maps),
        oracle(weighed(walked, actual_weights), maps),
    )


async def assert_as_the_slow_way(
    database, graph_weights: dict[str, float], actual_weights: dict[str, float]
) -> tuple[dict[str, Any], dict[str, Any]]:
    want_graph, want_actual = await slow_way(graph_weights, actual_weights)
    graph, actual = await stored(database, "graph"), await stored(database, "actual")
    assert differences(graph, want_graph) == []
    assert differences(actual, want_actual) == []
    return graph, actual


@no_type_check
async def test_a_rebuild_reads_the_newest_judgement_of_a_denial_and_of_a_prescription(
    database,
):
    from pangloss_testing.similar_models import declare
    from pangloss_vectors.rebuild import rebuild

    m = declare(compared=True, expected=True)
    ids = await world(m)
    # (an older judgement of "to Cy", then a newer one: the newest counts)
    await judge(m, ids["to cy"], "expected")
    await judge(m, ids["to cy"], "impossible")
    await judge(m, ids["to eve"], "unlikely")
    await judge(m, ids["to dee"], "unlikely")
    await rebuild()
    await one_turn(database)
    graph, actual = await assert_as_the_slow_way(
        database,
        {ids["to cy"]: 0.0, ids["to eve"]: DEFAULT_LIVENESS_WEIGHTS["unlikely"]},
        {ids["to dee"]: DEFAULT_DEGREE_WEIGHTS["unlikely"]},
    )
    # (the empty end joins nothing: no vector in the graph part; the other denial has one; neither in the second)
    assert ids["to cy"] not in graph and ids["to eve"] in graph
    assert ids["to cy"] not in actual and ids["to eve"] not in actual
    assert ids["to dee"] in graph and ids["to dee"] in actual


@no_type_check
async def test_writing_changing_moving_and_deleting_a_judgement_refreshes_what_it_judges_in_both_parts(
    database,
):
    from pangloss_testing.similar_models import declare
    from pangloss_vectors.rebuild import rebuild

    m = declare(compared=True, expected=True)
    ids = await world(m)
    await rebuild()
    await one_turn(database)
    await assert_as_the_slow_way(database, {}, {})

    made = await judge(m, ids["to cy"], "impossible")
    await one_turn(database)
    graph, _ = await assert_as_the_slow_way(database, {ids["to cy"]: 0.0}, {})
    assert ids["to cy"] not in graph

    await rejudge(m, made, how_expected="likely")
    await one_turn(database)
    graph, _ = await assert_as_the_slow_way(
        database, {ids["to cy"]: DEFAULT_LIVENESS_WEIGHTS["likely"]}, {}
    )
    assert ids["to cy"] in graph

    # (moved to the prescription: "to Cy" weighs 1 again, and "to Dee" its judged step in the second part)
    await rejudge(m, made, judges=ids["to dee"], how_expected="impossible")
    await one_turn(database)
    _, actual = await assert_as_the_slow_way(database, {}, {ids["to dee"]: 0.0})
    assert ids["to dee"] not in actual

    await m.StatementExpectation.delete(made.id)
    await one_turn(database)
    _, actual = await assert_as_the_slow_way(database, {}, {})
    assert ids["to dee"] in actual


@no_type_check
async def test_publishing_a_judgement_and_taking_it_back_refreshes_what_it_judges_where_the_graph_sees_only_the_published(
    database, graph_sees
):
    """(a change of review status is no write of the expectation: `hooks.status_changed` marks what it judges)"""
    pytest.importorskip("pangloss_review")
    from pangloss_review.service import set_status
    from pangloss_review.status import ReviewStatus
    from pangloss_testing.similar_models import declare
    from pangloss_users import current_request_username
    from pangloss_vectors.rebuild import rebuild

    graph_sees("everyone")
    m = declare(compared=True, expected=True, reviewed=True)
    ids = await world(m, published=True)
    await rebuild()
    await one_turn(database)
    await assert_as_the_slow_way(database, {}, {})

    # (saved unpublished: the graph does not see the judgement, and the statement weighs as before)
    made = await judge(m, ids["to cy"], "impossible")
    await one_turn(database)
    graph, _ = await assert_as_the_slow_way(database, {}, {})
    assert ids["to cy"] in graph

    user = current_request_username.get()
    await set_status(made.id, ReviewStatus.PUBLISHED, user)
    assert await one_turn(database) > 0
    graph, _ = await assert_as_the_slow_way(database, {ids["to cy"]: 0.0}, {})
    assert ids["to cy"] not in graph

    await set_status(made.id, ReviewStatus.UNCHECKED, user)
    assert await one_turn(database) > 0
    graph, _ = await assert_as_the_slow_way(database, {}, {})
    assert ids["to cy"] in graph
