import { action, children, createEffect, createMemo, createOptimistic, createRenderEffect, createSignal, onSettled, snapshot, untrack, For, Match, Show, Switch } from "solid-js";
import type { Accessor, ParentProps } from "solid-js";
import type { JSX } from "@solidjs/web";
import {
  createItemFormState,
  ItemFormProvider,
  useApi,
  useComponent,
  useItemForm,
  useModels,
  useModules,
  useToasts,
  useTranslations,
} from "../../context";
import type { ItemFormState } from "../../context";
import { buttonClass, kindRule, kindSolid, kindTint, spaceBand } from "../../primitives";
import {
  blankItem,
  createFormHooks,
  derivesLabel,
  isAutomatic,
  cleanForSave,
  choicesOf,
  DEGREE_STEPS,
  degreeField,
  choiceValue,
  inSpaces,
  spaceOptions,
  envOf,
  filled,
  getModel,
  labelledContents,
  headlessIn,
  lengthBound,
  formMenuGroups,
  menuGroups,
  negate,
  negatedValue,
  negationFor,
  optionFor,
  reachFor,
  spaceContents,
  unnegate,
  relationLayout,
  resolveOptions,
  wrapEntity,
  editableFields,
  urlsField,
  companionToSend,
  creationContext,
  entitySlotPaths,
  formPathOf,
  getAt,
  isEntitySlot,
  offeredCompanions,
  refusalsByForm,
  sentPartIndexes,
  startCompanion,
  withNewEntity,
} from "../../schema";
import type {
  CitationPlace,
  Choice,
  CompanionSent,
  CreationContext,
  Env,
  FormData,
  LabelledContent,
  MenuGroup,
  Path,
} from "../../schema";
import type {
  AnnotatedValueField,
  CompanionDefinition,
  EmbeddedField,
  FieldDefinition,
  ModelDefinition,
  NewItemForm,
  RelationField,
  RelationOption,
} from "../../types";
import { ApiError, createItem, createWithCompanions } from "../../api";
import type { CitedBy, Summary } from "../../api";
import { headingSize, LABEL_LINES, LabelToggle } from "../ItemHeading";
import {
  CITATION,
  CITED_BASIS,
  CitationChips,
  CitationPicker,
  CitedBasisChips,
  citedIn,
  CitedLock,
  UNPROTECTED_CITATION,
  useCitedParts,
} from "../Citation";
import { EntityPicker } from "./EntityPicker";
import { EditItemFields, NewItemFields } from "./NewItemActions";
import { rememberEntity } from "./recent";
import { JsonEditor, LiteralEditor } from "./LiteralEditor";
import {
  addSlotClass,
  choiceButtonClass,
  fieldGridClass,
  fieldRowClass,
  fieldRuleClass,
  inputClass,
  joinedButtonClass,
  joinedRemoveClass,
  headBarClass,
  headButtonClass,
  headMenuButtonClass,
  headRestClass,
  headRestOpenClass,
  nestedClass,
  plainTint,
  smallButtonClass,
  spaceButtonsClass,
  spacePaddingClass,
  spaceTypeClass,
  typeChipClass,
} from "./styles";
import { TypeChooser, TypeGrid, TypeMenu, useSelectTitle } from "./TypeMenu";
import { revealAdded, rowAt } from "./reveal";
import { RetypeButtons } from "./Retype";
import { HeldAboveProvider, HeldAsOne, HeldBy, useHeldSaying, useRowClaim } from "./Held";
import { ClipButtons, EmbeddedPasteSlot, RelationPasteSlot, useClipActions } from "./Clip";
import { FieldProblems, isWrong, useRowProblems, useSaveChecks } from "./Problems";
import { Customised, PartActions } from "../Customised";
import { Head } from "../Head";
import { MenuSelect } from "../search/MenuSelect";
import { useDegreeName } from "../SpaceBands";
import { holdsId, NestingProvider, startsFolded, useNesting, useRevealed } from "../nesting";

const isObject = (value: unknown): value is FormData =>
  typeof value === "object" && value !== null && !Array.isArray(value);

/**
 * Something nested: a head line with its type (a tinted chip), what it is called, any `buttons` of
 * its own (a document's, to change its type), and a remove button (the bar itself folds it); under it, its fields, indented, with a rule in the colour of its type down the left.
 */
function Block(
  props: ParentProps<{
    type: string;
    label?: string;
    tint: string;
    rule: string;
    onRemove?: () => void;
    /** Puts it on the clipboard, copied or cut */
    clip?: { copy: () => void; cut: () => void };
    /**
     * Who else is writing in it, in a form several people edit: it is not removed, cut or given another type
     * meanwhile (the room would refuse it: live-editing-plan.md, step 3.4)
     */
    held?: { user: string; name: string | null };
    /** The published documents that cite it: a lock on the bar shows them (`CitedLock`) */
    cited?: CitedBy[];
    /**
     * Why it is not removed or cut, if it is not: it is, or holds, something other documents cite (the save would be
     * refused). The remove and cut buttons are off, with this as their title
     */
    locked?: string;
    /** The id of the item it is (a document inside the one edited), to find it by: `?show=` scrolls to it */
    itemId?: string;
    /** Buttons before the fold (they may open menus, so the bar does not cut off what is over its edge) */
    buttons?: JSX.Element;
    /**
     * What leads the bar, straight after its type: what an interface module adds to the part (`partActions`), apart
     * from the buttons that cut, copy and remove it at the other end, so that one is not pressed for the other
     */
    lead?: JSX.Element;
    /** Open though it is nested deep enough to start folded (what is to be shown is inside it) */
    startOpen?: boolean;
    /** What it holds, shown as chips on the bar while it is folded (for what has no label of its own to show there) */
    contents?: LabelledContent[];
  }>,
) {
  const citedParts = useCitedParts();
  const { t, modelName, fieldName } = useTranslations();
  const ReferenceChip = useComponent("ReferenceChip");
  // (a block this deep starts folded, and what it holds is made when it is unfolded: see `nesting.ts`)
  const nesting = useNesting();
  const { folds } = useItemForm();
  const [folded, setFolded] = createSignal(untrack(folds.allFolded) || (startsFolded(nesting) && !untrack(() => props.startOpen)));
  // (the button in the console: not a click from before this block was made)
  const orderMadeAfter = untrack(folds.order);
  createEffect(folds.order, (order) => {
    if (order && order !== orderMadeAfter) setFolded(order.fold || startsFolded(nesting));
  });
  onSettled(() => folds.register());
  // (made once: each read of a prop that is elements makes them again, and one read only to ask whether there
  // are any left a second set, of which the browser said "Hydration key miss ... a detached element was created")
  const buttons = children(() => props.buttons);
  const lead = children(() => props.lead);
  const saying = useHeldSaying();
  const heldTitle = () => saying(props.held)?.says;
  return (
    // (scrolled to, it stops clear of the console bar, with room for a line of what it is in)
    <div class="flex w-full min-w-0 scroll-mt-28 flex-col" data-item-id={props.itemId}>
      <div class={headBarClass}>
        <span data-type-info={props.type} data-tint class={[typeChipClass, props.tint || plainTint, props.rule]}>
          {modelName(props.type)}
        </span>
        {/* (open where something on it opens over the page: a menu, the citations of the lock) */}
        <div class={buttons() || (props.cited?.length ?? 0) > 0 ? headRestOpenClass : headRestClass}>
          {lead()}
          {/* (the grey of the bar, with the label in it, folds it; folded, a ▸ says so) */}
          <div class="relative flex min-w-0 flex-1">
            <button
              type="button"
              class="flex min-w-0 flex-1 cursor-pointer items-center gap-2 px-3 py-1 text-left text-sm hover:bg-slate-400/20 focus-visible:bg-slate-400/20 focus-visible:outline-none"
              aria-expanded={folded() ? "false" : "true"}
              aria-label={t("fold", "Fold or unfold {name}", { name: modelName(props.type) })}
              title={t("fold", "Fold or unfold {name}", { name: modelName(props.type) })}
              onClick={() => setFolded(!folded())}
            >
              <Show when={folded()}>
                <span aria-hidden="true" class="shrink-0 text-xs text-slate-500">
                  ▸
                </span>
              </Show>
              <span class="min-w-0 truncate">{props.label}</span>
            </button>
            {/* (over the button, not in it, as a chip can be a link; a click goes through to the button) */}
            <Show when={folded() && props.contents?.length}>
              <div data-folded-contents class="pointer-events-none absolute inset-y-0 right-2 left-7 flex items-center gap-2 overflow-hidden">
                <For each={props.contents}>
                  {(item) => (
                    <span class="flex min-w-0 items-center gap-1.5">
                      <For each={item.fields}>
                        {(field) => (
                          <span class="shrink-0 text-xs font-semibold text-slate-500 uppercase">{fieldName(field.model, field.name)}</span>
                        )}
                      </For>
                      <ReferenceChip type={item.type} label={item.label} />
                    </span>
                  )}
                </For>
              </div>
            </Show>
          </div>
          {/* (what changes its type, and the like: off while someone else writes in it) */}
          <Show when={props.held} fallback={buttons()}>
            <div class="contents *:opacity-40" inert title={heldTitle()}>
              {buttons()}
            </div>
          </Show>
          {/* (cited by other documents: who, on a press) */}
          <Show when={(props.cited?.length ?? 0) > 0}>
            <CitedLock
              by={props.cited!}
              head={citedParts.head}
              class={[headButtonClass, "text-slate-600 hover:bg-slate-400/30"].join(" ")}
            />
          </Show>
          {/* (cut, copy, remove) */}
          <Show when={props.clip}>
            <ClipButtons
              name={props.label || modelName(props.type)}
              buttonClass={[headButtonClass, "text-slate-500 hover:bg-slate-400/30 disabled:cursor-default disabled:opacity-40 disabled:hover:bg-transparent"].join(" ")}
              onCopy={() => props.clip!.copy()}
              onCut={() => props.clip!.cut()}
              cutOff={heldTitle() ?? props.locked}
            />
          </Show>
          <Show when={props.onRemove}>
            <button
              type="button"
              class={[headButtonClass, "text-red-800 hover:bg-red-400/30 disabled:cursor-default disabled:opacity-40 disabled:hover:bg-transparent"]}
              disabled={!!props.held || props.locked !== undefined}
              title={heldTitle() ?? props.locked}
              data-cited-locked={props.locked === undefined ? undefined : ""}
              data-held={props.held ? props.held.user : undefined}
              aria-label={t("remove_item", "Remove {name}", { name: modelName(props.type) })}
              onClick={() => props.onRemove?.()}
            >
              ✕
            </button>
          </Show>
        </div>
      </div>
      <Show when={!folded()}>
        {/* (the rule starts at the bar: what is under it hangs from the head) */}
        <div class={["ml-2 pt-4", nestedClass, props.rule]}>
          <NestingProvider value={nesting + 1}>{props.children}</NestingProvider>
        </div>
      </Show>
    </div>
  );
}


