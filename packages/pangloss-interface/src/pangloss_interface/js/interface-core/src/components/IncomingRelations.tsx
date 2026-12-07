import { createEffect, createMemo, createSignal, Errored, For, Loading, Show } from "solid-js";
import type { ParentProps } from "solid-js";
import { Dynamic } from "@solidjs/web";
import type { JSX } from "@solidjs/web";
import { getIncoming, getIncomingFields, INCOMING_PAGE, INCOMING_SHOWN } from "../api";
import {
  useApi,
  useComponent,
  useIncomingView,
  useModels,
  useModules,
  useTranslations,
} from "../context";
import { getModel } from "../schema";
import type { IncludedEntity, IncomingEntry, ModelDefinition } from "../types";
import { buttonClass, Spinner } from "../primitives";
import { fieldGridClass, fieldRuleClass } from "./form/styles";
import { InIncomingProvider, PageEntityProvider } from "./nesting";
import { VirtualRows } from "./VirtualRows";

type Data = Record<string, unknown>;

const isObject = (value: unknown): value is Data =>
  typeof value === "object" && value !== null && !Array.isArray(value);

const asItems = (value: unknown): Data[] =>
  (Array.isArray(value) ? value : value ? [value] : []).filter(isObject);

/** What has been read of what refers to an item since the item was: by the key of the incoming field, the items it has now */
type Read = Record<string, Data[]>;

/**
 * From how many of what refers to an entity on, the rows of it are rendered only as they come on show
 * (`VirtualRows`): every chip costs a millisecond or so to make and to hydrate, and an entity can have thousands
 */
export const INCOMING_VIRTUAL_FROM = 200;
// (the height of a row before it is measured: a name and a line or two of chips; the space between rows, as `gap-y-5`)
const ROW_HEIGHT = 80;
const ROW_GAP = 20;
// (a row rendered on its own, out of the grid of the fields: the same columns as the grid, see `fieldGridClass`)
const ownRowClass = "grid grid-cols-[10rem_minmax(0,1fr)] gap-x-6 @max-md:grid-cols-1";

function EntityChip(props: { entity: IncludedEntity }) {
  const ReferenceChip = useComponent("ReferenceChip");
  return (
    <ReferenceChip
      type={props.entity.type}
      label={props.entity.label}
      href={`/${encodeURIComponent(props.entity.type)}/${encodeURIComponent(props.entity.id)}`}
    />
  );
}

/**
 * Beside something that refers not to the item of the page but to others shown with it (`IncomingEntry.of`): whom it
 * is about, each a chip, so that it is not taken for something said of the item. Nothing without any
 */
export function SaidOf(props: { entities?: IncludedEntity[] }) {
  const { t } = useTranslations();
  return (
    <Show when={props.entities?.length}>
      <span class="inline-flex max-w-full min-w-0 flex-wrap items-center gap-1.5" data-testid="said-of">
        <span class="shrink-0 text-xs font-semibold text-slate-500 uppercase select-none">{t("incoming_said_of", "Said of")}</span>
        <For each={props.entities}>{(entity) => <EntityChip entity={entity} />}</For>
      </span>
    </Show>
  );
}

export interface IncomingRelationsProps {
  /**
   * The item, as the API sends it: its incoming fields hold what was read with it (all of it, or the first of each
   * with `incomingCounts`), or none of it was (`incomingCounts` null), and it is read here
   */
  item: Data;
  model: ModelDefinition;
  /** Whether rows of the item's own fields come before: the first row is then ruled off from them */
  afterFields?: boolean;
  /** Draws some of what refers, as chips */
  chips: (items: Data[]) => JSX.Element;
}

/**
 * What refers to an item from elsewhere (its model's `incoming` fields): a row of chips for each field, after the
 * rows of its own fields and laid out as they are; or, on its page, an interface module's view of it
 * (`incomingViews`, chosen in the console), which takes some of it and shows that after the rows in its own way,
 * the rest staying by field.
 *
 * What the item carries is shown (an item read whole, or with the first few of each field and how many there are,
 * `incomingCounts`). An item read without it (`incomingCounts` null: the item's page reads the item first, so that
 * it is on show at once) has it read here, the first few of each field (`INCOMING_SHOWN`), in a boundary of its own:
 * on the server it is streamed after the item; in the browser the page is not kept waiting. (The item page puts it in
 * a `Reveal` with the modules' sections: they show after it, not before it and then lower down.) A row that has more
 * ends in "and N more" (`MoreIncoming`), and a module's view says how many it is without (`ReadAllIncoming`). Many
 * rows are rendered only as they come on show (`INCOMING_VIRTUAL_FROM`).
 *
 * An interface module can have what refers to other entities shown with it (`useIncomingView().include`: those the item
 * is said to be the same as): in the same rows, or in the same view, each marked with whom it is about (`SaidOf`).
 */
