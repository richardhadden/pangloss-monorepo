"""The worker that keeps what other nodes say of an entity (`pangloss_cypher.search_text_worker`,
implementation_docs/search-text.md, "As built: step 3"): `search_arriving`, the distinct folded words said of the
entity by documents not deleted, and `search_public`, those of published documents alone, only where it differs.
Left pending by a write of a head that can hold a node that says text, and by a merge of the entities; worked out
from the entity back through wrappers; the rebuild, the status and the digest. The worker is run by `run_pending`,
at once (no waiting)."""

from typing import Annotated, no_type_check

import pytest
from pangloss_core import storage_of
from pangloss_cypher import search_text, search_text_worker
from pangloss_cypher.search_text_worker import Worker, rebuild, run_pending, status
from pangloss_models import (
    Computed,
    Conjunction,
    Document,
    Entity,
    ModelRegistry,
    ReifiedRelation,
    Searchable,
    SemanticSpace,
    initialise,
)
from pangloss_models import search_text as declared
from pangloss_testing.kept_models import kept

from .helpers import run

pytestmark = pytest.mark.asyncio(loop_scope="session")


class Names(dict):
    __getattr__ = dict.__getitem__


@no_type_check
def declare(more_markers: bool = False) -> Names:
    class Person(Entity):
        aliases: Annotated[list[str], Searchable()] = []

    # (no text of its own, and nothing says text of it)
    class Place(Entity):
        pass

    class InRole[T](ReifiedRelation[T]):
        role: str | None = None

    class Either[T](Conjunction):
        options: list[T]

    # (a generic wrapper that says text of what it holds: the library's `IdentificationFromText`)
    class FromText[T](ReifiedRelation[T]):
        text: Annotated[str, Searchable(of="target")]

    # (a wrapper whose target the server computes, as `MatchesCriteria`'s: what was found, not what is said)
    class Guess[T](ReifiedRelation[T]):
        target: Annotated[list[T], Computed()] = []

    class Negative[T](SemanticSpace[T]):
        pass

    class Naming(Document):
        named: Person | Guess[Person]
        first_name: Annotated[str | None, Searchable(of="named")] = None
        family_name: Annotated[str | None, Searchable(of="named")] = None

    class Appointment(Document):
        appointee: InRole[Person]
        called: Annotated[str | None, Searchable(of="appointee")] = None
        if more_markers:
            office: Annotated[str | None, Searchable()] = None

    # (holds namings a level further down)
    class Report(Document):
        namings: list[Naming | Negative[Naming]]

    class Factoid(Document):
        statements: list[Naming | Appointment | Report | Negative[Naming]]
        identified: list[FromText[Person]] = []
        candidates: list[FromText[Either[Person]]] = []
        at: Place | None = None

    initialise()
    return Names(locals())


def ref(item) -> dict:
    return {"type": type(item)._owner.__name__, "id": item.id}


def naming(person, first=None, family=None, **more) -> dict:
    return {
        "type": "Naming",
        "label": "Named",
        "named": ref(person),
        "first_name": first,
        "family_name": family,
        **more,
    }


async def factoid(m, *statements, **more):
    return await m.Factoid.Create(
        label="A factoid",
        statements=list(statements),
        **{"identified": [], "candidates": [], **more},
    ).save()


def text_of(db_driver, entity) -> tuple[str | None, str | None]:
    """`search_arriving` and `search_public` of an entity, as stored"""
    (row,) = run(
        db_driver,
        "MATCH (n {id: $id}) RETURN n.search_arriving AS arriving, n.search_public AS public",
        id=str(entity.id),
    )
    return row["arriving"], row["public"]


def arriving(db_driver, entity) -> str | None:
    return text_of(db_driver, entity)[0]


def marks(db_driver) -> list[str]:
    return sorted(
        row["head"]
        for row in run(
            db_driver,
            "MATCH (p:PGPending {kind: $kind}) RETURN p.head_id AS head",
            kind=search_text.KIND,
        )
    )


