"""Expectations by rules: what a project's derived facts propose of a denied or prescribed statement
(implementation_docs/expectations.md, "Expectations by rules"; the plan's step 8.3).

A project marks a `DerivedEdge` class of `pangloss_derived` as an expectation, in the marker of the guard
(`feasibility.ExpectationMeta`):

    class ExpectedWith(DerivedEdge):
        '''A member of a group is expected in what the group does'''

        _expectation_meta = ExpectationMeta(expects="expected", defeated_by=["Illness"])

        member: Annotated[Person, Subject()]
        group: Annotated[Group, Object()]

    @rule
    def expected_with(a: Var[Person], g: Var[Group]):
        return ExpectedWith.Derive(member=a, group=g).when(MemberOf.Where(member=a, group=g))

or as one of authority, its subject over its object (`ExpectationMeta(authority=True)`: one who reports to another,
read the other way; an office over another).

**A rule of expectation** (`expects`), asked of a statement S (denied, leaning against, or prescribed: what an
expectation may be of):

- S's entities (`pangloss_cypher.named_entities`, through `feasibility.named_by`): real ones, a merged one as the one
  kept; stand-ins, unconfirmed guesses and an entity named only as one of several alternatives left out.
- The facts of the marked classes **whose two ends are both among them**, in either order (a symmetric class too;
  an end merged since as the one kept).
- Of each fact, the justifications that **stand**: whose status (by derived's walk) is `asserted` or `reported`
  (`STANDING`), whose evidence is not deleted. The statements of a justification are the documents among the nodes
  of its patterns (what derived keeps as `nodes`).
- **Dates**: a justification one of whose statements has a known date that cannot overlap S's widest date is left
  out; one whose dates only may overlap counts, its reason not certain; one with no date counts. S with no date: the
  facts count, and each reason says the date is not known (`undated`). A fact with no justification left counts for
  nothing.
- **The proposal**: the step of its class (of several facts, the highest), resting on the statements of their
  counted justifications, a reason for each (the class, its two ends, the statement, whether the dates certainly
  overlap).
- **What defeats it**, weighed when shown, never derived: asserted statements of a class its marker names in
  `defeated_by` (or one below it) that name an end of a fact that counts, and whose date may overlap S's (an
  undated one, or an undated S: uncertain). They do not lower the step (the structure held, and he is the exception:
  undercutting); they are reasons (`defeated_by`, the statement in `Proposal.defeaters`), and the proposal says
  `how_defeated="exception"`.

**A rule of authority** (`authority`), asked of a statement S that is **prescribed**: who gave the order and to whom
(the `Attribution(by=..., to=...)` of the field holding the innermost space that prescribes, read as
`pangloss_compare` reads it), the degree of S (`spaces.signature`: entered on the space, else its class's default;
none, `possible`), and the standing facts of the marked classes between the two (dates as above, against the date of
the statement that gives the order, else S's). A fact giver over addressee: one step above the degree; addressee over
giver (an order to one's superior): one step below; both: nothing proposed, and a reason that it is contested
(given with a rule of expectation's proposal, if there is one); neither, or no giver or addressee: nothing (the
degree stands). The step stays between `unlikely` and `expected`: authority never gives "impossible".

`by_rules` (one of `expectations.proposers`, after the guard) gives the one of the two that proposes, or the higher
step of the two. Everything is read as the server sees it, whoever reads (what was kept with an expectation must be
what is worked out again), in one read transaction, when asked: a fact derived later counts at once, nothing is
stored. Not done: the source's own reason (a `Causes`), the virtual edge classes of 4.1 (d) ("expected but absent"),
suggesting missing grounds (8.6)."""

import dataclasses
from collections.abc import Iterable, Mapping, Sequence
from inspect import isclass
from typing import Any

from pangloss_models import ModelRegistry, PanglossModelError
from pangloss_models.exceptions import did_you_mean

from pangloss_library.expectations import (
    AUTHORITY,
    CONTESTED,
    DEFEATED_BY,
    EXPECTS,
    HOW_EXPECTED,
    OVER,
    UNDER,
    Asked,
    Proposal,
    Reason,
)
from pangloss_library.feasibility import (
    SLOT,
    ExpectationMeta,
    Named,
    Span,
    WHAT,
    document_classes,
)

# The steps a rule of expectation may propose: not "impossible", which is the guard's
EXPECTS_STEPS = HOW_EXPECTED[1:]

