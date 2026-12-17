"""The record of migrations in a Cypher database, and applying them: what a backend's `migration_backend` module is,
but for what is the database's own (the constraints of the record, the indexes, snapshots), which each backend has.

- `applied()`, `has_data()`: what the record says, and whether the database holds data (model nodes, users);
- `lock()` / `unlock()`: a `PGMigrationLock` node, which a uniqueness constraint lets only one `migrate` make; once
  it is taken, the writes already running are waited for (`wait_for_writes`);
- `apply()` / `unapply()`: the migrations in order, each recorded as `running`, then `applied` or `failed`;
- `dry_run()`: what each change would do to the data, changing nothing;
- `record_edge_models_of()`: the edge model of every edge, by the models given (not a migration).

A backend names these in its own `migration_backend` (`from pangloss_cypher.migrations.record import ...`), where the
CLI and the API find them. What is logged goes to the backend's own logger (`pangloss.memgraph.migrations`), as it
did when each backend had a copy of this. See `implementation_docs/migrations.md`.
"""

import asyncio
import datetime
import logging
import time
from collections.abc import Callable
from typing import Any

import neo4j
from pangloss_core.settings import core_setting
from pangloss_models import PanglossMigrationError
from pangloss_models.migrations import Migration
from pangloss_models.migrations import apply_change as apply_to_snapshot
from pangloss_models.migrations import data_view
from pangloss_models.migrations.reports import MigrationReport
from pangloss_users import current_request_username

from pangloss_cypher.migrations.operations import record_edge_models
from pangloss_cypher.migrations.runner import (
    Of,
    Progress,
    apply_changes,
    apply_changes_in_batches,
)
from pangloss_cypher.migrations.runner import dry_run as try_changes
from pangloss_cypher.transactions import Database, Transaction, current, using

LOCK_ID = "migrate"


def logger_of(database: Database) -> logging.Logger:
    """The logger of the backend the database is of: `pangloss.<backend>.migrations`"""
    name = getattr(getattr(database, "dialect", None), "name", "cypher")
    return logging.getLogger(f"pangloss.{name}.migrations")


def open_session(database: Database) -> neo4j.AsyncSession:
    """(once the driver is made: `ensure_driver`)"""
    assert database.driver is not None
    return database.driver.session(database=database.settings.DATABASE.DATABASE_NAME)


async def has_data(database: Database | None = None) -> bool:
    """Whether the database holds data: a node of the models, or a user (so that `migrate` can say that a database
    made before migrations needs `--fake`). Asked positively: every node the models write has `PGIndexableNode`
    (`render_write`'s `HEAD_LABELS` and `TREE_LABELS`, which a bulk load and a migration's inserted nodes have too),
    and what else the framework and its apps keep (the record of migrations and its lock, `PGLock`, marks of pending
    work, leases, vectors, fits, the search text's state and so on) is not data. A user is, as it was before: a
    database with users and no documents was made by someone, perhaps before the migrations"""
    database = database or current()
    await database.ensure_driver()
    async with open_session(database) as session:
        result = await session.run(
            """
            MATCH (n:PGIndexableNode) RETURN true AS found LIMIT 1
            UNION
            MATCH (n:PGUser) RETURN true AS found LIMIT 1
            """
        )
        return await result.single() is not None


async def applied(
    database: Database | None = None,
) -> dict[tuple[str, str], dict[str, Any]]:
    database = database or current()
    await database.ensure_driver()
    async with open_session(database) as session:
        result = await session.run(
            "MATCH (m:PGMigration) RETURN properties(m) AS record"
        )
        records = [row["record"] async for row in result]
    return {(r["app"], r["name"]): r for r in records}


# How often, in seconds, the writes a migration waits for are looked at again
WRITES_POLL = 0.2


