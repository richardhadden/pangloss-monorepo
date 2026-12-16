"""Models of the demo: a factoid database of Carolingian sources (about 770 to 830).

A **Factoid** is a claim made by a source (a `Source`, or a Zotero item, `ZoteroBacked`, at a page of it), and
contains a list of **Statements**: things that happened between people, groups and places. The models are small, and
between them use nearly everything Pangloss has. Each row says where a feature is declared; `implementation_docs/
demo-setup.md` says where to see it.

| Feature | Where |
|---------|-------|
| **Core modelling** (`pangloss-models`) | |
| Documents, nested (a Factoid contains Statements) | `Factoid`, `Statement` |
| Entities, referred to by documents | `Person`, `Group`, `Place`, `Source`, `Office` |
| Entity ids that are URLs, and entities named by id in a batch before they exist (`create_with_id`, `create_on_reference`) | `Source`, `Person` |
| Subclassing a document; an abstract base | `Statement` -> `Activity`, `Transfer` -> `Grant`; `AbstractFactoid` |
| A document that is only ever part of another (`create_directly=False`, inherited) | `Statement` |
| A semantic trait: "any of these entities" | `Agent` (`Person` or `Group`) |
| A plain trait, which becomes a node label; a non-heritable trait, which does not | `Dedicated` (`Monastery`, `MonasticCommunity`); `HasNote` (`Factoid`, `Source`) |
| Narrowing a field of the parent class (`FieldSubclassing`) | `Activity.carried_out_by` narrows `Statement.involves` |
| A class that is also another, with its labels (`Fulfils`) | `Coronation` is also a `PresenceAt` |
| A reified relation (a relation with fields) | `AtPage`, `InRole`, `Witness` |
| A reified relation with an index of its label (`label_index=True`) | `InRole` |
| The reified relation a form puts a found entity in (`default_reified_type`) | `Activity.participants` |
| An embedded object of the project's own, labelled by a registered formatter (`Formatter`, `register_label_formatter`) | `Seal` on `Source.seal` (`demo_app:seal`) |
| Properties on an edge (`EdgeModel`, `ViaEdge`) | `Certainty` on `Activity.carried_out_by` and `Sibling.people`; `Share` on `Partition.heirs` |
| An annotated value, single and in a list (`AnnotatedValue`) | `Illness.diagnosis`, `Person.epithets` (`WithCertainty[str]`) |
| Literals: enums, `Literal`, bool, int, Decimal, URL, email, `datetime.date`, `list[str]`, a TypedDict | `Source`, `Seal`, `Place.coordinates`, `Activity.activity_type` |
| Constraints and validators on literals (`MinLen`, `Ge`, `Field(pattern=)`, `AfterValidator`) | `Source.siglum`, `Source.incipit`, `Seal`, `Group.name` |
| pydantic validators (`@field_validator`, `@model_validator`) | `Transfer.quantity_is_positive`, `ChildOf.not_their_own_parent`, `Source.seal_only_on_a_charter` |
| A database-side field filled by `@create_validator`/`@update_validator`, from a method | `Source.title_key` (`Source.folded_label()`) |
| A `@property` used by a validator; a method for the server only (`@server_only`), used by the admin job | `Source.is_charter`; `Source.count_factoids` |
| A computed field (`Computed()`), kept by the admin job `demo_counts` | `Source.factoid_count` |
| Write checks that refuse (`@before_create`, `@before_update`, `PanglossWriteRefused`) | `Source` (a siglum taken by another source) |
| An optional relation (`X \\| None`) | `Source.held_at`, `Office.seat`, `Coronation.crowned_by`, `Witness.witnessed_at` |
| A relation's description and reverse name (`RelationConfig(description=, reverse_name=)`) | `Source.held_at` |
| A relation left where it is when the entity it names is merged (`KeepOnMerge()`) | `ResearchNote.about` |
| Where a merged entity's label goes (`MergeRules(label_into=)`) | `Person` (into `aliases`) |
| Protection: fields people may not change, deletion only if a field is true (`Protection`) | `Source` (`siglum`; `withdrawn`) |
| Entities of interest only when referred to (`Usage(include_only_when_referenced=True)`) | `Place` |
| Text a search reads besides the label: the item's own (`Searchable()`), and what a document says of the entity it names (`Searchable(of=)`; the library's `IdentificationFromText.text` too) | `Person.aliases`, `Group.name`, `Source.siglum`, `Source.incipit`; `Naming` (`first_name`, `family_name`, `title`) |
| Database indexes of fields (`indexes=`) | `Source.siglum`, `Group.name` |
| Extra fields in references and views (`reference_view_extra_fields`, `view_extra_fields`) | `Source` (`siglum`), `Group` (`name`) |
| Left out of "search everything" (`global_search=False`); no label needed (`require_label=False`) | `ResearchNote`, `Feast`; `ResearchNote` |
| Left out of the trail of spaces round what it holds (`use_in_semantic_space_label=False`) | `Order` |
| Label templates: paths, groups, `join`, `capitalise`, `each`, `count`, `first`, `last`, `lower`, `default`; alternatives (`LabelTemplate(a, b)`) | `Activity`, `Grant`, `Partition`, `Illness`, `Coronation` and throughout |
| A field that holds a statement; binding a value of the parent into its children (`FieldBinding`) | `Order.thing_ordered`; `Order.ordered_to` into the `given_by` or `ordered_by` of what is ordered |
| A conjunction (a join of several things); one whose alternatives are one unknown by a field (`exclusive="field"`) | `Causes`; `OneOf` |
| Semantic spaces and what they say of their contents (`logical`, `fit`, `degree`, `of_not`, `veridical`) | `Negative` ("not"), `Hypothetical` (possibility), `PositiveSubjunctive` (command), `NegativeSubjunctive` (prohibition), `Permitted` (permission), `Confirmed`, `Known` (`veridical=1`), `Vision` |
| A degree entered on a space (`Degree()`) | `Hypothetical.how_likely` |
| Whose attitude a space is, and whom it is addressed to (`Attribution(by=, to=)`) | `Order.thing_ordered`, `Confirmation.thing_confirmed` |
| The ground: what a head says of what it holds outside any space (`Ground(by=)`) | `Factoid` (its source's claim) |
| A statement that two people are one, citing what it rests on (`IdentityClaim()`, `Cites[T]`, `cited_with`) | `SamePerson`, `SameEntity[Person]`, `Factoid` (`cited_with=["source"]`) |
| Statements of other factoids cited as evidence (`Cites[T]`) | `Inference.evidence` |
| A document offered with a new entity, and written with it if filled in (a companion) | `Person`: a `Factoid` of a `Naming` and a `Gendering` |
| Shares that add up to 100, edited with sliders (`SumsTo`, `Slider`), of the project's own | `Partition.heirs` (`Share.percent`) |
| **Interface** (`pangloss-interface`) | |
| Colours, a section of the navigation bar (`colour`, `nav_section`) | spaces, `Factoid`; `Source`, `Office`, `ResearchNote` |
| Folded into what it holds (`collapse=True`, `Collapse(when=...)`) | `Witness`; `InRole` (a plain participant) |
| Shown without its head bar (`headless=True`) | `AtPage` in `Factoid.source` |
| Fields the forms do not show (`hide_on_forms`); a list of what is used only (`list_used_only`) | `Source.shelfmarks`; `Group` |
| The project's own list page, item page, view card, edit card, collapse rule and label formatter (an interface module: `list_page=`, `item_page=`, `view_card=`, `edit_card=`, `collapse="app:rule"`, `labelFormatters`) | `ResearchNote`; `Seal`; `AtPage` (`demo_app/interface/`) |
| Navigation, sections, bands by kind, how to turn off a module's part (`InterfaceConfig`) | `interface_config.py` |
| **Dates and calendar** (`pangloss-dates`, `pangloss-calendar`) | |
| Dates (Julian by setting, with doubt and ranges); something that happens once, something that lasts | `Statement.date` (`Dateable`); `Birth`, `Death` (`SingleDateable`); `HoldingOffice`, `Childhood` (`PeriodDateable`) |
| The day a date field sorts by when the date does not say (`SortDefault`) | `Source.written` |
| Days of the calendar: feasts | `Feast` |
| **Typology** (`pangloss-typology`) | |
| A vocabulary of types in a hierarchy, used by a field (`Typed[...]`), loaded from a file | `OccupationTypology` (`Person.has_type`; `typologies/occupations.jsonc`) |
| A typology whose types are also entities of another class (`TypologyMeta(also=, concrete=, defaults=, languages=)`) | `OfficeTypology` (`Office`) |
| **Review** (`pangloss-review`) | |
| Review before publishing; mentions reconciled together by a field | `Factoid` (`ReviewMeta(reviewable=True, reconcile_together=("source",))`) |
| Someone a source names who is not identified yet (`allow_unreconciled`); a field that opts out (`NoUnreconciled()`) | `Person`; `SamePerson.people` |
| **Zotero** (`pangloss-zotero`) | |
| A class that claims Zotero item types; an item made a project class by hand | `Letter` (`ZoteroMeta(item_types=["letter"])`); `Book` |
| **RDF** (`pangloss-rdf`) | |
| Aligned to CIDOC-CRM: plain mixins and a field's parent property | `Agent`, `Person`, `Group`, `Place`, `Statement`, `Activity` |
| A class's name, its dump, a class left out (`RDFMeta(class_name=, dump=, exclude=)`) | `Source` ("Text"), `Place` (all); `ResearchNote` |
| A field's name, left out, in order, in a language (`RDFField(name=, exclude=, ordered=, language=)`) | `Person.aliases`, `Source.editor_email`, `Source.shelfmarks`, `Source.incipit` |
| **Derived** (`pangloss-derived`; the rules are in `derived.py`) | |
| Types of rule; edges declared on a document class, with a qualifier (`DerivesEdge(qualifiers=)`) | `family`, `social`, `exchange`, `office`; `GaveTo` (by `item`), `CoParticipants` |
| A document a rule writes, its parent shared with what people write (`DerivedDocument`, `DerivedFrom[T]`, `DerivedDocumentMeta`) | `AbstractFactoid` -> `Factoid`, `DerivedFactoid` |
| What a wrapper does to a derived relation (`DerivedMeta`: `transparent`, `qualify`, `block`, `exclusive`, `exclusive="field"`) | `InRole`, `Hypothetical`, `Vision`, `WeightedAlternative` (library), `OneOf` |
| **Library, criteria, compare, identity** | |
| An identification, weighted alternatives, a toolchain's suggestion, both keeping what the source wrote (`pangloss-library`) | `Who`: `Identification`, `IdentificationByToolchain`, `IdentificationFromText`, `IdentificationByToolchainFromText` of `WeightedAlternative[Person]` |
| Someone a source describes and does not name (`pangloss-criteria`: `CriteriaMeta(allowed=True)`; `NoCriteria()`) | `Person`; `SamePerson.people` |
| Which statements tell of one event (`CompareMeta`: identifying, once per, recurring, values); a space left out, one answered before it (`compared=False`, `orientation="before"`) | `Activity`, `Transfer`, `Order`, `Gendering`, ...; `Vision`; `Confirmed` |
| A person's judgement of two statements (`EventJudgement`) | `StatementJudgement` |
| How expected a denied statement was (`Expectation`); what makes others impossible (`Excludes(when=before/after/during)`); entities that are not real (`fictional=True`) | `NegativeExpectation`; `Birth`, `Death`, `Childhood`; `LegendaryFigure` |
| What defeats an expectation (`defeated_by=`); authority over another (`authority=True`) | `Illness` (`ExpectedWith` in `derived.py`); `LordOf` in `derived.py` |
| **Similarity and reconciliation** (`pangloss-vectors`, `-fastrp`, `-names`, `-reconcile`) | |
| A group "Similar" can be narrowed to; a class with no vectors (`VectorsMeta(searchable=, include=)`) | `Person`, `Statement`; `Feast` (and `ResearchNote` by `VECTORS_EXCLUDE`) |
| How a class counts in the graph (`FastRPMeta(stop=, weight=, weights=, own=, include=)`) | `Negative`; `Source`; `Activity`; `Witness`; `Office` |
| Which fields are names (`NamesMeta(fields=, include=)`) | `Person` (label, aliases), `Group` (label, name); `Feast` (none) |
| A project's judge of the reconcile worker's suggestions | `judges.py` (`RECONCILE_SUGGEST_WITH`) |
"""

