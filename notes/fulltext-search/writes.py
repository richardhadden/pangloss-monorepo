"""What the designs cost a write: the commit with one text index or two, the recomputing of a person's text (A),
and two writers of one person at once (A, in the write's own transaction)"""
import statistics
import threading
import time
from neo4j import GraphDatabase

driver = GraphDatabase.driver("bolt://localhost:7710", auth=("test", "test"))
exec(open("notes/fulltext-search/measure.py").read().split("def timed")[0].split("driver =")[0])  # imports only
import json
sample = json.load(open("notes/fulltext-search/sample.json"))


def run(q, **p):
    with driver.session() as s:
        return list(s.run(q, **p))


def commits(title, q, n=200, **p):
    times = []
    for i in range(n):
        t = time.perf_counter()
        run(q, i=f"{title}-{i}-{time.time()}", **p)
        times.append((time.perf_counter() - t) * 1000)
    print(f"{title:70} median {statistics.median(times):6.2f} ms  p90 {sorted(times)[int(n * .9)]:6.2f} ms")


# 0. B with a higher limit, for the case that differed
B = open("notes/fulltext-search/measure.py").read().split('B = """')[1].split('""" + TAIL')[0] + """
WITH p ORDER BY p.label_folded, p.id WITH collect(p.label) AS all RETURN size(all) AS count"""
for limit in (100_000, 1_000_000):
    t = time.perf_counter()
    r = run(B, patterns=[".*ka.*", ".*ius.*"], limit=limit)
    print(f"B, 'ka ius', limit {limit}: {r[0]['count']} found, {(time.perf_counter() - t) * 1000:.0f} ms")
for index, pattern in (("search_text", ".*ius.*"), ("search_all", ".*ius.*"), ("label_text", ".*ius.*")):
    r = run(f'CALL text_search.regex_search("{index}", $p, {{limit: 2000000}}) YIELD node RETURN count(node) AS c', p=pattern)
    print(f"   hits of {pattern} in {index}: {r[0]['c']}")

# 1. the commit
print("\nOne node a commit (indexes: label_text on every node, search_text on search_folded, search_all on Person):")
commits("a node of no index (no PGIndexableNode)", "CREATE (:Scratch {id: $i, label_folded: 'zz scratch'})")
commits("a node in label_text only (no search_folded)", "CREATE (:PGIndexableNode:Scratch {id: $i, label_folded: 'zz scratch'})")
commits("a node in label_text and search_text", "CREATE (:PGIndexableNode:Scratch {id: $i, label_folded: 'zz scratch', search_folded: 'zz scratch more'})")
commits("a node in all three (a Person with search_all)", "CREATE (:PGIndexableNode:Person:Scratch {id: $i, label_folded: 'zz scratch', search_folded: 'zz scratch more', search_all: 'zz scratch more'})")
run("DROP TEXT INDEX search_all")
commits("after dropping search_all: label_text and search_text", "CREATE (:PGIndexableNode:Scratch {id: $i, label_folded: 'zz scratch', search_folded: 'zz scratch more'})")
run("DROP TEXT INDEX search_text")
commits("after dropping search_text too: label_text only", "CREATE (:PGIndexableNode:Scratch {id: $i, label_folded: 'zz scratch', search_folded: 'zz'})")
run("DROP TEXT INDEX label_text")
run("CREATE TEXT INDEX label_text ON :PGIndexableNode(label_folded, search_folded)")
commits("one index of two properties, node with both", "CREATE (:PGIndexableNode:Scratch {id: $i, label_folded: 'zz scratch', search_folded: 'zz scratch more'})")
commits("one index of two properties, node with the label only", "CREATE (:PGIndexableNode:Scratch {id: $i, label_folded: 'zz scratch'})")
run("DROP TEXT INDEX label_text")
commits("no text index at all", "CREATE (:PGIndexableNode:Scratch {id: $i, label_folded: 'zz scratch'})")
run("CREATE TEXT INDEX label_text ON :PGIndexableNode(label_folded)")
run("CREATE TEXT INDEX search_text ON :PGIndexableNode(search_folded)")
run("CREATE TEXT INDEX search_all ON :Person(search_all)")
run("MATCH (n:Scratch) DETACH DELETE n")

# 2. A: a person's text worked out again
RECOMPUTE = """
MATCH (p:PGIndexableNode {id: $id})
OPTIONAL MATCH (p)<-[:named|target]-(c)
WITH p, collect(c.search_folded) AS texts
WITH p, reduce(s = p.search_folded, x IN texts | s + ' ' + x) AS all
UNWIND split(all, ' ') AS w
WITH p, collect(DISTINCT w) AS words
SET p.search_all = reduce(s = '', w IN words | s + w + ' ')
RETURN size(words) AS words
"""
print("\nA: the text of one person worked out again and written:")
for who, pid in (("someone named a few times", "p5000"), ("one of the hundred most named", "p0")):
    n = run("MATCH (p:PGIndexableNode {id: $id})<-[:named|target]-(c) RETURN count(c) AS c", id=pid)[0]["c"]
    times = []
    for _ in range(20):
        t = time.perf_counter()
        words = run(RECOMPUTE, id=pid)[0]["words"]
        times.append((time.perf_counter() - t) * 1000)
    print(f"   {who} ({n} nodes say a name of them, {words} distinct words): median {statistics.median(times):.1f} ms")

# 3. A in the write's own transaction: two writers of one person
print("\nTwo transactions setting a property of the same person at once:")
errors = []


def writer(k):
    try:
        with driver.session() as s:
            tx = s.begin_transaction()
            tx.run("MATCH (p:PGIndexableNode {id: 'p0'}) SET p.search_all = p.search_all + $k RETURN 1", k="").consume()
            time.sleep(0.5)
            tx.commit()
    except Exception as e:  # noqa: BLE001
        errors.append(f"{type(e).__name__}: {str(e)[:120]}")


threads = [threading.Thread(target=writer, args=(k,)) for k in range(2)]
[t.start() for t in threads]
[t.join() for t in threads]
print("   ", errors or "both committed")
