import datetime
from collections.abc import Awaitable, Callable
from typing import Annotated, Any, ClassVar, Literal, Protocol, Self
from uuid import UUID

from pydantic import AnyHttpUrl, ConfigDict, Field, field_validator, model_validator

from pangloss_models.creators import Creator, contributors_from, creators_from
from pangloss_models.exceptions import PanglossNotCreatableError
from pangloss_models.field_definitions import (
    FieldDefinition,
    ModelFieldDict,
    ModelFields,
)
from pangloss_models.hooks import convert_from_database
from pangloss_models.label_templates import LabelTemplateOption
from pangloss_models.meta_kit import BaseMeta, InheritValue, MetaRules, WithMeta
from pangloss_models.model_bases.base_models import (
    DeclaredClassMeta,
    _BaseObject,
    _CreateBase,
    _CreateDBBase,
    _DeclaredClass,
    _HeadViewBase,
    _ListItems,
    _ReferenceSetBase,
    _ReferenceViewBase,
    _UpdateBase,
    _UpdateDBBase,
    _ViewBase,
)
from pangloss_models.context import PathEntry
from pangloss_models.model_bases.ground import Ground
from pangloss_models.model_bases.model_tools import make_id


class DocumentMeta(BaseMeta, DeclaredClassMeta):
    model_config = ConfigDict(arbitrary_types_allowed=True)
    abstract: Annotated[bool, MetaRules.DO_NOT_INHERIT] = False
    create_with_id: bool | InheritValue = False
    accept_url_as_id: bool | InheritValue = False
    require_label: bool | InheritValue = True
    # Whether one can be made on its own, as a head document (`Create(...).save()`, `POST /api/NAME`, the
    # interface's "New"); if not, it is only ever part of another document. Its subclasses inherit it
    create_directly: bool = True
    # Whether "search everything" (the homepage's box) finds it. Not inherited: `class Book(ZoteroBacked)` is found
    # although the class it is built on is not
    global_search: Annotated[bool, MetaRules.DO_NOT_INHERIT] = True
    # Fields of this class to keep an index of, for searching by them (see implementation_docs/structured-search.md). The
    # nodes of its subclasses are in it too, so it is not inherited
    indexes: Annotated[list[str], MetaRules.DO_NOT_INHERIT] = Field(
        default_factory=list
    )
    view_extra_fields: Annotated[list[str], MetaRules.ACCUMULATE] = Field(
        default_factory=list
    )
    reference_view_extra_fields: Annotated[list[str], MetaRules.ACCUMULATE] = Field(
        default_factory=list
    )
    # Fields of this class that are part of what is cited when one of its parts is (`Cites[...]`): a factoid's
    # `source` is what makes its statements evidence, so a change of it is a change of each that is cited. None
    # by default: a correction to a factoid's notes is not a change of its statements
    cited_with: Annotated[list[str], MetaRules.ACCUMULATE] = Field(default_factory=list)
    # A matter of display only (exported as `useInSemanticSpaceLabel`): the interface leaves a nested document of
    # this class out of the trail of what is inside it. Storage does not read it: the path (`meta.path`,
    # `pangloss_models.context`) has every node a node is nested in, whatever its class says
    use_in_semantic_space_label: bool = True
    # What a document of this class says, as a head, of what it holds outside any semantic space
    # (`pangloss_models.model_bases.ground`): the walk starts from it. Inherited. None: asserted, a claim. Not data
    ground: Ground | None = None
    field_definitions: Annotated[ModelFields, MetaRules.DO_NOT_INHERIT] = Field(
        default_factory=ModelFields
    )
    _owner_class: type[Document] | InheritValue = InheritValue.AS_DEFAULT
    # How its label is worked out from what it holds (`pangloss_models.label_templates`): kept as its label if it has
    # one, else how it reads in the label of what holds it
    label_template: LabelTemplateOption = None

    @property
    def fields(self) -> ModelFieldDict[str, FieldDefinition]:
        return self.field_definitions.fields


# What a document can say of its review status when it is written (see `pangloss-review`): for data that is
# known to be right, or to have been checked already, such as a load from outside. Optional, and without
# `pangloss-review` (or for a class it does not review) it is ignored. It is not stored as a field: the review
# package writes the state (`published`, who, when) on the head node.
# (`checked` is the earlier name of `published`, still taken: `hooks.review_status_name`)
ReviewStatusName = Literal["unchecked", "errors_found", "published", "checked"]
REVIEW_STATUS_DESCRIPTION = (
    "With pangloss-review: write the document with this review status ('published' publishes it). "
    "Without it, a new document is 'unchecked' and an update keeps the state it has."
)


class _DocumentCreateBase(_CreateBase):
    review_status: ReviewStatusName | None = Field(
        default=None, description=REVIEW_STATUS_DESCRIPTION
    )

    def save(self: Self) -> None: ...


def refuse_unless_created_directly(model: type) -> None:
    """Raise `PanglossNotCreatableError` if `model` is a Document that cannot be made on its own
    (`create_directly=False`): it can only be part of another document"""
    meta = getattr(model, "_meta", None)
    if isinstance(meta, DocumentMeta) and not meta.create_directly:
        raise PanglossNotCreatableError(
            f"A {model.__name__} cannot be made on its own, only as part of another document"
        )


class _DocumentCreateDBBase(_CreateDBBase):
    id: UUID
    review_status: ReviewStatusName | None = None
    db_labels: set[str] = Field(default_factory=set)

    @model_validator(mode="before")
    @classmethod
    def ensure_id(cls, data: Any) -> Any:
        if isinstance(data, dict) and not data.get("id", None):
            make_id(cls, data)
        return data