import datetime
import unicodedata
from decimal import Decimal
from enum import Enum
from typing import Annotated, Literal, TypedDict

from annotated_types import Ge, Le, MaxLen, MinLen
from pangloss_calendar import DateCharacterisation
from pangloss_compare import CompareMeta, EventJudgement
from pangloss_criteria import CriteriaMeta, NoCriteria
from pangloss_dates import (
    Date,
    Dateable,
    PeriodDateable,
    SingleDateable,
    SortBy,
    SortDefault,
)
from pangloss_derived import (
    DerivedDocument,
    DerivedDocumentMeta,
    DerivedFrom,
    DerivedMeta,
    DerivesEdge,
    RuleType,
)
from pangloss_derived.network import DerivedEdges
from pangloss_fastrp import FastRPMeta
from pangloss_interface import Collapse, InterfaceMeta, Slider
from pangloss_library import (
    Excludes,
    Expectation,
    ExpectationMeta,
    Identification,
    IdentificationByToolchain,
    IdentificationByToolchainFromText,
    IdentificationFromText,
    IdentityClaim,
    SameEntity,
    WeightedAlternative,
)
from pangloss_models import (
    AnnotatedValue,
    Attribution,
    Cites,
    Companion,
    CompanionPart,
    Computed,
    Conjunction,
    CopyFromOuter,
    DBField,
    Degree,
    DegreeStep,
    Document,
    EdgeModel,
    Embedded,
    Entity,
    FieldBinding,
    FieldSubclassing,
    Formatter,
    Fulfils,
    Ground,
    KeepOnMerge,
    LabelTemplate,
    Match,
    MergeRules,
    Modal,
    NonHeritableTrait,
    PanglossWriteRefused,
    Protection,
    ReifiedRelation,
    RelationConfig,
    Searchable,
    SemanticSpace,
    SemanticTrait,
    Standalone,
    SumsTo,
    Trait,
    Usage,
    ViaEdge,
    Within,
    before_create,
    before_update,
    create_validator,
    register_label_formatter,
    server_only,
    update_validator,
)
from pangloss_names import NamesMeta
from pangloss_network import EgoNetwork, NetworkMeta
from pangloss_rdf import RDFField, RDFMeta
from pangloss_rdf.ontologies.crm import (
    E5_Event,
    E7_Activity,
    E21_Person,
    E39_Actor,
    E53_Place,
    E74_Group,
    P7_took_place_at,
    P14_carried_out_by,
)
from pangloss_review import NoUnreconciled, ReviewMeta
from pangloss_typology import Typed, Typology, TypologyMeta
from pangloss_vectors import VectorsMeta
from pangloss_zotero import ZoteroBacked, ZoteroMeta
from pydantic import (
    AfterValidator,
    AnyHttpUrl,
    EmailStr,
    Field,
    field_validator,
    model_validator,
)

# ---------------------------------------------------------------------------
# The types of the rules that derive relations (`pangloss-derived`): the edges of the rules of a type are one graph
# (`pangloss derive graph social`). Declared here, with the models, since a model can give an edge itself
# (`_derives`, on `Activity` and `Transfer`); `derived.py`, which imports the models, has the rules that join two
# documents
# ---------------------------------------------------------------------------

