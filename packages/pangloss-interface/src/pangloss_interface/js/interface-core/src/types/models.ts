/**
 * The definitions of the models, as exported by `pangloss_models.export.export_models()`
 * (see its docstring for what each means). A file generated from the models of a
 * project has them as a `ModelDefinitions`, and says what to show, and how, everywhere.
 *
 * `name` is the Python name of a field, and `key` the name in the JSON of the API.
 */

/** How a value is stored (`pangloss_models.literals`): a `uuid`, a URL or a path is a `str` with a `format` */
export type ScalarTypeName =
  | "str"
  | "int"
  | "float"
  | "bool"
  | "decimal"
  | "date"
  | "datetime"
  | "time"
  | "duration";

/** What a stored text means, beyond being text; a date, a time or a number has none */
export type ScalarFormat =
  | "uuid"
  | "url"
  | "email"
  | "ip"
  | "ip-network"
  | "ip-interface"
  | "path"
  | "regex"
  | "fraction"
  | "bytes"
  | (string & {});

export type FieldType =
  | { type: ScalarTypeName; format?: ScalarFormat }
  | { type: "enum"; enum: string }
  | { type: "typedDict"; fields: Record<string, FieldType> }
  | { type: "list"; item: FieldType; unique?: boolean; length?: number }
  | { type: "literal"; values: (string | number | boolean | null)[] }
  | { type: "unknown"; repr: string };

/** A constraint of the field, such as `{ name: "Ge", ge: 0 }` or `{ name: "MaxLen", max_length: 10 }` */
export interface Validator {
  name: string;
  [argument: string]: unknown;
}

export interface FieldBase {
  name: string;
  key: string;
  description: string | null;
  dbField: boolean;
  /** The server works it out and keeps it up to date (`Computed()`): read with the item, never sent. Such a field is `readOnly` too */
  computed?: boolean;
  /** Kept up to date by something other than a person (`Protection`, or the server: `computed`): a form does not show it (the item's page does) */
  readOnly: boolean;
  /** May not be left out */
  required: boolean;
  nullable: boolean;
}

export interface LiteralField extends FieldBase {
  kind: "literal";
  type: FieldType;
  validators: Validator[];
  /** How the interface edits it (`Slider`, with its `step`) */
  markers?: FieldMarker[];
  /** The value the class declares for it when it is left out (`year: int = 0`), or null for none */
  default?: unknown;
}

export interface ListField extends FieldBase {
  kind: "list";
  item: FieldType;
  /** The list's own (`MinLen`, `MaxLen`; `Unique` for a set) */
  validators: Validator[];
  itemValidators: Validator[];
  /** What the field is annotated with that says something of it (`Searchable()`: `searchable`, `of`); only if it has any */
  markers?: FieldMarker[];
  default?: unknown;
}

/** A value of the type parameter of a generic model */
export interface TypeVarField extends FieldBase {
  kind: "typeVar";
  typeVar: string;
}

export interface AnnotatedValueField extends FieldBase {
  kind: "annotatedValue";
  model: string;
  valueType: FieldType | null;
  /** A list of them (`list[WithCertainty[str]]`) */
  many?: boolean;
}

export interface EmbeddedField extends FieldBase {
  kind: "embedded";
  model: string | null;
  /** The (concrete) models that it can be */
  types: string[];
  /** What the field is annotated with that the server applies to the value (`SortDefault`), and what each says of itself */
  markers?: FieldMarker[];
}

/** A marker of a field: its name, and what it says of itself (`SortDefault` has `sortBy`, `Slider` may have `step`) */
export interface FieldMarker {
  name: string;
  [argument: string]: unknown;
}

export interface ParameterOptions {
  typeVar: string;
  options: RelationOption[];
}

export type RelationOption =
  | {
      kind: "document" | "entity";
      type: string;
      edgeModel: string | null;
      /**
       * (a document) The entity types of the relation that it may be given in place of: a stand-in, such as an
       * `Unreconciled` of `pangloss_review` where a `Person` goes. Absent for a document the relation is declared to take
       */
      standsInFor?: string[];
      /**
       * (a citation, `Cites[T]`: `type` is `PGCitation`) The document classes that may be cited, each with its
       * subclasses. Absent for a document the relation contains
       */
      cites?: string[];
      /**
       * `false` for a citation that does not protect what it cites (`type` is `PGUnprotectedCitation`: a derived
       * document's sources). Absent for one that does
       */
      protects?: boolean;
    }
  | { kind: "typeVar"; name: string; edgeModel: string | null }
  | {
      kind: "semanticSpace" | "conjunction" | "reifiedRelation" | "reifiedRelationDocument";
      type: string;
      edgeModel: string | null;
      params: Record<string, ParameterOptions>;
    }
  | { kind: "unknown"; type: string };

