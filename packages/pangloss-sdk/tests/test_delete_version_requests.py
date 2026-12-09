"""`delete(id, expected_version=)` and `undelete(id, expected_version=)` through the SDK: the version goes as the
request's `If-Match`, which the server checks in the write's transaction; without one there is no header (it is
optional on these routes)"""

from uuid import uuid4

from pangloss_sdk import protocol


class Letter:
    pass


def test_a_version_is_sent_as_if_match_only_when_given():
    id = uuid4()
    assert protocol.delete(Letter, id).headers is None
    assert protocol.undelete(Letter, id).headers is None
    assert protocol.delete(Letter, id, expected_version=3).headers == {
        "If-Match": '"3"'
    }
    assert protocol.undelete(Letter, id, expected_version=3).headers == {
        "If-Match": '"3"'
    }
    # (with the acknowledgement of citations beside it)
    both = protocol.delete(Letter, id, "removals", expected_version=2)
    assert both.params == {"acknowledge_citations": "removals"}
    assert both.headers == {"If-Match": '"2"'}
    assert both.path == f"/api/Letter/{id}"
