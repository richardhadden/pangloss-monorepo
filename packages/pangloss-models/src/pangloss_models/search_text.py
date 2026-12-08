"""What the models say of the text a search of a class reads beside labels (`Searchable`, `pangloss_models.markers`;
implementation_docs/search-text.md). Pure functions over the declared models, for the storage of `search_folded`,
the worker that keeps `search_arriving` and the searches, which all ask here rather than read the markers themselves.

- **Own text**: a class's fields marked `Searchable()` (`own_fields`). A node of the class keeps their words, folded
  and distinct, as one text (`own_text`), written with the node.
- **Text said of an entity**: a class's fields marked `Searchable(of="named")`: what a node of the class says of the
  entities its relation `named` reaches, directly or through wrappers (`says_of`, `Says`). The entity classes that can
  be reached are the targets (`target_classes`), with their subclasses.
- A search of a class reads more than labels when the class, or one below it, has own text or is a target
  (`has_search_text`). A head whose tree can hold a node that says text of an entity is one whose write changes what
  is said (`holding_heads`). `digest` is a hash of all of it, to tell that the declarations changed.

Words are cut and folded as a search's words are (`pangloss_models.autocomplete.search_words`), so a word kept is a
word the backends' `search_patterns` find. They are kept whole: Memgraph's text index keeps no word of 40 bytes or
more, which is as true of a label.

What is worked out is kept until the models change (`clear`, called where `computed.clear` is)."""

import hashlib
import json
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from typing import Any

from frozendict import frozendict

from pangloss_models.autocomplete import search_words
from pangloss_models.field_definitions import (
    EmbeddedFieldDefinition,
    RelationFieldDefinition,
    RelationToCitation,
    RelationToEntity,
    RelationToTypeVar,
)
from pangloss_models.initialise_models.initialise_incoming_relation_definitions import (
    entities_reached,
    recursive_get_target_of_wrappers,
)
from pangloss_models.markers import searchable_markers

# The kinds of class whose items are nodes (a trait is none: its fields are on the classes that have it)
NODE_KINDS = frozenset(
    {
        "Document",
        "Entity",
        "Embedded",
        "ReifiedRelation",
        "ReifiedRelationDocument",
        "SemanticSpace",
        "Conjunction",
    }
)


@dataclass(frozen=True)
class Says:
    """A class whose nodes say text of the entities a relation reaches (`Searchable(of=relation)`).

    `model`: the class's name, which is the `type` of each of its nodes and one of their labels. For a generic wrapper
    (`IdentificationFromText[T]`) it is the generic's name, which every use has (`IdentificationFromText[Person]` is
    written as a node of the type and label `IdentificationFromText`). A node of a class below has the labels of the
    classes above it (not of a generic above it), and its class has an entry of its own: match the `type` to take
    each node once.
    `fields`: the properties of the node that hold the text (Python's names, as they are stored), in the order the
    class declares them.
    `relation`: the relation's name, which is the type of its forward edge from the node. What is at the other end is
    the entity, or a wrapper (a reified relation, a conjunction, a semantic space, an alternative) on the way to it.
    `targets`: the entity classes that can be at the end, by name, each that is not abstract (subclasses included),
    sorted. For a generic wrapper whose relation is its type variable, those of every use of it in the models"""

    model: str
    fields: tuple[str, ...]
    relation: str
    targets: tuple[str, ...]


@dataclass(frozen=True)
class Reach:
    """What a relation of a class can reach: the entity classes, not abstract, subclasses included; and, of a
    generic's relation to its type variable, the uses of the generic (the holder and its field) in which it reaches
    none"""

    entities: frozenset[type]
    empty_uses: tuple[tuple[type, str], ...] = ()


_own: dict[type, tuple[str, ...]] = {}
_kept: dict[Any, Any] = {}


def clear() -> None:
    """Forget what was worked out (the models have changed: `ModelRegistry._reset`, a class declared, `finalise`)"""
    _own.clear()
    _kept.clear()


def _declared(model: Any) -> Any:
    # (a parametrisation, `InRole[Person]`, has the fields of its generic)
    origin = (getattr(model, "__pydantic_generic_metadata__", None) or {}).get("origin")
    return origin or model


def _registered() -> list[type]:
    """The declared classes, not their parametrisations, that have fields"""
    from pangloss_models.model_registry import ModelRegistry

    return [
        model
        for model in ModelRegistry._models
        if getattr(getattr(model, "_meta", None), "fields", None) is not None
        and getattr(model, "model_fields", None) is not None
        and _declared(model) is model
    ]


def _is_node_class(model: Any) -> bool:
    """Whether items of the class are written as nodes of its own type: not abstract, not a trait"""
    from pangloss_models.utils import model_is_trait

    return (
        getattr(model, "__metatype__", None) in NODE_KINDS
        and not model_is_trait(model)
        and not getattr(model._meta, "abstract", False)
    )


# --- the item's own text ----------------------------------------------------------------------------------------------


