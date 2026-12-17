"""Companion documents (implementation_docs/companion-documents.md): the dialog that makes a noble from a charter's form
offers a charter of its own, of the same archive, saying what the noble is called; made with the noble if it is
filled in, in one request, and not if it is not"""

import re

from helpers import hydrated
from playwright.sync_api import Page, expect


def charters(data) -> list[dict]:
    return data.api.ok("GET", "/api/Charter")["results"]


def open_dialog(page: Page, archive: str):
    page.goto("/Charter/new")
    hydrated(page)
    page.get_by_label("Archive", exact=True).fill(archive)
    page.get_by_role("button", name="Make a new one").click()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_be_visible()
    return dialog


def test_a_noble_made_in_a_charter_is_made_with_a_charter_of_its_naming(logged_in: Page, data):
    page = logged_in
    before = len(charters(data))
    dialog = open_dialog(page, "Durham")
    companion = dialog.locator('[data-companion="naming"]')
    expect(companion).to_be_visible()
    # (the archive of the charter behind, and the new noble in the clause, as its name is typed)
    expect(companion.get_by_label("Archive", exact=True)).to_have_value("Durham")
    dialog.get_by_label("Label", exact=True).first.fill("Ralph Neville")
    expect(companion).to_contain_text("Ralph Neville")
    companion.get_by_label("First name", exact=True).fill("Ralph")
    expect(companion.get_by_label("Label", exact=True).nth(1)).to_have_value("Ralph Neville is called Ralph")
    dialog.get_by_role("button", name="Save").click()
    expect(dialog).to_be_hidden()

    # (the noble is chosen in the charter behind; the companion is a charter of its own)
    expect(page.get_by_text("Ralph Neville", exact=True)).to_be_visible()
    expect(page.get_by_role("button", name=re.compile("Dismiss: Noble “Ralph Neville” created, with Charter"))).to_be_visible()
    made = [c for c in charters(data) if c["label"] == "Durham: Ralph Neville is called Ralph"]
    assert len(made) == 1
    assert len(charters(data)) == before + 1
    stored = data.api.ok("GET", f"/api/Charter/{made[0]['id']}")
    noble = stored["clauses"][0]["named"]
    assert noble["label"] == "Ralph Neville"
    assert data.api.ok("GET", f"/api/Noble/{noble['id']}")["label"] == "Ralph Neville"


def test_a_noble_with_nothing_filled_in_under_it_is_made_alone(logged_in: Page, data):
    page = logged_in
    before = len(charters(data))
    dialog = open_dialog(page, "York")
    dialog.get_by_label("Label", exact=True).first.fill("Joan Beaufort")
    dialog.get_by_role("button", name="Save").click()
    expect(dialog).to_be_hidden()
    expect(page.get_by_text("Joan Beaufort", exact=True)).to_be_visible()
    assert len(charters(data)) == before


def test_the_page_of_a_new_noble_offers_its_charter_with_the_archive_to_be_given(logged_in: Page, data):
    page = logged_in
    page.goto("/Noble/new")
    hydrated(page)
    companion = page.locator('[data-companion="naming"]')
    expect(companion).to_be_visible()
    expect(companion.get_by_label("Archive", exact=True)).to_have_value("")
    page.get_by_label("Label", exact=True).first.fill("Cecily Neville")
    companion.get_by_label("First name", exact=True).fill("Cecily")
    companion.get_by_label("Archive", exact=True).fill("Raby")
    page.get_by_role("button", name="Save").click()
    expect(page.get_by_role("heading", name="Cecily Neville")).to_be_visible()
    assert [c["label"] for c in charters(data) if c["label"].startswith("Raby")] == ["Raby: Cecily Neville is called Cecily"]


def test_a_noble_that_exists_is_given_a_charter_of_its_naming_from_its_page(logged_in: Page, data):
    """The link in the console of a noble's page (a companion of an entity that exists): the charter's new form, with
    its clause and the noble in it; the archive (copied only from a charter behind) is to be given"""
    page = logged_in
    noble = data.api.ok("POST", "/api/Noble", {"label": "Ralph Neville"})["id"]
    page.goto(f"/Noble/{noble}")
    hydrated(page)
    link = page.get_by_role("link", name=re.compile("^New Charter with "))
    expect(link).to_have_count(1)
    link.click()
    page.wait_for_url(re.compile(r"/Charter/new\?companion=naming&for=Noble&id="))
    hydrated(page)
    main = page.locator("main")
    # (the clause is there, the noble in it as a chip, its label asked of the API)
    expect(main.get_by_label("First name", exact=True)).to_be_visible()
    expect(main.locator('[data-type-info="Noble"]').first).to_be_visible()
    expect(main).to_contain_text("Ralph Neville")
    expect(main.get_by_label("Archive", exact=True)).to_have_value("")
    main.get_by_label("Archive", exact=True).fill("Durham")
    main.get_by_label("First name", exact=True).fill("Ralph")
    page.get_by_role("button", name="Save", exact=True).click()
    expect(page.get_by_role("heading", name="Durham: Ralph Neville is called Ralph")).to_be_visible()
    made = [c for c in charters(data) if c["label"] == "Durham: Ralph Neville is called Ralph"]
    assert len(made) == 1
    stored = data.api.ok("GET", f"/api/Charter/{made[0]['id']}")
    assert stored["clauses"][0]["named"]["id"] == noble


