"""Measures on a scratch Memgraph (:7730): the cluster's claims query (before/after wrappers), reconcile's reasons
query, search everything's _survivor, read_labels. Builds a made-up world of some tens of thousands of nodes.

    docker run -d --name pangloss-scratch-measure -p 7730:7687 -e MEMGRAPH_USER=test -e MEMGRAPH_PASSWORD=test \
        memgraph/memgraph-mage:3.15.0 --storage-properties-on-edges=true
    git show 91b6ec6b:packages/pangloss-library/src/pangloss_library/clusters.py > /tmp/measure/old_clusters.py
    cd /tmp && <repo>/.venv/bin/python -I <this file> 20000 --build     # (without --build: measures again)

(2026-12-17, round ten; the results are in measure_round_ten.txt; the container was removed after)"""

import asyncio
import random
import sys
import time
import typing
from typing import Annotated

import pydantic
from annotated_types import MaxLen, MinLen
from pydantic import AnyHttpUrl

from pangloss_core import BaseSettings
from pangloss_core import settings as core_settings
from pangloss_memgraph.databases.memgraph import database as database_module
from pangloss_memgraph.databases.memgraph.initialise_database import initialise_database
from pangloss_memgraph.databases.memgraph.settings import MemgraphDatabaseSettings

PEOPLE = int(sys.argv[1]) if len(sys.argv) > 1 else 20000
FACTOIDS = PEOPLE // 2
ALIASES = PEOPLE // 10
MERGES = 100
BUILD = "--build" in sys.argv

Settings = pydantic.create_model(
    "Settings",
    __base__=BaseSettings[MemgraphDatabaseSettings],
    PROJECT_NAME=(str, "Measure"),
    BACKEND_CORS_ORIGINS=(list[typing.Any], []),
    INSTALLED_APPS=(list[str], []),
    STORAGE=(str | None, "pangloss_memgraph:storage"),
    DATABASE=(
        MemgraphDatabaseSettings,
        MemgraphDatabaseSettings(
            DB_URL="bolt://localhost:7730", DB_USERNAME="test", DB_PASSWORD="test", DATABASE_NAME="memgraph"
        ),
    ),
    INTERFACE_LANGUAGES=(list[str], []),
    DEFAULT_INTERFACE_LANGUAGE=(str, "en"),
    AUTHJWT_SECRET_KEY=(str, "a secret for measuring, of a decent length"),
    ENTITY_BASE_URL=(AnyHttpUrl, AnyHttpUrl("http://test.com/")),
    SLOW_QUERY_MS=(int, 100000),
)


def models():
    import pangloss_library.models  # noqa: F401
    from pangloss_library.identity import IdentityClaim
    from pangloss_models import Document, Entity, ReifiedRelation, initialise

    class Person(Entity):
        pass

    class Place(Entity):
        pass

    class InRole[T](ReifiedRelation[T]):
        role: str = ""

    class Alias(Document):
        entities: Annotated[list[Person | InRole[Person]], MinLen(2), MaxLen(2), IdentityClaim()]

    class Factoid(Document):
        people: list[Person]
        place: list[Place]

    initialise()
    return Person, Place, Alias, Factoid


async def gather(make, n, at_once=16):
    sem = asyncio.Semaphore(at_once)
    out = [None] * n

    async def one(i):
        async with sem:
            out[i] = await make(i)

    await asyncio.gather(*(one(i) for i in range(n)))
    return out


def ref(t, id):
    return {"type": t, "id": id}


async def timed(label, coro_factory, times=5):
    took = []
    for _ in range(times):
        began = time.perf_counter()
        await coro_factory()
        took.append((time.perf_counter() - began) * 1000)
    took.sort()
    print(f"{label}: median {took[len(took) // 2]:.1f} ms (min {took[0]:.1f}, max {took[-1]:.1f})", flush=True)


async def profile(database, query, **params):
    driver = await database.ensure_driver()
    async with driver.session() as s:
        result = await s.run("PROFILE " + query, **params)
        rows = await result.data()
    for row in rows:
        print("   ", row.get("OPERATOR"), "hits", row.get("ACTUAL HITS"), "time", row.get("ABSOLUTE TIME"))


