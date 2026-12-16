"""What a class says of the network graphs drawn from its items (implementation_docs/network.md, "Declaring a
view"):

    class Person(Entity):
        _network_meta = NetworkMeta(
            views=[EgoNetwork("relations", source=DerivedEdges(types=[social, family]), hops=2, default=True)]
        )

A view is an object of a kind of view (`EgoNetwork`, the one kind so far: another kind is another class, with no
change to the meta). It has a `name` (in the address, and translated by the interface as `network_view_<name>`), a
`source` of edges (`pangloss_network.source.Source`), how many `hops` out it reads (1 to 3), and limits of its own
where the project's are not wanted. A subclass has its parent's views unless it says its own.

Refused at `initialise()`, each a `PanglossMetaError` by the name of the class that says it: the slot on anything but
a class of entities or documents; `views` that is not a list of views; a name that is not lower-case letters, digits,
`-` and `_`; two views of one name; two default views; `hops` out of range; a limit that is not a whole number of 1
or more; a `source` that is not one; and whatever the source itself refuses (`Source.check`).

A source is checked last of all that happens at `initialise()`: it reads what its own package made there (the
derived classes). So the module of a source calls `install()` when it is imported, after its package's own hooks are
in place, which puts the check after them."""

import dataclasses
import re
from collections.abc import Sequence
from inspect import isclass
from typing import Any, ClassVar

from pangloss_models import ModelRegistry, PanglossMetaError, register_meta_slot
from pangloss_models.meta_options import MetaOptions
from pangloss_models.meta_slots import declared_slots

from pangloss_network.source import Kind, Source
from pangloss_network.walk import MOST_HOPS

SLOT = "_network_meta"

NAME = re.compile(r"[a-z0-9][a-z0-9_-]*")

LIMITS = ("max_neighbours", "max_nodes", "max_edges")

__all__ = [
    "EgoNetwork",
    "NetworkMeta",
    "definition_extras",
    "kinds_of",
    "owner_of",
    "view_of",
    "views_of",
]


@dataclasses.dataclass(frozen=True)
class EgoNetwork(MetaOptions):
    """The item, what is one edge from it, what is two, and the edges between them"""

    name: str
    source: Any
    """Where its edges come from: a `pangloss_network.Source`"""
    hops: int = 2
    default: bool = False
    """The view shown where none is asked for (the first, where none says so)"""
    max_neighbours: int | None = None
    max_nodes: int | None = None
    max_edges: int | None = None
    """Limits of its own, in place of the project's (`NETWORK_MAX_NEIGHBOURS`, `NETWORK_MAX_NODES`,
    `NETWORK_MAX_EDGES`)"""

    kind: ClassVar[str] = "ego"


@dataclasses.dataclass(frozen=True)
class NetworkMeta(MetaOptions):
    views: Sequence[Any] = ()


register_meta_slot(SLOT, NetworkMeta)


def _kind(model: type) -> str | None:
    return getattr(model, "__metatype__", None)


def _model(model: type | str) -> type | None:
    if isinstance(model, str):
        found = ModelRegistry._model_dict.get(model)
        return found if isclass(found) else None
    return model


def owner_of(model: type | str) -> type | None:
    """The class whose own `_network_meta` the class has: itself, or the nearest above it that says one. What a
    source is asked with: a view declared on `Person` is of persons, on whichever subclass's page it is read"""
    found = _model(model)
    if found is None or not isinstance(getattr(found, SLOT, None), NetworkMeta):
        return None
    for cls in found.__mro__:
        if SLOT in declared_slots(cls):
            return cls
    return None


def views_of(model: type | str) -> list[Any]:
    """The class's views (its own, or its parent's), in the order declared; none for a class with no setting"""
    found = _model(model)
    meta = getattr(found, SLOT, None) if found is not None else None
    return list(meta.views) if isinstance(meta, NetworkMeta) else []


def view_of(model: type | str, name: str | None = None) -> Any | None:
    """The view of the class called `name`; with no name, its default view (the one that says so, else the first).
    None where there is none"""
    views = views_of(model)
    if name is not None:
        return next((view for view in views if view.name == name), None)
    return next((view for view in views if view.default), views[0] if views else None)


