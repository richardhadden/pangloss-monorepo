import datetime
from abc import ABC, abstractmethod
from collections.abc import Iterable
from typing import (
    TYPE_CHECKING,
    Any,
    ClassVar,
    Literal,
    Self,
    cast,
)
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PrivateAttr,
    create_model,
    field_validator,
    model_validator,
)
from pydantic.alias_generators import to_camel

from pangloss_models import literals
from pangloss_models.creators import Creator, contributors_from, creators_from
from pangloss_models.hooks import convert_from_database
from pangloss_models.markers import is_computed
from pangloss_models.meta_kit import WithMeta
from pangloss_models.meta_slots import apply_meta_slots
from pangloss_models.model_bases.binding import bind_values_to_children
from pangloss_models.context import PathEntry
from pangloss_models.model_bases.from_database import (
    unwrap_single_item_lists,
)
from pangloss_models.model_bases.fulfilment import (
    build_fulfilled_model,
    fulfilled_classes_of,
)
from pangloss_models.model_bases.instance_context import (
    propagate_instance_context,
)
from pangloss_models.model_bases.labels import get_labels_for_db_classes
from pangloss_models.model_bases.model_tools import (
    inherit_fields,
    make_id,
)
from pangloss_models.model_registry import ModelRegistry

if TYPE_CHECKING:
    from pangloss_models.field_definitions import (
        FieldDefinition,
        ModelFieldDict,
        ModelFields,
    )
    from pangloss_models.model_bases.edge_model import EdgeModel


# --- what every generated model is made of ----------------------------------------------------------


class _BaseObject(BaseModel):
    model_config = ConfigDict(
        arbitrary_types_allowed=True, alias_generator=to_camel, populate_by_name=True
    )

    @model_validator(mode="after")
    def _no_time_that_cannot_be_stored(self) -> Self:
        """A `time` with an offset is refused: Memgraph has no such type, and a time is stored the same on every
        backend; and a `datetime` at an offset with seconds, which its JSON cannot say
        (`pangloss_models.literals.refuse_unstorable_times`). Only the fields whose type has a `time` or a `datetime`
        are looked at"""
        for name in literals.fields_with_times(type(self)):
            literals.refuse_unstorable_times(
                getattr(self, name, None), type(self), name
            )
        return self


class DeclaredClassMeta(ABC):
    @property
    @abstractmethod
    def fields(self) -> ModelFieldDict[str, FieldDefinition]: ...

    field_definitions: ModelFields

    @property
    def description(self) -> str | None:
        """Gets description for a class by looking up its docstring"""
        if _owner := getattr(self, "_owner_class", None):
            _owner = cast(_DeclaredClass, _owner)
            if _owner.__doc__:
                return _owner.__doc__
        return None


class _DeclaredClass(_BaseObject):
    _meta: ClassVar[DeclaredClassMeta]
    _depends_on_classes: ClassVar[set[type[_DeclaredClass]]] = PrivateAttr()
    __metatype__: ClassVar[
        Literal[
            "AnnotatedValue",
            "Conjunction",
            "Document",
            "EdgeModel",
            "Embedded",
            "Entity",
            "ReifiedRelation",
            "ReifiedRelationDocument",
            "SemanticSpace",
        ]
    ]

    _kind_base: ClassVar[bool] = False
    """Set on the classes of the library that stand for a kind (`Document`, `Trait`), which are not declared models"""

    @classmethod
    def __pydantic_init_subclass__(cls, **kwargs: Any) -> None:
        """Every declared model: its `_meta` is made from its parent's (by `WithMeta`), says which class owns
        it, and the class is registered."""
        super().__pydantic_init_subclass__(**kwargs)
        own = cls.__dict__
        if "__metatype__" in own or own.get("_kind_base"):
            return
        cls._initialised = False
        apply_meta_slots(cls)
        if not issubclass(cls, WithMeta):
            # (a trait: it has a meta of its own, and does not inherit one)
            if (meta_class := getattr(cls, "Meta", None)) is None:
                return
            cls._meta = own.get("_meta", meta_class())
        elif origin := cls.__pydantic_generic_metadata__["origin"]:
            # (`WithMeta` gives a parametrisation of a generic, `AnnotatedValue[str]`, the meta of the generic itself:
            # it needs its own, made as for a subclass with none)
            cls._meta = origin._meta & None  # type: ignore[operator]
        cls._meta._owner_class = cls  # type: ignore[attr-defined]
        cls._register()

    @classmethod
    def _register(cls):
        cls._depends_on_classes = set()

        ModelRegistry.register(cls)