export interface RelationField extends FieldBase {
  kind: "relation";
  /** A list of related, rather than one */
  many: boolean;
  reverseName: string;
  /** What it can relate to */
  options: RelationOption[];
  validators: Validator[];
  /** The fields of its ancestors that it stands for (`subclasses_parent_fields`), directly or through another, by name */
  subclasses: string[];
  /** The reified relation that an entity found by searching is put in (`default_reified_type`), if any */
  defaultReifiedType?: string | null;
  /** The fields of the model given to fields of what it holds, where they are not set (`bind_to_child_field`) */
  bindings?: FieldBindingDefinition[];
  /**
   * What the relation is annotated with that says something of it (`KeepOnMerge()`: `keepOnMerge`; the library's
   * `IdentityClaim()`: `identityClaim` too). Absent where there is none
   */
  markers?: FieldMarker[];
  /** (a relation that holds a semantic space) Whose the space is, `Attribution(by=..., to=...)`. Absent where there is none */
  attribution?: FieldAttribution;
}

/** The fields of the model that say whose a space is: `by` whose attitude or act, `to` whom it is addressed to */
export interface FieldAttribution {
  by: CompanionField | null;
  to: CompanionField | null;
}

/** A field of a model given to fields of what one of its relations holds (`FieldBinding`), by key */
export interface FieldBindingDefinition {
  boundField: string;
  childFields: string[];
  /** Only items of these types are given it (none: any) */
  allowedTypes: string[];
  excludedTypes: string[];
  /** It is changed on the way (a converter), which only the server can do: the interface does not copy it */
  converted: boolean;
}

export interface UnknownField extends FieldBase {
  kind: "unknown";
}

export type FieldDefinition =
  | LiteralField
  | ListField
  | TypeVarField
  | AnnotatedValueField
  | EmbeddedField
  | RelationField
  | UnknownField;

export type ModelKind =
  | "Document"
  | "Entity"
  | "Embedded"
  | "ReifiedRelation"
  | "ReifiedRelationDocument"
  | "Conjunction"
  | "SemanticSpace"
  | "AnnotatedValue"
  | "EdgeModel";

export interface IncomingRelation {
  /** The name of the field in the JSON (as `name`) */
  name: string;
  key: string;
  sources: { model: string; field: string; viaReified: boolean }[];
}

/** The base colours of Tailwind, except black and white (the same list as `COLOURS` in pangloss_interface.meta) */
export type Colour =
  | "slate"
  | "gray"
  | "zinc"
  | "neutral"
  | "stone"
  | "mauve"
  | "olive"
  | "mist"
  | "taupe"
  | "red"
  | "orange"
  | "amber"
  | "yellow"
  | "lime"
  | "green"
  | "emerald"
  | "teal"
  | "cyan"
  | "sky"
  | "blue"
  | "indigo"
  | "violet"
  | "purple"
  | "fuchsia"
  | "pink"
  | "rose";

/** What a space class says of what it holds, from its own options (`spaceKind`): its band has a colour by it */
export type SpaceKind =
  | "denies"
  | "forbids"
  | "prescribes"
  | "necessity"
  | "possibility"
  | "asserts"
  | "plain";

