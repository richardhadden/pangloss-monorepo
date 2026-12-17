"""The OpenAPI document is one a client can be generated from: valid OpenAPI 3.1 (checked by its structure: no
validator is a dependency), every operation with an id of its own that is readable and stable, and the errors
declared as the API sends them (`pangloss_api/openapi.py`). Made for the kitchen-sink models of `pangloss-models`'
tests, and, in a process of its own, with every installed app that has routes"""

import json
import re
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest
from conftest import PASSWORD  # noqa: F401
from fastapi.routing import APIRoute
from pangloss_api import create_app
from pangloss_api.openapi import operation_id

SUPPORT = Path(__file__).parents[2] / "pangloss-models/tests/support"
METHODS = ("get", "put", "post", "delete", "patch", "head", "options", "trace")


@pytest.fixture
def document(settings):
    sys.path.insert(0, str(SUPPORT))
    try:
        import kitchen_sink

        kitchen_sink.declare()
        yield create_app().openapi()
    finally:
        sys.path.remove(str(SUPPORT))
        sys.modules.pop("kitchen_sink", None)


def operations(document: dict):
    for path, item in document["paths"].items():
        for method in METHODS:
            if method in item:
                yield path, method, item[method]


def problems_of(document: dict) -> list[str]:
    """What is wrong with the document as OpenAPI 3.1, or as a source for a generated client"""
    found: list[str] = []
    if not str(document.get("openapi", "")).startswith("3.1."):
        found.append(f"openapi is {document.get('openapi')!r}")
    if not document.get("info", {}).get("title") or "version" not in document.get(
        "info", {}
    ):
        found.append("info has no title or version")
    schemas = document.get("components", {}).get("schemas", {})
    seen: dict[str, str] = {}
    for path, method, operation in operations(document):
        where = f"{method.upper()} {path}"
        if not path.startswith("/"):
            found.append(f"{path} does not start with /")
        identifier = operation.get("operationId")
        if not identifier or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", identifier):
            found.append(f"{where} has the operation id {identifier!r}")
        elif identifier in seen:
            found.append(f"{where} has the id of {seen[identifier]}: {identifier}")
        else:
            seen[identifier] = where
        responses = operation.get("responses")
        if not responses:
            found.append(f"{where} has no responses")
            continue
        for status, response in responses.items():
            if not re.fullmatch(r"[1-5](\d\d|XX)|default", status):
                found.append(f"{where} has the response {status!r}")
            if "description" not in response:
                found.append(f"{where} {status} has no description")
        # (each parameter of the path is declared)
        declared = {
            parameter["name"]
            for parameter in operation.get("parameters", [])
            if parameter.get("in") == "path"
        }
        for name in re.findall(r"\{(\w+)\}", path):
            if name not in declared:
                found.append(f"{where} does not declare the path parameter {name}")
        for parameter in operation.get("parameters", []):
            if parameter.get("in") not in ("query", "header", "path", "cookie"):
                found.append(f"{where}: parameter {parameter.get('name')} is nowhere")
            if parameter.get("in") == "path" and parameter.get("required") is not True:
                found.append(
                    f"{where}: path parameter {parameter['name']} not required"
                )
    # (every reference is to something there)
    for reference in set(re.findall(r'"\$ref": "([^"]+)"', json.dumps(document))):
        if not reference.startswith("#/components/schemas/"):
            found.append(f"a reference outside the schemas: {reference}")
        elif reference.removeprefix("#/components/schemas/") not in schemas:
            found.append(f"a reference to nothing: {reference}")
    return found


def test_the_document_is_valid_and_each_operation_has_an_id_of_its_own(document):
    assert problems_of(document) == []
    ids = [operation["operationId"] for _, _, operation in operations(document)]
    assert len(ids) == len(set(ids)) > 50
    # the routes of a model give their own ids; the others are named by their function and their router's tag
    assert document["paths"]["/api/Person/{ref}"]["get"]["operationId"] == "get_Person"
    assert document["paths"]["/api/users/me"]["get"]["operationId"] == "users_read_me"
    assert document["paths"]["/api/users/token"]["post"]["operationId"] == (
        "users_get_tokens"
    )


def test_the_errors_are_declared_as_they_are_sent(document):
    schemas = document["components"]["schemas"]
    # (FastAPI's description of pydantic's 422 is not what the API sends: `validation.py`)
    assert "HTTPValidationError" not in schemas and "ValidationError" not in schemas
    error = schemas["PanglossError"]
    assert error["required"] == ["detail"]
    assert {"detail", "error", "currentVersion", "mergedInto"} <= set(
        error["properties"]
    )
    problem = schemas["PanglossProblem"]
    assert problem["required"] == ["loc", "msg", "type"]
    assert {"model", "input"} <= set(problem["properties"])
    reference = {"$ref": "#/components/schemas/PanglossError"}
    for path, method, operation in operations(document):
        responses = operation["responses"]
        for status in ("4XX", "5XX", *(["422"] if "422" in responses else [])):
            content = responses[status]["content"]["application/json"]
            assert content["schema"] == reference, (method, path, status)
    # (a write's 422 is there, and the update's other refusals with it)
    update = document["paths"]["/api/Person/{ref}"]["put"]["responses"]
    assert "422" in update and "4XX" in update


