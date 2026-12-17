"""The query for finding entities by their label while it is being typed (see implementation_docs/autocomplete.md)"""

from typing import LiteralString, cast

from pangloss_cypher import fragments, search_text
from pangloss_cypher.dialect import Dialect


# The end of both queries: the page of the ordered nodes `n`. (What is collected is a map of the properties, not the
# node: nodes found by the text index, collected after the ordering, came back as the same node several times.)
def page(more: str = "") -> str:
    """(`more`: what each item has besides its id, type and label)"""
    return (
        PAGE.replace("label: n.label}", f"label: n.label, {more}}}") if more else PAGE
    )


PAGE = """\
    WITH collect({id: n.id, type: n.type, label: n.label}) AS allNodes
    WITH allNodes, size(allNodes) AS total,
         toInteger(ceil(toFloat(size(allNodes)) / $page_size)) AS totalPages
    WITH allNodes[($page - 1) * $page_size .. $page * $page_size] AS pageNodes,
         total, totalPages
    RETURN {
        results: pageNodes,
        count: total,
        page: $page,
        page_size: $page_size,
        page_count: totalPages,
        previous_page: CASE WHEN $page > 1 THEN $page - 1 ELSE null END,
        next_page: CASE WHEN $page < totalPages THEN $page + 1 ELSE null END
    } AS response
"""


# $patterns: a pattern for each word typed (`Dialect.search_patterns`)
# $limit: how many hits the text index is asked for, of each word (`SEARCH_HIT_LIMIT`). The index is of every label,
#   of documents and of what is in them too, and it gives 1000 if it is not asked: a word that is in more labels than
#   that (a surname, in the labels of the statements about the family) then found few of the entities, or none
# $labels: any of these labels finds the node (the types asked for, with none that a parent already finds)
# $start: what was typed (`Dialect.autocomplete_start`), to put the labels that begin with it first
# $page (1-indexed), $page_size
def autocomplete_query(d: Dialect) -> LiteralString:
    return cast(
        LiteralString,
        f"""
    UNWIND $patterns AS pattern
    CALL {d.text_search("label_text", "pattern", "{limit: $limit}")} YIELD node, score
    WITH node AS n, pattern, max(score) AS patternScore
    WITH n, count(*) AS matchedPatterns, sum(patternScore) AS totalScore
    WHERE matchedPatterns = size($patterns)
      AND n:Entity
      AND {fragments.not_deleted("n")}
      AND (n.merged_into IS NOT NULL OR any(label IN $labels WHERE label IN labels(n)))
    // (an entity that was merged into another is found by its label, and gives the one it was merged into: someone
    // typed that spelling once, and the next person will. The survivor is at most a few merges on)
    CALL (n) {{
      WITH n
      WHERE n.merged_into IS NULL
      RETURN n AS found
      UNION
      WITH n
      WHERE n.merged_into IS NOT NULL
      MATCH (s1:PGIndexableNode {{id: n.merged_into}})
      OPTIONAL MATCH (s2:PGIndexableNode {{id: s1.merged_into}})
      OPTIONAL MATCH (s3:PGIndexableNode {{id: s2.merged_into}})
      RETURN coalesce(s3, s2, s1) AS found
    }}
    WITH n AS hit, found, totalScore,
         CASE WHEN {d.folded_label("n")} STARTS WITH $start THEN 0 ELSE 1 END AS rank
    WHERE {fragments.not_merged("found")}
      AND {fragments.not_deleted("found")}
      AND any(label IN $labels WHERE label IN labels(found))
    // (each entity once: by its own label if that was found, else by the best of those merged into it)
    WITH found, hit, rank, totalScore
    ORDER BY CASE WHEN hit = found THEN 0 ELSE 1 END, rank, totalScore DESC
    // (maps, not nodes: see `PAGE`)
    WITH found AS n, collect({{id: hit.id, label: hit.label, rank: rank, score: totalScore}})[0] AS best
    WITH n, best.rank AS rank, best.score AS totalScore,
         CASE WHEN best.id = n.id THEN null ELSE best.label END AS mergedLabel
    ORDER BY rank, totalScore DESC, toLower(n.label), {d.tie_break("n")}
{page("merged_label: mergedLabel")}""",
    )


