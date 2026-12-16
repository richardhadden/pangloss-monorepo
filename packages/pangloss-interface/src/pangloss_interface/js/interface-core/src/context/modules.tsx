import { createContext, DEV, lazy, useContext } from "solid-js";
import type { Component, ParentProps } from "solid-js";
import { CORE_PLACES, findLoader, getModel, orderModules, RESERVED_LIST_PARAMS, slotOf } from "../schema";
import type {
  CollapseRule,
  ModelDefinitions,
  ComponentLoader,
  ComponentReference,
  ConsoleActionProps,
  CustomProps,
  CustomSlot,
  IncomingView,
  IncomingViewProps,
  ItemSectionProps,
  ListFilterProps,
  ListLabeller,
  ListLabelsProps,
  ModelDefinition,
  ModuleManifest,
  NotOfferedAsked,
  NewItemActionProps,
  PartActionProps,
  ResultMarkProps,
  EditItemFieldProps,
} from "../types";
import { useModels } from "./models";

interface ModulesValue {
  modules: ModuleManifest[];
  /** The component a model names for a slot (lazy; the same one each time), or undefined */
  custom<S extends CustomSlot>(type: string, slot: S): Component<CustomProps[S]> | undefined;
  /** The rule `InterfaceMeta(collapse="app:name")` names, or undefined */
  collapseRule(reference: ComponentReference): CollapseRule | undefined;
  /** The label formatter `Formatter("app:name")` names, or undefined */
  labelFormatter(name: string): ((value: Record<string, unknown>) => string | undefined) | undefined;
  /** What the modules add to the console of an item (`consoleActions`), in the order of the modules (lazy; the same each time) */
  consoleActions(): LoadedConsoleAction[];
  /** What the modules add to the console of the form that makes a new item (`newItemActions`), in order (lazy) */
  newItemActions(): Component<NewItemActionProps>[];
  /** What the modules add first among the fields of the form that makes a new item (`newItemFields`), in order */
  newItemFields(): Component<NewItemActionProps>[];
  /** What the modules add first among the fields of the form that edits an item (`editItemFields`), in order */
  editItemFields(): Component<EditItemFieldProps>[];
  /** What the modules add after the contents of an item's page (`itemSections`), in the order of the modules (lazy) */
  itemSections(): Component<ItemSectionProps>[];
  /** The same, as their loaders: for `ItemSections`, which waits for their code itself, in one boundary */
  itemSectionLoaders(): ComponentLoader[];
  /** What the modules add before the contents of an item's page (`itemNotices`), in the order of the modules (lazy) */
  itemNotices(): Component<ItemSectionProps>[];
  /** The same, as their loaders */
  itemNoticeLoaders(): ComponentLoader[];
  /** What the modules add at the right end of each row of a list (`resultMarks`), in the order of the modules */
  resultMarks(): Component<ResultMarkProps>[];
  /** What the modules add beside each part of a document (`partActions`), in the order of the modules */
  partActions(): Component<PartActionProps>[];
  /** Whether a console action of a module links to the item's JSON, so that the console need not (`jsonLinkIn`) */
  jsonLinkTaken(): boolean;
  /** Where a person's name links to, if a module has a page for it (`userHref`) */
  userHref(username: string): string | undefined;
  /** The ids the modules say a relation's search does not offer (`notOffered`), of them all; one that fails says none */
  notOffered(asked: NotOfferedAsked): Promise<string[]>;
  /** The parts modules add to a named place (`slots`), in the order of the modules (each lazy; the same each time) */
  slot(name: string): Component[];
  /**
   * What says something of the items the list `list` shows on the page of an item of `model` (`listLabels`: those
   * whose `lists` name it and that apply to the model), in the order of the modules: each by its name `app:key`, with
   * a component (lazy; the same each time) to draw in the browser. None: the list is drawn as it would be without
   * modules. One whose `applies` throws, or that lacks `lists`, `applies` or `component`, does not apply (said once
   * in the console)
   */
  listLabels(list: string, model: ModelDefinition | undefined): LoadedListLabeller[];
  /** The other ways of showing what refers to an item (`incomingViews`), by name `app:key` (each component lazy) */
  incomingViews(): LoadedIncomingView[];
  /**
   * The controls the modules add to the console of a list (`listFilters`), in the order of the modules, each with
   * its component made (lazy; the same each time). A parameter that is the list page's own, or that an earlier
   * control sets, is left out of a control's (said once in the console)
   */
  listFilters(): LoadedListFilter[];
  /**
   * Start loading the code the modules add to the page of an item of the type: the model's own page, the sections,
   * the views of what refers to it, and the cards of the models that have their own. A page calls it as it starts to read the item, so that the code is loaded
   * while the item is read: left to the first render that needs it, it was asked for only once the item had
   * come, and the server rendered the page in as many passes as there were things to wait for, one after another
   */
  preloadItemPage(type: string): void;
}

