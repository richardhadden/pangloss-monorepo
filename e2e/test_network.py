"""Network graphs (`pangloss_network`): its interface module adds a link "Network" to the console of the page of an
item whose class has a view (`_network_meta`), and the page it leads to, the item's ego network drawn with Sigma.js
(WebGL) with the same graph as a list under it. The e2e project's `Person` has a view of the derived class `SameGroup`
(conftest.py), so the fixture `grouped` gives Jan a network: Pieter and Margriet of the guild, 25 councillors of the
council, and the edges among those. What a selected line rests on is drawn by `pangloss_derived`'s module, in the
place `networkEdge`."""

import re

from helpers import box, hydrated, pick
from playwright.sync_api import Page, expect


def graph(page: Page):
    return page.get_by_test_id("network-graph")


def hop(page: Page, number: int):
    return page.locator(f'[data-testid="network-hop"][data-hop="{number}"]')


def listed(page: Page, number: int):
    return hop(page, number).get_by_test_id("network-listed")


def row_of(page: Page, name: str):
    # (a chip's link is named by its type and its label)
    return page.get_by_test_id("network-listed").filter(
        has=page.get_by_role("link", name=re.compile(rf"^Person\s*{name}$"))
    )


def test_a_person_has_a_link_to_their_network_and_a_group_has_none(page: Page, grouped):
    page.goto(f"/Person/{grouped.jan}")
    hydrated(page)
    link = page.get_by_role("link", name="Network", exact=True)
    expect(link).to_have_attribute("href", f"/network/Person/{grouped.jan}")
    link.click()
    page.wait_for_url(f"**/network/Person/{grouped.jan}")
    head = page.get_by_test_id("network-page")
    expect(head).to_contain_text("Network of")
    expect(head.get_by_role("link", name="Jan")).to_have_attribute("href", f"/Person/{grouped.jan}")
    expect(page).to_have_title(re.compile(r"^Network \| Jan \| Person"))
    # (and back, by the console)
    page.get_by_role("link", name="Back to the item").click()
    page.wait_for_url(f"**/Person/{grouped.jan}")

    # (a class with no view: no link, and no page)
    page.goto(f"/Group/{grouped.guild}")
    hydrated(page)
    expect(page.get_by_role("heading", name="The guild")).to_be_visible()
    expect(page.get_by_role("link", name="Network", exact=True)).to_have_count(0)
    page.goto(f"/network/Group/{grouped.guild}")
    expect(page.get_by_role("heading", name="Page not found")).to_be_visible()


def test_the_network_is_drawn_and_listed(page: Page, grouped):
    errors: list[str] = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(f"/network/Person/{grouped.jan}")
    # (the list is rendered by the server: there before the page is interactive, and without the graph)
    expect(listed(page, 1)).to_have_count(27)
    expect(hop(page, 1).locator("h3")).to_have_text(re.compile(r"One step away\s*\(27\)"))
    expect(hop(page, 2)).to_have_count(0)
    expect(listed(page, 1).first).to_contain_text("Same group")
    # (27 from Jan, one between Pieter and Margriet, and 300 among the 25 councillors)
    expect(page.get_by_test_id("network-counts")).to_have_text("28 shown, 328 connections")
    expect(page.get_by_test_id("network-cut")).to_have_count(0)
    hydrated(page)
    # (drawn in the browser, by code fetched for it: a WebGL canvas in the container)
    expect(graph(page)).to_have_attribute("data-state", "drawn", timeout=20_000)
    assert page.get_by_test_id("network-canvas").locator("canvas").count() >= 1
    drawn = box(graph(page))
    assert drawn["height"] >= 380 and drawn["width"] >= 400
    # (the one kind of the view, in the legend, and shown)
    kind = page.get_by_test_id("network-kind")
    expect(kind).to_have_text(["Same group"])
    expect(kind).to_have_attribute("aria-pressed", "true")
    # (the only kind cannot be left out: the graph stays as it is)
    kind.click()
    expect(page.get_by_test_id("network-counts")).to_have_text("28 shown, 328 connections")
    assert "kinds=" not in page.url
    # (the buttons over the graph)
    expect(page.get_by_role("button", name="Show the whole graph")).to_be_visible()
    assert errors == []