class MetaGetter[T: type[_ActionClass]]:
    """Descriptor class for getting the _meta class from
    the _DeclaredClass of an _ActionClass"""

    def __get__(self, instance, owner: T):
        return owner._owner._meta


class GetItemViaAttrDict[T](dict):
    def __getattr__(self, name) -> type[T]:
        if name in self:
            return self[name]
        return super().__getattribute__(name)


class _ActionClass(_BaseObject):
    _owner: ClassVar[type[_DeclaredClass]]
    _meta: ClassVar = MetaGetter[type[Self]]()
    _via: ClassVar[GetItemViaAttrDict[Self]]

    @property
    def __metatype__(self):
        return self._owner.__metatype__

    @classmethod
    def __pydantic_init_subclass__(cls, **kwargs: Any) -> None:
        cls._via = GetItemViaAttrDict()
        ModelRegistry._action_classes.append(cls)
        return super().__pydantic_init_subclass__(**kwargs)

    @classmethod
    def apply_edge_model(cls, edge_model: type[EdgeModel]) -> type[Self]:
        """Creates a variant of the model with additional 'edge_property' field
        of the type supplied (once: it is kept in `_via`)"""

        made = cls._via.get(edge_model.__name__)
        if (
            made is not None
            and made.model_fields["edge_properties"].annotation is edge_model
        ):
            return made

        # For a ReifiedRelationDocument, we need to construct a better name for the class by
        # some introspection of the origin and args
        if origin := cls._owner.__pydantic_generic_metadata__["origin"]:
            base_model_name = (
                f"{origin.__name__}"
                f"[{', '.join(arg.__name__ for arg in cls._owner.__pydantic_generic_metadata__['args'])}]"
                f"{cls.__name__.split(']')[1]}"
            )

        else:
            base_model_name = cls.__name__

        validators: dict[str, Any] = {}
        if cls.model_config.get("extra") == "forbid":
            # (what is written refuses a key it has no field for; so do the values of its edge)
            validators["known_edge_properties"] = field_validator(
                "edge_properties", mode="before"
            )(known_edge_properties(edge_model))
        model = create_model(
            f"{base_model_name}Via{edge_model.__name__}",
            __base__=cls,
            __validators__=validators,
            edge_properties=edge_model,
        )
        inherit_fields(model, cls)
        cls._via[edge_model.__name__] = model
        return model


def known_edge_properties(edge_model: type[EdgeModel]) -> Any:
    """A check that the values given for an edge are fields of its edge model (by their names, or in camelCase)"""
    known = set(edge_model.model_fields) | {
        to_camel(name) for name in edge_model.model_fields
    }

    def check(value: Any) -> Any:
        if isinstance(value, dict):
            unknown = sorted(str(key) for key in value if key not in known)
            if unknown:
                below = [
                    model.__name__
                    for model in classes_below(edge_model)
                    if all(
                        key in model.model_fields
                        or key in {to_camel(n) for n in model.model_fields}
                        for key in unknown
                    )
                ]
                raise ValueError(
                    f"{edge_model.__name__} has no field {', '.join(repr(key) for key in unknown)}"
                    + (
                        f" ({' and '.join(below)}, below {edge_model.__name__}, has: the relation declares "
                        f"{edge_model.__name__}, and its edges hold only its fields)"
                        if below
                        else ""
                    )
                )
        return value

    return check


def classes_below(model: type) -> list[type]:
    """The classes declared below a class, at any depth"""
    found: list[type] = []
    for below in model.__subclasses__():
        found.append(below)
        found.extend(classes_below(below))
    return found


