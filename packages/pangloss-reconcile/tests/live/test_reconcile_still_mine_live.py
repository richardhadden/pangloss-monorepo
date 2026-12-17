"""The worker's check, in its own update's transaction, that the head is still unpublished and its mark still the one
it claimed (`suggesting.still_mine`), tried with a transaction of another writer open at the same moment: it waits for
that one's lock, then sees what it committed, on the backend under test (Neo4j reads what is committed, by locks;
Memgraph refuses the second writer, which the driver runs again)"""

import asyncio
from typing import no_type_check

import pytest
from pangloss_cypher.pending import key_of
from pangloss_cypher.transactions import write_transaction
from pangloss_models import Document, ModelRegistry, initialise
from pangloss_reconcile.suggesting import KIND, _Moved, still_mine
from pangloss_testing.backends import under_test
from pangloss_testing.live import run

pytestmark = pytest.mark.asyncio(loop_scope="session")


@no_type_check
async def unpublished_marked(db_driver) -> tuple[str, str]:
    """An unpublished head with a mark of the worker's kind, token `t1`: its id and the mark's key"""
    ModelRegistry._reset()

    class Letter(Document):
        text: str

    initialise()
    letter = await Letter.Create(label="A letter", text="...").save()
    head = str(letter.id)
    key = key_of(KIND, head)
    run(db_driver, "MATCH (h:HeadNode {id: $id}) SET h.published = false", id=head)
    run(
        db_driver,
        "CREATE (:PGPending {key: $key, kind: $kind, head_id: $id, token: 't1', at: 0})",
        key=key,
        kind=KIND,
        id=head,
    )
    return head, key


@write_transaction
async def checked(tx, head: str, token: str) -> None:
    """The check, then a write of the head, as the worker's update makes after it (on Memgraph it is that write that
    meets the other writer's, and has the transaction run again: `before_replace` takes no lock there)"""
    await still_mine(head, token)(tx)
    await (
        await tx.run("MATCH (h:HeadNode {id: $id}) SET h.pg_touched = true", id=head)
    ).consume()


async def raced(db_driver, change: str, **parameters) -> BaseException | None:
    """The check run while another transaction holds `change` uncommitted; that one committed half a second later.
    What the check raised (None if nothing)"""
    with db_driver.session(database=under_test().database) as session:
        other = session.begin_transaction()
        other.run(change, **parameters).consume()
        check = asyncio.create_task(checked(parameters["id"], "t1"))
        await asyncio.sleep(0.5)
        # (it waits for the other's lock, or, refused, is tried again)
        assert not check.done()
        other.commit()
    try:
        await asyncio.wait_for(check, 30)
    except _Moved as moved:
        return moved
    return None


@no_type_check
async def test_a_head_published_while_the_check_waits_is_seen_published(
    db_driver, clear_database
):
    head, _ = await unpublished_marked(db_driver)
    moved = await raced(
        db_driver, "MATCH (h:HeadNode {id: $id}) SET h.published = true", id=head
    )
    assert isinstance(moved, _Moved) and moved.published


@no_type_check
async def test_a_mark_made_again_while_the_check_waits_is_seen_made_again(
    db_driver, clear_database
):
    head, key = await unpublished_marked(db_driver)
    moved = await raced(
        db_driver,
        "MATCH (p:PGPending {key: $key}) SET p.token = 't2'",
        key=key,
        id=head,
    )
    assert isinstance(moved, _Moved) and not moved.published and moved.token == "t2"


@no_type_check
async def test_with_nothing_changed_the_check_lets_the_update_through(
    db_driver, clear_database
):
    head, _ = await unpublished_marked(db_driver)
    await checked(head, "t1")
