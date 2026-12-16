"""The changes that can be found between two snapshots.

Each is a small immutable record of one thing that changed, with how safe it is
(`safety`, as in `implementation_docs/migrations.md` section 5) and a description for a person. What a
change does to the data is the business of the operations that are made from them later.

The rating says what the change does to the data as it is written, with its answers (a narrowing that fails where
something is in the way is `safe`; the same with `on_narrowing: "remove"` is `lossy`):

- `safe`: nothing stored is changed (nothing at all, the database's own structure, or a check that fails the migration);
- `additive`: values are given only where there were none;
- `transforming`: what is stored is rewritten, and none of it is lost;
- `lossy`: something stored is removed or written over, and undoing the change does not bring it back;
- `manual`: it cannot be made; it is written by hand.

Only `lossy` changes what a command does (`[LOSES DATA]`, the backup and the confirmation). The rule is stated once,
with a row for every change, in `pangloss-cypher`'s `test_migration_ratings.py`.
"""

from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from typing import Any, ClassVar, Literal

from pangloss_models.exceptions import PanglossMigrationError

Safety = Literal["safe", "additive", "transforming", "lossy", "manual"]

# The order they are applied in: renames first (everything after uses the new names), then
# what others need is made, and what is gone is last
PHASE_RENAME = 0
PHASE_CREATE = 1
PHASE_ALTER = 2
PHASE_ADD_FIELD = 3
PHASE_REMOVE_FIELD = 4
PHASE_REMOVE = 5
PHASE_FULFILS = 6  # (last: it is worked out from the models as they are then)


@dataclass(frozen=True, kw_only=True)
class Change:
    """One thing that changed.

    The fields say what changed and what it is now (so that applying the changes to the
    old snapshot gives the new: `state.replay`). Some also have fields for an *answer* that
    only a person can give (a value for existing nodes, what to do with what does not
    convert); they are `None` as found by `diff`, and are filled in when the migration is
    written. A change that needs one and has none cannot be applied to a database."""

    phase: ClassVar[int] = PHASE_ALTER
    safety: ClassVar[Safety] = "safe"

    @property
    def kind(self) -> str:
        return type(self).__name__

    def describe(self) -> str:
        raise NotImplementedError

    def to_dict(self) -> dict[str, Any]:
        """The change as plain data, for a migration file (`change_from_dict` reads it)"""
        return {"change": self.kind, "safety": self.safety, **asdict(self)}


@dataclass(frozen=True, kw_only=True)
class PossibleRename:
    """Something was removed and something like it added: a rename? Only a person can
    say (the answer is given to `diff`), so it is a question, not a change."""

    what: Literal["model", "enum", "field", "enum_member"]
    # The model or enum it is in (None for a model or an enum)
    scope: str | None = None
    old: str
    new: str

    def question(self) -> str:
        if self.what in ("model", "enum"):
            return f"Was the {self.what} '{self.old}' renamed to '{self.new}'?"
        return (
            f"In '{self.scope}', was the "
            f"{'field' if self.what == 'field' else 'enum member'} '{self.old}' "
            f"renamed to '{self.new}'?"
        )


# --- enums -------------------------------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class CreateEnum(Change):
    phase: ClassVar[int] = PHASE_CREATE
    enum: str
    # The enum as in a snapshot: {"name": ..., "members": [{"name": ..., "value": ...}]}
    definition: dict[str, Any] = field(default_factory=dict)

    @property
    def members(self) -> list[str]:
        return [m["name"] for m in self.definition.get("members", [])]

    def describe(self) -> str:
        return f"Create the enum {self.enum} ({', '.join(self.members)})"


@dataclass(frozen=True, kw_only=True)
class AddEnumMember(Change):
    phase: ClassVar[int] = PHASE_CREATE
    enum: str
    member: str
    value: Any = None

    def describe(self) -> str:
        return f"Add {self.member} to the enum {self.enum}"


@dataclass(frozen=True, kw_only=True)
class RenameEnumMember(Change):
    """The name of a member changed and its value did not: an enum is stored as the values of its
    members, so nothing is stored of the name and there is nothing to do to the data"""

    phase: ClassVar[int] = PHASE_RENAME
    enum: str
    old: str
    new: str

    def describe(self) -> str:
        return f"Rename {self.enum}.{self.old} to {self.new} (the value is the same)"


@dataclass(frozen=True, kw_only=True)
class AlterEnumMemberValue(Change):
    """The value of a member changed: the data that has the old value is given the new"""

    safety: ClassVar[Safety] = "transforming"
    enum: str
    member: str
    old: Any
    new: Any

    def describe(self) -> str:
        return f"The value of {self.enum}.{self.member} changes from {self.old!r} to {self.new!r} (stored values follow)"


@dataclass(frozen=True, kw_only=True)
class RenameEnum(Change):
    """An enum has another name: nothing is stored of it, so there is nothing to do to the data"""

    phase: ClassVar[int] = PHASE_RENAME
    old: str
    new: str

    def describe(self) -> str:
        return f"Rename the enum {self.old} to {self.new}"


