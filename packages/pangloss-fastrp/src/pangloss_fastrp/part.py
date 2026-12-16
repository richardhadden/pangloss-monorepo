"""The graph part (`"graph"`): a vector of each document and entity from what it is joined to, by FastRP over the joined
graph (`maths.py`, by the rules of `maps.py`), read from a Cypher database (`cypher_reader.py`).
implementation_docs/similarity-build-plan.md, step 3.3.

- `rebuild`: the whole graph read into memory (`load_all`), the maths in a thread, a vector for every stop that is
  joined to something (nested documents too), written in pages.
- `refresh`: the heads written and removed (`refresh_ids`). What the maths wants is every stop whose joins may have
  changed: both ends of every join made, lost or reweighted. They are worked out as every stop of the trees of those
  heads (the head and what has its `head_node_id`), every stop those are joined to as they are now **or would be were
  they in** (so a deleted, unpublished or merged item's neighbours are found by the edges it still has), and what the
  heads named before the write (`Changed.before`, which the worker has from the marks: a reference an update
  *dropped* leaves no edge to find it by, and the documents an update replaced are no longer there). The vectors of
  what is now joined to nothing go (`store.remove_vectors`, this part's only); the caller deletes every vector of
  `Changed.removed` (`pangloss_vectors.parts.Refreshed`).
- Past `FASTRP_REFRESH_CAP` nodes a batch is refreshed in groups (`in_groups`): its units (each head written, each
  head removed, each id of `before`) in sorted order, halved on `maths.TooLarge`, each half by itself, down to one
  unit. A stop's answer does not depend on what else is in the centre, so the union of the groups' answers is the
  whole batch's, and exact. All the attempts run on one reader that asks the database for an id at most once
  (`cypher_reader.RememberingReader`, which forgets everything past `REMEMBERED_CAPS` times the cap), so a failed
  attempt's reading is not done again; the nodes it has given (`seen`) are held for one group at a time
  (`refreshed_in_groups`). Only a unit past the cap alone is not exact: a head written gets approximate
  vectors of the stops of its tree, from their joins and the vectors stored of what they are joined to
  (`approximate.py`), written after the exact ones and never in place of one; a head removed or an id of `before`
  is left as it was. Those approximate vectors, and one for each unit left, are reported stale until a rebuild.
- `overlay`: the nodes and edges of a write plan laid over the database, as the write would leave them.
- `unknown`: the same, with the nodes of the plan's unknowns (stand-ins) laid out as entities of their classes and
  every node of the plan taken as published (`unknown_plan`).

**The second part, `"actual"`** (`ActualPart`; implementation_docs/fastrp.md, "The actual network";
implementation_docs/spaces-and-comparison-plan.md, step 5.4): all of the above, on a reader that walks each
document's stored path (`walked`, `walk_of`, `pangloss_fastrp.walk`): a document joins by what the walk says of it,
as a weight on its node (`maths.Node.weight`). Its own vectors (`part=`), idle while no profile weighs it.

numpy is imported only when one of these runs (`maths`), not with the package.
"""

import logging
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import replace
from typing import TYPE_CHECKING, Any, NamedTuple

from pangloss_vectors.parts import Changed, Refreshed, Vector, VectorRow, Writer

from pangloss_fastrp import maps
from pangloss_fastrp.settings import (
    degree_weights,
    dimension,
    liveness_weights,
    refresh_cap,
)

logger = logging.getLogger("pangloss.fastrp")

if TYPE_CHECKING:
    from pangloss_fastrp.cypher_reader import CypherReader
    from pangloss_fastrp.maths import Edge, GraphMaps, Node, Reader
    from pangloss_fastrp.walk import Walk

NAME = "graph"
# (the second part: the actual network, `ActualPart`)
ACTUAL = "actual"


