"""Rebuild and status on the backend under test (implementation_docs/similarity-build-plan.md, step 2.5): a rebuild
writes a new generation of each part and of the profiles that weigh it, switches to them and drops the old ones,
under a lease that refuses a second; status says when a rebuild is due, and why; the states' counts follow the
changes made in place. (The commands are in `test_vectors_commands_live.py`)"""

import asyncio
from typing import no_type_check

import pangloss_core.settings as core_settings
import pytest
from pangloss_admin.kinds import job_kinds
from pangloss_admin.runner import run_job
from pangloss_admin.store import JobStore
from pangloss_testing.backends import under_test
from pangloss_testing.live import run
from pangloss_vectors import VectorRow, VectorsRebuildBusy, nearest, store
from pangloss_vectors.class_part import PART
from pangloss_vectors.rebuild import rebuild
from pangloss_vectors.status import status
from vectors_support import SizedPart
from vectors_live_support import (
    EVENTS,
    WaitingPart,
    build,
    declare_events,
    drop_vector_indexes,
    make_vector_indexes,
    saved_events,
)

pytestmark = pytest.mark.asyncio(loop_scope="session")


@pytest.fixture
def class_part(db_driver, clear_database, parts_of_the_test):
    """The class part alone (the default profile is it, at its weight)"""
    parts_of_the_test(PART)
    drop_vector_indexes(db_driver)
    yield PART
    drop_vector_indexes(db_driver)


@pytest.fixture
def settings_changed(monkeypatch):
    """Change a setting of the test settings for the test alone"""

    def change(name: str, value) -> None:
        monkeypatch.setattr(core_settings.SETTINGS, name, value)

    return change


def counted(db_driver, label: str) -> int:
    return run(db_driver, f"MATCH (n:{label}) RETURN count(n) AS n")[0]["n"]


def generations(db_driver, label: str) -> list[int]:
    rows = run(
        db_driver,
        f"MATCH (n:{label}) RETURN DISTINCT n.generation AS g ORDER BY g",
    )
    return [r["g"] for r in rows]


# ---------------------------------------------------------------------------
# A rebuild
# ---------------------------------------------------------------------------


@no_type_check
async def test_a_rebuild_builds_the_class_part_and_its_profile_and_switches_to_them(
    db_driver, class_part
):
    m = declare_events()
    made = await saved_events(m, **EVENTS)

    done = await rebuild()

    [part_done] = done.parts
    [profile_done] = done.profiles
    assert (part_done.part, part_done.count) == ("class", 7)
    assert (profile_done.profile, profile_done.count) == ("default", 7)
    assert profile_done.why == "with the class part"
    assert part_done.seconds >= 0 and done.seconds >= part_done.seconds
    assert done.skipped == {}
    found = await store.states()
    assert found.parts["class"].generation == part_done.generation
    assert found.parts["class"].count == 7
    assert found.parts["class"].signature == PART.signature()
    assert found.parts["class"].graph_sees == "everyone"
    assert found.profiles["default"].generation == profile_done.generation
    assert found.profiles["default"].weights == {"class": 0.1}

    await make_vector_indexes()
    near = await nearest(made["painting 1"], k=3)
    assert near.status == "ok"
    assert {hit.id for hit in near.hits[:2]} == {made["painting 2"], made["painting 3"]}
    assert near.hits[2].id == made["artwork"]


@no_type_check
async def test_after_a_rebuild_the_old_generations_are_gone(db_driver, class_part):
    m = declare_events()
    await saved_events(m, **EVENTS)
    first = await rebuild()
    # (a generation a rebuild that stopped part way left, below the next)
    await store.write_generation(
        "class",
        first.parts[0].generation - 1,
        [VectorRow("stray", "Birth", PART.vector("Birth"))],
    )

    second = await rebuild()

    assert second.parts[0].generation > first.profiles[0].generation
    assert second.parts[0].dropped == 8
    assert second.profiles[0].dropped == 7
    assert generations(db_driver, "PGVector") == [second.parts[0].generation]
    assert generations(db_driver, "PGProfileVector") == [second.profiles[0].generation]
    assert counted(db_driver, "PGVector") == counted(db_driver, "PGProfileVector") == 7