def own_fields(model: type) -> tuple[str, ...]:
    """The names (Python's) of the fields of the class marked `Searchable()`, those it inherits included, in the order
    the class has them"""
    model = _declared(model)
    found = _own.get(model)
    if found is None:
        found = _own[model] = tuple(
            name
            for name, info in model.model_fields.items()
            if any(m.of is None for m in searchable_markers(info.metadata))
        )
    return found


def classes_with_own_fields() -> list[type]:
    """The classes whose nodes keep `search_folded`: those whose items are nodes of their own type (not abstract, not
    a trait; a generic wrapper as itself, not its uses) with a field of their own text (`own_fields`), by name"""
    return sorted(
        (
            model
            for model in _registered()
            if _is_node_class(model) and own_fields(model)
        ),
        key=lambda model: model.__name__,
    )


def words(texts: Iterable[str]) -> list[str]:
    """The distinct words of the texts, cut and folded as a search's words are (`search_words`: "Zürich" is `zurich`,
    "Straße" `strasse`, punctuation cuts), in the order first met"""
    found: dict[str, None] = {}
    for text in texts:
        for word in search_words(text):
            found.setdefault(word, None)
    return list(found)


def _texts(name: str, value: Any) -> list[str]:
    """The texts of a field's value: none for None, the text, or the texts of a list"""
    items = list(value) if isinstance(value, (list, tuple, set, frozenset)) else [value]
    items = [item for item in items if item is not None]
    for item in items:
        if not isinstance(item, str):
            raise TypeError(
                f"{name}: a field marked Searchable holds text, and was given {type(item).__name__}"
            )
    return items


def own_text(model: type, values: Mapping[str, Any]) -> str | None:
    """What a node of the class keeps as `search_folded`, given its field values by Python's names: the distinct words
    of its `own_fields` (`words`), joined by single spaces, in the order of the fields and then of the words; None when
    there is none (a class with no such field, or fields empty). A field left out of `values` has no words"""
    texts: list[str] = []
    for name in own_fields(model):
        texts += _texts(name, values.get(name))
    return " ".join(words(texts)) or None


# --- text said of entities --------------------------------------------------------------------------------------------


def _concrete(classes: Iterable[type]) -> frozenset[type]:
    """The classes, and the classes below them, that are not abstract and are declared now"""
    from pangloss_models.model_registry import ModelRegistry
    from pangloss_models.utils import get_concrete_types

    registered = ModelRegistry._model_set
    found: set[type] = set()
    for cls in classes:
        found |= {c for c in get_concrete_types(cls) if c in registered}
    return frozenset(found)


def _walk(options: Iterable[Any]) -> Iterator[Any]:
    """The options of a relation, and those inside the wrappers among them, at any depth"""
    for option in options:
        yield option
        for parameter in (
            getattr(option, "parameter_type_options", None) or {}
        ).values():
            yield from _walk(parameter.type_options)


def _uses() -> dict[type, list[tuple[type, str, Any]]]:
    """The uses of each generic wrapper in the models (`InRole[Person]` in a relation, at any depth): by the wrapper
    class, the holder, its field and the option, which has what the type variables stand for"""
    if "uses" not in _kept:
        found: dict[type, list[tuple[type, str, Any]]] = {}
        for holder in _registered():
            for name, definition in holder._meta.fields.relation_fields.items():  # ty: ignore[unresolved-attribute]
                for option in _walk(definition.type_options):
                    base = getattr(option, "base_type", None)
                    if base is not None and option.parameter_type_options:
                        found.setdefault(base, []).append((holder, name, option))
        _kept["uses"] = found
    return _kept["uses"]


def reach(model: type, relation: str) -> Reach:
    """The entity classes a relation of the class can reach, directly or through the wrappers on its way (as an
    entity's incoming relations are found: `entities_reached`); for a generic's relation to its type variable
    (`target: list[T]`), through what the variable stands for in each use of the generic. A document (a stand-in such
    as review's `Unreconciled`) is not reached"""
    definition = model._meta.fields.get(relation)  # ty: ignore[unresolved-attribute]
    if not isinstance(definition, RelationFieldDefinition):
        return Reach(frozenset())
    direct = [entity for entity, _ in entities_reached(definition)]
    found = list(direct)
    type_vars = {
        option.type_var_name
        for option in definition.type_options
        if isinstance(option, RelationToTypeVar)
    }
    empty: list[tuple[type, str]] = []
    if type_vars:
        for holder, field, option in _uses().get(model, ()):
            stood_for = frozendict(
                {
                    name: parameter
                    for name, parameter in option.parameter_type_options.items()
                    if name in type_vars
                }
            )
            in_use = recursive_get_target_of_wrappers(stood_for, [])
            if not in_use and not direct:
                empty.append((holder, field))
            found += in_use
    return Reach(_concrete(found), tuple(dict.fromkeys(empty)))


def said_of(model: type) -> dict[str, tuple[str, ...]]:
    """The fields of the class marked `Searchable(of=...)`, by the relation they say text of, those it inherits
    included, in the order the class has them"""
    model = _declared(model)
    found: dict[str, list[str]] = {}
    for name, info in model.model_fields.items():
        for marker in searchable_markers(info.metadata):
            if marker.of is not None and name not in found.get(marker.of, []):
                found.setdefault(marker.of, []).append(name)
    return {relation: tuple(fields) for relation, fields in found.items()}


