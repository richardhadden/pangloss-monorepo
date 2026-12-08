"""The checks at `initialise()` of `Searchable()` and `Searchable(of=...)` (`pangloss_models.markers`): that the field
is text (`str`, `str | None`, `list[str]`), not a relation, an embedded object, an annotated value or a field the
server computes; that `of` names a relation of the class (one it inherits will do) that reaches an entity, directly or
through wrappers; and, of a generic wrapper whose marked relation is its type variable (`target: list[T]`), that each
use of it in the models gives that relation an entity to reach.

Each class is checked with the fields it has, those it inherits included. A class is refused only for what it says
itself: a fault its nearest checked parent has too is the parent's (as `check_degree_fields` does)"""

from collections.abc import Iterable
from typing import Any

from pangloss_models import literals
from pangloss_models.diagnostics import reported
from pangloss_models.exceptions import AtString, PanglossModelError, did_you_mean
from pangloss_models.field_definitions import (
    AnnotatedValueFieldDefinition,
    EmbeddedFieldDefinition,
    FieldDefinition,
    ListFieldDefinition,
    LiteralFieldDefinition,
    RelationFieldDefinition,
    RelationToTypeVar,
)
from pangloss_models.markers import Computed, Searchable, searchable_markers

TEXT = "`str`, `str | None` or `list[str]`"
REACHES = "(`Person`, `list[Person]`, `Person | None`, or through a wrapper: `InRole[Person]`)"


def is_text(annotation: Any) -> bool:
    """Whether a field's type is text, or a list of text (perhaps `| None`): `str` itself, as `pangloss_models.literals`
    stores it with no format. Not a URL, a UUID, an email address, an enum or a `Literal[...]` choice"""
    tp = literals._plain(literals.without_none(literals._plain(annotation)))
    item = literals.collection_item_type(tp)
    if item is not None:
        tp = literals._plain(item)
    codec = literals.codec_for(tp)
    return codec is not None and codec.storage == "str" and not codec.format


def _marked(marker: Searchable) -> str:
    return f"Searchable(of={marker.of!r})" if marker.of else "Searchable()"


def field_faults(
    model: type, field_name: str, marks: list[Searchable]
) -> list[tuple[tuple, str]]:
    """What is wrong with the `Searchable` markers of one field of the class: each a key (the same fault in a class
    below has the same) and the message"""
    name = model.__name__
    where = f"{name}.{field_name}"
    fields: dict[str, FieldDefinition] = dict(model._meta.fields)  # ty: ignore[unresolved-attribute]
    definition = fields.get(field_name)
    info = model.model_fields[field_name]  # ty: ignore[unresolved-attribute]
    if any(isinstance(m, Computed) for m in info.metadata):
        return [
            (
                ("computed", field_name),
                f"{where}: Searchable is not for a field the server computes (`Computed()`): nobody writes it, so "
                "its text is not there when the node is written. Take Searchable off it",
            )
        ]
    if isinstance(definition, RelationFieldDefinition):
        return [
            (
                ("relation", field_name),
                f"{where}: Searchable is for a field of text ({TEXT}), and this is a relation. To find an entity by "
                f"text this class says of it, put `Searchable(of={field_name!r})` on a field of text of {name}",
            )
        ]
    if isinstance(definition, EmbeddedFieldDefinition):
        embedded = getattr(definition.annotated_type, "__name__", "the embedded class")
        return [
            (
                ("embedded", field_name),
                f"{where}: Searchable is for a field of text ({TEXT}), and this holds an embedded object. Put it on "
                f"the fields of text of {embedded} itself",
            )
        ]
    if isinstance(definition, AnnotatedValueFieldDefinition):
        return [
            (
                ("annotated", field_name),
                f"{where}: Searchable is not supported on an annotated value (`WithCertainty[str]`) yet. Put it on "
                f"a field of plain text ({TEXT})",
            )
        ]
    if not isinstance(
        definition, (LiteralFieldDefinition, ListFieldDefinition)
    ) or not is_text(info.annotation):
        return [
            (
                ("text", field_name),
                f"{where}: Searchable is for a field of text ({TEXT}), and this is "
                f"`{literals.type_text(literals._plain(info.annotation))}` (a URL, a UUID, an enum or a choice of "
                "values is not text to find an item by). Take Searchable off it",
            )
        ]

    found: list[tuple[tuple, str]] = []
    seen: set[str | None] = set()
    for marker in marks:
        if marker.of in seen:
            found.append(
                (
                    ("twice", field_name, marker.of),
                    f"{where} is marked {_marked(marker)} twice: once is enough",
                )
            )
        seen.add(marker.of)
    for of in sorted(o for o in seen if o is not None):
        said = f"{where}: Searchable(of={of!r})"
        relation = fields.get(of)
        candidates = sorted(
            n for n, d in fields.items() if isinstance(d, RelationFieldDefinition)
        )
        if relation is None:
            # (`of` may be given by position, `Searchable("named")`: the language server finds it by keyword only)
            found.append(
                (
                    ("missing", field_name, of),
                    f"{said}: {name} has no field {of!r}. `of` names the relation of {name} to the entity the "
                    "text is said of." + did_you_mean(of, candidates),
                )
            )
        elif not isinstance(relation, RelationFieldDefinition):
            found.append(
                (
                    ("not_relation", field_name, of),
                    f"{said}: {name}.{of} is not a relation. `of` names the relation of {name} to the entity the "
                    f"text is said of {REACHES}; for text of the item itself, write `Searchable()`",
                )
            )
        elif not _may_reach_an_entity(model, of):
            found.append(
                (
                    ("no_entity", field_name, of),
                    f"{said}: {name}.{of} reaches no entity (only documents). `of` names a relation that reaches "
                    f"an entity {REACHES}, which is what a search finds by the text; for text of the item itself, "
                    "write `Searchable()`",
                )
            )
    return found


