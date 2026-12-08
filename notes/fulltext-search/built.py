"""Step 4 of implementation_docs/search-text.md, measured: the list's search of a class with search text (the query the
kit makes for Memgraph, imported) against the search of labels alone (today's query, the same), for the eight cases
of `measure.py`, on the made-up world of `load.py` (run that first: it takes under a minute).

`prepare` makes that world what the build stores: a person's `search_folded` is the words of its aliases (not its
label); `search_arriving` the words its namings and identifications give (sorted, distinct, as the worker writes it);
no `search_folded` on a naming or an identification (in the build they say text of the person and have none of their
own); the index `label_text` on `label_folded`, and `search_text` on `search_folded` and `search_arriving`.

    .venv/bin/python notes/fulltext-search/load.py
    .venv/bin/python notes/fulltext-search/built.py prepare
    .venv/bin/python notes/fulltext-search/built.py            # the table
"""

import json
import statistics
import sys
import time

from neo4j import GraphDatabase

from pangloss_cypher.autocomplete_query import autocomplete_query, autocomplete_text_query
from pangloss_cypher.list_query import search_list_query
from pangloss_memgraph.databases.memgraph.dialect import MemgraphDialect

driver = GraphDatabase.driver("bolt://localhost:7710", auth=("test", "test"))
d = MemgraphDialect()
LIMIT = 100_000


def run(q, **p):
    with driver.session() as s:
        return list(s.run(q, **p))


def batches(rows, size=10_000):
    for i in range(0, len(rows), size):
        yield rows[i : i + size]


def words(texts):
    found = {}
    for text in texts:
        for word in text.split():
            found.setdefault(word, None)
    return list(found)


def prepare():
    t = time.time()
    for name in ("t_list", "t_multi", "label_text", "search_text", "search_all"):
        try:
            run(f"DROP TEXT INDEX {name}")
        except Exception as e:  # noqa: BLE001
            print("drop", name, str(e)[:80])
    run("STORAGE MODE IN_MEMORY_ANALYTICAL")
    run("MATCH (n) REMOVE n.search_extra, n.search_all, n.search_folded, n.search_arriving, n.search_public")
    own = [
        {"id": r["id"], "text": " ".join(words(r["aliases"]))}
        for r in run("MATCH (p:Person) WHERE size(p.aliases) > 0 RETURN p.id AS id, p.aliases AS aliases")
    ]
    for b in batches(own):
        run("UNWIND $rows AS r MATCH (p:PGIndexableNode {id: r.id}) SET p.search_folded = r.text", rows=b)
    print("own text", len(own), time.time() - t)
    arriving = [
        {"id": r["id"], "text": " ".join(sorted(set(words(r["texts"]))))}
        for r in run(
            """MATCH (p:Person)<-[:named|target]-(c)
               RETURN p.id AS id, collect(coalesce(c.first_name + ' ' + c.family_name, c.text)) AS texts"""
        )
    ]
    for b in batches(arriving):
        run("UNWIND $rows AS r MATCH (p:PGIndexableNode {id: r.id}) SET p.search_arriving = r.text", rows=b)
    print("arriving text", len(arriving), time.time() - t)
    run("STORAGE MODE IN_MEMORY_TRANSACTIONAL")
    # (the indexes of Pangloss's own that the list's query uses: `pangloss_memgraph` `initialise_database.INDEXES`)
    for ddl in ("CREATE INDEX ON :HeadNode(id)", "CREATE INDEX ON :HeadNode", "CREATE INDEX ON :PGIndexableNode(id, head_node_id)"):
        try:
            run(ddl)
        except Exception as e:  # noqa: BLE001
            print(ddl, str(e)[:80])
    run("CREATE TEXT INDEX label_text ON :PGIndexableNode(label_folded)")
    run("CREATE TEXT INDEX search_text ON :PGIndexableNode(search_folded, search_arriving)")
    print(run("SHOW INDEX INFO"))
    print("total", time.time() - t)


# (the finding part with the index as a variable, one call, rows made in Python: the other shape tried)
ONE_CALL_HITS = """
    UNWIND $asks AS ask
    CALL text_search.regex_search(ask.index, ask.pattern, {limit: $limit}) YIELD node, score
    WITH ask, node, score
    WHERE ask.index = 'label_text' OR ($see_unpublished OR coalesce(node.search_folded, "") CONTAINS ask.word
          OR coalesce(node.search_public, node.search_arriving, "") CONTAINS ask.word)
    WITH node, ask AS term, CASE WHEN ask.index = 'label_text' THEN score ELSE 0.0 END AS score,
         CASE WHEN ask.index = 'label_text' THEN 1 ELSE 0 END AS inLabel"""


def one_call(text):
    start = text.index("    UNWIND $terms AS term")
    end = text.index("    }", start) + len("    }")
    return text[:start] + ONE_CALL_HITS + text[end:]


QUERIES = {
    "list, labels only (today)": (search_list_query(d), "patterns"),
    "list, labels and text (built)": (search_list_query(d, text=True), "terms"),
    "list, text, one call (tried)": (one_call(search_list_query(d, text=True)), "asks"),
    "autocomplete, labels only (today)": (autocomplete_query(d), "patterns"),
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
    elif kind == "terms":
        params["terms"] = terms
    else:
        params["terms"] = terms
        params["asks"] = [{**t, "index": i} for t in terms for i in ("label_text", "search_text")]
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
                cells.append("error: " + str(e).split("message: ")[-1][:60])
            print("   ", cells[-1], flush=True)
        print(f"| {title} (`{' '.join(typed)}`) | " + " | ".join(cells) + " |")


if __name__ == "__main__":
    if sys.argv[1:] == ["prepare"]:
        prepare()
    else:
        table()
