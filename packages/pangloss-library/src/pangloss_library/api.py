"""What the library adds to the server: reading through claims of identity (`pangloss_library.clusters`), and the
expectations of a statement (`pangloss_library.expectations`).

    GET /api/identity/{id}/cluster               the cluster of an entity: those it is said to be the same as, those
                                                 they are said to be the same as, and so on; the claims that join
                                                 them; what to warn of
    GET /api/identity/{id}/cluster?steps=one     only what a statement says of the entity itself

    GET /api/expectations/{type}/{ref}           the expectations of the statement `ref` (its id) of the class `type`
                                                 (its own or one above it): `{statement, classes, expectable,
                                                 expectations}`: the classes of expectation that may cite it, whether
                                                 one may be written of it (its path denies or prescribes it), and each
                                                 expectation the reader may see, newest first, with its statement and
                                                 grounds as references, `changedSinceCited` and `newEvidence`. A 404, the same
                                                 for each, where there is none: no class `type`, an id that is not
                                                 there or not of `type`, a statement the reader may not see, a class
                                                 no expectation may cite. It writes nothing

Reading is open, and sees what the reader sees: a claim in a deleted document, or in one not published for a reader
who is not logged in, joins nothing; an expectation the reader may not see is not listed. An expectation is written
by the ordinary `POST /api/NAME` of the project's class below `Expectation` (logged in, as every write).
"""

from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, status

from pangloss_library.clusters import NoSuchEntity, cluster

identity = APIRouter(prefix="/api/identity", tags=["identity"])
expectations = APIRouter(prefix="/api/expectations", tags=["expectations"])


@identity.get("/{id}/cluster", operation_id="identity_cluster")
async def get_cluster(id: UUID, steps: Literal["all", "one"] = "all") -> dict[str, Any]:
    """The entities joined to this one by statements that say two entities are the same"""
    try:
        found = await cluster(id, steps)
    except NoSuchEntity as error:
        raise HTTPException(status_code=404, detail=str(error)) from None
    return found.to_wire()


def no_expectations(name: str, ref: UUID) -> HTTPException:
    return HTTPException(
        status.HTTP_404_NOT_FOUND,
        detail=f"There are no expectations of a {name} with id {ref}",
    )


@expectations.get("/{model_name}/{ref}", operation_id="expectations_of")
async def get_expectations(model_name: str, ref: UUID) -> dict[str, Any]:
    """How expected a statement that is denied (or prescribed) was, as people judged it"""
    from pangloss_core import backend
    from pangloss_models import Entity, ModelRegistry

    from pangloss_library.expectations import read

    asked = ModelRegistry._model_dict.get(model_name)
    if (
        not model_name.isidentifier()
        or not isinstance(asked, type)
        # (a class of documents, or a trait: not of entities)
        or issubclass(asked, Entity)
    ):
        raise no_expectations(model_name, ref)
    found = await read(str(ref), backend.current().unpublished_visible())
    own = None if found is None else ModelRegistry._model_dict.get(found.statement.type)
    if (
        found is None
        or not isinstance(own, type)
        or not issubclass(own, asked)
        or not found.classes
    ):
        raise no_expectations(model_name, ref)
    return found.as_json()


router = APIRouter()
router.include_router(identity)
router.include_router(expectations)
