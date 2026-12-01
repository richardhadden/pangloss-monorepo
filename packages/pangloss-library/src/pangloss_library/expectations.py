"""Expectations: how live the positive of a negative statement was, or how likely a prescription was carried out
(implementation_docs/expectations.md; implementation_docs/spaces-and-comparison-plan.md, step 8.1).

A person who reads "Grimoald was never among the Franks" can say how much that was to be expected otherwise: that he
was expected among them (another source has him in the Frankish army), and why it did not happen, if the source says.
That judgement is an `Expectation` (`pangloss_library.models`), a document of its own that cites the statement. This
module holds what goes with it:

- **what may be said** (`HOW_EXPECTED`, five steps from "impossible" to "expected", an ordinal scale with no
  "unknown": an expectation not judged is simply not there; `HOW_DEFEATED`, the three ways an expectation fails);
- **the checks at `initialise()`** (`check_expectation_classes`): each class of the project below `Expectation`
  declares `statement` (one `Cites[...]` that protects what it cites) and `grounds` (a list of them);
- **the checks when one is written** (`checked`, run by the class's `@before_create` and `@before_update`): the
  statement cited is denied or prescribed by its stored path (the walk, `pangloss_models.spaces.signature`), and no
  ground is the statement itself; then what the proposers give is kept (`computed_how_expected`,
  `computed_grounds`), whatever the write sent;
- **the proposers** (`proposers`): functions an app appends to, each asked of a statement and giving a `Proposal`
  (a step, the ids of what it rests on, and why, `Reason`) or None; every one is asked and one answer taken (`pick`:
  the guard's "impossible", else a rule's, else the guard's "possible"). The library's are the guard of feasibility
  (`feasibility.guard`, step 8.2) and the rules of expectation (`rules.by_rules`, step 8.3). They are asked when an
  expectation is written (kept with it) and when it is read (`new_evidence`: what they give now is not what was
  kept; and the route gives the proposal itself, `proposal`);
- **what is told to the interface** (`definition_extras`): `expectedBy` on each class of statement some expectation
  class may cite, `expectation` on each expectation class;
- **the read of a statement's expectations** (`read`, for `GET /api/expectations/{type}/{ref}`, `api.py`).

The read and the write check run Cypher of their own (as `clusters.py` does), through `pangloss_core.backend`."""

import dataclasses
import datetime
import json
from collections.abc import Awaitable, Callable, Sequence
from typing import Any

from pangloss_models import DEGREE_STEPS

HOW_EXPECTED = DEGREE_STEPS
"""How live the positive was (of a prescription: how likely it was carried out), least first: the steps of a degree,
as a space's (`DegreeStep`)"""

HOW_DEFEATED = ("ground_failed", "exception", "not_said")
"""How the expectation failed, as the source gives its reason: what it rested on did not hold (undermining); it held,
and this was the exception (undercutting); no reason given, only the denial (rebutting)"""

BASE = "Expectation"

# The two citing fields a project's class declares
STATEMENT, GROUNDS = "statement", "grounds"


# ---------------------------------------------------------------------------
# Proposers
# ---------------------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class Asked:
    """The statement a proposer is asked about: the id and class of the document node, as stored"""

    id: str
    type: str


# What a reason says (`Reason.when`): the guard's rules (`before`, `after`, `during`, `fictional`), and the rules of
# expectation's (`rules.py`): a fact of a class marked as an expectation (`expects`), a statement that defeats one
# (`defeated_by`), and a fact of authority between who gave an order and whom it was given to (`authority`)
EXPECTS, DEFEATED_BY, AUTHORITY = "expects", "defeated_by", "authority"

# Which way authority runs (`Reason.direction`): the one who gave the order over the one it was given to (`over`),
# the other way (`under`), or both (`contested`)
OVER, UNDER, CONTESTED = "over", "under", "contested"


