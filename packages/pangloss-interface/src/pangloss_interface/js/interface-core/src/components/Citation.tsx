import { createContext, createMemo, createSignal, Errored, For, Loading, onSettled, Show, useContext } from "solid-js";
import type { Accessor } from "solid-js";
import { ApiError, citedBy, getItem } from "../api";
import type { CitedBy, CitingDocument } from "../api";
import {
  SearchAddressProvider,
  useApi,
  useComponent,
  useCurrentUser,
  useModels,
  useSessionKey,
  useTranslations,
} from "../context";
import { badgeClass, buttonClass } from "../primitives";
import { CITATION, CITED_BASIS, comparableItem, getModel, isCitation, itemHref, sameValue, UNPROTECTED_CITATION } from "../schema";
export { CITED_BASIS };
import type { FormData } from "../schema";
import type { ModelDefinitions } from "../types";
import { PartActions } from "./Customised";
import { chipActionClass, joinedRemoveClass } from "./form/styles";
import { GlobalSearch } from "./GlobalSearch";
import { holdsId } from "./nesting";

// (the classes of a citation are the schema's: `align` asks too)
export { CITATION, UNPROTECTED_CITATION, isCitation };

type Data = Record<string, unknown>;

const text = (value: unknown): string | undefined =>
  typeof value === "string" && value !== "" ? value : undefined;

/** Where a cited document is: its own page, or its document's with the part on show */
export function citedHref(headType: string, headId: string, targetId: string): string {
  const page = itemHref({ type: headType, id: headId });
  return headId === targetId ? page : `${page}?show=${encodeURIComponent(targetId)}`;
}

/** The classes a citation may be of where these are allowed: each with its subclasses */
export function citableTypes(definitions: ModelDefinitions, cites: string[]): Set<string> {
  const found = new Set<string>();
  for (const name of cites) {
    for (const concrete of getModel(definitions, name)?.concreteTypes ?? [name]) found.add(concrete);
  }
  return found;
}

/** What may be cited in a document: itself and its parts, of the classes allowed, each with the semantic spaces round it */
export interface Citable {
  type: string;
  id: string;
  label: string;
  spaces: string[];
}

/** The document `item` and the documents inside it that are of one of the `types`, in the order they are in */
export function citableParts(
  definitions: ModelDefinitions,
  item: Data,
  types: Set<string>,
  /** The ids of parts left out: what the one citing cites already (`citedIn`) */
  cited: ReadonlySet<string> = new Set(),
): Citable[] {
  const found: Citable[] = [];
  const visit = (value: unknown, spaces: string[]) => {
    if (Array.isArray(value)) {
      for (const one of value) visit(one, spaces);
      return;
    }
    if (typeof value !== "object" || value === null) return;
    const data = value as Data;
    const type = text(data.type);
    const model = type ? getModel(definitions, type) : undefined;
    // (an entity is referred to, not part of the document; a citation is of another document)
    if (model?.kind === "Entity" || type === CITATION) return;
    const id = text(data.id);
    if (type && id && types.has(type) && !cited.has(id)) {
      found.push({ type, id, label: text(data.label) ?? "", spaces });
    }
    const inside = model?.kind === "SemanticSpace" && type ? [...spaces, type] : spaces;
    for (const [key, held] of Object.entries(data)) {
      if (key !== "meta" && typeof held === "object") visit(held, inside);
    }
  };
  visit(item, []);
  return found;
}

/**
 * The ids of what a part of a form cites already, in any of its own fields (a citation, or a list of them): none of
 * it is offered to be cited there again. A judgement of a statement does not rest on that statement, nor on one
 * ground twice, and a save that says so is refused: so it is not an option.
 */
export function citedIn(holder: unknown): string[] {
  if (typeof holder !== "object" || holder === null || Array.isArray(holder)) return [];
  const found: string[] = [];
  for (const held of Object.values(holder as Data)) {
    for (const one of Array.isArray(held) ? held : [held]) {
      if (typeof one !== "object" || one === null) continue;
      const id = text((one as Data).targetId);
      if (id && text((one as Data).type) === CITATION) found.push(id);
    }
  }
  return found;
}