def walk_of(graph: GraphMaps, walked: bool) -> Walk | None:
    """The walk of one rebuild, refresh or overlay (`pangloss_fastrp.walk`): for the second part (`walked`), with the
    degree weights of the settings; for the graph part, one that weighs only what a person has judged
    (`structural`, with the liveness weights), and None where there can be no judgement (`judged.judgeable`: the
    library not installed, or no class of expectation), as before step 8.4"""
    from pangloss_fastrp.judged import judgeable

    classes = judgeable()
    if not walked and not classes:
        return None
    from pangloss_fastrp.walk import Walk

    return Walk(
        graph,
        degree_weights(),
        structural=not walked,
        liveness=liveness_weights(),
        judgeable=classes,
    )


def judgement_signature() -> dict[str, Any]:
    """What a part's signature takes in of the judgements (step 8.4): the classes judged (none: nothing is read)"""
    from pangloss_fastrp.judged import judgeable

    return {"judgeable": sorted(judgeable())}


# (rows given to the writer at a time)
WRITE_PAGE = 1000


def _plain(vector: Any) -> list[float]:
    return [float(x) for x in vector]


async def _write(write: Writer, rows: Sequence[VectorRow]) -> None:
    for start in range(0, len(rows), WRITE_PAGE):
        await write(rows[start : start + WRITE_PAGE])


class _AsIfIn:
    """A reader that gives these nodes as if they were in the graph (not deleted, merged nor unpublished, and of weight
    1 where the walk gave them 0): their joins as they would be, by the edges they have now. (A statement judged
    impossible keeps its id and is out by its weight: the neighbours it had are found so)"""

    def __init__(self, base: Reader, ids: Iterable[str]):
        self.base, self.ids = base, set(ids)

    def nodes(self, ids: Iterable[str] | None = None) -> list[Node]:
        return [
            replace(
                node,
                deleted=False,
                merged_into=None,
                published=True,
                weight=node.weight or 1.0,
            )
            if node.id in self.ids
            else node
            for node in self.base.nodes(ids)
        ]

    def out_edges(self, ids: Iterable[str]) -> Iterable[Edge]:
        return self.base.out_edges(ids)

    def in_edges(self, ids: Iterable[str]) -> Iterable[Edge]:
        return self.base.in_edges(ids)

    def citing(self, ids: Iterable[str]) -> Iterable[str]:
        return self.base.citing(ids)


def changed_stops(
    reader: CypherReader,
    graph: GraphMaps,
    heads: Iterable[str],
    before: Iterable[str] = (),
) -> set[str]:
    """What `maths.refresh` is to be given for a write of these heads: their trees, what those are joined to (as if
    they were in), and `before`"""
    from pangloss_fastrp import maths

    heads = sorted(set(heads))
    tree = set(heads) | set(reader.below(heads))
    found = maths.joins(_AsIfIn(reader, tree), graph, tree)
    return tree | {i for key in found for i in key} | set(before)


WRITTEN, REMOVED, BEFORE = "written", "removed", "before"


class Unit(NamedTuple):
    """What a batch is divided by: a head written, a head removed, or an id of `before` (a stop a head written named
    before). The centre of a group of units is the union of each one's (`changed_stops`)"""

    id: str
    kind: str


def in_groups[U, R](
    units: Sequence[U], attempt: Callable[[Sequence[U]], R | None]
) -> tuple[list[R], list[U]]:
    """`attempt` of all the units, and where it gives None (too large), of each half by itself (the first
    `units[: n // 2]`), and so on down to one unit: what the attempts that succeeded gave, in the order made, and the
    units that failed alone"""
    made: list[R] = []
    alone: list[U] = []

    def tried(group: Sequence[U]) -> None:
        found = attempt(group)
        if found is not None:
            made.append(found)
        elif len(group) == 1:
            alone.append(group[0])
        else:
            half = len(group) // 2
            tried(group[:half])
            tried(group[half:])

    if units:
        tried(units)
    return made, alone


