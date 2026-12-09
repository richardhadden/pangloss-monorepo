"""Network graphs for Pangloss (an app: `INSTALLED_APPS += ["pangloss_network"]`): the ego network of an item, read
when it is asked for. A class declares its views (`meta.py`: `_network_meta = NetworkMeta(views=[EgoNetwork(...)])`);
a view's edges come from a source (`source.py`: the `Source` protocol, `Edge`, `Kind`), which the package that owns
the data supplies (`pangloss_derived.network.DerivedEdges`); the walk out from the item, its limits and what it cut
are `walk.py`, with no database in it; `read.py` runs it in one read transaction and reads the nodes' labels;
`api.py` is the route, `GET /api/network/{type}/{id}`; `settings.py` the limits (`NETWORK_MAX_NEIGHBOURS`,
`NETWORK_MAX_NODES`, `NETWORK_MAX_EDGES`). The interface module draws the graph with Sigma.js.
implementation_docs/network.md"""

lazy from pangloss_network.meta import EgoNetwork, NetworkMeta
lazy from pangloss_network.source import Edge, Kind, Source

__all__ = ["Edge", "EgoNetwork", "Kind", "NetworkMeta", "Source", "requires"]

# (it reads the labels of the nodes with Cypher of its own, and gives a source a transaction: `read.py`)
requires = {"cypher"}


def _install() -> None:
    from pangloss_models import hooks

    from pangloss_network import meta, settings

    meta.install()
    # (the settings checked at `initialise()`)
    settings.install()
    # (which classes have a view, told to the interface: it offers the page, and asks the route, only of those)
    if meta.definition_extras not in hooks.definition_extras:
        hooks.definition_extras.append(meta.definition_extras)


_install()
