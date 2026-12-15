import inspect
import operator
import warnings
from collections.abc import Iterable
from copy import copy
from dataclasses import replace
from functools import reduce
from inspect import isclass
from types import NoneType, UnionType
from typing import (
    TYPE_CHECKING,
    Annotated,
    Any,
    TypeVar,
    Union,
    cast,
    get_args,
    get_origin,
)

from annotated_types import MaxLen, MinLen
from frozendict import frozendict
from pydantic import BaseModel
from pydantic.fields import FieldInfo

from pangloss_models import hooks, literals
from pangloss_models.diagnostics import reported
from pangloss_models.exceptions import PanglossModelError, PanglossModelWarning
from pangloss_models.markers import Computed, FieldMarker, is_computed
from pangloss_models.write_checks import is_marked
from pangloss_models.field_definitions import (
    AnnotatedValueFieldDefinition,
    EmbeddedFieldDefinition,
    EmbeddedOption,
    FieldDefinition,
    FieldFulfilment,
    FieldSubclassing,
    ListFieldDefinition,
    LiteralFieldDefinition,
    LiteralTypeVarFieldDefinition,
    ParameterTypeOptions,
    RelationFieldDefinition,
    RelationOption,
    RelationToConjunction,
    RelationToDocument,
    RelationToEntity,
    RelationToReifiedRelation,
    RelationToReifiedRelationDocument,
    RelationToSemanticSpace,
    RelationToTypeVar,
    TRelationFieldDefinitionAnnotation,
)
from pangloss_models.model_bases.annotated_value import AnnotatedValue
from pangloss_models.model_bases.base_models import _DeclaredClass
from pangloss_models.model_bases.configs import RelationConfig
from pangloss_models.model_bases.conjunction import Conjunction
from pangloss_models.model_bases.document import Document
from pangloss_models.model_bases.edge_model import EdgeModel
from pangloss_models.model_bases.embedded import Embedded
from pangloss_models.model_bases.entity import Entity
from pangloss_models.citations import (
    BASIS,
    citation_class,
    cited_types,
    is_cites,
    protects,
    takes_bases,
    unprotected_citation_class,
)
from pangloss_models.field_definitions import RelationToCitation
from pangloss_models.model_bases.helpers import DBField, Fulfils, ViaEdge
from pangloss_models.model_bases.reified_relation import (
    ReifiedRelation,
    ReifiedRelationDocument,
)
from pangloss_models.model_bases.semantic_space import SemanticSpace
from pangloss_models.initialise_models.common import one_item_only
from pangloss_models.model_bases.trait import NonHeritableTrait, Trait
from pangloss_models.utils import (
    annotation_is_optional,
    check_enum_values_in,
    constraints_of,
    extract_validators,
    flatten,
    get_all_parent_classes,
    get_concrete_types,
    get_direct_instantiations_of_trait,
    get_list_item_type,
    get_model_and_edge_type,
    get_relation_config,
    is_embedded,
    is_list_of_embedded,
    is_list_of_literal,
    is_list_relatable,
    is_literal,
    is_parameterized_generic,
    is_relatable,
    is_union_of_embedded,
    is_via_edge,
    model_is_trait,
)
from pangloss_models.validators import SumsTo

# The names of fields that the models made from a declared model have for themselves.
# (`label` is not here: a model may say `label: str` for itself, and the model made from it
# then has the label that it always has.)
RESERVED_FIELD_NAMES = frozenset(
    {
        "id",
        "type",
        "meta",
        "urls",
        "create_new",
        "db_labels",
        "context_path",
        "semantic_spaces",
        "edge_properties",
    }
)


def build_list_field_definition(
    field_name: str,
    field_info: FieldInfo,
    model: type[_DeclaredClass],
    is_db_field: bool = False,
) -> ListFieldDefinition:
    """Build a list field definition for a literal typed list.

    This function validates that the annotation is a list of a literal type
    (for example, `list[int]` with `Literal` style supported types) and
    constructs a `ListFieldDefinition` including inner type metadata.

    Raises:
        PanglossModelError: when field annotation is not a valid literal list.
    """
    where = f"{model.__name__}.{field_name}"
    invalid = PanglossModelError(f"{where} has an invalid list field definition")
    list_inner_type: Any = literals.collection_item_type(
        literals.without_none(field_info.annotation)
    )
    if list_inner_type is None:
        raise invalid

    inner_type_validators: list[Any] = []
    if get_origin(list_inner_type) is Annotated:
        annotated_arguments = get_args(list_inner_type)
        list_inner_type = annotated_arguments[0]
        inner_type_validators = constraints_of(
            annotated_arguments[1:], f"the items of {where}"
        )
    if not is_literal(list_inner_type):
        raise invalid
    refuse_shares(model, field_name, field_info)

    return ListFieldDefinition(
        field_on_model=model,
        field_name=field_name,
        annotated_type=field_info.annotation,
        validators=constraints_of(field_info.metadata, where),
        inner_type=list_inner_type,
        inner_type_validators=inner_type_validators,
        default=field_info.default,
        default_factory=field_info.default_factory,
        db_field=is_db_field,
        description=extract_field_description(field_info),
        markers=field_markers(field_info),
    )


def is_generic_stand_in(model: Any) -> bool:
    """Whether the class a `hooks.StandIn` names is a generic wrapper (`MatchesCriteria[T]`), which stands in as a
    use of itself with the entity classes as its parameter, and not as a document"""
    return (
        isclass(model)
        and issubclass(model, (ReifiedRelation, ReifiedRelationDocument))
        and bool(model.__pydantic_generic_metadata__["parameters"])
    )


def computed_only_type_vars(origin: Any) -> set[str]:
    """The type variables of a generic wrapper that only computed relations are of
    (`target: Annotated[list[T], Computed()]`): nobody gives what they stand for, so nothing is given in its place"""
    held: dict[str, bool] = {}
    for field_info in origin.model_fields.values():
        try:
            found = type_var_relation(field_info.annotation)
        except PanglossModelError:
            continue
        if found is None:
            continue
        name = found[1].__name__
        computed = any(isinstance(item, Computed) for item in field_info.metadata)
        held[name] = held.get(name, True) and computed
    return {name for name, computed in held.items() if computed}


def generic_stand_in_use(generic: Any, entities: Iterable[type]) -> Any:
    """`MatchesCriteria[Person | Group]`: the use of a generic stand-in for the entity classes of a relation (by
    name, so that the same classes make the same use wherever they are met)"""
    parameters = generic.__pydantic_generic_metadata__["parameters"]
    if len(parameters) != 1:
        raise PanglossModelError(
            f"{generic.__name__} is a stand-in (hooks.StandIn) with {len(parameters)} type variables: a generic "
            "stand-in has one, which stands for the entity classes it is given in place of"
        )
    given = list(dict.fromkeys(entities))
    # (a class stands for those below it: `Person`, not `Monk | Person`)
    members = sorted(
        (
            model
            for model in given
            if not any(
                other is not model and issubclass(model, other) for other in given
            )
        ),
        key=lambda model: model.__name__,
    )
    return generic[reduce(operator.or_, members)]


