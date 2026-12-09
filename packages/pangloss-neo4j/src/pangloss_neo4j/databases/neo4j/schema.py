"""Indexes and constraints, the Neo4j way (what Neo4j does with `CREATE INDEX ON :L(p)` and `... ASSERT ...`).

What was found out about Neo4j (see `implementation_docs/neo4j-implementation.md`), and is relied on here:

- indexes and constraints are *named*, and dropped by name, so the names are made from the label and the properties and are
  the same every time. What is already there is recognised by label and properties, not by name, so a database made by hand
  is not made again;
- a uniqueness constraint makes its own index. An index made first makes the constraint fail, and one made after is not
  made (so constraints are made first, and an index that a constraint gives is not asked for);
- nodes have a lookup index by label by default: a label index (`kind: "label"`) needs nothing;
- the text search is a full-text index (Lucene), which finds words (`search_pattern`);
- DDL cannot be in a transaction with data: each statement is run on a session of its own (`run_statement`).
"""

import re
from dataclasses import dataclass
from typing import Any

import neo4j
from pangloss_cypher.dialect import SearchTerm
from pangloss_models import fold

TEXT_INDEX_NAME = "label_text"

# Lower-cases and folds accents: "cafe" finds "Café". (Neo4j's text index folds nothing; it is a better default for a
# name search to find "Zürich" from "zurich", and to be a little looser than Neo4j's.)
FULLTEXT_ANALYZER = "standard-folding"

# How long a new index may take to be ready, in seconds
AWAIT_INDEXES_SECONDS = 300


def ident(name: str) -> str:
    """A name for a statement, quoted"""
    return "`" + name.replace("`", "``") + "`"


def name_part(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9_]", "_", text)


def index_name(label: str, properties: list[str] | tuple[str, ...]) -> str:
    return f"pg_idx_{name_part(label)}_{'_'.join(name_part(p) for p in properties)}"


def unique_name(label: str, properties: list[str] | tuple[str, ...]) -> str:
    return f"pg_unique_{name_part(label)}_{'_'.join(name_part(p) for p in properties)}"


@dataclass(frozen=True)
class ExistingIndex:
    name: str
    kind: str
    """`label+property`, `fulltext`, `text`, ... (the type of the index, lower case, `range` as `label+property`)"""
    label: str
    properties: tuple[str, ...]
    owned: bool
    """Made by a constraint (it goes when the constraint does)"""


@dataclass(frozen=True)
class ExistingConstraint:
    name: str
    kind: str
    label: str
    properties: tuple[str, ...]


async def run_statement(
    driver: neo4j.AsyncDriver, database_name: str, statement: str
) -> list[dict[str, Any]]:
    """Run a statement on its own: a change to indexes or constraints cannot be in a transaction with data"""
    async with driver.session(database=database_name) as session:
        result = await session.run(statement)  # type: ignore
        rows = await result.data()
        await result.consume()
        return rows


async def list_indexes(
    driver: neo4j.AsyncDriver, database_name: str
) -> list[ExistingIndex]:
    """The indexes of nodes that are not the lookup indexes every database has"""
    rows = await run_statement(
        driver,
        database_name,
        "SHOW INDEXES YIELD name, type, entityType, labelsOrTypes, properties, owningConstraint "
        "WHERE type <> 'LOOKUP' AND entityType = 'NODE' RETURN *",
    )
    found = []
    for row in rows:
        kind = row["type"].lower()
        found.append(
            ExistingIndex(
                name=row["name"],
                kind="label+property" if kind == "range" else kind,
                label=(row["labelsOrTypes"] or [""])[0],
                properties=tuple(row["properties"] or ()),
                owned=row["owningConstraint"] is not None,
            )
        )
    return found


async def list_constraints(
    driver: neo4j.AsyncDriver, database_name: str
) -> list[ExistingConstraint]:
    rows = await run_statement(
        driver,
        database_name,
        "SHOW CONSTRAINTS YIELD name, type, entityType, labelsOrTypes, properties "
        "WHERE entityType = 'NODE' RETURN *",
    )
    return [
        ExistingConstraint(
            name=row["name"],
            kind="unique" if "UNIQUENESS" in row["type"] else row["type"].lower(),
            label=(row["labelsOrTypes"] or [""])[0],
            properties=tuple(row["properties"] or ()),
        )
        for row in rows
    ]


def properties_clause(variable: str, properties: list[str]) -> str:
    return ", ".join(f"{variable}.{ident(p)}" for p in properties)