/** What the model said about how it is shown: `_interface_meta = InterfaceMeta(...)` */
export interface InterfaceMeta {
  /** (without one: blue for entities, green for documents, a colour by its kind for a semantic space: `spaceColour`) */
  colour: Colour | null;
  /** The section of the navigation bar the type is listed under, if not Entities or Documents (resolved through the parents) */
  navSection?: string | null;
  /** The component of an interface module for the page of the list of the type (resolved through the parents) */
  listPage: ComponentReference | null;
  itemPage: ComponentReference | null;
  /** A card that shows an item where it is part of something else */
  viewCard: ComponentReference | null;
  editCard: ComponentReference | null;
  /**
   * (a ReifiedRelation or a Conjunction) Whether the item page shows it folded into the one thing it holds:
   * `true` by the built-in rule, the same with conditions (`Collapse(...)`), or a rule in `collapseRules` of an
   * interface module (implementation_docs/interface-features.md)
   */
  collapse?: true | CollapseConditions | ComponentReference | null;
  /**
   * (a ReifiedRelation or a SemanticSpace) Shown without its head bar, only what it holds and its own fields, where
   * it is the only thing a field can hold, one of it, and must (`headlessIn`). In the view and the form; the view
   * keeps a space's band and its colour
   */
  headless?: true | null;
  /** The keys of fields its forms do not show (the item's page does): `InterfaceMeta(hide_on_forms=...)` */
  hideOnForms?: string[] | null;
  /** The list page shows at first only what something refers to, with a button for all of it, and how many things refer to each */
  listUsedOnly?: true | null;
}

/** `Collapse(...)` in Python: conditions on top of the built-in rule, by the keys of fields */
export interface CollapseConditions {
  /** These, filled, show it whole */
  blocking: string[];
  /** These are not shown beside what it holds when it is folded (and do not stop it, whatever they hold) */
  hidden: string[];
  /** Each of these must hold one of its values */
  when: Record<string, (string | number | boolean | null)[]>;
}

/** `"app:Name"` in Python: a key of `components` in the manifest of the interface module of an app */
export interface ComponentReference {
  module: string;
  name: string;
}

/** Where an app puts a type in the navigation bar (`NavModel`) */
export interface NavModelEntry {
  label: string | null;
  /** The UI translation slot of the label (the label as written is its default-language text) */
  labelSlot: string;
  section: string | null;
  order: number | null;
  hidden: boolean;
}

/** Any other link in the bar (`NavLink`) */
export interface NavLinkEntry {
  label: string;
  labelSlot: string;
  href: string;
  section: string | null;
  order: number | null;
  external: boolean;
  requiresLogin: boolean;
}

/** The apps' `InterfaceConfig`s, merged (the later app wins) */
export interface NavConfig {
  /** The titles of the sections of the bar, in order */
  sections: string[];
  models: Record<string, NavModelEntry>;
  links: NavLinkEntry[];
}

