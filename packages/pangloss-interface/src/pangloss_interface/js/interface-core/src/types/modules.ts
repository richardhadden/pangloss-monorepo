/**
 * Interface modules: the manifest an app's module exports, and the props of the components it
 * provides for a model's page or card. (implementation_docs/interface-modules-implementation.md)
 */
import type { Component } from "solid-js";
import type { JSX } from "@solidjs/web";
import type { EmbeddedField, ModelDefinition, ModelDefinitions, RelationOption } from "./models";
import type { Search } from "./components";

/** The four things a model can name a component for (`list_page` ... in Python) */
export type CustomSlot = "listPage" | "itemPage" | "viewCard" | "editCard";

export interface ListPageProps {
  /** The type in the address; may be a parent of what the model is */
  type: string;
  model: ModelDefinition;
  /** `?q=` and `?deep=` as the generic page reads them */
  search: Search;
  /** Writes them back to the address */
  onSearch: (search: Search) => void;
}

export interface ItemPageProps {
  /** The item's own type */
  type: string;
  id: string;
  /** The item as the API sends it (already read: the page's `preload` has fetched it) */
  item: Record<string, unknown>;
  model: ModelDefinition;
}

export interface ViewCardProps {
  /** The type of the item (its own, which can be a subtype of the list's) */
  type: string;
  id?: string;
  label: string;
  /** Where the card goes, if it is a link */
  href?: string;
  /** The semantic spaces the item is in, outermost first */
  spaces?: string[];
  /** The item's data, where the item is part of what is shown (an embedded item) */
  item?: Record<string, unknown>;
  /** Where it is shown */
  context: "result" | "reference" | "embedded" | "page";
  /** In a list (`context: "result"`): the keyboard has it selected. A card may draw that as it does being hovered */
  selected?: boolean;
  /**
   * In a list (`context: "result"`) that was searched: the words it was found by, where its label lacks a word of the
   * search (an alias, a name a document gives it; stored, folded). A card shows them as `foundByWords` and the slot
   * `found_by` say them (`found by "karolus"`), small and muted after the label, or not at all: the list draws nothing
   * for a card
   */
  foundBy?: readonly string[] | null;
  /**
   * (`context: "embedded"`) It is a part of another document shown in a list of what refers to the page's item (an
   * entity's page): it is there for what it says of that item, not as it is on its own document's page
   */
  incoming?: boolean;
}

/**
 * An embedded value in a form (a date, ...), under the menu of its types, or a document, reified relation or
 * conjunction that a relation holds (in place of its box): what the model's own editor is
 * given instead of the rows of its fields. `value` and `onChange` are the whole value; for its parts,
 * `path` is where it is in the form (`useItemForm().get/set`), and `ModelFields` (with `skip`) edits
 * any of its fields as the form would, an embedded one with its own editor again.
 */
export interface EditCardProps {
  /** The type of the value (chosen in the menu above the card) */
  type: string;
  model: ModelDefinition;
  /** The name of the field, for the labels of inputs */
  label: string;
  /** Where the value is in the form */
  path: (string | number)[];
  /** The field the value is in (its markers say what the server does when the value does not say) */
  field?: EmbeddedField;
  value: Record<string, unknown>;
  /**
   * Replaces the whole value (keep its `type`). To change one part, set it by its path instead: a
   * copy of `value` taken before an earlier change has been applied would undo that change.
   */
  onChange: (value: Record<string, unknown>) => void;
  /** (a document, reified relation or conjunction in a relation) Takes it out of the relation: the card draws the button for it, as it replaces the box that has one */
  onRemove?: () => void;
  /**
   * (a part in a relation) The published documents that cite it (`Cites[T]`), as the built-in block shows them in its
   * lock (`CitedLock`, which a card may draw too); empty when nothing does
   */
  cited?: { id: string; type: string; label: string; changed: boolean }[];
  /**
   * (a part in a relation) Why it cannot be removed, where it cannot: it is, or holds, something published documents
   * cite. `onRemove` is not given then; a card that cuts or moves the part itself should not either
   */
  locked?: string;
  /** (a document, reified relation or conjunction in a relation) The option of the relation that it was given for: what it stands in for, if it is a stand-in; a generic one's `params` say what its type variables may hold */
  option?: RelationOption;
}

