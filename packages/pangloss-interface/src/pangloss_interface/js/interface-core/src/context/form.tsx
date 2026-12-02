import { action, createContext, createMemo, createOptimisticStore, createSignal, createStore, flush, reconcile, snapshot, untrack, until, useContext } from "solid-js";
import type { Accessor, ParentProps } from "solid-js";
import { anchorPath, findAnchored, getAt, isEmptyValue, mergeVersions, removeAt, sameValue, setAt } from "../schema";
import type { AnchoredStep, FieldProblem, FormData, FormHook, Merged, Path } from "../schema";
import type { ModelDefinitions } from "../types";

/** A problem, and the row of the form it is shown at (none: it is told elsewhere, in the toast) */
export interface PlacedProblem {
  problem: FieldProblem;
  row: Path | undefined;
}

/**
 * The item being edited by a form: a store (so that the field being typed in is changed, and
 * not the whole tree, and keeps the focus), read and written by path.
 */
export interface ItemFormState {
  /** What is at `path` (reactive) */
  get: (path: Path) => unknown;
  set: (path: Path, value: unknown) => void;
  /** Takes out an item of a list, or a key of an object */
  remove: (path: Path) => void;
  /** The whole item as it is now, a plain copy */
  plain: () => FormData;
  /** The id of the item, if it is one that exists (not one being made): what is cut from it and pasted back keeps its ids */
  headId?: string;
  /**
   * Takes in a version of the item saved since the form began (`theirs`, its edit view), under the changes the form
   * has: a three-way merge (`mergeVersions`) from the version the form is based on, which is `theirs` from then on.
   * What we did not change becomes theirs, where it is, without the rest of the form being made again; what is left
   * of our changes is what `changed` and `edited` then say. Gives back what both changed and what was set aside.
   * What both changed keeps ours, and is said at its row (`problemsAt`, a `saved_differently` notice with their
   * value, and `by` who saved it) until it is settled, or the value is changed
   */
  takeIn: (theirs: FormData, by?: string) => Merged;
  /**
   * Ends the `saved_differently` notice at `path` (the notice's own path): with `take`, the value there becomes the
   * saved version's; without, ours stays
   */
  settleConflict: (path: Path, take: boolean) => void;
  /**
   * What is wrong (found when it was saved), each at the row of the form it is shown at: the row
   * with the longest path that the problem is under. Changing a value takes away the problems in it.
   */
  problems: Accessor<PlacedProblem[]>;
  /** Shows these problems instead of those shown; gives them back placed */
  setProblems: (problems: FieldProblem[]) => PlacedProblem[];
  /**
   * The problems shown at the row of `path` (reactive): those found on save placed there, and what the form's hooks
   * say about the field at `path` as the item is now (`FormHook.notices`: a bound value that cannot go there), and
   * what a version saved meanwhile changed that we changed too (`takeIn`), which is not wrong and stops no save
   */
  problemsAt: (path: Path) => FieldProblem[];
  /** Says that a row of the form shows the field at `path`, for as long as it is there: call what it gives back to take it away */
  registerRow: (path: Path) => () => void;
  /**
   * Whether the item is not what it is when there is nothing to save (`ItemFormOptions.baseline`): what turns Save on
   * (reactive). Compared as `ItemFormOptions.comparable` makes them
   */
  changed: Accessor<boolean>;
  /** Whether the item is not what the form started with: what asks before the form is left (reactive) */
  edited: Accessor<boolean>;
  /** Folding every block of the form at once (the button in the console) */
  folds: FormFolds;
  /**
   * Whether the relation at `path` holds what the form is given and may not change (`ItemFormOptions.fixed`): the
   * new entity in a companion's part, shown as itself, with no search and no way to remove it
   */
  fixed?: (path: Path) => boolean;
}

/**
 * Every block of a form folded at once, and unfolded again. While all are folded, a block that comes to be made
 * because the one it is in was unfolded starts folded too, so that the structure opens a level at a time; adding
 * something ends that (what was just added is to be filled in).
 */
export interface FormFolds {
  /** Whether there are blocks on the form to fold (reactive) */
  any: Accessor<boolean>;
  /** Says that a block is on the form, for as long as it is: call what it gives back to take it away */
  register: () => () => void;
  /** Whether all were folded by the button, and a new block is to start folded (reactive) */
  allFolded: Accessor<boolean>;
  /** The last click of the button, a new object each time: what the blocks on the form follow */
  order: Accessor<{ fold: boolean } | undefined>;
  toggle: () => void;
}

