"""The pages in the development build of Solid, which stops on mistakes that the production build lets through
(such as state written while a page is rendered: `REACTIVE_WRITE_IN_OWNED_SCOPE`), so the other tests, which use the
built interface, do not see them. Each test goes through pages as a person would, mostly by following links (what is
rendered in the browser, not on the server), and fails on any error in the page."""

import re

import pytest
from helpers import add_filter, drag, expand_nav, fit_in_use, hydrated, pick, row, sent, until_candidates, until_similar
from playwright.sync_api import Page, expect
from test_compare import accounts, until_near  # noqa: F401
from test_found_by import people  # noqa: F401

# (one worker runs all of it: the development server is started once, by the first test that needs it)
pytestmark = pytest.mark.xdist_group("dev-server")

# (what an error of the development build of Solid says first: `[PRIMITIVE_IN_FORBIDDEN_SCOPE] Cannot create ...`)
SOLID_ERROR = re.compile(r"\[[A-Z]+(_[A-Z]+)+\]")


@pytest.fixture
def errors(page: Page) -> list[str]:
    found: list[str] = []
    page.on("pageerror", lambda error: found.append(str(error)))
    return found


def test_the_network_of_a_person(page: Page, grouped, dev_url: str, errors: list[str]):
    """The page of pangloss_network, reached by its link in the console (rendered in the browser), with the graph
    drawn by code fetched for it, a row shown beside the graph, one's own network added and taken out, the item itself left out, and the network centred on another"""
    page.goto(f"{dev_url}/Person/{grouped.jan}")
    hydrated(page)
    expect(page.get_by_test_id("similar-section")).to_be_visible()
    page.get_by_role("link", name="Network", exact=True).click()
    expect(page.get_by_test_id("network-graph")).to_have_attribute("data-state", "drawn", timeout=30_000)
    expect(page.get_by_test_id("network-listed")).to_have_count(27)
    pieter = page.get_by_test_id("network-listed").filter(has=page.get_by_role("link", name=re.compile(r"^Person\s*Pieter$")))
    pieter.get_by_role("button", name="Show in the graph").click()
    panel = page.get_by_test_id("network-panel")
    panel.get_by_test_id("network-panel-edge").first.get_by_role("button").click()
    expect(panel.get_by_test_id("network-derived-edge")).to_contain_text("Two people said to be members of one group")
    pick(page.get_by_role("combobox", name="Steps", exact=True), "1")
    expect(page.get_by_test_id("network-counts")).to_have_text("28 shown, 27 connections")
    # (Pieter's own network added to the graph: his line to Margriet; and taken out again)
    pieter.get_by_role("button", name="Show in the graph").click()
    page.get_by_test_id("network-graph").get_by_test_id("network-node-toggle").click()
    expect(page.get_by_test_id("network-counts")).to_have_text("28 shown, 28 connections")
    expect(panel.get_by_test_id("network-toggle")).to_have_attribute("data-open", "true")
    panel.get_by_test_id("network-toggle").click()
    expect(page.get_by_test_id("network-counts")).to_have_text("28 shown, 27 connections")
    # (Jan left out of his own network, and brought back)
    page.get_by_test_id("network-ego").click()
    expect(page.get_by_test_id("network-counts")).to_have_text("27 shown, 0 connections")
    page.get_by_test_id("network-ego").click()
    expect(page.get_by_test_id("network-counts")).to_have_text("28 shown, 27 connections")
    pieter.get_by_test_id("network-recentre").click()
    expect(page.get_by_test_id("network-page").get_by_role("link", name="Pieter")).to_be_visible()
    expect(page.get_by_test_id("network-graph")).to_have_attribute("data-state", "drawn", timeout=30_000)
    # (the signs of the network it is now centred on: its last hop is counted anew)
    expect(page.get_by_test_id("network-marks")).to_be_visible()
    # (opened at its address: rendered on the server, then the graph in the browser)
    page.goto(f"{dev_url}/network/Person/{grouped.jan}")
    hydrated(page)
    expect(page.get_by_test_id("network-graph")).to_have_attribute("data-state", "drawn", timeout=30_000)
    assert errors == []
    assert not any(SOLID_ERROR.search(text) for text in errors)


def test_homepage_and_a_page(page: Page, data, dev_url: str, errors: list[str]):
    page.goto(f"{dev_url}/")
    hydrated(page)
    box = page.get_by_role("searchbox", name="Quick search")
    box.press_sequentially("person Max")
    expect(page.locator("main li a", has_text="Maximilian").first).to_be_visible()
    box.fill("")
    page.get_by_role("navigation", name="Pages").get_by_role(
        "link", name="About"
    ).click()
    expect(page.get_by_role("heading", level=1, name="About")).to_be_visible()
    assert errors == []
    assert not any(SOLID_ERROR.search(text) for text in errors)


def test_homepage_opened_with_a_search(
    page: Page, data, dev_url: str, errors: list[str]
):
    page.goto(f"{dev_url}/?q=ma&type=Person")
    hydrated(page)
    expect(page.locator("main li a", has_text="Maximilian").first).to_be_visible()
    assert errors == []


def test_lists_items_and_searching(page: Page, data, dev_url: str, errors: list[str]):
    page.goto(f"{dev_url}/Person")
    hydrated(page)
    expect(page.get_by_role("link", name="Maximilian")).to_be_visible()
    page.get_by_role("searchbox").fill("Marie")
    expect(page.get_by_title("Found")).to_have_text("1")
    page.get_by_role("searchbox").fill("")
    expect(page.get_by_title("Found")).to_have_text("3")
    # (the order of the list: by the labels, then each of the others from its menu, then the labels again)
    order = page.get_by_role("combobox", name="Order", exact=True)
    expect(order).to_have_text("A–Z")
    for value in ("newest", "recent", "oldest", "label"):
        pick(order, value)
        expect(order).to_have_attribute("data-value", value)
    expect(page.get_by_title("Found")).to_have_text("3")
    page.goto(f"{dev_url}/Statement?order=label")
    hydrated(page)
    expect(order).to_have_text("A–Z")
    page.goto(f"{dev_url}/Person")
    hydrated(page)
    page.get_by_role("link", name="Maximilian").click()
    expect(page.get_by_role("heading", name="Maximilian")).to_be_visible()
    page.go_back()
    expect(page.get_by_role("link", name="Charles the Bold")).to_be_visible()
    page.goto(f"{dev_url}/Statement/{data.statement}")
    expect(page.get_by_role("heading", name="Court at Ghent")).to_be_visible()
    assert errors == []


def test_what_an_item_was_found_by(page: Page, people, dev_url: str, errors: list[str]):  # noqa: F811 (the fixture imported above)
    # (the list, then the quick search with a type: the words after the chip, where the label lacks the word)
    page.goto(f"{dev_url}/Person?q=karolus")
    hydrated(page)
    expect(page.get_by_test_id("found-by")).to_have_text('found by "karolus"')
    page.get_by_role("searchbox").fill("Charlemagne")
    page.wait_for_url("**/Person?q=Charlemagne")
    expect(page.get_by_role("link", name="Charlemagne")).to_be_visible()
    expect(page.get_by_test_id("found-by")).to_have_count(0)
    page.goto(f"{dev_url}/?q=karolus&type=Person")
    hydrated(page)
    expect(page.get_by_test_id("found-by")).to_have_text('found by "karolus"')
    assert errors == []


def test_the_search_form(page: Page, data, dev_url: str, errors: list[str]):
    page.goto(f"{dev_url}/Person")
    hydrated(page)
    page.get_by_role("button", name="Search by fields").click()
    add_filter(page, "has role")
    pick(
        page.get_by_role("combobox", name=re.compile("^Condition on has role", re.I)),
        "missing",
    )
    expect(page.get_by_title("Found")).to_have_text("1")
    pick(
        page.get_by_role("combobox", name=re.compile("^Condition on has role", re.I)),
        "match",
    )
    # (only roles are there: the button chooses the type)
    expect(
        page.locator('button[aria-haspopup="menu"]', has_text="Choose a type")
    ).to_have_count(0)
    page.get_by_role("button", name="Choose a type").click()
    role = page.locator('[data-search-node="Role"]')
    add_filter(role, "Label")
    role.get_by_role("textbox", name="Label").fill("secretary")
    expect(page.get_by_title("Found")).to_have_text("1")
    add_filter(page, "Referred to by")
    pick(
        page.get_by_role("combobox", name="Add what refers to it").last,
        label="Statement · About",
    )
    expect(page.get_by_title("Found")).to_have_text("0")
    # (the address of a search made with the form, opened again)
    page.reload()
    hydrated(page)
    expect(page.locator('[data-search-node="Statement"]')).to_be_visible()
    expect(page.locator("main")).not_to_contain_text(SOLID_ERROR)
    page.get_by_role("button", name="Clear").click()
    # (the nested forms go with what was in them: one form, so one menu to add a filter)
    expect(page.get_by_role("combobox", name="Add a filter")).to_have_count(1)
    add_filter(page, "Any of")
    alternative = (
        page.get_by_role("group", name="Alternatives 1")
        .locator('[data-search-node="Person"]')
        .first
    )
    add_filter(alternative, "Label")
    alternative.get_by_role("textbox", name="Label", exact=True).fill("Max")
    add_filter(page, "Order by")
    pick(page.get_by_role("combobox", name="Order by"), "label")
    expect(page.get_by_title("Found")).to_have_text("1")
    page.get_by_role("button", name="Save…").click()
    page.get_by_role("textbox", name="Name of this search").fill("Max")
    page.get_by_role("button", name="Save", exact=True).click()
    page.get_by_role("button", name="Clear").click()
    pick(page.get_by_role("combobox", name="Saved searches"), "Max")
    expect(page.get_by_title("Found")).to_have_text("1")
    page.get_by_role("button", name="Clear").click()
    expect(page.get_by_title("Found")).to_have_text("3")
    assert errors == []


def test_pages_that_are_not_there(page: Page, data, dev_url: str, errors: list[str]):
    page.goto(f"{dev_url}/Person")
    hydrated(page)
    # (an item deleted after the list was read: its page is rendered in the browser)
    data.api.ok("DELETE", f"/api/Person/{data.charles}")
    page.get_by_role("link", name="Charles the Bold").click()
    expect(page.get_by_role("heading", name="Page not found")).to_be_visible()
    page.go_back()
    expect(page.get_by_role("link", name="Maximilian")).to_be_visible()
    page.goto(f"{dev_url}/this/is/not/a/page")
    expect(page.get_by_role("heading", name="Page not found")).to_be_visible()
    assert errors == []


def test_making_and_editing(page: Page, data, dev_url: str, errors: list[str]):
    from conftest import PASSWORD, USERNAME

    # (logged in at the development server's own address: `logged_in` is for the other one)
    response = page.request.post(
        f"{dev_url}/api/users/session",
        form={"username": USERNAME, "password": PASSWORD},
    )
    assert response.ok, response.text()
    page.goto(f"{dev_url}/Statement/{data.statement}")
    hydrated(page)
    page.get_by_role("link", name=re.compile("^Edit")).click()
    page.wait_for_url(re.compile(r"/edit$"))
    expect(page.get_by_role("button", name="Save")).to_be_visible()
    # (an error that the page's boundary catches is no error in the page, but shown in place of the form: the
    # Save button is in the console, outside it, so the form itself is looked for)
    expect(page.get_by_role("textbox", name="Text")).to_be_visible()
    expect(page.locator("main")).not_to_contain_text(SOLID_ERROR)
    # (Save is on once there is a change)
    page.get_by_role("textbox", name="Text").fill("Marie held court at Ghent, again")
    page.get_by_role("button", name="Save").click()
    expect(page.get_by_role("status", name="Notifications")).to_contain_text("saved")
    page.goto(f"{dev_url}/Statement/new")
    hydrated(page)
    expect(page.get_by_role("button", name="Save")).to_be_visible()
    # (the filter of the types in the navigation bar)
    expand_nav(page)
    page.get_by_label("Filter types").fill("stat")
    expect(
        page.get_by_role("navigation", name="Main").get_by_role("link", name="Person")
    ).to_have_count(0)
    page.get_by_role("button", name="Clear the filter").click()
    # (the shortcut, with the bar closed: the filter is made, and then takes the cursor)
    page.mouse.move(800, 400)
    expect(page.get_by_label("Filter types")).to_have_count(0)
    page.keyboard.press("ControlOrMeta+k")
    expect(page.get_by_label("Filter types")).to_be_focused()
    page.keyboard.press("Escape")
    expect(page.get_by_label("Filter types")).to_have_count(0)
    # (a new entity of one of several types: the dialog shows the types first, then the form of the one chosen)
    page.goto(f"{dev_url}/Meeting/new")
    hydrated(page)
    page.get_by_role("button", name="Make a new one").click()
    dialog = page.get_by_role("dialog", name="Select a type…")
    dialog.get_by_role("button", name="Group", exact=True).click()
    expect(page.get_by_role("dialog", name="New Group")).to_be_visible()
    page.get_by_role("button", name="‹ Back").click()
    dialog.get_by_role("button", name="Person", exact=True).click()
    dialog = page.get_by_role("dialog", name="New Person")
    expect(dialog.get_by_label("Label", exact=True)).to_be_focused()
    dialog.get_by_label("Label", exact=True).fill("Bede")
    dialog.get_by_role("button", name="Save").click()
    expect(dialog).to_have_count(0)
    expect(page.get_by_text("Bede", exact=True)).to_be_visible()
    expect(page.locator("main")).not_to_contain_text(SOLID_ERROR)
    assert errors == []


