"""Step 8.4 of implementation_docs/spaces-and-comparison-plan.md, measured: what reading a person's judgements (an
`Expectation` of `pangloss-library`) costs a rebuild of each graph part, and how far it moves who is nearest whom.

On the planted world for comparison (`planted.py --compared`), in a scratch database, never :7687 or :7688:

    docker run -d --name pangloss-memgraph-weighted -p 7731:7687 -e MEMGRAPH_USER=test -e MEMGRAPH_PASSWORD=test \
        memgraph/memgraph-mage:3.14.0 --storage-properties-on-edges=true
    docker run -d --name pangloss-neo4j-weighted -p 7732:7687 -e NEO4J_AUTH=neo4j/test-password \
        -e NEO4J_server_memory_heap_max__size=4g -e NEO4J_server_memory_pagecache_size=1g neo4j:2026.10.1
    uv run python notes/similarity-evaluation/planted.py write DIR --compared --people 8000
    uv run python notes/similarity-evaluation/planted.py load DIR memgraph bolt://localhost:7731 --compared
    uv run python notes/similarity-evaluation/weighted_joins.py plant memgraph bolt://localhost:7731 [--share 0.5]
    uv run python notes/similarity-evaluation/weighted_joins.py measure memgraph bolt://localhost:7731 [--runs 2]

(What it printed, 2026-12-01: `weighted_joins_memgraph.txt`, `--runs 3`; `weighted_joins_neo4j.txt`, `--runs 1`.)

`plant`: a judgement (`StatementExpectation`, written through the models as a person's would be) of a share of the
statements an expectation may be of: those the walk says are denied or lean against, and those that are prescribed
and lean for; the step drawn evenly from the five, by a seed.

`measure`: each part's rebuild without writing (the whole graph read, `load_all`, and the maths, `maths.rebuild`:
writing the vectors is the same with and without), `--runs` times each, without the lookup (as before 8.4:
`judged.judgeable` emptied) and with it; then, of the vectors in memory, how many people's ten nearest people change;
then a refresh's reading and maths (no writing) for one head that holds a judged statement, 20 heads.
"""

import argparse
import asyncio
import random
import statistics
import sys
import time
import types
import typing
from pathlib import Path

HERE = Path(__file__).resolve().parent
APPS = ["pangloss_dates", "pangloss_derived", "pangloss_library", "pangloss_criteria", "pangloss_vectors", "pangloss_fastrp"]  # fmt: skip
PROFILES = {"default": {"graph": 1, "class": 0.1}, "who_met": {"actual": 1, "class": 0.1}}  # fmt: skip
STEPS = ("impossible", "unlikely", "possible", "likely", "expected")


def planted_script() -> typing.Any:
    source = (HERE / "planted.py").read_text(encoding="utf-8").replace("\nmain()\n", "\n")
    module = types.ModuleType("planted_script")
    exec(compile(source, "planted.py", "exec"), module.__dict__)
    module.COMPARED = module.DATED = True
    return module


async def connect(args: argparse.Namespace, apps: list[str]) -> typing.Any:
    import neo4j
    import pangloss_core.settings as core_settings
    from pangloss_core import storage_of
    from pangloss_testing.similar_models import declare

    script = planted_script()
    core_settings.configure(script.settings(args.backend, args.url, apps, {"VECTORS_PROFILES": PROFILES}))
    storage = storage_of()
    storage.setup.create_database(core_settings.SETTINGS)
    await storage.setup.connect()
    declare(dated=True, compared=True, expected=True)
    await storage.setup.setup_database()
    with neo4j.GraphDatabase.driver(args.url, auth=script.AUTH[args.backend]) as driver:
        driver.execute_query("MERGE (:PGUser {username: $name})", name=script.USER)
    from pangloss_users import current_request_username

    current_request_username.set(script.USER)
    return storage


async def candidates() -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """The statements an expectation may be of, as `(id, class)`: denied (or leaning against), and prescribed"""
    from pangloss_core import backend
    from pangloss_library.absences import denied, statement_classes
    from pangloss_library.expectations import Stored, stored_path
    from pangloss_models import spaces

    classes = sorted(statement_classes())
    database = backend.current().database()
    path = backend.current().dialect.meta_property("n", "path")

    @database.read_transaction
    async def read(tx: typing.Any) -> list[dict]:
        result = await tx.run(
            f"MATCH (n:PGIndexableNode) WHERE n.type IN $types AND n.head_node_id IS NOT NULL "
            f"RETURN n.id AS id, n.type AS type, {path} AS path",
            types=classes,
        )
        return [dict(row) async for row in result]

    negatives, prescribed = [], []
    for row in await read():
        entries = stored_path(row["path"])
        if not any(e.get("kind") == "space" for e in entries):
            continue
        node = Stored(str(row["id"]), row["type"], None, entries)
        said = spaces.signature(entries)
        if denied(node):
            negatives.append((node.id, node.type))
        elif said.fit == spaces.PRESCRIBES and said.veridical == 0 and said.lean == "for":
            prescribed.append((node.id, node.type))
    return negatives, prescribed