def stand_in_options(
    depends_on: set[type[_DeclaredClass]],
    options: Iterable[RelationOption],
    markers: tuple[FieldMarker, ...],
) -> list[RelationOption]:
    """What may be given in place of the entities among `options` (`hooks.stand_ins`). A document: one option for
    it, whatever the number of entities, with the names of the entity classes it stands for. A generic wrapper: its
    use with those entity classes as its parameter, an option as it would be had the annotation said it"""
    from pangloss_models.model_registry import ModelRegistry

    if any(isinstance(marker, Computed) for marker in markers):
        # (nobody gives a computed relation anything, so nothing is given in an entity's place)
        return []
    options = list(options)
    found: dict[tuple[type, type[EdgeModel] | None], set[str]] = {}
    generic: dict[tuple[type, type[EdgeModel] | None], list[type]] = {}
    for option in options:
        if isinstance(option, RelationToDocument) and option.stands_in_for:
            # (made by a part of the annotation: a member of a union, say)
            key = (option.annotated_type, option.edge_model)
            found.setdefault(key, set()).update(option.stands_in_for)
        if not isinstance(option, RelationToEntity):
            continue
        for stand_in in hooks.stand_ins:
            document = ModelRegistry._model_dict.get(stand_in.document)
            if (
                document is None
                or not stand_in.stands_for(option.annotated_type)
                or (
                    stand_in.refused_by is not None
                    and any(isinstance(m, stand_in.refused_by) for m in markers)
                )
            ):
                continue
            if is_generic_stand_in(document):
                # (a use of it that the annotation writes out is the one there is: `Person | MatchesCriteria[Person]`)
                if not any(
                    isclass(base := getattr(o, "base_type", None))
                    and issubclass(base, document)
                    for o in options
                ):
                    generic.setdefault((document, option.edge_model), []).append(
                        option.annotated_type
                    )
                continue
            depends_on.add(document)
            found.setdefault((document, option.edge_model), set()).add(
                option.annotated_type.__name__
            )
    stood_in: list[RelationOption] = [
        RelationToDocument(
            annotated_type=cast(type[Document], document),
            edge_model=edge_model,
            stands_in_for=frozenset(names),
        )
        for (document, edge_model), names in found.items()
    ]
    for (wrapper, edge_model), entities in generic.items():
        stood_in.extend(
            build_relation_options(
                depends_on,
                generic_stand_in_use(wrapper, entities),
                edge_model=edge_model,
                markers=markers,
                stand_ins=False,
            )
        )
    return stood_in


def closed_wrapper_use(annotation: Any) -> Any:
    """For a class with no parameters below a use of a generic wrapper (`class JohnRole(InRole[Person])`): that use
    (`InRole[Person]`). None for anything else"""
    wrappers = (ReifiedRelation, ReifiedRelationDocument, SemanticSpace, Conjunction)
    if not (isclass(annotation) and issubclass(annotation, wrappers)):
        return None
    metadata = getattr(annotation, "__pydantic_generic_metadata__", None) or {}
    if metadata.get("origin") or metadata.get("parameters"):
        return None
    for base in annotation.__mro__[1:]:
        of = getattr(base, "__pydantic_generic_metadata__", None) or {}
        if of.get("origin") and of.get("args") and not of.get("parameters"):
            return base
    return None


def wrapper_uses_below(use: Any) -> list[Any]:
    """The classes declared directly below a use of a generic wrapper, each as the use of it that `use` makes:
    for `InRole[Person]`, `Finer[Person]` of `class Finer[T](InRole[T])` and `JohnRole` of
    `class JohnRole(InRole[Person])`. A class whose parameters the use does not settle (`class Both[A, B](InRole[A])`),
    or that is below another use (`class GroupRole(InRole[Group])`), is not among them"""
    metadata = use.__pydantic_generic_metadata__
    generic, given = metadata["origin"], metadata["args"]
    below: list[Any] = []
    for parameterised in generic.__subclasses__():
        of = parameterised.__pydantic_generic_metadata__
        if of["origin"] is not generic:
            continue
        for subclass in parameterised.__subclasses__():
            own = subclass.__pydantic_generic_metadata__
            if own["origin"] is not None:
                continue
            bound: dict[Any, Any] = {}
            fits = True
            for passed, wanted in zip(of["args"], given, strict=True):
                if isinstance(passed, TypeVar):
                    if bound.setdefault(passed, wanted) != wanted:
                        fits = False
                elif passed != wanted:
                    fits = False
            if not fits or any(p not in bound for p in own["parameters"]):
                continue
            if own["parameters"]:
                below.append(subclass[tuple(bound[p] for p in own["parameters"])])
            else:
                below.append(subclass)
    return sorted(below, key=lambda model: model.__name__)


