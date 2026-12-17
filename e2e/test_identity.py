"""What an entity is said to be the same as (the interface module of `pangloss_library`; implementation_docs/entity-identity.md,
part 2): a section above its contents, from the statements that have an `IdentityClaim()` relation."""

import os
import re
from types import SimpleNamespace

import pytest
from conftest import forget
from helpers import add_filter, box, hydrated, outside_similar
from playwright.sync_api import Page, expect


@pytest.fixture
def claims(data) -> SimpleNamespace:
    """Maximilian is said to be the same as Charles in two ledgers (once with a reason) and, in one of them, said not
    to be; an alias (a document of its own) says he is the same as Marie; and a ledger denies that Marie is Charles"""
    forget("PGMerge", "PGMergeMove")
    api = data.api

    def person(id: str) -> dict:
        return {"type": "Person", "id": id}

    def same(label: str, one: str, other: str, **more) -> dict:
        return {"type": "SameEntity", "label": label, "target": [person(one), person(other)], **more}

    first = api.ok(
        "POST",
        "/api/Ledger",
        {
            "label": "Ledger of Ghent",
            "entries": [
                same("Max is Charles", data.maximilian, data.charles, argument="The same seal"),
                {"type": "Denied", "contents": [same("Max is not Charles", data.maximilian, data.charles)]},
            ],
        },
    )["id"]
    api.ok("POST", "/api/Ledger", {"label": "Ledger of Bruges", "entries": [same("Max is Charles again", data.charles, data.maximilian)]})
    api.ok(
        "POST",
        "/api/Ledger",
        {"label": "Ledger of Lille", "entries": [{"type": "Denied", "contents": [same("Marie is not Charles", data.marie, data.charles)]}]},
    )
    alias = api.ok("POST", "/api/Alias", {"label": "Max alias Marie", "entities": [person(data.maximilian), person(data.marie)]})["id"]
    return SimpleNamespace(**{**vars(data), "first": first, "alias": alias})


def other(section, id: str, spaces: str = ""):
    return section.locator(f"[data-testid='identity-context'][data-spaces='{spaces}'] [data-testid='identity-other'][data-id='{id}']")


def test_an_entity_page_lists_what_it_is_said_to_be_the_same_as(page: Page, claims):
    page.goto(f"/Person/{claims.maximilian}")
    section = page.get_by_test_id("identity-section")
    # Said plainly: Charles (by two statements held in ledgers) and Marie (by a document of its own)
    plain = section.locator("[data-testid='identity-context'][data-spaces='']")
    expect(plain).to_contain_text("Said to be the same as")
    charles = other(section, claims.charles)
    expect(charles.get_by_role("link", name=re.compile("Charles the Bold"))).to_have_attribute("href", f"/Person/{claims.charles}")
    expect(charles.get_by_test_id("identity-count")).to_contain_text("2")
    expect(other(section, claims.marie).get_by_test_id("identity-count")).to_contain_text("1")
    # In a semantic space, under its name: Charles again, who is marked in both places as said otherwise too
    denied = section.locator("[data-testid='identity-context'][data-spaces='Denied']")
    expect(denied).to_contain_text("Said to be the same as, in Denied")
    expect(other(section, claims.charles, "Denied").get_by_test_id("identity-count")).to_contain_text("1")
    expect(charles.get_by_test_id("identity-contested")).to_be_visible()
    expect(other(section, claims.marie).get_by_test_id("identity-contested")).to_have_count(0)
    # (the section is above the entity's own fields)
    assert box(section)["y"] < box(page.locator("main").get_by_text("has role", exact=False).first)["y"]
    if os.environ.get("PANGLOSS_SHOTS"):
        hydrated(page)
        charles.get_by_test_id("identity-count").click()
        page.screenshot(path=f"{os.environ['PANGLOSS_SHOTS']}/identity.png", full_page=True)
        charles.get_by_test_id("identity-count").click()

    # The statements are shown on demand: each a chip to its place in its document, with the reason given
    hydrated(page)
    charles.get_by_test_id("identity-count").click()
    statements = charles.get_by_test_id("identity-claims")
    expect(statements.get_by_role("listitem")).to_have_count(2)
    expect(statements).to_contain_text("The same seal")
    link = statements.get_by_role("link", name=re.compile("Max is Charles$"))
    expect(link).to_have_attribute("href", re.compile(rf"^/Ledger/{claims.first}\?show=[0-9a-f-]+$"))
    expect(statements.get_by_role("link", name=re.compile("Ledger of Bruges"))).to_be_visible()
    # (the alias is its own document: its chip goes to its page)
    marie = other(section, claims.marie)
    marie.get_by_test_id("identity-count").click()
    expect(marie.get_by_test_id("identity-claims").get_by_role("link")).to_have_attribute("href", f"/Alias/{claims.alias}")
    # Someone not logged in is not offered the comparison
    expect(section.get_by_test_id("identity-compare")).to_have_count(0)

    # The other entity's page says the same of this one; one that no claim names has no section
    page.goto(f"/Person/{claims.charles}")
    section = page.get_by_test_id("identity-section")
    expect(other(section, claims.maximilian).get_by_test_id("identity-count")).to_contain_text("2")
    expect(other(section, claims.marie, "Denied")).to_be_visible()
    page.goto(f"/Role/{claims.secretary_role}")
    hydrated(page)
    expect(page.get_by_test_id("identity-section")).to_have_count(0)