async def wait_for_writes(database: Database, within: float) -> None:
    """(with the lock held) Wait until the write transactions of Pangloss that were running when it was taken have
    ended: those running at the first look (`Dialect.running_writes`, by `SHOW TRANSACTIONS`; a write that began after
    the lock was taken is refused, and ends at once). `PanglossMigrationError`, naming them, when some are still
    running after `within` seconds; nothing is waited for at 0"""
    if within <= 0:
        return
    name = database.settings.DATABASE.DATABASE_NAME
    async with open_session(database) as session:
        before = await database.dialect.running_writes(session, name)
    if not before:
        return
    logger_of(database).info(
        "Waiting up to %s s for %s write(s) begun before the migration lock: %s",
        within,
        len(before),
        ", ".join(sorted(set(before.values()))),
    )
    deadline = time.monotonic() + within
    while True:
        await asyncio.sleep(WRITES_POLL)
        async with open_session(database) as session:
            now = await database.dialect.running_writes(session, name)
        left = {id: function for id, function in before.items() if id in now}
        if not left:
            return
        if time.monotonic() >= deadline:
            names = ", ".join(sorted(set(left.values())))
            logger_of(database).error(
                "%s write(s) begun before the migration lock still running after %s s: %s",
                len(left),
                within,
                names,
            )
            raise PanglossMigrationError(
                f"{len(left)} write(s) that began before the migration still running after {within:g} s "
                f"(MIGRATE_WAIT_FOR_WRITES_SECONDS): {names}. Nothing was changed; try again once they have ended"
            )


async def lock(
    who: str | None = None,
    database: Database | None = None,
    wait_for: float | None = None,
) -> None:
    """Take the migration lock (`PGMigrationLock`): from then on a write is refused (`PanglossReadOnlyError`). Then
    wait for the writes already running to end, up to `wait_for` seconds (`MIGRATE_WAIT_FOR_WRITES_SECONDS`, 30, if
    not given: `wait_for_writes`); if some are still running then, the lock is given up and `PanglossMigrationError`
    names them. `PanglossMigrationError` too if another holds the lock"""
    database = database or current()
    await database.ensure_driver()
    await _take_lock(who, database)
    within = (
        core_setting("MIGRATE_WAIT_FOR_WRITES_SECONDS", database.settings)
        if wait_for is None
        else wait_for
    )
    try:
        await wait_for_writes(database, float(within))
    except BaseException:
        await unlock(database)
        raise


async def _take_lock(who: str | None, database: Database) -> None:
    async with open_session(database) as session:
        try:
            result = await session.run(
                "CREATE (:PGMigrationLock {id: $id, acquired_when: $when, acquired_by: $who})",
                id=LOCK_ID,
                when=datetime.datetime.now(datetime.UTC),
                who=who or current_request_username.get(),
            )
            await result.consume()  # (a statement runs when its result is read)
            logger_of(database).info(
                "Migration lock taken by %r", who or current_request_username.get()
            )
        except neo4j.exceptions.ClientError as error:
            if "unique" in str(error).lower():
                logger_of(database).error(
                    "Migration lock is held by another migrate (or a stopped one)"
                )
                raise PanglossMigrationError(
                    "Another migrate is running, or was stopped without finishing: "
                    "`pangloss migrate --unlock` removes the lock"
                ) from error
            raise


async def unlock(database: Database | None = None) -> None:
    database = database or current()
    await database.ensure_driver()
    async with open_session(database) as session:
        result = await session.run(
            "MATCH (l:PGMigrationLock {id: $id}) DELETE l", id=LOCK_ID
        )
        await result.consume()
        logger_of(database).info("Migration lock released")


async def record(
    database: Database,
    migration: Migration,
    status: str,
    fake: bool = False,
    duration: float | None = None,
    error: str | None = None,
) -> None:
    async with open_session(database) as session:
        result = await session.run(
            """
            MERGE (m:PGMigration {app: $app, name: $name})
            SET m.status = $status, m.checksum = $checksum, m.schema_hash = $schema_hash,
                m.applied_when = $when, m.applied_by = $who, m.fake = $fake,
                m.duration = $duration, m.error = $error
            """,
            app=migration.app,
            name=migration.name,
            status=status,
            checksum=migration.checksum,
            schema_hash=migration.schema_hash,
            when=datetime.datetime.now(datetime.UTC),
            who=current_request_username.get(),
            fake=fake,
            duration=duration,
            error=error,
        )
        await result.consume()


# How many nodes a batch is, for a migration that is made in batches (`atomic = False`) when
# `migrate --batch-size` and the migration's `batch_size` do not say
DEFAULT_BATCH_SIZE = 5000


