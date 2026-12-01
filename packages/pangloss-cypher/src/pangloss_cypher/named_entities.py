"""The entities a stored statement names, and the statements that name an entity, read alike by the add-ons that need
them (`pangloss-compare`'s reading and pairs, `pangloss-library`'s guard of feasibility): moved here from
`pangloss_compare.reading` and `pangloss_compare.pairs` so that a package that does not depend on comparison can use
them.

- **Real entities only**: no stand-in (a stand-in document is no entity, and no wrapper that is a stand-in,
  `MatchesCriteria`, is on the way: `stand_in_classes`, `not_stand_in`), no relation the server computes
  (`fragments.reference`), nothing below a guess no person has confirmed (`hooks.unconfirmed_classes()`,
  `unconfirmed`), no deleted entity.
- **Through wrappers** (a semantic space, a conjunction, a reified relation) only by the fields in which a wrapper
  holds what it is made for (`held_fields`, `HELD_ALL_THE_WAY`), so a wrapper's own relation (`InRole.at`) is not on
  the way.
- **Merged entities**: an entity merged into another counts as the one kept (`survivors`, the chain followed by
  `pangloss_cypher.validate_write.survivors_of`); the ids merged into an entity, to find what names those
  (`absorbed_into`)."""

from collections.abc import Iterable, Mapping, Sequence
from typing import Any


def held_fields() -> list[str]:
    """The names of the fields in which a wrapper (a semantic space, a conjunction, a reified relation) holds what it
    is made for, of every wrapper class of the models (`pangloss_models.search.held_field_names`)"""
    from pangloss_models import ModelRegistry
    from pangloss_models.search import WRAPPER_LABELS, held_field_names

    names: set[str] = set()
    for model in ModelRegistry.all_models().values():
        if (
            isinstance(model, type)
            and getattr(model, "__metatype__", None) in WRAPPER_LABELS
        ):
            names |= held_field_names(model)
    return sorted(names)


def stand_in_classes() -> list[str]:
    """The names of the classes given in the place of an entity (`hooks.stand_ins`): never an entity, nor on the way
    to one"""
    from pangloss_models import hooks

    return sorted({stand_in.document for stand_in in hooks.stand_ins})


def is_wrapper(node: str) -> str:
    """A condition: the node is a wrapper. (Not an `OR` of labels, which after an `UNWIND` loses rows on Memgraph:
    `implementation_docs/memgraph.md`)"""
    from pangloss_models.search import WRAPPER_LABELS

    labels = ", ".join(f"'{label}'" for label in WRAPPER_LABELS)
    return f"any(label IN labels({node}) WHERE label IN [{labels}])"


def not_stand_in(node: str) -> str:
    """A condition: the node is of no class of `$stand_ins` (`stand_in_classes`)"""
    return f"NOT any(label IN labels({node}) WHERE label IN $stand_ins)"


def unconfirmed(node: str, names: Sequence[str], dialect: Any) -> str:
    """A condition (with its `AND`, or nothing with no `names`): the node `node`, which has the edge to an entity, is
    not of a class of `names` (`hooks.unconfirmed_classes()`), nor below one through the wrappers that hold it. A head
    is below nothing. The rule of `pangloss_reconcile.reasons.unconfirmed`, written again here: that package is not
    one this depends on"""
    from pangloss_cypher import fragments

    if not names:
        return ""
    held = f"{node}_held"
    for name in names:
        fragments.label(name)  # (refused if it cannot be the name of a class)
    labels = ", ".join(f"'{name}'" for name in names)
    return (
        f" AND ({node}.head_node_id IS NULL OR NOT EXISTS {{ MATCH ({node})"
        f"{dialect.through_wrappers(f'{node}_up', backwards=True)}({held}) "
        f"WHERE any(label IN labels({held}) WHERE label IN [{labels}]) }})"
    )


# (of a walk through wrappers named `held`: every hop is by a field a wrapper holds its contents in, so a wrapper's
# own relation is not on the way where it too leads to a wrapper)
HELD_ALL_THE_WAY = "all(hop IN relationships(held) WHERE type(hop) IN $held)"