@dataclasses.dataclass(frozen=True)
class Reason:
    """Why a proposal says what it says, for showing.

    Of the guard of feasibility (`feasibility.py`): an entity the statement names, and either the statement that
    rules it out (`ground`) by its rule (`when`: `before`, `after`, `during`), or that the entity is of a fictional
    class (`when` `"fictional"`, no ground). `dates_certain`: under every reading of the dates; `one_of`: the entity
    is only one of several alternatives of an identification (on either side), so it may be another.

    Of the rules of expectation (`rules.py`): a derived fact of the class `fact_class` between `entity` (its subject)
    and `other` (its object), and `ground`, the statement of one of its justifications (`when` `"expects"`; of a fact
    of authority, `"authority"`, with its `direction`); or a statement that defeats the expectation, naming `entity`,
    an end of the fact (`when` `"defeated_by"`, `ground` the statement). `dates_certain`: the dates overlap under
    every reading (False where they only may, or where one side has none); `undated`: the statement asked about has
    no date, so none was compared"""

    entity: str
    entity_type: str
    entity_label: str | None
    when: str
    ground: str | None = None
    ground_type: str | None = None
    dates_certain: bool = True
    one_of: bool = False
    fact_class: str | None = None
    other: str | None = None
    other_type: str | None = None
    other_label: str | None = None
    direction: str | None = None
    undated: bool = False

    @property
    def certain(self) -> bool:
        """It rules the statement out under every reading (of a rule's reason: the dates overlap under every
        reading)"""
        return self.dates_certain and not self.one_of

    def as_json(self) -> dict[str, Any]:
        return {
            "entity": {
                "id": self.entity,
                "type": self.entity_type,
                "label": self.entity_label,
            },
            "when": self.when,
            "ground": self.ground,
            "certain": self.certain,
            "datesCertain": self.dates_certain,
            "oneOf": self.one_of,
            "factClass": self.fact_class,
            "other": None
            if self.other is None
            else {
                "id": self.other,
                "type": self.other_type or "",
                "label": self.other_label,
            },
            "direction": self.direction,
            "undated": self.undated,
        }


@dataclasses.dataclass(frozen=True)
class Proposal:
    """What a proposer gives: how expected the statement's positive was, the ids of the statements that says so
    rests on, and, for showing, why (`reasons`), how the expectation failed where the data says (`how_defeated`: a
    rule of expectation whose statement held and a statement that defeats it, `"exception"`), and the statements its
    reasons name that it does not rest on (`defeaters`). Only the step and the grounds are kept with an expectation
    and compared by `new_evidence`.

    `defers`: the proposal gives way to any other that does not (the guard's "possible", which a rule of the project
    outweighs: `pick`)"""

    how_expected: str
    grounds: tuple[str, ...] = ()
    reasons: tuple[Reason, ...] = dataclasses.field(default=(), compare=False)
    how_defeated: str | None = dataclasses.field(default=None, compare=False)
    defeaters: tuple[str, ...] = dataclasses.field(default=(), compare=False)
    defers: bool = dataclasses.field(default=False, compare=False)

    def __post_init__(self) -> None:
        if self.how_expected not in HOW_EXPECTED:
            raise ValueError(
                f"A proposal says how expected something was by one of {', '.join(HOW_EXPECTED)}, not "
                f"{self.how_expected!r}"
            )
        if self.how_defeated is not None and self.how_defeated not in HOW_DEFEATED:
            raise ValueError(
                f"A proposal says how the expectation failed by one of {', '.join(HOW_DEFEATED)}, not "
                f"{self.how_defeated!r}"
            )
        object.__setattr__(self, "grounds", tuple(str(id) for id in self.grounds))
        object.__setattr__(self, "reasons", tuple(self.reasons))
        object.__setattr__(self, "defeaters", tuple(str(id) for id in self.defeaters))


type Proposer = Callable[[Asked], Awaitable[Proposal | None]]

proposers: list[Proposer] = []
"""The functions asked what is to be expected of a statement (async; given an `Asked`, giving a `Proposal` or None).
Every one is asked, and one answer is taken (`pick`). The library puts its guard of feasibility first
(`feasibility.guard`: "impossible", or "possible" where the data rules the statement out under some readings) and its
rules of expectation after it (`rules.by_rules`, the project's derived facts marked as expectations, and authority);
an app appends its own"""


def pick(answers: Sequence[Proposal]) -> Proposal | None:
    """The answer taken, of the proposers' answers in their order (the user, 2026-12-01): an "impossible" that does
    not defer (the guard's, by every reading of the dates) always wins; otherwise the first that does not defer (a
    rule of the project's); otherwise the first that defers (the guard's "possible"); otherwise none"""
    for answer in answers:
        if answer.how_expected == HOW_EXPECTED[0] and not answer.defers:
            return answer
    for answer in answers:
        if not answer.defers:
            return answer
    return answers[0] if answers else None


