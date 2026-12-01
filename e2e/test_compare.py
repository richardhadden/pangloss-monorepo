"""Comparison of statements (`pangloss_compare`): its interface module adds a section after the contents of the page of
a statement of a compared class (`itemSections.Compared`; "Carried out?" where the statement prescribes what it
holds), and the item page says under a head's title whose claim it holds ("According to", the field its ground names).

The e2e project's models: an `Account` is its `Chronicle`'s claim (`Ground(by="source")`), and tells of `Baptism`s (one
for each person), `Journey`s and `Command`s that a journey be made (`Commanded`, which prescribes); `PairJudgement` is
a person's judgement of two. The pairs by rule need nothing but the data; those through near entities need the
vectors of the people, which the worker in the server brings up to date after each write (the test waits for them by
asking the route)."""

import json
import re
import time
from types import SimpleNamespace

import pytest
from conftest import Stack, julian
from helpers import hydrated, until_similar
from playwright.sync_api import Page, expect


def made(api, kind: str, label: str, **fields) -> str:
    return api.ok("POST", f"/api/{kind}", {"label": label, **fields})["id"]


def ref(kind: str, id_: str) -> dict:
    return {"type": kind, "id": id_}


def baptism(label: str, person: str, town: str | None = None) -> dict:
    return {
        "type": "Baptism",
        "label": label,
        "baptised": ref("Person", person),
        "town": ref("Town", town) if town else None,
        "when": julian(1500, 3, 1),
    }


def journey(label: str, person: str, town: str, when: dict) -> dict:
    return {"type": "Journey", "label": label, "traveller": ref("Person", person), "destination": ref("Town", town), "when": when}  # fmt: skip


def told(api, id_: str) -> list[dict]:
    """What an account tells, as the API gives it back (with the ids of the statements)"""
    return api.ok("GET", f"/api/Account/{id_}")["told"]


def compared_section(page: Page):
    return page.get_by_test_id("compare-section")


def rows_of(scope):
    return scope.get_by_test_id("compare-row")


@pytest.fixture
def accounts(types: Stack) -> SimpleNamespace:
    """Anna's baptism told four times (at Ghent by the annals and by the Bruges chronicle, which agree and which a
    person judged to agree; at Bruges by Joos's letters, which disagree on the town; again by the annals, with no
    town), and once of an Anna Voss, a near namesake; a command that Pieter go to Bruges by 1 February, the journey
    made on 15 March (late), and a report that it was made on time (superseded by what was done)"""
    # (`types` has forgotten the chronicles, towns and spaces of the last test's accounts)
    api = types.admin()
    people = {name: made(api, "Person", name, has_role=[]) for name in ("Anna Vos", "Anna Voss", "Pieter Claes", "Joos Damhouder", "Margriet Smet", "Lieven Baert")}  # fmt: skip
    chronicles = {name: made(api, "Chronicle", name) for name in ("The annals of Ghent", "The Bruges chronicle", "The letters of Joos")}  # fmt: skip
    towns = {name: made(api, "Town", name) for name in ("Ghent", "Bruges")}
    annals, bruges, letters = chronicles.values()

    def account(label: str, source: str | None, *statements: dict) -> str:
        return made(api, "Account", label, source=ref("Chronicle", source) if source else None, told=list(statements))

    anna = people["Anna Vos"]
    first = account("The annals, 1500", annals, baptism("Anna is baptised at Ghent", anna, towns["Ghent"]))
    agrees = account("The Bruges chronicle, 1500", bruges, baptism("Anna is baptised at Ghent, says Bruges", anna, towns["Ghent"]))  # fmt: skip
    differs = account("Joos's letter of March", letters, baptism("Anna is baptised at Bruges", anna, towns["Bruges"]))  # fmt: skip
    again = account("The annals, 1501", annals, baptism("Anna is baptised, the annals again", anna))
    namesake = account("The Bruges chronicle, 1502", bruges, baptism("Anna Voss is baptised at Ghent", people["Anna Voss"], towns["Ghent"]))  # fmt: skip
    pieter = people["Pieter Claes"]
    command = account(
        "Joos's letter of January",
        letters,
        {
            "type": "Command",
            "label": "Joos commands Pieter to go to Bruges",
            "commander": ref("Person", people["Joos Damhouder"]),
            "commanded": [ref("Person", pieter)],
            "when": julian(1500, 1, 10),
            "thing_commanded": {"type": "Commanded", "contents": [journey("Pieter is to go to Bruges", pieter, towns["Bruges"], julian(1500, 2, 1))]},  # fmt: skip
        },
    )
    done = account("The annals, of Pieter", annals, journey("Pieter goes to Bruges", pieter, towns["Bruges"], julian(1500, 3, 15)))  # fmt: skip
    rumour = account(
        "The Bruges chronicle, of Pieter",
        bruges,
        {"type": "Reported", "contents": [journey("Pieter went to Bruges, it is said", pieter, towns["Bruges"], julian(1500, 2, 1))]},  # fmt: skip
    )
    no_source = account("An account of no one", None, baptism("Pieter is baptised", pieter))
    # (step 7.5: a prohibition breached, a permission used; and a tale, whose statements are not compared)
    margriet, lieven, joos = people["Margriet Smet"], people["Lieven Baert"], people["Joos Damhouder"]
    forbade = account(
        "Joos's letter of April",
        letters,
        {
            "type": "Prohibition",
            "label": "Joos forbids Margriet to go to Ghent",
            "forbidder": ref("Person", joos),
            "forbidden": [ref("Person", margriet)],
            "when": julian(1500, 4, 1),
            "thing_forbidden": {"type": "Forbidden", "contents": [journey("Margriet is not to go to Ghent", margriet, towns["Ghent"], julian(1500, 5, 1))]},  # fmt: skip
        },
    )
    went = account("The annals, of Margriet", annals, journey("Margriet goes to Ghent", margriet, towns["Ghent"], julian(1500, 5, 1)))  # fmt: skip
    allowed = account(
        "Joos's letter of June",
        letters,
        {
            "type": "Permission",
            "label": "Joos allows Lieven to go to Bruges",
            "granter": ref("Person", joos),
            "permitted": [ref("Person", lieven)],
            "when": julian(1500, 6, 1),
            "thing_permitted": {"type": "Permitted", "contents": [journey("Lieven may go to Bruges", lieven, towns["Bruges"], julian(1500, 7, 1))]},  # fmt: skip
        },
    )
    used = account("The annals, of Lieven", annals, journey("Lieven goes to Bruges", lieven, towns["Bruges"], julian(1500, 7, 1)))  # fmt: skip
    tale = account(
        "A tale of Anna",
        bruges,
        {"type": "Fiction", "contents": [baptism("Anna is baptised by a fairy", anna, towns["Ghent"])]},
    )
    ids = SimpleNamespace(
        api=api,
        people=people,
        chronicles=chronicles,
        towns=towns,
        first=first,
        no_source=no_source,
        baptism=told(api, first)[0]["id"],
        agrees=told(api, agrees)[0]["id"],
        differs=told(api, differs)[0]["id"],
        again=told(api, again)[0]["id"],
        namesake=told(api, namesake)[0]["id"],
        ordered=told(api, command)[0]["thingCommanded"]["contents"][0]["id"],
        done=told(api, done)[0]["id"],
        rumoured=told(api, rumour)[0]["contents"][0]["id"],
        lonely=told(api, no_source)[0]["id"],
        forbidden=told(api, forbade)[0]["thingForbidden"]["contents"][0]["id"],
        went=told(api, went)[0]["id"],
        permitted=told(api, allowed)[0]["thingPermitted"]["contents"][0]["id"],
        used=told(api, used)[0]["id"],
        fairy=told(api, tale)[0]["contents"][0]["id"],
    )
    api.ok(
        "POST",
        "/api/PairJudgement",
        {
            "type": "PairJudgement",
            "label": "The two agree",
            "verdict": "agree",
            "statement": ref("Baptism", ids.baptism),
            "other": ref("Baptism", ids.agrees),
        },
    )
    return ids