/** A `ListLabeller` of a module, by its name `app:key`, with its component made */
export interface LoadedListLabeller {
  name: string;
  component: Component<ListLabelsProps>;
}

/** A `ListFilterControl` of a module, by its name `app:key`, with its component made */
export interface LoadedListFilter {
  name: string;
  params: readonly string[];
  loggedIn: boolean;
  component: Component<ListFilterProps>;
}

/** A console action of a module, with its component made */
export interface LoadedConsoleAction {
  component: Component<ConsoleActionProps>;
  /** Only for someone logged in: for anyone else it is not shown, and its code is not fetched */
  loggedIn: boolean;
  /** Whether it is for an item of this class (absent: every class). For any other it is not shown, and its code is not fetched */
  applies?: (model: ModelDefinition) => boolean;
}

/** An `IncomingView` of a module, with its name and its component made */
export interface LoadedIncomingView {
  /** `app:key` */
  name: string;
  takes: IncomingView["takes"];
  component: Component<IncomingViewProps>;
}

// (without a provider there are no modules: a component of the library works in a test, or an application, that has none)
const NONE: ModulesValue = {
  modules: [],
  custom: () => undefined,
  collapseRule: () => undefined,
  labelFormatter: () => undefined,
  consoleActions: () => [],
  newItemActions: () => [],
  newItemFields: () => [],
  editItemFields: () => [],
  itemSections: () => [],
  itemSectionLoaders: () => [],
  itemNotices: () => [],
  itemNoticeLoaders: () => [],
  resultMarks: () => [],
  partActions: () => [],
  jsonLinkTaken: () => false,
  userHref: () => undefined,
  notOffered: async () => [],
  slot: () => [],
  listLabels: () => [],
  incomingViews: () => [],
  listFilters: () => [],
  preloadItemPage: () => {},
};
const ModulesContext = createContext<ModulesValue>(NONE);

