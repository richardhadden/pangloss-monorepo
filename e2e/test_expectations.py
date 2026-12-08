"""How expected a denied statement was (`pangloss_library`'s `Expectation`; the e2e project's `ClaimExpectation`,
citing a `Claim` and the claims it rests on): the section "How expected was it?" on a claim's page
(`itemSections.Expectations`), its "+" that opens the form of a new expectation with the claim filled in, one saved
shown with its chips, and "changed since cited" once what it rests on has changed. And what the data rules out with
nobody judging (the guard of feasibility; the project's `Demise`, marked, and `HappeningExpectation`): "Suggested:
impossible" on a denied voyage after a demise, its reason in words with the person and the demise as chips, "Judge as
suggested" opening the form filled in; and "New evidence since this was judged" when a demise is recorded after an
expectation was written. And what a rule of the project suggests (`ExpectedWith`, derived from an `Enlistment`):
"Suggested: expected", its fact (the class, the recruit and the company) and the enlistment as chips, the ailment that
defeats it, and "Judge as suggested" filling in how it failed. And expectations seen from elsewhere (step 8.5): on
Hugo's page, "Expected, and not there", the muster as the rule suggests it; on the obituary's page, for someone logged
in, the notice of the voyage that could not have happened, which the obituary denies."""

import re

from conftest import exact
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
    # (each choice by its name, what it means, never the value that is stored)
    expect(dialog.get_by_role("radiogroup", name="How the expectation failed").get_by_role("radio")).to_have_text(
        ["What it rested on did not hold", "It held, and this was the exception", "No reason given"]
    )
    expect(dialog.get_by_role("radiogroup", name="How expected").get_by_role("radio")).to_have_text(
        ["Impossible", "Unlikely", "Possible", "Likely", "Expected"]
    )
    dialog.get_by_role("radiogroup", name="How expected").get_by_role("radio", name="Likely", exact=True).click()
    dialog.get_by_role("radiogroup", name="How the expectation failed").get_by_role("radio", name="It held, and this was the exception", exact=True).click()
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


def test_what_the_data_rules_out_is_suggested_with_its_reason_and_taken_into_the_form(logged_in: Page, obituary):
    page = logged_in
    page.goto(f"/Voyage/{obituary.voyage}")
    hydrated(page)
    expect(section(page).get_by_test_id("expectations-none")).to_be_visible()

    # "Suggested: impossible": Marie sailed after her demise, by every reading of the dates
    suggested = section(page).get_by_test_id("expectation-proposal")
    expect(suggested).to_have_attribute("data-how", "impossible")
    expect(suggested).to_contain_text("Suggested")
    expect(suggested.get_by_test_id("expectation-how")).to_have_text("impossible")
    reason = suggested.get_by_test_id("expectation-reason")
    expect(reason).to_have_attribute("data-when", "after")
    expect(reason.get_by_role("link", name=re.compile("Marie of Burgundy"))).to_have_attribute(
        "href", f"/Person/{obituary.marie}"
    )
    expect(reason.get_by_test_id("expectation-ground").get_by_role("link", name=re.compile("Marie dies"))).to_have_attribute(
        "href", f"/Demise/{obituary.demise}"
    )
    expect(reason).to_contain_text("nothing after")
    expect(reason).to_contain_text("this is later, by every reading of the dates")

    # "Judge as suggested" opens the form with the voyage, the step and the demise filled in
    suggested.get_by_test_id("expectation-take").click()
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_role("heading", name="New Happening expectation")).to_be_visible()
    expect(dialog.locator(f"[data-citation='{obituary.voyage}']")).to_contain_text("Marie sails to England")
    expect(dialog.locator(f"[data-citation='{obituary.demise}']")).to_contain_text("Marie dies")
    expect(
        dialog.get_by_role("radiogroup", name="How expected").get_by_role("radio", name="Impossible", exact=True)
    ).to_be_checked()
    dialog.get_by_label("Label", exact=True).fill("Marie could not have sailed")
    dialog.get_by_role("button", name="Save").click()
    expect(dialog).to_have_count(0)

    [made] = obituary.api.ok("GET", f"/api/expectations/Voyage/{obituary.voyage}")["expectations"]
    assert (made["howExpected"], [g["id"] for g in made["grounds"]], made["newEvidence"]) == (
        "impossible",
        [obituary.demise],
        False,
    )
    row = section(page).locator(f"[data-testid='expectation'][data-id='{made['id']}']")
    expect(row.get_by_test_id("expectation-how")).to_have_attribute("data-how", "impossible")
    expect(row.get_by_test_id("expectation-new-evidence")).to_have_count(0)