const keyOf = (path: Path) => JSON.stringify(path);
// (a value both changed, kept by where it is whatever is moved around it)
interface HeldConflict {
  steps: AnchoredStep[];
  ours: unknown;
  theirs: unknown;
  by: string | undefined;
}
const sameOrBothEmpty = (a: unknown, b: unknown) => (isEmptyValue(a) && isEmptyValue(b)) || sameValue(a, b);
const startsWith = (path: Path, prefix: Path) => prefix.length <= path.length && prefix.every((key, at) => path[at] === key);

/** SPIKE: a change to a shared draft, by path */
export type DraftChange = { op: "set"; path: Path; value: unknown } | { op: "remove"; path: Path };

/** SPIKE: a draft shared through the interface's server (step 0.1 of the live editing plan) */
export interface SharedDraft {
  source: () => AsyncIterable<{ serial: number; draft: FormData }>;
  send: (changes: DraftChange[]) => Promise<number>;
  /** How the action is called: "plain" in the handler, "micro" in a microtask after it */
  mode?: "plain" | "micro" | "pause";
}

/** What a form does beside keeping the item (see `createItemFormState`) */
export interface ItemFormOptions {
  /** The id of the item, if it is one that exists */
  headId?: string;
  /**
   * Given every object that is set (an item added, a type chosen, what is pasted), and what it gives back is set
   * instead: what a new item in this form starts with (see `fillEmbedded`)
   */
  fill?: (item: FormData) => FormData;
  /**
   * What is done around each change: the bindings of the models (a field copied to the fields of what its relation
   * holds, as it changes: `createBinder`) and their shares (`createSharer`), as one (`composeHooks`)
   */
  binder?: FormHook<unknown>;
  /** What the item is when there is nothing to save (`changed`); without it, `initial` */
  baseline?: FormData;
  /**
   * What is compared to tell whether the item has changed (`changed`, `edited`): given the item (a store, so that what
   * it reads is followed) and gives back a plain value. Without it, the whole item
   */
  comparable?: (item: FormData) => unknown;
  /** The relations whose value is given and not to be changed (see `ItemFormState.fixed`) */
  fixed?: (path: Path) => boolean;
  /** The models, for `takeIn` (which fields are literals, one value whatever they hold) */
  definitions?: ModelDefinitions;
  /** SPIKE */
  shared?: SharedDraft;
}

