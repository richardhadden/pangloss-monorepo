from neo4j import GraphDatabase
m = GraphDatabase.driver("bolt://localhost:7710", auth=("test", "test"))
n = GraphDatabase.driver("bolt://localhost:7735", auth=("neo4j", "test-password"))
with m.session() as s:
    people = s.run("MATCH (p:Person) RETURN p.id AS id, p.label AS label, p.type AS type").data()
print(len(people))
with n.session() as s:
    for q in ["CREATE INDEX head_id IF NOT EXISTS FOR (h:HeadNode) ON (h.id)",
              "CREATE INDEX node_id IF NOT EXISTS FOR (h:PGIndexableNode) ON (h.id)",
              "CREATE INDEX person IF NOT EXISTS FOR (h:Person) ON (h.id)"]:
        s.run(q).consume()
    for i in range(0, len(people), 10000):
        s.run("UNWIND $rows AS r CREATE (p:Person:Entity:HeadNode:PGIndexableNode) SET p = r", rows=people[i:i+10000]).consume()
        s.run("UNWIND range($a, $b) AS k CREATE (f:Factoid:Document:HeadNode:PGIndexableNode {id: 'f' + toString(k), label: 'Factoid ' + toString(k), type: 'Factoid'})", a=i, b=i+9999).consume()
    print(s.run("MATCH (x) RETURN count(x)").single())