@no_type_check
async def test_a_second_rebuild_at_once_is_refused_and_names_what_holds_it(
    db_driver, clear_database, parts_of_the_test
):
    declare_events()
    waiting = WaitingPart("w")
    parts_of_the_test(waiting)
    waiting.rows = [VectorRow(f"i{n}", "Birth", [1, n, 0]) for n in range(4)]
    waiting.go = asyncio.Event()

    first = asyncio.create_task(rebuild())
    await asyncio.wait_for(waiting.waiting.wait(), 10)
    try:
        with pytest.raises(
            VectorsRebuildBusy,
            match=r"Another rebuild of the vectors is running on this database: process \d+ on .*, since ",
        ):
            await rebuild()
    finally:
        waiting.go.set()
        done = await first
    assert done.parts[0].count == 4
    # (and once it is over, the next may run)
    waiting.go = None
    assert (await rebuild()).parts[0].count == 4


@no_type_check
async def test_a_search_during_a_rebuild_sees_the_old_generation_whole(
    db_driver, clear_database, parts_of_the_test
):
    m = declare_events()
    waiting = WaitingPart("w")
    parts_of_the_test(waiting)
    made = await saved_events(m, Birth=["q", "a", "b", "c"])
    old = {"q": [1, 0, 0], "a": [1, 0.1, 0], "b": [1, 0.5, 0], "c": [0, 1, 0]}
    # (the other way round, in the new one)
    new = {"q": [1, 0, 0], "a": [0, 1, 0], "b": [1, 0.5, 0], "c": [1, 0.1, 0]}
    waiting.rows = [VectorRow(made[k], "Birth", v) for k, v in old.items()]
    drop_vector_indexes(db_driver)
    await rebuild()
    await make_vector_indexes()
    before = await nearest(made["q"], k=3)
    assert [hit.id for hit in before.hits] == [made["a"], made["b"], made["c"]]

    waiting.rows = [VectorRow(made[k], "Birth", v) for k, v in new.items()]
    waiting.go = asyncio.Event()
    task = asyncio.create_task(rebuild())
    try:
        await asyncio.wait_for(waiting.waiting.wait(), 10)
        # (half the new generation is written: the search reads the old one, all of it, as it was)
        during = await nearest(made["q"], k=3)
        assert during == before
    finally:
        waiting.go.set()
        await task
    after = await nearest(made["q"], k=3)
    assert [hit.id for hit in after.hits] == [made["c"], made["b"], made["a"]]
    drop_vector_indexes(db_driver)