family = RuleType("family", "Ties of family and of membership")
social = RuleType("social", "Who had to do with whom")
exchange = RuleType("exchange", "What passed between agents")
office = RuleType("office", "Offices, lordship and who held what after whom")

# ---------------------------------------------------------------------------
# Literals, and the small models that carry them
# ---------------------------------------------------------------------------


class Role(Enum):
    LEADER = "leader"
    WITNESS = "witness"
    PARTICIPANT = "participant"
    MESSENGER = "messenger"


class Gender(Enum):
    FEMALE = "female"
    MALE = "male"
    OTHER = "other"


class ActivityType(Enum):
    MEETING = "meeting"
    JOURNEY = "journey"
    BATTLE = "battle"
    CEREMONY = "ceremony"
    CORRESPONDENCE = "correspondence"


class Coordinates(TypedDict):
    latitude: float
    longitude: float


def _stripped(text: str | None) -> str | None:
    # (an `AfterValidator`: what is pasted from an edition often has spaces round it)
    return text.strip() if isinstance(text, str) else text


class Certainty(EdgeModel):
    """How sure the source is of a relation: a property of the relation itself"""

    level: Annotated[int, Ge(1)]


class Share(EdgeModel):
    """The share of the whole that one heir was given, in per cent: the shares of a division add up to 100"""

    percent: Annotated[int, Ge(1), Le(100), Slider(unit="%")]


class WithCertainty[T](AnnotatedValue[T]):
    """A value, with how certain it is (1 to 5)"""

    certainty: int


class Seal(Embedded):
    """The seal of a charter: what it is made of, its legend, and whether it is whole ("wax seal, +KAROLUS (broken)")"""

    # (said by a formatter of the demo's, `demo_app:seal`: `seal_label` below, and the same name in the interface
    # module's `labelFormatters`; not by a template)
    _meta = Embedded.Meta(label_template=Formatter("demo_app:seal"))
    # (the demo's own card on a source's page, one line in the reader's language, and its own editor in a form: the
    # fields under the label they make; both in the demo's interface module, `demo_app/interface/`)
    _interface_meta = InterfaceMeta(
        view_card="demo_app:SealCard", edit_card="demo_app:SealEditor"
    )

    material: Literal["wax", "lead", "gold"]
    intact: bool = True
    diameter_mm: Annotated[int, Ge(5), Le(150)] | None = None
    legend: Annotated[str | None, AfterValidator(_stripped)] = None
    """What is written round its edge, as it stands"""


def seal_label(value) -> str | None:
    """`demo_app:seal`: a seal as a person would say it, from the JSON of the interface (camelCase)"""
    material = value.get("material")
    if not material:
        return None
    text = f"{material} seal"
    if value.get("legend"):
        text += f", {value['legend']}"
    if value.get("intact") is False:
        text += " (broken)"
    return text


register_label_formatter("demo_app:seal", seal_label)


class AtPage[T](ReifiedRelation[T]):
    """A relation to something *at a page* of it"""

    # (where it is all a field holds, as a factoid's source, its type says nothing: only the source and the page.
    # Elsewhere, as a note's `cites`, a short page is folded into the source's chip, by a rule of the demo's interface
    # module: `demo_app:short_page`)
    _interface_meta = InterfaceMeta(headless=True, collapse="demo_app:short_page")
    # (inside a factoid's label: "Annales regni Francorum, s.a. 800")
    _meta = ReifiedRelation.Meta(label_template="{target}[, {page}]")

    page: str
    target: Annotated[list[T], MinLen(1), MaxLen(1)]


class InRole[T](ReifiedRelation[T]):
    """A relation to something *in a role*"""

    # (a derived relation through a role is as if there were no role: "took part" is plain)
    _derived_meta = DerivedMeta(derivation="transparent")
    # (inside an activity's label: "Alcuin (witness)"; an index of the class's label, to read all the roles at once)
    _meta = ReifiedRelation.Meta(label_template="{target} ({role})", label_index=True)
    # (on the item page, a plain participant is shown as their chip alone; a leader or a witness whole)
    _interface_meta = InterfaceMeta(
        collapse=Collapse(when={"role": [Role.PARTICIPANT]})
    )

    role: Role


class Witness[T](ReifiedRelation[T]):
    """Someone who witnessed a charter: whether they made their mark, and where, if not where it was given"""

    # (folded into the witness's chip on the item page, when nothing but their mark is said)
    _interface_meta = InterfaceMeta(collapse=True)
    # (where a witness witnessed is not joined to the grant itself in the graph of similarity: only the witness is)
    _fastrp_meta = FastRPMeta(own=False)
    _meta = ReifiedRelation.Meta(label_template="{target}[ at {witnessed_at}]")

    signum: bool = False
    """They made their mark (signum) on the charter"""
    witnessed_at: Annotated[
        Place | None, RelationConfig(reverse_name="witnessed_there")
    ] = None
    target: Annotated[list[T], MinLen(1), MaxLen(1)]


# ---------------------------------------------------------------------------
# Traits
# ---------------------------------------------------------------------------


class Agent(SemanticTrait, E39_Actor):
    """Anyone who can act: a person or a group"""

    # (a trait that is a class, not only a mixin: for the class part of similarity, a person and a group are both
    # agents, nearer each other than either is to a place; stored as any trait is)


class Dedicated(Trait):
    """Dedicated to a saint: a monastery, and the community that lives in it. (A plain trait: a mixin whose name is a
    label of the nodes, so a search of `Dedicated` finds both)"""

    dedicated_to: str | None = None
    """The saint, as the sources name them"""


class HasNote(NonHeritableTrait):
    """An editor's note on what the source says (a non-heritable trait: its field is copied, its name is no label)"""

    editorial_note: str | None = None


# ---------------------------------------------------------------------------
# Entities: the things that documents refer to
# ---------------------------------------------------------------------------


class OccupationTypology(Typology):
    """What a person did: a hierarchy (a chaplain is a cleric at court is a cleric). Loaded from
    `demo_app/typologies/occupations.jsonc` (`pangloss typology load OccupationType ...`)"""

    _typology_meta = TypologyMeta(name="OccupationType")


class Person(Entity, Agent, E21_Person):
    """A person"""

    # Persons (and sources) can be given a URL as their id, such as an address in another database, and be named in
    # the same request as the factoid that needs them (made as entities of their own). A person made in the interface
    # is offered a factoid of its own, of the same source as the factoid it is made from, saying what the source calls
    # them and their gender: written with the person if it is filled in (implementation_docs/companion-documents.md).
    # A person merged into another leaves their label in the other's `aliases` (`MergeRules`)
    _meta = Entity.Meta(
        create_with_id=True,
        create_on_reference=True,
        merge=MergeRules(label_into="aliases"),
        companions=[
            Companion(
                name="naming_and_gender",
                document="Factoid",
                field="statements",
                parts=[
                    CompanionPart(type="Naming", entity_field="named"),
                    CompanionPart(type="Gendering", entity_field="gendered"),
                ],
                copies=[CopyFromOuter(field="source")],
                offered=[Within(heads=["Factoid"]), Standalone()],
            )
        ],
    )
    # (someone a source names who has not been identified can stand where a person goes: an `Unreconciled`, which is
    # a task of review until a person is put in its place)
    _review_meta = ReviewMeta(allow_unreconciled=True)
    # (someone a source describes and does not name can stand there too: a `MatchesCriteria`, "N. N., Charlemagne's
    # chaplain", which is linked to everyone its criteria find; implementation_docs/matches-criteria.md)
    _criteria_meta = CriteriaMeta(allowed=True)
    # (a group of similarity: "people like this one" is a search of people only, `pangloss-vectors`)
    _vectors_meta = VectorsMeta(searchable=True)
    # (the name part of similarity reads the label and the other names: "Karolus" finds Charlemagne)
    _names_meta = NamesMeta(fields=["label", "aliases"])
    # (the network of a person: the derived edges between people (`derived.py`, and the `_derives` of `Transfer` and
    # `Activity` below), two edges out, drawn from the link "Network" in the console of the person's page. By the
    # types of their rules, as `derived.py` imports this module; only the classes between two people are drawn, so
    # no group is a node. Read when asked for, as its reader may see it: implementation_docs/network.md)
    _network_meta = NetworkMeta(
        views=[
            EgoNetwork(
                "relations",
                source=DerivedEdges(types=[family, social, exchange, office]),
                hops=2,
                default=True,
            )
        ]
    )

    # (a search of people reads the aliases besides the label: "Karolus" finds Charlemagne; and what namings and
    # identifications say of a person, below)
    aliases: Annotated[list[str], RDFField(name="alias"), Searchable()] = []
    """Other names the person is known by"""
    epithets: list[WithCertainty[str]]
    """"the Pious", "the Hunchback": each with how sure it is"""
    has_type: list[Typed[OccupationTypology]]
    """What they did (a typology's field is always called `has_type`): their occupations"""