def build_relation_options(
    depends_on: set[type[_DeclaredClass]],
    annotation: TRelationFieldDefinitionAnnotation,
    edge_model: type[EdgeModel] | None = None,
    markers: tuple[FieldMarker, ...] = (),
    stand_ins: bool = True,
) -> set[RelationOption]:
    """Resolve a relation annotation into one or more relation options.

    Traverses the relation annotation, potentially handling
    - Union[...]
    - ReifiedRelation[T]
    - SemanticSpace[T]
    - Conjunction[T]
    - Document and Entity relations

    Adds the classes the relation depends on to `depends_on` (the model's `_depends_on_classes`), and returns the
    set of Matching `RelationOption` objects for the annotation.

    `stand_ins=False`: what `hooks.stand_ins` would add at this level is left out (the caller adds it, or this is
    the option of a stand-in itself). What a wrapper's parameter stands for takes its own all the same.
    """
    from pangloss_models.model_registry import ModelRegistry

    relation_options = []

    if is_via_edge(annotation):
        annotation, edge_model = get_model_and_edge_type(annotation)

    if is_cites(annotation):
        # (a citation: a node of the citing document that names a document by its id)
        protecting = protects(annotation)
        citation = citation_class() if protecting else unprotected_citation_class()
        depends_on.add(citation)
        options: set[RelationOption] = {
            RelationToCitation(
                annotated_type=citation,
                edge_model=edge_model,
                cited=cited_types(annotation),
                protect=protecting,
            )
        }
        # (what an app has put in the place of something that cannot be cited: `citations.enable_cited_basis`)
        basis = ModelRegistry._model_dict.get(BASIS)
        if protecting and basis is not None and takes_bases(annotation):
            depends_on.add(basis)
            options.add(RelationToDocument(annotated_type=basis, edge_model=edge_model))
        return options

    origin = get_origin(annotation)

    if isclass(origin) and issubclass(origin, UnionType):
        for union_arg in get_args(annotation):
            # (the stand-ins are added once, below, for the whole union)
            relation_options.extend(
                build_relation_options(
                    depends_on,
                    union_arg,
                    edge_model=edge_model,
                    markers=markers,
                    stand_ins=False,
                )
            )

    # (a class below a use of a wrapper, with no parameters of its own: `class JohnRole(InRole[Person])`. It is the
    # use it is below, as a class of its own)
    closed = closed_wrapper_use(annotation)
    if closed is not None:
        annotation_of_use, origin = closed, annotation
    else:
        annotation_of_use = annotation
        origin = (
            annotation.__pydantic_generic_metadata__["origin"]
            if isclass(annotation) and issubclass(annotation, _DeclaredClass)
            else None
        )

    if (
        isclass(annotation)
        and issubclass(annotation, _DeclaredClass)
        and origin
        and isclass(origin)
        and issubclass(
            origin,
            (ReifiedRelation, ReifiedRelationDocument, SemanticSpace, Conjunction),
        )
    ):
        if origin is SemanticSpace:
            raise PanglossModelError(
                f"{annotation.__name__}: a field must be of a subclass of SemanticSpace "
                "(`class Negative[T](SemanticSpace[T]): ...`, then `Negative[...]`), not of SemanticSpace itself"
            )
        type_args = annotation_of_use.__pydantic_generic_metadata__["args"]
        parameters = annotation_of_use.__pydantic_generic_metadata__[
            "origin"
        ].__pydantic_generic_metadata__["parameters"]
        params_type_args = zip(parameters, type_args, strict=True)

        if any(isinstance(t, TypeVar) for t in type_args):
            # (`doubted: list[Sure[T]]` in `class InOffice[T]`: what `T` stands for would have to be put in at each
            # use of the outer wrapper, at every depth, and it is not)
            raise PanglossModelError(
                f"{short_name(annotation)}: a wrapper around the type variable of the class it is declared in is "
                "not supported (a wrapper's own relation can be to its type variable, `list[T]`, or through a "
                f"wrapper of named types, `{origin.__name__}[Person]`)"
            )

        for t in type_args:
            if (
                isclass(t)
                and issubclass(t, (_DeclaredClass))
                and not is_parameterized_generic(t)
            ):
                depends_on.add(t)
        # (a parameter that only computed relations are of takes no stand-in: a `MatchesCriteria[Person]` would
        # otherwise be offered among its own candidates)
        never_given = computed_only_type_vars(origin)
        # (nor does what a stand-in itself holds: someone described is not described as someone described)
        is_stand_in = any(
            isclass(named := ModelRegistry._model_dict.get(stand_in.document))
            and issubclass(origin, named)
            for stand_in in hooks.stand_ins
        )

        type_options = {
            type_var.__name__: ParameterTypeOptions[type[origin]](
                annotated_type=type_arg,
                type_var=type_var,
                type_var_name=type_var.__name__,
                type_options=frozenset(
                    # (the edge model is the relation to the wrapper's; what the wrapper relates to
                    # has its own, if the wrapper declares it)
                    build_relation_options(
                        depends_on,
                        type_arg,
                        markers=markers,
                        stand_ins=not is_stand_in
                        and type_var.__name__ not in never_given,
                    )
                ),
            )
            for type_var, type_arg in params_type_args
        }

        if issubclass(origin, ReifiedRelation):
            depends_on.add(origin)
            relation_options.append(
                RelationToReifiedRelation(
                    annotated_type=annotation,
                    edge_model=edge_model,
                    base_type=origin,
                    parameter_type_options=frozendict(type_options),
                )
            )
        if issubclass(origin, ReifiedRelationDocument):
            depends_on.add(origin)
            relation_options.append(
                RelationToReifiedRelationDocument(
                    annotated_type=annotation,
                    edge_model=edge_model,
                    base_type=origin,
                    parameter_type_options=frozendict(type_options),
                )
            )
        if issubclass(origin, SemanticSpace):
            depends_on.add(origin)
            for concrete_semantic_space in get_concrete_types(origin):
                relation_options.append(
                    RelationToSemanticSpace(
                        annotated_type=annotation,
                        edge_model=edge_model,
                        base_type=concrete_semantic_space,
                        parameter_type_options=frozendict(type_options),
                    )
                )
        if issubclass(origin, Conjunction):
            depends_on.add(origin)
            for concrete_conjunction in get_concrete_types(origin):
                relation_options.append(
                    RelationToConjunction(
                        annotated_type=annotation,
                        edge_model=edge_model,
                        base_type=concrete_conjunction,
                        parameter_type_options=frozendict(type_options),
                    )
                )

        # (the classes below the wrapper, as a field that declares `Person` takes a `Saint`)
        # (a class with no parameters is below its use, not the use itself: it gives nothing here)
        for use_below in [] if closed is not None else wrapper_uses_below(annotation):
            relation_options.extend(
                build_relation_options(
                    depends_on,
                    use_below,
                    edge_model=edge_model,
                    markers=markers,
                    stand_ins=False,
                )
            )

    if isclass(annotation) and issubclass(annotation, Document):
        for concrete_type in get_concrete_types(annotation):
            if concrete_type._meta.abstract:
                continue
            relation_options.append(
                RelationToDocument(
                    annotated_type=concrete_type,
                    edge_model=edge_model,
                )
            )

    if isclass(annotation) and issubclass(annotation, Entity):
        for concrete_type in get_concrete_types(annotation):
            relation_options.append(
                RelationToEntity(
                    annotated_type=concrete_type,
                    edge_model=edge_model,
                )
            )

    if isclass(annotation) and issubclass(annotation, (Trait, NonHeritableTrait)):
        for concrete_type in get_concrete_types(annotation):
            if issubclass(concrete_type, Entity):
                relation_options.append(
                    RelationToEntity(
                        annotated_type=concrete_type,
                        edge_model=edge_model,
                    )
                )
            elif issubclass(concrete_type, Document):
                relation_options.append(
                    RelationToDocument(
                        annotated_type=concrete_type,
                        edge_model=edge_model,
                    )
                )

    # (what may be given in place of the entities: one option for each such document)
    if hooks.stand_ins and stand_ins:
        stood_in = stand_in_options(depends_on, relation_options, markers)
        relation_options = [
            option
            for option in relation_options
            if not (isinstance(option, RelationToDocument) and option.stands_in_for)
        ] + stood_in

    return set(relation_options)


def fixed_relation_names(
    model: type[_DeclaredClass],
    field_name: str,
    type_options: Iterable[RelationOption],
) -> tuple[str, str] | None:
    """The `(name, reverse name)` that a relation must have, if the classes it goes to say so (`__relation_names__`
    on the class: the typology entities, whose relations are always `has_type`, except the fields in
    `__relation_names_except__`: their hierarchy); `None` if none of them do.
    A relation to some such classes and some not, or to classes that name it differently, is an error, and so is
    a field with another name"""
    named = {
        option.annotated_type: names
        for option in type_options
        if (names := getattr(option.annotated_type, "__relation_names__", None))
        and field_name
        not in getattr(option.annotated_type, "__relation_names_except__", ())
    }
    if not named:
        return None
    others = [
        option.annotated_type
        for option in type_options
        if option.annotated_type not in named
    ]
    if others:
        # (a relation to a class that a named class is a subclass of, `Role` and the `RoleType` that is also a `Role`,
        # is an ordinary relation: the named classes are in it only as subclasses)
        if all(
            isclass(other) and any(issubclass(cls, other) for cls in named)
            for other in others
        ):
            return None
        raise PanglossModelError(
            f"{model.__name__}.{field_name} goes to classes whose relations are named differently "
            "(or only some of which have a name fixed): give each its own field"
        )
    wanted = set(named.values())
    if len(wanted) > 1:
        raise PanglossModelError(
            f"{model.__name__}.{field_name} goes to classes whose relations are named differently: "
            "give each its own field"
        )
    (names,) = wanted
    if field_name != names[0]:
        raise PanglossModelError(
            f"{model.__name__}.{field_name} goes to a class whose relations must be called '{names[0]}': "
            f"call the field '{names[0]}'"
        )
    return names


def type_var_relation(
    annotation: Any,
) -> tuple[type[list] | None, TypeVar, type[EdgeModel] | None] | None:
    """If `annotation` is a relation to a type variable, its wrapper, the variable and the edge
    model: `T`, `list[T]`, `ViaEdge[T, Edge]`, `list[ViaEdge[T, Edge]]` (the edge model is then that
    of every relation to what `T` stands for, wherever the generic wrapper is used)"""
    wrapper = None
    if get_origin(annotation) is list:
        wrapper = list
        annotation = get_args(annotation)[0]
    edge_model = None
    metadata = getattr(annotation, "__pydantic_generic_metadata__", None)
    if metadata and metadata["origin"] is ViaEdge:
        annotation, edge_model = metadata["args"]
        if isinstance(annotation, TypeVar) and not (
            isclass(edge_model) and issubclass(edge_model, EdgeModel)
        ):
            raise PanglossModelError(
                f"ViaEdge[{annotation}, ...] must have an EdgeModel as its second argument"
            )
    if isinstance(annotation, TypeVar):
        return wrapper, annotation, edge_model
    return None