async def propose(asked: Asked) -> Proposal | None:
    """What the proposers give of the statement, every one asked, one answer taken (`pick`); None where none has
    anything to propose"""
    answers = []
    for proposer in list(proposers):
        found = await proposer(asked)
        if found is not None:
            answers.append(found)
    return pick(answers)


def new_evidence(
    kept_how: str | None, kept_grounds: Sequence[str], now: Proposal | None
) -> bool:
    """Whether what the proposers give now differs from what was kept when the expectation was judged: a step that is
    not the one kept, or other grounds (in any order); something proposed where nothing was, or the other way"""
    before = None if kept_how is None else (kept_how, frozenset(map(str, kept_grounds)))
    after = None if now is None else (now.how_expected, frozenset(now.grounds))
    return before != after


# ---------------------------------------------------------------------------
# The classes, and the checks at initialise()
# ---------------------------------------------------------------------------


def _base() -> type | None:
    from pangloss_models import ModelRegistry

    found = ModelRegistry._model_dict.get(BASE)
    return found if isinstance(found, type) else None


def _is_generic(model: Any) -> bool:
    return bool(
        (getattr(model, "__pydantic_generic_metadata__", None) or {}).get("origin")
    )


def is_expectation_class(model: Any) -> bool:
    """A class below `Expectation` that is not abstract: a project's class of expectation"""
    base = _base()
    return (
        base is not None
        and isinstance(model, type)
        and issubclass(model, base)
        and model is not base
        and not getattr(getattr(model, "_meta", None), "abstract", False)
    )


def expectation_classes() -> list[Any]:
    """Every class of expectation, by name"""
    from pangloss_models import ModelRegistry

    return [
        model
        for name, model in sorted(ModelRegistry._model_dict.items())
        if name.isidentifier()
        and not _is_generic(model)
        and is_expectation_class(model)
    ]


def _citation_options(definition: Any) -> list[Any]:
    """The options of a field that are citations (a cited basis beside them, an installed app's, left out)"""
    from pangloss_models.citations import BASIS
    from pangloss_models.field_definitions import RelationToCitation

    return [
        option
        for option in getattr(definition, "type_options", ())
        if isinstance(option, RelationToCitation)
        and getattr(option.annotated_type, "__name__", None) != BASIS
    ]


def _why_not(definition: Any, many: bool) -> str | None:
    """Why a field is not a citation (one, or a list) that protects what it cites; None if it is"""
    from pangloss_models.citations import BASIS
    from pangloss_models.field_definitions import (
        RelationFieldDefinition,
        RelationToCitation,
    )

    if not isinstance(definition, RelationFieldDefinition):
        return "is not a citation"
    if many and definition.wrapper is None:
        return "is a single citation: an expectation may rest on several statements"
    if not many and definition.wrapper is not None:
        return "is a list: an expectation is of one statement"
    if not many and definition.optional:
        return "may be None: an expectation is of a statement, always there"
    options = [
        o
        for o in definition.type_options
        if getattr(o.annotated_type, "__name__", None) != BASIS
    ]
    if not options or not all(isinstance(o, RelationToCitation) for o in options):
        return "is not a citation"
    if not all(o.protect for o in options if isinstance(o, RelationToCitation)):
        return (
            "is a citation that does not protect what it cites: an expectation has to know when a statement it "
            "rests on has changed"
        )
    return None


def check_expectation_classes() -> None:
    """(`ModelRegistry.after_finalise`) Every class below `Expectation` that is not abstract has the fields
    `statement`, a single `Cites[...]`, and `grounds`, a list of them, each a citation that protects what it cites.
    A `PanglossModelError` naming the class and what to write"""
    from pangloss_models import PanglossModelError

    for model in expectation_classes():
        name = model.__name__
        fields = model._meta.fields
        for field, many in ((STATEMENT, False), (GROUNDS, True)):
            definition = fields.get(field) if fields is not None else None
            why = "is missing" if definition is None else _why_not(definition, many)
            if why is None:
                continue
            raise PanglossModelError(
                f"{name}: an Expectation cites the statement it is of and the statements it rests on, and its field "
                f"{field!r} {why}. Declare both on {name}, with your class of statements: "
                "`statement: Cites[Statement]` and `grounds: list[Cites[Statement]]`"
            )