# The statuses of a justification that stand (`pangloss_derived.status`): what is said to have happened, plainly or by
# report. A denied, forbidden, or merely ordered one makes nothing expected
STANDING = frozenset({"asserted", "reported"})

EXCEPTION = "exception"

# (the label of a derived fact, and of its justifications: `pangloss_derived.store`)
FACT, JUSTIFICATION = "PGDerived", "PGJustification"


# ---------------------------------------------------------------------------
# The marked classes, and the checks at initialise()
# ---------------------------------------------------------------------------


def _derived_classes(concrete: bool = True) -> dict[str, type]:
    from pangloss_derived.registry import DerivedRegistry

    return dict(
        DerivedRegistry.concrete_classes() if concrete else DerivedRegistry.classes
    )


def meta_of(model: Any) -> ExpectationMeta | None:
    meta = getattr(model, SLOT, None)
    return meta if isinstance(meta, ExpectationMeta) else None


def expecting_classes() -> dict[str, ExpectationMeta]:
    """The `DerivedEdge` classes (not abstract) marked as expectations, with their markers"""
    return {
        name: meta
        for name, model in sorted(_derived_classes().items())
        if (meta := meta_of(model)) is not None and meta.expects is not None
    }


def authority_classes() -> list[str]:
    """The `DerivedEdge` classes (not abstract) whose subject has authority over their object"""
    return [
        name
        for name, model in sorted(_derived_classes().items())
        if (meta := meta_of(model)) is not None and meta.authority
    ]


def _refuse(name: str, message: str) -> PanglossModelError:
    return PanglossModelError(f"{name}: {message}")


def _statement_classes() -> list[str]:
    return sorted(
        name
        for name, cls in ModelRegistry._model_dict.items()
        if isclass(cls)
        and getattr(cls, "__metatype__", None) == "Document"
        and name.isidentifier()
    )


def check_rules() -> None:
    """(`ModelRegistry.after_finalise`, after `pangloss_derived` has made its classes) refuse what an
    `ExpectationMeta` cannot mean on a `DerivedEdge` class, by the name of the class that says it"""
    statements: list[str] | None = None
    for name, model in sorted(_derived_classes(concrete=False).items()):
        if SLOT not in vars(model):
            continue
        meta = vars(model)[SLOT]
        if not isinstance(meta, ExpectationMeta):
            raise _refuse(
                name,
                f"_expectation_meta is an ExpectationMeta(...), not {type(meta).__name__}",
            )
        if meta.excludes or meta.fictional:
            option = "excludes" if meta.excludes else "fictional"
            kind = WHAT["Document"] if option == "excludes" else WHAT["Entity"]
            raise _refuse(
                name,
                f"ExpectationMeta({option}=...) is for {kind}, and {name} is a DerivedEdge class. On a DerivedEdge "
                "class the marker says what its facts make expected (`expects=`, `defeated_by=`) or that its subject "
                "has authority over its object (`authority=True`)",
            )
        if meta.expects is not None and meta.expects not in EXPECTS_STEPS:
            raise _refuse(
                name,
                f"ExpectationMeta(expects={meta.expects!r}) is one of {', '.join(map(repr, EXPECTS_STEPS))}: how "
                'expected a statement naming the two ends of a fact of it is ("impossible" is the guard\'s, from '
                "statements that rule things out)",
            )
        if isinstance(meta.defeated_by, str) or not isinstance(
            meta.defeated_by, Sequence
        ):
            raise _refuse(
                name,
                "ExpectationMeta(defeated_by=...) is a list of the names of classes of statements "
                f"([{meta.defeated_by!r}]), not {meta.defeated_by!r}",
            )
        if meta.defeated_by and meta.expects is None:
            raise _refuse(
                name,
                "ExpectationMeta(defeated_by=...) names what defeats an expectation, and the marker says none: "
                'give `expects=` ("expected", "likely", "possible" or "unlikely") as well',
            )
        if meta.defeated_by:
            statements = statements if statements is not None else _statement_classes()
            for other in meta.defeated_by:
                if not isinstance(other, str) or other not in statements:
                    raise _refuse(
                        name,
                        f"ExpectationMeta(defeated_by=...) names {other!r}, which is not a class of statements "
                        f"(documents).{did_you_mean(str(other), statements)}",
                    )
        if not isinstance(meta.authority, bool):
            raise _refuse(
                name,
                f"ExpectationMeta(authority=...) is True or False, not {meta.authority!r}",
            )
        if meta.authority and getattr(
            getattr(model, "_meta", None), "symmetric", False
        ):
            raise _refuse(
                name,
                "ExpectationMeta(authority=True) says that the subject of a fact has authority over its object, "
                f"and {name} is symmetric, so it has neither. Make it asymmetric (`Subject()` and `Object()`)",
            )


