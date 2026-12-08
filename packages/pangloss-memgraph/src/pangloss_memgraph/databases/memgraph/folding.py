"""The folded labels that Memgraph's text index is on (`label_folded`: see `pangloss_models.text`). The work is the
kit's (`pangloss_cypher.folded_label`), which Neo4j shares; this module keeps the names Memgraph's shipped migration 0006
and `pangloss memgraph refold` (deprecated) use."""

from pangloss_cypher import Database
from pangloss_cypher import folded_label as folding
from pangloss_cypher.folded_label import BATCH_SIZE, refold_in_migration

from pangloss_memgraph.databases.memgraph.database import current

__all__ = ["BATCH_SIZE", "refold", "refold_in_migration"]


async def refold(database: Database | None = None, batch_size: int = BATCH_SIZE) -> int:
    """Write the folded label of every node that has a label (`pangloss_cypher.folded_label.refold`) of the default database,
    unless given one. Gives how many"""
    return await folding.refold(database or current(), batch_size)
