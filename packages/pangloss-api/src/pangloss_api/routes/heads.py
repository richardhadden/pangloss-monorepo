"""`POST /api/create-heads`: several Documents and Entities made in one transaction, all of them or none
(`pangloss_models.create_heads`, implementation_docs/companion-documents.md, "Several heads over the API").

The body is `{"items": [{"item": <NAME.Create>, "id": <uuid, optional>}, ...]}`, at most `CREATE_HEADS_LIMIT` (a
setting of the core's, 100) of them, written
in that order: a later one may name an earlier one by the id the request gives it. Each is refused as its own create
would be: of a class that has a `POST /api/NAME` (not abstract, not `create_directly=False`, written by people), its
fields that something else keeps refused, its checks run. What one of them does not pass is a 422 (or the status of
the refusal) at its place in the body, `["body", "items", i, "item", ...]`, and nothing is written. The query is a
create's: `detail`, `created_by` and `toolchain` (an admin's), the instructions of the installed apps, and with
`pangloss-review` `review_status` and `review_assigned_to`, for all of them.
"""

import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Body, HTTPException, Query, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pangloss_core.settings import core_setting
from pangloss_models import (
    ModelRegistry,
    PanglossWriteError,
    create_heads,
    protection_of,
)
from pangloss_models.creators import writing_as
from pangloss_models.merging import noting_resolved
from pangloss_models.protection import changed_fields
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from pangloss_api.dependencies import CurrentUser
from pangloss_api.query import checks_own_parameters
from pangloss_api.routes.models import (
    creatable,
    instructed,
    instruction_parameters,
    instructions_of,
    named_creators,
    refuse_named_toolchain,
    routable_models,
    say_resolved,
)

# Where the route is (`pangloss-review`'s middleware reads a review status on it, as on a model's create)
PATH = "/api/create-heads"


class HeadSent(BaseModel):
    """One head: its `Create`, as `POST /api/NAME` takes it (`type` says the class), and the id it is to have, if the
    request gives it one (a later head of the request names it by that id)"""

    model_config = ConfigDict(extra="forbid")
    item: dict[str, Any]
    id: UUID | None = None


class HeadsSent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # (at most `CREATE_HEADS_LIMIT`, which the route checks: a setting is not there when the class is made)
    items: list[HeadSent] = Field(min_length=1)


router = APIRouter(tags=["create-heads"])


def refused_at(index: int, part: str, message: str) -> HTTPException:
    return HTTPException(
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        detail=[
            {"loc": ["body", "items", index, *part.split(".")], "msg": message, "type": "refused"}
        ],
    )  # fmt: skip


def refuse_too_many(items: list[HeadSent]) -> None:
    """At most `CREATE_HEADS_LIMIT` heads in one request: each is checked and planned in the one transaction, which is
    held while all are written (a few statements for each head: `conformance/test_query_costs.py`). More is a 422 at
    `items`, as pydantic says a list too long, before anything is checked; send several requests, each all or nothing
    by itself"""
    most = core_setting("CREATE_HEADS_LIMIT")
    if len(items) > most:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=[
                {
                    "loc": ["body", "items"],
                    "msg": f"List should have at most {most} items, not {len(items)} (`CREATE_HEADS_LIMIT`)",
                    "type": "too_long",
                }
            ],
        )


def refuse_ids_given(items: list[HeadSent]) -> None:
    """An id beside an item is given only by an admin (decided 2026-12-16): anyone else is refused at the first item
    that has one, before anything is checked or written. (An id inside the item, for a class that may be given one,
    `create_with_id`, is allowed as `POST /api/NAME` allows it)"""
    for index, head in enumerate(items):
        if head.id is not None:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                detail=[
                    {
                        "loc": ["body", "items", index, "id"],
                        "msg": f"items[{index}]: only an admin may give the id of a head beside it",
                        "type": "forbidden",
                    }
                ],
            )