@no_type_check
async def test_a_rebuild_of_two_parts_combines_each_profile_once_switches_them_together_and_a_search_meanwhile_sees_the_old_whole(
    db_driver, clear_database, parts_of_the_test, monkeypatch
):
    m = declare_events()
    first, second = WaitingPart("v"), WaitingPart("w")
    parts_of_the_test(first)
    parts_of_the_test(second)
    made = await saved_events(m, Birth=["q", "a", "b", "c"])
    old = {"q": [1, 0, 0], "a": [1, 0.1, 0], "b": [1, 0.5, 0], "c": [0, 1, 0]}
    new = {"q": [1, 0, 0], "a": [0, 1, 0], "b": [1, 0.5, 0], "c": [1, 0.1, 0]}
    for part_ in (first, second):
        part_.rows = [VectorRow(made[k], "Birth", v) for k, v in old.items()]
    drop_vector_indexes(db_driver)
    await rebuild()
    await make_vector_indexes()
    before = await nearest(made["q"], k=3)
    assert [hit.id for hit in before.hits] == [made["a"], made["b"], made["c"]]
    states = await store.states()

    combined: list[str] = []
    combine = store.combine

    async def counted(name, generation, **given):
        combined.append(name)
        return await combine(name, generation, **given)

    monkeypatch.setattr(store, "combine", counted)
    for part_ in (first, second):
        part_.rows = [VectorRow(made[k], "Birth", v) for k, v in new.items()]
    # (the second part waits half written: the first is written whole by then, and not in use)
    second.go = asyncio.Event()
    task = asyncio.create_task(rebuild())
    try:
        await asyncio.wait_for(second.waiting.wait(), 10)
        assert await nearest(made["q"], k=3) == before
        assert await store.states() == states
        assert combined == []
    finally:
        second.go.set()
        done = await task

    assert combined == ["default"]
    [profile_done] = done.profiles
    assert profile_done.why == "with the v and w parts"
    found = await store.states()
    assert {name: s.generation for name, s in found.parts.items()} == {
        p.part: p.generation for p in done.parts
    }
    assert found.profiles["default"].generation == profile_done.generation
    assert profile_done.generation not in {p.generation for p in done.parts}
    after = await nearest(made["q"], k=3)
    assert [hit.id for hit in after.hits] == [made["c"], made["b"], made["a"]]
    # (the old generations dropped: one of each part and of the profile left)
    assert len(generations(db_driver, "PGVector")) == 2
    assert generations(db_driver, "PGProfileVector") == [profile_done.generation]
    drop_vector_indexes(db_driver)


@no_type_check
async def test_a_switch_of_several_parts_wants_every_profile_that_weighs_any_of_them(
    db_driver, clear_database, parts_of_the_test
):
    declare_events()
    parts_of_the_test(SizedPart("a"))
    parts_of_the_test(SizedPart("b"))
    a = store.Built("a", 100, 0, "s", "everyone")
    b = store.Built("b", 101, 0, "s", "everyone")
    only_a = await store.combine("default", 102, using={"a": 100})

    with pytest.raises(ValueError, match="weighs the b part: .* generation 101"):
        await store.switch([a, b], [only_a])
    assert (await store.states()).parts == {}

    both = await store.combine("default", 103, using={"a": 100, "b": 101})
    await store.switch([a, b], [both])
    found = await store.states()
    assert {name: s.generation for name, s in found.parts.items()} == {
        "a": 100,
        "b": 101,
    }
    assert found.profiles["default"].generation == 103


@no_type_check
async def test_a_part_the_backend_cannot_build_is_skipped_and_said(
    db_driver, clear_database, parts_of_the_test
):
    declare_events()
    needs = SizedPart("m")
    needs.requires = frozenset({"query_modules"})
    parts_of_the_test(needs)

    done = await rebuild()

    if under_test().name == "memgraph":
        assert [p.part for p in done.parts] == ["m"] and done.skipped == {}
    else:
        assert done.parts == []
        assert done.skipped == {
            "part m": "it needs query_modules, which the backend 'neo4j' does not have"
        }
        [state] = (await status()).parts
        assert state.unavailable is not None and not state.rebuild_due


async def test_a_part_that_is_not_registered_is_refused_by_name(class_part):
    from pangloss_models.exceptions import PanglossInitialisationError

    with pytest.raises(PanglossInitialisationError, match="no part named 'nope'"):
        await rebuild("nope")


# ---------------------------------------------------------------------------
# Status: when a rebuild is due
# ---------------------------------------------------------------------------


@no_type_check
async def test_nothing_built_is_a_rebuild_due_of_everything(class_part):
    declare_events()

    found = await status()

    assert found.rebuild_due
    [part_status] = found.parts
    assert part_status.generation is None
    assert part_status.reasons == ("it has never been built",)
    [profile_status] = found.profiles
    assert profile_status.reasons[0] == "it has never been built"