def test_fewer_steps_are_chosen_in_the_bar_and_kept_in_the_address(page: Page, grouped):
    page.goto(f"/network/Person/{grouped.pieter}")
    hydrated(page)
    # (Pieter: Jan and Margriet, and through Jan the 25 councillors)
    expect(listed(page, 1)).to_have_count(2)
    expect(listed(page, 2)).to_have_count(25)
    steps = page.get_by_role("combobox", name="Steps", exact=True)
    expect(steps).to_have_text("2 steps")
    pick(steps, "1")
    page.wait_for_url("**hops=1")
    expect(hop(page, 2)).to_have_count(0)
    expect(page.get_by_test_id("network-counts")).to_have_text("3 shown, 2 connections")
    expect(graph(page)).to_have_attribute("data-state", "drawn", timeout=20_000)
    # (opened at that address, it is read so on the server)
    page.goto(f"/network/Person/{grouped.pieter}?hops=1")
    expect(page.get_by_test_id("network-counts")).to_have_text("3 shown, 2 connections")
    hydrated(page)
    expect(steps).to_have_text("1 step")
    pick(steps, "2")
    expect(listed(page, 2)).to_have_count(25)
    assert "hops=" not in page.url


def test_one_listed_is_shown_beside_the_graph_with_why_a_line_is_there(page: Page, grouped):
    page.goto(f"/network/Person/{grouped.jan}")
    hydrated(page)
    expect(graph(page)).to_have_attribute("data-state", "drawn", timeout=20_000)
    expect(page.get_by_test_id("network-panel")).to_have_count(0)
    row_of(page, "Pieter").get_by_role("button", name="Show in the graph").click()
    panel = page.get_by_test_id("network-panel")
    expect(panel).to_be_visible()
    expect(panel.get_by_role("link", name=re.compile("Pieter")).first).to_have_attribute("href", f"/Person/{grouped.pieter}")
    expect(panel).to_contain_text("One step away")
    # (his edges here: to Jan, the nearest, first, and to Margriet)
    edges = panel.get_by_test_id("network-panel-edge")
    expect(edges).to_have_count(2)
    expect(edges.nth(0).get_by_role("link")).to_have_text(re.compile("Jan"))
    expect(edges.nth(1).get_by_role("link")).to_have_text(re.compile("Margriet"))
    expect(panel.get_by_test_id("network-centre")).to_have_attribute("href", f"/network/Person/{grouped.pieter}")
    # (the graph has made room for the panel, and is still there)
    assert box(graph(page))["width"] < box(page.locator("main"))["width"] - 300

    # (the line to Jan: its kind, its two ends, and from `pangloss_derived` the group and the rule and documents)
    edges.nth(0).get_by_role("button", name=re.compile("Same group")).click()
    expect(panel.get_by_test_id("network-edge-kind")).to_have_text("Same group")
    why = panel.get_by_test_id("network-derived-edge")
    expect(why).to_have_count(1)
    expect(why.get_by_role("link", name=re.compile(r"^Group\s*The guild$"))).to_have_attribute(
        "href", f"/Group/{grouped.guild}"
    )
    expect(why).to_contain_text("Two people said to be members of one group")
    expect(why.get_by_role("link", name="Jan in The guild")).to_be_visible()
    expect(why.get_by_role("link", name="Pieter in The guild")).to_be_visible()

    panel.get_by_role("button", name="Close").click()
    expect(panel).to_have_count(0)



