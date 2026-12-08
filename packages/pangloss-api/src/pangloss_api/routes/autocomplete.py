"""`/api/autocomplete`: finding existing entities by their label while it is being typed.

    GET /api/autocomplete?q=smi&type=Person&type=Organisation&page=1&page_size=10

`type` (at least one, repeated for more) names entity classes, or traits that only entities have; what
is found is an entity of one of them or of a subclass. Every word of `q` has to occur in the label, or, for a type
with search text (`Searchable`), in the entity's own marked fields or in the names documents give it (each item then
says what else it was found by, `foundBy`; implementation_docs/search-text.md). Without
`q` (or with it blank) the entities of the types are listed, those most used first: what to offer before anything
is typed. Reading is open to everyone, as for the lists. See implementation_docs/autocomplete.md.
"""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from pangloss_models.autocomplete import AutocompleteResults, resolve_entity_types
from pangloss_models import Entity, PanglossUnknownTypeError

from pangloss_api.routes.models import called

# The most items a page may have: it is for a list under a text field
MAX_AUTOCOMPLETE_PAGE_SIZE = 50

router = APIRouter(prefix="/api/autocomplete", tags=["autocomplete"])


@router.get("", response_model=AutocompleteResults, operation_id="autocomplete")
async def autocomplete(
    type: Annotated[
        list[str],
        Query(
            min_length=1, description="An entity class to search; repeat for several"
        ),
    ],
    q: Annotated[
        str,
        Query(
            description="What has been typed: none, for those most used. Each word must be in the label, or (a type "
            "with search text, `Searchable`) in the entity's own marked fields or the names documents give it "
            "(`foundBy`)"
        ),
    ] = "",
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=MAX_AUTOCOMPLETE_PAGE_SIZE)] = 10,
):
    try:
        types = resolve_entity_types(type)
    except PanglossUnknownTypeError as error:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)
        ) from error
    return await called(
        Entity.autocomplete(  # type: ignore
            search_terms=q, types=types, page_number=page, page_size=page_size
        )
    )