def stale_of(approximate: int, alone: int) -> int:
    """How many vectors a refresh reports stale: the approximate ones written and the units left as they were, and
    never fewer than the units that were past the cap alone. (A head written that is past the cap alone may have
    every stop of its tree answered exactly by another group, and so no approximate row: but what is within reach of
    what it names was refreshed by no group, and is not right until a rebuild.)"""
    return max(approximate, alone)


def refreshed_in_groups(
    reader: CypherReader, graph: GraphMaps, units: Sequence[Unit], cap: int
) -> tuple[dict[str, Any], set[str], dict[str, str], list[Unit]]:
    """(`refresh_ids`, in the thread of its one reader) the units refreshed in groups (`in_groups`): the vectors, the
    stops joined to nothing, the class of each vector's node, and the units past the cap alone. The reader's `seen` is
    cleared before each group and the classes of that group's vectors taken from it after: what a batch reads is
    held by the reader's bound alone, not kept whole until the batch ends"""
    from pangloss_fastrp import maths

    types: dict[str, str] = {}

    def attempt(group: Sequence[Unit]) -> maths.Refreshed | None:
        heads = [u.id for u in group if u.kind != BEFORE]
        named = [u.id for u in group if u.kind == BEFORE]
        reader.seen.clear()
        try:
            found = maths.refresh(
                reader, graph, changed_stops(reader, graph, heads, named), cap
            )
        except maths.TooLarge:
            return None
        types.update((i, reader.seen[i].type) for i in found.vectors)
        return found

    made, alone = in_groups(units, attempt)
    reader.seen.clear()
    # (a stop's answer is the same in every group that reaches it, as each is a rebuild's; should two differ, on
    # a backend whose reads see later commits, the later one stands)
    vectors: dict[str, Any] = {}
    gone: set[str] = set()
    for found in made:
        for i in found.gone:
            vectors.pop(i, None)
        gone = (gone - set(found.vectors)) | found.gone
        vectors.update(found.vectors)
    return vectors, gone, {i: types[i] for i in vectors}, alone


async def refresh_ids(
    ids: Iterable[str],
    write: Writer,
    before: Iterable[str] = (),
    *,
    removed: Iterable[str] = (),
    part: str = NAME,
    walked: bool = False,
) -> Refreshed:
    """Bring the vectors of the part `part` (the graph part's; the second part's with `walked`, which walks each
    document's path, `walk_of`) up to date after a write of the heads `ids` (and of the heads `removed`: deleted, or
    merged into another), writing those that changed with `write` and deleting this part's vectors of the stops now
    joined to nothing. `before`: the stops the heads named before the write, where the write may have dropped a
    reference or replaced its nested documents (see the module). A batch past the cap is refreshed in halves
    (`in_groups`), on one reader that remembers what it read; of a unit past the cap alone, a head written gets
    approximate vectors (`approximately`), and a head removed or an id of `before` is left as it was: those are
    `stale`, one each"""
    from pangloss_vectors import store

    from pangloss_fastrp.cypher_reader import REMEMBERED_CAPS, reading

    written = {str(i) for i in ids}
    units = sorted(
        [Unit(i, WRITTEN) for i in written]
        + [Unit(str(i), REMOVED) for i in removed if str(i) not in written]
        + [Unit(str(i), BEFORE) for i in set(before)]
    )
    if not units:
        return Refreshed()
    graph = maps.graph_maps()
    cap = refresh_cap()
    walk = walk_of(graph, walked)

    vectors, gone, types, alone = await reading(
        graph,
        lambda reader: refreshed_in_groups(reader, graph, units, cap),
        remember=REMEMBERED_CAPS * cap,
        walk=walk,
    )
    rows = [
        VectorRow(of=i, type=types[i], vector=_plain(vector))
        for i, vector in sorted(vectors.items())
    ]
    await _write(write, rows)
    if gone:
        await store.remove_vectors(part, sorted(gone))
    approximated = await approximately(
        [u.id for u in alone if u.kind == WRITTEN],
        write,
        exact=set(vectors) | gone,
        removed=sum(1 for u in alone if u.kind != WRITTEN),
        part=part,
        walked=walked,
    )
    return Refreshed(written=len(rows), stale=stale_of(approximated.stale, len(alone)))


