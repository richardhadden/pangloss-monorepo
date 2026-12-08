"""The same as measure.py, on a scratch Neo4j at 7735 holding the 100,000 people of the fulltext world (copied from the
scratch Memgraph by id, label and type) and 100,000 documents: the kit's page by the labels (`toLower(n.label)`) against
Neo4j's own text of the newest first (`pangloss_neo4j.databases.neo4j.queries.plain_page`).

The container was made for this and removed after (2026-12-08). To make it again:

    docker run -d --name pangloss-neo4j-listorder -p 7735:7687 -e NEO4J_AUTH=neo4j/test-password \
        -e NEO4J_server_memory_heap_max__size=2g -e NEO4J_server_memory_pagecache_size=512m neo4j:2026.10.1
    docker start pangloss-memgraph-fulltext
    .venv/bin/python notes/list-order/load_neo4j.py
    .venv/bin/python -W ignore notes/list-order/measure_neo4j.py 2>/dev/null
"""

import statistics
import time

from neo4j import GraphDatabase

from pangloss_cypher import list_query
from pangloss_neo4j.databases.neo4j.dialect import Neo4jDialect
from pangloss_neo4j.databases.neo4j.queries import plain_page

driver = GraphDatabase.driver("bolt://localhost:7735", auth=("neo4j", "test-password"))
d = Neo4jDialect()


class Person:
    __metatype__ = "Entity"


Person.__name__ = "Person"

QUERIES = {
    "newest first (today's default)": plain_page(Person) + list_query._plain_items(d),
    "by label (built)": list_query._ordered_page(d, Person, "label", used_only=False) + list_query._plain_items(d),
    "recent (as it is)": list_query._ordered_page(d, Person, "recent", used_only=False) + list_query._plain_items(d),
}


def timed(query, page):
    params = {"node_type": "Person", "page_number": page, "page_size": 50, "published": None,
              "review_status": None, "see_unpublished": False}
    times, first = [], None
    for _ in range(8):
        t = time.perf_counter()
        with driver.session() as s:
            rows = list(s.run(query, **params))
        times.append((time.perf_counter() - t) * 1000)
        if first is None and rows:
            first = [r["label"] for r in rows[0][0]["results"][:3]], rows[0][0]["count"]
    return statistics.median(times[1:]), first


if __name__ == "__main__":
    for name, query in QUERIES.items():
        for page in (1, 1000):
            ms, first = timed(query, page)
            print(f"| {name} | page {page} | {ms:.0f} ms | {first}")