def build_relatable_field_definition(
    field_name: str,
    field_info: FieldInfo,
    model: type[_DeclaredClass],
    is_db_field: bool = False,
    subclasses_parent_fields: Iterable[str | FieldSubclassing] | None = None,
) -> RelationFieldDefinition:
    """Build a RelationFieldDefinition from model field metadata.

    `subclasses_parent_fields` are the normalised declarations (see
    `normalise_and_get_subclassed_fields`); if not given, those written in the relation config.

    Supports:
    - TypeVar relation annotations (`T`, `list[T]`: the relations of a generic wrapper)
    - list[X] relations
    - single relations to a Document, Entity, trait or generic

    Applies relation subclassing hints from relation config and records the classes the
    model depends on in `model._depends_on_classes`.
    """
    relation_config = get_relation_config(field_info)
    annotation = field_info.annotation

    if held := type_var_relation(annotation):
        wrapper, type_var, edge_model = held
        type_options: set[RelationOption] = {
            RelationToTypeVar(
                annotated_type=type_var,
                type_var_name=type_var.__name__,
                edge_model=edge_model,
            )
        }

    elif is_list_relatable(annotation):
        # If wrapped in a list, unwrap the list type
        wrapper = list
        inner = get_args(annotation)[0]

        if is_parameterized_generic(inner) and isclass(origin := get_origin(inner)):
            model._depends_on_classes.add(origin)
        elif isclass(inner):
            model._depends_on_classes.add(inner)

        type_options = build_relation_options(
            model._depends_on_classes, inner, markers=field_markers(field_info)
        )

    else:
        wrapper = None

        if is_parameterized_generic(annotation) and isclass(
            origin := get_origin(annotation)
        ):
            model._depends_on_classes.add(origin)
            model._depends_on_classes.update(get_args(annotation))
        else:
            model._depends_on_classes.add(annotation)

        type_options = build_relation_options(
            model._depends_on_classes, annotation, markers=field_markers(field_info)
        )

    check_one_option_for_each_type(model, field_name, type_options)
    check_shares(model, field_name, field_info, wrapper, type_options)
    fixed = fixed_relation_names(model, field_name, type_options)
    default_reified_type = check_default_reified_type(
        model, field_name, type_options, relation_config
    )
    return RelationFieldDefinition(
        field_name=field_name,
        field_on_model=model,
        annotated_type=annotation,
        type_options=type_options,
        subclasses_parent_fields=set(
            subclasses_parent_fields
            if subclasses_parent_fields is not None
            else relation_config.subclasses_parent_fields
            if relation_config
            else ()
        ),
        reverse_name=(
            relation_config.reverse_name
            if relation_config and relation_config.reverse_name
            else fixed[1]
            if fixed
            else f"{field_name}_reverse"
        ),
        wrapper=wrapper,
        db_field=is_db_field,
        bind_to_child_field=relation_config.bind_to_child_field
        if relation_config
        else [],
        validators=extract_validators(field_info),
        description=extract_field_description(field_info),
        markers=field_markers(field_info),
        default_reified_type=default_reified_type,
    )


def check_one_option_for_each_type(
    model: type, field_name: str, type_options: set[RelationOption]
) -> None:
    """A value of a relation says which of the field's types it is by its `type` alone, so a type can be among them
    once: not with two edge models, with an edge model and without, or (a wrapper) for two sets of parameters"""
    found: dict[str, set[tuple[Any, Any]]] = {}
    for option in type_options:
        named = getattr(option, "base_type", None) or option.annotated_type
        if not isclass(named):
            continue
        found.setdefault(named.__name__, set()).add(
            (
                getattr(option, "edge_model", None),
                getattr(option, "parameter_type_options", None),
            )
        )
    for name, ways in sorted(found.items()):
        if len(ways) < 2:
            continue
        edges = sorted(
            {edge.__name__ if edge is not None else "no edge model" for edge, _ in ways}
        )
        if len(edges) > 1:
            how = (
                f"with {' and '.join(edges)}: an edge of the field to a {name} has one edge model "
                "(put the fields of both in one, or use two fields)"
            )
        else:
            how = (
                f"for different types: write the types in one use of it (`{name}[A | B]`), "
                "not two uses"
            )
        raise PanglossModelError(
            f"{model.__name__}.{field_name}: {name} is among the types of the field more than once, {how}"
        )


def sums_to(field_info: FieldInfo) -> list[SumsTo]:
    return [md for md in field_info.metadata if isinstance(md, SumsTo)]


def refuse_shares(model: type, field_name: str, field_info: FieldInfo) -> None:
    """`SumsTo` is for the edges of a list relation, not a literal field"""
    if sums_to(field_info):
        raise PanglossModelError(
            f"{model.__name__}.{field_name}: SumsTo is only for a list relation whose items have an edge "
            "model (`list[ViaEdge[Person, Probability]]`)"
        )


def check_shares(
    model: type,
    field_name: str,
    field_info: FieldInfo,
    wrapper: type[list] | None,
    type_options: set[RelationOption],
) -> None:
    """`SumsTo(field)` is on a list relation, all of whose options have an edge model with an `int` `field`"""
    for shares in sums_to(field_info):
        where = f"{model.__name__}.{field_name}: SumsTo({shares.field!r})"
        if wrapper is None:
            raise PanglossModelError(f"{where} is only for a list relation")
        for option in type_options:
            edge_model = option.edge_model
            if edge_model is None:
                raise PanglossModelError(
                    f"{where}: {getattr(option.annotated_type, '__name__', option.annotated_type)} "
                    "has no edge model, so nothing to share (`ViaEdge[..., EdgeModel]`)"
                )
            found = edge_model.model_fields.get(shares.field)
            if found is None or found.annotation is not int:
                raise PanglossModelError(
                    f"{where}: the edge model {edge_model.__name__} has no int field {shares.field!r}"
                )


def check_default_reified_type(
    model: type,
    field_name: str,
    type_options: set[RelationOption],
    relation_config: RelationConfig | None,
) -> str | None:
    """The name of `RelationConfig(default_reified_type=...)`, which must be one of the reified
    relations of the field, all of whose options must be reified relations"""
    given = relation_config.default_reified_type if relation_config else None
    if given is None:
        return None
    # (`InRole[Agent]` is the class `InRole` too)
    origin = (getattr(given, "__pydantic_generic_metadata__", None) or {}).get("origin")
    name = (origin or given).__name__
    reified = (RelationToReifiedRelation, RelationToReifiedRelationDocument)
    if not all(isinstance(option, reified) for option in type_options):
        raise PanglossModelError(
            f"{model.__name__}.{field_name} has a default_reified_type, but not all of what it "
            "can hold is a reified relation"
        )
    held = {o.base_type.__name__ for o in type_options if isinstance(o, reified)}
    if name not in held:
        raise PanglossModelError(
            f"{model.__name__}.{field_name}: its default_reified_type {name} is not one of the "
            "reified relations it can hold"
        )
    return name


def build_embedded_field_definition(
    field_name: str,
    field_info: FieldInfo,
    model: type[_DeclaredClass],
    is_db_field: bool = False,
) -> EmbeddedFieldDefinition:
    """Construct an embedded field definition for Embedded or union embedded.

    Validates the annotation resolves into concrete embedded candidates and
    returns an `EmbeddedFieldDefinition` with concrete options.
    """
    if TYPE_CHECKING:
        assert is_embedded(field_info.annotation) or is_union_of_embedded(
            field_info.annotation
        )

    field_options: set[type[Embedded]] = get_concrete_types(field_info.annotation)

    if isclass(field_info.annotation):
        model._depends_on_classes.add(field_info.annotation)

    return EmbeddedFieldDefinition(
        field_name=field_name,
        field_on_model=model,
        annotated_type=cast(type[Embedded], field_info.annotation),
        type_options=set(
            EmbeddedOption(annotated_type=option) for option in field_options
        ),
        markers=tuple(
            m for m in field_info.metadata if hasattr(m, "apply_to_embedded")
        ),
        db_field=is_db_field,
        description=extract_field_description(field_info),
    )


def field_markers(field_info: FieldInfo) -> tuple[FieldMarker, ...]:
    return tuple(md for md in field_info.metadata if isinstance(md, FieldMarker))


