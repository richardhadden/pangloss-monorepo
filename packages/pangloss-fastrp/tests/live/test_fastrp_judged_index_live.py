"""What an expectation judged when last written (`PGJudgedStatements`, `judged.RECORD`) is found by an index on its
`expectation`, made by the package's migration (`migrations/0001_initial.py`, `structure.py`), on the backend under
test: the structure the backend says the database needs has it, the migration makes it, and the two queries of each
write of an expectation (`judged.RECORD_QUERY`, `judged.KEEP_QUERY`) are planned from it, not from a scan of the
label"""

import pytest
from pangloss_models.migrations import changes as c
from pangloss_models.migrations.files import EMPTY_SNAPSHOT, graph_of
from pangloss_testing.backends import under_test
from pangloss_testing.live import apply_changes, run
from pangloss_testing.under_test import migration_backend
from pangloss_testing.under_test.database import current

from fastrp_live_support import existing_indexes, plan_of, scans_in
from pangloss_fastrp import judged, structure

pytestmark = pytest.mark.asyncio(loop_scope="session")

ENTRY = {
    "kind": "label+property",
    "label": judged.RECORD,
    "properties": ["expectation"],
}


def migration_changes() -> list:
    graph = graph_of(["pangloss_fastrp"])
    return [
        change
        for migration in graph.order()
        if migration.app == "pangloss_fastrp"
        for change in migration.changes
    ]


async def test_the_structure_of_the_package_is_what_its_migrations_make_and_the_backend_asks_for_it():
    assert structure.INDEXES == [ENTRY] and structure.CONSTRAINTS == []
    assert migration_changes() == [c.AddIndex(index=ENTRY)]
    assert {**ENTRY, "app": "pangloss_fastrp"} in migration_backend.structure()[
        "indexes"
    ]


async def test_the_migration_makes_the_index_and_a_write_of_an_expectation_finds_its_record_by_it(
    db_driver, clear_database
):
    key = (judged.RECORD, ("expectation",))
    if key in existing_indexes(db_driver):
        await apply_changes(current(), EMPTY_SNAPSHOT, [c.RemoveIndex(index=ENTRY)])
    assert key not in existing_indexes(db_driver)
    await apply_changes(current(), EMPTY_SNAPSHOT, migration_changes())
    assert key in existing_indexes(db_driver)

    # (records of other expectations, and other nodes, so that a scan is not the cheaper plan)
    run(
        db_driver,
        f"UNWIND range(1, 200) AS i CREATE (:{judged.RECORD} {{expectation: toString(i), heads: []}})",
    )
    run(db_driver, "UNWIND range(1, 200) AS i CREATE (:PlanOther {id: toString(i)})")
    if under_test().name == "neo4j":
        run(db_driver, "CALL db.awaitIndexes(60)")
    for query, parameters in (
        (judged.RECORD_QUERY, {"id": "7"}),
        (judged.KEEP_QUERY, {"id": "7", "heads": ["a"]}),
    ):
        plan = plan_of(db_driver, query, **parameters)
        text = "\n".join(plan)
        assert scans_in(plan) == [], text
        if under_test().name == "memgraph":
            assert f"ScanAllByLabelProperties (r :{judged.RECORD} {{expectation}})" in (
                text
            ), text
        else:
            assert f"RANGE INDEX r:{judged.RECORD}(expectation)" in text, text
