"""Stored statements read as the verdict's plain data (`maths.Told`; implementation_docs/spaces-and-comparison-plan.md,
step 6.3):

    await read(tx, ids, see_unpublished=...) -> dict[str, maths.Told]

For each id that is a document of a compared class (a head, or nested in one), in an open read transaction:

- `classes`: its class and the compared classes above it, nearest first;
- `fields`: the ids of the entities in each relation field of the class that reaches an entity, identifying or not.
  What is behind wrappers is in the field it is held from, followed through the fields in which wrappers hold what
  they are made for only (`held_fields`: `target`, `contents`, an identification's alternatives), so a wrapper's own
  relation (`InRole.at`) is not on the way. A field is named as it counts for comparison: an identifying field by
  the name `meta.identifying_fields` gives it, any other by the name of the field of the most general compared class
  above it that it narrows (`picture_made` as `made`); a field that narrows none keeps its own name;
- **real entities only** (`entities_query`): no stand-in (a stand-in document is no entity, and no wrapper that is
  a stand-in, `MatchesCriteria`, is on the way), no relation the server computes, nothing below a guess no person has
  confirmed (`hooks.unconfirmed_classes()`, the rule of `pangloss_reconcile.reasons.unconfirmed`), no deleted
  entity; an entity merged into another counts as the one kept (`merged_into` followed to the end:
  `pangloss_cypher.validate_write.survivors_of`);
- the plain values the class names (`CompareMeta(values=...)`), each in `fields` under its own name as one made-up
  member (`maths.value_member`, `'="male"'`; none where the value is none or an empty text), read with the node: an
  enum as its stored value, a `Decimal` by its number;
- `dates`: each field of the class that holds a date of `pangloss_dates` itself, as the date's widest stored bounds
  (`maths.Span`); a date only unknown, or with a bound not stored, gives none;
- `signature`: the walk over its stored path (`pangloss_models.spaces.signature`, with the models' grounds; a head by
  its class);
- `head`: its head's id (its own, where it is a head); `source`: where the head's ground names whose commitment it is
  (`Signature.grounded_by`), the entity in that field of the head (of several, the first by id), and `sources`, every
  entity in it (for showing);
- `prescribed`, where the walk says it is prescribed: of the node holding the innermost space that prescribes, the
  entities of the fields its `Attribution` names (`by`, `to`), its date where it has exactly one date field, and the
  space's `CompareMeta.orientation`. Where only the head's ground prescribes (no space on the path does) there is no
  `Attribution`: `by` is then what the ground's `by` field of the head names, if it names one, `to` none, `at` the
  head's date as above, `orientation` `"after"`. The head itself, under its own ground, has `Prescribed()`.

Not returned: an id that is not there, not a document, not of a compared class, one the reader may not see
(`see_unpublished`: by its head, `fragments.visible`), and one any space of whose path has `CompareMeta(compared=False)`.

At most four statements, whatever the number of ids: the nodes (`NODES_QUERY`), the nodes that hold a space that
prescribes (the same, only when there are some), the entities of every field wanted of every node in one
(`entities_query`), and the chain of merges, only when an entity found is merged into another.

**Liveness** (step 6.7; `Told.liveness`, left None by `read`): of the statements read that are denied or lean against
(`denies`), of a class some `Expectation` of `pangloss-library` may cite, how expected the positive was. In two
parts, since the library's proposers read in transactions of their own: `judged_in` (in the caller's read
transaction, one statement for all: the newest judgement the reader may see of each), then `liveness` (after it: the
proposers asked of those no one judged, `pangloss_library.absences.steps`, the same the library's routes use), and
`lively` puts it on a statement. Nothing where the library is not installed or the project has no class of
expectation."""

import dataclasses
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from pangloss_compare import maths, meta

