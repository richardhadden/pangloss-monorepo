# Network graph view: plan ✅

Written 2026-12-08, and built the same day at the user's word: what there is now is described in
[Network graphs](network.md), and where the build differs from this plan is in [As built](#as-built) at the end. The
plan itself stays as it was written. The measurements in [Can it be read live?](#can-it-be-read-live) are real and
were made before anything was built. The four [decisions](#decisions) it rests on were taken by the user on the day.

## What is wanted

A view of a graph of items, drawn with [Sigma.js](https://www.sigmajs.org/) version 4, built so that it is not tied to
one kind of graph. The first use: on the demo, from a `Person`'s page, the **ego network** of that person over the
derived edges between persons (`pangloss-derived`): the person, everyone one edge away, everyone two edges away, and
the edges between them.

## The answer to the performance question

**The graphs do not have to be made beforehand.** Read live, with the same visibility rule every other read of
derived edges uses, a two-hop ego network is 27 to 75 ms for nine people in ten, and under 0.7 s for the worst hub
with no limit at all. With the limits a drawing needs anyway (it cannot usefully show 15,000 nodes), the worst case
is 70 to 350 ms. Nothing is stored, so nothing can be stale, and who sees an edge is still worked out when it is read.

## Can it be read live?

### What was measured

Memgraph, the scratch database on port 7690 (1.96 million nodes of the demo's models, 60,000 people, 77,000
factoids). Its own derived edges are sparse (40,000 edges, no person with more than 9), which would have flattered
the result, so a dense network was planted beside them, in the stored shape `pangloss-derived` writes
(`PGDerived` node, an edge to each end, `PGJustification` nodes with `evidence` edges to factoids):

- 199,984 edges of one class by preferential attachment (a few people with hundreds of edges);
- 306,000 edges of a second class as 400 cliques of 5 to 250 people, each with a qualifier (the shape of `SameGroup`:
  an army of 250 is 31,000 edges);
- 1 to 3 justifications each, each on 1 or 2 factoids.

After planting: 57,812 people with an edge; mean degree 18.9, median 7, 95th percentile 81, 99th 164, most 600.

The read is three queries in one read transaction, the first two the same query: the edges at a set of entities
(first the ego, then its neighbours), filtered by `fragments.derived_visible`; then the labels of the nodes. Times are
the best of three, measured from Python on the same machine, including the driver and making the JSON. Scripts:
`/tmp/netbench/plant.py`, `bench.py`, `bench2.py` (they may vanish; the planted nodes have `netbench: true`).

### Two hops, edges that touch the ego or a neighbour, no limit

| Ego (by degree) | Nodes | Edges | Time | JSON |
|---|---|---|---|---|
| median (7) | 419 | 420 | 27 ms | 109 KB |
| 90th percentile (50) | 1,418 | 1,761 | 72 ms | 427 KB |
| 99th (164) | 3,508 | 13,445 | 355 ms | 2.6 MB |
| 99.9th (256) | 3,845 | 27,246 | 634 ms | 5.0 MB |
| the most (600) | 14,853 | 19,209 | 657 ms | 4.6 MB |

The time follows the number of edges returned (about 20 to 25 ms for each thousand), not the size of the database.

### What the visibility rule costs

Nothing that can be measured: the same reads with the rule left out took 27, 70, 329, 576 and 620 ms. So there is
no case for a stored "who sees it" flag or for reading the shortcut edges (which cannot say who sees them).

### With limits

The first hop cut to the neighbours with the most justifications, then the nodes in all cut the same way. Each pair
of people is one row for each class (see below).

| Ego | No limit | 100 neighbours, 1,000 nodes | 50 neighbours, 500 nodes |
|---|---|---|---|
| median (7) | 27 ms | 27 ms | 27 ms |
| 90th (50) | 75 ms | 56 ms | 55 ms |
| 99th (164) | 362 ms | 246 ms, 9,052 edges | 144 ms, 5,317 edges |
| 99.9th (256) | 641 ms | 344 ms, 15,345 edges | 201 ms, 8,402 edges |
| the most (600) | 679 ms | 135 ms, 1,418 edges | 69 ms, 579 edges |

The dense cases are people in large cliques: a limit on nodes does not limit the edges among them. So there is a
third limit, on edges (the weakest dropped first), which the numbers above do not have.

### Edges among the second hop

"Two hops" can also mean the whole subgraph among the nodes found: the edges between two people who are both two
steps out. That needs the edges of every second-hop node to be read, most of which lead outside and are thrown
away:

| Ego | Without | With | Edges with |
|---|---|---|---|
| median (7) | 27 ms | 387 ms | 7,574 (from 420) |
| 90th (50) | 72 ms | 1,232 ms | 23,272 (from 1,761) |
| 99th (164) | 355 ms | 3,363 ms | 93,781 |
| 90th, 500 nodes | 56 ms | 561 ms | 3,312 |

Ten to fifteen times slower, and it turns a readable drawing into a ball. Recommended: not in the first build
([decision 3](#decisions)).

### What was not measured

- **Neo4j.** The query uses nothing Memgraph-only, but its planner is another planner. Measured in stage 1.
- **A reader who is not logged in, on dense data they may see.** In the scratch database 99% of factoids are
  unpublished, so such a reader sees almost nothing (2 ms). The rule does the same work for both readers (it walks to
  each justification's evidence either way), so the logged-in times should hold; not shown.
- **The browser**: Sigma drawing 1,000 nodes and 10,000 edges, and the layout settling. Sigma's documentation speaks
  of hundreds of thousands of edges, but that is its claim, not a measurement here. Stage 0 measures it.
- Concurrent readers.

### If it had to be faster later

In order of cost: lower limits; `shortcut=True` edges for a first pass that finds the node set (a visibility pass
still needed after); a stored graph per entity kept by a worker. None is proposed.

## Design

### The parts

```
a source of edges          knows one kind of graph (derived edges); answers "the edges at these nodes"
        │
the walk                   generic: hops, limits, merging; pure, no database
        │
GET /api/network/...       generic graph JSON
        │
NetworkGraph component     generic: Sigma, layout, selection; knows nothing of what the graph is
        │
the ego page               chooses the view, the classes shown, what a click does
```

Each part knows only the one below it through plain data, so a second kind of graph (relations between entities
through documents, a typology, similarity) is a new source and nothing else.

### A package of its own: `pangloss-network`

An app, attached as the others are ([decision 1](#decisions)). The core learns nothing of it.

**Declaring a view** on a model class, in a meta slot:

```python
from pangloss_network import EgoNetwork, NetworkMeta
from pangloss_derived.network import DerivedEdges


class Person(Entity):
    _network_meta = NetworkMeta(
        views=[
            EgoNetwork(
                "relations",                              # its name in the address and the translations
                source=DerivedEdges(types=[social, family, office]),   # or classes=["SameGroup", "LordOf"]
                hops=2,
                default=True,
            )
        ]
    )
```

- `NetworkMeta(views=[...])`. A view has a `name`, a `source`, `hops` (1 to 3; default 2), and optional limits that
  override the settings. Inherited by subclasses as other metas are; a subclass that sets its own replaces it.
- A view is a class of its own kind (`EgoNetwork`) so that another kind (the whole graph of a type of rule, a path
  between two entities) can be added without changing the meta.
- Checked at `initialise()`: a source's own check (a derived class or rule type that does not exist, a class with no
  end that can hold the model: refused, with the names it could be), two views of one name, `hops` out of range.
- `DerivedEdges` names rule types or class names, not the classes: the demo's edge classes are declared in
  `derived.py`, which imports `models.py`.
- Exported to the interface through `hooks.definition_extras` as `extras.network` (the views' names and kinds), so
  the interface offers the page only where there is one and asks no route that would 404.

**A source** is a small protocol, registered by the package that owns the data:

```python
class Source(Protocol):
    def check(self, model: type) -> None: ...                  # at initialise(); raises PanglossModelError
    async def edges_at(self, tx, ids: list[str], reader: Reader) -> list[Edge]: ...
    def describe(self) -> dict: ...                            # the kinds of edge: name, directed, labels
```

`Edge` is plain data: `source`, `target`, `kind`, `directed`, `count` (how many stored edges it stands for),
`weight`, `status`, and `ids` (the stored edges, at most a handful, for "why"). `DerivedEdges` lives in
`pangloss_derived/network.py` and is imported only by a project that uses it; `pangloss-derived` does not come to
depend on the interface, and `pangloss-network` does not import `pangloss-derived`.

`DerivedEdges.edges_at` is the measured query: from each id to the `PGDerived` nodes it is an end of (never a
qualifier), of the view's classes, `fragments.derived_visible`, both ends, one row for each pair and class. A merged
entity is already left out by that rule. `requires = {"cypher"}` on the source's package, as now.

**The walk** (`pangloss_network/walk.py`), pure and tested without a database: given the ego, the hops, the limits
and a function that answers `edges_at`, it asks hop by hop, cuts the neighbours to the limit by weight before asking
of them, cuts the nodes and then the edges in all, and says what it cut:

```json
{"ego": "…", "view": "relations", "hops": 2,
 "nodes": [{"id": "…", "type": "Person", "label": "…", "hop": 1, "degree": 12}],
 "edges": [{"id": "…", "source": "…", "target": "…", "kind": "SameGroup", "directed": false,
            "count": 2, "weight": 5, "status": "asserted", "ids": ["…", "…"]}],
 "kinds": [{"name": "SameGroup", "directed": false}],
 "cut": {"neighbours": {"shown": 100, "of": 164}, "nodes": null, "edges": null}}
```

`degree` is the node's degree in the whole graph where the source can say it cheaply, so that a node drawn with two
edges can show it has two hundred.

**Parallel edges are merged**: two people in three groups are one `SameGroup` line with `count: 3`, not three. Two
classes between one pair stay two lines (Sigma 4 draws parallel edges natively). Of a symmetric class the line has
no arrow.

**The route**: `GET /api/network/{Type}/{id}?view=relations&hops=2&kinds=SameGroup,LordOf`. `hops` and the limits
may be asked lower than the view's, never higher. 404 for an item the reader does not see or a class with no view;
writes nothing. Labels of nodes are read in the same transaction.

**Settings**: `NETWORK_MAX_NEIGHBOURS` (100), `NETWORK_MAX_NODES` (1,000), `NETWORK_MAX_EDGES` (5,000), checked at
`initialise()`. The defaults are from the tables above and are to be set again after stage 0 says what Sigma draws
comfortably.

### The interface

**Dependencies**, in `pangloss-network`'s interface module only (not core, so no page that does not draw a graph
loads them): `sigma` 4.0.6, `graphology` 0.26.0, `graphology-layout-forceatlas2` 0.10.1.

**Sigma only runs in a browser** (its module touches browser APIs when loaded), so it is never imported at the top
of a file that the server renders: the component loads it with a plain `import()` in an effect, as the clipboard bar
is loaded, and draws inside `<Show when={inBrowser()}>`. The server renders the frame and, for a reader without
WebGL or JavaScript, the list described below.

**Sigma 4 as the package has it** (read 2026-12-08 from the type declarations and the built code of `sigma` 4.0.6,
`graphology` 0.26.0 and `graphology-layout-forceatlas2` 0.10.1, unpacked from npm; this replaces what was first read
of the documentation through a summarising fetcher, and corrects it where marked):

- `new Sigma(graph, container, { primitives, styles, settings, customNodeState, customEdgeState, customGraphState,
  nodeReducer, edgeReducer })`. **Styles are an option of their own, not a setting.** It needs WebGL 2.
- `styles: { nodes, edges, stage }`, each a rule or a list of rules. A value is a constant, a binding to an attribute
  (`{ attribute: "size", defaultValue: 10 }`, with `min`/`max` for a number or `dict` for a category), a function
  `(attributes, state, graphState, graph)`, or a conditional (`{ whenState: "isHovered", then, else }`, `whenData`,
  `when`). `DEFAULT_STYLES` already reads `x`, `y`, `size`, `color` and `label` from the attributes.
- State: a node has `isHovered`, `isHighlighted`, `isHidden`, `isDragged`; an edge `isHovered`, `isHighlighted`,
  `isHidden` (and `parallelIndex`, `parallelCount`, kept by Sigma); the graph `hasHovered`, `hasHighlighted`,
  `isDragging`. Set with `setNodeState`, `setNodesState(keys, state)`, `setEdgeState`, `setEdgesState`,
  `setGraphState`; more keys by `customNodeState` and its fellows. Hover is kept by Sigma itself.
- **Arrows and curves are not there by default**: the default primitives are the path `straight`, the path `loop`
  and no extremity. An arrow needs `primitives: { edges: { paths: [pathLine(), pathCurved(), pathLoop()],
  extremities: [extremityArrow()] } }` (from `sigma/rendering`), then the style `head: "arrow"`. Parallel edges are
  spread by the styles `parallelPath: "curved"` and `parallelSpread` (0.25 by default).
- **A size is in the graph's own units by default** (`settings.itemSizesReference: "positions"`); `"screen"` makes
  it pixels. (Not read from the types: found when the first drawing had every node sixty pixels wide.)
- Events: `clickNode`, `enterNode`, `leaveNode`, `clickEdge`, `clickStage` and the like, the payload `{ node }` or
  `{ edge }`. **Edge events are off until `settings.enableEdgeEvents`.**
- **Dragging a node is built in** (`settings.enableNodeDrag`, the events `nodeDragStart`, `nodeDrag`,
  `nodeDragEnd`): no code of mouse captors, as version 3 needed.
- **Sigma follows only the window's `resize`**, not its container's: a container that changes size by itself (a
  panel opening beside it) needs `sigma.resize()` from a `ResizeObserver`.
- `setGraph(graph)`, `refresh()`, `getCamera().animatedReset()`, `kill()` (which empties the container).
- Loading the module touches no browser API (the one use of `navigator` is guarded), so it could be imported on the
  server; it is still loaded by `import()` in the browser, to keep it out of every other page's code.
- ForceAtlas2: the default export is synchronous (`forceAtlas2.assign(graph, { iterations, settings })`,
  `inferSettings(graph)`); `graphology-layout-forceatlas2/worker` exports a supervisor class with `start()`,
  `stop()`, `kill()`, which writes `x` and `y` into the graph as it runs. Both are CommonJS.

**`NetworkGraph`**, the generic component (props: the graph JSON, the ego, colours by type and by kind, `onNode`,
`onEdge`). It:

- builds one graphology graph and keeps it (Sigma's `setGraph` for a new read), and calls `kill()` when it leaves.
  Sigma's `kill()` empties its container, so everything Solid draws (controls, the panel) is beside the container,
  never inside it;
- lays the graph out in the browser: the ego in the middle, hop 1 on a ring, hop 2 outside it as a start, then
  ForceAtlas2 in a worker for a bounded time. Positions are not stored;
- styles by Sigma 4's declarative styles and node/edge state (hover, selected, dimmed), not reducers; node colour is
  the model's `InterfaceMeta(colour=)`, size by degree, the ego ringed; edge colour by kind, width by weight; an
  edge whose status is not `asserted` drawn fainter;
- hover lights a node and its neighbours; a click selects.

**The ego page**, `/network/:type/:id` (a route of the module; [decision 2](#decisions)), reached by a link
in the console of an item's page (`consoleActions`), offered only where `extras.network` has a view:

- the head: the ego as a `ReferenceChip`, and in the bar `MenuSelect`s with captions for the view (where there are
  several) and the hops; the kinds of edge as a legend that is also the filter;
- a selected node: a side panel with its `ReferenceChip` (a link to its page), its edges to the ego, and "Centre on
  this one" (the same page for that node: the address changes, so back works);
- a selected edge: the panel lists the stored edges it stands for, each with its two ends as chips and the "Why" the
  Derived section already shows (the panel asks the source's own route, `GET /api/derived/{Class}/{id}`; what a
  panel shows for an edge is a part the source's module gives through a `slots` place, so the network module
  imports nothing of derived's);
- what was cut is said in words above the graph ("100 of 164 neighbours shown, by number of justifications");
- **the same graph as a list** under it (neighbours by hop, each a chip with its kinds): what the server renders,
  what a screen reader reads, and what a browser test can assert without reading a canvas.

Every fixed string is a slot in the package's `translations/ui.jsonc`, in English, German and French.

### In the demo

`Person._network_meta` as above, over the person-to-person classes: `SameGroup`, `Colleagues`, `NamedTogether`,
`CoParticipants` (symmetric); `LordOf`, `Succeeded`, `GaveTo`, `OrderedToGive`, `ReceivedShare` (directed). Not the
person-to-group classes (`ExpectedWith`, `SaidNotMemberOf`, `PossiblyMemberOf`): their object is a `Group`. Whether
the first build should draw groups as nodes too was [decision 4](#decisions): no. No migration: a meta is not data.

## Stages

Each ends with its tests passing and a pause.

**0. Spike: Sigma 4 in this stack** (a day; thrown away or kept as the start of stage 3). Sigma 4.0.6 inside a Solid
2.0 component in the built, server-rendered interface: client-only load, hydration clean, `kill()` on leaving, the
dev build quiet. Draw the measured worst cases from saved JSON (1,000 nodes with 1,400, 5,000 and 15,000 edges) and
record frame rate, time to first drawing, layout time and the size of the chunk. Outcome: the limits' defaults, and
whether anything in the design has to change. (The exact v4 API was read from the package on 2026-12-08: "Sigma 4
as the package has it", above.)

**1. `pangloss-network`, the Python side.** The package, `NetworkMeta`, `EgoNetwork`, the `Source` protocol, the
walk and its limits, the route, the export, the settings. `DerivedEdges` in `pangloss-derived`. Tests: the walk
pure (limits, merging, what was cut, a made-up source); live tests of the source on both backends (visibility: a
deleted or unpublished factoid hides its edge at once; a merged or deleted person is not a node; a qualifier is not
an end); the route. The benchmark rerun through the real route, and on Neo4j; the numbers into this page.

**2. The demo.** The meta on `Person`, stubs made again, `check_demo`, a line in the demo's table of features.

**3. The interface module.** `NetworkGraph`, the ego page, the console link, the panel, the list, translations.
Vitest for what is not a canvas (the graph built from JSON, colours, the legend's filter, the list, the cut notice);
browser tests for the page loading and hydrating, the canvas being there, a click on a list row recentring, the
link offered only on a class with a view; the page in `e2e/test_dev_mode.py`; a row in `e2e/COVERAGE.md`; the chunk
kept out of other pages (`e2e/test_code_splitting.py`).

**4. Docs.** `implementation_docs/network.md` (✅ as built), `status.md`, a page of the guide, the skill (a new
package and a new meta), and "As built" here where it differs.

Later, not in this plan: other sources (entities related through documents; similarity's nearest; a typology's
tree), other kinds of view (the whole graph of a rule type, paths between two entities), a small graph as a section
on the item's page, an image export (`@sigma/export-image`), time as a filter.

## Decisions

The user's, 2026-12-08, each as recommended.

1. **A new package, `pangloss-network`**, with sources registered by the packages that own the data. Not inside
   `pangloss-derived`, and the component not in `interface-core`.
2. **A page of its own, reached by a link in the console** of the item's page. Not a section on the item's page.
3. **At two hops, the edges that touch the ego or a first-hop neighbour.** Not those among second-hop nodes
   (measured 10 to 15 times slower and far denser).
4. **Persons only** in the demo's first view: the person-to-person classes. Groups are not drawn as nodes.

## As built

2026-12-08. Stages 1 to 4 were built; the description is [Network graphs](network.md). What differs from the plan:

- **No spike (stage 0).** Sigma 4's API was read from the package instead ("Sigma 4 as the package has it"), and the
  page was built and run in the browser tests' Chromium straight away. So **the drawing was not measured at the
  limits** (1,000 nodes with 5,000 edges): the limits' defaults are still those of the read's tables. The largest
  graph drawn in a test is 28 nodes and 328 edges.
- **The benchmark was rerun on the read as built** (2026-12-09: `read.ego_network`, which is the route without
  HTTP, with the demo's models on the same scratch Memgraph of 1.96 million nodes, the planted classes given as the
  view's kinds; the best of four, with making the JSON):

  | Ego (by degree) | No limit | Nodes, edges | The default limits | Nodes, edges |
  |---|---|---|---|---|
  | median (7) | 24 ms | 83, 82 | 26 ms | 83, 82 |
  | 90th percentile (50) | 97 ms | 1,844, 2,857 | 80 ms | 1,000, 2,013 |
  | 99th (164) | 423 ms | 2,870, 15,896 | 290 ms | 247, 5,000 |
  | 99.9th (256) | 749 ms | 3,886, 27,337 | 370 ms | 1,000, 4,809 |
  | the most (600) | 741 ms | 14,853, 19,208 | 81 ms | 1,000, 1,030 |

  As the plan's figures, a little slower without a limit (the keys of the stored edges are collected for the
  panel, and the ends matched by the label of the view's class). The 99th percentile shows what the limit on edges
  does to someone in a large clique: 5,000 of 5,920 lines kept, and with them only 247 of the people. **Nothing was
  timed on Neo4j**: the live tests pass there, which says the query is right, not that it is fast. Nor through
  HTTP, nor with several readers at once.
- **A source's methods are given the class the view was declared on** (`owner`), and are `check`, `kinds` and
  `edges_at(tx, owner, ids, kinds, see_unpublished)`; the plan had `describe()` and a `reader`. A kind says which
  source it is of (`Kind.source`), which is how the derived module knows its own lines.
- **"Persons only" is the source's rule, not a list in the demo**: `DerivedEdges` draws the edges between two items
  of the view's class, so the demo names all four types of rule and the person-to-group classes fall away.
- **Limits asked higher than the view's are a 422**, as hops are (the plan said only "never higher").
- **The route also answers `available`** (all the view's kinds, where `kinds` is those read), `type` and `limits`.
- **The legend filters by reading again** (`?kinds=` in the address), not by hiding lines in the drawing: the list,
  the counts and the limits then all say the same graph. Nodes already drawn keep their places.
- **The colours of the kinds are the page's** (a fixed list by the kind's place in the view), not a prop of the
  graph component, which is given nodes and edges with their colours.
- **Hover and selection light a node's neighbours through Sigma's own state** (`isHighlighted`); no custom state.
- **The item itself is the one dark node, not ringed**: a ring needs another package (`@sigma/node-border`), and
  Sigma's backdrop, tried for it, is a rectangle.
- **Sizes are pixels** (`settings.itemSizesReference: "screen"`). Sigma 4's default is `"positions"`, the graph's
  own units, under which every node was a disc sixty pixels wide once the layout had spread the graph: found by
  looking at a screenshot, which no test had failed on.
- **The drawing was looked at, and timed once**, on a page of its own with made-up graphs (headless Chromium, this
  machine, 2026-12-08): 68 nodes with three kinds of edge, arrows, two kinds between one pair, a selection; and
  1,001 nodes with 3,600 edges, where Sigma's full refresh took 17 ms and the nodes had to be drawn smaller not to
  cover each other. Frame rate while the layout runs, and 5,000 edges, were not measured.
- **A row of the list can be shown in the graph** (a button of its chip), which is also how a test, and a reader
  with no mouse, selects a node.
- **The module's own Vitest covers the logic, the graph component (with a stand-in for the drawing) and the link**;
  the page as a whole is tested in a browser only.
- **`pangloss interface dev --link`** does not install a module's own npm dependencies (this is the first module to
  have any): not built.
