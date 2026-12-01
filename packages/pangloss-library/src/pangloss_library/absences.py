"""Expectations seen from elsewhere than the statement's own page (implementation_docs/expectations.md, "Notable
absences, and denials worth recording"; the plan's step 8.5):

- **Notable absences of an entity** (`notable_absences`, `GET /api/absences/{id}`): the statements that are denied
  (their path denies them, or leans against them: what an `Expectation` takes as denied; not what is prescribed) and
  that name the entity (as the guard and the rules name a statement's entities, `pangloss_cypher.named_entities`; an
  entity merged into it counts as it), whose positive was likely or expected: by a person's judgement (the newest
  `Expectation` of it the reader may see) or, where no one has judged, by what the proposers give
  (`expectations.propose`). "He was expected, and was not there".
- **Denials worth recording?** (`impossible_denials`, `GET /api/impossible-denials/{id}`): the denied statements a
  document holds (itself, or in its contents) whose positive was impossible: judged so, or, with no judgement, so
  proposed (the guard of feasibility). A prompt for whoever reviews the document: it denies something that could not
  have happened anyway.

Both find the statements in one query, read the judgements of them in a second (one read transaction), and ask the
proposers only of those no one has judged, and of at most `MOST` statements (`notConsidered`: how many were left):
`judgements` and `steps`, which `pangloss-compare` reads a denial's liveness with too. What the reader may not see
is kept by its id, with no label, no path and nothing it names."""

import dataclasses
import datetime
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from pangloss_library.expectations import (
    BASE,
    STATEMENT,
    Asked,
    Proposal,
    Reference,
    Stored,
    propose,
    stored_nodes,
    stored_path,
)

MOST = 50
"""The most statements considered at once (judged, or asked of the proposers); the rest are counted"""

NOTABLE = ("likely", "expected")
"""The steps that make a denied statement a notable absence"""

IMPOSSIBLE = "impossible"


# ---------------------------------------------------------------------------
# What is denied, and which statements count (no database)
# ---------------------------------------------------------------------------


def denied(node: Stored) -> bool:
    """Whether the statement is denied as an expectation takes it (`expectations.what_it_says`), and not prescribed:
    its path denies it (`veridical -1`) or leans against it ("perhaps not")"""
    from pangloss_models import spaces

    signature = spaces.signature(node.path, head=node.type if not node.path else None)
    if signature.fit == spaces.PRESCRIBES:
        return False
    return signature.veridical == -1 or (
        signature.veridical == 0 and signature.lean == "against"
    )


def statement_classes() -> dict[str, type]:
    """The classes of documents (not abstract) whose statements some class of expectation may cite, by name"""
    from pangloss_library.expectations import classes_citing
    from pangloss_library.feasibility import document_classes

    return {name: model for name, model in document_classes() if classes_citing(model)}


def entity_edges(classes: Iterable[type]) -> list[str]:
    """The relation fields of these classes that reach an entity: the edges a statement names an entity by"""
    from pangloss_library.feasibility import entity_fields

    return sorted({field for model in classes for field in entity_fields(model)})


@dataclasses.dataclass(frozen=True)
class Judged:
    """The newest judgement of a statement the reader may see: the `Expectation`, its step and when it was made"""

    id: str
    type: str
    label: str | None
    how_expected: str
    created_when: datetime.datetime | None = None

    def as_json(self) -> dict[str, Any]:
        return {"id": self.id, "type": self.type, "label": self.label}


def newest(found: Iterable[Judged]) -> Judged | None:
    """The newest (as `expectations.newest_first`: one with no record of when is older than any; then by id, the
    greater)"""
    least = datetime.datetime.min.replace(tzinfo=datetime.UTC)
    found = list(found)
    if not found:
        return None
    return max(
        found,
        key=lambda x: (x.created_when is not None, x.created_when or least, x.id),
    )


def considered(
    ids: Sequence[str], judged: Mapping[str, Judged], most: int = MOST
) -> tuple[list[str], int]:
    """Which of the statements are considered (those judged first, for a judgement costs nothing more; then the rest,
    by id) and how many are left: at most `most`"""
    order = sorted(set(ids), key=lambda id: (id not in judged, id))
    return order[:most], max(0, len(order) - most)


# ---------------------------------------------------------------------------
# The queries
# ---------------------------------------------------------------------------


