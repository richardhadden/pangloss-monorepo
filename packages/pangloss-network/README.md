# pangloss-network

Network graphs for Pangloss. A model class declares a view (`_network_meta = NetworkMeta(views=[EgoNetwork(...)])`):
the item, what is one edge away, what is two edges away, and the edges between them. The edges come from a *source*,
which the package that owns the data supplies (`pangloss_derived.network.DerivedEdges`: derived edges); this package
has the walk, its limits, the route `GET /api/network/{type}/{id}` and the page that draws the graph with Sigma.js.
Nothing is stored: a graph is read when it is asked for, as its reader may see it.

See `implementation_docs/network.md`.