async def done() -> int:
    """Run the worker until nothing is pending"""
    worked = await run_pending()
    assert worked is not None, "another worker held the lease"
    return worked


# --- what arrives -----------------------------------------------------------------------------------------------------


@pytest.mark.kept_models
@no_type_check
async def test_a_namings_words_arrive_at_the_person_folded_distinct_and_sorted(
    db_driver, clear_database
):
    m = kept(declare)
    karl = await m.Person.Create(label="Charlemagne").save()
    other = await m.Person.Create(label="Pippin").save()
    made = await factoid(
        m,
        naming(karl, "Karl", "der Große"),
        naming(karl, "Karl", "Magnus"),
    )
    # (left for the worker in the write's transaction; nothing written yet)
    assert marks(db_driver) == [str(made.id)]
    assert text_of(db_driver, karl) == (None, None)

    assert await done() == 1
    assert text_of(db_driver, karl) == ("der grosse karl magnus", None)
    # (one nobody names has none, and nothing is left pending)
    assert text_of(db_driver, other) == (None, None)
    assert marks(db_driver) == []


@pytest.mark.kept_models
@no_type_check
async def test_two_documents_naming_one_person_give_the_words_of_both(
    db_driver, clear_database
):
    m = kept(declare)
    karl = await m.Person.Create(label="Charlemagne").save()
    await factoid(m, naming(karl, "Karl"))
    await factoid(m, naming(karl, "Carolus", "Karl"))
    await done()
    assert arriving(db_driver, karl) == "carolus karl"


@pytest.mark.kept_models
@no_type_check
async def test_an_update_replaces_the_words_and_naming_another_moves_them(
    db_driver, clear_database
):
    m = kept(declare)
    karl = await m.Person.Create(label="Charlemagne").save()
    pippin = await m.Person.Create(label="Pippin").save()
    made = await factoid(m, naming(karl, "Karl"))
    await done()
    read = await m.Factoid.get(made.id)

    await m.Factoid.Update(
        id=made.id,
        label="A factoid",
        statements=[naming(karl, "Carolus")],
        identified=[],
        candidates=[],
    ).save(expected_version=read.meta.version)
    await done()
    assert arriving(db_driver, karl) == "carolus"

    # (the first is no longer named: the mark kept what the update took away)
    await m.Factoid.Update(
        id=made.id,
        label="A factoid",
        statements=[naming(pippin, "Pippinus")],
        identified=[],
        candidates=[],
    ).save()
    await done()
    assert text_of(db_driver, karl) == (None, None)
    assert arriving(db_driver, pippin) == "pippinus"


@pytest.mark.kept_models
@no_type_check
async def test_a_delete_takes_the_words_away_and_an_undelete_gives_them_back(
    db_driver, clear_database
):
    m = kept(declare)
    karl = await m.Person.Create(label="Charlemagne").save()
    kept_doc = await factoid(m, naming(karl, "Karl"))
    gone = await factoid(m, naming(karl, "Carolus"))
    await done()
    assert arriving(db_driver, karl) == "carolus karl"

    await m.Factoid.delete(gone.id)
    await done()
    assert arriving(db_driver, karl) == "karl"
    await m.Factoid.undelete(gone.id)
    await done()
    assert arriving(db_driver, karl) == "carolus karl"
    assert kept_doc.id  # (the other was never touched)


