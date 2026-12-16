"""The guard of feasibility: "impossible" with nobody judging, only where the data says so
(implementation_docs/expectations.md, "The guard of feasibility"; the plan's step 8.2).

A project says which statements make others impossible, with a marker on the class of those statements:

    class Birth(Statement):
        born: Person
        _expectation_meta = ExpectationMeta(excludes=[Excludes(entity="born", when="before")])

    class Death(Statement):
        died: Person
        _expectation_meta = ExpectationMeta(excludes=[Excludes(entity="died", when="after")])

    class Childhood(Statement):
        child: Person
        date: Period
        _expectation_meta = ExpectationMeta(
            excludes=[Excludes(entity="child", when="during", what=["HoldingOffice"])]
        )

and, on a class of entities that are not real, `ExpectationMeta(fictional=True)`.

- `Excludes.entity`: a relation field of the class that reaches an entity (directly or through wrappers, as search
  reaches them): the one the statement is of (the person born).
- `Excludes.when`: `"before"`, nothing of that entity before this statement's date (a birth); `"after"`, nothing
  after it (a death); `"during"`, nothing while it lasts (a childhood).
- `Excludes.what`: the names of the classes of statements ruled out (with the classes below them); None, every
  statement.
- `fictional`: on a class of entities. A statement that names one is impossible, with no ground.

A subclass has its parent's marker unless it sets its own, which replaces it whole.

**The guard** (`guard`, the first of `expectations.proposers`) is asked of a statement S (the one an expectation is
of: denied, leaning against, or prescribed) and reads, as the server sees it (whoever reads: what was kept with an
expectation must be what is worked out again):

- S's date: the widest bounds of its dates of `pangloss_dates` (`earliest_fuzzy`, `latest_fuzzy`); a date only
  unknown counts as none. **No date, nothing judged** (unless an entity is fictional).
- The entities S names in its relation fields, real ones only, through wrappers, a merged one as the one kept
  (`pangloss_cypher.named_entities`). A stand-in (`Unreconciled`, `MatchesCriteria`) or a guess no person has
  confirmed is not judged. An entity that is one of several alternatives of an identification (`Identification`
  with two `WeightedAlternative`s or more) is only perhaps the one: what rules it out makes S at most "possible".
- For each such entity E, the statements X that name E in the field their marker names, of a class with the marker
  whose `what` covers S's class: **asserted** by their path (the walk says `veridical == 1`: a denied or a "perhaps"
  birth does not count), not deleted, with a date. Found in one query, from E (and the entities merged into E) back
  along those fields, directly or through wrappers.

**Under every reading of the dates** (`ruled_out`): S is taken as happening at some time within its widest bounds,
`[s₁, s₂]`; X as starting within `[a, b]` and ending within `[c, d]` (a date of one moment starts and ends within its
own bounds; a `Period` or a `Recurrence` starts within its `start`'s bounds and ends within its `end`'s; an end only
unknown is no end):

| `when` | Impossible (every reading) | Possible (some readings) |
|---|---|---|
| `before` | `s₂ < a`: S is a day before the earliest X can start | `s₁ ≤ b` |
| `after` | `s₁ > d`: S is a day after the latest X can end | `s₂ ≥ c` |
| `during` | `b < s₁` and `s₂ < c`: S's widest span lies within the part of X certain under every reading (from the latest it can start to the earliest it can end) | the widest spans overlap: `s₁ ≤ d` and `s₂ ≥ a` |

A day is the smallest unit: two things on the same day are in either order. Several dates of one class are taken
together, as widely as they go (the earliest of the earliests, the latest of the latests); one part that is only
unknown makes that part unknown. **Nothing counts years**: no age, no arithmetic on a birth date; only a statement
that rules something out counts. Worked out each time it is asked, so a death recorded later counts at once.

The result: `Proposal("impossible", grounds=[the X that rule it out under every reading])`, with a reason for each
(and one for each fictional entity, with no ground); else `Proposal("possible", grounds=[those that rule it out under
some readings], defers=True)`, which a rule of the project's outweighs (`expectations.pick`); else None. Each reason (`expectations.Reason`) says the entity, the X, the rule, and whether it is
certain (the dates, and that the entity is no alternative)."""

import dataclasses
from collections.abc import Iterable, Mapping, Sequence
from inspect import isclass
from typing import Any, Literal