@no_type_check
async def test_a_changed_class_decay_says_a_rebuild_is_due_and_a_rebuild_clears_it(
    class_part, settings_changed
):
    m = declare_events()
    await saved_events(m, **EVENTS)
    await rebuild()
    assert not (await status()).rebuild_due

    settings_changed("VECTORS_CLASS_DECAY", 0.3)
    found = await status()

    assert found.rebuild_due
    [part_status] = found.parts
    assert len(part_status.reasons) == 1
    assert part_status.reasons[0].startswith(f"its signature is now {PART.signature()}")
    assert "a setting it depends on" in part_status.reasons[0]
    [profile_status] = found.profiles
    assert profile_status.reasons == ("the class part it weighs has to be rebuilt",)

    await rebuild()
    assert not (await status()).rebuild_due


@no_type_check
async def test_a_changed_graph_sees_says_a_rebuild_is_due(class_part, settings_changed):
    m = declare_events()
    await saved_events(m, **EVENTS)
    await rebuild()

    settings_changed("VECTORS_GRAPH_SEES", "logged_in")
    [part_status] = (await status()).parts

    assert part_status.reasons == (
        "VECTORS_GRAPH_SEES is now 'logged_in', not the 'everyone' it was built with",
    )


@no_type_check
async def test_a_changed_profile_weight_says_a_rebuild_is_due_and_a_rebuild_of_another_part_recombines_it(
    db_driver, clear_database, parts_of_the_test, settings_changed
):
    m = declare_events()
    await saved_events(m, **EVENTS)
    parts_of_the_test(PART)
    parts_of_the_test(SizedPart("a"))
    settings_changed(
        "VECTORS_PROFILES", {"default": {"class": 0.1, "a": 1}, "classes": {"class": 1}}
    )
    await rebuild()
    assert not (await status()).rebuild_due

    settings_changed(
        "VECTORS_PROFILES", {"default": {"class": 0.1, "a": 1}, "classes": {"class": 2}}
    )
    found = await status()
    assert [p.part for p in found.parts if p.rebuild_due] == []
    assert found.profile("classes").reasons == (
        "its weights are now class 2, not the class 1 it was built with",
    )
    assert not found.profile("default").rebuild_due

    # (a rebuild of the other part: `classes` weighs only the class part, and is combined again alone)
    done = await rebuild("a")

    assert [p.part for p in done.parts] == ["a"]
    assert {p.profile: p.why for p in done.profiles} == {
        "default": "with the a part",
        "classes": "its weights changed",
    }
    assert {p.profile: p.count for p in done.profiles} == {"default": 7, "classes": 7}
    assert not (await status()).rebuild_due


@no_type_check
async def test_a_profile_is_not_recombined_alone_from_a_part_that_is_itself_due(
    class_part, parts_of_the_test, settings_changed
):
    m = declare_events()
    await saved_events(m, **EVENTS)
    parts_of_the_test(SizedPart("a"))
    settings_changed("VECTORS_PROFILES", {"default": {"a": 1}, "classes": {"class": 1}})
    await rebuild()
    settings_changed("VECTORS_PROFILES", {"default": {"a": 1}, "classes": {"class": 2}})
    settings_changed("VECTORS_CLASS_DECAY", 0.3)

    done = await rebuild("a")

    assert [p.profile for p in done.profiles] == ["default"]
    assert done.skipped == {
        "profile classes": "its weights changed, but the class part it weighs has to be rebuilt first "
        "(pangloss vectors rebuild --part class)"
    }


