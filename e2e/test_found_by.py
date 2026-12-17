"""Why an item was found, where a search of a class finds it by text that is not its label (`Searchable()`, an alias;
`Searchable(of="named")`, what a naming says of a person): the words, small, after its chip, in the list page, the quick
search with a type, and the search of a relation's field. implementation_docs/search-text.md"""

import time
import urllib.parse
from types import SimpleNamespace

import pytest
from helpers import hydrated
from playwright.sync_api import Page, expect


def until_found_by(api, word: str, person: str, seconds: float = 30) -> list[str]:
    """The words `GET /api/Person?q=word` says the person was found by, once it says any: asked again until then (what
    a naming says of a person is written by the worker, a moment after the naming is saved)"""
    deadline = time.monotonic() + seconds
    while True:
        answer = api.ok("GET", f"/api/Person?q={urllib.parse.quote(word)}")
        words = (answer.get("foundBy") or {}).get(person)
        if words:
            return words
        if time.monotonic() > deadline:
            raise AssertionError(f"{person} was not found by {word!r}: {answer}")
        time.sleep(0.3)


@pytest.fixture
def people(types) -> SimpleNamespace:
    """Charlemagne, known also as "Karolus Magnus", and Karlmann, whose label has the word; nothing else of theirs"""
    api = types.admin()

    def made(label: str, aliases: list[str]) -> str:
        return api.ok("POST", "/api/Person", {"label": label, "has_role": [], "aliases": aliases})["id"]

    return SimpleNamespace(
        api=api,
        charlemagne=made("Charlemagne", ["Karolus Magnus"]),
        karlmann=made("Karlmann", []),
    )


def found_by(page: Page, label: str):
    """The words said after the row of `label` in the list"""
    return page.locator("main ul li", has=page.get_by_role("link", name=label)).get_by_test_id("found-by")


def test_the_list_says_what_an_item_was_found_by_where_its_label_lacks_the_word(page: Page, people):
    page.goto("/Person")
    hydrated(page)
    page.get_by_role("searchbox").fill("Karolus")
    page.wait_for_url("**/Person?q=Karolus")
    row = page.get_by_role("link", name="Charlemagne")
    expect(row).to_be_visible()
    expect(found_by(page, "Charlemagne")).to_have_text('found by "karolus"')
    expect(found_by(page, "Charlemagne")).to_have_attribute("title", 'found by "karolus"')
    # (the row is as tall as one with no words)
    box = row.bounding_box()
    assert box is not None and 30 <= box["height"] <= 40
    expect(page.get_by_title("Found", exact=True)).to_have_text("1")

    # (a word of the label: nothing more is said)
    page.get_by_role("searchbox").fill("Charlemagne")
    page.wait_for_url("**/Person?q=Charlemagne")
    expect(page.get_by_role("link", name="Charlemagne")).to_be_visible()
    expect(page.get_by_test_id("found-by")).to_have_count(0)


def test_a_card_of_the_projects_own_draws_in_a_list_what_an_item_was_found_by(page: Page, types):
    """`Codex` has its own view card (`roles:CodexCard`, the e2e project's interface module), which draws its rows in a
    list too: the list gives it `foundBy` (`ViewCardProps.foundBy`), and the card says the words with core's
    `foundByWords`"""
    api = types.admin()
    api.ok("POST", "/api/Codex", {"label": "Codex Aureus", "shelfmarks": ["Clm 14000"]})
    api.ok("POST", "/api/Codex", {"label": "Codex Clm", "shelfmarks": []})
    page.goto("/Codex")
    hydrated(page)
    page.get_by_role("searchbox").fill("14000")
    page.wait_for_url("**/Codex?q=14000")
    card = page.get_by_test_id("codex-card").filter(has_text="Codex Aureus")
    expect(card).to_have_attribute("data-card", "result")
    expect(card.get_by_test_id("codex-card-found-by")).to_have_text('found by "14000"')
    # (the core's row is not drawn for it)
    expect(page.get_by_test_id("found-by")).to_have_count(0)

    # (a word of the label: the card is given no words)
    page.get_by_role("searchbox").fill("Clm")
    page.wait_for_url("**/Codex?q=Clm")
    expect(page.get_by_test_id("codex-card")).to_have_count(2)
    expect(
        page.get_by_test_id("codex-card").filter(has_text="Codex Clm").get_by_test_id("codex-card-found-by")
    ).to_have_count(0)
    expect(
        page.get_by_test_id("codex-card").filter(has_text="Codex Aureus").get_by_test_id("codex-card-found-by")
    ).to_have_text('found by "clm"')


