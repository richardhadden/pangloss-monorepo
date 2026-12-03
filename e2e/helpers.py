"""What the tests share about the pages"""

import re
import time

from playwright.sync_api import Page, expect


def hydrated(page: Page) -> None:
    """Wait until the page is interactive (before that the server-rendered page has no handlers, and a drag does nothing)"""
    page.wait_for_function("window._$HY && window._$HY.done")


def sent(page: Page):
    """`with sent(page): field.fill(...)`: waits until what the form of an item was given has gone up to the item's
    room (what is typed goes when the typing has stopped for a moment, not at each key). For a test that then writes
    to the item some other way and means the room to have had the form's change first."""
    return page.expect_response(lambda response: "/_server/data/changeRoom-" in response.url)


def room_saved(page: Page):
    """`with room_saved(page) as answer: save.click()`: waits for the answer to the save of an item that exists, which
    the form asks of the item's room (the browser sends no update of its own); `answer.value.ok` unless the API
    refused it."""
    return page.expect_response(lambda response: "/_server/data/saveRoom-" in response.url)


def box(locator) -> dict:
    """Where an element is on the page (`bounding_box()` is `None` for one that is not visible)"""
    found = locator.bounding_box()
    assert found is not None
    return found


def row(page: Page, label: str):
    """A row of the typology tree, by its link"""
    return page.locator("[data-type-id]").filter(
        has=page.get_by_role("link", name=label, exact=True)
    )


def drag(page: Page, label: str, onto: str, where: str = "middle") -> None:
    """Drag a row onto another with the mouse as a person moves it: in steps, because the browser starts a drag only
    when the mouse has moved. `where` on the other row: its `middle` (below that type), or its `top` or `bottom` edge
    (beside it)"""
    hydrated(page)
    source = row(page, label).bounding_box()
    page.mouse.move(source["x"] + 40, source["y"] + 4)
    page.mouse.down()
    page.mouse.move(source["x"] + 46, source["y"] + 10, steps=3)
    box = row(page, onto).bounding_box()
    y = {
        "middle": box["height"] / 2,
        "top": 2,
        "bottom": box["height"] - 2,
    }[where]
    page.mouse.move(box["x"] + 60, box["y"] + y, steps=10)
    page.mouse.up()


def expand_nav(page: Page) -> None:
    """Open the navigation bar by moving the mouse over it, as a person does (its login button, language and model links are
    there only when it is open). The bar opens when the mouse enters and closes when it leaves; its button toggles, so a click
    on it after the mouse came over it closes it again"""
    hydrated(page)
    page.locator("nav[aria-label='Main']").hover()
    expect(
        page.get_by_role("button", name="Pin the navigation bar open")
    ).to_be_visible()


def retract_nav(page: Page) -> None:
    """Close the bar by moving the mouse off it"""
    page.mouse.move(600, 400)
    expect(page.get_by_role("button", name="Expand the navigation bar")).to_be_visible()


def pick(menu, value: str | None = None, *, label: str | None = None) -> None:
    """Chooses from a menu of the search form (`MenuSelect`, a combobox that opens a list): by the option's value, or
    by its text"""
    menu.click()
    listbox = menu.page.locator(f"[id='{menu.get_attribute('aria-controls')}']")
    if value is not None:
        listbox.locator(f'[role="option"][data-value="{value}"]').click()
    else:
        listbox.get_by_role("option", name=label, exact=True).click()


def add_filter(scope, name: str) -> None:
    """Adds a filter to the search form from the menu at the foot of `scope` (the page: the root's; a nested node:
    its own, which is the last in it), by the name of the field or row (any case)"""
    menu = scope.get_by_role("combobox", name="Add a filter").last
    menu.click()
    listbox = menu.page.locator(f"[id='{menu.get_attribute('aria-controls')}']")
    listbox.get_by_role("option").filter(
        has_text=re.compile(f"^{re.escape(name)}$", re.I)
    ).first.click()


def outside_similar(locator):
    """What `locator` finds outside the section "Similar" (`pangloss_vectors`), which lists other items as chips after the
    contents of every item's page: for a test of the page's own links and text"""
    return locator.and_(locator.page.locator(":not([data-testid='similar-section'] *)"))


