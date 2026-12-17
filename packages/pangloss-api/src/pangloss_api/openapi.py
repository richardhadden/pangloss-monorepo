"""The OpenAPI document, made without stopping the server.

FastAPI makes the document the first time `/openapi.json` is asked for (or `/docs`, which loads it), in the
coroutine of the request: with 96 classes that is five seconds in which the server answers nothing else. Here it is
made in a thread, once, for whoever asks first; anyone else who asks meanwhile waits for that one, and every other
request goes on being answered. After that it is kept, as FastAPI keeps it.

`/docs` is RapiDoc rather than FastAPI's Swagger UI, which is too slow to use with the routes of a large project
(the smoketest app). RapiDoc's script is in this package and served by it.

The document is FastAPI's with two things made fit to generate a client from: each operation's id is the route's
own (`operation_id`, given to the app as its `generate_unique_id_function`), and the errors are declared as the API
sends them (`declare_errors`). `pangloss openapi` writes it to a file.
"""

import asyncio
import html
import json
import re
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.routing import APIRoute
from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, Response
from starlette.routing import Route


def operation_id(route: APIRoute) -> str:
    """The id of an operation that does not give its own (`operation_id=`): the name of the route's function, after
    its router's first tag (`users_read_me`, `history_list_versions`), or the name alone if it starts with the tag
    already or the router has none. FastAPI's own is the name, the path and the method run together
    (`read_me_api_users_me_get`), which a generated client takes as the name of its function. This depends only on
    the route's own declaration, so it does not change when other routes are added; that no two are the same is a
    test's (`test_openapi_document.py`)"""
    tag = (
        re.sub(r"\W+", "_", str(route.tags[0])).strip("_").lower() if route.tags else ""
    )
    if not tag or route.name == tag or route.name.startswith(f"{tag}_"):
        return route.name
    return f"{tag}_{route.name}"


# What every error of the API is: `detail`, a message or (a 422, or a refusal about a field) a list of problems each
# with where it is in what was sent (`loc`, `validation.py`); `error`, the exception's class (`errors.py`), when it is
# one of Pangloss's; and what some errors add. A 401 or 404 a route raises itself has `detail` alone
ERROR_SCHEMAS: dict[str, dict[str, Any]] = {
    "PanglossProblem": {
        "title": "PanglossProblem",
        "type": "object",
        "properties": {
            "loc": {
                "title": "Location",
                "description": "Where the problem is: `body` and the path in what was sent, or `query`, `path`, "
                "`header` and the parameter's name",
                "type": "array",
                "items": {"anyOf": [{"type": "string"}, {"type": "integer"}]},
            },
            "msg": {"title": "Message", "type": "string"},
            "type": {"title": "Type", "type": "string"},
            "model": {
                "title": "Model",
                "description": "The member of a union the input was read as",
                "type": "string",
            },
            "input": {
                "title": "Input",
                "description": "What was sent, when it is short",
            },
            "ctx": {"title": "Context", "type": "object"},
        },
        "required": ["loc", "msg", "type"],
    },
    "PanglossError": {
        "title": "PanglossError",
        "type": "object",
        "properties": {
            "detail": {
                "title": "Detail",
                "anyOf": [
                    {"type": "string"},
                    {
                        "type": "array",
                        "items": {"$ref": "#/components/schemas/PanglossProblem"},
                    },
                ],
            },
            "error": {
                "title": "Error",
                "description": "The class of the exception (`PanglossVersionConflictError`): the SDK raises the same",
                "type": "string",
            },
            "currentVersion": {
                "title": "Current version",
                "description": "A 412: the version the item is at now",
                "type": "integer",
            },
            "mergedInto": {
                "title": "Merged into",
                "description": "A 409 for a merged entity: the one it was merged into",
                "type": "string",
            },
            "referencedBy": {
                "title": "Referenced by",
                "type": "array",
                "items": {"type": "object", "additionalProperties": {"type": "string"}},
            },
            "changed": {
                "title": "Changed",
                "type": "array",
                "items": {"type": "object"},
            },
            "removed": {
                "title": "Removed",
                "type": "array",
                "items": {"type": "object"},
            },
            "fix": {"title": "Fix", "type": "string"},
            "heads": {"title": "Heads", "type": "integer"},
            "limit": {"title": "Limit", "type": "integer"},
        },
        "required": ["detail"],
    },
}
ERROR_REF = {"$ref": "#/components/schemas/PanglossError"}
# (FastAPI's, which describe pydantic's own 422: not what `validation.py` sends)
FASTAPI_VALIDATION = ("HTTPValidationError", "ValidationError")
HTTP_METHODS = ("get", "put", "post", "delete", "patch", "head", "options", "trace")