from pangloss_models import ModelRegistry, PanglossModelError, register_meta_slot
from pangloss_models.exceptions import did_you_mean
from pangloss_models.meta_options import MetaOptions
from pangloss_models.meta_slots import declared_slots

from pangloss_library.expectations import Asked, Proposal, Reason

SLOT = "_expectation_meta"

BEFORE, AFTER, DURING = "before", "after", "during"
WHENS = (BEFORE, AFTER, DURING)
FICTIONAL = "fictional"

IMPOSSIBLE, POSSIBLE = "impossible", "possible"

# (the label of every date of `pangloss_dates`, the precision of one only unknown, and the fields of a date that
# lasts: a period's or a recurrence's start and end)
DATE = "Date"
UNKNOWN = "unknown"
START, END = "start", "end"

# (the class whose alternatives make an entity only perhaps the one: `pangloss_library.models.Identification`)
IDENTIFICATION = "Identification"


@dataclasses.dataclass(frozen=True)
class Excludes(MetaOptions):
    """What a statement of the class rules out: nothing of the entity in `entity` `before` its date (a birth),
    `after` it (a death) or `during` it (a childhood); of the classes `what` (and those below them), or of every
    statement (None)"""

    entity: str
    when: Literal["before", "after", "during"]
    what: Sequence[str] | None = None


@dataclasses.dataclass(frozen=True)
class ExpectationMeta(MetaOptions):
    """How a class bears on what is expected (`_expectation_meta`): on a class of statements, what a statement of it
    makes impossible (`excludes`); on a class of entities, that they are not real (`fictional`).

    On a `DerivedEdge` class of `pangloss_derived` (the rules of expectation, `rules.py`): that a fact of it between
    two entities a denied or prescribed statement names makes that statement expected to this step (`expects`: one of
    `"expected"`, `"likely"`, `"possible"`, `"unlikely"`), and the names of the classes of statements that defeat it
    (`defeated_by`, with the classes below them); or that its subject has authority over its object (`authority`),
    which raises or lowers the degree of an order between the two"""

    excludes: Sequence[Excludes] = ()
    fictional: bool = False
    expects: str | None = None
    defeated_by: Sequence[str] = ()
    authority: bool = False


register_meta_slot(SLOT, ExpectationMeta)


# ---------------------------------------------------------------------------
# The comparison of dates (no database)
# ---------------------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class Span:
    """When a statement may have happened, as days: from the earliest it can be to the latest"""

    earliest: int
    latest: int


@dataclasses.dataclass(frozen=True)
class Lasting:
    """When a statement that rules out may have started (`start`: the earliest and the latest day) and ended (`end`);
    None where that part is not known"""

    start: tuple[int, int] | None
    end: tuple[int, int] | None

    @classmethod
    def point(cls, earliest: int, latest: int) -> Lasting:
        """A date of one moment, somewhere within its bounds: it starts and ends there"""
        return cls((earliest, latest), (earliest, latest))


def ruled_out(when: str, statement: Span, by: Lasting) -> str | None:
    """Whether what `by` rules out (`when`) rules out a statement of the span `statement`: `"impossible"` under every
    reading of the two dates, `"possible"` under some only, None under none (or where the part of `by` it needs is
    not known). The table in the module's docstring"""
    s1, s2 = statement.earliest, statement.latest
    if when == BEFORE:
        if by.start is None:
            return None
        a, b = by.start
        if s2 < a:
            return IMPOSSIBLE
        return POSSIBLE if s1 <= b else None
    if when == AFTER:
        if by.end is None:
            return None
        c, d = by.end
        if s1 > d:
            return IMPOSSIBLE
        return POSSIBLE if s2 >= c else None
    if when == DURING:
        if by.start is None or by.end is None:
            return None
        (a, b), (c, d) = by.start, by.end
        if b < s1 and s2 < c:
            return IMPOSSIBLE
        return POSSIBLE if s1 <= d and s2 >= a else None
    raise ValueError(f"when is one of {', '.join(WHENS)}, not {when!r}")


def widest(spans: Iterable[Span]) -> Span | None:
    """Several dates of one statement taken together, as widely as they go; None for none"""
    spans = list(spans)
    if not spans:
        return None
    return Span(min(s.earliest for s in spans), max(s.latest for s in spans))


def _together(parts: list[tuple[int, int] | None]) -> tuple[int, int] | None:
    if any(part is None for part in parts):
        return None
    known = [part for part in parts if part is not None]
    return (min(p[0] for p in known), max(p[1] for p in known))


