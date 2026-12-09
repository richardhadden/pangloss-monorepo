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


def test_the_bound_functions_take_what_the_declared_ones_do():
    """The SDK's `delete` and `undelete`, both kinds, as `Document.delete` and the rest are declared"""
    import inspect

    from pangloss_models.model_bases.document import (
        _DeleteDocument,
        _UndeleteDocument,
    )
    from pangloss_models.model_bases.entity import _DeleteEntity, _UndeleteEntity
    from pangloss_sdk.databases.api import exposed_functions as async_functions
    from pangloss_sdk.databases.api_sync import exposed_functions as sync_functions

    def parameters(function):
        return list(inspect.signature(function).parameters)[1:]

    for functions in (async_functions, sync_functions):
        assert parameters(functions.delete_document) == parameters(
            _DeleteDocument.__call__
        )
        assert parameters(functions.undelete_document) == parameters(
            _UndeleteDocument.__call__
        )
        assert parameters(functions.delete_entity) == parameters(_DeleteEntity.__call__)
        assert parameters(functions.undelete_entity) == parameters(
            _UndeleteEntity.__call__
        )
