"""What the app adds to the server (implementation_docs/names.md, "A search by a name"):

    GET /api/names/search?text=John%20Smith&type=Person&type=Group&k=10&profile=who
        the `k` items nearest the name `text` (`by_name.search`), by `profile` (one that weighs the name part; the
        first that does if not given), narrowed to the classes `type` (and those below each; may be given more than
        once): {status, profile, results}, `status` "ok", "pending" (the name part or the profile has not been built)
        or "rebuild_due" (a rebuild is due: the results, if any, are of the vectors in use), `results` the reference
        view of each, as a list gives it, with its `score` (not the cosine of the names: `by_name` says what it is),
        nearest first. What the reader may see, as for the similar route: unpublished documents only to a reader
        logged in. `k` 1 to 100. A search that cannot be made is a 422 whose `error` names why
        (`by_name.NameSearchRefused`: `NoNameProfile`, `UnknownProfile`, `UnknownType`, `NoName`, `KOutOfRange`).

The interface asks it as an item of a named class is made (the module's "Did you mean…?",
`interface/src/components/DidYouMean.tsx`). Reading needs no login.
"""

from typing import Annotated, Any

from fastapi import APIRouter, FastAPI, Query, Request, status
from fastapi.responses import JSONResponse

from pangloss_names.by_name import KOutOfRange, NameSearchRefused

router = APIRouter(prefix="/api/names", tags=["names"])

# The most items a request may ask for (as the similar route's `limit`)
MOST_K = 100


async def refused(request: Request, error: Exception) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        content={"detail": str(error), "error": type(error).__name__},
    )


def configure_app(app: FastAPI, settings: Any) -> None:
    app.add_exception_handler(NameSearchRefused, refused)


@router.get("/search", operation_id="names_search")
async def search_by_name(
    text: Annotated[str, Query(description="The name to search by")],
    types: Annotated[
        list[str] | None,
        Query(
            alias="type",
            description="Only items of these classes of documents or entities (or of a class below one); may be given "
            "more than once",
        ),
    ] = None,
    k: Annotated[int, Query(description=f"How many items, 1 to {MOST_K}")] = 10,
    profile: Annotated[
        str | None,
        Query(
            description="The profile to search by (it must weigh the name part); the first that does if not given"
        ),
    ] = None,
) -> dict[str, Any]:
    """The items nearest a name, as the reader may see them, nearest first, each with its score"""
    from pangloss_core import backend
    from pangloss_vectors import store
    from pangloss_vectors.status import status_of
    from pangloss_vectors.store import RebuildDue
    from pangloss_vectors.views import reference_views

    from pangloss_names.by_name import NotBuilt, profile_for, search

    if not 1 <= k <= MOST_K:
        raise KOutOfRange(f"k must be from 1 to {MOST_K}, not {k}")
    chosen = profile_for(profile)
    see_unpublished = backend.current().unpublished_visible()
    try:
        found = await search(
            text, types=types, profile=chosen, k=k, see_unpublished=see_unpublished
        )
    except NotBuilt:
        return {"status": "pending", "profile": chosen, "results": []}
    except RebuildDue:
        return {"status": "rebuild_due", "profile": chosen, "results": []}
    answer_status = found.status
    if answer_status == "ok":
        state = status_of(await store.states()).profile(chosen)
        if state is not None and state.rebuild_due:
            answer_status = "rebuild_due"
    views = await reference_views([hit.id for hit in found.hits], see_unpublished)
    return {
        "status": answer_status,
        "profile": chosen,
        "results": [
            {**views[hit.id], "score": hit.score}
            for hit in found.hits
            if hit.id in views
        ],
    }