def test_a_demise_recorded_after_an_expectation_was_written_is_new_evidence(logged_in: Page, data):
    page = logged_in
    api = data.api
    marie = {"type": "Person", "id": data.marie}
    told = api.ok(
        "POST",
        "/api/Obituary?detail=true",
        {
            "label": "Not to England",
            "told": [
                {
                    "type": "Not",
                    "contents": [{"type": "Voyage", "label": "Marie sails to England", "when": exact(1490), "voyager": marie}],
                }
            ],
        },
    )
    voyage = told["told"][0]["contents"][0]["id"]
    made = api.ok(
        "POST",
        "/api/HappeningExpectation",
        {"label": "Expected to sail", "statement": {"type": "Voyage", "id": voyage}, "grounds": [], "howExpected": "likely"},
    )["id"]
    page.goto(f"/Voyage/{voyage}")
    hydrated(page)
    row = section(page).locator(f"[data-testid='expectation'][data-id='{made}']")
    expect(row).to_be_visible()
    expect(row.get_by_test_id("expectation-new-evidence")).to_have_count(0)
    expect(section(page).get_by_test_id("expectation-proposal")).to_have_count(0)

    # (her demise, recorded later: it counts at once)
    api.ok(
        "POST",
        "/api/Obituary",
        {
            "label": "Obituary of Marie",
            "told": [{"type": "Demise", "label": "Marie dies", "when": exact(1482, 3, 27), "deceased": marie}],
        },
    )
    page.reload()
    hydrated(page)
    expect(row.get_by_test_id("expectation-new-evidence")).to_have_text("New evidence since this was judged")
    expect(section(page).get_by_test_id("expectation-proposal")).to_have_attribute("data-how", "impossible")


def test_a_rule_s_suggestion_shows_its_fact_and_what_defeats_it_as_chips_and_is_taken_into_the_form(
    logged_in: Page, muster
):
    page = logged_in
    page.goto(f"/Muster/{muster.muster}")
    hydrated(page)

    # "Suggested: expected", by the project's rule: Hugo enlisted in the company; his ailment defeats it
    suggested = section(page).get_by_test_id("expectation-proposal")
    expect(suggested).to_have_attribute("data-how", "expected")
    expect(suggested.get_by_test_id("expectation-how")).to_have_text("expected")
    expect(suggested.get_by_test_id("expectation-proposal-defeated")).to_have_text("It held, and this was the exception")
    reasons = suggested.get_by_test_id("expectation-reason")
    expect(reasons).to_have_count(2)
    by_rule = suggested.locator("[data-testid='expectation-reason'][data-when='expects']")
    expect(by_rule.get_by_role("link", name="Person Hugo", exact=True)).to_have_attribute("href", f"/Person/{muster.hugo}")
    expect(by_rule.get_by_test_id("expectation-reason-class")).to_have_text("Expected with")
    expect(by_rule.get_by_role("link", name="Group The company", exact=True)).to_have_attribute(
        "href", f"/Group/{muster.company}"
    )
    expect(
        by_rule.get_by_test_id("expectation-ground").get_by_role("link", name=re.compile("Hugo enlists"))
    ).to_have_attribute("href", f"/Enlistment/{muster.enlistment}")
    # (the muster, on 1 June 1488, lies within the year of the enlistment: no doubt of the dates)
    expect(by_rule.get_by_test_id("expectation-reason-uncertain")).to_have_count(0)
    defeated = suggested.locator("[data-testid='expectation-reason'][data-when='defeated_by']")
    expect(defeated.get_by_test_id("expectation-reason-defeated")).to_have_text("defeated by")
    expect(
        defeated.get_by_test_id("expectation-ground").get_by_role("link", name=re.compile("Hugo ill"))
    ).to_have_attribute("href", f"/Ailment/{muster.ailment}")

    # "Judge as suggested": the step, the enlistment and how it failed filled in
    suggested.get_by_test_id("expectation-take").click()
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_role("heading", name="New Happening expectation")).to_be_visible()
    expect(dialog.locator(f"[data-citation='{muster.enlistment}']")).to_contain_text("Hugo enlists")
    expect(dialog.locator(f"[data-citation='{muster.ailment}']")).to_have_count(0)
    expect(
        dialog.get_by_role("radiogroup", name="How expected").get_by_role("radio", name="Expected", exact=True)
    ).to_be_checked()
    expect(
        dialog.get_by_role("radiogroup", name="How the expectation failed").get_by_role("radio", name="It held, and this was the exception", exact=True)
    ).to_be_checked()
    dialog.get_by_label("Label", exact=True).fill("Hugo was expected at the muster")
    dialog.get_by_role("button", name="Save").click()
    expect(dialog).to_have_count(0)

    [made] = muster.api.ok("GET", f"/api/expectations/Muster/{muster.muster}")["expectations"]
    assert (made["howExpected"], made["howDefeated"], [g["id"] for g in made["grounds"]], made["newEvidence"]) == (
        "expected",
        "exception",
        [muster.enlistment],
        False,
    )
    row = section(page).locator(f"[data-testid='expectation'][data-id='{made['id']}']")
    expect(row.get_by_test_id("expectation-defeated")).to_have_text("It held, and this was the exception")


