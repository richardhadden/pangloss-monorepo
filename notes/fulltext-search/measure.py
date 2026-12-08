"""Searching people by more than the label: the label alone (today), design A (all the text kept on the person),
design B (text on the nodes that say it, the person reached by an edge when searched), and today's deep search"""
import json
import statistics
import time
from neo4j import GraphDatabase

driver = GraphDatabase.driver("bolt://localhost:7710", auth=("test", "test"))
sample = json.load(open("notes/fulltext-search/sample.json"))
LIMIT = 100_000

TAIL = """
WITH p ORDER BY p.label_folded, p.id
WITH collect(p.label) AS all
RETURN size(all) AS count, all[0..50] AS page
"""

LABEL = """
UNWIND $patterns AS pattern
CALL text_search.regex_search("label_text", pattern, {limit: $limit}) YIELD node
WITH node AS p, count(DISTINCT pattern) AS found
WHERE found = size($patterns) AND "Person" IN labels(p) AND NOT coalesce(p.deleted, false)
""" + TAIL

A = """
UNWIND $patterns AS pattern
CALL text_search.regex_search("search_all", pattern, {limit: $limit}) YIELD node
WITH node AS p, count(DISTINCT pattern) AS found
WHERE found = size($patterns) AND "Person" IN labels(p) AND NOT coalesce(p.deleted, false)
""" + TAIL

B = """
UNWIND $patterns AS pattern
CALL text_search.regex_search("search_text", pattern, {limit: $limit}) YIELD node
CALL (node) {
  WITH node WHERE node:Entity
  RETURN node AS p
  UNION
  WITH node WHERE NOT node:Entity
  MATCH (node)-[:named|target]->(p:Entity)
  // (what says it is seen: not in a deleted or unpublished document)
  OPTIONAL MATCH (h:PGIndexableNode {id: node.head_node_id})
  WITH p, h WHERE NOT coalesce(h.deleted, false) AND coalesce(h.published, true)
  RETURN p
}
WITH p, count(DISTINCT pattern) AS found
WHERE found = size($patterns) AND "Person" IN labels(p) AND NOT coalesce(p.deleted, false)
""" + TAIL

DEEP = """
UNWIND $patterns AS token
CALL text_search.regex_search("label_text", token, {limit: $limit}) YIELD node AS matchedNode
CALL (matchedNode) {
  WITH matchedNode WHERE NOT "Entity" IN labels(matchedNode)
  RETURN coalesce(matchedNode.head_node_id, matchedNode.id) AS treeRootId
  UNION
  WITH matchedNode WHERE "Entity" IN labels(matchedNode)
  MATCH (matchedNode)--(neighbor:PGIndexableNode) WHERE NOT "Entity" IN labels(neighbor)
  RETURN coalesce(neighbor.head_node_id, neighbor.id) AS treeRootId
}
WITH treeRootId, count(DISTINCT token) AS wordsFound WHERE wordsFound = size($patterns)
WITH collect(treeRootId) AS roots UNWIND roots AS rootId
CALL (rootId) {
  MATCH (t:PGIndexableNode {id: rootId}) RETURN t
  UNION
  MATCH (t:PGIndexableNode {head_node_id: rootId}) RETURN t
}
WITH DISTINCT t
MATCH (t)--(p:Entity) WHERE "Person" IN labels(p)
WITH DISTINCT p
""" + TAIL


def timed(q, words):
    patterns = [f".*{w}.*" for w in words]
    times = []
    count = None
    for _ in range(4):
        t = time.perf_counter()
        try:
            with driver.session() as s:
                row = s.run(q, patterns=patterns, limit=LIMIT).single()
            count = row["count"]
        except Exception as e:  # noqa: BLE001
            return f"ERROR {str(e)[:80]}"
        times.append((time.perf_counter() - t) * 1000)
    return f"{statistics.median(times[1:]):7.0f} ms {count:>7} found"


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
for title, words in cases.items():
    print(f"\n{title}: {words}")
    for name, q in (("label only (today)", LABEL), ("A: kept on the person", A), ("B: by an edge", B), ("deep (today)", DEEP)):
        print(f"   {name:24} {timed(q, words)}")
