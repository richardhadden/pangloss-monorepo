"""Two people, each in a browser of their own, in the edit form of one item (implementation_docs/live-editing-plan.md,
stage 2): parts added and removed, what is in them, an entity chosen, and a label worked out from it all, each seen by
the other as it is made, and saved by one for both. (Two tabs of one person, a version saved underneath, leaving and
kept drafts are in `test_editing.py`)"""

import os

from conftest import OTHER_PASSWORD, OTHER_USERNAME, USERNAME
from helpers import hydrated, room_saved, wait_for_versions
from playwright.sync_api import Page, expect


def test_two_people_add_fill_and_remove_parts_of_one_item_and_one_saves_for_both(
    logged_in: Page, data, browser, base_url
):
    marie = {"type": "Person", "id": data.marie}
    will = data.api.ok(
        "POST",
        "/api/Will",
        {"testator": marie, "bequests": [{"type": "Bequest", "item": "a psalter", "recipient": marie}]},
    )["id"]
    ours = logged_in
    context = browser.new_context(base_url=base_url)
    try:
        theirs = context.new_page()
        response = theirs.request.post(
            "/api/users/session", form={"username": OTHER_USERNAME, "password": OTHER_PASSWORD}
        )
        assert response.ok, response.text()
        for page in (ours, theirs):
            page.goto(f"/Will/{will}/edit")
            hydrated(page)
            expect(page.get_by_label("Item", exact=True)).to_have_value("a psalter")
        title = "Will of Marie of Burgundy: a psalter to Marie of Burgundy"
        expect(theirs.get_by_label("Label", exact=True).first).to_have_value(title)

        # one adds a part and writes in it: the other has it, in its place, with what is written
        ours.get_by_role("button", name="Add Bequests").click()
        ours.get_by_label("Item", exact=True).nth(1).fill("a book of hours")
        expect(theirs.get_by_label("Item", exact=True)).to_have_count(2)
        expect(theirs.get_by_label("Item", exact=True).nth(1)).to_have_value("a book of hours")

        # the other writes in the part that was there: seen by the first, whose own part is as it was; the labels
        # worked out in the other's browser come with it
        theirs.get_by_label("Item", exact=True).first.fill("a breviary")
        expect(ours.get_by_label("Item", exact=True).first).to_have_value("a breviary")
        expect(ours.get_by_label("Item", exact=True).nth(1)).to_have_value("a book of hours")
        expect(ours.get_by_label("Label", exact=True).nth(1)).to_have_value("a breviary to Marie of Burgundy")
        expect(ours.get_by_label("Label", exact=True).first).to_have_value(
            "Will of Marie of Burgundy: a breviary to Marie of Burgundy"
        )

        # the other chooses who the new part is for: the part one made is filled in by both
        theirs.get_by_label("Find Person…").last.fill("Maximilian")
        theirs.get_by_role("option", name="Maximilian").first.click()
        both = "Will of Marie of Burgundy: a breviary to Marie of Burgundy; a book of hours to Maximilian"
        expect(ours.get_by_label("Label", exact=True).nth(2)).to_have_value("a book of hours to Maximilian")
        expect(ours.get_by_label("Label", exact=True).first).to_have_value(both)
        expect(theirs.get_by_label("Label", exact=True).first).to_have_value(both)

        # one removes the part the other wrote in: gone for both, and the part after it is still the one it was
        ours.get_by_role("button", name="Remove Bequest").first.click()
        expect(theirs.get_by_label("Item", exact=True)).to_have_count(1)
        expect(theirs.get_by_label("Item", exact=True)).to_have_value("a book of hours")
        left = "Will of Marie of Burgundy: a book of hours to Maximilian"
        expect(theirs.get_by_label("Label", exact=True).first).to_have_value(left)

        # the other saves: all of it, as one version in their name, made with the first (2.9: the API names whoever
        # else changed the draft, each by a note it gave that person); the first is told, and has nothing left to save
        with room_saved(theirs):
            theirs.get_by_role("button", name="Save", exact=True).click()
        theirs.wait_for_url(f"**/Will/{will}")
        expect(
            ours.get_by_role("status").filter(has_text=f"saved by {OTHER_USERNAME}, with {USERNAME}")
        ).to_be_visible()
        expect(ours.get_by_role("button", name="Save", exact=True)).to_be_disabled()
        expect(ours.get_by_label("Item", exact=True)).to_have_value("a book of hours")
        stored = data.api.ok("GET", f"/api/Will/{will}")
        assert stored["label"] == left
        assert [(b["item"], b["recipient"]["id"]) for b in stored["bequests"]] == [("a book of hours", data.maximilian)]
        assert stored["meta"]["updatedBy"] == OTHER_USERNAME
        assert stored["meta"]["updatedWith"] == [USERNAME]
        # (said on the item's page, where the saver now is, and in its history)
        expect(theirs.get_by_test_id("console-meta")).to_contain_text(f"{OTHER_USERNAME} with {USERNAME}")
        wait_for_versions(data.api, will, 2, type="Will")
        theirs.get_by_role("button", name="History", exact=True).click()
        expect(theirs.get_by_test_id("history-who").first).to_have_text(f"{OTHER_USERNAME} with {USERNAME}")
    finally:
        context.close()