async def approximately(
    heads: Sequence[str],
    write: Writer,
    *,
    exact: Iterable[str] = (),
    removed: int = 0,
    part: str = NAME,
    walked: bool = False,
) -> Refreshed:
    """(Of the part `part`, walked as `refresh_ids` says) past the cap: the stops of the trees of these heads that are in the graph get the approximate vector of
    `approximate.approximate`, from their joins (one ring read) and the stored vectors of what they are joined to;
    those of the trees that are out of it, or joined to nothing, lose theirs. All of them are stale, and so are
    `removed` more (a head removed, or a stop named before, whose neighbourhood is left as it was). The stops of
    `exact` (answered exactly in the same refresh, and written already) are neither written, removed nor counted:
    they are neighbours, by their stored vectors. `written` is 0: these vectors are not right"""
    from pangloss_vectors import store

    from pangloss_fastrp import maths
    from pangloss_fastrp.approximate import approximate
    from pangloss_fastrp.cypher_reader import reading

    if not heads:
        return Refreshed(stale=removed)
    graph = maps.graph_maps()
    known = set(exact)

    def work(
        reader: CypherReader,
    ) -> tuple[set[str], set[str], dict[tuple[str, str], float], dict[str, str]]:
        tree = (set(heads) | set(reader.below(heads))) - known
        found = {node.id: node for node in reader.nodes(sorted(tree))}
        stops = {i for i in tree if graph.is_in(found.get(i))}
        weights = maths.joins(reader, graph, stops) if stops else {}
        return tree, stops, weights, {i: found[i].type for i in stops}

    tree, stops, weights, types = await reading(
        graph, work, walk=walk_of(graph, walked)
    )
    around = {i for key in weights for i in key} - stops
    vectors = approximate(stops, weights, await store.read_part(part, around), graph)
    rows = [
        VectorRow(of=i, type=types[i], vector=_plain(vector))
        for i, vector in sorted(vectors.items())
    ]
    await _write(write, rows)
    gone = sorted(tree - set(vectors))
    if gone:
        await store.remove_vectors(part, gone)
    return Refreshed(stale=len(rows) + removed)


# ---------------------------------------------------------------------------
# An overlay
# ---------------------------------------------------------------------------


async def _resolved(tx: Any, plan: Any) -> tuple[Any, dict[Any, Any], dict[str, str]]:
    """The plan as the write would resolve it (`pangloss_cypher.validate_write.resolved_plan`, which
    `pangloss-reconcile` reads it by too)"""
    from pangloss_cypher.validate_write import resolved_plan

    return await resolved_plan(tx, plan)


