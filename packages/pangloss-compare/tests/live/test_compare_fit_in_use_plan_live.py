"""Finding the fit in use (`fits.IN_USE_QUERY`, read on every request of the route) is planned from the label of the
fits, not from every node of the database: on Memgraph by the label index of `structure.py` (`migrations/0005`), on
Neo4j by its lookup index of labels (measured at 2.7 million nodes, 2026-11-28: 92-95 ms on Memgraph without it)"""

import pytest
import pytest_asyncio
from pangloss_compare import fits, structure
from pangloss_core import backend
from pangloss_models.migrations import changes as c
from pangloss_models.migrations.files import EMPTY_SNAPSHOT, graph_of
from pangloss_testing.backends import under_test
from pangloss_testing.live import apply_changes, run

pytestmark = pytest.mark.asyncio(loop_scope="session")


@pytest_asyncio.fixture(loop_scope="session")
async def migrated(clear_database):
    """Every migration of the package that makes structure applied, as `pangloss migrate` would"""
    graph = graph_of(["pangloss_compare"])
    made = [
        change
        for migration in graph.order()
        if migration.app == "pangloss_compare"
        for change in migration.changes
        if isinstance(change, (c.AddIndex, c.AddConstraint))
    ]
    await apply_changes(backend.current().database(), EMPTY_SNAPSHOT, made)


def plan_of(db_driver, query: str) -> list[str]:
    """The operators of the plan of a query (`EXPLAIN`), each with what it says of itself"""
    with db_driver.session(database=under_test().database) as session:
        if under_test().name == "neo4j":
            plan = session.run("EXPLAIN " + query).consume().plan
            found: list[str] = []

            def walk(step: dict) -> None:
                arguments = step.get("args") or step.get("arguments") or {}
                found.append(
                    f"{step.get('operatorType', step.get('operator_type'))} {arguments.get('Details', '')}".strip()
                )
                for child in step.get("children", []):
                    walk(child)

            walk(plan)
            return found
        return [list(row.values())[0] for row in session.run("EXPLAIN " + query).data()]


async def test_the_fit_in_use_is_found_by_the_label_of_the_fits_and_not_by_a_scan_of_every_node(
    migrated, db_driver
):
    assert {"kind": "label", "label": fits.MODEL, "properties": []} in structure.INDEXES
    # (other nodes beside the fits, as a real database has, so that a scan of every node is not the cheaper plan)
    run(db_driver, "UNWIND range(1, 200) AS i CREATE (:PlanOther {id: toString(i)})")
    run(
        db_driver,
        f"UNWIND range(1, 3) AS i CREATE (:{fits.MODEL} {{id: toString(i), in_use: i = 3, at: i}})",
    )
    plan = plan_of(db_driver, fits.IN_USE_QUERY)
    text = "\n".join(plan)
    if under_test().name == "memgraph":
        assert f"ScanAllByLabel (m :{fits.MODEL})" in text, text
        assert not [s for s in plan if "ScanAll (" in s], text
    else:
        assert [
            s
            for s in plan
            if s.startswith("NodeByLabelScan") and s.endswith(f" m:{fits.MODEL}")
        ], text
        assert "AllNodesScan" not in text, text
    found = await fits.in_use()
    assert found is not None and found["id"] == "3"