def naming_query(fragments: Any, dialect: Any, names: Sequence[str]) -> str:
    """The statements of the classes `$types` that name an entity of `$found` (each `{entity}`: the entity and those
    merged into it) by an edge of `$edges`, directly or through wrappers by the fields of `$held` (as the guard's
    `feasibility.ruling_query` finds them), not deleted: id, class, label, the stored path, and whether the reader
    sees it (`$see_unpublished`). `names`: the classes of a guess not confirmed (`named_entities.unconfirmed`)"""
    from pangloss_cypher.named_entities import (
        HELD_ALL_THE_WAY,
        is_wrapper,
        not_stand_in,
        unconfirmed,
    )

    head = fragments.head_of("t", "t_head")
    tail = f"""
        WITH t
        WHERE t.type IN $types
        {head.match}
        WITH t, {head.name}
        WHERE NOT ({fragments.deleted(str(head))} OR {fragments.deleted("t")})
        RETURN t.id AS id, t.type AS type, t.label AS label,
            {dialect.meta_property("t", "path")} AS path, {fragments.visible("t", head)} AS visible
    """
    return f"""
        UNWIND $found AS vid
        MATCH (v:PGIndexableNode {{id: vid}})<-[e]-(t)
        WHERE type(e) IN $edges AND {fragments.forward("e")}{fragments.reference("e")}{unconfirmed("t", names, dialect)}
        {tail}
        UNION
        UNWIND $found AS vid
        MATCH (v:PGIndexableNode {{id: vid}})<-[e3]-(y)
        WHERE type(e3) IN $held AND {fragments.forward("e3")}{fragments.reference("e3")}
            AND {is_wrapper("y")} AND {not_stand_in("y")}{unconfirmed("y", names, dialect)}
        MATCH held = (y){dialect.through_wrappers("w", backwards=True)}(x)
        WHERE {HELD_ALL_THE_WAY} AND {not_stand_in("x")}
        MATCH (x)<-[e2]-(t)
        WHERE type(e2) IN $edges AND {fragments.forward("e2")}
        {tail}
    """


def contents_query(fragments: Any, dialect: Any) -> str:
    """The document `$id` and the documents of its head `$head`, of the classes `$types`, not deleted: id, class,
    label, the stored path (the caller keeps those inside `$id`)"""
    tail = f"""
        WHERE n.type IN $types AND {fragments.not_deleted("n")}
        RETURN n.id AS id, n.type AS type, n.label AS label, {dialect.meta_property("n", "path")} AS path
    """
    return f"""
        MATCH (n:PGIndexableNode {{id: $id}})
        {tail}
        UNION
        MATCH (n:PGIndexableNode {{head_node_id: $head}})
        {tail}
    """


def judgements_query(fragments: Any, every: bool = False) -> str:
    """The expectations the reader may see whose `statement` cites one of `$ids`: of which, the expectation's id,
    class, label and step, and when it was made. `every`: of every statement any expectation cites, found from the
    expectations (by their label), not from `$ids` (`pangloss-fastrp`'s rebuild, which wants them all)"""
    head = fragments.head_of("x", "x_head")
    found = (
        f"""
        MATCH (x:{BASE})-[e:{fragments.field_edge(STATEMENT)}]->(c:PGCitation)
        WHERE {fragments.forward("e")}
        WITH c.target_id AS sid, x
        """
        if every
        else f"""
        UNWIND $ids AS sid
        MATCH (c:PGCitation {{target_id: sid}})
        WITH sid, c
        MATCH (c)<-[e:{fragments.field_edge(STATEMENT)}]-(x)
        WHERE {fragments.forward("e")}
        WITH sid, x
        WHERE x:{BASE}
        """
    )
    return f"""
        {found}
        {head.match}
        WITH sid, x, {head.name}
        WHERE (x.head_node_id IS NULL OR {head.name} IS NOT NULL) AND {fragments.visible("x", head)}
        WITH sid, x, {head} AS made
        OPTIONAL MATCH (made)<-[:is_creation_of]-(creation:PGCreation)
        RETURN sid AS statement, x.id AS id, x.type AS type, x.label AS label, x.how_expected AS how_expected,
            creation.created_when AS created_when
    """


