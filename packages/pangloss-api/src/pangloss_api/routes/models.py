"""Routes for the Documents and Entities declared in the project.

For each one, `NAME` being its class name (an abstract class has only those that read, and
they give the items of its subclasses; a document with `create_directly=False` has no `POST`).
An entity class also has the routes of a merge (`pangloss_api.routes.merges`), abstract or not:

| | | |
|-|-|-|
| `GET`    | `/api/NAME`                       | list (`q`, `deep`, `used_only`, `use_counts`, `order`, `by`, `page`, `page_size`) |
| `GET`    | `/api/NAME/{id}`         | the `HeadView` (an entity: `incoming_limit` cuts what refers to it, 0 leaves it out; `extras=false` leaves out what apps add) |
| `GET`    | `/api/NAME/{id}/incoming` | an entity: what refers to it, the first `limit` of every relation, with the counts |
| `GET`    | `/api/NAME/{id}/incoming/{field}` | an entity: what refers to it by one relation (`page`, `page_size`) |
| `POST`   | `/api/NAME`              | create (`Create`); login required |
| `GET`    | `/api/NAME/{id}/edit`    | to edit: an entity's `EditView`, a document's `HeadView`; login required |
| `PUT`    | `/api/NAME/{id}`         | update (`Update`); login required, and `If-Match` |
| `DELETE` | `/api/NAME/{id}`         | delete; login required, `If-Match` optional |
| `POST`   | `/api/NAME/{id}/undelete`| undelete; login required, `If-Match` optional |
| `GET`    | `/api/NAME/{id}/deletable`| whether it can be deleted, and if not why; login required |
| `GET`    | `/api/NAME/{id}/version` | where it stands: its version, who updated it last, whether it is deleted or merged; login required |

For an entity, `{id}` can also be one of its URLs, as it is, to get it:
`/api/Person/https://example.com/people/john`. Everything else (`/edit`, and
the changes: update, delete, undelete) is only ever at the id.

An update says which version it is based on, with the header `If-Match` (the `ETag` of
the edit view): if the object has been updated since, it is refused. A delete or undelete may
say so too, and is then refused in the same way. Reading is open to
everyone. The functions they call are those bound to the models
by the database backend (`Model.get`, `Model.list`, `Model.Create(...).save()` ...).
"""

import datetime
import inspect
import re
from collections.abc import Collection
from typing import Annotated, Any, Union
from uuid import UUID

from fastapi import (
    APIRouter,
    Body,
    Depends,
    Header,
    HTTPException,
    Path,
    Query,
    Request,
    Response,
    status,
)
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.exceptions import RequestValidationError
from pangloss_models import (
    Document,
    Entity,
    ModelRegistry,
    PanglossSearchError,
    PanglossWriteError,
    PanglossWriteRefused,
    create_heads,
    PanglossInitialisationError,
    PanglossReferenceError,
    hooks,
    protection_of,
)
from pangloss_models.companions import companion_create, companions_of
from pangloss_models.citations import Acknowledgement, acknowledging
from pangloss_models.merging import noting_resolved
from pangloss_models.creators import (
    Creator,
    ToolchainRun,
    creator_refused,
    creators_asked,
    writing_as,
    writing_with,
)
from pangloss_models.model_bases.base_models import _ListItems
from pangloss_models.protection import changed_fields
from pangloss_models.search import ListOrder
from pangloss_models.utils import get_concrete_types, get_listed_types
from pangloss_core import storage_of
from pangloss_users import User, current_request_is_admin, service
from pydantic import (
    AnyHttpUrl,
    BaseModel,
    ConfigDict,
    TypeAdapter,
    ValidationError,
)
from pydantic import create_model as make_model
from pydantic.alias_generators import to_camel

from pangloss_api import tokens
from pangloss_api.dependencies import CurrentUser, get_current_user
from pangloss_api.query import checks_own_parameters, refuse_unknown_parameters
from pangloss_api.routes.merges import add_merge_routes


class Deletable(BaseModel):
    """Whether something can be deleted (`GET /api/NAME/{id}/deletable`), and if not why"""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    deletable: bool
    reason: str | None = None
    # (an entity that is referred to) up to ten of what refers to it: `id`, `type` and `label`
    referenced_by: list[dict[str, str]] = []
    reference_count: int = 0


class HeadVersion(BaseModel):
    """Where something stands (`GET /api/NAME/{id}/version`): for an open form, which asks every few seconds"""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    # (the class it is now: not `NAME` once an update has changed its class in place)
    type: str
    version: int
    # (of the latest update: null for one never updated)
    updated_by: str | None = None
    # (the others whose changes that update wrote)
    updated_with: list[str] = []
    updated_when: datetime.datetime | None = None
    deleted: bool = False
    # (an entity merged into another: that one's id)
    merged_into: UUID | None = None


class Contribution(BaseModel):
    """A note that the user has changed a draft of an item (`POST /api/NAME/{id}/contribution`), for whoever saves
    the draft to send with the update (`Pangloss-Contributors`)"""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    note: str
    # (the version the item had: the note is good for an update based on this version or a later one)
    version: int
    expires: datetime.datetime


class CitedByRow(BaseModel):
    """A citation of a document or one of its parts (`GET /api/NAME/{id}/cited`): what it cites, and the document it is
    in. One in a document the reader may not see is `hidden`, with no `citation`, `id`, `type` or `label`"""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    citation: str | None = None
    # (the node cited: the head, or one of its parts)
    target: str
    # (what it was called when it was cited)
    target_label: str | None = None
    # (the version of the cited head when it was cited: history from there shows what has changed since)
    cited_version: int | None = None
    # (marked changed since it was cited, until the citing document is saved again)
    changed: bool = False
    id: str | None = None
    type: str | None = None
    label: str | None = None
    published: bool = False
    hidden: bool = False


