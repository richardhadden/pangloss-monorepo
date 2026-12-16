"""The `Where` that `initialise` makes for each model: the same fields, kinds and operators as `check_match` takes"""

import datetime
import types
import typing
import uuid

import kitchen_sink
import pytest
from pangloss_models import (
    Choice,
    Compare,
    Document,
    Embedded,
    Entity,
    IncomingFrom,
    Items,
    Match,
    ModelRegistry,
    PanglossModelError,
    ReifiedRelation,
    Rel,
    Text,
    Var,
    Where,
    initialise,
)
from pangloss_models.search import OPERATORS, check_match, field_kind, held_field_names
from pangloss_models.typestubs import stub_annotation
from pangloss_models.search_where import (
    DocumentWhere,
    EdgeWhere,
    EmbeddedWhere,
    EntityWhere,
    WrapperWhere,
    can_have_where,
    export_search_patterns,
    values_only,
    variable_classes,
)
from pydantic import BaseModel, ValidationError

SMITH = uuid.UUID("0194a1b2-0000-7000-8000-000000000001")


def operator_names(cls: type[BaseModel]) -> set[str]:
    """The operators of an operator class, by their names in the JSON"""
    return {f.serialization_alias or name for name, f in cls.model_fields.items()}


def members(annotation) -> list:
    """The classes of a union (without `None`)"""
    if typing.get_origin(annotation) in (typing.Union, types.UnionType):
        return [a for a in typing.get_args(annotation) if a is not type(None)]
    return [annotation]


KIND_OF_CLASS = {Text: {"text"}, Choice: {"simple"}, Items: {"list"}}


def kind_of_operators(cls: type) -> set[str]:
    origin = (cls.__pydantic_generic_metadata__ or {}).get("origin") or cls
    if origin is Compare:
        return {"number", "decimal", "temporal"}
    return KIND_OF_CLASS[origin]


def test_each_operator_class_has_the_operators_of_its_kinds():
    assert operator_names(Text) == OPERATORS["text"]
    for kind in ("number", "decimal", "temporal"):
        assert operator_names(Compare) == OPERATORS[kind]
    assert operator_names(Choice) == OPERATORS["simple"]
    assert operator_names(Items) == OPERATORS["list"]
    assert operator_names(Rel) == OPERATORS["relation"] | {
        "through",
        "via",
        "edge",
        "match",
    }


def test_every_where_has_a_field_of_the_kind_check_match_finds_for_each_field_that_can_be_searched():
    """The guard against the `Where` classes and `check_match` drifting apart: for every model of the kitchen sink"""
    ModelRegistry._reset()
    kitchen_sink.declare()
    initialise()
    checked = 0
    values_checked = 0
    for model in ModelRegistry._models:
        if not can_have_where(model):
            assert "Where" not in vars(model), model
            continue
        where = model.Where
        assert where._model is model
        base = {
            Document: DocumentWhere,
            Entity: EntityWhere,
            Embedded: EmbeddedWhere,
        }
        if values_only(model):
            # (an edge model, and a wrapper: a `Where` of its own values, for `edge=` and `Through`)
            assert issubclass(
                where,
                EdgeWhere if model.__metatype__ == "EdgeModel" else WrapperWhere,
            )
            values_checked += 1
        else:
            assert any(
                issubclass(model, kind) and issubclass(where, b)
                for kind, b in base.items()
            )
        for name, definition in model._meta.fields.items():
            found = field_kind(definition)
            if name == "label" and not values_only(model):
                continue
            if isinstance(found, str):
                assert name not in where.model_fields, (model, name)
                continue
            kind, reach = found
            if kind == "relation" and values_only(model):
                # (a wrapper's own relations, by which they are; not what it holds, nor an embedded object)
                own = (
                    model.__metatype__ != "EdgeModel"
                    and name in model._meta.fields.relation_fields
                    and name not in held_field_names(model)
                )
                assert (name in where.model_fields) == own, (model, name)
                continue
            # (a field also takes a variable of what it holds, for the body of a rule: any `Var` when it is
            # validated, and a `Var` of what it holds in the stubs)
            field = where.model_fields[name]
            annotation = [a for a in members(field.annotation) if a is not Var]
            variables = [
                a
                for a in members(stub_annotation(field))
                if typing.get_origin(a) is Var
            ]
            if kind == "relation":
                assert annotation[0] is Rel
                targets = {w._model for w in annotation[1:] if w is not Where}
                assert targets == {o for o in reach.options if can_have_where(o)}, (
                    model,
                    name,
                )
                # (of what it holds or of a declared class above, the topmost: a `Var` is covariant, so each of
                # what it holds is taken)
                classes = {typing.get_args(v)[0] for v in variables}
                assert classes == set(variable_classes(reach.options))
                assert all(
                    any(issubclass(option, cls) for cls in classes)
                    for option in reach.options
                )
            elif kind == "list":
                # (a variable of a list field is one of its items)
                (cls,) = annotation
                assert [typing.get_args(v)[0] for v in variables] == [reach]
            else:
                assert [typing.get_args(v)[0] for v in variables] == [reach]
                (cls,) = annotation
                assert kind in kind_of_operators(cls), (model, name, kind, cls)
                assert (cls.__pydantic_generic_metadata__ or {}).get("args", ()) in (
                    (),
                    (reach,),
                )
            checked += 1
    assert checked > 30
    assert values_checked >= 4


