"""A made-up world for measuring: people, namings of them (in factoids), identifications from text, and noise.

people 100,000; namings 300,000 (skewed: a few people named thousands of times); identifications 100,000;
other labelled nodes 200,000."""
import random
import time
from neo4j import GraphDatabase

random.seed(7)
driver = GraphDatabase.driver("bolt://localhost:7710", auth=("test", "test"))

SYL = ["ka", "ro", "lus", "pip", "pin", "hil", "de", "gard", "ber", "ta", "lo", "tha", "ri", "us", "ein", "hard",
       "al", "cu", "in", "wi", "do", "ki", "nd", "ar", "nulf", "ger", "ber", "ga", "o", "do", "ru", "ot", "ger",
       "fas", "tra", "da", "the", "o", "dulf", "an", "gil", "bert", "mar", "tel", "gri", "fo", "dro", "go"]


def word(n):
    return "".join(random.choice(SYL) for _ in range(n))


FIRST = list({word(random.choice([2, 3])) for _ in range(3000)})[:2000]
SUR = list({word(random.choice([3, 4])) for _ in range(40000)})[:20000]
# (spellings a source uses that are in no label: found only through a naming or an identification)
VAR = {f: [f + "us", f + "o", "x" + f] for f in FIRST}
SVAR = {s: s + "ius" for s in SUR}
WEIGHTS = [1 / (i + 1) for i in range(len(FIRST))]

N_PEOPLE, N_NAMINGS, N_IDENTS, N_NOISE = 100_000, 300_000, 100_000, 200_000


def run(q, **p):
    with driver.session() as s:
        return list(s.run(q, **p))


def batches(rows, size=10_000):
    for i in range(0, len(rows), size):
        yield rows[i : i + size]


t = time.time()
run("STORAGE MODE IN_MEMORY_ANALYTICAL")
run("MATCH (n) DETACH DELETE n")
for name in ("t_list", "t_multi", "label_text", "search_text"):
    try:
        run(f"DROP TEXT INDEX {name}")
    except Exception:
        pass
for ddl in (
    "CREATE INDEX ON :PGIndexableNode(id)",
    "CREATE INDEX ON :PGIndexableNode(head_node_id)",
    "CREATE INDEX ON :Person",
):
    try:
        run(ddl)
    except Exception as e:
        print(e)

people = []
for i in range(N_PEOPLE):
    f = random.choices(FIRST, WEIGHTS)[0]
    s = random.choice(SUR)
    aliases = [f"{random.choice(VAR[f])} {s}"] if random.random() < 0.2 else []
    people.append({"id": f"p{i}", "label": f"{f} {s}", "first": f, "sur": s, "aliases": aliases})
for b in batches(people):
    run(
        """UNWIND $rows AS r CREATE (:PGIndexableNode:HeadNode:Entity:Person
           {id: r.id, type: 'Person', label: r.label, label_folded: r.label, aliases: r.aliases})""",
        rows=b,
    )
print("people", time.time() - t)

# (who is named: skewed, the first hundred people take a third of the namings)
def who():
    if random.random() < 0.33:
        return people[random.randrange(100)]
    return people[random.randrange(N_PEOPLE)]


namings = []
for i in range(N_NAMINGS):
    p = who()
    first = random.choice(VAR[p["first"]])
    fam = SVAR[p["sur"]] if random.random() < 0.5 else p["sur"]
    namings.append({"id": f"n{i}", "head": f"f{i // 3}", "person": p["id"], "label": f"{p['label']}: {first} {fam}",
                    "first": first, "fam": fam, "search": f"{first} {fam}"})
for b in batches(namings):
    run(
        """UNWIND $rows AS r
           MATCH (p:PGIndexableNode {id: r.person})
           CREATE (n:PGIndexableNode:Document:Statement:Naming
             {id: r.id, type: 'Naming', label: r.label, label_folded: r.label, head_node_id: r.head,
              first_name: r.first, family_name: r.fam, search_folded: r.search})
           CREATE (n)-[:named]->(p) CREATE (p)-[:named_in {reverse: true}]->(n)""",
        rows=b,
    )
heads = [{"id": f"f{i}", "label": f"factoid {i}"} for i in range(N_NAMINGS // 3)]
for b in batches(heads):
    run(
        """UNWIND $rows AS r CREATE (:PGIndexableNode:HeadNode:Document:Factoid
           {id: r.id, type: 'Factoid', label: r.label, label_folded: r.label, published: true})""",
        rows=b,
    )
print("namings", time.time() - t)

idents = []
for i in range(N_IDENTS):
    p = who()
    text = f"{random.choice(VAR[p['first']])} {SVAR[p['sur']]}"
    idents.append({"id": f"i{i}", "head": f"f{i % (N_NAMINGS // 3)}", "person": p["id"], "text": text})
for b in batches(idents):
    run(
        """UNWIND $rows AS r
           MATCH (p:PGIndexableNode {id: r.person})
           CREATE (n:PGIndexableNode:ReifiedRelation:IdentificationFromText
             {id: r.id, type: 'IdentificationFromText', label: p.label, label_folded: p.label, head_node_id: r.head,
              text: r.text, search_folded: r.text})
           CREATE (n)-[:target]->(p) CREATE (p)-[:is_target_of {reverse: true}]->(n)""",
        rows=b,
    )
print("idents", time.time() - t)

noise = [{"id": f"x{i}", "label": f"{random.choice(FIRST)} {random.choice(SUR)} {word(3)}"} for i in range(N_NOISE)]
for b in batches(noise):
    run(
        """UNWIND $rows AS r CREATE (:PGIndexableNode:Document:Activity
           {id: r.id, type: 'Activity', label: r.label, label_folded: r.label, head_node_id: 'f1'})""",
        rows=b,
    )
print("noise", time.time() - t)

# Design B: a person's own search text (label and aliases); the contributing nodes have theirs already
run("""MATCH (p:Person) SET p.search_folded = reduce(s = p.label_folded, a IN p.aliases | s + ' ' + a)""")
# Design A: all of it on the person (label, aliases, namings, identifications), distinct words
t2 = time.time()
run(
    """MATCH (p:Person)
       OPTIONAL MATCH (p)<-[:named|target]-(c)
       WITH p, collect(c.search_folded) AS texts
       WITH p, reduce(s = p.search_folded, x IN texts | s + ' ' + x) AS all
       UNWIND split(all, ' ') AS w
       WITH p, collect(DISTINCT w) AS words
       SET p.search_all = reduce(s = '', w IN words | s + w + ' ')"""
)
print("design A materialised for every person in", time.time() - t2)
run("STORAGE MODE IN_MEMORY_TRANSACTIONAL")
t3 = time.time()
run("CREATE TEXT INDEX label_text ON :PGIndexableNode(label_folded)")
print("label_text", time.time() - t3); t3 = time.time()
run("CREATE TEXT INDEX search_text ON :PGIndexableNode(search_folded)")
print("search_text (B)", time.time() - t3); t3 = time.time()
run("CREATE TEXT INDEX search_all ON :Person(search_all)")
print("search_all (A)", time.time() - t3)
print(run("SHOW INDEX INFO"))
print(run("MATCH (n) RETURN count(n)"), run("MATCH ()-[e]->() RETURN count(e)"))
import json
json.dump({"people": people[:200], "namings": namings[:50], "idents": idents[:50],
           "top_first": FIRST[:3], "hot": people[0]}, open("notes/fulltext-search/sample.json", "w"))
print("total", time.time() - t)