def test_two_said_to_be_the_same_are_merged_from_the_section_and_the_claims_still_name_both(logged_in: Page, claims):
    page = logged_in
    page.goto(f"/Person/{claims.maximilian}")
    section = page.get_by_test_id("identity-section")
    hydrated(page)
    # Logged in, each has the way to the comparison of the two, where they are merged
    other(section, claims.charles).get_by_test_id("identity-compare").click()
    expect(page).to_have_url(re.compile(rf"/Person/{claims.maximilian}/merge/{claims.charles}$"))
    page.get_by_test_id("merge-start").click()
    page.get_by_test_id("merge-confirm").click()
    expect(page.get_by_test_id("merge-summary")).to_be_visible()

    # The statements stay as they were written: Charles is still named, as merged into this, with nothing to compare
    page.goto(f"/Person/{claims.maximilian}")
    section = page.get_by_test_id("identity-section")
    charles = other(section, claims.charles)
    expect(charles.get_by_test_id("identity-merged")).to_have_text("merged into this")
    expect(charles.get_by_test_id("identity-count")).to_contain_text("2")
    expect(charles.get_by_test_id("identity-compare")).to_have_count(0)
    expect(other(section, claims.charles, "Denied")).to_be_visible()
    # (Marie, who is not merged, can still be compared; and what was said of Charles and Marie is now said of this one)
    expect(other(section, claims.marie).get_by_test_id("identity-compare")).to_be_visible()
    # The ledger still reads "Max is Charles", not "Max is Max"
    status, ledger = claims.api.send("GET", f"/api/Ledger/{claims.first}")
    assert status == 200
    assert [entity["id"] for entity in ledger["entries"][0]["target"]] == [claims.maximilian, claims.charles]
    assert ledger["entries"][0]["target"][1]["mergedInto"] == claims.maximilian
    # ... and its page says so beside Charles's chip: "merged into" and the chip of Maximilian, a link to him; the form
    # too, where the chip of Charles is still his to remove
    page.goto(f"/Ledger/{claims.first}")
    hydrated(page)
    mark = page.locator("main").get_by_test_id("merged-into").first
    expect(mark).to_have_attribute("data-id", claims.maximilian)
    expect(mark).to_contain_text("merged into")
    expect(mark.get_by_role("link", name=re.compile("Maximilian"))).to_have_attribute("href", f"/Person/{claims.maximilian}")
    expect(page.locator("main").get_by_test_id("merged-into")).to_have_count(2)  # (in the denial too)
    page.goto(f"/Ledger/{claims.first}/edit")
    hydrated(page)
    form_mark = page.locator("main").get_by_test_id("merged-into").first
    expect(form_mark.get_by_role("link", name=re.compile("Maximilian"))).to_be_visible()
    expect(page.get_by_role("button", name="Remove Charles the Bold").first).to_be_visible()
    # History's compare page draws the version as it was written, Charles with the same mark (the read form of a
    # version gives a merged entity its own label and `mergedInto`)
    page.goto(f"/Ledger/{claims.first}/history")
    hydrated(page)
    history_mark = page.locator("main").get_by_test_id("merged-into").first
    expect(history_mark).to_have_attribute("data-id", claims.maximilian)
    expect(history_mark.get_by_role("link", name=re.compile("Maximilian"))).to_be_visible()