@dataclass(frozen=True, kw_only=True)
class RemoveEnumMember(Change):
    """A member that the models no longer have: the data that has its value has to be moved"""

    phase: ClassVar[int] = PHASE_REMOVE
    enum: str
    member: str
    # Answer: the member that values with this one are given (None: fail if any have it)
    replacement: str | None = None

    @property
    def safety(self) -> Safety:  # ty: ignore[invalid-property-type-override]
        """Lossy when its values are given another member: merged with that member's, they cannot be told apart again.
        Without a `replacement` it only checks that no value has it"""
        return "safe" if self.replacement is None else "lossy"

    def describe(self) -> str:
        return f"Stop using {self.enum}.{self.member}: values that have it are moved"


@dataclass(frozen=True, kw_only=True)
class RemoveEnum(Change):
    """An enum no field uses any more (the fields that did were removed or changed first): nothing is stored of it, so
    nothing is done to the data"""

    phase: ClassVar[int] = PHASE_REMOVE
    enum: str

    def describe(self) -> str:
        return f"Stop using the enum {self.enum}"


# --- models ------------------------------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class CreateModel(Change):
    phase: ClassVar[int] = PHASE_CREATE
    model: str
    model_kind: str
    # The model as in a snapshot, with its fields
    definition: dict[str, Any] = field(default_factory=dict)

    def describe(self) -> str:
        return f"Create the {self.model_kind} {self.model}"


@dataclass(frozen=True, kw_only=True)
class DeleteModel(Change):
    phase: ClassVar[int] = PHASE_REMOVE
    safety: ClassVar[Safety] = "lossy"
    model: str
    model_kind: str

    def describe(self) -> str:
        return f"Delete the {self.model_kind} {self.model} and all its nodes"


@dataclass(frozen=True, kw_only=True)
class RenameModel(Change):
    phase: ClassVar[int] = PHASE_RENAME
    safety: ClassVar[Safety] = "transforming"
    old: str
    new: str

    def describe(self) -> str:
        return f"Rename the model {self.old} to {self.new} (its label and `type`)"


@dataclass(frozen=True, kw_only=True)
class AlterModelKind(Change):
    safety: ClassVar[Safety] = "manual"
    model: str
    old: str
    new: str

    def describe(self) -> str:
        return f"{self.model} changed from a {self.old} to a {self.new}: the kind of a model cannot be changed"


@dataclass(frozen=True, kw_only=True)
class AlterModelLabels(Change):
    """A parent class or a trait was added or removed: the labels of its nodes change"""

    safety: ClassVar[Safety] = "transforming"
    model: str
    added: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)

    def describe(self) -> str:
        parts = [
            f"add the labels {', '.join(self.added)}" if self.added else "",
            f"remove the labels {', '.join(self.removed)}" if self.removed else "",
        ]
        return f"On {self.model}: " + "; ".join(p for p in parts if p)


@dataclass(frozen=True, kw_only=True)
class AlterModelOption(Change):
    model: str
    option: str
    old: Any
    new: Any

    def describe(self) -> str:
        return f"{self.model}: {self.option} {self.old!r} -> {self.new!r}"


# --- fields ------------------------------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class AddField(Change):
    phase: ClassVar[int] = PHASE_ADD_FIELD
    model: str
    name: str
    field_kind: str
    # Nodes that exist have no value: a required field needs one to be given
    needs_value: bool
    # The field as in a snapshot
    definition: dict[str, Any] = field(default_factory=dict)
    # Answer: the value for the nodes that exist (a literal; a list for a list field)
    default: Any = None
    # The field was written by a field that narrowed it (its edges are there): nothing to write
    from_narrowing: bool = False

    @property
    def safety(self) -> Safety:  # ty: ignore[invalid-property-type-override]
        return "additive" if self.needs_value and not self.from_narrowing else "safe"

    def describe(self) -> str:
        extra = (
            " (a value is needed for the nodes that exist)" if self.needs_value else ""
        )
        return f"Add the {self.field_kind} field {self.model}.{self.name}{extra}"


@dataclass(frozen=True, kw_only=True)
class RemoveField(Change):
    phase: ClassVar[int] = PHASE_REMOVE_FIELD
    model: str
    name: str
    field_kind: str
    # A field that narrows it writes its edges now: the field is not removed from the data
    absorbed: bool = False

    @property
    def safety(self) -> Safety:  # ty: ignore[invalid-property-type-override]
        return "safe" if self.absorbed else "lossy"

    def describe(self) -> str:
        if self.absorbed:
            return (
                f"{self.model}.{self.name} is now written by the field that narrows it"
            )
        return (
            f"Remove the {self.field_kind} field {self.model}.{self.name} and its data"
        )


