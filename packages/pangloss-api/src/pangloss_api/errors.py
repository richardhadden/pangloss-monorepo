"""How errors from the database and models are reported to a client"""

import gzip
import json
import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic.alias_generators import to_camel
from pangloss_models import (
    PanglossClassChangeError,
    PanglossConflictError,
    PanglossCitedError,
    PanglossEntityInUseError,
    PanglossInstructionError,
    PanglossMergeBusyError,
    PanglossMergedError,
    PanglossMergeError,
    PanglossMergeNotAllowedError,
    PanglossMergeTooLargeError,
    PanglossNotDeletableError,
    PanglossNotDeletedError,
    PanglossNotFoundError,
    PanglossReadOnlyError,
    PanglossReferenceError,
    PanglossSearchTimeoutError,
    PanglossUserDisabledError,
    PanglossUserNotFoundError,
    PanglossVersionConflictError,
    PanglossWriteError,
    PanglossWriteRefused,
)
from pangloss_core.app_settings import hide_current_secrets
from pangloss_users import (
    PanglossInvalidUserError,
    PanglossLastAdminError,
    PanglossUserDoesNotExistError,
    PanglossUserError,
    PanglossUserExistsError,
)
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from pangloss_api.migration_watch import moved_after_failure, refusal
from pangloss_api.validation import validation_error_handler

logger = logging.getLogger("pangloss.api.errors")

# (an error is given the status of the first of these it is an instance of)
STATUS_FOR_ERROR: list[tuple[type[Exception], int]] = [
    (PanglossUserExistsError, 409),
    (PanglossUserDoesNotExistError, 404),
    (PanglossInvalidUserError, 422),
    (PanglossLastAdminError, 409),
    (PanglossUserError, 400),
    (PanglossNotFoundError, 404),
    (PanglossVersionConflictError, 412),
    (PanglossEntityInUseError, 409),
    (PanglossClassChangeError, 409),
    (PanglossConflictError, 409),
    (PanglossNotDeletedError, 409),
    (PanglossNotDeletableError, 400),
    (PanglossReferenceError, 422),
    (PanglossWriteRefused, 422),
    (PanglossInstructionError, 422),
    (PanglossUserDisabledError, 403),
    (PanglossUserNotFoundError, 403),
    (PanglossReadOnlyError, 503),
    (PanglossSearchTimeoutError, 504),
    # (a merge: not for this user, or only for an admin; the entities are being written; it cannot be made as
    # things are. And a write to an entity that was merged into another)
    (PanglossMergeNotAllowedError, 403),
    (PanglossMergeTooLargeError, 403),
    (PanglossMergeBusyError, 503),
    (PanglossMergeError, 409),
    (PanglossMergedError, 409),
    # (a change or removal of what other documents cite)
    (PanglossCitedError, 409),
    (PanglossWriteError, 400),
]


def camel_keys(row: dict) -> dict:
    return {to_camel(key): value for key, value in row.items()}


def status_for(error: Exception) -> int:
    return next(
        (code for kind, code in STATUS_FOR_ERROR if isinstance(error, kind)), 500
    )


async def error_handler(request: Request, error: Exception) -> JSONResponse:
    # (`error` is the class, for a client to raise the same one: see `pangloss-sdk`)
    content: dict = {"detail": str(error), "error": type(error).__name__}
    if isinstance(error, PanglossEntityInUseError):
        # What refers to the entity (it has been marked for deletion)
        content["referencedBy"] = [
            {key: str(value) for key, value in item.items()}
            for item in error.referenced_by
        ]
    path = getattr(error, "path", None)
    if isinstance(error, PanglossWriteError) and path:
        # (about a field: as a 422 of pydantic's is, so that a client shows it at the field, nested or not. A
        # refusal of a `@before_create` has one; any other only where a route says where it is: one of the heads of
        # `POST .../with-companions`)
        loc = [to_camel(part) if isinstance(part, str) else part for part in path]
        content["detail"] = [
            {"loc": ["body", *loc], "msg": str(error), "type": "refused"}
        ]
    headers = {}
    if isinstance(error, PanglossVersionConflictError) and error.current_version:
        # (what the version is now: to load again, and see what has been changed)
        content["currentVersion"] = error.current_version
        headers["ETag"] = f'"{error.current_version}"'
    if isinstance(error, PanglossReadOnlyError):
        headers["Retry-After"] = "30"  # (a migration takes a while: look again soon)
    if isinstance(error, PanglossMergeBusyError):
        headers["Retry-After"] = "5"
    if isinstance(error, PanglossMergedError) and error.merged_into:
        # (the entity it was merged into: the write is for that one)
        content["mergedInto"] = str(error.merged_into)
    if isinstance(error, PanglossCitedError):
        # (the citations in the way, each with the document it is in; and what would let the write through)
        content["changed"] = [camel_keys(row) for row in error.changed]
        content["removed"] = [camel_keys(row) for row in error.removed]
        content["fix"] = error.fix
    if isinstance(error, PanglossMergeTooLargeError):
        content["heads"], content["limit"] = error.heads, error.limit
    code = status_for(error)
    where = f"{request.method} {request.url.path}" if request else "(no request)"
    if isinstance(error, PanglossVersionConflictError):
        logger.warning(
            "Conflict on %s: %s (now version %s)", where, error, error.current_version
        )
    elif isinstance(error, PanglossReadOnlyError):
        logger.warning("Write refused during a migration: %s", where)
    else:
        logger.debug("%s -> %s %s", where, code, type(error).__name__)
    return JSONResponse(status_code=code, content=content, headers=headers)


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(RequestValidationError, validation_error_handler)
    app.add_exception_handler(PanglossUserError, error_handler)
    app.add_exception_handler(PanglossWriteError, error_handler)
    app.add_exception_handler(PanglossSearchTimeoutError, error_handler)


