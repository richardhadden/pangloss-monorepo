"""Step 9.3 of implementation_docs/spaces-and-comparison-plan.md: what phase 6 left "not measured at size", on the
world for comparison at 32,000 people (the scratch containers `pangloss-memgraph-compared`, `:7716`, and
`pangloss-neo4j-compared`, `:7717`; one running at a time). Never `:7687`, `:7688`.

    uv run python notes/similarity-evaluation/measured_at_size.py route memgraph bolt://localhost:7716
        the route's whole read as built (`pangloss_compare.compare.compare`) for 60 statements of each compared
        class, and `compare_pairs` with 50 others (the "Similar" labels' call). Reads only
    uv run python notes/similarity-evaluation/measured_at_size.py near memgraph bolt://localhost:7716
        `compare_near` for the same statements, by the profile `who` (name 1, graph 0.25): after
        `measured_at_size.py rebuild ... name`. Reads only
    uv run python notes/similarity-evaluation/measured_at_size.py judge memgraph bolt://localhost:7716 --count 300
        IT WRITES: judgements (`StatementJudgement`) of pairs by rule, each saying what the maths says, until there
        are `--count` in the database
    uv run python notes/similarity-evaluation/measured_at_size.py judgements memgraph bolt://localhost:7716
        the judgements' read (`judgements.judgements_of`) for statements with judgements and without, its plan, and
        the route again with judgements there. Reads only
    uv run python notes/similarity-evaluation/measured_at_size.py learn memgraph bolt://localhost:7716
        `fits.learn(dry_run=True)`: its read (`fits.judged_in`) and the whole. Writes nothing
    uv run python notes/similarity-evaluation/measured_at_size.py rebuild memgraph bolt://localhost:7716 actual
        IT WRITES: `pangloss vectors rebuild --part actual` (or `graph`, `name`) with the profiles `who_met`
        (actual 1, class 0.1) and `who` (name 1, graph 0.25) beside `default`
    uv run python notes/similarity-evaluation/measured_at_size.py refresh memgraph bolt://localhost:7716 --sample 20
        IT WRITES: factoids of the world written again, and one turn of the vectors' worker after each, by part
    uv run python notes/similarity-evaluation/measured_at_size.py derived memgraph bolt://localhost:7716
        IT WRITES: what a turn of derived's worker does for one head (find, write, sum up), for membership factoids

Times: `wall` is this process's clock around the call; `server` is the sum, over the statements the call ran, of what
the database says they took (the summary's `result_available_after + result_consumed_after`; Docker Desktop adds
about 14 ms to a large answer from Neo4j, which the server's clock leaves out). Where the database gives none the
column is 0.
"""

import argparse
import asyncio
import collections
import random
import statistics
import sys
import time
import types
import typing
from pathlib import Path

HERE = Path(__file__).resolve().parent
CLASSES = ("Activity", "Transfer", "Attendance", "Birth", "Making", "MakingOfPicture", "Order", "Rule")  # fmt: skip
BASE = ["pangloss_derived", "pangloss_library", "pangloss_criteria", "pangloss_compare"]
VECTORS = ["pangloss_vectors", "pangloss_fastrp", "pangloss_names"]
PROFILES = {"who_met": {"actual": 1, "class": 0.1}, "who": {"name": 1, "graph": 0.25}}
# (the route's seven verdicts; what the maths says, as the verdict a person would give)
AS_VERDICT = {"agree": "agree", "disagree": "disagree", "two": "two_events", "carried_out": "carried_out",
              "carried_out_otherwise": "carried_out_otherwise", "not_carried_out": "not_carried_out",
              "breach": "breach"}  # fmt: skip


def planted_script() -> typing.Any:
    source = (HERE / "planted.py").read_text(encoding="utf-8").replace("\nmain()\n", "\n")  # fmt: skip
    module = types.ModuleType("planted_script")
    exec(compile(source, "planted.py", "exec"), module.__dict__)
    module.COMPARED = module.DATED = True
    return module


# --- the server's clock ------------------------------------------------------------------------------------

RESULTS: list[typing.Any] = []


def watch_statements() -> None:
    """Every result of a statement run through the driver is kept, to ask its summary after"""
    from neo4j._async.work import session as session_module
    from neo4j._async.work import transaction as transaction_module

    for owner in (transaction_module.AsyncTransactionBase, session_module.AsyncSession):
        original = owner.run

        def wrap(original=original):
            async def run(self, *args, **kwargs):
                result = await original(self, *args, **kwargs)
                result.asked = args[0] if args else kwargs.get("query")
                RESULTS.append(result)
                return result

            return run

        owner.run = wrap()