def test_an_operation_id_is_the_function_after_its_routers_tag():
    def route(name: str, tags: list) -> APIRoute:
        async def endpoint():
            return None

        endpoint.__name__ = name
        return APIRoute("/x", endpoint, tags=tags)

    assert operation_id(route("read_me", ["Users"])) == "users_read_me"
    assert operation_id(route("review_queue", ["review"])) == "review_queue"
    assert operation_id(route("search", ["search"])) == "search"
    assert operation_id(route("health", [])) == "health"
    assert operation_id(route("get_tree", ["create-heads"])) == "create_heads_get_tree"


# (in a process of its own: an app's models are imported once in a process, and the registry of these tests is
# emptied before each. The backend is Memgraph's at an address where nothing listens, and making a connection at all
# fails the script: making the document connects to nothing)
EVERY_APP = textwrap.dedent(
    """
    import json, socket, sys
    sys.path.insert(0, {support!r})
    sys.path.insert(0, {tests!r})
    from pangloss_core import BaseSettings
    from pangloss_memgraph.databases.memgraph.settings import MemgraphDatabaseSettings
    from pydantic import AnyHttpUrl

    class Settings(BaseSettings[MemgraphDatabaseSettings]):
        PROJECT_NAME: str = "Test"
        BACKEND_CORS_ORIGINS: list = []
        INSTALLED_APPS: list[str] = {apps!r}
        STORAGE: str = "pangloss_memgraph:storage"
        DATABASE: MemgraphDatabaseSettings = MemgraphDatabaseSettings(
            DB_URL="bolt://127.0.0.1:9", DB_USERNAME="x", DB_PASSWORD="x", DATABASE_NAME="x"
        )
        INTERFACE_LANGUAGES: list[str] = []
        AUTHJWT_SECRET_KEY: str = "a secret for the tests, of a decent length"
        ENTITY_BASE_URL: AnyHttpUrl = AnyHttpUrl("http://test.com/")

    Settings()

    def refused(*args, **kwargs):
        raise AssertionError("making the document connected to something")

    socket.socket.connect = refused
    socket.create_connection = refused
    import kitchen_sink

    if {kitchen!r}:
        kitchen_sink.declare()
    from pangloss_api import create_app

    print(json.dumps(create_app().openapi()))
    """
)
# Every app with routes but `pangloss_rdf`, which is made apart with the kitchen sink; with every app the kitchen sink is
# left out, as its `Date` is a second class of the name of `pangloss_dates`' (refused as it is declared)
EVERY_APP_WITH_ROUTES = [
    "pangloss_admin",
    "pangloss_history",
    "pangloss_review",
    "pangloss_typology",
    "pangloss_dates",
    "pangloss_calendar",
    "pangloss_derived",
    "pangloss_library",
    "pangloss_criteria",
    "pangloss_zotero",
    "pangloss_vectors",
    "pangloss_names",
    "pangloss_reconcile",
    "pangloss_compare",
    "pangloss_network",
    "pangloss_interface",
    "pangloss_sdk_server",
]


@pytest.mark.parametrize(
    "apps",
    [EVERY_APP_WITH_ROUTES, ["pangloss_rdf", "pangloss_admin", "pangloss_review"]],
    ids=["every-app", "rdf"],
)
def test_with_every_app_the_document_is_valid_and_made_without_a_database(apps):
    script = EVERY_APP.format(
        support=str(SUPPORT),
        tests=str(Path(__file__).parent),
        apps=apps,
        kitchen="pangloss_dates" not in apps,
    )
    made = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, timeout=300
    )
    assert made.returncode == 0, made.stderr[-3000:]
    document = json.loads(made.stdout.strip().splitlines()[-1])
    assert problems_of(document) == []
    # (no operation is left with FastAPI's id: the name, the path and the method run together)
    noisy = [
        operation["operationId"]
        for _, method, operation in operations(document)
        if re.search(rf"_api_\w*_{method}$", operation["operationId"])
    ]
    assert noisy == []
    # (what answers a file or RDF does not say it is JSON)
    paths = document["paths"]
    if "pangloss_rdf" in apps:
        answer = paths["/api/rdf/{type_name}/{item_id}"]["get"]["responses"]["200"]
        assert "text/turtle" in answer["content"]
        assert "application/json" not in answer["content"]
    if "pangloss_admin" in apps:
        answer = paths["/api/admin/jobs/{job_id}/files/{name}"]["get"]["responses"]
        assert set(answer["200"]["content"]) == {"application/octet-stream"}
    if "pangloss_sdk_server" in apps:
        answer = paths["/api/sdk/download/{filename}"]["get"]["responses"]["200"]
        assert "application/json" not in answer["content"]


def test_who_cites_a_document_is_declared_with_the_version_each_citation_cited(
    settings, monkeypatch
):
    """(`citedVersion`: for a link to history from the version cited. The route is there for a storage that says who
    cites: the fake one is given the operation)"""
    from fake_api_db import exposed_functions

    async def cited_by(id, unprotected=False):
        return []

    monkeypatch.setattr(exposed_functions, "cited_by", cited_by, raising=False)
    sys.path.insert(0, str(SUPPORT))
    try:
        import kitchen_sink

        kitchen_sink.declare()
        document = create_app().openapi()
    finally:
        sys.path.remove(str(SUPPORT))
        sys.modules.pop("kitchen_sink", None)
    response = document["paths"]["/api/Factoid/{id}/cited"]["get"]["responses"]["200"]
    schema = response["content"]["application/json"]["schema"]
    assert schema["type"] == "array"
    row = document["components"]["schemas"][schema["items"]["$ref"].split("/")[-1]]
    assert {
        "citation",
        "target",
        "targetLabel",
        "citedVersion",
        "changed",
        "id",
        "type",
        "label",
        "published",
        "hidden",
    } == set(row["properties"])