def install() -> None:
    """After `pangloss_derived`'s own `initialise` (which makes its classes): imported first, so that it is in
    `ModelRegistry.after_finalise` before this"""
    import pangloss_derived  # noqa: F401

    if check_rules not in ModelRegistry.after_finalise:
        ModelRegistry.after_finalise.append(check_rules)


# ---------------------------------------------------------------------------
# What is worked out (no database)
# ---------------------------------------------------------------------------


CERTAIN, UNCERTAIN = "certain", "uncertain"


def overlap(statement: Span | None, other: Span | None) -> str | None:
    """Whether a statement of the widest span `statement` and one of `other` overlap: `"certain"` where the first lies
    within the second (wherever it is, the other covers it), `"uncertain"` where they only may (or one side has no
    date), None where they cannot (the widest spans are apart)"""
    if statement is None or other is None:
        return UNCERTAIN
    if other.latest < statement.earliest or other.earliest > statement.latest:
        return None
    if other.earliest <= statement.earliest and statement.latest <= other.latest:
        return CERTAIN
    return UNCERTAIN


@dataclasses.dataclass(frozen=True)
class Said:
    """A statement of a justification: its id, class and widest date (None: none known)"""

    id: str
    type: str
    span: Span | None = None


@dataclasses.dataclass(frozen=True)
class Justification:
    """A justification of a fact: its key, status (`pangloss_derived.status`) and statements"""

    key: str
    status: str
    statements: tuple[Said, ...] = ()


@dataclasses.dataclass(frozen=True)
class Fact:
    """A derived fact: its class, its subject and object (as the ones kept), and its justifications"""

    key: str
    type: str
    subject: Named
    object: Named
    justifications: tuple[Justification, ...] = ()


@dataclasses.dataclass(frozen=True)
class Defeater:
    """An asserted statement of a class that defeats an expectation, the entity it names (as kept), its widest date"""

    id: str
    type: str
    entity: str
    span: Span | None = None


def counted(span: Span | None, justification: Justification) -> bool | None:
    """Whether a justification counts against a statement of the span `span`: None where it does not (its status does
    not stand, or a statement of it has a known date that cannot overlap); else whether its dates certainly overlap
    (False where one only may, or where either side has no date)"""
    if justification.status not in STANDING:
        return None
    if span is None:
        return False
    certain = True
    for said in justification.statements:
        if said.span is None:
            certain = False
            continue
        found = overlap(span, said.span)
        if found is None:
            return None
        certain = certain and found == CERTAIN
    return certain


def standing(span: Span | None, fact: Fact) -> list[tuple[Justification, bool]]:
    """The justifications of a fact that count, each with whether its dates certainly overlap"""
    found = []
    for justification in fact.justifications:
        certain = counted(span, justification)
        if certain is not None:
            found.append((justification, certain))
    return found


def _fact_reasons(
    fact: Fact,
    counting: Sequence[tuple[Justification, bool]],
    when: str,
    undated: bool,
    direction: str | None = None,
) -> list[Reason]:
    reasons = []
    for justification, certain in counting:
        statements = justification.statements or (None,)
        for said in statements:
            reasons.append(
                Reason(
                    fact.subject.id,
                    fact.subject.type,
                    fact.subject.label,
                    when,
                    ground=None if said is None else said.id,
                    ground_type=None if said is None else said.type,
                    dates_certain=certain,
                    fact_class=fact.type,
                    other=fact.object.id,
                    other_type=fact.object.type,
                    other_label=fact.object.label,
                    direction=direction,
                    undated=undated,
                )
            )
    return reasons


def _grounds(reasons: Iterable[Reason]) -> tuple[str, ...]:
    return tuple(sorted({r.ground for r in reasons if r.ground is not None}))


def _sorted(reasons: Iterable[Reason]) -> tuple[Reason, ...]:
    return tuple(
        sorted(
            set(reasons),
            key=lambda r: (
                r.when,
                r.fact_class or "",
                r.entity_label or "",
                r.entity,
                r.other_label or "",
                r.ground or "",
            ),
        )
    )