export interface CustomProps {
  listPage: ListPageProps;
  itemPage: ItemPageProps;
  viewCard: ViewCardProps;
  editCard: EditCardProps;
}

/**
 * Whether a reified relation or a conjunction is shown folded into the one thing it holds (`InterfaceMeta(collapse=
 * "app:name")`): given the item as the API sends it, and its model. It is only asked when it holds exactly one.
 */
export type CollapseRule = (item: Record<string, unknown>, model: ModelDefinition) => boolean;

/**
 * What a component a module adds to the console of an item (`consoleActions`) is given. It decides itself whether
 * to show anything (a button, usually a `ConsoleButton`).
 */
export interface ConsoleActionProps {
  /** The item's own type */
  type: string;
  id: string;
  model: ModelDefinition;
  /** The item's page, or the form that edits it */
  page: "item" | "edit";
}

/**
 * The form of a new item, as a component a module adds to its console (`newItemActions`) or its fields
 * (`newItemFields`) is given it.
 */
export interface NewItemForm {
  /** The value at a path of the form (`["label"]`, `["writtenBy", 0]`) */
  get: (path: (string | number)[]) => unknown;
  /** Sets the value at a path, as a field of the form does */
  set: (path: (string | number)[], value: unknown) => void;
  /**
   * How Save sends the form from now on, instead of making a new item: given what would be sent (checked, as for a
   * create), it gives what was saved. `undefined` puts back the usual way. What it refuses is shown as a refused
   * create is.
   */
  sendBy: (
    sender: ((body: Record<string, unknown>) => Promise<{ id: string; type: string; label: string }>) | undefined,
  ) => void;
  /**
   * (the dialog of a relation's field only: on a new item's own page there is none) Takes an existing item in the
   * place of the one being made, as if it had been found in the field's search, and closes the dialog: what a module
   * that offers likely existing ones ("Did you mean…?") calls when one is chosen
   */
  use?: (item: { id: string; type: string; label: string }) => void;
  /**
   * (with `use`) Whether the field would take an existing item: of one of its types (or a class below one), and not
   * one it never offers (the item the form is of, say). One it would not take is not offered to `use`
   */
  usable?: (item: { id: string; type: string }) => boolean;
}

/**
 * What a component a module adds to the console of the form that makes a new item (`newItemActions`), or to its fields
 * (`newItemFields`), is given. It decides itself whether to show anything (usually a `ConsoleButton`, or a `FieldRow`).
 */
export interface NewItemActionProps {
  /** The type of what is made */
  type: string;
  model: ModelDefinition;
  form: NewItemForm;
}

/** What a row a module adds to the form that edits an item (`editItemFields`) is given: to show what the item holds */
export interface EditItemFieldProps {
  type: string;
  model: ModelDefinition;
  /** The value at a path of the form, as it was loaded or has been changed */
  get: (path: (string | number)[]) => unknown;
}

/**
 * What a component a module adds after the contents of an item's page (`itemSections`) is given. It decides itself
 * whether to show anything (a section, usually under a `SectionBar`). It is rendered in a `Loading` of its own (no
 * fallback), after what refers to the item: what it reads for itself it reads directly, with no boundary of its own.
 */
export interface ItemSectionProps {
  /** The item's own type */
  type: string;
  id: string;
  /** The item as the API sends it */
  item: Record<string, unknown>;
  model: ModelDefinition;
}

/**
 * What a component a module adds to the rows of a list (`resultMarks`) is given. It decides itself whether to show
 * anything, and draws something small: it is inside the row's link, at its right end, with its own space on the right.
 */
export interface ResultMarkProps {
  /** The item's own type */
  type: string;
  /** The item as the list sends it (`id`, `label`, `meta`, and the literal fields of the node) */
  item: Record<string, unknown>;
}

/** One item that refers to the item of the page, with the name of the field (as the page says it) it is in */
export interface IncomingEntry {
  key: string;
  name: string;
  item: Record<string, unknown>;
  /**
   * For one that refers not to the item of the page but to others shown with it (`IncomingViewState.include`): those
   * others, which a view is to name beside it (`SaidOf`)
   */
  of?: IncludedEntity[];
}