def test_a_label_worked_out_by_its_template(page: Page, data, dev_url: str, errors: list[str]):
    from conftest import PASSWORD, USERNAME

    response = page.request.post(
        f"{dev_url}/api/users/session",
        form={"username": USERNAME, "password": PASSWORD},
    )
    assert response.ok, response.text()
    page.goto(f"{dev_url}/Will/new")
    hydrated(page)
    title = page.get_by_label("Label", exact=True).first
    expect(title).to_have_attribute("readonly", "")
    page.get_by_label("Find Person…").first.fill("Marie")
    page.get_by_role("option", name="Marie of Burgundy").click()
    expect(title).to_have_value("Will of Marie of Burgundy")
    page.get_by_role("button", name="Add Bequests").click()
    page.get_by_label("Item", exact=True).fill("a ring")
    page.get_by_role("button", name="Write the label by hand").nth(1).click()
    page.get_by_label("Label", exact=True).nth(1).fill("A ring, by hand")
    expect(title).to_have_value("Will of Marie of Burgundy: A ring, by hand")
    page.get_by_role("button", name="Work the label out from what is filled in").click()
    expect(page.get_by_label("Label", exact=True).nth(1)).to_have_value("")
    expect(page.locator("main")).not_to_contain_text(SOLID_ERROR)
    assert errors == []


def test_a_form_whose_item_is_saved_and_then_deleted_underneath_it(page: Page, data, dev_url: str, errors: list[str]):
    """The edit form over its item's room, which follows the item (implementation_docs/live-editing-plan.md, stages 1 and 2; `test_editing.py`)"""
    from conftest import PASSWORD, USERNAME

    response = page.request.post(
        f"{dev_url}/api/users/session",
        form={"username": USERNAME, "password": PASSWORD},
    )
    assert response.ok, response.text()
    made = data.api.ok(
        "POST",
        "/api/Statement",
        {"label": "Court at Namur", "text": "She held court", "about": {"type": "Person", "id": data.marie}},
    )["id"]
    at = f"/api/Statement/{made}"
    page.goto(f"{dev_url}/Statement/{made}/edit")
    hydrated(page)
    text = page.get_by_role("textbox", name="Text")
    # (the item's room has what was typed before the other version is saved)
    with sent(page):
        text.fill("She held court at Namur")
    # (a version saved underneath: taken in, with a mark where both changed, and theirs taken)
    edit = data.api.ok("GET", f"{at}/edit")
    status, result = data.api.send(
        "PUT", at, {**edit, "label": "Court at Dinant", "text": "She held court at Dinant"}, headers={"If-Match": "*"}
    )
    assert status < 300, result
    mark = page.locator("[data-conflict]")
    expect(mark).to_contain_text("She held court at Dinant")
    expect(page.locator("main")).not_to_contain_text(SOLID_ERROR)
    mark.get_by_role("button", name="Take theirs").click()
    expect(text).to_have_value("She held court at Dinant")
    expect(mark).to_have_count(0)
    # (and then deleted: the notice in place of the form)
    text.fill("She held court at Dinant, once")
    data.api.ok("DELETE", at)
    expect(page.get_by_test_id("edit-ended")).to_contain_text("was deleted while you were editing it")
    expect(page.locator("main")).not_to_contain_text(SOLID_ERROR)
    assert errors == []


def test_two_people_in_one_form(page: Page, data, dev_url: str, errors: list[str], browser):
    """Who is in the form, whose a field is, a part held whole, and a change seen by the other, on the development
    server (implementation_docs/live-editing-plan.md, stage 3; `test_editing_together.py`)"""
    from conftest import OTHER_PASSWORD, OTHER_USERNAME, PASSWORD, USERNAME

    marie = {"type": "Person", "id": data.marie}
    will = data.api.ok(
        "POST",
        "/api/Will",
        {"testator": marie, "bequests": [{"type": "Bequest", "item": "a psalter", "recipient": marie}]},
    )["id"]
    context = browser.new_context()
    try:
        theirs = context.new_page()
        theirs.on("pageerror", lambda error: errors.append(str(error)))
        for each, (username, password) in ((page, (USERNAME, PASSWORD)), (theirs, (OTHER_USERNAME, OTHER_PASSWORD))):
            response = each.request.post(f"{dev_url}/api/users/session", form={"username": username, "password": password})
            assert response.ok, response.text()
            each.goto(f"{dev_url}/Will/{will}/edit")
            hydrated(each)
            expect(each.get_by_label("Item", exact=True)).to_have_value("a psalter")
        for each in (page, theirs):
            expect(each.get_by_test_id("console-editor")).to_have_count(2)
        # one writes in a field: it is theirs, the other sees whose, and has what is written
        page.get_by_label("Item", exact=True).click()
        held = theirs.get_by_test_id("field-held")
        expect(held.first).to_have_attribute("data-user", USERNAME)
        # (the part the field is in is not removed meanwhile)
        expect(theirs.get_by_role("button", name="Remove Bequest").first).to_be_disabled()
        page.get_by_label("Item", exact=True).fill("a breviary")
        expect(theirs.get_by_label("Item", exact=True)).to_have_value("a breviary")
        page.get_by_label("Item", exact=True).blur()
        expect(held).to_have_count(0)
        expect(theirs.get_by_role("button", name="Remove Bequest").first).to_be_enabled()
        # the other adds a part: the first has it
        theirs.get_by_role("button", name="Add Bequests").click()
        expect(page.get_by_label("Item", exact=True)).to_have_count(2)
        for each in (page, theirs):
            expect(each.locator("main")).not_to_contain_text(SOLID_ERROR)
        assert errors == []
    finally:
        context.close()


def test_changes_left_in_a_form_found_again_and_discarded(page: Page, data, dev_url: str, errors: list[str]):
    """Leaving the room of an item with changes, and the draft it keeps (implementation_docs/live-editing-plan.md, step 2.7; `test_editing.py`)"""
    from conftest import PASSWORD, USERNAME

    response = page.request.post(
        f"{dev_url}/api/users/session",
        form={"username": USERNAME, "password": PASSWORD},
    )
    assert response.ok, response.text()
    made = data.api.ok(
        "POST",
        "/api/Statement",
        {"label": "Court at Mons", "text": "She held court", "about": {"type": "Person", "id": data.marie}},
    )["id"]
    page.goto(f"{dev_url}/Statement/{made}/edit")
    hydrated(page)
    text = page.get_by_role("textbox", name="Text")
    text.fill("She held court at Mons")
    page.get_by_role("button", name="Cancel").click()
    dialog = page.get_by_role("dialog", name="Leave without saving?")
    dialog.get_by_role("button", name="Leave them here").click()
    page.wait_for_url(re.compile(rf"/Statement/{made}$"))
    expect(page.locator("main")).not_to_contain_text(SOLID_ERROR)
    page.goto(f"{dev_url}/Statement/{made}/edit")
    hydrated(page)
    notice = page.get_by_test_id("kept-draft")
    expect(notice).to_contain_text("made by e2e")
    expect(text).to_have_value("She held court at Mons")
    notice.get_by_role("button", name="Discard changes").click()
    expect(notice).to_have_count(0)
    expect(text).to_have_value("She held court")
    expect(page.get_by_role("button", name="Save", exact=True)).to_be_disabled()
    # (and with a change again: discarded on the way out)
    text.fill("She held court, once")
    page.get_by_role("button", name="Cancel").click()
    dialog.get_by_role("button", name="Discard changes").click()
    page.wait_for_url(re.compile(rf"/Statement/{made}$"))
    expect(page.locator("main")).not_to_contain_text(SOLID_ERROR)
    assert errors == []


def test_a_headless_space_on_its_page_and_in_its_form(page: Page, data, dev_url: str, errors: list[str]):
    """`Deposition.account: Reported[Claim]`, a space with no head (`test_fields_and_wrappers.py`)"""
    from conftest import PASSWORD, USERNAME

    response = page.request.post(
        f"{dev_url}/api/users/session",
        form={"username": USERNAME, "password": PASSWORD},
    )
    assert response.ok, response.text()
    made = data.api.ok(
        "POST",
        "/api/Deposition",
        {
            "label": "A deposition in development",
            "account": {
                "type": "Reported",
                "howLikely": "possible",
                "contents": [{"type": "Claim", "label": "The mill burnt", "text": "It burnt down"}],
            },
        },
    )["id"]
    page.goto(f"{dev_url}/Deposition/{made}")
    hydrated(page)
    expect(page.locator('main [data-headless="Reported"]')).to_contain_text("It burnt down")
    page.get_by_role("link", name=re.compile("^Edit")).click()
    page.wait_for_url(re.compile(r"/edit$"))
    expect(page.locator('main [data-headless="Reported"]').get_by_label("Text", exact=True)).to_have_value(
        "It burnt down"
    )
    page.goto(f"{dev_url}/Deposition/new")
    hydrated(page)
    expect(page.locator('main [data-headless="Reported"]').get_by_label("Text", exact=True)).to_be_visible()
    expect(page.locator("main")).not_to_contain_text(SOLID_ERROR)
    assert errors == []


def test_the_not_toggle_in_a_form(page: Page, data, dev_url: str, errors: list[str]):
    """`Affidavit`: a person and a claim each put in the `Not` space by their toggle and taken out (`test_not_toggle.py`)"""
    from conftest import PASSWORD, USERNAME

    response = page.request.post(
        f"{dev_url}/api/users/session",
        form={"username": USERNAME, "password": PASSWORD},
    )
    assert response.ok, response.text()
    made = data.api.ok(
        "POST",
        "/api/Affidavit",
        {
            "label": "An affidavit in development",
            "deponent": {"type": "Person", "id": data.marie},
            "claims": [
                {"type": "Claim", "label": "The mill burnt", "text": "It burnt down"},
                {"type": "Not", "contents": [{"type": "Claim", "label": "The bridge fell", "text": "It fell in"}]},
            ],
        },
    )["id"]
    page.goto(f"{dev_url}/Affidavit/{made}/edit")
    hydrated(page)
    toggles = page.locator("main [data-not-toggle='Not']")
    expect(toggles).to_have_count(3)
    expect(toggles.nth(2)).to_have_attribute("aria-pressed", "true")
    for at in range(3):
        toggles.nth(at).click()
        toggles.nth(at).click()
    expect(page.locator("main [data-not-toggle='Not'][aria-pressed='true']")).to_have_count(1)
    expect(page.get_by_role("button", name="Save", exact=True)).to_be_disabled()
    expect(page.locator("main")).not_to_contain_text(SOLID_ERROR)
    assert errors == []


def test_how_expected_a_denied_claim_was(
    page: Page, deposition, dev_url: str, errors: list[str], console_messages: list[str], server_reports
):
    """`pangloss_library`'s section "How expected was it?" on a denied claim's page, loaded straight (rendered on the
    server, then hydrated) with one expectation and its ground, then "+" and its dialog, saved (`test_expectations.py`)"""
    from conftest import PASSWORD, USERNAME

    response = page.request.post(
        f"{dev_url}/api/users/session",
        form={"username": USERNAME, "password": PASSWORD},
    )
    assert response.ok, response.text()
    deposition.api.ok(
        "POST",
        "/api/ClaimExpectation",
        {
            "label": "Expected at court",
            "statement": {"type": "Claim", "id": deposition.absent},
            "grounds": [{"type": "Claim", "id": deposition.served}],
            "howExpected": "expected",
        },
    )
    page.goto(f"{dev_url}/Claim/{deposition.absent}")
    hydrated(page)
    section = page.get_by_test_id("expectations-section")
    expect(section.get_by_test_id("expectation")).to_have_count(1)
    expect(section.get_by_test_id("expectation-ground")).to_contain_text("Marie served the duke")
    section.get_by_test_id("expectation-add").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_label("Label", exact=True).fill("Likely at court")
    dialog.get_by_role("radiogroup", name="How expected").get_by_role("radio", name="Likely", exact=True).click()
    dialog.get_by_role("button", name="Save").click()
    expect(dialog).to_have_count(0)
    expect(section.get_by_test_id("expectation")).to_have_count(2)
    expect(page.get_by_test_id("similar-section")).to_be_visible()
    expect(page.locator("main")).not_to_contain_text(SOLID_ERROR)
    assert errors == []
    reported = [text for text in console_messages if SOLID_ERROR.search(text) or "module failed" in text or "hydrat" in text.lower()]  # fmt: skip
    assert reported == [], reported
    # (the browser's warnings reach the log through Vite a moment after)
    page.wait_for_timeout(1000)
    assert server_reports() == []