/**
 * One labelled row of a form: the name on the left, the editor on the right. A required field has
 * a mark after its name, green once it is `met` (something is in it, and nothing wrong). The row of the field at
 * `path` shows what was found wrong in it when it was saved: its name turns red, with why under it. (An interface
 * module's row in a form is one too: `FieldRow`.)
 */
export function FieldRow(
  props: ParentProps<{
    name: string;
    path?: Path;
    required?: boolean;
    met?: boolean;
    description?: string | null;
    bare?: boolean;
    /** Drawn before the name */
    icon?: JSX.Element;
  }>,
) {
  const problems = useRowProblems(() => props.path);
  const bad = () => problems().some(isWrong);
  const held = useRowClaim(() => props.path);
  return (
    <Show
      when={!props.bare}
      fallback={
        <div class={[fieldRowClass, "relative"]} data-problem={bad() ? "" : undefined} {...held.row}>
          <div class={["col-span-full min-w-0", { "opacity-60": !!held.by() }]} inert={!!held.by()}>
            <FieldProblems problems={problems()} path={props.path ?? []} />
            <HeldAboveProvider value={held.within}>{props.children}</HeldAboveProvider>
          </div>
          <HeldBy by={held.by()} />
        </div>
      }
    >
      <div class={[fieldRowClass, "relative"]} data-problem={bad() ? "" : undefined} {...held.row}>
        <dt
          class={[
            "pt-2 text-xs font-semibold uppercase transition-colors",
            { "text-slate-500": !bad(), "text-red-700": bad() },
          ]}
        >
          <Show when={props.icon} fallback={props.name}>
            {props.icon}
            {props.name}
          </Show>
          <Show when={props.required}>
            <span
              aria-hidden="true"
              class={["transition-colors", { "text-green-600": !!props.met && !bad() }]}
            >
              {" *"}
            </span>
          </Show>
          <Show when={props.description}>
            <span class="mt-0.5 block text-xs font-normal text-slate-400 normal-case">{props.description}</span>
          </Show>
          <FieldProblems problems={problems()} path={props.path ?? []} />
        </dt>
        <dd class={["flex min-w-0 flex-col items-start gap-1", { "opacity-60": !!held.by() }]} inert={!!held.by()}>
          <HeldAboveProvider value={held.within}>{props.children}</HeldAboveProvider>
        </dd>
        <HeldBy by={held.by()} />
      </div>
    </Show>
  );
}

/**
 * The editors of the fields of a model, each in its row, in the order of the model, for the
 * object at `path` of the form. `env` says what the type variables of a generic model stand for
 * here; `skip` leaves fields out (those only in the database, and read-only ones, are never shown), and `bare` is the
 * field (a reified relation's target) shown without its name, first: what the thing holds, then what is said of it.
 */
export function ModelFields(props: {
  model: ModelDefinition;
  path: Accessor<Path>;
  env: Env;
  skip?: string[];
  bare?: string;
  /** Rows before those of the fields (an interface module's: each a `FieldRow`) */
  before?: JSX.Element;
  /** What a field is taken to be when it is not set, by key: shown as chosen (a choice), not written */
  defaults?: Record<string, unknown>;
  /** Rows before the fields (`FieldRow`s): those an interface module adds to a new item's form */
  lead?: JSX.Element;
}) {
  const form = useItemForm();
  const { fieldName } = useTranslations();
  // (not those only in the database: the server works them out, whatever is sent; nor those something else keeps up
  // to date, or the model says its forms do not show, which the item's page shows: what the form loaded of them is
  // sent back as it was)
  const editable = () => editableFields(props.model);
  const fields = () => [
    ...editable().filter((field) => field.key === props.bare),
    ...editable().filter((field) => field.key !== props.bare),
  ];
  return (
    <dl class={fieldGridClass}>
      {props.before}
      {props.lead}
      <For each={fields()}>
        {(field) => (
          <Show when={!(props.skip ?? []).includes(field.key)}>
            <FieldRow
              name={fieldName(props.model.name, field.name)}
              path={[...props.path(), field.key]}
              required={field.required}
              met={filled(form.get([...props.path(), field.key]))}
              description={field.description}
              bare={field.key === props.bare}
            >
              <FieldEditor
                field={field}
                modelName={props.model.name}
                path={() => [...props.path(), field.key]}
                env={props.env}
                bare={field.key === props.bare}
                fallback={props.defaults?.[field.key]}
              />
            </FieldRow>
          </Show>
        )}
      </For>
    </dl>
  );
}

/**
 * What a Document or an Entity has beside its fields: its label and, if it can have them, its URIs.
 * With `title` (the item the page or the dialog is for) the label is a heading,
 * a large box above the rest, rather than a row like the fields.
 */
export function ItemFields(props: {
  model: ModelDefinition;
  path: Accessor<Path>;
  title?: boolean;
  /** The cursor starts in the box of the label (`title`), as on the page of a new item */
  focusLabel?: boolean;
  /** It is the form that edits an item: for the rows interface modules add (`editItemFields`) */
  editing?: boolean;
  /** The form of the new item it is (the page's, or a dialog's): for the rows interface modules add (`newItemFields`) */
  newItem?: NewItemForm;
}) {
  const form = useItemForm();
  const { t } = useTranslations();
  const urls = () => urlsField(props.model);
  const text = (key: string) => {
    const value = form.get([...props.path(), key]);
    return typeof value === "string" ? value : "";
  };
  // (a label its template works out: locked, with a pencil to write it by hand, and ↺ to have it worked out again.
  // implementation_docs/label-templates.md)
  const derived = () => derivesLabel(props.model);
  const automatic = () => {
    const node = form.get(props.path());
    return derived() && typeof node === "object" && node !== null && isAutomatic(node as FormData);
  };
  const setAutomatic = (auto: boolean) => form.set([...props.path(), "labelAuto"], auto);
  const labelInput = (classes: string) => (
    <div class="flex w-full min-w-0 items-center gap-1">
      <input
        type="text"
        class={[classes, { "bg-slate-100/80 text-slate-600": automatic() }]}
        aria-label={t("label", "Label")}
        aria-required={props.model.requireLabel ? "true" : undefined}
        readonly={automatic()}
        placeholder={automatic() ? t("label_worked_out", "Worked out from what is filled in") : undefined}
        value={text("label")}
        onInput={(event) => form.set([...props.path(), "label"], event.currentTarget.value)}
      />
      <Show when={derived()}>
        <LabelLock automatic={automatic()} onChange={setAutomatic} />
      </Show>
    </div>
  );
  return (
    <div class="flex flex-col gap-5">
      <Show when={props.title}>
        <TitleBox
          value={text("label")}
          label={t("label", "Label")}
          path={[...props.path(), "label"]}
          required={props.model.requireLabel}
          focus={props.focusLabel}
          lockable={derived()}
          readOnly={automatic()}
          onLock={setAutomatic}
          placeholder={automatic() ? t("label_worked_out", "Worked out from what is filled in") : undefined}
          onInput={(value) => form.set([...props.path(), "label"], value)}
        />
      </Show>
      <Show when={!props.title || urls()}>
        <dl class={fieldGridClass}>
          <Show when={!props.title}>
            <FieldRow
              name={t("label", "Label")}
              path={[...props.path(), "label"]}
              required={props.model.requireLabel}
              met={text("label") !== ""}
            >
              {labelInput(inputClass)}
            </FieldRow>
          </Show>
          <Show when={urls()}>
            {(field) => (
              <FieldRow name={t("uris", "URIs")} path={[...props.path(), field().key]}>
                <LiteralEditor
                  type={{ type: "list", item: field().item }}
                  path={() => [...props.path(), field().key]}
                  label={t("uris", "URIs")}
                />
              </FieldRow>
            )}
          </Show>
        </dl>
      </Show>
      {/* (a rule between the label's row and the first field, as between fields; the heading has its own) */}
      <div class={{ [`border-t pt-5 ${fieldRuleClass}`]: !props.title || !!urls() }}>
        <ModelFields
          model={props.model}
          path={props.path}
          env={{}}
          lead={
            <>
              <Show when={props.newItem}>
                {(form) => <NewItemFields type={props.model.name} model={props.model} form={form()} />}
              </Show>
              <Show when={props.editing}>
                <EditItemFields type={props.model.name} model={props.model} get={form.get} />
              </Show>
            </>
          }
        />
      </div>
    </div>
  );
}

/**
 * The button beside a label that a template works out: the pencil (it is locked: write it by hand), or ↺ (it was
 * written by hand: have it worked out again from what the item holds)
 */
function LabelLock(props: { automatic: boolean; onChange: (automatic: boolean) => void }) {
  const { t } = useTranslations();
  const name = () =>
    props.automatic
      ? t("label_write_by_hand", "Write the label by hand")
      : t("label_work_out", "Work the label out from what is filled in");
  return (
    <button
      type="button"
      class={buttonClass("ordinary", "sm", true)}
      aria-label={name()}
      title={name()}
      aria-pressed={props.automatic ? "false" : "true"}
      onClick={() => props.onChange(!props.automatic)}
    >
      <svg
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        stroke-width="1.5"
        stroke-linecap="square"
        class="size-3.5"
        aria-hidden="true"
      >
        <Show
          when={props.automatic}
          fallback={<path d="M4 12a8 8 0 1 0 2.5-5.8M4 4v4h4" />}
        >
          <path d="M17 3a2.85 2.83 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5Z" />
        </Show>
      </svg>
    </button>
  );
}

/**
 * The label of the item as a heading: a box in large type, one line high, that grows a line at a
 * time as a long label wraps (to the width of the page, and again when that changes). A label is
 * one line of text, only wrapped: Enter makes no new line, and the line breaks of what is pasted
 * are spaces. What was found wrong with it is shown as at a row: the rule and what it says red.
 * A long label is in smaller type, and no more than five lines high (the rest is scrolled to)
 * until it is opened, as on the item's page (`ItemHeading`).
 */
