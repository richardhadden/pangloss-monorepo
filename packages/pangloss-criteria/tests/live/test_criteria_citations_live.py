"""Criteria that name a document through a `Cites` field: an `is` on such a field names the document cited (the
search compares the citation's `target_id`). Evaluated from that anchor (the heads that cite it, by the citations'
index), the result is what root first gives; such a pattern is local and never complete, so the worker evaluates it
among what a write names, and a citation an update takes away is not missed. A citation of a document that is deleted
(or whose head is) never matches, and one of a document not published matches only for a logged-in reader (the
candidate is `seen_by: logged_in`): a write of the cited document, or of its head, evaluates the description again.
A pattern of the document cited, and `$incoming` of it, are followed too (implementation_docs/matches-criteria.md,
"As built", step 7)."""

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
from pangloss_core import storage_of
from pangloss_models import Cites, Document, Entity, SemanticSpace, initialise
from pangloss_testing.conformance.helpers import run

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

    class Archive(Document):
        """(a head with sources as its parts)"""

        sources: list[Source]

    class Activity(Document):
        carried_out_by: list[Person | MatchesCriteria[Person]]

    initialise()
    return Person, Source, HoldsOffice, Activity, Archive


def cite(document) -> dict:
    return {"type": type(document)._owner.__name__, "id": document.id}


class Sources:
    """Three sources, and the documents of who held an office, each citing one in another way"""

    @no_type_check
    async def make(self):
        self.Person, self.Source, self.HoldsOffice, self.Activity, self.Archive = (
            models()
        )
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
async def test_the_document_cited_deleted_is_not_named(clear_database):
    """A citation of a document that was deleted (one that does not protect, so the delete is not refused) does not
    name it, root first and from the anchor; the worker evaluates the description again, and again when it is back"""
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
    assert candidates(await court.Activity.get(activity.id)) == ["Kurz"]

    await court.Source.delete(court.chronicle.id)

    assert await the_same(nested) == ([], ANCHORED)
    await run_pending()
    assert candidates(await court.Activity.get(activity.id)) == []
    assert await out_of_date() == []

    await court.Source.undelete(court.chronicle.id)
    await run_pending()
    assert candidates(await court.Activity.get(activity.id)) == ["Kurz"]
    assert await out_of_date() == []


def seen_by(db_driver) -> list[tuple[str, str]]:
    """The candidates of every description, with who may see each"""
    rows = run(
        db_driver,
        "MATCH (:MatchesCriteria)-[e:target]->(p:Person) WHERE NOT coalesce(e.reverse, false) "
        "RETURN p.label AS label, coalesce(e.seen_by, 'everyone') AS seen_by",
    )
    return sorted((row["label"], row["seen_by"]) for row in rows)


@no_type_check
async def test_the_document_cited_not_published_is_named_for_a_logged_in_reader(
    clear_database, db_driver
):
    court = await sources()
    await court.described(holders_citing("evidence", court.letters))
    await run_pending()
    assert seen_by(db_driver) == [("Waldauf", "everyone")]

    operations = storage_of().operations
    await operations.set_published_in_db(court.Source, court.letters.id, False)
    await run_pending()
    assert seen_by(db_driver) == [("Waldauf", "logged_in")]
    assert await out_of_date() == []

    await operations.set_published_in_db(court.Source, court.letters.id, True)
    await run_pending()
    assert seen_by(db_driver) == [("Waldauf", "everyone")]


@no_type_check
async def test_a_part_cited_is_named_as_its_head_is(clear_database):
    """A source that is a part of an archive: the archive deleted, the citation names nothing, and the worker,
    told of a write of the archive, evaluates the description again"""
    court = await sources()
    archive = await court.Archive.Create(
        label="Archive", sources=[{"type": "Source", "label": "Register"}]
    ).save(detail=True)
    register = archive.sources[0]
    await court.holds(
        "Fugger",
        passages=[{"type": "Passage", "label": "B", "rests_on": [cite(register)]}],
    )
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
                            "where": {"rests_on": {"is": str(register.id)}},
                        }
                    },
                }
            ]
        },
    }
    activity = await court.described(nested)
    await run_pending()
    assert candidates(await court.Activity.get(activity.id)) == ["Fugger"]

    await court.Archive.delete(archive.id)
    assert await the_same(nested) == ([], ANCHORED)
    await run_pending()
    assert candidates(await court.Activity.get(activity.id)) == []
    assert await out_of_date() == []


