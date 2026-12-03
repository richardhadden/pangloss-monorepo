"""Two people in one form, each in a browser of their own, in the parts of a form that interface modules draw, and
the parts of core's that write more than one field at a time (implementation_docs/live-editing-plan.md, step 3.5):
a description's criteria and its dialog (`pangloss_criteria`), a mention reconciled and an identification confirmed
in the form (`pangloss_review`), shares that give way (`pangloss_library`), a date made another kind
(`pangloss_dates`), a field bound to another, a part given another type, and an item made another class under both
(`pangloss_zotero`)."""

import re

from conftest import AUTHOR_USERNAME, OTHER_USERNAME, TOOLCHAIN, USERNAME
from helpers import hydrated
from playwright.sync_api import Page, expect
from test_criteria import dialog as criteria_dialog
from test_criteria import people, sighting  # noqa: F401
from test_editing_together import second_person
from test_reconcile import court, find_witness, hearing, mention, suggested  # noqa: F401
from test_weighted_alternatives import suspicion
from test_zotero import items  # noqa: F401

WRITING = f"{USERNAME} is writing in this"


def both_open(ours: Page, theirs: Page, address: str) -> None:
    for page in (ours, theirs):
        page.goto(address)
        hydrated(page)


def test_a_description_is_one_persons_while_its_dialog_is_open(logged_in: Page, people, browser, base_url):  # noqa: F811
    """The criteria of a description are written in a dialog and put in the form when it is done: meanwhile the
    description is that person's, and the other can neither open it nor take it out. Done, the other has it."""
    id, _ = sighting(
        people.api, "Seen at Bruges", {"type": "Person", "where": {"has_role": {"is": people.advisor_role}}}
    )
    ours = logged_in
    context, theirs = second_person(browser, base_url)
    try:
        both_open(ours, theirs, f"/Sighting/{id}/edit")
        mine, other = ours.get_by_test_id("criteria-editor"), theirs.get_by_test_id("criteria-editor")
        expect(other.get_by_test_id("criteria-wording")).to_have_text("“N. N.”")
        pencil = other.get_by_role("button", name="Edit the criteria")
        remove = other.get_by_role("button", name="Remove Matches criteria")
        expect(pencil).to_be_enabled()

        mine.get_by_role("button", name="Edit the criteria").click()
        expect(criteria_dialog(ours)).to_be_visible()
        expect(pencil).to_be_disabled()
        expect(pencil).to_have_attribute("title", WRITING)
        expect(remove).to_be_disabled()
        # (the dialog is the one person's: the other has none)
        expect(criteria_dialog(theirs)).to_have_count(0)

        criteria_dialog(ours).get_by_label("What the source says").fill("N. N., an advisor")
        # (nothing of it is in the form until it is done)
        expect(other.get_by_test_id("criteria-wording")).to_have_text("“N. N.”")
        criteria_dialog(ours).get_by_role("button", name="Done").click()
        expect(criteria_dialog(ours)).to_be_hidden()
        expect(other.get_by_test_id("criteria-wording")).to_have_text("“N. N., an advisor”")
        expect(pencil).to_be_enabled()
        expect(remove).to_be_enabled()

        # the other opens it in turn, with what the first wrote; and takes the description out
        pencil.click()
        expect(criteria_dialog(theirs).get_by_label("What the source says")).to_have_value("N. N., an advisor")
        expect(mine.get_by_role("button", name="Edit the criteria")).to_be_disabled()
        criteria_dialog(theirs).get_by_role("button", name="Cancel").click()
        expect(mine.get_by_role("button", name="Edit the criteria")).to_be_enabled()
        remove.click()
        expect(mine).to_have_count(0)
    finally:
        context.close()


def test_a_mention_is_reconciled_in_the_form_for_both(logged_in: Page, court, browser, base_url):  # noqa: F811
    """A mention is reconciled in a dialog: while it is open the mention is that person's, and the other's spanner
    is off. Reconciled, the witness is in its place in both forms."""
    court.witness("John Smith (b. 1570)")
    one = hearing(court.ann, "First hearing", given_by=[mention("John Smith")])
    ours = logged_in
    context, theirs = second_person(browser, base_url)
    try:
        both_open(ours, theirs, f"/Hearing/{one['id']}/edit")
        spanner = theirs.get_by_test_id("reconcile-button")
        expect(spanner).to_be_enabled()
        ours.get_by_test_id("unreconciled-editor").get_by_role("button", name="Reconcile John Smith").click()
        box = ours.get_by_role("dialog", name="Reconcile")
        expect(box).to_be_visible()
        expect(spanner).to_be_disabled()
        expect(spanner).to_have_attribute("title", WRITING)
        expect(theirs.get_by_role("button", name="Remove Unreconciled")).to_be_disabled()

        find_witness(box, "John", "John Smith (b. 1570)")
        box.get_by_test_id("reconcile-submit").click()
        expect(ours.get_by_test_id("unreconciled-editor")).to_have_count(0)
        expect(theirs.get_by_test_id("unreconciled-editor")).to_have_count(0)
        expect(theirs.locator("main")).to_contain_text("John Smith (b. 1570)")
    finally:
        context.close()