def classes_citing(model: type) -> list[str]:
    """The classes of expectation whose `statement` may cite a statement of this class (one of the classes it cites,
    or a class below one), by name"""
    found = []
    for expectation in expectation_classes():
        definition = expectation._meta.fields.get(STATEMENT)
        cited = {
            cls for option in _citation_options(definition) for cls in option.cited
        }
        if any(isinstance(cls, type) and issubclass(model, cls) for cls in cited):
            found.append(expectation.__name__)
    return found


def definition_extras(model: type) -> dict[str, Any]:
    """What the interface is told of a class (`hooks.definition_extras`): `expectedBy`, the classes of expectation that
    may cite a statement of it, so that the module's section asks the route only of those and offers each to make
    one; `expectation` on each class of expectation; nothing for any other"""
    if _is_generic(model) or _base() is None:
        return {}
    found: dict[str, Any] = {}
    citing = classes_citing(model)
    if citing:
        found["expectedBy"] = citing
    if is_expectation_class(model):
        found["expectation"] = True
    return found


# ---------------------------------------------------------------------------
# When one is written
# ---------------------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class Stored:
    """A document node as stored, as a reader sees it (`visible`) or not"""

    id: str
    type: str
    label: str | None
    path: list[Any]
    visible: bool = True
    deleted: bool = False


def stored_path(value: Any) -> list[Any]:
    """A node's path as a query returns it: a list, or (on a database that cannot hold one, Neo4j) its JSON text"""
    if value is None:
        return []
    if isinstance(value, str):
        return json.loads(value)
    return list(value)


def nodes_query() -> str:
    """The document nodes of the ids `$ids`: class, label, stored path, whether the reader may see it (by
    `$see_unpublished`) and whether it, or its head, is deleted"""
    from pangloss_core import backend

    current = backend.current()
    fragments, dialect = current.fragments, current.dialect
    head = fragments.head_of("n", "n_head")
    return f"""
        UNWIND $ids AS nid
        MATCH (n:PGIndexableNode {{id: nid}})
        WHERE n:Document
        {head.match}
        WITH n, {head.name}
        RETURN n.id AS id, n.type AS type, n.label AS label,
            {dialect.meta_property("n", "path")} AS path,
            {fragments.visible("n", head)} AS visible,
            {fragments.deleted(str(head))} OR {fragments.deleted("n")} AS deleted
    """


async def stored_nodes(
    tx: Any, ids: Sequence[str], see_unpublished: bool
) -> dict[str, Stored]:
    """The document nodes of these ids that are there, by id (in an open transaction)"""
    if not ids:
        return {}
    result = await tx.run(
        nodes_query(), ids=sorted(set(ids)), see_unpublished=see_unpublished
    )
    return {
        str(r["id"]): Stored(
            id=str(r["id"]),
            type=str(r["type"]),
            label=r["label"],
            path=stored_path(r["path"]),
            visible=bool(r["visible"]),
            deleted=bool(r["deleted"]),
        )
        async for r in result
    }


async def _stored(id: str) -> Stored | None:
    from pangloss_core import backend

    database = backend.current().database()

    @database.read_transaction
    async def read(tx: Any) -> Stored | None:
        # (as the server sees it: whoever writes, the statement is checked for what it is)
        return (await stored_nodes(tx, [id], True)).get(id)

    return await read()


def what_it_says(node: Stored) -> str | None:
    """Why an expectation cannot be of this statement, by what its path says of it (the walk): None where it is
    denied, leans against (`"perhaps not"`: neither asserted nor denied, leaning against; how sure the negative is
    is another question than how expected the positive was, the user 2026-12-01) or is prescribed"""
    from pangloss_models import spaces

    signature = spaces.signature(node.path, head=node.type if not node.path else None)
    if signature.veridical == -1 or signature.fit == spaces.PRESCRIBES:
        return None
    if signature.veridical == 0 and signature.lean == "against":
        return None
    if signature.veridical == 1:
        return "is asserted as it stands (it is said to have happened)"
    return "is neither asserted nor denied, and does not lean against (it is in a space that leaves it open)"