class IncomingPage(BaseModel):
    """Some of what refers to an entity by one relation (`GET /api/NAME/{id}/incoming/{field}`)"""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    field: str
    count: int
    page: int
    page_size: int
    # (as they are in that field of the entity's `HeadView`)
    results: list[Any]


class IncomingFields(BaseModel):
    """What refers to an entity, the first of each relation (`GET /api/NAME/{id}/incoming`)"""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    limit: int
    # (how many there are in each incoming field that has any, by the field's key)
    counts: dict[str, int]
    # (the first `limit` of each, by the field's key, as they are in that field of the entity's `HeadView`)
    fields: dict[str, list[Any]]


# How many of what refers to an entity a page has, if the request does not say
DEFAULT_INCOMING_PAGE = 50

# The most items a page of a list may have
MAX_PAGE_SIZE = 500

logged_in = [Depends(get_current_user)]


# What else is at `/api/...` or in the root of the app
RESERVED_NAMES = {
    "users",
    "autocomplete",
    "references",
    "search",
    "merges",
    "rdf",
    "sdk",
    "docs",
    "redoc",
    "openapi.json",
}


def check_name_is_free(name: str) -> None:
    """A model's routes are at `/api/NAME`: it cannot have the name of something else"""
    if name.lower() in RESERVED_NAMES:
        raise PanglossInitialisationError(
            f"A model cannot be called '{name}': the routes at /api/{name} are used by "
            "the API itself"
        )


def routable_models() -> list[type[Document | Entity]]:
    """The registered Documents and Entities that routes are made for: all of them, but the
    abstract ones only have the routes that read, and one that nothing is a kind of (such as
    `DateCharacterisation`, until the project subclasses it) has none"""
    return [
        model
        for model in ModelRegistry.all_models().values()
        if isinstance(model, type)
        and issubclass(model, (Document, Entity))
        and hasattr(model, "HeadView")
        and (not model._meta.abstract or get_concrete_types(model))  # type: ignore[attr-defined]
    ]


def creatable(model: type[Document | Entity]) -> bool:
    """Whether the class has a create of its own (`POST /api/NAME`, and a head of `POST /api/create-heads`): not
    abstract, not a document that is only ever part of another (`create_directly=False`), and written by people (not a
    derived document, which its worker makes)"""
    return (
        not getattr(model._meta, "abstract", False)  # type: ignore[attr-defined]
        and getattr(model._meta, "create_directly", True)  # type: ignore[attr-defined]
        and hooks.written_by_people(model)
    )


async def called(value: Any) -> Any:
    """The result of a database function, which may or may not be async"""
    return await value if inspect.isawaitable(value) else value


def not_found(model: type, id: UUID | AnyHttpUrl) -> HTTPException:
    what = "id" if isinstance(id, UUID) else "URL"
    return HTTPException(
        status.HTTP_404_NOT_FOUND,
        detail=f"There is no {model.__name__} with {what} {id}",
    )


HTTP_SCHEME = re.compile(r"^(https?):/+", re.IGNORECASE)
URL_ADAPTER = TypeAdapter(AnyHttpUrl)


def parse_reference(reference: str, query: str = "") -> UUID | AnyHttpUrl:
    """What names an entity in a path: its id, or one of its URLs.

    A URL arrives as the rest of the path, so some changes are made to it: `http:/`
    is `http://` (servers and proxies often merge slashes), and the query string of
    the request is the URL's (an entity's URL with a `?` in it)."""
    try:
        return UUID(reference)
    except ValueError:
        pass

    candidate = HTTP_SCHEME.sub(lambda match: f"{match.group(1).lower()}://", reference)
    if query:
        candidate = f"{candidate}?{query}"
    try:
        return URL_ADAPTER.validate_python(candidate)
    except ValidationError:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"'{reference}' is neither an id nor an http(s) URL",
        ) from None


# The parameters of the route that reads an entity: they are the request's, not part of a URL that names the entity
OWN_PARAMETERS = {"incoming_limit", "extras"}


def reference_from(
    request: Request, ref: str, own: Collection[str]
) -> UUID | AnyHttpUrl:
    """The entity named by `ref`, the rest of the path of a route at an entity (as `parse_reference`), the query
    string of the request being the URL's but for the route's `own` parameters (an app's route at an entity uses it
    with its own)"""
    query = "&".join(
        part for part in request.url.query.split("&") if part.split("=")[0] not in own
    )
    return parse_reference(ref, query)


async def entity_reference(
    request: Request,
    ref: Annotated[str, Path(description="The id of the entity, or one of its URLs")],
) -> UUID | AnyHttpUrl:
    return reference_from(request, ref, OWN_PARAMETERS)


async def entity_id(
    request: Request,
    ref: Annotated[str, Path(description="The id of the entity")],
) -> UUID:
    """The id of an entity for a route that is only at an id (a change, or loading it
    to edit): a URL is refused"""
    reference = parse_reference(ref, request.url.query)
    if not isinstance(reference, UUID):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            detail="This is done at the id of an entity, not at a URL: get the entity "
            "at the URL to find its id",
        )
    return reference


# What a write answers with when it named entities that have been merged into others: each id it gave and the id of
# the survivor it was written as (`given=survivor`, with commas between)
RESOLVED_HEADER = "Pangloss-Resolved-References"


# What an update is sent with when it writes the changes of others beside its user (a draft several people edited
# together, saved by one of them): the contribution note of each (`POST /api/NAME/{id}/contribution`), with commas
# between
CONTRIBUTORS_HEADER = "Pangloss-Contributors"


