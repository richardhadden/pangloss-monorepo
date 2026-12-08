"""What an item was found by (`found_by`, implementation_docs/search-text.md, "As built: step 4"), as the three
searches with words give it in their JSON: `foundBy` beside `results` on a page of a list (by id), and on each item of
autocomplete and of search-everything; and in their OpenAPI responses. The storage is the fake one: what is found is
the conformance suite's (`test_search_text_found.py`)"""

from uuid import uuid7

from fastapi.testclient import TestClient
from fake_api_db import exposed_functions
from pangloss_api import create_app
from pangloss_models import Entity
from pangloss_models.autocomplete import AutocompleteItem, AutocompleteResults
from test_model_routes import stub


def models():
    class Person(Entity):
        pass

    return Person


def found(*items: AutocompleteItem) -> AutocompleteResults:
    return AutocompleteResults(
        results=list(items),
        count=len(items),
        page=1,
        page_size=10,
        next_page=None,
        previous_page=None,
    )


def test_a_list_page_says_by_id_what_its_items_were_found_by(settings, monkeypatch):
    Person = models()
    client = TestClient(create_app())
    karl, rex = uuid7(), uuid7()

    async def list_(cls, **kwargs):
        return {
            "results": [
                {"type": "Person", "id": str(rex), "label": "Karolus Rex"},
                {"type": "Person", "id": str(karl), "label": "Charlemagne"},
            ],
            "count": 2,
            "page": 1,
            "page_size": 50,
            "next_page": None,
            "previous_page": None,
            "found_by": {str(karl): ["karolus"]},
        }

    stub(monkeypatch, Person, "list", list_)
    body = client.get("/api/Person", params={"q": "karolus"}).json()
    assert body["foundBy"] == {str(karl): ["karolus"]}
    assert "found_by" not in body
    assert all("foundBy" not in item for item in body["results"])


def test_an_item_of_autocomplete_and_of_search_everything_says_what_it_was_found_by(
    settings, monkeypatch
):
    models()
    client = TestClient(create_app())
    answer = found(
        AutocompleteItem(id=uuid7(), type="Person", label="Karolus Rex"),
        AutocompleteItem(
            id=uuid7(), type="Person", label="Charlemagne", found_by=["karolus"]
        ),
    )

    async def autocomplete(cls, search_terms, types=None, **kwargs):
        return answer

    async def search_everything(*args, **kwargs):
        return answer

    stub(monkeypatch, Entity, "autocomplete", autocomplete)
    monkeypatch.setattr(
        exposed_functions, "search_everything", search_everything, raising=False
    )
    for url in ("/api/autocomplete", "/api/search-everything"):
        body = client.get(url, params={"q": "karolus", "type": "Person"}).json()
        assert [(i["label"], i["foundBy"]) for i in body["results"]] == [
            ("Karolus Rex", None),
            ("Charlemagne", ["karolus"]),
        ], url


def test_the_openapi_document_has_found_by_on_a_page_and_on_an_item(settings):
    models()
    schemas = create_app().openapi()["components"]["schemas"]
    item = schemas["AutocompleteItem"]["properties"]["foundBy"]
    assert {"type": "array", "items": {"type": "string"}} in item["anyOf"]
    page = next(
        schema
        for name, schema in schemas.items()
        if name.startswith("_ListItems") and "Person" in name
    )
    by_id = page["properties"]["foundBy"]
    assert {
        "type": "object",
        "additionalProperties": {"type": "array", "items": {"type": "string"}},
    } in by_id["anyOf"]
