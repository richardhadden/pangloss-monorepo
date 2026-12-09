"""A migration that works the paths of a document out again (`recompute_contexts`) reads the edges of a list in the
list's order, by `pg_position`, as `alter_cardinality` does; the database's own id only between edges with none (it
is no order of making: Neo4j gives a deleted edge's id to a new one)."""

from types import SimpleNamespace as ns
from typing import no_type_check

import pytest
from pangloss_cypher.migrations import operations
from pangloss_models import Document
from .helpers import run
from .migration_support import declare
from pangloss_testing.under_test.database import current

pytestmark = pytest.mark.asyncio(loop_scope="session")


@no_type_check
def models():
    class Note(Document):
        text: str

    class Statement(Document):
        also: list[Note]

    return ns(Statement=Statement)


@no_type_check
async def test_working_contexts_out_again_reads_a_list_in_its_order(
    db_driver, clear_database, monkeypatch
):
    made, state = declare(models)
    statement = await made.Statement.Create(
        label="S",
        also=[
            {"type": "Note", "label": label, "text": label}
            for label in ("first", "second", "third")
        ],
    ).save()
    head = str(statement.id)
    # (the list's order turned round, so that it is not the order the edges were made in)
    run(
        db_driver,
        "MATCH (s {id: $id})-[e]->(n) WHERE NOT coalesce(e.reverse, false) "
        "SET e.pg_position = 2 - e.pg_position",
        id=head,
    )
    by_position = [
        row["id"]
        for row in run(
            db_driver,
            "MATCH (s {id: $id})-[e]->(n) WHERE NOT coalesce(e.reverse, false) "
            "RETURN n.id AS id ORDER BY e.pg_position",
            id=head,
        )
    ]
    assert len(by_position) == 3

    seen: list[list[str]] = []
    propagate = operations.propagate_context

    def noting(node, view):
        # (the head's one list, by the type of its edges)
        [held] = view.child_ids[head].values()
        seen.append(list(held))
        propagate(node, view)

    monkeypatch.setattr(operations, "propagate_context", noting)

    database = current()
    async with database.driver.session(
        database=database.settings.DATABASE.DATABASE_NAME
    ) as session:

        async def work(tx):
            await operations.recompute_contexts(tx, [head], state)

        await session.execute_write(work)

    assert seen == [by_position]