def until_near(api, type_: str, id_: str, seconds: float = 60) -> dict:
    """The pairs through near entities of a statement once the worker of the vectors has worked its people out"""
    deadline = time.monotonic() + seconds
    while True:
        answer = api.ok("GET", f"/api/compare/{type_}/{id_}?near=true")
        if answer["near"]["state"] == "ok" and answer["pairs"]:
            return answer
        assert time.monotonic() < deadline, f"no pairs through near entities of {type_} {id_}: {answer}"
        # (each ask is a search of the vectors: not too often)
        time.sleep(1.0)


def test_a_statement_s_page_says_how_the_others_stand_to_it(page: Page, accounts):
    """Each pair a row: the relation (a link to the two side by side), the other as a chip, whose claim it is, one
    source, the judgement and by whom; the likelihood in the title only. Read by anyone"""
    page.goto(f"/Baptism/{accounts.baptism}")
    hydrated(page)
    section = compared_section(page)
    expect(section.locator("h2")).to_have_text("Compared")
    rows = rows_of(section.get_by_test_id("compare-by-rule"))
    expect(rows).to_have_count(3)
    by_other = {row.get_attribute("data-other"): row for row in rows.all()}
    assert set(by_other) == {accounts.agrees, accounts.differs, accounts.again}
    agrees, differs, again = by_other[accounts.agrees], by_other[accounts.differs], by_other[accounts.again]

    relation = agrees.get_by_test_id("compare-relation")
    expect(relation).to_have_text("Agrees")
    expect(relation).to_have_attribute("href", f"/compare/Baptism/{accounts.baptism}/{accounts.agrees}")
    expect(agrees.locator(f'a[href="/Baptism/{accounts.agrees}"]')).to_contain_text("Anna is baptised at Ghent, says Bruges")
    expect(agrees.get_by_test_id("compare-source")).to_contain_text("The Bruges chronicle")
    expect(agrees.get_by_test_id("compare-judged")).to_contain_text("Judged")
    expect(agrees.get_by_test_id("compare-judged")).to_contain_text("by e2e")
    expect(agrees).to_have_attribute("title", re.compile(r"^Likelihood \d\.\d\d$"))
    expect(agrees).not_to_contain_text(re.compile(r"\d\.\d\d"))

    expect(differs.get_by_test_id("compare-relation")).to_have_text("Disagrees")
    expect(differs.get_by_test_id("compare-fields")).to_have_text("on Town")
    expect(differs.get_by_test_id("compare-source")).to_contain_text("The letters of Joos")

    # (told again by the same chronicle)
    expect(again.get_by_test_id("compare-within")).to_have_text("within the same source")
    expect(again.get_by_test_id("compare-judged")).to_have_count(0)

    # (the near namesake, by itself after the rest; to someone logged out with no way to merge)
    until_near(accounts.api, "Baptism", accounts.baptism)
    page.reload()
    hydrated(page)
    near = section.get_by_test_id("compare-near")
    expect(near.locator("h3")).to_have_text(re.compile("If these are the same Person", re.I))
    group = near.get_by_test_id("compare-near-group")
    expect(group).to_have_count(1)
    expect(group).to_have_attribute("data-near", accounts.people["Anna Voss"])
    expect(group.get_by_role("meter")).to_have_attribute("aria-label", re.compile(r"^Similarity \d\.\d\d$"))
    expect(group.get_by_test_id("compare-row")).to_have_attribute("data-other", accounts.namesake)
    expect(group.get_by_test_id("compare-merge")).to_have_count(0)


def test_two_tellings_that_give_different_rites_disagree_on_the_rite(page: Page, types: Stack):
    """A plain value the class compares (`CompareMeta(values=["rite"])`): two chronicles baptise Clara, one solemnly
    and one privately, and the section says they disagree on the rite"""
    api = types.admin()
    clara = made(api, "Person", "Clara Moens", has_role=[])
    annals, letters = (made(api, "Chronicle", name) for name in ("The annals of Ghent", "The letters of Joos"))

    def account(label: str, source: str, rite: str) -> str:
        said = {**baptism(f"Clara is baptised, {rite}", clara), "rite": rite}
        return told(api, made(api, "Account", label, source=ref("Chronicle", source), told=[said]))[0]["id"]

    solemn, private = account("The annals, of Clara", annals, "solemn"), account("Joos's letter, of Clara", letters, "private")  # fmt: skip

    page.goto(f"/Baptism/{solemn}")
    hydrated(page)
    rows = rows_of(compared_section(page).get_by_test_id("compare-by-rule"))
    expect(rows).to_have_count(1)
    row = rows.first
    expect(row).to_have_attribute("data-other", private)
    expect(row.get_by_test_id("compare-relation")).to_have_text("Disagrees")
    expect(row.get_by_test_id("compare-fields")).to_have_text("on Rite")


def test_someone_logged_in_is_offered_to_merge_two_near_entities(logged_in: Page, accounts):
    page = logged_in
    until_near(accounts.api, "Baptism", accounts.baptism)
    page.goto(f"/Baptism/{accounts.baptism}")
    hydrated(page)
    merge = compared_section(page).get_by_test_id("compare-merge")
    expect(merge).to_have_attribute(
        "href", f"/Person/{accounts.people['Anna Vos']}/merge/{accounts.people['Anna Voss']}"
    )