def together(lastings: Iterable[Lasting]) -> Lasting | None:
    """Several dates of one statement that rules out, taken together: each part from the earliest to the latest of
    them, and not known where it is not known of one; None for none"""
    lastings = list(lastings)
    if not lastings:
        return None
    return Lasting(
        _together([x.start for x in lastings]), _together([x.end for x in lastings])
    )


@dataclasses.dataclass(frozen=True)
class Named:
    """An entity a statement names (the one kept), its class and label, and whether it is only one of several
    alternatives of an identification"""

    id: str
    type: str
    label: str | None
    one_of: bool = False


@dataclasses.dataclass(frozen=True)
class Found:
    """A statement X that rules out (asserted, dated or not), the entity of S it names in the field of one of its
    rules, that rule's `when`, and whether it names the entity only as one of several alternatives"""

    id: str
    type: str
    entity: str
    when: str
    lasting: Lasting | None
    one_of: bool = False


def judge(
    span: Span | None,
    named: Mapping[str, Named],
    found: Iterable[Found],
    fictional: Iterable[str] = (),
) -> Proposal | None:
    """What the guard proposes of a statement S of the span `span` (None: not dated), which names the entities
    `named` (by id), given the statements `found` that rule out and the ids of the entities of `named` that are of a
    fictional class: "impossible" where something rules it out under every reading (a fictional entity named for
    certain, or an X under every reading of the dates, the entity no alternative on either side), with those X as
    its grounds; else "possible" where something rules it out under some readings, with those; else None. The
    module's docstring"""
    reasons: set[Reason] = set()
    for entity in fictional:
        if entity in named:
            e = named[entity]
            reasons.add(Reason(e.id, e.type, e.label, FICTIONAL, one_of=e.one_of))
    if span is not None:
        for x in found:
            e = named.get(x.entity)
            if e is None or x.lasting is None:
                continue
            result = ruled_out(x.when, span, x.lasting)
            if result is None:
                continue
            reasons.add(
                Reason(
                    e.id,
                    e.type,
                    e.label,
                    x.when,
                    ground=x.id,
                    ground_type=x.type,
                    dates_certain=result == IMPOSSIBLE,
                    one_of=e.one_of or x.one_of,
                )
            )
    if not reasons:
        return None
    certain = [reason for reason in reasons if reason.certain]
    kept = certain or list(reasons)
    kept.sort(key=lambda r: (r.entity_label or "", r.entity, r.when, r.ground or ""))
    grounds = sorted({r.ground for r in kept if r.ground is not None})
    # ("possible" gives way to a rule of the project's: `expectations.pick`)
    return Proposal(
        IMPOSSIBLE if certain else POSSIBLE,
        tuple(grounds),
        tuple(kept),
        defers=not certain,
    )


# ---------------------------------------------------------------------------
# What the models say, and the checks at initialise()
# ---------------------------------------------------------------------------

WHAT = {
    "Document": "a class of documents",
    "Entity": "a class of entities",
    "EdgeModel": "an edge model",
    "ReifiedRelation": "a reified relation",
    "ReifiedRelationDocument": "a reified relation",
    "SemanticSpace": "a semantic space",
    "Conjunction": "a conjunction",
    "Embedded": "an embedded model",
    "AnnotatedValue": "an annotated value",
}


def _kind(model: Any) -> str | None:
    return getattr(model, "__metatype__", None)


def _is_generic(model: type) -> bool:
    metadata = getattr(model, "__pydantic_generic_metadata__", None) or {}
    return (
        bool(metadata.get("parameters"))
        or metadata.get("origin") is not None
        or "[" in model.__name__
    )


def _model(name: str) -> type | None:
    found = ModelRegistry._model_dict.get(name)
    return found if isinstance(found, type) else None


def expectation_meta(model: Any) -> ExpectationMeta | None:
    """The class's marker (its own, a parent's), or None"""
    meta = getattr(model, SLOT, None)
    return meta if isinstance(meta, ExpectationMeta) else None


def declarer(model: type) -> str:
    """The name of the class that sets the marker `model` has (itself or a parent)"""
    for cls in model.__mro__:
        if SLOT in declared_slots(cls):
            return cls.__name__
    return model.__name__


def _fields_of(model: type) -> dict[str, Any]:
    fields = getattr(getattr(model, "_meta", None), "fields", None)
    return dict(fields) if fields is not None else {}


