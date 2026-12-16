"""A person's judgement of a statement, as the graph parts weigh it (implementation_docs/spaces-and-comparison-plan.md,
step 8.4; implementation_docs/fastrp.md, "Weighted joins: a person's judgement").

An `Expectation` of `pangloss-library` judges how expected a denied statement's positive was, or how likely what is
prescribed was carried out, in five steps. The newest one of a statement, as the graph sees it (`VECTORS_GRAPH_SEES`),
is its judgement (`pangloss_library.absences.judgements`, which `pangloss-compare` reads a denial's liveness with too):

- `judgeable()`: the classes of statement some class of expectation may cite. Only nodes of those are looked up; none
  (the library not installed, or no class of expectation) and nothing is read, the parts are as they were.
- `steps_of(tx, ids, sees)`: the step of each of these statements a person has judged, by id: one query for a chunk
  of a refresh's reads (`cypher_reader`), not one for each node; of every statement at once for a rebuild
  (`ids=None`, found from the expectations by their label).
- `paths_of(tx, ids)`: the stored paths of the judged, for the graph part (which reads no path otherwise).
- **Judgements only, not proposals.** What the library's proposers would give (the guard of feasibility, the rules of
  expectation) is worked out when a statement is shown and stored only when a person confirms it; asking them of every
  statement at a rebuild would be a query or more for each. A statement no one has judged weighs as it did.
- **Kept current** (`mark_judged`, `hooks.in_write`): a create, update, delete or undelete of a head that is an
  expectation marks, for the vectors' worker (kind `vectors`), the heads of the statements it cites now and of those it
  cited when last written (kept on a node of its own, `PGJudgedStatements`, since an update replaces its citations), so
  that both parts refresh them as if they had been written; a change of its review status, or of whether it is
  published, marks them too (`mark_judged_on_status`, `hooks.status_changed`). An overlay (a document not saved) has
  no judgements.

This package does not depend on `pangloss-library`: it is imported only where `settings.library_installed()`."""

from collections.abc import Iterable, Sequence
from typing import Any

# (what is kept of an expectation's last write: the heads of the statements it cited)
RECORD = "PGJudgedStatements"


def judgeable() -> frozenset[str]:
    """The classes of statement (by name) whose nodes a judgement is looked up for: those some class of expectation
    may cite. None where `pangloss-library` is not installed"""
    from pangloss_fastrp.settings import library_installed

    if not library_installed():
        return frozenset()
    from pangloss_library.absences import statement_classes

    return frozenset(statement_classes())


async def steps_of(tx: Any, ids: Iterable[str] | None, sees: str) -> dict[str, str]:
    """In an open transaction: the step of the newest judgement of each of these statements (None: of every statement
    judged, found from the expectations, for a rebuild), by id, as the graph sees (`sees`: `VECTORS_GRAPH_SEES`; an
    unpublished expectation counts only with `"logged_in"`)"""
    wanted = None if ids is None else sorted({str(i) for i in ids})
    if wanted is not None and not wanted:
        return {}
    from pangloss_library.absences import judgements

    found = await judgements(tx, wanted, see_unpublished=sees == "logged_in")
    return {id: judged.how_expected for id, judged in found.items()}


def paths_query(path: str) -> str:
    """The stored path of each node of `$ids` (`path`: its expression, `Dialect.meta_property`)"""
    return f"""
UNWIND $ids AS id
MATCH (n:PGIndexableNode {{id: id}})
RETURN n.id AS id, {path} AS path
"""


async def paths_of(tx: Any, ids: Sequence[str]) -> dict[str, Any]:
    """In an open transaction: the stored path of each of these nodes, by id (a list, or JSON text on Neo4j)"""
    if not ids:
        return {}
    from pangloss_fastrp.cypher_reader import path_expression

    result = await tx.run(paths_query(path_expression()), ids=sorted(set(ids)))
    return {str(row["id"]): row["path"] async for row in result}


# ---------------------------------------------------------------------------
# Kept current: a write of an expectation marks what it judges
# ---------------------------------------------------------------------------


def cited_query() -> str:
    """The heads of the statements the expectation `$id` (a head) cites in its `statement`, as they are now"""
    from pangloss_core import backend
    from pangloss_library.expectations import BASE, STATEMENT

    fragments = backend.current().fragments
    return f"""
MATCH (x:PGIndexableNode {{id: $id}})
WHERE x:{BASE}
MATCH (x)-[e:{fragments.field_edge(STATEMENT)}]->(c:PGCitation)
WHERE {fragments.forward("e")}
MATCH (s:PGIndexableNode {{id: c.target_id}})
RETURN DISTINCT coalesce(s.head_node_id, s.id) AS head
"""


RECORD_QUERY = f"""
OPTIONAL MATCH (r:{RECORD} {{expectation: $id}})
RETURN coalesce(r.heads, []) AS heads
"""

KEEP_QUERY = f"""
MERGE (r:{RECORD} {{expectation: $id}})
SET r.heads = $heads
"""


def is_expectation(model: type) -> bool:
    from pangloss_fastrp.settings import library_installed

    if not library_installed():
        return False
    from pangloss_library.expectations import is_expectation_class

    return isinstance(model, type) and is_expectation_class(model)


async def mark_judged(tx: Any, op: str, model: type, id: Any) -> None:
    """(`hooks.in_write`) a write of a head that is an expectation (created, updated, deleted, undeleted) marks for the
    vectors' worker the heads of the statements it cites now and those it cited when last written, so that both graph
    parts refresh them: their weight may have changed. Nothing unless the library is installed, the head is of a class
    of expectation and its writes are marked for the worker (`pangloss_vectors` installed)"""
    from pangloss_models import hooks
    from pangloss_vectors import KIND

    if not is_expectation(model) or KIND not in hooks.pending_kinds(model):
        return
    from pangloss_cypher import pending

    now = sorted(
        {str(row["head"]) async for row in await tx.run(cited_query(), id=str(id))}
    )
    record = await (await tx.run(RECORD_QUERY, id=str(id))).single()
    before = [str(head) for head in (record["heads"] if record is not None else [])]
    heads = sorted(set(now) | set(before))
    if heads:
        await pending.mark(tx, KIND, heads)
    if now != sorted(before):
        await (await tx.run(KEEP_QUERY, id=str(id), heads=now)).consume()


async def mark_judged_on_status(tx: Any, model: type, id: Any) -> None:
    """(`hooks.status_changed`) a change of an expectation's review status, or of whether it is published, marks what
    it judges as a write of it does: where the graph sees only what is published, a judgement published (or taken
    back) weighs from then on. Its citations are as when last written, so its record is left as it is"""
    await mark_judged(tx, "status", model, id)


def install() -> None:
    """(`pangloss_fastrp._install`)"""
    from pangloss_models import hooks

    if mark_judged not in hooks.in_write:
        hooks.in_write.append(mark_judged)
    if mark_judged_on_status not in hooks.status_changed:
        hooks.status_changed.append(mark_judged_on_status)