async def timed(call: typing.Callable[[], typing.Awaitable[typing.Any]]) -> tuple[typing.Any, float, float, int]:
    """What the call gave, its wall ms, the server's ms and how many statements it ran"""
    RESULTS.clear()
    began = time.perf_counter()
    found = await call()
    wall = (time.perf_counter() - began) * 1000
    server = 0.0
    for result in RESULTS:
        # (what the summary's `result_available_after` and `result_consumed_after` are made of; the summary itself
        # cannot be asked once the transaction is over)
        metadata = getattr(result, "_metadata", None) or {}
        server += (metadata.get("t_first") or 0) + (metadata.get("t_last") or 0)
    return found, wall, server, len(RESULTS)


def said(values: typing.Sequence[float]) -> str:
    if not values:
        return "none"
    ordered = sorted(values)
    return f"median {statistics.median(ordered):.1f} 90% {ordered[int(0.9 * (len(ordered) - 1))]:.1f} worst {ordered[-1]:.1f}"  # fmt: skip


def line(backend: str, what: str, kind: str, walls, servers, statements, extra: str = "") -> None:
    print(
        f"{backend} | {what} | {kind} | n {len(walls)} | wall ms {said(walls)} | server ms {said(servers)} | "
        f"statements {statistics.median(statements) if statements else 0:.0f}{' | ' + extra if extra else ''}",
        flush=True,
    )


async def connect(args: argparse.Namespace, vectors: bool = False, extras: dict | None = None) -> typing.Any:
    script = planted_script()
    apps = BASE + (VECTORS if vectors else [])
    given = dict(extras or {})
    if vectors:
        given.setdefault("VECTORS_PROFILES", PROFILES)
    storage = await script.connected(args.backend, args.url, apps, given)
    watch_statements()
    return script, storage


def database() -> typing.Any:
    from pangloss_core import backend

    return backend.current().database()


async def ids_of(kind: str, limit: int = 3000) -> list[str]:
    db = database()

    @db.read_transaction
    async def read(tx):
        result = await tx.run(f"MATCH (s:{kind}) RETURN s.id AS id LIMIT {limit}")
        return [str(r["id"]) async for r in result]

    return await read()


async def sample(kind: str, count: int = 60) -> list[str]:
    ids = await ids_of(kind)
    random.Random(1).shuffle(ids)
    return ids[:count]


# --- 1: the route ------------------------------------------------------------------------------------------


async def route(args: argparse.Namespace) -> None:
    script, storage = await connect(args)
    from pangloss_compare import compare

    print(f"# route, {args.backend} ({args.url}): compare.compare(id, True), then compare_pairs with 50 others of the class")  # fmt: skip
    for kind in CLASSES:
        ids = await sample(kind)
        if not ids:
            print(f"{args.backend} | compare | {kind} | none in the world")
            continue
        # (once, not counted: the first call of a process plans and imports)
        await compare.compare(ids[0], True)
        walls, servers, statements, pairs, missing = [], [], [], [], 0
        for id in ids:
            found, wall, server, n = await timed(lambda id=id: compare.compare(id, True))
            if found is None:
                missing += 1
                continue
            found.as_json()
            walls.append(wall), servers.append(server), statements.append(n), pairs.append(len(found.entries))
        line(args.backend, "compare", kind, walls, servers, statements,
             f"pairs median {statistics.median(pairs) if pairs else 0:.0f} most {max(pairs, default=0)}; none (404) {missing}")  # fmt: skip
    for kind in CLASSES:
        ids = await ids_of(kind)
        random.Random(2).shuffle(ids)
        if len(ids) < 60:
            continue
        walls, servers, statements, entries = [], [], [], []
        for n, id in enumerate(ids[:60]):
            others = random.Random(n).sample(ids, min(51, len(ids)))
            others = [o for o in others if o != id][:50]
            found, wall, server, count = await timed(lambda id=id, others=others: compare.compare_pairs(id, others, True))  # fmt: skip
            if found is None:
                continue
            found.as_json()
            walls.append(wall), servers.append(server), statements.append(count), entries.append(len(found.entries))
        line(args.backend, "compare_pairs, 50 others", kind, walls, servers, statements,
             f"entries median {statistics.median(entries) if entries else 0:.0f}")  # fmt: skip
    await storage.setup.disconnect()