# `autocomplete_query` of types of which one has search text (`search_text.searched`): the words are looked for in the
# label and in the search text the reader may read (`search_text.hits`), each word in either.
#
# $terms (`search_text.terms`) in place of $patterns; $see_unpublished; the rest as above
#
# A hit is resolved as one by its label is: an entity merged into another gives the one it was merged into, whether it
# was found by its label or by its own text (an absorbed entity has no arriving text). Each entity once: by a label that
# has every word if there is one (its own, else of one merged into it), else by its own text, else by that of one merged
# into it. What has every word in a label comes first, in the order of `autocomplete_query`; then what was found by
# other text, by label. `found_text` is the search text the reader reads of the hit, for an item whose label lacks a
# word (`found_by` is made of it)
def autocomplete_text_query(d: Dialect) -> LiteralString:
    return cast(
        LiteralString,
        f"""{search_text.hits(d)}
    WITH node AS n, term.word AS word, max(score) AS wordScore, max(inLabel) AS wordInLabel
    WITH n, count(*) AS matchedWords, sum(wordScore) AS totalScore, sum(wordInLabel) AS labelWords
    WHERE matchedWords = size($terms)
      AND n:Entity
      AND {fragments.not_deleted("n")}
      AND (n.merged_into IS NOT NULL OR any(label IN $labels WHERE label IN labels(n)))
    CALL (n) {{
      WITH n
      WHERE n.merged_into IS NULL
      RETURN n AS found
      UNION
      WITH n
      WHERE n.merged_into IS NOT NULL
      MATCH (s1:PGIndexableNode {{id: n.merged_into}})
      OPTIONAL MATCH (s2:PGIndexableNode {{id: s1.merged_into}})
      OPTIONAL MATCH (s3:PGIndexableNode {{id: s2.merged_into}})
      RETURN coalesce(s3, s2, s1) AS found
    }}
    WITH n AS hit, found, totalScore, CASE WHEN labelWords = size($terms) THEN 0 ELSE 1 END AS byText,
         CASE WHEN {d.folded_label("n")} STARTS WITH $start THEN 0 ELSE 1 END AS rank
    WHERE {fragments.not_merged("found")}
      AND {fragments.not_deleted("found")}
      AND any(label IN $labels WHERE label IN labels(found))
    WITH found, hit, byText, rank, totalScore
    ORDER BY byText, CASE WHEN hit = found THEN 0 ELSE 1 END, rank, totalScore DESC
    // (maps, not nodes: see `PAGE`)
    WITH found AS n, collect({{
        id: hit.id, label: hit.label, rank: rank, score: totalScore, byText: byText,
        text: CASE WHEN byText = 1 THEN {search_text.visible_text("hit")} ELSE null END
    }})[0] AS best
    WITH n, best.byText AS byText, best.rank AS rank, best.score AS totalScore, best.text AS foundText,
         CASE WHEN best.id = n.id THEN null ELSE best.label END AS mergedLabel
    ORDER BY byText, CASE WHEN byText = 1 THEN 0 ELSE rank END,
             CASE WHEN byText = 1 THEN 0 ELSE totalScore END DESC, toLower(n.label), {d.tie_break("n")}
{page("merged_label: mergedLabel, found_text: foundText")}""",
    )


# $labels, $page, $page_size: as above
#
# What is offered before anything is typed: the entities of the types that have the most edges out of them (an entity's
# reverse edges go out of it, one for each place it is referred to), so the ones most used come first.
def most_used_query(d: Dialect) -> LiteralString:
    return cast(
        LiteralString,
        f"""
    MATCH (n:Entity)
    WHERE any(label IN $labels WHERE label IN labels(n))
      AND {fragments.not_deleted("n")}
      AND {fragments.not_merged("n")}
    OPTIONAL MATCH (n)-[edge]->()
    {fragments.counted_edge("edge")}
    WITH n, count(edge) AS uses
    ORDER BY uses DESC, toLower(n.label), {d.tie_break("n")}
{PAGE}""",
    )


# (a node found may be inside a document, whose head says whether it is seen)
EVERYTHING_HEAD = fragments.head_of("n", "n_head")


# An entity merged into another (`Entity.merge`) is found by its label, and gives the one it was merged into, as in
# `autocomplete_query`: someone typed that spelling once, and the next person will. The class asked for, the classes
# left out and the head node are tested of what it gives. (`n`: what the index found; `found`: what is given)
def _survivor(d: Dialect) -> str:
    return f"""
    CALL (n) {{
      WITH n
      WHERE n.merged_into IS NULL
      RETURN n AS found
      UNION
      WITH n
      WHERE n.merged_into IS NOT NULL AND n:Entity AND {fragments.not_deleted("n")}
      MATCH (s1:PGIndexableNode {{id: n.merged_into}})
      OPTIONAL MATCH (s2:PGIndexableNode {{id: s1.merged_into}})
      OPTIONAL MATCH (s3:PGIndexableNode {{id: s2.merged_into}})
      RETURN coalesce(s3, s2, s1) AS found
    }}
    WITH n AS hit, found{{extra}}
    WHERE NOT found.type IN $excluded
      AND NOT ($documents_only AND found:Entity)
      AND ($labels IS NOT NULL OR found:HeadNode)
      AND ($labels IS NULL OR any(label IN $labels WHERE label IN labels(found)))"""


