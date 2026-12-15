"""A value of an edge model below the one a relation declares (`Strong(Certainty)` given for
`ViaEdge[Person, Certainty]`) is refused, not written as the declared one with its own fields dropped"""

from uuid import uuid4

import pytest
from pangloss_models import (
    Document,
    EdgeModel,
    Entity,
    PanglossWriteRefused,
    ReifiedRelation,
    ViaEdge,
    initialise,
)
from pydantic import ValidationError


def models():
    class Certainty(EdgeModel):
        value: int = 1

    class Strong(Certainty):
        reason: str = ""

    class Person(Entity):
        pass

    class Place(Entity):
        pass

    class InRole[T](ReifiedRelation[T]):
        pass

    class Statement(Document):
        who: list[ViaEdge[Person, Certainty] | ViaEdge[Place, Strong]]
        roles: list[InRole[ViaEdge[Person, Certainty]]] = []

    class Factoid(Document):
        statements: list[Statement]

    initialise()
    return Certainty, Strong, Statement, Factoid


def ref(type_: str, edge) -> dict:
    return {"type": type_, "id": uuid4(), "edge_properties": edge}


def test_an_instance_of_an_edge_model_below_is_refused_when_written():
    Certainty, Strong, Statement, _ = models()
    given = Statement.Create(
        label="x", who=[ref("Person", Strong(value=5, reason="said so"))], roles=[]
    )

    with pytest.raises(PanglossWriteRefused) as refused:
        given._to_db_model()
    assert str(refused.value) == (
        "Statement.who: an edge value of Strong was given where the relation declares Certainty. Its edges hold "
        "only Certainty's fields, so 'reason' would be lost: give a Certainty, or declare the relation with Strong"
    )
    assert refused.value.path == ("who", 0, "edge_properties")
    # (and before it is sent: the save refuses it first, as the SDK's does)
    with pytest.raises(PanglossWriteRefused):
        given.save()


def test_it_is_refused_wherever_it_is_and_given_after_the_model_was_made():
    Certainty, Strong, Statement, Factoid = models()
    inner = Statement.Create(
        label="s",
        who=[ref("Person", Certainty(value=2))],
        roles=[{"type": "InRole", "target": [ref("Person", Certainty(value=3))]}],
    )
    made = Factoid.Create(label="f", statements=[inner])
    made._to_db_model()  # (the declared edge model: written)

    made.statements[0].roles[0].target[0].edge_properties = Strong(value=3)
    with pytest.raises(
        PanglossWriteRefused, match=r"^InRole.target: .* Strong"
    ) as refused:
        made._to_db_model()
    assert refused.value.path == (
        "statements",
        0,
        "roles",
        0,
        "target",
        0,
        "edge_properties",
    )


def test_where_the_relation_declares_that_edge_model_it_is_written():
    _, Strong, Statement, _ = models()
    given = Statement.Create(
        label="x", who=[ref("Place", Strong(value=5, reason="said so"))], roles=[]
    )

    written = given._to_db_model()
    assert written.who[0].edge_properties.reason == "said so"


def test_a_payload_with_the_fields_of_one_below_says_which_has_them():
    _, _, Statement, _ = models()

    with pytest.raises(
        ValidationError,
        match="Certainty has no field 'reason' "
        r"\(Strong, below Certainty, has: the relation declares Certainty",
    ):
        Statement.Create(
            label="x", who=[ref("Person", {"value": 5, "reason": "said so"})], roles=[]
        )
