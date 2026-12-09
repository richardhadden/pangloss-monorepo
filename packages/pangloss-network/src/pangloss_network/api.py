"""What the app adds to the server (implementation_docs/network.md, "The route"):

GET /api/network/{type}/{id}
    the ego network of the item `id` of the class `type` (its own or one above it), by the class's default view,
    as the reader may see it (`read.ego_network`): `{ego, type, view, hops, nodes, edges, kinds, available, cut,
        limits}`.
    Each node has its `id`, `type`, `label`, `hop` (0 for the item itself) and `degree` (how many nodes it has an
    edge to in the whole graph; null where that was not read: the last hop); each edge its `id`, `source`,
    `target`, `kind`, `directed`, `count` (the stored edges it stands for), `weight`, `status` and `ids` (the
    first of those stored edges); `kinds` the kinds of edge read (each its `name`, `directed` and `source`) and `available` all the
        view's; `cut`, for each limit that left something out
    (`neighbours`, `nodes`, `edges`), `{shown, of}`, else null. A 404, the same for each, where there is none: no
    class `type`, a class with no view, an id that is not there or not of `type`, an item the reader may not see.
    Anyone may read it. It writes nothing.

?view=NAME      another of the class's views (a 404 where it has none of the name)
?hops=N         fewer hops than the view's (1 or more; more than the view's is a 422)
?kinds=A,B      only these of the view's kinds of edge (one it does not have is a 422)
?max_neighbours=N, ?max_nodes=N, ?max_edges=N
                lower limits than the view's (1 or more; more than the view's is a 422)
?ties=true      also the edges among the nodes of the last hop, whose `degree` is then known: what the page asks,
                with `hops=1`, to add one node's own network to a graph already drawn

GET /api/network/{type}/{id}/degrees
    with the same parameters (but `ties`): `{ego, view, degrees}`, where `degrees` has, for each node of that
    network whose `degree` is null (the last hop's), how many nodes it has an edge to in the whole graph
    (`read.last_degrees`). One more read, which the network's own route does not make a page wait for: the page
    asks it once the graph is drawn, to know which of those nodes have more than is shown. The same 404 and 422s.
"""

import dataclasses
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status

router = APIRouter(prefix="/api/network", tags=["network"])


def none_for(name: str, ref: UUID) -> HTTPException:
    return HTTPException(
        status.HTTP_404_NOT_FOUND,
        detail=f"There is no network of a {name} with id {ref}",
    )


def _asked_class(name: str) -> type | None:
    from pangloss_models import ModelRegistry

    model = ModelRegistry._model_dict.get(name)
    return model if name.isidentifier() and isinstance(model, type) else None


def _within(name: str, asked: int | None, most: int) -> int:
    if asked is None:
        return most
    if asked > most:
        raise HTTPException(
            422, detail=f"{name} is at most {most} for this view, not {asked}"
        )
    return asked


@dataclasses.dataclass
class _Asked:
    """What a request asks of a view, checked: shared by the route of a network and that of its last degrees"""

    model_name: str
    ref: UUID
    model: type
    view: Any
    hops: int
    limits: Any
    kinds: list[Any]
    available: list[Any]


def _asked(
    model_name: str,
    ref: UUID,
    view: Annotated[
        str | None,
        Query(description="One of the class's views, by name; its default without"),
    ] = None,
    hops: Annotated[
        int | None,
        Query(ge=1, description="How many hops out: at most the view's"),
    ] = None,
    kinds: Annotated[
        str | None,
        Query(
            description="Only these of the view's kinds of edge (names, separated by commas)"
        ),
    ] = None,
    max_neighbours: Annotated[
        int | None,
        Query(ge=1, description="The most nodes of the first hop: at most the view's"),
    ] = None,
    max_nodes: Annotated[
        int | None,
        Query(ge=1, description="The most nodes: at most the view's"),
    ] = None,
    max_edges: Annotated[
        int | None,
        Query(ge=1, description="The most edges: at most the view's"),
    ] = None,
) -> _Asked:
    from pangloss_network import meta, settings
    from pangloss_network.walk import Limits

    asked = _asked_class(model_name)
    chosen = None if asked is None else meta.view_of(asked, view)
    if asked is None or chosen is None:
        raise none_for(model_name, ref)
    most = settings.limits_of(chosen)
    limits = Limits(
        neighbours=_within("max_neighbours", max_neighbours, most.neighbours),
        nodes=_within("max_nodes", max_nodes, most.nodes),
        edges=_within("max_edges", max_edges, most.edges),
    )
    available = list(meta.kinds_of(asked, chosen))
    known = available
    if kinds is not None:
        names = list(
            dict.fromkeys(part.strip() for part in kinds.split(",") if part.strip())
        )
        by_name = {kind.name: kind for kind in known}
        unknown = [name for name in names if name not in by_name]
        if unknown:
            raise HTTPException(
                422,
                detail=f"The view {chosen.name!r} has no kind of edge called {unknown[0]!r}: it has "
                f"{', '.join(by_name) or 'none'}",
            )
        known = [by_name[name] for name in names]
    return _Asked(
        model_name=model_name,
        ref=ref,
        model=asked,
        view=chosen,
        hops=_within("hops", hops, chosen.hops),
        limits=limits,
        kinds=known,
        available=available,
    )


@router.get("/{model_name}/{ref}", operation_id="ego_network")
async def ego_network(
    asked: Annotated[_Asked, Depends(_asked)],
    ties: Annotated[
        bool,
        Query(
            description="Also the edges among the nodes of the last hop (what a page asks to add one node's own "
            "network to a graph already drawn)"
        ),
    ] = False,
) -> dict[str, Any]:
    """The ego network of an item: it, what is one edge away, what is two, and the edges between them"""
    from pangloss_core import backend

    from pangloss_network import read

    found = await read.ego_network(
        asked.model,
        str(asked.ref),
        asked.view,
        asked.hops,
        asked.limits,
        asked.kinds,
        backend.current().unpublished_visible(),
        asked.available,
        ties,
    )
    if found is None:
        raise none_for(asked.model_name, asked.ref)
    return found


@router.get("/{model_name}/{ref}/degrees", operation_id="ego_network_degrees")
async def ego_network_degrees(
    asked: Annotated[_Asked, Depends(_asked)],
) -> dict[str, Any]:
    """How many nodes each node of the last hop of an item's ego network has an edge to: what the network itself
    does not say of them"""
    from pangloss_core import backend

    from pangloss_network import read

    found = await read.last_degrees(
        asked.model,
        str(asked.ref),
        asked.view,
        asked.hops,
        asked.limits,
        asked.kinds,
        backend.current().unpublished_visible(),
    )
    if found is None:
        raise none_for(asked.model_name, asked.ref)
    return {"ego": str(asked.ref), "view": asked.view.name, "degrees": found}