def contributors_named(
    header: str | None, id: UUID, based_on: int | None, saver: str
) -> list[str]:
    """Those whose notes an update was sent with (`CONTRIBUTORS_HEADER`), each once, without the saver. A note that
    the API did not sign, that has run out, or that is of another item, is a 400: nothing is written, and no one is
    named on someone's word. One given at a later version than the update is based on shows the update to be stale:
    412, as the write itself would answer"""
    names: list[str] = []
    for note in (part.strip() for part in (header or "").split(",")):
        if not note:
            continue
        try:
            claims = tokens.decode_contribution(note)
        except tokens.TokenError as error:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                detail=f"{CONTRIBUTORS_HEADER}: a contribution note is not valid ({error})",
            ) from error
        if claims.head != id:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                detail=f"{CONTRIBUTORS_HEADER}: the note of '{claims.username}' is for another item",
            )
        if based_on is not None and claims.version > based_on:
            # (the item had that version when the note was given: the update is based on an older one, and is
            # refused as any stale update is)
            raise HTTPException(
                status.HTTP_412_PRECONDITION_FAILED,
                detail=f"The item has been updated since the version this update is based on ({based_on}): "
                f"'{claims.username}' was given a note at version {claims.version}",
            )
        if claims.username != saver and claims.username not in names:
            names.append(claims.username)
    return names


def say_resolved(response: Response, noted: list[tuple[str, str]]) -> None:
    if noted:
        response.headers[RESOLVED_HEADER] = ", ".join(
            f"{given}={survivor}" for given, survivor in noted
        )


AcknowledgeCitations = Annotated[
    str | None,
    Query(
        description="What the write says of the documents that cite what it changes (`Cites[...]`): without it a "
        "change to something cited is refused (409, naming the citing documents); `changes` (or `true`) lets the "
        "change through and marks each citation as changed since it was cited; `removals`, for an admin only, lets "
        "what is cited be removed as well",
    ),
]


def acknowledgement(value: str | None) -> Acknowledgement:
    """What `?acknowledge_citations=` asks for; 403 for an override by someone who is not an admin"""
    if value is None or value.lower() in ("", "false", "0", "no"):
        return None
    if value.lower() != "removals":
        return "changes"
    if not current_request_is_admin.get():
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            detail="Only an admin may remove what other documents cite",
        )
    return "removals"


def etag(version: int) -> str:
    return f'"{version}"'


def expected_version(if_match: str | None, required: bool = True) -> int | None:
    """The version that an update is based on, from the header `If-Match`: the `ETag`
    that the edit view had (`"3"`); or `*`, to update whatever the version is (None).

    The header is required of an update: without it, whoever updates last would silently undo the
    changes of whoever updated before. A delete or undelete changes no content, and may leave it out
    (`required=False`: None)."""
    if if_match is None and not required:
        return None
    if if_match is None:
        raise HTTPException(
            status.HTTP_428_PRECONDITION_REQUIRED,
            detail="An update must say which version it is based on, with the header "
            'If-Match: the ETag of the edit view ("3"), or * to update whatever the '
            "version is",
        )
    value = if_match.strip()
    if value == "*":
        return None
    if value.startswith("W/"):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            detail='If-Match must be a strong ETag, such as "3"',
        )
    try:
        version = int(value.strip('"'))
    except ValueError:
        version = 0
    if version < 1 or (value.count('"') not in (0, 2)):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            detail='If-Match must be the version in quotes ("3"), or *',
        )
    return version


IfMatchOptional = Annotated[
    str | None,
    Header(
        alias="If-Match",
        description='The version this is based on: the ETag of a read ("3"). Optional: given, and not the latest, '
        "412 and nothing is changed; left out, or `*`, whatever the version is.",
    ),
]


def versioned(if_match: str | None) -> dict[str, int]:
    """What a delete or undelete passes down of an optional `If-Match`: the version to check in its transaction, or
    nothing (as without the header)"""
    based_on = expected_version(if_match, required=False)
    return {} if based_on is None else {"expected_version": based_on}


def refuse_if_protected(fields: list[str]) -> None:
    """Refuse a request that changes fields that something other than a person keeps up to date"""
    if fields:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            detail=f"{', '.join(fields)} cannot be changed here: kept up to date by something else",
        )


def named_creators(
    user: User,
    created_by: list[str] | None,
    toolchain: str | None,
    version: str | None,
    date: datetime.date | None,
) -> tuple[Creator, ...] | None:
    """Those a create names as the makers of the item (`?created_by=`, `?toolchain=`), or the toolchain an update names
    as its maker (`?toolchain=`), which only an admin may"""
    if toolchain is None and (version is not None or date is not None):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="toolchain_version and toolchain_date are of a toolchain: name it with toolchain=",
        )
    try:
        creators = creators_asked(
            created_by,
            ToolchainRun(toolchain, version, date) if toolchain is not None else None,
        )
    except ValueError as error:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error)
        ) from error
    if creators is not None and not user.admin:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            detail="Only an admin can say that an item was made by someone else",
        )
    return creators


async def refuse_unless_toolchain(toolchain: Creator) -> None:
    """(an update over the API that names its toolchain, `?toolchain=`) The name is of a user of kind `toolchain`
    that is not disabled: refused before anything is read, as the write refuses it in its transaction, by the same
    words (`creators.creator_refused`)"""
    found = await service.get_user(toolchain.username)
    refused = creator_refused(
        toolchain,
        None if found is None else found.kind,
        found is not None and found.disabled,
    )
    if refused is not None:
        raise PanglossWriteRefused(refused, field="toolchain")


async def refuse_named_toolchain(creators: tuple[Creator, ...] | None) -> None:
    """(a create over the API, `?toolchain=`) The toolchain it names as one of its makers is checked as an update's
    is (`refuse_unless_toolchain`); the people it names may be disabled (old data is by people who have left)"""
    for creator in creators or ():
        if creator.kind == "toolchain":
            await refuse_unless_toolchain(creator)