def create_index_statement(entry: dict[str, Any]) -> str | None:
    """The statement that makes an index of the snapshot (`{"kind": "label+property", "label": "L", "properties": [..]}`),
    or None if there is nothing to make (a label index: every database has one)"""
    label, properties = entry["label"], list(entry["properties"])
    if entry["kind"] == "label" or not properties:
        return None
    if entry["kind"] == "vector":
        return vector_index_statement(entry)
    if entry["kind"] == "text":
        name = entry.get("name") or TEXT_INDEX_NAME
        return (
            f"CREATE FULLTEXT INDEX {ident(name)} IF NOT EXISTS FOR (n:{ident(label)}) "
            f"ON EACH [{properties_clause('n', properties)}] "
            f"OPTIONS {{indexConfig: {{`fulltext.analyzer`: '{FULLTEXT_ANALYZER}'}}}}"
        )
    return (
        f"CREATE INDEX {ident(index_name(label, properties))} IF NOT EXISTS "
        f"FOR (n:{ident(label)}) ON ({properties_clause('n', properties)})"
    )


# How a metric of a vector index (`changes.VECTOR_METRICS`) is called by Neo4j
VECTOR_SIMILARITY = {"cos": "cosine"}


def vector_index_statement(entry: dict[str, Any]) -> str:
    """The statement that makes a vector index of the snapshot (`{"kind": "vector", "name", "label", "properties":
    [one], "dimension", "metric", "quantization"?}`, checked by `changes.check_index_entry`; Neo4j has no `capacity`).
    `"quantization": False` turns off Neo4j's quantized storage of the vectors, which is on by default (measured
    2026-11-21: with it on, the recall of a profile's index was 0.05 to 0.7 where it is 0.98 off;
    notes/similarity-evaluation/README.md). `IF NOT EXISTS` makes nothing if an index of that name, or of that label
    and property, is there, whatever its settings: what is there is read from `list_vector_indexes`"""
    similarity = VECTOR_SIMILARITY[entry["metric"]]
    quantization = (
        ", `vector.quantization.enabled`: false"
        if entry.get("quantization") is False
        else ""
    )
    return (
        f"CREATE VECTOR INDEX {ident(entry['name'])} IF NOT EXISTS FOR (n:{ident(entry['label'])}) "
        f"ON (n.{ident(entry['properties'][0])}) "
        f"OPTIONS {{indexConfig: {{`vector.dimensions`: {int(entry['dimension'])}, "
        f"`vector.similarity_function`: '{similarity}'{quantization}}}}}"
    )


@dataclass(frozen=True)
class ExistingVectorIndex:
    name: str
    label: str
    property: str
    dimension: int | None
    metric: str
    """As the snapshot calls it (`cos`), or Neo4j's name in lower case if it is not one of `VECTOR_SIMILARITY`"""
    quantized: bool | None = None
    """Whether Neo4j keeps its vectors quantized (`quantized_of`); None if its options say neither way"""

    def differs_from(self, entry: dict[str, Any]) -> str | None:
        """How it is not the index of `entry` (which has its name), as a sentence; None if it is that index. Its
        quantization is compared only when Neo4j says what it is: an entry without `"quantization"`, or with True,
        asks for Neo4j's default, which is on"""
        wanted_quantized = entry.get("quantization") is not False
        there = (
            self.label,
            self.property,
            self.dimension,
            self.metric,
            wanted_quantized if self.quantized is None else self.quantized,
        )
        wanted = (
            entry["label"],
            entry["properties"][0],
            entry["dimension"],
            entry["metric"],
            wanted_quantized,
        )
        if there == wanted:
            return None
        return (
            f"the database has a vector index {self.name} on :{self.label}({self.property}), dimension "
            f"{self.dimension}, metric {self.metric}{_quantized_text(there[4])}; the migration asks for one on "
            f":{wanted[0]}({wanted[1]}), dimension {wanted[2]}, metric {wanted[3]}{_quantized_text(wanted[4])}"
        )


def _quantized_text(quantized: bool) -> str:
    return ", quantized" if quantized else ", not quantized"


def quantized_of(config: dict[str, Any]) -> bool | None:
    """Whether a vector index's `indexConfig` (of `SHOW INDEXES`) says its vectors are quantized: Neo4j 2026.10 lists
    `vector.quantization.type`, `'NONE'` when off (`conformance/test_vector_index_live.py`), and the index is made
    with `vector.quantization.enabled`, which an earlier version may list; None if it says neither (not compared)"""
    kind = config.get("vector.quantization.type")
    if kind is not None:
        return str(kind).upper() != "NONE"
    enabled = config.get("vector.quantization.enabled")
    if isinstance(enabled, bool):
        return enabled
    if isinstance(enabled, str) and enabled.lower() in ("true", "false"):
        return enabled.lower() == "true"
    return None