def test_what_the_data_rules_out_of_a_denied_voyage(
    page: Page, obituary, dev_url: str, errors: list[str], console_messages: list[str], server_reports
):
    """The section's suggestion (the guard of feasibility) on a denied voyage after a demise, loaded straight
    (rendered on the server, then hydrated): its reason with its chips, then "Judge as suggested" and its dialog,
    saved (`test_expectations.py`)"""
    from conftest import PASSWORD, USERNAME

    response = page.request.post(
        f"{dev_url}/api/users/session",
        form={"username": USERNAME, "password": PASSWORD},
    )
    assert response.ok, response.text()
    page.goto(f"{dev_url}/Voyage/{obituary.voyage}")
    hydrated(page)
    section = page.get_by_test_id("expectations-section")
    suggested = section.get_by_test_id("expectation-proposal")
    expect(suggested).to_have_attribute("data-how", "impossible")
    expect(suggested.get_by_test_id("expectation-reason")).to_contain_text("Marie dies")
    suggested.get_by_test_id("expectation-take").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_label("Label", exact=True).fill("Marie could not have sailed")
    dialog.get_by_role("button", name="Save").click()
    expect(dialog).to_have_count(0)
    expect(section.get_by_test_id("expectation")).to_have_count(1)
    expect(page.locator("main")).not_to_contain_text(SOLID_ERROR)
    assert errors == []
    reported = [text for text in console_messages if SOLID_ERROR.search(text) or "module failed" in text or "hydrat" in text.lower()]  # fmt: skip
    assert reported == [], reported
    # (the browser's warnings reach the log through Vite a moment after)
    page.wait_for_timeout(1000)
    assert server_reports() == []


def test_what_a_rule_suggests_of_a_denied_muster(
    page: Page, muster, dev_url: str, errors: list[str], console_messages: list[str], server_reports
):
    """The section's suggestion by a rule of the project (`ExpectedWith`) on a denied muster, loaded straight
    (rendered on the server, then hydrated): its fact with its chips, the ailment that defeats it, then "Judge as
    suggested" and its dialog, saved (`test_expectations.py`)"""
    from conftest import PASSWORD, USERNAME

    response = page.request.post(
        f"{dev_url}/api/users/session",
        form={"username": USERNAME, "password": PASSWORD},
    )
    assert response.ok, response.text()
    page.goto(f"{dev_url}/Muster/{muster.muster}")
    hydrated(page)
    section = page.get_by_test_id("expectations-section")
    suggested = section.get_by_test_id("expectation-proposal")
    expect(suggested).to_have_attribute("data-how", "expected")
    expect(suggested.locator("[data-when='expects']")).to_contain_text("Hugo enlists")
    expect(suggested.locator("[data-when='defeated_by']")).to_contain_text("Hugo ill")
    suggested.get_by_test_id("expectation-take").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_label("Label", exact=True).fill("Hugo was expected")
    dialog.get_by_role("button", name="Save").click()
    expect(dialog).to_have_count(0)
    expect(section.get_by_test_id("expectation")).to_have_count(1)
    expect(page.locator("main")).not_to_contain_text(SOLID_ERROR)
    assert errors == []
    reported = [text for text in console_messages if SOLID_ERROR.search(text) or "module failed" in text or "hydrat" in text.lower()]  # fmt: skip
    assert reported == [], reported
    # (the browser's warnings reach the log through Vite a moment after)
    page.wait_for_timeout(1000)
    assert server_reports() == []


def test_notable_absences_and_a_denial_worth_recording(
    page: Page, muster, dev_url: str, errors: list[str], console_messages: list[str], server_reports
):
    """A person's page with "Expected, and not there" (the muster a rule suggests); the muster's page, logged in, with
    no notice of a denial of the impossible (nothing impossible); the muster told without him, with his notable absence under
    "Compared" (step 6.7); an obituary's page with it, each loaded straight (rendered on the
    server, then hydrated; `test_expectations.py`)"""
    from conftest import PASSWORD, USERNAME, exact

    response = page.request.post(
        f"{dev_url}/api/users/session",
        form={"username": USERNAME, "password": PASSWORD},
    )
    assert response.ok, response.text()
    page.goto(f"{dev_url}/Person/{muster.hugo}")
    hydrated(page)
    absences = page.get_by_test_id("absences-section")
    expect(absences.get_by_test_id("absence")).to_have_count(1)
    expect(absences.get_by_test_id("absence-others")).to_contain_text("The company")
    page.goto(f"{dev_url}/Muster/{muster.muster}")
    hydrated(page)
    expect(page.get_by_test_id("expectations-section")).to_be_visible()
    expect(page.get_by_test_id("impossible-denials")).to_have_count(0)
    # (the muster told without him: his denied one, "Expected, and not there", how expected it was; step 6.7)
    page.goto(f"{dev_url}/Muster/{muster.mustered}")
    hydrated(page)
    absent = page.get_by_test_id("compare-row").and_(page.locator(f"[data-other='{muster.muster}']"))
    expect(absent).to_have_attribute("data-relation", "notable_absence")
    expect(absent.get_by_test_id("compare-liveness")).to_have_attribute("data-how-expected", "expected")
    # (Marie dies in 1482 and does not sail in 1490: the obituary's page says it denies what could not have happened)
    marie = {"type": "Person", "id": muster.marie}
    told = muster.api.ok(
        "POST",
        "/api/Obituary",
        {
            "label": "Obituary, with a voyage",
            "told": [
                {"type": "Demise", "label": "Marie dies", "when": exact(1482, 3, 27), "deceased": marie},
                {
                    "type": "Not",
                    "contents": [{"type": "Voyage", "label": "Marie sails to England", "when": exact(1490), "voyager": marie}],
                },
            ],
        },
    )["id"]
    page.goto(f"{dev_url}/Obituary/{told}")
    hydrated(page)
    expect(page.get_by_test_id("impossible-denial")).to_have_count(1)
    expect(page.locator("main")).not_to_contain_text(SOLID_ERROR)
    assert errors == []
    reported = [text for text in console_messages if SOLID_ERROR.search(text) or "module failed" in text or "hydrat" in text.lower()]  # fmt: skip
    assert reported == [], reported
    page.wait_for_timeout(1000)
    assert server_reports() == []


def test_a_mark_of_what_is_not_asserted_and_the_degree_in_a_head(page: Page, data, dev_url: str, errors: list[str]):
    """A list with a claim marked "Denied" (in `Not`), and a hearsay's form with the degree of its space in the
    head's bar (`test_assertion_marks.py`)"""
    from conftest import PASSWORD, USERNAME

    response = page.request.post(
        f"{dev_url}/api/users/session",
        form={"username": USERNAME, "password": PASSWORD},
    )
    assert response.ok, response.text()
    data.api.ok(
        "POST",
        "/api/Affidavit",
        {
            "label": "An affidavit with a denial",
            "deponent": {"type": "Person", "id": data.marie},
            "claims": [{"type": "Not", "contents": [{"type": "Claim", "label": "The dam broke", "text": "It did not"}]}],
        },
    )
    made = data.api.ok(
        "POST",
        "/api/Hearsay",
        {
            "label": "Hearsay in development",
            "account": {
                "type": "Reported",
                "howLikely": "likely",
                "contents": [{"type": "Claim", "label": "The tower leant", "text": "So they say"}],
            },
        },
    )["id"]
    page.goto(f"{dev_url}/Claim")
    hydrated(page)
    expect(page.locator("main li", has_text="The dam broke").locator("[data-assertion='denied']")).to_be_visible()
    page.goto(f"{dev_url}/Hearsay/{made}")
    hydrated(page)
    expect(page.locator("main [data-space-degree='likely']")).to_be_visible()
    page.get_by_role("link", name=re.compile("^Edit")).click()
    page.wait_for_url(re.compile(r"/edit$"))
    menu = page.get_by_role("combobox", name="How likely")
    expect(menu).to_have_attribute("data-value", "likely")
    menu.click()
    page.locator(f"[id='{menu.get_attribute('aria-controls')}']").locator('[role="option"][data-value="possible"]').click()
    expect(menu).to_have_attribute("data-value", "possible")
    expect(page.locator("main")).not_to_contain_text(SOLID_ERROR)
    assert errors == []


def test_a_companion_in_the_dialog_that_makes_an_entity(page: Page, data, dev_url: str, errors: list[str]):
    from conftest import PASSWORD, USERNAME

    response = page.request.post(
        f"{dev_url}/api/users/session",
        form={"username": USERNAME, "password": PASSWORD},
    )
    assert response.ok, response.text()
    page.goto(f"{dev_url}/Charter/new")
    hydrated(page)
    page.get_by_label("Archive", exact=True).fill("Dev archive")
    page.get_by_role("button", name="Make a new one").click()
    dialog = page.get_by_role("dialog")
    companion = dialog.locator('[data-companion="naming"]')
    expect(companion.get_by_label("Archive", exact=True)).to_have_value("Dev archive")
    dialog.get_by_label("Label", exact=True).first.fill("Dev noble")
    companion.get_by_label("First name", exact=True).fill("Dev")
    expect(companion.get_by_label("Label", exact=True).nth(1)).to_have_value("Dev noble is called Dev")
    dialog.get_by_role("button", name="Save").click()
    expect(dialog).to_be_hidden()
    page.goto(f"{dev_url}/Noble/new")
    hydrated(page)
    expect(page.locator('[data-companion="naming"]')).to_be_visible()
    expect(page.locator("main")).not_to_contain_text(SOLID_ERROR)
    assert errors == []


def test_a_typology(page: Page, types, dev_url: str, errors: list[str]):
    page.goto(f"{dev_url}/RoleType")
    hydrated(page)
    page.get_by_role("link", name="Secretary").first.click()
    page.wait_for_url(f"**/RoleType/{types.type_id('Secretary')}")
    path = page.get_by_role("navigation", name="Path")
    expect(path).to_have_text("All›Clerk›Secretary")
    path.get_by_role("link", name="Clerk").click()
    expect(page.get_by_role("navigation", name="Path")).to_have_text("All›Clerk")
    assert errors == []


def test_a_typology_changed_in_the_tree(
    page: Page, types, dev_url: str, errors: list[str]
):
    """The tree's live feed from the dev server's own server functions, a drag and a label edited in place"""
    from conftest import PASSWORD, USERNAME

    response = page.request.post(
        f"{dev_url}/api/users/session",
        form={"username": USERNAME, "password": PASSWORD},
    )
    assert response.ok, response.text()
    page.goto(f"{dev_url}/RoleType")
    hydrated(page)
    drag(page, "Advisor", "Clerk")
    expect(row(page, "Advisor")).to_have_attribute("data-depth", "1")
    row(page, "Secretary").hover()
    page.get_by_role("button", name="Edit the label of Secretary").click()
    field = page.get_by_role("textbox", name="Label of Secretary")
    field.fill("Scribe")
    field.press("Enter")
    expect(row(page, "Scribe")).to_be_visible()
    expect(page.locator("main")).not_to_contain_text(SOLID_ERROR)
    assert errors == []