@no_type_check
async def test_a_rebuild_of_one_part_whose_profile_weighs_a_part_that_is_due_is_skipped_and_says_which_first(
    db_driver, class_part, parts_of_the_test, settings_changed
):
    """(found measuring step 9: the models had gained two classes since the class part's vectors were made, and the
    graph part rebuilt alone raised `VectorLengthError` combining the profile from class vectors of the old
    dimension. The part is not rebuilt either: it could not be switched to without the profile, `store.switch`)"""
    m = declare_events()
    await saved_events(m, **EVENTS)
    parts_of_the_test(SizedPart("a"))
    settings_changed("VECTORS_PROFILES", {"default": {"class": 1, "a": 1}})
    first = await rebuild()
    dimension = PART.dimension()
    before = {p.part: p.generation for p in first.parts}
    profile_before = first.profiles[0].generation

    declare_events(more_events=("Wedding", "Funeral"))
    assert PART.dimension() == dimension + 2
    done = await rebuild("a")

    assert done.parts == [] and done.profiles == []
    assert done.skipped == {
        "part a": "the profile default weighs it, but the class part that profile weighs has to be rebuilt first "
        "(pangloss vectors rebuild --part class)",
        "profile default": "it weighs the a part, which was to be rebuilt, but the class part it weighs has to be "
        "rebuilt first (pangloss vectors rebuild --part class)",
    }
    found = await store.states()
    assert {name: s.generation for name, s in found.parts.items()} == before
    assert found.profiles["default"].generation == profile_before
    assert generations(db_driver, "PGProfileVector") == [profile_before]
    assert (await status()).profile("default").rebuild_due

    # (the part that was due rebuilt first: the profile is combined with it, from both, and nothing is due)
    after = await rebuild("class")
    assert [p.profile for p in after.profiles] == ["default"] and after.skipped == {}
    assert not (await status()).rebuild_due
    again = await rebuild("a")
    assert [p.part for p in again.parts] == ["a"] and again.skipped == {}


# ---------------------------------------------------------------------------
# The counts
# ---------------------------------------------------------------------------


@no_type_check
async def test_the_count_follows_set_vectors_and_delete_for(
    db_driver, clear_database, parts_of_the_test
):
    declare_events()
    parts_of_the_test(SizedPart("a"))
    await build("a", [VectorRow(f"i{n}", "Birth", [1, n, 0]) for n in range(3)])

    def counts(found):
        return (
            found.parts["a"].count,
            found.profiles["default"].count,
            found.profiles["default"].removed,
        )

    assert counts(await store.states()) == (3, 3, 0)
    # (one new, one already there)
    await store.set_vectors(
        "a", [VectorRow("i9", "Birth", [0, 1, 0]), VectorRow("i0", "Birth", [0, 0, 1])]
    )
    assert counts(await store.states()) == (4, 4, 0)
    await store.delete_for(["i1", "i9", "not there"])
    assert counts(await store.states()) == (2, 2, 2)
    assert counted(db_driver, "PGVector") == 2
    # (a rebuild counts again, and nothing is removed from what it built)
    await build("a", [VectorRow(f"i{n}", "Birth", [1, n, 0]) for n in range(5)])
    assert counts(await store.states()) == (5, 5, 0)


# ---------------------------------------------------------------------------
# The admin job
# ---------------------------------------------------------------------------


@no_type_check
async def test_the_admin_job_rebuilds_and_says_its_counts(
    db_driver, class_part, tmp_path
):
    m = declare_events()
    await saved_events(m, **EVENTS)
    kinds = job_kinds(["pangloss_vectors"])
    assert list(kinds) == ["vectors_rebuild"]
    assert kinds["vectors_rebuild"].checked_options({}) == {"part": "all"}
    with pytest.raises(ValueError, match="part must be one of all, class"):
        kinds["vectors_rebuild"].checked_options({"part": "nope"})

    jobs = JobStore(tmp_path / "jobs")
    job = jobs.create("vectors_rebuild", {"part": "class"}, "me")
    await run_job(jobs, job["id"], kinds)

    done = jobs.read(job["id"])
    assert done is not None
    assert done["state"] == "finished", done["error"]
    assert done["counts"] == {"part class": 7, "profile default": 7}
    assert (await store.states()).parts["class"].count == 7


# ---------------------------------------------------------------------------
# What has no vectors: a stand-in, `VECTORS_EXCLUDE`, `VECTORS_INCLUDE` (step 7a.3)
# ---------------------------------------------------------------------------