function TitleBox(props: {
  value: string;
  label: string;
  path: Path;
  required?: boolean;
  focus?: boolean;
  /** A label its template can work out: `LabelLock` beside it */
  lockable?: boolean;
  /** Worked out by its template: not typed in (`LabelLock` unlocks it) */
  readOnly?: boolean;
  onLock?: (automatic: boolean) => void;
  placeholder?: string;
  onInput: (value: string) => void;
}) {
  const problems = useRowProblems(() => props.path);
  const bad = () => problems().some(isWrong);
  let box: HTMLTextAreaElement | undefined;
  const [long, setLong] = createSignal(false);
  // (plain, beside the signal: the box is sized in the click that opens it)
  let whole = false;
  const [open, setOpen] = createSignal(false);
  // (as tall as what is in it: first none, so that it can shrink too. A long label, as tall as its first lines)
  const fit = () => {
    if (!box) return;
    box.style.height = "auto";
    const all = box.scrollHeight;
    const style = getComputedStyle(box);
    // (without the room below the text, where the top of the next line would show)
    const most = LABEL_LINES * parseFloat(style.lineHeight) + parseFloat(style.paddingTop);
    // (not a number where there is no layout: then it is not long)
    const tooLong = all > most + parseFloat(style.paddingBottom) + 1;
    setLong(tooLong);
    box.style.height = `${tooLong && !whole ? most : all}px`;
    box.style.overflowY = tooLong && !whole ? "auto" : "hidden";
  };
  // (sized with the DOM, before the page is painted. A label set by code, not typed, may not be in the box yet when
  // this runs: it is put there first, or the box is measured with the old one)
  createRenderEffect(
    () => props.value,
    (value) => {
      if (box && box.value !== value) box.value = value;
      fit();
    },
  );
  // (again once its type is larger or smaller)
  createEffect(
    () => headingSize(props.value),
    () => fit(),
  );
  onSettled(() => {
    fit();
    // (not a label worked out by its template, which is not typed in. A page reached by a link may be settled before it
    // is put in the document, while the page before is still on show (a navigation held, `usePagePending`): the box
    // takes the focus once it is in the document, a frame or a few later, for up to five seconds)
    let frame: number | undefined;
    const until = Date.now() + 5000;
    const focusWhenShown = () => {
      frame = undefined;
      if (!box) return;
      if (box.isConnected) box.focus();
      else if (Date.now() < until) frame = requestAnimationFrame(focusWhenShown);
    };
    if (props.focus && !props.readOnly) focusWhenShown();
    const stopFocusing = () => frame !== undefined && cancelAnimationFrame(frame);
    // (again when it is wider or narrower: the window, a dialog laid out, a panel opened beside it. Not when only its
    // height changes, which is this)
    if (!box || typeof ResizeObserver === "undefined") return stopFocusing;
    let width = box.clientWidth;
    const observer = new ResizeObserver(() => {
      if (box?.clientWidth === width) return;
      width = box?.clientWidth;
      fit();
    });
    observer.observe(box);
    return () => {
      stopFocusing();
      observer.disconnect();
    };
  });
  return (
    <div class="relative" data-problem={bad() ? "" : undefined}>
      <textarea
        ref={box}
        rows={1}
        readonly={props.readOnly}
        class={[
          "block w-full min-w-0 resize-none overflow-hidden border-b-[0.5px] bg-transparent pt-1 pb-2 leading-snug font-semibold placeholder:font-normal focus:outline-none",
          headingSize(props.value),
          {
            // (room for the lock at the right)
            "pr-9": !!props.lockable,
            "text-slate-600": !!props.readOnly,
            "border-slate-400/70": !bad(),
            "placeholder:text-slate-400": !bad(),
            "focus:border-slate-600": !bad(),
            "border-red-700": bad(),
            "placeholder:text-red-700/70": bad(),
          },
        ]}
        aria-label={props.label}
        aria-invalid={bad() ? "true" : undefined}
        aria-required={props.required ? "true" : undefined}
        placeholder={props.placeholder ?? `${props.label}${props.required ? " *" : ""}`}
        value={props.value}
        onKeyDown={(event) => {
          // (Enter in a one-line field: nothing, rather than a line break, or the form's submit)
          if (event.key === "Enter") event.preventDefault();
        }}
        onInput={(event) => {
          const box = event.currentTarget;
          const flat = box.value.replace(/\r?\n/g, " ");
          if (flat !== box.value) {
            const at = box.selectionStart;
            box.value = flat;
            box.setSelectionRange(at, at);
          }
          props.onInput(flat);
          fit();
        }}
      />
      <Show when={props.lockable}>
        <div class="absolute top-1.5 right-0">
          <LabelLock automatic={!!props.readOnly} onChange={(auto) => props.onLock?.(auto)} />
        </div>
      </Show>
      <Show when={long()}>
        <div class="mt-1 mb-4 flex">
          <LabelToggle
            open={open()}
            onToggle={() => {
              whole = !whole;
              setOpen(whole);
              fit();
            }}
          />
        </div>
      </Show>
      <FieldProblems problems={problems()} path={props.path} />
    </div>
  );
}

/** The editor for one field, by what kind of field it is */
function FieldEditor(props: {
  field: FieldDefinition;
  modelName: string;
  path: Accessor<Path>;
  env: Env;
  /** Shown without its name: its buttons say only what they do */
  bare?: boolean;
  /** What a literal is taken to be when it is not set */
  fallback?: unknown;
}) {
  const { fieldName } = useTranslations();
  const name = () => fieldName(props.modelName, props.field.name);
  return (
    <Switch fallback={<JsonEditor path={props.path} label={name()} />}>
      <Match when={props.field.kind === "literal"}>
        <LiteralEditor
          type={(props.field as Extract<FieldDefinition, { kind: "literal" }>).type}
          validators={(props.field as Extract<FieldDefinition, { kind: "literal" }>).validators}
          markers={(props.field as Extract<FieldDefinition, { kind: "literal" }>).markers}
          path={props.path}
          label={name()}
          fallback={props.fallback}
          model={props.modelName}
          field={props.field.name}
        />
      </Match>
      <Match when={props.field.kind === "list"}>
        <LiteralEditor
          type={{ type: "list", item: (props.field as Extract<FieldDefinition, { kind: "list" }>).item }}
          path={props.path}
          label={name()}
          model={props.modelName}
          field={props.field.name}
        />
      </Match>
      <Match when={props.field.kind === "annotatedValue" && (props.field as AnnotatedValueField).many}>
        <AnnotatedListEditor field={props.field as AnnotatedValueField} path={props.path} label={name()} />
      </Match>
      <Match when={props.field.kind === "annotatedValue" && !(props.field as AnnotatedValueField).many && props.field.nullable}>
        <OptionalAnnotatedEditor field={props.field as AnnotatedValueField} path={props.path} label={name()} />
      </Match>
      <Match when={props.field.kind === "annotatedValue" && !(props.field as AnnotatedValueField).many}>
        <AnnotatedEditor field={props.field as AnnotatedValueField} path={props.path} label={name()} />
      </Match>
      <Match when={props.field.kind === "embedded"}>
        <EmbeddedEditor field={props.field as EmbeddedField} path={props.path} label={name()} />
      </Match>
      <Match when={props.field.kind === "relation"}>
        <RelationEditor field={props.field as RelationField} path={props.path} env={props.env} label={name()} bare={props.bare} />
      </Match>
    </Switch>
  );
}

/** A value with fields of its own (a text and how certain it is): the value, then the rest */
function AnnotatedEditor(props: { field: AnnotatedValueField; path: Accessor<Path>; label: string }) {
  const definitions = useModels();
  const model = () => getModel(definitions, props.field.model);
  return (
    <div class="flex w-full flex-col gap-2">
      <Show
        when={props.field.valueType}
        fallback={<JsonEditor path={() => [...props.path(), "value"]} label={props.label} />}
      >
        <LiteralEditor
          type={props.field.valueType!}
          path={() => [...props.path(), "value"]}
          label={props.label}
        />
      </Show>
      <Show when={model()}>
        <ModelFields model={model()!} path={props.path} env={{}} skip={["value"]} />
      </Show>
    </div>
  );
}

/**
 * An optional value with fields of its own (`WithCertainty[str] | None`): added and taken away as one of a list of them
 * is, with the same buttons (the slot that adds it while there is none; the remove button beside it once there is).
 * Taken away, the field is not sent, and the API stores none; one added and left empty is none too (`cleanForSave`)
 */
function OptionalAnnotatedEditor(props: { field: AnnotatedValueField; path: Accessor<Path>; label: string }) {
  const form = useItemForm();
  const { t } = useTranslations();
  const present = () => isObject(form.get(props.path()));
  let root: HTMLDivElement | undefined;
  return (
    <div ref={root} class="flex w-full flex-col gap-2">
      <Show
        when={present()}
        fallback={
          <button
            type="button"
            class={addSlotClass}
            aria-label={t("add_named", "Add {name}", { name: props.label })}
            onClick={() => {
              form.set(props.path(), {});
              revealAdded(() => root);
            }}
          >
            + {t("add_named", "Add {name}", { name: props.label })}
          </button>
        }
      >
        <div class="flex w-full items-start gap-2">
          <AnnotatedEditor field={props.field} path={props.path} label={props.label} />
          <button
            type="button"
            class={smallButtonClass}
            aria-label={t("remove_item", "Remove {name}", { name: props.label })}
            title={t("remove_item", "Remove {name}", { name: props.label })}
            onClick={() => form.remove(props.path())}
          >
            ✕
          </button>
        </div>
      </Show>
    </div>
  );
}

/** A list of values with fields of their own: each as one is, with a button to remove it, and one to add */
function AnnotatedListEditor(props: { field: AnnotatedValueField; path: Accessor<Path>; label: string }) {
  const form = useItemForm();
  const { t } = useTranslations();
  const items = () => (form.get(props.path()) as unknown[] | undefined) ?? [];
  return (
    <div class="flex w-full flex-col gap-2">
      {/* (by place, not by value: the value changes with every key) */}
      <For each={items()} keyed={false}>
        {(_, index) => (
          <div class="flex w-full items-start gap-2">
            <AnnotatedEditor
              field={props.field}
              path={() => [...props.path(), index]}
              label={`${props.label} ${index + 1}`}
            />
            <button
              type="button"
              class={smallButtonClass}
              aria-label={t("remove_item", "Remove {name}", { name: `${props.label} ${index + 1}` })}
              onClick={() => form.remove([...props.path(), index])}
            >
              ✕
            </button>
          </div>
        )}
      </For>
      <button
        type="button"
        class={addSlotClass}
        aria-label={t("add_to", "Add to {name}", { name: props.label })}
        onClick={(event) => {
          const slot = event.currentTarget;
          const index = items().length;
          form.set([...props.path(), index], {});
          // (the rows are before the slot, in the same element: the new one is the row at its place)
          revealAdded(rowAt(() => slot.parentElement, index));
        }}
      >
        + {t("add", "Add")}
      </button>
    </div>
  );
}

