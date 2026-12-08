"""The words of a search as Memgraph's text index is asked for them (no database needed)"""

from pangloss_memgraph.databases.memgraph.dialect import LONGEST_WORD, MemgraphDialect


def test_each_term_is_a_pattern_and_the_word_cut_as_in_it():
    d = MemgraphDialect()
    long = "a" * 60
    terms = d.search_terms(f"Zürich (x) {long}")
    assert terms == [
        {"pattern": ".*zurich.*", "word": "zurich"},
        {"pattern": ".*x.*", "word": "x"},
        {"pattern": f".*{long[:LONGEST_WORD]}.*", "word": long[:LONGEST_WORD]},
    ]
    assert [t["pattern"] for t in terms] == d.search_patterns(f"Zürich (x) {long}")
    assert d.search_terms("  ()  ") == d.search_terms(None) == []


def test_a_word_typed_twice_is_one_term_in_the_order_typed():
    d = MemgraphDialect()
    assert [t["word"] for t in d.search_terms("ka IUS ka kä ius")] == ["ka", "ius"]
    assert d.search_patterns("ka ka") == [".*ka.*"]