class LegendaryFigure(Person):
    """Someone of legend, not of history (Ganelon, of the Song of Roland): a statement that names one cannot have
    happened, and "impossible" is suggested of it ("How expected was it?")"""

    _expectation_meta = ExpectationMeta(fictional=True)
    _interface_meta = InterfaceMeta(colour="purple")


class Group(Entity, Agent, E74_Group):
    """A family, an order, an army..."""

    _meta = Entity.Meta(indexes=["name"], view_extra_fields=["name"])
    # (the list of groups shows, at first, those that something refers to)
    _interface_meta = InterfaceMeta(list_used_only=True)
    _names_meta = NamesMeta(fields=["label", "name"])

    name: Annotated[str, MinLen(2), MaxLen(100), Searchable()]


class MonasticCommunity(Group, Dedicated):
    """The monks or nuns of a monastery"""


class Place(Entity, E53_Place):
    """A place: a palace, a city, a river crossing"""

    # (a gazetteer has many places no factoid names: they are listed, and dumped, only when something refers to them;
    # the RDF dump publishes them all the same, as a gazetteer)
    _usage_meta = Usage(include_only_when_referenced=True)
    _rdf_meta = RDFMeta(dump="all")

    coordinates: Coordinates | None = None


class Monastery(Place, Dedicated):
    """A monastery, as a place"""


class Feast(DateCharacterisation):
    """A day of the calendar: a saint's day every year (`when` a Recurrence), a council that sat once (an ExactDate or
    a DateRange), a Lent (a Period), or one attached to days by hand (NoRule). Shown by `pangloss_calendar`"""

    # (not found by "search everything": the calendar shows them; no vectors, nor names for similarity)
    _meta = Entity.Meta(global_search=False)
    _vectors_meta = VectorsMeta(include=False)
    _names_meta = NamesMeta(include=False)

    # (the base has only `when`: what else a feast is, a project says)
    use: str | None = None
    """The liturgical use it belongs to (Roman, Gallican...)"""
    rank: str | None = None
    """Its grade: double, semidouble, simple..."""


class Source(Entity, HasNote):
    """A text that makes claims: annals, a chronicle, a charter, a letter, a capitulary"""

    _meta = Entity.Meta(
        create_with_id=True,
        create_on_reference=True,
        indexes=["siglum"],
        reference_view_extra_fields=["siglum"],
    )
    # (the siglum is the edition's, set by the import and not changed by people; a source is deleted only once it is
    # withdrawn, a forgery found out)
    _protect_meta = Protection(read_only=("siglum",), delete_only_if="withdrawn")
    _interface_meta = InterfaceMeta(
        nav_section="Sources", hide_on_forms=("shelfmarks",)
    )
    _rdf_meta = RDFMeta(class_name="Text")
    # (a source is cited by many factoids: in the graph of similarity it joins them at a fifth of the weight)
    _fastrp_meta = FastRPMeta(weight=0.2)

    kind: Literal["annals", "chronicle", "charter", "letter", "capitulary", "life"] = (
        "chronicle"
    )
    # (a search of sources reads the siglum and the incipit besides the label)
    siglum: Annotated[
        str | None, Field(pattern=r"^[A-Z][A-Za-z0-9.]*$"), Searchable()
    ] = None
    """The edition's short name: "ARF", "MGH.DD.Kar"""
    author: str | None = None
    written: Annotated[Date | None, SortDefault(SortBy.EARLIEST_FUZZY)] = None
    """When it was written (a list sorts it by the earliest it can be)"""
    catalogued: datetime.date | None = None
    """When this record was made"""
    edition_price: Decimal | None = None
    folios: Annotated[int, Ge(1)] | None = None
    digitised: bool = False
    edition_url: AnyHttpUrl | None = None
    editor_email: Annotated[EmailStr | None, RDFField(exclude=True)] = None
    # (in the RDF export the shelfmarks keep their order, the oldest manuscript first: an `rdf:List`)
    shelfmarks: Annotated[list[str], RDFField(ordered=True)] = []
    """The manuscripts' shelfmarks, kept by the import of the catalogue, the oldest first"""
    incipit: Annotated[
        str | None, AfterValidator(_stripped), RDFField(language="la"), Searchable()
    ] = None
    """Its first words, in Latin"""
    held_at: Annotated[
        Place | None,
        RelationConfig(
            reverse_name="holds",
            description="The archive or library that holds the manuscript",
        ),
    ] = None
    seal: Seal | None = None
    withdrawn: bool = False
    """Withdrawn from the edition (a forgery found out): only then can it be deleted"""
    title_key: Annotated[str | None, DBField] = None
    """The label folded (no accents, lower case), to sort by: worked out on every write"""
    factoid_count: Annotated[int | None, Computed()] = None
    """How many factoids cite it: kept by the admin job `demo_counts`"""

    @property
    def is_charter(self) -> bool:
        return self.kind == "charter"

    def folded_label(self) -> str:
        decomposed = unicodedata.normalize("NFKD", self.label or "")
        return "".join(c for c in decomposed if not unicodedata.combining(c)).lower()

    @model_validator(mode="after")
    def seal_only_on_a_charter(self):
        if getattr(self, "seal", None) is not None and not self.is_charter:
            raise ValueError("Only a charter has a seal")
        return self

    @create_validator
    @update_validator
    def fill_title_key(self):
        self.title_key = self.folded_label()

    @before_create
    async def siglum_is_free(self):
        await _refuse_a_taken_siglum(self)

    @before_update
    async def siglum_is_still_free(self, previous):
        await _refuse_a_taken_siglum(self)

    @server_only
    async def count_factoids(self) -> int:
        """How many factoids (not deleted) cite this source, through the page they are at"""
        found = await Factoid.search(
            Match(where={"source": {"is": str(self.id)}}), page_size=1
        )
        return found.count


async def _refuse_a_taken_siglum(source) -> None:
    """A siglum names one source: a write that would give a second source the siglum of another is refused (checked
    before the write: two writes at once could both pass, which the import that sets sigla does not do)"""
    siglum = getattr(source, "siglum", None)
    if not siglum:
        return
    found = await Source.search(Match(where={"siglum": {"eq": siglum}}), page_size=2)
    other = next((item for item in found.results if item.id != source.id), None)
    if other is not None:
        raise PanglossWriteRefused(
            f"The siglum {siglum} is {other.label}'s", field="siglum"
        )


class Letter(ZoteroBacked):
    """A letter (Alcuin's, Einhard's). Zotero items of the type "letter" come in as these"""

    _meta = Entity.Meta(create_with_id=True, create_on_reference=True, accept_url_as_id=True)
    _zotero_meta = ZoteroMeta(item_types=["letter"])