def test_an_entity_s_page_lists_what_it_was_expected_at_and_was_not(page: Page, muster):
    """(read by someone logged out: what is published is open)"""
    page.goto(f"/Person/{muster.hugo}")
    hydrated(page)
    absences = page.get_by_test_id("absences-section")
    expect(absences.locator("h2")).to_have_text("Expected, and not there")
    row = absences.locator(f"[data-testid='absence'][data-id='{muster.muster}']")
    expect(absences.get_by_test_id("absence")).to_have_count(1)
    expect(
        row.get_by_test_id("absence-statement").get_by_role("link", name=re.compile("Muster of the company, with Hugo"))
    ).to_have_attribute("href", f"/Muster/{muster.muster}")
    expect(row.get_by_test_id("expectation-how")).to_have_attribute("data-how", "expected")
    expect(row.get_by_test_id("absence-whose")).to_have_text("suggested")
    expect(row.get_by_test_id("absence-others").get_by_role("link", name="Group The company", exact=True)).to_have_attribute(
        "href", f"/Group/{muster.company}"
    )

    # (judged by a person, below likely: no longer an absence of note)
    muster.api.ok(
        "POST",
        "/api/HappeningExpectation",
        {
            "label": "Hugo was ill: not expected",
            "statement": {"type": "Muster", "id": muster.muster},
            "grounds": [],
            "howExpected": "unlikely",
        },
    )
    page.reload()
    hydrated(page)
    expect(page.get_by_role("heading", name=re.compile("Hugo"))).to_be_visible()
    expect(page.get_by_test_id("absences-section")).to_have_count(0)


def test_a_document_that_denies_what_could_not_have_happened_asks_whether_it_is_worth_recording(
    logged_in: Page, obituary
):
    page = logged_in
    page.goto(f"/Obituary/{obituary.obituary}")
    hydrated(page)
    notice = page.get_by_test_id("impossible-denials")
    expect(notice.get_by_test_id("impossible-denials-heading")).to_have_text("This document denies what could not have happened anyway")
    denial = notice.locator(f"[data-testid='impossible-denial'][data-id='{obituary.voyage}']")
    expect(denial).to_contain_text("Impossible because")
    expect(
        denial.get_by_test_id("impossible-denial-statement").get_by_role("link", name=re.compile("Marie sails to England"))
    ).to_have_attribute("href", f"/Voyage/{obituary.voyage}")
    reason = denial.get_by_test_id("expectation-reason")
    expect(reason).to_have_attribute("data-when", "after")
    expect(reason.get_by_role("link", name=re.compile("Marie of Burgundy"))).to_have_attribute(
        "href", f"/Person/{obituary.marie}"
    )
    expect(reason.get_by_role("link", name=re.compile("Marie dies"))).to_have_attribute("href", f"/Demise/{obituary.demise}")
    # (on the voyage's own page too: it is the document that denies it)
    page.goto(f"/Voyage/{obituary.voyage}")
    hydrated(page)
    expect(page.get_by_test_id("impossible-denial")).to_have_count(1)

    # (not for someone logged out: a prompt to whoever reviews it)
    page.context.clear_cookies()
    page.goto(f"/Obituary/{obituary.obituary}")
    hydrated(page)
    expect(page.get_by_role("heading", name=re.compile("Obituary of Marie"))).to_be_visible()
    expect(page.get_by_test_id("impossible-denials")).to_have_count(0)
