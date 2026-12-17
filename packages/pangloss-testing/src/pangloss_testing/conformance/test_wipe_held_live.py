"""The wipe of the test database between tests (`pangloss_testing.live`): held up by another transaction, it fails
within its time and says what held it, rather than wait for ever; and what a test leaves running on its event loop
is ended with the test (on Neo4j a task left in a transaction held its locks, and the next wipe waited for ever:
2026-12-17)"""

import asyncio
from typing import no_type_check

import pytest
from pangloss_testing import live
from pangloss_testing.backends import under_test

from .helpers import DATABASE_NAME, run

pytestmark = pytest.mark.asyncio(loop_scope="session")


@no_type_check
async def test_a_wipe_held_up_by_another_transaction_fails_in_time_and_says_by_what(
    db_driver, clear_database, backend_under_test
):
    run(db_driver, "CREATE (:PGScratch {n: 1})")
    with db_driver.session(database=DATABASE_NAME) as session:
        holding = session.begin_transaction()
        try:
            holding.run("MATCH (n:PGScratch) SET n.n = 2").consume()
            with pytest.raises(live.DatabaseNotCleared, match="Running then") as raised:
                live.clear(db_driver, backend_under_test, timeout=2)
        finally:
            holding.rollback()
    if under_test().name == "neo4j":
        # (the transaction that holds the lock, with how many it holds)
        assert "activeLockCount" in str(raised.value)
    live.clear(db_driver, backend_under_test)
    assert run(db_driver, "MATCH (n) RETURN count(n) AS n")[0]["n"] == 0


async def test_what_a_test_leaves_running_is_cancelled_and_named():
    async def forever():
        await asyncio.sleep(3600)

    left = asyncio.create_task(forever(), name="left-behind")
    await asyncio.sleep(0)
    names = await live.end_tasks_left()
    assert left.cancelled()
    assert [name.split(":")[0] for name in names] == ["left-behind"]
    assert await live.end_tasks_left() == []
