"""What the text indexes can do: lists, several properties, one property of several"""
import sys
from neo4j import GraphDatabase

which = sys.argv[1]
if which == "memgraph":
    driver = GraphDatabase.driver("bolt://localhost:7710", auth=("test", "test"))
else:
    driver = GraphDatabase.driver("bolt://localhost:7711", auth=("neo4j", "testtest"))


def run(q, **p):
    try:
        with driver.session() as s:
            return [dict(r) for r in s.run(q, **p)]
    except Exception as e:  # noqa: BLE001
        return f"ERROR {type(e).__name__}: {str(e)[:300]}"


def show(title, q, **p):
    print(f"--- {title}\n    {q}\n    => {run(q, **p)}")


run("MATCH (n) DETACH DELETE n")
run(
    """CREATE (:N {id: 1, label_folded: 'charlemagne', aliases: ['karolus magnus', 'charles the great'], note: 'emperor of the franks'}),
              (:N {id: 2, label_folded: 'karolus of somewhere', aliases: [], note: 'unrelated'}),
              (:N {id: 3, label_folded: 'pippin', search_folded: 'pippin pepin pippinus'}),
              (:N {id: 4, label_folded: 'emperor penguin'})"""
)

if which == "memgraph":
    for name in ("t_list", "t_multi", "t_label", "t_search"):
        run(f"DROP TEXT INDEX {name}")
    show("index on a list property", "CREATE TEXT INDEX t_list ON :N(aliases)")
    show("  regex karolus in list index", 'CALL text_search.regex_search("t_list", ".*karolus.*") YIELD node RETURN node.id AS id')
    show("  search data.aliases:karolus", 'CALL text_search.search("t_list", "data.aliases:karolus") YIELD node RETURN node.id AS id')
    show("  search_all karolus", 'CALL text_search.search_all("t_list", "karolus") YIELD node RETURN node.id AS id')
    show("index on several properties", "CREATE TEXT INDEX t_multi ON :N(label_folded, note, search_folded)")
    show("  regex emperor (label of 4, note of 1)", 'CALL text_search.regex_search("t_multi", ".*emperor.*") YIELD node RETURN node.id AS id')
    show("  regex pepin (search_folded of 3)", 'CALL text_search.regex_search("t_multi", ".*pepin.*") YIELD node RETURN node.id AS id')
    show("  search data.note:emperor", 'CALL text_search.search("t_multi", "data.note:emperor") YIELD node RETURN node.id AS id')
    show("  search data.label_folded:emperor", 'CALL text_search.search("t_multi", "data.label_folded:emperor") YIELD node RETURN node.id AS id')
    show("  search regex in one property data.label_folded:/.*mper.*/", 'CALL text_search.search("t_multi", "data.label_folded:/.*mper.*/") YIELD node RETURN node.id AS id')
    show("  search wildcard data.label_folded:emp*", 'CALL text_search.search("t_multi", "data.label_folded:emp*") YIELD node RETURN node.id AS id')
    show("  search wildcard data.label_folded:*mper*", 'CALL text_search.search("t_multi", "data.label_folded:*mper*") YIELD node RETURN node.id AS id')
    show("  regex with 'data.label_folded:' prefix", 'CALL text_search.regex_search("t_multi", "data.label_folded:.*emperor.*") YIELD node RETURN node.id AS id')
    show("indexes", "SHOW INDEX INFO")
    show("version", "SHOW VERSION")
else:
    run("DROP INDEX t_multi IF EXISTS")
    show(
        "index on label, list, note",
        "CREATE FULLTEXT INDEX t_multi IF NOT EXISTS FOR (n:N) ON EACH [n.label_folded, n.aliases, n.note, n.search_folded] OPTIONS {indexConfig: {`fulltext.analyzer`: 'standard-folding'}}",
    )
    run("CALL db.awaitIndexes(60)")
    show("  karolus (label of 2, alias of 1)", 'CALL db.index.fulltext.queryNodes("t_multi", "karolus") YIELD node, score RETURN node.id AS id, score')
    show("  *arolu* wildcard", 'CALL db.index.fulltext.queryNodes("t_multi", "*arolu*") YIELD node RETURN node.id AS id')
    show("  aliases:karolus", 'CALL db.index.fulltext.queryNodes("t_multi", "aliases:karolus") YIELD node RETURN node.id AS id')
    show("  label_folded:*arolu*", 'CALL db.index.fulltext.queryNodes("t_multi", "label_folded:*arolu*") YIELD node RETURN node.id AS id')
    show("  emperor (label 4, note 1)", 'CALL db.index.fulltext.queryNodes("t_multi", "emperor") YIELD node RETURN node.id AS id')
    show("  label_folded:emperor", 'CALL db.index.fulltext.queryNodes("t_multi", "label_folded:emperor") YIELD node RETURN node.id AS id')
    show("  great (second item of list)", 'CALL db.index.fulltext.queryNodes("t_multi", "*great*") YIELD node RETURN node.id AS id')