async def checked(expectation: Any) -> None:
    """(`Expectation`'s `@before_create` and `@before_update`) The statement cited is one its path denies or
    prescribes, and no ground is that statement; then what the proposers give of it now is kept on the expectation
    (`computed_how_expected`, `computed_grounds`), whatever the write sent. A statement that is not there is left to
    the citation's own check, which refuses it; nothing is proposed for it"""
    from pangloss_models import PanglossWriteRefused

    target = getattr(getattr(expectation, STATEMENT, None), "target_id", None)
    grounds = [
        str(ground.target_id)
        for ground in getattr(expectation, GROUNDS, None) or ()
        if getattr(ground, "target_id", None) is not None
    ]
    proposal: Proposal | None = None
    if target is not None:
        if str(target) in grounds:
            raise PanglossWriteRefused(
                "An expectation rests on other statements than the one it is of: the statement it is of is among "
                "its grounds. Take it out of the grounds",
                field=GROUNDS,
            )
        found = await _stored(str(target))
        if found is not None:
            why = what_it_says(found)
            if why is not None:
                label = f"“{found.label}”" if found.label else str(found.id)
                raise PanglossWriteRefused(
                    f"An expectation is of a statement that is denied (said not to have happened) or prescribed "
                    f"(ordered, forbidden, wished): the {found.type} {label} {why}, so there is nothing to have "
                    "expected of it. Cite a statement inside a space that denies it (a “not”), or one that "
                    "prescribes it",
                    field=STATEMENT,
                )
            proposal = await propose(Asked(found.id, found.type))
    expectation.computed_how_expected = (
        None if proposal is None else proposal.how_expected
    )
    expectation.computed_grounds = [] if proposal is None else list(proposal.grounds)


# ---------------------------------------------------------------------------
# The read of a statement's expectations
# ---------------------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class Reference:
    """A statement an expectation cites, as the reader sees it now (`state`: `there`, `hidden` where it is in a
    document the reader may not see, `removed` where it is gone), and whether it changed since it was cited"""

    id: str
    type: str
    label: str | None
    path: list[Any]
    state: str
    changed_since_cited: bool

    def as_json(self) -> dict[str, Any]:
        hidden = self.state == "hidden"
        return {
            "id": self.id,
            "type": self.type,
            # (nothing of what the reader may not see but that it is there)
            "label": None if hidden else self.label,
            "path": [] if hidden else self.path,
            "state": self.state,
            "changedSinceCited": self.changed_since_cited,
        }


@dataclasses.dataclass(frozen=True)
class Read:
    """One expectation, as the route gives it"""

    id: str
    type: str
    label: str | None
    how_expected: str
    how_defeated: str
    note: str
    statement: Reference
    grounds: tuple[Reference, ...]
    computed_how_expected: str | None
    computed_grounds: tuple[str, ...]
    created_by: tuple[dict[str, Any], ...]
    created_when: datetime.datetime | None
    new_evidence: bool = False

    @property
    def changed_since_cited(self) -> bool:
        """The statement, or any ground, changed since it was cited"""
        return self.statement.changed_since_cited or any(
            ground.changed_since_cited for ground in self.grounds
        )

    def as_json(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "type": self.type,
            "label": self.label,
            "howExpected": self.how_expected,
            "howDefeated": self.how_defeated,
            "note": self.note,
            "statement": self.statement.as_json(),
            "grounds": [ground.as_json() for ground in self.grounds],
            "changedSinceCited": self.changed_since_cited,
            "newEvidence": self.new_evidence,
            "createdBy": list(self.created_by),
            "createdWhen": None
            if self.created_when is None
            else self.created_when.isoformat(),
        }