async def stored_progress(database: Database, migration: Migration) -> Progress:
    """How far an earlier run of the migration got (nothing, if it was not stopped part way)"""
    async with open_session(database) as session:
        result = await session.run(
            "MATCH (m:PGMigration {app: $app, name: $name}) RETURN m.status AS status, m.cursor AS cursor",
            app=migration.app,
            name=migration.name,
        )
        row = await result.single()
    if row is None or row["status"] == "applied":
        return Progress()
    return Progress.from_json(row["cursor"])


def progress_saver(database: Database, migration: Migration):
    async def save(tx, progress: Progress) -> None:
        query = "MATCH (m:PGMigration {app: $app, name: $name}) SET m.cursor = $cursor"
        parameters = {
            "app": migration.app,
            "name": migration.name,
            "cursor": progress.to_json(),
        }
        if tx is not None:
            result = await tx.run(query, **parameters)
            await result.consume()
            return
        async with open_session(database) as session:
            result = await session.run(query, **parameters)  # ty: ignore[invalid-argument-type]
            await result.consume()

    return save


async def apply(
    migrations: list[Migration],
    state: dict[str, Any],
    fake: bool = False,
    progress: Callable[[Migration, str], None] | None = None,
    database: Database | None = None,
    batch_size: int | None = None,
) -> dict[str, Any]:
    """Apply migrations in order, starting from the snapshot `state`; each is recorded as
    running, then applied (or failed, with the error). A failed one stops the rest.

    A migration is made in one transaction (all or nothing) unless `batch_size` is given, or it is
    `atomic = False`: then it is made in batches of that many nodes (`DEFAULT_BATCH_SIZE`), each its
    own transaction, with how far it has got kept in the record. One that stopped part way goes on
    from there the next time."""
    database = database or current()
    await database.ensure_driver()

    def say(migration: Migration, what: str) -> None:
        if progress:
            progress(migration, what)

    logger_of(database).info(
        "Migrate: %s to apply%s",
        len(migrations),
        " (fake: recorded only)" if fake else "",
    )
    for migration in migrations:
        started = time.monotonic()
        if fake:
            for change in migration.changes:
                state = apply_to_snapshot(state, change)
            await record(database, migration, "applied", fake=True, duration=0.0)
            say(migration, "faked")
            continue

        size = (
            batch_size
            or migration.batch_size
            or (None if migration.atomic else DEFAULT_BATCH_SIZE)
        )
        start = await stored_progress(database, migration) if size else Progress()
        if start.change or start.after:
            say(migration, f"going on from change {start.change + 1}")
        else:
            say(migration, "applying")
        await record(database, migration, "running")
        logger_of(database).info(
            "Applying %s.%s (%s changes, %s)",
            migration.app,
            migration.name,
            len(migration.changes),
            f"batches of {size}" if size else "one transaction",
        )
        try:
            if size:
                state = await apply_changes_in_batches(
                    database,
                    state,
                    list(migration.changes),
                    size,
                    start=start,
                    save=progress_saver(database, migration),
                    of=Of(str(migration)),
                )
            else:
                state = await apply_changes(
                    database, state, list(migration.changes), of=Of(str(migration))
                )
        except Exception as error:
            logger_of(database).error(
                "Migration %s.%s failed after %.1f s: %s: %s",
                migration.app,
                migration.name,
                time.monotonic() - started,
                type(error).__name__,
                error,
            )
            await record(
                database,
                migration,
                "failed",
                duration=time.monotonic() - started,
                error=f"{type(error).__name__}: {error}"[:2000],
            )
            say(migration, "failed")
            raise
        await record(
            database, migration, "applied", duration=time.monotonic() - started
        )
        logger_of(database).info(
            "Applied %s.%s in %.1f s",
            migration.app,
            migration.name,
            time.monotonic() - started,
        )
        async with open_session(database) as session:  # (nothing is left to go on from)
            result = await session.run(
                "MATCH (m:PGMigration {app: $app, name: $name}) SET m.cursor = null",
                app=migration.app,
                name=migration.name,
            )
            await result.consume()
        say(migration, "applied")
    # (as the migrations' replay gives it, `data_view`: what is not data is left out, as of the models' snapshot)
    return data_view(state)


