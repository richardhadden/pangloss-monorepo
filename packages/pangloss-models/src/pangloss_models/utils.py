import typing
from collections.abc import Iterable
from enum import Enum
from functools import cache
from inspect import isclass
from types import NoneType, UnionType
from typing import (
    Annotated,
    Any,
    Generic,
    TypeIs,
    cast,
    get_args,
    get_origin,
    get_type_hints,
    is_typeddict,
)

import annotated_types
from annotated_types import BaseMetadata, GroupedMetadata
from pydantic import BaseModel
from pydantic._internal._fields import PydanticMetadata
from pydantic._internal._generics import PydanticGenericMetadata
from pydantic.fields import FieldInfo
from pydantic.functional_serializers import PlainSerializer, WrapSerializer
from pydantic.functional_validators import (
    AfterValidator,
    BeforeValidator,
    PlainValidator,
    WrapValidator,
)
from pydantic.json_schema import WithJsonSchema

from pangloss_models import literals
from pangloss_models.exceptions import PanglossModelError
from pangloss_models.field_definitions import FieldBinding
from pangloss_models.markers import FieldMarker
from pangloss_models.meta_kit import WithMeta
from pangloss_models.model_bases.base_models import _BaseObject, _DeclaredClass
from pangloss_models.model_bases.base_types import BaseTypes
from pangloss_models.model_bases.binding import binding_applies, class_names
from pangloss_models.model_bases.configs import RelationConfig
from pangloss_models.model_bases.conjunction import Conjunction
from pangloss_models.model_bases.document import Document
from pangloss_models.model_bases.edge_model import EdgeModel
from pangloss_models.model_bases.embedded import Embedded
from pangloss_models.model_bases.entity import Entity
from pangloss_models.citations import is_cites
from pangloss_models.model_bases.helpers import ViaEdge
from pangloss_models.model_bases.semantic_space import SemanticSpace
from pangloss_models.model_bases.trait import (
    NonHeritableTrait,
    SemanticNonHeritableTrait,
    SemanticTrait,
    Trait,
    _Trait,
)

type ConcreteUnionType[T] = type[type[T] | type[T]]  # noqa: PYI016


def get_concrete_types[T](
    model: ConcreteUnionType[T] | type[T], include_abstract: bool = False
) -> set[type[T]]:
    """Return concrete (non-abstract) subclasses for a model.

    This is a convenience wrapper around :func:`generic_get_subclasses` that
    includes the model itself when it is concrete (or when
    ``include_abstract=True``).

    Args:
        model: A Pangloss model class (Document, Entity or Trait).
        include_abstract: If True, include abstract base classes in the result.

    Returns:
        A set of concrete subclasses (and possibly the model itself).
    """

    concrete_types: list[Any] = []
    if isinstance(model, UnionType):
        for type_in_union in get_args(model):
            concrete_types.extend(
                get_concrete_types(type_in_union, include_abstract=include_abstract)
            )

    if isclass(model) and issubclass(
        model, (Document, Entity, Embedded, SemanticSpace, Conjunction)
    ):
        if not model._meta.abstract or include_abstract:
            concrete_types.append(model)
        concrete_types.extend(
            generic_get_subclasses(model, include_abstract=include_abstract)
        )
    elif isclass(model) and issubclass(model, (Trait, NonHeritableTrait)):
        for direct_trait_instantiations in get_direct_instantiations_of_trait(
            model, follow_trait_subclasses=True
        ):
            if not direct_trait_instantiations._meta.abstract or include_abstract:
                concrete_types.append(direct_trait_instantiations)
            if not issubclass(model, NonHeritableTrait):
                concrete_types.extend(
                    generic_get_subclasses(
                        direct_trait_instantiations, include_abstract=include_abstract
                    )
                )
    return set(concrete_types)