def judge_expects(
    span: Span | None,
    facts: Iterable[Fact],
    marked: Mapping[str, ExpectationMeta],
    defeaters: Iterable[Defeater] = (),
    covers: Mapping[str, frozenset[str]] | None = None,
) -> Proposal | None:
    """What the rules of expectation propose of a statement of the span `span` (None: not dated), given the facts of
    marked classes between two entities it names (`marked`: each class's marker), and the asserted statements of
    classes that defeat one, naming an end of one (`covers`: of each class of `marked`, the names of the classes of
    statements that defeat it, those below the ones it names included; by default the names it gives). The module's
    docstring"""
    undated = span is None
    by_step: dict[str, list[tuple[Fact, list[tuple[Justification, bool]]]]] = {}
    for fact in facts:
        meta = marked.get(fact.type)
        if meta is None or meta.expects is None:
            continue
        counting = standing(span, fact)
        if counting:
            by_step.setdefault(meta.expects, []).append((fact, counting))
    if not by_step:
        return None
    step = max(by_step, key=HOW_EXPECTED.index)
    reasons: list[Reason] = []
    for fact, counting in by_step[step]:
        reasons += _fact_reasons(fact, counting, EXPECTS, undated)
    grounds = _grounds(reasons)
    defeating: list[Reason] = []
    defeaters = list(defeaters)
    for fact, _ in by_step[step]:
        meta = marked[fact.type]
        names = (
            covers.get(fact.type, frozenset(meta.defeated_by))
            if covers is not None
            else frozenset(meta.defeated_by)
        )
        if not names:
            continue
        for end in (fact.subject, fact.object):
            for x in defeaters:
                if x.entity != end.id or x.type not in names or x.id in grounds:
                    continue
                found = overlap(span, x.span)
                if found is None:
                    continue
                defeating.append(
                    Reason(
                        end.id,
                        end.type,
                        end.label,
                        DEFEATED_BY,
                        ground=x.id,
                        ground_type=x.type,
                        dates_certain=found == CERTAIN,
                        fact_class=fact.type,
                        undated=undated,
                    )
                )
    return Proposal(
        step,
        grounds,
        _sorted([*reasons, *defeating]),
        how_defeated=EXCEPTION if defeating else None,
        defeaters=_grounds(defeating),
    )


def step_by(step: str, by: int) -> str:
    """The step `by` steps above (or below) `step`, kept between "unlikely" and "expected"""
    index = HOW_EXPECTED.index(step) + by
    return HOW_EXPECTED[max(1, min(len(HOW_EXPECTED) - 1, index))]


@dataclasses.dataclass(frozen=True)
class Authority:
    """What the rules of authority say of an order: a proposal (or None), and the reasons of a contest (given only
    with another proposal)"""

    proposal: Proposal | None = None
    contested: tuple[Reason, ...] = ()


def judge_authority(
    degree: str | None,
    span: Span | None,
    givers: Iterable[str],
    addressees: Iterable[str],
    facts: Iterable[Fact],
) -> Authority:
    """What the rules of authority propose of a statement prescribed at the degree `degree` (None: `possible`) by
    `givers` to `addressees`, given the facts of authority among them (the module's docstring)"""
    givers, addressees = set(givers), set(addressees)
    undated = span is None
    over: list[Reason] = []
    under: list[Reason] = []
    for fact in facts:
        s, o = fact.subject.id, fact.object.id
        if s in givers and o in addressees and s != o:
            direction = OVER
        elif s in addressees and o in givers and s != o:
            direction = UNDER
        else:
            continue
        counting = standing(span, fact)
        if not counting:
            continue
        (over if direction == OVER else under).extend(
            _fact_reasons(fact, counting, AUTHORITY, undated, direction)
        )
    if over and under:
        return Authority(
            contested=_sorted(
                dataclasses.replace(r, direction=CONTESTED) for r in [*over, *under]
            )
        )
    if not over and not under:
        return Authority()
    reasons = over or under
    base = degree if degree in HOW_EXPECTED else "possible"
    return Authority(
        Proposal(step_by(base, 1 if over else -1), _grounds(reasons), _sorted(reasons))
    )