def _may_reach_an_entity(model: type, relation: str) -> bool:
    """Whether the relation reaches an entity as declared; a generic's relation to its type variable may, and each use
    of the generic is checked (`use_faults`)"""
    from pangloss_models.search_text import reach

    definition = model._meta.fields[relation]  # ty: ignore[unresolved-attribute]
    if any(isinstance(o, RelationToTypeVar) for o in definition.type_options):
        return True
    return bool(reach(model, relation).entities)


def use_faults(model: type) -> list[tuple[type, str, str]]:
    """The uses of a generic wrapper in which a relation that its fields say text of reaches no entity: each the
    holder, its field, and the message"""
    from pangloss_models.search_text import reach, said_of

    found: list[tuple[type, str, str]] = []
    for relation, marked in said_of(model).items():
        definition = model._meta.fields.get(relation)  # ty: ignore[unresolved-attribute]
        if not isinstance(definition, RelationFieldDefinition) or not any(
            isinstance(o, RelationToTypeVar) for o in definition.type_options
        ):
            continue
        for holder, field in reach(model, relation).empty_uses:
            found.append(
                (
                    holder,
                    field,
                    f"{holder.__name__}.{field}: the {model.__name__} of this field reaches no entity through its "
                    f"`{relation}`, and {model.__name__}.{marked[0]} is Searchable(of={relation!r}), text said of "
                    f"the entity there. Give the {model.__name__} an entity class (`{model.__name__}[Person]`), or "
                    "use another class for what is not an entity",
                )
            )
    return found


def faults(model: type) -> list[tuple[str, tuple, str]]:
    """What is wrong with the `Searchable` fields of the class: each the field, a key and the message"""
    found: list[tuple[str, tuple, str]] = []
    for field_name, info in model.model_fields.items():  # ty: ignore[unresolved-attribute]
        marks = searchable_markers(info.metadata)
        if marks:
            found += [
                (field_name, key, message)
                for key, message in field_faults(model, field_name, marks)
            ]
    return found


def _is_checked(model: Any) -> bool:
    # (a parametrisation, `InRole[Person]`, has the fields of its generic, which is checked)
    metadata = getattr(model, "__pydantic_generic_metadata__", None) or {}
    return (
        isinstance(model, type)
        and getattr(model, "model_fields", None) is not None
        and getattr(getattr(model, "_meta", None), "fields", None) is not None
        and metadata.get("origin") is None
    )


def check_searchable(models: Iterable[type]) -> None:
    checked = [model for model in models if _is_checked(model)]
    known = set(checked)
    for model in checked:
        parent = next((c for c in model.__mro__[1:] if c in known), None)
        inherited = (
            {key for _, key, _ in faults(parent)} if parent is not None else set()
        )
        relations = tuple(
            sorted(model._meta.fields.relation_fields)  # ty: ignore[unresolved-attribute]
        )
        for field_name, key, message in faults(model):
            if key in inherited:
                continue
            with reported(model, field_name):
                raise PanglossModelError(
                    message,
                    # (a name that is not a field: the language server underlines it and offers the closest)
                    at_string=AtString("of", key[2], relations)
                    if key[0] in ("missing", "not_relation", "no_entity")
                    else None,
                )
    for model in checked:
        for holder, field, message in use_faults(model):
            with reported(holder, field):
                raise PanglossModelError(message)
