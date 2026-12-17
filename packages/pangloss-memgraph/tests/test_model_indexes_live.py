"""The indexes of the models, made in Memgraph, and used by a search"""

from typing import no_type_check

import pytest
from pangloss_cypher.search_query import build_search_query
from pangloss_memgraph.databases.memgraph.initialise_database import (
    initialise_database,
    structure,
)
from pangloss_memgraph.databases.memgraph.migrations import apply_changes
from pangloss_models import Document, Embedded, Entity, Match, initialise
from pangloss_models.migrations import changes as c
from pangloss_models.migrations.files import EMPTY_SNAPSHOT
from pangloss_models.search import check_match
from pangloss_memgraph.databases.memgraph.database import current

pytestmark = pytest.mark.asyncio(loop_scope="session")

LABELS = ["IdxLetter", "IdxPerson", "IdxDate", "IdxPlain"]


def models():
    class IdxPerson(Entity):
        pass

    class IdxLetter(Document):
        _meta = Document.Meta(indexes=["year"])
        year: int

    initialise()
    return IdxPerson, IdxLetter


def show(db_driver) -> list[dict]:
    with db_driver.session() as session:  # (not in a transaction)
        return session.run("SHOW INDEX INFO").data()


def mine(db_driver) -> set[tuple]:
    return {
        (r["index type"], r["label"], tuple(r["property"] or ()))
        for r in show(db_driver)
        if r["label"] in LABELS
    }


def drop_mine(db_driver) -> None:
    with db_driver.session() as session:
        for row in show(db_driver):
            if row["label"] in LABELS:
                properties = (
                    f"({', '.join(row['property'])})" if row["property"] else ""
                )
                session.run(f"DROP INDEX ON :{row['label']}{properties}").consume()


@pytest.fixture(autouse=True)
def none_of_mine_before(db_driver):
    """None of these tests' indexes before each: an index is no data, which emptying the database leaves, and a run
    that was stopped inside one of these tests leaves its indexes in the database (a worker's is kept between runs),
    where the next would find them already there"""
    drop_mine(db_driver)


async def test_the_database_is_set_up_with_the_indexes_of_the_models_and_again_harmlessly(
    db_driver,
):
    models()
    try:
        setup = await initialise_database()
        assert mine(db_driver) == {
            ("label", "IdxLetter", ()),
            ("label+property", "IdxLetter", ("year",)),
            ("label", "IdxPerson", ()),
        }
        assert "index :IdxLetter(year)" in setup.created
        again = await initialise_database()
        assert "index :IdxLetter(year)" in again.already_present
        assert not [d for d in again.created if "Idx" in d]
    finally:
        drop_mine(db_driver)


async def test_they_are_in_the_structure_that_migrations_make_and_unmake(db_driver):
    models()
    entries = [e for e in structure()["indexes"] if e["label"] in LABELS]
    assert len(entries) == 3 and all("app" not in e for e in entries)
    try:
        await apply_changes(
            current(),
            EMPTY_SNAPSHOT,
            [c.AddIndex(index=e) for e in entries] * 2,  # (twice: harmless)
        )
        assert len(mine(db_driver)) == 3

        await apply_changes(
            current(),
            EMPTY_SNAPSHOT,
            [c.RemoveIndex(index=e) for e in entries] * 2,
        )
        assert mine(db_driver) == set()
    finally:
        drop_mine(db_driver)


@no_type_check
async def test_a_search_of_a_class_starts_at_its_index_and_a_field_asked_for_is_looked_up(
    db_driver,
):
    IdxPerson, IdxLetter = models()

    def plan(model, where):
        query, params = build_search_query(
            model, check_match(model, Match(where=where)), 1, 25
        )
        with db_driver.session() as session:
            return [r["QUERY PLAN"] for r in session.run("EXPLAIN " + query, **params)]

    def scans(lines):
        # (of the node searched for: the page also looks up the creation and the user of each)
        return [
            line.strip("|* ")
            for line in lines
            if "Scan" in line and ("(n)" in line or "(n :" in line)
        ]

    # (a database with head nodes of other classes, as a real one has: the scan of a class is then smaller than that of `HeadNode`)
    with db_driver.session() as session:
        session.run(
            "UNWIND range(1, 20) AS i CREATE (:IdxOther:HeadNode {id: 'idx-other-' + toString(i)})"
        ).consume()
        session.run("CREATE (:IdxLetter:HeadNode {id: 'idx-letter'})").consume()
    try:
        assert (
            scans(plan(IdxLetter, {"year": {"eq": 800}}))
            == [
                "ScanAllByLabel (n :HeadNode)"  # (nothing of the model's yet: the label index of the head nodes, which the package makes)
            ]
        )
        await initialise_database()
        assert scans(plan(IdxLetter, {"year": {"eq": 800}})) == [
            "ScanAllByLabelProperties (n :IdxLetter {year})"
        ]
        assert scans(plan(IdxLetter, {})) == ["ScanAllByLabel (n :IdxLetter)"]
        assert scans(plan(IdxPerson, {"label": {"eq": "x"}})) == [
            "ScanAllByLabel (n :IdxPerson)"
        ]
    finally:
        with db_driver.session() as session:
            session.run(
                "MATCH (n) WHERE n:IdxOther OR n:IdxLetter DETACH DELETE n"
            ).consume()
        drop_mine(db_driver)


async def test_an_embedded_class_gets_the_indexes_it_asks_for_and_no_label_index(
    db_driver,
):
    class IdxDate(Embedded):
        _meta = Embedded.Meta(indexes=["sort_day"])
        sort_day: int | None = None

    class IdxExact(IdxDate):
        year: int

    class IdxPlain(Embedded):
        text: str

    class IdxNote(Document):
        when: IdxDate | IdxPlain

    initialise()
    try:
        await initialise_database()
        assert mine(db_driver) >= {("label+property", "IdxDate", ("sort_day",))}
        assert not {t for t in mine(db_driver) if t[1] in ("IdxPlain", "IdxExact")}
        assert ("label", "IdxDate", ()) not in mine(db_driver)
    finally:
        drop_mine(db_driver)


@no_type_check
async def test_a_search_finds_the_creation_of_each_result_from_the_result():
    """The creation of each node of the page is looked up from the node. Written the other way round
    (`(creation:PGCreation)-[:is_creation_of]->(n)`) Memgraph planned, for `year = 800` on 6,000 factoids, a scan of every
    node of the database for each result: 2,951,025 rows for a page of 26, 86 ms instead of 2. Which plan it makes depends on
    the statistics when the query is first planned (a plan is kept by its text), so a plan in a test cannot show it: the
    text, which leaves the planner no other end to start at, is what is kept."""
    IdxPerson, IdxLetter = models()
    query, _ = build_search_query(
        IdxLetter, check_match(IdxLetter, Match(where={"year": {"eq": 800}})), 1, 25
    )
    flat = " ".join(query.split())
    assert "OPTIONAL MATCH (n)<-[:is_creation_of]-(creation:PGCreation)" in flat
    assert "(creation:PGCreation)-[:is_creation_of]->(n)" not in flat
