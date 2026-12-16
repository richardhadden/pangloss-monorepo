"""The five models that are made from a declared model for writing and reading, described as data.

`Create` and `Update` are what a client sends, `CreateDB` and `UpdateDB` are what is written to the
database, and `View` is what is read. They are built by the same code (`builder.py`), which is
driven by a `ModelKind` for each. Everything that differs between them is a field here, so the
differences can be seen together, and each can be changed (or removed) in one place.

Some differences are by design (a client model has bindings and descriptions, a database model has
neither); some look accidental and are kept as they were. Those are marked `quirk:`, and listed in
`implementation_docs/code-reviews.md` (the review of 2026-10-22).
"""

from dataclasses import dataclass
from typing import Literal

from pangloss_models.model_bases.annotated_value import AnnotatedValue  # noqa: F401 (documented)
from pangloss_models.model_bases.conjunction import (
    Conjunction,
    _ConjunctionCreateBase,
    _ConjunctionCreateDBBase,
    _ConjunctionUpdateBase,
    _ConjunctionUpdateDBBase,
    _ConjunctionViewBase,
)
from pangloss_models.model_bases.document import (
    Document,
    _DocumentCreateBase,
    _DocumentCreateDBBase,
    _DocumentUpdateBase,
    _DocumentUpdateDBBase,
    _DocumentViewBase,
)
from pangloss_models.model_bases.embedded import (
    Embedded,
    _EmbeddedCreateBase,
    _EmbeddedCreateDBBase,
    _EmbeddedUpdateBase,
    _EmbeddedUpdateDBBAse,
    _EmbeddedViewBase,
)
from pangloss_models.model_bases.entity import (
    Entity,
    _EntityCreateBase,
    _EntityCreateDBBase,
    _EntityUpdateBase,
    _EntityUpdateDBBase,
    _EntityViewBase,
)
from pangloss_models.model_bases.reified_relation import (
    ReifiedRelation,
    ReifiedRelationDocument,
    _ReifiedRelationCreateBase,
    _ReifiedRelationCreateDBBase,
    _ReifiedRelationDocumentCreateBase,
    _ReifiedRelationDocumentCreateDBBase,
    _ReifiedRelationDocumentUpdateBase,
    _ReifiedRelationDocumentUpdateDBBase,
    _ReifiedRelationDocumentViewBase,
    _ReifiedRelationUpdateBase,
    _ReifiedRelationUpdateDBBase,
    _ReifiedRelationViewBase,
)
from pangloss_models.model_bases.semantic_space import (
    SemanticSpace,
    _SemanticSpaceCreateBase,
    _SemanticSpaceCreateDBBase,
    _SemanticSpaceUpdateBase,
    _SemanticSpaceUpdateDBBase,
    _SemanticSpaceViewBase,
)

# Where a relation is being worked out:
#   "field":   a relation field of a declared model (`Statement.about: Person`)
#   "typevar": what a generic wrapper's type variable stands for (`Person` in `InRole[Person]`)
#   "direct":  a relation field of the wrapper itself, that is not its type variable
Site = Literal["field", "typevar", "direct"]

# The conditions that can make a field optional (see `FieldRule`):
#   "bound":    a binding of the parent gives the field its value, so it need not be given
#   "fulfil":   a class that `Fulfils` another supplies the field, so it need not be given
#   "optional": the type of the field is itself optional (`int | None`)
Condition = Literal["bound", "fulfil", "optional"]


@dataclass(frozen=True)
class FieldRule:
    """When a field is nullable, and when it has a default of `None`"""

    nullable_when: frozenset[Condition] = frozenset()
    default_none_when: frozenset[Condition] = frozenset()


def rule(nullable: set[Condition], default_none: set[Condition]) -> FieldRule:
    return FieldRule(frozenset(nullable), frozenset(default_none))