@pytest.fixture
def hearings(db_driver, clear_database, parts_of_the_test, monkeypatch):
    """The class part and a part `other` that gives the same vector to every document and entity, with
    `pangloss_review` installed (its `Unreconciled` stands in for a witness); the vector indexes dropped before and
    after"""
    monkeypatch.setattr(
        core_settings.SETTINGS,
        "INSTALLED_APPS",
        ["pangloss_vectors", "pangloss_review"],
    )
    other = WaitingPart("other")
    parts_of_the_test(PART)
    parts_of_the_test(other)
    drop_vector_indexes(db_driver)
    yield other
    drop_vector_indexes(db_driver)


def stored_of(db_driver, of: str) -> list[str]:
    """What is stored for the item: `part NAME` for each `PGVector`, `profile NAME` for each `PGProfileVector`"""
    rows = run(
        db_driver,
        f"MATCH (v {{of: $of}}) WHERE v:{store.VECTOR} OR v:{store.PROFILE_VECTOR} "
        "RETURN v.part AS part, v.profile AS profile",
        of=of,
    )
    return sorted(
        f"part {r['part']}" if r["part"] else f"profile {r['profile']}" for r in rows
    )


EVERYTHING = ["part class", "part other", "profile default"]


@no_type_check
async def hearing_built(db_driver, other) -> dict[str, str]:
    from vectors_live_support import declare_hearings, every_item, saved_hearing

    m = declare_hearings()
    made = await saved_hearing(m)
    other.rows = every_item(db_driver)
    assert {row.of for row in other.rows} >= set(made.values())
    await rebuild()
    await make_vector_indexes()
    return made


async def similar_ids(of: str) -> set[str]:
    found = await nearest(of, k=10)
    assert found.status == "ok", found
    return {hit.id for hit in found.hits}


@no_type_check
@pytest.mark.parametrize(
    "given, without",
    [
        # (a stand-in has none, unless the project says so)
        ({}, {"mention"}),
        ({"VECTORS_INCLUDE": ["Unreconciled"]}, set()),
        # (a class the project names has none, with those below it)
        ({"VECTORS_EXCLUDE": ["Note"]}, {"mention", "note"}),
        (
            {"VECTORS_EXCLUDE": ["Note"], "VECTORS_INCLUDE": ["Unreconciled"]},
            {"note"},
        ),
    ],
    ids=["stand-in", "included", "excluded", "both"],
)
async def test_what_has_no_vectors_gets_no_row_of_any_part_and_is_in_no_result(
    db_driver, hearings, monkeypatch, given, without
):
    for name, value in given.items():
        monkeypatch.setattr(core_settings.SETTINGS, name, value)
    made = await hearing_built(db_driver, hearings)

    for key, of in made.items():
        assert stored_of(db_driver, of) == ([] if key in without else EVERYTHING), key
    found = await similar_ids(made["testimony"])
    assert found == {made[key] for key in made if key not in without | {"testimony"}}
    assert (await status()).rebuild_due is False


@no_type_check
async def test_a_class_newly_excluded_makes_a_rebuild_due_is_left_out_at_once_and_loses_its_vectors_in_the_rebuild(
    db_driver, hearings, monkeypatch
):
    monkeypatch.setattr(core_settings.SETTINGS, "VECTORS_INCLUDE", ["Unreconciled"])
    made = await hearing_built(db_driver, hearings)
    assert stored_of(db_driver, made["mention"]) == EVERYTHING
    before = await status()
    assert not before.rebuild_due
    signatures = {p.part: p.signature for p in before.parts}
    # (nothing excluded: the parts' own signatures)
    assert signatures == {"class": PART.signature(), "other": hearings.signature()}

    for name, value in (("VECTORS_INCLUDE", None), ("VECTORS_EXCLUDE", ["Note"])):
        monkeypatch.setattr(core_settings.SETTINGS, name, value)
    found = await status()

    assert found.rebuild_due
    for part_status in found.parts:
        assert part_status.signature != signatures[part_status.part]
        [reason] = part_status.reasons
        assert reason.startswith(f"its signature is now {part_status.signature}")
        assert "which classes have no vectors changed" in reason
    # (before the rebuild, their old vectors are there and nothing shows them)
    assert stored_of(db_driver, made["mention"]) == EVERYTHING
    assert stored_of(db_driver, made["note"]) == EVERYTHING
    assert await similar_ids(made["testimony"]) == {made["witness"], made["hearing"]}

    await rebuild()

    assert not (await status()).rebuild_due
    for key in ("mention", "note"):
        assert stored_of(db_driver, made[key]) == [], key
    assert (
        run(
            db_driver,
            f"MATCH (v:{store.VECTOR}) WHERE v.of IN $ofs RETURN count(v) AS n",
            ofs=[made["mention"], made["note"]],
        )[0]["n"]
        == 0
    )
    assert await similar_ids(made["testimony"]) == {made["witness"], made["hearing"]}