async def near(args: argparse.Namespace) -> None:
    script, storage = await connect(args, vectors=True, extras={"COMPARE_PROFILE": "who"})
    from pangloss_compare import compare, settings

    print(f"# near, {args.backend} ({args.url}): compare.compare_near(id, True); profile {settings.near_profile()}, "
          f"k {settings.near_k()}, floor {settings.near_floor()}")  # fmt: skip
    for kind in CLASSES:
        ids = await sample(kind)
        if not ids:
            continue
        await compare.compare_near(ids[0], True)
        walls, servers, statements, pairs = [], [], [], []
        states: collections.Counter = collections.Counter()
        more = 0
        for id in ids:
            found, wall, server, n = await timed(lambda id=id: compare.compare_near(id, True))
            if found is None:
                continue
            found.as_json()
            states[found.near["state"]] += 1
            more += found.more
            walls.append(wall), servers.append(server), statements.append(n), pairs.append(len(found.entries))
        line(args.backend, "compare_near", kind, walls, servers, statements,
             f"pairs median {statistics.median(pairs) if pairs else 0:.0f} most {max(pairs, default=0)}; with any {sum(1 for p in pairs if p)}; "
             f"cut {more}; states {dict(states)}")  # fmt: skip
    await storage.setup.disconnect()


# --- 2: judgements -----------------------------------------------------------------------------------------

COUNT_QUERY = "MATCH (j:EventJudgement) RETURN count(j) AS n"
JUDGED_QUERY = """
    MATCH (j:EventJudgement)-[:statement]->(c:PGCitation)
    RETURN c.target_id AS id, count(j) AS n ORDER BY n DESC, id LIMIT $limit
"""


async def judgement_count() -> int:
    db = database()

    @db.read_transaction
    async def read(tx):
        return (await (await tx.run(COUNT_QUERY)).single())["n"]

    return await read()


async def judge(args: argparse.Namespace) -> None:
    script, storage = await connect(args)
    from pangloss_compare import compare
    from pangloss_models import ModelRegistry

    Judgement = ModelRegistry.all_models()["StatementJudgement"]
    have = await judgement_count()
    print(f"# judge, {args.backend} ({args.url}): {have} judgements there, {args.count} wanted")
    rng = random.Random(f"judge {have}")
    pools = {kind: await ids_of(kind, 20000) for kind in CLASSES}
    for ids in pools.values():
        rng.shuffle(ids)
    written: collections.Counter = collections.Counter()
    spent = []
    began_all = time.perf_counter()
    seen: set[tuple[str, str]] = set()
    turn = 0
    while have < args.count:
        progressed = False
        for kind in CLASSES:
            if turn >= len(pools[kind]) or have >= args.count:
                continue
            progressed = True
            found = await compare.compare(pools[kind][turn], True)
            if found is None:
                continue
            taken = 0
            for entry in found.entries:
                verdict = AS_VERDICT.get(entry.verdict.relation)
                key = tuple(sorted((found.statement.id, entry.other.id)))
                # (at most two "two events" of a statement: an activity has a dozen such pairs)
                if verdict is None or entry.judgements or key in seen or taken >= (2 if verdict == "two_events" else 4):  # fmt: skip
                    continue
                seen.add(key)
                began = time.perf_counter()
                await Judgement.Create(
                    type="StatementJudgement", label=f"{verdict}: {found.statement.id[:8]} and {entry.other.id[:8]}",
                    verdict=verdict, statement={"id": found.statement.id, "type": found.statement.type},
                    other={"id": entry.other.id, "type": entry.other.type},
                ).save()  # fmt: skip
                spent.append((time.perf_counter() - began) * 1000)
                written[verdict] += 1
                taken += 1
                have += 1
                if have >= args.count:
                    break
        turn += 1
        if not progressed:
            break
    print(f"{args.backend} | judgements written | {sum(written.values())} in {time.perf_counter() - began_all:.0f} s | "
          f"a write, wall ms {said(spent)} | {dict(written)} | now {await judgement_count()}")  # fmt: skip
    await storage.setup.disconnect()


