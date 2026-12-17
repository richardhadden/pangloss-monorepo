"""A document that cites parts of another (`Cites[T]`; implementation_docs/entity-identity.md, part 3): the citation as
chips, the search that makes one, who cites a document, and what a change to something cited asks."""

import re
from types import SimpleNamespace

import pytest
from conftest import forget
from helpers import hydrated
from playwright.sync_api import Page, expect


@pytest.fixture
def deed(data) -> SimpleNamespace:
    """A deed with two provisions, one of them denied, and a gloss that cites both"""
    forget("Gloss", "Deed", "Provision", "PGCitation")
    api = data.api
    made = api.ok(
        "POST",
        "/api/Deed?detail=true",
        {
            "label": "Deed of Ghent",
            "provisions": [
                {"type": "Provision", "label": "The mill is granted", "wording": "We grant the mill"},
                {"type": "Denied", "contents": [{"type": "Provision", "label": "The toll is owed", "wording": "No toll"}]},
            ],
        },
    )
    granted = made["provisions"][0]["id"]
    owed = made["provisions"][1]["contents"][0]["id"]
    gloss = api.ok(
        "POST",
        "/api/Gloss",
        {"label": "Gloss on Ghent", "cites": [{"type": "Provision", "id": granted}, {"type": "Provision", "id": owed}]},
    )["id"]
    return SimpleNamespace(**{**vars(data), "deed": made["id"], "granted": granted, "owed": owed, "gloss": gloss})


def citation(page_or_locator, target: str):
    return page_or_locator.locator(f"[data-citation='{target}']")


def test_a_citation_is_shown_as_what_it_cites_and_the_cited_says_by_what(page: Page, deed):
    page.goto(f"/Gloss/{deed.gloss}")
    hydrated(page)
    main = page.locator("main")
    # What is cited is a chip that goes to its place in its document, with that document as another chip
    first = citation(main, deed.granted)
    expect(first.get_by_role("link", name=re.compile("The mill is granted"))).to_have_attribute(
        "href", f"/Deed/{deed.deed}?show={deed.granted}"
    )
    expect(first.get_by_role("link", name=re.compile("Deed of Ghent"))).to_have_attribute("href", f"/Deed/{deed.deed}")
    # (one that is denied is in the band of its space, as it is in its own document)
    second = citation(main, deed.owed)
    expect(second).to_contain_text("The toll is owed")
    expect(second).to_contain_text("Denied")
    expect(main).not_to_contain_text("changed since cited")

    # The deed says which of it is cited, and by what
    page.goto(f"/Deed/{deed.deed}")
    notice = page.locator("[data-cited-by]")
    expect(notice).to_contain_text("Cited as evidence")
    expect(notice).to_contain_text("“The mill is granted”, by")
    expect(notice.get_by_role("link", name=re.compile("Gloss on Ghent")).first).to_have_attribute(
        "href", f"/Gloss/{deed.gloss}"
    )
    # ... and a document that nothing cites says nothing
    page.goto(f"/Gloss/{deed.gloss}")
    hydrated(page)
    expect(page.locator("[data-citation]").first).to_be_visible()
    expect(page.locator("[data-cited-by]")).to_have_count(0)