async def unapply(
    migrations: list[Migration],
    state: dict[str, Any],
    fake: bool = False,
    progress: Callable[[Migration, str], None] | None = None,
    database: Database | None = None,
    batch_size: int | None = None,
) -> dict[str, Any]:
    """Undo migrations, last first: `migration.changes` are the changes that undo each (see
    `pangloss_models.migrations.reverse`), `state` the snapshot after them all. The record of a
    migration is removed when it has been undone, so it is to be applied again; one that fails
    stops the rest, and is still recorded as it was (nothing of it was changed, as it is made in
    one transaction, except the indexes and constraints that cannot be).

    In batches (`batch_size`, or the migration's `batch_size` or `atomic = False`) it is not one
    transaction: one that stops part way has undone part, and is run again from the start, which is
    harmless as what is undone is not there to undo again."""
    database = database or current()
    await database.ensure_driver()
    for migration in migrations:
        logger_of(database).info(
            "Undoing %s.%s%s", migration.app, migration.name, " (fake)" if fake else ""
        )
        if progress:
            progress(migration, "faked" if fake else "undoing")
        if fake:
            for change in migration.changes:
                state = apply_to_snapshot(state, change)
        else:
            size = (
                batch_size
                or migration.batch_size
                or (None if migration.atomic else DEFAULT_BATCH_SIZE)
            )
            if size:
                state = await apply_changes_in_batches(
                    database,
                    state,
                    list(migration.changes),
                    size,
                    of=Of(str(migration), undoing=True),
                )
            else:
                state = await apply_changes(
                    database,
                    state,
                    list(migration.changes),
                    of=Of(str(migration), undoing=True),
                )
        async with open_session(database) as session:
            result = await session.run(
                "UNWIND $keys AS key MATCH (m:PGMigration {app: key[0], name: key[1]}) DELETE m",
                keys=[list(migration.key), *(list(r) for r in migration.replaces)],
            )
            await result.consume()
        logger_of(database).info("Undone %s.%s", migration.app, migration.name)
        if progress:
            progress(migration, "undone")
    return data_view(state)


async def dry_run(
    migrations: list[Migration], state: dict[str, Any], database: Database | None = None
) -> list[MigrationReport]:
    """What each change of the migrations would do to the data, changing nothing. Each migration
    is tried after the ones before it have been (as the snapshot says, not as the data is: a change
    that depends on an earlier one's effect on the data is counted against the data as it is)."""
    database = database or current()
    reports: list[MigrationReport] = []
    for migration in migrations:
        change_reports, state = await try_changes(
            database, state, list(migration.changes), of=Of(str(migration))
        )
        reports.append(MigrationReport(migration.app, migration.name, change_reports))
    return reports


async def record_edge_models_of(
    state: dict[str, Any],
    dry_run: bool = False,
    batch_size: int | None = None,
    database: Database | None = None,
) -> dict[str | None, int]:
    """Give every edge of a relation the edge model that the models of `state` say it is of (`pg_edge_model`), and
    take it off an edge that should have none: what the shipped migration `RecordEdgeModels` does, by the snapshot
    given (`pangloss record-edge-models`: the models of the code, for a project whose own migrations do not make
    them). Only the edges that are not so already are changed, so a second run changes nothing; it is not recorded
    as a migration. Returns how many edges were given each edge model (None: had theirs taken off). With `dry_run`,
    in a transaction that is rolled back; with a `batch_size`, that many edges at a time, each its own transaction."""
    database = database or current()
    driver = await database.ensure_driver()
    name = database.settings.DATABASE.DATABASE_NAME
    tally: dict[str | None, int] = {}
    with using(database):
        if dry_run:
            async with driver.session(database=name) as session:
                tx = await session.begin_transaction()
                try:
                    await record_edge_models(tx, state, tally=tally)  # ty: ignore[invalid-argument-type]
                finally:
                    await tx.rollback()
            return tally

        async def step(tx: Transaction) -> tuple[int, dict[str | None, int]]:
            # (its own tally: a transaction the driver tries again is not counted twice)
            counted: dict[str | None, int] = {}
            done = await record_edge_models(tx, state, limit=batch_size, tally=counted)
            return done, counted

        while True:
            async with driver.session(database=name) as session:
                done, counted = await session.execute_write(step)
            for edge_model, count in counted.items():
                tally[edge_model] = tally.get(edge_model, 0) + count
            if not batch_size or done < batch_size:
                break
    logger_of(database).info("Edge models recorded from the models: %s", tally)
    return tally
