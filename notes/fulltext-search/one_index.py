"""One index of two properties (label_folded, search_extra): a search of the label alone filters the hits; a search
of a class with its other text uses them all"""
import json, statistics, time
from neo4j import GraphDatabase
driver = GraphDatabase.driver("bolt://localhost:7710", auth=("test", "test"))
sample = json.load(open("notes/fulltext-search/sample.json"))
def run(q, **p):
    with driver.session() as s:
        return list(s.run(q, **p))
run("STORAGE MODE IN_MEMORY_ANALYTICAL")
# (the other text alone, without the label: the index has the label already)
run("MATCH (n:PGIndexableNode) WHERE n.search_folded IS NOT NULL AND NOT n:Person SET n.search_extra = n.search_folded")
run("MATCH (n:Person) WHERE size(n.aliases) > 0 SET n.search_extra = reduce(s = '', a IN n.aliases | s + a + ' ')")
run("STORAGE MODE IN_MEMORY_TRANSACTIONAL")
for i in ("label_text", "search_text", "search_all"):
    run(f"DROP TEXT INDEX {i}")
t = time.time(); run("CREATE TEXT INDEX label_text ON :PGIndexableNode(label_folded, search_extra)"); print("index made in", time.time() - t)
TAIL = " WITH p ORDER BY p.label_folded, p.id WITH collect(p.label) AS all RETURN size(all) AS count"
LABEL_ONLY = """UNWIND $patterns AS pattern
CALL text_search.regex_search("label_text", pattern, {limit: $limit}) YIELD node
WITH node, pattern WHERE node.label_folded =~ pattern
WITH node AS p, count(DISTINCT pattern) AS found
WHERE found = size($patterns) AND "Person" IN labels(p)""" + TAIL
B = """UNWIND $patterns AS pattern
CALL text_search.regex_search("label_text", pattern, {limit: $limit}) YIELD node
CALL (node, pattern) {
  WITH node WHERE node:Entity RETURN node AS p
  UNION
  WITH node, pattern WHERE NOT node:Entity AND node.search_extra =~ pattern
  MATCH (node)-[:named|target]->(p:Entity)
  OPTIONAL MATCH (h:PGIndexableNode {id: node.head_node_id})
  WITH p, h WHERE NOT coalesce(h.deleted, false) AND coalesce(h.published, true)
  RETURN p
}
WITH p, count(DISTINCT pattern) AS found
WHERE found = size($patterns) AND "Person" IN labels(p)""" + TAIL
naming = next(n for n in sample["namings"] if n["fam"].endswith("ius"))
common = sample["top_first"][0]
for words in ([sample["people"][150]["sur"]], [naming["fam"]], [common], [common + "us"], [naming["label"].split()[0], naming["fam"]], ["ber"], ["ka", "ius"]):
    for name, q in (("label only, filtered", LABEL_ONLY), ("B on the one index", B)):
        for limit in (100_000, 1_000_000):
            times = []
            for _ in range(4):
                t = time.perf_counter(); c = run(q, patterns=[f".*{w}.*" for w in words], limit=limit)[0]["count"]; times.append((time.perf_counter() - t) * 1000)
            print(f"{str(words):36} {name:22} limit {limit:>7}: {statistics.median(times[1:]):6.0f} ms {c:>6} found")
