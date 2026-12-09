"""Making an item and changing one, through the form"""

import re

from conftest import OTHER_PASSWORD, OTHER_USERNAME
from helpers import hydrated, sent
from playwright.sync_api import Page, Request, expect


def test_an_item_page_has_an_edit_button_only_when_logged_in(page: Page, data):
    page.goto(f"/Statement/{data.statement}")
    expect(page.get_by_role("heading", name="Court at Ghent")).to_be_visible()
    expect(page.get_by_role("link", name="Edit")).to_have_count(0)
    expect(page.get_by_role("button", name="Delete")).to_have_count(0)


def test_editing_an_item_saves_a_change(logged_in: Page, data):
    page = logged_in
    page.goto(f"/Statement/{data.statement}")
    hydrated(page)
    page.get_by_role("link", name="Edit").click()
    page.wait_for_url(f"**/Statement/{data.statement}/edit")
    label = page.get_by_label("Label", exact=True)
    expect(label).to_have_value("Court at Ghent")
    label.fill("Court at Bruges")
    page.get_by_label("Text", exact=True).fill("Marie held court at Bruges")
    page.get_by_role("button", name="Save").click()
    page.wait_for_url(f"**/Statement/{data.statement}")
    expect(page.get_by_text("Marie held court at Bruges")).to_be_visible()
    expect(page.get_by_text("Court at Bruges").first).to_be_visible()
    # (a toast says it was saved, on the page of the item)
    expect(page.get_by_role("status", name="Notifications")).to_contain_text("Statement “Court at Bruges” saved")


def test_a_new_item_is_made_with_an_entity_found_by_search(logged_in: Page, data):
    page = logged_in
    page.goto("/Statement")
    hydrated(page)
    page.get_by_role("link", name="New Statement").click()
    page.wait_for_url("**/Statement/new")
    page.get_by_label("Label", exact=True).fill("A new statement")
    page.get_by_label("Text", exact=True).fill("Something happened")
    page.get_by_label("Find Person…").fill("Marie")
    page.get_by_role("option", name="Marie of Burgundy").click()
    page.get_by_role("button", name="Save").click()
    expect(page.get_by_role("heading", name="A new statement")).to_be_visible()
    expect(page.get_by_role("link", name="Marie of Burgundy")).to_be_visible()


def test_a_document_that_cannot_be_made_on_its_own_has_no_new_button_or_page(logged_in: Page, types):
    page = logged_in
    # (`ReportSection` has `create_directly=False`: it is only ever part of a `Report`)
    page.goto("/ReportSection")
    hydrated(page)
    expect(page.get_by_role("banner", name="Console")).to_contain_text("Report")
    expect(page.get_by_role("link", name=re.compile("^New "))).to_have_count(0)
    page.goto("/ReportSection/new")
    expect(page.get_by_test_id("cannot-create")).to_contain_text("cannot be made on its own")
    expect(page.get_by_role("button", name="Save")).to_have_count(0)
    # (a report can)
    page.goto("/Report")
    hydrated(page)
    expect(page.get_by_role("link", name=re.compile("^New "))).to_be_visible()


def test_an_entity_field_offers_the_most_used_then_puts_those_picked_lately_first(
    logged_in: Page, data
):
    page = logged_in
    page.goto("/Statement/new")
    hydrated(page)
    options = page.get_by_role("option")
    page.get_by_label("Find Person…").focus()
    # (Marie has a role and a statement about her, Maximilian a role, Charles nothing)
    expect(options).to_have_text(
        [re.compile("Marie of Burgundy"), re.compile("Maximilian"), re.compile("Charles the Bold")]
    )
    page.get_by_label("Find Person…").fill("Charl")
    page.get_by_role("option", name="Charles the Bold").click()
    page.goto("/Statement/new")
    hydrated(page)
    page.get_by_label("Find Person…").focus()
    expect(options).to_have_text(
        [re.compile("Charles the Bold"), re.compile("Marie of Burgundy"), re.compile("Maximilian")]
    )
    expect(options.first.get_by_title("Used recently")).to_be_visible()
    # (typing leaves out what was picked lately, if it does not match)
    page.get_by_label("Find Person…").fill("Mari")
    expect(options).to_have_text([re.compile("Marie of Burgundy")])


