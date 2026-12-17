"""Neo4j's answers where the Cypher backends differ (`pangloss_cypher.dialect.Dialect`)"""

import functools
from collections.abc import Sequence
from typing import Any
from uuid import UUID

import neo4j
from neo4j.exceptions import ConstraintError

from pangloss_cypher.dialect import WRITE_TAG, SearchTerm, carried, index_argument
from pangloss_cypher.folded_label import FOLDED_LABEL, with_folded_label
from pangloss_models.autocomplete import search_words
from pangloss_cypher.search_query import wrapper
from pangloss_cypher import Transaction
from pangloss_neo4j.databases.neo4j.properties import (
    quote,
    ALWAYS_JSON,
    decode,
    flatten,
    json_name,
    meta_map,
    prop,
)
from pangloss_neo4j.databases.neo4j.queries import QUERIES
from pangloss_neo4j.databases.neo4j.schema import search_patterns, search_terms_of
from pangloss_neo4j.databases.neo4j.search import Neo4jCompiler, through
from pangloss_neo4j.databases.neo4j.traversal import below, hops, up


class DecodedResult:
    """The result of a query, with the maps that Neo4j keeps flat nested again (`properties.decode`), so that what reads a
    result sees what a Neo4j backend gives. It has the methods of a result that this package uses; anything else is the
    result's."""

    def __init__(self, result: neo4j.AsyncResult) -> None:
        self._result = result

    def _record(self, record: neo4j.Record | None) -> neo4j.Record | None:
        return None if record is None else self._decoded(record)

    def _decoded(self, record: neo4j.Record) -> neo4j.Record:
        return neo4j.Record(
            zip(record.keys(), (decode(v) for v in record.values()), strict=True)
        )

    async def single(self, strict: bool = False) -> neo4j.Record | None:
        return self._record(await self._result.single(strict=strict))  # type: ignore[arg-type]

    async def peek(self) -> neo4j.Record | None:
        return self._record(await self._result.peek())

    async def fetch(self, n: int) -> list[neo4j.Record]:
        return [self._decoded(r) for r in await self._result.fetch(n)]

    async def data(self, *keys: Any) -> list[dict[str, Any]]:
        return [decode(row) for row in await self._result.data(*keys)]

    async def value(self, key: Any = 0, default: Any = None) -> list[Any]:
        return [decode(v) for v in await self._result.value(key, default)]

    async def values(self, *keys: Any) -> list[list[Any]]:
        return [decode(v) for v in await self._result.values(*keys)]

    def __aiter__(self):
        return self._records()

    async def _records(self):
        async for record in self._result:
            yield self._decoded(record)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._result, name)


class DecodingTransaction:
    """A transaction whose results are `DecodedResult`s"""

    def __init__(self, tx: Any) -> None:
        self._tx = tx

    async def run(
        self, query: Any, parameters: Any = None, **kwargs: Any
    ) -> DecodedResult:
        return DecodedResult(await self._tx.run(query, parameters, **kwargs))

    def __getattr__(self, name: str) -> Any:
        return getattr(self._tx, name)


async def lock_node(tx: Transaction, id: UUID) -> None:
    """Take the write lock of a node, held until the transaction ends: another transaction that writes to it waits (writing
    a property takes the lock, and it is set and removed again so that nothing is left)"""
    result = await tx.run(
        "MATCH (n:PGIndexableNode {id: $id}) SET n.pg_lock = true REMOVE n.pg_lock RETURN count(n) AS locked",
        id=str(id),
    )
    await result.consume()