# (moved to `pangloss_cypher.named_entities`, which `pangloss-library`'s guard of feasibility reads with too; named
# here as they were)
from pangloss_cypher.named_entities import (  # noqa: F401
    HELD_ALL_THE_WAY,
    entities_of,
    entities_query,
    held_fields,
    is_wrapper,
    not_stand_in,
    stand_in_classes,
    survivors,
    unconfirmed,
)

# (the label of every date of `pangloss_dates`, and the precision of one only unknown)
DATE = "Date"
UNKNOWN = "unknown"


def stored_path(value: Any) -> list[Any]:
    """A node's path as a query returns it: a list, or (on a database that cannot hold one, Neo4j) its JSON text; none
    is empty. (The same as `pangloss_derived.status.stored_path` and three others: none of them can be imported
    without an optional package)"""
    import json

    if value is None:
        return []
    if isinstance(value, str):
        return json.loads(value)
    return list(value)


# --- what the models say ----------------------------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class Shape:
    """What is read of a stored node of a class"""

    classes: tuple[str, ...]
    """Its class and the compared classes above it, nearest first"""
    fields: Mapping[str, str]
    """Of each relation field that reaches an entity (the type of its edge): the name it counts as"""
    dates: tuple[str, ...]
    """The fields that hold a date itself"""
    values: tuple[str, ...] = ()
    """The plain fields whose values are compared (`CompareMeta.values`)"""
    decimals: frozenset[str] = frozenset()
    """Those of `values` that hold a `Decimal` (stored as text, compared by its number: `maths.value_member`)"""


def _model(name: str) -> type | None:
    from pangloss_models import ModelRegistry

    found = ModelRegistry._model_dict.get(name)
    return found if isinstance(found, type) else None


def _date_fields(model: type) -> tuple[str, ...]:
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


def _entity_fields(model: type, top: type) -> dict[str, str]:
    from pangloss_models.initialise_models.check_attributions import (
        reaches_an_entity,
    )

    fields = getattr(getattr(model, "_meta", None), "fields", None)
    if fields is None:
        return {}
    identifying = {
        holder: name
        for name, holders in meta.identifying_fields(model).items()
        for holder in holders
    }
    above = meta._fields_of(top)
    named: dict[str, str] = {}
    for field, definition in fields.relation_fields.items():
        if not reaches_an_entity(definition):
            continue
        if field in identifying:
            named[field] = identifying[field]
        elif field in above:
            named[field] = field
        else:
            narrowed = sorted(meta._narrowed_by(definition) & set(above))
            named[field] = narrowed[0] if narrowed else field
    return named


class Known:
    """What the models say, worked out once for a read: the shapes of classes as they are asked for, the spaces and
    grounds of the walk, the compared classes"""

    def __init__(self) -> None:
        from pangloss_models import spaces

        self.compared = meta.compared_classes()
        self.spaces = spaces.registered_spaces()
        self.grounds = spaces.registered_grounds()
        self._shapes: dict[str, Shape] = {}

    def shape(self, name: str) -> Shape:
        """The shape of a class by its name (of one that is not compared, `classes` is empty)"""
        if name not in self._shapes:
            model = _model(name)
            if model is None:
                self._shapes[name] = Shape((), {}, ())
            else:
                classes = tuple(
                    dict.fromkeys(
                        cls.__name__
                        for cls in model.__mro__
                        if cls.__name__ in self.compared
                    )
                )
                if classes and classes[0] != name:
                    classes = ()
                top = _model(classes[-1]) if classes else model
                setting = meta.compare_meta(model) if classes else None
                self._shapes[name] = Shape(
                    classes,
                    _entity_fields(model, top or model),
                    _date_fields(model),
                    tuple(dict.fromkeys(setting.values)) if setting else (),
                    meta.decimal_fields(model, setting.values)
                    if setting
                    else frozenset(),
                )
        return self._shapes[name]

    def values(self) -> list[str]:
        """The names of the plain fields any compared class compares (what the read of the nodes asks for)"""
        return sorted({field for m in self.compared.values() for field in m.values})

    def compared_path(self, path: Sequence[Mapping[str, Any]]) -> bool:
        """Whether no space of the path leaves what is inside it out (`CompareMeta(compared=False)`)"""
        from pangloss_models.context import SPACE

        return all(
            meta.space_compared(entry["type"])
            for entry in path
            if entry.get("kind") == SPACE and _model(entry["type"]) is not None
        )