class _DocumentViewAPIMeta(_BaseObject):
    semantic_spaces: list[str] = Field(default_factory=list)
    # (the nodes this one is nested in, from the head down: `pangloss_models.context`)
    path: list[PathEntry] = Field(default_factory=list)

    @field_validator("path", mode="before")
    @classmethod
    def no_path_is_empty(cls, v):
        return [] if v is None else v


class _DocumentViewBase(_ViewBase):
    meta: _DocumentViewAPIMeta = Field(default_factory=_DocumentViewAPIMeta)


class _DocumentHeadViewBase(_HeadViewBase):
    pass


class _DocumentUpdateBase(_UpdateBase):
    review_status: ReviewStatusName | None = Field(
        default=None, description=REVIEW_STATUS_DESCRIPTION
    )

    def save(self: Self) -> None: ...


class _DocumentUpdateDBBase(_UpdateDBBase):
    review_status: ReviewStatusName | None = None


class _DocumentReferenceViewAPIMeta(_BaseObject):
    """The `meta` of a reference view, of a document and of an entity, the same wherever it is made
    (implementation_docs/models.md, "What a reference's `meta` holds"): `is_head_node` true for a head; `head_node_id`
    and `head_node_type` that head's for what is nested in one, null for a head; the rest what the read had, and null
    (or empty) where nothing was read: no default says "now"."""

    is_head_node: bool = False
    head_node_id: UUID | None = None
    head_node_type: str | None = None
    semantic_spaces: list[str] | None = Field(default_factory=list)
    path: list[PathEntry] = Field(default_factory=list)
    created_by: list[Creator] = Field(default_factory=list)
    uploaded_by: str | None = None
    # (None where nothing was read, and for a head that has no record of its creation: bulk data, or a migration that
    # stopped part of the way)
    created_when: datetime.datetime | None = None
    updated_by: str | None = None
    updated_with: list[str] = Field(default_factory=list)
    updated_when: datetime.datetime | None = None
    # As in the meta of a head view: False if it is not published, and the status if `pangloss-review` keeps one
    published: bool = True
    review_status: str | None = None

    @field_validator("created_by", mode="before")
    @classmethod
    def creators_as_a_list(cls, v):
        return creators_from(v)

    @field_validator("updated_with", mode="before")
    @classmethod
    def contributors_as_names(cls, v):
        return contributors_from(v)

    @field_validator("published", mode="before")
    @classmethod
    def no_published_is_true(cls, v):
        return True if v is None else v

    @field_validator("semantic_spaces", "path", mode="before")
    @classmethod
    def semantic_spaces_to_empty_list(cls, v):
        return [] if v is None else v

    @field_validator("created_when", mode="before")
    @classmethod
    def convert_database_created_when_date(cls, v) -> Any:
        return convert_from_database(v)

    @field_validator("updated_when", mode="before")
    @classmethod
    def convert_database_updated_when_date(cls, v) -> Any:
        return convert_from_database(v)


class _DocumentReferenceViewBase(_ReferenceViewBase):
    meta: _DocumentReferenceViewAPIMeta = Field(
        default_factory=_DocumentReferenceViewAPIMeta
    )


class _DocumentReferenceSetBase(_ReferenceSetBase):
    pass


class _DeleteDocument(Protocol):
    """`Document.delete`, bound by the backend: flags a head document as deleted. `acknowledge_citations="removals"`
    (an admin's) lets it through though a published document cites it; with `expected_version`, only if that is its
    version now (`PanglossVersionConflictError`; `If-Match` over the API)"""

    def __call__(
        self,
        id: UUID,
        acknowledge_citations: Literal["changes", "removals"] | bool | None = None,
        expected_version: int | None = None,
    ) -> None | Awaitable[None]: ...


class _UndeleteDocument(Protocol):
    """`Document.undelete`, bound by the backend: a deleted head document is there again; with `expected_version`, only
    if that is its version now"""

    def __call__(
        self, id: UUID, expected_version: int | None = None
    ) -> None | Awaitable[None]: ...


class Document(_DeclaredClass, WithMeta[DocumentMeta]):
    """An arbitrarily complex object, with nestable subdocuments and relations to Entities"""

    __metatype__ = "Document"
    Meta: ClassVar[type[DocumentMeta]] = DocumentMeta
    model_config = ConfigDict(validate_assignment=True)

    _meta: ClassVar[DocumentMeta] = DocumentMeta(create_with_id=False)

    Create: ClassVar[type[_DocumentCreateBase]]
    CreateDB: ClassVar[type[_DocumentCreateDBBase]]

    Update: ClassVar[type[_DocumentUpdateBase]]
    UpdateDB: ClassVar[type[_DocumentUpdateDBBase]]
    View: ClassVar[type[_DocumentViewBase]]
    HeadView: ClassVar[type[_DocumentHeadViewBase]]

    ReferenceView: ClassVar[type[_DocumentReferenceViewBase]]
    ReferenceSetBase: ClassVar[type[_DocumentReferenceSetBase]]

    # @classmethod
    # def get(cls, id: UUID | AnyHttpUrl) -> _DocumentHeadViewBase:
    #    raise NotImplementedError()

    get: ClassVar[
        Callable[
            [AnyHttpUrl | UUID],
            _DocumentHeadViewBase | Awaitable[_DocumentHeadViewBase],
        ]
    ]

    delete: ClassVar[_DeleteDocument]
    undelete: ClassVar[_UndeleteDocument]

    list: ClassVar[
        Callable[
            [str],
            _ListItems[_DocumentReferenceViewBase]
            | Awaitable[_ListItems[_DocumentReferenceViewBase]],
        ]
    ]

    def __new__(cls, *args, **kwargs) -> _DocumentCreateBase:
        return cls.Create(*args, **kwargs)