/**
 * The marks of a citation (`Cites[T]`): that what it cites has been removed since, or changed since; in a form (with
 * `onSeen`), "Seen", which takes the second off. Nothing for a citation of what is there as it was cited. Drawn by
 * `CitationChips` after the chips, or apart from them where they are not on a line of their own (a summary). After
 * "changed since cited", what the interface modules add beside the citation as a part (`partActions` at `inline`,
 * given the citation: history's link to its page of versions from the one cited)
 */
export function CitationMarks(props: {
  value: Data;
  /** (in a form) The mark is taken off: the citation is of what is there now */
  onSeen?: () => void;
}) {
  const { t } = useTranslations();
  const state = () => text(props.value.targetState) ?? "there";
  return (
    <>
      <Show when={state() === "removed"}>
        <span class={`${badgeClass} border-red-800/50 text-red-900`}>
          {t("citation_removed", "removed since cited")}
        </span>
      </Show>
      <Show when={props.value.changedSinceCited === true && state() === "there"}>
        <span class={`${badgeClass} border-amber-700/60 text-amber-900`}>
          {t("citation_changed", "changed since cited")}
        </span>
        <PartActions type={CITATION} item={props.value} page={props.onSeen ? "edit" : "item"} place="inline" />
        <Show when={props.onSeen}>
          <button
            type="button"
            class={buttonClass("ordinary", "sm")}
            title={t("citation_seen_help", "Cite it as it is now: the mark goes when this is saved")}
            onClick={() => props.onSeen?.()}
          >
            {t("citation_seen", "Seen")}
          </button>
        </Show>
      </Show>
    </>
  );
}

/**
 * A citation of a document (`Cites[T]`): what is cited as a chip, with the semantic spaces round it, and the document
 * it is in as another; or that it has been removed since, or is in a document not yet published. A mark says that
 * what is cited has been changed since. In a form it has a remove button, and "seen" takes the mark off.
 */
export function CitationChips(props: {
  value: Data;
  onRemove?: () => void;
  /** (in a form) The mark is taken off: the citation is of what is there now */
  onSeen?: () => void;
  /** `false`: the chips alone, without the marks (`CitationMarks`), which the caller draws elsewhere */
  marks?: boolean;
}) {
  const ReferenceChip = useComponent("ReferenceChip");
  const { t, modelName } = useTranslations();
  const targetType = () => text(props.value.targetType) ?? "";
  const targetId = () => text(props.value.targetId) ?? "";
  const state = () => text(props.value.targetState) ?? "there";
  // (what it was called when it was cited, for one that is gone, or one read from a version in the history)
  const label = () => text(props.value.targetLabel) ?? text(props.value.citedLabel) ?? modelName(targetType());
  const headType = () => text(props.value.targetHeadType);
  const headId = () => text(props.value.targetHeadId);
  const spaces = () => (Array.isArray(props.value.targetSpaces) ? (props.value.targetSpaces as string[]) : []);
  const removeLabel = () => t("citation_remove", "Remove the citation of “{label}”", { label: label() });
  return (
    <span class="flex max-w-full min-w-0 basis-full flex-wrap items-center gap-2" data-citation={targetId()}>
      <Show
        when={state() === "there"}
        fallback={
          <Show
            when={state() === "hidden"}
            fallback={
              <ReferenceChip
                type={targetType()}
                label={label()}
                onRemove={props.onRemove}
                removeLabel={removeLabel()}
              />
            }
          >
            <span class="text-sm text-slate-600 italic">
              {t("citation_hidden", "Something in a document that is not yet published")}
            </span>
            <Show when={props.onRemove}>
              <button type="button" class={buttonClass("danger", "sm")} onClick={() => props.onRemove?.()}>
                {t("remove", "Remove")}
              </button>
            </Show>
          </Show>
        }
      >
        <ReferenceChip
          type={targetType()}
          label={label()}
          href={headType() && headId() ? citedHref(headType()!, headId()!, targetId()) : undefined}
          spaces={spaces()}
          onRemove={props.onRemove}
          removeLabel={removeLabel()}
        />
        <Show when={headType() && headId() && headId() !== targetId()}>
          <span class="text-sm text-slate-600">{t("citation_in", "in")}</span>
          <ReferenceChip
            type={headType()!}
            label={text(props.value.targetHeadLabel) ?? modelName(headType()!)}
            href={`/${encodeURIComponent(headType()!)}/${encodeURIComponent(headId()!)}`}
          />
        </Show>
      </Show>
      <Show when={props.marks !== false}>
        <CitationMarks value={props.value} onSeen={props.onSeen} />
      </Show>
    </span>
  );
}