export function IncomingRelations(props: IncomingRelationsProps) {
  return (
    <Show
      when={props.item.incomingCounts === null}
      fallback={
        <IncomingRows
          item={props.item}
          model={props.model}
          afterFields={props.afterFields}
          chips={props.chips}
          counts={isObject(props.item.incomingCounts) ? (props.item.incomingCounts as Record<string, number>) : undefined}
          initial={props.item}
        />
      }
    >
      <FetchedIncoming {...props} />
    </Show>
  );
}

// (not read with the item: read here, and again with a new item, as after logging in or out, when what a reader may
// see of it is not the same)
function FetchedIncoming(props: IncomingRelationsProps) {
  const api = useApi();
  const ErrorMessage = useComponent("ErrorMessage");
  const read = createMemo(() => {
    const item = props.item;
    return getIncomingFields(api, String(item.type), String(item.id), INCOMING_SHOWN);
  });
  // (the `Loading` outermost: it is the boundary the page's `Reveal` orders, and an `Errored` between would sever it)
  return (
    <Loading
      fallback={
        <p class={["text-slate-500", { "mt-5": props.afterFields }]} data-testid="incoming-loading">
          <Spinner class="size-5" />
        </p>
      }
    >
      <Errored fallback={(error) => <ErrorMessage error={error()} />}>
        <IncomingRows
          item={props.item}
          model={props.model}
          afterFields={props.afterFields}
          chips={props.chips}
          counts={read().counts}
          initial={read().fields}
        />
      </Errored>
    </Loading>
  );
}

/** One that refers to the item of the page (`of` empty), or to others included with it (`of`: which) */
interface RowItem {
  item: Data;
  of: IncludedEntity[];
}

/** A row of what refers to the item by one field: the field's name, and the items it has now */
interface FieldRow {
  key: string;
  name: string;
  items: RowItem[];
  /** Whether the row can read more of the field (by field; a module's view reads for all at once) */
  more: boolean;
}

const sameEntities = (a: IncludedEntity[], b: IncludedEntity[]) =>
  a.length === b.length && a.every((entity, at) => entity.id === b[at]!.id);
const sameRow = (a: FieldRow, b: FieldRow) =>
  a.name === b.name &&
  a.more === b.more &&
  a.items.length === b.items.length &&
  a.items.every(({ item, of }, at) => item === b.items[at]!.item && sameEntities(of, b.items[at]!.of));

/** An entity whose incoming relations are shown: the item of the page (`entity` undefined), or one included with it */
interface Source {
  entity?: IncludedEntity;
  type: string;
  id: string;
  itemsOf: (key: string) => Data[];
  /** How many of a field there are that have not been read */
  leftOf: (key: string) => number;
}

/** What was read of an entity included with the item of the page */
interface Extra {
  entity: IncludedEntity;
  counts: Record<string, number>;
  fields: Data;
}

/** Runs `work` for each, a few at a time (a cluster can have two hundred entities, an entity a hundred fields) */
async function aFewAtATime<T>(all: readonly T[], work: (one: T) => Promise<void>): Promise<void> {
  const waiting = [...all];
  const next = async (): Promise<void> => {
    const one = waiting.shift();
    if (one === undefined) return;
    await work(one);
    return next();
  };
  await Promise.all(Array.from({ length: 6 }, next));
}

/**
 * Reads what refers to the other entities shown with the item of the page (`IncomingViewState.include`), in the browser
 * once they are asked for: what refers to the item itself is on show meanwhile. Says that it is reading, and of which
 * it could not. `again`: read again when it changes (what a reader may see is not the same after logging in)
 */
