// Taking a newly saved version of an item into a form that has changes of its own: a three-way merge over the data
// of the form (implementation_docs/live-editing-plan.md, "Taking in a saved version"). `base` is the version the form
// started from, `ours` the form as it is now, `theirs` the version saved since. What we changed is the difference
// between base and ours; what they changed, between base and theirs:
//
// - a field we did not change takes their value;
// - a field we changed and they did not keeps ours;
// - a field both changed keeps ours, and is said to be in conflict, with their value;
// - a node of the saved item that we changed and that is gone from their version is set aside (it cannot be saved:
//   it is no longer there), with what we had written, and their version stands in its place;
// - a list of nodes is merged by membership: what they have, less what we removed, plus what we added.
//
// A node is the same node by its id; a new node of ours has none. What is inside a node both changed is merged field
// by field in its turn. A literal (whatever it holds), a list of values and a list of annotated values are each one
// value: changed by both, in conflict as a whole. Afterwards the base is `theirs` and the form is `merged`: merged
// again with the same version, nothing changes and nothing is in conflict.
import { isEmpty, sameValue } from "./align";
import type { FormData, Path } from "./formValue";
import { getModel } from "./lookup";
import type { ModelDefinitions } from "../types";

/** A value both changed: the form keeps ours at `path` (of the merged item); `theirs` is what the saved version has */
export interface MergeConflict {
  path: Path;
  ours: unknown;
  theirs: unknown;
}

/**
 * A node we changed that the saved version no longer has: `ours` is the node as we had it and `base` as it was
 * before; `path` (of the merged item) is the field it was in, a list or the place of one
 */
export interface SetAside {
  path: Path;
  ours: FormData;
  base: FormData;
}

export interface Merged {
  /** What the form is to hold: a new tree, sharing nothing with what was given */
  merged: FormData;
  conflicts: MergeConflict[];
  setAside: SetAside[];
}

const isObject = (value: unknown): value is FormData =>
  typeof value === "object" && value !== null && !Array.isArray(value);

const idOf = (value: unknown): string | undefined =>
  isObject(value) && ((typeof value.id === "string" && value.id !== "") || typeof value.id === "number")
    ? String(value.id)
    : undefined;

// (a box emptied is the same as a value never given: "" and [] are what a form holds where the API sends nothing)
const same = (a: unknown, b: unknown) => (isEmpty(a) && isEmpty(b)) || sameValue(a, b);

const copy = <T>(value: T): T => (value === undefined ? value : structuredClone(value));

interface Context {
  definitions: ModelDefinitions;
  conflicts: MergeConflict[];
  setAside: SetAside[];
}

/** The form's item (`ours`, begun from `base`) with the version saved since (`theirs`) taken in */
export function mergeVersions(definitions: ModelDefinitions, base: FormData, ours: FormData, theirs: FormData): Merged {
  const context: Context = { definitions, conflicts: [], setAside: [] };
  // (the head is one node, whatever each says its id or its type is)
  const merged = same(ours, base) ? copy(theirs) : mergeObject(context, base, ours, theirs, []);
  return { merged, conflicts: context.conflicts, setAside: context.setAside };
}

function mergeValue(context: Context, base: unknown, ours: unknown, theirs: unknown, path: Path, whole: boolean): unknown {
  if (same(ours, base)) return copy(theirs);
  if (same(theirs, base) || same(ours, theirs)) return copy(ours);
  if (!whole) {
    const lists = nodeLists(base, ours, theirs);
    if (lists) return mergeList(context, lists, path);
    if (isObject(ours) && isObject(theirs)) {
      const id = idOf(ours);
      if (id !== undefined && id === idOf(theirs)) {
        return mergeObject(context, idOf(base) === id ? (base as FormData) : {}, ours, theirs, path);
      }
      // (a thing with no id, an embedded object or the properties of a relation, that was there before: its parts)
      if (id === undefined && idOf(theirs) === undefined && ours.type === theirs.type && isObject(base) && idOf(base) === undefined) {
        return mergeObject(context, base, ours, theirs, path);
      }
    }
    // (a node of the saved item that we changed, and that they took away or put another in the place of)
    const before = idOf(base);
    if (before !== undefined && idOf(ours) === before) {
      context.setAside.push({ path, ours: copy(ours as FormData), base: copy(base as FormData) });
      return copy(theirs);
    }
  }
  context.conflicts.push({ path, ours: copy(ours), theirs: copy(theirs) });
  return copy(ours);
}