# "Search everything" (see implementation_docs/homepage-and-pages.md): head documents and entities of any class whose label has every word.
#
# $patterns, $limit, $page, $page_size: as for `autocomplete_query`
# $excluded: the classes that are not found (`global_search=False`)
# $documents_only: no entities (what a citation is chosen from)
# $labels: any of these labels finds the node; null: any class
# $see_unpublished
#
# Without a class, head nodes only. With one, what is inside a document too: someone who names `CreationOfArtwork` wants
# those, and they are only ever part of a factoid.
#
# An entity merged into another is found by its label and gives the one it was merged into (`_survivor`), once: by its
# own label if that has every word, else with `merged_label`, the label of one merged into it that has.
#
# The most connected first: the edges out of a node, as in `most_used_query`, count both directions of its relations
def search_everything_query(d: Dialect) -> LiteralString:
    return cast(
        LiteralString,
        f"""
    UNWIND $patterns AS pattern
    CALL {d.text_search("label_text", "pattern", "{limit: $limit}")} YIELD node
    WITH node AS n, pattern
    WITH n, count(DISTINCT pattern) AS matchedPatterns
    WHERE matchedPatterns = size($patterns)
{_survivor(d).replace("{extra}", "")}
    // (maps, not nodes: see `PAGE`)
    WITH found AS n, collect({{id: hit.id, label: hit.label}}) AS hits
    {EVERYTHING_HEAD.match}
    WITH n, hits, {EVERYTHING_HEAD.name}
    WHERE {fragments.listed("n", EVERYTHING_HEAD)}
    // (by its own label if that was found, else by the first label merged into it that was)
    WITH n, CASE WHEN any(hit IN hits WHERE hit.id = n.id) THEN null
                 ELSE [hit IN hits WHERE hit.id <> n.id | hit.label][0] END AS mergedLabel
    OPTIONAL MATCH (n)-[edge]->()
    {fragments.counted_edge("edge")}
    WITH n, mergedLabel, count(edge) AS connections
    ORDER BY connections DESC, toLower(n.label), {d.tie_break("n")}
{page("merged_label: mergedLabel")}""",
    )


# `search_everything_query` with types ($labels) of which one has search text (`search_text.searched`): the words are
# looked for in the label and in the search text the reader may read (`search_text.hits`), each word in either. The
# order is the same, the most connected first. `found_text`: as in `autocomplete_text_query`. A hit merged into another
# gives that one, as in `search_everything_query`: one found by its own label or text is said as itself; one found only
# through an entity merged into it says that entity's label (`merged_label`), and the text it was found by is that one's
#
# $terms (`search_text.terms`) in place of $patterns; the rest as for `search_everything_query`
def search_everything_text_query(d: Dialect) -> LiteralString:
    return cast(
        LiteralString,
        f"""{search_text.hits(d)}
    WITH node AS n, term.word AS word, max(inLabel) AS wordInLabel
    WITH n, count(*) AS matchedWords, sum(wordInLabel) AS labelWords
    WHERE matchedWords = size($terms)
{_survivor(d).replace("{extra}", ", labelWords")}
    WITH found, hit, labelWords = size($terms) AS inLabel
    // (each once: by itself if it was found, by its label before its text; else by one merged into it, the same way)
    ORDER BY CASE WHEN hit = found THEN 0 ELSE 1 END, CASE WHEN inLabel THEN 0 ELSE 1 END
    // (maps, not nodes: see `PAGE`)
    WITH found AS n, collect({{
        id: hit.id, label: hit.label, inLabel: inLabel,
        text: CASE WHEN inLabel THEN null ELSE {search_text.visible_text("hit")} END
    }})[0] AS best
    {EVERYTHING_HEAD.match}
    WITH n, best, {EVERYTHING_HEAD.name}
    WHERE {fragments.listed("n", EVERYTHING_HEAD)}
    OPTIONAL MATCH (n)-[edge]->()
    {fragments.counted_edge("edge")}
    WITH n, best, count(edge) AS connections
    WITH n, connections, best.text AS foundText,
         CASE WHEN best.id = n.id THEN null ELSE best.label END AS mergedLabel
    ORDER BY connections DESC, toLower(n.label), {d.tie_break("n")}
{page("found_text: foundText, merged_label: mergedLabel")}""",
    )


# A type and no words: the most connected of the type, inside documents too. One class starts at its own label (which is
# indexed), several at every node with a label.
#
# $labels, $excluded, $documents_only, $see_unpublished, $page, $page_size: as for `search_everything_query`
def most_connected_query(d: Dialect, labels: list[str]) -> LiteralString:
    start = fragments.label(labels[0]) if len(labels) == 1 else "PGIndexableNode"
    return cast(
        LiteralString,
        f"""
    MATCH (n:{start})
    WHERE n.label IS NOT NULL
      AND NOT n.type IN $excluded
      AND NOT ($documents_only AND n:Entity)
      AND any(label IN $labels WHERE label IN labels(n))
    {EVERYTHING_HEAD.match}
    WITH n, {EVERYTHING_HEAD.name}
    WHERE {fragments.listed("n", EVERYTHING_HEAD)}
    OPTIONAL MATCH (n)-[edge]->()
    {fragments.counted_edge("edge")}
    WITH n, count(edge) AS connections
    ORDER BY connections DESC, toLower(n.label), {d.tie_break("n")}
{PAGE}""",
    )
