"""Memgraph's answers where the Cypher backends differ (`pangloss_cypher.dialect.Dialect`)"""

import functools
from collections.abc import Sequence
from typing import Any

import neo4j
from pangloss_models.autocomplete import search_words

from pangloss_cypher.dialect import WRITE_TAG, SearchTerm, carried, index_argument
from pangloss_cypher.folded_label import FOLDED_LABEL as FOLDED_LABEL, with_folded_label
from pangloss_cypher.search_query import Compiler, wrapper
from pangloss_cypher import Transaction
from pangloss_memgraph.databases.memgraph import temporal

# (The property of a node that the text index is on is its label folded, `FOLDED_LABEL`: kept by the kit,
# `pangloss_cypher.folded_label`, as on Neo4j)

# The text index (Tantivy) keeps no word of 40 bytes or more, so a longer word of a search finds nothing whatever
# follows its fortieth character: the pattern is cut there. (Uncut, a word of some 490 characters was refused by the
# index, "Compiled regex exceeds size limit", which reached the user as an internal error. Measured 2026-11-06: a word
# of 39 characters in a label is found, one of 40 is not.)
LONGEST_WORD = 40


class MemgraphDialect:
    name = "memgraph"

    def driver_options(self) -> dict[str, Any]:
        return {}

    def wrap_transaction(self, tx: Any) -> Any:
        # (a naive datetime before 1970 is sent as text and made in the query: Memgraph's decoder refuses it, `temporal`)
        return temporal.TemporalTransaction(tx)

    def is_timeout(self, error: Exception) -> bool:
        """(Memgraph reports it as a transient error, which the driver would try again, and the search would take as
        long again)"""
        return (
            isinstance(error, neo4j.exceptions.TransientError)
            and "timeout" in str(error).lower()
        )

    def is_conflict(self, error: Exception) -> bool:
        """(A transaction that follows an edge into a node another transaction made, and that was not there when it
        began, is told "Trying to access labels from a node that doesn't exist", with Memgraph's general code: a merge
        of entities reading the edges into the absorbed one while a document naming it is created, once in 40 such
        merges with 40 writers at once, 2026-12-17. It is a conflict, and the merge run again finds the document)"""
        return isinstance(
            error, neo4j.exceptions.ClientError
        ) and "from a node that doesn't exist" in str(error)

    def is_unique_violation(self, error: Exception) -> bool:
        return isinstance(error, neo4j.exceptions.ConstraintError) or (
            isinstance(error, neo4j.exceptions.ClientError)
            and "unique constraint" in str(error).lower()
        )

    async def running_writes(self, session: Any, database_name: str) -> dict[str, str]:
        """(Memgraph's `SHOW TRANSACTIONS` gives each transaction's `metadata`, and has no `YIELD`; one database)"""
        result = await session.run("SHOW TRANSACTIONS")
        found: dict[str, str] = {}
        async for row in result:
            name = (row.get("metadata") or {}).get(WRITE_TAG)
            if name is not None:
                found[str(row["transaction_id"])] = str(name)
        return found

    # (Memgraph's snapshot isolation makes the second of two writers that conflict run again; a check sees the
    # database as it was when the transaction began, so a conflict it finds is one)
    retry_on_check_conflict = False

    # (a write that races a merge is refused and run again, when it finds the entity merged: nothing is left behind)
    merge_second_pass_delay = 0.0

    async def before_replace(self, tx: Transaction, id: Any) -> None:
        pass

    def encode_properties(
        self, properties: dict[str, Any], *, node: bool = True
    ) -> dict[str, Any]:
        """A node with a label gets `label_folded`, which the text index is on (Memgraph's index does not fold accents)"""
        return with_folded_label(properties) if node else properties

    def has_meta(self, node: str) -> str:
        return f"{node}.meta IS NOT NULL"

    def meta_of(self, node: str) -> str:
        return f"{node}.meta"

    def entity_labels(self) -> str:
        return ":Entity"

    def tree_below(self, start: str, end: str) -> str:
        return f"{start}{self.down_tree('tree')}{end}"

    # --- reading ----------------------------------------------------------------------------------------------------

    def text_search(self, index: str, query: str, options: str | None = None) -> str:
        return f'text_search.regex_search("{index}", {query}{", " + options if options else ""})'

    def vector_search(
        self, index: str, k: str, vector: str, carry: Sequence[str] = ()
    ) -> str:
        # (the search still gives a node deleted since it was indexed, until the database collects it, and reading a
        # property or the labels of it fails the whole query; its id can be read, and matching it again by the id
        # drops it. notes/similarity-evaluation/README.md. The score is from `distance`, which is 1 - the cosine:
        # `similarity` is the size of the cosine, 1 for a vector pointing the opposite way too)
        return (
            f"CALL vector_search.search({index_argument(index)}, {k}, {vector}) "
            "YIELD node AS pg_hit, distance AS pg_distance "
            f"WITH {carried(carry)}id(pg_hit) AS pg_hit_id, 1 - pg_distance AS score "
            "MATCH (node) WHERE id(node) = pg_hit_id"
        )

    def vector_cosine(self, a: str, b: str) -> str:
        # (the cosine itself, -1 to 1: not the size of it, as the search's `similarity` is)
        return f"vector_search.cosine_similarity({a}, {b})"

    def search_patterns(self, search_terms: str | None) -> list[str]:
        """A regular expression for each word of the search. The words are cut as the index cuts a label (`search_words`),
        so no regular-expression character (`(`, `.`, `[`) gets into a pattern; nothing to search for is no pattern
        (`.*.*` would be every node of the index)"""
        return [term["pattern"] for term in self.search_terms(search_terms)]

    def search_terms(self, search_terms: str | None) -> list[SearchTerm]:
        # (each word once, in the order typed: the searches count the words found against the patterns asked for, so
        # "ka ka" asked twice would find nothing)
        cuts = (word[:LONGEST_WORD] for word in search_words(search_terms or ""))
        return [{"pattern": f".*{cut}.*", "word": cut} for cut in dict.fromkeys(cuts)]

    def autocomplete_start(self, search_terms: str) -> str:
        return " ".join(search_words(search_terms))

    def folded_label(self, node: str) -> str:
        return f"{node}.{FOLDED_LABEL}"

    def tie_break(self, node: str) -> str:
        return f"id({node})"

    def labels_from(self, node: str, labels: str) -> str:
        return f"{node}:{labels}"

    def facets_from(self, type: str, nodes: str) -> str:
        return f"collect({type}, {nodes})"

    def read_facets(self, facets: Any) -> dict[str, Any]:
        return facets

    def meta_property(self, node: str, key: str) -> str:
        return f"{node}.meta.{key}"

    def meta_entry(self, node: str, key: str) -> str:
        return f"{key}: {node}.meta.{key}"

    def down_tree(self, name: str) -> str:
        # (forward edges: a relation is stored as a forward edge and a reverse one marked `reverse: true`, which is not
        # followed)
        edge, to = f"{name}_edge", f"{name}_to"
        return f"-[*BFS ({edge}, {to} | NOT {to}:Entity AND NOT {to}:PGUrl AND NOT coalesce({edge}.reverse, false))]->"

    def up_reverse(
        self, name: str, *, minimum: int = 1, maximum: int | None = None
    ) -> str:
        # (breadth first, which finds the nearest; from no step at all, depth first)
        edge, to = f"{name}_edge", f"{name}_to"
        if minimum == 0:
            walk = f"* 0..{'' if maximum is None else maximum}"
        else:
            walk = f"*BFS{'' if maximum is None else f' ..{maximum}'}"
        return f"-[{walk} ({edge}, {to} | coalesce({edge}.reverse, false))]->"

    def through_wrappers(self, name: str, *, backwards: bool = False) -> str:
        edge, to = f"{name}_edge", f"{name}_to"
        # (forward edges only: by the reverse edge of a wrapper inside another, the path went back up, and so to what
        # is beside it in the outer one)
        walk = f"[* 0.. ({edge}, {to} | NOT coalesce({edge}.reverse, false) AND {wrapper(to)})]"
        return f"<-{walk}-" if backwards else f"-{walk}->"

    def from_wrappers(self, name: str) -> str:
        edge, to = f"{name}_edge", f"{name}_to"
        return f"-[* 0.. ({edge}, {to} | NOT coalesce({edge}.reverse, false) AND {wrapper(f'startNode({edge})')})]->"

    search_compiler = Compiler

    @functools.cached_property
    def migrations(self) -> Any:
        """(`migration_dialect`, which needs the modules that need this one: made when first asked for)"""
        from pangloss_memgraph.databases.memgraph.migration_dialect import (
            MemgraphMigrations,
        )

        return MemgraphMigrations()

    def query(self, name: str, default: str, **context: Any) -> str:
        return default