@dataclass(frozen=True)
class ModelKind:
    attribute: str
    """The name of the model, and the attribute of the declared class that it is set on"""
    bases: tuple[tuple[type, type], ...]
    """The base class for each kind of declared model (the first that matches is used)"""
    offers: tuple[str, ...]
    """The models offered for a document, an embedded object or a generic in a relation: this one,
    and any other that may be given in its place (`Update` takes a new `Create` too)"""

    # --- entities ---------------------------------------------------------------------------------
    reference: str
    """What an entity is referred to by: `ReferenceSet` (to write) or `ReferenceView` (to read)"""
    on_reference: str
    """The model of an entity that is made when a document names it (`create_on_reference`)"""
    on_reference_plain: bool
    """Whether it is offered for a relation with no edge model"""
    on_reference_with_edge: frozenset[Site]
    """The sites where it is offered for a relation with an edge model"""
    on_reference_first: frozenset[tuple[Site, bool]]
    """Where it comes before the reference in the union, as (site, has an edge model). The database
    models put it first so that a new entity is not taken for a reference to an existing one.
    quirk: the order is not the same at every site, nor in every model"""

    # --- documents --------------------------------------------------------------------------------
    document_typevar: tuple[str, ...] | None = None
    """If a document that a wrapper's type variable stands for offers its models in another order than
    `offers`. quirk: `Update` puts `Create` first there (the order of a union can decide which member
    pydantic uses when more than one fits)"""

    # --- how the models are made ------------------------------------------------------------------
    bound_suffix: str = ""
    """The end of the name of a model made for bindings. quirk: `Update` has none"""
    id_fields: bool = False
    """Whether `id` and `create_new` are added (if the class can be given an id)"""
    bound_id_fields: bool = False
    base_validators: bool = False
    """Whether the model has the validator that `id` and `create_new` go together"""
    generic_validators: bool = False
    bound_validators: bool = False
    declared_validators: bool = False
    """Whether the validators the class declares are copied (the models that are written: which, `get_model_validators`)"""

    # --- what is applied --------------------------------------------------------------------------
    applies_bindings: bool = False
    skip_db_fields: bool = False
    """Client models leave out fields that are only written to the database (`DBField`)"""
    skip_computed: bool = False
    """The models that are written leave out what the server computes (`Computed()`): nobody writes it but
    `set_computed`"""
    descriptions: bool = False
    forbid_extra: bool = False
    """Whether a key the model has no field for is refused (the models a client sends: a misspelt key would
    otherwise be dropped, and the document saved without it)"""
    discriminated: bool = False
    """Whether the union of a relation is discriminated on `type`"""
    empty_list_default: bool = False
    """Whether a list relation with nothing in it has an empty list (nothing is stored, so none read)"""
    bind_generic_itself: bool = False
    """Whether the model made for a generic is itself made for the bindings. quirk: this has no effect on
    its fields (the wrapper's own fields are copied over afterwards, so stay required in every kind: the
    bindings reach what the wrapper holds, not its own fields); it only gives the model its name and
    base class. Not done for `Update`, and removing it from the others would change the names of the
    generated models"""
    cache_generic: bool = False
    """quirk: only the models made for generics in `Update` are cached"""
    copy_fields_from: str = ""
    """The model whose fields are copied onto the model made for a generic (a model made from a base
    class does not take its fields). Always the same kind of model"""

    # --- the optional fields ----------------------------------------------------------------------
    literal: FieldRule = FieldRule()
    embedded: FieldRule = FieldRule()
    relation: FieldRule = FieldRule()
    annotated_value: FieldRule = FieldRule()


def bases_for(suffix: str) -> tuple[tuple[type, type], ...]:
    """The base classes `_<Kind><Suffix>Base` of the generated model of each declared kind"""
    pairs = {
        "Create": (
            _DocumentCreateBase,
            _EntityCreateBase,
            _ReifiedRelationCreateBase,
            _ReifiedRelationDocumentCreateBase,
            _ConjunctionCreateBase,
            _SemanticSpaceCreateBase,
            _EmbeddedCreateBase,
        ),
        "CreateDB": (
            _DocumentCreateDBBase,
            _EntityCreateDBBase,
            _ReifiedRelationCreateDBBase,
            _ReifiedRelationDocumentCreateDBBase,
            _ConjunctionCreateDBBase,
            _SemanticSpaceCreateDBBase,
            _EmbeddedCreateDBBase,
        ),
        "Update": (
            _DocumentUpdateBase,
            _EntityUpdateBase,
            _ReifiedRelationUpdateBase,
            _ReifiedRelationDocumentUpdateBase,
            _ConjunctionUpdateBase,
            _SemanticSpaceUpdateBase,
            _EmbeddedUpdateBase,
        ),
        "UpdateDB": (
            _DocumentUpdateDBBase,
            _EntityUpdateDBBase,
            _ReifiedRelationUpdateDBBase,
            _ReifiedRelationDocumentUpdateDBBase,
            _ConjunctionUpdateDBBase,
            _SemanticSpaceUpdateDBBase,
            _EmbeddedUpdateDBBAse,
        ),
        "View": (
            _DocumentViewBase,
            _EntityViewBase,
            _ReifiedRelationViewBase,
            _ReifiedRelationDocumentViewBase,
            _ConjunctionViewBase,
            _SemanticSpaceViewBase,
            _EmbeddedViewBase,
        ),
    }[suffix]
    # (the order matters: ReifiedRelationDocument is checked after ReifiedRelation, as it always was)
    declared = (
        Document,
        Entity,
        ReifiedRelation,
        ReifiedRelationDocument,
        Conjunction,
        SemanticSpace,
        Embedded,
    )
    return tuple(zip(declared, pairs, strict=True))


CLIENT_LITERAL = rule({"bound", "fulfil"}, {"bound", "fulfil", "optional"})

