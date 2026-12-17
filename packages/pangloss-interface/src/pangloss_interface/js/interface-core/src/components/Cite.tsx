/**
 * "Cite" on a read page: a citation of the document, or of a part of it, put on the clipboard, to be pasted into a
 * `Cites[T]` field of a form (implementation_docs/entity-identity.md, "Cite from the cited document's page"). The page
 * gives what it shows as a `CiteTarget` (`ItemContentsProps.cite`, `ConsoleProps.cite`), and only for someone logged in;
 * each part of a class some `Cites` field may cite then has a Cite button on its head.
 */
import { createContext, createMemo, useContext } from "solid-js";
import type { Accessor, ParentProps } from "solid-js";
import { headOf, wrappingSpaces } from "../api";
import type { ItemMeta } from "../api";
import { useClipboard, useModels, useToasts, useTranslations } from "../context";
import { citationOf, citeTargets, getModel } from "../schema";
import type { CiteTarget, ModelDefinitions } from "../types";
import { citableParts } from "./Citation";

type Data = Record<string, unknown>;

/** A quotation mark: what cites */
export function CiteIcon(props: { class?: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      class={["select-none fill-none stroke-current stroke-[1.5]", props.class ?? "size-3.5"]}
      stroke-linecap="square"
      aria-hidden="true"
    >
      <path d="M10 7H5v6h4v1a3 3 0 0 1-3 3M19 7h-5v6h4v1a3 3 0 0 1-3 3" />
    </svg>
  );
}

/**
 * A read page's item as something to cite: as a part of the document it is in (`meta.headNode...`, with the spaces
 * round it there), or as a document of its own. `whole`: only if its own class is one some `Cites` field may cite (the
 * console's Cite); without it, for any document, whose parts may be (what `ItemContentsProps.cite` is given: a Deed
 * that nothing cites still offers its Provisions). None for an entity
 */
export function pageCiteTarget(
  definitions: ModelDefinitions,
  item: { id: string; type: string; label?: string; meta?: ItemMeta | null } | undefined,
  whole = false,
): CiteTarget | undefined {
  if (!item) return undefined;
  const kind = getModel(definitions, item.type)?.kind;
  if (kind === undefined || kind === "Entity") return undefined;
  if (whole && !citeTargets(definitions).has(item.type)) return undefined;
  const part = { type: item.type, id: item.id, label: item.label ?? "" };
  const head = headOf(item);
  return head
    ? { head: { ...head, label: item.meta?.headNodeLabel ?? "" }, part: { ...part, spaces: wrappingSpaces(item.meta) } }
    : { head: part, part: { ...part, spaces: [] } };
}

/** What puts a citation of `target` on the clipboard, and says so in a toast. Nothing without a clipboard */
export function useCiteAction(): ((target: CiteTarget) => void) | undefined {
  const clipboard = useClipboard();
  const toasts = useToasts();
  const { t } = useTranslations();
  if (!clipboard) return undefined;
  return (target) => {
    clipboard.put({ value: citationOf(target), cut: false, source: target.head.id });
    toasts?.show(t("cite_copied", "A citation of {name} is on the clipboard: paste it into a form", { name: nameOf(target) }));
  };
}

/** What a citation of `target` is called: the label of what it cites */
export function nameOf(target: CiteTarget): string {
  return target.part.label || target.head.label;
}

interface CiteParts {
  /** What cites the part with this id (in the item the page shows), if it can be cited */
  partTarget: (type: string, id: string, label: string) => CiteTarget | undefined;
  cite: (target: CiteTarget) => void;
}

const CiteContext = createContext<CiteParts | null>(null);

/**
 * Gives the parts of `item` (the page's item, which `target` cites as a whole) their Cite buttons: those of a class
 * some `Cites` field of the models may cite, with the semantic spaces round each (`citableParts`), after those round
 * the item. Without a `target` or a clipboard, none
 */
export function CiteProvider(props: ParentProps<{ target?: CiteTarget; item: Data }>) {
  const definitions = useModels();
  const cite = useCiteAction();
  const targets = createMemo(() => citeTargets(definitions));
  // (read here, under the provider, and never on a click: a page's target can come from the session, and a click has
  // no owner to find a context from)
  const given = createMemo(() => props.target);
  // (the parts that can be cited, by id: with the spaces round them in the item)
  const parts = createMemo(() =>
    given() ? new Map(citableParts(definitions, props.item, targets()).map((part) => [part.id, part])) : undefined,
  );
  const value: CiteParts = {
    partTarget: (type, id, label) => {
      const target = given();
      const found = parts()?.get(id);
      if (!target || !found || found.type !== type) return undefined;
      return { head: target.head, part: { type, id, label, spaces: [...target.part.spaces, ...found.spaces] } };
    },
    cite: (target) => cite?.(target),
  };
  return <CiteContext value={cite ? value : null}>{props.children}</CiteContext>;
}

/** What cites the part with this type and id, when the page offers to cite it: for its head's Cite button */
export function useCitePart(
  type: Accessor<string | undefined>,
  id: Accessor<string | undefined>,
  label: Accessor<string | undefined>,
): Accessor<(() => void) | undefined> {
  const context = useContext(CiteContext);
  return () => {
    const at = id();
    const kind = type();
    const target = context && at && kind ? context.partTarget(kind, at, label() ?? "") : undefined;
    return target ? () => context!.cite(target) : undefined;
  };
}