def laid_out(
    plan: Any,
    existing: dict[Any, Any],
    urls: dict[str, str],
    published: bool,
    citations: Iterable[str],
    entities: Mapping[str, str] | None = None,
    walk: Walk | None = None,
) -> tuple[list[Node], list[Edge]]:
    """The nodes and forward edges a plan writes (`pangloss_cypher.write_plan.WritePlan`): its head and the nodes below
    it, each with the head's `published`, an entity it creates on reference (one that does not exist yet: its own head,
    published), and an edge for each
    of a relation's names (the field's, and those of the parent fields it subclasses).

    `entities`: nodes of the plan laid out as entities in their place, by id, each with the name of its class (an
    unknown's, `unknown_plan`): a published node of that class, reached by the edges that reach it in the plan, and
    nothing of what it points at, nor of anything below it.

    `walk` (the second part): each node is given the weight the walk says of the path the plan writes in its `meta`
    (`pangloss_cypher.write_plan`: every node below the head has it), the head that of its class"""
    from pangloss_cypher.write_plan import (
        EntityOnReference,
        PlannedNode,
        ReferenceToExisting,
    )

    from pangloss_fastrp.maths import Edge, Node

    citation_types = set(citations)
    entities = entities or {}

    def node(planned: PlannedNode, is_published: bool) -> Node:
        if planned.id in entities:
            return Node(planned.id, entities[planned.id], published=True)
        cites = (
            planned.properties.get("target_id")
            if planned.type in citation_types
            else None
        )
        made = Node(
            planned.id,
            planned.type,
            published=is_published,
            cites=None if cites is None else str(cites),
        )
        if walk is None:
            return made
        path = (
            None
            if planned is plan.head
            else (planned.properties.get("meta") or {}).get("path")
        )
        return walk.weighed(made, path, plan.head.type)

    nodes = {plan.head.id: node(plan.head, published)}
    # (what a node takes from its head: the document's, or that of an entity the plan creates on reference, its own
    # head, which is published)
    head_published = {plan.head.id: published}
    # (the nodes laid out as entities, and what is below them: none of their relations is laid out)
    cut = set(entities)
    edges: list[Edge] = []
    for source, relation, first in plan.walk(existing):
        target = relation.target
        if source.id in cut:
            if isinstance(target, PlannedNode):
                cut.add(target.id)
            elif (
                isinstance(target, EntityOnReference)
                and target.node is not None
                and first
            ):
                cut.add(target.node.id)
            continue
        if isinstance(target, PlannedNode):
            end = target.id
            head_published[end] = head_published.get(source.id, published)
            nodes[end] = node(target, head_published[end])
        elif isinstance(target, ReferenceToExisting):
            end = (
                urls.get(target.value, target.value) if target.is_url else target.value
            )
        else:
            assert isinstance(target, EntityOnReference)
            if target.key in existing:
                end = existing[target.key].id
            else:
                assert target.node is not None
                end = target.node.id
                if first:
                    nodes[end] = node(target.node, True)
                    head_published[end] = True
        properties = dict(relation.edge_properties or {})
        for forward, _ in relation.edges:
            edges.append(Edge(source.id, str(end), forward, properties))
    return list(nodes.values()), edges


async def _overlaid(
    plan: Any, entities: Mapping[str, str] | None = None, *, walked: bool = False
) -> dict[str, list[float]]:
    """The graph vectors of the stops of a write plan laid over the database (`laid_out`), in one read
    transaction, the maths in a thread: of every stop of the plan (`overlay_plan`), or, with `entities`, of those
    nodes alone, every node of the plan taken as published (`unknown_plan`). `walked`: the second part's, the plan's
    nodes and the database's walked (`walk_of`)"""
    from pangloss_core import backend

    from pangloss_fastrp import maths
    from pangloss_fastrp.cypher_reader import in_thread

    graph = maps.graph_maps()
    cap = refresh_cap()
    walk = walk_of(graph, walked)
    database = backend.current().database()

    @database.read_transaction
    async def run(tx: Any) -> dict[str, Any]:
        resolved, existing, urls = await _resolved(tx, plan)

        def work(reader: CypherReader) -> dict[str, Any]:
            head_id = str(resolved.head.id)
            removed: list[str] = []
            if entities is not None:
                published = True
            elif resolved.is_update:
                now = {n.id: n for n in reader.nodes([head_id])}
                published = head_id not in now or now[head_id].published
            else:
                published = bool(resolved.head.properties.get("published", True))
            if resolved.is_update:
                removed = reader.below([head_id])
            nodes, edges = laid_out(
                resolved, existing, urls, published, graph.citations, entities, walk
            )
            if entities is None:
                return maths.overlay(reader, graph, nodes, edges, removed, cap)
            try:
                return maths.overlay(
                    reader, graph, nodes, edges, removed, cap, only=entities
                )
            except maths.TooLarge:
                # (an unknown beside a hub: no graph vector, and the other parts still say theirs)
                logger.warning(
                    "The neighbourhood of the unknowns of %s %s is past FASTRP_REFRESH_CAP (%s): they are "
                    "given no graph vector",
                    resolved.head.type,
                    head_id,
                    cap,
                )
                return {}

        return await in_thread(tx, graph, work, walk=walk)

    return {i: _plain(vector) for i, vector in sorted((await run()).items())}