# (a directory to leave screenshots of who is in the form in, when the look is being judged)
SHOTS = os.environ.get("PANGLOSS_E2E_SHOTS")

SEEN = """(hidden) => {
  Object.defineProperty(document, "hidden", { configurable: true, get: () => hidden });
  document.dispatchEvent(new Event("visibilitychange"));
}"""


def test_a_tab_that_cannot_be_seen_is_away_and_comes_back_to_its_place(logged_in: Page, data, browser, base_url):
    """Step 3.1: a hidden tab says it is away and closes its feed (it holds no connection), its person keeps their
    place in the room, and the tab seen again has what was changed meanwhile and goes on as the member it was."""
    marie = {"type": "Person", "id": data.marie}
    will = data.api.ok(
        "POST",
        "/api/Will",
        {"testator": marie, "bequests": [{"type": "Bequest", "item": "a psalter", "recipient": marie}]},
    )["id"]
    ours = logged_in
    context = browser.new_context(base_url=base_url)
    try:
        theirs = context.new_page()
        response = theirs.request.post(
            "/api/users/session", form={"username": OTHER_USERNAME, "password": OTHER_PASSWORD}
        )
        assert response.ok, response.text()
        for page in (ours, theirs):
            page.goto(f"/Will/{will}/edit")
            hydrated(page)
            expect(page.get_by_label("Item", exact=True)).to_have_value("a psalter")
        theirs.get_by_label("Item", exact=True).fill("a breviary")
        expect(ours.get_by_label("Item", exact=True)).to_have_value("a breviary")

        # each sees who is in the form, in the console: themselves and the other, once each (3.2)
        for page, me, other in ((ours, USERNAME, OTHER_USERNAME), (theirs, OTHER_USERNAME, USERNAME)):
            editors = page.get_by_test_id("console-editor")
            expect(editors).to_have_count(2)
            expect(editors.first).to_have_attribute("data-user", USERNAME)
            expect(page.get_by_test_id("console-editors").get_by_title(f"{me} (you)")).to_be_visible()
            expect(page.get_by_test_id("console-editors").get_by_title(other, exact=True)).to_be_visible()
        if SHOTS:
            ours.screenshot(path=f"{SHOTS}/editors-here.png")

        # their tab is hidden: it is told nothing more, and they are in the room still (the first is not alone in it,
        # so what is not saved is not theirs to discard); the other sees them as away
        with theirs.expect_response(lambda answer: answer.request.method == "POST" and "/_server" in answer.url):
            theirs.evaluate(SEEN, True)
        away = ours.locator('[data-testid="console-editor"][data-away]')
        expect(away).to_have_count(1)
        expect(away).to_have_attribute("data-user", OTHER_USERNAME)
        expect(ours.get_by_test_id("console-editors").get_by_title(f"{OTHER_USERNAME} (away)")).to_be_visible()
        if SHOTS:
            ours.screenshot(path=f"{SHOTS}/editors-away.png")
        ours.get_by_label("Item", exact=True).fill("a book of hours")
        ours.get_by_role("button", name="Add Bequests").click()
        expect(ours.get_by_label("Item", exact=True)).to_have_count(2)
        theirs.wait_for_timeout(1500)
        expect(theirs.get_by_label("Item", exact=True)).to_have_count(1)
        expect(theirs.get_by_label("Item", exact=True)).to_have_value("a breviary")

        # seen again: the form has what was changed meanwhile, and what they write goes to the other as before
        theirs.evaluate(SEEN, False)
        expect(away).to_have_count(0)
        expect(ours.get_by_test_id("console-editor")).to_have_count(2)
        expect(theirs.get_by_label("Item", exact=True)).to_have_count(2)
        expect(theirs.get_by_label("Item", exact=True).first).to_have_value("a book of hours")
        # (the first one's cursor is in the part they added, whose field is theirs until they leave it: 3.3)
        expect(theirs.get_by_test_id("field-held")).to_have_attribute("data-user", USERNAME)
        ours.evaluate("document.activeElement.blur()")
        expect(theirs.get_by_test_id("field-held")).to_have_count(0)
        theirs.get_by_label("Item", exact=True).nth(1).fill("a missal")
        expect(ours.get_by_label("Item", exact=True).nth(1)).to_have_value("a missal")
        theirs.get_by_label("Find Person…").last.fill("Maximilian")
        theirs.get_by_role("option", name="Maximilian").first.click()

        # and they save, in their name with the other's
        with room_saved(theirs):
            theirs.get_by_role("button", name="Save", exact=True).click()
        theirs.wait_for_url(f"**/Will/{will}")
        stored = data.api.ok("GET", f"/api/Will/{will}")
        assert [b["item"] for b in stored["bequests"]] == ["a book of hours", "a missal"]
        assert stored["meta"]["updatedBy"] == OTHER_USERNAME
        assert stored["meta"]["updatedWith"] == [USERNAME]
    finally:
        context.close()