@pytest.mark.kept_models
@no_type_check
async def test_through_nesting_a_reified_relation_a_space_and_a_generic_wrapper(
    db_driver, clear_database
):
    m = kept(declare)
    karl = await m.Person.Create(label="Charlemagne").save()
    pippin = await m.Person.Create(label="Pippin").save()
    carloman = await m.Person.Create(label="Carloman").save()
    await factoid(
        m,
        # (two levels down: a report, then a naming in a denied space)
        {
            "type": "Report",
            "label": "A report",
            "namings": [
                {
                    "type": "Negative",
                    "contents": [naming(karl, "Karolus")],
                },
            ],
        },
        # (through a reified relation)
        {
            "type": "Appointment",
            "label": "Appointed",
            "appointee": {"type": "InRole", "role": "rex", "target": [ref(karl)]},
            "called": "Rex Francorum",
        },
        # (in a denied space, at the top)
        {"type": "Negative", "contents": [naming(pippin, "Pippinus")]},
        identified=[{"type": "FromText", "text": "Karl", "target": [ref(karl)]}],
        # (each of the candidates)
        candidates=[
            {
                "type": "FromText",
                "text": "Karlmann",
                "target": [{"type": "Either", "options": [ref(pippin), ref(carloman)]}],
            }
        ],
    )
    await done()
    assert arriving(db_driver, karl) == "francorum karl karolus rex"
    assert arriving(db_driver, pippin) == "karlmann pippinus"
    assert arriving(db_driver, carloman) == "karlmann"


@pytest.mark.kept_models
@no_type_check
async def test_a_computed_edge_says_nothing_of_what_it_leads_to(
    db_driver, clear_database
):
    m = kept(declare)
    karl = await m.Person.Create(label="Charlemagne").save()
    made = await factoid(
        m, naming(karl, "Karl"), {**naming(karl, "Carolus"), "named": {"type": "Guess"}}
    )
    guess = run(
        db_driver,
        "MATCH (g {head_node_id: $id}) WHERE g.type = 'Guess' RETURN g.id AS id",
        id=str(made.id),
    )[0]["id"]
    assert await storage_of().operations.set_computed(guess, {"target": [karl.id]})
    await done()
    # (the guess leads to him, and its naming says nothing of him: not what the document says)
    assert arriving(db_driver, karl) == "karl"


@pytest.mark.kept_models
@no_type_check
async def test_an_update_of_the_entity_keeps_what_arrived_and_the_worker_makes_no_version(
    db_driver, clear_database
):
    m = kept(declare)
    karl = await m.Person.Create(label="Charlemagne").save()
    await factoid(m, naming(karl, "Karl"))
    before = await m.Person.get(karl.id)
    await done()

    after = await m.Person.get(karl.id)
    # (no version, no record of an update, nothing changed in what is read)
    assert after.meta.version == before.meta.version == 1
    assert after.meta.updated_when == before.meta.updated_when
    assert run(
        db_driver,
        "MATCH (n {id: $id})<-[:is_update_of]-(u) RETURN count(u) AS n",
        id=str(karl.id),
    ) == [{"n": 0}]

    await m.Person.Update(id=karl.id, label="Charlemagne", aliases=["Carolus"]).save()
    assert arriving(db_driver, karl) == "karl"
    # (a write of a person leaves nothing for this worker)
    assert marks(db_driver) == []


# --- what is published ------------------------------------------------------------------------------------------------


@pytest.mark.kept_models
@no_type_check
async def test_the_words_of_an_unpublished_document_are_not_public(
    db_driver, clear_database
):
    m = kept(declare)
    operations = storage_of().operations
    karl = await m.Person.Create(label="Charlemagne").save()
    await factoid(m, naming(karl, "Karl"))
    hidden = await factoid(m, naming(karl, "Carolus"))
    assert await operations.set_published_in_db(m.Factoid, hidden.id, False)
    await done()
    assert text_of(db_driver, karl) == ("carolus karl", "karl")

    # (published: the two are the same, and only one is kept)
    assert await operations.set_published_in_db(m.Factoid, hidden.id, True)
    await done()
    assert text_of(db_driver, karl) == ("carolus karl", None)


@pytest.mark.kept_models
@no_type_check
async def test_only_unpublished_words_give_an_empty_public_text_and_a_deleted_one_none(
    db_driver, clear_database
):
    m = kept(declare)
    operations = storage_of().operations
    karl = await m.Person.Create(label="Charlemagne").save()
    hidden = await factoid(m, naming(karl, "Carolus"))
    assert await operations.set_published_in_db(m.Factoid, hidden.id, False)
    await done()
    assert text_of(db_driver, karl) == ("carolus", "")

    # (deleted and unpublished: for no one)
    await m.Factoid.delete(hidden.id)
    await done()
    assert text_of(db_driver, karl) == (None, None)


