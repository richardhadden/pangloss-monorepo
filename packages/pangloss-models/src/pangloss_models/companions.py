"""Companion documents: a document offered with a new entity, and written with it (implementation_docs/companion-documents.md).

An entity declares them in its `Meta` (`Entity.Meta(companions=[Companion(...)])`). When one of the entity is made, the
interface offers each companion that fits where it is made (`offered`); a companion that is filled in is written in
the same transaction as the entity, with the entity put in the field of each part that is for it (`entity_field`).

The declaration is not data: a change to it is not a migration. Its names are strings (the entity is usually declared
before the documents that refer to it) and are checked at `initialise()` (`check_companions`)."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, cast

from pangloss_models import hooks
from pangloss_models.meta_options import MetaOptions


# (names that start with a vowel letter and are said with a consonant: "a Unit", "a User", "a European")
_SAID_WITH_A = ("uni", "use", "usu", "uti", "eu", "one", "once")


def a_or_an(name: object, capital: bool = False) -> str:
    """The name with its article, for a message: `an Identification`, `a Person`"""
    text = str(name)
    lowered = text.lower()
    vowel = lowered[:1] in ("a", "e", "i", "o", "u") and not lowered.startswith(
        _SAID_WITH_A
    )
    article = "an" if vowel else "a"
    return f"{article.capitalize() if capital else article} {text}"


def _tuple(value: Any) -> tuple:
    return (
        tuple(value) if isinstance(value, (list, tuple, set, frozenset)) else (value,)
    )


@dataclass(frozen=True, kw_only=True)
class CompanionPart:
    """A document the companion holds in its `field`, offered already added: `type` is its class, `entity_field` its
    relation that the new entity is put in. The relation may hold the entity directly, or through wrappers (a
    reified relation, `InRole[Person]`, or a conjunction of one relation): then the entity is put in the wrapper
    the relation's `default_reified_type` names, or the one way there is (`entity_way`). `space`: the part is held
    in a semantic space of `field` (`"Negative"`, of `list[Statement | Negative[Statement]]`), as its one content"""

    type: str
    entity_field: str
    space: str | None = None


@dataclass(frozen=True, kw_only=True)
class CopyFromOuter:
    """A field of the document the entity is made from (its head), copied into a field of the companion (`to`, by
    default the same name). A relation is copied as a value of its own, as a field binding copies"""

    field: str
    to: str | None = None

    @property
    def target(self) -> str:
        return self.to or self.field


@dataclass(frozen=True, kw_only=True)
class Within:
    """Offered when the entity is made from the form of a document: one whose head is of one of `heads` (with the types
    below them; none: any), from one of `fields` (`"Statement.involves"`, with the fields that stand for it; none: any),
    of a document of one of `holders` (with the types below; none: any)"""

    heads: tuple[str, ...] = ()
    fields: tuple[str, ...] = ()
    holders: tuple[str, ...] = ()

    def __post_init__(self):
        for name in ("heads", "fields", "holders"):
            object.__setattr__(self, name, _tuple(getattr(self, name)))


@dataclass(frozen=True)
class Standalone:
    """Offered when the entity is made on its own (its own page; a dialog with no document behind it)"""


@dataclass(frozen=True, kw_only=True)
class Companion(MetaOptions):
    """A document offered with a new entity of the class that declares it.

    `document` is its class (a document that can be made on its own). With `field`, a list relation of it, the
    companion holds `parts`, each a document with a relation for the entity; without, the companion is itself the
    one part, and `entity_field` is its relation for the entity. `copies` are taken from the document the entity is
    made from. `offered` says where it is offered (any of them; none: everywhere)"""

    name: str
    document: str
    field: str | None = None
    parts: tuple[CompanionPart, ...] = ()
    entity_field: str | None = None
    copies: tuple[CopyFromOuter, ...] = ()
    offered: tuple[Within | Standalone, ...] = ()

    def __post_init__(self):
        for name in ("parts", "copies", "offered"):
            object.__setattr__(self, name, _tuple(getattr(self, name)))

    @property
    def slots(self) -> tuple[tuple[str | None, str], ...]:
        """Where the entity goes: (the type of each part, or `None` for the companion itself; the field)"""
        if self.field is None:
            return ((None, self.entity_field or ""),)
        return tuple((part.type, part.entity_field) for part in self.parts)


@dataclass(frozen=True)
class Step:
    """One of the wrappers the new entity is put in, outermost first: its type as JSON names it (`InRole`), the field
    of it that holds the next wrapper or the entity (`target`), and whether that field is a list"""

    type: str
    field: str
    many: bool


# (how many wrappers deep the entity may be: `Identification[WeightedAlternative[Person]]` is two. As far as the
# interface's search for an entity goes into a relation, `relationLayout.ts`)
MOST_STEPS = 3


def _relations(model: type) -> dict[str, Any]:
    from pangloss_models.field_definitions import RelationFieldDefinition

    fields = getattr(getattr(model, "_meta", None), "fields", None) or {}
    return {
        name: definition
        for name, definition in fields.items()
        if isinstance(definition, RelationFieldDefinition)
    }


def concrete_entities(entity: type) -> set[type]:
    """The classes an entity of `entity` can be (an abstract one's companions are those of the classes below it)"""
    from pangloss_models.model_registry import ModelRegistry

    return {
        m
        for m in ModelRegistry.all_models().values()
        if isinstance(m, type)
        and issubclass(m, entity)
        and getattr(m, "__metatype__", None) == "Entity"
        and not cast(Any, m)._meta.abstract
    }


def _ways(definition: Any, wanted: set[type], depth: int) -> list[tuple[Step, ...]]:
    """Each way a relation holds every class of `wanted`: directly (`()`), or through the wrappers of a way"""
    from pangloss_models.field_definitions import (
        RelationToConjunction,
        RelationToReifiedRelation,
        RelationToReifiedRelationDocument,
    )

    if wanted <= {option.annotated_type for option in definition.type_options}:
        return [()]
    if depth == 0:
        return []
    found: list[tuple[Step, ...]] = []
    for option in definition.type_options:
        relations = _relations(option.annotated_type)
        if isinstance(
            option, (RelationToReifiedRelation, RelationToReifiedRelationDocument)
        ):
            inner_name = "target"
        elif isinstance(option, RelationToConjunction) and len(relations) == 1:
            # (a conjunction of one relation, as `WeightedAlternative`: one with several, a cause and a result, says
            # nothing of which the entity is)
            (inner_name,) = relations
        else:
            continue
        inner = relations.get(inner_name)
        if inner is None:
            continue
        step = Step(option.base_type.__name__, inner_name, inner.wrapper is not None)
        found += [(step, *rest) for rest in _ways(inner, wanted, depth - 1)]
    return found


def entity_way(holder: type, field_name: str, entity: type) -> tuple[Step, ...]:
    """Where in the relation `field_name` of `holder` a new entity of `entity` is put: `()` in the relation itself,
    else in each of the wrappers of the way, outermost first. Of the ways there are, the shortest that starts with
    the relation's `default_reified_type` if it has one; `ValueError` (its message what is wrong) if there is none,
    or more than one, as `check_companions` says at `initialise()`"""
    definition = _relations(holder).get(field_name)
    if definition is None:
        raise ValueError(f"{holder.__name__} has no relation called {field_name!r}")
    ways = _ways(definition, concrete_entities(entity), MOST_STEPS)
    if () in ways:
        return ()
    default = getattr(definition, "default_reified_type", None)
    if default is not None:
        ways = [way for way in ways if way[0].type == default]
    if not ways:
        held = sorted(
            getattr(o, "base_type", o.annotated_type).__name__
            for o in definition.type_options
        )
        raise ValueError(
            f"{holder.__name__}.{field_name} cannot hold {a_or_an(entity.__name__)}, directly or in a reified relation "
            f"(it holds {', '.join(held)})"
        )
    shortest = min(len(way) for way in ways)
    ways = list(dict.fromkeys(way for way in ways if len(way) == shortest))
    if len(ways) > 1:
        raise ValueError(
            f"{holder.__name__}.{field_name} can hold {a_or_an(entity.__name__)} in "
            + " or ".join("[".join(step.type for step in way) for way in ways)
            + ": say which with `RelationConfig(default_reified_type=...)` on the field"
        )
    return ways[0]


def part_space(document: type, field_name: str, part: CompanionPart) -> Any:
    """The semantic space option of the relation `field_name` of `document` that holds `part` (its `space`), or None
    if the part is held directly or there is none such"""
    from pangloss_models.field_definitions import RelationToSemanticSpace

    definition = _relations(document).get(field_name)
    if definition is None or part.space is None:
        return None
    for option in definition.type_options:
        if (
            isinstance(option, RelationToSemanticSpace)
            and option.base_type.__name__ == part.space
        ):
            contents = _relations(option.annotated_type).get("contents")
            held = (
                {o.annotated_type.__name__ for o in contents.type_options}
                if contents
                else set()
            )
            if part.type in held:
                return option
    return None


def companions_of(model: type) -> tuple[Companion, ...]:
    """The companions an entity class has (its own, or those it inherits)"""
    return tuple(getattr(getattr(model, "_meta", None), "companions", None) or ())


def companion_named(model: type, name: str) -> Companion | None:
    return next((c for c in companions_of(model) if c.name == name), None)


def _refused(message: str, *path: str | int):
    from pangloss_models.exceptions import PanglossWriteRefused

    error = PanglossWriteRefused(message)
    error.path = path
    return error


def _key_in(data: dict, name: str) -> str | None:
    """The key `data` has for the field `name`: as it is, or as it is in the JSON"""
    from pydantic.alias_generators import to_camel

    return next((k for k in (name, to_camel(name)) if k in data), None)


def companion_create(
    entity: type, entity_id: Any, name: str, document: dict[str, Any]
) -> Any:
    """The `Create` of the companion `name` of the class `entity`, from `document` as it is sent (by the interface:
    the parts that are filled in, without the entity), with a reference to the entity (`entity_id`) put in the field
    of each part that is for it. `PanglossWriteRefused`, with the `path` in `document`, for what the declaration does
    not allow; a pydantic `ValidationError` of the companion's model if it is not valid"""
    from pangloss_models.model_registry import ModelRegistry

    companion = companion_named(entity, name)
    if companion is None:
        names = ", ".join(c.name for c in companions_of(entity)) or "none"
        raise _refused(
            f"{entity.__name__} has no companion called {name!r} (it has: {names})"
        )
    model = ModelRegistry.all_models()[companion.document]
    data = dict(document)
    given_type = data.get("type")
    if given_type is not None and given_type != companion.document:
        raise _refused(
            f"The companion {name!r} is {a_or_an(companion.document)}, not {a_or_an(given_type)}",
            "type",
        )
    data["type"] = companion.document
    reference = {"type": entity.__name__, "id": str(entity_id)}

    def refuse_given(given: Any, where: str, *path: str | int) -> None:
        """Refused, unless what was sent in the entity's place is nothing, or the entity's own reference"""
        if given is None:
            return
        given_ids = [
            g.get("id")
            for g in (given if isinstance(given, list) else [given])
            if isinstance(g, dict)
        ]
        if given_ids != [str(entity_id)]:
            raise _refused(
                f"{where} is filled in by the server with the new {entity.__name__}: leave it out",
                *path,
            )

    def one(
        given: Any, where: str, *path: str | int
    ) -> tuple[dict[str, Any] | None, tuple[str | int, ...]]:
        """The one item sent at a place that holds the entity's wrapper (alone, or in a list of one), and its path"""
        if isinstance(given, list):
            if len(given) > 1:
                raise _refused(
                    f"{where} holds the new {entity.__name__}, in one item: not {len(given)}",
                    *path,
                )
            given = given[0] if given else None
            path = (*path, 0)
        if given is not None and not isinstance(given, dict):
            raise _refused(f"{where} holds an item here", *path)
        return given, path

    def wrapped(
        given: dict[str, Any] | None, way: tuple[Step, ...], *path: str | int
    ) -> dict[str, Any]:
        """The wrappers of `way` round the entity, with what was sent of them (their own fields: a role)"""
        step, rest = way[0], way[1:]
        if given is not None and given.get("type") not in (None, step.type):
            raise _refused(
                f"The new {entity.__name__} is put in {a_or_an(step.type)} here, not {a_or_an(given.get('type'))}",
                *path,
                "type",
            )
        item = {**(given or {}), "type": step.type}
        key = _key_in(item, step.field)
        inner = item.pop(key) if key is not None else None
        where = f"{step.type}.{step.field}"
        if not rest:
            refuse_given(inner, where, *path, key or step.field)
            value: Any = reference
        else:
            sent, at = one(inner, where, *path, key or step.field)
            value = wrapped(sent, rest, *at)
        item[step.field] = [value] if step.many else value
        return item

    def put(
        item: dict[str, Any], field_name: str, holder: type, *path: str | int
    ) -> None:
        definition = cast(Any, holder)._meta.fields[field_name]
        way = entity_way(holder, field_name, entity)
        key = _key_in(item, field_name)
        given = item.pop(key) if key is not None else None
        where = f"{holder.__name__}.{field_name}"
        if not way:
            refuse_given(given, where, *path, key or field_name)
            value: Any = reference
        else:
            sent, at = one(given, where, *path, key or field_name)
            value = wrapped(sent, way, *at)
        item[field_name] = [value] if definition.wrapper else value

    if companion.field is None:
        put(data, companion.entity_field or "", model)
    else:
        key = _key_in(data, companion.field) or companion.field
        parts = list(data.get(key) or [])
        if not parts:
            raise _refused(
                f"The companion {name!r} has no parts: send it only if one is filled in",
                key,
            )
        declared = {part.type: part for part in companion.parts}
        spaces = {part.space for part in companion.parts if part.space}
        models = ModelRegistry.all_models()
        seen: set[str] = set()
        filled = []
        for index, given in enumerate(parts):
            item = dict(given) if isinstance(given, dict) else given
            item_type = item.get("type") if isinstance(item, dict) else None
            # (a part held in a semantic space: the space, with the part its one content)
            space: dict[str, Any] | None = None
            at: tuple[str | int, ...] = (key, index)
            contents_key, many = "contents", False
            if item_type in spaces:
                space = item
                contents_key = _key_in(space, "contents") or "contents"
                many = isinstance(space.get(contents_key), list)
                inner, at = one(
                    space.get(contents_key), str(item_type), key, index, contents_key
                )
                item = dict(inner) if inner is not None else {}
                item_type = item.get("type")
            part = declared.get(item_type) if isinstance(item_type, str) else None
            if part is None or part.space != (space or {}).get("type"):
                if part is not None and part.space is not None:
                    says = f"The part {item_type} is held in {a_or_an(part.space)}"
                elif part is not None:
                    says = f"The part {item_type} is not held in {a_or_an((space or {}).get('type'))}"
                else:
                    says = f"{a_or_an(item_type, capital=True)} is not one of its parts (they are: {', '.join(declared)})"
                raise _refused(says, *at, "type")
            assert isinstance(item_type, str)  # (it names a declared part)
            if item_type in seen:
                raise _refused(f"The part {item_type} is given twice", *at, "type")
            seen.add(item_type)
            put(item, part.entity_field, models[item_type], *at)
            if space is not None:
                space[contents_key] = [item] if many else item
                item = space
            filled.append(item)
        data[key] = filled
    return cast(Any, model).Create.model_validate(data)


async def save_with_companions(
    self: Any,
    companions: dict[str, dict[str, Any]],
    detail: bool = False,
    instructions: Mapping[str, Any] | None = None,
    **options: Any,
) -> tuple[Any, list[Any]]:
    """`Entity.Create(...).save_with_companions({name: document, ...})`: the entity, and each companion named (as it
    is sent: without the entity, which is put in it), made in one transaction (`create_heads`). Gives the entity's
    `ReferenceView` and the companions', or with `detail` their `HeadView`s. A refusal of a companion has the `path`
    `("companions", index, "document", ...)`, its index in the order given (the API's body has the same shape).
    `instructions`: as for `save()`, checked before anything is made, and asked for each head"""
    from pangloss_models.creators import creators_asked, requested_creators, writing_as
    from pangloss_models.together import create_heads

    instructions = hooks.checked_instructions(instructions)
    creators = (
        creators_asked(options.get("created_by"), options.get("toolchain"))
        or requested_creators.get()
    )
    with writing_as(creators):
        entity = self._to_db_model()
    made = []
    for index, (name, document) in enumerate(companions.items()):
        try:
            made.append(companion_create(self._owner, entity.id, name, document))
        except Exception as error:
            path = getattr(error, "path", None)
            if isinstance(path, tuple):
                cast(Any, error).path = ("companions", index, "document", *path)
            raise
    written = await create_heads(
        entity, *made, detail=detail, instructions=instructions, **options
    )
    return written[0], written[1:]