def test_a_field_is_its_writers_while_they_write_in_it(logged_in: Page, data, browser, base_url):
    """Step 3.3: the field whose box has the cursor is that person's. The other sees their icon on it and cannot
    write in it, until they leave the box. The box of a search for an entity holds nothing."""
    marie = {"type": "Person", "id": data.marie}
    will = data.api.ok(
        "POST",
        "/api/Will",
        {
            "testator": marie,
            "bequests": [
                {"type": "Bequest", "item": "a psalter", "recipient": marie},
                {"type": "Bequest", "item": "a ring", "recipient": marie},
            ],
        },
    )["id"]
    ours = logged_in
    context = browser.new_context(base_url=base_url)
    try:
        theirs = context.new_page()
        response = theirs.request.post(
            "/api/users/session", form={"username": OTHER_USERNAME, "password": OTHER_PASSWORD}
        )
        assert response.ok, response.text()
        for page in (ours, theirs):
            page.goto(f"/Will/{will}/edit")
            hydrated(page)
            expect(page.get_by_label("Item", exact=True).first).to_have_value("a psalter")
        held = theirs.get_by_test_id("field-held")
        expect(held).to_have_count(0)

        # one puts the cursor in a box: the other sees whose the field is, and its box is off
        ours.get_by_label("Item", exact=True).first.click()
        expect(held).to_have_count(1)
        expect(held).to_have_attribute("data-user", USERNAME)
        expect(held.get_by_title(f"{USERNAME} is writing here")).to_be_visible()
        expect(theirs.locator("[inert]").get_by_label("Item", exact=True)).to_have_count(1)
        expect(theirs.locator("[inert]").get_by_label("Item", exact=True)).to_have_value("a psalter")
        # (the one who holds it is not told so)
        expect(ours.get_by_test_id("field-held")).to_have_count(0)
        ours.get_by_label("Item", exact=True).first.fill("a breviary")
        expect(theirs.get_by_label("Item", exact=True).first).to_have_value("a breviary")
        if SHOTS:
            theirs.screenshot(path=f"{SHOTS}/field-held.png")

        # the other writes beside it meanwhile, in a field that is then theirs
        theirs.get_by_label("Item", exact=True).nth(1).fill("a brooch")
        expect(ours.get_by_label("Item", exact=True).nth(1)).to_have_value("a brooch")
        expect(ours.get_by_test_id("field-held")).to_have_attribute("data-user", OTHER_USERNAME)
        expect(ours.locator("[inert]").get_by_label("Item", exact=True)).to_have_value("a brooch")

        # the first adds a part, and the cursor is in it: that field is theirs now, and the one before anyone's
        ours.get_by_role("button", name="Add Bequests").click()
        expect(theirs.get_by_label("Item", exact=True)).to_have_count(3)
        expect(held).to_have_count(1)
        expect(theirs.locator("[inert]").get_by_label("Item", exact=True)).to_have_value("")
        # then goes to the search for a person, which holds nothing
        ours.get_by_label("Find Person…").last.click()
        expect(held).to_have_count(0)
        expect(theirs.locator("[inert]")).to_have_count(0)
        theirs.get_by_label("Item", exact=True).first.fill("a missal")
        expect(ours.get_by_label("Item", exact=True).first).to_have_value("a missal")
        expect(ours.get_by_test_id("field-held")).to_have_attribute("data-user", OTHER_USERNAME)
    finally:
        context.close()


def second_person(browser, base_url):
    """Another browser, logged in as the other user: its context (to close) and its page"""
    context = browser.new_context(base_url=base_url)
    page = context.new_page()
    response = page.request.post("/api/users/session", form={"username": OTHER_USERNAME, "password": OTHER_PASSWORD})
    assert response.ok, response.text()
    return context, page