def refuse_edge_models_below(instance: Any) -> None:
    """(Before a `Create` or `Update` is written, and before the SDK sends one) refuse a value of an edge model below
    the one its relation declares (`Strong(Certainty)` where the field is `ViaEdge[Person, Certainty]`): what is
    written is made by the declared type, so its own fields would be dropped without a word. A payload with them is
    refused when it is read (`known_edge_properties`); an instance of the class below is not, by pydantic. Raises
    `PanglossWriteRefused`, at the field"""
    from pangloss_models.exceptions import PanglossWriteRefused

    def visit(value: Any, path: tuple[str | int, ...]) -> None:
        if not isinstance(value, BaseModel):
            return
        fields = type(value).model_fields
        for name in fields:
            held = getattr(value, name, None)
            items = list(enumerate(held)) if isinstance(held, list) else [(None, held)]
            for index, item in items:
                if not isinstance(item, _ActionClass):
                    continue
                where = (*path, name) if index is None else (*path, name, index)
                edge = getattr(item, "edge_properties", None)
                declared = type(item).model_fields.get("edge_properties")
                if (
                    edge is not None
                    and declared is not None
                    and isinstance(declared.annotation, type)
                    and type(edge) is not declared.annotation
                ):
                    owner = getattr(type(value), "_owner", type(value))
                    given = type(edge)
                    own = sorted(
                        set(given.model_fields) - set(declared.annotation.model_fields)
                    )
                    error = PanglossWriteRefused(
                        f"{owner.__name__}.{name}: an edge value of {given.__name__} was given where the relation "
                        f"declares {declared.annotation.__name__}. Its edges hold only {declared.annotation.__name__}'s "
                        "fields"
                        + (
                            f", so {', '.join(repr(f) for f in own)} would be lost"
                            if own
                            else ""
                        )
                        + f": give a {declared.annotation.__name__}, or declare the relation with "
                        f"{given.__name__}",
                        field=name,
                    )
                    error.path = (*where, "edge_properties")
                    raise error
                visit(item, where)

    visit(instance, ())


class _ReferenceViewBase(_ActionClass):
    id: UUID
    label: str


# --- what a client sends: the keys it may not have --------------------------------------------------------
#
# `Create`, `Update` and `ReferenceSet` refuse a key they have no field for (`extra="forbid"`): a misspelt key
# would otherwise be dropped, and the document saved without it. The one kind of key that is not a mistake is
# what the server itself gave in a read, which a client may send back as it is (`get_for_edit`, change, save):
# `meta`, the incoming relations of an entity's view, the fields only the database side has (`DBField`), what the
# server computes (`Computed()`), and
# on a reference the fields its `ReferenceView` shows. Those are taken out before anything is checked.

SERVER_KEYS = frozenset(
    {
        "meta",
        "semantic_spaces",
        "semanticSpaces",
        "context_path",
        "contextPath",
        "head_node_id",
        "headNodeId",
        "head_node_type",
        "headNodeType",
        "db_labels",
        "dbLabels",
    }
)


def with_aliases(names: Iterable[str]) -> set[str]:
    found: set[str] = set()
    for name in names:
        found.add(name)
        found.add(to_camel(name))
    return found


def server_keys(cls: type[_ActionClass]) -> set[str]:
    """The keys a read of the owner gives that a client cannot set (see above)"""
    definitions = cls._owner._meta.field_definitions
    return (
        SERVER_KEYS
        | with_aliases(definitions.incoming_fields)
        | with_aliases(
            name
            for name, field in definitions.fields.items()
            if field.db_field or is_computed(field)
        )
    )


def without_server_keys(cls: type[_ActionClass], data: Any) -> Any:
    """`data` without the keys a read of the owner gives that a client cannot set (see above)"""
    if not isinstance(data, dict):
        return data
    drop = server_keys(cls)
    if drop.isdisjoint(data):
        return data
    return {key: value for key, value in data.items() if key not in drop}


def view_keys(cls: type[_ActionClass]) -> set[str]:
    """The keys the owner's `ReferenceView` shows that a reference to it has no field for"""
    view = getattr(cls._owner, "ReferenceView", None)
    if view is None:
        return set()
    return with_aliases(
        name for name in view.model_fields if name not in cls.model_fields
    )