def test_an_entity_picked_lately_that_is_no_longer_in_the_database_is_not_offered(logged_in: Page, data):
    page = logged_in
    page.goto("/Statement/new")
    hydrated(page)
    # (picked in a database that has since been made again: the browser keeps it)
    page.evaluate(
        """localStorage.setItem("pangloss.recent-entities", JSON.stringify([
            {id: "01a18ca9-70fa-76ff-a124-a0dedc18048b", type: "Person", label: "Gone for good"}]))"""
    )
    page.goto("/Statement/new")
    hydrated(page)
    options = page.get_by_role("option")
    page.get_by_label("Find Person…").focus()
    expect(options).to_have_text(
        [re.compile("Marie of Burgundy"), re.compile("Maximilian"), re.compile("Charles the Bold")]
    )
    expect(page.get_by_role("option", name="Gone for good")).to_have_count(0)
    # (and it is forgotten)
    page.wait_for_function("localStorage.getItem('pangloss.recent-entities') === '[]'")


def test_an_incomplete_form_is_not_sent_and_says_what_is_wrong_at_its_fields(logged_in: Page, data):
    page = logged_in
    page.goto("/Statement/new")
    hydrated(page)
    sent = []

    def record(request: Request) -> None:
        if request.method == "POST" and "/api/Statement" in request.url:
            sent.append(request.url)

    page.on("request", record)
    page.get_by_label("Label", exact=True).fill("Incomplete")
    page.get_by_role("button", name="Save").click()
    # (found in the browser: the names of the fields go red and say why, and a red toast says it was not saved)
    expect(page.get_by_role("status")).to_contain_text("Not saved: 2 problems, marked in red")
    text = page.locator("dt", has_text="Text")
    expect(text).to_have_class(re.compile(r"\btext-red-700\b"))
    expect(text).to_contain_text("Required")
    expect(page.locator("dt", has_text="About")).to_contain_text("Required")
    expect(page.get_by_label("Label", exact=True)).to_have_value("Incomplete")
    assert sent == []
    # (a field filled in is no longer marked)
    page.get_by_label("Text", exact=True).fill("Something")
    expect(text).not_to_have_class(re.compile(r"\btext-red-700\b"))


def test_cancel_goes_back_without_saving(logged_in: Page, data):
    page = logged_in
    page.goto(f"/Statement/{data.statement}/edit")
    hydrated(page)
    page.get_by_label("Label", exact=True).fill("Changed")
    page.get_by_role("button", name="Cancel").click()
    # (with a change in the form and no one else in it, it asks first: here the changes are discarded)
    dialog = page.get_by_role("dialog", name="Leave without saving?")
    expect(dialog).to_contain_text("they are kept for 30 minutes")
    dialog.get_by_role("button", name="Discard changes").click()
    page.wait_for_url(f"**/Statement/{data.statement}")
    expect(page.get_by_role("heading", name="Court at Ghent")).to_be_visible()
    # the form opened again is of the item as it is saved, and says nothing of changes left
    page.goto(f"/Statement/{data.statement}/edit")
    hydrated(page)
    expect(page.get_by_label("Label", exact=True)).to_have_value("Court at Ghent")
    expect(page.get_by_role("button", name="Save", exact=True)).to_be_disabled()
    expect(page.get_by_test_id("kept-draft")).to_have_count(0)