function ReadOthers(props: { entities: IncludedEntity[]; again: unknown; onRead: (extras: Extra[]) => void }) {
  const api = useApi();
  const { t } = useTranslations();
  const [failed, setFailed] = createSignal<IncludedEntity[]>([]);
  const [reading, setReading] = createSignal(true);
  createEffect(
    () => ({ entities: props.entities, again: props.again, onRead: props.onRead }),
    ({ entities, onRead }) => {
      let stale = false;
      const found = new Map<string, Extra>();
      const without: IncludedEntity[] = [];
      setReading(true);
      void aFewAtATime(entities, async (entity) => {
        if (stale) return;
        try {
          const read = await getIncomingFields(api, entity.type, entity.id, INCOMING_SHOWN);
          found.set(entity.id, { entity, counts: read.counts, fields: read.fields });
        } catch {
          without.push(entity);
        }
      }).then(() => {
        if (stale) return;
        // (in the order they were given, whichever came first)
        onRead(entities.flatMap((entity) => found.get(entity.id) ?? []));
        setFailed(without);
        setReading(false);
      });
      return () => {
        stale = true;
      };
    },
  );
  return (
    <>
      <Show when={reading()}>
        <p class="mt-5 text-slate-500" data-testid="incoming-others-loading">
          <Spinner class="size-5" />
        </p>
      </Show>
      <Show when={failed().length > 0}>
        <p class="mt-5 flex flex-wrap items-center gap-2 text-sm text-red-800" role="alert">
          {t("incoming_others_failed", "What is said of these could not be read:")}
          <For each={failed()}>{(entity) => <EntityChip entity={entity} />}</For>
        </p>
      </Show>
    </>
  );
}