def test_an_identification_is_confirmed_in_the_form_for_both(logged_in: Page, court, browser, base_url):  # noqa: F811
    """A toolchain's identification is confirmed through a dialog: while it is open the other's button is off.
    Confirmed, it is a person's identification in both forms."""
    john = court.witness("John Smith (b. 1570)")
    made = hearing(
        court.admin,
        "Uploaded hearing",
        names=[suggested((john, 100), uris=["http://example.org/john-confirmed"])],
        query=f"&created_by={AUTHOR_USERNAME}&toolchain={TOOLCHAIN}",
    )
    ours = logged_in
    context, theirs = second_person(browser, base_url)
    try:
        both_open(ours, theirs, f"/Hearing/{made['id']}/edit")
        other = theirs.get_by_test_id("confirm-button")
        expect(other).to_be_enabled()
        ours.get_by_test_id("confirm-button").click()
        box = ours.get_by_role("dialog", name="Confirm an identification")
        expect(box).to_be_visible()
        expect(other).to_be_disabled()
        expect(other).to_have_attribute("title", WRITING)
        box.get_by_test_id("confirm-submit").click()
        expect(ours.get_by_test_id("confirm-button")).to_have_count(0)
        expect(theirs.get_by_test_id("confirm-button")).to_have_count(0)
        expect(theirs.get_by_role("button", name="Remove Identification", exact=True)).to_have_count(1)
    finally:
        context.close()


def test_shares_give_way_in_both_forms(logged_in: Page, data, browser, base_url):
    """One drags a share: the others give way, in both forms, also the one whose slider the other person is at."""
    id = suspicion(data, (data.marie, 50), (data.charles, 50))
    ours = logged_in
    context, theirs = second_person(browser, base_url)
    try:
        both_open(ours, theirs, f"/Suspicion/{id}/edit")
        mine, other = ours.locator('input[type="range"]'), theirs.locator('input[type="range"]')
        expect(other).to_have_count(2)
        mine.first.focus()
        # (the one whose share is being set is not taken out by the other meanwhile; the one beside it could be)
        expect(theirs.get_by_role("button", name="Remove Marie of Burgundy")).to_be_disabled()
        expect(theirs.get_by_role("button", name="Remove Marie of Burgundy")).to_have_attribute("title", WRITING)
        expect(theirs.get_by_role("button", name="Cut Marie of Burgundy")).to_be_disabled()
        expect(theirs.get_by_role("button", name="Remove Charles the Bold")).to_be_enabled()
        for _ in range(20):
            ours.keyboard.press("ArrowRight")
        expect(mine.first).to_have_value("70")
        expect(other.first).to_have_value("70")
        expect(other.nth(1)).to_have_value("30")

        # the other is at the second slider, and the first person goes on: it gives way under them
        other.nth(1).focus()
        for _ in range(10):
            ours.keyboard.press("ArrowRight")
        expect(other.first).to_have_value("80")
        expect(other.nth(1)).to_have_value("20")
        # and they move theirs: the first's gives way in turn
        for _ in range(10):
            theirs.keyboard.press("ArrowRight")
        expect(mine.nth(1)).to_have_value("30")
        expect(mine.first).to_have_value("70")
    finally:
        context.close()