def test_a_prescription_s_page_asks_whether_it_was_carried_out(page: Page, accounts):
    """The journey commanded: done late (by its date), and reported done on time, which what was done supersedes:
    folded behind a button that says how many"""
    page.goto(f"/Journey/{accounts.ordered}")
    hydrated(page)
    section = compared_section(page)
    expect(section.locator("h2")).to_have_text("Carried out?")
    rows = rows_of(section.get_by_test_id("compare-by-rule"))
    expect(rows).to_have_count(1)
    expect(rows.first).to_have_attribute("data-other", accounts.done)
    expect(rows.first.get_by_test_id("compare-relation")).to_have_text("Carried out otherwise")
    expect(rows.first.get_by_test_id("compare-fields")).to_have_text("(When: late)")
    folded = section.get_by_test_id("compare-superseded")
    expect(folded).to_have_text("1 more, superseded")
    expect(folded).to_have_attribute("aria-expanded", "false")
    expect(section.locator(f"[id=\"{folded.get_attribute('aria-controls')}\"]")).to_be_hidden()
    folded.click()
    expect(folded).to_have_attribute("aria-expanded", "true")
    expect(rows).to_have_count(2)
    rumoured = rows.nth(1)
    expect(rumoured).to_have_attribute("data-other", accounts.rumoured)
    expect(rumoured.get_by_test_id("compare-relation")).to_have_text("Carried out")
    # (the interface's own mark of what is only reported)
    expect(rumoured.locator('[data-assertion="reported"]')).to_have_text("Reported")
    # (what was done: "Compared", the command among its pairs)
    page.goto(f"/Journey/{accounts.done}")
    hydrated(page)
    expect(compared_section(page).locator("h2")).to_have_text("Compared")
    expect(rows_of(compared_section(page)).locator(f'a[href="/Journey/{accounts.ordered}"]')).to_have_count(1)


def test_a_head_says_whose_claim_it_holds_and_nothing_is_compared_of_what_is_not(page: Page, accounts):
    page.goto(f"/Account/{accounts.first}")
    hydrated(page)
    ground = page.get_by_test_id("head-ground")
    expect(ground.get_by_test_id("according-to")).to_have_text(re.compile("According to", re.I))
    chip = ground.locator(f'a[href="/Chronicle/{accounts.chronicles["The annals of Ghent"]}"]')
    expect(chip).to_contain_text("The annals of Ghent")
    # (under the title)
    title = page.get_by_role("heading", level=1).bounding_box()
    line = ground.bounding_box()
    assert title and line and line["y"] >= title["y"] + title["height"] - 1
    # (an account is not compared: no section)
    expect(page.get_by_test_id("similar-section")).to_be_visible()
    expect(compared_section(page)).to_have_count(0)
    # (one that names no source, and a person, whose relations are the record: nothing)
    page.goto(f"/Account/{accounts.no_source}")
    hydrated(page)
    expect(page.get_by_role("heading", level=1)).to_have_text("An account of no one")
    expect(page.get_by_test_id("head-ground")).to_have_count(0)
    page.goto(f"/Person/{accounts.people['Anna Vos']}")
    hydrated(page)
    expect(page.get_by_role("heading", level=1)).to_have_text("Anna Vos")
    expect(page.get_by_test_id("head-ground")).to_have_count(0)


def test_a_statement_with_nothing_to_compare_says_so(page: Page, accounts):
    """Pieter's baptism, told once, of a person with no namesake: a line, once the pairs through near entities have
    none either"""
    page.goto(f"/Baptism/{accounts.lonely}")
    hydrated(page)
    section = compared_section(page)
    expect(section.locator("h2")).to_have_text("Compared")
    # (the pairs through near entities asked, and come: not only the line drawn before they are)
    expect(section).to_have_attribute("data-near-settled", "true")
    expect(section.get_by_test_id("compare-none")).to_have_text("Nothing found to compare it with")
    expect(rows_of(section)).to_have_count(0)


# ---------------------------------------------------------------------------
# The page of two side by side, and recording a judgement (step 7.5)
# ---------------------------------------------------------------------------


def pair_page(page: Page, type_: str, a: str, b: str) -> None:
    page.goto(f"/compare/{type_}/{a}/{b}")
    hydrated(page)
    expect(page.get_by_test_id("compare-page")).to_be_visible()


def offered(page: Page) -> list[str]:
    return [b.get_attribute("data-verdict") or "" for b in page.get_by_test_id("compare-judge").locator("[data-verdict]").all()]  # fmt: skip


# The relation each verdict says, in the words above the two
SAID = {
    "agree": "Agrees",
    "disagree": "Disagrees",
    "two_events": "Two events",
    "carried_out": "Carried out",
    "carried_out_otherwise": "Carried out otherwise",
    "not_carried_out": "Not carried out",
    "done_not_carried_out": "Done, but not carried out",
    "breach": "Breached",
    "complied": "Complied with",
    "permission_used": "Permission used",
}


def record(page: Page, verdict: str, note: str = "", fields: dict[str, bool] | None = None) -> None:
    """Choose the verdict, tick or untick fields by their labels, write the note, Record; then wait for the page to
    list it first, and say it above as the pair's relation"""
    judge = page.get_by_test_id("compare-judge")
    judge.locator(f'[data-verdict="{verdict}"]').click()
    expect(judge.locator(f'[data-verdict="{verdict}"]')).to_have_attribute("aria-checked", "true")
    for label, on in (fields or {}).items():
        box = judge.get_by_test_id("compare-judge-fields").get_by_label(label, exact=True)
        box.set_checked(on)
    if note:
        judge.get_by_test_id("compare-note").fill(note)
    judge.get_by_test_id("compare-record").click()
    expect(page.get_by_test_id("compare-judgement").first).to_have_attribute("data-verdict", verdict)
    if note:
        expect(page.get_by_test_id("compare-judgement").first.get_by_test_id("compare-judgement-note")).to_have_text(note)
    expect(page.get_by_test_id("compare-said").get_by_test_id("compare-relation")).to_have_text(SAID[verdict])


def judged(api, type_: str, a: str, b: str) -> list[dict]:
    """The judgements of the pair as the route gives them, newest first"""
    answer = api.ok("GET", f"/api/compare/{type_}/{a}")
    (entry,) = [e for e in answer["pairs"] if e["other"]["id"] == b]
    return entry["judgements"]


