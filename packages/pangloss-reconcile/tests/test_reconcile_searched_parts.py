"""Which parts `candidates_of` searches by: those the profile weighs and the score weighs too (`settings.weights`), so
that a part weighed 0 in `RECONCILE_WEIGHTS` is not scanned for nothing. With `nearest` and what it reads patched:
no database"""

import asyncio
from types import SimpleNamespace

import pytest
import pangloss_vectors.fields
import pangloss_vectors.parts
import pangloss_vectors.search
import pangloss_vectors.unknowns
from pangloss_reconcile import candidates
from pangloss_vectors.parts import Unknown

UNKNOWN = Unknown(id="u1", type="Person", label="Jon Smyth")
# (the profile `who`: the name and the graph; `time` is weighed by no profile)
WHO = {"name": 1.0, "graph": 0.25}


@pytest.fixture
def searched(monkeypatch):
    """The parts `nearest` is asked by, for weights given as `settings.weights()` would give them"""
    asked: list[str] = []

    async def nearest(*, vector, **options):
        asked.extend(vector)
        return SimpleNamespace(status="ok", hits=[])

    async def unknown_vectors(plan, unknowns):
        return {
            UNKNOWN.id: {"name": [1.0, 0.0], "graph": [0.0, 1.0], "time": [1.0, 1.0]}
        }

    monkeypatch.setattr(pangloss_vectors.search, "nearest", nearest)
    monkeypatch.setattr(
        pangloss_vectors.unknowns, "unknowns_of", lambda plan: [UNKNOWN]
    )
    monkeypatch.setattr(pangloss_vectors.parts, "unknown_vectors", unknown_vectors)
    monkeypatch.setattr(pangloss_vectors.parts, "profile", lambda name: WHO)
    monkeypatch.setattr(pangloss_vectors.fields, "classes_of", lambda name: [name])
    for name, value in {
        "profile": "who",
        "least_score": 0.15,
        "fetch": 50,
        "most_unknowns": 20,
        "reasons": 0,
    }.items():
        monkeypatch.setattr(candidates, name, lambda value=value: value)

    def with_weights(weighed: dict[str, float]) -> list[str]:
        monkeypatch.setattr(candidates, "weights", lambda: weighed)
        asked.clear()
        found = asyncio.run(candidates.candidates_of(object(), see_unpublished=False))
        assert [each.unknown for each in found] == [UNKNOWN]
        return sorted(asked)

    return with_weights


def test_each_part_the_profile_and_the_score_weigh_is_searched_by(searched):
    assert searched({"name": 1.0, "graph": 0.25}) == ["graph", "name"]


def test_a_part_the_score_weighs_0_is_not_searched_by(searched):
    """(`RECONCILE_WEIGHTS = {"graph": 0}`: `settings.weights()` leaves the graph out)"""
    assert searched({"name": 1.0}) == ["name"]


def test_a_part_the_profile_does_not_weigh_is_not_searched_by_whatever_the_score_weighs(
    searched,
):
    """(what `settings.check_weights_searched` warns of at `initialise()`)"""
    assert searched({"name": 1.0, "graph": 0.25, "time": 0.5}) == ["graph", "name"]
