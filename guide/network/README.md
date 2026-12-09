# Network graphs

`pangloss-network` draws the network of an item: the item, everything one connection away, everything two away, and
the connections between them. It is a page of its own, reached from the item's page, drawn as a graph you can drag,
zoom, filter and click through.

Nothing is prepared or stored for it. A graph is read when the page is opened, so it shows the data as it is at that
moment, and each reader sees only what they are allowed to see.

At present the connections it can draw are **derived relations** (`pangloss-derived`): "of the same group", "lord
of", "gave to", and whatever else your rules derive between two items of one class. So you need
[derived relations](../derived/README.md) first.

## Setting it up

Install both apps (`pangloss-derived` with its extra, `pangloss-derived[network]`, brings `pangloss-network`):

```python
INSTALLED_APPS = [..., "pangloss_derived", "pangloss_network", "my_app", "pangloss_interface"]
```

Then say on a class which network its items have:

```python
from pangloss_derived import RuleType
from pangloss_derived.network import DerivedEdges
from pangloss_network import EgoNetwork, NetworkMeta

family = RuleType("family", "Ties of family")
social = RuleType("social", "Who had to do with whom")


class Person(Entity):
    _network_meta = NetworkMeta(
        views=[
            EgoNetwork("relations", source=DerivedEdges(types=[family, social]), hops=2),
        ]
    )
```

That is all: no migration (a view is not data). Restart the API and the interface. Every person's page now has
**Network** in its console.

## Which connections are drawn

`DerivedEdges` chooses derived classes, and draws those that connect **two items of the class the view is on**. A
view on `Person` draws people; a relation from a person to a group is left out, and a group is never a node.

| You write | It draws |
|---|---|
| `DerivedEdges(types=[family, social])` | Every derived class that a rule of one of those types derives |
| `DerivedEdges(classes=["SameGroup", "LordOf"])` | Those classes |
| both | The two together |
| `DerivedEdges()` | Every derived class between two items of the class |

Name classes by their names, as strings: your `derived.py` imports your `models.py`, so `models.py` cannot import
the classes. Rule types are usually declared in `models.py` already, and can be given as they are.

A mistake is found when the models are initialised, with the names it could have been: a class that does not exist,
one that does not connect two items of the view's class, a view left with nothing to draw.

## More than one view

```python
_network_meta = NetworkMeta(
    views=[
        EgoNetwork("relations", source=DerivedEdges(types=[family, social]), hops=2, default=True),
        EgoNetwork("gifts", source=DerivedEdges(classes=["GaveTo"]), hops=1, max_nodes=200),
    ]
)
```

The page then has a menu of views. A view's name is in the address and must be lower-case letters, digits, `-` or
`_`. Give it words for the menu in your project's `translations/ui.jsonc`:

```jsonc
{ "network_view_gifts": { "en": "Gifts", "de": "Schenkungen" } }
```

`hops` is how far out the view reads: 1, 2 (the default) or 3.

## The page

- **The legend** names each kind of connection with its colour, and an arrow where the kind has a direction. Click
  one to leave it out, and again to bring it back.
- **As far as** chooses fewer steps than the view reads.
- After the kinds, the legend has **the item itself**: click it to leave the item out of its own network, which
  shows how the others are connected to each other without the lines that all lead to it; click again to bring
  it back.
- The item the network is of is the dark node in the middle; the others have the colour of their type.
- **Hover** over a node to light it and what it is connected to. **Click** a node or a line to see it beside the
  graph: a node with its connections here and a link that centres the network on it; a line with the two it
  connects and, for derived relations, the rule and the documents it rests on.
- **A plus in a node** says it is connected to more than is shown (on the outer ring the pluses come a moment
  after the graph, as they are counted apart). **Click** it, then the small plus that appears
  beside it (or "Add the connections from here" in the panel) to add its own connections, and the lines among them, to the graph. It
  then has a **minus**: the same button takes them out again. The address keeps what you opened, so the page
  can be reloaded or sent to someone as it is. The item the page is of has neither sign.
- **Drag** a node to move it; it stays where you put it. The buttons at the top right arrange the graph again and
  show the whole of it. To zoom, hold Ctrl (⌘ on a Mac) and scroll.
- **The list** under the graph is the same network in words, by how far each is from the item. Each row can be shown
  in the graph, or be made the centre of the network.

A line between two people who are connected several times in the same way (members of three of the same groups) is
one line, a little thicker, and the panel says how many it stands for. A fainter line is a connection that is not
simply asserted (a source only reports it, or another source denies it).

Two people who are both two steps from the item are not joined to each other in the graph, even if a relation
between them exists: only the connections of the item and of those one step away are read. Open one of them (its
plus) to add theirs, or centre the network on it.

## Large networks

A drawing of thousands of nodes cannot be read, so three settings limit it:

| Setting | Default | Limits |
|---|---|---|
| `NETWORK_MAX_NEIGHBOURS` | 100 | The nodes one step away |
| `NETWORK_MAX_NODES` | 1000 | The nodes in all |
| `NETWORK_MAX_EDGES` | 5000 | The connections in all |

When a limit leaves something out, the strongest connections are kept (those with the most documents behind them),
and the page says how many are shown of how many. A view can have limits of its own (`max_neighbours`, `max_nodes`,
`max_edges`).

## Over the API

```
GET /api/network/Person/{id}
GET /api/network/Person/{id}?view=gifts&hops=1&kinds=GaveTo&max_nodes=100
GET /api/network/Person/{id}?hops=1&ties=true      # with the connections among those one step away
GET /api/network/Person/{id}/degrees               # how many each node of the outer ring is connected to
```

The answer has `nodes` (each with its `hop` from the item and its `degree` in the whole network), `edges` (each with
its `kind`, `count`, `weight` and the first `ids` of the stored relations it stands for), the `kinds` read, and `cut`
(what each limit left out). Anyone may read it; it shows what that reader may see. Details:
[the reference](../../implementation_docs/network.md#the-route-).

## What it does not do yet

Only derived relations can be drawn, only between items of one class, and only as the network of one item. The
network of a whole type of rule is `pangloss derive graph` ([derived relations](../derived/README.md)).