/**
 * Something derived that was cited (`PGCitedBasis`): what was chosen as a chip, the rule that made it, and the
 * citations of what it rests on, each as a citation is. A mark says that the derivation has changed since, or no
 * longer holds. In a form it has a remove button (the whole of it goes), and "seen" takes the mark off.
 */
export function CitedBasisChips(props: { value: Data; onRemove?: () => void; onSeen?: () => void }) {
  const ReferenceChip = useComponent("ReferenceChip");
  const { t, modelName } = useTranslations();
  const viaType = () => text(props.value.viaType) ?? "";
  const viaId = () => text(props.value.viaId) ?? "";
  const label = () => text(props.value.viaLabelNow) ?? text(props.value.viaLabel) ?? modelName(viaType());
  const there = () => (text(props.value.viaState) ?? "there") === "there";
  const state = () => text(props.value.derivationState) ?? "";
  const basis = () => (Array.isArray(props.value.basis) ? (props.value.basis as Data[]) : []);
  return (
    <span class="flex max-w-full min-w-0 basis-full flex-col gap-2" data-cited-basis={viaId()}>
      <span class="flex max-w-full min-w-0 flex-wrap items-center gap-2">
        <ReferenceChip
          type={viaType()}
          label={label()}
          href={there() && viaId() ? `/${encodeURIComponent(viaType())}/${encodeURIComponent(viaId())}` : undefined}
          onRemove={props.onRemove}
          removeLabel={t("citation_remove", "Remove the citation of “{label}”", { label: label() })}
        />
        <span class="text-sm text-slate-600">
          <Show when={text(props.value.viaRule)} fallback={t("citation_derived", "derived, from:")}>
            {t("citation_derived_by", "derived by the rule {rule}, from:", { rule: text(props.value.viaRule) ?? "" })}
          </Show>
        </span>
        <Show when={state() === "lost"}>
          <span class={`${badgeClass} border-red-800/50 text-red-900`} data-derivation-state="lost">
            {t("citation_derivation_lost", "this derivation no longer holds")}
          </span>
        </Show>
        <Show when={state() === "changed"}>
          <span class={`${badgeClass} border-amber-700/60 text-amber-900`} data-derivation-state="changed">
            {t("citation_derivation_changed", "this derivation has changed since cited")}
          </span>
        </Show>
        <Show when={state() !== "" && props.onSeen}>
          <button
            type="button"
            class={buttonClass("ordinary", "sm")}
            title={t("citation_derivation_seen_help", "Keep the citations as they are: the mark goes when this is saved")}
            onClick={() => props.onSeen?.()}
          >
            {t("citation_seen", "Seen")}
          </button>
        </Show>
      </span>
      <span class="flex max-w-full min-w-0 flex-col gap-2 border-l-[0.5px] border-slate-400/70 pl-3">
        <For each={basis()}>{(citation) => <CitationChips value={citation} />}</For>
      </span>
    </span>
  );
}

/**
 * Chooses what a citation cites: a search of every document by its label, and then, of the one chosen, the document
 * itself or one of its parts, of the classes the relation allows.
 */