def test_the_link_to_a_companion_is_for_someone_logged_in_and_only_where_there_is_one(page: Page, data):
    noble = data.api.ok("POST", "/api/Noble", {"label": "Joan Beaufort"})["id"]
    page.goto(f"/Noble/{noble}")
    hydrated(page)
    expect(page.get_by_role("heading", name="Joan Beaufort")).to_be_visible()
    expect(page.get_by_role("link", name=re.compile("^New Charter with "))).to_have_count(0)
    # (a person's class has no companion: no such link, whoever reads it)
    page.goto(f"/Person/{data.marie}")
    hydrated(page)
    expect(page.get_by_role("link", name=re.compile(r"^New \w+ with "))).to_have_count(0)


# --- a companion whose part holds the new entity through a wrapper (companion-documents.md, "Through wrappers") ------


def households(data) -> list[dict]:
    return data.api.ok("GET", "/api/Household")["results"]


def test_a_steward_is_made_with_a_household_office_holding_them_through_a_posting(logged_in: Page, data):
    """The steward's new page offers the household's office (`Steward`'s companion), the steward in its `Posting`, a
    reified relation with a title of its own: the posting is given, with the new steward in it as a chip, and its
    title is the user's to fill in; saved, the server puts the steward inside the posting"""
    page = logged_in
    before = len(households(data))
    page.goto("/Steward/new")
    hydrated(page)
    companion = page.locator('[data-companion="appointment"]')
    expect(companion).to_be_visible()
    page.get_by_label("Label", exact=True).first.fill("Hugh of Ely")
    # (the steward in the posting, as a chip: no search for one)
    expect(companion.locator('[data-type-info="Posting"]').first).to_be_visible()
    expect(companion.locator('[data-type-info="Steward"]').first).to_be_visible()
    expect(companion).to_contain_text("Hugh of Ely")
    expect(companion.get_by_role("combobox", name=re.compile("^Find Steward"))).to_have_count(0)
    companion.get_by_label("Title", exact=True).fill("Steward of the household")
    companion.get_by_label("Duties", exact=True).fill("the accounts")
    with page.expect_response(
        lambda response: response.request.method == "POST" and response.url.endswith("/api/Steward/with-companions")
    ) as answer:
        page.get_by_role("button", name="Save", exact=True).click()
    assert answer.value.ok, answer.value.text()
    expect(page.get_by_role("heading", name="Hugh of Ely")).to_be_visible()
    steward = page.url.rstrip("/").split("/")[-1]

    made = households(data)
    assert len(made) == before + 1
    household = data.api.ok("GET", f"/api/Household/{answer.value.json()['companions'][0]['id']}")
    office = household["offices"][0]
    assert office["duties"] == "the accounts"
    assert (office["holder"]["type"], office["holder"]["title"]) == ("Posting", "Steward of the household")
    assert [(each["type"], each["id"]) for each in office["holder"]["target"]] == [("Steward", steward)]


def test_a_refusal_of_the_server_inside_a_companion_is_shown_at_its_field_in_the_companion(logged_in: Page, data):
    """An office whose duties are "none" is refused by its `@before_create`, at `duties`: the 422 names its place under
    the companion (`loc`: body, companions, 0, document, offices, 0, duties), and the form shows it there; nothing is
    made, neither the steward nor the household"""
    page = logged_in
    before = len(households(data))
    page.goto("/Steward/new")
    hydrated(page)
    companion = page.locator('[data-companion="appointment"]')
    page.get_by_label("Label", exact=True).first.fill("Walter the Idle")
    companion.get_by_label("Title", exact=True).fill("Under-steward")
    companion.get_by_label("Duties", exact=True).fill("none")
    with page.expect_response(
        lambda response: response.request.method == "POST" and response.url.endswith("/api/Steward/with-companions")
    ) as answer:
        page.get_by_role("button", name="Save", exact=True).click()
    assert answer.value.status == 422, answer.value.text()
    detail = answer.value.json()["detail"]
    assert [each["loc"] for each in detail] == [["body", "companions", 0, "document", "offices", 0, "duties"]], detail

    # (in the companion, at its field; the page is still the new steward's)
    # (the innermost row marked: that of the duties)
    problem = companion.locator("[data-problem]:not(:has([data-problem]))")
    expect(problem).to_have_count(1)
    expect(problem.get_by_label("Duties", exact=True)).to_be_visible()
    expect(page.get_by_text("An office has duties").first).to_be_visible()
    expect(page).to_have_url(re.compile(r"/Steward/new$"))
    assert len(households(data)) == before
    assert not [s for s in data.api.ok("GET", "/api/Steward")["results"] if s["label"] == "Walter the Idle"]