def test_a_part_someone_writes_in_is_not_removed_or_cut(logged_in: Page, data, browser, base_url):
    """Step 3.4: a part of the document that holds a field someone is writing in stays where it is. Its buttons that
    remove and cut it are off for the others, and say who is writing; the part beside it is removed as ever."""
    marie = {"type": "Person", "id": data.marie}
    will = data.api.ok(
        "POST",
        "/api/Will",
        {
            "testator": marie,
            "bequests": [
                {"type": "Bequest", "item": "a psalter", "recipient": marie},
                {"type": "Bequest", "item": "a ring", "recipient": marie},
            ],
        },
    )["id"]
    ours = logged_in
    context, theirs = second_person(browser, base_url)
    try:
        for page in (ours, theirs):
            page.goto(f"/Will/{will}/edit")
            hydrated(page)
            expect(page.get_by_label("Item", exact=True).first).to_have_value("a psalter")
        remove = theirs.get_by_role("button", name="Remove Bequest")
        # (the cut button of a part that is off; the chip of an entity has one too, which is not)
        cut_off = theirs.locator('button[disabled][aria-label^="Cut "]')
        expect(remove).to_have_count(2)
        expect(remove.first).to_be_enabled()

        # one writes in the first bequest: the other cannot take that bequest out, and is told why
        ours.get_by_label("Item", exact=True).first.click()
        expect(remove.first).to_be_disabled()
        expect(remove.first).to_have_attribute("title", f"{USERNAME} is writing in this")
        expect(remove.first).to_have_attribute("data-held", USERNAME)
        expect(cut_off).to_have_count(1)
        expect(cut_off).to_have_attribute("title", f"{USERNAME} is writing in this")
        # (their own buttons are as they were)
        expect(ours.get_by_role("button", name="Remove Bequest").first).to_be_enabled()
        if SHOTS:
            theirs.screenshot(path=f"{SHOTS}/part-held.png")
        # the bequest beside it is taken out as ever
        expect(remove.nth(1)).to_be_enabled()
        remove.nth(1).click()
        expect(ours.get_by_label("Item", exact=True)).to_have_count(1)
        expect(ours.get_by_label("Item", exact=True)).to_have_value("a psalter")

        # the cursor leaves the box: the bequest can be removed again
        ours.get_by_label("Item", exact=True).first.blur()
        expect(remove.first).to_be_enabled()
        expect(remove.first).not_to_have_attribute("title", f"{USERNAME} is writing in this")
        expect(cut_off).to_have_count(0)
        remove.first.click()
        expect(ours.get_by_label("Item", exact=True)).to_have_count(0)
    finally:
        context.close()


def test_a_date_is_one_persons_whichever_of_its_boxes_they_write_in(logged_in: Page, data, browser, base_url):
    """Step 3.4: the boxes of a date write several keys of one value. With the cursor in any of them the whole date
    is that person's: to the other all of it is off, and marked once."""
    event = data.api.ok(
        "POST",
        "/api/Event",
        {"label": "The coronation", "text": "It happened", "when": {"type": "ExactDate", "year": 1500, "month": 3}},
    )["id"]
    ours = logged_in
    context, theirs = second_person(browser, base_url)
    try:
        for page in (ours, theirs):
            page.goto(f"/Event/{event}/edit")
            hydrated(page)
            expect(page.get_by_role("spinbutton", name="When Year")).to_have_value("1500")
        held = theirs.get_by_test_id("field-held")
        off = theirs.locator("[inert]")
        expect(held).to_have_count(0)

        ours.get_by_role("spinbutton", name="When Year").click()
        expect(held).to_have_count(1)
        expect(held).to_have_attribute("data-user", USERNAME)
        # (the year, and the boxes beside it that are other keys of the date)
        expect(off.get_by_role("spinbutton", name="When Year")).to_have_count(1)
        expect(off.get_by_role("spinbutton", name="When Day")).to_have_count(1)
        expect(off.get_by_label("When Month")).to_have_count(1)
        if SHOTS:
            theirs.screenshot(path=f"{SHOTS}/date-held.png")
        # to the next box of it: still theirs, and what is written arrives
        ours.get_by_role("spinbutton", name="When Day").click()
        ours.get_by_role("spinbutton", name="When Day").fill("2")
        expect(theirs.get_by_role("spinbutton", name="When Day")).to_have_value("2")
        expect(held).to_have_count(1)
        expect(off.get_by_role("spinbutton", name="When Year")).to_have_count(1)
        # (what is beside the date is anyone's)
        theirs.get_by_label("Text", exact=True).fill("It happened, they say")
        expect(ours.get_by_label("Text", exact=True)).to_have_value("It happened, they say")

        ours.get_by_role("spinbutton", name="When Day").blur()
        expect(held).to_have_count(0)
        expect(off.get_by_role("spinbutton", name="When Year")).to_have_count(0)
        theirs.get_by_role("spinbutton", name="When Year").fill("1501")
        expect(ours.get_by_role("spinbutton", name="When Year")).to_have_value("1501")
    finally:
        context.close()
