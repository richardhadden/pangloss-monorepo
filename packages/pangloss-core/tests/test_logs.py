import io
import json
import logging

import pytest
from pangloss_core import logs

JWT = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJqb2huIn0.c2lnbmF0dXJlLXZhbHVl"


@pytest.fixture
def stream():
    stream = io.StringIO()
    yield stream
    logger = logging.getLogger("pangloss")
    for handler in list(logger.handlers):
        if getattr(handler, logs.HANDLER_MARKER, False):
            logger.removeHandler(handler)
    logger.setLevel(logging.NOTSET)


@pytest.mark.parametrize(
    "text",
    [
        f"token {JWT} was refused",
        "Authorization: Bearer abcdefgh12345678",
        "header Basic dXNlcjpwYXNzd29yZA== sent",
        "personal token pgl_abcdefgh12345678 made",
        "form password=hunter2 given",
        "{'password': 'hunter2'}",
    ],
)
def test_secrets_are_redacted(text):
    redacted = logs.redact(text)
    for secret in (JWT, "abcdefgh12345678", "dXNlcjpwYXNzd29yZA==", "hunter2"):
        assert secret not in redacted
    assert logs.REDACTED in redacted


@pytest.mark.parametrize(
    "text,expected",
    [
        ('{"password": "hunter2"}', '{"password": "[redacted]"}'),
        ("{'password': 'hunter2'}", "{'password': '[redacted]'}"),
        ("password=hunter2&x=1", "password=[redacted]&x=1"),
    ],
)
def test_a_redacted_value_keeps_its_quotes(text, expected):
    assert logs.redact(text) == expected


def test_ordinary_text_is_not_changed():
    text = "Login: 'john' from 127.0.0.1 (token); write create Person 1234 v1"
    assert logs.redact(text) == text


def test_text_format_has_level_logger_and_request_id(stream):
    logs.configure_logging("INFO", "text", stream)
    token = logs.request_id.set("abc123")
    try:
        logging.getLogger("pangloss.test").info("hello %s", "there")
    finally:
        logs.request_id.reset(token)
    line = stream.getvalue().strip()
    assert "INFO pangloss.test [abc123] hello there" in line


def test_text_format_without_a_request(stream):
    logs.configure_logging("INFO", "text", stream)
    logging.getLogger("pangloss.test").info("quiet")
    assert "INFO pangloss.test quiet" in stream.getvalue()


def test_json_lines_are_parseable(stream):
    logs.configure_logging("INFO", "json", stream)
    token = logs.request_id.set("abc123")
    try:
        logging.getLogger("pangloss.test").warning("a %s", "warning")
        try:
            raise ValueError("boom")
        except ValueError:
            logging.getLogger("pangloss.test").exception("failed")
    finally:
        logs.request_id.reset(token)
    first, second = (json.loads(line) for line in stream.getvalue().splitlines())
    assert first["level"] == "WARNING"
    assert first["logger"] == "pangloss.test"
    assert first["message"] == "a warning"
    assert first["request_id"] == "abc123"
    assert "time" in first
    assert "ValueError: boom" in second["exception"]


@pytest.mark.parametrize("format", ["json", "text"])
@pytest.mark.parametrize(
    "secret, leaked",
    [
        (f"bad token {JWT}", JWT),
        # (a JSON body: `json.dumps` escapes the quotes, so it must be redacted before that)
        ('body {"password": "hunter2"}', "hunter2"),
        ("body {'password': 'hunter2'}", "hunter2"),
    ],
)
def test_a_secret_in_a_message_or_an_exception_is_redacted(
    stream, format, secret, leaked
):
    logs.configure_logging("INFO", format, stream)
    logger = logging.getLogger("pangloss.test")
    logger.warning(secret)
    try:
        raise ValueError(secret)
    except ValueError:
        logger.exception("failed")
    assert leaked not in stream.getvalue()


def test_the_level_is_applied_and_calling_again_replaces_the_handler(stream):
    logs.configure_logging("WARNING", "text", stream)
    logs.configure_logging("WARNING", "text", stream)
    logger = logging.getLogger("pangloss.test")
    logger.info("not shown")
    logger.warning("shown")
    assert stream.getvalue().count("shown") == 1
    assert "not shown" not in stream.getvalue()


def test_configure_from_settings(stream):
    class Settings:
        LOG_LEVEL = "DEBUG"
        LOG_FORMAT = "json"

    logs.configure_from_settings(Settings())
    assert logging.getLogger("pangloss").level == logging.DEBUG
    handler = next(
        h
        for h in logging.getLogger("pangloss").handlers
        if getattr(h, logs.HANDLER_MARKER, False)
    )
    assert isinstance(handler.formatter, logs.JsonFormatter)