def get_listed_types[T](model: type[T]) -> set[type[T]]:
    """The classes whose nodes a read of `model` by its label can find, each read as its own type: its concrete types
    (`get_concrete_types`) and the concrete classes that fulfil it (`Fulfils`), whose nodes have its label while they
    hold what it requires. For what reads a class's nodes (list, search, a read by id); not for what a relation may
    point at, which is the class and its subclasses only"""
    from pangloss_models.initialise_models.initialise_field_definitions import (
        fulfilled_types_in_order,
    )
    from pangloss_models.model_bases.labels import labels_for_model
    from pangloss_models.model_registry import ModelRegistry

    listed = get_concrete_types(model)
    name = getattr(model, "__name__", None)
    for candidate in ModelRegistry.all_models().values():
        if (
            candidate in listed
            or not issubclass(candidate, (Document, Entity))
            or candidate._meta.abstract
        ):
            continue
        if any(
            name in labels_for_model(fulfilled, fulfilled.__metatype__)
            for fulfilled in fulfilled_types_in_order(candidate)
        ):
            listed.add(candidate)  # ty: ignore[invalid-argument-type]
    return listed


def generic_get_subclasses[
    T: Document | Entity | Embedded | SemanticSpace | Conjunction
](model: type[T], include_abstract: bool = False) -> set[type[T]]:
    """Recursively find subclasses of a Document or Entity model.

    Traverses the subclass tree and returns all reachable subclasses, optionally
    filtering out abstract models.

    Args:
        model: The base class to inspect.
        include_abstract: If False, exclude models whose ``_meta.abstract`` is True.

    Returns:
        A set of subclass types.
    """
    subclasses = []
    for subclass in model.__subclasses__():
        # Skip if it is a parameterised generic
        if subclass.__pydantic_generic_metadata__["origin"] is not None:
            continue

        if not subclass._meta.abstract or include_abstract:
            subclasses += [
                subclass,
                *generic_get_subclasses(subclass, include_abstract=include_abstract),
            ]
        else:
            subclasses += generic_get_subclasses(
                subclass, include_abstract=include_abstract
            )
    return set(subclasses)


def model_is_trait(
    cls: type[_DeclaredClass | Trait | NonHeritableTrait],
):
    """Determines whether a model is a Trait, or subclass of a Trait,
    rather than a _DeclaredClass type to which a Trait has been applied"""

    return (
        isclass(cls)
        and issubclass(cls, (Trait, NonHeritableTrait))
        and is_subclass_of_heritable_trait(cls)
    )


def model_is_semantic_trait(cls: type[Any]) -> bool:
    """Whether a model is a trait that means something as a class (`SemanticTrait`, `SemanticNonHeritableTrait`, or a
    trait below one), rather than a plain trait or a class to which one has been applied"""
    return model_is_trait(cls) and issubclass(
        cls, (SemanticTrait, SemanticNonHeritableTrait)
    )


def is_subclass_of_heritable_trait(
    cls: type[Trait | NonHeritableTrait],
) -> bool:
    """Determine whether a class is a subclass of a Trait,
    not the application of a trait to a real Document or Entity class.

    This should work by not having BaseNode in its class hierarchy
    """
    return not any(issubclass(parent, (Document, Entity)) for parent in cls.mro()[1:])


def get_trait_subclasses(
    trait: type[Trait | NonHeritableTrait],
) -> set[type[Trait | NonHeritableTrait]]:
    """Get subclasses of a Trait that are Traits, not instantiations
    of a Trait"""

    subclasses = [trait]
    for subclass in trait.__subclasses__():
        if model_is_trait(subclass):
            subclasses.extend(get_trait_subclasses(subclass))
    return set(subclasses)


def get_direct_instantiations_of_trait(
    trait: type[Trait | NonHeritableTrait],
    follow_trait_subclasses: bool = False,
) -> set[type[Document | Entity]]:
    """Given a Trait class, find the models to which it is *directly* applied,
    i.e. omitting children"""

    if follow_trait_subclasses:
        trait_subclasses = [
            trait_subclass for trait_subclass in get_trait_subclasses(trait)
        ]
        instantiations_of_trait = []
        for trait_subclass in trait_subclasses:
            instantiations_of_trait.extend(
                subclass
                for subclass in trait_subclass.__subclasses__()
                if issubclass(subclass, (Document, Entity))
            )
        return set(instantiations_of_trait)

    return set(
        [
            subclass
            for subclass in trait.__subclasses__()
            if issubclass(subclass, (Document, Entity))
        ]
    )


