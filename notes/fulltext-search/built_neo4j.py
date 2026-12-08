"""`built.py`, on Neo4j: the list's search and autocomplete of a class with search text (the queries the kit makes for
Neo4j, imported) against the same searches of labels alone, for the eight cases of `built.py`.

The world: the 100,000 people of `load.py`, copied from the scratch Memgraph with what the build stores on them (id,
label, type, `search_folded`, `search_arriving`; `search_public` left null, as where everything is published), and
100,000 factoids (labels only), 200,000 nodes; Pangloss's indexes of ids, and the full-text indexes `label_text` (on
`label`) and `search_text` (on `search_folded` and `search_arriving`), both with the analyzer `standard-folding`, as
`pangloss_neo4j` makes them. The namings and identifications are not copied: the searches read what the worker wrote
on the people, never the nodes that said it. Median of three runs after a first.

The container is made for this and removed after (2026-12-08). To make it again:

    docker run -d --name pangloss-neo4j-fulltext -p 7736:7687 -e NEO4J_AUTH=neo4j/test-password \
        -e NEO4J_server_memory_heap_max__size=2g -e NEO4J_server_memory_pagecache_size=512m neo4j:2026.10.1
    docker start pangloss-memgraph-fulltext            # loaded by load.py, made what the build stores by built.py prepare
    .venv/bin/python notes/fulltext-search/built_neo4j.py load
    .venv/bin/python -W ignore notes/fulltext-search/built_neo4j.py 2>/dev/null
"""

import json
import statistics
import sys
import time

from neo4j import GraphDatabase

from pangloss_cypher.autocomplete_query import autocomplete_query, autocomplete_text_query
from pangloss_cypher.list_query import search_list_query
from pangloss_neo4j.databases.neo4j.dialect import Neo4jDialect

memgraph = GraphDatabase.driver("bolt://localhost:7710", auth=("test", "test"))
driver = GraphDatabase.driver("bolt://localhost:7736", auth=("neo4j", "test-password"))
d = Neo4jDialect()
LIMIT = 100_000


def load():
    t = time.time()
    with memgraph.session() as s:
        people = s.run(
            "MATCH (p:Person) RETURN p.id AS id, p.label AS label, p.type AS type, "
            "p.search_folded AS search_folded, p.search_arriving AS search_arriving"
        ).data()
    print(len(people), "people read", time.time() - t)
    with driver.session() as s:
        for q in [
            "CREATE INDEX head_id IF NOT EXISTS FOR (h:HeadNode) ON (h.id)",
            "CREATE INDEX node_id IF NOT EXISTS FOR (h:PGIndexableNode) ON (h.id)",
            "CREATE INDEX node_head IF NOT EXISTS FOR (h:PGIndexableNode) ON (h.head_node_id)",
            "CREATE INDEX person IF NOT EXISTS FOR (h:Person) ON (h.id)",
            # (as `pangloss_neo4j`'s `initialise_database` and migration 0010 do: without the key `search_public`, which
            # no node here has, autocomplete was planned again at every run, 19-26 ms in place of 5-9. 2026-12-08)
            "CALL db.createProperty('search_public')",
            "CALL db.createProperty('label_folded')",
        ]:
            s.run(q).consume()
        for i in range(0, len(people), 10_000):
            rows = [{k: v for k, v in row.items() if v is not None} for row in people[i : i + 10_000]]
            s.run(
                "UNWIND $rows AS r CREATE (p:Person:Entity:HeadNode:PGIndexableNode) SET p = r, "
                "p.label_folded = toLower(r.label)",
                rows=rows,
            ).consume()
            s.run(
                "UNWIND range($a, $b) AS k CREATE (f:Factoid:Document:HeadNode:PGIndexableNode "
                "{id: 'f' + toString(k), label: 'Factoid ' + toString(k), label_folded: 'factoid ' + toString(k), "
                "type: 'Factoid', published: true})",
                a=i,
                b=i + 9_999,
            ).consume()
        for name, properties in (("label_text", "n.label"), ("search_text", "n.search_folded, n.search_arriving")):
            s.run(
                f"CREATE FULLTEXT INDEX {name} IF NOT EXISTS FOR (n:PGIndexableNode) ON EACH [{properties}] "
                "OPTIONS {indexConfig: {`fulltext.analyzer`: 'standard-folding'}}"
            ).consume()
        s.run("CALL db.awaitIndexes(600)").consume()
        print(s.run("MATCH (x) RETURN count(x) AS nodes").single(), time.time() - t)


QUERIES = {
    "list, labels only": (search_list_query(d), "patterns"),
    "list, labels and text (built)": (search_list_query(d, text=True), "terms"),
    "autocomplete, labels only": (autocomplete_query(d), "patterns"),
    "autocomplete, labels and text (built)": (autocomplete_text_query(d), "terms"),
}


def timed(query, kind, typed, see_unpublished=False):
    terms = d.search_terms(typed)
    params = {
        "node_type": "Person",
        "labels": ["Person"],
        "page_number": 1,
        "page": 1,
        "page_size": 50,
        "limit": LIMIT,
        "published": None,
        "review_status": None,
        "see_unpublished": see_unpublished,
        "start": d.autocomplete_start(typed),
    }
    if kind == "patterns":
        params["patterns"] = [t["pattern"] for t in terms]
    else:
        params["terms"] = terms
    times = []
    count = None
    for _ in range(4):
        t = time.perf_counter()
        with driver.session() as s:
            rows = list(s.run(query, **params))
        times.append((time.perf_counter() - t) * 1000)
        count = rows[0][0]["count"] if rows else 0
    return statistics.median(times[1:]), count


def table():
    sample = json.load(open("notes/fulltext-search/sample.json"))
    person = sample["people"][150]
    naming = next(n for n in sample["namings"] if n["fam"].endswith("ius"))
    hot = sample["hot"]
    common = sample["top_first"][0]
    cases = {
        "a surname as in the label (rare)": [person["sur"]],
        "a spelling only a naming has (rare)": [naming["fam"]],
        "the commonest first name": [common],
        "the commonest name's variant (only in namings)": [common + "us"],
        "label word + naming-only word, one person": [naming["label"].split()[0], naming["fam"]],
        "a variant of the most named person": [hot["first"] + "us", hot["sur"]],
        "three letters, in very many words": ["ber"],
        "two short pieces": ["ka", "ius"],
    }
    print("| Case | " + " | ".join(QUERIES) + " |")
    print("|---|" + "---|" * len(QUERIES))
    for title, typed in cases.items():
        cells = []
        for query, kind in QUERIES.values():
            try:
                ms, count = timed(query, kind, " ".join(typed))
                cells.append(f"{ms:.0f} ms, {count:,}")
            except Exception as e:  # noqa: BLE001
                cells.append("error: " + str(e).split("message: ")[-1][:80])
            print("   ", cells[-1], flush=True)
        print(f"| {title} (`{' '.join(typed)}`) | " + " | ".join(cells) + " |", flush=True)


if __name__ == "__main__":
    if sys.argv[1:] == ["load"]:
        load()
    else:
        table()
