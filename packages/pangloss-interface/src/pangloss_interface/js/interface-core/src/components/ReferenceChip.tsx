import { children, createMemo, For, lazy, Loading, Show } from "solid-js";
import { references } from "../api";
import { useApi, useComponent, useCustom, useModels, useTranslations } from "../context";
import { createInBrowser, kindRule, kindTint } from "../primitives";
import { getModel, itemHref } from "../schema";
import type { ReferenceChipProps } from "../types";
import { Customised } from "./Customised";
import { AssertionMark, SpaceBands } from "./SpaceBands";
import { typeChipClass } from "./form/styles";
import { usePageEntity } from "./nesting";

// (a chip has them only in a form: a chip on any other page does not need the clipboard's code)
const ClipButtons = lazy(() => import("./form/ClipButtons"));

/**
 * A small chip for something that is referred to: its type on the left (tinted by its kind or
 * the colour of its model, and framed in it, as the type at the head of a block is) and its label
 * on the right, as tall as the head of a block. A link if it has an `href`. The
 * properties of the edge to it, if any, are its end: each a part of the chip, as its edge model writes it.
 * For the entity whose page it is, in the list of what refers to it, it is not a link, and is all in its colour.
 */
export function ReferenceChip(props: ReferenceChipProps) {
  const here = useHere(props);
  // (made once: asked whether there are any, and drawn. Read twice, the buttons were made twice, and a chip with
  // buttons that the server had rendered was not taken over in the browser: "Hydration key miss")
  const actions = children(() => props.actions);
  const custom = useCustom();
  const skip = () => props.onRemove !== undefined || actions() !== undefined;
  // (a module's card is not told of a merge: the chip says it beside the card, as the default chip does beside itself)
  const carded = () => !skip() && custom(props.type, "viewCard") !== undefined;
  // (a card of an interface module that the model names is used instead)
  const chip = () => (
    <Customised
      slot="viewCard"
      type={props.type}
      skip={skip()}
      props={{
        type: props.type,
        label: props.label,
        href: here() ? undefined : props.href,
        context: "reference",
      }}
      fallback={<DefaultReferenceChip {...props} actions={actions()} />}
    />
  );
  return (
    <Show when={carded() && props.mergedInto} fallback={chip()}>
      <span class="inline-flex max-w-full min-w-0 items-center gap-2">
        {chip()}
        <MergedInto id={props.mergedInto!} />
      </span>
    </Show>
  );
}