def class_of(index: int, sent: dict[str, Any]) -> Any:
    """The class a head is of, by its `type`: one with a create of its own (`POST /api/NAME`)"""
    name = sent.get("type")
    if not isinstance(name, str):
        raise refused_at(index, "item.type", "Each item says its type")
    model: Any = ModelRegistry.all_models().get(name)
    if model is None or model not in routable_models():
        raise refused_at(
            index, "item.type", f"There is no class called {name!r} to create"
        )
    if not creatable(model):
        raise refused_at(
            index,
            "item.type",
            f"A {name} is not created by itself: its class is abstract, made only as a part of another "
            "document, or made by something other than people",
        )
    return model


@router.post(
    PATH,
    status_code=status.HTTP_201_CREATED,
    operation_id="create_heads",
    openapi_extra=instruction_parameters(),
)
@checks_own_parameters
async def create_heads_route(
    body: Annotated[HeadsSent, Body()],
    request: Request,
    response: Response,
    user: CurrentUser,
    detail: Annotated[
        bool, Query(description="Return the whole HeadViews, not summaries")
    ] = False,
    created_by: Annotated[
        list[str] | None, Query(description="As for a create, for every head")
    ] = None,
    toolchain: Annotated[
        str | None, Query(description="As for a create, for every head")
    ] = None,
    toolchain_version: Annotated[str | None, Query()] = None,
    toolchain_date: Annotated[datetime.date | None, Query()] = None,
):
    """Make the heads sent, in their order, in one transaction: all of them, or none. Answers 201 with `items`, the
    summary of each (or with `detail`, its `HeadView`), in the order sent"""
    refuse_too_many(body.items)
    instructions = instructions_of(request)
    creators = named_creators(
        user, created_by, toolchain, toolchain_version, toolchain_date
    )
    await refuse_named_toolchain(creators)
    if not user.admin:
        refuse_ids_given(body.items)
    given = [head.id for head in body.items if head.id is not None]
    for index, head in enumerate(body.items):
        if head.id is not None and given.count(head.id) > 1:
            raise refused_at(index, "id", f"{head.id} is given to two items")
    instances: list[Any] = []
    for index, head in enumerate(body.items):
        model = class_of(index, head.item)
        where = ("body", "items", index, "item")
        try:
            instance = model.Create.model_validate(head.item)
        except ValidationError as error:
            raise RequestValidationError(
                [{**e, "loc": (*where, *e["loc"])} for e in error.errors()],
                body=await request.json(),
            ) from error
        if protection_of(model).read_only:
            fields = changed_fields(model, instance, None)
            if fields:
                raise HTTPException(
                    status.HTTP_403_FORBIDDEN,
                    detail=f"items[{index}]: {', '.join(fields)} cannot be changed here: kept up to date by "
                    "something else",
                )
        if head.id is not None:
            if getattr(instance, "id", None) is not None:
                raise refused_at(
                    index, "id", "The id is given twice: in the item and beside it"
                )
            try:
                with writing_as(creators):
                    instance = instance._to_db_model(id=head.id)
            except ValidationError as error:
                raise RequestValidationError(
                    [{**e, "loc": (*where, *e["loc"])} for e in error.errors()],
                    body=await request.json(),
                ) from error
        instances.append(instance)
    try:
        with writing_as(creators), noting_resolved() as resolved:
            written = await create_heads(
                *instances, detail=detail, **instructed(instructions)
            )
    except PanglossWriteError as error:
        # (a refusal of one of them, by a `@before_create` or by the write's own checks: at its place)
        index = getattr(error, "item_index", None)
        if index is not None:
            path = getattr(error, "path", ())
            error.path = ("items", index, "item", *path)  # ty: ignore[unresolved-attribute]
        raise
    # (no `ETag`: the answer is of several heads, and each says its version in its own `meta`)
    say_resolved(response, resolved)
    return JSONResponse(
        {
            "items": [
                TypeAdapter(type(made)).dump_python(made, mode="json", by_alias=True)
                for made in written
            ]
        },
        status_code=status.HTTP_201_CREATED,
        headers=dict(response.headers),
    )
