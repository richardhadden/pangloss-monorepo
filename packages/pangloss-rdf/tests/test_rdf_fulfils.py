"""A field a class has by fulfilling another (`Fulfils[X]`) is the property of the fulfilled class"""

from types import SimpleNamespace
from typing import Annotated
from uuid import uuid4

from pangloss_models import (
    Document,
    Entity,
    Fulfils,
    RelationConfig,
    initialise,
)
from pangloss_models.field_definitions import FieldSubclassing
from pangloss_rdf import check_models, class_uri, property_uri, reverse_property_uri
from pangloss_rdf.convert import convert
from pangloss_rdf.ontology import ontology_quads
from pangloss_rdf.shacl import shape_quads
from pangloss_rdf.uris import property_owner
from pangloss_rdf.vocabulary import schema


def declare():
    class Person(Entity):
        pass

    class Place(Entity):
        pass

    class PresenceAt(Document):
        present: Person
        at: Annotated[Place, RelationConfig(reverse_name="presence_in")]

    class Coronation(Document, Fulfils[PresenceAt]):
        crowned: Annotated[
            Person,
            RelationConfig(
                reverse_name="crowned_in",
                subclasses_parent_fields=[
                    FieldSubclassing("present", field_on_model=PresenceAt)
                ],
            ),
        ]
        title: str

    class FirstCoronation(Coronation):
        pass

    initialise()
    return SimpleNamespace(**locals())


def test_a_field_had_by_fulfilling_is_the_fulfilled_classs():
    m = declare()
    assert property_owner(m.Coronation, "at") is m.PresenceAt
    assert property_uri(m.Coronation, "at") == property_uri(m.PresenceAt, "at")
    assert reverse_property_uri(m.Coronation, "at") == reverse_property_uri(
        m.PresenceAt, "at"
    )


def test_a_subclass_of_a_fulfilling_class_uses_the_fulfilled_classs_property():
    m = declare()
    assert property_owner(m.FirstCoronation, "at") is m.PresenceAt


def test_a_field_of_its_own_that_stands_in_is_still_its_own():
    m = declare()
    assert property_owner(m.Coronation, "crowned") is m.Coronation


def test_the_check_passes_with_a_fulfilling_class():
    declare()
    check_models()


def test_the_ontology_declares_the_property_once_on_the_fulfilled_class():
    m = declare()
    at = property_uri(m.PresenceAt, "at")
    domains = {
        q.object
        for q in ontology_quads()
        if q.subject == at and q.predicate == schema("domainIncludes")
    }
    assert domains == {class_uri(m.PresenceAt)}
    assert at in {q.object for q in shape_quads()}


def test_an_item_of_the_fulfilling_class_is_exported_with_the_ontologys_property():
    m = declare()
    place = m.Place.ReferenceView.model_construct(
        id=uuid4(), type="Place", label="Reims"
    )
    person = m.Person.ReferenceView.model_construct(
        id=uuid4(), type="Person", label="Louis"
    )
    view = m.Coronation.HeadView.model_construct(
        id=uuid4(),
        type="Coronation",
        label="Louis crowned",
        crowned=person,
        at=place,
        title="king",
        meta=None,
    )
    predicates = {q.predicate for q in convert(view)}
    assert property_uri(m.PresenceAt, "at") in predicates
    assert property_uri(m.Coronation, "crowned") in predicates