def models():
    class When(Embedded):
        year: int

    class Person(Entity):
        born: int | None = None

    class Poet(Person):
        pass

    class Place(Entity):
        pass

    class Letter(Document):
        title: str
        sent: datetime.date | None = None
        tags: list[str]
        sender: Person
        copies_to: list[Person]
        when: When

    class Order(Document):
        """A document that can hold another of itself"""

        sequence: "list[Statement]"

    class Statement(Document):
        text: str
        then: "list[Order]"

    initialise()
    return Person, Poet, Place, Letter, When, Order, Statement


def test_the_examples_of_the_docs_written_as_where_are_the_same_search():
    Person, Poet, Place, Letter, When, *_ = models()

    written = Letter.Where(
        sender=Rel(is_=SMITH),
        sent=Compare(lt=datetime.date(1600, 1, 1)),
        title=Text(contains="plague"),
        copies_to=Person.Where(label=Text(contains="venice")),
        when=When.Where(year=Compare(gt=1500)),
        tags=Items(contains="a"),
        not_=Letter.Where(published=Choice(eq=False)),
    )
    as_json = {
        "sender": {"is": str(SMITH)},
        "sent": {"lt": "1600-01-01"},
        "title": {"contains": "plague"},
        "copies_to": {"type": "Person", "where": {"label": {"contains": "venice"}}},
        "when": {"type": "When", "where": {"year": {"gt": 1500}}},
        "tags": {"contains": "a"},
        "$not": {"published": {"eq": False}},
    }

    # (the same conditions; a `Where` has them in the order of the fields of its model)
    assert sorted(map(repr, check_match(Letter, Match(where=written)))) == sorted(
        map(repr, check_match(Letter, Match(where=as_json)))
    )


def test_a_relation_takes_a_where_of_what_it_points_at_and_of_its_subclasses_only():
    Person, Poet, Place, Letter, *_ = models()

    Letter.Where(sender=Poet.Where(born=Compare(lt=1600)))
    with pytest.raises(ValidationError):
        Letter.Where(sender=Place.Where())
    with pytest.raises(ValidationError):
        Letter.Where(title=Compare(gt=1))
    with pytest.raises(ValidationError):
        Letter.Where(no_such_field=Text(eq="a"))
    # (the combinators are of the same class)
    with pytest.raises(ValidationError):
        Letter.Where(any_of_=[Person.Where()])


def test_incoming_and_somewhere_take_the_where_of_other_models():
    Person, Poet, Place, Letter, *_ = models()

    found = check_match(
        Person,
        Match(
            where=Person.Where(
                incoming_=[
                    Letter.Where(title=Text(eq="a")),
                    IncomingFrom(where=Letter.Where(), field="sender"),
                ]
            )
        ),
    )
    assert [c.value.fields for c in found] == [("copies_to", "sender"), ("sender",)]
    check_match(
        Letter, Match(where=Letter.Where(somewhere_=[Letter.Where(title=Text(eq="a"))]))
    )


def test_models_that_refer_to_each_other_nest_without_limit():
    *_, Order, Statement = models()

    pattern = Statement.Where(text=Text(eq="x"))
    # (each is two patterns, of the 50 a search may have)
    for _ in range(24):
        pattern = Statement.Where(then=Order.Where(sequence=pattern))
    check_match(Statement, Match(where=pattern))


def test_a_field_with_a_name_of_the_pattern_is_an_error():
    class Gadget(Entity):
        to_json: str

    with pytest.raises(PanglossModelError, match="a name of its search pattern"):
        initialise()


