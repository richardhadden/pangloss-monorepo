"""Criteria that name a document through a `Cites` field: an `is` on such a field names the document cited (the
search compares the citation's `target_id`). Evaluated from that anchor (the heads that cite it, by the citations'
index), the result is what root first gives; such a pattern is local and never complete, so the worker evaluates it
among what a write names, and a citation an update takes away is not missed; a write of the cited document changes
nothing (implementation_docs/matches-criteria.md, "As built", step 7)."""

import importlib
from typing import no_type_check

import pangloss_criteria.models
import pytest
from criteria_court_support import candidates, description_of
from pangloss_criteria import run_pending
from pangloss_criteria.analysis import LOCAL
from pangloss_criteria.evaluate import Counts, Job, evaluate, evaluate_many
from pangloss_criteria.maintenance import explain
from pangloss_criteria.pattern import SearchPattern
from pangloss_criteria.worker import out_of_date, worker
from pangloss_models import Cites, Document, Entity, SemanticSpace, initialise

pytestmark = pytest.mark.asyncio(loop_scope="session")

ANCHORED, ROOT_FIRST, SEEDED = (0, 1, 0), (0, 0, 1), (1, 0, 0)


def models():
    # (the registry was reset, and a module is only run once: its class is declared again)
    importlib.reload(pangloss_criteria.models)
    MatchesCriteria = pangloss_criteria.models.MatchesCriteria

    class Person(Entity):
        pass

    class Source(Document):
        title: str | None = None

    class Doubted[T](SemanticSpace[T]):
        pass

    class RestsOn[Target](Cites[Target]):
        protect = False

    class Passage(Document):
        rests_on: list[RestsOn[Source]]  # ty: ignore[invalid-type-form]

    class HoldsOffice(Document):
        holder: list[Person]
        evidence: list[Cites[Source]]  # ty: ignore[invalid-type-form]
        doubted: list[Doubted[Cites[Source]]]  # ty: ignore[invalid-type-form]
        passages: list[Passage]

    class Activity(Document):
        carried_out_by: list[Person | MatchesCriteria[Person]]

    initialise()
    return Person, Source, HoldsOffice, Activity


def cite(document) -> dict:
    return {"type": type(document)._owner.__name__, "id": document.id}


class Sources:
    """Three sources, and the documents of who held an office, each citing one in another way"""

    @no_type_check
    async def make(self):
        self.Person, self.Source, self.HoldsOffice, self.Activity = models()
        self.people = {}
        self.letters = await self.Source.Create(label="Letters").save()
        self.annals = await self.Source.Create(label="Annals").save()
        self.chronicle = await self.Source.Create(label="Chronicle").save()
        # (a protected citation; one in a semantic space, a wrapper; one that does not protect, in a nested document)
        self.waldauf = await self.holds("Waldauf", evidence=[cite(self.letters)])
        self.lang = await self.holds(
            "Lang", doubted=[{"type": "Doubted", "contents": [cite(self.annals)]}]
        )
        self.kurz = await self.holds(
            "Kurz",
            passages=[
                {"type": "Passage", "label": "A", "rests_on": [cite(self.chronicle)]}
            ],
        )
        return self

    async def person(self, label):
        if label not in self.people:
            self.people[label] = await self.Person.Create(label=label).save()
        return self.people[label]

    async def holds(self, holder, **more):
        person = await self.person(holder)
        return await self.HoldsOffice.Create(
            label=f"{holder} holds an office",
            holder=[{"type": "Person", "id": person.id}],
            **{"evidence": [], "doubted": [], "passages": [], **more},
        ).save()

    async def described(self, criteria):
        return await self.Activity.Create(
            label="A letter carried",
            carried_out_by=[
                {"type": "MatchesCriteria", "wording": "N. N.", "criteria": criteria}
            ],
        ).save()


async def sources() -> Sources:
    return await Sources().make()


def holders_citing(field: str, document) -> dict:
    return {
        "type": "Person",
        "where": {
            "$incoming": [
                {
                    "type": "HoldsOffice",
                    "field": "holder",
                    "where": {field: {"is": str(document.id)}},
                }
            ]
        },
    }


async def the_same(criteria: dict) -> tuple:
    """`evaluate_many` of one job in full, which must be what `evaluate` (root first) gives: the labels it found, and
    how it went"""
    pattern = SearchPattern(criteria)
    counts = Counts()
    many = await evaluate_many([Job("one", pattern, set())], counts=counts)
    assert many["one"] == await evaluate(pattern)
    found = [c["label"] for c in many["one"].candidates]
    return found, (counts.seeded, counts.anchored, counts.root_first)


# --- evaluated from the cited document --------------------------------------------------------------------------------