export interface ModelDefinition {
  name: string;
  kind: ModelKind;
  abstract: boolean;
  description: string | null;
  parent: string | null;
  /** This model and the models below it that are not abstract */
  concreteTypes: string[];
  typeParameters: string[];
  createWithId: boolean;
  /** Whether one can be made on its own (`create_directly`): if not, a document is only ever part of another */
  createDirectly: boolean;
  /**
   * `false` for a class that people do not write (something else makes and keeps its items: a derived document):
   * it is read, listed and searched as any other, and has no New, Edit or Delete. Absent for the others
   */
  writtenByPeople?: boolean;
  acceptUrlAsId: boolean;
  /** Whether "search everything" finds it (`global_search`) */
  globalSearch: boolean;
  /**
   * `true` for a class a search of which reads more text than labels: it, or a class below it, has a field marked
   * `Searchable()`, or is an entity that text is said of (`Searchable(of=...)`; implementation_docs/search-text.md).
   * Absent for the others
   */
  searchText?: boolean;
  requireLabel: boolean;
  /**
   * How its label is worked out from what it holds (`Meta(label_template=...)`, implementation_docs/label-templates.md):
   * templates tried in order, or a formatter of an interface module (`labelFormatters`) by `app:name`. None if absent
   */
  labelTemplate?: { alternatives: string[] } | { formatter: string };
  /**
   * Documents offered with a new one of this entity, and written with it if they are filled in
   * (`Entity.Meta(companions=...)`, implementation_docs/companion-documents.md). None if absent
   */
  companions?: CompanionDefinition[];
  /**
   * (a document) Its fields that are part of what is cited when one of its parts is (`Document.Meta(cited_with=[...])`,
   * implementation_docs/entity-identity.md part 3): a change of one is a change of each cited part. None if absent
   */
  citedWith?: CompanionField[];
  /** Whether a document of it is shown in the trail round what it holds (`contextPath`); off, it is left out */
  useInSemanticSpaceLabel: boolean;
  /**
   * (a semantic space: absent for any other kind) Whether what it holds is asserted (`1`), neither asserted nor
   * denied (`0`) or denied (`-1`), as it holds: set by the class, or what `logical` implies
   */
  veridical?: Veridical;
  /** (a semantic space) Whether what it holds describes the world or says how it is to be (an order, a wish) */
  fit?: SpaceFit;
  /** (a semantic space) Its logic, where it has one: a negation, or a modality. Null for none */
  logical?: SpaceLogical | null;
  /** (a semantic space) Whether it holds one item only, as it holds: set by the class, or what `logical` implies */
  unary?: boolean;
  /** (a semantic space) How far what it holds is taken to be so when nothing says otherwise. Null for none */
  degree?: DegreeStep | null;
  /**
   * (a document or an entity: absent for any other kind) Its ground, what it says as a head of what it holds outside
   * any semantic space, as it holds (`Document.Meta(ground=Ground(...))`, else asserted with its kind's standing)
   */
  ground?: GroundDefinition;
  fields: FieldDefinition[];
  incoming: IncomingRelation[];
  /** The traits it has, by name (`Dateable`...): what kind of thing it is, without reading its fields (none if absent) */
  traits?: string[];
  /**
   * Those of its traits that mean something as a class (`SemanticTrait`, `SemanticNonHeritableTrait`, or a trait below
   * one: `Agent`, "a person or a group"), which a package may give a meaning of its own (none if absent)
   */
  semanticTraits?: string[];
  /** (from the interface's `_interface_meta`; null for a model that sets none, nor its parents) */
  interfaceMeta: InterfaceMeta | null;
  /**
   * What installed apps say of the class for their interface modules (`hooks.definition_extras`), by keys they choose
   * (`compared`, of `pangloss_compare`). Absent where none says anything; core reads none of it
   */
  extras?: Readonly<Record<string, unknown>>;
  /**
   * `false` for a class whose items are never changed once made (`hooks.not_updated`: a judgement of
   * `pangloss_compare`): its page offers no Edit. Absent for the others
   */
  updatable?: boolean;
  /** `true` for a class given in the place of an entity (`hooks.stand_ins`): never an entity, nor on the way to one */
  standIn?: boolean;
  /** `true` for a class whose nodes hold a guess no person has confirmed (`hooks.unconfirmed`, a suggestion) */
  unconfirmed?: boolean;
}

/** Whether what a head holds can be contradicted by another claim, or is what claims are held against */
export type Standing = "claim" | "record";

/** The ground of a head class (`Ground` in Python, `export.export_ground`) */
export interface GroundDefinition {
  /** Asserted (`1`) or neither asserted nor denied (`0`): a ground does not deny */
  veridical: 1 | 0;
  fit: SpaceFit;
  /** Only with `veridical` 0. Null for none */
  degree: DegreeStep | null;
  /** The field of the class that says whose commitment it is (a factoid's source), or null */
  by: { name: string; key: string } | null;
  standing: Standing;
}

/** What a semantic space says of what it holds: asserted, neither, denied (`SemanticSpace.Meta(veridical=...)`) */
export type Veridical = 1 | 0 | -1;

/** What what a semantic space holds is for (`SemanticSpace.Meta(fit=...)`) */
export type SpaceFit = "describes" | "prescribes";

/** The degree of what a semantic space holds, in five steps (`DEGREE_STEPS` in Python) */
export type DegreeStep = "impossible" | "unlikely" | "possible" | "likely" | "expected";

/**
 * An entry of a node's path as the walk reads it (`schema/spaces.ts`): the API's `PathEntry` (`meta.path`), or one
 * built from a form's value, which has no id where the node is new
 */
export interface WalkEntry {
  /** `document`, `entity`, `space`, `reified`, `conjunction` or `embedded` (`pangloss_models.context.KINDS`) */
  kind: string;
  type: string;
  id?: string | null;
  /** The Python name of the field of this node that holds the next (a space holds what it says something of in `contents`) */
  field: string;
  /** (of a space) the degree entered on it, if one was */
  degree?: DegreeStep | string | null;
}

/** The logic of a semantic space (`SemanticSpace.Meta(logical=...)`): a "not", or a modality */
export type SpaceLogical = SpaceNot | SpaceModal;

/** `logical="not"` in Python */
export interface SpaceNot {
  not: true;
}