def test_the_page_of_two_side_by_side_is_reached_from_a_row(page: Page, accounts):
    """The row's relation leads to the two side by side: each headed by its chip and "according to" its source, the
    fields of their class in rows, the town marked changed; above, the relation in the row's words, with the
    likelihood as a figure. Logged out: the judgements, and no controls"""
    page.goto(f"/Baptism/{accounts.baptism}")
    hydrated(page)
    row = compared_section(page).locator(f'[data-testid="compare-row"][data-other="{accounts.differs}"]')
    row.get_by_test_id("compare-relation").click()
    expect(page).to_have_url(re.compile(rf"/compare/Baptism/{accounts.baptism}/{accounts.differs}$"))
    hydrated(page)
    said = page.get_by_test_id("compare-said")
    expect(said.get_by_test_id("compare-relation")).to_have_text("Disagrees")
    expect(said.get_by_test_id("compare-fields")).to_have_text("on Town")
    expect(said.get_by_test_id("compare-likelihood")).to_have_text(re.compile(r"^Likelihood \d\.\d\d$"))
    columns = page.get_by_test_id("compare-column")
    expect(columns).to_have_count(2)
    expect(columns.nth(0)).to_have_attribute("data-statement", accounts.baptism)
    expect(columns.nth(0).get_by_test_id("compare-source")).to_contain_text("The annals of Ghent")
    expect(columns.nth(1).locator(f'a[href="/Baptism/{accounts.differs}"]')).to_contain_text("Anna is baptised at Bruges")
    expect(columns.nth(1).get_by_test_id("compare-source")).to_contain_text("The letters of Joos")
    # (the person both name, one row the same; the towns, one row, the second changed)
    expect(page.locator(f'[data-testid="compare-cell"][data-row=".baptised[{accounts.people["Anna Vos"]}]"]')).to_have_count(2)  # fmt: skip
    town = page.locator('[data-testid="compare-cell"][data-row=".town[@0]"]')
    expect(town.nth(1)).to_have_attribute("data-mark", "changed")
    expect(town.nth(1)).to_contain_text("Bruges")
    expect(page.get_by_test_id("compare-your-judgement")).to_have_count(0)
    expect(page.get_by_test_id("compare-judgements")).to_have_count(0)
    # (a judged pair: its judgement listed, by whom, and nothing to delete it with)
    pair_page(page, "Baptism", accounts.baptism, accounts.agrees)
    (judgement,) = page.get_by_test_id("compare-judgement").all()
    expect(judgement).to_have_attribute("data-verdict", "agree")
    expect(judgement).to_contain_text("by e2e")
    expect(judgement.get_by_test_id("compare-delete")).to_have_count(0)
    expect(page.get_by_test_id("compare-record")).to_have_count(0)


def test_two_reports_are_judged_agree_disagree_and_two_events(logged_in: Page, accounts):
    """The verdicts of two that describe; "disagree" with the fields the comparison found ticked, sent and shown; each
    then the pair's relation, newest first; the section shows the judged row, and the pair judged two events folded"""
    page = logged_in
    pair_page(page, "Baptism", accounts.baptism, accounts.differs)
    assert offered(page) == ["agree", "disagree", "two_events"]
    record(page, "agree", "the town aside")
    expect(page.get_by_test_id("compare-said").get_by_test_id("compare-relation")).to_have_text("Agrees")
    expect(page.get_by_test_id("compare-said").get_by_test_id("compare-worked-out")).to_have_text("Worked out: Disagrees")  # fmt: skip
    judge = page.get_by_test_id("compare-judge")
    judge.locator('[data-verdict="disagree"]').click()
    # (ticked as the comparison found them)
    expect(judge.get_by_test_id("compare-judge-fields").get_by_label("Town", exact=True)).to_be_checked()
    expect(judge.get_by_test_id("compare-judge-fields").get_by_label("Baptised", exact=True)).not_to_be_checked()
    record(page, "disagree", fields={"When": True})
    newest = page.get_by_test_id("compare-judgement").first
    expect(newest.get_by_test_id("compare-judgement-fields")).to_have_text("on Town, When")
    assert judged(accounts.api, "Baptism", accounts.baptism, accounts.differs)[0]["fields"] == ["town", "when"]
    expect(page.get_by_test_id("compare-judgement")).to_have_count(2)
    # (the section: the row judged, disagreeing)
    page.get_by_role("link", name="Back to the statement").click()
    hydrated(page)
    row = compared_section(page).locator(f'[data-testid="compare-row"][data-other="{accounts.differs}"]')
    expect(row).to_have_attribute("data-relation", "disagree")
    expect(row.get_by_test_id("compare-judged")).to_contain_text("by e2e")
    # Two events: out of the rows, folded by itself
    pair_page(page, "Baptism", accounts.baptism, accounts.differs)
    record(page, "two_events")
    page.goto(f"/Baptism/{accounts.baptism}")
    hydrated(page)
    section = compared_section(page)
    expect(section.locator(f'[data-testid="compare-row"][data-other="{accounts.differs}"]')).to_have_count(0)
    folded = section.get_by_test_id("compare-two-events")
    expect(folded).to_have_text("1 judged two events")
    expect(folded).to_have_attribute("aria-expanded", "false")
    folded.click()
    expect(section.locator(f'[data-testid="compare-row"][data-other="{accounts.differs}"]')).to_have_attribute("data-relation", "two")  # fmt: skip


def test_an_order_and_what_came_of_it_are_judged_each_way(logged_in: Page, accounts):
    """An order and what was done late: the targets met and missed; the five verdicts of an order, each recorded and
    then the pair's relation; "carried out otherwise" with the target the comparison found (When) ticked"""
    page = logged_in
    # (asked from what was done: the order is first all the same)
    pair_page(page, "Journey", accounts.done, accounts.ordered)
    expect(page.get_by_test_id("compare-column").nth(0)).to_have_attribute("data-statement", accounts.ordered)
    said = page.get_by_test_id("compare-said")
    expect(said.get_by_test_id("compare-relation")).to_have_text("Carried out otherwise")
    targets = said.get_by_test_id("compare-targets")
    expect(targets.locator('[data-target="when"]')).to_have_attribute("data-how", "late")
    expect(targets.locator('[data-target="when"]')).to_have_text("When: late")
    expect(targets.locator('[data-target="destination"]')).to_have_attribute("data-how", "met")
    assert offered(page) == ["carried_out", "carried_out_otherwise", "not_carried_out", "done_not_carried_out", "two_events"]  # fmt: skip
    for verdict in ("carried_out", "not_carried_out", "done_not_carried_out"):
        record(page, verdict)
    # (the section of what was done: the pair judged, and how)
    page.goto(f"/Journey/{accounts.done}")
    hydrated(page)
    row = compared_section(page).locator(f'[data-testid="compare-row"][data-other="{accounts.ordered}"]')
    expect(row).to_have_attribute("data-relation", "done_not_carried_out")
    expect(row.get_by_test_id("compare-judged")).to_contain_text("by e2e")
    pair_page(page, "Journey", accounts.done, accounts.ordered)
    judge = page.get_by_test_id("compare-judge")
    judge.locator('[data-verdict="carried_out_otherwise"]').click()
    expect(judge.get_by_test_id("compare-judge-fields").get_by_label("When", exact=True)).to_be_checked()
    # (a field of two words is sent as a payload's key is: `startingPoint`)
    with page.expect_request(lambda request: request.method == "POST" and "/api/PairJudgement" in request.url) as sent:
        record(page, "carried_out_otherwise", "a month and a half late", fields={"Starting point": True})
    body = sent.value.post_data_json
    assert body is not None and body["fields"] == ["when", "startingPoint"], body
    expect(page.get_by_test_id("compare-judgement").first.get_by_test_id("compare-judgement-fields")).to_have_text("on When, Starting point")  # fmt: skip
    assert judged(accounts.api, "Journey", accounts.ordered, accounts.done)[0]["fields"] == ["when", "startingPoint"]
    record(page, "two_events")
    expect(page.get_by_test_id("compare-judgement")).to_have_count(5)
    # (the prescription in `statement`, as the model asks)
    stored = accounts.api.ok("GET", f"/api/PairJudgement/{judged(accounts.api, 'Journey', accounts.ordered, accounts.done)[0]['id']}")  # fmt: skip
    assert (stored["statement"]["targetId"], stored["other"]["targetId"]) == (accounts.ordered, accounts.done)
    # (the order's section: the pair judged two events folded)
    page.goto(f"/Journey/{accounts.ordered}")
    hydrated(page)
    expect(compared_section(page).get_by_test_id("compare-two-events")).to_have_text("1 judged two events")