class ServerErrorResponder:
    """Answer a bug (an unhandled exception) with a `500` from inside the middleware.

    Starlette answers it from outside all middleware, so the response would not pass
    through `CORSMiddleware` and has no CORS headers: a browser then reports a CORS
    error instead of the status. This has to be added before `CORSMiddleware`, so
    that it is inside it."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        started = False

        async def send_tracking_start(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, receive, send_tracking_start)
        except Exception:
            if started:
                raise  # (too late to change the response)
            logger.exception("Unhandled error in %s %s", scope["method"], scope["path"])
            # (data the models do not fit is what a migration made under the server looks like: say that)
            moved = await moved_after_failure(scope)
            response = (
                refusal(moved)
                if moved is not None
                else JSONResponse(
                    status_code=500, content={"detail": "Internal server error"}
                )
            )
            await response(scope, receive, send)


def _hidden_in(value: Any) -> Any:
    """Every string of a JSON value with the secrets of the settings hidden"""
    if isinstance(value, str):
        return hide_current_secrets(value)
    if isinstance(value, list):
        return [_hidden_in(item) for item in value]
    if isinstance(value, dict):
        return {key: _hidden_in(item) for key, item in value.items()}
    return value


def without_secrets(body: bytes, content_type: str) -> bytes:
    """The body of an answer with the value of each secret setting hidden (`hide_current_secrets`): JSON string by
    string (a value with a quote in it is escaped in the text), anything else as text"""
    if "json" in content_type:
        try:
            parsed = json.loads(body)
        except ValueError:
            pass
        else:
            hidden = _hidden_in(parsed)
            if hidden == parsed:
                return body
            return json.dumps(
                hidden, ensure_ascii=False, separators=(",", ":")
            ).encode()
    text = body.decode("utf-8", errors="replace")
    hidden = hide_current_secrets(text)
    return body if hidden == text else hidden.encode()


class HideSecrets:
    """No answer of an error (a status of 400 or more) shows the value of a secret setting, whatever raised it and
    however it was written: an exception handler's `detail`, a route's `HTTPException`, an app's middleware. The
    value is hidden by the setting's name, as `pangloss_core.app_settings.hide_secrets` hides it (a value of fewer
    than `SHORTEST_HIDDEN` characters only where it stands as a word of its own). Outermost, so it sees every answer:
    one that `GZipMiddleware` compressed is read and compressed again. Other answers pass untouched, and are not held"""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        start: Message | None = None
        chunks: list[bytes] = []

        async def send_hidden(message: Message) -> None:
            nonlocal start
            if message["type"] == "http.response.start":
                if message["status"] < 400:
                    await send(message)
                    return
                start = message
                return
            if start is None or message["type"] != "http.response.body":
                await send(message)
                return
            chunks.append(message.get("body", b""))
            if message.get("more_body", False):
                return
            headers = MutableHeaders(scope=start)
            body = b"".join(chunks)
            compressed = headers.get("content-encoding") == "gzip"
            plain = gzip.decompress(body) if compressed else body
            hidden = without_secrets(plain, headers.get("content-type", ""))
            if hidden is not plain:
                body = gzip.compress(hidden) if compressed else hidden
                headers["content-length"] = str(len(body))
            await send(start)
            await send({"type": "http.response.body", "body": body})

        await self.app(scope, receive, send_hidden)