async def plant(args: argparse.Namespace) -> None:
    storage = await connect(args, APPS[:4])
    from pangloss_models import ModelRegistry

    model = ModelRegistry._model_dict["StatementExpectation"]
    negatives, prescribed = await candidates()
    chosen = random.Random(args.seed)
    picked = [s for s in negatives if chosen.random() < args.share] + [
        s for s in prescribed if chosen.random() < args.share
    ]
    print(f"# plant, {args.backend} ({args.url}): {len(negatives):,} denied or leaning against, "
          f"{len(prescribed):,} prescribed; judging {len(picked):,} (share {args.share})")  # fmt: skip
    began = time.perf_counter()
    for n, (id, type_name) in enumerate(picked):
        await model.Create(
            label=f"Judged {n}",
            statement={"type": type_name, "id": id},
            grounds=[],
            how_expected=chosen.choice(STEPS),
        ).save()
        if (n + 1) % 500 == 0:
            print(f"  {n + 1:,} in {time.perf_counter() - began:.0f} s", flush=True)
    print(f"wrote {len(picked):,} judgements in {time.perf_counter() - began:.0f} s")
    await storage.setup.disconnect()


def nearest_ten(matrix: typing.Any) -> typing.Any:
    import numpy as np

    out = np.zeros((len(matrix), 10), dtype=np.int64)
    for start in range(0, len(matrix), 2000):
        scores = matrix[start : start + 2000] @ matrix.T
        scores[np.arange(len(scores)), np.arange(start, start + len(scores))] = -2.0
        top = np.argpartition(-scores, 10, axis=1)[:, :10]
        order = np.argsort(-np.take_along_axis(scores, top, axis=1), axis=1)
        out[start : start + len(scores)] = np.take_along_axis(top, order, axis=1)
    return out