def _narrowed_by(definition: Any) -> set[str]:
    """The names of the fields above that a relation field narrows (`subclasses_parent_fields`), and those they
    narrow in turn (as `pangloss_compare.meta._narrowed_by`)"""
    from pangloss_models.field_definitions import FieldSubclassing

    names: set[str] = set()
    for subclassing in getattr(definition, "subclasses_parent_fields", ()):
        if isinstance(subclassing, FieldSubclassing):
            names.add(subclassing.field_name)
            names |= _narrowed_by(subclassing.subclassed_field_definition)
    return names


def holders(model: type, name: str) -> list[str]:
    """The fields of `model` whose values count as the field `name`: itself if the class has it, and every field
    that narrows it (`FieldSubclassing`): the edges a statement of the class names the entity by"""
    fields = _fields_of(model)
    found = [name] if name in fields else []
    found += [
        field
        for field, definition in fields.items()
        if field != name and name in _narrowed_by(definition)
    ]
    return found


def date_fields(model: type) -> tuple[str, ...]:
    """The fields of the class that hold a date of `pangloss_dates` itself"""
    date = _model(DATE)
    fields = getattr(getattr(model, "_meta", None), "fields", None)
    if date is None or fields is None:
        return ()
    return tuple(
        name
        for name, definition in fields.embedded_fields.items()
        if isinstance(definition.annotated_type, type)
        and issubclass(definition.annotated_type, date)
    )


def entity_fields(model: type) -> tuple[str, ...]:
    """The relation fields of the class that reach an entity (directly or through wrappers)"""
    from pangloss_models.initialise_models.check_attributions import (
        reaches_an_entity,
    )

    fields = getattr(getattr(model, "_meta", None), "fields", None)
    if fields is None:
        return ()
    return tuple(
        name
        for name, definition in fields.relation_fields.items()
        if reaches_an_entity(definition)
    )


def covers(rule: Excludes, statement_class: str) -> bool:
    """Whether a rule rules out statements of this class: it names no classes, or one the class is (or is below)"""
    if rule.what is None:
        return True
    model = _model(statement_class)
    if model is None:
        return False
    above = {cls.__name__ for cls in model.__mro__}
    return any(name in above for name in rule.what)


def document_classes() -> list[tuple[str, type]]:
    """The registered classes of documents a node can be of, by name: not abstract, no generics"""
    return [
        (name, model)
        for name, model in sorted(ModelRegistry._model_dict.items())
        if isclass(model)
        and _kind(model) == "Document"
        and not _is_generic(model)
        and not getattr(getattr(model, "_meta", None), "abstract", False)
    ]


def marked_classes() -> dict[str, tuple[Excludes, ...]]:
    """Every class of documents (not abstract) whose statements rule something out, with its rules"""
    return {
        name: tuple(meta.excludes)
        for name, model in document_classes()
        if (meta := expectation_meta(model)) is not None and meta.excludes
    }


def fictional_classes() -> frozenset[str]:
    """The names of the classes of entities marked fictional (and those below them)"""
    return frozenset(
        name
        for name, model in ModelRegistry._model_dict.items()
        if isclass(model)
        and _kind(model) == "Entity"
        and (meta := expectation_meta(model)) is not None
        and meta.fictional
    )


def _refuse(name: str, message: str) -> PanglossModelError:
    return PanglossModelError(f"{name}: {message}")


