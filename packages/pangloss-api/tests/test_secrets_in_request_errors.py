"""No answer to a request that failed, and no log line, shows the value of a secret setting, whatever raised the
error and however it was written (`pangloss_api.errors.HideSecrets`, `pangloss_core.logs.redact`). The secrets
here are made up; no database"""

import io
import json
import logging

import pytest
from conftest import Settings
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pangloss_api import create_app
from pangloss_core import logs
from pangloss_core.logs import configure_logging
from pangloss_models import PanglossWriteRefused

# (made up for the tests: never a real setting's value)
LONG = "made-up-token-value-5c1e0a"
SHORT = "q7x"


class WithSecrets(Settings):
    OWN_TOKEN: str = LONG
    OWN_PASSWORD: str = SHORT


@pytest.fixture
def secret_client(settings):
    WithSecrets()
    app = create_app()

    @app.get("/raises/refusal")
    async def refusal():
        raise PanglossWriteRefused(f"refused: the token {LONG} is wrong")

    @app.get("/raises/http")
    async def http():
        raise HTTPException(400, detail=f"the password is {SHORT}, and {LONG!r}")

    @app.get("/raises/bug")
    async def bug():
        raise RuntimeError(f"connecting with {LONG} and password={SHORT}")

    @app.get("/raises/long")
    async def long():
        # (over the size `GZipMiddleware` compresses from)
        raise HTTPException(422, detail=f"{'padding ' * 300} {LONG}")

    @app.get("/fine")
    async def fine():
        return {"said": "a short word: q7x stands here, in a 200"}

    log = io.StringIO()
    configure_logging("DEBUG", stream=log)
    yield TestClient(app, raise_server_exceptions=False), log
    logger = logging.getLogger("pangloss")
    for handler in list(logger.handlers):
        if getattr(handler, logs.HANDLER_MARKER, False):
            logger.removeHandler(handler)
    logger.setLevel(logging.NOTSET)


@pytest.mark.parametrize(
    "path, status", [("refusal", 422), ("http", 400), ("bug", 500), ("long", 422)]
)
def test_an_error_raised_in_a_request_shows_no_secret_in_its_answer_or_the_log(
    secret_client, path, status
):
    client, log = secret_client

    response = client.get(f"/raises/{path}", headers={"Accept-Encoding": "gzip"})

    assert response.status_code == status
    assert LONG not in response.text
    assert SHORT not in json.dumps(response.json()).replace("\\u", "")
    assert LONG not in log.getvalue()
    assert f" {SHORT}" not in log.getvalue() and f"={SHORT}" not in log.getvalue()


def test_the_answer_says_which_setting_was_hidden(secret_client):
    client, _ = secret_client

    response = client.get("/raises/http")

    assert response.json()["detail"] == (
        "the password is <OWN_PASSWORD: (a secret, not shown)>, and "
        "<OWN_TOKEN: (a secret, not shown)>"
    )


def test_a_compressed_answer_is_compressed_again(secret_client):
    client, _ = secret_client

    response = client.get("/raises/long", headers={"Accept-Encoding": "gzip"})

    assert response.headers["content-encoding"] == "gzip"
    assert response.json()["detail"].endswith("<OWN_TOKEN: (a secret, not shown)>")
    assert int(response.headers["content-length"]) < len(response.text)


def test_a_traceback_in_the_log_shows_no_secret(secret_client):
    client, log = secret_client

    client.get("/raises/bug")

    said = log.getvalue()
    assert "Unhandled error in GET /raises/bug" in said
    assert "RuntimeError: connecting with <OWN_TOKEN: (a secret, not shown)>" in said


def test_an_answer_that_is_no_error_is_left_as_it_is(secret_client):
    client, _ = secret_client

    response = client.get("/fine")

    assert response.json() == {"said": "a short word: q7x stands here, in a 200"}


def test_a_short_secret_is_not_hidden_inside_other_words(secret_client):
    """A value under eight characters is hidden only where it stands as a word of its own (or quoted, or after its
    setting's name): one inside another word is left, so that a short secret does not eat ordinary words"""
    client, _ = secret_client
    app = client.app

    @app.get("/raises/word")  # ty: ignore[unresolved-attribute]
    async def word():
        raise HTTPException(400, detail="aq7xb is a word")

    assert client.get("/raises/word").json()["detail"] == "aq7xb is a word"