@no_type_check
async def test_a_pattern_of_the_document_cited_and_its_incoming(clear_database):
    """Of the document cited: its fields (far: evaluated in full on every write of a class it depends on), and what
    cites it (`$incoming` of a document)"""
    court = await sources()
    by_title = {
        "type": "Person",
        "where": {
            "$incoming": [
                {
                    "type": "HoldsOffice",
                    "field": "holder",
                    "where": {
                        "evidence": {
                            "type": "Source",
                            "where": {"title": {"eq": "To Maximilian"}},
                        }
                    },
                }
            ]
        },
    }
    cited_elsewhere = {
        "type": "Person",
        "where": {
            "$incoming": [
                {
                    "type": "HoldsOffice",
                    "field": "holder",
                    "where": {
                        "evidence": {
                            "type": "Source",
                            "where": {
                                "$incoming": {"type": "Passage", "field": "rests_on"}
                            },
                        }
                    },
                }
            ]
        },
    }
    titled = await court.described(by_title)
    elsewhere = await court.described(cited_elsewhere)
    await run_pending()
    assert candidates(await court.Activity.get(titled.id)) == []
    assert candidates(await court.Activity.get(elsewhere.id)) == []
    assert (await the_same(by_title))[1] == ROOT_FIRST

    # (the source cited is given the title; and a passage cites it)
    await court.Source.Update(
        id=court.letters.id, label="Letters", title="To Maximilian"
    ).save(acknowledge_citations=True)
    await court.holds(
        "Lang",
        passages=[{"type": "Passage", "label": "C", "rests_on": [cite(court.letters)]}],
    )
    await run_pending()
    assert candidates(await court.Activity.get(titled.id)) == ["Waldauf"]
    assert candidates(await court.Activity.get(elsewhere.id)) == ["Waldauf"]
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
    assert any(
        "through a citation (or of the head it is part of)" in s
        for s in told.chosen_for
    )
    # (from the letters: the one head that cites them)
    assert told.in_full.startswith(
        f"from the anchor {court.letters.id} (1 hops): 1 heads"
    )


@no_type_check
async def test_a_cited_basis_made_of_a_part_is_found_when_its_head_is_written(
    clear_database,
):
    """A cited basis whose `via` is a part of a head (an app resolved a citation of the part through what it rests on,
    recording the part as chosen): the worker's `cited_parts` gives the part's id when that head is written, so a
    description that names it is chosen, as for a part that a citation names"""
    import uuid

    from pangloss_criteria.worker import cited_parts, database
    from pangloss_models import ModelRegistry, citations, hooks

    importlib.reload(pangloss_criteria.models)
    parts: dict[str, str] = {}

    async def resolver(type_name, id, tx):
        if type_name != "Note" or str(id) not in parts:
            return None
        return hooks.ResolvedCitation(
            targets=(("Source", parts[str(id)]),),
            rule="note",
            key=f"key-{id}",
            label="A note",
            via=("Note", uuid.UUID(str(id))),
        )

    before = citations._basis_enabled
    hooks.resolve_citation.append(resolver)
    citations.enable_cited_basis()
    try:

        class Source(Document):
            pass

        class Note(Document):
            text: str = ""

        class Notebook(Document):
            """(a head whose notes are its parts)"""

            notes: list[Note]

        class Argument(Document):
            evidence: list[Cites[Source]]  # ty: ignore[invalid-type-form]

        initialise()

        source = await Source.Create(label="Letters").save()
        notebook = await Notebook.Create(
            label="Notebook", notes=[{"type": "Note", "label": "On the letters"}]
        ).save(detail=True)
        note = notebook.notes[0]
        parts[str(note.id)] = str(source.id)
        await Argument.Create(
            label="Argued", evidence=[{"type": "Note", "id": note.id}]
        ).save()
        db = database()

        @db.read_transaction
        async def read(tx):
            return await cited_parts(tx, [str(notebook.id)])

        assert await read() == [str(note.id)]
        # (and a head that holds no part a basis is made of gives nothing)
        other = await Notebook.Create(label="Empty", notes=[]).save()

        @db.read_transaction
        async def none(tx):
            return await cited_parts(tx, [str(other.id)])

        assert await none() == []
    finally:
        hooks.resolve_citation.remove(resolver)
        citations._basis_enabled = before
        ModelRegistry._reset()
