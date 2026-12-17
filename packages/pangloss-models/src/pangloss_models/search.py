"""Structured search: finding documents and entities by a pattern written as JSON (see implementation_docs/structured-search.md).

    {"type": "Letter", "where": {"date": {"gt": "1500-01-01"}, "sender": {"is": "0194…"}}}

`Match` is the pattern, and `check_match` checks it against the models: every field has to exist, every
operator has to fit the type of its field, and every value is made the type of the field. What comes out
(`CheckedCondition`) is all a backend needs to build its query; nothing in it is text from the request.
"""

import contextlib
import contextvars
import enum
import types as pytypes
import typing
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from collections.abc import Generator
from typing import Any, Literal, cast
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    GetCoreSchemaHandler,
    StrictBool,
    TypeAdapter,
    ValidationError,
    field_validator,
    model_validator,
)
from pydantic_core import core_schema

from pangloss_models import literals
from pangloss_models.exceptions import PanglossSearchError, PanglossUnknownTypeError
from pangloss_models.field_definitions import (
    EmbeddedFieldDefinition,
    ListFieldDefinition,
    LiteralFieldDefinition,
    RelationFieldDefinition,
    RelationToCitation,
    RelationToConjunction,
    RelationToDocument,
    RelationToEntity,
    RelationToReifiedRelation,
    RelationToReifiedRelationDocument,
    RelationToSemanticSpace,
)
from pangloss_models.model_bases.document import Document
from pangloss_models.model_bases.embedded import Embedded
from pangloss_models.model_bases.entity import Entity

# The most that can be asked for in one search
MAX_SEARCH_PAGE_SIZE = 100
MAX_CONDITIONS = 20
MAX_VALUES = 100
# Nesting is not limited by what the data may hold (a document can be nested as deep as it likes, and an entity
# is reached through many relations): the size of a search is. What is limited is how deep the JSON is read (so
# that a hostile one cannot make the reading recurse without end), and how many patterns and expressions there
# are in all.
MAX_DEPTH = 50
MAX_PATTERNS = 50  # (patterns for what a relation points at, in one search)
MAX_EXPRESSIONS = 500


class SearchKey(enum.StrEnum):
    """The keys of a `where` that are not the fields of a model: combinators, and conditions of the whole node.
    (A `StrEnum`: a key is its string, so either can be written in a `where`.)"""

    ALL = "$all"
    ANY_OF = "$any_of"
    NOT = "$not"
    # (any relation of the node; of any node of the document)
    ANY = "$any"
    MENTIONS = "$mentions"
    SOMEWHERE = "$somewhere"
    INCOMING = "$incoming"
    SPACES = "$spaces"


class RuleKey(enum.StrEnum):
    """The keys of a `where` that are only in the body of a rule (`pangloss-derived`), never in a search: a variable
    (`{"$var": "a"}`), and the node itself as one (`"$is"`). (Apart from `SearchKey`, which the interface's
    TypeScript has too)"""

    IS = "$is"
    VAR = "$var"


class Var[T]:
    """A variable of a rule (`pangloss-derived`): a node of the class `model` (an entity, a document, an embedded
    object), or a value of a literal type (`Var[int]`). Where a search pattern takes a value or an entity, the body of
    a rule can take a variable, and a variable used twice joins what the two places hold. A search has none.

    `@rule` makes them from the parameters of the rule's function; `Var("a", Person)` makes one by hand. Its JSON is
    `{"$var": "a"}`."""

    __slots__ = ("_model", "_name")

    def __init__(self, name: str, model: type[T]):
        self._name = name
        self._model = model

    # (read only: so that a type checker takes `Var` as covariant, and a `Var[Person]` is a `Var[Agent]`)
    @property
    def name(self) -> str:
        return self._name

    @property
    def model(self) -> type[T]:
        return self._model

    def __repr__(self) -> str:
        return f"Var({self.name!r}, {getattr(self.model, '__name__', self.model)})"

    def to_json(self) -> dict[str, str]:
        return {RuleKey.VAR.value: self.name}

    # (a comparison of two variables, or of one and a value, is a constraint of the rule: `y1 < y2`. Not `==`: a
    # variable must stay usable in a set and as the key of a dict)
    def __lt__(self, other: Any) -> "VarComparison":
        return VarComparison("lt", self, other)

    def __le__(self, other: Any) -> "VarComparison":
        return VarComparison("lte", self, other)

    def __gt__(self, other: Any) -> "VarComparison":
        return VarComparison("gt", self, other)

    def __ge__(self, other: Any) -> "VarComparison":
        return VarComparison("gte", self, other)

    @classmethod
    def __get_pydantic_core_schema__(
        cls, source: Any, handler: GetCoreSchemaHandler
    ) -> core_schema.CoreSchema:
        # (the class it is of is checked by `check_rule`, which can say which rule and pattern it is in)
        return core_schema.is_instance_schema(Var)


@dataclass(frozen=True)
class VarComparison:
    """`a < b` of two variables (or of one and a value): a constraint of a rule"""

    operator: str
    left: Var
    right: Any


@dataclass(frozen=True)
class Checked:
    """What an extension's key checked to: compiled by its own `cypher(compiler, var)`, given the search compiler
    (for `param`, `name`, `all_of`) and the variable of the node tested"""

    cypher: Callable[[Any, str], str]
    description: str = ""
    prepare: Callable[[], Awaitable[None]] | None = None
    """What it has to read before it can be compiled (the entities a `$same_as` stands for): awaited once by the
    backend that runs the search (`prepare_extensions`), never by a check alone"""


@dataclass(frozen=True)
class Extension:
    """A key of a `where` that an optional package adds (`pangloss-derived` adds `$derived`: the entity has a derived
    fact of a class, fitting a filter). `check(model, value, top, path)` gives a `Checked`, or raises
    `PanglossSearchError`; `kind` says which nodes take it (`entity`, `document`, or both).

    `flag`: its value is `true` or `false`, and the search form offers it as a filter of its own ("derived: yes /
    no"), for the classes `offered_for` says (all of its kinds, if not given): the export of the search patterns
    names it for each (`flags`).

    `widens`: its value is the id of an entity, and it finds that entity or others it stands for (`$same_as` of
    `pangloss-library`: those recorded as the same). The search form offers it beside the entities picked for a
    relation to one of the classes `offered_for` says, and writes `{"where": {key: id}}` for each entity picked: the
    export of the search patterns names it for each (`widens`)"""

    key: str
    check: Callable[[type, Any, bool, str], Checked]
    kinds: tuple[str, ...] = ("entity", "document")
    flag: bool = False
    offered_for: Callable[[type], bool] | None = None
    widens: bool = False


extensions: dict[str, Extension] = {}


def checked_extensions(checked: Any) -> list[Checked]:
    """Every `Checked` of an extension in what a search was checked to, at any depth"""
    found: list[Checked] = []

    def walk(value: Any) -> None:
        if isinstance(value, Checked):
            found.append(value)
        elif isinstance(value, (list, tuple)):
            for each in value:
                walk(each)
        elif isinstance(value, (CheckedCondition, CheckedPattern)):
            walk(value.value if isinstance(value, CheckedCondition) else value.items)
        elif isinstance(value, CheckedIncoming):
            walk(value.pattern)
        elif isinstance(value, AnyOf):
            walk(value.branches)
        elif isinstance(value, Not):
            walk(value.items)

    walk(checked)
    return found


async def prepare_extensions(checked: Any) -> None:
    """(A backend, before it compiles a search) let each extension that has something to read first read it"""
    for extension in checked_extensions(checked):
        if extension.prepare is not None:
            await extension.prepare()


# What hides a document from a search that leaves wrappers out (`Match.exclude_wrappers`), beside what hides it from
# its reader: each function is given the compiler (`compiler.excluded`, `compiler.excluded_labels()`) and the
# variable of a head node, and gives a Cypher condition that is true of a head the search reads nothing inside, or
# None. The compiler puts it where it tests whether the reader sees the head of a document of the pattern. A search
# with no `exclude_wrappers` asks none. (`pangloss-derived`: a document derived through one of the wrappers left out
# says plainly what was only found through it.)
head_conditions: list[Callable[[Any, str], str | None]] = []


def register_extension(extension: Extension) -> None:
    if not extension.key.startswith("$"):
        raise ValueError(
            f"The key of an extension begins with '$': not {extension.key!r}"
        )
    extensions[extension.key] = extension


# The variables of the rule whose body is being checked (`check_rule` of `pangloss-derived`), by name: a pattern may
# have them only then
rule_variables: contextvars.ContextVar[dict[str, Var] | None] = contextvars.ContextVar(
    "rule_variables", default=None
)


@contextlib.contextmanager
def checking_rule(variables: dict[str, Var]) -> Generator[None]:
    """Patterns checked inside the block may have these variables"""
    token = rule_variables.set(variables)
    try:
        yield
    finally:
        rule_variables.reset(token)