def test_the_review_panel(page: Page, types, dev_url: str, errors: list[str]):
    """The review button and panel (the module of pangloss_review), with its live feed from the dev server's own
    server functions: a comment by someone else arrives, and one is written, resolved and the status changed"""
    from conftest import (
        AUTHOR_PASSWORD,
        AUTHOR_USERNAME,
        OTHER_PASSWORD,
        OTHER_USERNAME,
        PASSWORD,
        USERNAME,
        forget,
    )

    forget("Report", "ReportSection", "PGReviewComment")
    made = types.client(AUTHOR_USERNAME, AUTHOR_PASSWORD).ok(
        "POST",
        "/api/Report",
        {
            "label": "Dev report",
            "text": "Text",
            "sections": [{"type": "ReportSection", "label": "A part", "body": "B"}],
            "findings": [],
        },
    )
    response = page.request.post(
        f"{dev_url}/api/users/session",
        form={"username": USERNAME, "password": PASSWORD},
    )
    assert response.ok, response.text()
    page.goto(f"{dev_url}/Report/{made['id']}")
    hydrated(page)
    console = page.get_by_role("banner", name="Console")
    console.get_by_role("button", name="Review: Unchecked").click()
    panel = page.get_by_role("complementary", name="Review")
    types.client(OTHER_USERNAME, OTHER_PASSWORD).ok(
        "POST", f"/api/review/{made['id']}/comments", {"text": "From bob"}
    )
    expect(panel.get_by_text("From bob")).to_be_visible(timeout=10_000)
    box = panel.get_by_role("combobox", name="Comment")
    box.press_sequentially("From me about #a pa")
    box.press("Enter")
    expect(box).to_have_value(re.compile(r"^From me about #[0-9a-f-]{36} $"))
    panel.get_by_role("button", name="Send").click()
    expect(
        panel.get_by_test_id("review-comment").filter(has_text="From me")
    ).to_have_attribute("data-mine", "true")
    expect(
        panel.get_by_test_id("review-comment")
        .filter(has_text="From me")
        .get_by_test_id("review-ref")
    ).to_have_text("Report sectionA part")
    panel.get_by_test_id("review-comment").filter(has_text="From bob").get_by_role(
        "button", name="Resolve"
    ).click()
    panel.get_by_role("button", name="Published", exact=True).click()
    expect(
        console.get_by_role("button", name="Review: Published, open comments: 1")
    ).to_be_visible()
    page.get_by_role("link", name=re.compile("^Edit")).click()
    page.wait_for_url(re.compile(r"/edit$"))
    expect(
        console.get_by_role("button", name=re.compile("^Review: Published"))
    ).to_be_visible()
    expect(page.locator("main")).not_to_contain_text(SOLID_ERROR)
    assert errors == []
    # (the queue page: it was checked above)
    page.goto(f"{dev_url}/review?status=published")
    expect(page.get_by_role("heading", name="Documents to review")).to_be_visible()
    expect(page.get_by_test_id("review-queue-row").first).to_contain_text("Dev report")
    expect(page.locator("main")).not_to_contain_text(SOLID_ERROR)
    assert errors == []


def test_what_narrows_a_list_for_someone_logged_in(page: Page, types, dev_url: str, errors: list[str]):
    """The controls the modules add to the console of a list (the review status, who made or changed it), on the
    development build"""
    from conftest import AUTHOR_PASSWORD, AUTHOR_USERNAME, PASSWORD, USERNAME, forget

    forget("Report", "ReportSection", "PGReviewComment")
    types.client(AUTHOR_USERNAME, AUTHOR_PASSWORD).ok(
        "POST", "/api/Report", {"label": "Dev report", "text": "Text", "sections": [], "findings": []}
    )
    response = page.request.post(
        f"{dev_url}/api/users/session", form={"username": USERNAME, "password": PASSWORD}
    )
    assert response.ok, response.text()
    page.goto(f"{dev_url}/Report")
    hydrated(page)
    rows = page.locator("main ul li a")
    expect(rows).to_have_count(1)
    page.get_by_role("button", name="Review status: any").click()
    expect(rows).to_have_count(0)
    page.get_by_role("button", name="Review status: Errors found").click()
    page.get_by_role("button", name="Review status: Published").click()
    expect(rows).to_have_count(1)
    page.get_by_role("button", name="Made or changed by me").click()
    expect(rows).to_have_count(0)
    menu = page.get_by_role("combobox", name="Made or changed by")
    menu.click()
    page.get_by_role("listbox", name="Made or changed by").get_by_role(
        "option", name=re.compile(rf"\b{AUTHOR_USERNAME}\b")
    ).click()
    expect(rows).to_have_count(1)
    assert errors == []


def test_the_users_pages(page: Page, data, dev_url: str, errors: list[str]):
    """The list of users and a user's page, without an error of the development build"""
    from conftest import PASSWORD, USERNAME

    response = page.request.post(
        f"{dev_url}/api/users/session",
        form={"username": USERNAME, "password": PASSWORD},
    )
    assert response.ok, response.text()
    page.goto(f"{dev_url}/users")
    hydrated(page)
    page.get_by_test_id("users-row").get_by_role("link", name=USERNAME, exact=True).click()
    expect(page.get_by_test_id("user-item").first).to_be_visible()
    expect(page.locator("main")).not_to_contain_text(SOLID_ERROR)
    assert errors == []


def test_merging_two_entities(page: Page, data, dev_url: str, errors: list[str]):
    """The button, the comparison, the merge, the survivor's page reached by the address of the one absorbed, the page
    of the merge and the list, without an error of the development build"""
    from conftest import PASSWORD, USERNAME, forget

    forget("PGMerge", "PGMergeMove")
    response = page.request.post(
        f"{dev_url}/api/users/session",
        form={"username": USERNAME, "password": PASSWORD},
    )
    assert response.ok, response.text()
    page.goto(f"{dev_url}/Person/{data.maximilian}")
    hydrated(page)
    page.get_by_role("button", name="Merge with…").click()
    dialog = page.get_by_test_id("merge-dialog")
    dialog.get_by_role("combobox").fill("Charles")
    dialog.get_by_role("option", name=re.compile("Charles the Bold")).click()
    comparison = page.get_by_test_id("merge-comparison")
    expect(comparison.get_by_test_id("merge-heads")).to_be_visible()
    comparison.locator("[data-field='hasRole']").get_by_role(
        "button", name="Absorbed"
    ).click()
    comparison.get_by_test_id("merge-start").click()
    page.get_by_test_id("merge-confirm").click()
    expect(page.get_by_test_id("merge-summary")).to_be_visible()
    page.goto(f"{dev_url}/Person/{data.charles}")
    expect(page.get_by_test_id("merge-notice-merged")).to_be_visible()
    # (the page is left by a link below: not before its last section has come, or the development build reports the
    # nodes of the sections still on their way as unclaimed, and the sections as failed)
    hydrated(page)
    expect(page.get_by_test_id("similar-section")).to_be_visible()
    page.get_by_test_id("merge-notice-merged").get_by_role("link").click()
    expect(page.get_by_test_id("merge-undo-restored")).to_be_visible()
    page.goto(f"{dev_url}/merges?show=all")
    expect(page.get_by_test_id("merges-row")).to_have_count(1)
    expect(page.locator("main")).not_to_contain_text(SOLID_ERROR)
    assert errors == []



def test_a_merge_warned_of_undone_from_history_and_what_was_written_since_moved(
    page: Page, data, dev_url: str, errors: list[str]
):
    """The comparison with the library's warnings above its buttons (drawn in the browser only), the merge, the
    survivor's history panel with the merge's entry and its undo dialog, and the merge's page with "Move to the other",
    without an error of the development build"""
    from conftest import PASSWORD, USERNAME, forget

    forget("PGMerge", "PGMergeMove")
    person = lambda id: {"type": "Person", "id": id}  # noqa: E731
    data.api.ok(
        "POST",
        "/api/Ledger",
        {
            "label": "Ledger of Ypres",
            "entries": [
                {"type": "Not", "contents": [{"type": "SameEntity", "label": "Max is no Charles", "target": [person(data.maximilian), person(data.charles)]}]}
            ],
        },
    )
    response = page.request.post(f"{dev_url}/api/users/session", form={"username": USERNAME, "password": PASSWORD})
    assert response.ok, response.text()
    page.goto(f"{dev_url}/Person/{data.maximilian}/merge/{data.charles}")
    hydrated(page)
    expect(page.get_by_test_id("merge-said-different")).to_be_visible()
    page.get_by_test_id("merge-start").click()
    page.get_by_test_id("merge-confirm").click()
    expect(page.get_by_test_id("merge-summary")).to_be_visible()
    merge = data.api.ok("GET", f"/api/Person/{data.charles}/merges")["merges"][0]
    since = data.api.ok(
        "POST", "/api/Statement", {"label": "Died at Wels", "text": "He died", "about": person(data.maximilian)}
    )["id"]

    page.goto(f"{dev_url}/Person/{data.maximilian}")
    hydrated(page)
    page.get_by_test_id("history-button").click()
    panel = page.get_by_test_id("history-panel")
    panel.locator(f'[data-testid="history-version"][data-version="{merge["survivorVersion"]}"]').click()
    panel.get_by_test_id("history-merge-undo").click()
    dialog = page.get_by_test_id("merge-undo-dialog")
    expect(dialog.get_by_test_id("merge-undo-dialog-counts")).to_be_visible()
    # (closed without undoing: the undo is made on the merge's page, which then offers the move)
    dialog.get_by_role("button", name="Cancel").click()
    expect(dialog).to_have_count(0)
    panel.get_by_test_id("history-merge-open").click()
    page.wait_for_url(f"**/merges/{merge['id']}")
    hydrated(page)
    page.get_by_test_id("merge-undo-start").click()
    page.get_by_test_id("merge-undo-dialog").get_by_test_id("merge-undo-confirm").click()
    head = page.locator(f"[data-testid='merge-made-since-head'][data-id='{since}']")
    head.get_by_test_id("merge-move").click()
    page.get_by_test_id("merge-move-confirm").click()
    expect(head.get_by_test_id("merge-moved")).to_be_visible()
    expect(page.locator("main")).not_to_contain_text(SOLID_ERROR)
    assert errors == []

def test_what_an_entity_is_said_to_be_the_same_as(page: Page, data, dev_url: str, errors: list[str]):
    """The section above an entity's contents (the library's module), opened, without an error of the development
    build"""
    person = lambda id: {"type": "Person", "id": id}  # noqa: E731
    data.api.ok(
        "POST",
        "/api/Ledger",
        {
            "label": "Ledger of Ghent",
            "entries": [
                {"type": "SameEntity", "label": "Max is Charles", "target": [person(data.maximilian), person(data.charles)]},
                {
                    "type": "Denied",
                    "contents": [
                        {"type": "SameEntity", "label": "Max is not Marie", "target": [person(data.maximilian), person(data.marie)]}
                    ],
                },
            ],
        },
    )
    data.api.ok("POST", "/api/Alias", {"label": "Max alias Marie", "entities": [person(data.maximilian), person(data.marie)]})
    page.goto(f"{dev_url}/Person")
    hydrated(page)
    # (by a link, so that the page is rendered in the browser, and then again from the server)
    page.get_by_role("link", name="Maximilian").click()
    section = page.get_by_test_id("identity-section")
    expect(section.get_by_test_id("identity-other")).to_have_count(3)
    section.get_by_test_id("identity-count").first.click()
    expect(section.get_by_test_id("identity-claims")).to_be_visible()
    page.reload()
    expect(page.get_by_test_id("identity-section").get_by_test_id("identity-other")).to_have_count(3)
    expect(page.locator("main")).not_to_contain_text(SOLID_ERROR)
    assert errors == []


def test_the_cluster_of_an_entity_and_what_is_said_of_the_others(page: Page, data, dev_url: str, errors: list[str]):
    """The cluster under what an entity is said to be the same as, and the others' relations switched on and off (the
    library's module), without an error of the development build"""
    person = lambda id: {"type": "Person", "id": id}  # noqa: E731
    data.api.ok(
        "POST",
        "/api/Ledger",
        {
            "label": "Ledger of Ghent",
            "entries": [
                {"type": "SameEntity", "label": "Max is Charles", "target": [person(data.maximilian), person(data.charles)]},
                {
                    "type": "Denied",
                    "contents": [
                        {"type": "SameEntity", "label": "Max is not Marie", "target": [person(data.maximilian), person(data.marie)]}
                    ],
                },
            ],
        },
    )
    data.api.ok("POST", "/api/Alias", {"label": "Charles alias Marie", "entities": [person(data.charles), person(data.marie)]})
    page.goto(f"{dev_url}/Person")
    hydrated(page)
    page.get_by_role("link", name="Maximilian").click()
    cluster = page.get_by_test_id("identity-cluster")
    expect(cluster.get_by_test_id("identity-further")).to_have_count(1)
    expect(cluster.get_by_test_id("identity-dispute")).to_have_count(1)
    choices = page.get_by_role("radiogroup", name="What is said of the entities said to be the same")
    court = page.get_by_test_id("incoming-of-other").filter(has_text="Court at Ghent")
    for value, count in (("all", 1), ("one", 0), ("all", 1)):
        choices.locator(f"[data-value='{value}']").click()
        expect(court).to_have_count(count)
    # (and from the server, with the choice in the address)
    page.goto(f"{dev_url}/Person/{data.maximilian}?same=all")
    hydrated(page)
    expect(court).to_be_visible()
    choices.locator("[data-value='off']").click()
    expect(page.get_by_test_id("incoming-of-other")).to_have_count(0)
    expect(page.locator("main")).not_to_contain_text(SOLID_ERROR)
    assert errors == []