@dataclass(frozen=True, kw_only=True)
class RenameField(Change):
    phase: ClassVar[int] = PHASE_RENAME
    safety: ClassVar[Safety] = "transforming"
    model: str
    old: str
    new: str

    def describe(self) -> str:
        return f"Rename the field {self.model}.{self.old} to {self.new}"


def conversion_safety(
    on_failure: str | None, mapping: dict[str, Any] | None = None
) -> Safety:
    """A value converted to another type: lossy when a value that does not convert is made null or given the default
    (`on_failure`), or when the `mapping` gives two old values the same new one; otherwise every value is kept,
    converted (one that does not convert fails the migration)"""
    if on_failure in ("null", "default"):
        return "lossy"
    if mapping is not None and len(set(map(str, mapping.values()))) != len(mapping):
        return "lossy"
    return "transforming"


@dataclass(frozen=True, kw_only=True)
class AlterLiteralType(Change):
    model: str
    name: str
    old: dict[str, Any]
    new: dict[str, Any]
    # Answers: what to do with a value that does not convert ("fail", "null" or "default"),
    # the value for "default", and for an enum the member to give each old value
    on_failure: str | None = None
    default: Any = None
    mapping: dict[str, Any] | None = None

    @property
    def safety(self) -> Safety:  # ty: ignore[invalid-property-type-override]
        return conversion_safety(self.on_failure, self.mapping)

    def describe(self) -> str:
        return f"{self.model}.{self.name}: type {_type_name(self.old)} -> {_type_name(self.new)}"


@dataclass(frozen=True, kw_only=True)
class AlterListItemType(Change):
    model: str
    name: str
    old: dict[str, Any]
    new: dict[str, Any]
    on_failure: str | None = None
    default: Any = None
    mapping: dict[str, Any] | None = None

    @property
    def safety(self) -> Safety:  # ty: ignore[invalid-property-type-override]
        return conversion_safety(self.on_failure, self.mapping)

    def describe(self) -> str:
        return f"{self.model}.{self.name}: items {_type_name(self.old)} -> {_type_name(self.new)}"


@dataclass(frozen=True, kw_only=True)
class AlterNullability(Change):
    model: str
    name: str
    nullable: bool
    # Answer, for a field that may no longer be null: the value where there is none
    default: Any = None

    @property
    def safety(self) -> Safety:  # ty: ignore[invalid-property-type-override]
        """Additive when the nodes that have no value are given `default`; otherwise nothing stored changes (a field
        made optional; a relation or an embedded object made required, which is only checked: each must have one)"""
        return "additive" if not self.nullable and self.default is not None else "safe"

    def describe(self) -> str:
        if self.nullable:
            return f"{self.model}.{self.name} may now be null"
        return f"{self.model}.{self.name} may no longer be null (a value is needed where it is)"


# (for a relation or an embedded object that may no longer be absent there is no default to give: the migration
# checks that every node has one, and fails naming how many have not)


@dataclass(frozen=True, kw_only=True)
class ChangeFieldKind(Change):
    """The field is another kind of field (a literal that is now a relation...)"""

    safety: ClassVar[Safety] = "manual"
    model: str
    name: str
    old: str
    new: str
    definition: dict[str, Any] = field(default_factory=dict)

    def describe(self) -> str:
        return f"{self.model}.{self.name} changed from a {self.old} to a {self.new} field: the kind of a field cannot be changed"


@dataclass(frozen=True, kw_only=True)
class LiteralToAnnotatedValue(Change):
    safety: ClassVar[Safety] = "transforming"
    model: str
    name: str
    annotated_model: str
    definition: dict[str, Any] = field(default_factory=dict)
    # Answer: the values of the extra fields of the annotated value, for the values that exist
    defaults: dict[str, Any] | None = None

    def describe(self) -> str:
        return f"{self.model}.{self.name}: the value is wrapped as {self.annotated_model} (values given a default for the extra fields)"


@dataclass(frozen=True, kw_only=True)
class AnnotatedValueToLiteral(Change):
    safety: ClassVar[Safety] = "lossy"
    model: str
    name: str
    annotated_model: str
    definition: dict[str, Any] = field(default_factory=dict)

    def describe(self) -> str:
        return f"{self.model}.{self.name}: {self.annotated_model} unwrapped to the value (the extra fields are lost)"


@dataclass(frozen=True, kw_only=True)
class AlterAnnotatedValue(Change):
    model: str
    name: str
    old_model: str | None
    new_model: str | None
    old_value_type: dict[str, Any] | None
    new_value_type: dict[str, Any] | None
    # Answers, written in the file: the values of the fields only the new class has, for the values that exist
    # (`defaults`, asked); and for a value that does not convert to the new type, what to do (`on_failure`: "fail",
    # "null" or "default") and the value for "default"
    defaults: dict[str, Any] | None = None
    on_failure: str | None = None
    default: Any = None
    # The fields of the old class that the new has not: their values are taken off each map (`diff` fills it in)
    dropped: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        data = super().to_dict()
        for name in ("defaults", "on_failure", "default"):
            if data[name] is None:
                # (so that the checksum of a file written before them is the same)
                del data[name]
        if not data["dropped"]:
            del data["dropped"]  # (the same)
        return data

    @property
    def safety(self) -> Safety:  # ty: ignore[invalid-property-type-override]
        """Lossy when the values of fields the new class has not are taken off (`dropped`), or when a value that does
        not convert is made null or given the default"""
        if self.dropped:
            return "lossy"
        return conversion_safety(self.on_failure)

    def describe(self) -> str:
        return f"{self.model}.{self.name}: annotated value {self.old_model} -> {self.new_model}"