@pytest.fixture
def chain(data) -> SimpleNamespace:
    """Maximilian is said to be Charles (a ledger), and Charles to be Philip (an alias): the three are a cluster, in
    which Philip is the same as Maximilian only through Charles. A ledger denies that Maximilian is Philip. Marie is
    in it nowhere. Something is said of Philip (a statement about him), and of Marie"""
    forget("PGMerge", "PGMergeMove")
    api = data.api

    def person(id: str) -> dict:
        return {"type": "Person", "id": id}

    def same(label: str, one: str, other: str) -> dict:
        return {"type": "SameEntity", "label": label, "target": [person(one), person(other)]}

    philip = api.ok("POST", "/api/Person", {"label": "Philip the Good", "has_role": []})["id"]
    api.ok("POST", "/api/Statement", {"label": "Court at Dijon", "text": "Philip held court at Dijon", "about": person(philip)})
    api.ok("POST", "/api/Ledger", {"label": "Ledger of Ghent", "entries": [same("Max is Charles", data.maximilian, data.charles)]})
    api.ok("POST", "/api/Alias", {"label": "Charles alias Philip", "entities": [person(data.charles), person(philip)]})
    denial = api.ok(
        "POST",
        "/api/Ledger",
        {"label": "Ledger of Lille", "entries": [{"type": "Denied", "contents": [same("Max is not Philip", data.maximilian, philip)]}]},
    )["id"]
    return SimpleNamespace(**{**vars(data), "philip": philip, "denial": denial, "person": person})


def choose_included(page: Page, value: str) -> None:
    choice = page.get_by_role("radiogroup", name="What is said of the entities said to be the same").locator(f"[data-value='{value}']")
    choice.click()
    expect(choice).to_have_attribute("aria-checked", "true")