def check_enum_values(enumeration: type[Enum]) -> None:
    """An enum is stored as the values of its members, so they must be strings or numbers"""
    bad = [m.name for m in enumeration if not isinstance(m.value, (str, int, float))]
    if bad:
        raise PanglossModelError(
            f"The members {', '.join(bad)} of the enum {enumeration.__name__} have values that are "
            "not a string or a number: an enum is stored as the values of its members"
        )


def check_enum_values_in(annotation: Any) -> None:
    """Check the enums in the annotation of a literal field (the enum itself, a list of it, an optional
    one, or one in the value of a `TypedDict`)"""
    annotation = literals.without_none(literals._plain(annotation))
    annotation = literals._plain(
        literals.collection_item_type(annotation) or annotation
    )
    if isclass(annotation) and issubclass(annotation, Enum):
        check_enum_values(annotation)
    elif is_typeddict(annotation):
        for value_type in get_type_hints(annotation, include_extras=True).values():
            check_enum_values_in(value_type)


def is_literal(
    annotation: type[Any] | None | UnionType,
) -> TypeIs[type[BaseTypes]]:
    """Checks whether an annotation is of a literal type: one stored as a property
    of its node, rather than as a node of its own (`pangloss_models.literals` says which)"""
    return literals.is_literal_type(annotation)


def is_list_of_literal(
    annotation: type[Any] | None,
) -> TypeIs[type[list[BaseTypes]]]:
    """A `list` (or `set`, `frozenset`, `tuple`) of a literal type, or `X | None` of one"""
    return literals.is_list_of_literal_type(annotation)


# What a field may be annotated with besides its type, and is carried to the generated models as it is:
# pydantic's own validators and serialisers, and `Strict()` and the like (`PydanticMetadata`)
CARRIED_METADATA: tuple[type, ...] = (
    BaseMetadata,
    PydanticMetadata,
    AfterValidator,
    BeforeValidator,
    PlainValidator,
    WrapValidator,
    PlainSerializer,
    WrapSerializer,
    WithJsonSchema,
)


def is_pangloss_metadata(item: Any) -> bool:
    """What a field may be annotated with that Pangloss itself reads: a description, a marker, a relation's
    config, `DBField`, `SumsTo`, what a stub is to say (`StubAnnotation`)"""
    from pangloss_models.model_bases.helpers import DBField
    from pangloss_models.search_where import StubAnnotation
    from pangloss_models.validators import SumsTo

    if item is None or isinstance(item, (str, FieldInfo, FieldMarker, RelationConfig)):
        return True
    if isinstance(item, (SumsTo, StubAnnotation, annotated_types.DocInfo)):
        return True
    if item is DBField or isinstance(item, DBField):
        return True
    return hasattr(item, "apply_to_embedded")


def constraints_of(metadata: Iterable[Any], where: str) -> list[Any]:
    """What a field's `Annotated[...]` (or `Field(...)`) says that pydantic checks or applies, flattened
    (`Interval(ge=0)` is `Ge(0)`; `StringConstraints(...)` is its parts), in the order written.

    Anything else is an error: an annotation that was written to do something, and that the generated models
    would not do, must not be dropped in silence. `where` names the model and field for the message."""
    found: list[Any] = []
    for item in metadata:
        if is_pangloss_metadata(item):
            continue
        if isinstance(item, GroupedMetadata):
            # (a group is a dataclass or a protocol, not something pydantic applies itself: its parts are)
            found.extend(constraints_of(item, where))
            continue
        if isinstance(item, CARRIED_METADATA):
            found.append(item)
            continue
        raise PanglossModelError(
            f"{where} is annotated with {item!r}, which Pangloss does not know how to carry to the generated "
            "models. Supported: the constraints of annotated_types (Ge, MaxLen, Predicate, ...), pydantic's "
            "StringConstraints, Strict, pattern= and the other arguments of Field, and its AfterValidator, "
            "BeforeValidator, PlainValidator, WrapValidator and serialisers; Pangloss's own RelationConfig, "
            "DBField, SumsTo and field markers"
        )
    return found