@dataclasses.dataclass(frozen=True)
class Expectations:
    """A statement's expectations: the statement, the classes that may cite it, each expectation, newest first, and
    whether one may be written of it"""

    statement: Stored
    classes: tuple[str, ...]
    expectations: tuple[Read, ...]
    expectable: bool = True
    """Whether an expectation may be written of it now: its path denies or prescribes it (`what_it_says`)"""
    proposal: Proposal | None = None
    """What the proposers give of it now (asked where it may be judged or has been)"""
    proposal_grounds: tuple[Reference, ...] = ()
    """The proposal's grounds, as the reader sees them"""
    proposal_defeaters: tuple[Reference, ...] = ()
    """The statements the proposal's reasons say defeat it, as the reader sees them"""

    def as_json(self) -> dict[str, Any]:
        return {
            "statement": {
                "id": self.statement.id,
                "type": self.statement.type,
                "label": self.statement.label,
                "path": self.statement.path,
            },
            "classes": list(self.classes),
            "expectable": self.expectable,
            "expectations": [each.as_json() for each in self.expectations],
            "proposal": None
            if self.proposal is None
            else {
                "howExpected": self.proposal.how_expected,
                "grounds": [ground.as_json() for ground in self.proposal_grounds],
                "reasons": [reason.as_json() for reason in self.proposal.reasons],
                "howDefeated": self.proposal.how_defeated,
                "defeaters": [each.as_json() for each in self.proposal_defeaters],
            },
        }


def expectations_query() -> str:
    """The expectations the reader may see whose `statement` cites `$id`, each with its citation's mark and who made
    it, and when"""
    from pangloss_core import backend

    fragments = backend.current().fragments
    head = fragments.head_of("x", "x_head")
    return f"""
        MATCH (c:PGCitation {{target_id: $id}})
        WITH c
        MATCH (c)<-[e:{fragments.field_edge(STATEMENT)}]-(x)
        WHERE {fragments.forward("e")}
        WITH c, x
        WHERE x:{BASE}
        {head.match}
        WITH c, x, {head.name}
        WHERE (x.head_node_id IS NULL OR {head.name} IS NOT NULL) AND {fragments.visible("x", head)}
        WITH c, x, {head} AS made
        OPTIONAL MATCH (made)<-[:is_creation_of]-(creation:PGCreation)
        RETURN x.id AS id, x.type AS type, x.label AS label, x.how_expected AS how_expected,
            x.how_defeated AS how_defeated, x.note AS note, x.computed_how_expected AS computed_how_expected,
            x.computed_grounds AS computed_grounds,
            coalesce(c.changed_since_cited, false) AS changed,
            {fragments.creators("creation")} AS created_by, creation.created_when AS created_when
    """


def grounds_query() -> str:
    """The citations of the `grounds` of the expectations `$ids`, each with what it cites, its mark and its place"""
    from pangloss_core import backend

    fragments = backend.current().fragments
    return f"""
        UNWIND $ids AS xid
        MATCH (x:PGIndexableNode {{id: xid}})-[e:{fragments.field_edge(GROUNDS)}]->(c:PGCitation)
        WHERE {fragments.forward("e")}
        RETURN xid AS of, c.id AS citation, c.target_id AS target, c.target_type AS type,
            c.cited_label AS cited_label, coalesce(c.changed_since_cited, false) AS changed,
            e.pg_position AS position
    """


def _when(value: Any) -> datetime.datetime | None:
    from pangloss_cypher.values import native_datetime

    value = native_datetime(value)
    if isinstance(value, str):
        value = datetime.datetime.fromisoformat(value)
    if isinstance(value, datetime.datetime) and value.tzinfo is None:
        value = value.replace(tzinfo=datetime.UTC)
    return value if isinstance(value, datetime.datetime) else None


def _creators(value: Any) -> tuple[dict[str, Any], ...]:
    from pangloss_models.creators import Creator, creators_from

    return tuple(
        Creator.model_validate(each).model_dump(by_alias=True, mode="json")
        for each in creators_from(value)
    )


def newest_first[T: Read](found: Sequence[T]) -> list[T]:
    """Newest first; one with no record of when, last; then by id, the greater first"""
    least = datetime.datetime.min.replace(tzinfo=datetime.UTC)
    return sorted(
        found,
        key=lambda x: (x.created_when is not None, x.created_when or least, x.id),
        reverse=True,
    )


def _reference(
    id: str, kind: str, label: str | None, changed: bool, nodes: dict[str, Stored]
) -> Reference:
    node = nodes.get(id)
    if node is None or node.deleted:
        return Reference(id, kind, label, [], "removed", changed)
    if not node.visible:
        return Reference(id, node.type, None, [], "hidden", changed)
    return Reference(id, node.type, node.label, node.path, "there", changed)