# --- the queries -------------------------------------------------------------------------------------------


def nodes_query(fragments: Any, dialect: Any) -> str:
    """The documents of the ids `$ids` the reader may see: id, class, head, stored path, each date it holds itself
    (`[field, earliest, latest, precision]`), and the value of each property of `$values` (`[name, value]`: the plain
    fields compared, `Known.values`)"""
    head = fragments.head_of("n", "n_head")
    return f"""
        UNWIND $ids AS nid
        MATCH (n:PGIndexableNode {{id: nid}})
        WHERE n:Document
        {head.match}
        WITH n, {head.name}
        WHERE {fragments.visible("n", head)}
        RETURN n.id AS id, n.type AS type, n.head_node_id AS head,
            {dialect.meta_property("n", "path")} AS path,
            [(n)-[e]->(d:{DATE}) WHERE NOT coalesce(e.reverse, false) |
                [type(e), d.earliest_fuzzy, d.latest_fuzzy, d.precision]] AS dates,
            [k IN $values | [k, n[k]]] AS values
    """


# --- the read ----------------------------------------------------------------------------------------------


@dataclasses.dataclass
class _Node:
    id: str
    type: str
    head: str | None
    path: list[Any]
    dates: dict[str, maths.Span]
    values: dict[str, Any] = dataclasses.field(default_factory=dict)


def _span(earliest: Any, latest: Any, precision: Any) -> maths.Span | None:
    if precision == UNKNOWN or earliest is None or latest is None:
        return None
    return maths.Span(int(earliest), int(latest))


async def _nodes(
    tx: Any,
    ids: Iterable[str],
    query: str,
    see_unpublished: bool,
    values: Sequence[str] = (),
) -> dict[str, _Node]:
    ids = sorted(set(ids))
    if not ids:
        return {}
    result = await tx.run(
        query, ids=ids, see_unpublished=see_unpublished, values=list(values)
    )
    found: dict[str, _Node] = {}
    async for r in result:
        dates: dict[str, maths.Span] = {}
        for field, earliest, latest, precision in r["dates"]:
            if (span := _span(earliest, latest, precision)) is not None:
                dates[str(field)] = span
        found[str(r["id"])] = _Node(
            str(r["id"]),
            str(r["type"]),
            None if r["head"] is None else str(r["head"]),
            stored_path(r["path"]),
            dates,
            # (no value, or an empty text: nothing said)
            {str(k): v for k, v in r["values"] if v is not None and v != ""},
        )
    return found


@dataclasses.dataclass(frozen=True)
class _Prescriber:
    """The node whose field holds the innermost space that prescribes a statement, and what to read of it"""

    id: str
    type: str
    by: str | None
    to: str | None
    orientation: str


def _prescriber(node: _Node, signature: Any, known: Known) -> _Prescriber | None:
    """Of a statement that is prescribed: the node that prescribes it and which of its fields say by whom and to
    whom (`Attribution`), or, where only the head's ground prescribes, the head and the ground's field. None for a
    head under its own ground"""
    from pangloss_models.markers import attributions
    from pangloss_models.spaces import PRESCRIBES, holds_as_space

    holder: Mapping[str, Any] | None = None
    found: tuple[Mapping[str, Any], Mapping[str, Any]] | None = None
    for entry in node.path:
        if not holds_as_space(entry):
            holder = entry
        elif (
            known.spaces.get(entry["type"], {}).get("fit") == PRESCRIBES
            and holder is not None
        ):
            found = (holder, entry)
    if found is not None:
        holder, space = found
        model = _model(holder["type"])
        attribution = attributions(model).get(holder["field"]) if model else None
        return _Prescriber(
            str(holder["id"]),
            str(holder["type"]),
            attribution.by if attribution else None,
            attribution.to if attribution else None,
            meta.orientation_of(space["type"]),
        )
    if not node.path or signature.prescribed_by is None:
        return None
    head = node.path[0]
    ground = known.grounds.get(head["type"]) or {}
    by = (ground.get("by") or {}).get("name")
    return _Prescriber(str(head["id"]), str(head["type"]), by, None, "after")