export function CitationPicker(props: {
  /** The classes that may be cited (as the relation says: each with its subclasses) */
  cites: string[];
  /** The ids of what is not offered: what the part of the form that holds this citation cites already (`citedIn`) */
  cited?: string[];
  onPick: (cited: Data) => void;
  onRemove?: () => void;
}) {
  const api = useApi();
  const definitions = useModels();
  const ReferenceChip = useComponent("ReferenceChip");
  const { t, modelName } = useTranslations();
  const types = createMemo(() => citableTypes(definitions, props.cites));
  const [chosen, setChosen] = createSignal<{ type: string; id: string; label: string }>();
  const parts = createMemo(() => {
    const head = chosen();
    if (!head) return undefined;
    // (read before the answer is waited for: what is read after is not followed)
    const allowed = types();
    const cited = new Set(props.cited ?? []);
    return getItem(api, head.type, head.id, { incomingLimit: 0, extras: false }).then((item) => ({
      head,
      found: citableParts(definitions, item as Data, allowed, cited),
    }));
  });
  const pick = (head: { type: string; id: string; label: string }, part: Citable) =>
    props.onPick({
      type: CITATION,
      targetId: part.id,
      targetType: part.type,
      targetLabel: part.label,
      targetHeadId: head.id,
      targetHeadType: head.type,
      targetHeadLabel: head.label,
      targetSpaces: part.spaces,
      targetState: "there",
      changedSinceCited: false,
    });
  return (
    <div class="flex w-full min-w-0 flex-col gap-3" data-citation-picker>
      <Show
        when={chosen()}
        fallback={
          // (its search is its own: not the address of the page, which the form is at)
          <SearchAddressProvider value={null}>
            {/* (documents only: an entity is never cited; as the search of a field, with its button joined on) */}
            <GlobalSearch
              limit={8}
              documentsOnly
              inForm
              placeholder={t("citation_pick", "Cite a {types}: find the document it is in…", {
                types: props.cites.map((name) => modelName(name)).join(", "),
              })}
              onPick={(item) => setChosen({ type: item.type, id: item.id, label: item.label })}
            >
              <Show when={props.onRemove}>
                <button
                  type="button"
                  class={joinedRemoveClass}
                  aria-label={t("cancel", "Cancel")}
                  title={t("cancel", "Cancel")}
                  onClick={() => props.onRemove?.()}
                >
                  ✕
                </button>
              </Show>
            </GlobalSearch>
          </SearchAddressProvider>
        }
      >
        <div class="flex flex-wrap items-center gap-2">
          <ReferenceChip type={chosen()!.type} label={chosen()!.label} />
          <button type="button" class={buttonClass("ordinary", "sm")} onClick={() => setChosen(undefined)}>
            {t("citation_another", "Another document")}
          </button>
          <Show when={props.onRemove}>
            <button type="button" class={buttonClass("ordinary", "sm")} onClick={() => props.onRemove?.()}>
              {t("cancel", "Cancel")}
            </button>
          </Show>
        </div>
        <Errored
          fallback={(error) => (
            <p role="alert" class="text-sm text-red-800">
              {error() instanceof ApiError ? (error() as ApiError).detail : String(error())}
            </p>
          )}
        >
          <Loading fallback={<p class="text-sm text-slate-600">{t("loading", "Loading…")}</p>}>
            <Show when={parts()}>
              {(loaded) => (
                <Show
                  when={loaded().found.length > 0}
                  fallback={
                    <p class="text-sm text-slate-600">
                      {t("citation_nothing", "Nothing in this document can be cited here.")}
                    </p>
                  }
                >
                  <ul class="flex flex-col items-start gap-2">
                    <For each={loaded().found}>
                      {(part) => (
                        <li class="flex max-w-full min-w-0 items-center gap-2">
                          <ReferenceChip
                            type={part.type}
                            label={part.label || modelName(part.type)}
                            spaces={part.spaces}
                            actions={
                              <button
                                type="button"
                                class={chipActionClass}
                                aria-label={t("citation_cite_named", "Cite “{label}”", {
                                  label: part.label || modelName(part.type),
                                })}
                                onClick={() => pick(loaded().head, part)}
                              >
                                {t("citation_cite", "Cite")}
                              </button>
                            }
                          />
                        </li>
                      )}
                    </For>
                  </ul>
                </Show>
              )}
            </Show>
          </Loading>
        </Errored>
      </Show>
    </div>
  );
}

interface CitedPart {
  target: string;
  label: string | null;
  by: CitedBy[];
}

