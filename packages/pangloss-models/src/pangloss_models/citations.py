"""A document that cites a document: `Cites[T]` (implementation_docs/entity-identity.md, part 3).

A relation to a document is containment: the document is written with the one that holds it, and belongs to it. A
**citation** is the other way of naming a document: by its id, without containing it, as an entity is referred to.

```python
class SameAs(Document):
    evidence: list[Cites[Statement]] = []        # payload: [{"type": "Activity", "id": "…"}]
```

Each citation is a small node of the citing document, a `PGCitation`, with the id of what it cites: nothing points
into the cited document, which is written again whole on every save. What may be cited is any document node of a
class `T` allows, a head document or a part of one.

Two things are built on it (implementation_docs/derived-edges-and-documents.md, part 3), neither of which the core
knows the use of:

- **a citation that does not protect** (a subclass of `Cites` with `protect = False`): read and shown as a citation
  is, but what it cites may be changed and deleted freely, and is never marked changed. Its node is of a class of its
  own, `PGUnprotectedCitation`, so that the work done for what is cited (who cites this, before every save of it)
  does not see it;
- **a cited basis** (`PGCitedBasis`): one item of a `Cites` field that stands for something that cannot itself be
  cited, and holds citations of what that rests on (`basis`) with a record of what was chosen (`via_*`). An installed
  app makes one of a citation (`hooks.resolve_citation`). There is such a class only if an app has asked for it
  (`enable_cited_basis`).

What the database does with them (the check that the target is there, the record of what was cited, the protection
of what is cited) is in the storage package (`pangloss_cypher.citations`).
"""

import contextlib
import contextvars
from collections.abc import Generator
from typing import Any, ClassVar, Literal, TypedDict, TypeVar
from uuid import UUID

from pydantic import BaseModel, model_validator

from pangloss_models.exceptions import PanglossModelError

CITATION = "PGCitation"
UNPROTECTED = "PGUnprotectedCitation"
BASIS = "PGCitedBasis"
# (the classes of a node that names a document by its id)
CITATION_TYPES = (CITATION, UNPROTECTED)

# The marks of a cited basis (`derivation_state`): what it was made of has changed since, or is not there any more
BASIS_CHANGED = "changed"
BASIS_LOST = "lost"

# What a write sets on a citation, whatever was sent for it
WRITTEN_BY_SERVER = ("target_head_id", "cited_version", "cited_hash", "cited_label")

# What a read works out about what is cited, as it is now: never stored
WORKED_OUT = (
    "target_label",
    "target_head_type",
    "target_head_label",
    "target_spaces",
    "target_state",
)


def naming_nodes() -> list[tuple[str, str]]:
    """The classes of node by which a document names another by its id, with the property that holds the id: a
    citation (`target_id`) of each kind, and a cited basis (`via_id`, what was chosen), of those the models have
    (none in a project without `Cites`). A search, and criteria, take an id given for a `Cites` field to be of what
    these name"""
    from pangloss_models.model_registry import ModelRegistry

    models = ModelRegistry._model_dict
    named = [(name, "target_id") for name in CITATION_TYPES if name in models]
    if BASIS in models:
        named.append((BASIS, "via_id"))
    return named


def citation_class() -> type:
    """The class of a citation node: declared the first time a `Cites[...]` is written (so a project without
    citations has no such model), and again after the registry is reset"""
    from pangloss_models.model_registry import ModelRegistry

    existing = ModelRegistry._model_dict.get(CITATION)
    if existing is not None:
        return existing
    declared = _declare_citation()
    if _basis_enabled:
        basis_class()
    return declared


