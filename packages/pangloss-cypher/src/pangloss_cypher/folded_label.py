"""The folded label of a node (`label_folded`: its label, `pangloss_models.text.fold`), which both backends keep beside
every `label`: Memgraph's text index is on it (its index does not fold accents), and both order a list by the labels
with it (`Dialect.folded_label`), so that "élan" comes between "eagle" and "ember".

Everything written through the models gets one (the dialect's `encode_properties`, `with_folded_label`); a migration
writes it again where a change set labels in Cypher (`MigrationDialect.rederive`, `rederive` here), a change by hand
(`RunCypher`) too. What was written before there was one is brought up to date by `refold`, in a migration by
`refold_in_migration` (Memgraph's shipped migration 0006, Neo4j's 0010)."""

from typing import Any

from pangloss_models import fold

from pangloss_cypher.transactions import Database
from pangloss_cypher.transaction import Transaction

FOLDED_LABEL = "label_folded"

# What a batch of `refold` and `rederive` reads and writes at a time
BATCH_SIZE = 10_000


def with_folded_label(properties: dict[str, Any]) -> dict[str, Any]:
    """The properties of a node, with `label_folded` beside its `label`. (A `label` of null gives a null `label_folded`,
    so that `SET n += ...` takes away the old one with the label)"""
    if "label" not in properties:
        return properties
    label = properties["label"]
    return {**properties, FOLDED_LABEL: fold(label) if isinstance(label, str) else None}


# (a batch of nodes with a label, in the order of their ids, after the last one done)
_READ = """
MATCH (n:PGIndexableNode)
WHERE n.id > $after AND n.label IS NOT NULL
RETURN n.id AS id, n.label AS label
ORDER BY n.id
LIMIT $size
"""

_WRITE = f"""
UNWIND $rows AS row
MATCH (n:PGIndexableNode {{id: row.id}})
SET n.{FOLDED_LABEL} = row.folded
"""


async def _refold_batch(tx: Any, after: str, size: int) -> tuple[str | None, int]:
    """Fold the labels of a batch; gives the last id done (None when there were none) and how many were changed"""
    result = await tx.run(_READ, after=after, size=size)
    rows = [
        {"id": record["id"], "folded": fold(record["label"])}
        async for record in result
        if isinstance(record["label"], str)
    ]
    if not rows:
        return None, 0
    await (await tx.run(_WRITE, rows=rows)).consume()
    return rows[-1]["id"], len(rows)


async def refold(database: Database, batch_size: int = BATCH_SIZE) -> int:
    """Write the folded label of every node that has a label, `batch_size` nodes to a transaction. Gives how many"""
    after, total = "", 0
    while True:

        @database.write_transaction
        async def batch(tx: Any, after: str = after) -> tuple[str | None, int]:
            return await _refold_batch(tx, after, batch_size)

        last, done = await batch()
        if last is None:
            return total
        after, total = last, total + done


async def refold_in_migration(tx: Any, state: Any) -> None:
    """The same, in the transaction of a migration (`RunPython`)"""
    after: str | None = ""
    while after is not None:
        after, _ = await _refold_batch(tx, after, BATCH_SIZE)


async def rederive(
    tx: Transaction, labels: list[str] | None, node_id: str, ident: Any
) -> None:
    """The folded labels that are not the label folded are written again, for the nodes with one of `labels` (with
    None, every node), by the database's own ids of the nodes (`node_id`, the function that gives one: `id`,
    `elementId`), a batch at a time. (All are read, and only what differs is written: a write of a text-indexed
    property is what costs.) `ident` quotes a label"""
    matches = (
        ["MATCH (n)"]
        if labels is None
        else [f"MATCH (n:{ident(label)})" for label in labels]
    )
    changed: dict[Any, str | None] = {}
    for match in matches:
        query = f"""
            {match} WHERE n.label IS NOT NULL OR n.{FOLDED_LABEL} IS NOT NULL
            RETURN {node_id}(n) AS node, n.label AS label, n.{FOLDED_LABEL} AS folded
            """
        result = await tx.run(query)  # ty: ignore[invalid-argument-type]
        async for row in result:
            label = row["label"]
            folded = fold(label) if isinstance(label, str) else None
            if folded != row["folded"]:
                changed[row["node"]] = folded
    rows = [{"node": node, "folded": folded} for node, folded in changed.items()]
    for start in range(0, len(rows), BATCH_SIZE):
        await (
            await tx.run(
                f"""
                UNWIND $rows AS row
                MATCH (n) WHERE {node_id}(n) = row.node
                SET n.{FOLDED_LABEL} = row.folded
                """,  # ty: ignore[invalid-argument-type]
                rows=rows[start : start + BATCH_SIZE],
            )
        ).consume()