def parse_where(raw: Any, depth: int = 0) -> dict[str, Any]:
    """A `where`: a field's key to its `Condition`, and the combinators (`$all` and `$any_of`: lists of
    `where`s; `$not`: a `where`), each made into the same. A `Where` (or the classes of `search_where`, in the
    dict) is taken as the JSON it stands for."""
    from pangloss_models.search_where import Where, where_json

    # (a pattern written with the classes of `search_where` is made into the JSON it stands for)
    if isinstance(raw, Where):
        raw = raw.to_json()
    if not isinstance(raw, dict):
        raise ValueError("'where' must be an object")
    raw = where_json(raw)
    if depth > MAX_DEPTH:
        raise ValueError(f"patterns are nested more than {MAX_DEPTH} deep")
    parsed: dict[str, Any] = {}
    for key, value in raw.items():
        if key in (SearchKey.ALL, SearchKey.ANY_OF):
            if not isinstance(value, list) or not value or len(value) > MAX_VALUES:
                raise ValueError(f"{key} needs a list of conditions")
            parsed[key] = [parse_where(item, depth + 1) for item in value]
        elif key == SearchKey.NOT:
            parsed[key] = parse_where(value, depth + 1)
        elif key in (SearchKey.ANY, SearchKey.MENTIONS):
            parsed[key] = Condition.model_validate(value)
        elif key == SearchKey.SOMEWHERE:
            if not isinstance(value, list) or not value or len(value) > MAX_VALUES:
                raise ValueError("$somewhere needs a list of patterns")
            parsed[key] = [Condition.model_validate(v) for v in value]
        elif key == SearchKey.INCOMING:
            items = value if isinstance(value, list) else [value]
            if not items or len(items) > MAX_VALUES:
                raise ValueError("$incoming needs a pattern, or a list of them")
            parsed[key] = [Incoming.model_validate(v) for v in items]
        elif key == RuleKey.IS:
            parsed[key] = Condition.model_validate(value)
        elif key == SearchKey.SPACES:
            if (
                not isinstance(value, list)
                or not value
                or not all(isinstance(v, str) for v in value)
            ):
                raise ValueError("$spaces needs a list of the names of semantic spaces")
            parsed[key] = value
        elif key in extensions:
            parsed[key] = value.to_json() if hasattr(value, "to_json") else value
        elif key.startswith("$"):
            raise ValueError(f"'{key}' is not supported")
        else:
            # (a `Condition` given is taken as it is)
            parsed[key] = Condition.model_validate(value)
    return parsed


class EdgeCondition(BaseModel):
    """What the properties of an edge have to be: the fields of an edge model (`type`: its name), as a `where` of them.
    `{"type": "Likelihood", "where": {"percent": {"gte": 60}}}`"""

    model_config = ConfigDict(extra="forbid")

    type: str
    where: dict[str, Any] = Field(default_factory=dict)

    @field_validator("where", mode="before")
    @classmethod
    def _where(cls, raw: Any) -> Any:
        return parse_where(raw or {}, 1)


class ThroughStep(BaseModel):
    """A wrapper a relation has to pass through (`type`: a semantic space, a conjunction or a reified relation), with
    what it has to be: `where`, of its own values, and `edge`, of the edge that leaves it towards what the relation is
    to. `{"type": "WeightedAlternative", "edge": {"type": "Likelihood", "where": {"percent": {"gte": 60}}}}`. (A wrapper
    with nothing asked of it is written as its name alone.)"""

    model_config = ConfigDict(extra="forbid")

    type: str
    where: dict[str, Any] | None = None
    edge: EdgeCondition | None = None

    @field_validator("where", mode="before")
    @classmethod
    def _where(cls, raw: Any) -> Any:
        return None if raw is None else parse_where(raw, 1)


class ViaItem(BaseModel):
    """A place on the way of a relation (`via`): an edge of the edge model `type` whose properties fit `where`, or a
    wrapper of the class `type` (or one below it) whose own values fit `where`. `where` may be left out: the item is then
    met by any edge of that edge model (an edge records which it is of), or by any wrapper of that class.
    `{"type": "Certainty", "where": {"value": {"gte": 8}}}` (implementation_docs/relation-steps-plan.md)"""

    model_config = ConfigDict(extra="forbid")

    type: str
    where: dict[str, Any] | None = None

    @field_validator("where", mode="before")
    @classmethod
    def _where(cls, raw: Any) -> Any:
        return None if raw is None else parse_where(raw, 1)


class Condition(BaseModel):
    """What a field has to be. Several operators in one condition all have to hold (`gt` and `lt`).
    For a relation, `type` and `where` are a pattern for what it points at."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    eq: Any = None
    ne: Any = None
    gt: Any = None
    gte: Any = None
    lt: Any = None
    lte: Any = None
    between: list[Any] | None = None
    in_: list[Any] | None = Field(default=None, alias="in")
    contains: Any = None
    contains_any: list[Any] | None = None
    contains_all: list[Any] | None = None
    starts_with: str | None = None
    exists: StrictBool | None = None
    is_: UUID | None = Field(default=None, alias="is")
    is_any: list[UUID] | None = None
    through: list[str | ThroughStep] | None = None
    # (of a relation: what the edge that reaches what it is to has to be, by the fields of its edge model)
    edge: EdgeCondition | None = None
    # (of a relation: the places of its way, edges and wrappers, in the order the annotation nests them)
    via: list[ViaItem] | None = None
    type: str | None = None
    where: dict[str, Any] | None = None
    # (a variable: only in the body of a rule. `{"$var": "a"}` and `{"is": {"$var": "a"}, "through": [...]}`)
    var: str | None = Field(default=None, alias="$var")

    @model_validator(mode="before")
    @classmethod
    def _variable(cls, raw: Any) -> Any:
        if isinstance(raw, Var):
            return {RuleKey.VAR.value: raw.name}
        if isinstance(raw, dict):
            given = raw.get("is", raw.get("is_"))
            if isinstance(given, Var):
                given = given.to_json()
            if isinstance(given, dict) and set(given) == {RuleKey.VAR.value}:
                raw = {k: v for k, v in raw.items() if k not in ("is", "is_")} | given
        return raw

    @field_validator("where", mode="before")
    @classmethod
    def _where(cls, raw: Any) -> Any:
        return None if raw is None else parse_where(raw, 1)

    def operators(self) -> list[str]:
        """The operators given, by the name they are written with. (`eq: null` is given, though it is `None`)"""
        names = {"in_": "in", "is_": "is"}
        return [
            names.get(name, name)
            for name in self.model_fields_set
            if name not in ("type", "where", "through", "edge", "via", "var")
        ]

    @property
    def of_relations(self) -> bool:
        """Whether it has what only a relation takes, beside the operators: `through`, `edge`, `via`"""
        return self.through is not None or self.edge is not None or self.via is not None

    @property
    def is_pattern(self) -> bool:
        return "type" in self.model_fields_set or "where" in self.model_fields_set


class Incoming(BaseModel):
    """What refers to an entity: a node of class `type` that fits `where`, with a relation `field` (of that class;
    any relation that can point at the entity, if left out) that points at the entity, through `through`
    wrappers if given, and by a way that is as `via` says (as `Condition.via`: the places of the way from the node
    to the entity, in that order)."""

    model_config = ConfigDict(extra="forbid")

    type: str
    field: str | None = None
    through: list[str] | None = None
    via: list[ViaItem] | None = None
    where: dict[str, Any] | None = None

    @field_validator("where", mode="before")
    @classmethod
    def _where(cls, raw: Any) -> Any:
        return None if raw is None else parse_where(raw, 1)


MAX_ORDER_BY = 3


class OrderBy(BaseModel):
    """What to order the results by: a field of the class (`label`, `year`), or a field of an embedded object
    in one, written with dots (`when.sort_day`). Nodes without a value come last, ascending or descending."""

    model_config = ConfigDict(extra="forbid")

    field: str = Field(min_length=1, max_length=200)
    direction: Literal["asc", "desc"] = "asc"


class Match(BaseModel):
    """A pattern for a node. `type` is the class searched (the one the search is called on, if it is left out).
    The results are ordered by `order_by` (by label if it is not given), and then by label."""

    model_config = ConfigDict(extra="forbid")

    type: str | None = None
    where: dict[str, Any] = Field(default_factory=dict)
    order_by: list[OrderBy] = Field(default_factory=list, max_length=MAX_ORDER_BY)
    # The names of wrappers (semantic spaces, conjunctions, reified relations) that no relation of the search passes
    # through: what is inside one is not found by way of it. A relation otherwise sees through every wrapper
    # (`check_excluded`; implementation_docs/structured-search.md, "A search that leaves wrappers out")
    exclude_wrappers: list[str] = Field(default_factory=list, max_length=MAX_VALUES)

    @field_validator("where", mode="before")
    @classmethod
    def _where(cls, raw: Any) -> Any:
        return parse_where(raw)


def search_match(
    cls: type, pattern: Any = None, order_by: list[OrderBy | str] | None = None
) -> Match:
    """What `Model.search` is given, as a `Match`: a `Match`, a `Where` (`Letter.Where(...)`; its model is the
    `type`), or nothing (all of them); and `order_by`, of `OrderBy`s or the names of fields (ascending). The class
    searched is the `type` if the pattern has none. (The backends and the SDK all take a search through this.)"""
    from pangloss_models.search_where import Where

    if pattern is None:
        match = Match()
    elif isinstance(pattern, Match):
        match = pattern
    elif isinstance(pattern, Where):
        model = type(pattern)._model
        match = Match(type=model.__name__ if model else None, where=pattern)
    else:
        raise TypeError(
            f"A search is of a Match or a Where (such as {cls.__name__}.Where(...)), not {type(pattern).__name__}"
        )
    if order_by is not None:
        if match.order_by:
            raise ValueError("order_by is given both in the Match and to search")
        match = match.model_copy(
            update={
                "order_by": [
                    OrderBy(field=o) if isinstance(o, str) else o for o in order_by
                ]
            }
        )
    if not match.type:
        match = match.model_copy(update={"type": cls.__name__})
    return match


ListOrder = Literal["label", "newest", "recent", "oldest"]
"""An order a plain list can be asked for: by the labels, case and accents ignored (`"label"`); the newest made first, by
id (`"newest"`); by when each item was last written, made or changed, the latest first (`"recent"`) or last
(`"oldest"`). A list asked for in none is in its class's own (`default_list_order`)"""