def _declare_citation() -> type:
    from pangloss_models.model_bases.document import Document

    class PGCitation(Document):
        """A citation of a document (`Cites[T]`): which document node, and what is recorded of it"""

        target_id: UUID
        """The id of the document node that is cited"""
        target_type: str
        """Its class"""
        changed_since_cited: bool = False
        """Set when what is cited was changed, by a write that acknowledged the citation. It stays until the citing
        document is saved with it false: that is how a person says they have looked"""

        # (set by the write: sent values are not kept)
        target_head_id: UUID | None = None
        """The head document the cited node is in (itself, if it is a head)"""
        cited_version: int | None = None
        """The version of that head when the citation was written"""
        cited_hash: str | None = None
        """A hash of what was cited, in a normal form (`pangloss_cypher.citations.content_hash`)"""

        cited_label: str | None = None
        """What it was called then"""

        # (worked out by a read, from what is cited as it is now: never stored)
        target_label: str | None = None
        target_head_type: str | None = None
        target_head_label: str | None = None
        target_spaces: list[str] = []
        target_state: str = "there"
        """`there`; `removed` (nothing has the id any more, or it was deleted); `hidden` (it is in a document the
        reader may not see: nothing else of it is given)"""

        _meta = Document.Meta(
            require_label=False,
            create_directly=False,
            global_search=False,
            indexes=["target_id", "target_head_id"],
        )

        @model_validator(mode="before")
        @classmethod
        def from_reference(cls, data: Any) -> Any:
            """`{"type": "Activity", "id": "…"}`, as a reference to an entity is written: a citation of it"""
            if not isinstance(data, dict):
                return data
            if data.get("type") in (None, CITATION) or "target_id" in data:
                return data
            if "id" not in data:
                return data
            return {
                "type": CITATION,
                "target_id": data["id"],
                "target_type": data["type"],
            }

    return PGCitation


def unprotected_citation_class() -> type:
    """The class of a citation that does not protect what it cites: declared the first time such a field is
    written. It records less than a citation (nothing is compared with it later): the head, the class and the label
    of what it cites"""
    from pangloss_models.model_bases.document import Document
    from pangloss_models.model_registry import ModelRegistry

    existing = ModelRegistry._model_dict.get(UNPROTECTED)
    if existing is not None:
        return existing

    class PGUnprotectedCitation(Document):
        """A citation that does not protect what it cites (a `Cites` with `protect = False`)"""

        target_id: UUID
        target_type: str

        # (set by the write: sent values are not kept)
        target_head_id: UUID | None = None
        cited_label: str | None = None

        # (worked out by a read, from what is cited as it is now: never stored)
        target_label: str | None = None
        target_head_type: str | None = None
        target_head_label: str | None = None
        target_spaces: list[str] = []
        target_state: str = "there"

        _meta = Document.Meta(
            require_label=False,
            create_directly=False,
            global_search=False,
            indexes=["target_id", "target_head_id"],
        )

        @model_validator(mode="before")
        @classmethod
        def from_reference(cls, data: Any) -> Any:
            if not isinstance(data, dict):
                return data
            if data.get("type") in (None, UNPROTECTED) or "target_id" in data:
                return data
            if "id" not in data:
                return data
            return {
                "type": UNPROTECTED,
                "target_id": data["id"],
                "target_type": data["type"],
            }

    return PGUnprotectedCitation


def refuse_reference_in_update(data: dict, citation: str) -> None:
    """(A citation's `Update`, `initialise_models.common`) in an `Update`, an item with an `id` is a node the
    document has already: a document named as a reference (`{"type": "Statement", "id": …}`) is not one of its
    citations. Refused, saying what to send instead (a citation's create form, which has no `id`). In a `Create` it
    is a new citation"""
    import json

    from pangloss_models.exceptions import PanglossReferenceError

    sent = {"type": data.get("type"), "id": str(data["id"])}
    shape = {"type": citation, "targetId": sent["id"], "targetType": sent["type"]}
    raise PanglossReferenceError(
        f"{json.dumps(sent)} was sent for a citation in an update: there, an item with an id is a node the document "
        f"has already, and {sent['id']} is not a citation of this document (a citation it has is sent back as it "
        f"was read, of type {citation!r}). To cite the {sent['type']} {sent['id']}, send the citation's create "
        f"form, with no id: {json.dumps(shape)}"
    )


_basis_enabled = False


def enable_cited_basis() -> None:
    """(An installed app, when it is imported: one that resolves citations, `hooks.resolve_citation`) every `Cites`
    field also takes a `PGCitedBasis`. Without this there is no such class, and the models of a project that has
    citations are as they were"""
    global _basis_enabled
    from pangloss_models.model_registry import ModelRegistry

    _basis_enabled = True
    if CITATION in ModelRegistry._model_dict:
        basis_class()