def test_the_network_of_one_in_the_graph_is_added_to_it_and_taken_out_again(page: Page, grouped):
    # (Pieter, one step out: Jan and Margriet, and nothing known of what else they are connected to)
    page.goto(f"/network/Person/{grouped.pieter}?hops=1")
    hydrated(page)
    expect(graph(page)).to_have_attribute("data-state", "drawn", timeout=20_000)
    counts = page.get_by_test_id("network-counts")
    expect(counts).to_have_text("3 shown, 2 connections")
    expect(page.get_by_test_id("network-marks")).to_contain_text("A + has more connections")
    row_of(page, "Jan").get_by_role("button", name="Show in the graph").click()
    panel = page.get_by_test_id("network-panel")
    toggle = panel.get_by_test_id("network-toggle")
    expect(toggle).to_have_text("Add the connections from here")
    # (selected, he has a button beside him in the graph, over the canvas: the same action as the panel's)
    beside = graph(page).get_by_role("button", name="Add the connections from here")
    expect(beside).to_be_visible()
    expect(beside).to_have_attribute("data-open", "false")
    inside, around = box(beside), box(graph(page))
    assert around["x"] < inside["x"] < around["x"] + around["width"]
    assert around["y"] < inside["y"] < around["y"] + around["height"]
    beside.click()
    # (Jan's own: the 25 councillors, a step beyond him, the 300 lines among them, and his line to Margriet)
    expect(counts).to_have_text("28 shown, 328 connections")
    expect(listed(page, 1)).to_have_count(2)
    expect(listed(page, 2)).to_have_count(25)
    assert page.url.endswith(f"open={grouped.jan}")
    expect(toggle).to_have_text("Remove the connections added from here")
    expect(graph(page).get_by_role("button", name="Remove the connections added from here")).to_be_visible()
    expect(graph(page)).to_have_attribute("data-state", "drawn")
    # (Margriet is now known to be connected to Jan and Pieter only, both shown: nothing of hers to add)
    row_of(page, "Margriet").get_by_role("button", name="Show in the graph").click()
    expect(panel).to_contain_text("One step away")
    expect(toggle).to_have_count(0)
    expect(graph(page).get_by_test_id("network-node-toggle")).to_have_count(0)
    # (the item the graph is of is never opened: its network is the graph)
    page.goto(f"/network/Person/{grouped.pieter}?hops=1&open={grouped.pieter}")
    expect(counts).to_have_text("3 shown, 2 connections")

    # (opened at that address, it is read so on the server; taken out again, the graph is as it was)
    page.goto(f"/network/Person/{grouped.pieter}?hops=1&open={grouped.jan}")
    expect(counts).to_have_text("28 shown, 328 connections")
    hydrated(page)
    row_of(page, "Jan").get_by_role("button", name="Show in the graph").click()
    expect(toggle).to_have_text("Remove the connections added from here")
    toggle.click()
    expect(counts).to_have_text("3 shown, 2 connections")
    expect(hop(page, 2)).to_have_count(0)
    assert "open=" not in page.url


def test_while_a_network_opened_is_read_the_graph_before_is_greyed(page: Page, grouped):
    """`?open=` changes the address's search, not its path, so the page as a whole is not greyed: the graph and its list
    are (`network-body`, `aria-busy`) while the added network is read, here held back until the test lets it go"""
    held: list = []
    page.goto(f"/network/Person/{grouped.pieter}?hops=1")
    hydrated(page)
    expect(graph(page)).to_have_attribute("data-state", "drawn", timeout=20_000)
    body = page.get_by_test_id("network-body")
    expect(body).not_to_have_attribute("aria-busy", "true")
    page.route(f"**/api/network/Person/{grouped.jan}?*", lambda route: held.append(route))
    row_of(page, "Jan").get_by_role("button", name="Show in the graph").click()
    page.get_by_test_id("network-panel").get_by_test_id("network-toggle").click()
    expect(body).to_have_attribute("aria-busy", "true")
    expect(body).to_have_class(re.compile(r"opacity-50"))
    # (the graph before still on show meanwhile, and the page itself not greyed)
    expect(page.get_by_test_id("network-counts")).to_have_text("3 shown, 2 connections")
    expect(page.locator("main")).not_to_have_attribute("aria-busy", "true")
    page.wait_for_timeout(300)
    for route in held:
        route.continue_()
    page.unroute(f"**/api/network/Person/{grouped.jan}?*")
    expect(page.get_by_test_id("network-counts")).to_have_text("28 shown, 328 connections")
    expect(body).not_to_have_attribute("aria-busy", "true")