def default_list_order(model: type) -> ListOrder:
    """The order of a plain list of the class when none is asked for: an entity's by the labels, a document's the newest
    made first. (Decided 2026-12-08: people look an entity up by its name; a document's list is of what was done
    lately. To change it, change this, and `defaultOrderOf` in interface-core's `schema/listOrder.ts`)"""
    return "label" if getattr(model, "__metatype__", None) == "Entity" else "newest"


class SearchRequest(Match):
    """The body of `POST /api/search`: a pattern and the page wanted"""

    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=25, ge=1, le=MAX_SEARCH_PAGE_SIZE)
    # (only what something refers to; how many things refer to each item of the page)
    used_only: bool = False
    use_counts: bool = False
    # (as a list takes them: only what is in that status of review; only what that user made or has changed)
    review_status: str | None = None
    by: str | None = None


class FieldTypesRequest(BaseModel):
    """The body of `POST /api/search/types`: the types that the relation `field` of the nodes of `type` points at,
    of those nodes that fit `where`. `parts`: the nodes are any of the type, parts of documents too (what a relation
    of the search points at); otherwise those a search of the type finds (head documents, or entities)"""

    model_config = ConfigDict(extra="forbid")

    type: str
    field: str
    # (as it is given: `field_types` reads it, as `Model.search` does)
    where: dict[str, Any] = Field(default_factory=dict)
    parts: bool = False


Kind = Literal[
    "self",
    "extension",
    "text",
    "number",
    "decimal",
    "temporal",
    "simple",
    "list",
    "relation",
    "spaces",
    "somewhere",
    "incoming",
]

# The labels of the nodes that stand between a node and what a relation is to: a field typed
# `list[Person | Negative[Person]]` points at a `Negative`, which points at the person
WRAPPER_LABELS = (
    "SemanticSpace",
    "Conjunction",
    "ReifiedRelation",
    "ReifiedRelationDocument",
)


@dataclass(frozen=True)
class CheckedCondition:
    """One operator of one field, checked. `kind` is how a backend compares the field: `text`, `number`
    (a `Decimal` too: it is `decimal`), `temporal`, `simple` (a `bool` or an enum), `list` or `relation`.
    `value` is a Python value (a list for `in`, `between`, `contains_any` and so on)."""

    field: str
    kind: Kind
    operator: str
    value: Any
    # (for a relation: it can pass through wrappers, and the names of those that it must pass through)
    wrapped: bool = False
    through: tuple[str, ...] = ()
    # (those of `through` of which something is asked; and what is asked of the edge that reaches what the relation is to)
    steps: "tuple[CheckedStep, ...]" = ()
    edge: "CheckedEdge | None" = None
    # (the places of the way that `via` asks for, in the order given)
    via: "tuple[CheckedVia, ...]" = ()


@dataclass(frozen=True)
class CheckedVia:
    """An item of `via`, checked: `kind` says whether it is met by an edge of the way (`edge`: its properties are the
    fields of the edge model `model`) or by a wrapper of the way (`wrapper`: a node of the class `model` or of one
    below it, by its label). `items` are the conditions of those fields, as a `CheckedEdge`'s or a `CheckedStep`'s are
    (empty only for a wrapper)"""

    kind: Literal["edge", "wrapper"]
    model: type
    items: "list[Expr]"


@dataclass(frozen=True)
class CheckedEdge:
    """What an edge has to be: the conditions of the fields of the edge model `model`, as the properties of the edge"""

    model: type
    items: "list[Expr]"


@dataclass(frozen=True)
class CheckedStep:
    """A wrapper on the way of a relation: a node of the class `model` (by its label) fitting `items` (conditions of its
    own values), whose edge onwards, towards what the relation is to, fits `edge`"""

    model: type
    items: "list[Expr]"
    edge: CheckedEdge | None = None


@dataclass(frozen=True)
class CheckedPattern:
    """What a relation has to point at: a node of this class (or a subclass) fitting all of `items`. `cited`: or a
    citation (or a cited basis) whose document is such a node, which the reader may see (a `Cites` field, `$any`);
    `direct`: whether the relation can also point at such a node itself (not a `Cites` field)"""

    model: type
    items: list[Expr]
    cited: bool = False
    direct: bool = True


@dataclass(frozen=True)
class CheckedIncoming:
    """A node of the pattern's class that points at an entity with one of the fields (of its class); `cited`: that
    cites a document with one of them (a `Cites` field: the citation, or a cited basis, names this node)"""

    pattern: CheckedPattern
    fields: tuple[str, ...]
    cited: bool = False


@dataclass(frozen=True)
class AnyOf:
    """At least one of the branches holds (each branch is a list of expressions that all have to)"""

    branches: list[list[Expr]]


@dataclass(frozen=True)
class Not:
    """The expressions do not all hold"""

    items: list[Expr]


type Expr = CheckedCondition | AnyOf | Not

COMPARING = {"gt", "gte", "lt", "lte", "between"}
OPERATORS: dict[str, set[str]] = {
    "text": {"eq", "ne", "in", "exists", "contains", "starts_with"},
    "number": {"eq", "ne", "in", "exists"} | COMPARING,
    "decimal": {"eq", "ne", "in", "exists"} | COMPARING,
    "temporal": {"eq", "ne", "in", "exists"} | COMPARING,
    "simple": {"eq", "ne", "in", "exists"},
    "list": {"contains", "contains_any", "contains_all", "exists"},
    "relation": {"is", "is_any", "exists"},
    "spaces": set(),
    "somewhere": set(),
    "incoming": set(),
    "self": set(),
    "extension": set(),
}


# What a head document has that is not one of its fields, and can be searched: whether it is published (a
# document with no property is), and the status of its review (`pangloss-review`)
HEAD_PROPERTIES: dict[str, tuple[Kind, Any]] = {
    "published": ("simple", bool),
    "review_status": ("text", str),
}


def resolve_search_type(name: str, parts: bool = False) -> type[Document | Entity]:
    """The document or entity class a search is for. `parts`: one that is only ever part of another document will do"""
    from pangloss_models.model_registry import ModelRegistry
    from pangloss_models.utils import model_is_trait

    model = ModelRegistry.all_models().get(name)
    if model is None:
        raise PanglossUnknownTypeError(f"There is no model called '{name}'")
    if (
        model_is_trait(model)
        or not isinstance(model, type)
        or not issubclass(model, (Document, Entity))
    ):
        raise PanglossUnknownTypeError(
            f"'{name}' is not a document or an entity type, so it cannot be searched"
        )
    if not parts and issubclass(model, Document) and not can_be_a_head(model):
        raise PanglossSearchError(never_a_head_message(model))
    return model


def can_be_a_head(model: type[Document]) -> bool:
    """Whether a document of the class, or of one below it, can be one of its own (`create_directly`): what a search
    finds is head documents, so a class that is only ever inside another is found through the one that holds it"""
    from pangloss_models.utils import generic_get_subclasses

    return any(
        not cls._meta.abstract and cls._meta.create_directly
        for cls in (model, *generic_get_subclasses(model, include_abstract=True))
    )


def holders_of(model: type[Document]) -> list[str]:
    """The fields of the models that can hold a document of the class, as `Model.field`, in order"""
    from pangloss_models.field_definitions import RelationToDocument, RelationToEntity
    from pangloss_models.model_registry import ModelRegistry

    def leaves(options) -> Any:
        for option in options:
            if isinstance(option, (RelationToDocument, RelationToEntity)):
                yield option.annotated_type
            else:
                for parameter in getattr(option, "parameter_type_options", {}).values():
                    yield from leaves(parameter.type_options)

    holders = []
    for holder in ModelRegistry.all_models().values():
        # (a document that holds it, not a wrapper such as `Hearsay[Statement]`, which is itself in one)
        if getattr(holder, "__metatype__", None) not in (
            "Document",
            "ReifiedRelationDocument",
        ):
            continue
        fields = getattr(getattr(holder, "_meta", None), "fields", None)
        for field_name, definition in fields.relation_fields.items() if fields else ():
            # (the options name concrete classes: the field holds the class, or one above or below it)
            if any(
                isinstance(leaf, type)
                and (issubclass(model, leaf) or issubclass(leaf, model))
                for leaf in leaves(definition.type_options)
            ):
                holders.append(f"{holder.__name__}.{field_name}")
    return sorted(set(holders))


def never_a_head_message(model: type[Document]) -> str:
    name = model.__name__
    holders = holders_of(model)
    if not holders:
        return (
            f"A {name} is never a document of its own (create_directly is False), and nothing holds one: a search "
            "for it finds nothing"
        )
    from pangloss_models.model_registry import ModelRegistry

    # (the example starts from a holder that is a document of its own, if one is: `Report.reported` holds a
    # statement, but a report is inside a factoid too)
    models = ModelRegistry.all_models()
    first = next(
        (
            holder.split(".")[0]
            for holder in holders
            if (
                isinstance(held_by := models[holder.split(".")[0]], type)
                and issubclass(held_by, Document)
                and can_be_a_head(held_by)
            )
        ),
        holders[0].split(".")[0],
    )
    shown = ", ".join(holders[:6]) + (", …" if len(holders) > 6 else "")
    return (
        f"A {name} is never a document of its own (create_directly is False), so a search for it finds nothing: "
        f"it is inside {shown}. Search the document that holds it, with $somewhere: "
        f'{{"type": "{first}", "where": {{"$somewhere": [{{"type": "{name}", ...}}]}}}}'
    )