def basis_class() -> type:
    """The class of a cited basis, declared with the class of a citation once an app has asked for it"""
    from pangloss_models.model_bases.document import Document
    from pangloss_models.model_registry import ModelRegistry

    existing = ModelRegistry._model_dict.get(BASIS)
    if existing is not None:
        return existing
    citation = ModelRegistry._model_dict.get(CITATION) or _declare_citation()

    class PGCitedBasis(Document):
        """What stands in a `Cites` field for something chosen that cannot itself be cited: citations of what it
        rests on, and a record of what was chosen"""

        via_id: UUID
        """The id of what was chosen"""
        via_type: str
        """Its class"""
        via_rule: str | None = None
        """What made it of its basis (the name of a rule)"""
        via_key: str | None = None
        """What that app knows it by (the key of a justification)"""
        via_label: str | None = None
        """What it was called when it was cited"""
        derivation_state: str = ""
        """Set when what was chosen has changed since (`changed`) or is not there any more (`lost`); cleared when it
        is back. It stays until the citing document is saved with it empty, or without the item"""
        basis: list[citation]  # ty: ignore[invalid-type-form]
        """The citations of what it rests on: citations as any other, which protect what they cite"""

        # (worked out by a read: never stored)
        via_state: str = "there"
        """Of what was chosen, as it is now: `there`, `removed` or `hidden`"""
        via_label_now: str | None = None

        _meta = Document.Meta(
            require_label=False,
            create_directly=False,
            global_search=False,
            indexes=["via_id"],
        )

    return PGCitedBasis


class CitedReference(TypedDict):
    """(For a type checker: the stubs, `pangloss make-stubs`) what a `Create` may take for a citation, a reference to
    what it cites, which the citation's class reads as a new citation of it (`from_reference`). Not an `Update`, which
    refuses it (`refuse_reference_in_update`)"""

    type: str
    id: UUID | str


class Cites[Target](BaseModel):
    """`evidence: list[Cites[Statement]]`: a relation that cites documents of the class (or any of a union) by id,
    without containing them.

    A subclass with `protect = False` is a citation that does not protect what it cites
    (`class DerivedFrom[Target](Cites[Target]): protect = False`). One with `bases = False` takes no cited basis
    (`enable_cited_basis`) even when an app has asked for them: what it cites is never something that cannot itself be
    cited, so its field is the same whether or not a project has such things (and so is its migration, for a model of
    a package: `pangloss_criteria`'s shared descriptions)"""

    protect: ClassVar[bool] = True
    bases: ClassVar[bool] = True

    def __class_getitem__(cls, item: Any) -> Any:  # ty: ignore[invalid-method-override]
        # (the class of the node is a model as any other, and has to be declared before the models are initialised)
        # (but not when a subclass is declared, `class DerivedFrom[Target](Cites[Target])`: nothing is cited yet)
        if not isinstance(item, TypeVar):
            if cls.protect:
                citation_class()
            else:
                unprotected_citation_class()
        return super().__class_getitem__(item)


def cites_origin(annotation: Any) -> type | None:
    """The `Cites` class (or subclass) an annotation is a use of: `Cites[Statement]`"""
    metadata = getattr(annotation, "__pydantic_generic_metadata__", None)
    origin = metadata["origin"] if metadata else None
    if isinstance(origin, type) and issubclass(origin, Cites):
        return origin
    return None


def is_cites(annotation: Any) -> bool:
    return cites_origin(annotation) is not None


def takes_bases(annotation: Any) -> bool:
    """Whether a `Cites[...]` annotation takes a cited basis, where an app has asked for them (`Cites.bases`)"""
    origin = cites_origin(annotation)
    return bool(origin is None or getattr(origin, "bases", True))


def protects(annotation: Any) -> bool:
    """Whether a `Cites[...]` annotation is of a citation that protects what it cites"""
    origin = cites_origin(annotation)
    return bool(origin is None or getattr(origin, "protect", True))


def cited_types(annotation: Any) -> frozenset[type]:
    """The document classes a `Cites[...]` allows (those written: their subclasses are allowed too)"""
    from types import UnionType
    from typing import Union, get_args, get_origin

    from pangloss_models.model_bases.document import Document
    from pangloss_models.model_bases.reified_relation import ReifiedRelationDocument

    (argument,) = annotation.__pydantic_generic_metadata__["args"]
    members = (
        get_args(argument)
        if get_origin(argument) in (UnionType, Union)
        else (argument,)
    )
    for member in members:
        origin = getattr(member, "__pydantic_generic_metadata__", {}).get("origin")
        if not (
            isinstance(member, type)
            and issubclass(origin or member, (Document, ReifiedRelationDocument))
        ):
            raise PanglossModelError(
                f"Cites[{getattr(member, '__name__', member)}]: only a document can be cited (a Document class, or "
                "a union of them). An entity is referred to as it is, without `Cites`"
            )
    return frozenset(members)