def test_a_name_a_naming_gives_finds_the_person_once_saved(page: Page, people):
    # (only a naming in a factoid says "Carolinus" of him)
    people.api.ok(
        "POST",
        "/api/Factoid",
        {
            "label": "Charlemagne is called Carolinus",
            "namings": [
                {
                    "type": "Naming",
                    "label": "Carolinus",
                    "named": {"type": "Person", "id": people.charlemagne},
                    "first_name": "Carolinus",
                }
            ],
        },
    )
    assert until_found_by(people.api, "carolinus", people.charlemagne) == ["carolinus"]
    page.goto("/Person?q=carolinus")
    hydrated(page)
    expect(found_by(page, "Charlemagne")).to_have_text('found by "carolinus"')
    # (a word of the label and a word only the naming has, together)
    page.get_by_role("searchbox").fill("charlem carolinus")
    expect(found_by(page, "Charlemagne")).to_have_text('found by "carolinus"')
    expect(page.get_by_title("Found", exact=True)).to_have_text("1")


def test_the_quick_search_with_a_type_says_what_an_item_was_found_by(page: Page, people):
    page.goto("/?q=karolus&type=Person")
    hydrated(page)
    item = page.locator("main li", has=page.get_by_role("link", name="Charlemagne"))
    expect(item.get_by_test_id("found-by")).to_have_text('found by "karolus"')
    # (after the chip, not in it)
    expect(item.get_by_role("link", name="Charlemagne")).not_to_contain_text("found by")
    expect(page.locator("main li", has=page.get_by_role("link", name="Karlmann"))).to_have_count(0)


def test_a_fields_search_offers_the_person_by_an_alias_and_puts_only_the_person_in_the_field(
    logged_in: Page, people
):
    page = logged_in
    page.goto("/Statement/new")
    hydrated(page)
    page.get_by_label("Label", exact=True).fill("Of an emperor")
    page.get_by_label("Text", exact=True).fill("Something happened")
    page.get_by_label("Find Person…").fill("Karolus")
    option = page.get_by_role("option", name="Charlemagne")
    expect(option.get_by_test_id("found-by")).to_have_text('found by "karolus"')
    option.click()
    # (the person's chip, with its label alone)
    expect(page.locator("main form").get_by_text("Charlemagne", exact=True)).to_be_visible()
    expect(page.get_by_test_id("found-by")).to_have_count(0)
    page.get_by_role("button", name="Save", exact=True).click()
    expect(page.get_by_role("heading", name="Of an emperor")).to_be_visible()
    # (in the saved item's fields: the section "Similar" after them may list the person too, as other tests leave the
    # world)
    expect(page.locator("main dl").get_by_role("link", name="Person Charlemagne", exact=True).first).to_be_visible()


def test_a_fields_search_says_an_entity_was_found_by_the_label_of_one_merged_into_it(
    logged_in: Page, people
):
    page = logged_in
    absorbed = people.api.ok(
        "POST", "/api/Person", {"label": "Rex Francorum", "has_role": [], "aliases": []}
    )["id"]
    people.api.ok(
        "POST", f"/api/Person/{people.charlemagne}/merge", {"absorb": absorbed}
    )
    page.goto("/Statement/new")
    hydrated(page)
    page.get_by_label("Find Person…").fill("Francorum")
    option = page.get_by_role("option", name="Charlemagne")
    expect(option.get_by_test_id("merged-label")).to_have_text("merged: Rex Francorum")
    expect(option.get_by_test_id("found-by")).to_have_count(0)


def test_search_everything_finds_an_entity_by_the_label_of_one_merged_into_it(
    page: Page, people
):
    absorbed = people.api.ok(
        "POST", "/api/Person", {"label": "Rex Francorum", "has_role": [], "aliases": []}
    )["id"]
    people.api.ok(
        "POST", f"/api/Person/{people.charlemagne}/merge", {"absorb": absorbed}
    )
    # (the homepage's search, of every class)
    page.goto("/")
    hydrated(page)
    page.get_by_role("searchbox", name="Quick search").fill("Francorum")
    item = page.locator("main li", has=page.get_by_role("link", name="Charlemagne"))
    expect(item.get_by_test_id("merged-label")).to_have_text("merged: Rex Francorum")
    expect(page.locator("main li", has=page.get_by_role("link", name="Rex Francorum"))).to_have_count(0)