const typeOptions = (types: string[]): RelationOption[] =>
  types.map((type) => ({ kind: "document", type, edgeModel: null }));

/** An embedded object: its types to choose from (a date is an exact date, a range...), then the fields of the one chosen, under a menu to change the type */
function EmbeddedEditor(props: { field: EmbeddedField; path: Accessor<Path>; label: string }) {
  const form = useItemForm();
  const definitions = useModels();
  const { t, modelName } = useTranslations();
  const value = () => {
    const at = form.get(props.path());
    return isObject(at) ? at : undefined;
  };
  const groups = createMemo(() => menuGroups(definitions, typeOptions(props.field.types)));
  const model = () => (value() ? getModel(definitions, String(value()!.type)) : undefined);
  const clip = useClipActions(props.path, () => form.remove(props.path()));
  const choose = (choice: Choice) => {
    const next = getModel(definitions, choice.type);
    // (what the two types have in common is kept when the type is changed)
    const kept = Object.fromEntries(
      Object.entries(value() ?? {}).filter(([key]) => next?.fields.some((field) => field.key === key)),
    );
    const added = !value();
    form.set(props.path(), { ...kept, type: choice.type });
    if (added) revealAdded(() => root);
  };
  let root: HTMLDivElement | undefined;
  return (
    // (its fields are one value: in a form several people edit it is one person's whole while they write anywhere
    // in it, and its type is not changed, nor is it taken out, under them)
    <HeldAsOne path={props.path()}>
    <div ref={root} class="flex w-full min-w-0 flex-col">
      <Show
        when={value()}
        fallback={
          <div class="flex w-full flex-col gap-2">
            <TypeChooser
              groups={groups()}
              label={t("add_named", "Add {name}", { name: props.label })}
              buttonClass={addSlotClass}
              onChoose={choose}
            >
              <EmbeddedPasteSlot
                field={props.field}
                onPaste={(pasted) => {
                  form.set(props.path(), pasted);
                  revealAdded(() => root);
                }}
              />
            </TypeChooser>
          </div>
        }
      >
        {/* (the type chosen, which its menu changes, with the remove button joined on; the corners are
            the parts', not clipped by the frame, which would hide the menu that opens below) */}
        <div class="inline-flex self-start rounded-xs border-[0.5px] border-slate-400/70 bg-slate-100/60">
          <TypeMenu
            groups={groups()}
            label={modelName(String(value()!.type))}
            typeInfo={String(value()!.type)}
            buttonClass="flex cursor-pointer items-center gap-1 rounded-xs px-2 py-1 text-xs font-semibold uppercase select-none hover:bg-slate-300/50 focus:bg-slate-300/50 focus:outline-none"
            onChoose={choose}
          />
          <Show when={clip}>
            <ClipButtons
              name={props.label}
              buttonClass="flex w-6 shrink-0 cursor-pointer items-center justify-center border-l-[0.5px] border-slate-400/70 text-slate-500 select-none hover:bg-slate-300/50 focus:bg-slate-300/50 focus:outline-none"
              onCopy={() => clip!.copy()}
              onCut={() => clip!.cut()}
            />
          </Show>
          <Show when={!props.field.required}>
            <button
              type="button"
              class={[joinedRemoveClass, "rounded-r-xs"]}
              aria-label={t("remove_item", "Remove {name}", { name: props.label })}
              title={t("remove_item", "Remove {name}", { name: props.label })}
              onClick={() => form.remove(props.path())}
            >
              ✕
            </button>
          </Show>
        </div>
      </Show>
      <Show when={model()}>
        <div class={["ml-2 pt-4", nestedClass, "border-slate-300"]}>
          {/* (a model can name an editor of its own, in an interface module: the dates do) */}
          <Customised
            slot="editCard"
            type={String(value()!.type)}
            props={{
              type: String(value()!.type),
              model: model()!,
              field: props.field,
              label: props.label,
              get path() {
                return props.path();
              },
              get value() {
                return value() ?? {};
              },
              onChange: (next) => form.set(props.path(), next),
            }}
            fallback={<ModelFields model={model()!} path={props.path} env={{}} />}
          />
        </div>
      </Show>
    </div>
    </HeldAsOne>
  );
}

/**
 * A relation: the things it holds (one, or a list), each its own editor, and a way to add one. The
 * entities it can hold are a search to find them, with a button under it for each of the rest (a
 * reified relation, a conjunction...); with a `defaultReifiedType`, the search is for what that
 * holds, and an entity found is put in one. A relation with no entities to search for has a menu of
 * the types it can hold, and the same inside each semantic space it can hold.
 */
function RelationEditor(props: {
  field: RelationField;
  path: Accessor<Path>;
  env: Env;
  label: string;
  bare?: boolean;
}) {
  const form = useItemForm();
  const definitions = useModels();
  const notOffered = useNotOffered(() => props.path());
  const { t } = useTranslations();
  const options = createMemo(() => resolveOptions(props.field.options, props.env));
  // (what an item's "not" toggle makes is not in the menu: `formMenuGroups`)
  const groups = createMemo(() => formMenuGroups(definitions, options(), props.env));
  // (what a "not" space had of its own when its toggle took an item out of it, by the item's id: put back with it)
  const unwrapped = new Map<string, FormData>();
  const layout = createMemo(() =>
    relationLayout(definitions, options(), props.env, props.field.defaultReifiedType),
  );
  const searched = () => layout().search.map((reach) => reach.type);
  const items = () => {
    const at = form.get(props.path());
    if (props.field.many) return Array.isArray(at) ? at : [];
    return isObject(at) ? [at] : [];
  };
  const where = () => (props.field.many ? [...props.path(), items().length] : props.path());
  // (the last item is a block, not a chip: what adds is as far below it as the items are from each other)
  const endsInBlock = () => {
    const last = items().at(-1);
    return isObject(last) && getModel(definitions, String(last.type ?? ""))?.kind !== "Entity";
  };
  // (what the form is given and may not change: the new entity in a companion's part)
  const fixed = () => form.fixed?.(props.path()) ?? false;
  // (a list as long as it may be, `MaxLen`, has no way to add more)
  const canAdd = () =>
    !fixed() &&
    (props.field.many ? items().length < (lengthBound(props.field.validators, "max") ?? Infinity) : items().length === 0);
  // (the items, side by side or a line each; drawn with the first)
  let list: HTMLDivElement | undefined;
  // (what an add is about to make, taken before it writes: the item at the place it is given, not the last when the
  // frame comes, which a second add before it would make another)
  const toAdd = () => (props.field.many ? rowAt(() => list, items().length) : () => list);
  const add = (choice: Choice) => {
    const option = optionFor(options(), choice.type);
    const added = toAdd();
    form.set(
      where(),
      choice.spaces.length === 0 && option
        ? blankItem(definitions, choice.type, envOf(option, props.env))
        : choiceValue(definitions, choice),
    );
    revealAdded(added);
  };
  const only = () => choicesOf(groups());
  // (a citation is not pasted where the part cites it already, in this field or another, nor into the document it
  // is of: the save refuses both)
  const citationPlace = (inside: boolean): CitationPlace => ({
    cited: new Set(inside ? citedIn(form.get(props.path().slice(0, -1))) : []),
    headId: form.headId,
  });
  const pasteSlot = () => (
    <RelationPasteSlot
      options={options()}
      env={props.env}
      place={citationPlace(true)}
      onPaste={(pasted) => {
        const added = toAdd();
        form.set(where(), pasted);
        revealAdded(added);
      }}
    />
  );
  // (in the box of types, under a semantic space's types: what fits inside it, pasted in a new space of that kind)
  const pasteInSpace = (spaces: string[], close: () => void) => (
    <RelationPasteSlot
      options={spaceOptions(options(), props.env, spaces) ?? []}
      env={props.env}
      // (in a new space, which cites nothing yet)
      place={citationPlace(false)}
      onPaste={(pasted) => {
        close();
        const added = toAdd();
        form.set(where(), inSpaces(definitions, spaces, pasted));
        revealAdded(added);
      }}
    />
  );
  return (
    <div class={["flex w-full min-w-0 flex-col", endsInBlock() ? "gap-6" : "gap-4"]}>
      <Show
        when={props.field.many}
        fallback={
          <Show when={items().length > 0}>
            <div ref={list} class="flex w-full min-w-0">
              <RelationItem
                path={props.path}
                options={options()}
                env={props.env}
                fixed={fixed()}
                unwrapped={unwrapped}
                onRemove={() => form.remove(props.path())}
                headless={headlessIn(
                  definitions,
                  { ...props.field, options: options() },
                  String((items()[0] as FormData | undefined)?.type ?? ""),
                )}
              />
            </div>
          </Show>
        }
      >
        {/* (entities as chips side by side; anything bigger, a line of its own) */}
        <Show when={items().length > 0}>
          <div ref={list} class="flex w-full min-w-0 flex-wrap items-start gap-x-2 gap-y-6">
            <For each={items()}>
              {(_, index) => (
                <RelationItem
                  path={() => [...props.path(), index()]}
                  options={options()}
                  env={props.env}
                  fixed={fixed()}
                  unwrapped={unwrapped}
                  onRemove={() => form.remove([...props.path(), index()])}
                />
              )}
            </For>
          </div>
        </Show>
      </Show>
      <Show when={canAdd()}>
        <Show
          when={searched().length > 0}
          fallback={
            <Show
              when={only().length > 0}
              fallback={
                <Show when={props.field.options.length > 0}>
                  <JsonEditor path={props.path} label={props.label} />
                </Show>
              }
            >
              {/* (what can be pasted is the last part of the types to choose from) */}
              <TypeChooser
                groups={groups()}
                label={
                  props.bare ? t("add", "Add") : t("add_named", "Add {name}", { name: props.label })
                }
                buttonClass={addSlotClass}
                onChoose={add}
                inSpace={pasteInSpace}
              >
                {pasteSlot()}
              </TypeChooser>
            </Show>
          }
        >
          <div class="flex w-full min-w-0 flex-col gap-2">
            <PickOrCreate
              types={searched()}
              filled={items().length > 0}
              // (the entity the form is of is not offered: a type is not its own type, nor a place a part of itself)
              exclude={notOffered()}
              context={() => creationContext(form.plain(), props.path())}
              onPick={(entity) => {
                const found = { type: entity.type, id: entity.id, label: entity.label };
                const reach = reachFor(definitions, layout().search, entity.type);
                const wrapped = reach && reach.wrappers.length > 0;
                const added = toAdd();
                form.set(where(), wrapped ? wrapEntity(definitions, reach, found) : found);
                // (an entity alone: the chip lights up, but the cursor stays in the search, for the next; put in a
                // reified relation, the cursor goes to the fields of that, to be filled in)
                revealAdded(added, !wrapped);
              }}
            />
            <Show when={layout().rest.length > 0}>
              <div class="flex flex-wrap gap-2">
                <For each={layout().rest}>
                  {(choice) => <ChoiceButton choice={choice} onChoose={add} />}
                </For>
              </div>
            </Show>
            {pasteSlot()}
          </div>
        </Show>
      </Show>
    </div>
  );
}

