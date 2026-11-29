"""How expected a denied statement was (`pangloss_library`'s `Expectation`; the e2e project's `ClaimExpectation`,
citing a `Claim` and the claims it rests on): the section "How expected was it?" on a claim's page
(`itemSections.Expectations`), its "+" that opens the form of a new expectation with the claim filled in, one saved
shown with its chips, and "changed since cited" once what it rests on has changed."""

import re

from helpers import hydrated
from playwright.sync_api import Page, expect


def section(page: Page):
    return page.get_by_test_id("expectations-section")


def test_an_expectation_is_made_from_the_denied_claim_s_page_and_shown_there(logged_in: Page, deposition):
    page = logged_in
    # (a claim that is plainly asserted, of which no one has judged anything, has no section)
    page.goto(f"/Claim/{deposition.served}")
    hydrated(page)
    expect(page.get_by_role("heading", name=re.compile("Marie served the duke"))).to_be_visible()
    expect(section(page)).to_have_count(0)

    page.goto(f"/Claim/{deposition.absent}")
    hydrated(page)
    expect(section(page).locator("h2")).to_have_text("How expected was it?")
    expect(section(page).get_by_test_id("expectations-none")).to_be_visible()

    # "+" opens the form of a new expectation, the claim of the page in its `statement`
    section(page).get_by_test_id("expectation-add").click()
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_role("heading", name="New Claim expectation")).to_be_visible()
    expect(dialog.locator(f"[data-citation='{deposition.absent}']")).to_contain_text("Marie was not at the court")
    dialog.get_by_label("Label", exact=True).fill("Marie was expected at court")
    dialog.get_by_role("radiogroup", name="How expected").get_by_role("radio", name="likely", exact=True).click()
    dialog.get_by_role("radiogroup", name="How the expectation failed").get_by_role("radio", name="exception", exact=True).click()
    dialog.get_by_label("Note", exact=True).fill("She was ill that winter")
    dialog.get_by_role("button", name="Save").click()
    expect(dialog).to_have_count(0)

    # Saved, it is shown in the section: its chip, the step, how it failed, the note
    [made] = [x for x in deposition.api.ok("GET", f"/api/expectations/Claim/{deposition.absent}")["expectations"]]
    row = section(page).locator(f"[data-testid='expectation'][data-id='{made['id']}']")
    expect(row.get_by_role("link", name=re.compile("Marie was expected at court"))).to_have_attribute(
        "href", f"/ClaimExpectation/{made['id']}"
    )
    expect(row.get_by_test_id("expectation-how")).to_have_attribute("data-how", "likely")
    expect(row.get_by_test_id("expectation-defeated")).to_have_text("It held, and this was the exception")
    expect(row.get_by_test_id("expectation-note")).to_have_text("She was ill that winter")
    expect(section(page).get_by_test_id("expectations-none")).to_have_count(0)


def test_what_an_expectation_rests_on_is_chips_and_a_change_to_it_is_said(logged_in: Page, deposition):
    page = logged_in
    api = deposition.api
    made = api.ok(
        "POST",
        "/api/ClaimExpectation",
        {
            "label": "Expected at court",
            "statement": {"type": "Claim", "id": deposition.absent},
            "grounds": [{"type": "Claim", "id": deposition.served}],
            "howExpected": "expected",
        },
    )["id"]
    page.goto(f"/Claim/{deposition.absent}")
    hydrated(page)
    row = section(page).locator(f"[data-testid='expectation'][data-id='{made}']")
    ground = row.get_by_test_id("expectation-ground")
    expect(ground.get_by_role("link", name=re.compile("Marie served the duke"))).to_have_attribute(
        "href", f"/Claim/{deposition.served}"
    )
    expect(row.get_by_test_id("expectation-defeated")).to_have_text("No reason given")
    expect(row.get_by_test_id("expectation-changed")).to_have_count(0)

    # What it rests on is changed (the change acknowledged, as the form asks): the expectation says so, and the ground
    edit = api.ok("GET", f"/api/Affidavit/{deposition.affidavit}/edit")
    edit["claims"][0]["text"] = "She served the duchess that year"
    status, result = api.send(
        "PUT",
        f"/api/Affidavit/{deposition.affidavit}?acknowledge_citations=changes",
        edit,
        headers={"If-Match": "*"},
    )
    assert status < 300, result
    page.reload()
    hydrated(page)
    expect(row.get_by_test_id("expectation-changed")).to_have_text("What it cites has changed since it was judged")
    expect(row.get_by_test_id("expectation-ground-changed")).to_have_text("changed since cited")
