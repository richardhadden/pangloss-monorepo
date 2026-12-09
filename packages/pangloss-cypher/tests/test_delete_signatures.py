"""What a type checker sees of `Document.delete`, `Entity.delete` and their `undelete` before the stubs are made
(the protocols of `pangloss_models.model_bases`) takes the same parameters as the functions this package binds to
them"""

import inspect

import pytest
from pangloss_cypher import write_functions
from pangloss_models.model_bases.document import _DeleteDocument, _UndeleteDocument
from pangloss_models.model_bases.entity import _DeleteEntity, _UndeleteEntity


@pytest.mark.parametrize(
    ("declared", "bound"),
    [
        (_DeleteDocument, write_functions.delete_document),
        (_UndeleteDocument, write_functions.undelete_document),
        (_DeleteEntity, write_functions.delete_entity),
        (_UndeleteEntity, write_functions.undelete_entity),
    ],
)
def test_the_declared_delete_and_undelete_take_what_the_bound_functions_take(
    declared, bound
):
    # (less `self` of the protocol's `__call__`, and `cls` of the bound function)
    assert (
        list(inspect.signature(declared.__call__).parameters)[1:]
        == list(inspect.signature(bound).parameters)[1:]
    )