def test_the_cluster_of_an_entity_and_what_is_said_of_the_others(page: Page, chain):
    page.goto(f"/Person/{chain.maximilian}")
    section = page.get_by_test_id("identity-section")
    cluster = section.get_by_test_id("identity-cluster")
    # Charles is named directly; Philip is the same only through Charles
    expect(other(section, chain.charles)).to_be_visible()
    further = cluster.locator(f"[data-testid='identity-further'][data-id='{chain.philip}']")
    expect(further.get_by_role("link", name=re.compile("Philip the Good"))).to_have_attribute("href", f"/Person/{chain.philip}")
    expect(further).to_contain_text("through")
    expect(further.get_by_role("link", name=re.compile("Charles the Bold"))).to_have_attribute("href", f"/Person/{chain.charles}")
    expect(cluster.get_by_test_id("identity-further")).to_have_count(1)
    expect(cluster.get_by_test_id("identity-size")).to_have_text("These statements join 3 entities.")
    # The denial is about two of the cluster: it is named, by its space, with the way to it. Three is not many
    dispute = cluster.get_by_test_id("identity-dispute")
    expect(dispute).to_have_count(1)
    expect(dispute).to_contain_text("are both in this group, though a statement in Denied is about the two")
    expect(dispute.get_by_role("link", name=re.compile("Max is not Philip"))).to_have_attribute(
        "href", re.compile(rf"^/Ledger/{chain.denial}\?show=[0-9a-f-]+$")
    )
    expect(cluster.get_by_test_id("identity-large")).to_have_count(0)
    expect(cluster.get_by_test_id("identity-truncated")).to_have_count(0)

    # What is said of the others is not on the page until it is asked for
    marked = page.get_by_test_id("incoming-of-other")
    dijon = outside_similar(page.locator("main").get_by_role("link", name=re.compile("Court at Dijon")))
    hydrated(page)
    expect(page.get_by_role("radio", name="No", exact=True)).to_have_attribute("aria-checked", "true")
    expect(marked).to_have_count(0)
    # (the section "Similar" after the contents lists other items too)
    expect(dijon).to_have_count(0)
    choose_included(page, "all")
    expect(page).to_have_url(re.compile(r"\?same=all$"))
    expect(page.get_by_test_id("identity-included-note")).to_contain_text("marked with whom it is said of")
    # (in the one list of what refers to him, each marked with whom it is said of)
    expect(page.get_by_test_id("incoming-by-field")).to_have_count(1)
    of_philip = marked.filter(has_text="Court at Dijon")
    expect(of_philip).to_have_count(1)
    expect(of_philip.get_by_test_id("said-of").get_by_role("link")).to_have_attribute("href", f"/Person/{chain.philip}")
    # (what names two of the others is there once, with both; what names Maximilian himself is his, and not marked)
    alias = marked.filter(has_text="Charles alias Philip")
    expect(alias).to_have_count(1)
    expect(alias.get_by_test_id("said-of").get_by_role("link")).to_have_count(2)
    expect(marked.filter(has_text="Ledger of Ghent")).to_have_count(0)
    # (what is said of Marie, who is in no cluster, is nowhere, but for the section "Similar")
    expect(outside_similar(page.locator("main").get_by_text("Court at Ghent"))).to_have_count(0)
    if os.environ.get("PANGLOSS_SHOTS"):
        page.screenshot(path=f"{os.environ['PANGLOSS_SHOTS']}/identity-cluster.png", full_page=True)

    # One step only: Charles, whom a statement names with Maximilian, and not Philip
    choose_included(page, "one")
    expect(page).to_have_url(re.compile(r"\?same=one$"))
    expect(dijon).to_have_count(0)
    expect(alias.get_by_test_id("said-of").get_by_role("link")).to_have_attribute("href", f"/Person/{chain.charles}")
    # (the section above still shows the whole cluster)
    expect(cluster.get_by_test_id("identity-further")).to_have_count(1)

    # The address is the choice: "No" takes it away
    page.goto(f"/Person/{chain.maximilian}?same=all")
    expect(dijon).to_be_visible()
    hydrated(page)
    choose_included(page, "off")
    expect(page).to_have_url(re.compile(rf"/Person/{chain.maximilian}$"))
    expect(marked).to_have_count(0)

    # From Philip's page the same cluster, the other way: Maximilian through Charles
    page.goto(f"/Person/{chain.philip}")
    further = page.get_by_test_id("identity-cluster").locator(f"[data-testid='identity-further'][data-id='{chain.maximilian}']")
    expect(further.get_by_role("link", name=re.compile("Charles the Bold"))).to_be_visible()
    # An entity in no cluster is offered nothing, whatever its address says
    page.goto(f"/Person/{chain.marie}?same=all")
    hydrated(page)
    expect(page.get_by_test_id("identity-cluster")).to_have_count(0)
    expect(page.get_by_test_id("incoming-of-other")).to_have_count(0)


