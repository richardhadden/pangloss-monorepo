import { createContext, createMemo, createSignal, For, onSettled, Show, untrack, useContext } from "solid-js";
import type { JSX } from "@solidjs/web";
import { useModels, useTranslations } from "../context";
import { NavRowButton } from "../primitives";
import { canCreate, getModel, navSections } from "../schema";
import type { NavEntry } from "../schema";

export type NavListKey = (key: "next" | "previous" | "open" | "new") => void;

/** A link a module's part of the bar shows (`NavPartLink`), while it shows it */
interface PartEntry {
  label: () => string;
  href: () => string;
  element: () => HTMLAnchorElement | undefined;
}

/** What the list gives the modules' parts of the bar (`slots.nav`), which it draws after its own sections */
interface NavParts {
  /** Whether the filter matches a label (every label matches no filter) */
  matches: (label: string) => boolean;
  /** Whether the link to `href` is the one chosen with the keyboard */
  selected: (href: string) => boolean;
  /** A link is there from now until the function given back is called */
  add: (entry: PartEntry) => () => void;
  /** A link was followed */
  followed: () => void;
}

// (optional: a `NavPartLink` outside the bar has no list to give itself to)
const NavPartsContext = createContext<NavParts | null>(null);

/** The links of one `NavPartSection` that are there, for its title */
const NavPartSectionContext = createContext<{ add: (label: () => string) => () => void } | null>(null);

/**
 * A link in a module's part of the navigation bar (`slots.nav`): a row of the bar (`NavRowButton`) that the bar's
 * filter box matches by its `label` (in the page's language: give it translated), and that its arrow keys reach after
 * the types, and Enter follows. It is one of them only while it is drawn: a part that shows a link only sometimes (a
 * count above nought) draws it only then, and it is matched only then. What it shows is `children`, or the label.
 * Outside the bar (no list to give it to) it is a plain row.
 */
export function NavPartLink(props: { label: string; href: string; children?: JSX.Element }) {
  const parts = useContext(NavPartsContext);
  const section = useContext(NavPartSectionContext);
  let link: HTMLAnchorElement | undefined;
  onSettled(() => {
    const gone = [
      parts?.add({ label: () => props.label, href: () => props.href, element: () => link }),
      section?.add(() => props.label),
    ];
    return () => gone.forEach((remove) => remove?.());
  });
  return (
    <Show when={!parts || parts.matches(props.label)}>
      <NavRowButton
        href={props.href}
        selected={parts?.selected(props.href) ?? false}
        linkRef={(element) => (link = element)}
        onClick={() => parts?.followed()}
      >
        {props.children ?? props.label}
      </NavRowButton>
    </Show>
  );
}

/**
 * A section of a module's part of the navigation bar, under a title as the bar's own sections are (`title`, in the
 * page's language). Its title is shown while one of its links (`NavPartLink`) is matched by the filter: with none, the
 * section shows nothing
 */
export function NavPartSection(props: { title: string; children?: JSX.Element; "data-testid"?: string }) {
  const parts = useContext(NavPartsContext);
  const [labels, setLabels] = createSignal<(() => string)[]>([]);
  const add = (label: () => string) => {
    setLabels((was) => [...was, label]);
    return () => setLabels((was) => was.filter((each) => each !== label));
  };
  const shown = () => !parts || labels().some((label) => parts.matches(label()));
  return (
    <NavPartSectionContext value={{ add }}>
      <section aria-label={props.title} data-testid={props["data-testid"]} class={{ hidden: !shown() }}>
        <h2 class="px-3 pt-3 pb-1 text-xs text-slate-500">{props.title}</h2>
        {props.children}
      </section>
    </NavPartSectionContext>
  );
}

/**
 * The sections of the bar (`navSections`): by default the Documents and the Entities of the
 * project, each type a link to its list page, in the order of the type hierarchy; and what the
 * installed apps' `InterfaceConfig`s change. Every button is as wide as the bar, and the text of
 * a type is indented a step more than that of its parent. A type is named in the plural (its name, if it has no plural). Links that need a login are shown to someone logged in (`loggedIn`).
 *
 * With a `filter`, only what matches it is listed, without indents: each of its words is to be
 * part of one of the names of the type, in any language (or of the label of a link), regardless
 * of case and accents.
 *
 * The filter's box drives the list from the keyboard (`keys`): the first entry is selected after each change of the
 * filter (shown while `selecting`), the arrows move along it, "open" follows the link, and "new" asks for a new item
 * (`onNew`) under the same conditions as the New button of a list: someone logged in, a type that can be made.
 *
 * After its sections it draws `children`, the modules' parts of the bar (`slots.nav`): their links (`NavPartLink`)
 * are matched by the same filter, by their labels, and come after the types for the arrows, while they are drawn.
 */
