import { createContext, createMemo, createSignal, createStore, reconcile, untrack, useContext } from "solid-js";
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
/**
 * The places of a form several people edit that are one person's while they write in them
 * (implementation_docs/live-editing-plan.md, steps 3.3 and 3.4). A row of the form holds its field while a box in it
 * has the focus; a row someone else holds, or that is inside what they hold, is marked with who, and its boxes are
 * off. What is wider than a row is held by whoever draws it: a card of several rows that are one value (`HeldAsOne`),
 * a dialog that changes a part when it is confirmed (`useClaim`)
 */
export interface FormClaims {
  /** Asks for the field at `path` for this person, until `release` */
  hold: (path: Path) => void;
  /** Lets go of the field at `path`, if it is the one held */
  release: (path: Path) => void;
  /**
   * Asks for the part at `path`, whole, for this person, until the function given back is called: for as long, it
   * is what they hold, whatever row has the focus
   */
  claim: (path: Path) => () => void;
  /** Who else holds the field at `path`, or something it is inside, if anyone (reactive) */
  heldBy: (path: Path) => { user: string; name: string | null } | undefined;
  /**
   * Who else holds something that is at `path`, inside it or around it, if anyone (reactive): what is there cannot
   * be taken out or replaced while they do
   */
  heldIn: (path: Path) => { user: string; name: string | null } | undefined;
}