def together(expects: Proposal | None, authority: Authority) -> Proposal | None:
    """The rules' one answer: the one that proposes, or of both the higher step (with its own grounds and reasons,
    the first on a tie); a contest of authority is given with a rule of expectation's proposal"""
    if expects is None and authority.proposal is None:
        return None
    if authority.proposal is None:
        assert expects is not None
        if not authority.contested:
            return expects
        return dataclasses.replace(
            expects, reasons=_sorted([*expects.reasons, *authority.contested])
        )
    if expects is None:
        return authority.proposal
    if HOW_EXPECTED.index(authority.proposal.how_expected) > HOW_EXPECTED.index(
        expects.how_expected
    ):
        return authority.proposal
    return expects


# ---------------------------------------------------------------------------
# The reading
# ---------------------------------------------------------------------------


def facts_query(fragments: Any) -> str:
    """The facts of the classes `$classes` with an end at an entity of `$found` (each `{entity, kept}`): key, class,
    subject and object (each id, and the one it is merged into)"""
    return f"""
        UNWIND $found AS f
        MATCH (v:PGIndexableNode {{id: f.entity}})<-[e]-(d:{FACT})
        WHERE d.type IN $classes AND type(e) IN [d.pg_subject, d.pg_object]
        WITH DISTINCT d
        MATCH (d)-[es]->(s:Entity)
        WHERE type(es) = d.pg_subject
        MATCH (d)-[eo]->(o:Entity)
        WHERE type(eo) = d.pg_object
        RETURN d.key AS key, d.type AS type, s.id AS subject, s.merged_into AS subject_into,
            o.id AS object, o.merged_into AS object_into
    """


def justifications_query(fragments: Any) -> str:
    """The justifications of the facts `$keys` none of whose evidence is deleted: the fact, key, status, nodes"""
    return f"""
        UNWIND $keys AS k
        MATCH (d:{FACT} {{key: k}})<-[:justifies]-(j:{JUSTIFICATION})
        WITH k, j, [(j)-[:evidence]->(h) | h] AS heads
        WHERE all(h IN heads WHERE {fragments.not_deleted("h")})
        RETURN k AS fact, j.key AS key, j.status AS status, j.nodes AS nodes
    """


def ends_among(
    rows: Iterable[tuple[str, str, str, str]],
    kept: Mapping[str, str],
    entities: Iterable[str],
) -> list[tuple[str, str, str, str]]:
    """Of facts found (`(key, class, subject, object)`, the ends as stored), those whose two ends, each as the one
    kept (`kept`: an entity merged into another, the other), are both among `entities`, in either order, and are two;
    their ends as kept"""
    among = set(entities)
    found = set()
    for key, kind, s, o in rows:
        subject, object_ = kept.get(s, s), kept.get(o, o)
        if subject in among and object_ in among and subject != object_:
            found.add((key, kind, subject, object_))
    return sorted(found)


async def _facts(
    tx: Any,
    classes: Sequence[str],
    entities: Iterable[str],
) -> list[tuple[str, str, str, str]]:
    """The facts of these classes between two of these entities (as the ones kept), in either order: `(key, class,
    subject, object)`"""
    from pangloss_core import backend
    from pangloss_cypher.named_entities import absorbed_into, survivors

    entities = sorted(set(entities))
    if not classes or len(entities) < 2:
        return []
    fragments = backend.current().fragments
    absorbed = await absorbed_into(tx, entities)
    starts = [
        {"entity": start, "kept": entity}
        for entity in entities
        for start in [entity, *sorted(absorbed[entity])]
    ]
    result = await tx.run(facts_query(fragments), found=starts, classes=sorted(classes))
    rows = [
        (
            str(r["key"]),
            str(r["type"]),
            (str(r["subject"]), r["subject_into"]),
            (str(r["object"]), r["object_into"]),
        )
        async for r in result
    ]
    kept = await survivors(tx, [end for _, _, s, o in rows for end in (s, o)])
    return ends_among(
        [(key, kind, s, o) for key, kind, (s, _), (o, _) in rows], kept, entities
    )