def type_name_of(value: Any) -> str | None:
    """The class of a generated model's instance, or of a node read from the database"""
    if isinstance(value, dict):
        return value.get("type")
    return getattr(getattr(type(value), "_owner", None), "__name__", None)


def is_citation(value: Any) -> bool:
    """Whether a generated model's instance, or a node read from the database, is a citation (one that protects, or
    one that does not)"""
    return type_name_of(value) in CITATION_TYPES


def is_protecting(value: Any) -> bool:
    return type_name_of(value) == CITATION


def is_basis(value: Any) -> bool:
    return type_name_of(value) == BASIS


def allows(cited: frozenset[type], type_name: str) -> bool:
    """Whether a node of the class named may be cited where `cited` are allowed"""
    from pangloss_models.model_registry import ModelRegistry

    made_as = ModelRegistry._model_dict.get(type_name)
    if made_as is None:
        # (a generic's nodes are of its base: `SameEntity[Person]` is stored as `SameEntity`)
        return any(
            getattr(
                getattr(c, "__pydantic_generic_metadata__", {}).get("origin"),
                "__name__",
                None,
            )
            == type_name
            for c in cited
        )
    return any(
        made_as is c
        or issubclass(made_as, c)
        or getattr(c, "__pydantic_generic_metadata__", {}).get("origin") is made_as
        for c in cited
    )


# What a write says of the citations of what it changes: nothing (a change to something cited is refused);
# `changes` (the writer has been told: the write goes ahead, and each citation is marked changed);
# `removals` (an admin's override: what is cited may be removed as well, and the citations are left pointing at
# nothing, shown as removed). `save(acknowledge_citations=...)`, `?acknowledge_citations=` of the API
type Acknowledgement = Literal["changes", "removals"] | None

acknowledged: contextvars.ContextVar[Acknowledgement] = contextvars.ContextVar(
    "acknowledged_citations", default=None
)


recorded_classes: contextvars.ContextVar[bool] = contextvars.ContextVar(
    "citations_as_recorded", default=False
)


@contextlib.contextmanager
def as_recorded() -> Generator[None]:
    """The writes made inside the block write again citations as they were recorded, not as a client sends them (a
    restore of a version from history, `pangloss_history.restore`): a `target_type` that is not the class of what is
    cited now is not refused, as what is cited may have changed class since (`changing_class_from`); the class now
    is recorded, as always. Every other check of a citation is made as usual"""
    token = recorded_classes.set(True)
    try:
        yield
    finally:
        recorded_classes.reset(token)


# The class of each node a `create_heads` writes (the heads, and what is in them), by its id, while their
# `@before_create`s run: these run before anything is written, so a check of what a citation names in the same batch
# reads the class it is to be here, not the class the citation names, which may be a parent of it (`made_together`)
_made_together: contextvars.ContextVar[dict[str, str] | None] = contextvars.ContextVar(
    "made_together", default=None
)


@contextlib.contextmanager
def writing_together(instances: Any) -> Generator[None]:
    """(`create_heads`) Around the checks before the write of several heads: the class of each node they make, by
    id, known to `made_together`"""
    from pangloss_models.write_checks import nodes_of

    classes = {
        str(node.id): str(node.type)
        for instance in instances
        for _, node in nodes_of(instance)
        if getattr(node, "id", None) is not None and getattr(node, "type", None)
    }
    token = _made_together.set(classes)
    try:
        yield
    finally:
        _made_together.reset(token)


def made_together(id: Any) -> str | None:
    """The class of what has this id among the heads being made with the one being checked (`writing_together`), or
    None: not one of them, or no `create_heads` under way"""
    return (_made_together.get() or {}).get(str(id))


@contextlib.contextmanager
def acknowledging(what: Acknowledgement | bool) -> Generator[None]:
    """The writes made inside the block acknowledge the citations of what they change"""
    if not what:
        yield
        return
    token = acknowledged.set("changes" if what is True else what)
    try:
        yield
    finally:
        acknowledged.reset(token)