def says_of() -> list[Says]:
    """Every class whose nodes say text of entities, one entry for each of its relations that a marked field names,
    by the class's name and then the relation's. A class that is abstract has none (it has no nodes); nor has a
    relation that reaches no entity"""
    if "says" not in _kept:
        found: list[Says] = []
        for model in _registered():
            if not _is_node_class(model):
                continue
            for relation, fields in said_of(model).items():
                targets = reach(model, relation).entities
                if targets:
                    found.append(
                        Says(
                            model=model.__name__,
                            fields=fields,
                            relation=relation,
                            targets=tuple(sorted(t.__name__ for t in targets)),
                        )
                    )
        _kept["says"] = sorted(found, key=lambda s: (s.model, s.relation))
    return list(_kept["says"])


def target_classes() -> frozenset[str]:
    """The names of the entity classes (not abstract) that text can be said of, and so can have arriving text"""
    if "targets" not in _kept:
        _kept["targets"] = frozenset(
            target for says in says_of() for target in says.targets
        )
    return _kept["targets"]


def has_search_text(model: type) -> bool:
    """Whether a search of the class reads more than labels: whether the class, or a class below it (a subclass, or a
    class that has the trait), has fields of its own text, or is a class text can be said of"""
    from pangloss_models.model_registry import ModelRegistry
    from pangloss_models.utils import get_concrete_types

    model = _declared(model)
    key = ("has", model)
    if key not in _kept:
        below = {
            c
            for c in get_concrete_types(model, include_abstract=True)
            if c in ModelRegistry._model_set
        }
        targets = target_classes()
        _kept[key] = any(
            own_fields(c) or c.__name__ in targets for c in {model, *below}
        )
    return _kept[key]


# --- which heads can hold a node that says text of an entity ----------------------------------------------------------


def _held(model: type) -> set[type]:
    """The classes of the nodes a node of the class can hold directly: the documents and wrappers of its relations
    (through the wrappers on their way), its embedded objects, each with the classes below it. Not an entity, nor
    what a citation names, which are not part of the tree"""
    from pangloss_models.model_registry import ModelRegistry
    from pangloss_models.utils import generic_get_subclasses

    found: set[type] = set()
    for definition in model._meta.fields.values():  # ty: ignore[unresolved-attribute]
        if isinstance(definition, RelationFieldDefinition):
            for option in _walk(definition.type_options):
                if isinstance(
                    option, (RelationToEntity, RelationToCitation, RelationToTypeVar)
                ):
                    continue
                held = getattr(option, "base_type", None) or option.annotated_type
                if isinstance(held, type):
                    found.add(_declared(held))
        elif isinstance(definition, EmbeddedFieldDefinition):
            found |= {option.annotated_type for option in definition.type_options}
    for cls in list(found):
        if hasattr(cls, "__pydantic_generic_metadata__") and hasattr(cls, "_meta"):
            found |= generic_get_subclasses(cls, include_abstract=True)  # ty: ignore[invalid-argument-type]
    return {cls for cls in found if cls in ModelRegistry._model_set}


def holding_heads() -> frozenset[str]:
    """The names of the head classes (documents that can be a head, and entities; not abstract) whose tree can hold a
    node that says text of an entity (`says_of`): the class itself, or a class nested in it at any depth, as a
    document it contains, a wrapper (reified relation, conjunction, semantic space), an embedded object, or what one
    of those holds. A write of a head of such a class can change what is said of an entity"""
    if "heads" not in _kept:
        from pangloss_models.model_bases.document import Document
        from pangloss_models.model_bases.entity import Entity

        saying = {says.model for says in says_of()}
        found: set[str] = set()
        if saying:
            held: dict[type, set[type]] = {}
            for model in _registered():
                if not (
                    _is_node_class(model) and issubclass(model, (Document, Entity))
                ):
                    continue
                if issubclass(model, Document) and not model._meta.create_directly:
                    continue
                seen: set[type] = set()
                waiting: list[type] = [model]
                while waiting:
                    cls = waiting.pop()
                    if cls in seen:
                        continue
                    seen.add(cls)
                    if cls.__name__ in saying:
                        found.add(model.__name__)
                        break
                    if cls not in held:
                        held[cls] = _held(cls)
                    waiting += held[cls] - seen
        _kept["heads"] = frozenset(found)
    return _kept["heads"]


def digest() -> str:
    """A hash of what the models declare of search text (each class's own fields, what each class says of which
    entities, the heads that can hold it): the same models give the same, and a change of any of it another"""
    if "digest" not in _kept:
        declared = {
            "own": {
                model.__name__: list(fields)
                for model in _registered()
                if _is_node_class(model) and (fields := own_fields(model))
            },
            "says": [
                [says.model, list(says.fields), says.relation, list(says.targets)]
                for says in says_of()
            ],
            "heads": sorted(holding_heads()),
        }
        text = json.dumps(declared, sort_keys=True, separators=(",", ":"))
        _kept["digest"] = hashlib.sha256(text.encode()).hexdigest()
    return _kept["digest"]