/**
 * `Modal(force, flavour, of_not=...)` in Python (not `Modal`, which is the dialog of the primitives): the flavour is
 * the project's own word
 */
export interface SpaceModal {
  force: "necessity" | "possibility";
  flavour: string;
  /** It is so of what it holds not being so: ordered that it not be */
  ofNot: boolean;
}

/** A field named by a companion: its Python name and its key in the JSON */
export interface CompanionField {
  name: string;
  key: string;
}

/** A document a companion holds already added, and its relation that the new entity is put in */
export interface CompanionPartDefinition {
  type: string;
  entityField: CompanionField;
  /** The wrappers the entity is put in, in that relation, outermost first (`InRole`); none: it holds it itself */
  through?: string[];
  /** The semantic space of the companion's field the part is held in, as its one content (`Negative`); none: itself */
  space?: string | null;
}

/** A field of the document the entity is made from (its head), copied into a field of the companion */
export interface CompanionCopy {
  field: CompanionField;
  to: CompanionField;
}

/** Where a companion is offered: in the form of a document (each list empty: any), or where there is none */
export type CompanionOffer = CompanionWithin | CompanionStandalone;

export interface CompanionWithin {
  kind: "within";
  /** The head of the document, by name, with the types below them */
  heads: string[];
  /** The relation the entity is made from, with those that stand for it */
  fields: { model: string; name: string; key: string }[];
  /** The type of the document that has the relation, with the types below them */
  holders: string[];
}

export interface CompanionStandalone {
  kind: "standalone";
}

/**
 * A document offered with a new entity: `document` with `parts` added to its `field`, or (without a field) the
 * document itself with the entity in its `entityField`
 */
export interface CompanionDefinition {
  name: string;
  document: string;
  field: CompanionField | null;
  parts: CompanionPartDefinition[];
  entityField: CompanionField | null;
  /** (without a field) The wrappers the entity is put in, in `entityField`, outermost first; none: it holds it itself */
  entityThrough?: string[];
  copies: CompanionCopy[];
  /** Any of them; none: everywhere */
  offered: CompanionOffer[];
}

export interface EnumDefinition {
  name: string;
  members: { name: string; value: string | number | boolean | null }[];
}

/** A field of a search pattern (`export_search_patterns`): the operators it takes, the type of its values, and
 * for a relation the classes it can point at */
export interface SearchFieldDefinition {
  operators: "text" | "compare" | "choice" | "items" | "relation";
  value?: FieldType;
  targets?: string[];
  /** (a relation) The edge models an edge of its way can have: what an item of its `via` can be (absent: none) */
  edges?: string[];
}

/** The search pattern of an edge model (`export_edge_patterns`): the fields an item of a relation's `via` can ask */
export interface EdgePatternDefinition {
  fields: Record<string, SearchFieldDefinition>;
}

/** The search pattern of a model: its fields, and what a search of it can be ordered by */
export interface SearchPatternDefinition {
  kind: "document" | "entity" | "embedded";
  fields: Record<string, SearchFieldDefinition>;
  orderBy: string[];
  /**
   * The keys an installed app adds to a `where` of the type whose value is a yes or a no (`$derived_document`): each a
   * filter of its own in the search form (absent: none)
   */
  flags?: string[];
  /**
   * (an entity) The keys an installed app adds whose value is an entity's id and which find others with it
   * (`$same_as`: those recorded as the same): offered beside the entities picked for a relation to the type (absent: none)
   */
  widens?: string[];
}

export interface ModelDefinitions {
  models: Record<string, ModelDefinition>;
  enums: Record<string, EnumDefinition>;
  /** (absent: made before there were search patterns) */
  searchPatterns?: Record<string, SearchPatternDefinition>;
  /** The patterns of the edge models, by name (absent: made before they were exported) */
  edgePatterns?: Record<string, EdgePatternDefinition>;
  /** The project's `PROJECT_NAME`, at the top of the navigation bar (absent: made before it was exported) */
  projectName?: string | null;
  /** (absent: nothing configured) */
  nav?: NavConfig;
  /**
   * What the interface modules add that the project does not use (`InterfaceConfig(disabled=...)`), as `app:key`: a
   * key of `consoleActions`, `newItemActions`, `newItemFields`, `itemSections`, `itemNotices` or `incomingViews` (absent: none)
   */
  disabled?: string[];
}