class Office(Entity):
    """An office one person holds at a time (Count of Paris, Bishop of Orléans), or a type of office (Count): the
    types are a typology (`OfficeTypology`), each also an office"""

    _interface_meta = InterfaceMeta(nav_section="Offices")
    # (an office joins everyone who held it, over generations: it is left out of the graph of similarity)
    _fastrp_meta = FastRPMeta(include=False)

    kind: Literal["secular", "ecclesiastical"]
    seat: Annotated[Place | None, RelationConfig(reverse_name="seat_of")] = None
    has_type: list[Typed[OfficeTypology]]


class OfficeTypology(Typology):
    """The types of office: a count, a bishop, a missus. A type is also an office (`also=Office`); one that is held as
    it is (Abbot of Fulda) is switched on as concrete"""

    _typology_meta = TypologyMeta(
        name="OfficeType",
        also=Office,
        concrete="per_type",
        defaults={"kind": "secular"},
        languages=["de", "fr"],
    )


# ---------------------------------------------------------------------------
# Who: what a field of a person who may not be identified takes
# ---------------------------------------------------------------------------


class OneOf[T](Conjunction):
    """One of these, not known which, with no likelihoods. Two places of one document with the same `mention` are one
    unknown person ("a count ... the same count"), so a rule takes one member of all of them together"""

    _derived_meta = DerivedMeta(exclusive="mention")
    _meta = Conjunction.Meta(label_template='{alternatives|join(" or ")}')

    mention: str | None = None
    alternatives: Annotated[list[T], MinLen(2)]


# An agent, or an identification of who a person in the source is: by a person, or suggested by a toolchain (to be
# confirmed), each perhaps keeping what the source wrote (`...FromText`). (A field that narrows `Statement.involves`
# takes no conjunction: `OneOf` goes only where a field narrows nothing, `Transfer.given_to`)
Who = (
    Agent
    | Identification[WeightedAlternative[Person]]
    | IdentificationByToolchain[WeightedAlternative[Person]]
    | IdentificationFromText[WeightedAlternative[Person]]
    | IdentificationByToolchainFromText[WeightedAlternative[Person]]
)


def involves(**config) -> RelationConfig:
    """A relation that narrows `Statement.involves` (which it also fills)"""
    return RelationConfig(
        subclasses_parent_fields=[
            FieldSubclassing("involves", field_on_model=Statement)
        ],
        **config,
    )


# ---------------------------------------------------------------------------
# Documents: the factoid, and what it states
# ---------------------------------------------------------------------------


class Statement(Document, Dateable, E5_Event):
    """Something that happened between agents and in places (abstract: a kind of statement is one of the classes
    below). Dateable: it has a `date`, and says when in lists and on the pages of the people and places it involves"""

    # A statement is only ever part of a factoid: none of its kinds can be made on its own
    _meta = Document.Meta(abstract=True, create_directly=False)
    # (a group of similarity: "statements like this one", of any kind of statement)
    _vectors_meta = VectorsMeta(searchable=True)

    text: Annotated[str, MinLen(5)]
    involves: list[Agent]
    places: Annotated[list[Place], RDFField(parent=P7_took_place_at)]


class Activity(Statement, E7_Activity):
    """An agent did something, with others in different roles"""

    # "Meeting by Charlemagne, with Alcuin (witness) and Angilbert, at Aachen, 796"
    _meta = Document.Meta(
        label_template="{activity_type|capitalise} by {carried_out_by}"
        '[, with {participants|join(", ", " and ")}]'
        '[, at {places|join(", ", " and ")}]'
        "[, {date}]"
    )
    # Everyone who took part, with everyone else: an edge between each two of the participants, whatever the number
    # of activities that say so (each is a justification of it)
    _derives = [
        DerivesEdge(
            "CoParticipants",
            subject="participants",
            object="participants",
            symmetric=True,
            label="participant",
            types=[social],
            description="Took part in the same activity",
        )
    ]
    # (compared, `pangloss-compare`: two activities of one agent may be one told twice; an agent does things again and
    # again, so a day apart is another time)
    _compare_meta = CompareMeta(identifying=["carried_out_by"], recurs=True)
    # (in the graph of similarity, a participant joins the activity at half the weight of who carried it out)
    _fastrp_meta = FastRPMeta(weights={"participants": 0.5})

    activity_type: ActivityType
    # Narrows `involves`: it must be one agent, and it says how sure the source is of it, on the relation itself
    carried_out_by: Annotated[
        ViaEdge[Agent, Certainty],
        involves(reverse_name="carried_out"),
        RDFField(parent=P14_carried_out_by),
    ]
    # (in the interface, a person or a group is searched for, and put in a role: `default_reified_type`)
    participants: Annotated[
        list[InRole[Agent]], RelationConfig(default_reified_type=InRole)
    ]


class Transfer(Statement):
    """Something passed from one agent to another"""

    # "Charlemagne gave 3 × horse to Hadrian I, at Rome, 774"
    _meta = Document.Meta(
        label_template="{given_by} gave {quantity} × {item} to {given_to}"
        '[, at {places|join(", ", " and ")}][, {date}]'
    )

    # From the giver to the receiver (each of the people an identification may be, in turn), one edge for each kind of
    # thing given (`qualifiers`: "gave horses to" and "gave land to" are two)
    _derives = [
        DerivesEdge(
            "GaveTo",
            subject="given_by",
            object="given_to",
            ends=("giver", "receiver"),
            reverse_name="received_from",
            qualifiers={"item": "item"},
            types=[exchange, social],
            description="Gave something to",
        )
    ]
    # (compared: by the giver and the receiver; given again and again. What was given, and how much, is part of what
    # is said: a gift of 12 horses where 20 were ordered is carried out otherwise)
    _compare_meta = CompareMeta(
        identifying=["given_by", "given_to"], recurs=True, values=["item", "quantity"]
    )

    item: str
    quantity: Decimal
    given_by: Annotated[Who, involves(reverse_name="gave")]
    # (or one of several, not known which: "N. N. was paid ... the same N. N.")
    given_to: Annotated[Who | OneOf[Person], RelationConfig(reverse_name="received")]

    @field_validator("quantity")
    @classmethod
    def quantity_is_positive(cls, value: Decimal) -> Decimal:
        if value <= 0:
            raise ValueError("A quantity given is more than nothing")
        return value


class Grant(Transfer):
    """A gift made by charter, before witnesses"""

    # "Charlemagne granted land to Fulda, witnessed by Hildebold, Rado and Alcuin" (or, with no witnesses, the second)
    _meta = Document.Meta(
        label_template=LabelTemplate(
            '{given_by} granted {item} to {given_to}, witnessed by {witnesses|each("{target}")|join(", ", " and ")}',
            "{given_by} granted {item} to {given_to}",
        )
    )

    witnesses: list[Witness[Person]]


class Inference(Statement):
    """What is concluded from statements of other factoids, which it cites as evidence"""

    # (not compared: a conclusion is no event, and what it rests on is compared itself)

    # (`Cites[Statement]`: the statements are named by id, not copied, and stay where they are. One that is cited
    # cannot be removed, and a change to it has to be confirmed and marks the citation "changed since cited")
    evidence: list[Cites[Statement]]