def test_a_prohibition_and_a_permission_are_judged(logged_in: Page, accounts):
    """A prohibition breached: breach, complied, two events offered; a permission used: permission used, two events"""
    page = logged_in
    pair_page(page, "Journey", accounts.forbidden, accounts.went)
    expect(page.get_by_test_id("compare-said").get_by_test_id("compare-relation")).to_have_text("Breached")
    assert offered(page) == ["breach", "complied", "two_events"]
    record(page, "complied", "she stayed at home")
    record(page, "breach")
    page.goto(f"/Journey/{accounts.forbidden}")
    hydrated(page)
    row = compared_section(page).locator(f'[data-testid="compare-row"][data-other="{accounts.went}"]')
    expect(row).to_have_attribute("data-relation", "breach")
    expect(row.get_by_test_id("compare-judged")).to_contain_text("by e2e")
    pair_page(page, "Journey", accounts.permitted, accounts.used)
    expect(page.get_by_test_id("compare-said").get_by_test_id("compare-relation")).to_have_text("Permission used")
    assert offered(page) == ["permission_used", "two_events"]
    record(page, "permission_used")
    page.goto(f"/Journey/{accounts.permitted}")
    hydrated(page)
    row = compared_section(page).locator(f'[data-testid="compare-row"][data-other="{accounts.used}"]')
    expect(row).to_have_attribute("data-relation", "permission_used")
    expect(row.get_by_test_id("compare-judged")).to_contain_text("Judged")


def test_a_judgement_is_deleted_and_its_page_offers_no_edit(logged_in: Page, accounts):
    """Delete asks first (`/deletable`), then the judgement is gone from the page; a judgement's own page has Delete
    and no Edit, and its edit address says it is not changed once made"""
    page = logged_in
    pair_page(page, "Baptism", accounts.baptism, accounts.again)
    record(page, "agree", "to be taken back")
    (judgement,) = judged(accounts.api, "Baptism", accounts.baptism, accounts.again)
    page.goto(f"/PairJudgement/{judgement['id']}")
    hydrated(page)
    expect(page.get_by_role("heading", level=1)).to_contain_text("Agrees")
    expect(page.get_by_role("link", name="Edit")).to_have_count(0)
    expect(page.get_by_role("button", name="Delete")).to_be_visible()
    page.goto(f"/PairJudgement/{judgement['id']}/edit")
    expect(page.get_by_test_id("cannot-edit")).to_have_text(re.compile("not changed once made"))
    pair_page(page, "Baptism", accounts.baptism, accounts.again)
    page.get_by_test_id("compare-judgement").first.get_by_test_id("compare-delete").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_role("button", name="Delete").click()
    expect(dialog).to_have_count(0)
    expect(page.get_by_test_id("compare-judgement")).to_have_count(0)
    assert judged(accounts.api, "Baptism", accounts.baptism, accounts.again) == []


def test_a_pair_the_comparison_does_not_find_is_still_shown_and_may_be_judged(logged_in: Page, accounts):
    """Two baptisms of two people (no pair by rule, none through near entities): side by side all the same, with the
    line that the comparison found no relation, and the verdicts of two that describe"""
    page = logged_in
    pair_page(page, "Baptism", accounts.lonely, accounts.baptism)
    expect(page.get_by_test_id("compare-no-relation")).to_have_text("The comparison found no relation between these two.")  # fmt: skip
    expect(page.get_by_test_id("compare-column")).to_have_count(2)
    assert offered(page) == ["agree", "disagree", "two_events"]
    record(page, "two_events", "two people")
    # (a person's judgement is what is said above now, and that the comparison found nothing)
    expect(page.get_by_test_id("compare-no-relation")).to_have_count(0)
    expect(page.get_by_test_id("compare-said").get_by_test_id("compare-worked-out")).to_have_text("Worked out: no relation")
    # (an unknown statement, a class that is not compared: the ordinary not-found)
    page.goto(f"/compare/Baptism/{accounts.lonely}/00000000-0000-0000-0000-000000000000")
    expect(page.get_by_role("heading", name="Page not found")).to_be_visible()
    page.goto(f"/compare/Account/{accounts.first}/{accounts.no_source}")
    expect(page.get_by_role("heading", name="Page not found")).to_be_visible()


def test_the_page_of_a_pair_through_near_entities_says_so(logged_in: Page, accounts):
    """From the near group's row: "If these are the same Person", the two as chips, the way to merging them"""
    page = logged_in
    until_near(accounts.api, "Baptism", accounts.baptism)
    page.goto(f"/Baptism/{accounts.baptism}")
    hydrated(page)
    group = compared_section(page).get_by_test_id("compare-near-group")
    group.get_by_test_id("compare-relation").click()
    expect(page).to_have_url(re.compile(rf"/compare/Baptism/{accounts.baptism}/{accounts.namesake}$"))
    hydrated(page)
    said = page.get_by_test_id("compare-said")
    expect(said.get_by_test_id("compare-if-same")).to_have_text(re.compile("If these are the same Person", re.I))
    expect(said.locator(f'a[href="/Person/{accounts.people["Anna Voss"]}"]')).to_be_visible()
    expect(said.get_by_test_id("compare-merge")).to_have_attribute(
        "href", f"/Person/{accounts.people['Anna Vos']}/merge/{accounts.people['Anna Voss']}"
    )
    assert offered(page) == ["agree", "disagree", "two_events"]


def test_whose_claim_an_account_is_is_not_drawn_twice(logged_in: Page, accounts):
    """The source said under the title ("According to") is not a row of the contents again; the form keeps it; an
    account of no one has its other rows and no source row"""
    page = logged_in
    page.goto(f"/Account/{accounts.first}")
    hydrated(page)
    expect(page.get_by_test_id("according-to")).to_be_visible()
    contents = page.locator("dl").first
    expect(contents.locator("dt", has_text=re.compile("^Source$"))).to_have_count(0)
    expect(contents.locator("dt", has_text=re.compile("^Told$"))).to_have_count(1)
    page.goto(f"/Account/{accounts.first}/edit")
    hydrated(page)
    expect(page.get_by_text("Source", exact=True).first).to_be_visible()


