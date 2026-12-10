from fastapi import FastAPI
from fastapi.testclient import TestClient
from pangloss_interface.api import router

client = TestClient(FastAPI())
client.app.include_router(router)  # type: ignore[union-attr]


def test_health():
    assert client.get("/api/interface/health").json() == {"status": "ok"}


def test_there_are_no_session_routes_here_logging_in_is_the_apis_own():
    # (the stubs that answered 501 were taken out: the interface uses /api/users/session)
    assert {getattr(route, "path", None) for route in router.routes} == {
        "/api/interface/health"
    }
    for method in ("post", "get", "delete"):
        assert getattr(client, method)("/api/interface/session").status_code == 404


def test_the_js_is_where_the_commands_expect():
    from pangloss_interface.paths import APP_PATH, CORE_PATH, JS_ROOT

    for path in (
        JS_ROOT / "package.json",
        APP_PATH / "package.json",
        CORE_PATH / "package.json",
    ):
        assert path.is_file(), path