def list_response_model(model: type[Document | Entity]) -> Any:
    # (with the classes that fulfil it, `Fulfils`: a list finds them by its label, and gives them as their own type)
    reference_views = [t.ReferenceView for t in get_listed_types(model)]  # type: ignore[attr-defined]
    return _ListItems[Union[*reference_views]]  # type: ignore[valid-type]


def with_extras(found: Any, extras: dict[str, Any], response: Response) -> JSONResponse:
    """The view, as the response would have been, with what installed apps add to it (`hooks.head_view_extras`:
    `_derived` of `pangloss-derived`)"""
    content = TypeAdapter(type(found)).dump_python(found, mode="json", by_alias=True)
    content.update(extras)
    return JSONResponse(content, headers=dict(response.headers))


def instructions_of(request: Request) -> dict[str, str]:
    """The instructions of a write (`hooks.declare_write_instruction`) from the query of a create or update route (its
    names in snake_case by now: `QueryNames`), as text. Any other parameter the route does not have is refused, as
    `known_parameters` refuses it. A value is checked by the write (`PanglossInstructionError`, a 422)"""
    refuse_unknown_parameters(request, also=hooks.write_instructions)
    return {
        name: request.query_params[name]
        for name in hooks.write_instructions
        if name in request.query_params
    }


def instructed(instructions: dict[str, str]) -> dict[str, Any]:
    """The keyword of `save` for what a request said, if it said anything (a save that is given none is asked with
    none: the same)"""
    return {"instructions": instructions} if instructions else {}


def instruction_parameters() -> dict[str, Any] | None:
    """The declared instructions as query parameters of a write route, in the OpenAPI document (FastAPI adds the
    `parameters` of `openapi_extra` to the route's own)"""
    if not hooks.write_instructions:
        return None
    return {
        "parameters": [
            {
                "name": instruction.name,
                "in": "query",
                "required": False,
                "description": instruction.description
                or "An instruction of the write (declared by an installed app)",
                "schema": {"type": "string", "enum": list(instruction.values)},
            }
            for instruction in hooks.write_instructions.values()
        ]
    }


class CompanionSent(BaseModel):
    """A companion of the entity, by its name, as the interface sends it: the parts that are filled in, without the
    entity, which the server puts in them"""

    model_config = ConfigDict(extra="forbid")
    name: str
    document: dict[str, Any]


def add_with_companions_route(
    router: APIRouter, model: type[Entity], read_only: Any
) -> None:
    """`POST /api/NAME/with-companions`: the entity and its companions, made in one transaction
    (implementation_docs/companion-documents.md)"""
    name = model.__name__
    companion_types = sorted({c.document for c in companions_of(model)})
    companion_views = [
        ModelRegistry.all_models()[t].ReferenceView for t in companion_types
    ]  # type: ignore[attr-defined]
    companion_heads = [ModelRegistry.all_models()[t].HeadView for t in companion_types]  # type: ignore[attr-defined]
    body_model = make_model(
        f"{name}WithCompanions",
        __config__=ConfigDict(extra="forbid"),
        item=(model.Create, ...),  # type: ignore[attr-defined]
        companions=(list[CompanionSent], []),
    )
    answer = make_model(
        f"{name}WithCompanionsMade",
        item=(Union[model.ReferenceView, model.HeadView], ...),  # type: ignore[attr-defined,valid-type]
        companions=(list[Union[*companion_views, *companion_heads]], ...),  # type: ignore[valid-type]
    )

    @router.post(
        "/with-companions",
        status_code=status.HTTP_201_CREATED,
        response_model=answer,
        dependencies=logged_in,
        operation_id=f"create_{name}_with_companions",
        openapi_extra=instruction_parameters(),
    )
    @checks_own_parameters
    async def create_with_companions(
        body: Annotated[body_model, Body()],  # type: ignore[valid-type]
        request: Request,
        response: Response,
        user: CurrentUser,
        detail: Annotated[
            bool, Query(description="Return the whole HeadViews, not summaries")
        ] = False,
        created_by: Annotated[
            list[str] | None, Query(description="As for a create")
        ] = None,
        toolchain: Annotated[str | None, Query(description="As for a create")] = None,
        toolchain_version: Annotated[str | None, Query()] = None,
        toolchain_date: Annotated[datetime.date | None, Query()] = None,
    ):
        """Make the entity and the companions sent, in one transaction: each companion is the document of a
        `Companion` of the class, by its name, with the entity put in the field of each part that is for it"""
        instructions = instructions_of(request)
        item = body.item  # type: ignore[attr-defined]
        sent: list[CompanionSent] = body.companions  # type: ignore[attr-defined]
        if read_only:
            refuse_if_protected(changed_fields(model, item, None))
        names = [c.name for c in sent]
        for index, given in enumerate(sent):
            if names.index(given.name) != index:
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=[
                        {
                            "loc": ["body", "companions", index, "name"],
                            "msg": f"{given.name!r} is given twice",
                            "type": "refused",
                        }
                    ],
                )
        creators = named_creators(
            user, created_by, toolchain, toolchain_version, toolchain_date
        )
        await refuse_named_toolchain(creators)
        with writing_as(creators):
            entity = item._to_db_model()
        made = []
        for index, given in enumerate(sent):
            where = ("companions", index, "document")
            try:
                companion = companion_create(
                    model, entity.id, given.name, given.document
                )
            except PanglossWriteRefused as error:
                error.path = (*where, *error.path)
                raise
            except ValidationError as error:
                raise RequestValidationError(
                    [{**e, "loc": ("body", *where, *e["loc"])} for e in error.errors()],
                    body=await request.json(),
                ) from error
            protection = protection_of(type(companion)._owner)  # type: ignore[attr-defined]
            if protection.read_only:
                refuse_if_protected(
                    changed_fields(type(companion)._owner, companion, None)
                )  # type: ignore[attr-defined]
            made.append(companion)
        try:
            with writing_as(creators), noting_resolved() as resolved:
                written = await create_heads(
                    entity, *made, detail=detail, **instructed(instructions)
                )
        except PanglossWriteError as error:
            # (any refusal of one of them, by a `@before_create` or by the write's own checks: at its place)
            index = getattr(error, "item_index", None)
            path = getattr(error, "path", ())
            if index == 0:
                error.path = ("item", *path)  # type: ignore[attr-defined]
            elif index is not None:
                error.path = ("companions", index - 1, "document", *path)  # type: ignore[attr-defined]
            raise
        response.headers["ETag"] = etag(1)
        say_resolved(response, resolved)
        return {"item": written[0], "companions": written[1:]}