const byPart = (rows: CitedBy[]): CitedPart[] => {
  const parts = new Map<string, CitedPart>();
  for (const row of rows) {
    const part = parts.get(row.target) ?? { target: row.target, label: row.targetLabel, by: [] };
    part.by.push(row);
    parts.set(row.target, part);
  }
  return [...parts.values()];
};

/**
 * The citations that protect what they cite (`implementation_docs/entity-identity.md`, part 3): those in a published
 * document. One in a document not yet published refuses nothing (it is marked, if what it cites changes)
 */
export const protecting = (rows: readonly CitedBy[]): CitedBy[] =>
  rows.filter((row) => row.published && !row.hidden && !!row.id && !!row.type);

/** The node of `value` with the id `id` (a document or a part of one; never an entity, which is not part of it) */
export function nodeWithId(definitions: ModelDefinitions, value: unknown, id: string): FormData | undefined {
  if (Array.isArray(value)) {
    for (const item of value) {
      const found = nodeWithId(definitions, item, id);
      if (found) return found;
    }
    return undefined;
  }
  if (typeof value !== "object" || value === null) return undefined;
  const data = value as Data;
  const type = text(data.type);
  if (type && getModel(definitions, type)?.kind === "Entity") return undefined;
  if (data.id === id) return data;
  for (const [key, held] of Object.entries(data)) {
    if (key === "meta" || typeof held !== "object") continue;
    const found = nodeWithId(definitions, held, id);
    if (found) return found;
  }
  return undefined;
}

/**
 * What of a part is compared to tell whether a save changes it, as near as the form can tell to the server's normal
 * form: what would be sent (`comparableItem`), without the ids of the nodes in it and their `meta` (an entity is kept
 * as it is: by its id). The head's fields the class is `cited_with` are compared apart (`citedChanges`). The server
 * decides in the end: what the form misses is refused by the save, and asked about then
 */
function citedContent(definitions: ModelDefinitions, part: FormData): unknown {
  const strip = (value: unknown): unknown => {
    if (Array.isArray(value)) return value.map(strip);
    if (typeof value !== "object" || value === null) return value;
    const data = value as Data;
    const type = text(data.type);
    if (type && getModel(definitions, type)?.kind === "Entity") return data;
    return Object.fromEntries(
      Object.entries(data)
        .filter(([key]) => key !== "id" && key !== "meta")
        .map(([key, inner]) => [key, strip(inner)]),
    );
  };
  return strip(comparableItem(definitions, part));
}

/**
 * The key of a model's definition in the export that names the head's fields a citation of one of its parts covers
 * too (`Document.Meta(cited_with=[...])`): a list of field names. **Assumed** (2026-12-17, written before the export
 * had it): check it against what `pangloss_interface.meta` exports, and change it here only
 */
export const CITED_WITH_KEY = "citedWith";

/**
 * The keys (in the form's data) of the fields of the head `type` that a citation of one of its parts covers too (its
 * `cited_with`, in the export under `CITED_WITH_KEY`); none where the export says nothing
 */
export function citedWithOf(definitions: ModelDefinitions, type: string): string[] {
  const model = getModel(definitions, type);
  const named = model ? (model as unknown as Record<string, unknown>)[CITED_WITH_KEY] : undefined;
  if (!Array.isArray(named)) return [];
  return named
    .filter((name): name is string => typeof name === "string")
    .map((name) => model!.fields.find((field) => field.name === name || field.key === name)?.key ?? name);
}

/**
 * What a save of `now` would change or remove of what published documents cite, from `base` (the saved version the
 * form is based on), by the citations `rows` (`citedBy` of the head `headId`): each citing document of each such part,
 * as the API names them when it refuses (`citedRefusal`). A part `base` has not is not compared
 */