async def main():
    settings = Settings()
    core_settings.configure(settings)
    database = database_module.Database(settings=settings)
    database_module.install(database)
    Person, Place, Alias, Factoid = models()
    driver = await database.ensure_driver()

    async def run(q, **p):
        async with driver.session() as s:
            return await (await s.run(q, **p)).data()

    if BUILD:
        await run("MATCH (n) DETACH DELETE n")
        await initialise_database(database)
        await run("MERGE (:PGUser {username: 'pangloss_default_user'})")
        began = time.perf_counter()
        people = await gather(lambda i: Person.Create(label=f"Name{i} Smith").save(), PEOPLE)
        places = await gather(lambda i: Place.Create(label=f"Place{i}").save(), 50)
        print(f"entities {time.perf_counter() - began:.0f} s", flush=True)
        rnd = random.Random(1)

        def factoid(i):
            a, b = rnd.sample(people, 2)
            # (place 0 a hub, named by every fifth factoid; person 0 named by every tenth)
            place = places[0] if i % 5 == 0 else rnd.choice(places)
            if i % 10 == 0:
                a = people[0]
            return Factoid.Create(
                label=f"F{i}", people=[ref("Person", a.id), ref("Person", b.id)], place=[ref("Place", place.id)]
            ).save(published=True)

        await gather(factoid, FACTOIDS)
        print(f"factoids {time.perf_counter() - began:.0f} s", flush=True)

        def alias(i):
            a, b = people[2 * i + 1], people[2 * i + 2]
            ea = ref("Person", a.id) if i % 2 else {"type": "InRole", "role": "r", "target": [ref("Person", a.id)]}
            eb = {"type": "InRole", "role": "r", "target": [ref("Person", b.id)]} if i % 3 else ref("Person", b.id)
            return Alias.Create(label=f"A{i}", entities=[ea, eb]).save(published=True)

        await gather(alias, ALIASES)
        # (chains: alias between i and i+1 for the first 50, so a cluster of 50)
        await gather(
            lambda i: Alias.Create(
                label=f"chain{i}", entities=[ref("Person", people[i + 5000].id),
                                             {"type": "InRole", "target": [ref("Person", people[i + 5001].id)]}]
            ).save(published=True),
            50,
        )
        print(f"aliases {time.perf_counter() - began:.0f} s", flush=True)
        for i in range(MERGES):
            await Person.merge(absorb=people[PEOPLE - 1 - i].id, into=people[PEOPLE - 1 - MERGES - i].id)
        print(f"merges {time.perf_counter() - began:.0f} s", flush=True)
    counts = await run("MATCH (n) RETURN count(n) AS nodes")
    edges = await run("MATCH ()-[e]->() RETURN count(e) AS edges")
    print("nodes", counts[0]["nodes"], "edges", edges[0]["edges"], flush=True)

    ids = {
        r["label"]: r["id"]
        for r in await run("MATCH (n:Person) WHERE n.label IN $l RETURN n.label AS label, n.id AS id",
                           l=["Name0 Smith", "Name1 Smith", "Name2 Smith", "Name5000 Smith", "Name5025 Smith", "Name7 Smith"])
    }
    place0 = (await run("MATCH (n:Place {label: 'Place0'}) RETURN n.id AS id"))[0]["id"]

    # --- cluster
    from pangloss_library import clusters
    from pangloss_cypher.transactions import read_transaction

    new_query = clusters._claims_query(sorted({n for v in clusters.claim_fields().values() for n in v}))
    sys.path.insert(0, '/tmp/measure')
    import old_clusters
    old_query = old_clusters._claims_query(sorted({n for v in clusters.claim_fields().values() for n in v}))

    for name, q in (("cluster claims query, before (straight edges only)", old_query),
                    ("cluster claims query, after (through wrappers)", new_query)):
        for who in ("Name1 Smith", "Name5025 Smith"):
            @read_transaction
            async def read(tx, q=q, who=who):
                return await (await tx.run(q, ids=[ids[who]], see_unpublished=True)).data()

            rows = await read()
            await timed(f"{name}, {who} ({len(rows)} rows)", read, 20)
        print("  PROFILE, Name5025 Smith:")
        await profile(database, q, ids=[ids["Name5025 Smith"]], see_unpublished=True)

    async def whole(who):
        return await clusters.cluster(ids[who])

    for who in ("Name1 Smith", "Name5000 Smith"):
        found = await whole(who)
        await timed(f"cluster() whole, {who} (size {found.size})", lambda who=who: whole(who), 5)

    # --- reconcile reasons
    from pangloss_core import backend
    from pangloss_reconcile.reasons import _query

    reasons = _query(backend.current().fragments)
    candidates = [ids["Name0 Smith"], ids["Name1 Smith"], ids["Name7 Smith"]]
    for label, entities in (("hub place (~%d documents) and a person" % (FACTOIDS // 5), [place0, ids["Name2 Smith"]]),
                            ("hub person as entity", [ids["Name0 Smith"]])):
        @read_transaction
        async def rs(tx, entities=entities):
            return await (await tx.run(reasons, candidates=candidates, entities=entities, own="none",
                                       see_unpublished=True)).data()

        rows = await rs()
        await timed(f"reasons, {label}: {len(rows)} rows", rs, 10)
        print("  PROFILE:")
        await profile(database, reasons, candidates=candidates, entities=entities, own="none", see_unpublished=True)

    # --- search everything
    from pangloss_cypher import read_functions

    async def everything(words="smith", labels=None):
        return await read_functions.search_everything(words, labels, [], 1, 25)

    for words, labels in (("smith", None), ("smith", ["Person"]), ("name19950", None)):
        res = await everything(words, labels)
        await timed(f"search everything {words!r} labels={labels}: count {res.count}", lambda w=words, l=labels: everything(w, l), 5)
    from pangloss_cypher.autocomplete_query import search_everything_query
    from pangloss_cypher.transactions import dialect

    q = search_everything_query(dialect())
    params = dict(patterns=dialect().search_patterns("smith"), labels=["Person"], excluded=[], documents_only=False,
                  see_unpublished=True, limit=10000, page=1, page_size=25)
    print("  PROFILE search everything 'smith' Person:")
    await profile(database, q, **params)
    without = q.replace(q[q.index("    CALL (n) {"):q.index("    WITH n AS hit, found")], "    WITH n, n AS found\n")
    driver2 = await database.ensure_driver()

    async def plain(query):
        async with driver2.session() as s:
            return await (await s.run(query, **params)).data()

    await timed("  the same query as text, with _survivor", lambda: plain(q), 5)
    await timed("  the same query as text, _survivor taken out", lambda: plain(without), 5)

    # --- read_labels
    from pangloss_cypher.write_functions import read_labels

    some = list(ids.values())
    await timed("read_labels of 6 ids", lambda: read_labels(some), 20)
    print("  PROFILE read_labels:")
    await profile(database, "UNWIND $ids AS id MATCH (node:PGIndexableNode {id: id}) RETURN node.id AS id, node.label AS label", ids=some)
    await database.close()


OLD_CLAIMS_QUERY = """
    UNWIND $ids AS id
    MATCH (named:PGIndexableNode {id: id})<-[edge:`entities`|`target`]-(claim)
    WHERE NOT coalesce(edge.reverse, false)
    MATCH (claim)-[other_edge:`entities`|`target`]->(other:Entity)
    WHERE type(other_edge) = type(edge) AND NOT coalesce(other_edge.reverse, false) AND other.id <> id
          AND other.deleted IS NULL
    OPTIONAL MATCH (head:HeadNode {id: claim.head_node_id})
    WITH id, claim, type(edge) AS field, other, coalesce(head, claim) AS top
    WHERE top.deleted IS NULL
    RETURN DISTINCT id AS named, field, claim.id AS claim, claim.type AS claim_type, other.id AS other
"""

asyncio.run(main())
