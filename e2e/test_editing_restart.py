"""The interface's server is started again under an open edit form (implementation_docs/live-editing-plan.md, step
4.1). The room of the item was in its memory, and is gone with it; the form's feed comes back by itself, finds a new
room, and gives it the draft it had, if the item is still at the version that was a draft of. The tests have an
interface server of their own, on the API and the database of the others, so that stopping it stops no one else."""

import signal
import subprocess
from collections.abc import Iterator
from types import SimpleNamespace

import pytest
from conftest import BIN, EDIT_POLL_MS, PASSWORD, USERNAME, Stack, environment, free_port, logged, stop, wait_for
from helpers import hydrated, room_saved, sent
from playwright.sync_api import Page, expect


@pytest.fixture(scope="module")
def own_server(stack: Stack) -> Iterator[SimpleNamespace]:
    """The built interface once more, on a port of its own: `url`, and `stop()` and `start()` (which takes what
    the environment of the server is to say besides)"""
    port = free_port()
    running: list[subprocess.Popen] = []

    def halt() -> None:
        for process in running:
            stop(process, signal.SIGTERM)
            try:
                process.wait(10)
            except subprocess.TimeoutExpired:
                stop(process, signal.SIGKILL)
        running.clear()

    def start(**more: str) -> None:
        process = logged(
            [
                str(BIN / "pangloss"),
                "interface",
                "serve",
                "--api-path",
                "/entity",
                "--port",
                str(port),
                "--api-url",
                stack.api,
            ],
            stack.project / "interface-restarted.log",
            "a",
            cwd=stack.project,
            env=environment(PANGLOSS_EDIT_POLL_MS=EDIT_POLL_MS, **more),
        )
        running.append(process)
        wait_for(f"http://127.0.0.1:{port}/", "the interface that is started again", process)

    start()
    try:
        yield SimpleNamespace(url=f"http://127.0.0.1:{port}", stop=halt, start=start)
    finally:
        halt()


@pytest.fixture
def editor(browser, own_server, types) -> Iterator[Page]:
    """A page of a browser that is logged in at the tests' own interface server"""
    context = browser.new_context(base_url=own_server.url)
    try:
        page = context.new_page()
        response = page.request.post("/api/users/session", form={"username": USERNAME, "password": PASSWORD})
        assert response.ok, response.text()
        yield page
    finally:
        context.close()


def a_will(data) -> str:
    marie = {"type": "Person", "id": data.marie}
    return data.api.ok(
        "POST",
        "/api/Will",
        {"testator": marie, "bequests": [{"type": "Bequest", "item": "a psalter", "recipient": marie}]},
    )["id"]


def test_a_form_gives_its_draft_to_the_server_that_was_started_again(editor: Page, data, own_server):
    will = a_will(data)
    editor.goto(f"/Will/{will}/edit")
    hydrated(editor)
    item = editor.get_by_label("Item", exact=True)
    expect(item).to_have_value("a psalter")
    with sent(editor):
        item.fill("a breviary")
    editor.get_by_role("button", name="Add Bequests").click()
    expect(item).to_have_count(2)
    with sent(editor):
        item.nth(1).fill("a book of hours")
    with sent(editor):
        editor.get_by_label("Find Person…").last.fill("Maximilian")
        editor.get_by_role("option", name="Maximilian").first.click()

    own_server.stop()
    # (written while there is no server: it goes up when there is one again, after the draft that is given back)
    item.first.fill("a missal")
    own_server.start()

    expect(editor.get_by_role("status").filter(has_text="The server was restarted")).to_be_visible(timeout=30_000)
    expect(item.first).to_have_value("a missal")
    expect(item.nth(1)).to_have_value("a book of hours")
    expect(editor.get_by_role("button", name="Save", exact=True)).to_be_enabled()
    with room_saved(editor) as answer:
        editor.get_by_role("button", name="Save", exact=True).click()
    assert answer.value.ok
    editor.wait_for_url(f"**/Will/{will}")
    stored = data.api.ok("GET", f"/api/Will/{will}")
    assert [(each["item"], each["recipient"]["id"]) for each in stored["bequests"]] == [
        ("a missal", data.marie),
        ("a book of hours", data.maximilian),
    ]
    assert stored["meta"]["version"] == 2


def test_a_draft_is_not_given_back_when_the_item_was_saved_while_the_server_was_down(editor: Page, data, own_server):
    will = a_will(data)
    editor.goto(f"/Will/{will}/edit")
    hydrated(editor)
    item = editor.get_by_label("Item", exact=True)
    with sent(editor):
        item.fill("a breviary")

    own_server.stop()
    stored = data.api.ok("GET", f"/api/Will/{will}/edit")
    stored["bequests"][0]["item"] = "a chalice"
    status, result = data.api.send("PUT", f"/api/Will/{will}", stored, headers={"If-Match": "*"})
    assert status == 200, result
    own_server.start()

    expect(editor.get_by_role("status").filter(has_text="what had not been saved is lost")).to_be_visible(timeout=30_000)
    expect(item).to_have_value("a chalice")
    expect(editor.get_by_role("button", name="Save", exact=True)).to_be_disabled()


def test_a_server_keeps_only_so_many_rooms(editor: Page, data, own_server):
    """Step 4.2: with as many rooms as the server keeps, each with someone in it, the form of one item more is not
    opened, and the page says why; it is when a room is free."""
    first, second = a_will(data), a_will(data)
    own_server.stop()
    own_server.start(PANGLOSS_EDIT_MAX_ROOMS="1")
    try:
        editor.goto(f"/Will/{first}/edit")
        hydrated(editor)
        expect(editor.get_by_label("Item", exact=True)).to_have_value("a psalter")
        other = editor.context.new_page()
        other.goto(f"/Will/{second}/edit")
        expect(other.get_by_text("Too many items are being edited at once")).to_be_visible()
        expect(other.get_by_label("Item", exact=True)).to_have_count(0)
        # (the first form is left, with nothing to save: its room is given up, and there is room for another)
        editor.goto(f"/Will/{first}")
        expect(editor.get_by_role("link", name="Edit", exact=True).first).to_be_visible()
        other.reload()
        expect(other.get_by_label("Item", exact=True)).to_have_value("a psalter")
    finally:
        own_server.stop()
        own_server.start()
