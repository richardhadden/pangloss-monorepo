"""The order of a plain list by the labels (implementation_docs/large-data.md, "The order of a plain list"), measured on
the made-up world of notes/fulltext-search/load.py (100,000 people among 800,000 nodes, on the scratch Memgraph at
7710): the kit's query of a page of people by the labels against its query of the newest first, page 1 and page 1,000,
with the variants tried.

    docker start pangloss-memgraph-fulltext
    .venv/bin/python notes/list-order/measure.py
"""

import statistics
import sys
import time

from neo4j import GraphDatabase

from pangloss_cypher import list_query
from pangloss_memgraph.databases.memgraph.dialect import MemgraphDialect

URL = "bolt://localhost:7710"
driver = GraphDatabase.driver(URL, auth=("test", "test"))
d = MemgraphDialect()


class Person:
    __metatype__ = "Entity"


Person.__name__ = "Person"


def kit(order):
    page = (
        list_query._plain_page()
        if order == "newest"
        else list_query._ordered_page(d, Person, order, used_only=False)
    )
    return page + list_query._plain_items(d)


# (the variants tried: the order by `SKIP`/`LIMIT` after a count, as the plain page is; the ids and labels sorted and
# only the page's nodes read)
SKIP_LIMIT = (
    """
    MATCH (n:Person)
    OPTIONAL MATCH (counted_head:HeadNode {id: n.head_node_id})
    WITH n, counted_head
    WHERE NOT coalesce(n.deleted, false) AND n.merged_into IS NULL
    WITH count(n) AS total
    MATCH (n:Person)
    OPTIONAL MATCH (listed_head:HeadNode {id: n.head_node_id})
    WITH n, total, listed_head
    WHERE NOT coalesce(n.deleted, false) AND n.merged_into IS NULL
    WITH n, total
    ORDER BY n.label_folded IS NULL, n.label_folded, n.id
    SKIP ($page_number - 1) * $page_size
    LIMIT $page_size
"""
    + list_query._plain_items(d)
)

SORT_ONLY = """
    MATCH (n:Person)
    WITH n ORDER BY n.label_folded, n.id
    WITH collect(n) AS listed
    RETURN size(listed)
"""

SCAN_ONLY = """
    MATCH (n:Person)
    WITH collect(n) AS listed
    RETURN size(listed)
"""

QUERIES = {
    "newest first (today's default)": kit("newest"),
    "by label (built)": kit("label"),
    "by label, SKIP/LIMIT (tried)": SKIP_LIMIT,
    "recent (as it is)": kit("recent"),
    "the sort alone": SORT_ONLY,
    "the scan alone": SCAN_ONLY,
}


def timed(query, page):
    params = {
        "node_type": "Person",
        "page_number": page,
        "page_size": 50,
        "published": None,
        "review_status": None,
        "see_unpublished": False,
    }
    times = []
    first = None
    for _ in range(8):
        t = time.perf_counter()
        with driver.session() as s:
            rows = list(s.run(query, **params))
        times.append((time.perf_counter() - t) * 1000)
        if first is None and rows and isinstance(rows[0][0], dict):
            first = [r["label"] for r in rows[0][0]["results"][:3]], rows[0][0]["count"]
    return statistics.median(times[1:]), first


if __name__ == "__main__":
    if "--print" in sys.argv:
        print(kit("label"))
        sys.exit()
    for name, query in QUERIES.items():
        for page in (1, 1000):
            ms, first = timed(query, page)
            print(f"| {name} | page {page} | {ms:.0f} ms | {first}")
