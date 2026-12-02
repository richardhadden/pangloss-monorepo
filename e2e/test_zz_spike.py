"""SPIKE for step 0.1 of the live editing plan: not to be committed to the working branch."""

import json
import os
import time

import pytest
from conftest import PASSWORD, USERNAME
from helpers import hydrated
from playwright.sync_api import Browser, expect

pytestmark = pytest.mark.xdist_group("dev-server")
MODE = os.environ.get("SPIKE_MODE", "plain")
DELAY = os.environ.get("SPIKE_DELAY", "400")

WATCH = """(e) => { const seen = window.__seen = []; window.__blur = 0; e.addEventListener('blur', () => window.__blur++);
  const tick = () => { if (window.__seen !== seen) return; const v = e.isConnected ? e.value + '|' + e.selectionStart : 'GONE';
    if (seen.at(-1) !== v) seen.push(v); requestAnimationFrame(tick); }; tick(); }"""


def opened(browser: Browser, dev_url: str, path: str, log: list, who: str):
    context = browser.new_context()
    page = context.new_page()
    page.on("pageerror", lambda error: log.append(f"{who} pageerror: {error}"))
    page.on(
        "console",
        lambda m: log.append(f"{who} console.{m.type}: {m.text[:260]}") if m.type in ("error", "warning") else None,
    )
    response = page.request.post(f"{dev_url}/api/users/session", form={"username": USERNAME, "password": PASSWORD})
    assert response.ok
    page.goto(f"{dev_url}{path}")
    hydrated(page)
    return page


def test_spike(browser: Browser, data, types, dev_url: str):
    api = types.admin()
    report = api.ok(
        "POST",
        "/api/Report",
        {
            "label": "Shared",
            "text": "The text",
            "sections": [
                {"type": "ReportSection", "label": "First section", "body": "The first"},
                {"type": "ReportSection", "label": "Second section", "body": "The second"},
            ],
            "findings": [],
        },
    )["id"]
    event = api.ok(
        "POST",
        "/api/Event",
        {"label": "Dated", "text": "It happened", "when": {"type": "ExactDate", "year": 1500, "month": 3, "day": 2, "calendar": "julian"}},
    )["id"]
    log: list[str] = []
    out: dict = {}
    path = f"/Report/{report}/edit?together={MODE}&delay={DELAY}"
    a = opened(browser, dev_url, path, log, "A")
    b = opened(browser, dev_url, path, log, "B")
    text_a = a.get_by_label("Text", exact=True)
    text_b = b.get_by_label("Text", exact=True)
    step = "start"
    wait = int(DELAY) * 3 + 1500
    try:
        expect(text_a).to_have_value("The text", timeout=20000)
        expect(text_b).to_have_value("The text", timeout=20000)

        step = "R1"  # typing in the middle of a box, with a slow server
        text_a.click()
        text_a.evaluate("e => e.setSelectionRange(4, 4)")
        text_a.evaluate(WATCH)
        text_a.press_sequentially("0123456", delay=40)
        a.wait_for_timeout(500)
        text_a.press_sequentially("789ab", delay=40)
        a.wait_for_timeout(wait)
        out["R1 A's box"] = text_a.input_value()
        out["R1 values and carets seen in A"] = a.evaluate("window.__seen")
        out["R1 blurs"] = a.evaluate("window.__blur")
        out["R1 B sees"] = text_b.input_value()

        step = "R8"  # what another person changes while our own changes are on their way: when is it seen?
        label_b = b.get_by_label("Label", exact=True).first
        section_a = a.get_by_label("Body", exact=True).first
        section_seen_in_b = b.get_by_label("Body", exact=True).first
        section_seen_in_b.evaluate("""(e) => { const seen = window.__other = []; const t0 = performance.now();
          const tick = () => { const v = e.value;
          if (!seen.length || seen.at(-1)[0] !== v) seen.push([v, Math.round(performance.now() - t0)]); requestAnimationFrame(tick); }; tick(); }""")
        label_b.click()
        label_b.press("End")
        b.evaluate("window.__typing = [performance.now()]")
        import threading  # noqa
        # (B types for about four seconds; A changes another box one second in)
        label_b.press_sequentially(" 0123456789012345678901234", delay=40)
        section_a.fill("changed by A")
        label_b.press_sequentially(" 0123456789012345678901234567890123456789012345678901234567890123456789", delay=40)
        out["R8 B typing ended at (ms, on the watcher's clock)"] = b.evaluate("Math.round(performance.now() - window.__typing[0])")
        out["R8 B's first body by locator, as typing ends"] = b.get_by_label("Body", exact=True).first.input_value()
        out["R8 watched element still on the page"] = section_seen_in_b.evaluate("e => e.isConnected")
        out["R8 actions as typing ends"] = b.evaluate("JSON.stringify({...window.__spike, events: undefined, now: Math.round(performance.now() - window.__spike.t0)})")
        b.wait_for_timeout(wait + 6000)
        out["R8 actions later"] = b.evaluate("JSON.stringify({...window.__spike, now: Math.round(performance.now() - window.__spike.t0)})")
        b.wait_for_timeout(1000)
        out["R8 actions much later"] = b.evaluate("JSON.stringify({...window.__spike, now: Math.round(performance.now() - window.__spike.t0)})")
        out["R8 B's first body by locator, much later"] = b.get_by_label("Body", exact=True).first.input_value()
        out["R8 B's first body by locator, later"] = b.get_by_label("Body", exact=True).first.input_value()
        out["R8 A's first body"] = a.get_by_label("Body", exact=True).first.input_value()
        out["R8 A's change seen in B at (ms; typing began near 0, A changed near 1100)"] = b.evaluate("window.__other")
        out["R8 label in A"] = a.get_by_label("Label", exact=True).first.input_value()[-12:]

        step = "done"
    except Exception as error:  # noqa: BLE001
        out["error"] = str(error)[:1500]
    finally:
        out["reached"] = step
        a.screenshot(path="/tmp/spike_a.png", full_page=True)
        b.screenshot(path="/tmp/spike_b.png", full_page=True)
        print("SPIKE", MODE, DELAY, json.dumps(out, indent=1))
        print("LOG\n" + "\n".join(x for x in log if "ABANDONED_FLIGHTS" not in x and "SILENT_HOLD" not in x)[:6000])
    assert False
