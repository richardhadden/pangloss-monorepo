"""The page of one type: where it is, its labels, its switch, and what has it"""

import re

from helpers import expand_nav, hydrated
from playwright.sync_api import Page, expect

PATH = "RoleType"


def open_type(page: Page, stack, label: str) -> None:
    page.goto(f"/{PATH}/{stack.type_id(label)}")
    hydrated(page)


def test_the_path_leads_up_the_hierarchy(page: Page, types):
    open_type(page, types, "Secretary")
    path = page.get_by_role("navigation", name="Path")
    expect(path).to_have_text("All›Clerk›Secretary")
    path.get_by_role("link", name="Clerk").click()
    page.wait_for_url(f"**/{PATH}/{types.type_id('Clerk')}")
    expect(page.get_by_role("navigation", name="Path")).to_have_text("All›Clerk")


def test_the_subtypes_are_listed_with_what_is_below_them(page: Page, data):
    open_type(page, data, "Clerk")
    subtypes = page.locator("section").filter(has_text="Subtypes").first
    expect(subtypes.get_by_role("listitem")).to_contain_text("0 subtypes · 1 entities")
    subtypes.get_by_role("link", name="Secretary", exact=True).click()
    page.wait_for_url(f"**/{PATH}/{data.type_id('Secretary')}")


def test_the_entities_of_a_type_include_those_of_its_subtypes(page: Page, data):
    open_type(page, data, "Clerk")
    expect(
        page.get_by_role("heading", name="Entities with this type (1)")
    ).to_be_visible()
    expect(page.get_by_role("link", name="Maximilian's secretary")).to_be_visible()
    page.get_by_label("including subtypes").uncheck()
    expect(
        page.get_by_role("heading", name="Entities with this type (0)")
    ).to_be_visible()
    expect(page.get_by_role("link", name="Maximilian's secretary")).to_have_count(0)
    page.get_by_label("including subtypes").check()
    expect(page.get_by_role("link", name="Maximilian's secretary")).to_be_visible()


def test_an_entity_links_to_its_page(page: Page, data):
    open_type(page, data, "Secretary")
    page.get_by_role("link", name="Maximilian's secretary").click()
    page.wait_for_url(f"**/Role/{data.secretary_role}")


def test_more_entities_are_shown_a_page_at_a_time(page: Page, data):
    advisor = data.type_id("Advisor")
    for n in range(52):
        data.api.ok(
            "POST",
            "/api/Role",
            {
                "label": f"Advisor {n:02}",
                "has_type": [{"type": "RoleType", "id": advisor}],
            },
        )
    open_type(page, data, "Advisor")
    expect(
        page.get_by_role("heading", name="Entities with this type (53)")
    ).to_be_visible()
    items = (
        page.locator("section")
        .filter(has_text="Entities with this type")
        .get_by_role("listitem")
    )
    expect(items).to_have_count(50)
    page.get_by_role("button", name="Show more").click()
    expect(items).to_have_count(53)
    expect(page.get_by_role("button", name="Show more")).to_have_count(0)


def test_not_logged_in_nothing_can_be_changed(page: Page, types):
    open_type(page, types, "Secretary")
    expect(page.get_by_role("button", name="Edit labels")).to_have_count(0)
    expect(
        page.get_by_role("checkbox", name="Also a concrete entity", exact=False)
    ).to_be_disabled()


def test_the_labels_are_edited_in_each_language(logged_in: Page, types):
    page = logged_in
    open_type(page, types, "Secretary")
    labels = page.locator("section").filter(has_text="Labels")
    expect(labels).to_contain_text("(not translated: the default is shown)")
    page.get_by_role("button", name="Edit labels").click()
    page.get_by_label("default").fill("Chief secretary")
    page.get_by_label("de", exact=True).fill("Sekretär")
    page.get_by_label("description").fill("Writes the letters")
    page.get_by_role("button", name="Save").click()
    expect(labels.get_by_text("Sekretär")).to_be_visible()
    expect(labels).to_contain_text("Chief secretary")
    expect(labels).to_contain_text("Writes the letters")
    # (the API has it: and the tree, which is by label, shows it)
    secretary = types.admin().ok(
        "GET", f"/api/typology/RoleType/{types.type_id('Chief secretary')}"
    )
    assert secretary["labels"] == {"de": "Sekretär"}
    expect(page.get_by_role("navigation", name="Path")).to_contain_text(
        "Chief secretary"
    )