def test_a_citation_is_made_by_finding_the_document_and_choosing_a_part(logged_in: Page, deed):
    page = logged_in
    page.goto("/Gloss/new")
    hydrated(page)
    page.get_by_role("textbox", name="Label").fill("Another gloss")
    page.get_by_role("button", name=re.compile("^Add")).first.click()
    picker = page.locator("[data-citation-picker]")
    # (the box of a field, which says what it finds: "Quick search" is the homepage's)
    expect(picker.get_by_role("searchbox")).to_have_attribute("placeholder", re.compile("^Cite a Provision"))
    picker.get_by_role("searchbox").fill("Deed of Ghent")
    # (what is found is a row to choose, under the box: nothing in it leads away from the form)
    expect(picker.locator("li[data-item-id]")).to_have_text(re.compile("Deed of Ghent"))
    expect(picker.get_by_role("link")).to_have_count(0)
    picker.get_by_text("Deed of Ghent").first.click()
    # The parts of it that can be cited here: both provisions, not the deed itself
    expect(picker.get_by_role("button", name=re.compile("^Cite “"))).to_have_count(2)
    picker.get_by_role("button", name="Cite “The toll is owed”").click()
    expect(page.locator("[data-citation-picker]")).to_have_count(0)
    expect(citation(page, deed.owed)).to_contain_text("The toll is owed")

    # (a second citation: what the gloss cites already is not offered again)
    page.get_by_role("button", name=re.compile("^Add")).first.click()
    picker.get_by_role("combobox").or_(picker.get_by_role("searchbox")).or_(picker.get_by_role("textbox")).first.fill(
        "Deed of Ghent"
    )
    picker.get_by_text("Deed of Ghent").first.click()
    expect(picker.get_by_role("button", name=re.compile("^Cite “"))).to_have_text(["Cite"])
    expect(picker.get_by_role("button", name="Cite “The mill is granted”")).to_have_count(1)
    picker.get_by_role("button", name="Cancel").click()

    page.get_by_role("button", name="Save", exact=True).click()
    expect(page).to_have_url(re.compile(r"/Gloss/[0-9a-f-]{36}$"))
    made = citation(page.locator("main"), deed.owed)
    expect(made.get_by_role("link", name=re.compile("The toll is owed"))).to_have_attribute(
        "href", f"/Deed/{deed.deed}?show={deed.owed}"
    )


def test_a_citation_is_made_by_cite_on_the_cited_documents_page_and_pasted_into_a_form(logged_in: Page, deed):
    page = logged_in
    page.goto(f"/Deed/{deed.deed}")
    hydrated(page)
    main = page.locator("main")
    # Each provision has Cite on its head (a Gloss cites provisions); the deed, which nothing cites, has none
    expect(main.get_by_role("button", name=re.compile("^Cite "))).to_have_count(2)
    expect(page.get_by_test_id("console-actions").get_by_role("button", name=re.compile("^Cite "))).to_have_count(0)
    main.get_by_role("button", name="Cite The toll is owed").click()
    # (it is on the clipboard, whose bar shows on the page too)
    expect(page.get_by_role("status")).to_contain_text("A citation of The toll is owed is on the clipboard")
    expect(page.locator('section[aria-label="Clipboard"]')).to_contain_text("The toll is owed")

    page.goto("/Gloss/new")
    hydrated(page)
    page.get_by_role("textbox", name="Label").fill("A gloss by Cite")
    slot = page.get_by_role("group", name="Paste here")
    expect(slot.get_by_role("button")).to_have_count(1)
    slot.get_by_role("button").click()
    expect(citation(page, deed.owed)).to_contain_text("The toll is owed")
    page.get_by_role("button", name="Save", exact=True).click()
    expect(page).to_have_url(re.compile(r"/Gloss/[0-9a-f-]{36}$"))
    # The citation as a chip that goes to its place in the deed, inside its space
    made = citation(page.locator("main"), deed.owed)
    expect(made.get_by_role("link", name=re.compile("The toll is owed"))).to_have_attribute(
        "href", f"/Deed/{deed.deed}?show={deed.owed}"
    )
    expect(made).to_contain_text("Denied")