export function NavModelList(props: {
  loggedIn?: boolean;
  filter?: string;
  selecting?: boolean;
  keys?: (key: NavListKey) => void;
  onNew?: (type: string) => void;
  /** A link of the list was followed (by the mouse, or by "open") */
  onFollow?: () => void;
  /** The modules' parts of the bar, drawn after the sections */
  children?: JSX.Element;
}) {
  const models = useModels();
  const { t, modelName, modelNames } = useTranslations();
  // (a label an app gave is a slot, translated; without a translation it is the label as written)
  const labelOf = (entry: NavEntry) => (entry.labelSlot ? t(entry.labelSlot, entry.label) : entry.label);
  const words = () => foldCase(props.filter ?? "").split(/\s+/).filter((word) => word !== "");
  const matches = (entry: NavEntry) => {
    const wanted = words();
    if (wanted.length === 0) return true;
    const names = (entry.model ? [entry.label, ...modelNames(entry.model)] : [entry.label, labelOf(entry)]).map(
      foldCase,
    );
    return wanted.every((word) => names.some((name) => name.includes(word)));
  };
  // (the sections the interface makes itself have their title from the words for the kinds; any other is a slot,
  // `nav_section_<title in snake case>`, with the title as written as its English)
  const titleOf = (title: string) => {
    if (title === "Entities") return t("kind_entity_plural", title);
    if (title === "Documents") return t("kind_document_plural", title);
    if (title === "Links") return t("section_links", title);
    const slug = title
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "_")
      .replace(/^_+|_+$/g, "");
    return t(`nav_section_${slug}`, title);
  };
  // (a link an app marks `requires_login` is for someone logged in; the API refuses what needs a login in any case)
  const sections = createMemo(() =>
    navSections(models)
      .map((section) => ({
        ...section,
        entries: section.entries.filter(
          (entry) => (props.loggedIn || !entry.requiresLogin) && matches(entry),
        ),
      }))
      .filter((section) => section.entries.length > 0),
  );
  const entries = createMemo(() => sections().flatMap((section) => section.entries));
  // (the links of the modules' parts that are drawn now, in the order they came, and those the filter matches)
  const [partEntries, setPartEntries] = createSignal<PartEntry[]>([]);
  const matchesLabel = (label: string) => {
    const wanted = words();
    const name = foldCase(label);
    return wanted.every((word) => name.includes(word));
  };
  const matchedParts = createMemo(() => partEntries().filter((entry) => matchesLabel(entry.label())));
  const links = new Map<string, HTMLElement>();
  // (what the keys go along: the types and the app's links, then the modules' links)
  const keyed = createMemo(() => [
    ...entries().map((entry) => ({ href: entry.href, model: entry.model, element: () => links.get(entry.href) })),
    ...matchedParts().map((entry) => ({ href: entry.href(), model: null, element: entry.element })),
  ]);
  const [selected, setSelected] = createSignal(() => {
    void props.filter;
    return 0;
  });
  untrack(() => props.keys)?.((key) => {
    const all = keyed();
    const entry = all[selected()];
    if (!entry) return;
    // (a click on the link: as the mouse would, the router taking it or the browser if it is external)
    if (key === "open") return entry.element()?.click();
    if (key === "new") {
      const model = entry.model ? getModel(models, entry.model) : undefined;
      if (model && props.loggedIn && canCreate(model)) props.onNew?.(model.name);
      return;
    }
    const next = Math.max(0, Math.min(all.length - 1, selected() + (key === "next" ? 1 : -1)));
    setSelected(next);
    all[next]!.element()?.scrollIntoView?.({ block: "nearest" });
  });
  const isSelected = (href: string) => !!props.selecting && keyed()[selected()]?.href === href;
  const parts: NavParts = {
    matches: matchesLabel,
    selected: isSelected,
    add: (entry) => {
      setPartEntries((was) => [...was, entry]);
      return () => setPartEntries((was) => was.filter((each) => each !== entry));
    },
    followed: () => props.onFollow?.(),
  };
  const filtering = () => words().length > 0;
  return (
    <>
      <Show when={filtering() && sections().length === 0 && matchedParts().length === 0}>
        <p class="px-3 py-3 text-xs font-normal normal-case text-slate-500">
          {t("nav_filter_none", "No types match")}
        </p>
      </Show>
      <For each={sections()}>
        {(section) => (
          <section aria-label={titleOf(section.title)}>
            <h2 class="px-3 pt-3 pb-1 text-xs text-slate-500">
              {titleOf(section.title)}
            </h2>
            <For each={section.entries}>
              {(entry) => (
                <NavRowButton
                  href={entry.href}
                  indent={filtering() ? 0 : entry.depth}
                  typeInfo={entry.model ?? undefined}
                  selected={isSelected(entry.href)}
                  linkRef={(element) => links.set(entry.href, element)}
                  onClick={props.onFollow}
                >
                  {entry.model ? modelName(entry.model, true) : labelOf(entry)}
                </NavRowButton>
              )}
            </For>
          </section>
        )}
      </For>
      <NavPartsContext value={parts}>{props.children}</NavPartsContext>
    </>
  );
}

/** Lower case, without accents: what the filter compares */
function foldCase(text: string): string {
  return text.normalize("NFD").replace(/\p{M}/gu, "").toLocaleLowerCase();
}
