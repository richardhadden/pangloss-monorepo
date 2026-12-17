"""Transactions, for every Cypher backend: the database in use (`install`, `current`, `using`), the decorators that run a
function in a read or a write transaction of it, and what they do around it (logging, timing, the time a read may take,
refusing writes during a migration). A backend gives a subclass of `Database` with its `Dialect`."""

import contextlib
import contextvars
import functools
import logging
import time
from collections.abc import Awaitable, Callable, Generator
from typing import Any, Concatenate

import neo4j
from pangloss_core import BaseSettings
from pangloss_core.settings import core_setting
from pangloss_models import PanglossReadOnlyError, PanglossSearchTimeoutError

from pangloss_cypher.build_tree import NodeRemovedWhileRead
from pangloss_cypher.dialect import WRITE_TAG, Dialect
from pangloss_cypher.transaction import Transaction as Transaction


def logger_of(database: Any, kind: str = "transactions") -> logging.Logger:
    """`pangloss.<backend>.transactions` (or `.queries`): the loggers keep the name of the backend"""
    name = getattr(getattr(database, "dialect", None), "name", "cypher")
    return logging.getLogger(f"pangloss.{name}.{kind}")


MAX_LOGGED_QUERY = 600


class LoggedTransaction:
    """A transaction that logs each statement it runs, at DEBUG: the query and the *names* of its
    parameters (never their values, which are the user's data), and how long the server took to
    take it up. Only used when that is being logged; anything else is the transaction's."""

    def __init__(
        self, tx: neo4j.AsyncManagedTransaction, queries: logging.Logger | None = None
    ) -> None:
        self._tx = tx
        self._queries = queries or logging.getLogger("pangloss.cypher.queries")

    async def run(self, query: Any, parameters: Any = None, **kwargs: Any) -> Any:
        started = time.monotonic()
        result = await self._tx.run(query, parameters, **kwargs)
        names = sorted({*(parameters or {}), *kwargs})
        text = " ".join(str(query).split())
        self._queries.debug(
            "(%.0f ms) %s%s  params: %s",
            (time.monotonic() - started) * 1000,
            text[:MAX_LOGGED_QUERY],
            "..." if len(text) > MAX_LOGGED_QUERY else "",
            ", ".join(names) or "none",
        )
        return result

    def __getattr__(self, name: str) -> Any:
        return getattr(self._tx, name)


def slow_query_ms(settings: BaseSettings) -> int:
    return core_setting("SLOW_QUERY_MS", settings)


async def timed[T](
    database: Database,
    kind: str,
    func: Callable[..., Awaitable[T]],
    run: Callable[[], Awaitable[T]],
) -> T:
    """Run a transaction, logging how long it took (a warning if that is over `SLOW_QUERY_MS`), and
    an error if the database cannot be reached"""
    started = time.monotonic()
    try:
        return await run()
    except (
        neo4j.exceptions.ServiceUnavailable,
        neo4j.exceptions.SessionExpired,
    ) as error:
        logger_of(database).error(
            "The database could not be reached (%s transaction %s): %s",
            kind,
            getattr(func, "__qualname__", func),
            error,
        )
        raise
    finally:
        elapsed = (time.monotonic() - started) * 1000
        threshold = getattr(database, "slow_query_threshold", None)
        slow = elapsed > (
            threshold if threshold is not None else slow_query_ms(database.settings)
        )
        logger_of(database).log(
            logging.WARNING if slow else logging.DEBUG,
            "%s transaction %s took %.0f ms%s",
            kind,
            getattr(func, "__qualname__", func),
            elapsed,
            " (slow)" if slow else "",
        )


def timeout_from_setting(name: str, default: float | None = None):
    """Mark a transaction function as one the database stops after the number of seconds that the setting
    `name` has (`default` if there is none, or for a setting of the core's left out, the default the core declares:
    `core_default`; 0 is no limit). The driver sends it with the transaction, and
    the database stops the query: otherwise a query that is too big runs until it ends or the server's own
    limit (ten minutes) is reached."""

    def mark[F: Callable[..., Any]](func: F) -> F:
        func.timeout_setting = (name, default)  # type: ignore
        return func

    return mark


def logging_queries(
    func: Callable[..., Awaitable[Any]], database: Any = None
) -> Callable[..., Awaitable[Any]]:
    """`func`, given a transaction that logs its statements if DEBUG is on for them (and as the database's dialect
    makes it: `Dialect.wrap_transaction`)"""
    queries = logger_of(database, "queries")
    dialect = getattr(database, "dialect", None)

    async def logged(
        tx: neo4j.AsyncManagedTransaction, *args: Any, **kwargs: Any
    ) -> Any:
        if queries.isEnabledFor(logging.DEBUG):
            tx = LoggedTransaction(tx, queries)  # ty: ignore[invalid-assignment]
        if dialect is not None:
            tx = dialect.wrap_transaction(tx)
        try:
            return await func(tx, *args, **kwargs)
        except NodeRemovedWhileRead as error:
            raise ReadAgain(str(error)) from error

    logged.__qualname__ = getattr(func, "__qualname__", "transaction")
    return logged