/** An entity whose incoming relations are shown with those of the item of the page */
export interface IncludedEntity {
  type: string;
  id: string;
  label: string;
}

/**
 * Another way of showing what refers to an item than by the field it is in (`incomingViews`): it takes some of it,
 * and shows that in a section of its own after the item's fields; the rest stays by field. A button the module adds to
 * the console (`consoleActions`) chooses it, with `useIncomingView()`, while the page offers it.
 */
export interface IncomingView {
  /** Whether it shows this item that refers to the item of the page (not loaded lazily: it is small) */
  takes: (item: Record<string, unknown>, definitions: ModelDefinitions) => boolean;
  /** Shows what it takes (given `IncomingViewProps`; loaded when it is first chosen) */
  component: ComponentLoader;
}

export interface IncomingViewProps {
  /** The item's own type */
  type: string;
  id: string;
  model: ModelDefinition;
  /** What it takes, in the order of the model's incoming fields */
  entries: IncomingEntry[];
}

/**
 * What a component a module adds beside a part of a document (`partActions`) is given: a document, a reified relation
 * or a conjunction nested in the item, on the item's page and in the form that edits it. It decides itself whether to
 * show anything (a small button, usually: by the part's type, and who is logged in).
 */
export interface PartActionProps {
  /** The type of the part */
  type: string;
  /** The part as the page has it: as the API sent it, or as the form holds it now */
  item: Record<string, unknown>;
  /** The item's page, or the form that edits it */
  page: "item" | "edit";
  /**
   * Where it is drawn: in the part's head bar, straight after its type and so at the other end from the buttons that
   * cut, copy and remove it (draw a button as tall as the bar, with words); in a line with what the part holds,
   * where it is shown without a head (collapsed to one line); or (in a form) first among the rows of the part's
   * fields: a row that shows what the form does not let be changed (draw it with `Row`). A component draws
   * nothing at a place it is not for
   */
  place: "bar" | "inline" | "body";
  /** (in a form) Whether the form holds changes that are not saved: what is done to the saved item waits for them */
  changed?: () => boolean;
  /**
   * (in a form) Put this in the place of the part, as an edit of the form like any other: it is saved with the rest,
   * and the form then holds a change. For what a person does to a part while working through the document
   */
  replace?: (next: Record<string, unknown>) => void;
  /**
   * (at `place: "body"`) The row of a form, to draw with: the name on the left, what is shown on the right. It is
   * given, not imported (`FieldRow`): a module that every reader loads must not bring the form's code with it
   */
  Row?: Component<{ name: string; children?: JSX.Element }>;
}

/** What `notOffered` is asked: of which item's form, and where in it the relation is */
export interface NotOfferedAsked {
  /** The API's client (core's `ApiClient`: what `useApi()` gives) */
  api: { get<T>(path: string, query?: Record<string, never>): Promise<T> };
  /** The item the form is of: its own type, its model and its id */
  type: string;
  model: ModelDefinition;
  id: string;
  /** Where the relation is in the form: the keys from the item down (`["hasType"]`, `["hasType", 0, "target"]`) */
  path: readonly (string | number)[];
}

/**
 * What a module says of the items another module lists on an item's page (`listLabels`): a label at the end of the
 * row of each item it has one for ("Similar", which `pangloss_vectors` draws, labelled by
 * `pangloss_compare` with each statement's relation to the page's). The module that draws a list names it, and asks
 * `useModules().listLabels(list, model)`; neither module knows of the other.
 */
export interface ListLabeller {
  /** The lists it labels, by the names the modules that draw them give them (`"similar"`) */
  lists: readonly string[];
  /**
   * Whether it says anything of what is listed on the page of an item of this model: asked first, as the page is
   * drawn (not loaded lazily: keep it small). Where it does not, nothing is fetched, asked or kept a place for
   */
  applies: (model: ModelDefinition) => boolean;
  /** The component that reads what it says (`ListLabelsProps`), drawn only in the browser, after the list: it draws
   *  nothing itself, and tells the list by `onRead` */
  component: ComponentLoader;
}