async def judgements(
    tx: Any, ids: Sequence[str] | None, see_unpublished: bool
) -> dict[str, Judged]:
    """The newest judgement the reader may see of each of these statements, by the statement's id; with `ids` None,
    of every statement that has one"""
    from pangloss_core import backend

    from pangloss_library.expectations import _when

    if ids is not None and not ids:
        return {}
    result = await tx.run(
        judgements_query(backend.current().fragments, every=ids is None),
        ids=sorted(set(ids or ())),
        see_unpublished=see_unpublished,
    )
    found: dict[str, list[Judged]] = {}
    async for r in result:
        found.setdefault(str(r["statement"]), []).append(
            Judged(
                str(r["id"]),
                str(r["type"]),
                r["label"],
                str(r["how_expected"]),
                _when(r["created_when"]),
            )
        )
    return {id: kept for id, each in found.items() if (kept := newest(each))}


async def _propose_each(
    asked: Iterable[Asked],
) -> dict[str, Proposal]:
    """What the proposers give of each (one at a time: each reads in transactions of its own)"""
    found: dict[str, Proposal] = {}
    for each in asked:
        proposal = await propose(each)
        if proposal is not None:
            found[each.id] = proposal
    return found


@dataclasses.dataclass(frozen=True)
class Step:
    """How expected a denied statement's positive was: by the newest judgement the reader may see (`judged`), else
    by what the proposers give (`proposal`)"""

    how_expected: str
    judged: Judged | None = None
    proposal: Proposal | None = None


@dataclasses.dataclass(frozen=True)
class Steps:
    """`steps`' answer: the step of each statement that has one, by id; the ids considered, in the order considered;
    how many were left past the cap"""

    by_id: Mapping[str, Step]
    considered: tuple[str, ...]
    not_considered: int


async def steps(
    asked: Iterable[Asked], judged: Mapping[str, Judged], most: int = MOST
) -> Steps:
    """How expected each of these statements was (a `Step`), as the reader sees it: the newest judgement of it
    (`judged`, read before by `judgements`, in bulk), else, of those no one has judged, what the proposers give
    (`expectations.propose`, one statement at a time, outside any transaction: each proposer reads in its own). Of at
    most `most` statements (`considered`: those judged first, then by id); one with neither has no step. Shared by
    the routes here and by `pangloss-compare`'s liveness (implementation_docs/compare.md)"""
    by_id = {each.id: each for each in asked}
    chosen, left = considered(list(by_id), judged, most)
    proposals = await _propose_each(by_id[id] for id in chosen if id not in judged)
    found: dict[str, Step] = {}
    for id in chosen:
        mine = judged.get(id)
        if mine is not None:
            found[id] = Step(mine.how_expected, judged=mine)
        elif id in proposals:
            found[id] = Step(proposals[id].how_expected, proposal=proposals[id])
    return Steps(found, tuple(chosen), left)


def _asked(node: Stored) -> Asked:
    return Asked(node.id, node.type)


def _statement(node: Stored) -> Reference:
    state = "there" if node.visible else "hidden"
    return Reference(node.id, node.type, node.label, node.path, state, False)


# ---------------------------------------------------------------------------
# Notable absences of an entity
# ---------------------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class Named:
    """An entity, as a reference"""

    id: str
    type: str
    label: str | None

    def as_json(self) -> dict[str, Any]:
        return {"id": self.id, "type": self.type, "label": self.label}


@dataclasses.dataclass(frozen=True)
class Absence:
    """A denied statement naming the entity whose positive was likely or expected: by a person (`judged`, the
    expectation) or proposed; and the other entities it names"""

    statement: Reference
    how_expected: str
    judged: Judged | None
    others: tuple[Named, ...] = ()

    def as_json(self) -> dict[str, Any]:
        return {
            "statement": self.statement.as_json(),
            "howExpected": self.how_expected,
            "judged": self.judged is not None,
            "expectation": None if self.judged is None else self.judged.as_json(),
            "others": [each.as_json() for each in self.others],
        }


@dataclasses.dataclass(frozen=True)
class Absences:
    entity: Named
    absences: tuple[Absence, ...]
    considered: int
    not_considered: int

    def as_json(self) -> dict[str, Any]:
        return {
            "entity": self.entity.as_json(),
            "absences": [each.as_json() for each in self.absences],
            "considered": self.considered,
            "notConsidered": self.not_considered,
        }