export interface ItemFormState {
  /** Only in a form several people edit (a room's): `FormClaims` */
  claims?: FormClaims;
  /** What is at `path` (reactive) */
  get: (path: Path) => unknown;
  set: (path: Path, value: unknown) => void;
  /** Takes out an item of a list, or a key of an object */
  remove: (path: Path) => void;
  /** The whole item as it is now, a plain copy */
  plain: () => FormData;
  /**
   * Whether `part` (a document inside the item, or the like) is one the saved item has, as against one made in the
   * form and not saved yet. Ask this, not whether it has an id: in a form several people edit, what is new has an id
   * from the start
   */
  isSaved: (part: unknown) => boolean;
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

/**
 * What a form keeps beside its item, whichever way the item is kept (here, or in a room: `createRoomFormState`): the
 * problems found on save and the rows they are placed at, and the folding of every block. `watching` says whether
 * the rows coming and going are to be followed (`rowsChanged`): only while something is placed by them as they are
 */
export function createFormChrome(watching: () => boolean = () => false) {
  const [problems, setPlaced] = createSignal<PlacedProblem[]>([]);
  const [rowsChanged, setRowsChanged] = createSignal(0);
  const rowsMoved = () => {
    if (untrack(watching)) setRowsChanged((count) => count + 1);
  };
  const [blocks, setBlocks] = createSignal(0);
  const [allFolded, setAllFolded] = createSignal(false);
  const [foldOrder, setFoldOrder] = createSignal<{ fold: boolean }>();
  // (the rows on the page, by path: a plain count, read only when problems are placed)
  const rows = new Map<string, number>();
  const rowOf = (path: Path): Path | undefined => {
    for (let length = path.length; length >= 0; length -= 1) {
      if (rows.has(keyOf(path.slice(0, length)))) return path.slice(0, length);
    }
    return undefined;
  };
  const folds: FormFolds = {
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
  };
  return {
    problems,
    rowsChanged,
    rowOf,
    folds,
    /** Something was added: what is folded all at once is no longer */
    unfold: () => setAllFolded(false),
    // (what is changed at `path` is no longer what was found wrong: what is in it, and what it is in, such as a list too short)
    clearAt: (path: Path) => {
      if (problems().length === 0) return;
      setPlaced((all) =>
        all.filter(({ problem }) => !startsWith(problem.path, path) && !startsWith(path, problem.path)),
      );
    },
    setProblems: (found: FieldProblem[]) => {
      const placed = found.map((problem) => ({ problem, row: rowOf(problem.path) }));
      setPlaced(placed);
      return placed;
    },
    /** The problems found on save that are placed at the row with this key */
    placedAt: (key: string): FieldProblem[] =>
      problems()
        .filter(({ row }) => row !== undefined && keyOf(row) === key)
        .map(({ problem }) => problem),
    registerRow: (path: Path) => {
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
}

/** Starts from a copy of `initial` */
export function createItemFormState(initial: FormData, options: ItemFormOptions = {}): ItemFormState {
  const { headId, fill, binder } = options;
  const [data, setData] = createStore<FormData>(structuredClone(initial));
  // (the item with every change made so far: what is written to the store is read back from it only once Solid has
  // flushed, and a handler that writes and then saves, searches or writes again is to have what it wrote)
  let mirror: FormData = structuredClone(initial);
  const change = (make: (draft: FormData) => void) =>
    setData((draft) => {
      make(draft);
      mirror = snapshotDeep(draft) as FormData;
    });
  const comparable = options.comparable ?? ((item: FormData) => snapshotDeep(item));
  // (what the item is compared with: plain copies, made once, and again when a saved version is taken in)
  const began = comparable(structuredClone(initial));
  const [startedAs, setStartedAs] = createSignal(began);
  const [baseline, setBaseline] = createSignal(
    options.baseline === undefined ? began : comparable(structuredClone(options.baseline)),
  );
  // (the saved version the form's item is a change of)
  let base = structuredClone(initial);
  const now = createMemo(() => comparable(data));
  const changed = createMemo(() => !sameValue(now(), baseline()));
  const edited = createMemo(() => !sameValue(now(), startedAs()));
  // (what both changed, not yet settled)
  const [held, setHeld] = createSignal<HeldConflict[]>([]);
  const chrome = createFormChrome(() => held().length > 0);
  const { problems, rowsChanged, rowOf, clearAt } = chrome;
  // (what the hooks say about the item as it is, by the path of the field: worked out again when the item changes)
  const notices = createMemo(() => binder?.notices?.(data) ?? []);
  // (the conflicts that still stand, each where it is now: its place is still there, and holds what we had. One whose
  // node was taken out, or whose value was changed by something else, such as a binding, is no longer one)
  const conflicts = createMemo(() =>
    held().flatMap((conflict) => {
      const path = findAnchored(data, conflict.steps);
      if (!path || !sameOrBothEmpty(snapshotDeep(getAt(data, path)), conflict.ours)) return [];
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
    const pending = binder?.before(mirror, path, typeof next === "object" && next !== null) ?? [];
    change((draft) => {
      setAt(draft, path, next);
      binder?.after(draft, pending);
    });
    clearAt(path);
  };
  const remove = (path: Path) => {
    const settled = settledBy(path);
    const pending = binder?.before(mirror, path, false) ?? [];
    change((draft) => {
      removeAt(draft, path);
      binder?.after(draft, pending);
    });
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
    get: (path) => getAt(data, path),
    set: (path, value) => {
      if (typeof value === "object" && value !== null) chrome.unfold();
      const next = fill && typeof value === "object" && value !== null && !Array.isArray(value) ? fill(value as FormData) : value;
      const settled = settledBy(path);
      write(path, next);
      forget(settled);
    },
    remove,
    plain: () => structuredClone(mirror),
    headId,
    isSaved: (part) => typeof (part as FormData | null | undefined)?.id === "string" && (part as FormData).id !== "",
    takeIn: (theirs, by) => {
      const result = mergeVersions(options.definitions ?? { models: {}, enums: {} }, base, structuredClone(mirror), theirs);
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
      change((draft) => {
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
    setProblems: chrome.setProblems,
    problemsAt: (path) => {
      const key = keyOf(path);
      return [...chrome.placedAt(key), ...notices().filter((notice) => keyOf(notice.path) === key), ...conflictsAt(key)];
    },
    changed,
    edited,
    folds: chrome.folds,
    registerRow: chrome.registerRow,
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