function IncomingRows(props: {
  item: Data;
  model: ModelDefinition;
  afterFields?: boolean;
  chips: (items: Data[]) => JSX.Element;
  /** How many there are in each field, when not all was read */
  counts?: Record<string, number>;
  /** What was read: the items of each field, by key */
  initial: Data;
}) {
  const { incomingName } = useTranslations();
  const definitions = useModels();
  const views = useModules().incomingViews();
  const incoming = useIncomingView();
  const page = () => ({ type: String(props.item.type), id: String(props.item.id) });
  // What has been read since (forgotten when what was read with the item is read again)
  const [read, setRead] = createSignal<Read>(() => (void props.initial, {}));
  const ownItems = (key: string): Data[] => read()[key] ?? asItems(props.initial[key]);
  // (the other entities shown with the item, if any, and what was read of them)
  const included = () => incoming.included(page().id);
  const [extrasRead, setExtrasRead] = createSignal<Extra[]>([]);
  const extras = createMemo(() => {
    const wanted = new Set(included().map((entity) => entity.id));
    return extrasRead().filter((extra) => wanted.has(extra.entity.id));
  });
  const sources = createMemo<Source[]>(() => [
    {
      ...page(),
      itemsOf: ownItems,
      leftOf: (key) => Math.max(0, (props.counts?.[key] ?? 0) - ownItems(key).length),
    },
    ...extras().map((extra) => ({
      entity: extra.entity,
      type: extra.entity.type,
      id: extra.entity.id,
      itemsOf: (key: string) => asItems(extra.fields[key]),
      leftOf: (key: string) => Math.max(0, (extra.counts[key] ?? 0) - asItems(extra.fields[key]).length),
    })),
  ]);
  const leftOf = (key: string) => sources().reduce((sum, source) => sum + source.leftOf(key), 0);
  const onRead = (found: { id: string; fields: Read }[]) => {
    for (const { id, fields } of found) {
      if (id === page().id) setRead((before) => ({ ...before, ...fields }));
      else {
        setExtrasRead((all) =>
          all.map((one) => (one.entity.id === id ? { ...one, fields: { ...one.fields, ...fields } } : one)),
        );
      }
    }
  };
  // (the item's own incoming fields; then those only an entity included with it has, one of another class)
  const fields = createMemo(() => {
    const found = new Map<string, string>();
    for (const type of new Set([props.model.name, ...extras().map((extra) => extra.entity.type)])) {
      for (const field of (type === props.model.name ? props.model : getModel(definitions, type))?.incoming ?? []) {
        if (!found.has(field.key)) found.set(field.key, incomingName(type, field.name));
      }
    }
    return [...found].map(([key, name]) => ({ key, name }));
  });
  // (what refers to the item first. One that refers to several of them is there once: as the item's, if it is)
  const itemsOf = (key: string): RowItem[] => {
    const found = new Map<unknown, RowItem>();
    for (const source of sources()) {
      for (const item of source.itemsOf(key)) {
        const known = found.get(item.id ?? item);
        if (!known) found.set(item.id ?? item, { item, of: source.entity ? [source.entity] : [] });
        else if (source.entity && known.of.length > 0) known.of.push(source.entity);
      }
    }
    return [...found.values()];
  };
  // (what the page does not have, of each entity and field)
  const partial = createMemo(() =>
    sources().flatMap((source) =>
      fields()
        .filter((field) => source.leftOf(field.key) > 0)
        .map((field) => ({ source, key: field.key, left: source.leftOf(field.key) })),
    ),
  );
  // (an entry that is as it was is the same object: what a view has drawn of it stays when others come or go)
  const entries = createMemo<IncomingEntry[]>((before) => {
    const had = new Map<string, IncomingEntry>();
    for (const entry of before ?? []) had.set(`${entry.key} ${String(entry.item.id)}`, entry);
    return fields().flatMap(({ key, name }) =>
      itemsOf(key).map(({ item, of }) => {
        const was = had.get(`${key} ${String(item.id)}`);
        if (was && was.item === item && was.name === name && sameEntities(was.of ?? [], of)) return was;
        return of.length > 0 ? { key, name, item, of } : { key, name, item };
      }),
    );
  });
  // (the views that have something to show)
  const offered = createMemo(() =>
    views.length > 0 ? views.filter((view) => entries().some((entry) => view.takes(entry.item, definitions))) : [],
  );
  // (the console offers each for as long as it has something)
  createEffect(offered, (now) => {
    const withdraw = now.map((view) => incoming.offer(view.name));
    return () => withdraw.forEach((done) => done());
  });
  const view = () => offered().find((view) => view.name === incoming.chosen());
  const taken = createMemo(() => {
    const chosen = view();
    return chosen ? entries().filter((entry) => chosen.takes(entry.item, definitions)) : [];
  });
  // The rows: every field that has something; with a view, only what it does not take, by the field it is in
  const rows = createMemo<FieldRow[]>((before) => {
    // (and so is a row)
    const had = new Map((before ?? []).map((row) => [row.key, row]));
    const asItWas = (row: FieldRow): FieldRow => {
      const was = had.get(row.key);
      return was && sameRow(was, row) ? was : row;
    };
    if (!view()) {
      return fields()
        .map(({ key, name }) => asItWas({ key, name, items: itemsOf(key), more: true }))
        .filter((row) => row.items.length > 0);
    }
    const groups = new Map<string, FieldRow>();
    for (const entry of entries()) {
      if (taken().includes(entry)) continue;
      const group = groups.get(entry.key) ?? { key: entry.key, name: entry.name, items: [], more: false };
      group.items.push({ item: entry.item, of: entry.of ?? [] });
      groups.set(entry.key, group);
    }
    return [...groups.values()].map(asItWas);
  });
  const virtual = () => entries().length >= INCOMING_VIRTUAL_FROM;
  return (
    <PageEntityProvider value={() => page().id}>
      <Show when={rows().length > 0}>
        <dl class={[fieldGridClass, { "mt-5": props.afterFields }]} data-testid="incoming-by-field">
          <VirtualRows
            rows={rows()}
            virtual={virtual()}
            soon={entries().length >= INCOMING_VIRTUAL_FROM / 2}
            estimateSize={ROW_HEIGHT}
            gap={ROW_GAP}
            class="col-span-full"
            rowClass={ownRowClass}
          >
            {(row, index) => (
              <IncomingRow name={row.name} ruled={props.afterFields || index() > 0}>
                {/* (what is drawn in it is in a list of what refers to the item: a card a model names is told so) */}
                <InIncomingProvider value={true}>
                  {props.chips(row.items.filter(({ of }) => of.length === 0).map(({ item }) => item))}
                  <For each={row.items.filter(({ of }) => of.length > 0)}>
                    {({ item, of }) => (
                      <span class="inline-flex max-w-full min-w-0 flex-wrap items-center gap-1.5" data-testid="incoming-of-other">
                        {props.chips([item])}
                        <SaidOf entities={of} />
                      </span>
                    )}
                  </For>
                </InIncomingProvider>
                <Show when={row.more && leftOf(row.key) > 0}>
                  <MoreIncoming
                    sources={sources().filter((source) => source.leftOf(row.key) > 0)}
                    field={row.key}
                    left={leftOf(row.key)}
                    onRead={onRead}
                  />
                </Show>
              </IncomingRow>
            )}
          </VirtualRows>
        </dl>
      </Show>
      <Show when={view() && partial().length > 0}>
        <ReadAllIncoming
          fields={partial()}
          left={partial().reduce((sum, field) => sum + field.left, 0)}
          onRead={onRead}
        />
      </Show>
      <Show when={included().length > 0}>
        <ReadOthers entities={included()} again={props.initial} onRead={setExtrasRead} />
      </Show>
      <Show when={view()}>
        {(chosen) => (
          <Errored
            fallback={(error) => {
              // (said in the browser's console, so that a module's author sees why there is nothing)
              console.error("A view of an interface module failed:", error());
              return null;
            }}
          >
            <Loading fallback={null}>
              {/* (`Dynamic`: the view chosen is read where it is shown, so another one chosen is shown) */}
              <Dynamic
                component={chosen().component}
                type={page().type}
                id={page().id}
                model={props.model}
                entries={taken()}
              />
            </Loading>
          </Errored>
        )}
      </Show>
    </PageEntityProvider>
  );
}