def get_field_origin_model_and_definition(
    model: type[_DeclaredClass], field_name: str
) -> list[tuple[type[_DeclaredClass], FieldDefinition]]:
    """Find all parent models (including traits, and the classes that the model `Fulfils`) that
    define a given field.

    Returns a list of (origin_model, field_definition) tuples. Used to resolve subclassed fields."""

    parents_with_field: list[tuple[type[_DeclaredClass], FieldDefinition]] = []

    for parent_class in get_all_parent_classes(model):
        # (`Fulfils[X]` is a parent too, but it is not a model: what it fulfils is added below)
        if field_name in getattr(parent_class, "model_fields", {}):
            parents_with_field.append(
                (parent_class, parent_class._meta.fields[field_name])
            )

    for fulfilled_class in sorted(
        get_fulfilled_types(model), key=lambda c: c.__qualname__
    ):
        if field_name in fulfilled_class.model_fields:
            parents_with_field.append(
                (fulfilled_class, fulfilled_class._meta.fields[field_name])
            )

    return parents_with_field


def recursively_add_field_subclassings(
    field_subclassings: set[FieldSubclassing], definition: FieldDefinition
) -> None:
    """Collect all transitive subclassed relation fields into `field_subclassings`.

    Traverses a `RelationFieldDefinition` and its nested parent-field subclassing
    tree, ensuring all indirect subclassing requirements are included.
    """
    if isinstance(definition, RelationFieldDefinition):
        for spf in definition.subclasses_parent_fields:
            assert isinstance(spf, FieldSubclassing)
            assert spf.subclassed_field_definition
            field_subclassings.add(spf)
            recursively_add_field_subclassings(
                field_subclassings=field_subclassings,
                definition=spf.subclassed_field_definition,
            )


def declaring_class(
    model: type[_DeclaredClass], field_name: str, config: RelationConfig
):
    """The most basic class in `model`'s MRO that has this field with this relation config: the class
    that wrote the declaration, which its names are to be resolved against."""
    for cls in reversed(model.mro()):
        info = getattr(cls, "model_fields", {}).get(field_name)
        if info is not None and get_relation_config(info) is config:
            return cls
    return model


def normalise_and_get_subclassed_fields(
    model: type[_DeclaredClass],
) -> tuple[dict[str, FieldSubclassing], dict[str, list[FieldSubclassing]]]:
    """Normalize relation subclass declarations from model fields.

    For each field with relation config subclass declarations, validate the
    target field exists and generate a set of `FieldSubclassing` objects.
    Returns the fields that are subclassed (by name), and, for each relation field of `model`,
    its normalised declarations. (The `RelationConfig` is shared with other classes and is not changed.)
    """

    subclassed_fields = {}
    normalised: dict[str, list[FieldSubclassing]] = {}
    for field_name, field_info in model.model_fields.items():
        if relation_config := get_relation_config(field_info):
            # (a field inherited from a parent is resolved from where it was declared)
            declared_on = declaring_class(model, field_name, relation_config)
            field_subclassings: set[FieldSubclassing] = set()
            for field_subclassing in relation_config.subclasses_parent_fields:
                if isinstance(field_subclassing, FieldSubclassing):
                    if (
                        field_subclassing.field_name
                        not in field_subclassing.field_on_model.model_fields
                    ):
                        raise PanglossModelError(
                            f"{model.__name__}.{field_name} is trying to subclass a field "
                            f"('{field_subclassing.field_on_model.__name__}.{field_subclassing.field_name}') "
                            "that does not exist on a parent class"
                        )

                    recursively_add_field_subclassings(
                        field_subclassings,
                        field_subclassing.field_on_model._meta.fields[
                            field_subclassing.field_name
                        ],
                    )

                    subclassed_fields[field_subclassing.field_name] = FieldSubclassing(
                        field_name=field_subclassing.field_name,
                        disambiguator=field_subclassing.disambiguator,
                        field_on_model=field_subclassing.field_on_model,
                    )

                    field_subclassings.add(
                        subclassed_fields[field_subclassing.field_name]
                    )

                else:
                    assert isinstance(field_subclassing, str)
                    origin_classes_and_definitions = (
                        get_field_origin_model_and_definition(
                            declared_on, field_subclassing
                        )
                    )

                    if not origin_classes_and_definitions:
                        raise PanglossModelError(
                            f"{model.__name__}.{field_name} is trying to subclass a field ('{field_subclassing}') that does not exist on a parent class"
                        )

                    for origin_class, definition in origin_classes_and_definitions:
                        if definition:
                            recursively_add_field_subclassings(
                                field_subclassings, definition
                            )

                        subclassed_fields[field_subclassing] = FieldSubclassing(
                            field_subclassing,
                            disambiguator=None,
                            field_on_model=origin_class,
                        )
                        field_subclassings.add(subclassed_fields[field_subclassing])

            normalised[field_name] = list(field_subclassings)
    return subclassed_fields, normalised


def field_is_from_indirect_non_heritable_model(model: type[_DeclaredClass], field_name):
    """Check whether the field comes from an indirect non-heritable trait.

    Non-heritable trait fields should not be inherited through an indirect path.
    Returns True if the field exists in an indirect non-heritable trait.
    """
    parent_classes = get_all_parent_classes(model)
    indirect_non_heritable_classes: list[type[NonHeritableTrait]] = [
        pc
        for pc in parent_classes
        if model_is_trait(pc)
        and issubclass(pc, NonHeritableTrait)
        and model not in get_direct_instantiations_of_trait(pc)
    ]
    for indirect_nht in indirect_non_heritable_classes:
        if field_name in indirect_nht._meta.fields:
            return True
    return False


def fulfilled_types_in_order(model: type[_DeclaredClass]) -> list[type[_DeclaredClass]]:
    """The classes `model` fulfils (through `Fulfils[...]` parents), in the order they are met, each once.
    (A set would make the order of the fields depend on the hash of the classes.)"""
    found: dict[type[_DeclaredClass], None] = {}
    for parent in model.mro():
        # (each `Fulfils[...]` holds its own classes: not those of `Fulfils`, or of another)
        if isinstance(parent, type) and issubclass(parent, Fulfils):
            for fulfilled in parent.__dict__.get("_fulfilling_types", ()):
                found.setdefault(fulfilled)
    return list(found)


def get_fulfilled_types(model: type[_DeclaredClass]) -> set[type[_DeclaredClass]]:
    """Return all types fulfilled by `model` via `Fulfils` parent classes."""
    return set(fulfilled_types_in_order(model))


def get_fields_on_model(model: type[_DeclaredClass]):
    """Yields an iterable of field name, field info and set of FieldFulfilment objects for a model, removing subclassed
    fields"""

    subclassed_fields, own_normalised = normalise_and_get_subclassed_fields(model)

    fulfilled_types = fulfilled_types_in_order(model)

    fulfilled_normalised: dict[
        type[_DeclaredClass], dict[str, list[FieldSubclassing]]
    ] = {}
    for fulfilled in fulfilled_types:
        fulfilled_subclassed, fulfilled_normalised[fulfilled] = (
            normalise_and_get_subclassed_fields(fulfilled)
        )
        subclassed_fields.update(fulfilled_subclassed)

    # the fields of the classes it fulfils, each once (the first class that has it gives its definition)
    fulfilled_field_names = dict.fromkeys(
        name for fulfilled in fulfilled_types for name in fulfilled.model_fields
    )

    for field_name in fulfilled_field_names:
        if field_name == "type":
            continue

        if field_name in subclassed_fields:
            continue

        having = [f for f in fulfilled_types if field_name in f.model_fields]
        yield (
            field_name,
            having[0].model_fields[field_name],
            set(
                FieldFulfilment(field_name=field_name, fulfils_class=f) for f in having
            ),
            fulfilled_normalised[having[0]].get(field_name),
        )

    # its own fields
    for field_name, field_info in model.model_fields.items():
        if (
            field_name in subclassed_fields
            or field_is_from_indirect_non_heritable_model(model, field_name)
        ):
            continue

        config = get_relation_config(field_info)

        if config:
            yield (
                field_name,
                field_info,
                set(
                    FieldFulfilment(
                        field_name=fsc.field_name, fulfils_class=fsc.field_on_model
                    )
                    for fsc in own_normalised[field_name]
                    if fsc.field_on_model in fulfilled_types
                ),
                own_normalised[field_name],
            )
        else:
            yield field_name, field_info, set(), None