def entities_query(
    fragments: Any, dialect: Any, names: Sequence[str], *, via: bool = False
) -> str:
    """The entities in fields of nodes: for each row of `$rows` (`{id, edges}`), the entity at the end of each of
    its edges of those names, directly or through wrappers by the fields of `$held`, each `{id, edge, entity, into}`
    (`into`: the entity it is merged into, or null). Real entities only (the module's docstring). `names`: the
    classes of a guess not confirmed (`unconfirmed`). `via`: each row also has `via` and `via_type`, the wrapper the
    edge leads to (null where the entity is at the end of the edge itself)"""
    direct = ", null AS via, null AS via_type" if via else ""
    through = ", x.id AS via, x.type AS via_type" if via else ""
    return f"""
        UNWIND $rows AS r
        WITH r, r.id AS sid
        MATCH (s:PGIndexableNode {{id: sid}})
        MATCH (s)-[e]->(v)
        WHERE type(e) IN r.edges AND {fragments.forward("e")}{fragments.reference("e")}
        WITH sid, s, e, v
        WHERE v:Entity AND {fragments.not_deleted("v")}{unconfirmed("s", names, dialect)}
        RETURN sid AS id, type(e) AS edge, v.id AS entity, v.merged_into AS into{direct}
        UNION
        UNWIND $rows AS r
        WITH r, r.id AS sid
        MATCH (s:PGIndexableNode {{id: sid}})
        MATCH (s)-[e]->(x)
        WHERE type(e) IN r.edges AND {fragments.forward("e")}
        WITH sid, s, e, x
        WHERE {is_wrapper("x")} AND {not_stand_in("x")}
        MATCH held = (x){dialect.through_wrappers("w")}(y)
        WHERE {HELD_ALL_THE_WAY}
        MATCH (y)-[e3]->(v)
        WHERE type(e3) IN $held AND {fragments.forward("e3")}{fragments.reference("e3")}
        WITH sid, e, x, y, v
        WHERE v:Entity AND {fragments.not_deleted("v")} AND {not_stand_in("y")}{unconfirmed("y", names, dialect)}
        RETURN sid AS id, type(e) AS edge, v.id AS entity, v.merged_into AS into{through}
    """


async def survivors(tx: Any, found: Iterable[tuple[str, str | None]]) -> dict[str, str]:
    """Of entities found (`(id, merged_into)`), the one each counts as: itself, or the survivor at the end of its
    chain of merges"""
    from pangloss_cypher.validate_write import survivors_of

    found = list(found)
    merged = sorted({id for id, into in found if into is not None})
    kept = await survivors_of(tx, merged) if merged else {}
    return {id: kept.get(id, id) for id, _ in found}


async def entities_of(
    tx: Any, rows: Mapping[str, Iterable[str]], query: str, **params: Any
) -> dict[str, dict[str, set[str]]]:
    """For each node id of `rows` (its edges to follow), the entities (as the ones kept) by edge"""
    asked = [{"id": id, "edges": sorted(set(edges))} for id, edges in rows.items()]
    asked = [row for row in asked if row["edges"]]
    if not asked:
        return {}
    result = await tx.run(query, rows=asked, **params)
    found = [
        (str(r["id"]), str(r["edge"]), str(r["entity"]), r["into"])
        async for r in result
    ]
    kept = await survivors(tx, [(entity, into) for _, _, entity, into in found])
    by_node: dict[str, dict[str, set[str]]] = {}
    for node, edge, entity, _ in found:
        by_node.setdefault(node, {}).setdefault(edge, set()).add(kept[entity])
    return by_node


# The ids merged into these ids, a level of the chains at a time (`merged_into` set on the one absorbed; the record of
# the merge has the indexed `survivor`)
ABSORBED_QUERY = """
    UNWIND $ids AS kid
    MATCH (m:PGMerge {survivor: kid})
    WITH kid, m.absorbed AS aid
    MATCH (b:PGIndexableNode {id: aid})
    WHERE b.merged_into = kid
    RETURN DISTINCT kid, aid
"""

# (as `pangloss_cypher.validate_write.MERGE_CHAIN_LIMIT`)
CHAIN_LIMIT = 10


async def absorbed_into(tx: Any, ids: Iterable[str]) -> dict[str, set[str]]:
    """For each id, the ids of the entities merged into it, at any depth of the chains of merges (none: an empty
    set)"""
    found: dict[str, set[str]] = {id: set() for id in ids}
    asked = {id: id for id in found}
    for _ in range(CHAIN_LIMIT):
        if not asked:
            break
        result = await tx.run(ABSORBED_QUERY, ids=sorted(asked))
        step = [(str(r["kid"]), str(r["aid"])) async for r in result]
        nxt: dict[str, str] = {}
        for into, absorbed in step:
            root = asked[into]
            if absorbed not in found[root] and absorbed != root:
                found[root].add(absorbed)
                nxt[absorbed] = root
        asked = nxt
    return found
