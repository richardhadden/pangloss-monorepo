"""Zotero in the interface (the module of `pangloss_zotero`): a new Book based on an item of the library (the *Zotero
item* row of its form, on its page or in a relation's dialog), the Book unlinked from the item again, and a Book made by
hand linked to an item (the two nodes become one). The fields the sync owns are never inputs. The items are written as the sync writes them, through Python: there is no Zotero here."""

import json
import re
import subprocess
import textwrap
from types import SimpleNamespace

import pytest
import neo4j
from conftest import (
    BIN,
    MEMGRAPH_AUTH,
    MEMGRAPH_URI,
    USERNAME,
    Stack,
    environment,
    forget,
)
from helpers import expand_nav, hydrated
from playwright.sync_api import Page, expect

# (written into the project and run there: the API will not let a person set the fields the sync owns)
SEED = textwrap.dedent(
    """
    import asyncio, datetime, json, sys

    from pangloss_cli import load_project
    from pangloss_models import initialise
    from pangloss_users import current_request_username
    from pydantic import AnyHttpUrl


    async def main():
        project = load_project()
        backend = project.require_database()
        project.import_models()
        initialise()
        from pangloss_zotero import ZoteroObject

        current_request_username.set(sys.argv[1])
        await backend.connect()
        made = {}
        try:
            for key in sys.argv[2:]:
                url = f"https://www.zotero.org/groups/1/items/{key}"
                await ZoteroObject.Create(
                    id=AnyHttpUrl(url),
                    create_new=True,
                    label=f"(Smith, {key})",
                    zotero_url=url,
                    zotero_library="groups/1",
                    zotero_key=key,
                    zotero_version=1,
                    zotero_synced_entity_version=1,
                    item_type="book",
                    title=f"The book {key}",
                    citation=f"(Smith, {key})",
                    creators="Smith, Ann; Jones, Bo",
                    language="fr",
                    synced_when=datetime.datetime(2026, 3, 4, 12, 30, tzinfo=datetime.timezone.utc),
                    zotero_data=json.dumps({
                        "url": "https://example.org/book",
                        "creators": [
                            {"creatorType": "author", "firstName": "Ann", "lastName": "Smith"},
                            {"creatorType": "seriesEditor", "name": "Jones, Bo"},
                        ],
                    }),
                ).save()
                made[key] = str((await ZoteroObject.get(AnyHttpUrl(url))).id)
        finally:
            await backend.disconnect()
        print(json.dumps(made))


    asyncio.run(main())
    """
)


def seed(stack: Stack, *keys: str) -> dict[str, str]:
    script = stack.project / "seed_zotero.py"
    script.write_text(SEED)
    done = subprocess.run(
        [str(BIN / "python"), str(script), USERNAME, *keys],
        cwd=stack.project,
        env=environment(),
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.strip().splitlines()[-1])


def forget_items() -> None:
    """The items of an earlier test, and their addresses (which a node that is gone would still hold)"""
    forget("Citation", "Book", "ZoteroObject")
    driver = neo4j.GraphDatabase.driver(MEMGRAPH_URI, auth=MEMGRAPH_AUTH)
    try:
        driver.execute_query(
            "MATCH (u:PGUrl) WHERE u.url STARTS WITH 'https://www.zotero.org/groups/1/' DETACH DELETE u",
            database_="memgraph",
        )
    finally:
        driver.close()


@pytest.fixture
def items(types: Stack) -> SimpleNamespace:
    forget_items()
    api = types.admin()
    keys = ["E2EONE", "E2ETWO"]
    made = seed(types, *keys)
    # (the first is cited: what refers to it stays when it becomes a Book)
    citation = api.ok(
        "POST",
        "/api/Citation",
        {
            "label": "Cites one",
            "source": {"type": "ZoteroObject", "id": made["E2EONE"]},
        },
    )["id"]
    return SimpleNamespace(api=api, ids=made, citation=citation, stack=types)


def pick(page: Page, label: str) -> None:
    """Find an item in the picker of the library, and choose it"""
    picker = page.get_by_test_id("zotero-picker")
    picker.get_by_role("combobox").fill(label)
    picker.get_by_role("option", name=re.compile(re.escape(label))).first.click()


