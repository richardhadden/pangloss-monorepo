"""A conflict between two transactions that a database reports as an error of another kind, which the driver would
not try again (`Dialect.is_conflict`; Memgraph: "Trying to access labels from a node that doesn't exist", seen when a
merge of entities read the edges into the absorbed one while a document naming it was created): a write transaction
that raises it is run again, as for a transient error. Any other error is not."""

from typing import no_type_check

import neo4j
import pytest
from pangloss_cypher.transactions import ConflictReported, current, dialect

pytestmark = [pytest.mark.requires("cypher")]

MEMGRAPH_WORDS = "Trying to access labels from a node that doesn't exist."


async def first_raising(error: Exception) -> tuple[object, int]:
    tries: list[int] = []

    async def work(tx):
        await (await tx.run("RETURN 1")).consume()
        tries.append(1)
        if len(tries) == 1:
            raise error
        return "done"

    try:
        return await current().run_write(work), len(tries)
    except Exception as raised:
        return raised, len(tries)


@no_type_check
@pytest.mark.asyncio(loop_scope="session")
async def test_a_conflict_reported_as_another_error_is_run_again_and_nothing_else_is():
    reported = neo4j.exceptions.ClientError(MEMGRAPH_WORDS)
    outcome, tries = await first_raising(reported)
    if dialect().is_conflict(reported):
        assert (outcome, tries) == ("done", 2)
    else:
        assert (outcome, tries) == (reported, 1)

    other = neo4j.exceptions.ClientError("Something else is wrong")
    assert not dialect().is_conflict(other)
    assert await first_raising(other) == (other, 1)


def test_the_error_in_its_place_is_one_the_driver_tries_again_and_says_the_database_s():
    reported = neo4j.exceptions.ClientError(MEMGRAPH_WORDS)
    error = ConflictReported(reported)
    assert error.is_retryable() and isinstance(error, neo4j.exceptions.Neo4jError)
    assert MEMGRAPH_WORDS in str(error) and error.reported is reported
