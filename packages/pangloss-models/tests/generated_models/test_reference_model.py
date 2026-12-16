from typing import Literal, no_type_check
from uuid import UUID, uuid7

from pangloss_models import (
    Document,
    EdgeModel,
    Entity,
    ReifiedRelationDocument,
    initialise,
)
from pydantic import AnyHttpUrl


def test_reference_set_on_entities():
    class Person(Entity):
        pass

    initialise()

    assert Person.ReferenceSet
    assert Person.ReferenceSet.model_fields["type"].annotation == Literal["Person"]
    assert Person.ReferenceSet.model_fields["id"].annotation == UUID | AnyHttpUrl


@no_type_check
def test_reference_set_with_edge_property():
    class Person(Entity):
        pass

    class Certainty(EdgeModel):
        certainty: int

    initialise()

    assert Person.ReferenceSet

    assert Person.ReferenceSet.model_fields["type"].annotation == Literal["Person"]

    assert Person.ReferenceSet.apply_edge_model(Certainty)

    assert issubclass(Person.ReferenceSet._via.Certainty, Person.ReferenceSet)

    assert (
        Person.ReferenceSet._via.Certainty.__name__ == "PersonReferenceSetViaCertainty"
    )

    assert (
        Person.ReferenceSet._via.Certainty.model_fields["edge_properties"].annotation
        is Certainty
    )

    assert (
        Person.ReferenceSet._via.Certainty.model_fields["type"].annotation
        == Literal["Person"]
    )

    _uuid = uuid7()

    p = Person.ReferenceSet(id=_uuid, label="something")
    assert p.id == _uuid
    assert p.label is None


def test_reference_view_on_entities():
    class Person(Entity):
        age: int

    initialise()

    assert Person.ReferenceView
    assert Person.ReferenceView.model_fields["type"].annotation == Literal["Person"]
    assert Person.ReferenceView.model_fields["id"].annotation == UUID
    assert "age" not in Person.ReferenceView.model_fields


def test_reference_view_via_edge():
    class Person(Entity):
        pass

    class Certainty(EdgeModel):
        certainty: int

    initialise()

    assert Person.ReferenceView

    assert Person.ReferenceView.model_fields["type"].annotation == Literal["Person"]

    assert Person.ReferenceView.apply_edge_model(Certainty)

    assert issubclass(Person.ReferenceView._via.Certainty, Person.ReferenceView)

    assert (
        Person.ReferenceView._via.Certainty.__name__
        == "PersonReferenceViewViaCertainty"
    )

    assert (
        Person.ReferenceView._via.Certainty.model_fields["edge_properties"].annotation
        is Certainty
    )

    assert (
        Person.ReferenceView._via.Certainty.model_fields["type"].annotation
        == Literal["Person"]
    )

    _uuid = uuid7()

    p = Person.ReferenceView(id=_uuid, label="something")
    assert p.id == _uuid
    assert p.label == "something"


def test_reference_view_on_entities_with_extra_fields():
    class Person(Entity):
        _meta = Entity.Meta(reference_view_extra_fields=["age"])
        age: int

    initialise()

    assert Person.ReferenceView
    assert Person.ReferenceView.model_fields["type"].annotation == Literal["Person"]
    assert Person.ReferenceView.model_fields["id"].annotation == UUID
    assert Person.ReferenceView.model_fields["age"].annotation is int


def test_reference_view_on_documents():
    class Statement(Document):
        age: int

    initialise()

    assert Statement.ReferenceView
    assert (
        Statement.ReferenceView.model_fields["type"].annotation == Literal["Statement"]
    )
    assert Statement.ReferenceView.model_fields["id"].annotation == UUID
    assert "age" not in Statement.ReferenceView.model_fields


def test_reference_view_via_edge_on_document():
    class Statement(Document):
        pass

    class Certainty(EdgeModel):
        certainty: int

    initialise()

    assert Statement.ReferenceView

    assert (
        Statement.ReferenceView.model_fields["type"].annotation == Literal["Statement"]
    )

    assert Statement.ReferenceView.apply_edge_model(Certainty)

    assert issubclass(Statement.ReferenceView._via.Certainty, Statement.ReferenceView)

    assert (
        Statement.ReferenceView._via.Certainty.__name__
        == "StatementReferenceViewViaCertainty"
    )

    assert (
        Statement.ReferenceView._via.Certainty.model_fields[
            "edge_properties"
        ].annotation
        is Certainty
    )

    assert (
        Statement.ReferenceView._via.Certainty.model_fields["type"].annotation
        == Literal["Statement"]
    )

    _uuid = uuid7()

    p = Statement.ReferenceView(id=_uuid, label="something")
    assert p.id == _uuid
    assert p.label == "something"


def test_reference_view_on_reified_relation_document():
    class Action(Document):
        pass

    class InPlace[Target](ReifiedRelationDocument[Target]):
        action: Action

    class Person(Entity):
        pass

    initialise()

    assert InPlace[Person].ReferenceView

    assert InPlace[Person].ReferenceView.model_fields["label"].annotation is str
    assert (
        InPlace[Person].ReferenceView.model_fields["type"].annotation
        == Literal["InPlace"]
    )