def test_a_large_cluster_is_warned_of(page: Page, chain):
    # (three more, each said to be the next: six entities, and the setting warns from more than five)
    last = chain.philip
    for name in ("John the Fearless", "Philip the Bold", "John the Good"):
        made = chain.api.ok("POST", "/api/Person", {"label": name, "has_role": []})["id"]
        chain.api.ok("POST", "/api/Alias", {"label": f"{name} alias", "entities": [chain.person(last), chain.person(made)]})
        last = made
    page.goto(f"/Person/{chain.maximilian}")
    cluster = page.get_by_test_id("identity-cluster")
    expect(cluster.get_by_test_id("identity-size")).to_have_text("These statements join 6 entities.")
    expect(cluster.get_by_test_id("identity-large")).to_contain_text("This is a large group (6 entities)")
    expect(cluster.get_by_test_id("identity-further")).to_have_count(4)
    # (the furthest, with the whole way to it)
    expect(cluster.locator(f"[data-testid='identity-further'][data-id='{last}']").get_by_role("link")).to_have_count(5)


def test_the_search_form_finds_what_names_any_recorded_as_the_same(page: Page, claims):
    """`$same_as` in the search form (the library's key, offered for a class a claim of identity can name): beside the
    entities picked for a relation, "or any recorded as the same" finds what names any of their cluster too, is kept in
    the address, and is read back from it"""
    from test_search_form import form_in_address, open_form, results

    open_form(page, "Statement")
    add_filter(page, "about")
    page.get_by_role("combobox", name=re.compile("^Find")).fill("Maxim")
    page.get_by_role("option", name="Person Maximilian").click()
    # (the court is held by Marie, whom an alias says is Maximilian: not found by him alone)
    expect(results(page)).to_have_count(0)
    widen = page.get_by_role("button", name="or any recorded as the same")
    expect(widen).to_have_attribute("aria-pressed", "false")
    widen.click()
    expect(results(page)).to_have_count(1)
    expect(page.get_by_role("link", name="Court at Ghent")).to_be_visible()
    expect(widen).to_have_attribute("aria-pressed", "true")
    assert form_in_address(page)["fields"]["about"]["widen"] == "$same_as"
    # (the address read again: the form as it was)
    page.reload()
    hydrated(page)
    expect(results(page)).to_have_count(1)
    expect(page.get_by_role("button", name="or any recorded as the same")).to_have_attribute("aria-pressed", "true")
    # (a relation to a class no claim names is offered nothing of the kind: a role)
    open_form(page, "Person")
    add_filter(page, "has role")
    expect(page.get_by_role("button", name="or any recorded as the same")).to_have_count(0)


def test_the_comparison_before_a_merge_warns_of_what_says_the_two_are_different(logged_in: Page, claims):
    """The comparison page of two entities (`pangloss_interface`'s) draws the place `mergeComparison`, which the
    library fills: above the buttons, each statement that says the two are different (in `Not`), and each that is
    about the two in a space that neither asserts nor denies it (`Denied`, a plain space), as chips"""
    page = logged_in
    denial = claims.api.ok(
        "POST",
        "/api/Ledger",
        {
            "label": "Ledger of Ypres",
            "entries": [
                {
                    "type": "Not",
                    "contents": [
                        {
                            "type": "SameEntity",
                            "label": "Max is no Charles",
                            "target": [{"type": "Person", "id": claims.maximilian}, {"type": "Person", "id": claims.charles}],
                        }
                    ],
                }
            ],
        },
    )["id"]
    page.goto(f"/Person/{claims.maximilian}/merge/{claims.charles}")
    hydrated(page)
    warnings = page.get_by_test_id("merge-identity-warnings")
    different = warnings.get_by_test_id("merge-said-different")
    expect(different).to_have_count(1)
    expect(different).to_contain_text("A statement says these two are different")
    expect(different.get_by_role("link", name=re.compile("Max is no Charles"))).to_be_visible()
    expect(different.get_by_role("link", name=re.compile("Ledger of Ypres"))).to_have_attribute(
        "href", f"/Ledger/{denial}"
    )
    in_spaces = warnings.get_by_test_id("merge-said-in-spaces")
    expect(in_spaces).to_have_count(1)
    expect(in_spaces).to_contain_text("Denied")
    expect(in_spaces.get_by_role("link", name=re.compile("Max is not Charles"))).to_be_visible()
    # (above the buttons, which still merge: a warning, not a refusal)
    box_of_warnings = warnings.bounding_box()
    box_of_start = page.get_by_test_id("merge-start").bounding_box()
    assert box_of_warnings and box_of_start and box_of_warnings["y"] < box_of_start["y"]
    expect(page.get_by_test_id("merge-start")).to_be_enabled()
    # A pair no statement is about, in no group, has no warnings
    one = claims.api.ok("POST", "/api/Person", {"label": "Philip the Fair", "has_role": []})["id"]
    two = claims.api.ok("POST", "/api/Person", {"label": "Philip the Handsome", "has_role": []})["id"]
    page.goto(f"/Person/{one}/merge/{two}")
    hydrated(page)
    expect(page.get_by_test_id("merge-start")).to_be_visible()
    expect(page.get_by_test_id("merge-identity-warnings")).to_have_count(0)