# --- merges -----------------------------------------------------------------------------------------------------------


@pytest.mark.kept_models
@no_type_check
async def test_a_merge_gives_the_survivor_both_and_the_absorbed_none_and_an_undo_puts_them_back(
    db_driver, clear_database
):
    m = kept(declare)
    karl = await m.Person.Create(label="Charlemagne").save()
    carolus = await m.Person.Create(label="Carolus Magnus").save()
    await factoid(m, naming(karl, "Karl"))
    await factoid(m, naming(carolus, "Carolus"))
    await done()

    result = await m.Person.merge(absorb=carolus.id, into=karl.id)
    # (the entities themselves are marked, in the merge's transaction)
    assert {str(karl.id), str(carolus.id)} <= set(marks(db_driver))
    await done()
    assert arriving(db_driver, karl) == "carolus karl"
    assert text_of(db_driver, carolus) == (None, None)

    await m.Person.unmerge(result.merge.id)
    await done()
    assert arriving(db_driver, karl) == "karl"
    assert arriving(db_driver, carolus) == "carolus"


# --- the worker -------------------------------------------------------------------------------------------------------


@pytest.mark.kept_models
@no_type_check
async def test_a_second_worker_does_nothing_while_the_first_holds_the_lease(
    db_driver, clear_database
):
    m = kept(declare)
    karl = await m.Person.Create(label="Charlemagne").save()
    made = await factoid(m, naming(karl, "Karl"))
    first, second = Worker(), Worker()
    assert await first.take_lease()
    try:
        assert await second.run_once() is None
        assert marks(db_driver) == [str(made.id)]
        assert (await status()).worker is True
    finally:
        await first.give_up_lease()
    assert await second.run_once() == 1
    assert arriving(db_driver, karl) == "karl"
    assert (await status()).worker is False


@pytest.mark.kept_models
@no_type_check
async def test_a_failure_gives_the_claims_back(db_driver, clear_database, monkeypatch):
    m = kept(declare)
    karl = await m.Person.Create(label="Charlemagne").save()
    made = await factoid(m, naming(karl, "Karl"))

    async def failing(tx, ids):
        raise RuntimeError("no")

    monkeypatch.setattr(search_text_worker, "recompute", failing)
    with pytest.raises(RuntimeError):
        await run_pending()
    rows = run(
        db_driver,
        "MATCH (p:PGPending {kind: $kind}) RETURN p.head_id AS head, p.claim AS claim",
        kind=search_text.KIND,
    )
    assert rows == [{"head": str(made.id), "claim": None}]
    monkeypatch.undo()
    await done()
    assert arriving(db_driver, karl) == "karl"


# --- rebuild and status -----------------------------------------------------------------------------------------------


@pytest.mark.kept_models
@no_type_check
async def test_a_rebuild_writes_all_three_again_and_takes_away_what_is_stale(
    db_driver, clear_database
):
    m = kept(declare)
    karl = await m.Person.Create(label="Charlemagne", aliases=["Karl der Große"]).save()
    aachen = await m.Place.Create(label="Aachen").save()
    hidden = await factoid(m, naming(karl, "Carolus"), at=ref(aachen))
    await factoid(m, naming(karl, "Karl"))
    assert await storage_of().operations.set_published_in_db(
        m.Factoid, hidden.id, False
    )
    # (taken away, wrong, and on a class that has no such text; and the work left pending is forgotten)
    run(
        db_driver,
        "MATCH (n {id: $id}) REMOVE n.search_folded SET n.search_arriving = 'wrong'",
        id=str(karl.id),
    )
    run(
        db_driver,
        "MATCH (n {id: $id}) SET n.search_folded = 'stale', n.search_arriving = 'stale', "
        "n.search_public = 'stale'",
        id=str(aachen.id),
    )
    run(db_driver, "MATCH (p:PGPending) DETACH DELETE p")

    told: list[tuple[str, int, int]] = []
    done_ = await rebuild(lambda stage, n, of: told.append((stage, n, of)))
    row = run(
        db_driver,
        "MATCH (n {id: $id}) RETURN n.search_folded AS folded, n.search_arriving AS arriving, "
        "n.search_public AS public",
        id=str(karl.id),
    )[0]
    assert row == {
        "folded": "karl der grosse",
        "arriving": "carolus karl",
        "public": "karl",
    }
    stale = run(
        db_driver, "MATCH (n {id: $id}) RETURN properties(n) AS p", id=str(aachen.id)
    )
    assert not set(stale[0]["p"]) & set(search_text.STORED)
    assert done_.digest == declared.digest()
    assert told and told[-1][0] == "stale"

    found = await status()
    assert found.rebuild_due is False and found.stored_digest == declared.digest()
    assert found.rebuilt_at is not None

    # (again: nothing to write)
    again = await rebuild()
    assert again.folded == 0 and again.arriving == 0