# `SameEntity[Person]` (`pangloss-library`) says that two people are one, with an argument in words. A project that
# wants the evidence as well writes its own class, as here:
# - what makes it a claim of identity is the marker on `people` (`IdentityClaim()`): each person's page lists what
#   they are said to be the same as; the two, and those they are said to be the same as in turn, can be shown
#   together and searched for together (`$same_as`); and if the two are later merged, the statement still names both;
# - `evidence` names statements of other factoids by id (`Cites`), without copying them: they stay where they are,
#   cannot be removed while cited, and a change to one is marked on the citation.
class SamePerson(Document):
    """Two people the sources name are one and the same: why, and the statements that show it"""

    _meta = Document.Meta(
        create_directly=False,
        label_template='{people|join(" is the same as ")}',
    )

    # (two people who are named: neither a description nor a mention not yet identified is party to a claim of
    # identity)
    people: Annotated[
        list[Person],
        MinLen(2),
        MaxLen(2),
        IdentityClaim(),
        NoCriteria(),
        NoUnreconciled(),
    ]
    argument: Annotated[str, MinLen(5)]
    evidence: Annotated[list[Cites[Statement]], MinLen(1)]


class Naming(Statement):
    """What a source calls someone: their name, in parts"""

    # "Charlemagne: rex Karolus" (what is not given is left out)
    _meta = Document.Meta(
        label_template="{named}: [{title} ][{first_name}][ {family_name}]"
    )
    # (not compared: a person is named again and again, in as many ways, and a naming is hardly an event)

    # (a naming says what it says in its fields: no text or date needed)
    text: Annotated[str, MinLen(5)] | None = None
    date: Date | None = None
    named: Annotated[Person, involves(reverse_name="named_in")]
    # (what a naming says is text a search of people reads, as the named person's: "Karolus" finds Charlemagne)
    first_name: Annotated[str | None, Searchable(of="named")] = None
    family_name: Annotated[str | None, Searchable(of="named")] = None
    title: Annotated[str | None, Searchable(of="named")] = None


class Gendering(Statement):
    """The gender a source gives someone"""

    # "Irene: female"
    _meta = Document.Meta(label_template="{gendered}: {gender}")
    # (compared: one for each person, so two of the same person are one, and disagree where they give two genders)
    _compare_meta = CompareMeta(
        identifying=["gendered"], once_per="gendered", values=["gender"]
    )

    text: Annotated[str, MinLen(5)] | None = None
    date: Date | None = None
    gendered: Annotated[Person, involves(reverse_name="gendered_in")]
    gender: Gender


class MemberOf(Statement):
    """Someone was a member of a group: of a family, an order, an army. (Two factoids that say so of two people make
    them members of the same group: see `derived.py`)"""

    # "Grimoald, member of the Lombard army, 787"
    _meta = Document.Meta(label_template="{member}, member of {group}[, {date}]")
    # (compared by the member and the group; someone joins, leaves and is a member again)
    _compare_meta = CompareMeta(identifying=["member", "group"], recurs=True)

    member: Annotated[Who, involves(reverse_name="member_of")]
    group: Annotated[Group, RelationConfig(reverse_name="has_member")]


class ChildOf(Statement):
    """Someone was the child of someone. (Two factoids that say so of two people, of one parent, make them siblings:
    a derived factoid says it, see `derived.py`)"""

    # "Pippin of Italy, child of Charlemagne"
    _meta = Document.Meta(label_template="{child}, child of {parent}[, {date}]")
    # (compared by the child and the parent: not once per child, who has two parents)
    _compare_meta = CompareMeta(identifying=["child", "parent"])

    text: Annotated[str, MinLen(5)] | None = None
    date: Date | None = None
    child: Annotated[Person, involves(reverse_name="child_in")]
    parent: Annotated[Person, RelationConfig(reverse_name="parent_in")]

    @model_validator(mode="after")
    def not_their_own_parent(self):
        child, parent = getattr(self, "child", None), getattr(self, "parent", None)
        if (
            child is not None
            and parent is not None
            and getattr(child, "id", 1) == getattr(parent, "id", 2)
        ):
            raise ValueError("Nobody is their own parent")
        return self


class Sibling(Statement):
    """Two people were siblings: said by a source, or derived from what sources say of their parents (and then less
    certain: see `derived.py`)"""

    # "Pippin of Italy and Louis the Pious, siblings"
    _meta = Document.Meta(label_template='{people|join(" and ")}, siblings[, {date}]')
    _compare_meta = CompareMeta(identifying=["people"])

    text: Annotated[str, MinLen(5)] | None = None
    date: Date | None = None
    # (how sure the source is of each of the two, on the relation)
    people: Annotated[
        list[ViaEdge[Person, Certainty]],
        MinLen(2),
        MaxLen(2),
        involves(reverse_name="sibling_in"),
    ]


class Birth(Statement, SingleDateable):
    """Someone was born (once: an exact date, a range, or not known). Nothing of them can be before it: a denied
    statement of them that is earlier is suggested to be impossible ("How expected was it?")"""

    # "Pippin of Italy born, 777"
    _meta = Document.Meta(label_template="{born} born[, {date}]")
    # (`pangloss-library`'s guard of feasibility: a statement of the person born that is before this, under every
    # reading of the dates, is impossible; only an asserted birth counts, and nothing counts years from it)
    _expectation_meta = ExpectationMeta(
        excludes=[Excludes(entity="born", when="before")]
    )

    born: Annotated[Person, involves(reverse_name="birth_in")]


class Death(Statement, SingleDateable):
    """Someone died. Nothing of them can be after it: a denied statement of them that is later is suggested to be
    impossible ("How expected was it?")"""

    # "Hadrian I died, 25 December 795"
    _meta = Document.Meta(label_template="{died} died[, {date}]")
    # (the guard of feasibility: a statement of the person who died that is after this, under every reading of the
    # dates, is impossible; one that may be after it, by some readings, is "possible")
    _expectation_meta = ExpectationMeta(
        excludes=[Excludes(entity="died", when="after")]
    )
    _compare_meta = CompareMeta(
        identifying=["died", "places", "involves"], once_per="involves"
    )

    died: Annotated[Person, involves(reverse_name="death_in")]


class Childhood(Statement, PeriodDateable):
    """Someone was a child, from birth to a coming of age: a child holds no office, commends themselves to no one and
    gives no orders, so a denied statement of one of these while it lasts is suggested to be impossible"""

    # "Childhood of Louis the Pious, 778–791"
    _meta = Document.Meta(label_template="Childhood of {child}[, {date}]")
    _expectation_meta = ExpectationMeta(
        excludes=[
            Excludes(
                entity="child",
                when="during",
                what=["HoldingOffice", "Commendation", "Order"],
            )
        ]
    )

    child: Annotated[Person, involves(reverse_name="childhood_in")]


class Illness(Statement):
    """Someone was ill: what a member of a group was expected to do and did not is then excused"""

    # "Pippin the Hunchback ill, 792"
    _meta = Document.Meta(label_template="{ill} ill[, {date}]")

    ill: Annotated[Person, involves(reverse_name="illness_in")]
    diagnosis: WithCertainty[str]
    """What the source calls the illness ("febris"), and how sure it is of it"""


class HoldingOffice(Statement, PeriodDateable):
    """Someone held an office, from a start to an end"""

    # "Wido, Count of the Breton March, 799–802"
    _meta = Document.Meta(label_template="{holder}, {office}[, {date}]")
    _compare_meta = CompareMeta(identifying=["holder", "office"])

    holder: Annotated[Person, involves(reverse_name="held_office")]
    office: Annotated[Office, RelationConfig(reverse_name="held_by")]


class Commendation(Statement):
    """Someone commended themselves to a lord, and became his man: the lord has authority over him (`LordOf`, in
    `derived.py`), so an order from the lord to the man was the more likely carried out"""

    # "Tassilo III commended himself to Pippin III, 757"
    _meta = Document.Meta(
        label_template="{vassal} commended himself to {lord}[, {date}]"
    )
    _compare_meta = CompareMeta(identifying=["vassal", "lord"])

    vassal: Annotated[Person, involves(reverse_name="commended_self")]
    lord: Annotated[Person, RelationConfig(reverse_name="received_commendation")]


