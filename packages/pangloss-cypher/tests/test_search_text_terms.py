"""The pure parts of a search of search text (`pangloss_cypher.search_text`, implementation_docs/search-text.md, "As
built: step 4"): the words asked, what an item was found by, and the condition of what a reader reads"""

from pangloss_cypher import search_text


class Dialect:
    """(only what `terms` asks of a dialect, which gives each word once: the backends' tests show it does)"""

    def search_terms(self, typed):
        return [
            {"pattern": f"<{w}>", "word": w}
            for w in dict.fromkeys((typed or "").split())
        ]


def test_the_terms_are_the_dialects():
    assert search_text.terms(Dialect(), "ka ius ka") == [
        {"pattern": "<ka>", "word": "ka"},
        {"pattern": "<ius>", "word": "ius"},
    ]


def test_found_by_is_the_stored_words_with_a_word_of_the_search_in_them_in_order_at_most_five():
    text = "karolus magnus rex carolus karl karlmann karolinger karlsson"
    assert search_text.found_by(text, ["kar"]) == [
        "karolus",
        "karl",
        "karlmann",
        "karolinger",
        "karlsson",
    ]
    assert search_text.found_by(text, ["rex", "magn"]) == ["magnus", "rex"]
    assert search_text.found_by("karl karl", ["karl"]) == ["karl"]
    assert search_text.found_by(None, ["karl"]) == []
    assert search_text.found_by("", ["karl"]) == []


def test_what_a_reader_reads_is_the_own_text_and_the_public_text_where_there_is_one():
    condition = search_text.readable("node", "term.word")
    assert condition.startswith("($see_unpublished OR ")
    assert 'coalesce(node.search_folded, "") CONTAINS term.word' in condition
    assert (
        'coalesce(node.search_public, node.search_arriving, "") CONTAINS term.word'
        in condition
    )
    shown = search_text.visible_text("n")
    assert "CASE WHEN $see_unpublished THEN n.search_arriving" in shown
    assert "coalesce(n.search_public, n.search_arriving)" in shown