/** What a `ListLabeller`'s component is given */
export interface ListLabelsProps {
  /** The list it is drawn for (one of its `lists`) */
  list: string;
  /** The item of the page */
  type: string;
  id: string;
  model: ModelDefinition;
  /**
   * The item of the page as the API sends it, as a section is given it (`ItemSectionProps.item`): its `meta`, with
   * `meta.path` where it is nested in a document, says what holds it (a labeller that has nothing to say of an item
   * inside some semantic space need ask nothing)
   */
  item: Record<string, unknown>;
  /** What the list shows, in its order (each item's own type) */
  items: readonly { id: string; type: string }[];
  /**
   * Tells the list what it has read (again after each new read: another list, a login), or `undefined`: it has
   * nothing to say of this list, which is then drawn as without it. Called from an effect, never while rendering
   */
  onRead: (read: ListedLabels | undefined) => void;
}

/** What a `ListLabeller` says of a list */
export interface ListedLabels {
  /**
   * The id of the item of the page it was read for (`ListLabelsProps.id`, as it was when the read was asked for):
   * the list shows it only while it is of that item. (A link to another item's page gives the list's section new
   * props, and the read of the page before may be told after; while the page changes, what a component's props say
   * outside its computations may still be the page before's: take it from what was read)
   */
  of: string;
  /** The label of an item it has one for, drawn at the end of the item's row (where its arrival moves nothing) */
  label: (id: string) => JSX.Element | undefined;
}

/**
 * A control a module adds to the console of every list, which narrows the list (`listFilters`): the review status of
 * `pangloss_review`, who made or changed it of `pangloss_users`. What it sets is parameters of the list, which the
 * list page keeps in the address and sends with every read of the list, to the list's route and to the structured
 * search alike (so the API must take them in both, by these names).
 */
export interface ListFilterControl {
  /**
   * The parameters it sets, by the names the API takes them (`review_status`, `by`), which are their names in the
   * address too. Not one the list page has itself (`RESERVED_LIST_PARAMS`, in `schema`)
   */
  params: readonly string[];
  /** Only for someone logged in: for anyone else it is not drawn, its code not fetched, and its parameters in the address not sent */
  loggedIn?: boolean;
  /** The component that draws it (`ListFilterProps`), in the console's bar: buttons as tall as the bar (`ConsoleButton`) */
  component: ComponentLoader;
}

/** What a `ListFilterControl`'s component is given */
export interface ListFilterProps {
  /** The type the list is of */
  type: string;
  model: ModelDefinition;
  /** Its parameters that are set, as the address has them */
  values: Record<string, string | undefined>;
  /** Sets its parameters (`null` takes one out): the list is read again, from the top */
  set: (changes: Record<string, string | null>) => void;
}

/** What a loader gives: a module with a component as its default export */
export type ComponentLoader = () => Promise<{ default: Component<any> }>;

/**
 * A console action: its loader, or with `loggedIn`, one shown only to someone logged in, whose code no one else
 * fetches. The two are drawn apart in the console: a plain one is a way of seeing the item (a network, the item as
 * data, a timeline), and they are together at the left; one for someone logged in is something done to the item
 * (review, history, a merge), and they are together after a small space, before the console's own Delete and Edit.
 * With `applies`, only on the pages of the classes it says yes to (given the model of the item's own class, as the
 * export has it: what an app tells of a class through `extras`); on any other its code is not fetched and nothing of
 * it runs
 */
export type ConsoleAction =
  | ComponentLoader
  | { loggedIn?: true; load: ComponentLoader; applies?: (model: ModelDefinition) => boolean };

export interface ModuleRoute {
  /** (inside the interface; it comes before `/:type`, so it may not be the name of a model) */
  path: string;
  /** A key of `components` */
  component: string;
  /** Called to start what the page reads, as the routes of the application do */
  preload?: (args: { params: Record<string, string>; location: { query: Record<string, unknown> } }) => void;
}

/**
 * What an app's interface module provides (`defineModule`). Each key has its shape as a value in
 * `schema/moduleShape.ts` (`MODULE_SHAPE`), which `pangloss interface check` checks every manifest against: a key
 * added or changed here does not type-check until its shape there is too
 */