function mergeObject(context: Context, base: FormData, ours: FormData, theirs: FormData, path: Path): FormData {
  // (a literal is one value, whatever it holds: a stored search pattern is an object with a `type`)
  const literals = new Set<string>();
  for (const type of new Set([ours.type, theirs.type])) {
    const model = typeof type === "string" ? getModel(context.definitions, type) : undefined;
    for (const field of model?.fields ?? []) if (field.kind === "literal") literals.add(field.key);
  }
  const merged: FormData = {};
  for (const key of new Set([...Object.keys(theirs), ...Object.keys(ours)])) {
    const value = mergeValue(context, base[key], ours[key], theirs[key], [...path, key], literals.has(key));
    if (value !== undefined) merged[key] = value;
  }
  return merged;
}

interface NodeLists {
  base: FormData[];
  ours: FormData[];
  theirs: FormData[];
}

// (the three as lists of nodes, if that is what they are: every saved item with an id of its own, ours with or
// without; a field that had nothing is an empty list)
function nodeLists(base: unknown, ours: unknown, theirs: unknown): NodeLists | undefined {
  const lists = [base ?? [], ours ?? [], theirs ?? []];
  if (!lists.every((list) => Array.isArray(list) && list.every(isObject))) return undefined;
  const [was, mine, saved] = lists as FormData[][];
  for (const list of [was!, saved!]) if (list.some((item) => idOf(item) === undefined)) return undefined;
  for (const list of [was!, mine!, saved!]) {
    const ids = list.map(idOf).filter((id) => id !== undefined);
    if (new Set(ids).size !== ids.length) return undefined;
  }
  return { base: was!, ours: mine!, theirs: saved! };
}

function mergeList(context: Context, lists: NodeLists, path: Path): unknown[] {
  const keyed = (list: FormData[]) => new Map(list.map((item, index) => [idOf(item) ?? `+${index}`, item]));
  const base = keyed(lists.base);
  const ours = keyed(lists.ours);
  const theirs = keyed(lists.theirs);
  for (const [key, item] of ours) {
    const before = base.get(key);
    if (before !== undefined && !theirs.has(key) && !same(item, before)) {
      context.setAside.push({ path, ours: copy(item), base: copy(before) });
    }
  }
  // (their order, unless they left the order alone: then ours, which may be one we made. What the other side added
  // comes straight after what it follows there, so that what replaces a node is where the node was: what is taken
  // out keeps its place until the order is made)
  const inBase = [...theirs.keys()].filter((key) => base.has(key));
  const theyMoved = !sameValue(inBase, [...base.keys()].filter((key) => theirs.has(key)));
  const [spine, other] = theyMoved ? [theirs, ours] : [ours, theirs];
  const placed = [...spine.keys()];
  let after = -1;
  for (const key of other.keys()) {
    const at = placed.indexOf(key);
    if (at >= 0) after = at;
    else placed.splice((after += 1), 0, key);
  }
  // (what they have, less what we removed, plus what we added)
  const order = placed.filter((key) => !base.has(key) || (ours.has(key) && theirs.has(key)));
  return order.map((key, index) => {
    const mine = ours.get(key);
    const saved = theirs.get(key);
    if (mine === undefined) return copy(saved);
    if (saved === undefined) return copy(mine);
    return mergeValue(context, base.get(key), mine, saved, [...path, index], false);
  });
}

/** A step of a path that stays true while a list changes: a key, or the node of a list by its id, wherever it is in it */
export type AnchoredStep = string | number | { id: string };

/**
 * `path` of `root` with each place in a list that holds a node said by the node's id: where a conflict is, for as
 * long as the form goes on being changed (a node moved in its list, or one added before it)
 */
export function anchorPath(root: unknown, path: Path): AnchoredStep[] {
  let at = root;
  return path.map((key) => {
    at = typeof at === "object" && at !== null ? (at as Record<string | number, unknown>)[key] : undefined;
    const id = typeof key === "number" ? idOf(at) : undefined;
    return id === undefined ? key : { id };
  });
}

/** Where `steps` (of `anchorPath`) lead in `root` as it is now; nothing if a node on the way is no longer in its list */
export function findAnchored(root: unknown, steps: AnchoredStep[]): Path | undefined {
  const path: Path = [];
  let at = root;
  for (const step of steps) {
    if (typeof at !== "object" || at === null) return undefined;
    let key: string | number;
    if (typeof step === "object") {
      if (!Array.isArray(at)) return undefined;
      key = at.findIndex((item) => idOf(item) === step.id);
      if (key < 0) return undefined;
    } else key = step;
    path.push(key);
    at = (at as Record<string | number, unknown>)[key];
  }
  return path;
}