async def overlay_plan(plan: Any, *, walked: bool = False) -> dict[str, list[float]]:
    """The graph vectors of the stops of a write plan, were it written: of the head, its nested documents and the
    entities it creates on reference (each its own head), as a rebuild after the write would give them; nothing is written. An update replaces what is
    below its head (the nodes of its `head_node_id` now are taken away). A stop joined to nothing has none.
    `walked`: the second part's"""
    return await _overlaid(plan, walked=walked)


def stop_class(type_name: str, graph: GraphMaps) -> str | None:
    """The class an unknown of the class `type_name` is laid out as: itself if the maps know it as a stop; if they
    know it not at all (an abstract class has no nodes, and no kind), the first concrete class of entities below it
    that is a stop, in the order of names; None if there is none, or if the class is out of the graph
    (`FastRPMeta(include=False)`), whose entities have no graph vector"""
    from pangloss_models import Entity, ModelRegistry

    from pangloss_fastrp.maths import STOP

    if type_name in graph.kinds:
        return type_name if graph.kinds[type_name] == STOP else None
    model = ModelRegistry._model_dict.get(type_name)
    if not isinstance(model, type):
        return None
    for name in sorted(graph.kinds):
        below = ModelRegistry._model_dict.get(name)
        if (
            graph.kinds[name] == STOP
            and isinstance(below, type)
            and issubclass(below, model)
            and issubclass(below, Entity)
        ):
            return name
    return None


async def unknown_plan(
    plan: Any, unknowns: Sequence[Any], *, walked: bool = False
) -> dict[str, list[float]]:
    """The graph vector each unknown of a write plan (`pangloss_vectors.parts.Unknown`) would have were an entity of
    its class given in its place and the plan written, by its id; nothing is written. As `overlay_plan`, but:

    - each unknown's node is laid out as a node of its class (`stop_class`: the class itself, or for an abstract
      class the first concrete class of entities below it that is a stop, in the order of names), reached by the
      edges that reach it in the plan; what the stand-in itself points at is left out;
    - **every node of the plan is taken as published**, whatever the head's `published` and `VECTORS_GRAPH_SEES`
      (a new document of a reviewed class is unpublished, and with the default setting its overlay is empty), an
      update's head too (the plan's nodes replace what is below it). The rest of the database is as the setting
      sees it: what is stored knows nothing of other unpublished documents, and this of its own plan only;
    - it gives the vectors of the unknowns alone (one joined to nothing has none), and reads the neighbourhood of
      the unknowns alone; if that is past `FASTRP_REFRESH_CAP` (an unknown beside a hub) they get none, which is
      logged, and nothing is raised: the other parts still say theirs.

    `walked`: the second part's (`walk_of`)"""
    graph = maps.graph_maps()
    entities = {}
    for unknown in unknowns:
        laid = stop_class(unknown.type, graph)
        if laid is not None:
            entities[str(unknown.id)] = laid
    if not entities:
        return {}
    return await _overlaid(plan, entities, walked=walked)


# ---------------------------------------------------------------------------
# The part
# ---------------------------------------------------------------------------