export interface ModuleManifest {
  /** The name of the Python app: checked */
  name: string;
  /** Other modules this one uses, by app name: they must be installed, with no cycles */
  requires?: string[];
  /** Every component a model or a route can name: each loaded when a page that uses it is */
  components: Record<string, ComponentLoader>;
  routes?: ModuleRoute[];
  /** The rules a model can name with `InterfaceMeta(collapse="app:name")` (not loaded lazily: they are small) */
  collapseRules?: Record<string, CollapseRule>;
  /**
   * What a model can name with `Formatter("app:name")` in its `label_template`: the text of an object in a label, as
   * the Python function of the same name gives it (not loaded lazily: they are small)
   */
  labelFormatters?: Record<string, (value: Record<string, unknown>) => string | undefined>;
  /**
   * Components for the console of every item page and of the form that edits an item, at its right, before the page's
   * own buttons (each loaded when the console is first shown)
   */
  consoleActions?: Record<string, ConsoleAction>;
  /**
   * A key of `consoleActions` that also links to the item's JSON: the console then has no View as JSON button of its
   * own (it keeps it if the project has disabled that action)
   */
  jsonLinkIn?: string;
  /**
   * Components for the console of the form that makes a new item, before its own buttons (`NewItemActionProps`: they
   * can fill the form in, and change how it is sent)
   */
  newItemActions?: Record<string, ComponentLoader>;
  /**
   * Components first among the fields of the form that makes a new item, on its page and in the dialog of a relation
   * (`NewItemActionProps`, as `newItemActions`): rows of the form, usually a `FieldRow`
   */
  newItemFields?: Record<string, ComponentLoader>;
  /** Components first among the fields of the form that edits an item (`EditItemFieldProps`): rows of the form's grid */
  editItemFields?: Record<string, ComponentLoader>;
  /** Components after the contents of every item's page, in the order of the modules (each loaded when first shown) */
  itemSections?: Record<string, ComponentLoader>;
  /**
   * Components before the contents of every item's page, under its heading (`ItemSectionProps`), in the order of the
   * modules: for what a reader should see first (a notice that the item is proposed to be merged). Each decides
   * itself whether to show anything, and most show nothing
   */
  itemNotices?: Record<string, ComponentLoader>;
  /**
   * Components at the right end of each row of a list (`ResultMarkProps`), in the order of the modules. Not loaded
   * lazily, as `collapseRules` are not: they are small, and every row of every list is drawn with them
   */
  resultMarks?: Record<string, Component<ResultMarkProps>>;
  /**
   * Components beside each part of a document, on the item's page and in the form (`PartActionProps`), in the order
   * of the modules. Not loaded lazily, as `resultMarks` are not: keep them small, and load what a click opens then
   */
  partActions?: Record<string, Component<PartActionProps>>;
  /** Other ways of showing what refers to an item (`IncomingView`): by its name `app:key` */
  incomingViews?: Record<string, IncomingView>;
  /** Where a person's name links to, for someone logged in (the first module that says; none, and it is not a link) */
  userHref?: (username: string) => string;
  /**
   * The entities that the search of a relation does not offer, on the form of an item that exists, beside the item
   * itself, which is never offered (`NotOfferedAsked`): their ids, or nothing where the module has nothing to say of
   * the field (it is asked of every relation of every form: answer at once, and fetch only where it has). A typology
   * leaves out, as the type of a type, what is above and below it. Asked in the browser, once for each field; until
   * it answers, and if it fails, nothing more is left out. What is not offered can still be sent: refusing that is
   * the server's
   */
  notOffered?: (asked: NotOfferedAsked) => Promise<string[]> | undefined;
  /** Labels of the items another module lists (`ListLabeller`): by name, in the order of the modules */
  listLabels?: Record<string, ListLabeller>;
  /** Controls in the console of every list that narrow the list (`ListFilterControl`), in the order of the modules */
  listFilters?: Record<string, ListFilterControl>;
  /**
   * Named places that one module offers and others fill, without core knowing of them: `{ admin: { Jobs: loader } }`
   * adds a part to the place `admin`, which the module that draws it reads with `useModules().slot("admin")`
   */
  slots?: Record<string, Record<string, ComponentLoader>>;
  /**
   * The named places this module draws (reads with `useModules().slot(name)`), which others fill through `slots`:
   * `["admin"]`. Core's own (`nav`) are not declared. `pangloss interface check` reports a part given to a place no
   * module declares, and a place two modules declare
   */
  places?: string[];
}