def test_a_statement_that_is_not_compared_has_no_section(page: Page, accounts):
    """A baptism told as a tale (`Fiction`, `compared=False`): the route has no comparison of it, so no section and
    no request for its near pairs"""
    asked: list[str] = []
    page.on("request", lambda request: asked.append(request.url) if "/api/compare/" in request.url else None)
    page.goto(f"/Baptism/{accounts.fairy}")
    hydrated(page)
    expect(page.get_by_test_id("similar-section")).to_be_visible()
    expect(compared_section(page)).to_have_count(0)
    assert not any("near=true" in url for url in asked), asked


def test_a_refused_judgement_is_said_as_a_refused_save(logged_in: Page, accounts):
    """What the API refuses (a 422, its problems by field, as the judgement's own check gives them): a red toast, and the
    message at the part of the form it is about; nothing listed"""
    page = logged_in
    refusal = {"detail": [{"loc": ["body", "fields"], "msg": "'town' is not a field of Baptism", "type": "value_error"}]}

    def refuse(route):
        if route.request.method == "POST":
            route.fulfill(status=422, content_type="application/json", body=json.dumps(refusal))
        else:
            route.continue_()

    page.route("**/api/PairJudgement", refuse)
    pair_page(page, "Baptism", accounts.baptism, accounts.differs)
    judge = page.get_by_test_id("compare-judge")
    judge.locator('[data-verdict="disagree"]').click()
    judge.get_by_test_id("compare-record").click()
    expect(page.get_by_role("status", name="Notifications")).to_contain_text("Not saved")
    expect(judge.locator('[data-testid="compare-problems"][data-part="fields"]')).to_have_text("'town' is not a field of Baptism")  # fmt: skip
    expect(page.get_by_test_id("compare-judgement")).to_have_count(0)


def test_the_page_of_a_pair_the_reader_may_not_see_is_found_once_logged_in(page: Page, accounts):
    """An unpublished statement is a 404 to a reader not logged in (simulated in the browser, as the e2e project's
    accounts are not reviewed): the page of the pair is not found; logged in through the dialog, it is there, with no
    reload"""
    from test_login import log_in_through_the_dialog

    item = f"**/api/Baptism/{accounts.differs}*"
    page.route(item, lambda route: route.fulfill(status=404, content_type="application/json", body='{"detail":"Not found"}'))  # fmt: skip
    page.goto(f"/Baptism/{accounts.baptism}")
    hydrated(page)
    compared_section(page).locator(f'[data-testid="compare-row"][data-other="{accounts.differs}"]').get_by_test_id("compare-relation").click()  # fmt: skip
    expect(page.get_by_role("heading", name="Page not found")).to_be_visible()
    page.unroute(item)
    log_in_through_the_dialog(page)
    expect(page.get_by_test_id("compare-page")).to_be_visible()
    expect(page.get_by_test_id("compare-column")).to_have_count(2)


# ---------------------------------------------------------------------------
# "Similar" labelled by relation (step 7.6)
# ---------------------------------------------------------------------------


def similar_rows(page: Page):
    return page.get_by_test_id("similar-section").get_by_test_id("similar-row")


def similar_row(page: Page, id_: str):
    return similar_rows(page).filter(has=page.locator(f'a[href$="/{id_}"]'))


def chip_of(api, kind: str, id_: str) -> dict:
    """An item as the similar route lists it (its reference view)"""
    found = api.ok("GET", f"/api/{kind}/{id_}")
    return {"id": id_, "type": kind, "label": found["label"], **({"meta": found["meta"]} if "meta" in found else {})}


def listed(rows: list[dict]) -> list[dict]:
    return [{**row, "similarity": round(0.95 - n * 0.05, 2)} for n, row in enumerate(rows)]


def listing(accounts) -> list[dict]:
    """What "Similar" is made to list on the first baptism's page, nearest first: the other tellings, a person, an
    account, the fairy's baptism in a tale (not compared) and a journey (of a compared class, not related). Which of
    them the vectors put among the first ten is chance (the graph part), so the list is given, not waited for"""
    api = accounts.api
    return listed(
        [
            chip_of(api, "Baptism", accounts.agrees),
            chip_of(api, "Baptism", accounts.differs),
            chip_of(api, "Person", accounts.people["Anna Vos"]),
            chip_of(api, "Baptism", accounts.again),
            chip_of(api, "Account", accounts.first),
            chip_of(api, "Baptism", accounts.namesake),
            chip_of(api, "Baptism", accounts.fairy),
            chip_of(api, "Journey", accounts.went),
        ]
    )


def give_similar(page: Page, kind: str, id_: str, results: list[dict]) -> None:
    """The similar of an item answered with `results` (in the browser: the item's page reached by a link)"""
    body = json.dumps({"status": "ok", "results": results, "profiles": ["default"], "groups": []})
    page.route(f"**/api/{kind}/{id_}/similar*", lambda route: route.fulfill(status=200, content_type="application/json", body=body))  # fmt: skip


def held_back(page: Page, kind: str, id_: str) -> list:
    """The requests of the labels of an item's "Similar", kept back until let go"""
    held: list = []
    page.route(f"**/api/compare/{kind}/{id_}?others=*", lambda route: held.append(route))
    return held


def until_held(page: Page, held: list) -> None:
    deadline = time.monotonic() + 10
    while not held and time.monotonic() < deadline:
        page.wait_for_timeout(50)
    assert held, "the labels were not asked for"


def by_link(page: Page, kind: str, from_id: str, to_id: str) -> None:
    """From one statement's page to another's by its chip in "Compared" (a link: the page read in the browser)"""
    compared_section(page).locator(f'a[href="/{kind}/{to_id}"]').first.click()
    page.wait_for_url(re.compile(rf"/{kind}/{to_id}$"))


def to_the_first_baptism(page: Page, accounts, hold: list | None = None) -> list[dict]:
    """The first baptism's page, reached by a link from another telling's (so that its sections are read in the
    browser), with "Similar" answered by `listing`; `hold`: the request of its labels is kept back until let go"""
    results = listing(accounts)
    give_similar(page, "Baptism", accounts.baptism, results)
    if hold is not None:
        page.route(f"**/api/compare/Baptism/{accounts.baptism}?others=*", lambda route: hold.append(route))
    page.goto(f"/Baptism/{accounts.agrees}")
    hydrated(page)
    by_link(page, "Baptism", accounts.agrees, accounts.baptism)
    expect(similar_rows(page)).to_have_count(len(results))
    return results


def cells(page: Page) -> list[list]:
    """Where the chip, the bar and the figure of each row of "Similar" are, from the section's corner (the page may
    scroll meanwhile)"""
    corner = page.get_by_test_id("similar-section").bounding_box() or {"x": 0, "y": 0}
    boxes = []
    for row in similar_rows(page).all():
        found = [row.locator("a").first, row.get_by_role("meter"), row.locator("span.tabular-nums")]
        boxes.append(
            [
                {k: round(v - (corner[k] if k in ("x", "y") else 0), 1) for k, v in (each.bounding_box() or {}).items()}
                for each in found
            ]
        )
    return boxes