def test_an_items_page_shows_its_zotero_fields_cleaned_up(page: Page, items):
    page.goto(f"/ZoteroObject/{items.ids['E2EONE']}")
    hydrated(page)
    shown = page.get_by_test_id("zotero-item")
    expect(shown).to_contain_text("The book E2EONE")
    expect(shown).to_contain_text("Smith, Ann")
    expect(shown).to_contain_text("Series editor")
    expect(shown).to_contain_text("March 4, 2026")
    link = shown.get_by_role("link", name="https://example.org/book")
    expect(link).to_have_attribute("target", "_blank")
    # (not the raw fields; what refers to it is still there)
    main = page.locator("main")
    expect(main).not_to_contain_text("creatorType")
    expect(page.get_by_text("Zotero key", exact=False)).to_have_count(0)
    expect(main).to_contain_text("Cites one")


def test_the_list_of_items_is_of_what_is_used_until_asked_for_all(page: Page, items):
    page.goto("/ZoteroObject")
    hydrated(page)
    main = page.locator("main")
    expect(main).to_contain_text("(Smith, E2EONE)")
    expect(main).not_to_contain_text("(Smith, E2ETWO)")
    expect(page.get_by_test_id("use-count")).to_have_text("1")

    page.get_by_role("button", name="Show all").click()
    expect(main).to_contain_text("(Smith, E2ETWO)")
    assert "all=1" in page.url
    # (by the labels, as an entity's list is: E2EONE, which one item cites, then E2ETWO, which nothing cites)
    expect(page.get_by_test_id("use-count")).to_have_text(["1", "0"])

    # (what is typed narrows either; a page opened at the address is the same list)
    page.reload()
    hydrated(page)
    expect(main).to_contain_text("(Smith, E2ETWO)")
    page.get_by_role("button", name="Show used").click()
    expect(main).not_to_contain_text("(Smith, E2ETWO)")
    assert "all=1" not in page.url


def test_the_bar_has_one_link_for_zotero_called_zotero_items(page: Page, items):
    page.goto("/")
    hydrated(page)
    expand_nav(page)
    nav = page.get_by_role("navigation", name="Main")
    expect(nav.get_by_role("link", name="Zotero Items", exact=True)).to_be_visible()
    expect(nav.get_by_role("link", name="Zotero object")).to_have_count(0)
    expect(nav.get_by_role("link", name="Zotero library")).to_have_count(0)

    # (what it opens is the list of what is used, by its plural; the other pages are still there)
    nav.get_by_role("link", name="Zotero Items", exact=True).click()
    page.wait_for_url(re.compile(r"/ZoteroBacked$"))
    expect(page.get_by_role("banner", name="Console")).to_contain_text("Zotero Items")
    expect(page.locator("main")).to_contain_text("(Smith, E2EONE)")
    expect(page.locator("main")).not_to_contain_text("(Smith, E2ETWO)")
    page.goto("/ZoteroLibrary")
    hydrated(page)
    expect(page.get_by_role("banner", name="Console")).to_be_visible()


def test_a_class_only_made_by_hand_lists_everything(page: Page, items):
    items.api.ok("POST", "/api/Book", {"label": "Nobody cites me", "pages": 3})
    page.goto("/Book")
    hydrated(page)
    expect(page.locator("main")).to_contain_text("Nobody cites me")
    expect(page.get_by_role("button", name="Show all")).to_have_count(0)
    expect(page.get_by_test_id("use-count")).to_have_count(0)