def test_what_is_being_typed_into_the_labels_is_not_lost_to_a_change_of_language_or_of_the_type(
    logged_in: Page, types
):
    """The boxes are given the type's labels once, when the form is opened. Until 2026-11-10 they were given them
    again whenever the language changed (their placeholder is words) and whenever the type did (the page follows the
    live feed), and what had been typed was gone"""
    page = logged_in
    open_type(page, types, "Secretary")
    page.get_by_role("button", name="Edit labels").click()
    form = page.locator("form").filter(has=page.locator('input[name="label"]'))
    default, german, description = (
        form.locator('input[name="label"]'),
        form.locator('input[name="label_de"]'),
        form.locator('textarea[name="description"]'),
    )
    default.fill("Chief secretary")
    german.fill("Sekretär")
    description.fill("Writes the letters")

    expand_nav(page)
    page.get_by_role("button", name="Deutsch").click()
    expect(page.locator("html")).to_have_attribute("lang", "de")
    expect(german).to_have_attribute("placeholder", re.compile(r"^(?!\(not translated\)).+"))
    expect(german).to_have_value("Sekretär")
    expect(default).to_have_value("Chief secretary")
    expect(description).to_have_value("Writes the letters")
    page.get_by_role("button", name="English").click()
    expect(page.locator("html")).to_have_attribute("lang", "en")

    # (someone else changes the type meanwhile: the page hears of it, and the form keeps what is being typed)
    id = types.type_id("Secretary")
    status, result = types.admin().send(
        "PATCH", f"/api/typology/RoleType/{id}", {"description": "Changed by someone else"}
    )
    assert status < 300, result
    page.wait_for_timeout(1500)
    expect(german).to_have_value("Sekretär")
    expect(default).to_have_value("Chief secretary")
    expect(description).to_have_value("Writes the letters")


def test_cancelling_an_edit_changes_nothing(logged_in: Page, types):
    page = logged_in
    open_type(page, types, "Secretary")
    page.get_by_role("button", name="Edit labels").click()
    page.get_by_label("default").fill("Something else")
    page.get_by_role("button", name="Cancel").click()
    expect(page.get_by_role("button", name="Edit labels")).to_be_visible()
    assert types.type_id("Secretary")


def test_switching_a_type_on_makes_it_usable_as_the_other_class(logged_in: Page, data):
    page = logged_in
    secretary = data.type_id("Secretary")
    maximilian = {"label": "Test", "has_role": [{"type": "Role", "id": secretary}]}
    status, _ = data.api.send("POST", "/api/Person", maximilian)
    assert status >= 400  # (not yet a Role)
    open_type(page, data, "Secretary")
    switch = page.get_by_role("checkbox", name="Also a concrete entity", exact=False)
    expect(switch).not_to_be_checked()
    switch.click()  # (the page sets it from what the server says, so a check does not stay at once)
    expect(switch).to_be_checked()
    status, _ = data.api.send("POST", "/api/Person", maximilian)
    assert status < 300
    # (as a Role it has a page of its own, which is its page as a type)
    page.goto(f"/Role/{secretary}")
    expect(page.get_by_role("navigation", name="Path")).to_have_text(
        "All›Clerk›Secretary"
    )


def test_a_type_that_is_used_as_the_other_class_cannot_be_switched_off(
    logged_in: Page, data
):
    page = logged_in
    secretary = data.type_id("Secretary")
    data.api.ok("PUT", f"/api/typology/RoleType/{secretary}/concrete", {"on": True})
    data.api.ok(
        "POST",
        "/api/Person",
        {"label": "Test", "has_role": [{"type": "Role", "id": secretary}]},
    )
    open_type(page, data, "Secretary")
    switch = page.get_by_role("checkbox", name="Also a concrete entity", exact=False)
    expect(switch).to_be_checked()
    switch.click()
    expect(page.get_by_role("alert")).to_contain_text("Test")
    expect(switch).to_be_checked()


def test_a_type_that_is_also_an_entity_with_types_is_not_offered_its_own_line_as_its_type(logged_in: Page, types):
    """`RoleType` is also a `Role`, which has types: on the form of a type the search for its type finds the types
    beside it, not itself (nothing is related to itself: the form of an entity never offers that entity), nor what is
    above or below it (the typology's module says: `notOffered`). A write that says it all the same is refused by the
    typology: its live tests"""
    page = logged_in
    page.goto(f"/{PATH}/{types.type_id('Secretary')}/edit")
    hydrated(page)
    box = page.get_by_role("combobox").first
    options = page.get_by_role("option")
    box.fill("r")
    expect(options.filter(has_text="Advisor")).to_have_count(1)
    expect(options.filter(has_text="Secretary")).to_have_count(0)
    expect(options.filter(has_text="Clerk")).to_have_count(0)

    page.goto(f"/{PATH}/{types.type_id('Clerk')}/edit")
    hydrated(page)
    box = page.get_by_role("combobox").first
    box.fill("r")
    expect(options.filter(has_text="Advisor")).to_have_count(1)
    expect(options.filter(has_text="Secretary")).to_have_count(0)
    expect(options.filter(has_text="Clerk")).to_have_count(0)