def test_search_match_makes_a_match_of_a_where_a_match_or_nothing():
    from pangloss_models import OrderBy
    from pangloss_models.search import search_match

    Person, Poet, Place, Letter, *_ = models()

    assert search_match(Letter) == Match(type="Letter")
    match = search_match(Letter, Letter.Where(title=Text(eq="a")))
    assert match.type == "Letter" and list(match.where) == ["title"]
    assert search_match(Letter, Match(where={})).type == "Letter"
    # (a `Where` of another class keeps its type, for `check_match` to refuse)
    assert search_match(Letter, Person.Where()).type == "Person"
    assert search_match(
        Letter, order_by=["title", OrderBy(field="sent", direction="desc")]
    ).order_by == [
        OrderBy(field="title"),
        OrderBy(field="sent", direction="desc"),
    ]
    with pytest.raises(ValueError, match="both"):
        search_match(
            Letter, Match(order_by=[OrderBy(field="title")]), order_by=["title"]
        )
    with pytest.raises(TypeError, match="Letter.Where"):
        search_match(Letter, {"title": {"eq": "a"}})


def test_or_and_and_not_are_the_combinators():
    Person, Poet, Place, Letter, *_ = models()
    a, b, c = (Letter.Where(title=Text(eq=t)) for t in "abc")

    assert (a | b).to_json() == {
        "$any_of": [{"title": {"eq": "a"}}, {"title": {"eq": "b"}}]
    }
    assert (a & b).to_json() == {
        "$all": [{"title": {"eq": "a"}}, {"title": {"eq": "b"}}]
    }
    assert (~a).to_json() == {"$not": {"title": {"eq": "a"}}}
    # (one combinator of three, not two nested; and a mixed one is kept as it is)
    assert len((a | b | c).any_of_) == 3
    assert len(((a & b) | c).any_of_) == 2
    assert ((a | b) & ~c).to_json() == {
        "$all": [
            {"$any_of": [{"title": {"eq": "a"}}, {"title": {"eq": "b"}}]},
            {"$not": {"title": {"eq": "c"}}},
        ]
    }
    # (the same search as the dict)
    check_match(Letter, Match(where=a | ~b))
    with pytest.raises(TypeError, match="can only be combined with another"):
        a | Person.Where()


def test_check_order_takes_each_of_orderable_fields_and_order_is_typed_with_them():
    from pangloss_models import OrderBy
    from pangloss_models.search import check_order, orderable_fields

    ModelRegistry._reset()
    kitchen_sink.declare()
    initialise()
    checked = 0
    for model in ModelRegistry._models:
        if values_only(model):
            assert "Order" not in vars(model)
            continue
        if not can_have_where(model) or issubclass(model, Embedded):
            continue
        names = orderable_fields(model)
        assert names[0] == "label"
        assert typing.get_args(model.Order.model_fields["field"].annotation) == tuple(
            names
        )
        check_order(model, [OrderBy(field=name) for name in names])
        checked += len(names)
    # (the dates of the embedded `Date` are among them)
    assert "born.when" in orderable_fields(ModelRegistry.all_models()["Person"])
    assert checked > 20


def test_order_refuses_a_field_that_cannot_be_ordered_by():
    Person, Poet, Place, Letter, When, *_ = models()

    assert Letter.Order(field="when.year", direction="desc").field == "when.year"
    for name in ("tags", "sender", "nonsense", "when"):
        with pytest.raises(ValidationError):
            Letter.Order(field=name)


# --- what the interface is told of the patterns (its TypeScript types are made from this) -----------------------


def export_models():
    class Person(Entity):
        born: int | None = None

    class Identification[T](ReifiedRelation[T]):
        pass

    class Size(Embedded):
        pages: int

    class Statement(Document):
        _meta = Document.Meta(abstract=True)

    class Letter(Statement):
        title: str
        sent: datetime.date | None = None
        tags: list[str]
        sender: Person
        recipient: Identification[Person]
        size: Size | None = None

    initialise()
    return export_search_patterns(ModelRegistry._models)