async def judgements(args: argparse.Namespace) -> None:
    script, storage = await connect(args)
    from pangloss_compare import compare, judgements as judgements_module, pairs
    from pangloss_core import backend

    db = database()
    total = await judgement_count()
    print(f"# judgements, {args.backend} ({args.url}): {total} judgements in the database")

    @db.read_transaction
    async def judged(tx):
        result = await tx.run(JUDGED_QUERY, limit=60)
        return [(str(r["id"]), r["n"]) async for r in result]

    with_some = await judged()
    having = {id for id, _ in with_some}
    without = [id for kind in ("Activity", "Transfer", "Birth") for id in await sample(kind, 40) if id not in having][:60]  # fmt: skip

    async def one(id: str):
        @db.read_transaction
        async def others_of(tx):
            statement, others, found = await pairs.pairs_in(tx, id, True, 200)
            return [p.id for p in found.found if p.id in others]

        others = await others_of()

        @db.read_transaction
        async def read(tx):
            return await judgements_module.judgements_of(tx, id, others, see_unpublished=True)

        found, wall, server, n = await timed(read)
        return wall, server, n, len(others), sum(len(v) for v in found.values())

    for what, ids in (("with judgements", [id for id, _ in with_some]), ("without", without)):
        if not ids:
            print(f"{args.backend} | judgements_of | {what} | none")
            continue
        await one(ids[0])
        rows = [await one(id) for id in ids]
        line(args.backend, "judgements_of (its own transaction)", what, [r[0] for r in rows], [r[1] for r in rows],
             [r[2] for r in rows], f"others asked median {statistics.median(r[3] for r in rows):.0f} most {max(r[3] for r in rows)}; "
             f"judgements found median {statistics.median(r[4] for r in rows):.0f} most {max(r[4] for r in rows)}")  # fmt: skip
    # (the route's whole read again, of the statements with judgements)
    walls, servers, statements = [], [], []
    for id, _ in with_some:
        found, wall, server, n = await timed(lambda id=id: compare.compare(id, True))
        if found is not None:
            found.as_json()
            walls.append(wall), servers.append(server), statements.append(n)
    line(args.backend, "compare", "statements with judgements", walls, servers, statements)
    # (the plan)
    if with_some:
        id = with_some[0][0]
        query = judgements_module.judgements_query(backend.current().fragments)
        from pangloss_compare.models import CITING

        async def plan():
            # (Memgraph profiles no statement inside a transaction of several: the driver's own, auto-commit)
            import neo4j

            @db.read_transaction
            async def others_of(tx):
                statement, others, found = await pairs.pairs_in(tx, id, True, 200)
                return [p.id for p in found.found]

            others = await others_of()
            with neo4j.GraphDatabase.driver(args.url, auth=script.AUTH[args.backend]) as driver, driver.session() as session:  # fmt: skip
                result = session.run("PROFILE " + query, id=id, others=others, citing=list(CITING), see_unpublished=True)  # fmt: skip
                rows = [r.data() for r in result]
                return rows, result.consume()

        try:
            rows, summary = await plan()
            print("# the plan of the judgements' statement:")
            if args.backend == "memgraph":
                for r in rows:
                    print("   ", r.get("OPERATOR"), "| hits", r.get("ACTUAL HITS"), "|", r.get("RELATIVE TIME"))
            else:
                def walk(p, depth=0):
                    a = p["args"]
                    print("   ", "  " * depth + p["operatorType"], "| rows", a.get("Rows"), "| hits", a.get("DbHits"), "|", str(a.get("Details"))[:110])  # fmt: skip
                    for child in p.get("children", []):
                        walk(child, depth + 1)

                walk(summary.profile)
        except Exception as error:
            print(f"# the plan could not be read: {type(error).__name__}: {str(error)[:300]}")
    await storage.setup.disconnect()


# --- 3: learn ----------------------------------------------------------------------------------------------