@no_type_check
async def test_two_parts_of_one_profile_that_are_both_due_are_said_to_be_rebuilt_together(
    class_part, parts_of_the_test, settings_changed
):
    """(each alone would be held back by the other: "rebuild the other first" could never be followed)"""
    m = declare_events()
    await saved_events(m, **EVENTS)
    a = SizedPart("a")
    parts_of_the_test(a)
    settings_changed("VECTORS_PROFILES", {"default": {"class": 1, "a": 1}})
    await rebuild()
    settings_changed("VECTORS_CLASS_DECAY", 0.3)
    a.setting = "changed"
    found = await status()
    assert sorted(p.part for p in found.parts if p.rebuild_due) == ["a", "class"]

    one = await rebuild("a")
    other = await rebuild("class")

    assert one.parts == [] and other.parts == []
    assert one.skipped == {
        "part a": "the profile default weighs it, but the class part that profile weighs is due for a rebuild too, "
        "and neither can be rebuilt without the other: rebuild them together (pangloss vectors rebuild)",
        "profile default": "it weighs the a part, which was to be rebuilt, but the class part it weighs is due for "
        "a rebuild too, and neither can be rebuilt without the other: rebuild them together "
        "(pangloss vectors rebuild)",
    }
    assert (
        "rebuild them together (pangloss vectors rebuild)"
        in other.skipped["part class"]
    )

    whole = await rebuild()

    assert sorted(p.part for p in whole.parts) == ["a", "class"]
    assert whole.skipped == {} and not (await status()).rebuild_due


@no_type_check
async def test_a_rebuild_whose_lease_was_taken_before_it_noticed_writes_nothing_more(
    db_driver, clear_database, parts_of_the_test
):
    """(The lease ran out while the rebuild was held up, and another rebuild took it; the renewal, every quarter of
    the lease, has not yet said so.) Each write of the rebuild asks, in its own transaction, whether the lease is
    still its own: the rest of its generation is not written, nor kept, combined or switched to"""
    from pangloss_vectors.rebuild import LEASE

    declare_events()
    waiting = WaitingPart("w")
    parts_of_the_test(waiting)
    waiting.rows = [VectorRow(f"i{n}", "Birth", [1, n, 0]) for n in range(4)]
    waiting.go = asyncio.Event()

    first = asyncio.create_task(rebuild())
    await asyncio.wait_for(waiting.waiting.wait(), 10)
    written = counted(db_driver, "PGVector")
    run(
        db_driver,
        f"MATCH (l:{LEASE} {{key: 'rebuild'}}) SET l.holder = 'another rebuild', l.until = l.until + 600",
    )
    waiting.go.set()
    with pytest.raises(VectorsRebuildBusy, match="lease ran out"):
        await first

    assert written == 2
    assert counted(db_driver, "PGVector") == written
    assert counted(db_driver, "PGProfileVector") == 0
    assert (await store.states()).parts == {}
    run(db_driver, f"MATCH (l:{LEASE}) DELETE l")