def test_the_export_of_the_patterns_names_each_field_its_operators_values_and_targets():
    assert export_models() == {
        "Statement": {"kind": "document", "fields": {}, "orderBy": ["label"]},
        "Letter": {
            "kind": "document",
            "fields": {
                "title": {"operators": "text", "value": {"type": "str"}},
                "sent": {"operators": "compare", "value": {"type": "date"}},
                "tags": {"operators": "items", "value": {"type": "str"}},
                "sender": {"operators": "relation", "targets": ["Person"]},
                # (through the reified relation, what it is to)
                "recipient": {"operators": "relation", "targets": ["Person"]},
                "size": {"operators": "relation", "targets": ["Size"]},
            },
            "orderBy": ["label", "title", "sent", "size.pages"],
        },
        "Person": {
            "kind": "entity",
            "fields": {"born": {"operators": "compare", "value": {"type": "int"}}},
            "orderBy": ["label", "born"],
        },
        # (an embedded object is searched inside what holds it: nothing to order by of its own)
        "Size": {
            "kind": "embedded",
            "fields": {"pages": {"operators": "compare", "value": {"type": "int"}}},
            "orderBy": [],
        },
    }


def test_the_yes_or_no_keys_of_an_app_are_named_for_the_classes_they_are_offered_for():
    from pangloss_models.search import Extension, extensions, register_extension

    def check(*args):
        raise AssertionError("not checked here")

    added = [
        Extension("$flagged", check, kinds=("entity",), flag=True),
        Extension(
            "$letters_only",
            check,
            kinds=("document",),
            flag=True,
            offered_for=lambda m: m.__name__ == "Letter",
        ),
        Extension("$both", check, flag=True),
        Extension("$not_a_flag", check),
    ]
    for extension in added:
        register_extension(extension)
    try:
        exported = export_models()
    finally:
        for extension in added:
            extensions.pop(extension.key)
    assert exported["Person"]["flags"] == ["$both", "$flagged"]
    assert exported["Letter"]["flags"] == ["$both", "$letters_only"]
    assert exported["Statement"]["flags"] == ["$both"]
    assert "flags" not in exported["Size"]


def test_the_keys_of_an_app_that_widen_an_entity_are_named_for_the_entities_they_are_offered_for():
    """`Extension(widens=True)` (`$same_as`): offered beside the entities picked for a relation, for each class of
    entity its `offered_for` says, and none other (not a flag)"""
    from pangloss_models.search import Extension, extensions, register_extension

    def check(*args):
        raise AssertionError("not checked here")

    added = [
        Extension(
            "$alike",
            check,
            kinds=("entity",),
            widens=True,
            offered_for=lambda m: m.__name__ == "Person",
        ),
        Extension("$also", check, kinds=("entity",), widens=True),
    ]
    for extension in added:
        register_extension(extension)
    try:
        exported = export_models()
    finally:
        for extension in added:
            extensions.pop(extension.key)
    assert exported["Person"]["widens"] == ["$alike", "$also"]
    assert "flags" not in exported["Person"]
    assert [
        name
        for name, pattern in exported.items()
        if pattern["kind"] == "entity" and pattern.get("widens") != ["$also"]
    ] == ["Person"]
    assert not [p for p in exported.values() if p["kind"] != "entity" and "widens" in p]


def test_the_fields_an_app_adds_are_on_the_where_of_their_kinds_with_their_keys():
    from pangloss_models.search_where import WhereExtension, where_extensions

    added = [
        WhereExtension("tagged_", "$tagged", bool | None, ("Entity",)),
        WhereExtension("flagged_", "$flagged", bool | None, ("Document",)),
    ]
    where_extensions.extend(added)
    try:

        class Person(Entity):
            pass

        class Letter(Document):
            title: str

        initialise()
    finally:
        for extension in added:
            where_extensions.remove(extension)

    # (the second is put on, though the first is not for a document)
    assert (
        "flagged_" in Letter.Where.model_fields
        and "tagged_" not in Letter.Where.model_fields
    )
    assert (
        "tagged_" in Person.Where.model_fields
        and "flagged_" not in Person.Where.model_fields
    )
    assert Letter.Where(flagged_=True).to_json() == {"$flagged": True}
    # (the key is taken, and the name)
    assert Letter.Where.model_validate({"$flagged": True}).flagged_ is True
    assert Letter.Where.model_validate({"flagged_": False}).flagged_ is False
    assert Letter.Where(title=Text(eq="a")).to_json() == {"title": {"eq": "a"}}
    # (the node itself as a variable of a rule)
    assert list(Letter.Where(is_=Var("x", Letter)).to_json()) == ["$is"]
    # (the classes made are of the module of the class)
    assert Letter.Where.__module__ == Letter.Order.__module__ == __name__