def build_router(model: type[Document | Entity]) -> APIRouter:
    is_entity = issubclass(model, Entity)
    name = model.__name__

    check_name_is_free(name)
    router = APIRouter(prefix=f"/api/{name}", tags=[name])

    head_view = model.HeadView
    reference_view = model.ReferenceView
    # An abstract class has no items of its own, so it can only be read: listed, and found
    # (as the subclass the item is); everything that changes or edits one is at its subclass
    writable = not getattr(model._meta, "abstract", False)
    create_model = model.Create if writable else None
    update_model = model.Update if writable else None
    edit_response = (model.EditView if is_entity else head_view) if writable else None  # type: ignore[attr-defined]
    protection = protection_of(model) if writable else None
    # A document that is only ever part of another (`create_directly=False`) is not made here:
    # what there is of it can still be edited, updated and deleted
    # (nor a class that people do not write: a derived document, which its worker makes)
    can_create = writable and creatable(model)
    # A read by a class gives a node of a subclass as that subclass: its view is of the subclass
    # (`type` says which), it is edited at the subclass's route, and it cannot be updated as this class.
    # The same of an item of a class that fulfils this one (`Fulfils`), which a read by this class finds too
    has_subclasses = bool(
        (get_concrete_types(model, include_abstract=True) | get_listed_types(model))
        - {model}
    )
    head_views = [t.HeadView for t in get_concrete_types(model)]  # type: ignore[attr-defined]
    get_response = Union[*head_views] if len(head_views) > 1 else head_view  # type: ignore[valid-type]
    own_types = {t.__name__ for t in get_concrete_types(model)}

    # The entity in a path is its id, or, to get it, one of its URLs (which has slashes
    # in it, so the path continues to the end, or to `/edit`, `/undelete`, `/deletable` or `/version`: those
    # routes come first). Anything else is only at an id. A document is only found
    # by its id.
    if is_entity:
        item = "/{ref:path}"
        ItemId = Annotated[UUID | AnyHttpUrl, Depends(entity_reference)]
        ChangeId = Annotated[UUID, Depends(entity_id)]
    else:
        item = "/{id}"
        ItemId = ChangeId = UUID

    @router.get(
        "", response_model=list_response_model(model), operation_id=f"list_{name}"
    )
    async def list_items(
        q: Annotated[
            str | None,
            Query(
                description="Words to search for: each must be in the label, or (a class with search text, "
                "`Searchable`) in the item's own marked fields or the names documents give it; `foundBy` says what "
                "else an item whose label lacks a word was found by"
            ),
        ] = None,
        deep: Annotated[bool, Query(description="Search more than the labels")] = False,
        published: Annotated[
            bool | None,
            Query(description="Only those that are (or are not) published"),
        ] = None,
        review_status: Annotated[
            str | None,
            Query(description="Only those with this review status (pangloss-review)"),
        ] = None,
        used_only: Annotated[
            bool, Query(description="Only those that something refers to")
        ] = False,
        use_counts: Annotated[
            bool,
            Query(description="With how many things refer to each (`useCounts`)"),
        ] = False,
        order: Annotated[
            ListOrder | None,
            Query(
                description="By the labels, case and accents ignored (`label`); the newest made first "
                "(`newest`); by when each was last made or changed, the latest first (`recent`) or last "
                "(`oldest`). Without it, the class's own: an entity's by the labels, a document's the newest "
                "made first. Not with `q`: what is found is in the order of how well it fits"
            ),
        ] = None,
        by: Annotated[
            str | None,
            Query(description="Only what the user of this name made or has changed"),
        ] = None,
        page: Annotated[int | None, Query(ge=1)] = None,
        page_size: Annotated[int | None, Query(ge=1, le=MAX_PAGE_SIZE)] = None,
    ):
        # (given only when asked for: a storage that has neither is not sent a word it does not know)
        ordered = {
            key: value
            for key, value in (("order", order), ("by", by))
            if value is not None
        }
        try:
            return await called(
                model.list(  # type: ignore[call-arg]
                    search_terms=q,
                    page_number=page,
                    page_size=page_size,
                    deep_search=deep,
                    published=published,
                    review_status=review_status,
                    used_only=used_only,
                    use_counts=use_counts,
                    **ordered,
                )
            )
        except PanglossSearchError as error:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)
            ) from error

    if can_create:

        @router.post(
            "",
            status_code=status.HTTP_201_CREATED,
            response_model=Union[reference_view, head_view],  # type: ignore[valid-type]
            dependencies=logged_in,
            operation_id=f"create_{name}",
            openapi_extra=instruction_parameters(),
        )
        @checks_own_parameters
        async def create_item(
            body: Annotated[create_model, Body()],  # type: ignore[valid-type]
            request: Request,
            response: Response,
            user: CurrentUser,
            detail: Annotated[
                bool, Query(description="Return the whole HeadView, not a summary")
            ] = False,
            created_by: Annotated[
                list[str] | None,
                Query(
                    description="For an admin: the users it is recorded as made by, "
                    "instead of the admin (repeat for several)"
                ),
            ] = None,
            toolchain: Annotated[
                str | None,
                Query(
                    description="For an admin: the toolchain that made it (a user of kind `toolchain`, not "
                    "disabled)"
                ),
            ] = None,
            toolchain_version: Annotated[
                str | None, Query(description="The version of the toolchain")
            ] = None,
            toolchain_date: Annotated[
                datetime.date | None, Query(description="The date of the toolchain")
            ] = None,
        ):
            instructions = instructions_of(request)
            if protection.read_only:
                refuse_if_protected(changed_fields(model, body, None))
            creators = named_creators(
                user, created_by, toolchain, toolchain_version, toolchain_date
            )
            await refuse_named_toolchain(creators)
            with writing_as(creators), noting_resolved() as resolved:
                created = await called(
                    body.save(detail=detail, **instructed(instructions))  # type: ignore[attr-defined]
                )
            response.headers["ETag"] = etag(1)
            say_resolved(response, resolved)
            return created

    if can_create and is_entity and companions_of(model):
        add_with_companions_route(
            router, model, protection.read_only if protection else ()
        )

    if writable:

        @router.get(
            f"{item}/edit",
            response_model=edit_response,
            dependencies=logged_in,
            operation_id=f"edit_{name}",
        )
        async def edit_item(id: ChangeId, response: Response):  # type: ignore[valid-type]
            """What to edit. Its `ETag` is the version, which an update says it is based
            on (`If-Match`)."""
            read = model.get_for_edit if is_entity else model.get  # type: ignore[attr-defined]
            found = await called(read(id))
            if found is None:
                raise not_found(model, id)
            if found.type != name:
                # (a subclass: its edit view, and the body of its update, are its own)
                return RedirectResponse(
                    f"/api/{found.type}/{found.id}/edit",
                    status_code=status.HTTP_308_PERMANENT_REDIRECT,
                )
            response.headers["ETag"] = etag(found.meta.version)
            return found

        @router.post(
            f"{item}/undelete",
            status_code=status.HTTP_204_NO_CONTENT,
            dependencies=logged_in,
            operation_id=f"undelete_{name}",
        )
        async def undelete_item(id: ChangeId, if_match: IfMatchOptional = None):  # type: ignore[valid-type]
            await called(model.undelete(id, **versioned(if_match)))  # type: ignore[attr-defined]
            return Response(status_code=status.HTTP_204_NO_CONTENT)

        @router.get(
            f"{item}/deletable",
            response_model=Deletable,
            dependencies=logged_in,
            operation_id=f"deletable_{name}",
        )
        async def deletable_item(id: ChangeId):  # type: ignore[valid-type]
            """Whether a delete would go through, and if not why (to ask before deleting). Nothing is changed: an
            entity that is referred to is not marked for deletion, as a delete would mark it"""
            if protection.delete_only_if:
                found = await called(model.get(id))  # type: ignore[arg-type]
                if found is not None and not getattr(
                    found, protection.delete_only_if, False
                ):
                    return Deletable(
                        deletable=False,
                        reason="This is kept in step with something outside Pangloss, so it cannot be deleted "
                        f"here until '{protection.delete_only_if}' is true.",
                    )
            if protection.delete_refused:
                reason = await called(protection.delete_refused(model, id))
                if reason:
                    return Deletable(deletable=False, reason=reason)
            check = await called(storage_of().operations.check_deletable(model, id))
            return Deletable(
                deletable=check.deletable,
                reason=check.reason,
                referenced_by=[
                    {key: str(value) for key, value in reference.items()}
                    for reference in check.referenced_by
                ],
                reference_count=check.reference_count,
            )

        @router.get(
            f"{item}/version",
            response_model=HeadVersion,
            dependencies=logged_in,
            operation_id=f"version_{name}",
        )
        async def version_of_item(id: ChangeId, response: Response):  # type: ignore[valid-type]
            """Where the item stands, read from its head alone: cheap enough for an open form to ask every few
            seconds whether something else has written to what it edits. Unlike the other reads, one that is
            deleted, or merged into another, is found and said to be so (`deleted`, `mergedInto`); and one whose
            class an update changed is answered as the class it is now (`type`). The `ETag` is the version, as
            the edit view's is"""
            found = await called(storage_of().operations.head_state(id))
            if found is None:
                raise not_found(model, id)
            response.headers["ETag"] = etag(found.version)
            return HeadVersion(
                type=found.type,
                version=found.version,
                updated_by=found.updated_by,
                updated_with=found.updated_with,
                updated_when=found.updated_when,
                deleted=found.deleted,
                merged_into=found.merged_into,
            )

    if is_entity:

        @router.get(
            f"{item}/incoming/{{field}}",
            response_model=IncomingPage,
            operation_id=f"incoming_{name}",
        )
        async def incoming_of_item(
            id: ChangeId,  # type: ignore[valid-type]
            field: Annotated[
                str,
                Path(
                    description="An incoming field of the entity's view: `givenToReverse`"
                ),
            ],
            page: Annotated[int, Query(ge=1)] = 1,
            page_size: Annotated[
                int, Query(ge=1, le=MAX_PAGE_SIZE)
            ] = DEFAULT_INCOMING_PAGE,
        ):
            """What refers to the entity by one relation, a page at a time, by the label of what refers: the items
            as they are in that field of the entity's view, and how many there are (`count`). For an entity that
            many documents refer to, read with `?incoming_limit=`"""
            try:
                found = await called(
                    storage_of().operations.get_incoming(
                        model, id, field, skip=(page - 1) * page_size, limit=page_size
                    )
                )
            except PanglossReferenceError as error:
                raise HTTPException(
                    status.HTTP_404_NOT_FOUND, detail=str(error)
                ) from error
            if found is None:
                raise not_found(model, id)
            annotation = found.model.HeadView.model_fields[found.field].annotation
            return JSONResponse(
                {
                    "field": to_camel(found.field),
                    "count": found.count,
                    "page": page,
                    "pageSize": page_size,
                    "results": TypeAdapter(annotation).dump_python(
                        found.items, mode="json", by_alias=True
                    ),
                }
            )

    if is_entity:

        @router.get(
            f"{item}/incoming",
            response_model=IncomingFields,
            operation_id=f"incoming_fields_{name}",
        )
        async def incoming_of_item_by_field(
            id: ChangeId,  # type: ignore[valid-type]
            limit: Annotated[
                int, Query(ge=1, le=MAX_PAGE_SIZE)
            ] = DEFAULT_INCOMING_PAGE,
        ):
            """What refers to the entity, in every incoming field at once: no more than `limit` of each (the first
            by label), as they are in that field of the entity's view, and how many there are in each (`counts`).
            The other half of `GET /api/NAME/{id}?incoming_limit=0`, for a page that reads the entity first and
            what refers to it apart; `GET .../incoming/{field}` reads the rest of a field a page at a time"""
            found = await called(
                storage_of().operations.get_incoming_fields(model, id, limit)
            )
            if found is None:
                raise not_found(model, id)
            views = found.model.HeadView.model_fields
            return JSONResponse(
                {
                    "limit": limit,
                    "counts": {
                        to_camel(field): count
                        for field, count in sorted(found.counts.items())
                    },
                    "fields": {
                        to_camel(field): TypeAdapter(
                            views[field].annotation
                        ).dump_python(items, mode="json", by_alias=True)
                        for field, items in sorted(found.fields.items())
                    },
                }
            )

    if is_entity:
        add_merge_routes(router, model, item, ChangeId)  # type: ignore[arg-type]

    if not is_entity and hasattr(storage_of().operations, "cited_by"):

        @router.get(
            f"{item}/cited",
            response_model=list[CitedByRow],
            response_model_by_alias=True,
            operation_id=f"cited_{name}",
        )
        async def cited_by(
            id: ChangeId,  # type: ignore[valid-type]
            unprotected: Annotated[
                bool,
                Query(
                    description="Instead, the citations that do not protect it: of the documents derived from it"
                ),
            ] = False,
        ):
            """Who cites the document and its parts (`Cites[...]`): a row for each citation in a document that is
            not deleted, with what it cites (`target`, `targetLabel`), the version of the cited document when it was
            cited (`citedVersion`), whether it is marked `changed` since, and the document it is in (`id`, `type`,
            `label`, `published`). A citation in a document the reader may not see is `hidden`, and without its
            document. Empty for a document nothing cites"""
            operation = storage_of().operations.cited_by
            rows = await called(operation(id, True) if unprotected else operation(id))
            return [CitedByRow.model_validate(row) for row in rows]

    @router.get(item, response_model=get_response, operation_id=f"get_{name}")
    async def get_item(
        id: ItemId,  # type: ignore[valid-type]
        response: Response,
        incoming_limit: Annotated[
            int | None,
            Query(
                ge=0,
                le=MAX_PAGE_SIZE,
                description="For an entity: no more than this many of what refers to it in each incoming "
                "field (the first by label), with how many there are in each as `incomingCounts`; 0 reads "
                "none of it (`incomingCounts` is null: `GET .../incoming` reads it apart)",
            ),
        ] = None,
        extras: Annotated[
            bool,
            Query(
                description="Whether the view has what installed apps add to it (`_derived`): false leaves "
                "them out, for a reader that asks the apps itself"
            ),
        ] = True,
    ):
        """The item, as the class it is: for a class that has subclasses, the view of the subclass (its
        `type` says which; `Content-Location` is where it is edited). An entity that was merged into another gives
        that one (`meta.mergedFrom` has the id asked for, and `Content-Location` is the other's).

        An entity has everything that refers to it, in its incoming fields. For one that thousands of documents
        refer to, `incoming_limit` cuts each field, and `GET .../incoming/{field}` reads the rest a page at a time;
        `incoming_limit=0` leaves them all to `GET .../incoming`."""
        found_extras: dict[str, Any] = {}
        if is_entity and incoming_limit == 0:
            found = await called(
                storage_of().operations.get_entity_without_incoming(model, id)
            )
            # (null: not read, as against read whole (no key) or cut (the counts))
            found_extras["incomingCounts"] = None
        elif is_entity and incoming_limit is not None:
            read = await called(
                storage_of().operations.get_entity_with_some(model, id, incoming_limit)
            )
            found = read[0] if read is not None else None
            if read is not None:
                # (every field that has something, so that a reader can tell which it has all of)
                found_extras["incomingCounts"] = {
                    to_camel(field): count for field, count in sorted(read[1].items())
                }
        else:
            found = await called(model.get(id))  # type: ignore[arg-type]
        if found is None:
            raise not_found(model, id)
        # (where it is: another class's route for an item of a subclass, another entity's for one that was merged)
        if found.type != name or (isinstance(id, UUID) and found.id != id):
            response.headers["Content-Location"] = f"/api/{found.type}/{found.id}"
        if extras:
            for extra in hooks.head_view_extras:
                found_extras.update(await extra(found._owner, found))
        # (an entity merged into one of a wider class is given as that class, which is not one of this route's)
        if found_extras or found.type not in own_types:
            return with_extras(found, found_extras, response)
        return found

    if writable:

        @router.put(
            item,
            response_model=Union[reference_view, head_view],  # type: ignore[valid-type]
            dependencies=logged_in,
            operation_id=f"update_{name}",
            openapi_extra=instruction_parameters(),
        )
        @checks_own_parameters
        async def update_item(
            id: ChangeId,  # type: ignore[valid-type]
            body: Annotated[update_model, Body()],  # type: ignore[valid-type]
            request: Request,
            response: Response,
            user: CurrentUser,
            if_match: Annotated[
                str | None,
                Header(
                    alias="If-Match",
                    description="The version this update is based on: the ETag of the "
                    'edit view ("3"). `*` updates whatever the version is. 412 if it is '
                    "not the latest.",
                ),
            ] = None,
            contributors: Annotated[
                str | None,
                Header(
                    alias=CONTRIBUTORS_HEADER,
                    description="The contribution notes of the others whose changes this update writes "
                    "(`POST /api/NAME/{id}/contribution`, each asked by the one it names), with commas between. "
                    "They are named on the version: `meta.updatedWith`. 400 if a note is not valid.",
                ),
            ] = None,
            detail: Annotated[
                bool, Query(description="Return the whole HeadView, not a summary")
            ] = False,
            acknowledge_citations: AcknowledgeCitations = None,
            toolchain: Annotated[
                str | None,
                Query(
                    description="For an admin: the toolchain this update is recorded as made by (a user of kind "
                    "`toolchain`, not disabled), instead of the admin, who is recorded as having uploaded it"
                ),
            ] = None,
            toolchain_version: Annotated[
                str | None, Query(description="The version of the toolchain")
            ] = None,
            toolchain_date: Annotated[
                datetime.date | None, Query(description="The date of the toolchain")
            ] = None,
        ):
            instructions = instructions_of(request)
            # (as a create names its creators: only an admin, and the toolchain alone, an update having one maker)
            made_by = named_creators(
                user, None, toolchain, toolchain_version, toolchain_date
            )
            if made_by is not None:
                await refuse_unless_toolchain(made_by[0])
            acknowledged = acknowledgement(acknowledge_citations)
            if body.id != id:  # type: ignore[attr-defined]
                raise HTTPException(
                    status.HTTP_400_BAD_REQUEST,
                    detail="The id in the body is not the id in the path",
                )
            based_on = expected_version(if_match)
            with_others = contributors_named(contributors, id, based_on, user.username)
            if protection.read_only or has_subclasses:
                read = model.get_for_edit if is_entity else model.get  # type: ignore[attr-defined]
                stored = await called(read(id))
                if stored is None:
                    raise not_found(model, id)
                if has_subclasses and stored.type != name:
                    raise HTTPException(
                        status.HTTP_409_CONFLICT,
                        detail=f"This is a {stored.type}, not a {name}: update it at "
                        f"/api/{stored.type}/{id}, with a {stored.type}",
                    )
                if protection.read_only:
                    refuse_if_protected(changed_fields(model, body, stored))
            with (
                noting_resolved() as resolved,
                acknowledging(acknowledged),
                writing_with(with_others),
                writing_as(made_by),
            ):
                updated = await called(
                    body.save(  # type: ignore[attr-defined]
                        detail=detail,
                        expected_version=based_on,
                        **instructed(instructions),
                    )
                )
            say_resolved(response, resolved)
            # The new version, to go on editing from (not known after a forced update,
            # unless the whole thing is returned)
            if detail:
                response.headers["ETag"] = etag(updated.meta.version)
            elif based_on is not None:
                response.headers["ETag"] = etag(based_on + 1)
            return updated

        @router.post(
            f"{item}/contribution",
            response_model=Contribution,
            operation_id=f"contribution_{name}",
        )
        async def contribution_to_item(id: ChangeId, user: CurrentUser):  # type: ignore[valid-type]
            """A note, signed by the API, that the user of the request has changed a draft of this item, from the
            version it has now. A draft that several people edit together is saved by one of them, as one update in
            that person's name: the notes of the others go with it (`Pangloss-Contributors`), and the version names
            them (`meta.updatedWith`). Each asks for their own, so no one is named on the saver's word. It is good
            for a day, for this item, and for an update based on this version or a later one. Nothing is written"""
            found = await called(storage_of().operations.head_state(id))
            if found is None or found.deleted or found.merged_into is not None:
                raise not_found(model, id)
            note, expires = tokens.create_contribution(user.username, id, found.version)
            return Contribution(note=note, version=found.version, expires=expires)

        @router.delete(
            item,
            status_code=status.HTTP_204_NO_CONTENT,
            dependencies=logged_in,
            operation_id=f"delete_{name}",
            responses={
                409: {
                    "description": "An entity that is referred to (it is marked for deletion), or one that the "
                    "rule of its package refuses to delete (nothing is changed)"
                }
            },
        )
        async def delete_item(
            id: ChangeId,  # type: ignore[valid-type]
            acknowledge_citations: AcknowledgeCitations = None,
            if_match: IfMatchOptional = None,
        ):
            acknowledged = acknowledgement(acknowledge_citations)
            # (checked in the delete's own transaction, as an update's is)
            based_on = versioned(if_match)
            if protection.delete_only_if:
                found = await called(model.get(id))  # type: ignore[arg-type]
                if found is not None and not getattr(
                    found, protection.delete_only_if, False
                ):
                    raise HTTPException(
                        status.HTTP_403_FORBIDDEN,
                        detail=f"A {name} is kept in step with something outside Pangloss, so it cannot be "
                        f"deleted here until '{protection.delete_only_if}' is true",
                    )
            if protection.delete_refused:
                # (the rule of the package the model is of: refused, and nothing marked)
                reason = await called(protection.delete_refused(model, id))
                if reason:
                    raise HTTPException(status.HTTP_409_CONFLICT, detail=reason)
            with acknowledging(acknowledged):
                await called(model.delete(id, **based_on))  # type: ignore[arg-type]
            return Response(status_code=status.HTTP_204_NO_CONTENT)

    return router