def test_changes_left_in_a_form_are_found_by_whoever_opens_it_next_and_can_be_discarded(
    logged_in: Page, data
):
    """The room of an item keeps a draft that was left with changes (implementation_docs/live-editing-plan.md, step 2.7)"""
    page = logged_in
    page.goto(f"/Statement/{data.statement}/edit")
    hydrated(page)
    label = page.get_by_label("Label", exact=True)
    label.fill("Court at Lille")
    page.get_by_role("button", name="Cancel").click()
    dialog = page.get_by_role("dialog", name="Leave without saving?")
    # (Stay: the form is as it was)
    dialog.get_by_role("button", name="Stay").click()
    expect(dialog).to_have_count(0)
    expect(label).to_have_value("Court at Lille")
    # left in the form: nothing is saved
    page.get_by_role("button", name="Cancel").click()
    dialog.get_by_role("button", name="Leave them here").click()
    page.wait_for_url(f"**/Statement/{data.statement}")
    expect(page.get_by_role("heading", name="Court at Ghent")).to_be_visible()
    assert data.api.ok("GET", f"/api/Statement/{data.statement}")["label"] == "Court at Ghent"
    # whoever opens the form next finds them, and is told whose they were
    page.goto(f"/Statement/{data.statement}/edit")
    hydrated(page)
    notice = page.get_by_test_id("kept-draft")
    expect(notice).to_contain_text("changes that were not saved, made by e2e and left here")
    expect(label).to_have_value("Court at Lille")
    save = page.get_by_role("button", name="Save", exact=True)
    expect(save).to_be_enabled()
    # the notice can be closed, and the changes gone on from: left again, they are found again
    notice.get_by_role("button", name="Close this notice").click()
    expect(notice).to_have_count(0)
    page.get_by_label("Text", exact=True).fill("Marie held court at Lille")
    page.get_by_role("button", name="Cancel").click()
    dialog.get_by_role("button", name="Leave them here").click()
    page.wait_for_url(f"**/Statement/{data.statement}")
    page.goto(f"/Statement/{data.statement}/edit")
    hydrated(page)
    expect(notice).to_be_visible()
    expect(page.get_by_label("Text", exact=True)).to_have_value("Marie held court at Lille")
    # discarded: the form is of the item as it is saved, with nothing to save
    notice.get_by_role("button", name="Discard changes").click()
    expect(page.get_by_role("status").filter(has_text="Changes discarded")).to_be_visible()
    expect(notice).to_have_count(0)
    expect(label).to_have_value("Court at Ghent")
    expect(page.get_by_label("Text", exact=True)).not_to_have_value("Marie held court at Lille")
    expect(save).to_be_disabled()
    # and the page is left without being asked
    page.get_by_role("button", name="Cancel").click()
    page.wait_for_url(f"**/Statement/{data.statement}")


def test_leaving_a_form_someone_else_is_in_asks_nothing_and_discards_nothing(
    logged_in: Page, data, browser, base_url
):
    page = logged_in
    theirs = browser.new_context(base_url=base_url)
    try:
        other = theirs.new_page()
        response = other.request.post(
            "/api/users/session", form={"username": OTHER_USERNAME, "password": OTHER_PASSWORD}
        )
        assert response.ok, response.text()
        page.goto(f"/Statement/{data.statement}/edit")
        hydrated(page)
        other.goto(f"/Statement/{data.statement}/edit")
        hydrated(other)
        page.get_by_label("Label", exact=True).fill("Court at Lille")
        expect(other.get_by_label("Label", exact=True)).to_have_value("Court at Lille")
        # the one who made the change leaves: not asked, as the changes stay with the other
        page.get_by_role("button", name="Cancel").click()
        page.wait_for_url(f"**/Statement/{data.statement}")
        expect(page.get_by_role("heading", name="Court at Ghent")).to_be_visible()
        expect(other.get_by_label("Label", exact=True)).to_have_value("Court at Lille")
        expect(other.get_by_role("button", name="Save", exact=True)).to_be_enabled()
        # the other is the last one out, and is asked, though the changes were not theirs
        other.get_by_role("button", name="Cancel").click()
        other.get_by_role("dialog", name="Leave without saving?").get_by_role(
            "button", name="Leave them here"
        ).click()
        other.wait_for_url(f"**/Statement/{data.statement}")
        # the first one back is told whose the changes were
        page.goto(f"/Statement/{data.statement}/edit")
        hydrated(page)
        notice = page.get_by_test_id("kept-draft")
        expect(notice).to_contain_text("made by e2e and left here")
        discard = notice.get_by_role("button", name="Discard changes")
        expect(discard).to_be_visible()
        # the next one in is not; and while they are there, nothing can be discarded
        other.goto(f"/Statement/{data.statement}/edit")
        hydrated(other)
        expect(other.get_by_label("Label", exact=True)).to_have_value("Court at Lille")
        expect(other.get_by_test_id("kept-draft")).to_have_count(0)
        expect(discard).to_have_count(0)
        expect(notice).to_contain_text("Others are in the form now")
        other.close()
        discard.click()
        expect(page.get_by_label("Label", exact=True)).to_have_value("Court at Ghent")
        expect(page.get_by_role("button", name="Save", exact=True)).to_be_disabled()
    finally:
        theirs.close()