def check_subclass_type(field_definition: RelationFieldDefinition):
    """Validate that subclassed relation field types are compatible.

    For each declared subclassing (from parent field relations), ensure the
    concrete type options of the child field are a subset of the parent.
    Raises a `PanglossModelError` if the type narrowing contract is violated.
    """
    model_name = field_definition.field_on_model.__name__
    for spf in field_definition.subclasses_parent_fields:
        parent = (
            f"{getattr(spf.field_on_model, '__name__', spf.field_on_model)}.{spf.field_name}"
            if isinstance(spf, FieldSubclassing)
            else spf
        )
        if not isinstance(spf, FieldSubclassing) or not isinstance(
            spf.subclassed_field_definition, RelationFieldDefinition
        ):
            raise PanglossModelError(
                f"{model_name}.{field_definition.field_name} subclasses {parent}, "
                "which is not a relation: only a relation can be narrowed by a relation"
            )

        field_type_options = set(
            flatten(
                get_concrete_types(f.annotated_type)
                for f in field_definition.type_options
            )
        )
        subclassed_field_type_options = set(
            flatten(
                get_concrete_types(f.annotated_type)
                for f in spf.subclassed_field_definition.type_options
            )
        )

        if not field_type_options.issubset(subclassed_field_type_options):
            raise PanglossModelError(
                f"{model_name}.{field_definition.field_name} subclasses {parent} "
                "but is not of the same type or narrowing of type"
            )


def extract_field_description(field_info: FieldInfo) -> str | None:
    """The description of a field: that of its `RelationConfig`, else the `description` of its
    `Field(...)`, else a bare string given in `Annotated[...]`"""
    relation_config = get_relation_config(field_info)
    if relation_config and relation_config.description:
        return relation_config.description

    if field_info.description:
        return field_info.description

    strings = [str(md) for md in field_info.metadata if isinstance(md, str)]
    return strings[0] if strings else None


def check_model_fields_are_allowed(model: type[_DeclaredClass]) -> None:
    """The names a model may not use, and the models that may not have relations"""
    for field_name in model.model_fields:
        if field_name in RESERVED_FIELD_NAMES:
            raise PanglossModelError(
                f"'{field_name}' is a Pangloss reserved name and cannot be used as a model field "
                f"in ({model.__name__}): the models made from it have a field of that name"
            )

    if issubclass(model, EdgeModel):
        for field_name, field_info in model.model_fields.items():
            check_edge_model_field(model, field_name, field_info.annotation)
    elif issubclass(model, AnnotatedValue):
        for field_name, field_info in model.model_fields.items():
            check_annotated_value_field(model, field_name, field_info.annotation)


def node_held(annotation: Any) -> tuple[str, Any] | None:
    """What a field holds that is not a literal, as `(what, the class)`: an annotated value (one or a list), an
    embedded object, or a relation; None for a literal"""
    item = get_list_item_type(annotation)
    for held in (annotation, item):
        if isclass(held) and issubclass(held, AnnotatedValue):
            return "annotated value", held
    for held in (annotation, item):
        if isclass(held) and issubclass(held, Embedded):
            return "embedded", held
    if is_relatable(annotation) or is_list_relatable(annotation):
        return "relation", item if item is not None else annotation
    return None


def check_edge_model_field(model: type, field_name: str, annotation: Any) -> None:
    """The values of an edge are literals, stored on the edge: no node can hang from one"""
    held = node_held(annotation)
    if held is None:
        return
    what, of = held
    where = f"EdgeModel {model.__name__}.{field_name}"
    if what == "annotated value":
        raise PanglossModelError(
            f"{where}: an edge model cannot hold an annotated value (`{short_name(of)}`): the values of an edge are "
            f"literals, kept on the edge. Give the edge model what the annotation says as literal fields of its own"
        )
    if what == "embedded":
        raise PanglossModelError(
            f"{where}: an edge model cannot hold an embedded object (`{short_name(of)}`): the values of an edge are "
            f"literals, kept on the edge. Give the edge model the fields of {short_name(of)} as literal fields of "
            f"its own"
        )
    raise PanglossModelError(
        f"{where}: an edge model does not support relations (`{short_name(of)}`): an edge cannot be the start of "
        f"another. Put the values and this relation on a reified relation (`ReifiedRelation`) in the edge's place: its node "
        f"can have relations"
    )


def check_annotated_value_field(model: type, field_name: str, annotation: Any) -> None:
    """An annotated value is a map of literals, the value and what is said of it: no node can hang from one"""
    held = node_held(annotation)
    if held is None:
        return
    what, of = held
    where = f"AnnotatedValue {model.__name__}.{field_name}"
    if what == "annotated value":
        raise PanglossModelError(
            f"{where}: an annotated value cannot hold another (`{short_name(of)}`): it is one map of literals. "
            f"Declare the field as the literal it annotates, or give {model.__name__} the other's fields as its own"
        )
    if what == "embedded":
        raise PanglossModelError(
            f"{where}: an annotated value cannot hold an embedded object (`{short_name(of)}`): it is one map of "
            f"literals. Give {model.__name__} the fields of {short_name(of)} as literal fields of its own"
        )
    raise PanglossModelError(
        f"{where}: an annotated value does not support relations (`{short_name(of)}`): it is a map of literals, not "
        f"a node. Declare an embedded object (`Embedded`) in its place: it is a node, and can have relations"
    )


def is_generic_wrapper(model: type[_DeclaredClass]) -> bool:
    """A generic wrapper (`Negative`, `InRole`, ...), or a use of one (`Negative[Statement]`): its
    fields are in terms of its type variables, and are defined on the wrapper itself"""
    return model.__pydantic_generic_metadata__["origin"] is not None or model in (
        AnnotatedValue,
        Conjunction,
        ReifiedRelation,
        ReifiedRelationDocument,
        SemanticSpace,
    )


def define_wrapper_field(
    model: type[_DeclaredClass],
    field_name: str,
    field_info: FieldInfo,
    is_db_field: bool,
) -> bool:
    """Define a field of a generic wrapper that is in terms of its type variable. Returns whether it
    was one. (These are in addition to the definition any field gets, below.)"""
    definition: FieldDefinition | None = None

    if issubclass(model, AnnotatedValue) and field_name == "value":
        definition = LiteralTypeVarFieldDefinition(
            field_name=field_name,
            field_on_model=model,
            annotated_type=cast(TypeVar, field_info.annotation),
            type_var_name=str(field_info.annotation),
            db_field=is_db_field,
            description=extract_field_description(field_info),
        )
        model._meta.field_definitions.add_field(
            name=field_name, field_definition=definition
        )
        found = True
    else:
        found = False

    # (the fields of a subclass of SemanticSpace or Conjunction are all relations to what the
    # wrapper stands for)
    for base in (SemanticSpace, Conjunction):
        if (
            issubclass(model, base)
            and model is not base
            and model.__pydantic_generic_metadata__["origin"] is None
        ):
            definition = build_relatable_field_definition(
                field_name, field_info, model, is_db_field=is_db_field
            )
            model._meta.field_definitions.add_field(
                name=field_name, field_definition=definition
            )
            found = True

    if issubclass(model, (ReifiedRelation, ReifiedRelationDocument)):
        if get_origin(field_info.annotation) and type_var_relation(
            field_info.annotation
        ):
            definition = build_relatable_field_definition(
                field_name, field_info, model, is_db_field=is_db_field
            )
            model._meta.field_definitions.add_field(
                name=field_name, field_definition=definition
            )
            found = True

    return found