def translating_timeouts(work, is_timeout: Callable[[Exception], bool]):
    """A read that declared a time it may take, and was stopped at it, raises `PanglossSearchTimeoutError`: so that the
    caller never sees the driver's error, and, as it is raised in the transaction, the driver does not try it again (it
    would try a timeout again, and the search would take as long again)"""

    @functools.wraps(work)
    async def translated(tx, *args, **kwargs):
        try:
            return await work(tx, *args, **kwargs)
        except neo4j.exceptions.Neo4jError as error:
            if not is_timeout(error):
                raise
            raise PanglossSearchTimeoutError(
                "The search took longer than the time allowed for it: make it more specific"
            ) from None

    return translated


def write_name(func: Callable[..., Any]) -> str:
    """The name a write transaction is tagged with (`WRITE_TAG`): the module and name of the function it runs"""
    return f"{getattr(func, '__module__', '?')}.{getattr(func, '__qualname__', repr(func))}"


class ReadAgain(neo4j.exceptions.TransientError):
    """What a transaction read was changed under it by a write that committed meanwhile, so that it does not hang
    together (`build_tree.NodeRemovedWhileRead`): the driver runs the transaction again, as for a transient error"""

    def is_retryable(self) -> bool:
        return True


class ConflictReported(neo4j.exceptions.TransientError):
    """A conflict with another transaction that the database reported as an error of another kind
    (`Dialect.is_conflict`): raised in its place inside a write transaction, so that the driver runs the transaction
    again, as it does for a transient error. Its cause is the database's error"""

    def __init__(self, error: neo4j.exceptions.Neo4jError):
        super().__init__(str(error))
        self.reported = error

    def is_retryable(self) -> bool:
        return True


class Database:
    """A database: its settings, and a driver, made when it is first needed (`ensure_driver`).

    The process has one database in use (`install`; `current()` gives it), and a task can use another for a while
    (`using`). The transactions of `read_transaction` and `write_transaction` run on the one in use when they are
    called, not when they are declared. A `Database`'s own `read_transaction` and `write_transaction` run on it."""

    settings: BaseSettings
    driver: neo4j.AsyncDriver | None
    # (each backend's `Database` is a subclass, with its dialect)
    dialect: Dialect

    def __init__(self, settings: BaseSettings):
        self.settings = settings
        self.driver = None
        # True while this process is making a bulk load (`bulk.bulk_ingest`), which holds the migration
        # lock itself: its own writes are let through, everyone else's are refused
        self.bulk_loading = False
        # If set, what `SLOW_QUERY_MS` is for this database (a bulk load raises it: with many writers at
        # once nearly every write is "slow", and a warning for each says nothing)
        self.slow_query_threshold: int | None = None

    async def _initialise_driver(self):
        self.driver = neo4j.AsyncGraphDatabase.driver(
            self.settings.DATABASE.DB_URL,
            auth=(
                self.settings.DATABASE.DB_USERNAME,
                self.settings.DATABASE.DB_PASSWORD,
            ),
            keep_alive=True,
            max_transaction_retry_time=10.0,
            **self.dialect.driver_options(),
        )

    async def ensure_driver(self) -> neo4j.AsyncDriver:
        """The driver, made if there is none yet (or it was closed)"""
        if self.driver is None or getattr(self.driver, "_closed", False):
            await self._initialise_driver()
        assert self.driver is not None
        return self.driver

    async def run_read[T](
        self,
        func: Callable[..., Awaitable[T]],
        *args: Any,
        **kwargs: Any,
    ) -> T:
        """Run `func(tx, *args, **kwargs)` in a read transaction"""
        driver = await self.ensure_driver()

        work = logging_queries(func, self)
        limit = getattr(func, "timeout_setting", None)
        if limit is not None:
            work = translating_timeouts(work, self.dialect.is_timeout)
            name, default = limit
            seconds = (
                core_setting(name, self.settings)
                if default is None
                else getattr(self.settings, name, default)
            )
            if seconds:
                work = neo4j.unit_of_work(timeout=float(seconds))(work)

        async def run() -> T:
            async with driver.session(
                database=self.settings.DATABASE.DATABASE_NAME
            ) as session:
                return await session.execute_read(work, *args, **kwargs)

        return await timed(self, "read", func, run)

    async def run_write[T](
        self,
        func: Callable[..., Awaitable[T]],
        *args: Any,
        **kwargs: Any,
    ) -> T:
        """Run `func(tx, *args, **kwargs)` in a write transaction. If it raises, the transaction is rolled back
        and the exception propagates. While `pangloss migrate` is running (it holds a lock in the database)
        nothing is written: this raises `PanglossReadOnlyError`, from inside the transaction, before `func`."""
        driver = await self.ensure_driver()

        async def not_while_migrating(tx, *a, **k):
            if not self.bulk_loading:
                await refuse_while_migrating(tx)
            try:
                return await func(tx, *a, **k)
            except neo4j.exceptions.Neo4jError as error:
                if self.dialect.is_conflict(error):
                    raise ConflictReported(error) from error
                raise

        # (tagged, so that a migration that takes its lock while this runs waits for it: `WRITE_TAG`)
        work = neo4j.unit_of_work(metadata={WRITE_TAG: write_name(func)})(
            logging_queries(not_while_migrating, self)
        )

        async def run() -> T:
            async with driver.session(
                database=self.settings.DATABASE.DATABASE_NAME
            ) as session:
                return await session.execute_write(work, *args, **kwargs)

        return await timed(self, "write", func, run)

    def read_transaction[T, **P](
        self,
        func: Callable[Concatenate[neo4j.AsyncManagedTransaction, P], Awaitable[T]],
    ) -> Callable[P, Awaitable[T]]:
        """Decorator: the function, given a transaction as its first argument, runs in a read transaction of
        this database"""

        @functools.wraps(func)
        async def wrapper(*args: P.args, **kwargs: P.kwargs) -> T:
            return await self.run_read(func, *args, **kwargs)

        return wrapper

    def write_transaction[T, **P](
        self,
        func: Callable[Concatenate[neo4j.AsyncManagedTransaction, P], Awaitable[T]],
    ) -> Callable[P, Awaitable[T]]:
        """Decorator: the function, given a transaction as its first argument, runs in a write transaction of
        this database (see `run_write`)"""

        @functools.wraps(func)
        async def wrapper(*args: P.args, **kwargs: P.kwargs) -> T:
            return await self.run_write(func, *args, **kwargs)

        return wrapper

    async def close(self):
        if self.driver is not None:
            await self.driver.close()
            self.driver = None