export function citedChanges(
  definitions: ModelDefinitions,
  base: FormData,
  now: FormData,
  rows: readonly CitedBy[],
  headId: string,
  /** The head's class: a change of the head's fields it says a citation covers (`citedWithOf`) changes every part */
  headType?: string,
): { changed: CitingDocument[]; removed: CitingDocument[] } {
  const changed: CitingDocument[] = [];
  const removed: CitingDocument[] = [];
  const withKeys = headType ? citedWithOf(definitions, headType) : [];
  const headOf = (data: FormData) => (withKeys.length > 0 ? (citedContent(definitions, data) as Data) : {});
  const [headBefore, headAfter] = [headOf(base), headOf(now)];
  const headChanged = withKeys.some((key) => !sameValue(headBefore[key] ?? null, headAfter[key] ?? null));
  for (const part of byPart(protecting(rows))) {
    const before = part.target === headId ? base : nodeWithId(definitions, base, part.target);
    if (!before) continue;
    const after = part.target === headId ? now : nodeWithId(definitions, now, part.target);
    const citing = part.by.map((row) => ({
      target: part.target,
      targetLabel: part.label,
      id: row.id!,
      type: row.type!,
      label: row.label ?? "",
    }));
    if (!after) removed.push(...citing);
    else if (headChanged || !sameValue(citedContent(definitions, before), citedContent(definitions, after)))
      changed.push(...citing);
  }
  return { changed, removed };
}

/**
 * What a form knows of the citations of its item (`CitedPartsProvider`, given by `ItemForm`): who cites each part, and
 * whether something holds a cited part (it is not removed, cut, or put elsewhere then: the save would be refused)
 */
export interface CitedParts {
  /** The document whose parts these are, where it is known: what a link to its versions is of (`CitedRowActions`) */
  head?: { type: string; id: string };
  /** The published documents that cite the part with this id (reactive; none until they are read) */
  of: (id: string) => CitedBy[];
  /** Whether `value` is, or holds, a part that a published document cites (reactive) */
  within: (value: unknown) => boolean;
}

const CitedPartsContext = createContext<CitedParts>({ of: () => [], within: () => false });
export const useCitedParts = () => useContext(CitedPartsContext);
// (in Solid 2 the context is its own provider)
export const CitedPartsProvider = CitedPartsContext;

/** The `CitedParts` of the citations `rows` of the head `headId` (the head itself is not a part: it is not removed in a form) */
export function citedPartsOf(
  rows: Accessor<readonly CitedBy[]>,
  headId: string | undefined,
  headType?: string,
): CitedParts {
  const parts = createMemo(() => byPart(protecting(rows())).filter((part) => part.target !== headId));
  return {
    head: headId !== undefined && headType ? { type: headType, id: headId } : undefined,
    of: (id) => parts().find((part) => part.target === id)?.by ?? [],
    within: (value) => parts().some((part) => holdsId(value, part.target)),
  };
}

/**
 * A lock on the head bar of a part that published documents cite (`by`): it cannot be removed, and a change of it is
 * confirmed when the form is saved. Its title says how many; pressed, it shows who, as chips, until it is pressed
 * again, a click lands elsewhere, or Escape
 */