def kinds_of(model: type | str, view: Any) -> list[Kind]:
    """The kinds of edge of a view of the class, as its source gives them"""
    owner = owner_of(model)
    return [] if owner is None else list(view.source.kinds(owner))


def definition_extras(model: type) -> dict[str, Any]:
    """What the interface is told of a class (`hooks.definition_extras`): `network`, its views (each its name, kind,
    hops and whether it is the default), so that the page is offered, and the route asked, only where there is one;
    nothing for a class with none"""
    views = views_of(model)
    if not views:
        return {}
    chosen = view_of(model)
    return {
        "network": [
            {
                "name": view.name,
                "kind": view.kind,
                "hops": view.hops,
                "default": view is chosen,
            }
            for view in views
        ]
    }


def _check_declared(name: str, model: type, meta: NetworkMeta) -> None:
    # (a trait, which has no kind of its own, is not one either: the classes that have it say their own views)
    if _kind(model) not in ("Entity", "Document"):
        raise PanglossMetaError(
            f"{name}: NetworkMeta is for a class of entities or documents (a graph is drawn from an item that has a "
            f"page), and {name} is not one"
        )
    views = meta.views
    if isinstance(views, (str, bytes)) or not isinstance(views, Sequence):
        raise PanglossMetaError(
            f"{name}: NetworkMeta(views=...) is a list of views (`EgoNetwork(...)`), not {views!r}"
        )
    seen: set[str] = set()
    defaults: list[str] = []
    for view in views:
        if not isinstance(view, EgoNetwork):
            raise PanglossMetaError(
                f"{name}: NetworkMeta(views=...) holds views (`EgoNetwork(...)`), not {view!r}"
            )
        if not isinstance(view.name, str) or not NAME.fullmatch(view.name):
            raise PanglossMetaError(
                f"{name}: the name of a view is in its address: lower-case letters, digits, '-' and '_', starting "
                f"with a letter or digit, not {view.name!r}"
            )
        said = f"{name}: the view {view.name!r}"
        if view.name in seen:
            raise PanglossMetaError(f"{name}: two views are called {view.name!r}")
        seen.add(view.name)
        if view.default:
            defaults.append(view.name)
        if (
            isinstance(view.hops, bool)
            or not isinstance(view.hops, int)
            or not 1 <= view.hops <= MOST_HOPS
        ):
            raise PanglossMetaError(
                f"{said} has hops={view.hops!r}: a view reads 1 to {MOST_HOPS} hops out"
            )
        for limit in LIMITS:
            value = getattr(view, limit)
            if value is not None and (
                isinstance(value, bool) or not isinstance(value, int) or value < 1
            ):
                raise PanglossMetaError(
                    f"{said} has {limit}={value!r}: a limit is a whole number of 1 or more, or None for the "
                    "project's"
                )
        if isclass(view.source) or not isinstance(view.source, Source):
            raise PanglossMetaError(
                f"{said} has source={view.source!r}, which is not a source of edges: an object with `check`, "
                "`kinds` and `edges_at` (`pangloss_network.Source`), such as "
                "`pangloss_derived.network.DerivedEdges(...)`"
            )
    if len(defaults) > 1:
        raise PanglossMetaError(
            f"{name}: one view is the default, not {len(defaults)} ({', '.join(defaults)})"
        )


def check_meta() -> None:
    """(`ModelRegistry.after_finalise`) refuse what a `NetworkMeta` cannot mean, by the name of the class that says
    it, and have each view's source check itself"""
    for name, model in sorted(ModelRegistry._model_dict.items()):
        if not isclass(model) or SLOT not in declared_slots(model):
            continue
        meta = getattr(model, SLOT)
        _check_declared(name, model, meta)
        for view in meta.views:
            view.source.check(model)


def install() -> None:
    """Have the views checked at `initialise()`, after everything registered so far (called again by a source's
    module, so that its package's own work there comes first)"""
    if check_meta in ModelRegistry.after_finalise:
        ModelRegistry.after_finalise.remove(check_meta)
    ModelRegistry.after_finalise.append(check_meta)


# (done as soon as a model can say it, whether or not the app is installed)
install()
