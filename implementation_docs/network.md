# Network graphs (`pangloss-network`) ✅

The ego network of an item: the item, what is one edge from it, what is two, and the edges between them, drawn with
[Sigma.js](https://www.sigmajs.org/) 4 on a page of its own. Built 2026-12-08 from [the plan](network-graph-plan.md),
which has the measurements and the decisions; where the build differs from it, the plan says so under "As built".

An app: `INSTALLED_APPS += ["pangloss_network"]`, `requires = {"cypher"}` (it reads the labels of the nodes with
Cypher of its own, and gives a source a transaction). It depends on `pangloss-core` and `pangloss-models`. It knows
nothing of what a graph is of: the edges come from a **source**, which the package that owns the data supplies. The
one source so far is `pangloss_derived.network.DerivedEdges` (derived edges), an extra of `pangloss-derived`
(`pangloss-derived[network]`); `pangloss-network` does not import `pangloss-derived`.

**Nothing is stored.** A graph is read when it is asked for, as its reader may see it, so it cannot be stale. That
this is fast enough was measured before anything was built ([the plan](network-graph-plan.md#can-it-be-read-live)),
and again on the read as built, on Memgraph with 1.96 million nodes: 24 to 97 ms for nine people in ten, and 80 to
370 ms for the densest with the default limits ([As built](network-graph-plan.md#as-built)). Not timed on Neo4j.

## The parts

```
a source of edges          knows one kind of graph; answers "the edges at these nodes"      (its own package)
        │
the walk                   hops, limits, what was cut; pure, no database                    walk.py
        │
the read                   one read transaction: the item, the walk, the nodes' labels      read.py
        │
GET /api/network/...       the graph as JSON                                                api.py
        │
the page                   /network/:type/:id: the legend, the graph, the panel, the list   interface/
        │
the drawing                Sigma, graphology, ForceAtlas2; knows only nodes and edges       interface/src/sigma.ts
```

## Declaring a view ✅

```python
from pangloss_derived.network import DerivedEdges
from pangloss_network import EgoNetwork, NetworkMeta


class Person(Entity):
    _network_meta = NetworkMeta(
        views=[
            EgoNetwork("relations", source=DerivedEdges(types=[family, social]), hops=2, default=True),
        ]
    )
```

- `NetworkMeta(views=[...])`, a [meta slot](meta-slots.md). A subclass has its parent's views unless it says its own.
- A view is an object of a kind of view. `EgoNetwork` is the one kind; another kind (the whole graph of a type of
  rule, a path between two items) would be another class, with no change to the meta.
- `EgoNetwork(name, source=, hops=2, default=False, max_neighbours=None, max_nodes=None, max_edges=None)`. The name
  is in the address (lower-case letters, digits, `-`, `_`) and is translated by the interface as
  `network_view_<name>`. `hops` is 1 to 3. The default view is the one that says so, else the first.
- **Refused at `initialise()`**, each a `PanglossMetaError` by the name of the class: the slot on anything but a
  class of entities or documents (a trait is refused: the classes that have it say their own); views that are not a
  list of views; a bad name; two views of one name; two defaults; `hops` out of range; a limit that is not a whole
  number of 1 or more; a source that is not one; and whatever the source itself refuses.
- Exported to the interface through `hooks.definition_extras` as `extras.network` (each view's `name`, `kind`,
  `hops`, `default`), so the link and the page are offered only where there is a view.
- **A view is not data**: no migration.

The views are checked last of what happens at `initialise()`, because a source reads what its own package made
there (the derived classes). The module of a source calls `pangloss_network.meta.install()` when it is imported,
after its package's hooks are in place, which moves the check behind them.

## A source ✅

A small protocol (`pangloss_network.Source`), each method given the class the view was declared on (`owner`):

```python
class Source(Protocol):
    def check(self, owner: type) -> None: ...                       # at initialise(); raises PanglossMetaError
    def kinds(self, owner: type) -> Sequence[Kind]: ...              # the kinds of edge, in the order listed
    async def edges_at(self, tx, owner, ids, kinds, see_unpublished) -> Sequence[Edge]: ...
```

- `Kind(name, directed=True, source="")`. `source` is a word for which source it is of (`"derived"`), by which an
  interface module tells the edges it can say more about.
- `Edge(source, target, kind, directed, count, weight, status, ids)`: **one for each pair of nodes and kind,
  complete**: every stored edge of that kind between the two, whichever of them was asked. The walk relies on it (a
  pair found from each end is one edge). `count` is how many stored edges it stands for, `ids` the first of them.
- A source leaves out, in its own query, an end it does not mean to be drawn (another class, a deleted item).
- **Optional: `degrees_at`**, with the arguments of `edges_at`, answering `{id: count}`: how many different nodes
  each node asked has an edge to. Asked of the last hop's nodes by the route of the degrees (below). A source
  without it is counted from its `edges_at` (`pangloss_network.source.degrees_at`), which reads every edge to count
  them. `DerivedEdges` has one.

### Derived edges ✅

`DerivedEdges(types=[...], classes=[...])` in `pangloss_derived/network.py`:

- `classes`: derived classes, by name (the models' module cannot import the `derived.py` that declares them) or
  themselves. Each must exist and have both ends able to hold the view's class, or it is refused.
- `types`: types of rule (`RuleType`s or names). Every class a rule of one of them derives, of those both of whose
  ends can hold the view's class; the others (person to group) are passed over.
- Both: the two together. Neither: every derived class between two of the view's class.
- Refused where nothing is left. A kind is a derived class; it has a direction unless the class is symmetric.

The edges are those **between two items of the view's class** (and its subclasses): a view on `Person` draws persons,
and a group is never a node. A node is asked only at the two fields that are the edge (`pg_subject`, `pg_object`),
never where it qualifies one. What a reader sees is `fragments.derived_visible`, the one rule of every read of
derived edges: a document deleted or unpublished takes what it alone justifies out of the graph at once, before the
worker has run, and an edge of a person merged into another is not there until the worker has moved it. `weight` is
the stored number of justifications and `status` the stored one (several edges of one line summed by
`status.summed`), as a list of derived edges shows them.

## The walk ✅

`walk.py`, pure. At each hop the edges at the nodes found last are asked for, once for all of them; the nodes at
their other ends are the next hop.

- **Which edges are in the graph**: those between two kept nodes, of the edges that were read. The edges at the last
  hop's nodes are never asked for, so an edge between two of them is not there (decision 3 of the plan: ten times the
  read, and a ball of a drawing).
- **Limits**, in this order. The first hop is cut to `neighbours`, the heaviest kept (by the weight of the edges that
  lead to a node, then by id, so the same graph is cut the same way every time). The nodes in all are cut to `nodes`
  the same way. A node a limit left out stays out: it does not come back a hop later by way of another. Last the
  edges are cut to `edges`, those nearest the item first, then the heaviest, and a node left with no way to the item
  goes with them.
- **`cut`** says, for each limit that left something out, `{shown, of}`.
- **`degree`**: how many nodes a node has an edge to in the whole graph, before any cut. Known for the nodes whose
  edges were asked for (all but the last hop), so a node drawn with two edges can say it has two hundred.
- **`ties`** (off unless asked): the edges at the last hop's nodes are read as well, and those between two kept
  nodes are kept; no node is found by them. With one hop that is an ego network in the usual sense (the item, what
  it is connected to, and the ties among those), and the degree of every node is known. It is what the page asks to
  add one node's own network to a graph already drawn; the page's own graph does not ask it (decision 3).

## Limits ✅

`NETWORK_MAX_NEIGHBOURS` (100), `NETWORK_MAX_NODES` (1,000), `NETWORK_MAX_EDGES` (5,000): whole numbers of 1 or more,
checked at `initialise()` when the app is installed. A view may say its own; a request may ask for fewer.

## The route ✅

```
GET /api/network/{type}/{id}
    ?view=NAME                 another of the class's views
    ?hops=N                    fewer hops than the view's
    ?kinds=A,B                 only these of the view's kinds
    ?max_neighbours=N  ?max_nodes=N  ?max_edges=N      lower limits
    ?ties=true                 also the edges among the nodes of the last hop
```

It answers `{ego, type, view, hops, nodes, edges, kinds, available, cut, limits}`: each node `{id, type, label, hop,
degree}`, by hop and then by label; each edge `{id, source, target, kind, directed, count, weight, status, ids}`;
`kinds` the kinds read and `available` all the view's.

- **404**, the same for each: no such class, a class with no view, no view of that name, an id that is not there or
  not of the class, an item the reader may not see. A subclass's item is answered at its parent class too.
- **422**: more hops or a higher limit than the view's, a kind the view does not have, an unknown parameter.
- Anyone may read it. One read transaction; it writes nothing. A node is in the answer only if the reader may read
  its label (`fragments.listed`).

```
GET /api/network/{type}/{id}/degrees        the same parameters, but ties
```

It answers `{ego, view, degrees}`: for each node of that network whose `degree` is null (the last hop's), how many
nodes it has an edge to in the whole graph. The same walk again, then one count (`read.last_degrees`); the same 404
and 422s. It is a route of its own so that a page does not wait for it: the page asks it once the graph is drawn.

Measured 2026-12-09 on Memgraph with 1.96 million nodes, default limits, best of four, beside the network's own
read (which the route repeats: the count itself is 8 to 190 ms for 50 to 950 nodes):

| Ego (by degree) | The network | Its degrees | Nodes counted |
|---|---|---|---|
| median (7) | 16 ms | 20 ms | 51 |
| 90th percentile (50) | 77 ms | 256 ms | 949 |
| 99th (164) | 599 ms | 573 ms | 49 |
| 99.9th (256) | 644 ms | 846 ms | 899 |
| the most (600) | 82 ms | 274 ms | 899 |

In that data nearly every node of the last hop has more than is shown (945 of 949). **The count's query asks the
class of the other end after reaching it, not in the pattern**: with the label in the pattern Memgraph started from
every node of the class, and 51 nodes took 178 seconds. Not timed on Neo4j.

## The interface ✅

An interface module with dependencies of its own, the first to have any: `sigma` 4.0.6, `graphology` 0.26.0,
`graphology-layout-forceatlas2` 0.10.1 (and `graphology-types`). A project's interface installs them with the rest
(a module is an npm workspace of it). **Not with `pangloss interface dev --link`**, which runs modules where they
are, with no `node_modules`: install them in the module's folder by hand for that.

- **The link** (`consoleActions.Network`): "Network" in the console of the page of an item whose class has a view.
- **The page**, `/network/:type/:id` (`?view=`, `?hops=`, `?kinds=`, `?open=`, `?ego=off`):
  - the head: "Network of" and the item's chip; menus, each after its caption, of the view (where there are several)
    and of how many steps;
  - the legend: each kind of edge with its line and colour. It is also the filter: a kind turned off is left out of
    the read (the address says which are read), and the last one cannot be turned off;
  - what a limit left out, in words;
  - the graph, and beside it, when something is selected, a panel: a node with its chip, how far it is, how many it
    is connected to in all, its edges here and "Centre the network here"; a line with its kind, its two ends, how
    many stored edges it stands for, and what the module that owns the edges says of it;
  - **the same graph as a list** under it, by how far from the item: each a chip with the kinds of its edges, a
    button that shows it in the graph and a link to its own network. It is what the server renders, what is read
    where the graph cannot be drawn, and what a test can assert.
- **Without the item itself** (2026-12-09): after the kinds, the legend has the item (its dark dot and its label),
  a button that leaves it out of its own network and brings it back (`?ego=off`, replaced in the address). Left
  out, the item and its edges are not drawn, not counted and not listed in the panel (`network.ts`: `withoutEgo`):
  what is left is what its neighbours are to each other, and one that had an edge to it alone stays, with none.
  Only what is shown changes: the same network is read, the list is still by how far each is from the item, and
  which nodes have a plus is still worked out with it. Brought back, it is drawn in the middle again.
- **Opening a node** (2026-12-09; only this kind of view): a node that may have more than is shown has a **plus**
  drawn in it. Selected, it has a small button of the same sign beside it in the graph ("Add the connections from
  here"; the panel has the same): it reads the node's own network (one hop,
  `?ties=true`, the page's view and kinds) and add it to the graph: the nodes and edges of both, each once
  (`network.ts`: `merged`). It then has a **minus**, and the same button takes its network out
  again, with any that were opened from nodes only it brought. The address keeps which are open (`?open=` and the
  ids, replaced, not added to the history), so the server renders the same graph and its list. Rules:
  - the item the page is of has no sign: its network is the graph;
  - a plus only where there is more: a node whose `degree` is greater than the number of nodes it has an edge to
    here. It counts nodes, not lines: a node all of whose neighbours are shown has none, though a line among them
    may be missing. After an opening, the degree of everything it brought is known;
  - the page's last hop has no degree in the network, so the page asks the route of the degrees in the browser,
    once the network has come (an effect; not on the server, and not awaited by the page), and those nodes get
    their plus when it answers, with no new layout (the drawing changes the signs in place, and then tells
    Sigma to draw again, `refresh()`: Sigma does not repaint a layer's variable that was changed on the graph). If that read fails,
    each of them has a plus, which may bring nothing;
  - a node of a type without the page's view has none;
  - a node added is as many steps away as the shortest way to it in the graph as merged, and the list has a
    heading for each ("4 steps away");
  - an opened network cut by a limit is said under the legend; one that cannot be read (a 404 or 422: an id in the
    address that is not there) is left out;
  - each network is read once while the page stays (and the reader the same): opening one more reads only that one.
- **The place `networkEdge`** (`slots`; declared in the module's manifest, `places`): a component another module gives is drawn in the panel of a selected line,
  with `{edge, kind, source, target}`; it shows nothing for a kind that is not of its source. `pangloss_derived`
  gives one: each stored edge of the line with its qualifiers (the group of two members) and the rules and
  documents it rests on, as "Why" in the section "Derived" says them.

### The drawing ✅

`interface/src/sigma.ts` is the one file that imports Sigma. It is fetched by a plain `import()` in the browser when
a graph is first shown (not `lazy`: the server never draws it), so no other page has its code. The graph is drawn
inside `<Show when={inBrowser()}>`; Sigma empties its container when killed, so everything Solid draws is beside
the container. Where there is no WebGL 2 the page says so and the list stands in.

- A graphology `MultiGraph` (two kinds between one pair are two lines, drawn apart: `parallelPath: "curved"`). A
  directed kind has an arrow (`extremityArrow`, which is not among Sigma's defaults).
- **Styles, not reducers**: colour, size and opacity are functions of a node's or edge's attributes and its state.
  A node's colour is its model's (`InterfaceMeta(colour=)`, else sky for an entity and green for a document), its
  size by its edges here (in pixels of the screen, `itemSizesReference: "screen"`: Sigma 4's default is the graph's
  units, which a layout stretches; smaller in a graph of many nodes). The item itself is the one dark node, and
  never small. An edge's colour is its kind's, its width by
  its weight (slowly), and it is fainter where its status is something other than asserted.
- **What is lit**: hovering or selecting a node lights it and what it has an edge to, a line its two ends, and the
  rest steps back (`isHighlighted`, which Sigma sums as the graph's `hasHighlighted`).
- **The layout**: each node starts where the graph's shape puts it (the item in the middle, the first hop on a ring,
  the rest beyond the node that leads to them), then ForceAtlas2 moves them in a worker for a time by the size of
  the graph (1.5 to 8 seconds). The item stays in the middle; a node that is dragged stays where it is put. With
  "reduce motion", or no worker, the layout is worked out at once. A graph read again (other kinds or steps, a
  node opened or closed) keeps the nodes it already had where they were, and a new node starts beside the drawn
  node that leads to it, on its far side from the item (`placesBeside`). Positions are not stored.
- **The plus and the minus** are a layer of the node's shader over its colour (`layerMark`, a `FragmentLayer` given
  the node's attribute `mark` as a declared variable of the node primitives), not an image: white, lines a pixel
  and a half at least, not drawn in a node under some ten pixels across; a node that is hovered is made large
  enough to show it. In a layer's GLSL `context.pixelToUV` is one screen pixel as a part of the node's radius;
  `context.pixelSize` is **not** pixels, whatever its comment says.
- **The button beside the selected node** is the page's, not Sigma's: an ordinary button over the canvas (a
  sibling of Sigma's container, so a click on it is no click on the graph), for a selected node with a sign. The
  drawing tells where that node is after every time it draws (`Handlers.onPlace`, from Sigma's `afterRender` and
  `graphToViewport`), and the component moves the button there by its style, not by a signal: it follows the
  layout, the camera and a drag. Two clicks on a node were tried first (2026-12-09) and taken out the same day: to
  tell them from one, every click on a node with a sign had to wait 300 ms before it selected. Two clicks zoom
  again, as Sigma has it.
- The wheel zooms the graph only with Ctrl or ⌘ held, since the page scrolls under it (`gestureTarget: "shared"`).
  Sigma's own notice of that, over the whole graph each time the page is scrolled past it, is off (its three
  messages are empty, and it shows nothing for an empty one); a small line under the graph says how to zoom.
- Sigma follows the window's size only; a `ResizeObserver` tells it when the panel opens beside it.

What was read of Sigma 4's API, from the package itself, is in
[the plan](network-graph-plan.md#the-interface).

## Tests

- The walk, with a made-up source and no database: `tests/test_network_walk.py`.
- The meta, the limits, and the derived source's checks: `tests/test_network_meta.py`,
  `tests/test_network_derived_source.py`.
- The route, the degrees and the derived source on both backends: `tests/live/test_network_route_live.py` (what is in the graph,
  parallel edges as one line, the parameters and refusals, the 404s, a deleted and an unpublished factoid, a merged
  person, a qualifier that is no end, nothing written).
- The module's Vitest: `network.test.ts` (views, addresses, colours, starting places, what the canvas is given, the
  list, a node's own network merged in, the signs, where new nodes start), `NetworkGraph.test.tsx` (with a stand-in for the drawing), `NetworkLink.test.tsx`.
- In a browser: `e2e/test_network.py`, and the page in `e2e/test_dev_mode.py`.

## Not built

- Other sources (entities related through documents, similarity's nearest, a typology's tree) and other kinds of
  view (the whole graph of a type of rule, a path between two items).
- Groups, or anything but the view's own class, as nodes.
- A small graph as a section of the item's page; an image of the graph; time as a filter; positions kept.
- `pangloss interface dev --link` installing a module's own dependencies.
