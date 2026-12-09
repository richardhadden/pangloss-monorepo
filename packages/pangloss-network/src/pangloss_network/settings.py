"""The settings of `pangloss-network`, read from the project's settings object with their defaults
(implementation_docs/network.md, "Limits"):

- `NETWORK_MAX_NEIGHBOURS` (100): the most nodes of the first hop of an ego network. Past it the heaviest are kept.
- `NETWORK_MAX_NODES` (1,000): the most nodes of a graph, the ego among them.
- `NETWORK_MAX_EDGES` (5,000): the most edges of a graph.

Each a whole number of 1 or more. A view may say its own (`EgoNetwork(max_nodes=...)`), and a request may ask for
fewer, never for more. Checked at `initialise()` when the app is installed (`check`)."""

from typing import Any

from pangloss_models import ModelRegistry
from pangloss_models.exceptions import PanglossInitialisationError

from pangloss_network.walk import Limits

DEFAULTS = {
    "NETWORK_MAX_NEIGHBOURS": 100,
    "NETWORK_MAX_NODES": 1000,
    "NETWORK_MAX_EDGES": 5000,
}

WHAT = {
    "NETWORK_MAX_NEIGHBOURS": "the most nodes of the first hop of an ego network",
    "NETWORK_MAX_NODES": "the most nodes of a graph",
    "NETWORK_MAX_EDGES": "the most edges of a graph",
}

APP = "pangloss_network"

__all__ = ["check", "limits", "limits_of"]


def _settings(settings: Any) -> Any:
    if settings is not None:
        return settings
    from pangloss_core import settings as core_settings

    return core_settings.__dict__.get("SETTINGS")


def _number(name: str, settings: Any) -> int:
    value = getattr(_settings(settings), name, DEFAULTS[name])
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise PanglossInitialisationError(
            f"{name} is a whole number of 1 or more ({WHAT[name]}), not {value!r}"
        )
    return value


def limits(settings: Any = None) -> Limits:
    """The project's limits"""
    return Limits(
        neighbours=_number("NETWORK_MAX_NEIGHBOURS", settings),
        nodes=_number("NETWORK_MAX_NODES", settings),
        edges=_number("NETWORK_MAX_EDGES", settings),
    )


def limits_of(view: Any, settings: Any = None) -> Limits:
    """The limits of a view: its own where it says one, else the project's"""
    project = limits(settings)
    return Limits(
        neighbours=getattr(view, "max_neighbours", None) or project.neighbours,
        nodes=getattr(view, "max_nodes", None) or project.nodes,
        edges=getattr(view, "max_edges", None) or project.edges,
    )


def check() -> None:
    """(`ModelRegistry.after_finalise`) a project with this app installed has its settings checked at
    `initialise()`"""
    settings = _settings(None)
    if APP not in list(getattr(settings, "INSTALLED_APPS", None) or []):
        return
    limits(settings)


def install() -> None:
    """(`pangloss_network._install`)"""
    if check not in ModelRegistry.after_finalise:
        ModelRegistry.after_finalise.append(check)