@no_type_check
async def test_a_protected_citation_is_found_from_the_document_cited(clear_database):
    court = await sources()

    assert await the_same(holders_citing("evidence", court.letters)) == (
        ["Waldauf"],
        ANCHORED,
    )
    # (another source, cited elsewhere in other fields: not by this one)
    assert await the_same(holders_citing("evidence", court.annals)) == ([], ANCHORED)


@no_type_check
async def test_a_citation_in_a_wrapper_is_found_from_the_document_cited(
    clear_database,
):
    court = await sources()

    assert await the_same(holders_citing("doubted", court.annals)) == (
        ["Lang"],
        ANCHORED,
    )


@no_type_check
async def test_a_nested_citation_that_does_not_protect_is_found_from_the_document_cited(
    clear_database,
):
    court = await sources()
    nested = {
        "type": "Person",
        "where": {
            "$incoming": [
                {
                    "type": "HoldsOffice",
                    "field": "holder",
                    "where": {
                        "passages": {
                            "type": "Passage",
                            "where": {"rests_on": {"is": str(court.chronicle.id)}},
                        }
                    },
                }
            ]
        },
    }

    assert await the_same(nested) == (["Kurz"], ANCHORED)


@no_type_check
async def test_the_document_cited_deleted_is_still_named(clear_database):
    """What is cited is not read: a citation of a document that was deleted (one that does not protect, so the delete
    is not refused) still names it, root first and from the anchor"""
    court = await sources()
    nested = {
        "type": "Person",
        "where": {
            "$incoming": [
                {
                    "type": "HoldsOffice",
                    "field": "holder",
                    "where": {
                        "passages": {
                            "type": "Passage",
                            "where": {"rests_on": {"is": str(court.chronicle.id)}},
                        }
                    },
                }
            ]
        },
    }
    activity = await court.described(nested)
    await run_pending()

    await court.Source.delete(court.chronicle.id)

    assert await the_same(nested) == (["Kurz"], ANCHORED)
    await run_pending()
    assert candidates(await court.Activity.get(activity.id)) == ["Kurz"]
    assert await out_of_date() == []


# --- the worker ---------------------------------------------------------------------------------------------------------


HOW = ("chosen", "skipped", "seeded", "anchored", "root_first")


async def done() -> dict[str, int]:
    """Run the worker; what it did. When it is done, every description is what a full evaluation gives"""
    before = {key: getattr(worker.stats, key) for key in HOW}
    await run_pending()
    assert await out_of_date() == []
    return {key: getattr(worker.stats, key) - before[key] for key in HOW}


@no_type_check
async def test_the_worker_follows_a_citation_written_and_taken_away(clear_database):
    court = await sources()
    activity = await court.described(holders_citing("evidence", court.letters))
    await run_pending()

    async def found():
        read = await court.Activity.get(activity.id)
        assert read.meta.version == 1
        return candidates(read)

    assert await found() == ["Waldauf"]

    # (a new document that cites the letters: evaluated among what the write names)
    serntein = await court.holds("Serntein", evidence=[cite(court.letters)])
    assert await done() == {
        "chosen": 1,
        "skipped": 0,
        "seeded": 1,
        "anchored": 0,
        "root_first": 0,
    }
    assert await found() == ["Serntein", "Waldauf"]

    # (an update that takes the citation away: it names the letters neither now nor, on its mark, before)
    await court.HoldsOffice.Update(
        id=serntein.id,
        label=serntein.label,
        holder=[{"type": "Person", "id": court.people["Serntein"].id}],
        evidence=[],
        doubted=[],
        passages=[],
    ).save()
    assert (await done())["seeded"] == 1
    assert await found() == ["Waldauf"]

    # (the document cited changed: what the citation names is the same)
    await court.Source.Update(
        id=court.letters.id, label="Letters", title="Letters to Maximilian"
    ).save(acknowledge_citations=True)
    await done()
    assert await found() == ["Waldauf"]

    # (the citing document deleted)
    await court.HoldsOffice.delete(court.waldauf.id)
    await done()
    assert await found() == []


@no_type_check
async def test_explain_a_description_with_a_cited_anchor(clear_database):
    court = await sources()
    activity = await court.described(holders_citing("evidence", court.letters))
    await run_pending()

    told = await explain(description_of(await court.Activity.get(activity.id)).id)

    assert (told.reach, told.complete) == (LOCAL, False)
    assert told.anchors == [{"ids": [str(court.letters.id)], "hops": 1, "merged": {}}]
    assert told.stored["anchors"] == []
    assert any("not complete: an anchor is a document" in s for s in told.chosen_for)
    assert any("through a citation changes nothing" in s for s in told.chosen_for)
    # (from the letters: the one head that cites them)
    assert told.in_full.startswith(
        f"from the anchor {court.letters.id} (1 hops): 1 heads"
    )