class Partition(Statement):
    """A ruler divided a realm among heirs, each with a share: the shares add up to 100 (`Divisio regnorum`, 806)"""

    # "Charlemagne divided the realm among 3 heirs, from Charles the Younger to Louis the Pious"
    _meta = Document.Meta(
        label_template='{divided_by} divided {realm|default("the realm")} among {heirs|count} heirs'
        "[, from {heirs|first} to {heirs|last}]"
    )
    _compare_meta = CompareMeta(identifying=["divided_by"], once_per="divided_by")

    divided_by: Annotated[Person, involves(reverse_name="divided")]
    realm: str | None = None
    # (each heir's share is on the relation: the sliders of the form give way to each other, to keep 100)
    heirs: Annotated[
        list[ViaEdge[Person, Share]],
        MinLen(1),
        SumsTo("percent"),
        RelationConfig(reverse_name="heir_in"),
    ]


class PresenceAt(Statement):
    """Someone was at a place"""

    _meta = Document.Meta(label_template="{present} at {at}[, {date}]")

    present: Annotated[Person, involves(reverse_name="present_in")]
    at: Annotated[Place, RelationConfig(reverse_name="presence_in")]


class Coronation(Statement, Fulfils[PresenceAt]):
    """Someone was crowned, by someone or not said: also a `PresenceAt`, of who was crowned where it was done (when a
    place is given, the node is found as a presence too)"""

    # "Charlemagne crowned emperor by Leo III" (or, with no one named, the second; the title in lower case)
    _meta = Document.Meta(
        label_template=LabelTemplate(
            "{crowned} crowned {title|lower} by {crowned_by}",
            "{crowned} crowned {title|lower}",
        )
    )
    _compare_meta = CompareMeta(identifying=["crowned"], values=["title"])

    crowned: Annotated[
        Person,
        RelationConfig(
            reverse_name="crowned_in",
            subclasses_parent_fields=[
                FieldSubclassing("involves", field_on_model=Statement),
                FieldSubclassing("present", field_on_model=PresenceAt),
            ],
        ),
    ]
    crowned_by: Annotated[
        Person | None, RelationConfig(reverse_name="performed_coronation")
    ] = None
    title: str


class Order(Statement):
    """Someone ordered something to be done (or forbade it, or allowed it): *something else*, which is a statement
    of its own, said in a subjunctive space, because it was wished, and not necessarily done"""

    # "Order from Charlemagne to Wido: Wido gave 3 × horse to Grimoald, 799" (or "...: not: ...")
    # (`use_in_semantic_space_label=False`: the trail of what is inside the order names the space, not the order)
    _meta = Document.Meta(
        label_template="Order from {ordered_by} to {ordered_to}[, {date}][: {thing_ordered}]",
        use_in_semantic_space_label=False,
    )
    # (compared as a statement by who gave the order and who received it; what was ordered is compared with what
    # was done, by the `Attribution` of `thing_ordered`)
    _compare_meta = CompareMeta(identifying=["ordered_by", "ordered_to"], recurs=True)

    ordered_by: Annotated[Who, involves(reverse_name="ordered")]
    # Who received the order: the one who is to do what is ordered, so it is given to what is ordered (in the
    # subjunctive space) that does not say otherwise: who gives, in a transfer, or who orders, in an order passed on
    ordered_to: Annotated[Who, RelationConfig(reverse_name="received_order")]
    # (`Attribution`: whose order it is, and whom it is addressed to, for comparison: what was done is held against
    # what was ordered, by whom and after when; the date of the order is when it was given)
    thing_ordered: Annotated[
        PositiveSubjunctive[Statement]
        | NegativeSubjunctive[Statement]
        | Permitted[Statement],
        Attribution(by="ordered_by", to="ordered_to"),
        RelationConfig(
            bind_to_child_field=[
                FieldBinding(
                    bound_field="ordered_to", child_fields=["given_by", "ordered_by"]
                )
            ]
        ),
    ]


class Confirmation(Statement):
    """A ruler confirmed what was done before: a grant made by his father, confirmed by charter"""

    # "Louis the Pious confirmed: Pippin III granted land to Saint-Denis"
    _meta = Document.Meta(
        label_template="{confirmed_by} confirmed[: {thing_confirmed}]"
    )
    _compare_meta = CompareMeta(identifying=["confirmed_by"], recurs=True)

    confirmed_by: Annotated[Agent, involves(reverse_name="confirmed")]
    # (what was confirmed is answered by what was done before the confirmation: `Confirmed`, `orientation="before"`)
    thing_confirmed: Annotated[Confirmed[Statement], Attribution(by="confirmed_by")]


# ---------------------------------------------------------------------------
# Semantic spaces and conjunctions
# ---------------------------------------------------------------------------


class PositiveSubjunctive[T](SemanticSpace[T]):
    """It was wished that this should happen (it did not necessarily)"""

    _interface_meta = InterfaceMeta(colour="green")
    # (a command: it must be so, by order; neither asserted nor denied, and prescribing what it holds, so what was done
    # is compared with it as what came of an order: carried out, otherwise, not)
    _meta = SemanticSpace.Meta(logical=Modal("necessity", "command"), fit="prescribes")


class NegativeSubjunctive[T](SemanticSpace[T]):
    """It was wished that this should *not* happen (and it did not necessarily not)"""

    _interface_meta = InterfaceMeta(colour="orange")
    # (a command that it must not be so: a prohibition, breached or complied with; of one statement only, as a "not")
    _meta = SemanticSpace.Meta(
        label_template='not: {contents|join("; ")}',
        logical=Modal("necessity", "command", of_not=True),
        fit="prescribes",
    )


class Permitted[T](SemanticSpace[T]):
    """It was allowed: it may be done (and was not necessarily)"""

    _interface_meta = InterfaceMeta(colour="lime")
    # (a permission: a possibility by command, prescribing what it holds. What was done is compared with it as a
    # permission used)
    _meta = SemanticSpace.Meta(
        label_template='may: {contents|join("; ")}',
        logical=Modal("possibility", "command"),
        fit="prescribes",
    )


class Confirmed[T](SemanticSpace[T]):
    """What a confirmation confirms: done before, and now made fast"""

    _interface_meta = InterfaceMeta(colour="teal")
    _meta = SemanticSpace.Meta(
        label_template='{contents|join("; ")}',
        logical=Modal("necessity", "confirmation"),
        fit="prescribes",
    )
    # (what answers it is what was done before it was confirmed, not after, as of an order)
    _compare_meta = CompareMeta(orientation="before")


class Negative[T](SemanticSpace[T]):
    """It is *not* the case that..."""

    _interface_meta = InterfaceMeta(colour="rose")
    # (a "not": what it holds is denied, one statement only. Against what another source asserts, a contradiction)
    _meta = SemanticSpace.Meta(
        label_template='not: {contents|join("; ")}', logical="not"
    )
    # (the structural network of similarity, the graph part of `pangloss-fastrp`, ends the chain from the factoid at
    # it: the denied statement keeps its joins to the people in it, so that comparison can still find it near what it
    # denies. A network of what the sources say happened leaves it out by the walk: the part `actual`)
    _fastrp_meta = FastRPMeta(stop=True)


class Hypothetical[T](SemanticSpace[T]):
    """The source says it might have been so..."""

    _interface_meta = InterfaceMeta(colour="yellow")
    # (it may have been so: neither asserted nor denied, leaning for it. Compared, as "might have": against an
    # assertion, support; against a denial, tension)
    _meta = SemanticSpace.Meta(
        label_template='perhaps: {contents|join("; ")}',
        logical=Modal("possibility", "epistemic"),
        degree="possible",
    )
    # (derived from, and the space is in the context of what is derived: a supposition is not said plainly)
    _derived_meta = DerivedMeta(derivation="qualify")

    # (how likely the source makes it, where it says: "very likely", "hardly")
    how_likely: Annotated[DegreeStep | None, Degree()] = None