# The database the process uses (`install`), and the one a task uses for a while instead (`using`)
_installed: Database | None = None
_in_use: contextvars.ContextVar[Database | None] = contextvars.ContextVar(
    "pangloss_database", default=None
)


def install(database: Database) -> Database:
    """Make `database` the one the process uses. (The one before is not closed.)"""
    global _installed
    _installed = database
    return database


def installed() -> Database | None:
    """The database the process uses, if there is one"""
    return _installed


def current() -> Database:
    """The database in use: the task's (`using`), or else the process's (`install`)"""
    database = _in_use.get() or _installed
    if database is None:
        raise RuntimeError(
            "There is no database: the server and the command line make one from the settings "
            "(`setup.create_database(settings)`); elsewhere, `install(Database(settings))`"
        )
    return database


@contextlib.contextmanager
def using(database: Database) -> Generator[Database]:
    """Within the block (and the tasks started in it), use `database` rather than the process's"""
    token = _in_use.set(database)
    try:
        yield database
    finally:
        _in_use.reset(token)


def read_transaction[T, **P](
    func: Callable[Concatenate[neo4j.AsyncManagedTransaction, P], Awaitable[T]],
) -> Callable[P, Awaitable[T]]:
    """Decorator: the function, given a transaction as its first argument, runs in a read transaction of the
    database in use when it is called

    ```
    @read_transaction
    async def get_a_thing(tx: Transaction):
        await tx.run(<QUERY>, <PARAMS>)
    ```
    """

    @functools.wraps(func)
    async def wrapper(*args: P.args, **kwargs: P.kwargs) -> T:
        return await current().run_read(func, *args, **kwargs)

    return wrapper


def write_transaction[T, **P](
    func: Callable[Concatenate[neo4j.AsyncManagedTransaction, P], Awaitable[T]],
) -> Callable[P, Awaitable[T]]:
    """Decorator: the function, given a transaction as its first argument, runs in a write transaction of the
    database in use when it is called (see `Database.run_write`)"""

    @functools.wraps(func)
    async def wrapper(*args: P.args, **kwargs: P.kwargs) -> T:
        return await current().run_write(func, *args, **kwargs)

    return wrapper


async def refuse_while_migrating(tx: neo4j.AsyncManagedTransaction) -> None:
    """Raise `PanglossReadOnlyError` if a migration is running (it holds a `PGMigrationLock`). Called
    in the transaction of a write, so a write that began after the lock was taken is refused;
    one that was already running when it was taken is waited for by the migration, which goes on only once it has
    ended (`migrations.record.wait_for_writes`)."""
    result = await tx.run("MATCH (l:PGMigrationLock) RETURN count(l) AS locked")
    row = await result.single()
    if row and row["locked"]:
        raise PanglossReadOnlyError(
            "The database is being migrated: it can be read, and not written to, until that is done "
            "(if no migration is running, `pangloss migrate --unlock`)"
        )


def dialect() -> Dialect:
    """The dialect of the database in use"""
    return current().dialect