async def _justified(
    tx: Any, facts: Sequence[tuple[str, str, str, str]], named: Mapping[str, Named]
) -> list[Fact]:
    """The facts with their justifications, the statements of each with its widest date"""
    from pangloss_core import backend

    from pangloss_library.expectations import stored_nodes
    from pangloss_library.feasibility import _model, date_fields, dates_of, span_of

    if not facts:
        return []
    fragments = backend.current().fragments
    result = await tx.run(
        justifications_query(fragments), keys=sorted({key for key, *_ in facts})
    )
    rows = [
        (str(r["fact"]), str(r["key"]), str(r["status"] or ""), list(r["nodes"] or ()))
        async for r in result
    ]
    ids = sorted({str(node) for *_, nodes in rows for node in nodes})
    documents = await stored_nodes(tx, ids, True)
    documents = {id: node for id, node in documents.items() if not node.deleted}
    dates = await dates_of(tx, documents)
    said: dict[str, Said] = {}
    for id, node in documents.items():
        model = _model(node.type)
        span = (
            span_of(dates.get(id, {}), date_fields(model))
            if model is not None
            else None
        )
        said[id] = Said(id, node.type, span)
    by_fact: dict[str, list[Justification]] = {}
    for fact, key, status, nodes in sorted(rows):
        statements = tuple(dict.fromkeys(said[str(n)] for n in nodes if str(n) in said))
        by_fact.setdefault(fact, []).append(Justification(key, status, statements))
    return [
        Fact(
            key,
            kind,
            named[subject],
            named[object_],
            tuple(by_fact.get(key, ())),
        )
        for key, kind, subject, object_ in facts
    ]


async def _named(tx: Any, entities: Iterable[str]) -> dict[str, Named]:
    from pangloss_library.feasibility import ENTITIES_QUERY

    entities = sorted(set(entities))
    if not entities:
        return {}
    result = await tx.run(ENTITIES_QUERY, ids=entities)
    return {
        str(r["id"]): Named(str(r["id"]), str(r["type"]), r["label"])
        async for r in result
    }


def defeating_classes(
    marked: Mapping[str, ExpectationMeta],
) -> dict[str, frozenset[str]]:
    """Of each marked class, the names of the classes of statements that defeat it: those it names and those below
    them"""
    found: dict[str, frozenset[str]] = {}
    known = document_classes()
    for name, meta in marked.items():
        wanted = set(meta.defeated_by)
        found[name] = frozenset(
            other
            for other, model in known
            if wanted & {cls.__name__ for cls in model.__mro__}
        )
    return found


async def _defeaters(
    tx: Any, own: str, classes: Iterable[str], entities: Iterable[str]
) -> list[Defeater]:
    """The asserted statements of these classes, other than `own`, not deleted, that name one of these entities (as
    kept), directly or through wrappers, each with its widest date"""
    from pangloss_core import backend
    from pangloss_cypher.named_entities import (
        absorbed_into,
        held_fields,
        stand_in_classes,
    )
    from pangloss_models import hooks

    from pangloss_library.expectations import stored_path
    from pangloss_library.feasibility import (
        _model,
        asserted,
        date_fields,
        dates_of,
        entity_fields,
        ruling_query,
        span_of,
    )

    classes = sorted(set(classes))
    entities = sorted(set(entities))
    if not classes or not entities:
        return []
    current = backend.current()
    edges = sorted(
        {
            edge
            for name in classes
            if (model := _model(name)) is not None
            for edge in entity_fields(model)
        }
    )
    if not edges:
        return []
    absorbed = await absorbed_into(tx, entities)
    starts = [
        {"entity": start, "kept": entity}
        for entity in entities
        for start in [entity, *sorted(absorbed[entity])]
    ]
    result = await tx.run(
        ruling_query(current.fragments, current.dialect, hooks.unconfirmed_classes()),
        found=starts,
        edges=edges,
        types=classes,
        own=own,
        held=held_fields(),
        stand_ins=stand_in_classes(),
    )
    hits: dict[tuple[str, str], str] = {}
    async for r in result:
        id, type = str(r["id"]), str(r["type"])
        if not asserted(stored_path(r["path"]), type):
            continue
        hits[(id, str(r["entity"]))] = type
    if not hits:
        return []
    dates = await dates_of(tx, {id for id, _ in hits})
    found = []
    for (id, entity), type in sorted(hits.items()):
        model = _model(type)
        span = span_of(dates.get(id, {}), date_fields(model)) if model else None
        found.append(Defeater(id, type, entity, span))
    return found


@dataclasses.dataclass(frozen=True)
class _Order:
    """Who gave the order a statement is prescribed by, to whom, and the date it was given (None: none known)"""

    givers: frozenset[str]
    addressees: frozenset[str]
    span: Span | None