export function CitedLock(props: { by: CitedBy[]; class: string; head?: { type: string; id: string } }) {
  const ReferenceChip = useComponent("ReferenceChip");
  const { t } = useTranslations();
  const [open, setOpen] = createSignal(false);
  let root: HTMLDivElement | undefined;
  onSettled(() => {
    const away = (event: MouseEvent) => {
      if (root && !root.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("click", away);
    return () => document.removeEventListener("click", away);
  });
  const said = () => t("cited_lock", "Cited as evidence by {count}", { count: props.by.length.toLocaleString() });
  return (
    <div
      class="relative flex"
      ref={root}
      data-cited-lock
      onKeyDown={(event) => {
        if (event.key === "Escape" && open()) {
          event.stopPropagation();
          setOpen(false);
        }
      }}
    >
      <button
        type="button"
        class={props.class}
        aria-label={said()}
        title={said()}
        aria-expanded={open() ? "true" : "false"}
        onClick={() => setOpen(!open())}
      >
        <svg
          viewBox="0 0 24 24"
          class="size-4 select-none fill-none stroke-current stroke-[1.75]"
          stroke-linecap="square"
          aria-hidden="true"
        >
          <path d="M5.5 11h13v9h-13zM8.5 11V7.5a3.5 3.5 0 0 1 7 0V11" />
        </svg>
      </button>
      <Show when={open()}>
        <div
          role="dialog"
          aria-label={t("cited_heading", "Cited as evidence")}
          class="absolute top-full right-0 z-30 mt-1 flex w-max max-w-[min(28rem,80vw)] flex-col gap-2 rounded-xs border-[0.5px] border-slate-400/70 bg-white p-3 text-sm shadow-lg"
          data-cited-lock-by
        >
          <h3 class="text-xs font-semibold text-slate-600 uppercase select-none">{t("cited_heading", "Cited as evidence")}</h3>
          <ul class="flex flex-col items-start gap-2">
            <For each={props.by}>
              {(row) => (
                <li class="flex max-w-full min-w-0 flex-wrap items-center gap-2">
                  <ReferenceChip type={row.type!} label={row.label ?? ""} href={itemHref({ type: row.type!, id: row.id! })} />
                  <Show when={row.changed}>
                    <span class={`${badgeClass} border-amber-700/60 text-amber-900`}>
                      {t("citation_changed", "changed since cited")}
                    </span>
                    <Show when={props.head}>{(head) => <CitedRowActions row={row} head={head()} page="edit" />}</Show>
                  </Show>
                </li>
              )}
            </For>
          </ul>
          <p class="text-slate-700">
            {t(
              "cited_lock_text",
              "A change to it is confirmed when you save, and marks each citation as changed. It cannot be removed while it is cited.",
            )}
          </p>
        </div>
      </Show>
    </div>
  );
}

/**
 * Beside a citing document marked "changed since cited", on the side of what is cited (the notice "Cited as
 * evidence", the lock's list): what the interface modules add beside a citation (`partActions` of `PGCitation` at
 * `inline`, history's link to the versions since), given the citation as the citing side has it: the head cited, the
 * version cited (`citedVersion` of the row: nothing without it)
 */
export function CitedRowActions(props: { row: CitedBy; head: { type: string; id: string }; page: "item" | "edit" }) {
  const item = () =>
    typeof props.row.citedVersion === "number"
      ? {
          type: CITATION,
          changedSinceCited: true,
          targetState: "there",
          target: props.row.target,
          targetHeadType: props.head.type,
          targetHeadId: props.head.id,
          citedVersion: props.row.citedVersion,
        }
      : undefined;
  return <Show when={item()}>{(given) => <PartActions type={CITATION} item={given()} page={props.page} place="inline" />}</Show>;
}

/**
 * Says, of a document, which of it is cited as evidence and by what: a line for the document or each part that is
 * cited, with the citing documents as chips. Nothing for a document that nothing cites. In a form (`editing`) it
 * also says what that means for a change.
 */
export function CitedByNotice(props: {
  type: string;
  id: string;
  editing?: boolean;
  /** (on a page that does not space what it holds, as a form does: the space below it) */
  class?: string;
  /** The citations, where they are read already (the form, which locks what they cite): not read again here */
  rows?: Accessor<CitedBy[]>;
}) {
  const api = useApi();
  const ReferenceChip = useComponent("ReferenceChip");
  const { t } = useTranslations();
  const session = useSessionKey();
  const rows = createMemo(() => {
    if (props.rows) return props.rows();
    session();
    return citedBy(api, props.type, props.id).catch(() => [] as CitedBy[]);
  });
  return (
    <Loading fallback={null}>
      <Show when={rows().length > 0}>
        <section
          class={`flex flex-col gap-2 rounded-xs border-[0.5px] border-slate-400/70 bg-slate-100/60 p-3 text-sm ${props.class ?? ""}`}
          aria-label={t("cited_heading", "Cited as evidence")}
          data-cited-by
        >
          <h2 class="font-semibold">{t("cited_heading", "Cited as evidence")}</h2>
          <Show when={props.editing}>
            <p class="text-slate-700">
              {t(
                "cited_editing",
                "Other documents cite what is listed here. A change to it has to be confirmed when you save, and marks each citation as changed; it cannot be removed while it is cited.",
              )}
            </p>
          </Show>
          <ul class="flex flex-col gap-2">
            <For each={byPart(rows())}>
              {(part) => (
                <li class="flex flex-wrap items-center gap-2">
                  <span>
                    {part.target === props.id
                      ? t("cited_whole", "This document, by")
                      : t("cited_part", "“{label}”, by", { label: part.label ?? "…" })}
                  </span>
                  <For each={part.by}>
                    {(row) => (
                      <Show
                        when={!row.hidden && row.type && row.id}
                        fallback={
                          <span class="text-slate-600 italic">
                            {t("cited_hidden", "a document not yet published")}
                          </span>
                        }
                      >
                        <ReferenceChip
                          type={row.type!}
                          label={row.label ?? ""}
                          href={`/${encodeURIComponent(row.type!)}/${encodeURIComponent(row.id!)}`}
                        />
                        <Show when={row.changed}>
                          <span class={`${badgeClass} border-amber-700/60 text-amber-900`}>
                            {t("citation_changed", "changed since cited")}
                          </span>
                          <CitedRowActions
                            row={row}
                            head={{ type: props.type, id: props.id }}
                            page={props.editing ? "edit" : "item"}
                          />
                        </Show>
                      </Show>
                    )}
                  </For>
                </li>
              )}
            </For>
          </ul>
        </section>
      </Show>
    </Loading>
  );
}

/**
 * Asks before a save that changes what other documents cite: says which documents, and saves with the citations
 * acknowledged, or not at all. What would be removed cannot be saved, but by an admin.
 */
export function CitedDialog(props: {
  changed: CitingDocument[];
  removed: CitingDocument[];
  onSave: (acknowledge: "changes" | "removals") => void;
  onClose: () => void;
}) {
  const Modal = useComponent("Modal");
  const ReferenceChip = useComponent("ReferenceChip");
  const { t } = useTranslations();
  const admin = () => useCurrentUser()?.admin === true;
  const list = (rows: CitingDocument[]) => (
    <ul class="flex flex-col gap-2">
      <For each={rows}>
        {(row) => (
          <li class="flex flex-wrap items-center gap-2">
            <span>{t("cited_part", "“{label}”, by", { label: row.targetLabel ?? "…" })}</span>
            <ReferenceChip
              type={row.type}
              label={row.label}
              href={`/${encodeURIComponent(row.type)}/${encodeURIComponent(row.id)}`}
            />
          </li>
        )}
      </For>
    </ul>
  );
  return (
    <Modal title={t("cited_dialog_title", "Cited as evidence")} onClose={props.onClose}>
      <div class="flex flex-col gap-4 p-4 text-sm" data-cited-dialog>
        <Show when={props.removed.length > 0}>
          <p role="alert">
            <span class="font-semibold">{t("cited_removed_lead", "Not saved.")}</span>{" "}
            {t(
              "cited_removed_text",
              "This would remove what other documents cite as evidence. Change those citations first.",
            )}
          </p>
          {list(props.removed)}
        </Show>
        <Show when={props.changed.length > 0}>
          <p role="alert">
            <span class="font-semibold">{t("cited_changed_lead", "Not saved yet.")}</span>{" "}
            {t(
              "cited_changed_text",
              "This changes what other documents cite as evidence. If you save, each citation is marked “changed since cited”.",
            )}
          </p>
          {list(props.changed)}
        </Show>
        <div class="flex justify-end gap-2">
          <button type="button" class={buttonClass("ordinary", "md")} onClick={props.onClose} autofocus>
            {t("cancel", "Cancel")}
          </button>
          <Show when={props.removed.length === 0}>
            <button type="button" class={buttonClass("danger", "md")} onClick={() => props.onSave("changes")}>
              {t("cited_save_anyway", "Save anyway")}
            </button>
          </Show>
          <Show when={props.removed.length > 0 && admin()}>
            <button type="button" class={buttonClass("danger", "md")} onClick={() => props.onSave("removals")}>
              {t("cited_remove_anyway", "Remove anyway (admin)")}
            </button>
          </Show>
        </div>
      </div>
    </Modal>
  );
}