/** Starts from a copy of `initial` */
export function createItemFormState(initial: FormData, options: ItemFormOptions = {}): ItemFormState {
  const { headId, fill, binder } = options;
  const shared = options.shared;
  const [local, setLocal] = createStore<FormData>(structuredClone(initial));
  // SPIKE: the item is the room's draft, with our changes shown over it until the feed brings them back
  const [view, setView] = shared
    ? createOptimisticStore<{ serial: number; item: FormData }>(
        async function* () {
          for await (const next of shared.source()) {
            const stats = ((globalThis as any).__spike ??= { started: 0, sent: 0, acked: 0, timedOut: 0, feed: -1, t0: performance.now(), events: [] as unknown[] });
            stats.feed = next.serial;
            yield { serial: next.serial, item: next.draft };
          }
        },
        { serial: -1, item: structuredClone(initial) },
        { key: "id", seedLoadingValue: true },
      )
    : [undefined, undefined];
  const push = shared
    ? action(function* (apply: (draft: FormData) => void, changes: DraftChange[]) {
        const stats = ((globalThis as any).__spike ??= { started: 0, sent: 0, acked: 0, timedOut: 0, feed: -1, t0: performance.now(), events: [] as unknown[] });
        stats.started += 1;
        setView!((draft) => apply(draft.item));
        const serial: number = yield shared.send(changes);
        stats.sent += 1;
        try {
          yield until(() => view!.serial >= serial, { timeout: 15_000 });
          stats.acked += 1;
        } catch {
          stats.timedOut += 1;
          // (the next draft brings it)
        }
        if (stats.acked + stats.timedOut === stats.started) stats.events.push(["all done", Math.round(performance.now() - stats.t0), { ...stats, events: undefined }]);
      })
    : undefined;
  // SPIKE, mode "pause": a text being typed is kept here, and sent when the typing stops for a moment
  const [typing, setTyping] = createStore<Record<string, { value: unknown }>>({});
  const timers = new Map<string, ReturnType<typeof setTimeout>>();
  const item = (): FormData => (view ? view.item : local);
  const setData = (apply: (draft: FormData) => void, changes?: DraftChange[]) => {
    if (!push) return setLocal(apply);
    if (!changes) return;
    const go = () => void push(apply, changes).catch((error) => console.error("spike: change refused", error));
    if (shared!.mode === "micro") queueMicrotask(go);
    else go();
  };
  const comparable = options.comparable ?? ((item: FormData) => snapshotDeep(item));
  // (what the item is compared with: plain copies, made once, and again when a saved version is taken in)
  const began = comparable(structuredClone(initial));
  const [startedAs, setStartedAs] = createSignal(began);
  const [baseline, setBaseline] = createSignal(
    options.baseline === undefined ? began : comparable(structuredClone(options.baseline)),
  );
  // (the saved version the form's item is a change of)
  let base = structuredClone(initial);
  const now = createMemo(() => comparable(item()));
  const changed = createMemo(() => !sameValue(now(), baseline()));
  const edited = createMemo(() => !sameValue(now(), startedAs()));
  const [problems, setPlaced] = createSignal<PlacedProblem[]>([]);
  // (what both changed, not yet settled; and a count of the rows coming and going, followed only while there are any)
  const [held, setHeld] = createSignal<HeldConflict[]>([]);
  const [rowsChanged, setRowsChanged] = createSignal(0);
  const rowsMoved = () => {
    if (untrack(held).length > 0) setRowsChanged((count) => count + 1);
  };
  const [blocks, setBlocks] = createSignal(0);
  const [allFolded, setAllFolded] = createSignal(false);
  const [foldOrder, setFoldOrder] = createSignal<{ fold: boolean }>();
  // (what the hooks say about the item as it is, by the path of the field: worked out again when the item changes)
  const notices = createMemo(() => binder?.notices?.(item()) ?? []);
  // (the rows on the page, by path: a plain count, read only when problems are placed)
  const rows = new Map<string, number>();
  const rowOf = (path: Path): Path | undefined => {
    for (let length = path.length; length >= 0; length -= 1) {
      if (rows.has(keyOf(path.slice(0, length)))) return path.slice(0, length);
    }
    return undefined;
  };
  // (what is changed at `path` is no longer what was found wrong: what is in it, and what it is in, such as a list too short)
  const clearAt = (path: Path) => {
    if (problems().length === 0) return;
    setPlaced((all) =>
      all.filter(({ problem }) => !startsWith(problem.path, path) && !startsWith(path, problem.path)),
    );
  };
  // (the conflicts that still stand, each where it is now: its place is still there, and holds what we had. One whose
  // node was taken out, or whose value was changed by something else, such as a binding, is no longer one)
  const conflicts = createMemo(() =>
    held().flatMap((conflict) => {
      const path = findAnchored(item(), conflict.steps);
      if (!path || !sameOrBothEmpty(snapshotDeep(getAt(item(), path)), conflict.ours)) return [];
      return [{ ...conflict, path }];
    }),
  );
  // (a value changed by hand is settled: at the conflict or inside it. Found before the change is made)
  const settledBy = (path: Path) => {
    if (untrack(held).length === 0) return [];
    return untrack(conflicts).filter((conflict) => startsWith(path, conflict.path));
  };
  const forget = (settled: { steps: AnchoredStep[] }[]) => {
    if (settled.length === 0) return;
    const keys = new Set(settled.map((conflict) => keyOf(conflict.steps as Path)));
    setHeld((all) => all.filter((conflict) => !keys.has(keyOf(conflict.steps as Path))));
  };
  const write = (path: Path, next: unknown) => {
    if (shared?.mode === "pause" && typeof next === "string") {
      const key = keyOf(path);
      setTyping((draft) => {
        draft[key] = { value: next };
      });
      clearTimeout(timers.get(key));
      timers.set(
        key,
        setTimeout(() => {
          timers.delete(key);
          const value = untrack(() => typing[key]?.value);
          // (the text stays here until the feed has it: taken away before, the box is written with the old value
          // for a moment and the cursor goes to its end; taken away in the tick that starts the action, later typing
          // is held behind the action)
          const settle = () => {
            if (untrack(() => typing[key]?.value) !== value) return;
            setTyping((draft) => {
              delete draft[key];
            });
          };
          void push!((draft) => setAt(draft, path, value), [{ op: "set", path, value }]).then(settle, settle);
        }, 300),
      );
      return;
    }
    const pending = binder?.before(item(), path, typeof next === "object" && next !== null) ?? [];
    setData(
      (draft) => {
        setAt(draft, path, next);
        binder?.after(draft, pending);
      },
      [{ op: "set", path, value: next }],
    );
    clearAt(path);
  };
  const remove = (path: Path) => {
    const settled = settledBy(path);
    const pending = binder?.before(item(), path, false) ?? [];
    setData(
      (draft) => {
        removeAt(draft, path);
        binder?.after(draft, pending);
      },
      [{ op: "remove", path }],
    );
    // (the places after it in a list move up: what was found in the list is no longer where it was)
    clearAt(typeof path.at(-1) === "number" ? path.slice(0, -1) : path);
    forget(settled);
  };
  // (each at the row with the longest path it is under, as the rows are now: one folded away shows it on the row above)
  const conflictsAt = (key: string): FieldProblem[] => {
    const standing = conflicts();
    if (standing.length === 0) return [];
    rowsChanged();
    return standing
      .filter((conflict) => {
        const row = rowOf(conflict.path);
        return row !== undefined && keyOf(row) === key;
      })
      .map((conflict): FieldProblem => ({
        path: conflict.path,
        code: "saved_differently",
        params: conflict.by === undefined ? {} : { user: conflict.by },
        message: "",
        theirs: conflict.theirs,
      }));
  };
  return {
    get: (path) => {
      const held = shared?.mode === "pause" ? typing[keyOf(path)] : undefined;
      return held ? held.value : getAt(item(), path);
    },
    set: (path, value) => {
      if (typeof value === "object" && value !== null) setAllFolded(false);
      const next = fill && typeof value === "object" && value !== null && !Array.isArray(value) ? fill(value as FormData) : value;
      const settled = settledBy(path);
      write(path, next);
      forget(settled);
    },
    remove,
    plain: () => snapshot(item()) as FormData,
    headId,
    takeIn: (theirs, by) => {
      const result = mergeVersions(options.definitions ?? { models: {}, enums: {} }, base, snapshot(item()) as FormData, theirs);
      // (what was in conflict before and is not said again: still one if we kept ours and they have not changed theirs
      // since. Changed again, it is either a conflict of this merge or the same as ours)
      const found: HeldConflict[] = result.conflicts.map((conflict) => ({
        steps: anchorPath(result.merged, conflict.path),
        ours: conflict.ours,
        theirs: conflict.theirs,
        by,
      }));
      const again = new Set(found.map((conflict) => keyOf(conflict.steps as Path)));
      const kept = untrack(conflicts).filter((conflict) => {
        if (again.has(keyOf(conflict.steps as Path))) return false;
        const place = findAnchored(theirs, conflict.steps);
        return place !== undefined && sameOrBothEmpty(getAt(theirs, place), conflict.theirs);
      });
      setHeld([...kept.map(({ steps, ours, theirs: saved, by: who }) => ({ steps, ours, theirs: saved, by: who })), ...found]);
      // (not through the hooks: nothing here is typed by the person, and what a binding copies was saved as it is)
      setData((draft) => {
        reconcile(structuredClone(result.merged), "id")(draft);
      });
      base = structuredClone(theirs);
      const saved = comparable(structuredClone(theirs));
      setStartedAs(() => saved);
      setBaseline(() => saved);
      return result;
    },
    settleConflict: (path, take) => {
      const key = keyOf(path);
      const conflict = untrack(conflicts).find((one) => keyOf(one.path) === key);
      if (!conflict) return;
      if (take) {
        // (as a change made by hand, so that what is bound to the value follows it)
        if (conflict.theirs === undefined && typeof path.at(-1) === "string") remove(path);
        else write(path, structuredClone(conflict.theirs));
      }
      forget([conflict]);
    },
    fixed: options.fixed,
    problems,
    setProblems: (found) => {
      const placed = found.map((problem) => ({ problem, row: rowOf(problem.path) }));
      setPlaced(placed);
      return placed;
    },
    problemsAt: (path) => {
      const key = keyOf(path);
      return [
        ...problems()
          .filter(({ row }) => row !== undefined && keyOf(row) === key)
          .map(({ problem }) => problem),
        ...notices().filter((notice) => keyOf(notice.path) === key),
        ...conflictsAt(key),
      ];
    },
    changed,
    edited,
    folds: {
      any: () => blocks() > 0,
      register: () => {
        setBlocks((count) => count + 1);
        return () => setBlocks((count) => count - 1);
      },
      allFolded,
      order: foldOrder,
      toggle: () => {
        const fold = !allFolded();
        setAllFolded(fold);
        setFoldOrder({ fold });
      },
    },
    registerRow: (path) => {
      const key = keyOf(path);
      rows.set(key, (rows.get(key) ?? 0) + 1);
      rowsMoved();
      return () => {
        const left = (rows.get(key) ?? 1) - 1;
        if (left > 0) rows.set(key, left);
        else rows.delete(key);
        rowsMoved();
      };
    },
  };
}

// (a plain copy of the item that reads every part of it, so that a memo of it follows every change)
function snapshotDeep(value: unknown): unknown {
  if (Array.isArray(value)) return value.map(snapshotDeep);
  if (typeof value !== "object" || value === null) return value;
  return Object.fromEntries(Object.entries(value).map(([key, inner]) => [key, snapshotDeep(inner)]));
}

const FormContext = createContext<ItemFormState>();

export function ItemFormProvider(props: ParentProps<{ state: ItemFormState }>) {
  return <FormContext value={props.state}>{props.children}</FormContext>;
}

export function useItemForm(): ItemFormState {
  const state = useContext(FormContext);
  if (!state) throw new Error("useItemForm(): there is no <ItemFormProvider> above");
  return state;
}