CREATE = ModelKind(
    declared_validators=True,
    skip_computed=True,
    forbid_extra=True,
    attribute="Create",
    bases=bases_for("Create"),
    offers=("Create",),
    reference="ReferenceSet",
    on_reference="Create",
    on_reference_plain=True,
    on_reference_with_edge=frozenset({"field", "typevar", "direct"}),
    on_reference_first=frozenset(),
    bound_suffix="Create",
    id_fields=True,
    bound_id_fields=True,
    base_validators=True,
    generic_validators=True,
    bound_validators=True,
    applies_bindings=True,
    skip_db_fields=True,
    descriptions=True,
    bind_generic_itself=True,
    copy_fields_from="Create",
    literal=CLIENT_LITERAL,
    embedded=rule({"optional", "bound", "fulfil"}, {"optional", "bound", "fulfil"}),
    relation=rule({"optional", "bound", "fulfil"}, {"optional", "bound", "fulfil"}),
    annotated_value=rule(
        {"optional", "bound", "fulfil"}, {"optional", "bound", "fulfil"}
    ),
)

UPDATE = ModelKind(
    declared_validators=True,
    skip_computed=True,
    forbid_extra=True,
    attribute="Update",
    bases=bases_for("Update"),
    offers=("Update", "Create"),
    reference="ReferenceSet",
    on_reference="Create",
    on_reference_plain=True,
    on_reference_with_edge=frozenset({"field", "typevar", "direct"}),
    on_reference_first=frozenset(),
    document_typevar=("Create", "Update"),
    bound_suffix="",
    generic_validators=True,
    bound_validators=True,
    applies_bindings=True,
    skip_db_fields=True,
    descriptions=True,
    cache_generic=True,
    copy_fields_from="Update",
    literal=CLIENT_LITERAL,
    embedded=rule({"optional", "bound", "fulfil"}, {"optional", "bound", "fulfil"}),
    relation=rule({"optional", "bound", "fulfil"}, {"optional", "bound", "fulfil"}),
    annotated_value=rule(
        {"optional", "bound", "fulfil"}, {"optional", "bound", "fulfil"}
    ),
)

CREATE_DB = ModelKind(
    declared_validators=True,
    skip_computed=True,
    attribute="CreateDB",
    bases=bases_for("CreateDB"),
    offers=("CreateDB",),
    reference="ReferenceSet",
    on_reference="CreateDB",
    on_reference_plain=True,
    on_reference_with_edge=frozenset({"field", "typevar", "direct"}),
    on_reference_first=frozenset(
        {
            ("field", False),
            ("field", True),
            ("typevar", True),
            ("typevar", False),
            ("direct", True),
            ("direct", False),
        }
    ),
    id_fields=True,
    base_validators=True,
    generic_validators=True,
    copy_fields_from="CreateDB",
    literal=rule({"optional", "fulfil"}, {"fulfil", "optional"}),
    embedded=rule({"optional", "fulfil"}, {"optional", "fulfil"}),
    relation=rule({"optional", "fulfil"}, {"optional", "fulfil"}),
    annotated_value=rule({"optional", "fulfil"}, {"optional", "fulfil"}),
)

UPDATE_DB = ModelKind(
    declared_validators=True,
    skip_computed=True,
    attribute="UpdateDB",
    bases=bases_for("UpdateDB"),
    offers=("UpdateDB", "CreateDB"),
    reference="ReferenceSet",
    on_reference="CreateDB",
    on_reference_plain=True,
    on_reference_with_edge=frozenset({"field", "typevar", "direct"}),
    on_reference_first=frozenset(
        {
            ("field", False),
            ("field", True),
            ("typevar", True),
            ("typevar", False),
            ("direct", True),
            ("direct", False),
        }
    ),
    id_fields=True,
    copy_fields_from="UpdateDB",
    literal=rule({"optional", "fulfil"}, {"optional", "fulfil"}),
    embedded=rule({"optional", "fulfil"}, {"optional", "fulfil"}),
    relation=rule({"optional", "fulfil"}, {"optional", "fulfil"}),
    annotated_value=rule({"optional", "fulfil"}, {"optional", "fulfil"}),
)

VIEW = ModelKind(
    attribute="View",
    bases=bases_for("View"),
    offers=("View",),
    reference="ReferenceView",
    on_reference="View",
    on_reference_plain=False,
    on_reference_with_edge=frozenset({"direct"}),
    on_reference_first=frozenset(),
    bound_suffix="View",
    applies_bindings=True,
    skip_db_fields=True,
    descriptions=True,
    discriminated=True,
    empty_list_default=True,
    bind_generic_itself=True,
    copy_fields_from="View",
    literal=CLIENT_LITERAL,
    embedded=rule({"optional", "bound", "fulfil"}, {"optional", "bound", "fulfil"}),
    relation=rule({"optional", "bound", "fulfil"}, {"optional", "bound", "fulfil"}),
    annotated_value=rule(
        {"optional", "bound", "fulfil"}, {"optional", "bound", "fulfil"}
    ),
)

KINDS: dict[str, ModelKind] = {
    kind.attribute: kind for kind in (CREATE, UPDATE, CREATE_DB, UPDATE_DB, VIEW)
}