// (whether the chip leads to the page it is on: by its address, as a chip is given no id)
function useHere(props: ReferenceChipProps): () => boolean {
  const entity = usePageEntity();
  return () => {
    const id = entity();
    return id !== undefined && props.href?.split(/[?#]/)[0] === itemHref({ type: props.type, id });
  };
}

/**
 * The chip itself, never a module's card: for a card that wants to look like the chip where it is a
 * reference (a type of a typology), as it does in a form
 */
export function DefaultReferenceChip(props: ReferenceChipProps) {
  const definitions = useModels();
  const { t, modelName } = useTranslations();
  const model = () => getModel(definitions, props.type);
  const here = useHere(props);
  const { fieldName } = useTranslations();
  // (a value with a unit is the value and the unit, `19%`; another, its field's name and the value)
  const properties = () => {
    const edge = props.edgeModel ? getModel(definitions, props.edgeModel) : undefined;
    return Object.entries(props.edgeProperties ?? {})
      .filter(([, value]) => value !== null && value !== undefined && value !== "")
      .map(([key, value]) => {
        const field = (edge?.fields ?? []).find((each) => each.key === key);
        const marker = field?.kind === "literal" ? field.markers?.find((each) => each.name === "Slider") : undefined;
        if (typeof marker?.unit === "string") return { key, text: `${String(value)}${marker.unit}` };
        const name = field && edge ? fieldName(edge.name, field.name) : key;
        return { key, text: `${name} ${String(value)}` };
      });
  };
  const body = () => (
    <>
      {/* (`data-tint`: what was just added flashes in its colour: `revealAdded`) */}
      <span
        data-type-info={props.type}
        data-tint
        class={[
          typeChipClass,
          kindTint(model()?.kind, model()?.interfaceMeta?.colour),
          kindRule(model()?.kind, model()?.interfaceMeta?.colour),
        ]}
      >
        {modelName(props.type)}
      </span>
      <span
        class={[
          "min-w-0 truncate border-y-[0.5px] px-2 py-1 text-sm",
          here() ? "font-semibold" : "border-slate-400/70",
          here() ? kindTint(model()?.kind, model()?.interfaceMeta?.colour) : "",
          here() ? kindRule(model()?.kind, model()?.interfaceMeta?.colour) : "",
        ]}
        aria-current={here() ? "page" : undefined}
        title={here() ? t("chip_this_page", "The page you are on") : undefined}
      >
        {props.label}
      </span>
      {/* (what its path says of it, where that is not simply that it is so: a part of the chip, after the label) */}
      <AssertionMark path={props.path} class="flex shrink-0 items-center border-y-[0.5px] border-slate-400/70 pr-2" />
    </>
  );
  const frame =
    // (only its right side: the type has a frame of its own colour, and the label and buttons are framed top and bottom)
    "inline-flex max-w-full min-w-0 items-stretch overflow-hidden rounded-xs border-r-[0.5px] border-slate-400/70 bg-slate-100/70";
  return (
    <SpaceBands spaces={props.spaces ?? []} depth={0}>
      <span class="inline-flex max-w-full min-w-0 items-center gap-2">
        {/* (the remove button is the end of the chip, so the link is inside the frame, not the frame itself) */}
        <span class={frame}>
          <Show
            when={props.href !== undefined && !here()}
            fallback={<span class="flex min-w-0 items-stretch">{body()}</span>}
          >
            <a
              href={props.href}
              class="flex min-w-0 items-stretch hover:bg-slate-200/70 active:bg-slate-300/70"
            >
              {body()}
            </a>
          </Show>
          <For each={properties()}>
            {(property) => (
              <span
                class="flex shrink-0 items-center border-y-[0.5px] border-l-[0.5px] border-slate-400/70 bg-white/70 px-2 text-sm text-slate-600 tabular-nums"
                data-edge-property={property.key}
              >
                {property.text}
              </span>
            )}
          </For>
          {props.actions}
          <Show when={props.onCopy}>
            <Loading fallback={null}>
            <ClipButtons
              name={props.label}
              buttonClass="flex w-7 shrink-0 cursor-pointer items-center justify-center border-y-[0.5px] border-l-[0.5px] border-slate-400/70 text-slate-500 select-none hover:bg-slate-300/60 disabled:cursor-default disabled:opacity-40 disabled:hover:bg-transparent"
              onCopy={() => props.onCopy?.()}
              onCut={props.onCut}
              cutOff={props.held}
            />
            </Loading>
          </Show>
          <Show when={props.onRemove}>
            <button
              type="button"
              class="flex w-7 shrink-0 cursor-pointer items-center justify-center border-y-[0.5px] border-l-[0.5px] border-slate-400/70 text-xs text-red-800 select-none hover:bg-red-400/30 disabled:cursor-default disabled:opacity-40 disabled:hover:bg-transparent"
              aria-label={props.removeLabel ?? t("remove", "Remove")}
              title={props.held ?? props.removeLabel ?? t("remove", "Remove")}
              disabled={props.held !== undefined}
              onClick={() => props.onRemove?.()}
            >
              ✕
            </button>
          </Show>
        </span>
        {/* (an entity merged into another that a relation still names, `KeepOnMerge()`: said beside it, not in it) */}
        <Show when={props.mergedInto}>
          <MergedInto id={props.mergedInto!} />
        </Show>
      </span>
    </SpaceBands>
  );
}

/**
 * Beside the chip of an entity merged into another (`mergedInto`, which a reference read in a document has where a
 * relation that a merge leaves where it is, `KeepOnMerge()`, still names it): small and muted, "merged into", then the
 * chip of the one it was merged into, read in the browser by its id (`/api/references`; until then, and if it is not
 * found, the words alone)
 */
function MergedInto(props: { id: string }) {
  const { t } = useTranslations();
  const inBrowser = createInBrowser();
  return (
    <span class="inline-flex min-w-0 items-center gap-2" data-testid="merged-into" data-id={props.id}>
      <span class="shrink-0 text-xs whitespace-nowrap text-slate-500 select-none">{t("chip_merged_into", "merged into")}</span>
      <Show when={inBrowser()}>
        <Loading fallback={null}>
          <Survivor id={props.id} />
        </Loading>
      </Show>
    </span>
  );
}

// (the chip of the entity another was merged into, as `/api/references` says it is now)
function Survivor(props: { id: string }) {
  const api = useApi();
  const ReferenceChip = useComponent("ReferenceChip");
  const found = createMemo(() => references(api, [props.id]).then((all) => all[0] ?? null));
  return (
    <Show when={found()}>
      {(survivor) => (
        <ReferenceChip type={survivor().type} label={survivor().label} href={itemHref(survivor())} />
      )}
    </Show>
  );
}