async def read(
    tx: Any, ids: Iterable[Any], *, see_unpublished: bool
) -> dict[str, maths.Told]:
    """The stored statements of these ids as plain data, by id (the module's docstring). `see_unpublished`: whether
    the reader may see what is not published (the statements and nothing else are judged by it)"""
    from pangloss_core import backend
    from pangloss_models import hooks, spaces

    current = backend.current()
    fragments, dialect = current.fragments, current.dialect
    known = Known()
    if not known.compared:
        return {}
    node_query = nodes_query(fragments, dialect)
    nodes = await _nodes(
        tx, (str(id) for id in ids), node_query, see_unpublished, known.values()
    )

    statements: dict[str, tuple[_Node, Shape, Any]] = {}
    for node in nodes.values():
        shape = known.shape(node.type)
        if not shape.classes or not known.compared_path(node.path):
            continue
        signature = spaces.signature(
            node.path,
            known.spaces,
            known.grounds,
            head=node.type if not node.path else None,
        )
        statements[node.id] = (node, shape, signature)

    prescribers = {
        id: _prescriber(node, signature, known)
        for id, (node, _, signature) in statements.items()
        if signature.fit == spaces.PRESCRIBES
    }
    # (the dates of those that prescribe: read as any other node, whoever may see them)
    holders = await _nodes(
        tx,
        {p.id for p in prescribers.values() if p is not None} - set(nodes),
        node_query,
        True,
    )
    holders.update(nodes)

    wanted: dict[str, set[str]] = {}
    for id, (_, shape, signature) in statements.items():
        wanted.setdefault(id, set()).update(shape.fields)
        if signature.grounded_by is not None:
            head = signature.grounded_by.head or id
            wanted.setdefault(head, set()).add(signature.grounded_by.field)
    for prescriber in prescribers.values():
        if prescriber is not None:
            wanted.setdefault(prescriber.id, set()).update(
                field for field in (prescriber.by, prescriber.to) if field
            )
    names = hooks.unconfirmed_classes()
    entities = await entities_of(
        tx,
        wanted,
        entities_query(fragments, dialect, names),
        held=held_fields(),
        stand_ins=stand_in_classes(),
    )

    told: dict[str, maths.Told] = {}
    for id, (node, shape, signature) in statements.items():
        mine = entities.get(id, {})
        fields: dict[str, set[str]] = {}
        for edge, name in shape.fields.items():
            if mine.get(edge):
                fields.setdefault(name, set()).update(mine[edge])
        for field in shape.values:
            if field in node.values:
                fields[field] = {
                    maths.value_member(node.values[field], field in shape.decimals)
                }
        source = None
        named: set[str] = set()
        if signature.grounded_by is not None:
            head = signature.grounded_by.head or id
            named = entities.get(head, {}).get(signature.grounded_by.field, set())
            source = min(named) if named else None
        prescribed = None
        if signature.fit == spaces.PRESCRIBES:
            prescribed = _prescribed(prescribers.get(id), holders, entities, known)
        told[id] = maths.Told(
            id=id,
            classes=shape.classes,
            signature=signature,
            fields={name: frozenset(values) for name, values in fields.items()},
            dates={
                field: node.dates[field] for field in shape.dates if field in node.dates
            },
            head=node.head or id,
            source=source,
            sources=frozenset(named),
            prescribed=prescribed,
        )
    return told


