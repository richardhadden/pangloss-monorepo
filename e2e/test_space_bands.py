"""The band of a semantic space (`spaceBand`, `primitives/kindTint.ts`): a flat tint, the class's colour or one by its
depth, with no pattern over it whatever the space says of what it holds (the patterns by kind were taken out,
2026-12-07: a blur on an ordinary screen). In the e2e project (conftest.py) `Not` denies, `Denied` and `Reported` are
plain spaces."""

import re
from types import SimpleNamespace

import pytest
from conftest import forget
from helpers import hydrated
from playwright.sync_api import Page, expect


@pytest.fixture
def ledgers(data) -> SimpleNamespace:
    """A ledger with an entry in `Not` and one in `Denied`; an affidavit with a claim in `Not`; a hearsay reported"""
    forget("Affidavit", "Hearsay", "Not", "Reported", "Denied", "Claim")
    api = data.api

    def same(label: str) -> dict:
        return {
            "type": "SameEntity",
            "label": label,
            "target": [{"type": "Person", "id": data.maximilian}, {"type": "Person", "id": data.charles}],
        }

    ledger = api.ok(
        "POST",
        "/api/Ledger",
        {
            "label": "Ledger of Bruges",
            "entries": [
                {"type": "Not", "contents": [same("Max is not Charles")]},
                {"type": "Denied", "contents": [same("Max is Charles, denied")]},
            ],
        },
    )["id"]
    api.ok(
        "POST",
        "/api/Affidavit",
        {
            "label": "An affidavit",
            "deponent": {"type": "Person", "id": data.marie},
            "claims": [{"type": "Not", "contents": [{"type": "Claim", "label": "The mill burnt", "text": "It did not"}]}],
        },
    )
    hearsay = api.ok(
        "POST",
        "/api/Hearsay",
        {
            "label": "Hearsay",
            "account": {"type": "Reported", "contents": [{"type": "Claim", "label": "The well ran dry", "text": "So they say"}]},
        },
    )["id"]
    return SimpleNamespace(ledger=ledger, hearsay=hearsay)


def band_of(page: Page, space: str):
    """The band of a space on an item's page: the box its head is in"""
    return page.locator(f"main div:has(> div > [data-type-info='{space}'])").first


def background_colour(locator) -> str:
    return locator.evaluate("element => getComputedStyle(element).backgroundColor")


def background_image(locator) -> str:
    return locator.evaluate("element => getComputedStyle(element).backgroundImage")


def test_a_band_is_a_flat_tint_whatever_its_space_says(page: Page, ledgers):
    """No pattern over any band: not the one that denies, nor the plain ones; each has a colour"""
    page.goto(f"/Ledger/{ledgers.ledger}")
    hydrated(page)
    for space, text in (("Not", "Max is not Charles"), ("Denied", "Max is Charles, denied")):
        band = band_of(page, space)
        expect(band).to_contain_text(text)
        assert background_image(band) == "none"
        assert background_colour(band) != "rgba(0, 0, 0, 0)"

    page.goto(f"/Hearsay/{ledgers.hearsay}")
    hydrated(page)
    assert background_image(band_of(page, "Reported")) == "none"

    # The tabs round a row of a list: the same
    page.goto("/Claim")
    hydrated(page)
    row = page.locator("main li", has=page.get_by_role("link", name=re.compile("The mill burnt")))
    tab = row.locator("div:has(> span > [data-type-info='Not'])").first
    expect(tab).to_contain_text("Not")
    assert background_image(tab) == "none"
    assert background_colour(tab) != "rgba(0, 0, 0, 0)"