/**
 * The degree of a space with its head (its field marked `Degree()`), in the head's bar: a menu of the five steps and
 * an empty choice that says the class's default (or that there is none). What is wrong with it is said beside it, in
 * red, as a row of its own would say it.
 */
function HeadDegree(props: { field: FieldDefinition; model: ModelDefinition; path: Accessor<Path> }) {
  const form = useItemForm();
  const { t, fieldName } = useTranslations();
  const degreeName = useDegreeName();
  const at = () => [...props.path(), props.field.key];
  const problems = useRowProblems(at);
  const value = () => {
    const found = form.get(at());
    return typeof found === "string" ? found : "";
  };
  const empty = () =>
    props.model.degree
      ? t("degree_default", "{degree} (default)", { degree: degreeName(props.model.degree) })
      : t("degree_none", "No degree");
  return (
    <div
      class="flex min-w-0 flex-wrap items-center gap-x-2 py-0.5 pr-2"
      data-space-degree={value() || undefined}
      data-problem={problems().some(isWrong) ? "" : undefined}
    >
      <MenuSelect
        label={fieldName(props.model.name, props.field.name)}
        look="small"
        class="w-44"
        value={value()}
        options={[
          { value: "", label: empty() },
          ...DEGREE_STEPS.map((step) => ({ value: step, label: degreeName(step) })),
        ]}
        onChoose={(chosen) => form.set(at(), chosen)}
      />
      <FieldProblems problems={problems()} path={at()} />
    </div>
  );
}

/** A button that adds one of the types of a relation (inside its semantic spaces), in the colour of its type */
function ChoiceButton(props: { choice: Choice; onChoose: (choice: Choice) => void }) {
  const definitions = useModels();
  const { t, modelName } = useTranslations();
  const name = () => [...props.choice.spaces, props.choice.type].map((type) => modelName(type)).join(" › ");
  const tint = () => {
    const model = getModel(definitions, props.choice.type);
    return kindTint(model?.kind, model?.interfaceMeta?.colour) || plainTint;
  };
  return (
    <button
      type="button"
      class={[choiceButtonClass, tint()]}
      aria-label={t("add_named", "Add {name}", { name: name() })}
      onClick={() => props.onChoose(props.choice)}
    >
      <span aria-hidden="true">+</span>
      {name()}
    </button>
  );
}

/** An item's "not" toggle: the "not" space it puts the item in, whether the item is in it, and what pressing it does */
interface NotToggleState {
  space: string;
  on: boolean;
  flip: () => void;
}

// (the toggle as a part of an entity's chip, before its copy, cut and remove buttons: as tall as the chip, as wide as
// what it says)
const chipToggleClass =
  "flex shrink-0 cursor-pointer items-center border-y-[0.5px] border-l-[0.5px] border-slate-400/70 px-2 text-xs select-none";

/**
 * The "not" toggle of an item (`negationFor`): a button in its bar, named by the space; pressed, the item is in the
 * space, in the space's colour, solid. Pressing it puts the item in the space or takes it out, on the form's value.
 */
function NotToggle(props: { toggle: NotToggleState; name: string; class: string }) {
  const definitions = useModels();
  const { t, modelName } = useTranslations();
  const look = () =>
    props.toggle.on
      ? kindSolid("SemanticSpace", getModel(definitions, props.toggle.space)?.interfaceMeta?.colour)
      : "text-slate-500 hover:bg-slate-400/30";
  const title = () => {
    const names = { name: props.name, space: modelName(props.toggle.space) };
    return props.toggle.on
      ? t("not_toggle_off", "Take {name} out of {space}", names)
      : t("not_toggle_on", "Put {name} in {space}", names);
  };
  return (
    <button
      type="button"
      class={[props.class, "font-semibold uppercase", look()]}
      aria-pressed={props.toggle.on ? "true" : "false"}
      title={title()}
      data-type-info={props.toggle.space}
      data-not-toggle={props.toggle.space}
      onClick={(event) => {
        // (the item is drawn anew, and this button with it: the one in its place takes the focus, so that the
        // keyboard can press it again. A press changes neither how many toggles there are nor their order)
        const button = event.currentTarget;
        const root: ParentNode = button.closest("form") ?? document;
        const all = () => [...root.querySelectorAll<HTMLElement>("[data-not-toggle]")];
        const at = all().indexOf(button);
        props.toggle.flip();
        if (at >= 0) requestAnimationFrame(() => all()[at]?.focus());
      }}
    >
      {modelName(props.toggle.space)}
    </button>
  );
}

/**
 * One thing in a relation, by what it is. An entity is a chip (or a search, while it is not
 * chosen), with the properties of the relation under it. A semantic space is a band with what is
 * in it inside; the others are boxes with their own fields (a document's, a reified relation's).
 */