@pytest.mark.kept_models
@no_type_check
async def test_after_a_bulk_load_the_rebuild_runs_and_leaves_no_rebuild_due(
    db_driver, clear_database
):
    m = kept(declare)
    karl = await m.Person.Create(label="Charlemagne", aliases=["Karl"]).save()
    await factoid(m, naming(karl, "Carolus"))
    # (as a bulk load leaves it: the words written with the nodes, nothing pending, no digest)
    run(
        db_driver,
        "MATCH (n {id: $id}) REMOVE n.search_arriving, n.search_public",
        id=str(karl.id),
    )
    run(db_driver, "MATCH (p:PGPending) DETACH DELETE p")
    run(db_driver, "MATCH (s:PGSearchText) DETACH DELETE s")

    done_ = await storage_of().operations.search_text_after_bulk_load()
    assert done_ is not None and done_.entities >= 1
    assert arriving(db_driver, karl) == "carolus"
    found = await status(store_if_fresh=False)
    assert found.rebuild_due is False and found.stored_digest == declared.digest()


@no_type_check
async def test_after_a_bulk_load_of_models_with_no_search_text_nothing_is_done(
    db_driver, clear_database
):
    class Person(Entity):
        pass

    initialise()
    await Person.Create(label="Charlemagne").save()
    assert storage_of().operations.search_text_declared() is False
    assert await storage_of().operations.search_text_after_bulk_load() is None
    assert run(db_driver, "MATCH (s:PGSearchText) RETURN count(s) AS n") == [{"n": 0}]


@no_type_check
async def test_a_changed_marker_makes_a_rebuild_due(db_driver, clear_database):
    m = declare()
    await m.Person.Create(label="Charlemagne").save()
    await rebuild()
    assert (await status()).rebuild_due is False

    ModelRegistry._reset()
    m = declare(more_markers=True)
    found = await status()
    assert found.rebuild_due is True
    assert found.stored_digest != found.digest
    await rebuild()
    assert (await status()).rebuild_due is False


@no_type_check
async def test_a_new_database_counts_as_rebuilt(db_driver, clear_database):
    declare()
    assert run(db_driver, "MATCH (s:PGSearchText) RETURN count(s) AS n") == [{"n": 0}]
    found = await status()
    assert found.rebuild_due is False
    # (stored at once, so that a later change of the declarations is seen)
    assert run(
        db_driver, "MATCH (s:PGSearchText {key: 'state'}) RETURN s.digest AS digest"
    ) == [{"digest": declared.digest()}]


@no_type_check
async def test_data_that_was_never_rebuilt_is_due(db_driver, clear_database):
    m = declare()
    await m.Person.Create(label="Charlemagne").save()
    found = await status(store_if_fresh=False)
    assert found.rebuild_due is True and found.stored_digest is None