def test_similar_says_how_each_listed_statement_stands_to_this_one(page: Page, accounts):
    """On a baptism's page, "Similar" keeps its order by content, and each other telling it lists has its relation to
    this one at the end of its row, in the words of the "Compared" rows and linking to the two side by side; the judged
    pair says the judgement; what is not a statement of a compared class (a person, an account, the fairy's baptism in
    a tale) has none. The labels come after the list, and no chip, bar or figure moves when they come"""
    held: list = []
    results = to_the_first_baptism(page, accounts, hold=held)
    rows = similar_rows(page)
    # (the list drawn, the labels not yet come: where each cell is)
    until_held(page, held)
    expect(page.get_by_test_id("similar-relation")).to_have_count(0)
    before = cells(page)
    held[0].continue_()
    differs = similar_row(page, accounts.differs)
    expect(differs.get_by_test_id("similar-relation-link")).to_have_text("Disagrees")
    assert cells(page) == before
    # (the order given, nearest first)
    assert [row.get_attribute("data-similarity") for row in rows.all()] == [str(r["similarity"]) for r in results]

    agrees = similar_row(page, accounts.agrees)
    expect(agrees.get_by_test_id("similar-relation-link")).to_have_text("Agrees")
    expect(agrees.get_by_test_id("similar-relation-link")).to_have_attribute("href", f"/compare/Baptism/{accounts.baptism}/{accounts.agrees}")
    expect(agrees.get_by_test_id("similar-relation-link")).to_have_attribute("title", re.compile(r"^Likelihood \d\.\d\d$"))
    expect(agrees.get_by_test_id("similar-judged")).to_have_text("Judged")
    expect(differs.get_by_test_id("similar-relation-fields")).to_have_text("on Town")
    expect(differs.get_by_test_id("similar-judged")).to_have_count(0)
    expect(similar_row(page, accounts.again).get_by_test_id("similar-relation-link")).to_have_text("Agrees")
    # (Anna Voss's baptism: another person's, two events, nothing said)
    expect(similar_row(page, accounts.namesake).get_by_test_id("similar-relation-link")).to_have_count(0)
    for other in (accounts.people["Anna Vos"], accounts.first, accounts.fairy):
        expect(similar_row(page, other).get_by_test_id("similar-relation")).to_have_count(0)
    # (the link leads to the two side by side)
    agrees.get_by_test_id("similar-relation-link").click()
    page.wait_for_url(re.compile(rf"/compare/Baptism/{accounts.baptism}/{accounts.agrees}$"))
    expect(page.get_by_test_id("compare-page")).to_be_visible()


def test_a_long_label_on_a_narrow_page_moves_no_cell(page: Page, accounts):
    """The command's page 400 pixels wide: what was done late, judged so ("Carried out otherwise (When)", "Judged"),
    and the report of it ("Carried out", "Reported"): the chips, bars and figures where they were before the labels
    came; the label is cut where the room ends, and no row is taller"""
    api = accounts.api
    api.ok(
        "POST",
        "/api/PairJudgement",
        {
            "type": "PairJudgement",
            "label": "Carried out late",
            "verdict": "carried_out_otherwise",
            "fields": ["when"],
            "statement": ref("Journey", accounts.ordered),
            "other": ref("Journey", accounts.done),
        },
    )
    give_similar(page, "Journey", accounts.ordered, listed([chip_of(api, "Journey", accounts.done), chip_of(api, "Journey", accounts.rumoured), chip_of(api, "Journey", accounts.went)]))  # fmt: skip
    held = held_back(page, "Journey", accounts.ordered)
    page.goto(f"/Journey/{accounts.done}")
    hydrated(page)
    by_link(page, "Journey", accounts.done, accounts.ordered)
    expect(similar_rows(page)).to_have_count(3)
    until_held(page, held)
    # (narrow once there: a narrow page's "Compared" chips are not all to be clicked)
    page.set_viewport_size({"width": 400, "height": 900})
    page.wait_for_timeout(200)
    similar_rows(page).first.scroll_into_view_if_needed()
    before = cells(page)
    heights = [row.bounding_box()["height"] for row in similar_rows(page).all()]  # type: ignore[index]
    held[0].continue_()
    done = similar_row(page, accounts.done)
    expect(done.get_by_test_id("similar-relation-link")).to_have_text("Carried out otherwise")
    expect(done.get_by_test_id("similar-judged")).to_have_text("Judged")
    expect(similar_row(page, accounts.rumoured).locator('[data-assertion="reported"]')).to_have_count(1)
    assert cells(page) == before
    assert [row.bounding_box()["height"] for row in similar_rows(page).all()] == heights  # type: ignore[index]


def test_similar_s_filters_narrow_the_list_and_are_undone(page: Page, accounts):
    """"Only what stands against this" leaves the telling that disagrees on the town; "Only what the sources assert"
    leaves the statements that assert (no person, account or tale); both, what both keep; each undone gives the list
    back, and nothing is asked again; on another statement's page they are off again"""
    results = to_the_first_baptism(page, accounts)
    rows = similar_rows(page)
    expect(similar_row(page, accounts.differs).get_by_test_id("similar-relation-link")).to_have_text("Disagrees")
    filters = page.get_by_test_id("similar-filter")
    expect(filters).to_have_text(["Only what the sources assert", "Only what stands against this"])
    asked: list[str] = []
    page.on("request", lambda request: asked.append(request.url) if "/api/" in request.url else None)

    def shown() -> list[str]:
        return [(row.locator("a").first.get_attribute("href") or "").rsplit("/", 1)[-1] for row in rows.all()]

    against = page.get_by_label("Only what stands against this")
    against.check()
    expect(rows).to_have_count(1)
    assert shown() == [accounts.differs]
    against.uncheck()
    expect(rows).to_have_count(len(results))

    asserted = page.get_by_label("Only what the sources assert")
    asserted.check()
    # (the statements of compared classes that assert, in the list's order: the journey too)
    expect(rows).to_have_count(5)
    assert shown() == [accounts.agrees, accounts.differs, accounts.again, accounts.namesake, accounts.went]
    against.check()
    expect(rows).to_have_count(1)
    assert asked == []
    # (to another telling's page with both on: off there)
    by_link(page, "Baptism", accounts.baptism, accounts.again)
    expect(page.get_by_label("Only what stands against this")).not_to_be_checked()
    expect(page.get_by_label("Only what the sources assert")).not_to_be_checked()