def entity_query(fragments: Any) -> str:
    """The entity asked for, whether it is deleted (by the rule in `fragments`) and what it was merged into"""
    return f"""
        MATCH (v:PGIndexableNode {{id: $id}})
        WHERE v:Entity
        RETURN v.id AS id, v.type AS type, v.label AS label, {fragments.deleted("v")} AS deleted,
            v.merged_into AS merged_into
    """


def by_step(absence: Absence) -> tuple[int, str, str]:
    """Expected first, then likely; then by label, then id"""
    return (
        -NOTABLE.index(absence.how_expected),
        absence.statement.label or "",
        absence.statement.id,
    )


async def notable_absences(
    id: str, see_unpublished: bool, most: int = MOST
) -> Absences | None:
    """The notable absences of the entity `id` (the module's docstring). None where there is no such entity (not an
    entity, deleted, merged into another) or no class of expectation"""
    from pangloss_core import backend
    from pangloss_cypher.named_entities import (
        absorbed_into,
        held_fields,
        stand_in_classes,
    )
    from pangloss_models import hooks

    from pangloss_library.feasibility import ENTITIES_QUERY, named_by

    classes = statement_classes()
    if not classes:
        return None
    current = backend.current()
    fragments, dialect = current.fragments, current.dialect
    database = current.database()

    @database.read_transaction
    async def read(
        tx: Any,
    ) -> tuple[Named, list[Stored], dict[str, Judged]] | None:
        rows = await (await tx.run(entity_query(fragments), id=id)).data()
        if not rows or rows[0]["deleted"] or rows[0]["merged_into"] is not None:
            return None
        entity = Named(str(rows[0]["id"]), str(rows[0]["type"]), rows[0]["label"])
        absorbed = await absorbed_into(tx, [entity.id])
        result = await tx.run(
            naming_query(fragments, dialect, hooks.unconfirmed_classes()),
            found=[entity.id, *sorted(absorbed[entity.id])],
            edges=entity_edges(classes.values()),
            types=sorted(classes),
            held=held_fields(),
            stand_ins=stand_in_classes(),
            see_unpublished=see_unpublished,
        )
        found: dict[str, Stored] = {}
        async for r in result:
            node = Stored(
                id=str(r["id"]),
                type=str(r["type"]),
                label=r["label"],
                path=stored_path(r["path"]),
                visible=bool(r["visible"]),
            )
            if denied(node):
                found[node.id] = node
        return (
            entity,
            list(found.values()),
            await judgements(tx, list(found), see_unpublished),
        )

    read_found = await read()
    if read_found is None:
        return None
    entity, nodes, judged = read_found
    by_id = {node.id: node for node in nodes}
    found = await steps(map(_asked, nodes), judged, most)
    chosen, left = found.considered, found.not_considered

    kept: list[tuple[Stored, str, Judged | None]] = [
        (by_id[each], step.how_expected, step.judged)
        for each in chosen
        if (step := found.by_id.get(each)) is not None and step.how_expected in NOTABLE
    ]

    # (the other entities each names, of those the reader sees)
    seen = [node for node, _, _ in kept if node.visible]

    @database.read_transaction
    async def read_others(tx: Any) -> dict[str, list[Named]]:
        if not seen:
            return {}
        names = await named_by(
            tx,
            {node.id: _entity_fields_of(classes.get(node.type)) for node in seen},
        )
        ids = sorted({e for each in names.values() for e in each} - {entity.id})
        result = await tx.run(ENTITIES_QUERY, ids=ids)
        labelled = {
            str(r["id"]): Named(str(r["id"]), str(r["type"]), r["label"])
            async for r in result
        }
        return {
            node: sorted(
                (labelled[e] for e in each if e in labelled),
                key=lambda n: (n.label or "", n.id),
            )
            for node, each in names.items()
        }

    others = await read_others()
    absences = sorted(
        (
            Absence(
                _statement(node),
                how,
                mine,
                tuple(others.get(node.id, ())) if node.visible else (),
            )
            for node, how, mine in kept
        ),
        key=by_step,
    )
    return Absences(entity, tuple(absences), len(chosen), left)


def _entity_fields_of(model: type | None) -> tuple[str, ...]:
    from pangloss_library.feasibility import entity_fields

    return () if model is None else entity_fields(model)