def with_constraints(annotation: Any, constraints: Iterable[Any]) -> Any:
    """`Annotated[annotation, *constraints]`, or the annotation if there are none"""
    items = tuple(constraints)
    if not items:
        return annotation
    return Annotated[annotation, *items]  # type: ignore[valid-type]


def get_list_item_type(annotation: Any) -> Any:
    """For `list[X]` or `list[Annotated[X, ...]]`, return X, otherwise None"""
    if get_origin(annotation) is not list:
        return None
    args = get_args(annotation)
    if not args:
        return None
    inner_type = args[0]
    if get_origin(inner_type) is Annotated:
        inner_type = get_args(inner_type)[0]
    return inner_type


def is_list_of_embedded(annotation: Any) -> bool:
    """A field has a single embedded object: lists of them are not supported (a list of annotated values is)"""
    inner_type = get_list_item_type(annotation)
    if inner_type is None:
        return False
    if is_union_of_embedded(inner_type):
        return True
    return isclass(inner_type) and issubclass(inner_type, Embedded)


def is_embedded(annotation: type[Any] | UnionType | None) -> TypeIs[type[Embedded]]:
    if isclass(annotation) and issubclass(annotation, Embedded):
        return True
    return False


def is_union_of_embedded(
    annotation: type[Any] | None | UnionType,
) -> TypeIs[type[Embedded]]:
    if isinstance(annotation, UnionType):
        if all(is_embedded(arg) for arg in get_args(annotation)):
            return True
    return False


def is_union_of_relatable(
    annotation: type[Any] | None | UnionType,
) -> TypeIs[UnionType]:
    if isinstance(annotation, UnionType):
        return all(is_relatable(arg) for arg in get_args(annotation))
    return False


def is_via_edge(
    annotation: type[Any] | None | UnionType,
) -> TypeIs[type[ViaEdge[Document | Entity, EdgeModel]]]:
    generic_metadata: PydanticGenericMetadata | None = getattr(
        annotation, "__pydantic_generic_metadata__", None
    )
    if generic_metadata and generic_metadata["origin"] is ViaEdge:
        if is_relatable(generic_metadata["args"][0]):
            return True
    return False


def get_model_and_edge_type(
    annotation: type[ViaEdge[type[Document | Entity], EdgeModel]],
) -> tuple[type[Document | Entity], type[EdgeModel]]:
    generic_metadata: PydanticGenericMetadata | None = getattr(
        annotation, "__pydantic_generic_metadata__", None
    )
    if generic_metadata and generic_metadata["origin"] is ViaEdge:
        if is_relatable(generic_metadata["args"][0]) and issubclass(
            generic_metadata["args"][1], EdgeModel
        ):
            return cast(
                tuple[type[Document | Entity], type[EdgeModel]],
                generic_metadata["args"],
            )

    raise PanglossModelError("ViaEdge model incorrectly used")


def is_relatable(
    annotation: type[Any] | None | UnionType,
) -> TypeIs[type[_DeclaredClass]]:
    if is_union_of_relatable(annotation):
        return True

    if is_via_edge(annotation):
        return True

    if is_cites(annotation):
        return True

    if isclass(annotation) and issubclass(annotation, (_DeclaredClass)):
        return True
    return False


def is_single_relatable(annotation: type[Any]) -> TypeIs[type[_DeclaredClass]]:
    if isclass(annotation) and issubclass(annotation, _DeclaredClass):
        return True
    return False


def is_list_relatable(annotation: type[Any] | None) -> bool:
    inner_type = get_list_item_type(annotation)
    return inner_type is not None and is_relatable(inner_type)


def is_parameterized_generic(tp):
    return get_origin(tp) is not None and len(get_args(tp)) > 0


def flatten[T](xss: Iterable[Iterable[T]]) -> list[T]:
    return [x for xs in xss for x in xs]


def get_relation_config(field_info: FieldInfo) -> RelationConfig | None:
    """The `RelationConfig` in a field's metadata, if it has one"""
    for metadata_object in field_info.metadata:
        if isinstance(metadata_object, RelationConfig):
            return metadata_object
    return None