def test_the_calendar(page: Page, dated, dev_url: str, errors: list[str]):
    """The years, a month and a day, by following the links, without an error of the development build"""
    page.goto(f"{dev_url}/calendar")
    hydrated(page)
    page.get_by_test_id("calendar-year").nth(1).get_by_role(
        "link", name="March 1500"
    ).click()
    expect(
        page.get_by_test_id("calendar-month").get_by_role(
            "link", name="Event Coronation"
        )
    ).to_be_visible()
    page.get_by_test_id("calendar-month").get_by_role(
        "link", name="2 March 1500", exact=True
    ).click()
    expect(
        page.get_by_role("heading", name=re.compile("^Monday 2 March 1500"))
    ).to_be_visible()
    # (the long periods over the day, read by the button)
    covering = page.get_by_test_id("calendar-covering")
    covering.get_by_role("button", name="Show them").click()
    expect(covering.get_by_role("link", name="Event Reign of the king")).to_be_visible()
    page.get_by_role("link", name="Next day").click()
    expect(
        page.get_by_role("heading", name=re.compile("^Tuesday 3 March 1500"))
    ).to_be_visible()
    page.get_by_role("banner", name="Console").get_by_role(
        "link", name="Julian"
    ).click()
    expect(
        page.get_by_role("heading", name=re.compile("^Tuesday 13 March 1500"))
    ).to_be_visible()
    page.get_by_role("banner", name="Console").get_by_role("link", name="Years").click()
    expect(page.get_by_role("heading", name=re.compile("^Years"))).to_be_visible()
    assert errors == []


def test_the_history_panel_and_page(page: Page, types, dev_url: str, errors: list[str]):
    """The history button, panel and drawer (the module of pangloss_history), a restore, and the page of every version,
    reached by its link, on a document with parts inside it"""
    import time

    from conftest import PASSWORD, USERNAME, forget

    forget("Report", "ReportSection")
    api = types.admin()
    made = api.ok(
        "POST",
        "/api/Report",
        {
            "label": "Dev history",
            "text": "First text",
            "sections": [{"type": "ReportSection", "label": "A part", "body": "B"}],
            "findings": [],
        },
    )
    edit = api.ok("GET", f"/api/Report/{made['id']}/edit")
    status, result = api.send(
        "PUT",
        f"/api/Report/{made['id']}",
        {**edit, "text": "Second text", "sections": []},
        headers={"If-Match": "*"},
    )
    assert status < 300, result
    # (the versions are recorded just after the writes)
    deadline = time.monotonic() + 10
    while True:
        status, listing = api.send("GET", f"/api/Report/{made['id']}/history")
        if status == 200 and len(listing["versions"]) >= 2:
            break
        assert time.monotonic() < deadline, (status, listing)
        time.sleep(0.1)
    response = page.request.post(
        f"{dev_url}/api/users/session",
        form={"username": USERNAME, "password": PASSWORD},
    )
    assert response.ok, response.text()
    page.goto(f"{dev_url}/Report/{made['id']}")
    hydrated(page)
    page.get_by_role("button", name="History", exact=True).click()
    panel = page.get_by_test_id("history-panel")
    expect(panel).to_have_attribute("data-open", "true")
    panel.locator('[data-testid="history-version"][data-version="1"]').click()
    expect(page.get_by_test_id("history-drawer")).to_contain_text("A part")
    page.get_by_test_id("history-restore").click()
    expect(page.get_by_test_id("history-change-row")).to_have_count(2)
    page.get_by_test_id("history-restore-confirm").click()
    expect(page.get_by_text("Restored version 1 as version 3")).to_be_visible()
    expect(page.locator("main")).to_contain_text("First text")
    panel.get_by_test_id("history-compare").click()
    page.wait_for_url(re.compile(r"/history$"))
    expect(page.get_by_test_id("history-column")).to_have_count(3)
    expect(page.locator("main")).not_to_contain_text(SOLID_ERROR)
    assert errors == []


def test_what_refers_to_a_person_by_date(
    page: Page, appointed, dev_url: str, errors: list[str]
):
    page.goto(f"{dev_url}/Person/{appointed.ada}")
    hydrated(page)
    page.get_by_role("button", name="Sort by date").click()
    expect(page.get_by_test_id("dated-item")).to_have_count(3)
    # (the timeline scrolls the page, which it then follows: no write while rendering in the dev build)
    page.get_by_role("slider", name="Go to year").press("End")
    page.mouse.wheel(0, -400)
    # (the next person's page, by a link of the timeline (the section "Similar" lists the appointments too), and back:
    # the choice is kept)
    page.get_by_test_id("incoming-by-date").get_by_role("link", name=re.compile("Bishop")).click()
    expect(page.get_by_role("heading", name="Bishop")).to_be_visible()
    page.go_back()
    expect(page.get_by_test_id("dated-item")).to_have_count(3)
    page.get_by_role("button", name="Sort by date").click()
    expect(page.get_by_test_id("dated-item")).to_have_count(0)
    expect(page.locator("main")).not_to_contain_text(SOLID_ERROR)
    assert errors == []


def test_a_book_from_zotero_and_unlinked(
    page: Page, types, dev_url: str, errors: list[str]
):
    """The module of pangloss_zotero: the *Zotero item* row of the form of a new Book, its picker, Save, and *Unlink* in
    the console of the Book"""
    from conftest import PASSWORD, USERNAME
    from test_zotero import forget_items, pick, seed

    forget_items()
    made = seed(types, "DEVONE")
    response = page.request.post(
        f"{dev_url}/api/users/session",
        form={"username": USERNAME, "password": PASSWORD},
    )
    assert response.ok, response.text()
    page.goto(f"{dev_url}/Book/new")
    hydrated(page)
    page.get_by_role("button", name="Find in the library").click()
    pick(page, "Smith, DEVONE")
    expect(page.get_by_test_id("zotero-based-on")).to_contain_text("Smith, DEVONE")
    page.get_by_role("button", name="Save").click()
    page.wait_for_url(re.compile(rf"/Book/{made['DEVONE']}$"))
    page.get_by_role("button", name="Unlink from Zotero").click()
    page.get_by_test_id("zotero-unlink-dialog").get_by_role(
        "button", name="Unlink from Zotero"
    ).click()
    expect(page.get_by_role("button", name="Link to Zotero")).to_be_visible()
    expect(page.locator("main")).not_to_contain_text(SOLID_ERROR)
    assert errors == []


def test_the_list_of_zotero_items_and_an_items_page(
    page: Page, types, dev_url: str, errors: list[str]
):
    """What is only on the pages of Zotero items: the list of what is used, its button and bubbles, and the item's page"""
    from test_zotero import forget_items, seed

    forget_items()
    made = seed(types, "DEVTWO")
    page.goto(f"{dev_url}/ZoteroObject")
    hydrated(page)
    expect(page.get_by_title("Found")).to_have_text("0")
    page.get_by_role("button", name="Show all").click()
    expect(page.get_by_test_id("use-count")).to_have_text("0")
    page.get_by_role("link", name=re.compile("DEVTWO")).click()
    expect(page.get_by_test_id("zotero-item")).to_contain_text("The book DEVTWO")
    page.goto(f"{dev_url}/ZoteroObject/{made['DEVTWO']}")
    expect(page.get_by_test_id("zotero-item")).to_contain_text("The book DEVTWO")
    expect(page.locator("main")).not_to_contain_text(SOLID_ERROR)
    assert errors == []


def test_narrowing_and_widening_a_document_in_a_form(
    page: Page, provenance, dev_url: str, errors: list[str]
):
    from conftest import PASSWORD, USERNAME

    response = page.request.post(
        f"{dev_url}/api/users/session",
        form={"username": USERNAME, "password": PASSWORD},
    )
    assert response.ok, response.text()
    page.goto(f"{dev_url}/Provenance/{provenance.of_artwork}/edit")
    hydrated(page)
    narrow = page.get_by_role("button", name="Narrow Making it to a type below it")
    narrow.click()
    menu = page.get_by_role("menu")
    # (one that cannot be chosen, saying why; one that can)
    expect(menu.locator("[data-reason]")).to_have_text("Would lose: Object created")
    menu.locator("[data-unavailable]").click(force=True)
    menu.get_by_role("menuitem", name="Creation of artwork").click()
    expect(
        page.locator(f"[data-item-id='{provenance.artwork_step}'] [data-tint]").first
    ).to_have_text("Creation of artwork")
    # (and back, which loses nothing: no question)
    page.get_by_role("button", name="Widen Making it to a type above it").click()
    expect(page.get_by_role("dialog")).to_have_count(0)
    # (the document is as it was loaded: nothing to save)
    expect(page.get_by_role("button", name="Save")).to_be_disabled()
    # (every block folded from the console, and unfolded again)
    head = page.get_by_role("button", name=re.compile("^Fold or unfold")).first
    expect(head).to_have_attribute("aria-expanded", "true")
    page.get_by_role("button", name="Fold all").click()
    expect(head).to_have_attribute("aria-expanded", "false")
    page.get_by_role("button", name="Unfold all").click()
    expect(head).to_have_attribute("aria-expanded", "true")
    # (a new one whose subject a creation of a painting cannot hold: said at the field)
    page.goto(f"{dev_url}/Provenance/new")
    hydrated(page)
    page.locator("form").get_by_role("combobox").first.fill("thing")
    page.get_by_role("option", name=re.compile("The thing")).click()
    page.get_by_role("button", name="Add Steps").click()
    page.get_by_role("button", name="Creation of painting", exact=True).click()
    expect(page.get_by_text("cannot go here: choose one that can")).to_be_visible()
    expect(page.locator("main")).not_to_contain_text(SOLID_ERROR)
    assert errors == []


def test_leaving_and_stashing(page: Page, data, dev_url: str, errors: list[str]):
    from conftest import PASSWORD, USERNAME

    response = page.request.post(
        f"{dev_url}/api/users/session",
        form={"username": USERNAME, "password": PASSWORD},
    )
    assert response.ok, response.text()
    page.goto(f"{dev_url}/Statement/new")
    hydrated(page)
    page.get_by_role("textbox", name="Text").fill("Half done")
    page.get_by_role("button", name="Cancel").click()
    dialog = page.get_by_role("dialog", name="Leave without saving?")
    dialog.get_by_label("A label, to know it by").fill("A stashed statement")
    dialog.get_by_role("button", name="Stash and leave").click()
    page.wait_for_url(re.compile(r"/Statement$"))
    stashed = page.get_by_role("region", name="Stashed")
    expect(stashed).to_contain_text("A stashed statement")
    stashed.get_by_role("button", name=re.compile("^Stashed")).click()
    stashed.get_by_role("link", name="Go on with A stashed statement").click()
    page.wait_for_url(re.compile(r"/Statement/new\?stash="))
    expect(page.get_by_role("textbox", name="Text")).to_have_value("Half done")
    expect(page.locator("main")).not_to_contain_text(SOLID_ERROR)
    # (opened from the stash, and taken up again on a page loaded afresh: read once settled)
    page.reload()
    hydrated(page)
    expect(page.get_by_role("textbox", name="Text")).to_have_value("Half done")
    expect(page.locator("main")).not_to_contain_text(SOLID_ERROR)
    assert errors == []


def test_the_popup_of_a_type(page: Page, data, dev_url: str, errors: list[str]):
    page.goto(f"{dev_url}/Person")
    hydrated(page)
    page.get_by_role("link", name="Maximilian").locator(
        "[data-type-info]"
    ).first.hover()
    page.keyboard.down("Alt")
    expect(page.get_by_role("tooltip")).to_contain_text("Person")
    page.keyboard.up("Alt")
    expect(page.get_by_role("tooltip")).to_have_count(0)
    assert errors == []


def test_the_admin_page(page: Page, data, dev_url: str, errors: list[str]):
    from conftest import PASSWORD, USERNAME

    response = page.request.post(
        f"{dev_url}/api/users/session",
        form={"username": USERNAME, "password": PASSWORD},
    )
    assert response.ok, response.text()
    page.goto(f"{dev_url}/admin")
    hydrated(page)
    expect(page.get_by_test_id("admin-job-form-rdf_dump")).to_be_visible()
    # (the state of the search text beside its job, read by itself)
    expect(page.get_by_test_id("admin-search-text-state")).to_be_visible()
    expect(page.get_by_test_id("users-admin-row").first).to_be_visible()
    # (the part of pangloss_vectors, from its live feed)
    expect(page.get_by_test_id("vectors-part-row").first).to_be_visible()
    assert errors == []
    assert not any(SOLID_ERROR.search(text) for text in errors)