# ---------------------------------------------------------------------------
# Denials worth recording?
# ---------------------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class Denial:
    """A denied statement of the document whose positive was impossible: judged so (`judged`), or proposed (with
    the proposal's reasons, its grounds as the reader sees them)"""

    statement: Reference
    judged: Judged | None
    proposal: Proposal | None = None
    grounds: tuple[Reference, ...] = ()

    def as_json(self) -> dict[str, Any]:
        return {
            "statement": self.statement.as_json(),
            "judged": self.judged is not None,
            "expectation": None if self.judged is None else self.judged.as_json(),
            "reasons": []
            if self.proposal is None
            else [reason.as_json() for reason in self.proposal.reasons],
            "grounds": [each.as_json() for each in self.grounds],
        }


@dataclasses.dataclass(frozen=True)
class Denials:
    document: Named
    denials: tuple[Denial, ...]
    considered: int
    not_considered: int

    def as_json(self) -> dict[str, Any]:
        return {
            "document": self.document.as_json(),
            "denials": [each.as_json() for each in self.denials],
            "considered": self.considered,
            "notConsidered": self.not_considered,
        }


def inside(node: Stored, document: str) -> bool:
    """Whether the node is the document, or in its contents (its path passes through it)"""
    return node.id == document or any(
        isinstance(entry, Mapping) and entry.get("id") == document
        for entry in node.path
    )


async def impossible_denials(
    id: str, see_unpublished: bool, most: int = MOST
) -> Denials | None:
    """The denied statements of the document `id` (itself or in its contents) whose positive was impossible (the
    module's docstring). None where there is no such document for the reader, or no class of expectation"""
    from pangloss_core import backend

    from pangloss_library.expectations import _reference

    classes = statement_classes()
    if not classes:
        return None
    current = backend.current()
    fragments, dialect = current.fragments, current.dialect
    database = current.database()

    @database.read_transaction
    async def read(
        tx: Any,
    ) -> tuple[Stored, list[Stored], dict[str, Judged]] | None:
        found = (await stored_nodes(tx, [id], see_unpublished)).get(id)
        if found is None or not found.visible or found.deleted:
            return None
        head = next(
            (
                str(entry["id"])
                for entry in found.path[:1]
                if isinstance(entry, Mapping) and entry.get("id")
            ),
            found.id,
        )
        result = await tx.run(
            contents_query(fragments, dialect),
            id=id,
            head=head,
            types=sorted(classes),
        )
        nodes: dict[str, Stored] = {}
        async for r in result:
            node = Stored(
                id=str(r["id"]),
                type=str(r["type"]),
                label=r["label"],
                path=stored_path(r["path"]),
            )
            if inside(node, id) and denied(node):
                nodes[node.id] = node
        return (
            found,
            list(nodes.values()),
            await judgements(tx, list(nodes), see_unpublished),
        )

    read_found = await read()
    if read_found is None:
        return None
    document, nodes, judged = read_found
    by_id = {node.id: node for node in nodes}
    found = await steps(map(_asked, nodes), judged, most)
    chosen, left = found.considered, found.not_considered

    kept: list[tuple[Stored, Judged | None, Proposal | None]] = [
        (by_id[each], step.judged, step.proposal)
        for each in chosen
        if (step := found.by_id.get(each)) is not None
        and step.how_expected == IMPOSSIBLE
    ]

    cited = sorted({g for _, _, p in kept if p is not None for g in p.grounds})

    @database.read_transaction
    async def read_grounds(tx: Any) -> dict[str, Stored]:
        return await stored_nodes(tx, cited, see_unpublished)

    grounds = await read_grounds() if cited else {}
    denials = []
    for node, mine, proposal in sorted(kept, key=lambda k: (k[0].label or "", k[0].id)):
        kinds = (
            {}
            if proposal is None
            else {r.ground: r.ground_type for r in proposal.reasons if r.ground}
        )
        denials.append(
            Denial(
                _statement(node),
                mine,
                proposal,
                ()
                if proposal is None
                else tuple(
                    _reference(g, kinds.get(g) or "", None, False, grounds)
                    for g in proposal.grounds
                ),
            )
        )
    return Denials(
        Named(document.id, document.type, document.label),
        tuple(denials),
        len(chosen),
        left,
    )