def without_none(annotation: Any) -> Any:
    """`X | None` is `X`"""
    if typing.get_origin(annotation) in (typing.Union, pytypes.UnionType):
        rest = [a for a in typing.get_args(annotation) if a is not type(None)]
        if len(rest) == 1:
            return rest[0]
    return annotation


def resolve_pattern_type(name: str, roots: list[type]) -> type:
    """The class a pattern is for: a document or entity, or (for an embedded field) an embedded class"""
    if roots and all(issubclass(root, Embedded) for root in roots):
        from pangloss_models.model_registry import ModelRegistry

        model = ModelRegistry.all_models().get(name)
        if not (isinstance(model, type) and issubclass(model, Embedded)):
            raise PanglossUnknownTypeError(
                f"There is no embedded model called '{name}'"
            )
        return model
    # (a pattern inside another finds a part of a document: what is only ever inside one will do)
    return resolve_search_type(name, parts=True)


def kind_of(base: Any) -> Kind | None:
    """How a field of a literal type is compared (`pangloss_models.literals` says, for each type)"""
    return literals.search_kind_of(base)


def checked_value(base: Any, kind: str, value: Any, where: str) -> Any:
    """The value as it is compared with what is stored: the Python value of the type of the field, as it is
    written to the database (a `UUID` as its text; a `Decimal` as a float, which is how it is compared)"""
    strict = base in (str, bool, int, float)
    try:
        converted = TypeAdapter(base).validate_python(value, strict=strict)
    except ValidationError:
        raise PanglossSearchError(
            f"{where}: {value!r} is not a valid {getattr(base, '__name__', base)}"
        ) from None
    if kind == "decimal":
        return float(converted)
    if isinstance(converted, enum.Enum):
        return converted.value
    return literals.to_storage(converted)


def zones_not_mixed(values: list, where: str) -> list:
    """The checked values of a list (`in`, `between`, `contains_any`, `contains_all`), refused if some are datetimes
    with an offset and some without (`literals.mixes_zones`): the two are never equal, nor ordered against each other"""
    if literals.mixes_zones(values):
        raise PanglossSearchError(literals.mixed_zones_message(where))
    return values


def many(values: list, label: str, where: str) -> list:
    if not values:
        raise PanglossSearchError(f"{where}: '{label}' needs at least one value")
    if len(values) > MAX_VALUES:
        raise PanglossSearchError(
            f"{where}: '{label}' has more than {MAX_VALUES} values"
        )
    return values


@dataclass(frozen=True)
class CheckedOrder:
    path: tuple[str, ...]
    """The embedded fields to go through, from the node (the names of the edges)"""
    field: str
    kind: Kind
    descending: bool


ORDERABLE: set[str] = {"text", "number", "decimal", "temporal"}


# How deep into embedded objects `orderable_fields` looks (`check_order` takes any depth)
ORDER_DEPTH = 3


def orderable_fields(model: Any, depth: int = ORDER_DEPTH) -> list[str]:
    """What a search of the class can be ordered by, as `check_order` takes it: `label`, the fields of one text,
    number or date, and those of the embedded objects in it, written with dots (`when.sort_day`)"""
    from pangloss_models.model_bases.document import Document as _Document
    from pangloss_models.model_bases.entity import Entity as _Entity

    names = ["label"] if issubclass(model, (_Document, _Entity)) else []
    for name, definition in model._meta.fields.items():
        if isinstance(definition, LiteralFieldDefinition):
            if kind_of(without_none(definition.annotated_type)) in ORDERABLE:
                names.append(name)
        elif isinstance(definition, EmbeddedFieldDefinition) and depth > 1:
            declared = definition.annotated_type
            if isinstance(declared, type) and issubclass(declared, Embedded):
                names += [
                    f"{name}.{inner}" for inner in orderable_fields(declared, depth - 1)
                ]
    return list(dict.fromkeys(names))


def check_order(model: type, order_by: list[OrderBy]) -> list[CheckedOrder]:
    """Whether each field to order by is a field with one value to compare: a text, a number or a date of the
    class, or of an embedded object in it (the class the field is typed with must have it)"""
    checked: list[CheckedOrder] = []
    for order in order_by:
        *through, leaf = order.field.split(".")
        current = model
        for step in through:
            definition = current._meta.fields.get(step)  # type: ignore
            declared = getattr(definition, "annotated_type", None)
            if not isinstance(definition, EmbeddedFieldDefinition) or not (
                isinstance(declared, type) and issubclass(declared, Embedded)
            ):
                raise PanglossSearchError(
                    f"order_by {order.field}: '{step}' is not an embedded object of {current.__name__}"
                )
            current = declared
        if leaf == "label" and not through:
            kind: Kind = "text"
        else:
            definition = current._meta.fields.get(leaf)  # type: ignore
            if not isinstance(definition, LiteralFieldDefinition):
                raise PanglossSearchError(
                    f"order_by {order.field}: {current.__name__} has no field '{leaf}' with a single value"
                )
            found = kind_of(without_none(definition.annotated_type))
            if found not in ORDERABLE:
                raise PanglossSearchError(
                    f"order_by {order.field}: a field of this type cannot be ordered by"
                )
            kind = found
        checked.append(
            CheckedOrder(tuple(through), leaf, kind, order.direction == "desc")
        )
    return checked


def check_match(model: type[Document | Entity], match: Match) -> list[Expr]:
    """The conditions of a pattern (all of which have to hold), checked against the model searched. Raises
    `PanglossSearchError` for anything that is wrong or not supported (yet), naming the field and the operator."""
    if match.type not in (None, model.__name__):
        raise PanglossSearchError(
            f"The pattern is for '{match.type}', but the search is of '{model.__name__}'"
        )
    checked = check_where(model, match.where, [0, 0], "", True)
    excluded = check_excluded(match)
    if excluded:
        for condition in conditions_of(checked):
            both = sorted(set(condition.through) & set(excluded))
            if both:
                raise PanglossSearchError(
                    f"{condition.field}.through: '{both[0]}' is a wrapper the search leaves out (exclude_wrappers): "
                    "nothing is found through it"
                )
            for index, item in enumerate(condition.via):
                if item.kind == "wrapper" and item.model.__name__ in excluded:
                    raise PanglossSearchError(
                        f"{condition.field}.via.{index}: '{item.model.__name__}' is a wrapper the search leaves out "
                        "(exclude_wrappers): nothing is found through it"
                    )
    return checked


def wrapper_labels(model: type) -> list[str]:
    """The labels by which a wrapper of the class `model`, or of a class below it, is known: a node has the label of
    its own class, not of the wrapper its class is a kind of, so these are the names of the class and of each class
    below it (not of a use of a generic, `Proxy[Person]`, which is a node of the generic)"""
    from pangloss_models.model_registry import ModelRegistry

    below = sorted(
        name
        for name, other in ModelRegistry.all_models().items()
        if isinstance(other, type)
        and other is not model
        and issubclass(other, model)
        and not getattr(other, "__pydantic_generic_metadata__", {}).get("origin")
    )
    return [model.__name__, *below]


def edge_model_names(model: type) -> list[str]:
    """The names an edge of the edge model `model`, or of one below it, has as its edge model (an edge records the
    name of its own class: `pg_edge_model`)"""
    return wrapper_labels(model)


def check_excluded(match: Match) -> tuple[str, ...]:
    """The wrappers a search does not pass through (`Match.exclude_wrappers`): each the name of a semantic space, a
    conjunction or a reified relation, and with each the classes below it (a node has the label of its own class,
    not of the wrapper its class is a kind of)"""
    if not match.exclude_wrappers:
        return ()
    from pangloss_models.model_registry import ModelRegistry

    models = ModelRegistry.all_models()
    names: list[str] = []
    for name in match.exclude_wrappers:
        model = models.get(name)
        if getattr(model, "__metatype__", None) not in WRAPPER_LABELS or not isinstance(
            model, type
        ):
            raise PanglossSearchError(
                f"exclude_wrappers: '{name}' is not a semantic space, conjunction or reified relation"
            )
        names.append(name)
        names += sorted(
            other_name
            for other_name, other in models.items()
            if isinstance(other, type)
            and other is not model
            and issubclass(other, model)
            # (a use of a generic, `Proxy[Person]`, is a node of the generic: it has no label of its own)
            and not getattr(other, "__pydantic_generic_metadata__", {}).get("origin")
        )
    return tuple(dict.fromkeys(names))


def conditions_of(checked: Any) -> "Generator[CheckedCondition]":
    """Every condition of what a search was checked to, at any depth: those of the patterns of relations, of
    `$incoming`, of the steps of `through` and the items of `via` (a wrapper's own relation, `InRole.role`, among
    them), and inside `$any_of` and `$not`"""
    if isinstance(checked, (list, tuple)):
        for each in checked:
            yield from conditions_of(each)
    elif isinstance(checked, CheckedCondition):
        yield checked
        yield from conditions_of(checked.value)
        for step in checked.steps:
            yield from conditions_of(step.items)
        for item in checked.via:
            yield from conditions_of(item.items)
    elif isinstance(checked, CheckedPattern):
        yield from conditions_of(checked.items)
    elif isinstance(checked, CheckedIncoming):
        yield from conditions_of(checked.pattern)
    elif isinstance(checked, AnyOf):
        yield from conditions_of(checked.branches)
    elif isinstance(checked, Not):
        yield from conditions_of(checked.items)