def test_the_similar_section_of_a_person_and_of_a_nested_document(page: Page, data, dev_url: str, errors: list[str]):
    """The section of pangloss_vectors after an item's contents, on a head's page and a nested document's, with its menu
    of types; the item page's `Reveal` and the section's own read are what the development build checks"""
    api = data.api
    will = api.ok(
        "POST",
        "/api/Will",
        {
            "label": "Will of Marie of Burgundy",
            "testator": {"type": "Person", "id": data.marie},
            "bequests": [
                {"type": "Bequest", "label": "A ring to Maximilian", "item": "A ring", "recipient": {"type": "Person", "id": data.maximilian}}
            ],
        },
    )["id"]
    bequest = api.ok("GET", f"/api/Will/{will}")["bequests"][0]["id"]
    until_similar(api, "Person", data.marie, lambda answer: len(answer["results"]) > 0)
    until_similar(api, "Bequest", bequest)
    page.goto(f"{dev_url}/Person/{data.marie}")
    hydrated(page)
    section = page.get_by_test_id("similar-section")
    expect(section.get_by_test_id("similar-row").first).to_be_visible()
    pick(section.get_by_role("combobox", name="Type"), "Person")
    expect(section.get_by_test_id("similar-row").locator('a[href^="/Statement/"]')).to_have_count(0)
    section.get_by_test_id("similar-row").locator('a[href^="/Person/"]').first.click()
    expect(page.get_by_test_id("similar-section")).to_be_visible()
    page.goto(f"{dev_url}/Bequest/{bequest}")
    hydrated(page)
    # (a nested document's page: beside the chip of its head, the head's field that holds it)
    expect(page.locator('main [data-context-field="bequests"]')).to_be_visible()
    expect(page.get_by_test_id("similar-section")).to_be_visible()
    assert errors == []
    assert not any(SOLID_ERROR.search(text) for text in errors)


@pytest.fixture
def console_messages(page: Page) -> list[str]:
    """What the page writes to the console as an error or a warning (the development build's own reports among them:
    `[SSR_BOUNDARY_WATERFALL]`, a hydration key miss, a section of a module that failed), which `errors` (thrown in
    the page) does not see"""
    found: list[str] = []
    page.on("console", lambda message: found.append(message.text) if message.type in ("error", "warning") else None)
    return found


@pytest.fixture
def server_reports(stack):
    """What the development server's log says from now on (`development_warnings`: the diagnostics of a render on the
    server, `[SSR_BOUNDARY_WATERFALL]` among them), so that a test can hold its own pages to it: the session's check at
    the end names no test, only the last one to have run"""
    from conftest import development_warnings

    log = stack.project / "dev.log"
    start = len(log.read_text()) if log.exists() else 0
    return lambda: development_warnings(log.read_text()[start:])


def test_the_page_of_two_is_rendered_on_the_server_in_one_wait(
    page: Page, accounts, dev_url: str, errors: list[str], server_reports  # noqa: F811 (the fixture imported above)
):
    """The page of two side by side, hard-loaded again and again (rendered on the server each time, logged in): a pair
    by rule, a judged one, an order and what was done, and a pair the comparison does not find (`?other=`). Its reads
    (the comparison, the pair by itself and the two statements) start together, so the server waits once: no
    `[SSR_BOUNDARY_WATERFALL]` (it was 3 and 4 waits, every time, before they did)"""
    from conftest import PASSWORD, USERNAME

    response = page.request.post(f"{dev_url}/api/users/session", form={"username": USERNAME, "password": PASSWORD})
    assert response.ok, response.text()
    paths = [
        f"/compare/Baptism/{accounts.baptism}/{accounts.differs}",
        f"/compare/Baptism/{accounts.baptism}/{accounts.agrees}",
        f"/compare/Journey/{accounts.ordered}/{accounts.done}",
        f"/compare/Baptism/{accounts.lonely}/{accounts.baptism}",
    ]
    for _ in range(3):
        for path in paths:
            page.goto(f"{dev_url}{path}")
            hydrated(page)
            expect(page.get_by_test_id("compare-page")).to_be_visible()
    # (the browser's warnings reach the log through Vite a moment after)
    page.wait_for_timeout(1000)
    assert errors == []
    assert server_reports() == []


def test_the_compared_section_and_whose_claim_a_head_holds(
    page: Page, accounts, dev_url: str, errors: list[str], console_messages: list[str]  # noqa: F811 (the fixture imported above)
):
    """The section of pangloss_compare on a statement's page (the pairs by rule, then those through near entities,
    asked by themselves in the browser), "Carried out?" with its superseded unfolded, and "According to" under an
    account's title; logging in through the dialog with the section open (the way to merge appears, without a
    reload) and out again; a statement that is not compared (no section, nothing logged); a judged pair's page, logged
    in, and the page of two side by side, a judgement recorded there"""
    from conftest import PASSWORD, USERNAME

    until_near(accounts.api, "Baptism", accounts.baptism)
    page.goto(f"{dev_url}/Baptism/{accounts.baptism}")
    hydrated(page)
    section = page.get_by_test_id("compare-section")
    expect(section.get_by_test_id("compare-by-rule").get_by_test_id("compare-row")).to_have_count(3)
    expect(section.get_by_test_id("compare-near-group")).to_have_count(1)
    expect(section.get_by_test_id("compare-merge")).to_have_count(0)
    expect(page.get_by_test_id("similar-section")).to_be_visible()
    # (logged in through the dialog, the section on the page: read again, and the way to merge is there)
    expand_nav(page)
    page.get_by_role("button", name="Log in").click()
    dialog = page.get_by_role("dialog", name="Log in")
    dialog.get_by_label("Username").fill(USERNAME)
    dialog.get_by_label("Password").fill(PASSWORD)
    dialog.get_by_role("button", name="Log in").click()
    expect(dialog).to_have_count(0)
    expect(section.get_by_test_id("compare-merge")).to_be_visible()
    # (the judged row's judge, logged in, after hydration: no boundary of the section's own nested on the server)
    expect(section.locator(f'[data-testid="compare-row"][data-other="{accounts.agrees}"] [data-testid="compare-user"]')).to_have_text("e2e")  # fmt: skip
    # (the page of two side by side, and a judgement recorded)
    section.locator(f'[data-testid="compare-row"][data-other="{accounts.differs}"]').get_by_test_id("compare-relation").click()  # fmt: skip
    page.wait_for_url(re.compile(rf"/compare/Baptism/{accounts.baptism}/{accounts.differs}$"))
    hydrated(page)
    judge = page.get_by_test_id("compare-judge")
    judge.locator('[data-verdict="disagree"]').click()
    judge.get_by_test_id("compare-record").click()
    expect(page.get_by_test_id("compare-judgement").first).to_have_attribute("data-verdict", "disagree")
    page.get_by_role("link", name="Back to the statement").click()
    page.wait_for_url(re.compile(rf"/Baptism/{accounts.baptism}$"))
    hydrated(page)
    expect(page.get_by_test_id("compare-section").locator(f'[data-testid="compare-row"][data-other="{accounts.differs}"] [data-testid="compare-judged"]')).to_be_visible()  # fmt: skip
    expect(page.get_by_test_id("similar-section")).to_be_visible()
    # (the page of two reached straight, so that it is rendered on the server and hydrated: an order and what was done,
    # with its targets and the form)
    page.goto(f"{dev_url}/compare/Journey/{accounts.ordered}/{accounts.done}")
    hydrated(page)
    expect(page.get_by_test_id("compare-targets")).to_be_visible()
    expect(page.get_by_test_id("compare-judge")).to_be_visible()
    page.goto(f"{dev_url}/Baptism/{accounts.baptism}")
    hydrated(page)
    expect(page.get_by_test_id("similar-section")).to_be_visible()
    # (and out)
    expand_nav(page)
    page.get_by_role("button", name=f"Log out {USERNAME}").click()
    expect(page.get_by_test_id("compare-section").get_by_test_id("compare-merge")).to_have_count(0)
    page.goto(f"{dev_url}/Journey/{accounts.ordered}")
    hydrated(page)
    section = page.get_by_test_id("compare-section")
    expect(section.locator("h2")).to_have_text("Carried out?")
    section.get_by_test_id("compare-superseded").click()
    expect(section.get_by_test_id("compare-by-rule").get_by_test_id("compare-row")).to_have_count(2)
    expect(page.get_by_test_id("similar-section")).to_be_visible()
    page.goto(f"{dev_url}/Account/{accounts.first}")
    hydrated(page)
    expect(page.get_by_test_id("according-to")).to_be_visible()
    expect(page.get_by_test_id("similar-section")).to_be_visible()
    # (a statement in a tale, not compared: no section, and nothing said of it in the console)
    page.goto(f"{dev_url}/Baptism/{accounts.fairy}")
    hydrated(page)
    expect(page.get_by_test_id("similar-section")).to_be_visible()
    expect(page.get_by_test_id("compare-section")).to_have_count(0)
    assert errors == []
    compared = [text for text in console_messages if SOLID_ERROR.search(text) or "module failed" in text or "Hydration" in text or "hydrat" in text.lower() or "compare" in text.lower()]  # fmt: skip
    assert compared == [], compared


def test_similar_labelled_by_relation(page: Page, accounts, dev_url: str, errors: list[str], console_messages: list[str]):  # noqa: F811 (the fixture imported above)
    """A statement's page loaded straight (rendered on the server, then hydrated), whose "Similar" is labelled by
    comparison in the browser after its list: a label, a link to another telling's page (the
    section drawn again with new props) and back, logged in through the dialog (read again); nothing reported"""
    from conftest import PASSWORD, USERNAME

    until_similar(
        accounts.api,
        "Baptism",
        accounts.baptism,
        lambda answer: accounts.agrees in {r["id"] for r in answer["results"]} and any(r["type"] == "Person" for r in answer["results"]),
    )
    page.goto(f"{dev_url}/Baptism/{accounts.baptism}")
    hydrated(page)
    similar = page.get_by_test_id("similar-section")
    agrees = similar.get_by_test_id("similar-row").filter(has=page.locator(f'a[href="/Baptism/{accounts.agrees}"]'))
    expect(agrees.get_by_test_id("similar-relation-link")).to_have_text("Agrees")
    # (a person listed too, with no label)
    expect(similar.locator('a[href^="/Person/"]').first).to_be_visible()
    # (to another telling's page by its chip in "Compared", and back)
    page.get_by_test_id("compare-section").locator(f'a[href="/Baptism/{accounts.again}"]').first.click()
    page.wait_for_url(re.compile(rf"/Baptism/{accounts.again}$"))
    expect(page.get_by_test_id("similar-section").get_by_test_id("similar-relation").first).to_be_visible()
    page.go_back()
    page.wait_for_url(re.compile(rf"/Baptism/{accounts.baptism}$"))
    expect(agrees.get_by_test_id("similar-relation-link")).to_have_text("Agrees")
    expand_nav(page)
    page.get_by_role("button", name="Log in").click()
    dialog = page.get_by_role("dialog", name="Log in")
    dialog.get_by_label("Username").fill(USERNAME)
    dialog.get_by_label("Password").fill(PASSWORD)
    dialog.get_by_role("button", name="Log in").click()
    expect(dialog).to_have_count(0)
    expect(agrees.get_by_test_id("similar-relation-link")).to_have_text("Agrees")
    page.wait_for_timeout(500)
    assert errors == []
    reported = [text for text in console_messages if SOLID_ERROR.search(text) or "module failed" in text or "hydrat" in text.lower() or "compare" in text.lower() or "similar" in text.lower()]  # fmt: skip
    assert reported == [], reported


def test_the_login_dialog_closes_at_once_while_the_page_is_read_again_slowly(
    page: Page, data, dev_url: str, errors: list[str], console_messages: list[str]
):
    """Logging in through the dialog closes it at once (its close is committed first), then reads the session and the
    page again (`revalidateAll`). Those reads are made slower than Solid's 200 ms for a held write: meanwhile the
    page's `main` is greyed and `aria-busy`, so the wait is shown and the development build reports no
    `[SILENT_HOLD]` (how `test_similar_labelled_by_relation` once failed under load)"""
    import time

    from conftest import PASSWORD, USERNAME

    page.goto(f"{dev_url}/Person")
    hydrated(page)
    page.get_by_role("link", name="Maximilian").click()
    page.wait_for_url(re.compile(r"/Person/[^/?]+$"))
    expect(page.get_by_role("heading", level=1, name="Maximilian")).to_be_visible()
    expand_nav(page)
    page.get_by_role("button", name="Log in").click()
    dialog = page.get_by_role("dialog", name="Log in")
    dialog.get_by_label("Username").fill(USERNAME)
    dialog.get_by_label("Password").fill(PASSWORD)

    def slowly(route):
        time.sleep(0.4)
        route.continue_()

    # (who is logged in, which every page reads again after a login: that alone keeps the reads going past 200 ms.
    # Slower reads of everything make the development build report other things, waterfalls of a module's reads)
    reads = re.compile(r"^https?://[^/]+/api/users/me")
    page.route(reads, slowly)
    dialog.get_by_role("button", name="Log in").click()
    expect(dialog).to_have_count(0)
    # (the reads made again, slowly: the page says it is busy, greyed, until they are in)
    main = page.locator("main")
    expect(main).to_have_attribute("aria-busy", "true")
    expect(main).to_have_class(re.compile(r"\bopacity-50\b"))
    expect(main).not_to_have_attribute("aria-busy", "true", timeout=10_000)
    expect(main).not_to_have_class(re.compile(r"\bopacity-50\b"))
    page.unroute(reads)
    expand_nav(page)
    expect(page.get_by_role("button", name=re.compile(r"^Log out"))).to_be_visible()
    assert errors == []
    reported = [text for text in console_messages if SOLID_ERROR.search(text)]
    assert reported == [], reported