def define_field(
    model: type[_DeclaredClass],
    field_name: str,
    field_info: FieldInfo,
    is_db_field: bool,
    subclasses_parent_fields: Iterable[str | FieldSubclassing] | None = None,
) -> FieldDefinition | None:
    """The definition of a field, by what its type is. None if the type is not one that is supported."""
    if optional := optional_object(field_info.annotation):
        if isclass(optional) and issubclass(optional, AnnotatedValue):
            # (the models of an annotated value have no rule for its being left out: refused, not made required)
            raise PanglossModelError(
                f"{model.__name__}.{field_name}: an optional annotated value is not supported: "
                f"`{short_name(optional)} | None`. Declare it as `{short_name(optional)}`, or as "
                f"`list[{short_name(optional)}]`, which may be empty",
                fix="drop_optional",
            )
        # `Person | None`, `Date | None`: a single relation or embedded object that may be absent, defined as the
        # single one is, and marked optional
        field_info = copy(field_info)
        field_info.annotation = optional
        definition = define_field(
            model, field_name, field_info, is_db_field, subclasses_parent_fields
        )
        return replace(definition, optional=True) if definition else None
    annotation = field_info.annotation

    if is_embedded(annotation) or is_union_of_embedded(annotation):
        return build_embedded_field_definition(
            field_name, field_info, model, is_db_field=is_db_field
        )

    if isclass(annotation) and issubclass(annotation, AnnotatedValue):
        return AnnotatedValueFieldDefinition(
            field_on_model=model,
            field_name=field_name,
            annotated_type=annotation,
            db_field=is_db_field,
            description=extract_field_description(field_info),
            markers=field_markers(field_info),
        )

    # (a list of annotated values is a list of maps)
    item = get_list_item_type(annotation)
    if isclass(item) and issubclass(item, AnnotatedValue):
        return AnnotatedValueFieldDefinition(
            field_on_model=model,
            field_name=field_name,
            annotated_type=item,
            db_field=is_db_field,
            description=extract_field_description(field_info),
            markers=field_markers(field_info),
            many=True,
        )

    if is_relatable(annotation) or is_list_relatable(annotation):
        definition = build_relatable_field_definition(
            field_name,
            field_info,
            model,
            is_db_field=is_db_field,
            subclasses_parent_fields=subclasses_parent_fields,
        )
        check_subclass_type(definition)
        return definition

    if is_list_of_literal(annotation):
        check_enum_values_in(annotation)
        return build_list_field_definition(
            field_name, field_info, model, is_db_field=is_db_field
        )

    if is_literal(annotation):
        check_enum_values_in(annotation)
        refuse_shares(model, field_name, field_info)
        return LiteralFieldDefinition(
            field_on_model=model,
            field_name=field_name,
            annotated_type=annotation,
            validators=constraints_of(
                field_info.metadata, f"{model.__name__}.{field_name}"
            ),
            markers=tuple(
                md for md in field_info.metadata if isinstance(md, FieldMarker)
            ),
            default=field_info.default,
            default_factory=field_info.default_factory,
            db_field=is_db_field,
            description=extract_field_description(field_info),
        )

    return None


SUPPORTED_TYPES = (
    "Supported: a literal (str, int, float, bool, Decimal, date, datetime, time, timedelta, UUID, a URL, an "
    "email address, a Literal[...], an Enum, a TypedDict of these, or a list, set or tuple of these), another "
    "Pangloss model (a relation), an Embedded, or an AnnotatedValue"
)


def optional_object(annotation: Any) -> Any:
    """`Person | None` (or `Person | Place | None`, `Date | None`) as `Person`; None if the annotation is not a single
    relation or embedded object made optional"""
    if not annotation_is_optional(annotation):
        return None
    members = [member for member in get_args(annotation) if member is not NoneType]
    inner = members[0] if len(members) == 1 else Union[*members]  # type: ignore[valid-type]
    if is_embedded(inner) or is_union_of_embedded(inner) or is_relatable(inner):
        return inner
    return None


def short_name(annotation: Any) -> str:
    """`Person`, `Person | Place`: a type as the class declared it, without the module"""
    if isclass(annotation) and get_origin(annotation) is None:
        return annotation.__name__
    return repr(annotation).replace("typing.", "")


def unsupported_error(
    model: type, field_name: str, annotation: Any
) -> PanglossModelError:
    """Why a field's type is refused, naming what to use instead where that can be told"""
    where = f"{model.__name__}.{field_name}"
    inner = literals.without_none(annotation)
    if annotation_is_optional(annotation) and is_list_relatable(inner):
        return PanglossModelError(
            f"{where}: an optional list of relations is not supported: `list[{short_name(get_args(inner)[0])}]` "
            "already may be empty (`[]`); declare the field as that",
            fix="drop_optional",
        )
    reason = literals.explain_unsupported(annotation)
    if reason:
        return PanglossModelError(f"{where}: {annotation!r} is not supported: {reason}")
    return PanglossModelError(
        f"Unsupported type for field {where}: {annotation!r}. {SUPPORTED_TYPES}"
    )


def check_declared_class(model: type[_DeclaredClass]) -> None:
    """What a declared class says that the models made from it will not have, said now rather than found later.

    A `@field_validator` is copied to the models that are written, so it must be of a field that those models
    have as the class declares it: a literal, a list, an annotated value or `label` (a relation is a reference
    or a nested model there); otherwise it is an error. Its methods and properties are copied to the generated
    models (`declared_members`), so one with the name of a field of theirs, or of an operation Pangloss gives them
    (`save`, `get`, ...), is an error. A `@computed_field` or a `model_config` of the class's own is not on any
    generated model (`Person(...)` is `Person.Create(...)`): a warning says so."""
    name = model.__name__
    decorators = model.__pydantic_decorators__
    own_fields = model._meta.fields
    value_fields = {
        *own_fields.literal_fields,
        *own_fields.annotated_value_fields,
        "label",
    }
    for decorator in decorators.field_validators.values():
        if decorator.cls_ref.startswith("pangloss_models."):
            continue
        for field_name in decorator.info.fields:
            if field_name in value_fields:
                continue
            if field_name in own_fields:
                raise PanglossModelError(
                    f"{name}.{decorator.func.__name__}: a field_validator of {field_name!r} cannot be carried: "
                    f"in the generated models that field is a relation or an embedded object, not the value "
                    f"the class declares. Validate it with a model_validator(mode='after') instead"
                )
            raise PanglossModelError(
                f"{name}.{decorator.func.__name__}: a field_validator of {field_name!r}, which is not a field "
                f"of {name}"
            )

    left_behind: list[str] = []
    for field_name, decorator in decorators.computed_fields.items():
        if not decorator.cls_ref.startswith("pangloss_models."):
            left_behind.append(f"the computed field {field_name!r}")
    if left_behind:
        warnings.warn(
            f"{name} declares {', '.join(left_behind)}, which the models made from it (Create, Update, View, "
            f"HeadView) do not have: it would change what the API gives. Make it a property (which they have) or "
            "a field that a create_validator fills in",
            PanglossModelWarning,
            stacklevel=2,
        )
    for attribute in declared_members(model):
        if attribute in model.model_fields or attribute in GENERATED_FIELD_NAMES:
            raise PanglossModelError(
                f"{name}.{attribute}: a method or property of the same name as a field of the models made from "
                f"{name}"
            )
        if attribute in OPERATION_NAMES:
            raise PanglossModelError(
                f"{name}.{attribute}: a method or property of the same name as one Pangloss gives the class or its "
                f"models ({', '.join(sorted(OPERATION_NAMES))}), which it would hide"
            )
    parent = next(
        (
            base
            for base in model.__mro__[1:]
            if hasattr(base, "model_config") and not hasattr(base, "_fulfilling_types")
        ),
        None,
    )
    if parent is not None and model.model_config != parent.model_config:
        warnings.warn(
            PanglossModelWarning(
                f"{name} has a model_config of its own, which the models made from it do not take: they have "
                "their own (camelCase aliases, names accepted too, extra keys refused on Create and Update)",
                model=model,
                member="model_config",
                fix="remove_member",
            ),
            stacklevel=2,
        )


