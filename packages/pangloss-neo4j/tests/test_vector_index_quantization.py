"""Whether a vector index that is there is the one a migration asks for, quantization included: read from the
index's options as Neo4j lists them (`schema.quantized_of`) and compared (`ExistingVectorIndex.differs_from`). No
database: what Neo4j lists is written out here (as `conformance/test_vector_index_live.py` found it)"""

import pytest
from pangloss_neo4j.databases.neo4j.schema import ExistingVectorIndex, quantized_of

ENTRY = {
    "kind": "vector",
    "name": "pg_vectors",
    "label": "PgVector",
    "properties": ["vector"],
    "dimension": 4,
    "metric": "cos",
}


def index(quantized: bool | None) -> ExistingVectorIndex:
    return ExistingVectorIndex("pg_vectors", "PgVector", "vector", 4, "cos", quantized)


@pytest.mark.parametrize(
    "config,quantized",
    [
        ({"vector.quantization.type": "NONE"}, False),
        ({"vector.quantization.type": "none"}, False),
        ({"vector.quantization.type": "INT8"}, True),
        ({"vector.quantization.enabled": False}, False),
        ({"vector.quantization.enabled": True}, True),
        ({"vector.quantization.enabled": "false"}, False),
        # (the type wins: it is what Neo4j 2026.10 lists)
        (
            {"vector.quantization.type": "NONE", "vector.quantization.enabled": True},
            False,
        ),
        ({}, None),
        ({"vector.quantization.enabled": None}, None),
    ],
)
def test_the_quantization_of_an_index_is_read_from_its_options(config, quantized):
    assert quantized_of(config) is quantized


def test_an_index_made_quantized_differs_from_one_asked_for_without():
    said = index(True).differs_from({**ENTRY, "quantization": False})
    assert said is not None
    assert "metric cos, quantized; the migration asks" in said
    assert said.endswith("metric cos, not quantized")


def test_an_index_made_without_quantization_differs_from_one_asked_for_with_the_default():
    for entry in (ENTRY, {**ENTRY, "quantization": True}):
        said = index(False).differs_from(entry)
        assert said is not None and said.endswith("metric cos, quantized")


def test_an_index_whose_quantization_is_as_asked_is_the_one():
    assert index(False).differs_from({**ENTRY, "quantization": False}) is None
    assert index(True).differs_from(ENTRY) is None
    assert index(True).differs_from({**ENTRY, "quantization": True}) is None


def test_an_index_whose_options_do_not_say_is_not_compared_on_quantization():
    for entry in (ENTRY, {**ENTRY, "quantization": False}):
        assert index(None).differs_from(entry) is None


def test_another_setting_still_differs_whatever_the_quantization():
    said = index(None).differs_from({**ENTRY, "dimension": 8})
    assert said is not None and "dimension 4" in said and "dimension 8" in said