def test_delete_asks_first_then_deletes_and_goes_to_the_list(logged_in: Page, data):
    page = logged_in
    page.goto(f"/Statement/{data.statement}/edit")
    hydrated(page)
    page.get_by_role("button", name="Delete").click()
    dialog = page.get_by_role("dialog", name="Delete Statement")
    expect(dialog).to_contain_text("Are you sure you want to delete the Statement “Court at Ghent”?")
    # (Cancel changes nothing)
    dialog.get_by_role("button", name="Cancel").click()
    expect(dialog).to_have_count(0)
    page.get_by_role("button", name="Delete").click()
    dialog.get_by_role("button", name="Delete", exact=True).click()
    page.wait_for_url(re.compile(r".*/Statement$"))
    expect(page.get_by_role("status", name="Notifications")).to_contain_text("Statement “Court at Ghent” deleted")
    expect(page.get_by_role("link", name="Court at Ghent")).to_have_count(0)


def test_an_item_is_deleted_from_its_own_page(logged_in: Page, data):
    page = logged_in
    page.goto(f"/Statement/{data.statement}")
    hydrated(page)
    page.get_by_role("button", name="Delete").click()
    dialog = page.get_by_role("dialog", name="Delete Statement")
    expect(dialog).to_contain_text("Are you sure you want to delete the Statement “Court at Ghent”?")
    dialog.get_by_role("button", name="Delete", exact=True).click()
    page.wait_for_url(re.compile(r".*/Statement$"))
    expect(page.get_by_role("status", name="Notifications")).to_contain_text("Statement “Court at Ghent” deleted")


def test_a_delete_from_a_page_read_before_a_save_is_refused(logged_in: Page, data):
    page = logged_in
    page.goto(f"/Statement/{data.statement}")
    hydrated(page)
    # (something else saves the item after the page read it)
    at = f"/api/Statement/{data.statement}"
    edit = data.api.ok("GET", f"{at}/edit")
    status, result = data.api.send("PUT", at, {**edit, "label": "Court at Lille"}, headers={"If-Match": "*"})
    assert status < 300, result
    page.get_by_role("button", name="Delete").click()
    dialog = page.get_by_role("dialog", name="Delete Statement")
    dialog.get_by_role("button", name="Delete", exact=True).click()
    expect(dialog).to_contain_text("Someone has saved it since this page was loaded")
    expect(dialog.get_by_role("button", name="Delete", exact=True)).to_have_count(0)
    # (nothing was deleted)
    assert data.api.ok("GET", at)["label"] == "Court at Lille"


def test_what_is_referred_to_cannot_be_deleted_and_says_by_what(logged_in: Page, data):
    page = logged_in
    page.goto(f"/Person/{data.marie}/edit")
    hydrated(page)
    page.get_by_role("button", name="Delete").click()
    dialog = page.get_by_role("dialog", name="Delete Person")
    expect(dialog).to_contain_text("“Marie of Burgundy” cannot be deleted. One thing still refers to this.")
    expect(dialog.get_by_role("link", name=re.compile("Court at Ghent"))).to_have_attribute(
        "href", f"/Statement/{data.statement}"
    )
    expect(dialog.get_by_role("button", name="Delete", exact=True)).to_have_count(0)
    dialog.get_by_role("button", name="Close", exact=True).first.click()
    expect(dialog).to_have_count(0)
    # (asking marked nothing: she is still there, not marked for deletion)
    assert data.api.ok("GET", f"/api/Person/{data.marie}")["meta"]["markedForDeletion"] is False


def test_an_entity_is_made_from_the_form_and_chosen(logged_in: Page, data):
    page = logged_in
    page.goto("/Statement/new")
    hydrated(page)
    page.get_by_label("Label", exact=True).fill("Statement about Bede")
    page.get_by_label("Text", exact=True).fill("Bede wrote")
    page.get_by_role("button", name="Make a new one").click()
    dialog = page.get_by_role("dialog", name="New Person")
    dialog.get_by_label("Label", exact=True).fill("Bede")
    dialog.get_by_role("button", name="Save").click()
    expect(dialog).to_have_count(0)
    expect(page.get_by_text("Bede", exact=True)).to_be_visible()
    expect(page.get_by_role("status", name="Notifications")).to_contain_text("Person “Bede” created")
    page.get_by_role("button", name="Save").click()
    expect(page.get_by_role("heading", name="Statement about Bede")).to_be_visible()
    expect(page.get_by_role("status", name="Notifications")).to_contain_text("Statement “Statement about Bede” created")
    expect(page.get_by_role("link", name="Bede")).to_be_visible()