def check_where(
    model: type,
    where: dict[str, Any],
    budget: list[int],
    path: str,
    top: bool = False,
) -> list[Expr]:
    """`budget` counts, in the whole search, the patterns for what relations point at and the expressions.
    `top` is the node the search is of (a head document or an entity), not one found by a relation"""
    if len(where) > MAX_CONDITIONS:
        raise PanglossSearchError(f"More than {MAX_CONDITIONS} fields in one pattern")
    fields = model._meta.fields  # type: ignore
    checked: list[Expr] = []
    for name, condition in where.items():
        budget[1] += 1
        if budget[1] > MAX_EXPRESSIONS:
            raise PanglossSearchError(
                f"More than {MAX_EXPRESSIONS} conditions in one search"
            )
        if name == SearchKey.ALL:
            for each in condition:
                checked.extend(check_where(model, each, budget, path, top))
            continue
        if name == SearchKey.ANY_OF:
            with no_variables(f"{path}{SearchKey.ANY_OF}"):
                checked.append(
                    AnyOf(
                        [
                            check_where(model, each, budget, path, top)
                            for each in condition
                        ]
                    )
                )
            continue
        if name == SearchKey.NOT:
            with no_variables(f"{path}{SearchKey.NOT}"):
                checked.append(Not(check_where(model, condition, budget, path, top)))
            continue
        if name == RuleKey.IS:
            checked.append(check_is(model, condition, path))
            continue
        if name in extensions:
            checked.append(
                check_extension(model, extensions[name], condition, top, path)
            )
            continue
        if name == SearchKey.SPACES:
            checked.append(check_spaces(model, condition, top, path))
            continue
        if name == SearchKey.INCOMING:
            for each in condition:
                checked.append(check_incoming(model, each, budget, path))
            continue
        if name == SearchKey.SOMEWHERE:
            for each in condition:
                checked.append(check_somewhere(model, each, budget, path, top))
            continue
        if name in (SearchKey.ANY, SearchKey.MENTIONS):
            checked.extend(check_anywhere(model, name, condition, budget, path, top))
            continue
        field = f"{path}{name}"
        given = condition.operators()
        if (
            not given
            and not condition.is_pattern
            and not condition.of_relations
            and condition.var is None
        ):
            raise PanglossSearchError(f"{field}: no condition is given")
        if (
            name == "label"
        ):  # (every document and entity has one; it is not one of the fields)
            kind, base = "text", str
        elif (
            top
            and name in HEAD_PROPERTIES
            and name not in fields
            and issubclass(model, Document)
        ):
            # (of a head document: whether it is published, and its review status; see implementation_docs/review.md)
            kind, base = HEAD_PROPERTIES[name]
        else:
            kind, base = kind_and_base(model, name, fields.get(name), field)
        if kind == "relation":
            checked.extend(
                check_relation(name, field, cast(Reach, base), condition, budget)
            )
            continue
        if condition.is_pattern or condition.of_relations:
            raise PanglossSearchError(
                f"{field}: 'type', 'where', 'through', 'edge' and 'via' are for relations only"
            )
        if condition.var is not None:
            checked.append(check_value_variable(name, field, kind, base, condition))
        for operator in given:
            checked.append(check_operator(name, field, kind, base, condition, operator))
    return checked


# (inside `$any_of` or `$not` of a rule: where it is, for the error)
variables_refused: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "variables_refused", default=None
)


@contextlib.contextmanager
def no_variables(where: str) -> Generator[None]:
    """Inside `$any_of` and `$not` there are no variables: a variable bound in one branch of an "or" only is not bound,
    and one in a "not" binds nothing (a rule with them would be two rules, or one with negation)"""
    token = variables_refused.set(variables_refused.get() or where)
    try:
        yield
    finally:
        variables_refused.reset(token)


def variable_named(field: str, name: str) -> Var:
    """The variable of the rule called `name`"""
    variables = rule_variables.get()
    if variables is None:
        raise PanglossSearchError(
            f"{field}: a variable ({name!r}) is only in a rule, not in a search"
        )
    refused = variables_refused.get()
    if refused is not None:
        raise PanglossSearchError(
            f"{field}: a variable ({name!r}) cannot be inside '{refused}' (it would be bound in one branch only)"
        )
    variable = variables.get(name)
    if variable is None:
        raise PanglossSearchError(
            f"{field}: {name!r} is not a variable of this rule"
            + (f" (it has {', '.join(sorted(variables))})" if variables else "")
        )
    return variable


def class_name(model: Any) -> str:
    return getattr(model, "__name__", str(model))


def check_variable_class(field: str, variable: Var, options: list[type]) -> None:
    """Whether the variable can stand for what the field holds: its class is one of them, or a subclass or a parent of
    one (a `Var[Person]` where the field is an `Agent`; a `Var[Agent]` where it is a `Person`, which binds only the
    people). A class that can never be what the field holds is an error"""
    model = variable.model
    if not isinstance(model, type) or not any(
        issubclass(model, o) or issubclass(o, model) for o in options
    ):
        allowed = ", ".join(sorted(o.__name__ for o in options))
        raise PanglossSearchError(
            f"{field}: a Var[{class_name(model)}] ({variable.name!r}) cannot be what this field holds ({allowed})"
        )


def check_value_variable(
    name: str, field: str, kind: Kind, base: Any, condition: Condition
) -> CheckedCondition:
    """A variable of a field of one value: it is the value (bound here, or compared, if it is bound already)"""
    assert condition.var is not None
    variable = variable_named(field, condition.var)
    model = variable.model
    numbers = (int, float)
    fits = model is base or (
        isinstance(model, type)
        and isinstance(base, type)
        and (issubclass(model, base) or (model in numbers and base in numbers))
    )
    if not fits:
        raise PanglossSearchError(
            f"{field}: a Var[{class_name(model)}] ({variable.name!r}) cannot be a value of this field "
            f"({class_name(base)})"
        )
    # (of a list field: the variable is one of its items)
    return CheckedCondition(name, kind, "var", variable)


def check_extension(
    model: type, extension: Extension, value: Any, top: bool, path: str
) -> CheckedCondition:
    field = f"{path}{extension.key}"
    kind = (
        "entity"
        if issubclass(model, Entity)
        else "document"
        if issubclass(model, Document)
        else "embedded"
    )
    if kind not in extension.kinds:
        raise PanglossSearchError(
            f"{field}: only for {' and '.join(extension.kinds)} patterns, not one of {model.__name__}"
        )
    return CheckedCondition(
        extension.key, "extension", "match", extension.check(model, value, top, path)
    )


def check_is(model: type, condition: Condition, path: str) -> CheckedCondition:
    """`$is`: the node is the variable's (two patterns of the same node, or the node used in a constraint)"""
    field = f"{path}{RuleKey.IS}"
    if condition.var is None or condition.model_fields_set - {"var"}:
        raise PanglossSearchError(f"{field}: needs a variable, and nothing else")
    variable = variable_named(field, condition.var)
    check_variable_class(field, variable, [model])
    return CheckedCondition(RuleKey.IS, "self", "var", variable)


def check_operator(
    name: str, field: str, kind: Kind, base: Any, condition: Condition, operator: str
) -> CheckedCondition:
    where = f"{field}.{operator}"
    if operator not in OPERATORS[kind]:
        raise PanglossSearchError(
            f"{where}: not an operator for this field ({kind}); it takes "
            f"{', '.join(sorted(OPERATORS[kind]))}"
        )
    value = getattr(
        condition,
        "in_" if operator == "in" else "is_" if operator == "is" else operator,
    )
    return CheckedCondition(
        name, kind, operator, check_operand(kind, base, operator, value, where)
    )


@dataclass(frozen=True)
class Reach:
    """What a relation field can point at: the classes (of documents and entities) at the end of it, and
    whether it can go through wrappers (semantic spaces, conjunctions, reified relations) on the way"""

    options: list[type]
    wrapped: bool
    edges: tuple[type, ...] = ()
    """The edge models an edge of the relation can have: its own (`ViaEdge[Person, Certainty]`), and those of the
    relations of the wrappers on the way"""
    wrappers: tuple[type, ...] = ()
    """The classes of the wrappers its type names on the way (`EdgeA[EdgeB[Person]]`: `EdgeA`, `EdgeB`)"""
    cited: tuple[type, ...] = ()
    """The classes of document a citation it holds may name (`Cites[Statement]`: `Statement`), through wrappers: a
    pattern of one of them is of the document cited"""