@dataclass(frozen=True, kw_only=True)
class AlterEmbedded(Change):
    model: str
    name: str
    old_model: str | None
    new_model: str | None
    added_types: list[str] = field(default_factory=list)
    removed_types: list[str] = field(default_factory=list)
    types: list[str] = field(default_factory=list)
    # Answer, written in the file, for a field that no longer allows a class: the embedded objects of it "fail" the
    # migration (as when not given), or are deleted ("remove"), as `AlterRelationTarget.on_narrowing`
    on_narrowing: str | None = None

    def to_dict(self) -> dict[str, Any]:
        data = super().to_dict()
        if data["on_narrowing"] is None:
            # (so that the checksum of a file written before it is the same)
            del data["on_narrowing"]
        return data

    @property
    def safety(self) -> Safety:  # ty: ignore[invalid-property-type-override]
        """Lossy when it narrows the field and the embedded objects of a class no longer allowed are removed
        (`on_narrowing: "remove"`); otherwise nothing stored changes (a narrowing fails where there is one)"""
        return "lossy" if self.narrows and self.on_narrowing == "remove" else "safe"

    @property
    def narrows(self) -> bool:
        """A class it allowed is no longer allowed: what is stored of one is in the way"""
        return bool(self.removed_types) or (
            self.old_model != self.new_model and not self.widened
        )

    @property
    def widened(self) -> bool:
        """One model made a union that still has it (`ExactDate` to `ExactDate | UnknownDate`): every value it had
        is still one of the field's"""
        return (
            self.new_model is None
            and self.old_model is not None
            and self.old_model in self.types
            and not self.removed_types
        )

    def describe(self) -> str:
        if self.widened:
            return f"{self.model}.{self.name}: embedded {self.old_model} -> {' | '.join(self.types)}"
        return (
            f"{self.model}.{self.name}: embedded {self.old_model} -> {self.new_model}"
        )


# --- relations ---------------------------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class AlterRelationTarget(Change):
    """What the relation can be to has changed. Widening (only `added`) needs nothing;
    narrowing (anything `removed`) needs the edges that point at it to be checked."""

    model: str
    name: str
    added: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    # What it can be to now (the options of the field in a snapshot)
    options: list[dict[str, Any]] = field(default_factory=list)
    # Answer, if something was removed: "fail" or "remove" the edges that point at it
    on_narrowing: str | None = None

    @property
    def safety(self) -> Safety:  # ty: ignore[invalid-property-type-override]
        """Lossy when the edges to what it can no longer be to are removed (`on_narrowing: "remove"`); a narrowing
        otherwise fails where there is one"""
        return "lossy" if self.removed and self.on_narrowing == "remove" else "safe"

    def describe(self) -> str:
        parts = [
            f"now also {', '.join(self.added)}" if self.added else "",
            f"no longer {', '.join(self.removed)}" if self.removed else "",
        ]
        if not self.added and not self.removed:
            return f"{self.model}.{self.name}: the edge models of what it holds"
        return f"{self.model}.{self.name}: " + "; ".join(p for p in parts if p)


@dataclass(frozen=True, kw_only=True)
class AlterCardinality(Change):
    model: str
    name: str
    many: bool
    # Answer, for a list that is now a single value: "fail", or "first" (the first of the
    # list) to keep one of several
    keep: str | None = None
    # For a list that is now a single value that may not be absent (`list[Person]` -> `Person`): every node must
    # already have one, which the migration checks before it changes anything (as `AlterNullability` does)
    required: bool = False

    @property
    def safety(self) -> Safety:  # ty: ignore[invalid-property-type-override]
        """Lossy when a list becomes one value and all but the first of several are removed (`keep: "first"`);
        otherwise it fails where a node has several"""
        return "lossy" if not self.many and self.keep == "first" else "safe"

    def to_dict(self) -> dict[str, Any]:
        data = super().to_dict()
        if not data["required"]:
            # (so that the checksum of a file written before it is the same)
            del data["required"]
        return data

    def describe(self) -> str:
        if self.many:
            return f"{self.model}.{self.name} is now a list"
        if self.required:
            return (
                f"{self.model}.{self.name} is now a single value that each must have "
                "(where there are several, one is kept)"
            )
        return f"{self.model}.{self.name} is now a single value (where there are several, one is kept)"