function RelationItem(props: {
  path: Accessor<Path>;
  options: RelationOption[];
  env: Env;
  onRemove: () => void;
  /**
   * It is all its field can hold, and the field holds one, and must: no head (`InterfaceMeta(headless=True)`, a
   * reified relation or a semantic space)
   */
  headless?: boolean;
  /** It is given, and not to be changed or removed (`ItemFormState.fixed`) */
  fixed?: boolean;
  /** Its "not" toggle, pressed: it is drawn for the "not" space it is in, which `whole` is (`negatedValue`) */
  toggle?: NotToggleState;
  /** Where what it is drawn for is, when that is the space round it: what is copied or cut */
  whole?: Accessor<Path>;
  /** What a "not" space had of its own when its toggle took an item out of it, by the item (its `RelationEditor`'s) */
  unwrapped?: Map<string, FormData>;
}) {
  const form = useItemForm();
  const definitions = useModels();
  const notOffered = useNotOffered(() => props.path());
  const ReferenceChip = useComponent("ReferenceChip");
  const { t, modelName } = useTranslations();
  const value = () => {
    const at = form.get(props.path());
    return isObject(at) ? at : undefined;
  };
  const type = () => String(value()?.type ?? "");
  const model = () => getModel(definitions, type());
  const option = () => optionFor(props.options, type());
  const childEnv = () => {
    const found = option();
    return found ? envOf(found, props.env) : {};
  };
  const edgeModel = () => {
    const found = option();
    return found && "edgeModel" in found && found.edgeModel
      ? getModel(definitions, found.edgeModel)
      : undefined;
  };
  const label = () => (typeof value()?.label === "string" ? String(value()!.label) : undefined);
  // (a relation with properties on its edge has them whatever is at its end: a document, or what stands in the place
  // of an entity (someone described and not named), as well as an entity. Under the part, as under an entity's chip)
  const withEdge = (part: () => JSX.Element) => (
    <Show when={edgeModel()} fallback={part()}>
      <div class="flex w-full min-w-0 flex-col items-start" data-edge-of={type()}>
        {part()}
        <div class={["ml-2 w-full pt-3", nestedClass, kindRule(model()?.kind, model()?.interfaceMeta?.colour)]}>
          <ModelFields model={edgeModel()!} path={() => [...props.path(), "edgeProperties"]} env={{}} />
        </div>
      </div>
    </Show>
  );
  // (who else is writing in it, or in what it is in: it stays where it is, and what it is, meanwhile)
  const heldIn = () => form.claims?.heldIn((props.whole ?? props.path)());
  const heldSaying = useHeldSaying();
  const heldTitle = () => heldSaying(heldIn())?.says;
  // (what other documents cite, which it is or holds: not removed or cut, as the save would be refused; a lock on the
  // bar of what is cited itself says by what)
  const cited = useCitedParts();
  const citedHere = () => {
    const id = value()?.id;
    return typeof id === "string" && id !== "" ? cited.of(id) : [];
  };
  // (as an edit card is told it: the citing documents, by id, class and label)
  const citedCard = () =>
    citedHere().map((row) => ({ id: row.id!, type: row.type!, label: row.label ?? "", changed: row.changed }));
  const locked = () =>
    cited.within(value())
      ? t("cited_locked", "Cited as evidence: it cannot be removed while it is cited")
      : undefined;
  // (why it is not removed or cut, if it is not)
  const removeOff = () => heldTitle() ?? locked();
  const clip = useClipActions(() => (props.whole ?? props.path)(), () => props.onRemove(), () => {
    const found = option();
    return found && "edgeModel" in found ? found.edgeModel : null;
  });
  // (the degree of a space, drawn in its head: only one that the form shows at all (not hidden, not kept by
  // something else), and that may be left out; a required one keeps its row, with its mark)
  const headDegree = () => {
    const field = degreeField(model());
    const shown = field && model() && editableFields(model()!).some((found) => found.key === field.key);
    return shown && !field.required ? field : undefined;
  };
  // (a "not" space that holds one item its toggle stands for: drawn as that item, the toggle pressed)
  const negated = createMemo(() =>
    props.toggle ? undefined : negatedValue(definitions, props.options, props.env, value()),
  );
  const negatedOption = () => {
    const found = negated() ? optionFor(props.options, negated()!.space) : undefined;
    return found?.kind === "semanticSpace" ? found : undefined;
  };
  // (by its id, so that a change made to it in between does not lose the space it was in; one with no id was never
  // saved in one)
  const keyOf = (item: FormData) => (typeof item.id === "string" && item.id ? item.id : undefined);
  // (used once: the same entity twice in a list must not be given one space's id twice)
  const keptFor = (item: FormData) => {
    const key = keyOf(item);
    const kept = key ? props.unwrapped?.get(key) : undefined;
    if (key) props.unwrapped?.delete(key);
    return kept;
  };
  // (its toggle: given, pressed, inside the space; or its own, where it can be put in one)
  const toggle = createMemo((): NotToggleState | undefined => {
    if (props.toggle) return props.toggle;
    if (props.fixed || props.headless || negated() || !value()) return undefined;
    const space = negationFor(definitions, props.options, props.env, type());
    if (!space) return undefined;
    return {
      space,
      on: false,
      flip: () => {
        const item = snapshot(value()!) as FormData;
        // (the same position, the same item, its ids and all it holds: in the space it had, if it was taken out of one)
        form.set(props.path(), negate(definitions, item, space, keptFor(item)));
      },
    };
  });
  const takeOut = () => {
    const { item, kept } = unnegate(snapshot(value()!) as FormData);
    const key = keyOf(item);
    if (key && Object.keys(kept).length > 0) props.unwrapped?.set(key, kept);
    form.set(props.path(), item);
  };
  const toggleName = () => label() || modelName(type());
  // (the item of a negated value, drawn as itself with its toggle pressed, where it is in the space)
  const negatedItem = () => (
    <RelationItem
      path={() => [...props.path(), ...(negated()?.at ?? [])]}
      options={negatedOption() ? spaceContents(definitions, negatedOption()!, props.env) : []}
      env={negatedOption() ? envOf(negatedOption()!, props.env) : {}}
      fixed={props.fixed}
      onRemove={props.onRemove}
      whole={props.path}
      toggle={props.fixed ? undefined : { space: negated()?.space ?? "", on: true, flip: takeOut }}
    />
  );
  const negatedBand = () => spaceBand(definitions, negated()?.space ?? "", Math.floor(props.path().length / 2));
  // (the band of a space with its head: its tint and the pattern of its kind)
  const ownBand = () => spaceBand(definitions, model()?.name ?? "", Math.floor(props.path().length / 2));
  // (the part the page is to scroll to is inside it: it starts open, however deep)
  const revealed = useRevealed();
  const holdsRevealed = () => {
    const id = revealed();
    return id !== null && holdsId(value(), id);
  };
  return (
    <Switch fallback={<JsonEditor path={props.path} label={type()} />}>
      <Match when={type() === CITATION}>
        {/* (a citation of another document: what it cites, chosen by a search and never typed) */}
        <Show
          when={value()?.targetId}
          fallback={
            <CitationPicker
              cites={(() => {
                const found = option();
                return found && "cites" in found ? (found.cites ?? []) : [];
              })()}
              // (what the part that holds it cites already, here or in another of its fields, is not offered again)
              cited={citedIn(
                form.get(
                  typeof props.path().at(-1) === "number" ? props.path().slice(0, -2) : props.path().slice(0, -1),
                ),
              )}
              onPick={(cited) => form.set(props.path(), { ...value(), ...cited })}
              onRemove={props.fixed ? undefined : props.onRemove}
            />
          }
        >
          <CitationChips
            value={value()!}
            onRemove={props.fixed ? undefined : props.onRemove}
            onSeen={() => form.set([...props.path(), "changedSinceCited"], false)}
          />
        </Show>
      </Match>
      <Match when={type() === CITED_BASIS}>
        {/* (something derived that was cited: it stays whole, or goes whole; what it rests on is not edited) */}
        <CitedBasisChips
          value={value()!}
          onRemove={props.fixed ? undefined : props.onRemove}
          onSeen={() => form.set([...props.path(), "derivationState"], "")}
        />
      </Match>
      <Match when={type() === UNPROTECTED_CITATION}>
        {/* (a source of a derived document: what the worker wrote, shown and never changed) */}
        <CitationChips value={value()!} />
      </Match>
      <Match when={model()?.kind === "Entity"}>
        <div
          class={[
            // (no gap: the rule of the properties hangs from the chip)
            "flex min-w-0 flex-col items-start",
            // (a chip alone is as wide as itself, beside the others; a search, or a chip with properties, the whole line)
            { "w-full": !value()?.id || !!edgeModel() },
            { "max-w-full": !!value()?.id && !edgeModel() },
          ]}
        >
          <Show
            when={value()?.id}
            fallback={
              <PickOrCreate
                types={[type()]}
                exclude={notOffered()}
                context={() => creationContext(form.plain(), props.path())}
                onPick={(entity) =>
                  form.set(props.path(), {
                    ...value(),
                    type: entity.type,
                    id: entity.id,
                    label: entity.label,
                  })
                }
                onRemove={props.onRemove}
                removeLabel={t("remove_item", "Remove {name}", { name: modelName(type()) })}
              />
            }
          >
            <Show
              when={!props.fixed}
              fallback={
                // (the new entity, in a companion's part: as it is typed, and nothing to do to it)
                <ReferenceChip
                  type={type()}
                  label={label() || t("companion_new_entity", "The new {type}", { type: modelName(type()) })}
                />
              }
            >
              <ReferenceChip
                type={type()}
                label={label() ?? String(value()?.id)}
                mergedInto={typeof value()?.mergedInto === "string" ? String(value()!.mergedInto) : undefined}
                onRemove={props.onRemove}
                onCopy={clip?.copy}
                onCut={clip?.cut}
                removeLabel={t("remove_item", "Remove {name}", { name: label() ?? type() })}
                held={heldTitle()}
                actions={
                  <Show when={toggle()}>
                    <NotToggle toggle={toggle()!} name={toggleName()} class={chipToggleClass} />
                  </Show>
                }
              />
            </Show>
          </Show>
          <Show when={edgeModel() && value()?.id}>
            <div class={["ml-2 pt-3", nestedClass, kindRule("Entity", model()?.interfaceMeta?.colour)]}>
              <ModelFields
                model={edgeModel()!}
                path={() => [...props.path(), "edgeProperties"]}
                env={{}}
              />
            </div>
          </Show>
        </div>
      </Match>
      <Match when={negated()}>
        {/* (no head: the item as itself, its toggle pressed, in the band of the space, so that it is seen to be in it;
            removed, cut or copied, the space goes with it) */}
        <Show
          when={getModel(definitions, String(negated()?.item.type ?? ""))?.kind === "Entity"}
          fallback={
            <div
              data-negated={negated()?.space}
              class={["flex w-full min-w-0 rounded-xs", spacePaddingClass, negatedBand()]}
            >
              {negatedItem()}
            </div>
          }
        >
          {/* (a chip: the band as wide as the chip, beside the others) */}
          <div
            data-negated={negated()?.space}
            class={["flex max-w-full min-w-0 rounded-xs p-1", negatedBand()]}
          >
            {negatedItem()}
          </div>
        </Show>
      </Match>
      <Match when={props.headless && model()}>
        {/* (a reified relation or a semantic space with no head: what it holds, then its own fields, as if they were
            the field's; never added, removed or retyped) */}
        <div class="flex w-full min-w-0 flex-col" data-headless={type()}>
          <ModelFields
            model={model()!}
            path={props.path}
            env={childEnv()}
            bare={model()!.kind === "SemanticSpace" ? "contents" : "target"}
          />
        </div>
      </Match>
      <Match when={model()?.kind === "SemanticSpace"}>
        <div
          data-tint
          class={["flex w-full min-w-0 flex-col rounded-xs", ownBand()]}
        >
          <div class="flex items-center justify-between">
            <div class="flex min-w-0 flex-wrap items-center">
              <span data-type-info={type()} class={spaceTypeClass}>{modelName(type())}</span>
              {/* (its degree, beside its head: not a row of its own under it) */}
              <Show when={headDegree()}>
                {(field) => <HeadDegree field={field()} model={model()!} path={props.path} />}
              </Show>
            </div>
            <div class={spaceButtonsClass}>
              <Show when={clip}>
                <ClipButtons
                  name={modelName(type())}
                  buttonClass={[headButtonClass, "h-7 text-slate-600 hover:bg-slate-400/30 disabled:cursor-default disabled:opacity-40 disabled:hover:bg-transparent"].join(" ")}
                  onCopy={() => clip!.copy()}
                  onCut={() => clip!.cut()}
                  cutOff={removeOff()}
                />
              </Show>
              <button
                type="button"
                class={[headButtonClass, "h-7 text-red-800 hover:bg-red-400/30 disabled:cursor-default disabled:opacity-40 disabled:hover:bg-transparent"]}
                aria-label={t("remove_item", "Remove {name}", { name: modelName(type()) })}
                title={removeOff()}
                disabled={removeOff() !== undefined}
                onClick={props.onRemove}
              >
                ✕
              </button>
            </div>
          </div>
          <div class={["flex min-w-0 flex-1 flex-col gap-4", spacePaddingClass]}>
            <ModelFields
              model={model()!}
              path={props.path}
              env={childEnv()}
              bare="contents"
              skip={headDegree() ? [headDegree()!.key] : undefined}
            />
          </div>
        </div>
      </Match>
      <Match when={model()?.kind === "Document" || model()?.kind === "ReifiedRelationDocument"}>
        {/* (a model can name an editor of its own for where it is held, in an interface module: the unreconciled
            mentions of review do) */}
        {withEdge(() => (
        <Customised
          slot="editCard"
          type={type()}
          props={{
            type: type(),
            model: model()!,
            label: label() ?? "",
            get path() {
              return props.path();
            },
            get value() {
              return value() ?? {};
            },
            onChange: (next) => form.set(props.path(), next),
            // (what published documents cite, or what holds it, is not removed: the card is given no way to, and is
            // told why, and by whom, as the built-in block shows it)
            get onRemove() {
              return locked() === undefined ? props.onRemove : undefined;
            },
            get cited() {
              return citedCard();
            },
            get locked() {
              return locked();
            },
            get option() {
              return option();
            },
          }}
          fallback={
        <Block
          type={type()}
          label={label()}
          tint={kindTint(model()?.kind, model()?.interfaceMeta?.colour)}
          rule={kindRule(model()?.kind, model()?.interfaceMeta?.colour)}
          // (a part of a companion is given: not removed, cut or retyped, so that the new entity's place stays)
          onRemove={props.fixed ? undefined : props.onRemove}
          clip={props.fixed ? undefined : clip}
          held={heldIn()}
          cited={citedHere()}
          locked={locked()}
          itemId={typeof value()?.id === "string" ? String(value()!.id) : undefined}
          startOpen={holdsRevealed()}
          buttons={
            <>
            <RetypeButtons
              type={type()}
              // (none to change to)
              options={props.fixed ? [] : props.options}
              name={label() || modelName(type())}
              buttonClass={[headMenuButtonClass, "text-slate-500 hover:bg-slate-400/30"].join(" ")}
              value={value}
              onRetype={(next) => form.set(props.path(), next)}
            />
            {/* (beside the buttons that cut, copy and remove it) */}
            <Show when={toggle()}>
              <NotToggle toggle={toggle()!} name={toggleName()} class={headMenuButtonClass} />
            </Show>
            </>
          }
        >
          <ItemFields model={model()!} path={props.path} />
        </Block>
          }
        />
        ))}
      </Match>
      <Match when={model()}>
        {/* (a reified relation, a conjunction: its own fields, and what it holds without the name of the field; or the
            editor its model names for itself, in an interface module, as a document's can) */}
        {withEdge(() => (
        <Customised
          slot="editCard"
          type={type()}
          props={{
            type: type(),
            model: model()!,
            label: label() ?? "",
            get path() {
              return props.path();
            },
            get value() {
              return value() ?? {};
            },
            onChange: (next) => form.set(props.path(), next),
            // (what published documents cite, or what holds it, is not removed: the card is given no way to, and is
            // told why, and by whom, as the built-in block shows it)
            get onRemove() {
              return locked() === undefined ? props.onRemove : undefined;
            },
            get cited() {
              return citedCard();
            },
            get locked() {
              return locked();
            },
            get option() {
              return option();
            },
          }}
          fallback={
            <Block
              type={type()}
              tint={kindTint(model()?.kind, model()?.interfaceMeta?.colour)}
              rule={kindRule(model()?.kind, model()?.interfaceMeta?.colour)}
              onRemove={props.onRemove}
              clip={clip}
              held={heldIn()}
              locked={locked()}
              // (found by its id too, as a document is: `?show=` scrolls to it)
              itemId={typeof value()?.id === "string" ? String(value()!.id) : undefined}
              startOpen={holdsRevealed()}
              contents={labelledContents(value(), definitions)}
              buttons={
                <Show when={toggle()}>
                  <NotToggle toggle={toggle()!} name={toggleName()} class={headMenuButtonClass} />
                </Show>
              }
              // (what an interface module adds to the part's bar: a button to confirm it, say)
              lead={
                <PartActions
                  type={type()}
                  item={value() ?? {}}
                  page="edit"
                  place="bar"
                  changed={form.changed}
                  replace={(next) => form.set(props.path(), next)}
                />
              }
            >
              <ModelFields
                model={model()!}
                path={props.path}
                env={childEnv()}
                bare={model()?.kind === "ReifiedRelation" ? "target" : undefined}
                // (what an interface module shows of the part that is not to be changed: the URIs a toolchain gave)
                before={<PartActions type={type()} item={value() ?? {}} page="edit" place="body" Row={FieldRow} />}
              />
            </Block>
          }
        />
        ))}
      </Match>
    </Switch>
  );
}