def check_relation(
    name: str,
    field: str,
    reach: Reach | None,
    condition: Condition,
    budget: list[int],
) -> list[CheckedCondition]:
    """The conditions on a relation: by id, by a pattern for what it points at, whether it has any, and
    which wrappers it must pass through. `reach` is `None` for any relation of a node (`$any`)."""
    wrapped = True if reach is None else reach.wrapped
    through, steps = check_through(field, condition.through, wrapped, budget)
    edge = (
        None
        if condition.edge is None
        else check_edge(
            f"{field}.edge",
            condition.edge,
            None if reach is None else reach.edges,
            budget,
            "this relation",
        )
    )
    via = check_via(field, condition.via, reach, budget)
    checked: list[CheckedCondition] = []
    if condition.var is not None:
        if reach is None:
            raise PanglossSearchError(
                f"{field}: a variable is given to a relation field, not to '$any' or '$mentions'"
            )
        if condition.is_pattern:
            raise PanglossSearchError(
                f"{field}: a variable, or a pattern for what the relation points at, not both (give the pattern "
                "an `is_` of the variable)"
            )
        variable = variable_named(field, condition.var)
        check_variable_class(field, variable, reach.options)
        checked.append(
            CheckedCondition(
                name, "relation", "var", variable, wrapped, through, steps, edge, via
            )
        )
    if condition.is_pattern:
        options = None if reach is None else reach.options
        if reach is not None and reach.cited and condition.type is not None:
            # (a pattern of a class a citation may name is of the document cited: with no `type`, it is of what the
            # relation holds, the citation node, as it was)
            options = [*reach.options, *reach.cited]
        pattern = through_citations(
            check_pattern(field, options, condition, budget), reach
        )
        checked.append(
            CheckedCondition(
                name, "relation", "match", pattern, wrapped, through, steps, edge, via
            )
        )
    for operator in condition.operators():
        where = f"{field}.{operator}"
        if operator not in OPERATORS["relation"]:
            raise PanglossSearchError(
                f"{where}: not an operator for this field (relation); it takes "
                f"{', '.join(sorted(OPERATORS['relation']))}, and 'type', 'where', 'through', 'edge' and 'via'"
            )
        value = getattr(condition, "is_" if operator == "is" else operator)
        checked.append(
            CheckedCondition(
                name,
                "relation",
                operator,
                check_operand("relation", None, operator, value, where),
                wrapped,
                through,
                steps,
                edge,
                via,
            )
        )
    if not checked:
        if not through and edge is None and not via:
            raise PanglossSearchError(f"{field}: no condition is given")
        # (`through`, `edge` or `via` alone: there is a relation, and it passes through these, by such an edge, by
        # such a way)
        checked.append(
            CheckedCondition(
                name, "relation", "exists", True, wrapped, through, steps, edge, via
            )
        )
    return checked


def through_citations(pattern: CheckedPattern, reach: Reach | None) -> CheckedPattern:
    """The pattern as a relation finds it: of the node it points at, and (`cited`) of the document a citation it
    points at names, where the relation can hold such a citation (a `Cites` field of a class of the pattern, or any
    relation, `$any`, where the models have citations and the pattern is of a document)"""
    from pangloss_models.citations import BASIS, CITATION_TYPES, naming_nodes

    model = pattern.model
    if model.__name__ in (*CITATION_TYPES, BASIS) or not issubclass(model, Document):
        return pattern
    if reach is None:
        cited = bool(naming_nodes())
        direct = True
    else:
        cited = related_to_any(model, reach.cited)
        direct = related_to_any(model, reach.options)
    if not cited:
        return pattern
    return CheckedPattern(model, pattern.items, cited=True, direct=direct)


def related_to_any(model: type, classes: Any) -> bool:
    """Whether the class is one of them, or above or below one"""
    return any(issubclass(model, c) or issubclass(c, model) for c in classes)


LITERAL_KINDS = ("text", "number", "decimal", "temporal", "simple", "list")


def check_values_only(
    model: type, where: dict[str, Any], budget: list[int], path: str, what: str
) -> list[Expr]:
    """The conditions of a wrapper's or an edge model's own values: its fields of one value or a list of them, and
    `$all`, `$any_of` and `$not` of those; and, of a wrapper, its own relations (`InRole.role`) by `is`, `is_any` and
    `exists`. Nothing else is of an edge, and a wrapper on the way is not tested by what it holds (the relation it is
    on the way of says that)"""

    def only_fields(given: dict[str, Any]) -> None:
        for key, value in given.items():
            if key in (SearchKey.ALL, SearchKey.ANY_OF):
                for each in value:
                    only_fields(each)
            elif key == SearchKey.NOT:
                only_fields(value)
            elif key.startswith("$"):
                raise PanglossSearchError(f"{path}{key}: not for {what}")

    only_fields(where)
    try:
        fields = cast(Any, model)._meta.fields
    except Exception:
        fields = {}

    def named(given: dict[str, Any]) -> Any:
        for key, value in given.items():
            if key in (SearchKey.ALL, SearchKey.ANY_OF):
                for each in value:
                    yield from named(each)
            elif key == SearchKey.NOT:
                yield from named(value)
            else:
                yield key

    for name in named(where):
        # (`label` is a text of every document and entity whether declared or not: not of these)
        if name not in fields:
            raise PanglossSearchError(
                f"{path}{name}: {model.__name__} has no field '{name}'"
                + (f" (it has {', '.join(sorted(fields))})" if fields else "")
            )
    checked = check_where(model, where, budget, path, False)

    held = held_field_names(model)

    def own(exprs: list[Expr]) -> None:
        for e in exprs:
            if isinstance(e, AnyOf):
                for branch in e.branches:
                    own(branch)
            elif isinstance(e, Not):
                own(e.items)
            elif e.kind in LITERAL_KINDS:
                continue
            elif e.kind != "relation" or e.field in held:
                raise PanglossSearchError(
                    f"{path}{e.field}: only the values of {what} can be tested here, not what it points at"
                )
            elif (
                e.operator not in ("is", "is_any", "exists")
                or e.through
                or e.steps
                or e.edge is not None
                or e.via
            ):
                # (a relation of the wrapper's own, `InRole.role`: which it is, not what that is like)
                raise PanglossSearchError(
                    f"{path}{e.field}: a relation of {what} is tested here by 'is', 'is_any' and 'exists' only"
                )

    own(checked)
    return checked


def held_field_names(model: type) -> set[str]:
    """The fields of a wrapper that hold what it is made for (`target`, `contents`, the slots of a conjunction): those
    whose type is a type variable in the class or in one above it (a class below may have given the variable)"""
    from pangloss_models.field_definitions import RelationToTypeVar

    names: set[str] = set()
    for cls in model.__mro__:
        fields = getattr(getattr(cls, "_meta", None), "fields", None)
        for name, definition in (
            fields.relation_fields.items() if fields is not None else ()
        ):
            if any(isinstance(o, RelationToTypeVar) for o in definition.type_options):
                names.add(name)
    return names


def edge_models_of(options: Any, seen: set[type] | None = None) -> list[type]:
    """The edge models that an edge of a relation with these options can have: those of the options, and those of the
    relations of the wrappers among them, and of the wrappers inside those"""
    found: list[type] = []
    seen = set() if seen is None else seen
    for option in options:
        if option.edge_model is not None:
            found.append(option.edge_model)
        base = getattr(option, "base_type", None)
        if base is not None and base not in seen:
            seen.add(base)
            found += edge_models_of_wrapper(base, uses=False)
        for parameter in getattr(option, "parameter_type_options", {}).values():
            found += edge_models_of(parameter.type_options, seen)
    return list(dict.fromkeys(found))


def wrappers_of(options: Any) -> list[type]:
    """The classes of the wrappers on the way of a relation with these options: the wrappers among them, and those
    inside them, as the type nests (not those of a wrapper's own relations, which are not on the way)"""
    found: list[type] = []
    for option in options:
        base = getattr(option, "base_type", None)
        if base is not None:
            found.append(base)
        for parameter in getattr(option, "parameter_type_options", {}).values():
            found += wrappers_of(parameter.type_options)
    return list(dict.fromkeys(found))


def edge_models_of_wrapper(model: type, uses: bool = True) -> list[type]:
    """The edge models of the relations of a wrapper class, and of the classes below it. `uses`: and of the uses of the
    generic with its type variables given, anywhere (`EdgeA[ViaEdge[Person, Certainty]]`: the edge of an `EdgeA`
    onwards may be a `Certainty`). Not for the way of one relation, whose own uses `edge_models_of` walks through the
    options of their parameters: what a type variable stands for in another field is not on its way"""
    from pangloss_models.model_registry import ModelRegistry

    found: list[type] = []
    for cls in ModelRegistry.all_models().values():
        if not (isinstance(cls, type) and issubclass(cls, model)):
            continue
        if not uses and getattr(cls, "__pydantic_generic_metadata__", {}).get("origin"):
            continue
        fields = getattr(getattr(cls, "_meta", None), "fields", None)
        for definition in fields.relation_fields.values() if fields else ():
            for option in definition.type_options:
                if option.edge_model is not None:
                    found.append(option.edge_model)
    return list(dict.fromkeys(found))


def check_edge(
    field: str,
    condition: EdgeCondition,
    allowed: Any,
    budget: list[int],
    of: str,
) -> CheckedEdge:
    """What an edge has to be. `allowed`: the edge models the edge can have (`None`: any)"""
    from pangloss_models.model_registry import ModelRegistry

    model = ModelRegistry.all_models().get(condition.type)
    if getattr(model, "__metatype__", None) != "EdgeModel" or not isinstance(
        model, type
    ):
        raise PanglossSearchError(f"{field}: '{condition.type}' is not an edge model")
    if allowed is not None and not any(
        issubclass(model, a) or issubclass(a, model) for a in allowed
    ):
        names = ", ".join(sorted(a.__name__ for a in allowed))
        raise PanglossSearchError(
            f"{field}: an edge of {of} is never a {condition.type}"
            + (f" (it can be {names})" if names else " (it has no edge model)")
        )
    budget[0] += 1
    if budget[0] > MAX_PATTERNS:
        raise PanglossSearchError(
            f"More than {MAX_PATTERNS} patterns for what a relation points at"
        )
    return CheckedEdge(
        model,
        check_values_only(
            model, condition.where, budget, f"{field}.", f"an edge ({condition.type})"
        ),
    )