def test_a_new_book_is_based_on_an_item_and_unlinked_again(logged_in: Page, items):
    page = logged_in
    page.goto("/Book/new")
    hydrated(page)
    # (the fields the sync owns are not inputs: a row finds the item instead)
    expect(page.get_by_role("spinbutton", name="Pages")).to_be_visible()
    expect(page.get_by_role("textbox", name="Title")).to_have_count(0)
    expect(page.get_by_role("textbox", name="Zotero key")).to_have_count(0)
    # (nor the override of the type: a Book names no Zotero types, so nothing asks it)
    expect(page.get_by_role("textbox", name="Item type override")).to_have_count(0)
    page.get_by_role("button", name="Find in the library").click()
    pick(page, "Smith, E2EONE")
    based = page.get_by_test_id("zotero-based-on")
    expect(based).to_contain_text("Smith, E2EONE")
    expect(page.get_by_label("Label", exact=True)).to_have_value("(Smith, E2EONE)")
    # (nor are they there once it is picked: Save takes them from the item)
    expect(page.locator("form")).not_to_contain_text("The book E2EONE")
    page.get_by_role("spinbutton", name="Pages").fill("120")
    page.get_by_role("button", name="Save").click()

    # the item is the Book now: the same node, so its page is at the item's id
    page.wait_for_url(re.compile(rf"/Book/{items.ids['E2EONE']}$"))
    expect(page.locator("main")).to_contain_text("The book E2EONE")
    expect(page.locator("main")).to_contain_text("120")
    citation = items.api.ok("GET", f"/api/Citation/{items.citation}")
    assert citation["source"]["type"] == "Book"

    # unlinked, it keeps its own fields and what cites it; the item is an entry of its own again
    page.get_by_role("button", name="Unlink from Zotero").click()
    dialog = page.get_by_test_id("zotero-unlink-dialog")
    dialog.get_by_role("button", name="Unlink from Zotero").click()
    expect(
        page.get_by_text("Unlinked: the Zotero item is “(Smith, E2EONE)” again")
    ).to_be_visible()
    expect(page.get_by_role("button", name="Link to Zotero")).to_be_visible()
    book = items.api.ok("GET", f"/api/Book/{items.ids['E2EONE']}")
    assert book["zoteroUrl"] is None and book["pages"] == 120
    again = items.api.ok("GET", "/api/ZoteroObject", None)
    assert any(r["label"] == "(Smith, E2EONE)" for r in again["results"])


def test_a_book_made_by_hand_is_linked_to_an_item(logged_in: Page, items):
    page = logged_in
    book = items.api.ok("POST", "/api/Book", {"label": "My own book", "pages": 9})["id"]
    page.goto(f"/Book/{book}")
    hydrated(page)
    page.get_by_role("button", name="Link to Zotero").click()
    pick(page, "Smith, E2ETWO")
    expect(page.get_by_text("Linked to the Zotero item")).to_be_visible()
    # (nothing referred to the item: the Book made by hand is kept, with the item's fields)
    expect(page.locator("main")).to_contain_text("The book E2ETWO")
    expect(page.get_by_role("button", name="Unlink from Zotero")).to_be_visible()
    assert items.api.send("GET", f"/api/ZoteroObject/{items.ids['E2ETWO']}")[0] == 404


def test_an_item_made_another_class_while_its_form_is_open_is_edited_as_that_class(logged_in: Page, items):
    page = logged_in
    item = items.ids["E2ETWO"]
    page.goto(f"/ZoteroObject/{item}/edit")
    hydrated(page)
    # (a change of our own, not saved: the page is still left without asking)
    page.get_by_label("Label", exact=True).fill("Our own name for it")
    expect(page.get_by_role("button", name="Save", exact=True)).to_be_enabled()
    # (someone makes the item a Book, in place: the same id, another class)
    items.api.ok("POST", "/api/zotero/base-on", {"model": "Book", "item": item, "data": {"label": "The book", "pages": 9}})
    # the page goes to the form of the class it is now, and says so
    page.wait_for_url(f"**/Book/{item}/edit")
    expect(page.get_by_role("status").filter(has_text="is now a Book, and is edited as one")).to_be_visible()
    expect(page.get_by_role("spinbutton", name="pages")).to_have_value("9")


def cite(items, label: str, type: str, id: str) -> str:
    return items.api.ok("POST", "/api/Citation", {"label": label, "source": {"type": type, "id": id}})["id"]


def test_linking_to_an_item_that_is_cited_keeps_the_items_node_and_the_page_follows(logged_in: Page, items):
    page = logged_in
    book = items.api.ok("POST", "/api/Book", {"label": "My own book", "pages": 9})["id"]
    page.goto(f"/Book/{book}")
    hydrated(page)
    page.get_by_role("button", name="Link to Zotero").click()
    pick(page, "Smith, E2EONE")
    expect(page.get_by_text("Linked to the Zotero item")).to_be_visible()
    # (the item is referred to and the Book made by hand is not: the item's node becomes the Book, the other goes, and
    # the page is now at the item's id)
    one = items.ids["E2EONE"]
    expect(page).to_have_url(re.compile(rf"/Book/{one}$"))
    expect(page.locator("main")).to_contain_text("The book E2EONE")
    assert items.api.send("GET", f"/api/Book/{book}")[0] == 404
    assert items.api.ok("GET", f"/api/Book/{one}")["pages"] == 9
    # (and what cited the item cites a Book)
    assert items.api.ok("GET", f"/api/Citation/{items.citation}")["source"]["type"] == "Book"