@dataclass(frozen=True, kw_only=True)
class AlterReverseName(Change):
    safety: ClassVar[Safety] = "transforming"
    model: str
    name: str
    old: str
    new: str

    def describe(self) -> str:
        return f"{self.model}.{self.name}: the reverse edges {self.old} -> {self.new}"


@dataclass(frozen=True, kw_only=True)
class AlterEdgeModel(Change):
    """The edge models of a relation's edges have changed: the fields of those that are no longer there are taken
    off the edges, and those of the new given a value (`defaults`).

    Without `held`, the relation's own edges. With it, the edges of what a wrapper the relation holds holds, where
    this use of the wrapper gives them their edge model (`Identification[ViaEdge[Person, Certainty]]`:
    `held=["Identification.target"]`, the edges of an `Identification`'s `target` reached by this relation), a step
    for each wrapper's field from the relation inwards (`["Identification.target", "Sure.target"]` for
    `Identification[Sure[ViaEdge[Person, Certainty]]]`). `old` and `new` are then the edge models of the edges
    there (the use's, else the one the wrapper's field declares)."""

    model: str
    name: str
    old: list[str] = field(default_factory=list)
    new: list[str] = field(default_factory=list)
    options: list[dict[str, Any]] = field(default_factory=list)
    held: list[str] = field(default_factory=list)
    # Answer, for an edge model that is added: the values of its fields for the edges that exist
    defaults: dict[str, Any] | None = None

    @property
    def safety(self) -> Safety:  # ty: ignore[invalid-property-type-override]
        """Lossy when an edge model is taken off: its fields' values go (those it shares by name with a new one are
        kept, which the change does not know: it is marked lossy all the same)"""
        return "lossy" if set(self.old) - set(self.new) else "additive"

    def to_dict(self) -> dict[str, Any]:
        data = super().to_dict()
        if not data["held"]:
            # (so that the checksum of a file written before it is the same)
            del data["held"]
        return data

    @property
    def where(self) -> str:
        """The edges it is of, for a person: `Statement.about`, or `Identification.target in Statement.about`"""
        return " in ".join([*reversed(self.held), f"{self.model}.{self.name}"])

    def describe(self) -> str:
        return f"{self.where}: properties on the edge {self.old} -> {self.new}"


@dataclass(frozen=True, kw_only=True)
class AlterParentFields(Change):
    """The parent fields that this field narrows have changed: the edge pair is written
    for each of them as well"""

    model: str
    name: str
    added: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    # The edge pairs of the field now, as `storage["edges"]` of a snapshot
    edges: list[list[str | None]] = field(default_factory=list)

    @property
    def safety(self) -> Safety:  # ty: ignore[invalid-property-type-override]
        return "lossy" if self.removed else "additive"

    def describe(self) -> str:
        parts = [
            f"now also narrows {', '.join(self.added)}" if self.added else "",
            f"no longer narrows {', '.join(self.removed)}" if self.removed else "",
        ]
        return f"{self.model}.{self.name}: " + "; ".join(p for p in parts if p)


@dataclass(frozen=True, kw_only=True)
class WrapRelation(Change):
    """A relation to `T` is now to `Wrapper[T]`: a node is inserted on each edge"""

    safety: ClassVar[Safety] = "transforming"
    model: str
    name: str
    wrapper: str
    wrapper_kind: str
    # What the relation can be to now (the options of the field in a snapshot)
    options: list[dict[str, Any]] = field(default_factory=list)
    # Answer: the values of the wrapper's own fields for the relations that exist
    defaults: dict[str, Any] | None = None

    def describe(self) -> str:
        return f"{self.model}.{self.name}: each relation is wrapped in a {self.wrapper} ({self.wrapper_kind})"


@dataclass(frozen=True, kw_only=True)
class UnwrapRelation(Change):
    """A relation to `Wrapper[T]` is now to `T`: the node on each edge is removed"""

    safety: ClassVar[Safety] = "lossy"
    model: str
    name: str
    wrapper: str
    wrapper_kind: str
    options: list[dict[str, Any]] = field(default_factory=list)

    def describe(self) -> str:
        return f"{self.model}.{self.name}: each {self.wrapper} ({self.wrapper_kind}) is removed, and what it held"


@dataclass(frozen=True, kw_only=True)
class ChangeWrapper(Change):
    """A relation to `Old[T]` is now to `New[T]`: each node of the old is made one of the new. Lossy: the values of
    the fields the new has not are taken off (the change does not know whether there are any)"""

    safety: ClassVar[Safety] = "lossy"
    model: str
    name: str
    old_wrapper: str
    new_wrapper: str
    wrapper_kind: str
    options: list[dict[str, Any]] = field(default_factory=list)
    # Answer: the values of the fields of the new wrapper that the old has not
    defaults: dict[str, Any] | None = None

    def describe(self) -> str:
        return (
            f"{self.model}.{self.name}: each {self.old_wrapper} becomes a {self.new_wrapper}"
            f" (the fields it has not are given values; those the new has not are lost)"
        )