def _check_declared(name: str, model: type, meta: Any) -> None:
    """What a class's own marker cannot mean, whatever has it"""
    if not isinstance(meta, ExpectationMeta):
        raise _refuse(
            name,
            f"_expectation_meta is an ExpectationMeta(...), not {type(meta).__name__}",
        )
    kind = _kind(model)
    ruled = [
        option
        for option, given in (
            ("expects", meta.expects is not None),
            ("defeated_by", bool(meta.defeated_by)),
            ("authority", bool(meta.authority)),
        )
        if given
    ]
    if ruled:
        raise _refuse(
            name,
            f"ExpectationMeta({ruled[0]}=...) is for a DerivedEdge class of pangloss_derived (a rule whose facts "
            f"make a statement expected, or say who has authority over whom), and {name} is "
            f"{WHAT.get(kind or '', 'not one')}",
        )
    if meta.fictional and kind != "Entity":
        raise _refuse(
            name,
            "ExpectationMeta(fictional=True) is for a class of entities (a statement that names one is impossible), "
            f"and {name} is {WHAT.get(kind or '', 'not one')}",
        )
    if isinstance(meta.excludes, str) or not isinstance(meta.excludes, Sequence):
        raise _refuse(
            name,
            "ExpectationMeta(excludes=...) is a list of Excludes(...), not "
            f"{meta.excludes!r}",
        )
    if not meta.excludes:
        return
    if kind != "Document":
        raise _refuse(
            name,
            "ExpectationMeta(excludes=...) is for a class of statements (documents): what a statement of it makes "
            f"impossible. {name} is {WHAT.get(kind or '', 'not one')}",
        )
    if _model(DATE) is None:
        raise _refuse(
            name,
            "ExpectationMeta(excludes=...) compares dates of pangloss_dates, which is not installed: add "
            "'pangloss_dates' to INSTALLED_APPS and give the class a `date: Date`",
        )
    documents = sorted(
        other
        for other, cls in ModelRegistry._model_dict.items()
        if isclass(cls) and _kind(cls) == "Document" and other.isidentifier()
    )
    for rule in meta.excludes:
        if not isinstance(rule, Excludes):
            raise _refuse(
                name,
                f"ExpectationMeta(excludes=...) is a list of Excludes(...), and it has {rule!r}",
            )
        if not isinstance(rule.entity, str):
            raise _refuse(
                name,
                f"Excludes(entity=...) is the name of a field, not {rule.entity!r}",
            )
        if rule.when not in WHENS:
            raise _refuse(
                name,
                f"Excludes(when={rule.when!r}) is 'before' (nothing before this, a birth), 'after' (nothing after "
                "this, a death) or 'during' (nothing while this lasts, a childhood)",
            )
        if rule.what is None:
            continue
        if isinstance(rule.what, str) or not isinstance(rule.what, Sequence):
            raise _refuse(
                name,
                f"Excludes(what=...) is a list of the names of classes of statements ([{rule.what!r}]) or None "
                f"(every statement), not {rule.what!r}",
            )
        for other in rule.what:
            if not isinstance(other, str) or other not in documents:
                raise _refuse(
                    name,
                    f"Excludes(what=...) names {other!r}, which is not a class of statements (documents)."
                    f"{did_you_mean(str(other), documents)}",
                )


def _check_fields(name: str, model: type, meta: ExpectationMeta) -> None:
    """That each rule's entity is a relation field of the class (or narrowed by one) that reaches an entity, and that
    the class has a date"""
    from pangloss_models.field_definitions import RelationFieldDefinition
    from pangloss_models.initialise_models.check_attributions import (
        reaches_an_entity,
    )

    said = declarer(model)
    fields = _fields_of(model)
    for rule in meta.excludes:
        found = holders(model, rule.entity)
        if not found:
            narrowed = {n for d in fields.values() for n in _narrowed_by(d)}
            raise _refuse(
                said,
                f"Excludes(entity={rule.entity!r}) is not a field of {name}."
                f"{did_you_mean(rule.entity, [*fields, *narrowed])}",
            )
        for holder in found:
            definition = fields[holder]
            if reaches_an_entity(definition):
                continue
            what = (
                "a relation that reaches no entity"
                if isinstance(definition, RelationFieldDefinition)
                else "not a relation"
            )
            as_ = "" if holder == rule.entity else f" (as {holder!r}, which narrows it)"
            raise _refuse(
                said,
                f"Excludes(entity={rule.entity!r}) in {name}{as_} is {what}. It names the field of the entity the "
                "statement is of (the person born): a relation that reaches an entity (`Person`, `Person | None`, "
                "`list[Person]`, or through a wrapper)",
            )
    if not date_fields(model):
        raise _refuse(
            said,
            f"ExpectationMeta(excludes=...) rules out by the date of a statement, and {name} has no date of "
            "pangloss_dates, so it could never rule anything out. Give it one (`date: Date`, or the trait "
            "`Dateable`)",
        )


def check_meta() -> None:
    """(`ModelRegistry.after_finalise`, when the fields of every class are known) refuse what an `ExpectationMeta`
    cannot mean, by the name of the class that says it"""
    for name, model in sorted(ModelRegistry._model_dict.items()):
        if isclass(model) and SLOT in declared_slots(model):
            _check_declared(name, model, getattr(model, SLOT))
    for name, model in document_classes():
        meta = expectation_meta(model)
        if meta is not None and meta.excludes:
            _check_fields(name, model, meta)