async def list_vector_indexes(
    driver: neo4j.AsyncDriver, database_name: str
) -> list[ExistingVectorIndex]:
    rows = await run_statement(
        driver,
        database_name,
        "SHOW INDEXES YIELD name, type, labelsOrTypes, properties, options WHERE type = 'VECTOR' RETURN *",
    )
    metrics = {
        neo4j_name.lower(): name for name, neo4j_name in VECTOR_SIMILARITY.items()
    }
    found = []
    for row in rows:
        config = (row["options"] or {}).get("indexConfig") or {}
        similarity = str(config.get("vector.similarity_function", "")).lower()
        found.append(
            ExistingVectorIndex(
                name=row["name"],
                label=(row["labelsOrTypes"] or [""])[0],
                property=(row["properties"] or [""])[0],
                dimension=config.get("vector.dimensions"),
                metric=metrics.get(similarity, similarity),
                quantized=quantized_of(config),
            )
        )
    return found


def create_constraint_statement(entry: dict[str, Any]) -> str:
    """The statement that makes a uniqueness constraint of the snapshot"""
    label, properties = entry["label"], list(entry["properties"])
    subject = (
        properties_clause("n", properties)
        if len(properties) == 1
        else f"({properties_clause('n', properties)})"
    )
    return (
        f"CREATE CONSTRAINT {ident(unique_name(label, properties))} IF NOT EXISTS "
        f"FOR (n:{ident(label)}) REQUIRE {subject} IS UNIQUE"
    )


async def await_indexes(driver: neo4j.AsyncDriver, database_name: str) -> None:
    """Wait for the indexes just made to be ready (making one is asynchronous: a query before that fails or is slow)"""
    await run_statement(
        driver, database_name, f"CALL db.awaitIndexes({AWAIT_INDEXES_SECONDS})"
    )


def has_index(
    existing: list[ExistingIndex], entry: dict[str, Any]
) -> ExistingIndex | None:
    """The index that is the entry, if there is one: by kind, label and properties, whatever it is called"""
    if entry["kind"] == "text":
        # (by its properties too: a label can have more than one, `label_text` and `search_text`)
        return next(
            (
                i
                for i in existing
                if i.kind == "fulltext"
                and i.label == entry["label"]
                and i.properties == tuple(entry["properties"])
            ),
            None,
        )
    return next(
        (
            i
            for i in existing
            if i.kind == "label+property"
            and i.label == entry["label"]
            and i.properties == tuple(entry["properties"])
        ),
        None,
    )


def has_constraint(
    existing: list[ExistingConstraint], entry: dict[str, Any]
) -> ExistingConstraint | None:
    return next(
        (
            c
            for c in existing
            if c.kind == "unique"
            and c.label == entry["label"]
            and c.properties == tuple(entry["properties"])
        ),
        None,
    )


# --- searching the full-text index ------------------------------------------------------------------------------------


# The index keeps no word longer than 255 characters whole (Lucene's analyzer cuts it there), so a longer word of a
# search finds nothing whatever follows: the pattern is cut one character past that. (Uncut, a word of 500 characters
# was refused by Lucene, "TooComplexToDeterminizeException", which reached the user as an internal error.)
LONGEST_WORD = 256


def search_patterns(search_terms: str | None) -> list[str]:
    """A pattern for each word of a search: `*word*`, folded. The text is cut where the index cuts a label into words (at
    anything that is not a letter, a digit or an underscore), so what Lucene reads as syntax (`( ) - * ? :` ...) never
    reaches the query, and `max-planck` is the words `max` and `planck`. Nothing to search for gives no pattern."""
    return [term["pattern"] for term in search_terms_of(search_terms)]


def search_terms_of(search_terms: str | None) -> list[SearchTerm]:
    """Each word of a search as `search_patterns` asks for it, with the word in the pattern (`Dialect.search_terms`)"""
    words = re.split(r"[^\w]+", fold(search_terms or ""))
    # (each word once, in the order typed: the searches count the words found against the patterns asked for, so
    # "ka ka" asked twice would find nothing)
    cuts = (word[:LONGEST_WORD] for word in words if word)
    return [{"pattern": f"*{cut}*", "word": cut} for cut in dict.fromkeys(cuts)]
