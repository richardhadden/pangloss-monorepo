"""What the preview's answer says beside what the criteria find (`reading.preview`): the cap `tooBroad` is of
(`maxCandidates`), and what the worker would make of the criteria (`reach`, `anchored`, from `analysis.of`), so that
the form can warn of a `far` description with no anchor (implementation_docs/matches-criteria.md, step 8 "As
built"). No database: the evaluation is replaced; the live answer is `tests/live/test_criteria_routes_live.py`."""

import asyncio
import importlib
from types import SimpleNamespace
from typing import Annotated, no_type_check

import pangloss_core.settings as core_settings
import pangloss_criteria.models
import pytest
from pangloss_criteria import CriteriaMeta, NoCriteria, reading
from pangloss_models import Document, Entity, initialise

X = "01a1c564-7def-70f0-bd21-410a35c82ab1"


@no_type_check
def models():
    # (the registry was reset, and a module is only run once: its class is declared again)
    importlib.reload(pangloss_criteria.models)

    class Person(Entity):
        _criteria_meta = CriteriaMeta(allowed=True)

    class HoldsOffice(Document):
        holder: Annotated[Person, NoCriteria()]
        employer: Annotated[Person, NoCriteria()]

    initialise()


def holder(where: dict) -> dict:
    return {
        "type": "Person",
        "where": {
            "$incoming": [{"type": "HoldsOffice", "field": "holder", "where": where}]
        },
    }


@pytest.fixture
def found(monkeypatch):
    """The evaluation replaced: seven found, the first five given"""
    asked = {}

    async def evaluate(pattern, without=(), limit=None):
        asked["limit"] = limit
        return SimpleNamespace(
            count=7,
            candidates=[
                {"type": "Person", "id": f"{X[:-1]}{n}", "label": f"P{n}"}
                for n in range(limit)
            ],
        )

    monkeypatch.setattr(reading, "evaluate", evaluate)
    return asked


@no_type_check
def test_the_answer_says_the_cap_and_whether_the_criteria_are_far_and_anchored(
    found, monkeypatch
):
    models()
    anchored_local = asyncio.run(reading.preview(holder({"employer": {"is": X}})))
    assert found["limit"] == reading.PREVIEWED
    assert anchored_local.count == 7 and len(anchored_local.candidates) == 5
    assert anchored_local.max_candidates == 50 and anchored_local.too_broad is False
    assert (anchored_local.reach, anchored_local.anchored) == ("local", True)

    # (a condition on a second entity: far; with nothing named, no anchor: the case the form warns of)
    far = asyncio.run(
        reading.preview(
            holder({"employer": {"type": "Person", "where": {"label": {"eq": "Max"}}}})
        )
    )
    assert (far.reach, far.anchored) == ("far", False)
    # (an `is` beyond the second entity: far, and anchored two heads away)
    beyond = holder(
        {
            "employer": {
                "type": "Person",
                "where": {
                    "$incoming": [
                        {
                            "type": "HoldsOffice",
                            "field": "holder",
                            "where": {"employer": {"is": X}},
                        }
                    ]
                },
            }
        }
    )
    far_anchored = asyncio.run(reading.preview(beyond))
    assert (far_anchored.reach, far_anchored.anchored) == ("far", True)

    # (the cap is the setting's, and `tooBroad` is of it)
    monkeypatch.setitem(core_settings.SETTINGS.__dict__, "CRITERIA_MAX_CANDIDATES", 6)
    lowered = asyncio.run(reading.preview(holder({"employer": {"is": X}})))
    assert lowered.max_candidates == 6 and lowered.too_broad is True

    # (in JSON, camelCase, as every answer of the routes)
    assert set(lowered.model_dump(by_alias=True)) == {
        "count",
        "candidates",
        "tooBroad",
        "maxCandidates",
        "reach",
        "anchored",
    }