def dropped_keys(cls: type) -> set[str]:
    """The keys the generated model `cls` takes out of what it is given before anything is checked: none for a
    model that takes none out. (The choice of a member of a union counts with them: `tagged_union.py`)"""
    if not isinstance(cls, type) or getattr(cls, "_owner", None) is None:
        return set()
    if issubclass(cls, _ReferenceSetBase):
        return view_keys(cls)
    if issubclass(cls, (_CreateBase, _UpdateBase)):
        return server_keys(cls)
    return set()


class _ReferenceSetBase(_ActionClass):
    # (a key a reference has no field for is refused, as on `Create` and `Update`: a misspelt key is not dropped)
    model_config = ConfigDict(
        arbitrary_types_allowed=True,
        alias_generator=to_camel,
        populate_by_name=True,
        extra="forbid",
    )

    id: UUID

    @model_validator(mode="before")
    @classmethod
    def drop_what_the_view_shows(cls, data: Any) -> Any:
        """A `ReferenceView` (as a read gives it: `label`, `reference_view_extra_fields`) may be sent back as
        the reference: what it shows beyond the reference is taken out"""
        if not isinstance(data, dict):
            return data
        drop = view_keys(cls)
        if drop.isdisjoint(data):
            return data
        return {key: value for key, value in data.items() if key not in drop}

    @model_validator(mode="after")
    def remove_label(self):
        """Should not start setting the label of a ReferenceSet,
        but it's allowed as a field as it might be nice sometimes
        to write it in code for clarity"""
        self.label = None
        return self


# --- writing: Create and Update, and what is written to the database -----------------------------------


class _CreateBase(_ActionClass):
    @model_validator(mode="before")
    @classmethod
    def drop_server_keys(cls, data: Any) -> Any:
        return without_server_keys(cls, data)

    def _to_db_model(self, id: UUID | None = None):
        """The `CreateDB` written, with the id given its head (`id`: one the caller chose, so that another head of the
        same `create_heads` can name it; else a new one). It remembers what it was made from (`_made_from`: what the
        SDK's `create_heads` sends)"""
        refuse_edge_models_below(self)
        given = {} if id is None else {"id": id}
        db_model_instance: _CreateDBBase = self._owner.CreateDB(
            **{**self.model_dump(), **given}
        )
        propagate_instance_context(db_model_instance)

        if db_model_instance._fulfils_classes:
            db_model_instance = build_fulfilled_model(
                db_model_instance, db_model_instance._fulfils_classes
            )
        db_model_instance._made_from = self
        return db_model_instance

    @model_validator(mode="after")
    def propagate_bound_values(self) -> Self:
        """Get any binding-fields for this model and try to bind on nested objects"""
        bind_values_to_children(self)
        return self


class _CreateDBBase(_ActionClass):
    _propagation_pass: bool = False
    semantic_spaces: list[str] = Field(default_factory=list)
    # (the nodes this one is nested in, written as `meta.path`: `pangloss_models.context`)
    context_path: list[PathEntry] = Field(default_factory=list)
    _labels = property(get_labels_for_db_classes)
    _fulfils_cache: list | None = None
    _fulfils_classes = property(lambda self: fulfilled_classes_of(self, "Create"))
    # (the `Create` it was made from, by `_to_db_model`; None for one made otherwise)
    _made_from: Any = None

    type: str
    id: UUID

    @model_validator(mode="before")
    @classmethod
    def ensure_id(cls, data: Any) -> Any:
        """Create an ID for writing in advance"""
        if isinstance(data, dict) and not data.get("id", None):
            make_id(cls, data)
        return data


class _UpdateBase(_ActionClass):
    id: UUID

    @model_validator(mode="before")
    @classmethod
    def drop_server_keys(cls, data: Any) -> Any:
        return without_server_keys(cls, data)

    def _to_db_model(self):
        refuse_edge_models_below(self)
        db_model_instance = self._owner.UpdateDB(**self.model_dump())
        propagate_instance_context(db_model_instance)
        return db_model_instance

    @model_validator(mode="after")
    def propagate_bound_values(self) -> Self:
        """Get any binding-fields for this model and try to bind on nested objects"""
        bind_values_to_children(self)
        return self


