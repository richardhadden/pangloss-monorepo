"""The interface's own endpoint in the API, beyond the REST API of the models.

`pangloss-api` includes the `router` of the `api` module of each installed app. This one is under
`/api/interface`, so that the interface need only pass `/api` on to the API, and has one route,
`GET /api/interface/health`, which says that the API has it. Logging in is the API's own cookie
session (`/api/users/session`), not anything here.
"""

from fastapi import APIRouter

router = APIRouter(prefix="/api/interface", tags=["interface"])


@router.get("/health")
async def health() -> dict[str, str]:
    """That the API has the interface's endpoints"""
    return {"status": "ok"}