class GraphPart:
    """The part: an object, registered when `pangloss_fastrp` is imported. The second part, `ActualPart`, is this one
    with the walk in its reader (`walked`)"""

    name = NAME
    local = True
    requires: frozenset[str] = frozenset()
    weight = 1.0
    # (whether the reader walks each document's path: the second part's)
    walked = False

    def __repr__(self) -> str:
        return "GraphPart()"

    def dimension(self) -> int:
        return dimension()

    def signature(self) -> str:
        """The maps' signature; and where a person's judgements can be read (step 8.4), the classes judged and
        `FASTRP_LIVENESS_WEIGHTS`, so that a rebuild is due when either changes (without them, as it was)"""
        from pangloss_vectors.parts import signature_of

        judging = judgement_signature()
        if not judging["judgeable"]:
            return maps.signature()
        return signature_of(maps.signature(), judging, liveness_weights())

    def idle(self) -> bool:
        """Whether it computes nothing now (the second part, while no profile weighs it); the graph part never is"""
        return False

    async def rebuild(self, write: Writer) -> int:
        """Every stop's vector, from the whole graph read into memory: the maths in a thread (seconds of numpy)"""
        import asyncio

        from pangloss_fastrp import maths
        from pangloss_fastrp.cypher_reader import load_all

        if self.idle():
            return 0
        graph = maps.graph_maps()
        reader = await load_all(graph, walk=walk_of(graph, self.walked))
        vectors = await asyncio.to_thread(maths.rebuild, reader, graph)
        rows = [
            VectorRow(of=i, type=reader.node[i].type, vector=_plain(vector))
            for i, vector in sorted(vectors.items())
        ]
        await _write(write, rows)
        return len(rows)

    async def refresh(self, changed: Changed, write: Writer) -> Refreshed:
        """The heads written and removed, and what they named before (`refresh_ids`)"""
        if self.idle():
            return Refreshed()
        return await refresh_ids(
            [item.id for item in changed.written],
            write,
            before=changed.before,
            removed=changed.removed,
            part=self.name,
            walked=self.walked,
        )

    async def overlay(self, plan: Any) -> dict[str, Vector]:
        if self.idle():
            return {}
        return dict(await overlay_plan(plan, walked=self.walked))

    async def unknown(self, plan: Any, unknowns: Sequence[Any]) -> dict[str, Vector]:
        """The graph vector of each unknown, an entity of its class laid in its place (`unknown_plan`)"""
        if self.idle():
            return {}
        return dict(await unknown_plan(plan, unknowns, walked=self.walked))


def weighed() -> bool:
    """Whether a profile of the settings (`VECTORS_PROFILES`, or the default) weighs the second part above 0"""
    from pangloss_vectors import store

    return bool(store.profiles_weighing(ACTUAL))


class ActualPart(GraphPart):
    """The second part, `"actual"` (implementation_docs/fastrp.md, "The actual network"): the graph part, but a
    document joins by what the walk says of its path (`pangloss_fastrp.walk`): asserted in full, denied or leaning
    against or neither way not at all, leaning for at the weight of its degree (`FASTRP_DEGREE_WEIGHTS`). At weight
    0 in the default profile, and **idle while no profile weighs it**: a rebuild of it writes nothing, a refresh and
    an overlay give nothing (a registered part is rebuilt and refreshed whether weighed or not, and this one would
    cost what the graph part costs)"""

    name = ACTUAL
    weight = 0.0
    walked = True

    def __repr__(self) -> str:
        return "ActualPart()"

    def idle(self) -> bool:
        return not weighed()

    def signature(self) -> str:
        """The maps' signature, the degree weights, what the walk reads of the models (each space class, each ground
        of a head class), whether a profile weighs it (so that a rebuild is due when one first does), and the classes
        a person's judgement is read of (step 8.4)"""
        from pangloss_models import spaces
        from pangloss_vectors.parts import signature_of

        return signature_of(
            maps.signature(),
            degree_weights(),
            spaces.registered_spaces(),
            spaces.registered_grounds(),
            {"weighed": weighed()},
            *([judging] if (judging := judgement_signature())["judgeable"] else []),
        )


PART = GraphPart()
ACTUAL_PART = ActualPart()


def install() -> None:
    """(`pangloss_fastrp._install`) register the two parts"""
    from pangloss_vectors.parts import register_part

    register_part(PART)
    register_part(ACTUAL_PART)