def test_the_value_of_a_secret_setting_is_hidden_in_a_line_and_its_traceback(
    stream, monkeypatch, tmp_path
):
    """Whoever wrote the message: the value of each secret setting of the settings in use, by the setting's name"""
    monkeypatch.chdir(tmp_path)  # (no `.env`)
    from pangloss_core import settings as core_settings
    from pydantic import AnyHttpUrl

    made_up = "made-up-key-value-90c2d1"

    class Project(core_settings.BaseSettings[core_settings.DatabaseSettings]):
        PROJECT_NAME: str = "Test"
        BACKEND_CORS_ORIGINS: list = []
        INSTALLED_APPS: list[str] = []
        STORAGE: str | None = "somewhere:storage"
        DATABASE: core_settings.DatabaseSettings = core_settings.DatabaseSettings()
        AUTHJWT_SECRET_KEY: str = "a secret for the tests, of a decent length"
        ENTITY_BASE_URL: AnyHttpUrl = AnyHttpUrl("http://test.com/")
        SERVICE_KEY: str = made_up

    saved = core_settings.__dict__.get("SETTINGS")
    try:
        Project()
        logs.configure_logging("INFO", "json", stream=stream)
        logger = logging.getLogger("pangloss.test")
        try:
            raise RuntimeError(f"the service refused {made_up}")
        except RuntimeError:
            logger.exception("calling with %s", made_up)
    finally:
        if saved is None:
            core_settings.__dict__.pop("SETTINGS", None)
        else:
            core_settings.SETTINGS = saved

    entry = json.loads(stream.getvalue())
    assert made_up not in stream.getvalue()
    assert entry["message"] == "calling with <SERVICE_KEY: (a secret, not shown)>"
    assert "RuntimeError: the service refused <SERVICE_KEY" in entry["exception"]


def test_the_lines_of_uvicorns_own_loggers_hide_a_secret_setting_in_a_path_and_a_traceback(
    stream, monkeypatch, tmp_path
):
    """uvicorn formats its own lines (an access line's path, an error's traceback): a filter on its loggers redacts each
    record before, and outlives the configuration uvicorn gives its loggers (`dictConfig`), whichever comes first"""
    uvicorn_config = pytest.importorskip("uvicorn.config")
    import logging.config

    from uvicorn.logging import AccessFormatter, DefaultFormatter

    monkeypatch.chdir(tmp_path)  # (no `.env`)
    from pangloss_core import settings as core_settings
    from pydantic import AnyHttpUrl

    made_up = "made-up-api-token-7d41b9"

    class Project(core_settings.BaseSettings[core_settings.DatabaseSettings]):
        PROJECT_NAME: str = "Test"
        BACKEND_CORS_ORIGINS: list = []
        INSTALLED_APPS: list[str] = []
        STORAGE: str | None = "somewhere:storage"
        DATABASE: core_settings.DatabaseSettings = core_settings.DatabaseSettings()
        AUTHJWT_SECRET_KEY: str = "a secret for the tests, of a decent length"
        ENTITY_BASE_URL: AnyHttpUrl = AnyHttpUrl("http://test.com/")
        SERVICE_TOKEN: str = made_up

    saved = core_settings.__dict__.get("SETTINGS")
    names = ("uvicorn", "uvicorn.error", "uvicorn.access")
    before = {
        name: (
            list(logging.getLogger(name).filters),
            list(logging.getLogger(name).handlers),
            logging.getLogger(name).propagate,
            logging.getLogger(name).level,
        )
        for name in names
    }
    access, error = io.StringIO(), io.StringIO()
    try:
        Project()
        logs.configure_logging("INFO", "text", stream=stream)
        # (as uvicorn does when it starts, after the app's logging or before it)
        logging.config.dictConfig(uvicorn_config.LOGGING_CONFIG)
        access_handler = logging.StreamHandler(access)
        access_handler.setFormatter(
            AccessFormatter(
                '%(client_addr)s - "%(request_line)s" %(status_code)s', use_colors=False
            )
        )
        logging.getLogger("uvicorn.access").handlers = [access_handler]
        error_handler = logging.StreamHandler(error)
        error_handler.setFormatter(
            DefaultFormatter("%(levelname)s %(message)s", use_colors=False)
        )
        logging.getLogger("uvicorn.error").handlers = [error_handler]

        logging.getLogger("uvicorn.access").info(
            '%s - "%s %s HTTP/%s" %d',
            "127.0.0.1:5000",
            "GET",
            f"/api/things?key={made_up}",
            "1.1",
            200,
        )
        try:
            raise RuntimeError(f"the service refused {made_up}")
        except RuntimeError as exc:
            logging.getLogger("uvicorn.error").error(
                "Exception in ASGI application", exc_info=exc
            )
    finally:
        if saved is None:
            core_settings.__dict__.pop("SETTINGS", None)
        else:
            core_settings.SETTINGS = saved
        for name, (filters, handlers, propagate, level) in before.items():
            logger = logging.getLogger(name)
            logger.filters, logger.handlers = filters, handlers
            logger.propagate, logger.level = propagate, level

    assert made_up not in access.getvalue() and made_up not in error.getvalue()
    assert '"GET /api/things?key=<SERVICE_TOKEN' in access.getvalue()
    assert access.getvalue().rstrip().endswith("200 OK")
    assert "RuntimeError: the service refused <SERVICE_TOKEN" in error.getvalue()
    assert "Exception in ASGI application" in error.getvalue()