/**
 * A key on the left, chips on the right, laid out as a row of the item's fields is (a row of the same grid, or one
 * of its own, see `ownRowClass`), with more room above it and between its items, and the chips of a line centred on
 * each other (some are taller, wrapped in semantic spaces). `ruled`: a hairline above it (not the first row, unless
 * the item's own fields come before)
 */
function IncomingRow(props: ParentProps<{ name: string; ruled: boolean }>) {
  return (
    <div
      class={[
        "col-span-full grid grid-cols-subgrid gap-y-1.5",
        { "border-t": props.ruled, [fieldRuleClass]: props.ruled, "pt-6": props.ruled, "@max-sm:pt-3": props.ruled },
      ]}
    >
      <dt class="pt-1 text-xs font-semibold text-slate-500 uppercase">{props.name}</dt>
      <dd class="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-6">{props.children}</dd>
    </div>
  );
}

/**
 * After the items of a row of what refers to an entity, when there are more than were read with it: "and 109 more",
 * which reads the next of them (a hundred at a time, by label, as the first were) and gives the row what it has now.
 */
function MoreIncoming(props: {
  /** The entities that have more of the field: the item of the page, or those included with it */
  sources: Source[];
  field: string;
  /** How many the row does not have */
  left: number;
  onRead: (found: { id: string; fields: Read }[]) => void;
}) {
  const api = useApi();
  const { t } = useTranslations();
  const [reading, setReading] = createSignal(false);
  const read = async () => {
    const field = props.field;
    const found: { id: string; fields: Read }[] = [];
    setReading(true);
    try {
      await aFewAtATime(props.sources, async (source) => {
        // (whole pages from the start: what the row has of the page it is in is read again with the rest of it)
        const items = source.itemsOf(field);
        const page = Math.floor(items.length / INCOMING_PAGE) + 1;
        const kept = items.slice(0, (page - 1) * INCOMING_PAGE);
        const answer = await getIncoming(api, source.type, source.id, field, page);
        found.push({ id: source.id, fields: { [field]: [...kept, ...answer.results] } });
      });
      props.onRead(found);
    } finally {
      setReading(false);
    }
  };
  return (
    <button
      type="button"
      class={buttonClass("quiet")}
      disabled={reading()}
      data-testid="incoming-more"
      onClick={() => void read()}
    >
      {t("incoming_more", "and {count} more", { count: props.left })}
    </button>
  );
}

/**
 * Above an interface module's view of what refers to an entity, when not all of it has been read: the view has only
 * what the page has (sorted by date, the first few of each field are not the earliest), so it says how many are
 * missing, and reads them all when asked.
 */
function ReadAllIncoming(props: {
  /** The fields that have more than was read, by key, each with the entity it is of */
  fields: { source: Source; key: string }[];
  left: number;
  /** (once, with every field: the view is laid out again for each change of what it has) */
  onRead: (found: { id: string; fields: Read }[]) => void;
}) {
  const api = useApi();
  const { t } = useTranslations();
  const [reading, setReading] = createSignal(false);
  const all = async (source: Source, key: string): Promise<Data[]> => {
    let items: Data[] = [];
    for (let page = 1; ; page++) {
      const answer = await getIncoming(api, source.type, source.id, key, page, 500);
      items = [...items, ...answer.results];
      if (answer.results.length === 0 || items.length >= answer.count) return items;
    }
  };
  const read = async () => {
    setReading(true);
    try {
      const found = new Map<string, Read>();
      await aFewAtATime(props.fields, async ({ source, key }) => {
        const items = await all(source, key);
        found.set(source.id, { ...found.get(source.id), [key]: items });
      });
      props.onRead([...found].map(([id, fields]) => ({ id, fields })));
    } finally {
      setReading(false);
    }
  };
  return (
    <p class="mt-6 flex flex-wrap items-center gap-3 text-xs text-slate-600" data-testid="incoming-not-read">
      <span>{t("incoming_not_read", "{count} more refer to this and are not read yet", { count: props.left })}</span>
      <button
        type="button"
        class={buttonClass("quiet")}
        disabled={reading()}
        onClick={() => void read()}
      >
        {t("incoming_read_all", "Read them all")}
      </button>
    </p>
  );
}