def until_similar(api, type_: str, id_: str, ready=lambda answer: True, seconds: float = 60, **params) -> dict:
    """The answer of `GET /api/{type_}/{id_}/similar` once the worker of the vectors has worked the item out (its
    `status` is "ok") and `ready(answer)` holds: asked again until then (`pangloss_vectors`; `api` is a `Client`)"""
    import time
    import urllib.parse

    query = f"?{urllib.parse.urlencode(params)}" if params else ""
    deadline = time.monotonic() + seconds
    while True:
        answer = api.ok("GET", f"/api/{type_}/{id_}/similar{query}")
        if answer["status"] == "ok" and ready(answer):
            return answer
        assert time.monotonic() < deadline, f"the similar of {type_} {id_} were not worked out: {answer}"
        time.sleep(0.3)


def until_candidates(api, id_: str, ready=lambda candidates: True, seconds: float = 60, limit: int = 5) -> list[dict]:
    """The candidates of the stored mention `id_` (`GET /api/reconcile/candidates/{id_}`, `pangloss_reconcile`) once the
    answer's `status` is "ok" and `ready(candidates)` holds: asked again until then, as the worker of the vectors
    brings the entities' vectors up to date after each write (`api` is a `Client`)"""
    import time

    deadline = time.monotonic() + seconds
    while True:
        answer = api.ok("GET", f"/api/reconcile/candidates/{id_}?limit={limit}")
        found = next((unknown["candidates"] for unknown in answer["unknowns"] if unknown["id"] == id_), [])
        if answer["status"] == "ok" and ready(found):
            return found
        assert time.monotonic() < deadline, f"the candidates of {id_} were not worked out: {answer}"
        time.sleep(0.3)


def fit_in_use(stand_in: str, constant: float = 3.0) -> str:
    """A fit of reconciliation's decisions put in use (`PGReconcileModel`, step 11.6 of `pangloss_reconcile`), of
    today's signatures: copied from what the stored route last offered for `stand_in` (`PGReconcileShown`, written by
    `until_candidates`), so the route uses it; its "none of these" model weighs nothing and says
    1 / (1 + e^-constant) of every list (3: 95%). Its id. `forget("PGReconcileModel")` takes it away"""
    import datetime
    import json
    import uuid

    import neo4j
    from conftest import MEMGRAPH_AUTH, MEMGRAPH_URI

    none = {"features": [], "weights": [], "constant": constant, "examples": 120, "yes": 60, "ridge": 1.0}
    id_ = str(uuid.uuid4())
    driver = neo4j.GraphDatabase.driver(MEMGRAPH_URI, auth=MEMGRAPH_AUTH)
    try:
        # (at most one in use, as `pangloss reconcile learn` leaves it)
        driver.execute_query(  # ty: ignore[no-matching-overload]
            "MATCH (m:PGReconcileModel {in_use: true}) SET m.in_use = false", database_="memgraph"
        )
        records, _, _ = driver.execute_query(  # ty: ignore[no-matching-overload]
            """
            MATCH (s:PGReconcileShown {stand_in: $stand_in})
            WITH s ORDER BY s.at DESC LIMIT 1
            CREATE (m:PGReconcileModel {id: $id, at: $at, profile: s.profile, signature: s.signature, parts: s.parts,
                weights: s.weights, features: s.features, least: s.least, decisions: 120, latest: $at, ranking: null,
                none: $none, ranking_why: null, none_why: null, compared: $compared, in_use: true})
            RETURN m.id AS id
            """,
            stand_in=stand_in,
            id=id_,
            at=datetime.datetime.now(datetime.UTC),
            none=json.dumps(none),
            compared=json.dumps({"ranking": None, "none": {"decisions": 120, "model": 90, "baseline": 60}}),
            database_="memgraph",
        )
    finally:
        driver.close()
    assert [record["id"] for record in records] == [id_], f"nothing was offered for {stand_in}: no fit planted"
    return id_


def wait_for_versions(api, id: str, count: int, type: str = "Statement") -> dict:
    """The history of an item once it has `count` versions (they are recorded just after the write)"""
    deadline = time.monotonic() + 10
    while True:
        status, listing = api.send("GET", f"/api/{type}/{id}/history")
        if status == 200 and len(listing["versions"]) >= count:
            return listing
        assert time.monotonic() < deadline, (status, listing)
        time.sleep(0.1)