def test_reference_view_on_reified_relation_document_via_edge_model():
    class Action(Document):
        pass

    class InPlace[Target](ReifiedRelationDocument[Target]):
        action: Action

    class Person(Entity):
        pass

    class Certainty(EdgeModel):
        certainty: int

    initialise()

    assert InPlace[Person].ReferenceView

    assert InPlace[Person].ReferenceView.model_fields["label"].annotation is str
    assert (
        InPlace[Person].ReferenceView.model_fields["type"].annotation
        == Literal["InPlace"]
    )

    in_place_with_edge_model = InPlace[Person].ReferenceView.apply_edge_model(Certainty)

    assert (
        InPlace[Person].ReferenceView._via.Certainty.__name__
        == "InPlaceReferenceViewViaCertainty"
    )

    assert issubclass(in_place_with_edge_model, InPlace[Person].ReferenceView)
    assert (
        in_place_with_edge_model.model_fields["edge_properties"].annotation is Certainty
    )
    assert in_place_with_edge_model.model_fields["label"].annotation is str


@no_type_check
def test_an_entity_reference_view_has_the_meta_a_document_reference_view_has():
    """One shape for clients: an entity's `ReferenceView` has `meta`, of the same model as a document's"""

    class Person(Entity):
        pass

    class Statement(Document):
        about: Person

    initialise()

    assert (
        Person.ReferenceView.model_fields["meta"].annotation
        is Statement.ReferenceView.model_fields["meta"].annotation
    )
    in_json = Person.ReferenceView(id=uuid7(), label="Ann").model_dump(
        mode="json", by_alias=True
    )
    assert set(in_json["meta"]) == set(
        Statement.ReferenceView(id=uuid7(), label="S").model_dump(
            mode="json", by_alias=True
        )["meta"]
    )


@no_type_check
def test_an_entity_reference_read_with_no_meta_is_a_head_with_no_times():
    """A reference in a document is read from the entity's node alone: its `meta` says it is a head node, and does
    not say it was made or changed now (as the default of a document's does)"""

    class Person(Entity):
        pass

    initialise()

    meta = Person.ReferenceView(id=uuid7(), label="Ann").meta
    assert meta.is_head_node is True
    assert meta.created_when is None
    assert meta.updated_when is None
    assert meta.created_by == []
    assert meta.head_node_id is None
    assert meta.path == []
    assert meta.semantic_spaces == []
    assert meta.published is True


@no_type_check
def test_a_document_reference_made_with_nothing_read_says_no_time():
    """No default of a reference's `meta` says "now": what was not read is null (the same model as an entity's)"""

    class Statement(Document):
        pass

    initialise()

    meta = Statement.ReferenceView(id=uuid7(), label="S").meta
    assert meta.created_when is None
    assert meta.updated_when is None
    assert meta.created_by == []
    assert meta.head_node_id is None


@no_type_check
def test_an_entity_reference_meta_as_a_list_reads_it():
    """The `meta` a list gives (`list_query`: the record of creation, `is_head_node` from the node's labels) is kept,
    and an entity is a head node whatever made the meta said (`save()` gives one without it)"""
    from pangloss_models.model_bases.document import _DocumentReferenceViewAPIMeta

    class Person(Entity):
        pass

    initialise()

    listed = Person.ReferenceView.model_validate(
        {
            "id": str(uuid7()),
            "type": "Person",
            "label": "Ann",
            "meta": {
                "created_by": ["ann"],
                "uploaded_by": None,
                "created_when": "2026-12-01T10:00:00+00:00",
                "updated_by": None,
                "updated_when": None,
                "semantic_spaces": [],
                "path": None,
                "head_node_id": None,
                "head_node_type": None,
                "is_head_node": True,
                "published": None,
                "review_status": None,
            },
        }
    )
    assert [creator.username for creator in listed.meta.created_by] == ["ann"]
    assert listed.meta.created_when.year == 2026
    assert listed.meta.path == []
    assert listed.meta.published is True

    saved = Person.ReferenceView(
        id=uuid7(),
        label="Ann",
        meta=_DocumentReferenceViewAPIMeta(created_by="ann"),
    )
    assert saved.meta.is_head_node is True
    assert [creator.username for creator in saved.meta.created_by] == ["ann"]


@no_type_check
def test_an_entity_reference_with_meta_sent_back_is_a_reference():
    """A reference as a read gives it, `meta` and all, is taken as the reference (the meta left out), in Python and
    in the API's JSON"""

    class Person(Entity):
        pass

    class Statement(Document):
        about: Person
        others: list[Person]

    initialise()

    read = Person.ReferenceView(id=uuid7(), label="Ann")
    for given in (read.model_dump(), read.model_dump(mode="json", by_alias=True)):
        assert "meta" in given
        for kind, extra in (
            (Statement.Create, {}),
            (Statement.Update, {"id": uuid7()}),
        ):
            made = kind(label="S", about=given, others=[given], **extra)
            assert type(made.about) is Person.ReferenceSet
            assert type(made.others[0]) is Person.ReferenceSet
            assert "meta" not in made.about.model_dump()