async def learn(args: argparse.Namespace) -> None:
    script, storage = await connect(args)
    from pangloss_compare import fits

    db = database()
    total = await judgement_count()
    print(f"# learn, {args.backend} ({args.url}): {total} judgements in the database")

    @db.read_transaction
    async def read(tx):
        return await fits.judged_in(tx)

    await read()
    rows = [await timed(read) for _ in range(args.times)]
    line(args.backend, "fits.judged_in (learn's read, one transaction)", f"{total} judgements", [r[1] for r in rows],
         [r[2] for r in rows], [r[3] for r in rows], f"judged read {len(rows[0][0])}, both statements read of {sum(1 for j in rows[0][0] if j.a and j.b)}")  # fmt: skip
    walls = []
    learnt = None
    for _ in range(max(1, args.times // 2)):
        began = time.perf_counter()
        learnt = await fits.learn(dry_run=True)
        walls.append((time.perf_counter() - began) * 1000)
    print(f"{args.backend} | fits.learn(dry_run=True), whole | {total} judgements | n {len(walls)} | wall ms {said(walls)}")  # fmt: skip
    for text in learnt.lines():
        print("    " + text)
    await storage.setup.disconnect()


# --- 4: the second graph part ------------------------------------------------------------------------------


async def rebuild(args: argparse.Namespace) -> None:
    script, storage = await connect(args, vectors=True)
    from pangloss_vectors import rebuild as rebuild_module, store

    print(f"# rebuild --part {args.part}, {args.backend} ({args.url}); profiles default, {', '.join(PROFILES)}")
    found = await store.states()
    print("  before: parts " + ", ".join(sorted(found.parts)) + "; profiles " + ", ".join(sorted(found.profiles)))
    began = time.perf_counter()
    print("  indexes:", ", ".join(await script.make_indexes()), f"({time.perf_counter() - began:.1f} s)")
    began = time.perf_counter()
    done = await rebuild_module.rebuild(args.part)
    print(f"  rebuild: {time.perf_counter() - began:.1f} s in all")
    for p in done.parts:
        print(f"  part {p.part}: generation {p.generation}, {p.count:,} vectors, {p.seconds:.1f} s")
    for p in done.profiles:
        print(f"  profile {p.profile}: generation {p.generation}, {p.count:,} vectors, {p.seconds:.1f} s")
    for what, why in done.skipped.items():
        print(f"  skipped {what}: {why}")
    await storage.setup.disconnect()


def sample_of(world: typing.Any, count: int) -> list[tuple[str, dict]]:
    """As `actual_network.py`'s: half plain factoids, half with a statement in a space, the same for the same world"""
    rng = random.Random(f"{world.seed} refresh")
    in_spaces = sorted({told.factoid for told in world.told.values() if told.spaces})
    by_label = {factoid["label"]: factoid for factoid in world.factoids}
    plain = [f for f in world.factoids if f["label"] not in set(in_spaces)]
    return [("plain", f) for f in rng.sample(plain, count // 2)] + [
        ("in a space", by_label[label]) for label in rng.sample(in_spaces, count - count // 2)
    ]


async def refresh(args: argparse.Namespace) -> None:
    script, storage = await connect(args, vectors=True)
    from pangloss_models import ModelRegistry
    from pangloss_testing import planted
    from pangloss_vectors import parts
    from pangloss_vectors.worker import pending_status, run_pending

    world = planted.world(seed=1, people=32_000, compared=True)
    spent: dict[str, list[float]] = collections.defaultdict(list)
    wrote: dict[str, list[int]] = collections.defaultdict(list)
    turn: dict[str, float] = {}
    for made in parts.parts().values():
        if "refresh" not in type(made).__dict__ and any("refresh" in base.__dict__ and getattr(base.refresh, "_timed", False) for base in type(made).__mro__):  # fmt: skip
            continue
        original = type(made).refresh

        def wrap(original=original):
            async def timed_refresh(self, changed, write):
                began = time.perf_counter()
                done = await original(self, changed, write)
                turn[self.name] = (time.perf_counter() - began) * 1000
                turn[f"{self.name} written"] = done.written
                turn[f"{self.name} stale"] = done.stale
                return done

            timed_refresh._timed = True
            return timed_refresh

        type(made).refresh = wrap()
    Factoid = ModelRegistry.all_models()["Factoid"]
    print(f"# refresh, {args.backend} ({args.url}): parts {', '.join(parts.parts())}; profiles default, {', '.join(PROFILES)}")  # fmt: skip
    print(f"  pending before: {await pending_status()}")
    began = time.perf_counter()
    print(f"  before: {await run_pending()} heads pending, done in {time.perf_counter() - began:.1f} s", flush=True)
    stale = 0
    for n, (kind, payload) in enumerate(sample_of(world, args.sample)):
        began = time.perf_counter()
        await Factoid.Create(**{**payload, "label": f"{payload['label']} (again, 9.3 {n})"}).save()
        spent[f"{kind}: the write"].append((time.perf_counter() - began) * 1000)
        turn.clear()
        began = time.perf_counter()
        heads = await run_pending()
        total = (time.perf_counter() - began) * 1000
        spent[f"{kind}: the turn"].append(total)
        for name in parts.parts():
            spent[f"{kind}: refresh {name}"].append(turn.get(name, 0.0))
            wrote[f"{kind}: {name}"].append(int(turn.get(f"{name} written", 0)))
            stale += int(turn.get(f"{name} stale", 0))
        spent[f"{kind}: the rest of the turn"].append(total - sum(turn.get(name, 0.0) for name in parts.parts()))
        print(f"    {n} {kind}: heads {heads}, turn {total:,.0f} ms", flush=True)
    for what, values in spent.items():
        print(f"  {what:<34} ms {said(values)}  (n {len(values)})")
    for what, values in wrote.items():
        print(f"  vectors written, {what:<22} {said([float(v) for v in values])}")
    print(f"  stale: {stale}")
    await storage.setup.disconnect()

# --- 5: derived's status ------------------------------------------------------------------------------------


async def derived(args: argparse.Namespace) -> None:
    """The world has two rules (`same_group`, a derived edge; `siblings`, a derived document) and nothing derived:
    its 296,000 heads still wait (`PGPending`, kind `derive`), and a turn of the worker would take them all. So what
    the worker's batch does (`Worker.process_batch`) is done here for one head at a time, without the claim: find,
    write (which sums each changed fact up again, `store.SUMMARY_QUERY`), the derived documents"""
    script, storage = await connect(args)
    from pangloss_core import backend as core_backend
    from pangloss_cypher.migrations import apply_changes
    from pangloss_derived import store, structure, written
    from pangloss_derived.registry import DerivedRegistry
    from pangloss_models.migrations import changes as c
    from pangloss_models.migrations.files import EMPTY_SNAPSHOT

    db = database()
    await apply_changes(core_backend.current().database(), EMPTY_SNAPSHOT,
                        [c.AddIndex(index=dict(e)) for e in structure.INDEXES])  # fmt: skip
    print(f"# derived, {args.backend} ({args.url}): rules {', '.join(DerivedRegistry.all_checked())}")

    @db.read_transaction
    async def heads(tx, kind):
        result = await tx.run(f"MATCH (s:{kind}) WHERE s.head_node_id IS NOT NULL RETURN DISTINCT s.head_node_id AS id LIMIT 3000")  # fmt: skip
        return [str(r["id"]) async for r in result]

    @db.read_transaction
    async def counts(tx):
        found = {}
        for label in ("PGDerived", "PGJustification", "DerivedFactoid"):
            found[label] = (await (await tx.run(f"MATCH (n:{label}) RETURN count(n) AS n")).single())["n"]
        return found

    print(f"  before: {await counts()}")
    for kind in ("MemberOf", "ChildOf"):
        ids = await heads(kind)
        random.Random(3).shuffle(ids)
        finds, writes, documents, news, rows = [], [], [], [], []
        for head in ids[: args.sample]:
            @db.read_transaction
            async def find(tx, head=head):
                return await store.find_for_heads(tx, [head])

            began = time.perf_counter()
            found, incomplete = await find()
            finds.append((time.perf_counter() - began) * 1000)
            began = time.perf_counter()
            complete = [] if head in incomplete else [head]
            done = await store.write_found(db, found, replace_for_heads=complete)
            writes.append((time.perf_counter() - began) * 1000)
            began = time.perf_counter()
            if found.documents or DerivedRegistry.documents:
                await written.store_found(db, found, replace_for_heads=complete)
            documents.append((time.perf_counter() - began) * 1000)
            news.append(done["new"]), rows.append(found.rows)
        print(f"{args.backend} | derived, one head with a {kind} | n {len(finds)} | find ms {said(finds)} | "
              f"write and sum up ms {said(writes)} | derived documents' records ms {said(documents)} | "
              f"rows found median {statistics.median(rows):.0f} most {max(rows)}; justifications new median {statistics.median(news):.0f} most {max(news)}")  # fmt: skip
    print(f"  after: {await counts()}")
    await storage.setup.disconnect()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("what", choices=["route", "near", "judge", "judgements", "learn", "rebuild", "refresh", "derived"])
    parser.add_argument("backend", choices=["memgraph", "neo4j"])
    parser.add_argument("url")
    parser.add_argument("part", nargs="?", default="actual")
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--times", type=int, default=6)
    parser.add_argument("--sample", type=int, default=20)
    parser.add_argument("--no-actual", action="store_true", help="without the profile who_met: the part actual idle")
    args = parser.parse_args()
    if args.no_actual:
        del PROFILES["who_met"]
    if args.part == "all":
        args.part = None
    if not args.url.endswith((":7716", ":7717")):
        sys.exit("Only the scratch worlds for comparison: :7716 (Memgraph) and :7717 (Neo4j)")
    asyncio.run(globals()[args.what](args))


main()