class Neo4jDialect:
    name = "neo4j"

    def driver_options(self) -> dict[str, Any]:
        # (Neo4j reports each use of a deprecated feature with every query that has it. And, until some data has it,
        # each label, relationship type and property a query names that the database has not seen yet
        # ("unrecognized": `review_status`, `head_node_type`), with the whole query: on a new database, a page of
        # log for each read. The names are the models', which the database learns as documents are written)
        return {
            "notifications_disabled_classifications": [
                neo4j.NotificationDisabledClassification.DEPRECATION,
                neo4j.NotificationDisabledClassification.UNRECOGNIZED,
            ]
        }

    def wrap_transaction(self, tx: Any) -> Any:
        return DecodingTransaction(tx)

    def is_timeout(self, error: Exception) -> bool:
        """(Neo4j reports it as a client error with a `TransactionTimedOut` code)"""
        return "timedout" in (getattr(error, "code", "") or "").lower() or (
            "timeout" in str(error).lower() or "timed out" in str(error).lower()
        )

    def is_conflict(self, error: Exception) -> bool:
        """(Neo4j reports a conflict as a transient error, a deadlock, which the driver tries again)"""
        return False

    def is_unique_violation(self, error: Exception) -> bool:
        # (Memgraph says "unique constraint"; Neo4j raises a `ConstraintError`, "already exists with label")
        return isinstance(error, ConstraintError) or (
            isinstance(error, neo4j.exceptions.ClientError)
            and "unique constraint" in str(error).lower()
        )

    async def running_writes(self, session: Any, database_name: str) -> dict[str, str]:
        """(Neo4j's `SHOW TRANSACTIONS` gives `metaData` only when it is yielded, and lists the transactions of every
        database the user may see: those of this one are kept)"""
        result = await session.run(
            "SHOW TRANSACTIONS YIELD transactionId, metaData, database WHERE database = $database "
            "RETURN transactionId, metaData",
            database=database_name,
        )
        found: dict[str, str] = {}
        async for row in result:
            name = (row["metaData"] or {}).get(WRITE_TAG)
            if name is not None:
                found[str(row["transactionId"])] = str(name)
        return found

    # (Neo4j reads what is committed: a check of the write, made after another write committed, sees what that made,
    # where Memgraph's would have seen the database as it was when this one began, and met the other write only when
    # this one committed. So a conflict found by a check may be a lost race too: run again, and it is found as what it
    # is.)
    retry_on_check_conflict = True

    # (a write that was open when a merge committed is not stopped, and may leave its reference on the absorbed
    # entity: the merge looks again after this long)
    merge_second_pass_delay = 5.0

    async def before_replace(self, tx: Transaction, id: Any) -> None:
        # (Neo4j reads what is committed, and does not make the second of two writers to the same node run again, as
        # Memgraph does: so an update takes the node's lock first, and reads the version after it has it)
        await lock_node(tx, id)

    def encode_properties(
        self, properties: dict[str, Any], *, node: bool = True
    ) -> dict[str, Any]:
        # (Neo4j cannot store a map as a property: `meta` and annotated values are flattened. Its full-text index folds
        # the label itself, and stays on `label`; a node's `label_folded` is what a list in the order of the labels is
        # ordered by, and what autocomplete puts first the labels that begin with what was typed by, as on Memgraph)
        return flatten(with_folded_label(properties) if node else properties)

    def has_meta(self, node: str) -> str:
        return f"{node}.`meta.created_by` IS NOT NULL"

    def meta_of(self, node: str) -> str:
        return meta_map(node)

    def entity_labels(self) -> str:
        return ":PGIndexableNode:Entity"

    def tree_below(self, start: str, end: str) -> str:
        return f"{start}{self.down_tree('tree')}{end}"

    # --- reading ----------------------------------------------------------------------------------------------------

    def text_search(self, index: str, query: str, options: str | None = None) -> str:
        return f'db.index.fulltext.queryNodes("{index}", {query}{", " + options if options else ""})'

    def vector_search(
        self, index: str, k: str, vector: str, carry: Sequence[str] = ()
    ) -> str:
        # (the `SEARCH` clause of Cypher 25, in place of `db.index.vector.queryNodes`, deprecated for it in 2026.10:
        # the same nodes and scores, by a `NodeVectorIndexSearch`. Its score is (1 + cosine) / 2; `k` is counted
        # before a node deleted is left out. Unlike the procedure, it gives a node deleted earlier in the same
        # transaction, which fails when read: such a node has no keys, and every vector node has one)
        name = index_argument(index).strip("'")
        return (
            f"MATCH (pg_vector_node) SEARCH pg_vector_node IN (VECTOR INDEX {name} FOR {vector} LIMIT {k}) "
            "SCORE AS pg_raw_score "
            f"WITH {carried(carry)}pg_vector_node AS node, 2 * pg_raw_score - 1 AS score "
            "WHERE NOT isEmpty(keys(node))"
        )

    def vector_cosine(self, a: str, b: str) -> str:
        # (as its index's score, (1 + cosine) / 2)
        return f"(2 * vector.similarity.cosine({a}, {b}) - 1)"

    def search_patterns(self, search_terms: str | None) -> list[str]:
        return search_patterns(search_terms)

    def search_terms(self, search_terms: str | None) -> list[SearchTerm]:
        return search_terms_of(search_terms)

    def autocomplete_start(self, search_terms: str) -> str:
        # (folded, as `label_folded` is: the same as Memgraph's)
        return " ".join(search_words(search_terms))

    def folded_label(self, node: str) -> str:
        return f"{node}.{FOLDED_LABEL}"

    def tie_break(self, node: str) -> str:
        return f"elementId({node})"

    def labels_from(self, node: str, labels: str) -> str:
        return f"{node}:$({labels})"

    def facets_from(self, type: str, nodes: str) -> str:
        # (Neo4j has no `collect(key, value)` for a map)
        return f"collect({{type: {type}, nodes: {nodes}}})"

    def read_facets(self, facets: Any) -> dict[str, Any]:
        if isinstance(facets, list):
            return {f["type"]: f["nodes"] for f in facets}
        return facets

    def meta_property(self, node: str, key: str) -> str:
        name = f"meta.{key}"
        return prop(node, json_name(name) if name in ALWAYS_JSON else name)

    def meta_entry(self, node: str, key: str) -> str:
        # (JSON text, under a name with the ending by which `decode` reads it as the list)
        return f"{quote(json_name(key))}: {prop(node, json_name(f'meta.{key}'))}"

    def down_tree(self, name: str) -> str:
        return f" {below(name)} "

    def up_reverse(
        self, name: str, *, minimum: int = 1, maximum: int | None = None
    ) -> str:
        return f" {up(name, minimum=minimum, maximum=maximum)} "

    def through_wrappers(self, name: str, *, backwards: bool = False) -> str:
        return f" {through(name, backwards)} "

    def from_wrappers(self, name: str) -> str:
        edge, start = f"{name}_edge", f"{name}_from"
        return f" {hops(name, f'NOT coalesce({edge}.reverse, false) AND {wrapper(start)}', minimum=0)} "

    search_compiler = Neo4jCompiler

    @functools.cached_property
    def migrations(self) -> Any:
        """(`migration_dialect`: made when first asked for)"""
        from pangloss_neo4j.databases.neo4j.migration_dialect import Neo4jMigrations

        return Neo4jMigrations()

    def query(self, name: str, default: str, **context: Any) -> str:
        own = QUERIES.get(name)
        return own(**context) if own else default