def test_an_entity_cut_in_one_form_is_pasted_into_another(logged_in: Page, data):
    page = logged_in
    # (nothing is copied from a view: only a form has the buttons)
    page.goto(f"/Statement/{data.statement}")
    hydrated(page)
    expect(page.get_by_role("button", name="Copy Marie of Burgundy")).to_have_count(0)
    page.goto(f"/Statement/{data.statement}/edit")
    hydrated(page)
    page.get_by_role("button", name="Cut Marie of Burgundy").click()
    clipboard = page.get_by_role("region", name="Clipboard")
    expect(clipboard).to_contain_text("Marie of Burgundy")
    # (the clipboard is kept in the browser, so it is there on the next page)
    page.goto("/Statement/new")
    hydrated(page)
    expect(clipboard).to_contain_text("Marie of Burgundy")
    page.get_by_label("Label", exact=True).fill("Pasted")
    page.get_by_label("Text", exact=True).fill("Marie again")
    page.get_by_role("group", name="Paste here").get_by_role("button").click()
    # (something cut is pasted once: the clipboard is empty, and the bar slides away, hidden from a screen reader)
    expect(page.locator('aside[aria-label="Clipboard and stash"]')).to_have_attribute("aria-hidden", "true")
    page.get_by_role("button", name="Save").click()
    expect(page.get_by_role("heading", name="Pasted")).to_be_visible()
    expect(page.get_by_role("link", name="Marie of Burgundy")).to_be_visible()


def test_a_version_saved_underneath_an_open_form_is_taken_in_and_the_save_is_based_on_it(
    logged_in: Page, data
):
    page = logged_in
    page.goto(f"/Statement/{data.statement}/edit")
    hydrated(page)
    label = page.get_by_label("Label", exact=True)
    expect(label).to_have_value("Court at Ghent")
    # (a change of our own, not saved)
    page.get_by_label("Text", exact=True).fill("Marie held court at Bruges")
    # (something else writes to the item: a worker, another person)
    at = f"/api/Statement/{data.statement}"
    edit = data.api.ok("GET", f"{at}/edit")
    status, result = data.api.send("PUT", at, {**edit, "label": "Court at Lille"}, headers={"If-Match": "*"})
    assert status < 300, result
    # the form has it without being loaded again, and keeps what was typed
    expect(label).to_have_value("Court at Lille")
    expect(page.get_by_label("Text", exact=True)).to_have_value("Marie held court at Bruges")
    # and a save is based on the version taken in: not refused as stale. (The toast that says it was saved has a
    # button too, named by what it says)
    page.get_by_role("button", name="Save", exact=True).click()
    page.wait_for_url(f"**/Statement/{data.statement}")
    expect(page.get_by_role("heading", name="Court at Lille")).to_be_visible()
    expect(page.get_by_text("Marie held court at Bruges")).to_be_visible()


def test_a_field_changed_in_the_form_and_in_a_version_saved_underneath_is_marked_and_theirs_can_be_taken(
    logged_in: Page, data
):
    page = logged_in
    page.goto(f"/Statement/{data.statement}/edit")
    hydrated(page)
    text = page.get_by_label("Text", exact=True)
    # (the room has our change before theirs is saved: what is typed after their save is no conflict)
    with sent(page):
        text.fill("Marie held court at Bruges")
    # (something else changes the same field, and saves)
    at = f"/api/Statement/{data.statement}"
    edit = data.api.ok("GET", f"{at}/edit")
    status, result = data.api.send(
        "PUT", at, {**edit, "label": "Court at Lille", "text": "Marie held court at Lille"}, headers={"If-Match": "*"}
    )
    assert status < 300, result
    saved_by = data.api.ok("GET", f"{at}/edit")["meta"]["updatedBy"]
    # it is told, with who saved it
    expect(page.get_by_role("status").filter(has_text=f"“Court at Lille” saved by {saved_by}")).to_be_visible()
    # ours is kept, and theirs is shown at the field, which is not marked as wrong
    expect(text).to_have_value("Marie held court at Bruges")
    mark = page.locator("[data-conflict]")
    expect(mark).to_have_count(1)
    expect(mark).to_contain_text(f"the version {saved_by} saved")
    expect(mark).to_contain_text("Marie held court at Lille")
    expect(page.locator("[data-problem]")).to_have_count(0)
    mark.get_by_role("button", name="Take theirs").click()
    expect(text).to_have_value("Marie held court at Lille")
    expect(mark).to_have_count(0)
    # (what is left is theirs: nothing to save)
    expect(page.get_by_role("button", name="Save", exact=True)).to_be_disabled()