def check_through(
    field: str,
    given: "list[str | ThroughStep] | list[str] | None",
    wrapped: bool,
    budget: list[int] | None = None,
) -> tuple[tuple[str, ...], tuple[CheckedStep, ...]]:
    """The wrappers a relation must pass through: models that are semantic spaces, conjunctions or reified relations.
    Their names, and those of which something is asked (of their values, or of the edge that leaves them)"""
    if given is None:
        return (), ()
    from pangloss_models.model_registry import ModelRegistry

    names = [each if isinstance(each, str) else each.type for each in given]

    if not wrapped:
        raise PanglossSearchError(
            f"{field}.through: this relation does not pass through semantic spaces, conjunctions or reified relations"
        )
    if not names or len(names) > MAX_VALUES:
        raise PanglossSearchError(f"{field}.through: needs the names of wrappers")
    models = ModelRegistry.all_models()
    for name in names:
        model = models.get(name)
        if getattr(model, "__metatype__", None) not in WRAPPER_LABELS:
            raise PanglossSearchError(
                f"{field}.through: '{name}' is not a semantic space, conjunction or reified relation"
            )
    steps: list[CheckedStep] = []
    budget = [0, 0] if budget is None else budget
    for each in given:
        if isinstance(each, str) or (each.where is None and each.edge is None):
            continue
        model = cast(type, models[each.type])
        where = f"{field}.through.{each.type}"
        items = (
            check_values_only(
                model, each.where, budget, f"{where}.", f"a wrapper ({each.type})"
            )
            if each.where
            else []
        )
        edge = (
            check_edge(
                f"{where}.edge",
                each.edge,
                edge_models_of_wrapper(model),
                budget,
                f"a {each.type}",
            )
            if each.edge is not None
            else None
        )
        steps.append(CheckedStep(model, items, edge))
    return tuple(dict.fromkeys(names)), tuple(steps)


def check_via(
    field: str,
    given: list[ViaItem] | None,
    reach: Reach | None,
    budget: list[int],
) -> tuple[CheckedVia, ...]:
    """The places of the way of a relation that `via` asks for, in order: each an edge model one of its edges can have
    (`Reach.edges`, as `edge` is checked), with something asked of it, or a wrapper it can pass through (a class its
    type names on the way, or one above or below it), whose own values fit its `where`. Each item is a pattern of the
    search (`MAX_PATTERNS`). `reach` is `None` for any relation of a node (`$any`, `$mentions`): any edge model, any
    wrapper. (A wrapper the search leaves out is refused by `check_match`, which knows `exclude_wrappers`)"""
    if given is None:
        return ()
    if not given:
        raise PanglossSearchError(f"{field}.via: needs at least one item")
    if len(given) > MAX_VALUES:
        raise PanglossSearchError(f"{field}.via: more than {MAX_VALUES} items")
    from pangloss_models.model_registry import ModelRegistry

    models = ModelRegistry.all_models()
    checked: list[CheckedVia] = []
    for index, item in enumerate(given):
        here = f"{field}.via.{index}.{item.type}"
        model = models.get(item.type)
        metatype = getattr(model, "__metatype__", None)
        if not isinstance(model, type) or (
            metatype != "EdgeModel" and metatype not in WRAPPER_LABELS
        ):
            raise PanglossSearchError(
                f"{field}.via.{index}: '{item.type}' is not an edge model, semantic space, conjunction or "
                "reified relation"
            )
        if metatype == "EdgeModel":
            edge = check_edge(
                here,
                EdgeCondition.model_construct(type=item.type, where=item.where or {}),
                None if reach is None else reach.edges,
                budget,
                "this relation",
            )
            checked.append(CheckedVia("edge", model, edge.items))
            continue
        if reach is not None and not reach.wrapped:
            raise PanglossSearchError(
                f"{here}: this relation does not pass through semantic spaces, conjunctions or reified relations"
            )
        if reach is not None and not any(
            issubclass(model, w) or issubclass(w, model) for w in reach.wrappers
        ):
            names = ", ".join(sorted(w.__name__ for w in reach.wrappers))
            raise PanglossSearchError(
                f"{here}: this relation never passes through a {item.type} (it can pass through {names})"
            )
        budget[0] += 1
        if budget[0] > MAX_PATTERNS:
            raise PanglossSearchError(
                f"More than {MAX_PATTERNS} patterns for what a relation points at"
            )
        items = (
            check_values_only(
                model, item.where, budget, f"{here}.", f"a wrapper ({item.type})"
            )
            if item.where
            else []
        )
        checked.append(CheckedVia("wrapper", model, items))
    return tuple(checked)


def check_anywhere(
    model: type,
    name: str,
    condition: Condition,
    budget: list[int],
    path: str,
    top: bool,
) -> list[CheckedCondition]:
    """`$any`: any relation of this node. `$mentions`: any relation of any node of this document (a head document
    only). Both take what a relation does (`is`, `is_any`, a pattern, `through`). `$any` also takes `contains` and
    `starts_with`, which are of the label (there is no text index over the other fields yet)."""
    field = f"{path}{name}"
    if name == SearchKey.MENTIONS and not (top and issubclass(model, Document)):
        raise PanglossSearchError(
            f"{field}: only for a search of documents, and not inside a pattern for what a relation points at"
        )
    if name == SearchKey.MENTIONS and "exists" in condition.model_fields_set:
        raise PanglossSearchError(f"{field}.exists: not an operator here")
    text = [o for o in condition.operators() if o in ("contains", "starts_with")]
    if text and name == SearchKey.MENTIONS:
        raise PanglossSearchError(f"{field}.{text[0]}: not an operator here")
    if "exists" in condition.model_fields_set:
        raise PanglossSearchError(f"{field}.exists: not an operator here")
    checked = [
        check_operator("label", f"{path}label", "text", str, condition, operator)
        for operator in text
    ]
    rest = condition.model_copy()
    for operator in text:
        rest.model_fields_set.discard(operator)
    if rest.operators() or rest.is_pattern or rest.of_relations:
        checked.extend(check_relation(name, field, None, rest, budget))
    if not checked:
        raise PanglossSearchError(f"{field}: no condition is given")
    return checked


def check_incoming(
    model: type, item: Incoming, budget: list[int], path: str
) -> CheckedCondition:
    """`$incoming`: the entity is pointed at by a node of a class (and pattern), by one of its relations"""
    field = f"{path}{SearchKey.INCOMING}"
    # (an entity is referred to; a document only cited: by a citation, or a cited basis, that names it)
    cited = issubclass(model, Document)
    if not (issubclass(model, Entity) or cited):
        raise PanglossSearchError(
            f"{field}: only an entity is referred to, or a document cited"
        )
    budget[0] += 1
    if budget[0] > MAX_PATTERNS:
        raise PanglossSearchError(
            f"More than {MAX_PATTERNS} patterns for what a relation points at"
        )
    try:
        # (what points at an entity may be part of a document: a statement inside a factoid)
        source = resolve_search_type(item.type, parts=True)
    except PanglossUnknownTypeError as error:
        raise PanglossSearchError(f"{field}: {error}") from None
    # (the relations of the source, or of the classes below it, that can point at this entity, and whether
    # through wrappers: an abstract `Statement` points at a person by the relations of its kinds)
    from pangloss_models.utils import generic_get_subclasses

    reaching: dict[str, bool] = {}
    ways: dict[str, list[Any]] = {}
    for cls in (source, *generic_get_subclasses(source, include_abstract=True)):
        for name, definition in cls._meta.fields.relation_fields.items():
            found: list[type] = []
            wrapped = [False]
            try:
                for option in definition.type_options:
                    if cited:
                        cited_classes(name, option, found, wrapped)
                    else:
                        leaf_classes(name, option, found, wrapped)
            except PanglossSearchError:
                continue
            if related_to_any(model, found):
                reaching[name] = reaching.get(name, False) or wrapped[0]
                ways.setdefault(name, []).extend(definition.type_options)
    if item.field is not None:
        if item.field not in reaching:
            raise PanglossSearchError(
                f"{field}: {item.type} has no relation '{item.field}' that "
                + (
                    f"cites a {model.__name__}"
                    if cited
                    else f"can point at a {model.__name__}"
                )
                + (f" (it has {', '.join(sorted(reaching))})" if reaching else "")
            )
        reaching = {item.field: reaching[item.field]}
    elif not reaching:
        raise PanglossSearchError(
            f"{field}: {item.type} has no relation that "
            + (
                f"cites a {model.__name__}"
                if cited
                else f"can point at a {model.__name__}"
            )
        )
    through, _ = check_through(field, item.through, any(reaching.values()))
    # (the way of any of the relations: an item is refused if none of them can have such an edge, or such a wrapper)
    options = [option for name in reaching for option in ways[name]]
    via = check_via(
        field,
        item.via,
        Reach(
            [],
            any(reaching.values()),
            tuple(dict.fromkeys(edge_models_of(options))),
            tuple(dict.fromkeys(wrappers_of(options))),
        ),
        budget,
    )
    pattern = CheckedPattern(
        source, check_where(source, item.where or {}, budget, f"{field}.")
    )
    return CheckedCondition(
        SearchKey.INCOMING,
        "incoming",
        "match",
        CheckedIncoming(pattern, tuple(sorted(reaching)), cited),
        any(reaching.values()),
        through,
        via=via,
    )