async def read_in(
    tx: Any, id: str, see_unpublished: bool
) -> tuple[Stored, list[Read]] | None:
    """In an open read transaction: the statement of this id as the reader sees it, and its expectations the reader
    may see, newest first (`new_evidence` not yet worked out). None where there is no such statement for the reader"""
    found = (await stored_nodes(tx, [id], see_unpublished)).get(id)
    if found is None or not found.visible:
        return None
    if _base() is None:
        return found, []
    rows = await (
        await tx.run(expectations_query(), id=id, see_unpublished=see_unpublished)
    ).data()
    if not rows:
        return found, []
    ids = sorted({str(r["id"]) for r in rows})
    grounds: dict[
        str, list[tuple[tuple[bool, int, str], str, str, str | None, bool]]
    ] = {}
    result = await tx.run(grounds_query(), ids=ids)
    async for r in result:
        position = r["position"]
        place = (position is None, int(position or 0), str(r["citation"]))
        grounds.setdefault(str(r["of"]), []).append(
            (
                place,
                str(r["target"]),
                str(r["type"]),
                r["cited_label"],
                bool(r["changed"]),
            )
        )
    targets = [target for each in grounds.values() for _, target, *_ in each]
    nodes = await stored_nodes(tx, [id, *targets], see_unpublished)
    read: list[Read] = []
    for r in rows:
        own = sorted(grounds.get(str(r["id"]), []))
        read.append(
            Read(
                id=str(r["id"]),
                type=str(r["type"]),
                label=r["label"],
                how_expected=str(r["how_expected"]),
                how_defeated=str(r["how_defeated"] or "not_said"),
                note=r["note"] or "",
                statement=_reference(
                    id, found.type, found.label, bool(r["changed"]), nodes
                ),
                grounds=tuple(
                    _reference(target, kind, label, changed, nodes)
                    for _, target, kind, label, changed in own
                ),
                computed_how_expected=r["computed_how_expected"],
                computed_grounds=tuple(str(g) for g in r["computed_grounds"] or ()),
                created_by=_creators(r["created_by"]),
                created_when=_when(r["created_when"]),
            )
        )
    return found, newest_first(read)


async def read(id: str, see_unpublished: bool) -> Expectations | None:
    """The expectations of the statement `id` the reader may see, each with whether what the proposers give now
    differs from what was kept (`new_evidence`), and the classes of expectation that may cite it. None where there is
    no such statement for the reader"""
    from pangloss_core import backend
    from pangloss_models import ModelRegistry

    current = backend.current()
    database = current.database()

    @database.read_transaction
    async def read_all(tx: Any) -> tuple[Stored, list[Read]] | None:
        return await read_in(tx, id, see_unpublished)

    found = await read_all()
    if found is None:
        return None
    statement, expectations = found
    model = ModelRegistry._model_dict.get(statement.type)
    classes = tuple(classes_citing(model)) if isinstance(model, type) else ()
    expectable = what_it_says(statement) is None
    now: Proposal | None = None
    grounds: tuple[Reference, ...] = ()
    defeaters: tuple[Reference, ...] = ()
    if classes and (expectable or expectations):
        # (once for the statement, outside the transaction: a proposer reads the database by itself)
        now = await propose(Asked(statement.id, statement.type))
    if now is not None and (now.grounds or now.defeaters):
        kinds = {r.ground: r.ground_type for r in now.reasons if r.ground}
        cited = [*now.grounds, *now.defeaters]

        @database.read_transaction
        async def read_grounds(tx: Any) -> dict[str, Stored]:
            return await stored_nodes(tx, cited, see_unpublished)

        nodes = await read_grounds()
        grounds = tuple(
            _reference(id, kinds.get(id) or "", None, False, nodes)
            for id in now.grounds
        )
        defeaters = tuple(
            _reference(id, kinds.get(id) or "", None, False, nodes)
            for id in now.defeaters
        )
    if expectations:
        expectations = [
            dataclasses.replace(
                each,
                new_evidence=new_evidence(
                    each.computed_how_expected, each.computed_grounds, now
                ),
            )
            for each in expectations
        ]
    return Expectations(
        statement,
        classes,
        tuple(expectations),
        expectable=expectable,
        proposal=now,
        proposal_grounds=grounds,
        proposal_defeaters=defeaters,
    )