def install() -> None:
    if check_meta not in ModelRegistry.after_finalise:
        ModelRegistry.after_finalise.append(check_meta)


# (done as soon as a model can say it, whether or not the app is installed)
install()


# ---------------------------------------------------------------------------
# The reading
# ---------------------------------------------------------------------------


def node_query(fragments: Any) -> str:
    """The document node `$id`: its class, and whether it (or its head) is deleted"""
    head = fragments.head_of("n", "n_head")
    return f"""
        MATCH (n:PGIndexableNode {{id: $id}})
        WHERE n:Document
        {head.match}
        WITH n, {head.name}
        RETURN n.id AS id, n.type AS type,
            {fragments.deleted(str(head))} OR {fragments.deleted("n")} AS deleted
    """


# The dates the nodes `$ids` hold themselves (by the field), each with the bounds of its start and its end where it
# has them (a period's, a recurrence's)
DATES_QUERY = f"""
    UNWIND $ids AS nid
    MATCH (n:PGIndexableNode {{id: nid}})-[e]->(d:{DATE})
    WHERE NOT coalesce(e.reverse, false)
    OPTIONAL MATCH (d)-[pe]->(p:{DATE})
    WHERE type(pe) IN ['{START}', '{END}'] AND NOT coalesce(pe.reverse, false)
    RETURN nid AS id, type(e) AS field, d.id AS date, d.earliest_fuzzy AS earliest, d.latest_fuzzy AS latest,
        d.precision AS precision, type(pe) AS part, p.earliest_fuzzy AS part_earliest,
        p.latest_fuzzy AS part_latest, p.precision AS part_precision
"""

# The entities of the ids `$ids`: class and label
ENTITIES_QUERY = """
    UNWIND $ids AS eid
    MATCH (v:PGIndexableNode {id: eid})
    RETURN v.id AS id, v.type AS type, v.label AS label
"""


def ruling_query(fragments: Any, dialect: Any, names: Sequence[str]) -> str:
    """The statements that name the entities of `$found` (each `{entity, kept}`: the id to start from, the one it
    counts as) by an edge of `$edges`, directly or through wrappers by the fields of `$held`, of the classes
    `$types`, other than `$own`, not deleted: id, class, the edge, the entity (as kept), the stored path. `names`: the
    classes of a guess not confirmed (`named_entities.unconfirmed`)"""
    from pangloss_cypher.named_entities import (
        HELD_ALL_THE_WAY,
        is_wrapper,
        not_stand_in,
        unconfirmed,
    )

    head = fragments.head_of("t", "t_head")
    tail = f"""
        WITH f, t, edge
        WHERE t.type IN $types AND t.id <> $own
        {head.match}
        WITH f, t, edge, {head.name}
        WHERE NOT ({fragments.deleted(str(head))} OR {fragments.deleted("t")})
        RETURN t.id AS id, t.type AS type, edge, f.kept AS entity,
            {dialect.meta_property("t", "path")} AS path
    """
    return f"""
        UNWIND $found AS f
        WITH f, f.entity AS vid
        MATCH (v:PGIndexableNode {{id: vid}})<-[e]-(t)
        WHERE type(e) IN $edges AND {fragments.forward("e")}{fragments.reference("e")}{unconfirmed("t", names, dialect)}
        WITH f, t, type(e) AS edge
        {tail}
        UNION
        UNWIND $found AS f
        WITH f, f.entity AS vid
        MATCH (v:PGIndexableNode {{id: vid}})<-[e3]-(y)
        WHERE type(e3) IN $held AND {fragments.forward("e3")}{fragments.reference("e3")}
            AND {is_wrapper("y")} AND {not_stand_in("y")}{unconfirmed("y", names, dialect)}
        MATCH held = (y){dialect.through_wrappers("w", backwards=True)}(x)
        WHERE {HELD_ALL_THE_WAY} AND {not_stand_in("x")}
        MATCH (x)<-[e2]-(t)
        WHERE type(e2) IN $edges AND {fragments.forward("e2")}
        WITH f, t, type(e2) AS edge
        {tail}
    """


def _known(precision: Any, earliest: Any, latest: Any) -> tuple[int, int] | None:
    if precision == UNKNOWN or earliest is None or latest is None:
        return None
    return int(earliest), int(latest)


