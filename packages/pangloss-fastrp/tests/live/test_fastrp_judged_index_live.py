"""What an expectation judged when last written (`PGJudgedStatements`, `judged.RECORD`) is found by an index on its
`expectation`, made by the package's migration (`migrations/0001_initial.py`, `structure.py`), on the backend under
test: the structure the backend says the database needs has it, the migration makes it, and the two queries of each
write of an expectation (`judged.RECORD_QUERY`, `judged.KEEP_QUERY`) are planned from it, not from a scan of the
label. The record is unique by `expectation` (QUESTIONS.md 20): a second one is refused, and two writes at once leave
one"""

import asyncio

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
UNIQUE = {"kind": "unique", "label": judged.RECORD, "properties": ["expectation"]}


def migration_changes() -> list:
    graph = graph_of(["pangloss_fastrp"])
    return [
        change
        for migration in graph.order()
        if migration.app == "pangloss_fastrp"
        for change in migration.changes
    ]


async def test_the_structure_of_the_package_is_what_its_migrations_make_and_the_backend_asks_for_it():
    assert structure.INDEXES == [ENTRY] and structure.CONSTRAINTS == [UNIQUE]
    assert migration_changes() == [
        c.AddIndex(index=ENTRY),
        c.AddConstraint(constraint=UNIQUE),
    ]
    made = migration_backend.structure()
    assert {**ENTRY, "app": "pangloss_fastrp"} in made["indexes"]
    assert {**UNIQUE, "app": "pangloss_fastrp"} in made["constraints"]


async def without_the_structure(db_driver) -> None:
    """The record's constraint and index taken away (a database the migration has not been applied to)"""
    await apply_changes(
        current(),
        EMPTY_SNAPSHOT,
        [c.RemoveConstraint(constraint=UNIQUE), c.RemoveIndex(index=ENTRY)],
    )


async def test_the_migration_makes_the_index_and_a_write_of_an_expectation_finds_its_record_by_it(
    db_driver, clear_database
):
    key = (judged.RECORD, ("expectation",))
    await without_the_structure(db_driver)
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
            # (the unique constraint's own index, which takes the place of the range index on Neo4j)
            assert f"UNIQUE r:{judged.RECORD}(expectation)" in text, text


def records(db_driver) -> list[str]:
    return [
        row["expectation"]
        for row in run(
            db_driver,
            f"MATCH (r:{judged.RECORD}) RETURN r.expectation AS expectation ORDER BY expectation",
        )
    ]


async def test_a_second_record_of_one_expectation_is_refused(db_driver, clear_database):
    import neo4j.exceptions

    await without_the_structure(db_driver)
    await apply_changes(current(), EMPTY_SNAPSHOT, migration_changes())
    run(db_driver, f"CREATE (:{judged.RECORD} {{expectation: 'e1', heads: []}})")

    with pytest.raises(neo4j.exceptions.Neo4jError, match="(?i)constraint"):
        run(db_driver, f"CREATE (:{judged.RECORD} {{expectation: 'e1', heads: []}})")
    assert records(db_driver) == ["e1"]


async def test_two_writes_of_one_expectation_at_once_leave_one_record(
    db_driver, clear_database
):
    """Each `MERGE`s the record in its own transaction, which stays open a while after, so that the two overlap: on
    Neo4j the second waits for the first and finds its record; on Memgraph one is refused at its commit (and may be
    tried again by the driver, when it finds the other's). Either way one record, and a write that failed failed on
    the conflict"""
    import neo4j.exceptions

    await without_the_structure(db_driver)
    await apply_changes(current(), EMPTY_SNAPSHOT, migration_changes())
    database = current()

    async def keep(tx, heads: list[str]) -> None:
        await (await tx.run(judged.KEEP_QUERY, id="e1", heads=heads)).consume()
        await asyncio.sleep(0.3)

    outcomes = await asyncio.gather(
        database.run_write(keep, ["a"]),
        database.run_write(keep, ["b"]),
        return_exceptions=True,
    )

    failed = [o for o in outcomes if isinstance(o, BaseException)]
    assert len(failed) < 2, failed
    for error in failed:
        assert isinstance(error, neo4j.exceptions.Neo4jError), error
    assert records(db_driver) == ["e1"]