class _UpdateDBBase(_ActionClass):
    id: UUID
    semantic_spaces: list[str] = Field(default_factory=list)
    context_path: list[PathEntry] = Field(default_factory=list)
    _labels = property(get_labels_for_db_classes)
    _fulfils_cache: list | None = None
    _fulfils_classes = property(lambda self: fulfilled_classes_of(self, "Update"))


# --- reading: what the database returns ---------------------------------------------------------------


class _FromDatabaseBase(_ActionClass):
    """A model that is made from what the database returns"""

    @model_validator(mode="before")
    @classmethod
    def convert_database_types(cls, data: Any) -> Any:
        return convert_from_database(data)

    @model_validator(mode="before")
    @classmethod
    def convert_lists(cls, data: Any) -> Any:
        return unwrap_single_item_lists(cls, data)


class _ViewBase(_FromDatabaseBase):
    id: UUID


class _APIHeadMeta(_BaseObject):
    # Who made it: one person, or several, and perhaps a toolchain (`pangloss_models.creators`)
    created_by: list[Creator] = Field(default_factory=list)
    # The admin who wrote it in the name of those, if it was not written by its creator
    uploaded_by: str | None = None
    created_when: datetime.datetime = Field(
        description="When it was made: the time in its record of creation, the same in what a create gives back "
        "(`save()`, or a POST asking for the whole view) as in every later read"
    )
    updated_by: str | None
    # The others whose changes the latest update wrote (`pangloss_models.creators.writing_with`)
    updated_with: list[str] = Field(default_factory=list)
    updated_when: datetime.datetime | None
    semantic_spaces: list[str] = Field(default_factory=list)
    path: list[PathEntry] = Field(default_factory=list)
    head_node_type: str | None = None
    head_node_id: UUID | None = None
    head_node_label: str | None = None
    # An entity that something refers to cannot be deleted: when someone tried to,
    # it was marked instead
    marked_for_deletion: bool = False
    # 1 when made, and 1 more for each update: an update can say which version it
    # was based on, and is refused if that is no longer the latest
    version: int = 1
    # False for a document that has not been published (seen only by those who are logged in), and
    # `review_status` (`unchecked`, `errors_found` or `checked`) if `pangloss-review` keeps one. Read only: an
    # update neither takes nor changes them
    published: bool = True
    review_status: str | None = None
    # Of an entity read by the id of one that was merged into it (`Entity.merge`): the ids asked for and passed
    # through, the one asked for first. And of a merged entity read as itself: the entity it was merged into
    merged_from: list[UUID] | None = None
    merged_into: UUID | None = None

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

    @field_validator("marked_for_deletion", mode="before")
    @classmethod
    def marked_for_deletion_to_false(cls, v):
        return False if v is None else v

    @model_validator(mode="before")
    @classmethod
    def convert_database_types(cls, data: Any) -> Any:
        return convert_from_database(data)


class _ListItems[T: _ReferenceViewBase](_BaseObject):
    results: list[T]
    count: int
    page: int
    page_size: int
    next_page: int | None
    previous_page: int | None
    # True if a word of the search had more hits in the text index than were looked at (`SEARCH_HIT_LIMIT`):
    # then there are more results than `count`
    truncated: bool = False
    # How many things refer to each item of the page, by id, if it was asked for (`use_counts`)
    use_counts: dict[str, int] | None = None
    # (a search of a class with search text, `Searchable`) the stored words each item of the page whose label lacks a
    # word of the search was found by, folded, by id; None when every item has every word in its label
    found_by: dict[str, list[str]] | None = None


class _HeadViewBase(_FromDatabaseBase):
    id: UUID
    meta: _APIHeadMeta

    def __repr__(self):
        return f"<{self._owner.__name__} {super().__repr__()}>"

    def __str__(self):
        return f"<{self._owner.__name__}.HeadView {super().__str__()}>"


class _EditViewBase(_HeadViewBase):
    """A head node as it is edited: its own values and outgoing relations, but none of
    the incoming relations (those belong to the documents they are written in)"""

    def __str__(self):
        return f"<{self._owner.__name__}.EditView {_ActionClass.__str__(self)}>"