def test_an_item_deleted_while_its_form_is_open_has_a_notice_in_place_of_the_form(
    logged_in: Page, data
):
    page = logged_in
    made = data.api.ok(
        "POST",
        "/api/Statement",
        {"label": "Court at Mons", "text": "She held court", "about": {"type": "Person", "id": data.marie}},
    )["id"]
    page.goto(f"/Statement/{made}/edit")
    hydrated(page)
    # (a change of our own, not saved)
    page.get_by_label("Text", exact=True).fill("She held court at Mons")
    data.api.ok("DELETE", f"/api/Statement/{made}")
    notice = page.get_by_test_id("edit-ended")
    expect(notice).to_contain_text("Statement “Court at Mons” was deleted while you were editing it")
    # the form is gone, with its Save, and the page is left without being asked about what was not saved
    expect(page.get_by_label("Text", exact=True)).to_have_count(0)
    expect(page.get_by_role("button", name="Save", exact=True)).to_have_count(0)
    notice.get_by_role("link", name="To the list").click()
    page.wait_for_url("**/Statement")


def test_two_tabs_on_one_item_edit_one_draft_and_a_save_in_one_is_told_in_the_other(
    logged_in: Page, data
):
    page = logged_in
    page.goto(f"/Statement/{data.statement}/edit")
    hydrated(page)
    label = page.get_by_label("Label", exact=True)
    expect(label).to_have_value("Court at Ghent")
    save = page.get_by_role("button", name="Save", exact=True)
    expect(save).to_be_disabled()
    other = page.context.new_page()
    other.goto(f"/Statement/{data.statement}/edit")
    hydrated(other)
    # what is typed in one is in the other, which has something to save too
    other.get_by_label("Label", exact=True).fill("Court at Lille")
    expect(label).to_have_value("Court at Lille")
    expect(save).to_be_enabled()
    # and the other way, in another field
    page.get_by_label("Text", exact=True).fill("Marie held court at Lille")
    expect(other.get_by_label("Text", exact=True)).to_have_value(
        "Marie held court at Lille"
    )
    # a form opened now starts from the draft, not from what is saved
    third = page.context.new_page()
    third.goto(f"/Statement/{data.statement}/edit")
    hydrated(third)
    expect(third.get_by_label("Label", exact=True)).to_have_value("Court at Lille")
    expect(third.get_by_role("button", name="Save", exact=True)).to_be_enabled()
    third.close()
    # one saves: all of it is saved, and the other is told and has nothing left to save
    other.get_by_role("button", name="Save", exact=True).click()
    other.wait_for_url(f"**/Statement/{data.statement}")
    expect(other.get_by_role("heading", name="Court at Lille")).to_be_visible()
    expect(other.get_by_text("Marie held court at Lille")).to_be_visible()
    other.close()
    expect(
        page.get_by_role("status").filter(has_text="“Court at Lille” saved by")
    ).to_be_visible()
    expect(save).to_be_disabled()
    expect(label).to_have_value("Court at Lille")