@dataclass(frozen=True, kw_only=True)
class LiteralsToEmbedded(Change):
    """Literal fields that are now the fields of an embedded object: a node for each"""

    safety: ClassVar[Safety] = "transforming"
    model: str
    name: str
    embedded_model: str
    fields: list[str] = field(default_factory=list)
    # The field as in a snapshot, and the literal fields it replaces
    definition: dict[str, Any] = field(default_factory=dict)
    # Answer: the values of the embedded object's other fields (it may be abstract: its `type`)
    defaults: dict[str, Any] | None = None
    embedded_type: str | None = None

    def describe(self) -> str:
        return (
            f"{self.model}: {', '.join(self.fields)} become the fields of the {self.embedded_model} "
            f"{self.name}"
        )


@dataclass(frozen=True, kw_only=True)
class EmbeddedToLiterals(Change):
    """The fields of an embedded object are now literal fields of the model that holds it"""

    safety: ClassVar[Safety] = "lossy"
    model: str
    name: str
    embedded_model: str
    fields: list[str] = field(default_factory=list)
    # The literal fields as in a snapshot
    definitions: list[dict[str, Any]] = field(default_factory=list)

    def describe(self) -> str:
        return (
            f"{self.model}: the {self.embedded_model} {self.name} is removed, and its fields "
            f"{', '.join(self.fields)} are fields of {self.model} (any other fields of it are lost)"
        )


# --- the database's own structure ---------------------------------------------------------


def structure_name(entry: dict[str, Any]) -> str:
    """How an index or a constraint is called: `:Label(property, ...)`"""
    text = f":{entry['label']}" + (
        f"({', '.join(entry['properties'])})" if entry["properties"] else ""
    )
    return f"{entry['name']} on {text}" if entry.get("name") else text


# The measures of nearness a vector index may have (`"cos"`, the cosine of the two vectors; both backends have it)
VECTOR_METRICS = ("cos",)


def _is_name(value: Any) -> bool:
    return (
        isinstance(value, str) and value.isascii() and value.isidentifier()
    )  # (what a query can have as a name)