def declare_errors(document: dict[str, Any]) -> dict[str, Any]:
    """The document with the API's errors as they are sent: every operation's 422 and other errors (`4XX`, `5XX`)
    are a `PanglossError`, in place of FastAPI's description of pydantic's 422. Changes `document` and returns it"""
    schemas = document.setdefault("components", {}).setdefault("schemas", {})
    schemas.update(ERROR_SCHEMAS)
    for item in document.get("paths", {}).values():
        for method in HTTP_METHODS:
            operation = item.get(method)
            if operation is None:
                continue
            responses = operation.setdefault("responses", {})
            if "422" in responses:
                responses["422"] = {
                    "description": "Not valid: what was sent, or what it would write",
                    "content": {"application/json": {"schema": ERROR_REF}},
                }
            for status, description in (("4XX", "Refused"), ("5XX", "Failed")):
                responses.setdefault(
                    status,
                    {
                        "description": description,
                        "content": {"application/json": {"schema": ERROR_REF}},
                    },
                )
    # (unless something else still names them)
    for name in FASTAPI_VALIDATION:
        found = schemas.pop(name, None)
        if found is not None and f'"#/components/schemas/{name}"' in json.dumps(
            document
        ):
            schemas[name] = found
    return document


def declare_errors_in(app: FastAPI) -> None:
    """Make the app's document with `declare_errors` (kept, as FastAPI keeps its own)"""
    make = app.openapi

    def openapi() -> dict[str, Any]:
        if app.openapi_schema is None:
            app.openapi_schema = declare_errors(make())
        return app.openapi_schema

    app.openapi = openapi  # ty: ignore[invalid-assignment]


def make_openapi_in_a_thread(app: FastAPI) -> None:
    """Put FastAPI's own route for the document behind one that has it made off the event loop"""
    if not app.openapi_url:
        return
    found = next(
        (
            (index, route)
            for index, route in enumerate(app.router.routes)
            if isinstance(route, Route) and route.path == app.openapi_url
        ),
        None,
    )
    if found is None:
        return
    index, route = found
    answer = route.endpoint
    making = asyncio.Lock()

    async def openapi(request: Request) -> Response:
        if app.openapi_schema is None:
            async with making:
                if app.openapi_schema is None:
                    await asyncio.to_thread(app.openapi)
        return await answer(request)

    app.router.routes[index] = Route(app.openapi_url, openapi, include_in_schema=False)


# RapiDoc is served from this package (`static/rapidoc/`, MIT: the LICENSE is beside it), not loaded from a CDN: a
# script from another site would run on the API's origin, with whatever the page holds. The version is in the URL,
# so a browser that has kept the old one asks for the new one when the package changes it
RAPIDOC_VERSION = "12.0.0"
RAPIDOC_FILE = Path(__file__).parent / "static" / "rapidoc" / "rapidoc-min.js"


def add_rapidoc(app: FastAPI, path: str = "/docs") -> None:
    """The interactive documentation of the API, at `path` (and its script at `path/rapidoc-min.js`)"""
    if not app.openapi_url:
        return
    script = f"{path}/rapidoc-min.js"
    # (no `persist-auth`: a token typed into the page is not kept in the browser's storage)
    page = f"""<!doctype html>
<html>
<head>
<meta charset="utf-8">
<title>{html.escape(app.title)} - API</title>
<script type="module" src="{script}?v={RAPIDOC_VERSION}"></script>
</head>
<body>
<rapi-doc spec-url="{html.escape(app.openapi_url)}" render-style="focused" schema-style="table"
  schema-expand-level="1" show-method-in-nav-bar="as-plain-text" allow-spec-url-load="false"
  allow-spec-file-load="false"></rapi-doc>
</body>
</html>
"""

    async def docs(request: Request) -> Response:
        return HTMLResponse(page)

    async def rapidoc(request: Request) -> Response:
        return FileResponse(
            RAPIDOC_FILE,
            media_type="text/javascript",
            headers={"Cache-Control": "public, max-age=31536000, immutable"},
        )

    app.router.routes.append(Route(path, docs, include_in_schema=False))
    app.router.routes.append(Route(script, rapidoc, include_in_schema=False))