async def dates_of(
    tx: Any, ids: Iterable[str]
) -> dict[str, dict[str, tuple[tuple[int, int] | None, Lasting | None]]]:
    """Of each node of these ids, by the field of each date it holds itself: its widest bounds (None where it is only
    unknown), and when it starts and ends (a period's or a recurrence's by its start and its end)"""
    ids = sorted(set(ids))
    if not ids:
        return {}
    rows: dict[tuple[str, str, str], dict[str, Any]] = {}
    result = await tx.run(DATES_QUERY, ids=ids)
    async for r in result:
        key = (str(r["id"]), str(r["field"]), str(r["date"]))
        row = rows.setdefault(
            key, {"bounds": _known(r["precision"], r["earliest"], r["latest"])}
        )
        if r["part"] is not None:
            row[str(r["part"])] = _known(
                r["part_precision"], r["part_earliest"], r["part_latest"]
            )
    found: dict[str, dict[str, tuple[tuple[int, int] | None, Lasting | None]]] = {}
    for (id, field, _), row in sorted(rows.items()):
        bounds = row["bounds"]
        if START in row or END in row:
            lasting = Lasting(row.get(START), row.get(END))
        else:
            lasting = None if bounds is None else Lasting.point(*bounds)
        if bounds is None:
            lasting = None
        found.setdefault(id, {})[field] = (bounds, lasting)
    return found


def span_of(
    dates: Mapping[str, tuple[tuple[int, int] | None, Lasting | None]],
    fields: Sequence[str],
) -> Span | None:
    """A statement's span: the widest bounds of its dates of these fields (none only unknown)"""
    bounds = [dates[field][0] for field in fields if field in dates]
    return widest(Span(*each) for each in bounds if each is not None)


def lasting_of(
    dates: Mapping[str, tuple[tuple[int, int] | None, Lasting | None]],
    fields: Sequence[str],
) -> Lasting | None:
    """When a statement that rules out starts and ends, of its dates of these fields; None where it has none known"""
    held = [dates[field][1] for field in fields if field in dates]
    if not held or any(each is None for each in held):
        return None
    return together(each for each in held if each is not None)


def asserted(path: Sequence[Any], type: str) -> bool:
    """Whether a statement of this stored path (and class, for a head) is asserted by the walk (`veridical == 1`):
    only such a statement rules anything out (a birth that is denied, "perhaps", or ordered does not)"""
    from pangloss_models import spaces

    path = list(path)
    return spaces.signature(path, head=type if not path else None).veridical == 1


def _is_identification(type: Any) -> bool:
    base, model = _model(IDENTIFICATION), _model(str(type)) if type else None
    return base is not None and model is not None and issubclass(model, base)


async def named_by(
    tx: Any, rows: Mapping[str, Iterable[str]]
) -> dict[str, dict[str, tuple[str, bool]]]:
    """For each node of `rows` (the edges to follow), the entities it names by those edges, real ones only, each as
    the one kept: by the id kept, `(edge, one_of)`, `one_of` where it is named only as one of several alternatives of
    an identification (on every way it is named)"""
    from pangloss_core import backend
    from pangloss_cypher.named_entities import (
        entities_query,
        held_fields,
        stand_in_classes,
        survivors,
    )
    from pangloss_models import hooks

    asked = [{"id": id, "edges": sorted(set(edges))} for id, edges in rows.items()]
    asked = [row for row in asked if row["edges"]]
    if not asked:
        return {}
    current = backend.current()
    query = entities_query(
        current.fragments, current.dialect, hooks.unconfirmed_classes(), via=True
    )
    result = await tx.run(
        query, rows=asked, held=held_fields(), stand_ins=stand_in_classes()
    )
    found = [
        (
            str(r["id"]),
            str(r["edge"]),
            str(r["entity"]),
            r["into"],
            r["via"],
            r["via_type"],
        )
        async for r in result
    ]
    kept = await survivors(tx, [(entity, into) for _, _, entity, into, _, _ in found])
    # (the entities under each identification: more than one, and each is only perhaps the one)
    under: dict[str, set[str]] = {}
    for _, _, entity, _, via, via_type in found:
        if via is not None and _is_identification(via_type):
            under.setdefault(str(via), set()).add(kept[entity])
    by_node: dict[str, dict[str, tuple[str, bool]]] = {}
    for node, edge, entity, _, via, _ in found:
        one_of = via is not None and len(under.get(str(via), ())) > 1
        mine = by_node.setdefault(node, {})
        e = kept[entity]
        if e in mine:
            # (named for certain on one way: for certain)
            one_of = one_of and mine[e][1]
        mine[e] = (edge, one_of)
    return by_node