/**
 * A dialog to make an entity of one of the types of `groups` without leaving the form. With several
 * types it shows them first, laid out by the hierarchy (a `TypeGrid`); the one chosen opens its form,
 * and Back goes to the types again. With one type the form is shown at once.
 */
function EntityCreateDialog(props: {
  groups: MenuGroup[];
  onCreated: (entity: Summary) => void;
  onClose: () => void;
  /** What the form of the type chosen starts with, over the blank item (a date filled in, say) */
  initial?: (type: string) => Record<string, unknown>;
  /** What every item made in the form starts with, the item itself and each added to it (see `createItemFormState`) */
  fill?: (item: FormData) => FormData;
  /** Where it is made (the form behind, and the relation): which companions are offered. None: on its own */
  context?: () => CreationContext | null;
  /** (from a relation's field) Takes an existing one instead (`NewItemForm.use`) */
  onUse?: (entity: Summary) => void;
  /** (with `onUse`) Whether the field would take an existing one (`NewItemForm.usable`) */
  usable?: (item: { id: string; type: string }) => boolean;
}) {
  const Modal = useComponent("Modal");
  const { t, modelName } = useTranslations();
  const choices = () => choicesOf(props.groups);
  const [type, setType] = createSignal(untrack(() => (choices().length === 1 ? choices()[0]!.type : undefined)));
  const selectTitle = useSelectTitle(() => props.groups);
  const title = () => (type() ? t("new_item", "New {type}", { type: modelName(type()!) }) : selectTitle());
  return (
    <Modal title={title()} onClose={props.onClose} size="lg">
      <Show
        when={type()}
        fallback={
          <div class="flex flex-col gap-6 p-6">
            <div class="overflow-hidden rounded-xs border-[0.5px] border-dashed border-slate-400/80 bg-white/60">
              <TypeGrid groups={props.groups} onChoose={(choice) => setType(choice.type)} autofocus />
            </div>
            <div class="flex justify-end gap-2">
              <button type="button" class={smallButtonClass} onClick={props.onClose}>
                {t("cancel", "Cancel")}
              </button>
            </div>
          </div>
        }
      >
        {(chosen) => (
          <EntityCreateForm
            type={chosen()}
            initial={props.initial}
            fill={props.fill}
            context={props.context}
            onBack={choices().length > 1 ? () => setType(undefined) : undefined}
            onCreated={props.onCreated}
            onUse={props.onUse}
            usable={props.usable}
            onClose={props.onClose}
          />
        )}
      </Show>
    </Modal>
  );
}

/** A companion offered in the form of a new entity: its declaration, what it started as, and its own form */
interface CompanionForm {
  companion: CompanionDefinition;
  started: FormData;
  state: ItemFormState;
}

/**
 * The companions offered with a new entity of `type` (implementation_docs/companion-documents.md), each with a form of its
 * own that follows the entity's label as it is typed (the new entity is in each part's place for it), for
 * `CompanionSections` to show and `saveWithCompanions` to send
 */
function useCompanionForms(
  type: string,
  entity: ItemFormState,
  context: CreationContext | null,
): CompanionForm[] {
  const definitions = useModels();
  const modules = useModules();
  const label = () => {
    const value = entity.get(["label"]);
    return typeof value === "string" ? value : "";
  };
  return offeredCompanions(definitions, type, context).map((companion) => {
    const started = startCompanion(definitions, companion, { type, label: untrack(label) }, context);
    const fixed = (path: Path) =>
      // (its parts are given: none added or taken away; and the entity in each)
      (companion.field !== null && path.length === 1 && path[0] === companion.field.key) ||
      isEntitySlot(definitions, companion, (at) => state.get(at), path);
    const state: ItemFormState = createItemFormState(started, {
      binder: createFormHooks(definitions, modules.labelFormatter),
      fixed,
    });
    // (the entity's label as it is typed, into each of its places: only the label is followed)
    createEffect(label, (now) =>
      untrack(() => {
        const document = state.plain();
        const next = withNewEntity(definitions, companion, document, { type, label: now });
        for (const path of entitySlotPaths(definitions, companion, document)) {
          if (JSON.stringify(getAt(document, path)) !== JSON.stringify(getAt(next, path))) state.set(path, getAt(next, path));
        }
      }),
    );
    return { companion, started, state };
  });
}

/** What of the companions is to be sent (those with a part changed), with what is checked before (the entity kept in) */
function companionsToSend(definitions: ReturnType<typeof useModels>, forms: CompanionForm[]) {
  return forms.flatMap((form) => {
    const now = form.state.plain();
    const document = companionToSend(definitions, form.companion, form.started, now);
    if (!document) return [];
    delete document.type;
    return [
      {
        form,
        document: cleanForSave(definitions, document),
        sent: { companion: form.companion, parts: sentPartIndexes(definitions, form.companion, form.started, now) },
      },
    ];
  });
}

/**
 * The companions offered with a new entity of `type` (`entity` is its form; `context` where it is made, `null` on its
 * own), and what saving them takes: `prepare` checks each that has a part changed and gives what is to be sent (or
 * `null`: something is wrong, and shown); `refused` shows a 422 of the route in the form each problem is about (it
 * gives `false` for an answer that is not one); `madeText` is the toast's text. For the dialog that makes an entity
 * and the page of a new one (`ItemForm`)
 */
export function useCompanions(
  type: string,
  entity: ItemFormState,
  context: CreationContext | null,
  root: () => HTMLElement | undefined,
) {
  const definitions = useModels();
  const { t, modelName } = useTranslations();
  const forms = useCompanionForms(type, entity, context);
  const checks = forms.map((entry) =>
    useSaveChecks(entry.state, root, {
      item: () =>
        companionToSend(definitions, entry.companion, entry.started, entry.state.plain(), { keepEntity: true }) ??
        entry.state.plain(),
      place: (path) =>
        formPathOf(
          entry.companion,
          sentPartIndexes(definitions, entry.companion, entry.started, entry.state.plain()),
          path,
        ),
    }),
  );
  let sending: ReturnType<typeof companionsToSend> = [];
  return {
    forms,
    /** Whether any has been changed (reactive): the page asks before it is left */
    edited: () => forms.some((entry) => entry.state.edited()),
    prepare(): { name: string; document: FormData }[] | null {
      sending = companionsToSend(definitions, forms);
      for (const each of sending) {
        if (!checks[forms.indexOf(each.form)]!.check()) return null;
      }
      return sending.map((each) => ({ name: each.form.companion.name, document: each.document }));
    },
    refused(error: unknown, entityChecks: { refused: (error: unknown) => void }): boolean {
      if (!(error instanceof ApiError) || error.status !== 422 || sending.length === 0) return false;
      const sent: CompanionSent[] = sending.map((each) => each.sent);
      refusalsByForm(error.detail, sent).forEach((detail, index) => {
        if (detail === null) return;
        const refusal = new ApiError(422, detail, error.body);
        if (index === 0) entityChecks.refused(refusal);
        else checks[forms.indexOf(sending[index - 1]!.form)]!.refused(refusal);
      });
      return true;
    },
    madeText(made: { item: Summary; companions: Summary[] }): string {
      const named = { type: modelName(made.item.type), label: made.item.label };
      if (made.companions.length === 0) return t("toast_created", "{type} “{label}” created", named);
      return t("toast_created_with", "{type} “{label}” created, with {others}", {
        ...named,
        others: made.companions
          .map((c) => t("toast_item", "{type} “{label}”", { type: modelName(c.type), label: c.label }))
          .join(", "),
      });
    },
  };
}

/**
 * The companions under the form of a new entity: each a document with its own head (its type, its label as it is
 * worked out) and fields, said to be written only if something in it is filled in
 */