@no_type_check
async def test_a_migration_that_changes_data_marks_the_search_text_stale_until_a_rebuild(
    db_driver, clear_database
):
    """(`pangloss migrate` tells the storage, `search_text_after_migrate`: one that moved a marked field's values left
    `search_folded` as it was, and which did is not told apart)"""
    m = declare()
    await m.Person.Create(label="Charlemagne", aliases=["Karolus"]).save()
    await rebuild()
    after_migrate = storage_of().operations.search_text_after_migrate

    # (only indexes and constraints: nothing to say)
    await after_migrate(False)
    assert (await status()).rebuild_due is False

    await after_migrate(True)
    found = await status(store_if_fresh=False)
    assert found.rebuild_due is True
    assert found.reason == search_text_worker.MIGRATED
    assert found.stored_digest == declared.digest()
    assert run(
        db_driver, "MATCH (s:PGSearchText {key: 'state'}) RETURN s.stale AS stale"
    ) == [{"stale": True}]

    await rebuild()
    found = await status()
    assert (found.rebuild_due, found.reason) == (False, None)
    assert run(
        db_driver, "MATCH (s:PGSearchText {key: 'state'}) RETURN s.stale AS stale"
    ) == [{"stale": None}]


@no_type_check
async def test_a_migration_of_a_project_with_no_search_text_leaves_nothing(
    db_driver, clear_database
):
    class Person(Entity):
        aliases: list[str] = []

    initialise()
    await Person.Create(label="Charlemagne", aliases=["Karolus"]).save()
    await storage_of().operations.search_text_after_migrate(True)
    assert run(db_driver, "MATCH (s:PGSearchText) RETURN count(s) AS n") == [{"n": 0}]
    assert (await status()).rebuild_due is False


@no_type_check
async def test_a_first_migrate_stores_the_state_so_markers_all_taken_away_are_a_rebuild_due(
    db_driver, clear_database
):
    """(the digest's old gap: markers all taken away before any digest was stored, their properties left behind)"""
    m = declare()
    # (the first migrate of a new project: nothing to rebuild, the state stored)
    await storage_of().operations.search_text_after_migrate(True)
    assert run(
        db_driver, "MATCH (s:PGSearchText {key: 'state'}) RETURN s.digest AS digest"
    ) == [{"digest": declared.digest()}]
    karl = await m.Person.Create(label="Charlemagne", aliases=["Karolus"]).save()
    assert (await status(store_if_fresh=False)).rebuild_due is False

    # (every marker taken away: the digest of none is not the one stored)
    ModelRegistry._reset()

    class Person(Entity):
        aliases: list[str] = []

    initialise()
    assert storage_of().operations.search_text_declared() is False
    found = await status(store_if_fresh=False)
    assert found.rebuild_due is True
    assert found.reason == search_text_worker.CHANGED

    await rebuild()
    assert run(
        db_driver, "MATCH (n {id: $id}) RETURN n.search_folded AS f", id=str(karl.id)
    ) == [{"f": None}]
    assert (await status()).rebuild_due is False


@no_type_check
async def test_status_counts_what_waits(db_driver, clear_database):
    m = declare()
    karl = await m.Person.Create(label="Charlemagne").save()
    await factoid(m, naming(karl, "Karl"))
    await factoid(m, naming(karl, "Carolus"))
    found = await status()
    assert (found.pending, found.claimed, found.worker) == (2, 0, False)
    assert found.oldest is not None
    await done()
    assert (await status()).pending == 0


# --- a project with no text said of anything --------------------------------------------------------------------------


@no_type_check
async def test_without_text_said_of_entities_a_write_leaves_nothing(
    db_driver, clear_database
):
    class Person(Entity):
        aliases: Annotated[list[str], Searchable()] = []

    class Naming(Document):
        named: Person
        first_name: str | None = None

    initialise()
    karl = await Person.Create(label="Charlemagne").save()
    made = await Naming.Create(
        label="Named", named={"type": "Person", "id": karl.id}, first_name="Karl"
    ).save()
    await Naming.Update(
        id=made.id, label="Named", named={"type": "Person", "id": karl.id}
    ).save()
    assert marks(db_driver) == []
    assert search_text_worker.models_say_text() is False
    # (nothing for a worker to do)
    assert await run_pending() == 0