async def read_in(tx: Any, asked: Asked) -> Proposal | None:
    """In an open read transaction: what the guard proposes of the statement `asked` (the module's docstring)"""
    from pangloss_core import backend
    from pangloss_cypher.named_entities import (
        absorbed_into,
        held_fields,
        stand_in_classes,
    )
    from pangloss_models import hooks

    from pangloss_library.expectations import stored_path

    marked = marked_classes()
    fictional_types = fictional_classes()
    if not marked and not fictional_types:
        return None
    model = _model(asked.type)
    if model is None:
        return None
    current = backend.current()
    fragments, dialect = current.fragments, current.dialect

    rows = await (await tx.run(node_query(fragments), id=asked.id)).data()
    if not rows or rows[0]["deleted"]:
        return None

    dates = await dates_of(tx, [asked.id])
    span = span_of(dates.get(asked.id, {}), date_fields(model))
    # (who may rule it out: a class with a rule that covers its class)
    rules = {
        name: [rule for rule in excludes if covers(rule, asked.type)]
        for name, excludes in marked.items()
    }
    rules = {name: found for name, found in rules.items() if found}
    if span is None and not fictional_types:
        return None
    if span is None:
        rules = {}

    mine = (await named_by(tx, {asked.id: entity_fields(model)})).get(asked.id, {})
    if not mine:
        return None
    result = await tx.run(ENTITIES_QUERY, ids=sorted(mine))
    named = {
        str(r["id"]): Named(
            str(r["id"]), str(r["type"]), r["label"], mine[str(r["id"])][1]
        )
        async for r in result
    }
    fictional = [id for id, e in named.items() if e.type in fictional_types]

    found: list[Found] = []
    if rules and named:
        # (the edges each class names its entity by, for each of its rules)
        by_edge: dict[tuple[str, str], list[Excludes]] = {}
        for name, excludes in rules.items():
            ruling = _model(name)
            assert ruling is not None
            for rule in excludes:
                for edge in holders(ruling, rule.entity):
                    by_edge.setdefault((name, edge), []).append(rule)
        absorbed = await absorbed_into(tx, named)
        starts = [
            {"entity": start, "kept": entity}
            for entity in sorted(named)
            for start in [entity, *sorted(absorbed[entity])]
        ]
        result = await tx.run(
            ruling_query(fragments, dialect, hooks.unconfirmed_classes()),
            found=starts,
            edges=sorted({edge for _, edge in by_edge}),
            types=sorted(rules),
            own=asked.id,
            held=held_fields(),
            stand_ins=stand_in_classes(),
        )
        hits: dict[str, tuple[str, list[tuple[str, str]]]] = {}
        async for r in result:
            id, type = str(r["id"]), str(r["type"])
            if not asserted(stored_path(r["path"]), type):
                # (denied, "perhaps", or ordered: it rules nothing out)
                continue
            hits.setdefault(id, (type, []))[1].append(
                (str(r["edge"]), str(r["entity"]))
            )
        if hits:
            ruling_dates = await dates_of(tx, hits)
            theirs = await named_by(
                tx, {id: {edge for edge, _ in pairs} for id, (_, pairs) in hits.items()}
            )
            for id, (type, pairs) in sorted(hits.items()):
                ruling = _model(type)
                assert ruling is not None
                lasting = lasting_of(ruling_dates.get(id, {}), date_fields(ruling))
                for edge, entity in sorted(set(pairs)):
                    one_of = theirs.get(id, {}).get(entity, (edge, False))[1]
                    for rule in by_edge.get((type, edge), ()):
                        found.append(
                            Found(id, type, entity, rule.when, lasting, one_of)
                        )
    return judge(span, named, found, fictional)


async def guard(asked: Asked) -> Proposal | None:
    """(the first of `expectations.proposers`) "impossible" or "possible" of the statement, where the data says so
    (the module's docstring); None where it says nothing. Reads as the server sees it, in one read transaction"""
    if not marked_classes() and not fictional_classes():
        return None
    from pangloss_core import backend

    database = backend.current().database()

    @database.read_transaction
    async def read(tx: Any) -> Proposal | None:
        return await read_in(tx, asked)

    return await read()