def test_the_labels_of_the_page_before_coming_late_are_not_shown(page: Page, accounts):
    """The labels of the page a link was followed from, come back after this page's: this page's stay (each label
    links to the two of this page's statement)"""
    api = accounts.api
    give_similar(page, "Baptism", accounts.agrees, listed([chip_of(api, "Baptism", accounts.baptism), chip_of(api, "Baptism", accounts.differs), chip_of(api, "Baptism", accounts.again)]))  # fmt: skip
    results = listing(accounts)
    give_similar(page, "Baptism", accounts.baptism, results)
    before = held_back(page, "Baptism", accounts.agrees)
    # (the page before reached by a link too, so that its list is the one given)
    page.goto(f"/Baptism/{accounts.again}")
    hydrated(page)
    by_link(page, "Baptism", accounts.again, accounts.agrees)
    expect(similar_rows(page)).to_have_count(3)
    until_held(page, before)
    by_link(page, "Baptism", accounts.agrees, accounts.baptism)
    expect(similar_rows(page)).to_have_count(len(results))
    links = page.get_by_test_id("similar-relation-link")
    expect(similar_row(page, accounts.differs).get_by_test_id("similar-relation-link")).to_have_text("Disagrees")
    count = links.count()
    # (the page before's answer let go, and come back)
    with page.expect_response(lambda response: f"/compare/Baptism/{accounts.agrees}?others=" in response.url):
        before[0].continue_()
    page.wait_for_timeout(300)
    expect(links).to_have_count(count)
    for link in links.all():
        assert (link.get_attribute("href") or "").startswith(f"/compare/Baptism/{accounts.baptism}/")


def test_a_page_of_a_class_not_compared_has_no_labels_nor_filters_in_similar(page: Page, accounts):
    """An account and a person: "Similar" as without comparison, and the compare route never asked"""
    until_similar(accounts.api, "Account", accounts.first)
    asked: list[str] = []
    page.on("request", lambda request: asked.append(request.url) if "/api/compare/" in request.url else None)
    for path in (f"/Account/{accounts.first}", f"/Person/{accounts.people['Anna Vos']}"):
        page.goto(path)
        hydrated(page)
        expect(page.get_by_test_id("similar-section")).to_be_visible()
        expect(page.get_by_test_id("similar-labels")).to_have_count(0)
        expect(page.get_by_test_id("similar-filter")).to_have_count(0)
    assert asked == []


def test_a_judgement_s_history_offers_no_restore(logged_in: Page, accounts):
    """A judgement is never updated: its history shows its version, and says why it is not restored, with no Restore"""
    page = logged_in
    pair = accounts.api.ok("GET", f"/api/compare/Baptism/{accounts.baptism}?other={accounts.agrees}")["pairs"][0]
    judgement = pair["judgements"][0]["id"]
    page.goto(f"/PairJudgement/{judgement}")
    hydrated(page)
    page.get_by_role("button", name="History", exact=True).click()
    panel = page.get_by_test_id("history-panel")
    expect(panel).to_have_attribute("data-open", "true")
    panel.locator('[data-testid="history-version"][data-version="1"]').click()
    drawer = page.get_by_test_id("history-drawer")
    expect(drawer).to_have_attribute("data-open", "true")
    expect(drawer.get_by_test_id("history-not-restored")).to_have_text(
        "A Pair judgement is not changed once made: make a new one instead."
    )
    expect(drawer.get_by_test_id("history-restore")).to_have_count(0)


def test_a_statement_s_page_loaded_straight_labels_its_similar_once(page: Page, accounts):
    """The production build, the real vectors and the real labels (nothing intercepted): a baptism's page loaded
    straight, its "Similar" labelled with one request of the labels and nothing in the console; one more for a link
    to another telling's page, and one more for logging in through the dialog"""
    from test_login import log_in_through_the_dialog

    def ready(answer: dict) -> bool:
        return accounts.agrees in {r["id"] for r in answer["results"]}

    until_similar(accounts.api, "Baptism", accounts.baptism, ready)
    until_similar(accounts.api, "Baptism", accounts.again, lambda answer: accounts.baptism in {r["id"] for r in answer["results"]})  # fmt: skip
    asked: list[str] = []
    said: list[str] = []
    page.on("request", lambda request: asked.append(request.url) if "?others=" in request.url else None)
    page.on("console", lambda message: said.append(message.text) if message.type in ("error", "warning") else None)
    page.goto(f"/Baptism/{accounts.baptism}")
    hydrated(page)
    expect(similar_row(page, accounts.agrees).get_by_test_id("similar-relation-link")).to_have_text("Agrees")
    page.wait_for_timeout(500)
    assert len(asked) == 1, asked
    by_link(page, "Baptism", accounts.baptism, accounts.again)
    expect(similar_row(page, accounts.baptism).get_by_test_id("similar-relation-link")).to_have_text("Agrees")
    page.wait_for_timeout(500)
    assert len(asked) == 2, asked
    assert f"/compare/Baptism/{accounts.again}?others=" in asked[1]
    log_in_through_the_dialog(page)
    expect(similar_row(page, accounts.baptism).get_by_test_id("similar-relation-link")).to_have_text("Agrees")
    page.wait_for_timeout(1000)
    assert len(asked) == 3, asked
    assert said == [], said


def test_an_event_s_page_lists_who_was_expected_at_it_and_was_not(page: Page, muster):
    """Step 6.7: the company's muster, told with no soldiers named, and Hugo's muster with the company, denied, which
    the project's rule suggests was expected: on the muster's page, under "Compared", "Expected, and not there", the
    soldiers, the denial as a chip, and how expected it was ("suggested"). Read logged out"""
    page.goto(f"/Muster/{muster.mustered}")
    hydrated(page)
    section = compared_section(page)
    row = rows_of(section.get_by_test_id("compare-by-rule")).and_(page.locator(f"[data-other='{muster.muster}']"))
    expect(row).to_have_attribute("data-relation", "notable_absence")
    expect(row.get_by_test_id("compare-relation")).to_have_text("Expected, and not there")
    expect(row.get_by_test_id("compare-fields")).to_have_text("(Soldiers)")
    expect(row.locator(f'a[href="/Muster/{muster.muster}"]')).to_contain_text("Muster of the company, with Hugo")
    liveness = row.get_by_test_id("compare-liveness")
    expect(liveness).to_have_text("the denial was of something expected (suggested)")
    expect(liveness).to_have_attribute("data-judged", "false")

    # (from the denial's page, the muster told is the same; and on the two side by side, said again)
    page.goto(f"/Muster/{muster.muster}")
    hydrated(page)
    back = rows_of(compared_section(page)).and_(page.locator(f"[data-other='{muster.mustered}']"))
    expect(back).to_have_attribute("data-relation", "notable_absence")
    back.get_by_test_id("compare-relation").click()
    said = page.get_by_test_id("compare-said")
    expect(said.get_by_test_id("compare-relation")).to_have_text("Expected, and not there")
    expect(said.get_by_test_id("compare-liveness")).to_have_text("the denial was of something expected (suggested)")