def test_a_change_to_what_is_cited_is_asked_about_and_marks_the_citation(logged_in: Page, deed):
    page = logged_in
    page.goto(f"/Deed/{deed.deed}/edit")
    hydrated(page)
    # The form says what of it is cited, before anything is changed
    expect(page.locator("[data-cited-by]")).to_contain_text("has to be confirmed when you save")
    wording = page.get_by_role("textbox", name="Wording").first
    expect(wording).to_have_value("We grant the mill")
    wording.fill("We grant the mill and its pond")
    page.get_by_role("button", name="Save", exact=True).click()

    dialog = page.locator("[data-cited-dialog]")
    expect(dialog).to_contain_text("This changes what other documents cite as evidence")
    expect(dialog.get_by_role("link", name=re.compile("Gloss on Ghent"))).to_have_attribute("href", f"/Gloss/{deed.gloss}")
    # (cancelled: nothing is saved, and the form is as it was)
    dialog.get_by_role("button", name="Cancel").click()
    expect(page.locator("[data-cited-dialog]")).to_have_count(0)
    assert deed.api.ok("GET", f"/api/Deed/{deed.deed}")["provisions"][0]["wording"] == "We grant the mill"

    page.get_by_role("button", name="Save", exact=True).click()
    page.locator("[data-cited-dialog]").get_by_role("button", name="Save anyway").click()
    expect(page).to_have_url(re.compile(rf"/Deed/{deed.deed}$"))
    assert deed.api.ok("GET", f"/api/Deed/{deed.deed}")["provisions"][0]["wording"] == "We grant the mill and its pond"
    expect(page.locator("[data-cited-by]")).to_contain_text("changed since cited")

    # The gloss says so at the citation; "Seen" in its form takes the mark off
    page.goto(f"/Gloss/{deed.gloss}")
    expect(citation(page.locator("main"), deed.granted)).to_contain_text("changed since cited")
    expect(citation(page.locator("main"), deed.owed)).not_to_contain_text("changed since cited")
    expect(citation(page.locator("main"), deed.owed).get_by_test_id("citation-changes")).to_have_count(0)
    # (with history installed: the versions of the deed from the one cited, to now)
    changes = citation(page.locator("main"), deed.granted).get_by_test_id("citation-changes")
    expect(changes).to_have_attribute("href", f"/Deed/{deed.deed}/history?from=1")
    hydrated(page)
    changes.click()
    expect(page).to_have_url(re.compile(rf"/Deed/{deed.deed}/history\?from=1$"))
    expect(page.get_by_test_id("history-from")).to_contain_text("from version 1")
    expect(page.get_by_test_id("history-column")).to_have_count(2)
    page.goto(f"/Gloss/{deed.gloss}/edit")
    hydrated(page)
    citation(page, deed.granted).get_by_role("button", name="Seen").click()
    expect(citation(page, deed.granted)).not_to_contain_text("changed since cited")
    page.get_by_role("button", name="Save", exact=True).click()
    expect(page).to_have_url(re.compile(rf"/Gloss/{deed.gloss}$"))
    expect(citation(page.locator("main"), deed.granted)).to_be_visible()
    expect(page.locator("main")).not_to_contain_text("changed since cited")


def test_what_is_cited_is_locked_in_the_form_and_only_an_admin_removes_it_through_the_api(logged_in: Page, deed):
    page = logged_in
    page.goto(f"/Deed/{deed.deed}/edit")
    hydrated(page)
    granted = page.locator(f"form [data-item-id='{deed.granted}']")
    # A lock on its bar, which says who cites it, as chips
    lock = granted.get_by_role("button", name="Cited as evidence by 1")
    lock.click()
    shown = page.locator("[data-cited-lock-by]")
    expect(shown.get_by_role("link", name=re.compile("Gloss on Ghent"))).to_have_attribute("href", f"/Gloss/{deed.gloss}")
    expect(shown).to_contain_text("It cannot be removed while it is cited")
    page.keyboard.press("Escape")
    expect(shown).to_have_count(0)
    # It cannot be removed or cut, nor can the space that holds the other one cited
    expect(granted.get_by_role("button", name="Remove Provision")).to_be_disabled()
    expect(granted.get_by_role("button", name="Remove Provision")).to_have_attribute(
        "title", "Cited as evidence: it cannot be removed while it is cited"
    )
    expect(granted.get_by_role("button", name="Cut The mill is granted")).to_be_disabled()
    expect(page.get_by_role("button", name="Remove Denied")).to_be_disabled()

    # An admin may still remove it through the API (`acknowledge_citations=removals`): the citation says so
    read = deed.api.ok("GET", f"/api/Deed/{deed.deed}")
    status, answer = deed.api.send(
        "PUT",
        f"/api/Deed/{deed.deed}?acknowledge_citations=removals",
        {"id": deed.deed, "type": "Deed", "label": read["label"], "provisions": read["provisions"][1:]},
        headers={"If-Match": str(read["meta"]["version"])},
    )
    assert status < 300, answer
    page.goto(f"/Gloss/{deed.gloss}")
    gone = citation(page.locator("main"), deed.granted)
    expect(gone).to_contain_text("removed since cited")
    expect(gone).to_contain_text("The mill is granted")
    expect(gone.get_by_role("link")).to_have_count(0)

    # Deleting a document that is cited: the dialog says why not
    page.goto(f"/Deed/{deed.deed}/edit")
    hydrated(page)
    page.get_by_role("button", name="Delete", exact=True).click()
    expect(page.get_by_role("dialog")).to_contain_text("cites this")
    expect(page.get_by_role("dialog").get_by_role("link", name=re.compile("Gloss on Ghent"))).to_be_visible()