class Known[T](SemanticSpace[T]):
    """It is known (the source says it as known to all): asserted, and said so"""

    _interface_meta = InterfaceMeta(colour="sky")
    _meta = SemanticSpace.Meta(
        label_template='known: {contents|join("; ")}', veridical=1
    )


class Vision[T](SemanticSpace[T]):
    """What someone saw in a vision or a dream (Wetti's vision of Charlemagne in torment): told, neither asserted nor
    denied, and of another world"""

    _interface_meta = InterfaceMeta(colour="violet")
    _meta = SemanticSpace.Meta(label_template='in a vision: {contents|join("; ")}')
    # (not compared with what happened, and nothing is derived from it, unless a rule says so: `derived.py`)
    _compare_meta = CompareMeta(compared=False)
    _derived_meta = DerivedMeta(derivation="block")


class Causes[TCause, TResult](Conjunction):
    """One thing led to another"""

    _meta = Conjunction.Meta(label_template="{cause} → {result}")

    cause: TCause
    result: TResult


# ---------------------------------------------------------------------------
# Objects
# ---------------------------------------------------------------------------


class PhysicalObject(Entity):
    """Any physical object"""


class Book(PhysicalObject, ZoteroBacked):
    """A book. It may be a Zotero item: no Zotero type is claimed, so an item comes in as a `ZoteroObject`, and a
    person makes it a `Book` by hand (or makes a `Book` and links it to an item)"""

    _meta = Entity.Meta(create_with_id=True, create_on_reference=True, accept_url_as_id=True)


class Artwork(PhysicalObject):
    """Any artwork object"""


class Painting(Artwork):
    """A painting"""


class CreationOfPhysicalObject(Statement):
    _meta = Document.Meta(label_template="{created_by} made {object_created}[, {date}]")
    # (compared once for each thing made: two that say who made one thing are of one making, and disagree if they
    # name two makers. Inherited by the narrower creations, where `artwork_created` and `painting_created` count as
    # `object_created`)
    _compare_meta = CompareMeta(
        identifying=["object_created"], once_per="object_created"
    )

    created_by: Annotated[Person, involves()]
    object_created: PhysicalObject


class CreationOfArtwork(CreationOfPhysicalObject):
    _meta = Document.Meta(
        label_template="{created_by} made {artwork_created}[, {date}]"
    )

    artwork_created: Annotated[
        Artwork,
        RelationConfig(
            subclasses_parent_fields=[
                FieldSubclassing(
                    field_name="object_created", field_on_model=CreationOfPhysicalObject
                )
            ]
        ),
    ]


class CreationOfPainting(CreationOfArtwork):
    _meta = Document.Meta(
        label_template="{created_by} painted {painting_created}[, {date}]"
    )

    painting_created: Annotated[
        Painting,
        RelationConfig(
            subclasses_parent_fields=[
                FieldSubclassing(
                    field_name="artwork_created", field_on_model=CreationOfArtwork
                )
            ]
        ),
    ]


# ---------------------------------------------------------------------------
# Factoids
# ---------------------------------------------------------------------------


class AbstractFactoid(Document):
    """A set of statements: what a source says (`Factoid`), or what follows from what sources say
    (`DerivedFactoid`). A list or a search of this class has both"""

    _meta = Document.Meta(abstract=True)


class Factoid(AbstractFactoid, HasNote):
    """What a source says, at a page: a set of statements"""

    # (checked by another user before it is published; the unreconciled mentions offered to be reconciled together
    # with one of a factoid's are those of the factoids of the same source)
    _review_meta = ReviewMeta(reviewable=True, reconcile_together=("source",))
    _interface_meta = InterfaceMeta(colour="orange", nav_section="Factoids")
    # "Annales regni Francorum, s.a. 800: Meeting by Charlemagne...; not: Grimoald gave..." (lists cut it short)
    # (`cited_with`: the source is part of what is cited when one of its statements is, so a change of it is a
    # change to each statement that another factoid cites)
    # (`ground`: what a factoid holds outside any space is its source's claim, not the record: two factoids of two
    # sources that disagree are two claims, and comparison says "according to" each source)
    _meta = Document.Meta(
        label_template='{source}[: {statements|join("; ")}]',
        cited_with=["source"],
        ground=Ground(by="source"),
    )

    source: AtPage[Source | ZoteroBacked]
    # (`SameEntity[Person]`: the source says two people are one, or, in `Negative`, that they are not; a person's
    # page lists what they are said to be the same as, and the two can be merged from there)
    statements: list[
        Statement
        | SameEntity[Person]
        | SamePerson
        | Negative[Statement | SameEntity[Person] | SamePerson]
        | Hypothetical[Statement | SameEntity[Person] | SamePerson]
        | Known[Statement | SameEntity[Person] | SamePerson]
        | Vision[Statement]
        | Causes[Statement, Statement]
    ]


class DerivedFactoid(AbstractFactoid, DerivedDocument):
    """What follows from what factoids say: written by a rule (`derived.py`), never by hand. It follows its sources:
    made when the rule first holds, changed and deleted with them, published when they all are. Someone who wants to
    say it themselves makes it a `Factoid` of their own (the class it shares a parent with), and gives it a source"""

    _interface_meta = InterfaceMeta(colour="amber")
    # (no ground of its own: a document's default, a claim of no one in particular. Whose each part is, is said by the
    # factoids it rests on, and derived walks each of them from its own ground)
    _meta = Document.Meta(label_template='Derived[: {statements|join("; ")}]')
    # (at most 500 from one factoid, and a person may make one a `Factoid` of their own)
    _derived_document_meta = DerivedDocumentMeta(max_per_seed=500, converts_to=Factoid)

    # (written by the worker: the factoids its derivation rests on. `DerivedFrom` cites without protecting, so a
    # source can still be changed and deleted, and this follows)
    sources: list[DerivedFrom[Factoid]]
    statements: list[Statement]


class ResearchNote(Document):
    """A note of the editors' about anything in the database, and the sources it rests on: not a claim of a source,
    so not reviewed, not exported, with no label needed"""

    _meta = Document.Meta(require_label=False, global_search=False)
    # (its own list page, the notes as cards with the start of their text, and item page, the text as prose: both in
    # the demo's interface module, `demo_app/interface/`)
    _interface_meta = InterfaceMeta(
        nav_section="Research",
        list_page="demo_app:NoteList",
        item_page="demo_app:NotePage",
    )
    # (private: left out of the RDF export; and out of similarity, by `VECTORS_EXCLUDE` in the settings)
    _rdf_meta = RDFMeta(exclude=True)

    text: Annotated[str, MinLen(1)]
    # (a note is about the entity as it was: if it is merged into another, the note still names the one it was about)
    about: Annotated[list[Person | Group | Place | Source], KeepOnMerge()]
    cites: list[AtPage[Source | ZoteroBacked]]


class StatementJudgement(EventJudgement):
    """What a person says of two statements: one event told alike or otherwise, two events, or what came of an order"""

    # (made on the page of the two side by side; never changed: a new one is a change of mind, and the newest decides)

    # (`pangloss-compare`: the statements cited, not copied. Of an order and what came of it, the statement ordered
    # in `statement`)
    statement: Cites[Statement]
    other: Cites[Statement]


class NegativeExpectation(Expectation):
    """How much a statement that a source denies was to be expected otherwise (or how likely one that was ordered was
    carried out), as a person judges it: "Grimoald was never among the Franks", when the Lorsch annals have him in
    their army"""

    # (`pangloss-library`: the statement cited, not copied, and the statements the judgement rests on; it may be
    # edited, and its history kept)
    statement: Cites[Statement]
    grounds: list[Cites[Statement]]