async def _order(tx: Any, path: Sequence[Any]) -> _Order | None:
    """Of a prescribed statement's path: the node holding the innermost space that prescribes, the entities of the
    fields its `Attribution` names (`by`, `to`), and its date. None where there is no such node, or it names neither
    (as `pangloss_compare.reading._prescriber`, where only the head's ground prescribes there is no addressee)"""
    from pangloss_models import spaces
    from pangloss_models.markers import attributions

    from pangloss_library.feasibility import (
        _model,
        date_fields,
        dates_of,
        named_by,
        span_of,
    )

    known = spaces.registered_spaces()
    holder: Mapping[str, Any] | None = None
    found: Mapping[str, Any] | None = None
    for entry in path:
        if not spaces.holds_as_space(entry):
            holder = entry
        elif (
            known.get(entry["type"], {}).get("fit") == spaces.PRESCRIBES
            and holder is not None
        ):
            found = holder
    if found is None:
        return None
    model = _model(str(found["type"]))
    attribution = attributions(model).get(found["field"]) if model else None
    if attribution is None or not attribution.by or not attribution.to:
        return None
    id = str(found["id"])
    named = (await named_by(tx, {id: [attribution.by, attribution.to]})).get(id, {})
    givers = frozenset(
        e
        for e, (edge, one_of) in named.items()
        if edge == attribution.by and not one_of
    )
    addressees = frozenset(
        e
        for e, (edge, one_of) in named.items()
        if edge == attribution.to and not one_of
    )
    if not givers or not addressees:
        return None
    assert model is not None
    span = span_of((await dates_of(tx, [id])).get(id, {}), date_fields(model))
    return _Order(givers, addressees, span)


async def read_in(tx: Any, asked: Asked) -> Proposal | None:
    """In an open read transaction: what the rules propose of the statement `asked` (the module's docstring)"""
    from pangloss_models import spaces

    from pangloss_library.expectations import stored_nodes
    from pangloss_library.feasibility import (
        _model,
        date_fields,
        dates_of,
        entity_fields,
        named_by,
        span_of,
    )

    marked = expecting_classes()
    ruling = authority_classes()
    if not marked and not ruling:
        return None
    model = _model(asked.type)
    if model is None:
        return None
    node = (await stored_nodes(tx, [asked.id], True)).get(asked.id)
    if node is None or node.deleted:
        return None
    span = span_of(
        (await dates_of(tx, [asked.id])).get(asked.id, {}), date_fields(model)
    )

    expects: Proposal | None = None
    if marked:
        mine = (await named_by(tx, {asked.id: entity_fields(model)})).get(asked.id, {})
        # (an entity named only as one of several alternatives is not known to be the one: no expectation of it)
        certain = sorted(e for e, (_, one_of) in mine.items() if not one_of)
        found = await _facts(tx, list(marked), certain)
        if found:
            named = await _named(tx, certain)
            facts = await _justified(tx, found, named)
            covers = defeating_classes(marked)
            ends = {e for fact in facts for e in (fact.subject.id, fact.object.id)}
            defeaters = await _defeaters(
                tx,
                asked.id,
                {name for names in covers.values() for name in names},
                ends,
            )
            expects = judge_expects(span, facts, marked, defeaters, covers)

    authority = Authority()
    if ruling:
        signature = spaces.signature(
            node.path, head=node.type if not node.path else None
        )
        if signature.fit == spaces.PRESCRIBES:
            order = await _order(tx, node.path)
            if order is not None:
                people = order.givers | order.addressees
                found = await _facts(tx, ruling, people)
                if found:
                    named = await _named(tx, people)
                    facts = await _justified(tx, found, named)
                    authority = judge_authority(
                        signature.degree,
                        order.span if order.span is not None else span,
                        order.givers,
                        order.addressees,
                        facts,
                    )
    return together(expects, authority)


async def by_rules(asked: Asked) -> Proposal | None:
    """(one of `expectations.proposers`, after the guard) what the project's rules of expectation and of authority
    propose of the statement (the module's docstring); None where they say nothing. Reads as the server sees it, in
    one read transaction, and nothing where no class is marked"""
    if not expecting_classes() and not authority_classes():
        return None
    from pangloss_core import backend

    database = backend.current().database()

    @database.read_transaction
    async def read(tx: Any) -> Proposal | None:
        return await read_in(tx, asked)

    return await read()