def test_a_save_just_after_a_version_was_saved_underneath_is_not_made_and_is_made_once_looked_at(
    logged_in: Page, data
):
    page = logged_in
    at = f"/api/Statement/{data.statement}"
    text = page.get_by_label("Text", exact=True)
    label = page.get_by_label("Label", exact=True)
    save = page.get_by_role("button", name="Save", exact=True)
    notice = page.get_by_test_id("stale-taken-in")
    # (the room looks at the API every 300 ms here: a save that gets in before it has seen the version is the case.
    # When the room saw it first, the save is simply made, and it is tried again)
    for attempt in range(8):
        page.goto(f"/Statement/{data.statement}/edit")
        hydrated(page)
        with sent(page):
            text.fill(f"Marie held court at Bruges ({attempt})")
        edit = data.api.ok("GET", f"{at}/edit")
        was = edit["text"]
        status, result = data.api.send(
            "PUT", at, {**edit, "label": f"Court at Lille ({attempt})"}, headers={"If-Match": "*"}
        )
        assert status < 300, result
        save.click()
        try:
            expect(notice).to_be_visible(timeout=3000)
            break
        except AssertionError:
            page.wait_for_url(f"**/Statement/{data.statement}")
    else:
        raise AssertionError("the save never got in before the room had seen the version saved underneath")
    # nothing was written over it, and nothing of ours is saved yet
    now = data.api.ok("GET", f"{at}/edit")
    assert (now["label"], now["text"]) == (f"Court at Lille ({attempt})", was)
    # theirs is in the form, under ours, and it is told
    expect(label).to_have_value(f"Court at Lille ({attempt})")
    expect(text).to_have_value(f"Marie held court at Bruges ({attempt})")
    expect(page.get_by_role("status").filter(has_text="saved by")).to_be_visible()
    # looked at, and saved again: made
    expect(save).to_be_enabled()
    save.click()
    page.wait_for_url(f"**/Statement/{data.statement}")
    expect(page.get_by_role("heading", name=f"Court at Lille ({attempt})")).to_be_visible()
    expect(page.get_by_text(f"Marie held court at Bruges ({attempt})")).to_be_visible()


def test_an_optional_relation_and_embedded_object_start_empty_may_be_left_out_and_removed(logged_in: Page, data):
    page = logged_in
    page.goto("/Letter/new")
    hydrated(page)
    # (nothing is put there to start with, and nothing is required)
    expect(page.get_by_label("Find Person…")).to_be_visible()
    expect(page.get_by_role("button", name="Add sent")).to_be_visible()
    page.get_by_label("Label", exact=True).fill("An unsigned letter")
    page.get_by_label("Text", exact=True).fill("Dear sir")
    page.get_by_role("button", name="Save").click()
    expect(page.get_by_role("heading", name="An unsigned letter")).to_be_visible()
    letter = page.url.rstrip("/").split("/")[-1]

    page.goto(f"/Letter/{letter}/edit")
    hydrated(page)
    page.get_by_label("Find Person…").fill("Marie")
    page.get_by_role("option", name="Marie of Burgundy").click()
    page.get_by_role("button", name="Save").click()
    page.wait_for_url(f"**/Letter/{letter}")
    expect(page.get_by_role("link", name="Marie of Burgundy")).to_be_visible()

    page.goto(f"/Letter/{letter}/edit")
    hydrated(page)
    page.get_by_role("button", name="Remove Marie of Burgundy").click()
    expect(page.get_by_label("Find Person…")).to_be_visible()
    page.get_by_role("button", name="Save").click()
    page.wait_for_url(f"**/Letter/{letter}")
    expect(page.get_by_role("heading", name="An unsigned letter")).to_be_visible()
    expect(page.get_by_role("link", name="Marie of Burgundy")).to_have_count(0)


def test_a_new_entity_is_given_uris_which_are_in_its_form_after(page: Page, types, logged_in):
    page.goto("/Person/new")
    hydrated(page)
    # (no form has a field for the id)
    expect(page.get_by_label("ID", exact=True)).to_have_count(0)
    page.get_by_label("Label", exact=True).fill("Anne of Brittany")
    page.get_by_role("button", name="Add to URIs").click()
    page.get_by_label("URIs 1", exact=True).fill("http://example.org/people/anne")
    page.get_by_role("button", name="Save").click()
    expect(page.get_by_role("heading", name="Anne of Brittany")).to_be_visible()
    uri = page.get_by_role("link", name="http://example.org/people/anne")
    expect(uri).to_have_attribute("target", "_blank")
    page.goto(page.url.rstrip("/") + "/edit")
    hydrated(page)
    expect(page.get_by_label("URIs 1", exact=True)).to_have_value(
        "http://example.org/people/anne"
    )