def test_the_item_itself_is_left_out_of_its_own_network_and_brought_back(page: Page, grouped):
    page.goto(f"/network/Person/{grouped.jan}")
    hydrated(page)
    expect(graph(page)).to_have_attribute("data-state", "drawn", timeout=20_000)
    counts = page.get_by_test_id("network-counts")
    expect(counts).to_have_text("28 shown, 328 connections")
    itself = page.get_by_test_id("network-ego")
    expect(itself).to_have_text("Jan")
    expect(itself).to_have_attribute("aria-pressed", "true")
    itself.click()
    # (without Jan and his 27 lines: the 27 others, with the line of the guild's two and the 300 of the council)
    expect(counts).to_have_text("27 shown, 301 connections")
    expect(itself).to_have_attribute("aria-pressed", "false")
    assert page.url.endswith("ego=off")
    expect(listed(page, 1)).to_have_count(27)
    expect(graph(page)).to_have_attribute("data-state", "drawn")
    # (one of them shown beside the graph has no line to Jan there)
    row_of(page, "Pieter").get_by_role("button", name="Show in the graph").click()
    edges = page.get_by_test_id("network-panel").get_by_test_id("network-panel-edge")
    expect(edges).to_have_count(1)
    expect(edges.get_by_role("link")).to_have_text(re.compile("Margriet"))
    # (opened at that address, it is so from the server; and back)
    page.goto(f"/network/Person/{grouped.jan}?ego=off")
    expect(counts).to_have_text("27 shown, 301 connections")
    hydrated(page)
    expect(graph(page)).to_have_attribute("data-state", "drawn", timeout=20_000)
    itself.click()
    expect(counts).to_have_text("28 shown, 328 connections")
    assert "ego=" not in page.url


def test_the_link_of_one_listed_centres_the_network_on_them(page: Page, grouped):
    page.goto(f"/network/Person/{grouped.jan}")
    hydrated(page)
    row_of(page, "Margriet").get_by_test_id("network-recentre").click()
    page.wait_for_url(f"**/network/Person/{grouped.margriet}")
    expect(page.get_by_test_id("network-page").get_by_role("link", name="Margriet")).to_be_visible()
    expect(listed(page, 1)).to_have_count(2)
    expect(listed(page, 2)).to_have_count(25)
    expect(graph(page)).to_have_attribute("data-state", "drawn", timeout=20_000)
    # (the councillors, two steps from her, are counted anew for this network: each has more than is shown)
    expect(page.get_by_test_id("network-marks")).to_be_visible()
    row_of(page, "Councillor 01").get_by_role("button", name="Show in the graph").click()
    expect(page.get_by_test_id("network-panel").get_by_test_id("network-toggle")).to_have_text(
        "Add the connections from here"
    )
    # (back is the network it came from)
    page.go_back()
    page.wait_for_url(f"**/network/Person/{grouped.jan}")
    expect(listed(page, 1)).to_have_count(27)


def test_someone_with_no_connections_and_someone_not_there(page: Page, grouped):
    page.goto(f"/network/Person/{grouped.hendrik}")
    hydrated(page)
    expect(page.get_by_test_id("network-page").get_by_role("link", name="Hendrik")).to_be_visible()
    expect(page.get_by_test_id("network-none")).to_have_text("No connections found.")
    expect(graph(page)).to_have_count(0)
    page.goto("/network/Person/01900000-0000-7000-8000-000000000000")
    expect(page.get_by_role("heading", name="Page not found")).to_be_visible()
    # (a kind the view does not have)
    page.goto(f"/network/Person/{grouped.jan}?kinds=Friends")
    expect(page.get_by_role("heading", name="Page not found")).to_be_visible()


def test_no_other_page_fetches_the_code_that_draws_a_graph(page: Page, grouped):
    fetched: list[str] = []
    page.on("request", lambda request: fetched.append(request.url) if "/assets/" in request.url else None)
    page.goto(f"/Person/{grouped.jan}")
    hydrated(page)
    expect(page.get_by_role("link", name="Network", exact=True)).to_be_visible()
    page.wait_for_load_state("networkidle")
    before = len(fetched)
    assert [url for url in fetched if re.search(r"/(sigma|NetworkPage|NetworkGraph)-", url)] == []
    page.get_by_role("link", name="Network", exact=True).click()
    expect(graph(page)).to_have_attribute("data-state", "drawn", timeout=20_000)
    assert [url for url in fetched[before:] if "/sigma-" in url], fetched[before:]