def extract_validators(field_info: FieldInfo):

    if not field_info.metadata:
        return []

    validators: list[BaseMetadata] = []
    for metadata_object in field_info.metadata:
        if isinstance(metadata_object, BaseMetadata):
            validators.append(metadata_object)
    if relation_config := get_relation_config(field_info):
        validators.extend(relation_config.validators)
    return validators


@cache
def get_top_level_classes():
    """The classes of the library itself (the bases of the declared kinds, pydantic's and `object`), that are not
    parents a user declared. Cached: it is asked for in loops over the MRO of every class, and the library's
    classes all exist once the package is imported."""
    usable_subclasses: list[type[Any]] = _DeclaredClass.__subclasses__()
    usable_subclasses.remove(_Trait)
    usable_subclasses.extend(
        [
            Trait,
            NonHeritableTrait,
            SemanticTrait,
            SemanticNonHeritableTrait,
            BaseModel,
            _Trait,
            _DeclaredClass,
            _BaseObject,
            WithMeta,
            Generic,
            object,
        ]
    )
    return set(usable_subclasses)


def get_parent_class[T: _DeclaredClass](model: type[T]) -> type[T] | None:
    for parent_class in model.mro():
        if parent_class is model:
            continue
        elif parent_class in get_top_level_classes():
            return None
        else:
            return cast(type[T], parent_class)
    return None


def is_subclass_of_with_meta(cls):
    if pgm := getattr(cls, "__pydantic_generic_metadata__", None):
        if pgm["origin"] is WithMeta:
            return True
    return False


def get_all_parent_classes[T](model: type[T]) -> list[type[Any]]:
    parent_classes = []

    for parent_class in model.mro():
        if parent_class is model:
            continue
        else:
            parent_classes.append(parent_class)

    filtered_parent_classes = []

    for pc in parent_classes:
        if pc in get_top_level_classes():
            continue

        if is_subclass_of_with_meta(pc):
            continue

        filtered_parent_classes.append(pc)

    return filtered_parent_classes


def annotation_is_optional(ann: Any) -> TypeIs[UnionType]:

    if get_origin(ann) is typing.Union:
        return NoneType in get_args(ann)

    return False


def map_validators_to_kwargs(validators: list[BaseMetadata]):
    validator_dict = {}
    for validator in validators:
        match validator:
            case annotated_types.Gt(v):
                validator_dict["gt"] = v
            case annotated_types.Ge(v):
                validator_dict["ge"] = v
            case annotated_types.Lt(v):
                validator_dict["lt"] = v
            case annotated_types.Le(v):
                validator_dict["le"] = v
            case annotated_types.MultipleOf(v):
                validator_dict["multiple_of"] = v
            case annotated_types.MinLen(v):
                validator_dict["min_length"] = v
            case annotated_types.MaxLen(v):
                validator_dict["max_length"] = v
            case _:
                pass
    return validator_dict


def field_has_inherited_field_bindings(
    field_bindings: frozenset[FieldBinding],
    field_names: set[str],
    model: type[_DeclaredClass],
) -> bool:
    """Whether a binding fills the field (so it need not be given): one that applies to `model`, into one of
    `field_names` (the field's own name, and those of the fields it stands for: `bound_names`)"""
    # (by the class and those above it, as the binding is applied: `allow_bind_on_this_item`)
    names = class_names(model, model.__name__)
    for field_binding in field_bindings:
        if not field_names.isdisjoint(field_binding.child_fields) and binding_applies(
            field_binding, names
        ):
            return True

    return False


def editable(value: Any) -> Any:
    """What was read (the dump of a head view), without what is only for reading (`meta`, and the fields of incoming
    relations): what an `Update` takes. For code that changes a part of a document and writes it again, as a person
    would in a form (`Model.Update(**editable(view.model_dump()))`)"""
    if isinstance(value, dict):
        return {
            k: editable(v)
            for k, v in value.items()
            if k != "meta" and not k.endswith("_reverse")
        }
    if isinstance(value, list):
        return [editable(v) for v in value]
    return value