def test_the_comparison_before_a_merge_warns_of_a_large_group_and_of_two_in_it_said_to_be_different(logged_in: Page, data):
    """The comparison of two entities, each in a group of three said to be the same: merged, they would be one group of
    six, more than the setting warns of (`IDENTITY_CLUSTER_WARNING`, 5); and in one of the groups a statement in `Not`
    says that two of it are different, which the merge would keep together"""
    forget("PGMerge", "PGMergeMove")
    page = logged_in
    api = data.api

    def person(label: str) -> str:
        return api.ok("POST", "/api/Person", {"label": label, "has_role": []})["id"]

    def ref(id: str) -> dict:
        return {"type": "Person", "id": id}

    a1, a2, a3 = (person(f"Gerard of Ath {n}") for n in (1, 2, 3))
    b1, b2, b3 = (person(f"Baldwin of Mons {n}") for n in (1, 2, 3))
    api.ok("POST", "/api/Alias", {"label": "Ath 1 alias 2", "entities": [ref(a1), ref(a2)]})
    api.ok("POST", "/api/Alias", {"label": "Ath 2 alias 3", "entities": [ref(a2), ref(a3)]})
    denial = api.ok(
        "POST",
        "/api/Ledger",
        {
            "label": "Ledger of Ath",
            "entries": [
                {"type": "Not", "contents": [{"type": "SameEntity", "label": "Ath 1 is not Ath 3", "target": [ref(a1), ref(a3)]}]}
            ],
        },
    )["id"]
    api.ok("POST", "/api/Alias", {"label": "Mons 1 alias 2", "entities": [ref(b1), ref(b2)]})
    api.ok("POST", "/api/Alias", {"label": "Mons 2 alias 3", "entities": [ref(b2), ref(b3)]})

    page.goto(f"/Person/{a2}/merge/{b1}")
    hydrated(page)
    warnings = page.get_by_test_id("merge-identity-warnings")
    expect(warnings.get_by_test_id("merge-group-large")).to_contain_text("one of a group of 6 entities")
    # (no statement says that the two merged are different: only the two of one group)
    expect(warnings.get_by_test_id("merge-said-different")).to_have_count(0)
    contradiction = warnings.get_by_test_id("merge-group-contradiction")
    expect(contradiction).to_have_count(1)
    expect(contradiction).to_contain_text("though a statement says they are different")
    expect(contradiction.get_by_role("link", name=re.compile("Gerard of Ath 1"))).to_have_attribute("href", f"/Person/{a1}")
    expect(contradiction.get_by_role("link", name=re.compile("Gerard of Ath 3"))).to_have_attribute("href", f"/Person/{a3}")
    expect(contradiction.get_by_role("link", name=re.compile("Ath 1 is not Ath 3"))).to_have_attribute(
        "href", re.compile(rf"^/Ledger/{denial}\?show=[0-9a-f-]+$")
    )
    # (a warning, not a refusal)
    expect(page.get_by_test_id("merge-start")).to_be_enabled()