def test_a_link_followed_while_the_next_page_is_read_slowly(
    page: Page, data, dev_url: str, errors: list[str], console_messages: list[str]
):
    """A chip on an item's page followed to another item's page (the same route, so the page on show is kept while the
    next one is read: no spinner) while that item is read slower than Solid's 200 ms for a held write: the page before
    stays on show, its `main` greyed and `aria-busy` (`usePagePending`, from the address being gone to), so the wait is
    shown and the development build reports no `[SILENT_HOLD]` (as it did, now and then, for a chip followed under
    load: `router.location`, `query:item`)"""
    import time

    # (the person's page once from the server first: the development server makes the code of a page the first time
    # it is asked for, and that would be another wait, `test_a_derived_document_is_made_someones_own`)
    page.goto(f"{dev_url}/Person/{data.marie}")
    hydrated(page)
    expect(page.get_by_role("heading", level=1, name="Marie of Burgundy")).to_be_visible()
    page.goto(f"{dev_url}/Statement/{data.statement}")
    hydrated(page)
    expect(page.get_by_role("heading", level=1, name="Court at Ghent")).to_be_visible()

    def slowly(route):
        time.sleep(0.6)
        route.continue_()

    # (the item the next page reads: its other reads, of what refers to it and so on, follow it at their own pace)
    reads = re.compile(rf"^https?://[^/]+/api/Person/{data.marie}(\?|$)")
    page.route(reads, slowly)
    page.locator(f'main a[href="/Person/{data.marie}"]').first.click()
    main = page.locator("main")
    expect(main).to_have_attribute("aria-busy", "true")
    expect(main).to_have_class(re.compile(r"\bopacity-50\b"))
    # (the page before, meanwhile)
    expect(page.get_by_role("heading", level=1, name="Court at Ghent")).to_be_visible()
    expect(page.get_by_role("heading", level=1, name="Marie of Burgundy")).to_be_visible(timeout=10_000)
    expect(main).not_to_have_attribute("aria-busy", "true")
    expect(main).not_to_have_class(re.compile(r"\bopacity-50\b"))
    page.unroute(reads)
    assert errors == []
    reported = [text for text in console_messages if SOLID_ERROR.search(text)]
    assert reported == [], reported

def test_the_quick_search_popup(page: Page, data, dev_url: str, errors: list[str]):
    """Opening an item in the popup, without an error of the development build"""
    page.goto(f"{dev_url}/Statement")
    hydrated(page)
    page.keyboard.press("/")
    popup = page.get_by_test_id("quick-search")
    popup.get_by_role("searchbox").fill("Maximilian")
    expect(
        popup.get_by_test_id("quick-search-results").get_by_role("link").first
    ).to_be_visible()
    page.keyboard.press("Enter")
    expect(popup.get_by_test_id("quick-search-back")).to_be_visible()
    page.wait_for_timeout(500)
    expect(popup).not_to_contain_text(SOLID_ERROR)
    assert errors == []


def test_the_tasks_of_review(page: Page, types, dev_url: str, errors: list[str]):
    """An unreconciled mention reconciled in its dialog, an identification confirmed, the form of both, and the pages
    of tasks, without an error of the development build"""
    from conftest import PASSWORD, TOOLCHAIN, USERNAME, forget

    forget("Hearing", "Testimony", "Unreconciled", "Witness", "IdentificationByToolchain", "PGReconcileModel")
    api = types.admin()
    john = api.ok("POST", "/api/Witness", {"label": "Dev witness"})["id"]

    def hearing(label: str, **testimony) -> str:
        made = api.ok(
            "POST",
            f"/api/Hearing?toolchain={TOOLCHAIN}",
            {
                "label": label,
                "testimonies": [
                    {
                        "type": "Testimony",
                        "label": f"{label}: testimony",
                        "givenBy": [],
                        "names": [],
                        **testimony,
                    }
                ],
            },
        )
        return made["id"]

    def mention(label: str) -> dict:
        return {"type": "Unreconciled", "unreconciledType": "Witness", "label": label}

    # (one that keeps the text of the source, with two alternatives: its dialog shows the text and "Confirm as this
    # one" on each)
    jack = api.ok("POST", "/api/Witness", {"label": "Another witness"})["id"]
    suggestion = {
        "type": "IdentificationByToolchainFromText",
        "text": "Dev Smyth",
        "target": [
            {
                "type": "WeightedAlternative",
                "alternatives": [
                    {"type": "Witness", "id": john, "edgeProperties": {"percent": 60}},
                    {"type": "Witness", "id": jack, "edgeProperties": {"percent": 40}},
                ],
            }
        ],
    }
    first = hearing("Dev hearing", givenBy=[mention("Dev mention")], names=[suggestion])
    hearing("Dev hearing two", givenBy=[mention("dev mention")], names=[suggestion])
    # (a witness of the mention's name: suggested in its dialog, once the worker has its vectors, `pangloss_reconcile`)
    namesake = api.ok("POST", "/api/Witness", {"label": "Dev mention"})["id"]
    mentioned = api.ok("GET", f"/api/Hearing/{first}")["testimonies"][0]["givenBy"][0]["id"]
    until_candidates(api, mentioned, lambda candidates: any(each["id"] == namesake for each in candidates))
    # (and a fit of the decisions in use, which says "none of these" of every list: the line over the suggestions)
    fit_in_use(mentioned)
    response = page.request.post(
        f"{dev_url}/api/users/session",
        form={"username": USERNAME, "password": PASSWORD},
    )
    assert response.ok, response.text()

    # the item's page: the chip, the review flag that counts the tasks, and the panel that lists the mention
    page.goto(f"{dev_url}/Hearing/{first}")
    hydrated(page)
    expect(page.get_by_test_id("unreconciled")).to_be_visible()
    page.get_by_test_id("review-button").click()
    expect(page.get_by_test_id("review-outstanding-mention")).to_have_count(1)
    page.get_by_test_id("review-outstanding-mention").click()
    expect(page.locator("main")).not_to_contain_text(SOLID_ERROR)
    assert errors == []
    page.keyboard.press("Escape")

    # the form: the mention's dialog, then the button that confirms
    page.get_by_role("link", name=re.compile("^Edit")).click()
    page.wait_for_url(re.compile(r"/edit$"))
    page.get_by_test_id("unreconciled-editor").get_by_test_id("reconcile-button").click()
    dialog = page.get_by_role("dialog", name="Reconcile")
    expect(dialog.get_by_test_id("reconcile-similar-row")).to_have_count(1)
    expect(dialog.get_by_test_id("reconcile-candidate").first).to_have_attribute("data-id", namesake)
    expect(dialog.get_by_test_id("reconcile-probably-new")).to_be_visible()
    expect(page.locator("main")).not_to_contain_text(SOLID_ERROR)
    assert errors == []
    forget("PGReconcileModel")
    dialog.get_by_label("Find Witness, or + to make one").fill("Dev")
    page.get_by_role("option", name="Dev witness").click()
    expect(dialog.get_by_test_id("reconcile-chosen")).to_be_visible()
    expect(page.locator("main")).not_to_contain_text(SOLID_ERROR)
    assert errors == []
    dialog.get_by_role("button", name="Cancel").click()
    page.get_by_test_id("confirm-button").click()
    dialog = page.get_by_role("dialog", name="Confirm an identification")
    expect(dialog.get_by_test_id("confirm-similar-row")).to_have_count(1)
    expect(dialog.get_by_test_id("confirm-alternative")).to_have_count(2)
    expect(dialog.get_by_test_id("source-text").first).to_have_text("“Dev Smyth”")
    expect(page.locator("main")).not_to_contain_text(SOLID_ERROR)
    assert errors == []
    dialog.get_by_role("button", name="Cancel").click()

    # the mention's editor, a new one added, and the button
    expect(page.get_by_test_id("unreconciled-editor")).to_have_count(1)
    expect(page.get_by_test_id("confirm-button")).to_be_visible()
    page.get_by_role("button", name="Add Unreconciled").first.click()
    expect(page.get_by_test_id("unreconciled-editor")).to_have_count(2)
    expect(page.locator("main")).not_to_contain_text(SOLID_ERROR)
    assert errors == []

    # the pages of tasks, from tab to tab
    page.goto(f"{dev_url}/review")
    hydrated(page)
    # (the kinds of task are links in the console)
    tabs = page.get_by_role("banner", name="Console")
    expect(tabs.get_by_test_id("review-count-reconciliations")).to_have_text("2")
    tabs.get_by_role("link", name="Reconciliations").click()
    rows = page.get_by_test_id("reconciliations-row")
    expect(rows).to_have_count(2)
    rows.first.get_by_test_id("reconciliations-choose").click()
    dialog = page.get_by_role("dialog", name="Reconcile")
    expect(dialog.get_by_test_id("reconcile-panel")).to_be_visible()
    expect(page.locator("main")).not_to_contain_text(SOLID_ERROR)
    assert errors == []
    dialog.get_by_role("button", name="Cancel").click()
    tabs.get_by_role("link", name="Identifications").click()
    expect(page.get_by_test_id("identifications-row")).to_have_count(2)
    expect(page.get_by_test_id("identifications-row").get_by_test_id("source-text")).to_have_count(2)
    pick(page.get_by_role("combobox", name="Tasks of"), "me")
    expect(page.get_by_test_id("identifications-row")).to_have_count(0)
    expect(page.locator("main")).not_to_contain_text(SOLID_ERROR)
    assert errors == []


def test_citing_a_part_of_another_document(page: Page, data, dev_url: str, errors: list[str]):
    """A citation chosen in the form (the search, the parts of the document found), saved and shown; what is cited
    changed, with the question on saving; and the notice of who cites it, without an error of the development build"""
    from conftest import PASSWORD, USERNAME, forget

    forget("Gloss", "Deed", "Provision", "PGCitation")
    deed = data.api.ok(
        "POST",
        "/api/Deed?detail=true",
        {
            "label": "Deed of Bruges",
            "provisions": [
                {"type": "Provision", "label": "The bridge is granted", "wording": "We grant the bridge"},
                {"type": "Denied", "contents": [{"type": "Provision", "label": "A toll is owed", "wording": "No toll"}]},
            ],
        },
    )
    granted = deed["provisions"][0]["id"]
    response = page.request.post(f"{dev_url}/api/users/session", form={"username": USERNAME, "password": PASSWORD})
    assert response.ok, response.text()

    page.goto(f"{dev_url}/Gloss/new")
    hydrated(page)
    page.get_by_role("textbox", name="Label").fill("Gloss on Bruges")
    page.get_by_role("button", name=re.compile("^Add")).first.click()
    picker = page.locator("[data-citation-picker]")
    picker.get_by_role("combobox").or_(picker.get_by_role("searchbox")).or_(picker.get_by_role("textbox")).first.fill(
        "Deed of Bruges"
    )
    picker.get_by_text("Deed of Bruges").first.click()
    picker.get_by_role("button", name="Cite “The bridge is granted”").click()
    expect(page.locator(f"[data-citation='{granted}']")).to_be_visible()
    page.get_by_role("button", name="Save", exact=True).click()
    expect(page).to_have_url(re.compile(r"/Gloss/[0-9a-f-]{36}$"))
    expect(page.locator("main").locator(f"[data-citation='{granted}']")).to_contain_text("The bridge is granted")

    # What is cited, changed: asked about on saving, and marked
    page.goto(f"{dev_url}/Deed/{deed['id']}/edit")
    hydrated(page)
    expect(page.locator("[data-cited-by]")).to_contain_text("Gloss on Bruges")
    page.get_by_role("textbox", name="Wording").first.fill("We grant the bridge and its toll")
    page.get_by_role("button", name="Save", exact=True).click()
    page.locator("[data-cited-dialog]").get_by_role("button", name="Save anyway").click()
    expect(page).to_have_url(re.compile(rf"/Deed/{deed['id']}$"))
    expect(page.locator("[data-cited-by]")).to_contain_text("changed since cited")
    page.reload()
    expect(page.locator("[data-cited-by]")).to_contain_text("changed since cited")
    expect(page.locator("main")).not_to_contain_text(SOLID_ERROR)
    assert errors == []