def _prescribed(
    prescriber: _Prescriber | None,
    holders: Mapping[str, _Node],
    entities: Mapping[str, Mapping[str, set[str]]],
    known: Known,
) -> maths.Prescribed:
    if prescriber is None:
        return maths.Prescribed()
    named = entities.get(prescriber.id, {})
    holder = holders.get(prescriber.id)
    date_fields = known.shape(prescriber.type).dates
    at = None
    if holder is not None and len(date_fields) == 1:
        at = holder.dates.get(date_fields[0])
    return maths.Prescribed(
        by=frozenset(named.get(prescriber.by, ())) if prescriber.by else frozenset(),
        to=frozenset(named.get(prescriber.to, ())) if prescriber.to else frozenset(),
        at=at,
        orientation=prescriber.orientation,
    )


# --- liveness (step 6.7) -----------------------------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class Liveness:
    """How expected a denied statement's positive was (`how_expected`, a `DegreeStep`), and whether a person judged so
    (`judged`: the newest `Expectation` the reader may see) or it is proposed (`pangloss-library`'s proposers)"""

    how_expected: str
    judged: bool

    def as_json(self) -> dict[str, Any]:
        return {"howExpected": self.how_expected, "judged": self.judged}


def denies(told: maths.Told) -> bool:
    """Whether a statement is denied, or leans against its contents ("perhaps not"), and is not prescribed: what an
    `Expectation` may be of (as `pangloss_library.absences.denied`), and what has a liveness"""
    return not maths.prescribes(told.signature) and maths.stance(told.signature) in (
        maths.DENIES,
        maths.AGAINST,
    )


def _asked(told: Iterable[maths.Told]) -> list[Any]:
    """The denied statements whose class some class of expectation may cite (`absences.statement_classes`), as the
    library's proposers are asked of them; none where `pangloss-library` is not installed or has no such class"""
    from pangloss_compare import settings

    if not settings.library_installed():
        return []
    from pangloss_library.absences import statement_classes
    from pangloss_library.expectations import Asked

    denied = {t.id: t for t in told if denies(t)}
    if not denied:
        return []
    classes = statement_classes()
    return [Asked(t.id, t.type) for t in denied.values() if t.type in classes]


async def judged_in(
    tx: Any, told: Iterable[maths.Told], *, see_unpublished: bool
) -> dict[str, Any]:
    """In an open read transaction: the newest `Expectation` the reader may see of each of these statements that has
    a liveness (`_asked`), by the statement's id (`pangloss_library.absences.judgements`: one statement for all of
    them, none where there is none to ask of). What `liveness` is given"""
    asked = _asked(told)
    if not asked:
        return {}
    from pangloss_library.absences import judgements

    return await judgements(tx, [each.id for each in asked], see_unpublished)


async def liveness(
    told: Iterable[maths.Told], judged: Mapping[str, Any]
) -> dict[str, Liveness]:
    """The liveness of each of these statements that has one, by id: its judgement (`judged`, from `judged_in`), else,
    outside any transaction, what the library's proposers give (`pangloss_library.absences.steps`: one statement at a
    time, each proposer reading in transactions of its own; of at most `absences.MOST` statements, those judged first,
    the rest left with none). Nothing where `pangloss-library` is not installed, has no class of expectation, or none
    of them is denied"""
    asked = _asked(told)
    if not asked:
        return {}
    from pangloss_library.absences import steps

    found = await steps(asked, judged)
    return {
        id: Liveness(step.how_expected, step.judged is not None)
        for id, step in found.by_id.items()
    }


def lively(told: maths.Told, found: Mapping[str, Liveness]) -> maths.Told:
    """The statement with its liveness (`Told.liveness`), where it has one"""
    mine = found.get(told.id)
    return (
        told if mine is None else dataclasses.replace(told, liveness=mine.how_expected)
    )