/** Makes the interface modules of the installed apps available below (without it, none are) */
export function ModulesProvider(props: ParentProps<{ modules: readonly ModuleManifest[] }>) {
  const definitions = useModels();
  const modules = orderModules(props.modules);
  const made = new Map<string, Component<any>>();
  // (what the project leaves out: `InterfaceConfig(disabled=...)`)
  const disabled = new Set(definitions.disabled ?? []);
  // (the components of one kind of contribution, `app:key` with its value, of every module, in order, not disabled)
  const each = <T,>(of: (module: ModuleManifest) => Record<string, T> | undefined): [string, T][] =>
    modules.flatMap((module) =>
      Object.entries(of(module) ?? {})
        .map(([key, value]): [string, T] => [`${module.name}:${key}`, value])
        .filter(([name]) => !disabled.has(name)),
    );
  let actions: LoadedConsoleAction[] | undefined;
  let newActions: Component<NewItemActionProps>[] | undefined;
  let newFields: Component<NewItemActionProps>[] | undefined;
  let editFields: Component<EditItemFieldProps>[] | undefined;
  let sections: Component<ItemSectionProps>[] | undefined;
  let notices: Component<ItemSectionProps>[] | undefined;
  let views: LoadedIncomingView[] | undefined;
  let marks: Component<ResultMarkProps>[] | undefined;
  let parts: Component<PartActionProps>[] | undefined;
  let filters: LoadedListFilter[] | undefined;
  const slotParts = new Map<string, Component[]>();
  const labellers = new Map<string, Component<ListLabelsProps>>();
  const warnedLabellers = new Set<string>();
  const value: ModulesValue = {
    modules,
    slot(name) {
      let parts = slotParts.get(name);
      if (!parts) {
        // (in the development build only: a place read that neither core nor any module declares (`places`), as
        // `pangloss interface check` reports a part given to one. Which module reads it is not known here)
        if (DEV && !CORE_PLACES.includes(name) && !modules.some((module) => module.places?.includes(name))) {
          console.warn(`The place '${name}' is read, but no interface module declares it in its manifest's places`);
        }
        parts = each((module) => module.slots?.[name]).map(([, loader]) => lazy(loader) as Component);
        slotParts.set(name, parts);
      }
      return parts;
    },
    listLabels(list, model) {
      if (!model) return [];
      // (a labeller that cannot say whether it applies does not: the list is drawn as without it)
      const applies = (name: string, labeller: ListLabeller) => {
        try {
          if (!Array.isArray(labeller.lists) || typeof labeller.applies !== "function" || typeof labeller.component !== "function") {
            throw new Error("it needs lists, applies and component");
          }
          return labeller.lists.includes(list) && labeller.applies(model) === true;
        } catch (error) {
          if (!warnedLabellers.has(name)) {
            warnedLabellers.add(name);
            console.error(`The list labeller '${name}' of an interface module failed, and is left out:`, error);
          }
          return false;
        }
      };
      return each((module) => module.listLabels)
        .filter(([name, labeller]) => applies(name, labeller))
        .map(([name, labeller]) => {
          let component = labellers.get(name);
          if (!component) {
            component = lazy(labeller.component) as Component<ListLabelsProps>;
            labellers.set(name, component);
          }
          return { name, component };
        });
    },
    custom(type, slot) {
      const reference = slotOf(definitions, type, slot);
      if (!reference) return undefined;
      const key = `${reference.module}:${reference.name}`;
      const found = made.get(key);
      if (found) return found as never;
      const loader = findLoader(modules, reference);
      if (!loader) {
        // (a reference that resolves to nothing falls back to the generic page: `pangloss interface check` says why)
        console.warn(`The interface module component '${key}' (${type}.${slot}) does not exist`);
        return undefined;
      }
      const component = lazy(loader);
      made.set(key, component);
      return component as never;
    },
    collapseRule(reference) {
      const rules = modules.find((m) => m.name === reference.module)?.collapseRules;
      return rules && Object.hasOwn(rules, reference.name) ? rules[reference.name] : undefined;
    },
    labelFormatter(name) {
      const [app, key] = name.split(":");
      const formatters = modules.find((m) => m.name === app)?.labelFormatters;
      return formatters && key && Object.hasOwn(formatters, key) ? formatters[key] : undefined;
    },
    consoleActions() {
      actions ??= each((module) => module.consoleActions).map(([, action]) => ({
        component: lazy(typeof action === "function" ? action : action.load) as Component<ConsoleActionProps>,
        loggedIn: typeof action !== "function" && action.loggedIn === true,
        applies: typeof action === "function" ? undefined : action.applies,
      }));
      return actions;
    },
    newItemActions() {
      newActions ??= each((module) => module.newItemActions).map(
        ([, loader]) => lazy(loader) as Component<NewItemActionProps>,
      );
      return newActions;
    },
    editItemFields() {
      editFields ??= each((module) => module.editItemFields).map(
        ([, loader]) => lazy(loader) as Component<EditItemFieldProps>,
      );
      return editFields;
    },
    newItemFields() {
      newFields ??= each((module) => module.newItemFields).map(
        ([, loader]) => lazy(loader) as Component<NewItemActionProps>,
      );
      return newFields;
    },
    itemSections() {
      sections ??= each((module) => module.itemSections).map(
        ([, loader]) => lazy(loader) as Component<ItemSectionProps>,
      );
      return sections;
    },
    itemSectionLoaders() {
      return each((module) => module.itemSections).map(([, loader]) => loader);
    },
    itemNotices() {
      notices ??= each((module) => module.itemNotices).map(
        ([, loader]) => lazy(loader) as Component<ItemSectionProps>,
      );
      return notices;
    },
    itemNoticeLoaders() {
      return each((module) => module.itemNotices).map(([, loader]) => loader);
    },
    resultMarks() {
      marks ??= each((module) => module.resultMarks).map(([, mark]) => mark);
      return marks;
    },
    partActions() {
      parts ??= each((module) => module.partActions).map(([, action]) => action);
      return parts;
    },
    jsonLinkTaken() {
      return modules.some((module) => module.jsonLinkIn && !disabled.has(`${module.name}:${module.jsonLinkIn}`));
    },
    userHref(username) {
      return modules.find((module) => module.userHref)?.userHref?.(username);
    },
    async notOffered(asked) {
      const answers = modules.map(async (module) => {
        try {
          return (await module.notOffered?.(asked)) ?? [];
        } catch (error) {
          console.error(`'notOffered' of the interface module '${module.name}' failed, and leaves nothing out:`, error);
          return [];
        }
      });
      return (await Promise.all(answers)).flat();
    },
    listFilters() {
      if (filters) return filters;
      const taken = new Set(RESERVED_LIST_PARAMS);
      filters = each((module) => module.listFilters).map(([name, control]) => {
        const params = (control.params ?? []).filter((param) => {
          if (!taken.has(param)) return taken.add(param), true;
          console.error(`The list filter ${name} of an interface module sets "${param}", which is taken: left out.`);
          return false;
        });
        return {
          name,
          params,
          loggedIn: !!control.loggedIn,
          component: lazy(control.component) as Component<ListFilterProps>,
        };
      });
      return filters;
    },
    incomingViews() {
      views ??= each((module) => module.incomingViews).map(([name, view]) => ({
        name,
        takes: view.takes,
        component: lazy(view.component) as Component<IncomingViewProps>,
      }));
      return views;
    },
    preloadItemPage(type) {
      const page = slotOf(definitions, type, "itemPage") ? value.custom(type, "itemPage") : undefined;
      // (the cards of the models that have their own: what is inside the item, or refers to it, can be of any of them)
      const cards = Object.keys(definitions.models)
        .filter((name) => slotOf(definitions, name, "viewCard"))
        .map((name) => value.custom(name, "viewCard"));
      for (const component of [
        page,
        ...cards,
        ...value.itemSections(),
        ...value.itemNotices(),
        ...value.incomingViews().map((view) => view.component),
      ]) {
        // (a `lazy` component; what fails to load says so where it is shown, not here)
        void (component as { preload?: () => Promise<unknown> } | undefined)?.preload?.().catch(() => {});
      }
    },
  };
  return <ModulesContext value={value}>{props.children}</ModulesContext>;
}