def test_the_versions_of_a_citing_document_show_each_citation_as_what_it_cites(logged_in: Page, deed):
    """Rows lined up (history's page of versions, comparison's page of two statements): a citation is its chip, with
    nothing of what it records (the version and hash cited) under it, and never the name of its class"""
    page = logged_in
    api = deed.api
    read = api.ok("GET", f"/api/Gloss/{deed.gloss}")
    kept = [each for each in read["cites"] if each["targetId"] == deed.granted]
    status, answer = api.send(
        "PUT",
        f"/api/Gloss/{deed.gloss}",
        {"id": deed.gloss, "type": "Gloss", "label": "Gloss on Ghent", "cites": kept},
        headers={"If-Match": str(read["meta"]["version"])},
    )
    assert status < 300, answer
    page.goto(f"/Gloss/{deed.gloss}/history")
    hydrated(page)
    rows = page.get_by_test_id("history-compare-box")
    expect(citation(rows, deed.granted).first).to_contain_text("The mill is granted")
    expect(citation(rows, deed.owed).first).to_contain_text("The toll is owed")
    expect(rows).not_to_contain_text(re.compile("PGCitation|cited (version|hash)|target id", re.I))


def test_a_citation_on_the_clipboard_is_not_offered_where_it_is_cited_already(logged_in: Page, deed):
    """`CitationPlace`: the paste slot of a `Cites` field leaves out a citation of what the part cites already (the
    gloss cites both provisions); a gloss that does not cite it is offered it. (Not into the cited document itself:
    no class of the e2e project cites its own kind, so only Vitest, `ItemForm.test.tsx`, shows that)"""
    page = logged_in
    page.goto(f"/Deed/{deed.deed}")
    hydrated(page)
    page.locator("main").get_by_role("button", name="Cite The mill is granted").click()
    expect(page.locator('section[aria-label="Clipboard"]')).to_contain_text("The mill is granted")

    # (the gloss cites it already: no paste offered)
    page.goto(f"/Gloss/{deed.gloss}/edit")
    hydrated(page)
    expect(citation(page, deed.granted)).to_be_visible()
    expect(page.get_by_role("group", name="Paste here")).to_have_count(0)

    # (a new gloss does not: offered there)
    page.goto("/Gloss/new")
    hydrated(page)
    expect(page.get_by_role("group", name="Paste here").get_by_role("button")).to_have_count(1)


def test_the_lock_of_a_cited_part_changed_since_links_to_its_versions_from_the_one_cited(logged_in: Page, deed):
    """In the form of the cited document, the lock's list of who cites a part: a citation marked "changed since cited"
    has history's "What changed", to the versions of the document from the one cited (`citedVersion`)"""
    page = logged_in
    read = deed.api.ok("GET", f"/api/Deed/{deed.deed}")
    provisions = [dict(read["provisions"][0], wording="We grant the mill and its pond"), *read["provisions"][1:]]
    status, answer = deed.api.send(
        "PUT",
        f"/api/Deed/{deed.deed}?acknowledge_citations=changes",
        {"id": deed.deed, "type": "Deed", "label": read["label"], "provisions": provisions},
        headers={"If-Match": str(read["meta"]["version"])},
    )
    assert status < 300, answer

    page.goto(f"/Deed/{deed.deed}/edit")
    hydrated(page)
    granted = page.locator(f"form [data-item-id='{deed.granted}']")
    granted.get_by_role("button", name="Cited as evidence by 1").click()
    shown = page.locator("[data-cited-lock-by]")
    expect(shown).to_contain_text("changed since cited")
    expect(shown.get_by_test_id("citation-changes")).to_have_attribute("href", f"/Deed/{deed.deed}/history?from=1")
    # (the part that has not changed: no link)
    page.keyboard.press("Escape")
    owed = page.locator(f"form [data-item-id='{deed.owed}']")
    owed.get_by_role("button", name="Cited as evidence by 1").click()
    expect(shown).not_to_contain_text("changed since cited")
    expect(shown.get_by_test_id("citation-changes")).to_have_count(0)