def test_linking_is_refused_when_both_the_book_and_the_item_are_referred_to(logged_in: Page, items):
    page = logged_in
    book = items.api.ok("POST", "/api/Book", {"label": "A cited book"})["id"]
    cite(items, "Cites the book", "Book", book)
    page.goto(f"/Book/{book}")
    hydrated(page)
    page.get_by_role("button", name="Link to Zotero").click()
    pick(page, "Smith, E2EONE")
    # (neither node can go: it says why, and nothing is changed)
    expect(page.get_by_role("status", name="Notifications")).to_contain_text("Not linked:")
    assert items.api.send("GET", f"/api/Book/{book}")[0] == 200
    assert items.api.send("GET", f"/api/ZoteroObject/{items.ids['E2EONE']}")[0] == 200
    assert items.api.ok("GET", f"/api/Citation/{items.citation}")["source"]["type"] == "ZoteroObject"


def test_a_book_is_linked_by_the_address_of_the_item(logged_in: Page, items):
    page = logged_in
    two = items.ids["E2ETWO"]
    address = next(
        url for url in items.api.ok("GET", f"/api/ZoteroObject/{two}")["urls"] if "zotero.org" in url
    )
    book = items.api.ok("POST", "/api/Book", {"label": "Known by its address"})["id"]
    page.goto(f"/Book/{book}")
    hydrated(page)
    page.get_by_role("button", name="Link to Zotero").click()
    picker = page.get_by_test_id("zotero-picker")
    link = picker.get_by_role("button", name="Link", exact=True)
    # (nothing to link to until an address is given)
    expect(link).to_be_disabled()
    picker.get_by_label("Or the item's Zotero address").fill(address)
    link.click()
    expect(page.get_by_text("Linked to the Zotero item")).to_be_visible()
    expect(page.locator("main")).to_contain_text("The book E2ETWO")
    expect(page.get_by_role("button", name="Unlink from Zotero")).to_be_visible()

    # (an address the API refuses is refused, and says why: one of a library that is not synced, which the API knows
    # without asking Zotero. An item that is not in a synced library is asked of Zotero's own API, which this suite
    # does not reach: `pangloss-zotero/tests/live` has that refusal, with a made-up client)
    other = items.api.ok("POST", "/api/Book", {"label": "No such item"})["id"]
    page.goto(f"/Book/{other}")
    hydrated(page)
    page.get_by_role("button", name="Link to Zotero").click()
    picker.get_by_label("Or the item's Zotero address").fill("https://www.zotero.org/groups/2/items/NOSUCH")
    picker.get_by_role("button", name="Link", exact=True).click()
    expect(page.get_by_role("status", name="Notifications")).to_contain_text(
        "Not linked: groups/2 is not one of the libraries that are synced"
    )


def test_a_book_made_in_a_relations_dialog_is_based_on_an_item(
    logged_in: Page, items
):
    page = logged_in
    page.goto("/Citation/new")
    hydrated(page)
    page.get_by_role("button", name="Make a new one").click()
    # (the types it can be: Book, or the items' own class)
    page.get_by_role("dialog").get_by_role("button", name="Book", exact=True).click()
    dialog = page.get_by_role("dialog", name="New Book")
    expect(dialog.get_by_role("textbox", name="Title")).to_have_count(0)
    dialog.get_by_role("button", name="Find in the library").click()
    pick(page, "Smith, E2ETWO")
    expect(dialog.get_by_test_id("zotero-based-on")).to_contain_text("Smith, E2ETWO")
    dialog.get_by_role("button", name="Save").click()
    expect(dialog).to_have_count(0)
    # (the item is the Book now, at its own id, and the citation holds it)
    expect(page.locator("form")).to_contain_text("(Smith, E2ETWO)")
    book = items.api.ok("GET", f"/api/Book/{items.ids['E2ETWO']}")
    assert book["zoteroKey"] == "E2ETWO"


def test_the_zotero_row_is_only_on_the_classes_an_item_can_be_made_into(
    logged_in: Page, items
):
    page = logged_in
    # (which classes those are the export says: the API is not asked, on either form)
    fetched: list[str] = []
    page.on("request", lambda request: fetched.append(request.url))
    page.goto("/Statement/new")
    hydrated(page)
    expect(page.get_by_label("Label", exact=True)).to_be_visible()
    expect(page.get_by_role("button", name="Find in the library")).to_have_count(0)
    page.goto("/Book/new")
    hydrated(page)
    expect(page.get_by_role("button", name="Find in the library")).to_be_visible()
    assert [url for url in fetched if "/api/zotero/classes" in url] == []