export function useModules(): ModulesValue {
  return useContext(ModulesContext);
}

/** The component a model names for a slot, or undefined: `useCustom()(type, "viewCard")` */
export function useCustom(): ModulesValue["custom"] {
  return useModules().custom;
}

/**
 * Loads what the interface modules draw inside a form (the edit cards the models name, the actions beside a part,
 * the rows of the form that edits an item), and resolves when they are here. For a form over a room
 * (`createRoomFormState`), before it is drawn: there a part is added by an optimistic write of a pending action, and
 * a lazy component loaded for the first time inside one sends Solid's scheduler round for ever (found in step 2.5 of
 * implementation_docs/live-editing-plan.md, Solid 2.0.1: "Maximum call stack size exceeded" in `linkBlocked`). One
 * that fails to load says so where it is shown, not here. With them, the code of the modules' buttons in the form's
 * console (`consoleActions`): fetched only when the console was drawn, each one's own read (Zotero's classes, review's
 * feed) waited for it, which the development build reported as three async waits one after another
 * (`[ASYNC_WATERFALL]`: the room, the code, the read). Given the class of the item edited (`type`), not the code of
 * an action that does not apply to it (`applies`)
 */
export function loadFormParts(modules: ModulesValue, definitions: ModelDefinitions, type?: string): Promise<void> {
  // (of the console's actions, only those for the class of the item edited, `type`, where it is given: `applies`)
  const model = type === undefined ? undefined : getModel(definitions, type);
  const parts: unknown[] = [
    ...Object.keys(definitions.models).map((type) => modules.custom(type, "editCard")),
    ...modules.partActions(),
    ...modules.editItemFields(),
    ...modules
      .consoleActions()
      .filter((action) => !action.applies || model === undefined || action.applies(model))
      .map((action) => action.component),
  ];
  return Promise.all(
    parts.map((part) => (part as { preload?: () => Promise<unknown> } | undefined)?.preload?.()?.catch(() => undefined)),
  ).then(() => undefined);
}