def check_spaces(
    model: type, names: list[str], top: bool, path: str
) -> CheckedCondition:
    """`$spaces`: the node is inside all of these semantic spaces. (Only the nodes inside a space know it: a head
    document is never inside one, and an entity is not part of a document.)"""
    from pangloss_models.model_registry import ModelRegistry

    field = f"{path}{SearchKey.SPACES}"
    if top or not issubclass(model, Document):
        raise PanglossSearchError(
            f"{field}: only for a pattern for a document that a relation points at (a head document, "
            "and an entity, are not inside a semantic space)"
        )
    models = ModelRegistry.all_models()
    for name in names:
        space = models.get(name)
        if getattr(space, "__metatype__", None) != "SemanticSpace":
            raise PanglossSearchError(f"{field}: '{name}' is not a semantic space")
    return CheckedCondition(SearchKey.SPACES, "spaces", "in", list(names))


def check_somewhere(
    model: type,
    condition: Condition,
    budget: list[int],
    path: str,
    top: bool,
) -> CheckedCondition:
    """`$somewhere`: a document of this type and pattern is anywhere in this document, at any depth"""
    field = f"{path}{SearchKey.SOMEWHERE}"
    if not (top and issubclass(model, Document)):
        raise PanglossSearchError(
            f"{field}: only for a search of documents, and not inside a pattern for what a relation points at"
        )
    if condition.operators() or condition.of_relations or condition.type is None:
        raise PanglossSearchError(
            f"{field}: each is a pattern ('type', and 'where' if wanted); to ask what a document refers to, use '$mentions'"
        )
    pattern = check_pattern(field, None, condition, budget)
    if not issubclass(pattern.model, Document):
        raise PanglossSearchError(
            f"{field}: '{condition.type}' is not a document type (an entity is not part of a document: "
            "use '$mentions' with its id, or a pattern)"
        )
    return CheckedCondition(SearchKey.SOMEWHERE, "somewhere", "match", pattern)


def check_pattern(
    field: str,
    options: list[type] | None,
    condition: Condition,
    budget: list[int],
) -> CheckedPattern:
    """The pattern for what a relation points at. Its `type` has to be one the relation allows (or a subclass of
    one); it can be left out if the relation allows only one. Without `options` (any relation) it is needed."""
    budget[0] += 1
    if budget[0] > MAX_PATTERNS:
        raise PanglossSearchError(
            f"More than {MAX_PATTERNS} patterns for what a relation points at"
        )
    # (the options include the subclasses of each: the classes that none of the others is a parent of)
    roots = [
        o
        for o in options or []
        if not any(o is not p and issubclass(o, p) for p in options or [])
    ]
    allowed = ", ".join(sorted(o.__name__ for o in roots))
    if condition.type is None:
        if len(roots) != 1:
            raise PanglossSearchError(
                f"{field}: 'type' is needed"
                + (f" (the relation allows {allowed})" if roots else "")
            )
        target = roots[0]
    else:
        try:
            target = resolve_pattern_type(condition.type, roots)
        except PanglossUnknownTypeError as error:
            raise PanglossSearchError(f"{field}: {error}") from None
        # (or a class above them: an abstract `Statement`, of which the relation names the concrete classes,
        # finds any of them)
        if options is not None and not any(
            issubclass(target, o) or issubclass(o, target) for o in roots
        ):
            raise PanglossSearchError(
                f"{field}: '{condition.type}' is not one of the types the relation allows ({allowed})"
            )
    return CheckedPattern(
        target,
        check_where(target, condition.where or {}, budget, f"{field}."),
    )


def kind_and_base(
    model: type, name: str, definition: Any, field: str
) -> tuple[Kind, Any]:
    if definition is None:
        raise PanglossSearchError(f"{field}: {model.__name__} has no field '{name}'")
    found = field_kind(definition)
    if isinstance(found, str):
        raise PanglossSearchError(f"{field}: {found}")
    return found


def field_kind(definition: Any) -> tuple[Kind, Any] | str:
    """How a field is searched: its kind, and its base (the type of a literal, or of the items of a list; for a
    relation or an embedded field, the `Reach`), or why it cannot be searched. (The one place this is said: the
    checking of a pattern and the `Where` classes both take it from here.)"""
    if isinstance(definition, LiteralFieldDefinition):
        base = without_none(definition.annotated_type)
        kind = kind_of(base)
        if kind is None:
            return f"a field of type {base} cannot be searched yet"
        return kind, base
    if isinstance(definition, ListFieldDefinition):
        base = without_none(definition.inner_type)
        if kind_of(base) is None:
            return f"a list of {base} cannot be searched yet"
        return "list", base
    if isinstance(definition, EmbeddedFieldDefinition):
        # (an embedded object is searched like what a relation points at: a pattern for it, by `type` and `where`)
        # (and also the class the field is typed with, which is not among its options if it is never used on its own)
        options = [o.annotated_type for o in definition.type_options]
        declared = definition.annotated_type
        if isinstance(declared, type) and issubclass(declared, Embedded):
            options.insert(0, declared)
        return "relation", Reach(list(dict.fromkeys(options)), False)
    if isinstance(definition, RelationFieldDefinition):
        found: list[type] = []
        wrapped = [False]
        try:
            for option in definition.type_options:
                leaf_classes("", option, found, wrapped)
        except PanglossSearchError:
            found = []
        if not found:
            return "this relation cannot be searched yet"
        cited: list[type] = []
        for option in definition.type_options:
            cited_classes("", option, cited, [False])
        return "relation", Reach(
            list(dict.fromkeys(found)),
            wrapped[0],
            tuple(edge_models_of(definition.type_options)),
            tuple(wrappers_of(definition.type_options)),
            tuple(dict.fromkeys(cited)),
        )
    return "this kind of field cannot be searched yet"


def leaf_classes(
    field: str, option: Any, found: list[type], wrapped: list[bool]
) -> None:
    """The classes at the end of a relation, through the wrappers on the way (`Negative[Person]` is a `Person`)"""
    if isinstance(option, (RelationToEntity, RelationToDocument)):
        found.append(option.annotated_type)
    elif isinstance(
        option,
        (
            RelationToSemanticSpace,
            RelationToConjunction,
            RelationToReifiedRelation,
            RelationToReifiedRelationDocument,
        ),
    ):
        wrapped[0] = True
        for parameter in option.parameter_type_options.values():
            for inner in parameter.type_options:
                leaf_classes(field, inner, found, wrapped)
    else:
        raise PanglossSearchError(f"{field}: this relation cannot be searched yet")


def cited_classes(
    field: str, option: Any, found: list[type], wrapped: list[bool]
) -> None:
    """The classes of document the citations of a relation may name, through the wrappers on the way
    (`Doubted[Cites[Statement]]` cites a `Statement`)"""
    if isinstance(option, RelationToCitation):
        found.extend(c for c in option.cited if isinstance(c, type))
    elif isinstance(
        option,
        (
            RelationToSemanticSpace,
            RelationToConjunction,
            RelationToReifiedRelation,
            RelationToReifiedRelationDocument,
        ),
    ):
        for parameter in option.parameter_type_options.values():
            for inner in parameter.type_options:
                before = len(found)
                cited_classes(field, inner, found, wrapped)
                if len(found) > before:
                    wrapped[0] = True


def check_operand(kind: str, base: Any, operator: str, value: Any, where: str) -> Any:
    if operator == "exists":
        if not isinstance(value, bool):
            raise PanglossSearchError(f"{where}: needs true or false")
        return value
    if kind == "relation":
        return many(value, operator, where) if operator == "is_any" else value
    if operator == "starts_with":
        return value.lower()
    if kind == "list":
        if operator in ("contains_any", "contains_all"):
            return zones_not_mixed(
                [
                    checked_value(base, kind_of(base) or "", item, where)
                    for item in many(value, operator, where)
                ],
                where,
            )
        return checked_value(base, kind_of(base) or "", value, where)
    if operator == "contains":  # (text)
        if not isinstance(value, str) or not value:
            raise PanglossSearchError(f"{where}: needs some text")
        return value.lower()
    if operator == "between":
        if not isinstance(value, list) or len(value) != 2:
            raise PanglossSearchError(f"{where}: needs a list of two values")
        return zones_not_mixed(
            [checked_value(base, kind, item, where) for item in value], where
        )
    if operator == "in":
        return zones_not_mixed(
            [
                checked_value(base, kind, item, where)
                for item in many(value, operator, where)
            ],
            where,
        )
    return checked_value(base, kind, value, where)


def check_field_types(
    model: type[Document | Entity], field: str, where: Any, parts: bool
) -> tuple[str, list[Expr], bool]:
    """For `field_types`: the name of the relation (as Python has it; JSON's will do), the conditions of `where`, and
    whether the nodes are those a search finds (head documents or entities). The relation can be one of a class below
    the model (an abstract `Statement` has none of its own). Raises `PanglossSearchError`."""
    from pydantic.alias_generators import to_camel

    from pangloss_models.utils import generic_get_subclasses

    names: set[str] = set()
    for cls in (model, *generic_get_subclasses(model, include_abstract=True)):
        names.update(cls._meta.fields.relation_fields)
    name = next((n for n in sorted(names) if field in (n, to_camel(n))), None)
    if name is None:
        raise PanglossSearchError(
            f"{model.__name__} has no relation '{field}'"
            + (f" (it has {', '.join(sorted(names))})" if names else "")
        )
    head = not parts or issubclass(model, Entity)
    if head and issubclass(model, Document) and not can_be_a_head(model):
        raise PanglossSearchError(never_a_head_message(model))
    try:
        parsed = parse_where(where or {})
    except ValueError as error:
        raise PanglossSearchError(str(error)) from None
    return name, check_where(model, parsed, [0, 0], "", head), head