def test_the_link_action_is_not_loaded_on_the_page_of_a_class_that_is_no_target(logged_in: Page, items):
    """*Link to Zotero* applies only to the classes the export marks as targets (`extras.zoteroTarget`, the manifest's
    `applies`): on the page of an item of the library (the fallback class) its code is not fetched, and neither the
    classes nor the item are asked for by it (the page's own read of the item has `incoming_limit`). On a Book's page
    it is"""
    page = logged_in
    fetched: list[str] = []
    page.on("request", lambda request: fetched.append(request.url))
    item = items.ids["E2ETWO"]
    page.goto(f"/ZoteroObject/{item}")
    hydrated(page)
    expect(page.locator("main")).to_contain_text("The book E2ETWO")
    page.wait_for_load_state("networkidle")
    assert fetched, "nothing was seen being fetched"
    expect(page.get_by_role("button", name="Link to Zotero")).to_have_count(0)
    assert [url for url in fetched if "/ZoteroLinkAction-" in url] == []
    assert [url for url in fetched if "/api/zotero/classes" in url] == []
    assert [url for url in fetched if url.split("?")[0].endswith(f"/api/ZoteroObject/{item}") and "?" not in url] == []

    book = items.api.ok("POST", "/api/Book", {"label": "A book of my own", "pages": 3})["id"]
    fetched.clear()
    page.goto(f"/Book/{book}")
    hydrated(page)
    expect(page.get_by_role("button", name="Link to Zotero")).to_be_visible()
    assert [url for url in fetched if "/ZoteroLinkAction-" in url]
    assert [url for url in fetched if "/api/zotero/classes" in url] == []


LONG = (
    "Négociations diplomatiques entre la France et l'Autriche durant les trente premières années du XVI. siècle, "
    "publiées par Le Glay, tome premier"
)


def test_a_long_label_from_the_item_is_shown_whole(logged_in: Page, items):
    page = logged_in
    id = items.ids["E2ETWO"]
    edit = items.api.ok("GET", f"/api/ZoteroObject/{id}/edit")
    status, result = items.api.send(
        "PUT",
        f"/api/ZoteroObject/{id}",
        {**edit, "label": LONG},
        headers={"If-Match": "*"},
    )
    assert status < 300, result
    page.goto("/Citation/new")
    hydrated(page)
    page.get_by_role("button", name="Make a new one").click()
    page.get_by_role("dialog").get_by_role("button", name="Book", exact=True).click()
    dialog = page.get_by_role("dialog", name="New Book")
    dialog.get_by_role("button", name="Find in the library").click()
    pick(page, "Négociations")
    label = dialog.get_by_label("Label", exact=True)
    expect(label).to_have_value(LONG)
    # (the box grows to the label set by the pick, as it does to one typed: several lines, none hidden)
    client, scroll = label.evaluate("box => [box.clientHeight, box.scrollHeight]")
    assert client > 60 and scroll - client <= 2, (client, scroll)
    # (the chip of the item is cut short to the row, and its ✕ stays in it)
    remove = dialog.get_by_role("button", name="Not based on it")
    expect(remove).to_be_in_viewport()
    box, panel = remove.bounding_box(), dialog.bounding_box()
    assert box and panel and box["x"] + box["width"] <= panel["x"] + panel["width"]


def test_what_zotero_keeps_up_to_date_is_marked_and_cannot_be_changed_in_the_form(logged_in: Page, items):
    page = logged_in
    page.goto(f"/ZoteroObject/{items.ids['E2EONE']}")
    hydrated(page)
    shown = page.get_by_test_id("zotero-item")
    expect(shown.get_by_test_id("zotero-controlled").first).to_be_visible()
    page.goto(f"/ZoteroObject/{items.ids['E2EONE']}/edit")
    hydrated(page)
    title = page.locator("form").get_by_role("textbox", name="Title", exact=True)
    expect(title).to_be_disabled()
    expect(title).to_have_value("The book E2EONE")
    expect(page.locator("form").get_by_test_id("zotero-controlled").first).to_be_visible()
