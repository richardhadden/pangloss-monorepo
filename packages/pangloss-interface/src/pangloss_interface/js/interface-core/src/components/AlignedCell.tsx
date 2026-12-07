// The cells of rows lined up (`schema/align.ts`): what a row holds in one column, marked against the column before it,
// as history's compare page and its restore dialog draw them, and comparison's page of two statements side by side
import { createMemo, For, Match, Show, Switch } from "solid-js";
import { useModels, useTranslations } from "../context";
import { kindRule, kindTint } from "../primitives";
import { CITED_BASIS, getModel, isCitation } from "../schema";
import type { AlignedRow, Mark } from "../schema/align";
import { alike, wordDiff } from "../schema/wordDiff";
import type { ModelDefinition } from "../types";
import { headBarClass, headLabelClass, headRestClass, plainTint, typeChipClass } from "./form/styles";
import { ItemValue } from "./ItemContents";

/** The name of a field of a model, by its key, in the language of the page; the label (which the models do not export
 * as a field) as the form calls it */
export function useFieldName() {
  const { t, fieldName } = useTranslations();
  return (model: ModelDefinition, key: string): string => {
    if (key === "label") return t("label", "Label");
    const field = model.fields.find((each) => each.key === key);
    return fieldName(model.name, field?.name ?? key);
  };
}

type Data = Record<string, unknown>;

const isObject = (value: unknown): value is Data =>
  typeof value === "object" && value !== null && !Array.isArray(value);

// (whole class names, so that Tailwind finds them)
/** The background of a cell of the compare page, by how it differs from the one to its left */
export const CELL_TONE: Record<Mark, string> = {
  same: "",
  // (flat: a hatching of lines a pixel wide is a blur on an ordinary screen, as the patterns of the spaces' bands were)
  absent: "bg-slate-100",
  added: "bg-green-50 shadow-[inset_3px_0_0_var(--color-green-500)]",
  removed: "bg-red-50 shadow-[inset_3px_0_0_var(--color-red-500)]",
  changed: "bg-amber-50 shadow-[inset_3px_0_0_var(--color-amber-500)]",
};

const WORD_TONE = {
  same: "",
  added: "rounded-[2px] bg-green-200/80 text-green-950",
  removed: "rounded-[2px] bg-red-200/80 text-red-950 line-through decoration-red-600/60",
};

/**
 * The words of a text that changed: those taken out struck through in red, those put in green. Two texts with too
 * little in common to be one text changed (`alike`) are not mixed word by word: the one it was, struck through, and
 * then the one it is, each whole; or only the one it is, where the other is shown beside it (`beside`).
 */
export function Words(props: { before: string; after: string; beside?: boolean }) {
  const pieces = createMemo(() => wordDiff(props.before, props.after));
  return (
    <Show
      when={alike(props.before, props.after, pieces())}
      fallback={
        <div class="flex w-full min-w-0 flex-col gap-1.5 text-sm break-words whitespace-pre-wrap" data-testid="history-replaced">
          <Show when={!props.beside}>
            <span class="opacity-60 line-through decoration-red-600/60" data-testid="history-was">
              {props.before}
            </span>
          </Show>
          <span>{props.after}</span>
        </div>
      }
    >
      <span class="w-full text-sm break-words whitespace-pre-wrap" data-testid="history-words">
        <For each={pieces()}>
          {(piece) => (
            <span class={WORD_TONE[piece.kind]} data-kind={piece.kind}>
              {piece.text}
            </span>
          )}
        </For>
      </span>
    </Show>
  );
}

/** A part as a head: an entity's chip, what a citation cites, or the type (a chip in its colour) and the label of a
 * nested part */
export function PartHead(props: { value: unknown; row: AlignedRow }) {
  const definitions = useModels();
  const { modelName } = useTranslations();
  const type = () => (isObject(props.value) && typeof props.value.type === "string" ? props.value.type : "");
  const model = () => getModel(definitions, type());
  return (
    <Show
      // (a citation is what it cites wherever it is, beside a part of another type too)
      when={!props.row.entity && !isCitation(type()) && type() !== CITED_BASIS}
      fallback={
        <div class={{ "opacity-60": isObject(props.value) && props.value.missing === true }}>
          <ItemValue value={props.value} field={props.row.field} />
        </div>
      }
    >
      <div class={[headBarClass, "w-full"]}>
        <span
          data-type-info={type()}
          class={[
            typeChipClass,
            kindTint(model()?.kind, model()?.interfaceMeta?.colour) || plainTint,
            kindRule(model()?.kind, model()?.interfaceMeta?.colour),
          ]}
        >
          {modelName(type())}
        </span>
        <span class={headRestClass}>
          <Show when={isObject(props.value) && typeof props.value.label === "string"}>
            <span class={headLabelClass}>{(props.value as Data).label as string}</span>
          </Show>
        </span>
      </div>
    </Show>
  );
}

/** What a row holds in one version: its value, or its part's head */
export function RowValue(props: { row: AlignedRow; value: unknown }) {
  return (
    <Show when={props.value !== undefined}>
      <Show when={props.row.kind === "head"} fallback={<ItemValue value={props.value} field={props.row.field} />}>
        <PartHead value={props.value} row={props.row} />
      </Show>
    </Show>
  );
}

/**
 * The value of a row in version `index`, showing how it differs from the version before: the words of a text, or what
 * it was (struck through) and what it is. `beside`: the one it is marked against is shown in the cell beside it (two
 * items compared), so a text that is another text altogether is shown as it is, without the other over it
 */
export function ChangedValue(props: { row: AlignedRow; index: number; beside?: boolean }) {
  const before = () => (props.index > 0 ? props.row.cells[props.index - 1]!.value : undefined);
  const here = () => props.row.cells[props.index]!.value;
  const mark = () => props.row.cells[props.index]!.mark;
  return (
    <Switch fallback={<RowValue row={props.row} value={here()} />}>
      <Match when={mark() === "changed" && typeof before() === "string" && typeof here() === "string"}>
        <Words before={before() as string} after={here() as string} beside={props.beside} />
      </Match>
      <Match when={mark() === "changed"}>
        <div class="flex w-full min-w-0 flex-col gap-1.5">
          <div class="flex min-w-0 flex-wrap gap-2 opacity-60 line-through decoration-red-600/60" data-testid="history-was">
            <RowValue row={props.row} value={before()} />
          </div>
          <div class="flex min-w-0 flex-wrap gap-2">
            <RowValue row={props.row} value={here()} />
          </div>
        </div>
      </Match>
      <Match when={mark() === "removed"}>
        <div class="flex min-w-0 flex-wrap gap-2 opacity-60 line-through decoration-red-600/60" data-testid="history-was">
          <RowValue row={props.row} value={before()} />
        </div>
      </Match>
    </Switch>
  );
}