def test_a_derived_document_is_made_someones_own(
    page: Page, types, dev_url: str, errors: list[str]
):
    """The pages of `pangloss_derived` for derived documents: why one is there, what is derived from a source, a
    cited derivation, the search's filter, and the form that makes one a document of someone's own"""
    from conftest import PASSWORD, USERNAME
    from test_derived_documents import fellows as made_fellows

    fellows = made_fellows.__wrapped__(types)
    response = page.request.post(
        f"{dev_url}/api/users/session",
        form={"username": USERNAME, "password": PASSWORD},
    )
    assert response.ok, response.text()
    remark = fellows.api.ok(
        "POST",
        "/api/Remark",
        {"label": "A remark", "cites": [{"type": "DerivedFellowship", "id": fellows.derived}]},
    )["id"]

    # (once from the server first: the development server makes the code of a page the first time it is asked for,
    # and a link followed meanwhile is a wait with nothing shown, which Solid reports, `SILENT_HOLD`)
    page.goto(f"{dev_url}/DerivedFellowship/{fellows.derived}")
    hydrated(page)
    expect(page.get_by_test_id("derived-why")).to_be_visible()
    page.goto(f"{dev_url}/Apprenticeship/{fellows.of_anna}")
    hydrated(page)
    section = page.get_by_test_id("derived-from-this")
    expect(section).to_contain_text("Derived from this (1)", ignore_case=True)
    # (by a link: the derived document's page rendered in the browser)
    section.get_by_role("link", name=re.compile("Fellow apprentices")).click()
    why = page.get_by_test_id("derived-why")
    expect(why).to_contain_text("Made by the rule fellow_apprentices")
    expect(page.locator("main")).not_to_contain_text(SOLID_ERROR)

    page.goto(f"{dev_url}/Remark/{remark}")
    hydrated(page)
    basis = page.locator(f"main [data-cited-basis='{fellows.derived}']")
    expect(basis.locator("[data-citation]")).to_have_count(2)
    page.get_by_role("link", name=re.compile("^Edit")).click()
    page.wait_for_url(re.compile(r"/edit$"))
    expect(page.locator(f"main form [data-cited-basis='{fellows.derived}']")).to_be_visible()
    expect(page.locator("main")).not_to_contain_text(SOLID_ERROR)

    page.goto(f"{dev_url}/AbstractFellowship")
    hydrated(page)
    page.get_by_role("button", name="Search by fields").click()
    add_filter(page, "Derived")
    expect(page.locator("main ul[style] > li")).to_have_count(1)
    pick(page.get_by_role("combobox", name="Derived", exact=True), label="No")
    expect(page.locator("main ul[style] > li")).to_have_count(0)

    page.goto(f"{dev_url}/DerivedFellowship/{fellows.derived}")
    hydrated(page)
    page.get_by_test_id("derived-convert").click()
    page.wait_for_url(re.compile(r"/derived/convert/"))
    expect(page.get_by_test_id("convert-note")).to_be_visible()
    expect(page.locator("main form [data-citation]")).to_have_count(2)
    page.get_by_role("textbox", name="Note").fill("Mine now")
    page.get_by_role("button", name="Save", exact=True).click()
    page.wait_for_url(re.compile(f"/Fellowship/{fellows.derived}$"))
    expect(page.get_by_test_id("derived-why")).to_contain_text("it is now this document's own")
    expect(page.locator("main")).not_to_contain_text(SOLID_ERROR)
    assert errors == []


def test_descriptions_their_dialog_card_and_a_candidates_page(page: Page, data, dev_url: str, errors: list[str]):
    """The pages of `pangloss_criteria`: a description written in its dialog in a new sighting's form (the search
    form of a person, what it finds), a second place that is the same one (its card, its pencil), the card on the
    saved sighting's page (which follows the worker), "This is…", and the mark on a candidate's page"""
    from conftest import PASSWORD, USERNAME, forget

    forget("Sighting", "MatchesCriteria")
    response = page.request.post(f"{dev_url}/api/users/session", form={"username": USERNAME, "password": PASSWORD})
    assert response.ok, response.text()
    # (the candidate's page once from the server first, before there is a description, so that its code is made before
    # a link to it is followed: see `test_a_derived_document_is_made_someones_own`. Rendered by the development server
    # with the description, it reports three waits in a row in what refers to the person (`SSR_BOUNDARY_WATERFALL` in
    # `IncomingRelations`, 2026-11-20; whether the built server makes them too is not known): so it is reached by a
    # link, and rendered in the browser)
    page.goto(f"{dev_url}/Person/{data.marie}")
    hydrated(page)

    page.goto(f"{dev_url}/Sighting/new")
    hydrated(page)
    page.get_by_role("textbox", name="Label").fill("Seen in the dev build")
    page.get_by_role("textbox", name="Place").fill("Ghent")
    page.get_by_role("button", name="Add Matches criteria").first.click()
    dialog = page.get_by_test_id("criteria-dialog")
    dialog.get_by_label("What the source says").fill("N. N., an advisor")
    add_filter(dialog, "has role")
    dialog.get_by_role("combobox", name=re.compile("^Find Role")).fill("advisor")
    page.get_by_role("option", name=re.compile("Marie's advisor")).click()
    expect(dialog.get_by_test_id("criteria-result").get_by_test_id("criteria-count")).to_have_text("1 candidate found")
    # (the other field: a person or a group, chosen first)
    dialog.get_by_role("button", name="Done").click()
    page.get_by_role("button", name="Add Matches criteria").nth(1).click()
    dialog.locator("button[data-choice]", has_text="Group").click()
    dialog.get_by_role("button", name="Back").click()
    dialog.get_by_role("button", name="Cancel").click()
    expect(page.get_by_test_id("criteria-editor")).to_have_count(1)
    # (the one seen again, the same one as the first: chosen in the menu at the top of its dialog; its card, its own
    # wording, and the pencil, which opens the first's criteria)
    page.get_by_role("button", name="Add Matches criteria").nth(2).click()
    menu = dialog.get_by_test_id("criteria-same-one").get_by_role("combobox", name="The same one as")
    menu.click()
    page.locator(f"[id='{menu.get_attribute('aria-controls')}']").get_by_role("option").first.click()
    bare = page.get_by_test_id("criteria-editor").filter(has=page.get_by_test_id("criteria-same-one-mark"))
    expect(bare.get_by_test_id("criteria-summary")).to_contain_text("Marie's advisor")
    bare.get_by_label("Wording", exact=True).fill("him again")
    bare.get_by_role("button", name="Edit the criteria").click()
    expect(dialog.get_by_test_id("criteria-result").get_by_test_id("criteria-count")).to_have_text("1 candidate found")
    dialog.get_by_role("button", name="Cancel").click()
    expect(page.get_by_test_id("criteria-editor")).to_have_count(2)
    expect(page.locator("main")).not_to_contain_text(SOLID_ERROR)
    page.get_by_role("banner", name="Console").get_by_role("button", name="Save", exact=True).click()
    page.wait_for_url(re.compile(r"/Sighting/[0-9a-f-]{36}$"))

    # (the card, which shows the candidates when the worker has found them; and "This is…". The second place's card
    # says it is the same one)
    expect(page.get_by_test_id("criteria-card").get_by_test_id("criteria-same-one-mark")).to_have_count(1)
    card = page.get_by_test_id("criteria-card").first
    expect(card.get_by_test_id("criteria-candidates").get_by_role("link")).to_have_text(
        [re.compile("Marie of Burgundy")], timeout=20_000
    )
    card.get_by_test_id("criteria-this-is").click()
    chooser = page.get_by_test_id("criteria-resolve-dialog")
    chooser.get_by_role("button", name="This is the one").click()
    expect(chooser.get_by_test_id("criteria-resolve-confirm")).to_be_visible()
    chooser.get_by_role("button", name="Back").click()
    chooser.get_by_role("button", name="Cancel").click()
    expect(chooser).to_have_count(0)
    expect(page.locator("main")).not_to_contain_text(SOLID_ERROR)

    # (a candidate's page, by a link: the sighting marked)
    card.get_by_test_id("criteria-candidates").get_by_role("link", name=re.compile("Marie of Burgundy")).click()
    page.wait_for_url(re.compile(f"/Person/{data.marie}$"))
    expect(page.get_by_test_id("criteria-candidate-mark")).to_have_text(
        ["identified as candidate", "identified as candidate"]
    )
    expect(page.get_by_test_id("criteria-as-candidate").get_by_test_id("criteria-summary")).to_contain_text(
        "Marie's advisor"
    )
    expect(page.get_by_test_id("criteria-same-one-as-another")).to_have_count(1)
    expect(page.locator("main")).not_to_contain_text(SOLID_ERROR)
    assert errors == []


def test_a_description_out_of_date_its_card_the_page_of_them_and_its_dialog(
    page: Page, data, dev_url: str, errors: list[str]
):
    """A description out of date (made so in the database, as a migration would leave it): its card, the page of
    those out of date reached from /admin, the link to its form, and its dialog with the notice"""
    from conftest import PASSWORD, USERNAME, forget
    from test_criteria import evaluated, out_of_date, sighting

    forget("Sighting", "MatchesCriteria")
    id, description = sighting(
        data.api, "Out of date in the dev build", {"type": "Person", "where": {"has_role": {"is": data.advisor_role}}}
    )
    evaluated(data.api, id)
    out_of_date(description)
    response = page.request.post(f"{dev_url}/api/users/session", form={"username": USERNAME, "password": PASSWORD})
    assert response.ok, response.text()

    page.goto(f"{dev_url}/Sighting/{id}")
    hydrated(page)
    expect(page.get_by_test_id("criteria-card").get_by_test_id("criteria-broken")).to_contain_text("Out of date since migration")
    page.goto(f"{dev_url}/admin")
    hydrated(page)
    page.get_by_test_id("admin-criteria-broken").get_by_role("link", name="List them").click()
    page.wait_for_url(re.compile(r"/criteria/broken$"))
    expect(page.get_by_test_id("criteria-broken-row")).to_have_count(1)
    page.get_by_test_id("criteria-broken-open").click()
    page.wait_for_url(re.compile(rf"/Sighting/{id}/edit\?show="))
    hydrated(page)
    page.get_by_test_id("criteria-editor").get_by_role("button", name="Edit the criteria").click()
    expect(page.get_by_test_id("criteria-broken-notice")).to_be_visible()
    page.get_by_test_id("criteria-dialog").get_by_role("button", name="Cancel").click()
    expect(page.locator("main")).not_to_contain_text(SOLID_ERROR)
    assert errors == []


def test_a_shared_description_its_page_and_using_it_in_the_dialog(page: Page, data, dev_url: str, errors: list[str]):
    """A shared description (`Description`): its page (what it is, its candidates, its mentions), its form, and Start
    from in a mention's dialog, Use"""
    from conftest import PASSWORD, USERNAME, forget
    from test_criteria import citing_sighting, shared_description

    forget("Sighting", "MatchesCriteria", "Description")
    court = shared_description(data.api, "Someone of the court", {"type": "Person", "where": {"has_role": {"is": data.advisor_role}}})
    citing_sighting(data.api, "Cites it in the dev build", court)
    response = page.request.post(f"{dev_url}/api/users/session", form={"username": USERNAME, "password": PASSWORD})
    assert response.ok, response.text()

    page.goto(f"{dev_url}/Description/{court}")
    hydrated(page)
    expect(page.get_by_test_id("description-used-by")).to_contain_text("A description used by 1 mention.")
    expect(page.get_by_test_id("description-mention")).to_have_count(1)
    page.goto(f"{dev_url}/Description/{court}/edit")
    hydrated(page)
    expect(page.get_by_test_id("description-criteria")).to_be_visible()
    page.goto(f"{dev_url}/Sighting/new")
    hydrated(page)
    page.get_by_role("button", name="Add Matches criteria").first.click()
    dialog = page.get_by_test_id("criteria-dialog")
    dialog.get_by_test_id("criteria-start-from-row").filter(has_text="Someone of the court").get_by_role("button", name="Use").click()
    expect(dialog.get_by_test_id("criteria-shared-head")).to_be_visible()
    dialog.get_by_role("button", name="Done").click()
    expect(page.get_by_test_id("criteria-editor").get_by_test_id("criteria-shared")).to_contain_text("Someone of the court")
    expect(page.locator("main")).not_to_contain_text(SOLID_ERROR)
    assert errors == []