export function CompanionSections(props: { forms: CompanionForm[]; entity: string }) {
  const definitions = useModels();
  const { t, modelName, companionText } = useTranslations();
  return (
    <For each={props.forms}>
      {(entry) => {
        const model = getModel(definitions, entry.companion.document);
        const colour = model?.interfaceMeta?.colour;
        const label = () => {
          const value = entry.state.get(["label"]);
          return typeof value === "string" ? value : undefined;
        };
        // (the companion's own line, from `models.jsonc`; or else the general one)
        const line = () =>
          companionText(props.entity, entry.companion.name) ||
          t("companion_offered", "Also made with the {entity}, if anything in it is filled in", {
            entity: modelName(props.entity),
          });
        return (
          <Show when={model}>
            {/* (set apart from the entity's own fields above it, as something else that is made) */}
            <section class="mt-6 flex flex-col gap-2" data-companion={entry.companion.name}>
              <p class="text-xs font-semibold text-slate-500 uppercase">{line()}</p>
              <ItemFormProvider state={entry.state}>
                <Head
                  type={entry.companion.document}
                  tint={kindTint(model!.kind, colour)}
                  rule={kindRule(model!.kind, colour)}
                  label={label()}
                />
                {/* (the rule hangs from the chip, as under any nested document) */}
                <div class={["ml-2 pt-4", nestedClass, kindRule(model!.kind, colour)]}>
                  <ItemFields model={model!} path={() => []} />
                </div>
              </ItemFormProvider>
            </section>
          </Show>
        );
      }}
    </For>
  );
}

/**
 * The form of an entity of `type` in the dialog: its own form (a fresh state, so nothing of the item
 * behind it is touched), and Save makes the entity and hands it back. With `onBack` (it was chosen
 * from the types) the cursor goes into the form, and Back goes to the types again. Under it, the companions
 * offered where it is made (`context`): those filled in are made with it, in one transaction
 */
function EntityCreateForm(props: {
  type: string;
  initial?: (type: string) => Record<string, unknown>;
  fill?: (item: FormData) => FormData;
  context?: () => CreationContext | null;
  onBack?: () => void;
  onCreated: (entity: Summary) => void;
  onClose: () => void;
  onUse?: (entity: Summary) => void;
  usable?: (item: { id: string; type: string }) => boolean;
}) {
  const api = useApi();
  const definitions = useModels();
  const { t, modelName } = useTranslations();
  const type = untrack(() => props.type);
  const fill = untrack(() => props.fill);
  const started = { ...blankItem(definitions, type), ...untrack(() => props.initial?.(type)) };
  const modules = useModules();
  const state = createItemFormState(fill ? fill(started) : started, {
    fill,
    binder: createFormHooks(definitions, modules.labelFormatter),
  });
  const model = getModel(definitions, type);
  // (while it is being made: back to false when that is over, whatever the answer)
  const [saving, setSaving] = createOptimistic(false);
  const toasts = useToasts();
  let root: HTMLDivElement | undefined;
  const checks = useSaveChecks(state, () => root);
  const companions = useCompanions(type, state, untrack(() => props.context?.() ?? null), () => root);
  // (how it is sent instead of being made, if an interface module has said: `NewItemForm.sendBy`)
  let sender: Parameters<NewItemForm["sendBy"]>[0];
  const newItemForm: NewItemForm = {
    get: (path) => state.get(path),
    set: (path, value) => state.set(path, value),
    sendBy: (given) => {
      sender = given;
    },
    use: untrack(() => props.onUse),
    usable: untrack(() => props.usable),
  };
  // (what comes of it is `save`'s, once it is over)
  const make = action(function* (body: FormData, sending: { name: string; document: FormData }[]) {
    setSaving(true);
    if (sending.length === 0) {
      const item = (yield sender ? sender(body) : createItem(api, type, body)) as Summary;
      return { item, companions: [] as Summary[] };
    }
    return (yield createWithCompanions(api, type, body, sending)) as { item: Summary; companions: Summary[] };
  });
  async function save() {
    if (!checks.check()) return;
    const sending = companions.prepare();
    if (sending === null) return;
    if (sending.length > 0 && sender) {
      // (a module sends the entity its own way: what is written with it cannot go that way too)
      toasts?.show(
        t("companion_not_sent", "Not saved: this {type} is sent another way, and cannot be made with what is filled in under it", {
          type: modelName(type),
        }),
        "error",
      );
      return;
    }
    const body = cleanForSave(definitions, state.plain());
    delete body.type;
    let made: { item: Summary; companions: Summary[] };
    try {
      made = await make(body, sending);
    } catch (error) {
      if (!companions.refused(error, checks)) checks.refused(error);
      return;
    }
    toasts?.show(companions.madeText(made));
    props.onCreated(made.item);
  }
  onSettled(() => {
    // (the types it was chosen from are gone, and the cursor with them: into the form)
    if (props.onBack) root?.querySelector<HTMLElement>("input, textarea, select")?.focus();
  });
  return (
    <div ref={root} class="flex flex-col gap-6 p-6">
      <ItemFormProvider state={state}>
        <Show when={model}>
          <ItemFields model={model!} path={() => []} title newItem={newItemForm} />
        </Show>
      </ItemFormProvider>
      <Show when={companions.forms.length > 0}>
        <CompanionSections forms={companions.forms} entity={type} />
      </Show>
      <div class="flex gap-2">
        <Show when={props.onBack}>
          <button type="button" class={smallButtonClass} onClick={() => props.onBack?.()}>
            ‹ {t("back", "Back")}
          </button>
        </Show>
        <span class="flex-1" />
        <button type="button" class={smallButtonClass} onClick={props.onClose}>
          {t("cancel", "Cancel")}
        </button>
        <button type="button" class={smallButtonClass} disabled={saving()} onClick={() => void save()}>
          {t("save", "Save")}
        </button>
      </div>
    </div>
  );
}

/**
 * The ids of the entities that the search of the relation at `path` does not offer: the entity the form is of
 * (nothing is related to itself), and what the modules say of the field (`notOffered`: asked once, in the browser)
 */
function useNotOffered(path: () => Path): () => readonly string[] {
  const form = useItemForm();
  const api = useApi();
  const definitions = useModels();
  const modules = useModules();
  const [more, setMore] = createSignal<string[]>([]);
  const id = form.headId;
  onSettled(() => {
    const type = form.get(["type"]);
    const model = typeof type === "string" ? getModel(definitions, type) : undefined;
    if (!id || typeof type !== "string" || !model) return;
    void modules.notOffered({ api, type, model, id, path: untrack(path) }).then(setMore);
  });
  return () => (id ? [id, ...more()] : more());
}

/**
 * Finds an entity of one of `types`, or makes a new one: a + button joined on to the end of the
 * search opens a dialog that shows the types (when there are several) and then the form for the
 * entity; the entity made is chosen as if it had been found. With `onRemove`, a remove button is
 * joined on after it (for a place in a list that has no entity yet). With `createTypes`, the + makes those instead
 * (more than are searched for: documents too, with `onCreated`).
 */
export function PickOrCreate(props: {
  types: string[];
  onPick: (entity: Summary) => void;
  onRemove?: () => void;
  removeLabel?: string;
  /** What the search box says before anything is typed (by default, the types it finds) */
  placeholder?: string;
  /** What the form of a new one starts with, over the blank item */
  initial?: (type: string) => Record<string, unknown>;
  /** What every item made in its form starts with (see `createItemFormState`) */
  fill?: (item: FormData) => FormData;
  /** The types the + makes, if not those searched for */
  createTypes?: string[];
  /** Called with one that was made, instead of `onPick` (by default it is picked as if it had been found) */
  onCreated?: (entity: Summary) => void;
  /** Where a new one is made (the form it is in, and the relation): which companions are offered with it */
  context?: () => CreationContext | null;
  /** The field it is for has something in it already (see `EntityPicker`) */
  filled?: boolean;
  /** The ids of those never offered (see `EntityPicker`) */
  exclude?: readonly string[];
}) {
  const definitions = useModels();
  const { t } = useTranslations();
  const [creating, setCreating] = createSignal(false);
  const groups = createMemo(() => menuGroups(definitions, typeOptions(props.createTypes ?? props.types)));
  return (
    <div class="w-full min-w-0">
      <EntityPicker
        types={props.types}
        onPick={props.onPick}
        placeholder={props.placeholder}
        filled={props.filled}
        exclude={props.exclude}
      >
        <Show when={choicesOf(groups()).length > 0}>
          <button
            type="button"
            class={joinedButtonClass}
            aria-label={t("new_entity", "Make a new one")}
            title={t("new_entity", "Make a new one")}
            aria-haspopup="dialog"
            onClick={() => setCreating(true)}
          >
            +
          </button>
        </Show>
        <Show when={props.onRemove}>
          <button
            type="button"
            class={joinedRemoveClass}
            aria-label={props.removeLabel}
            title={props.removeLabel}
            onClick={() => props.onRemove?.()}
          >
            ✕
          </button>
        </Show>
      </EntityPicker>
      <Show when={creating()}>
        <EntityCreateDialog
          groups={groups()}
          initial={props.initial}
          fill={props.fill}
          context={props.context}
          onClose={() => setCreating(false)}
          onCreated={(made) => {
            setCreating(false);
            if (getModel(definitions, made.type)?.kind === "Entity") rememberEntity(made);
            (props.onCreated ?? props.onPick)(made);
          }}
          // (one that was there already, chosen in the dialog: picked as if it had been found)
          onUse={(found) => {
            setCreating(false);
            if (getModel(definitions, found.type)?.kind === "Entity") rememberEntity(found);
            props.onPick(found);
          }}
          // (what the field's search would offer: of its types, or below them, and none it never offers)
          usable={(item) =>
            !(props.exclude ?? []).includes(item.id) &&
            props.types.some(
              (name) => name === item.type || !!getModel(definitions, name)?.concreteTypes.includes(item.type),
            )
          }
        />
      </Show>
    </div>
  );
}

/**
 * A dialog that makes a new entity of one of `types` (Entities, or Documents that can be made on their own): the types
 * first, when there are several (Back goes to them again), then the form of the one chosen, which starts with what
 * `initial` gives for it (and `fill`, with every item added in it); Save makes it and hands it to `onCreated`. For an
 * interface module that offers to make one where there is no field to put it in (a day of a calendar, say).
 */
export function NewEntityDialog(props: {
  types: string[];
  onCreated: (entity: Summary) => void;
  onClose: () => void;
  initial?: (type: string) => Record<string, unknown>;
  fill?: (item: FormData) => FormData;
}) {
  const definitions = useModels();
  const groups = createMemo(() => menuGroups(definitions, typeOptions(props.types)));
  return (
    <EntityCreateDialog
      groups={groups()}
      initial={props.initial}
      fill={props.fill}
      onClose={props.onClose}
      onCreated={(made) => {
        // (an entity is offered again when one is searched for; a document is not searched for)
        if (getModel(definitions, made.type)?.kind === "Entity") rememberEntity(made);
        props.onCreated(made);
      }}
    />
  );
}