# (what the generated models have that a declared class does not say: a method of that name would hide it)
GENERATED_FIELD_NAMES = {
    "id",
    "type",
    "meta",
    "create_new",
    "edge_properties",
    "semantic_spaces",
    "context_path",
}
OPERATION_NAMES = {
    "save",
    "get",
    "get_for_edit",
    "delete",
    "undelete",
    "list",
    "search",
    "autocomplete",
    "references",
}


def declared_members(model: type) -> dict[str, Any]:
    """The methods and properties a declared class has from the classes a project or an app declared (itself, its
    bases, its traits): what is copied to the models made from it, so that `Person(...)` (a `Person.Create`) and
    what is read back (a `Person.HeadView`) have them. Not pydantic's validators, nor `write_checks`'s, which are
    the validators of those models, and not what Pangloss's or pydantic's own classes have"""
    members: dict[str, Any] = {}
    for klass in reversed(model.__mro__):
        if klass is object or klass.__module__.startswith(
            ("pangloss_models.", "pydantic.")
        ):
            continue
        decorated = set()
        if isinstance(klass, type) and issubclass(klass, BaseModel):
            found = klass.__pydantic_decorators__
            decorated = (
                set(found.field_validators)
                | set(found.model_validators)
                | set(found.computed_fields)
                | set(found.field_serializers)
                | set(found.model_serializers)
                | set(found.validators)
                | set(found.root_validators)
            )
        for attribute, value in vars(klass).items():
            if (
                (attribute.startswith("__") and attribute.endswith("__"))
                or attribute in decorated
                or hasattr(BaseModel, attribute)
                or is_marked(value)
            ):
                continue
            if isinstance(
                value, (property, classmethod, staticmethod)
            ) or inspect.isfunction(value):
                members[attribute] = value
    return members


def with_optional_lifted(field_info: FieldInfo) -> FieldInfo:
    """`Annotated[int, Ge(1)] | None` read as `Annotated[int | None, Ge(1)]`.

    Both say "a whole number of at least 1, or nothing", and the first is the natural way to write it. Pydantic keeps
    what is in the `Annotated` with the member of the union, not with the field, where the definitions look for the
    validators and markers: so the type was refused as unsupported, though each half of it is supported."""
    annotation = field_info.annotation
    if not annotation_is_optional(annotation):
        return field_info
    members = [member for member in get_args(annotation) if member is not NoneType]
    if len(members) != 1 or get_origin(members[0]) is not Annotated:
        return field_info
    inner, *metadata = get_args(members[0])
    lifted = copy(field_info)
    lifted.annotation = inner | None
    lifted.metadata = []
    for item in metadata:
        # (a `Field(...)` in the `Annotated` holds its own: `Field(ge=1, description="...")`)
        if isinstance(item, FieldInfo):
            lifted.metadata.extend(item.metadata)
            lifted.description = lifted.description or item.description
        else:
            lifted.metadata.append(item)
    lifted.metadata.extend(field_info.metadata)
    return lifted


def check_computed(
    model: type[_DeclaredClass],
    field_name: str,
    definition: FieldDefinition,
    field_info: FieldInfo,
) -> None:
    """A field marked `Computed()` is one the server can keep: a literal or a list of them that may be left out,
    or a relation that may have nothing in it. Nobody gives it a value when the document is made"""
    # (asked of the annotation: the definition of an embedded field does not keep every marker)
    if not is_computed(definition) and not any(
        isinstance(item, Computed) for item in field_info.metadata
    ):
        return
    where = f"{model.__name__}.{field_name}"
    if isinstance(definition, RelationFieldDefinition):
        if not (definition.wrapper or definition.optional):
            raise PanglossModelError(
                f"{where}: a computed relation is a list, or optional (`X | None`): it has nothing in it until "
                "the server fills it"
            )
        return
    if isinstance(definition, (LiteralFieldDefinition, ListFieldDefinition)):
        if not (
            definition.has_default or annotation_is_optional(definition.annotated_type)
        ):
            raise PanglossModelError(
                f"{where}: a computed value needs a default (`= 0`, `= []`) or to be optional (`X | None`): it "
                "has none until the server gives it one"
            )
        return
    raise PanglossModelError(
        f"{where}: Computed() is for a relation, a literal or a list of literals"
    )


def initialise_field_definitions(model: type[_DeclaredClass]):
    """Initialise and register field definitions for the model.

    Iterates through all fields (including inherited fulfilments) and creates the
    appropriate field definitions, including literal/list/embedded/relation
    field types, while applying subclassing rules and relation config.
    """
    check_model_fields_are_allowed(model)

    for field_name, declared_info, field_fulfilment, normalised in get_fields_on_model(
        model
    ):
        with reported(model, field_name):
            field_info = with_optional_lifted(declared_info)
            is_db_field = any(
                isclass(md) and issubclass(md, DBField) or isinstance(md, DBField)
                for md in field_info.metadata
            )

            # Fields of the generic wrapper base classes (`target: list[T]`) and of their
            # parametrisations (`Negative[Statement]`) are defined elsewhere (or on the
            # unparametrised subclass), so are never "unsupported".
            is_wrapper_field = define_wrapper_field(
                model, field_name, field_info, is_db_field
            )
            supported_as_wrapper_field = is_generic_wrapper(model) or is_wrapper_field

            if is_list_of_embedded(field_info.annotation):
                raise PanglossModelError(
                    f"{model.__name__}.{field_name}: lists of Embedded objects are not supported (a field can "
                    "have only one). If each is a thing of its own, make it a Document"
                )
            # (whatever the field is, what it is annotated with must be something that is carried)
            constraints_of(field_info.metadata, f"{model.__name__}.{field_name}")

            definition = define_field(
                model, field_name, field_info, is_db_field, normalised
            )
            if definition is not None:
                check_computed(model, field_name, definition, field_info)
                # (what a class that `Fulfils` another must hold for every field it has from it, of any
                # kind: without them it is not that class)
                definition.field_required_to_fulfil.update(field_fulfilment)
                model._meta.field_definitions.add_field(
                    name=field_name, field_definition=definition
                )
            elif not supported_as_wrapper_field:
                raise unsupported_error(model, field_name, field_info.annotation)

    with reported(model, "contents"):
        limit_contents(model)

    check_declared_class(model)


def limit_contents(model: type[_DeclaredClass]) -> None:
    """The length of a semantic space's `contents`, as if the class had annotated it so: every space holds at least
    one item (`MinLen(1)`: a space of nothing says nothing), and a unary one (`SemanticSpaceMeta.is_unary`, as the
    class has it, inherited or set) one at most (`MaxLen(1)`). The generated models refuse what is outside and the
    export says the lengths (the models' own messages: `common.one_item_only`, `common.at_least_one_item`). A larger
    `MaxLen` of the class's own on a unary space becomes 1; a `MinLen` of more than one there can never be met, and
    is refused"""
    if model is SemanticSpace or not issubclass(model, SemanticSpace):
        return
    definition = model._meta.fields.get("contents")
    if not isinstance(definition, RelationFieldDefinition):
        return
    validators = list(definition.validators)
    least = max((v.min_length for v in validators if isinstance(v, MinLen)), default=0)
    if least < 1:
        validators = [v for v in validators if not isinstance(v, MinLen)]
        validators.append(MinLen(1))
    if message := one_item_only(model):
        if least > 1:
            raise PanglossModelError(
                f"{model.__name__}.contents: MinLen({least}) asks for at least {least} items, but {message}. "
                f"Leave the MinLen out, or make it MinLen(1)"
            )
        most = [v.max_length for v in validators if isinstance(v, MaxLen)]
        if not most or min(most) > 1:
            validators = [v for v in validators if not isinstance(v, MaxLen)]
            validators.append(MaxLen(1))
    if validators != list(definition.validators):
        model._meta.field_definitions.add_field(
            name="contents",
            field_definition=replace(definition, validators=validators),
        )
