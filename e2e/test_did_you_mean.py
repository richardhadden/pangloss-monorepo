"""The "Did you mean…?" of the form of a new entity (the interface module of `pangloss_names`, a `newItemFields` row): as
the label is typed, the entities of the class already there by a name like it. On the new entity's page each is a link
to its page; in the dialog of a relation's field, "Use this one" takes it in the place of the one being made. The e2e
project's profile `who` weighs the name; the worker of the vectors keeps the names current, so the test waits for the
route to find the person first."""

import re
import time
from urllib.parse import quote

from helpers import hydrated
from playwright.sync_api import Page, expect


def until_found(api, text: str, type_: str, id_: str, seconds: float = 60) -> None:
    """`GET /api/names/search` asked until it finds `id_` by the name `text` (the vectors are worked out after a write)"""
    deadline = time.monotonic() + seconds
    while True:
        answer = api.ok("GET", f"/api/names/search?text={quote(text)}&type={type_}&k=5")
        if answer["status"] == "ok" and id_ in [each["id"] for each in answer["results"]]:
            return
        assert time.monotonic() < deadline, f"{id_} was not found by the name {text!r}: {answer}"
        time.sleep(0.3)


def test_a_new_person_s_form_lists_those_there_by_a_like_name_and_the_dialog_uses_one(logged_in: Page, data):
    page = logged_in
    until_found(data.api, "Maximillian", "Person", data.maximilian)

    # On the page of a new person: a link to the one there already
    page.goto("/Person/new")
    hydrated(page)
    page.get_by_role("textbox", name="Label").fill("Maximillian")
    listed = page.get_by_test_id("did-you-mean")
    expect(listed.get_by_role("link", name=re.compile("Maximilian"))).to_have_attribute(
        "href", f"/Person/{data.maximilian}"
    )
    expect(listed.get_by_role("button", name="Use this one")).to_have_count(0)

    # In the dialog of a statement's field: Use this one puts him in the field, and the dialog closes
    page.goto("/Statement/new")
    hydrated(page)
    page.get_by_label("Label", exact=True).fill("Statement about Maximilian")
    page.get_by_label("Text", exact=True).fill("Maximilian wrote")
    page.get_by_role("button", name="Make a new one").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_role("textbox", name="Label").fill("Maximillian")
    chosen = dialog.get_by_test_id("did-you-mean")
    expect(chosen.get_by_role("link")).to_have_count(0)
    chosen.get_by_role("button", name="Use Maximilian instead of making a new one").click()
    expect(page.get_by_role("dialog")).to_have_count(0)
    # (in the form the chip is not a link: it is the one there already, as the saved statement's link shows)
    expect(page.locator("main").get_by_text("Maximilian", exact=True)).to_be_visible()
    page.get_by_role("button", name="Save").click()
    expect(page.get_by_role("heading", name="Statement about Maximilian")).to_be_visible()
    expect(page.locator("main").get_by_role("link", name=re.compile("Maximilian"))).to_have_attribute(
        "href", f"/Person/{data.maximilian}"
    )