def test_a_date_made_another_kind_is_another_kind_for_both(logged_in: Page, data, browser, base_url):
    """The kind of a date is changed by one: the other's form draws the boxes of the new kind, and has what is then
    written in them."""
    event = data.api.ok(
        "POST",
        "/api/Event",
        {"label": "The coronation", "text": "It happened", "when": {"type": "ExactDate", "year": 1500, "month": 3}},
    )["id"]
    ours = logged_in
    context, theirs = second_person(browser, base_url)
    try:
        both_open(ours, theirs, f"/Event/{event}/edit")
        expect(theirs.get_by_role("spinbutton", name="When Year")).to_have_value("1500")
        ours.get_by_role("button", name="Exact date").click()
        ours.get_by_role("menuitem", name="EDTF date").click()
        expect(theirs.get_by_label("When EDTF")).to_be_visible()
        expect(theirs.get_by_role("spinbutton", name="When Year")).to_have_count(0)
        ours.get_by_label("When EDTF").fill("1500-03~")
        expect(theirs.get_by_label("When EDTF")).to_have_value("1500-03~")
        expect(theirs.get_by_test_id("date-reads")).to_contain_text("1500")
        # (the date is the first person's while they are in its box: the other cannot make it another kind)
        expect(theirs.locator("[inert]").get_by_label("When EDTF")).to_have_count(1)
        expect(theirs.locator("[inert]").get_by_role("button", name="EDTF date")).to_have_count(1)
        ours.get_by_label("When EDTF").blur()
        theirs.get_by_role("button", name="EDTF date").click()
        theirs.get_by_role("menuitem", name="Unknown date").click()
        expect(ours.get_by_label("When EDTF")).to_have_count(0)
        expect(ours.get_by_role("button", name="Unknown date")).to_be_visible()
    finally:
        context.close()


def test_a_part_someone_writes_in_keeps_its_type_and_takes_what_is_bound_to_it(
    logged_in: Page, provenance, browser, base_url
):
    """A step of a provenance has the thing as its object (a field bound to the provenance's). While one writes in the
    step the other cannot give it another type; but the thing they choose for the provenance is the step's too, since
    no one wrote that."""
    ours = logged_in
    context, theirs = second_person(browser, base_url)
    try:
        both_open(ours, theirs, f"/Provenance/{provenance.of_painting}/edit")
        narrow = theirs.get_by_role("button", name="Narrow Making it to a type below it")
        expect(narrow).to_be_visible()
        expect(theirs.locator("[inert]").get_by_role("button", name=re.compile("^Narrow"))).to_have_count(0)
        step = ours.locator(f"[data-item-id='{provenance.painting_step}']")
        step.get_by_label("Label", exact=True).click()
        expect(theirs.locator("[inert]").get_by_role("button", name=re.compile("^Narrow"))).to_have_count(1)
        expect(theirs.get_by_role("button", name="Remove Creation of physical object")).to_be_disabled()

        # the other changes what the provenance is of: the step's object follows, in both forms
        theirs.get_by_role("button", name="Remove The portrait").first.click()
        box = theirs.get_by_label(re.compile("^Find ")).first
        box.click()
        box.press_sequentially("thing")
        theirs.get_by_role("option", name="The thing").click()
        expect(step).to_contain_text("The thing")
        expect(theirs.locator(f"[data-item-id='{provenance.painting_step}']")).to_contain_text("The thing")
        # (the first person still holds their box)
        expect(theirs.get_by_role("button", name="Remove Creation of physical object")).to_be_disabled()
        step.get_by_label("Label", exact=True).blur()
        expect(theirs.get_by_role("button", name="Remove Creation of physical object")).to_be_enabled()
        expect(theirs.locator("[inert]").get_by_role("button", name=re.compile("^Narrow"))).to_have_count(0)
    finally:
        context.close()


def test_an_item_made_another_class_is_edited_as_that_class_by_both(logged_in: Page, items, browser, base_url):  # noqa: F811
    """A Zotero item is made a Book, in place, while two people have its form open: both are taken to the form of
    the class it is now, and are in one form there. What Zotero keeps up to date is no one's to write."""
    item = items.ids["E2ETWO"]
    ours = logged_in
    context, theirs = second_person(browser, base_url)
    try:
        both_open(ours, theirs, f"/ZoteroObject/{item}/edit")
        for page in (ours, theirs):
            expect(page.locator("form").get_by_role("textbox", name="Title", exact=True)).to_be_disabled()
        items.api.ok(
            "POST", "/api/zotero/base-on", {"model": "Book", "item": item, "data": {"label": "The book", "pages": 9}}
        )
        for page in (ours, theirs):
            page.wait_for_url(f"**/Book/{item}/edit")
            expect(page.get_by_role("status").filter(has_text="is now a Book, and is edited as one")).to_be_visible()
            expect(page.get_by_role("spinbutton", name="pages")).to_have_value("9")
            expect(page.get_by_role("list", name="Editing now").get_by_role("listitem")).to_have_count(2)
        ours.get_by_role("spinbutton", name="pages").fill("12")
        expect(theirs.get_by_role("spinbutton", name="pages")).to_have_value("12")
        expect(theirs.locator("[inert]").get_by_role("spinbutton", name="pages")).to_have_count(1)
    finally:
        context.close()