async def measure(args: argparse.Namespace) -> None:
    import numpy as np
    from pangloss_fastrp import judged, maths
    from pangloss_fastrp.cypher_reader import load_all
    from pangloss_fastrp.maps import graph_maps
    from pangloss_fastrp.part import walk_of

    storage = await connect(args, APPS)
    graph = graph_maps()
    lookup = judged.judgeable

    print(f"# measure, {args.backend} ({args.url}); seconds, the median of {args.runs} (each run: read, maths)")
    vectors: dict[tuple[str, str], dict[str, typing.Any]] = {}
    named: dict[str, set[str]] = {}
    from pangloss_fastrp.judged import steps_of
    from pangloss_core import backend

    @backend.current().database().read_transaction
    async def every_judged(tx: typing.Any) -> dict[str, str]:
        return await steps_of(tx, None, graph.sees)

    judged_ids = set(await every_judged())
    print(f"  {len(judged_ids):,} statements judged")
    for part, walked in (("graph", False), ("actual", True)):
        for mode in ("without", "with"):
            judged.judgeable = lookup if mode == "with" else (lambda: frozenset())
            reads, sums = [], []
            for _ in range(args.runs):
                began = time.perf_counter()
                reader = await load_all(graph, walk=walk_of(graph, walked))
                read = time.perf_counter() - began
                found = await asyncio.to_thread(maths.rebuild, reader, graph)
                reads.append(read)
                sums.append(time.perf_counter() - began - read)
            weighed = sum(1 for n in reader.node.values() if n.weight != 1.0)
            out = sum(1 for n in reader.node.values() if n.weight == 0.0)
            print(f"  {part:<7}{mode:<8} read {statistics.median(reads):6.1f} ({', '.join(f'{r:.1f}' for r in reads)}), "
                  f"maths {statistics.median(sums):5.1f}; {len(reader.node):,} nodes, {weighed:,} not at weight 1 "
                  f"({out:,} at 0); {len(found):,} vectors", flush=True)  # fmt: skip
            people = {n.id for n in reader.node.values() if n.type == "Person"}
            vectors[(part, mode)] = {i: v for i, v in found.items() if i in people}
            if mode == "with":
                # (the people a statement weighed otherwise than before names: by its edges, or one wrapper on)
                changed = {n.id for n in reader.node.values() if n.weight != 1.0}
                if part == "actual":
                    changed = {i for i in changed if i in judged_ids}
                near = set()
                for i in changed:
                    for e in reader.out.get(i, []):
                        near.add(e.target)
                        near |= {f.target for f in reader.out.get(e.target, [])}
                named[part] = near & people

    judged.judgeable = lookup

    print("\nThe ten nearest people of a person, without the judgements against with them")
    for part in ("graph", "actual"):
        before, after = vectors[(part, "without")], vectors[(part, "with")]
        people = sorted(set(before) & set(after))
        rows = {
            mode: np.stack([np.asarray(v[i]) / (np.linalg.norm(v[i]) or 1.0) for i in people])
            for mode, v in (("without", before), ("with", after))
        }
        tens = {mode: nearest_ten(m) for mode, m in rows.items()}
        same = np.array([len(set(a) & set(b)) for a, b in zip(tens["without"], tens["with"], strict=True)])
        touched = np.array([i in named[part] for i in people])
        print(f"  {part:<7} {len(people):,} people ({len(set(before) ^ set(after)):,} with a vector in one only): "
              f"ten unchanged {np.mean(same == 10):.3f}, some changed {np.mean(same < 10):.3f} "
              f"({int(np.sum(same < 10)):,}), shared {same.mean() / 10:.3f}; nearest one the same "
              f"{np.mean(tens['without'][:, 0] == tens['with'][:, 0]):.3f}")  # fmt: skip
        for label, mask in (("named by a statement weighed otherwise", touched), ("named by none", ~touched)):
            print(f"    {label:<40}{int(mask.sum()):>7,}: ten unchanged {np.mean(same[mask] == 10):.3f}, "
                  f"shared {same[mask].mean() / 10:.3f}")  # fmt: skip
    await refreshes(graph, judged_ids, args.runs)
    await storage.setup.disconnect()


async def refreshes(graph: typing.Any, judged_ids: set[str], runs: int) -> None:
    """What a refresh reads and computes (no writing) for one head that holds a judged statement, alone, without and
    with the lookup: 20 heads, each `runs` times, the median"""
    from pangloss_core import backend
    from pangloss_fastrp import judged, maths
    from pangloss_fastrp.cypher_reader import reading
    from pangloss_fastrp.part import changed_stops, walk_of

    @backend.current().database().read_transaction
    async def heads_of(tx: typing.Any) -> list[str]:
        result = await tx.run(
            "UNWIND $ids AS id MATCH (n:PGIndexableNode {id: id}) RETURN DISTINCT n.head_node_id AS head",
            ids=sorted(judged_ids),
        )
        return sorted([row["head"] async for row in result])

    heads = random.Random(2).sample(await heads_of(), 20)
    lookup = judged.judgeable
    print("\nA refresh of one head that holds a judged statement (read and maths, no writing; 20 heads, median, p90)")
    for part, walked in (("graph", False), ("actual", True)):
        for mode in ("without", "with"):
            judged.judgeable = lookup if mode == "with" else (lambda: frozenset())
            times = []
            for head in heads:
                for _ in range(runs):
                    began = time.perf_counter()
                    await reading(
                        graph,
                        lambda r, head=head: maths.refresh(r, graph, changed_stops(r, graph, [head]), 50_000),
                        walk=walk_of(graph, walked),
                    )
                    times.append(time.perf_counter() - began)
            times.sort()
            print(f"  {part:<7}{mode:<8} {statistics.median(times) * 1000:7.0f} ms, p90 "
                  f"{times[int(len(times) * 0.9)] * 1000:.0f} ms")  # fmt: skip
    judged.judgeable = lookup


def main() -> None:
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("plant", "measure"):
        command = commands.add_parser(name)
        command.add_argument("backend", choices=["memgraph", "neo4j"])
        command.add_argument("url")
        command.add_argument("--seed", type=int, default=1)
        command.add_argument("--share", type=float, default=0.5)
        command.add_argument("--runs", type=int, default=2)
    args = parser.parse_args()
    if args.url.endswith((":7687", ":7688")):
        sys.exit("Not the tests' database nor the demo's: a scratch one")
    asyncio.run(plant(args) if args.command == "plant" else measure(args))


main()
