"""Two people, each in a browser of their own, in the edit form of one item (implementation_docs/live-editing-plan.md,
stage 2): parts added and removed, what is in them, an entity chosen, and a label worked out from it all, each seen by
the other as it is made, and saved by one for both. (Two tabs of one person, a version saved underneath, leaving and
kept drafts are in `test_editing.py`)"""

from conftest import OTHER_PASSWORD, OTHER_USERNAME
from helpers import hydrated, room_saved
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

        # the other saves: all of it, as one version in their name; the first is told, and has nothing left to save
        with room_saved(theirs):
            theirs.get_by_role("button", name="Save", exact=True).click()
        theirs.wait_for_url(f"**/Will/{will}")
        expect(ours.get_by_role("status").filter(has_text=f"saved by {OTHER_USERNAME}")).to_be_visible()
        expect(ours.get_by_role("button", name="Save", exact=True)).to_be_disabled()
        expect(ours.get_by_label("Item", exact=True)).to_have_value("a book of hours")
        stored = data.api.ok("GET", f"/api/Will/{will}")
        assert stored["label"] == left
        assert [(b["item"], b["recipient"]["id"]) for b in stored["bequests"]] == [("a book of hours", data.maximilian)]
        assert stored["meta"]["updatedBy"] == OTHER_USERNAME
    finally:
        context.close()