def _is_count(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def check_index_entry(entry: dict[str, Any]) -> None:
    """Refuse an entry of a vector index (`kind` `"vector"`) that lacks what one needs: a `name`, a `label`, exactly one
    property in `properties`, a `dimension` (a whole number above 0), a `metric` of `VECTOR_METRICS`, and, if given, a
    `capacity` (a whole number above 0: where the index starts, not a limit), and, if given, `quantization` (True or
    False: whether Neo4j may store the vectors quantized, which costs recall; Memgraph has no such setting). (The other
    kinds are what the database packages and the models make, and are not checked here)"""
    if entry.get("kind") != "vector":
        return
    called = f"The vector index {entry.get('name') or '(with no name)'}"
    missing = [
        key for key in ("name", "label", "dimension", "metric") if key not in entry
    ]
    if missing:
        raise PanglossMigrationError(f"{called} has no {', '.join(missing)}")
    if not _is_name(entry["name"]):
        raise PanglossMigrationError(
            f"{called}: its name must be a name a query can have (letters, digits and _)"
        )
    if not _is_name(entry["label"]):
        raise PanglossMigrationError(f"{called}: '{entry['label']}' is not a label")
    properties = entry.get("properties")
    if (
        not isinstance(properties, list)
        or len(properties) != 1
        or not _is_name(properties[0])
    ):
        raise PanglossMigrationError(
            f"{called} must have exactly one property in `properties` (it has {properties!r})"
        )
    if not _is_count(entry["dimension"]):
        raise PanglossMigrationError(
            f"{called}: its dimension must be a whole number above 0 (it is {entry['dimension']!r})"
        )
    if entry["metric"] not in VECTOR_METRICS:
        raise PanglossMigrationError(
            f"{called}: its metric must be one of {', '.join(VECTOR_METRICS)} (it is {entry['metric']!r})"
        )
    if "capacity" in entry and not _is_count(entry["capacity"]):
        raise PanglossMigrationError(
            f"{called}: its capacity must be a whole number above 0 (it is {entry['capacity']!r})"
        )
    if "quantization" in entry and not isinstance(entry["quantization"], bool):
        raise PanglossMigrationError(
            f"{called}: its quantization must be True or False (it is {entry['quantization']!r})"
        )


def index_description(entry: dict[str, Any]) -> str:
    """`index name on :Label(property)`, with what kind of index it is, and a vector index's settings"""
    kind = entry.get("kind")
    text = f"{kind + ' ' if kind in ('text', 'vector') else ''}index {structure_name(entry)}"
    if kind == "vector":
        text += f" (dimension {entry['dimension']}, metric {entry['metric']})"
    return text


@dataclass(frozen=True, kw_only=True)
class AddIndex(Change):
    """An index on a label (`kind` `"label"`), on a label and properties (`"label+property"`), a text
    index (`"text"`, with a `name`), or a vector index (`"vector"`, with a `name`, one property, a
    `dimension`, the `metric` `"cos"`, perhaps a `capacity` and a `quantization`: `check_index_entry`). Made outside a
    transaction, and if it is not there already."""

    phase: ClassVar[int] = PHASE_CREATE
    index: dict[str, Any]

    def __post_init__(self) -> None:
        check_index_entry(self.index)

    def describe(self) -> str:
        return f"Create the {index_description(self.index)}"


@dataclass(frozen=True, kw_only=True)
class RemoveIndex(Change):
    index: dict[str, Any]

    def __post_init__(self) -> None:
        check_index_entry(self.index)

    @property
    def phase(self) -> int:  # ty: ignore[invalid-property-type-override]
        """Last, as what is removed is; but a vector or text index is dropped before the indexes are made: it has a
        name, so one with other settings (another dimension, another property) under the same name is a remove and an
        add, and the add can be made only when the old one is gone (Memgraph finds a text index by its name and makes
        none while the name is there; Neo4j's `CREATE FULLTEXT INDEX ... IF NOT EXISTS` makes none either)"""
        return (
            PHASE_CREATE
            if self.index.get("kind") in ("vector", "text")
            else PHASE_REMOVE
        )

    def describe(self) -> str:
        return f"Drop the {index_description(self.index)}"


@dataclass(frozen=True, kw_only=True)
class AddConstraint(Change):
    """A uniqueness constraint (`kind` `"unique"`): it fails if the data already breaks it"""

    phase: ClassVar[int] = PHASE_CREATE
    constraint: dict[str, Any]

    def describe(self) -> str:
        return f"Require {structure_name(self.constraint)} to be unique"


@dataclass(frozen=True, kw_only=True)
class RemoveConstraint(Change):
    phase: ClassVar[int] = PHASE_REMOVE
    constraint: dict[str, Any]

    def describe(self) -> str:
        return f"Stop requiring {structure_name(self.constraint)} to be unique"


# --- which classes a node fulfils ---------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class RecomputeFulfils(Change):
    """What a model fulfils (`Fulfils`) has changed: the nodes of exactly that model are given the
    labels of the classes they fulfil now, and lose those of the classes they no longer do.

    `fulfils` is what the model declares now (as the snapshot has it); `before` and `after` say for
    each class its labels and what a node needs to have to fulfil it (see `fulfils.fulfilment`)."""

    phase: ClassVar[int] = PHASE_FULFILS
    safety: ClassVar[Safety] = "transforming"
    model: str
    fulfils: list[dict[str, Any]] = field(default_factory=list)
    before: list[dict[str, Any]] = field(default_factory=list)
    after: list[dict[str, Any]] = field(default_factory=list)

    def describe(self) -> str:
        classes = sorted({e["class"] for e in [*self.before, *self.after]})
        return f"{self.model}: which of {', '.join(classes) or 'none'} its nodes fulfil is worked out again (their labels)"


# --- which edge model an edge is of ------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class RecordEdgeModels(Change):
    """Every edge of a relation that has an edge model is given the name of that edge model (`pg_edge_model`), by what
    the models say at this point: for a database written before edges recorded it. (The backends ship it; a change of
    the models that alters which edge model an edge is of, `AlterEdgeModel` and the like, records it itself.) It
    changes nothing a stored document says."""

    safety: ClassVar[Safety] = "transforming"

    def describe(self) -> str:
        return "The edges of every relation with an edge model are given its name"


# --- by hand -----------------------------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class RunCypher(Change):
    """A query written by hand, run in the transaction of the migration. It does not change what
    the models are (that is the other changes, or `StateOnly`), only the data.

    It is written for one backend's Cypher, which `dialect` names (`"memgraph"`, `"neo4j"`): the
    backends store some things differently (a `meta`, an annotated value), so a query for one may do
    something else on the other. A migration is refused by a backend it was not written for, unless a
    `RunCypher` for that backend is next to it (`check_dialects`): of those next to each other, the
    one for the backend in use runs. Without a `dialect` (a file written before there was one), it is
    taken as written for the backend that applies it.

    DDL (enums, indexes) cannot be run: Memgraph refuses it in a transaction."""

    query: str
    dialect: str | None = None
    parameters: dict[str, Any] = field(default_factory=dict)
    # Whether it loses data (asked about before it is applied)
    lossy: bool = False
    # The models it changes, to read them afterwards (None: all of them)
    affects: list[str] | None = None
    note: str = ""
    # What undoes it (going backwards): without a query, the migration cannot be undone
    reverse_query: str | None = None
    reverse_parameters: dict[str, Any] | None = None

    @property
    def safety(self) -> Safety:  # ty: ignore[invalid-property-type-override]
        return "lossy" if self.lossy else "transforming"

    def to_dict(self) -> dict[str, Any]:
        data = super().to_dict()
        if data["dialect"] is None:
            del data[
                "dialect"
            ]  # (so that the checksum of a file written before it is the same)
        return data

    def describe(self) -> str:
        on = (
            f" ({DIALECT_NAMES.get(self.dialect, self.dialect)})"
            if self.dialect
            else ""
        )
        return f"Run a query{on}: {self.note or ' '.join(self.query.split())[:70]}"


# How a dialect is named in a message
DIALECT_NAMES = {"memgraph": "Memgraph", "neo4j": "Neo4j"}


def check_dialects(changes: Iterable[Change], dialect: str | None) -> list[RunCypher]:
    """Refuse the changes if a `RunCypher` among them was written for another dialect than `dialect` and has no
    `RunCypher` for `dialect` next to it (in the run of `RunCypher`s with a dialect that it is in). Gives the ones
    without a dialect, which are taken as written for this one. A backend that does not run Cypher (`dialect` None)
    refuses every `RunCypher`."""
    if dialect is None:
        for change in changes:
            if isinstance(change, RunCypher):
                raise PanglossMigrationError(
                    f"{change.describe()}: this backend does not run Cypher: write it as a `RunPython`"
                )
        return []
    unnamed: list[RunCypher] = []
    run: list[RunCypher] = []

    def end_of_run() -> None:
        if run and not any(change.dialect == dialect for change in run):
            written = DIALECT_NAMES.get(run[0].dialect or "", run[0].dialect)
            here = DIALECT_NAMES.get(dialect, dialect)
            raise PanglossMigrationError(
                f"{run[0].describe()}: this migration was written for {written}; give a {here} version with "
                f'`RunCypher(..., dialect="{dialect}")` next to it'
            )
        run.clear()

    for change in changes:
        if isinstance(change, RunCypher) and change.dialect is not None:
            run.append(change)
            continue
        end_of_run()
        if isinstance(change, RunCypher):
            unnamed.append(change)
    end_of_run()
    return unnamed


@dataclass(frozen=True, kw_only=True)
class RunPython(Change):
    """A function written by hand, called as `function(tx, state)` in the transaction of the
    migration (`tx.run(...)` makes a query; `state` is the snapshot of the models before it). It may
    be `async`. Given as `"package.module:name"`, or as the function itself, which is kept as that.

    The checksum of the migration is of the name: a change to the function is not noticed."""

    function: str
    lossy: bool = False
    affects: list[str] | None = None
    note: str = ""
    # What undoes it (going backwards), given in the same way as `function`
    reverse_function: str | None = None

    def __post_init__(self) -> None:
        for name in ("function", "reverse_function"):
            function = getattr(self, name)
            if callable(function):
                object.__setattr__(
                    self, name, f"{function.__module__}:{function.__qualname__}"
                )

    @property
    def safety(self) -> Safety:  # ty: ignore[invalid-property-type-override]
        return "lossy" if self.lossy else "transforming"

    def resolve(self, function: str | None = None) -> Any:
        """The function itself (or, given its name, that one)"""
        import importlib

        function = function or self.function
        module, _, path = function.partition(":")
        if not path:
            raise ValueError(f"'{function}' is not 'module:function'")
        found: Any = importlib.import_module(module)
        for part in path.split("."):
            found = getattr(found, part)
        return found

    def describe(self) -> str:
        return f"Run {self.function}" + (f": {self.note}" if self.note else "")


@dataclass(frozen=True, kw_only=True)
class StateOnly(Change):
    """Changes to what the models are, without anything done to the data: for a change that was
    refused as `[NEEDS CODE]`, whose data was moved by a `RunCypher` or `RunPython` before it."""

    changes: tuple[Change, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "changes",
            tuple(
                change_from_dict(i) if isinstance(i, dict) else i for i in self.changes
            ),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "change": self.kind,
            "safety": self.safety,
            "changes": [change.to_dict() for change in self.changes],
        }

    def describe(self) -> str:
        return "The models (only): " + "; ".join(
            change.describe() for change in self.changes
        )


def _type_name(descriptor: dict[str, Any]) -> str:
    if descriptor.get("type") == "enum":
        return f"enum {descriptor['enum']}"
    if descriptor.get("type") == "list":
        return f"list[{_type_name(descriptor['item'])}]"
    return str(descriptor.get("type"))


def change_from_dict(data: dict[str, Any]) -> Change:
    """A change from what `Change.to_dict()` made"""
    data = dict(data)
    name = data.pop("change")
    data.pop("safety", None)
    try:
        cls = _change_types()[name]
    except KeyError:
        raise ValueError(f"There is no change called {name}") from None
    return cls(**data)


def _change_types() -> dict[str, type[Change]]:
    types: dict[str, type[Change]] = {}
    pending = list(Change.__subclasses__())
    while pending:
        cls = pending.pop()
        types[cls.__name__] = cls
        pending.extend(cls.__subclasses__())
    return types
