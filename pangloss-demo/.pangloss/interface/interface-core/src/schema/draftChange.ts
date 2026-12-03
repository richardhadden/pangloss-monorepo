// The changes of a draft that several people edit (implementation_docs/live-editing-plan.md, step 2.1): no components,
// no room. A form writes by path (`["statements", 2, "text"]`), and a place in a list is wrong the moment someone else
// adds or removes an item above it. So a change that leaves the browser says where it is by keys:
//
// - the *node* it is in: the nearest part of the draft around it that has an id of its own (a document inside the
//   item, a reified relation, a semantic space, a date that was saved), wherever that part is by then; none, the head;
// - the *steps* from there: the keys of objects, and an item of a list by its id (a reference to an entity by the
//   entity's id). Never a number.
//
// What cannot be said so (an item with no id: a value of a list of literals, an entity not yet chosen) is changed as
// its whole list: one value, the last one written wins. A new last item is an `add`, which goes to the end of the
// list as it then is. Every new node is given an id by the browser that makes it (`withKeys`): the API takes the id
// of a new node if every new node above it has one too (stage 0, 0.3), so a key is simply the id the node will have.
import type { FormData, Path } from "./formValue";
import { getAt, removeAt, setAt } from "./formValue";
import { getModel, urlsField } from "./lookup";
import type { ModelDefinition, ModelDefinitions, ModelKind } from "../types";

/** A step from a node to what is changed: a key of an object, or the item of a list that has this id */
export type KeyStep = string | { id: string };

/** Where a change is: `steps` from the part of the draft with the id `node` (absent: from the head) */
export interface DraftAddress {
  node?: string;
  steps: KeyStep[];
  /**
   * (of a change) Written by a form's hook after someone's change, not by a person: a bound field, a label worked
   * out. It is made in a place that is someone else's for now too (`Room.claim`): what it follows was changed
   */
  derived?: true;
}

/**
 * A change of a draft, as it is sent. `set` puts `value` at the last step (a key, or in the place of an item of a
 * list); `remove` deletes the key, or cuts the item out of its list; `add` puts `value` in the list at the last step
 * (a key): after the item with the id `after`, or at the end if there is none or it is no longer there
 */
export type DraftChange =
  | (DraftAddress & { op: "set"; value: unknown })
  | (DraftAddress & { op: "remove" })
  | (DraftAddress & { op: "add"; value: unknown; after?: string });

/** A change as a form makes it, by path */
export type DraftEdit = { op: "set"; path: Path; value: unknown } | { op: "remove"; path: Path };

/**
 * Why a change is not made: it is not a change at all (`malformed`); the node, or something on the way, is no longer
 * in the draft (`gone`); the field is not one a person writes (`read_only`: a protected or computed field, an id,
 * `meta`, an incoming relation) or not one the node has (`no_such_field`); what is added to is not a list
 * (`not_a_list`); two parts of the draft would have one id (`duplicate_key`)
 */
export type DraftRefusal = "malformed" | "gone" | "read_only" | "no_such_field" | "not_a_list" | "duplicate_key";

const isObject = (value: unknown): value is FormData =>
  typeof value === "object" && value !== null && !Array.isArray(value);

const idOf = (value: unknown): string | undefined =>
  isObject(value) && typeof value.id === "string" && value.id !== "" ? value.id : undefined;

const modelOf = (definitions: ModelDefinitions, value: FormData): ModelDefinition | undefined =>
  typeof value.type === "string" ? getModel(definitions, value.type) : undefined;

// (the kinds of thing a document is made of that the API gives an id when it makes them, and takes one for. An
// embedded value has an id once saved, but a new one is not given one here: nothing is in it but values)
const MADE_WITH_ID = new Set<ModelKind>(["Document", "ReifiedRelation", "ReifiedRelationDocument", "Conjunction", "SemanticSpace"]);

// (a literal is one value, whatever it holds: a stored search pattern is an object with a `type`, and no part of the
// draft is inside it)
const literalKeys = (model: ModelDefinition | undefined): Set<string> =>
  new Set((model?.fields ?? []).filter((field) => field.kind === "literal").map((field) => field.key));

// (a plain copy, of a store too, which `structuredClone` does not take)
function plainCopy<T>(value: T): T {
  if (Array.isArray(value)) return value.map(plainCopy) as T;
  if (!isObject(value)) return value;
  return Object.fromEntries(Object.entries(value).map(([key, inner]) => [key, plainCopy(inner)])) as T;
}

/** Whether `value` is a part of a draft with a key: it has an id, and is not a reference to an entity */
export function isKeyed(definitions: ModelDefinitions, value: unknown): value is FormData {
  return idOf(value) !== undefined && modelOf(definitions, value as FormData)?.kind !== "Entity";
}

// (every object of the draft, the head first: not what is inside a reference to an entity, a literal or `meta`.
// Ends when `each` says true)
function visit(definitions: ModelDefinitions, value: unknown, each: (part: FormData) => boolean | void, head = true): boolean {
  if (Array.isArray(value)) return value.some((item) => visit(definitions, item, each, false));
  if (!isObject(value)) return false;
  const model = modelOf(definitions, value);
  if (!head && model?.kind === "Entity") return false;
  if (each(value) === true) return true;
  const literals = literalKeys(model);
  return Object.entries(value).some(
    ([key, inner]) => key !== "meta" && !literals.has(key) && visit(definitions, inner, each, false),
  );
}

/** The part of `draft` with the key `node`; the head, for none or for the head's own id */
export function findNode(definitions: ModelDefinitions, draft: FormData, node: string | undefined): FormData | undefined {
  if (node === undefined || idOf(draft) === node) return draft;
  let found: FormData | undefined;
  visit(definitions, draft, (part) => {
    if (part !== draft && idOf(part) === node) found = part;
    return found !== undefined;
  });
  return found;
}

/** The keys of the parts of `draft`, the head's too: one that is there twice is given twice */
export function draftKeys(definitions: ModelDefinitions, draft: FormData): string[] {
  const keys: string[] = [];
  visit(definitions, draft, (part) => {
    const id = idOf(part);
    if (id !== undefined) keys.push(id);
  });
  return keys;
}

/** A random id for a new node (a UUID, version 4), also where the page is not served securely */
export function newKey(): string {
  if (typeof crypto.randomUUID === "function") return crypto.randomUUID();
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6]! & 0x0f) | 0x40;
  bytes[8] = (bytes[8]! & 0x3f) | 0x80;
  const hex = [...bytes].map((byte) => byte.toString(16).padStart(2, "0")).join("");
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

/**
 * A copy of `value` (what is to be put in a draft) in which every new node has an id, from `makeId`: each document,
 * reified relation, semantic space and conjunction in it that has none, at every level, so that none with an id is
 * inside one without (which the API refuses). A reference to an entity, an embedded value, an annotated value and a
 * literal are left as they are
 */
export function withKeys<T>(definitions: ModelDefinitions, value: T, makeId: () => string = newKey): T {
  if (Array.isArray(value)) return value.map((item) => withKeys(definitions, item, makeId)) as T;
  if (!isObject(value)) return value;
  const model = modelOf(definitions, value);
  if (model?.kind === "Entity") return plainCopy(value);
  const literals = literalKeys(model);
  const out: FormData = {};
  if (model && MADE_WITH_ID.has(model.kind) && idOf(value) === undefined) out.id = makeId();
  for (const [key, inner] of Object.entries(value)) {
    if (key === "id" && out.id !== undefined) continue;
    out[key] = key === "meta" || literals.has(key) ? plainCopy(inner) : withKeys(definitions, inner, makeId);
  }
  return out as T;
}

/**
 * The change that `edit` (a write of a form, by path) is in `draft` as it is before the write. A place in a list is
 * said by the id of the item there. Where the item has none, or its id is in the list twice, the change is of the
 * whole list: the list as the write leaves it. A write just past the end of a list is an `add`
 */
export function changeFor(definitions: ModelDefinitions, draft: FormData, edit: DraftEdit): DraftChange {
  const { path } = edit;
  let node: string | undefined;
  let steps: KeyStep[] = [];
  let at: unknown = draft;
  const address = (): DraftAddress => (node === undefined ? { steps } : { node, steps });
  for (let index = 0; index < path.length; index += 1) {
    const key = path[index]!;
    const last = index === path.length - 1;
    const next = getAt(at, [key]);
    const id = idOf(next);
    if (typeof key === "number") {
      const list: unknown[] = Array.isArray(at) ? at : [];
      if (last && edit.op === "set" && key >= list.length) return { op: "add", ...address(), value: edit.value };
      if (id === undefined || list.filter((item) => idOf(item) === id).length > 1) {
        const whole = { list: plainCopy(list) };
        const rest = ["list", ...path.slice(index)];
        if (edit.op === "set") setAt(whole, rest, edit.value);
        else removeAt(whole, rest);
        return { op: "set", ...address(), value: whole.list };
      }
    }
    // (inside a part with a key: from there on, whatever is done to what it is in)
    if (!last && isKeyed(definitions, next)) {
      node = id;
      steps = [];
    } else steps.push(typeof key === "number" ? { id: id! } : key);
    at = next;
  }
  return edit.op === "set" ? { op: "set", ...address(), value: edit.value } : { op: "remove", ...address() };
}

/** The ids of the parts of `item` that are its own (documents inside it and the like: not the entities it refers to), itself included */
export function partIds(definitions: ModelDefinitions, item: unknown, into: Set<string> = new Set()): Set<string> {
  if (Array.isArray(item)) for (const one of item) partIds(definitions, one, into);
  else if (typeof item === "object" && item !== null) {
    const id = idOf(item);
    if (id !== undefined && isKeyed(definitions, item)) into.add(id);
    // (an entity is referred to: what it holds is not of this item)
    if (id === undefined || isKeyed(definitions, item)) for (const inner of Object.values(item)) partIds(definitions, inner, into);
  }
  return into;
}

const sameJson = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

/**
 * The changes that make `before` into `after`, two states of one draft: what a form's hooks wrote after a change
 * (a binding, a share), which goes to the room with it. Part by part, by id; a key whose value differs is set whole
 * unless it holds the same part in both, or lists of items with ids in one order, of which those gone are removed,
 * those new added after the item before them, and those in both looked into. (`id` and `meta` are not looked at)
 */
export function changesBetween(definitions: ModelDefinitions, before: FormData, after: FormData): DraftChange[] {
  const out: DraftChange[] = [];
  const ids = (list: unknown[]): string[] | undefined => {
    const found = list.map(idOf);
    return found.every((id) => id !== undefined) && new Set(found).size === found.length ? (found as string[]) : undefined;
  };
  const item = (at: DraftAddress, id: string): DraftAddress => ({ ...at, steps: [...at.steps, { id }] });
  // (said item by item, if it can be: false, the list is to be set whole)
  const list = (was: unknown[], is: unknown[], at: DraftAddress): boolean => {
    const [old, now] = [ids(was), ids(is)];
    if (!old || !now) return false;
    const kept = now.filter((id) => old.includes(id));
    if (!sameJson(kept, old.filter((id) => now.includes(id)))) return false;
    // (nothing can be added before the first item)
    if (now.length > kept.length && kept.length > 0 && !old.includes(now[0]!)) return false;
    for (const id of old) if (!now.includes(id)) out.push({ op: "remove", ...item(at, id) });
    is.forEach((entry, index) => {
      const id = now[index]!;
      const previous = was[old.indexOf(id)];
      if (previous === undefined) {
        out.push({ op: "add", ...at, value: plainCopy(entry), ...(index > 0 && { after: now[index - 1]! }) });
      } else if (isKeyed(definitions, entry)) walk(previous as FormData, entry, { node: id, steps: [] });
      else if (!sameJson(previous, entry)) out.push({ op: "set", ...item(at, id), value: plainCopy(entry) });
    });
    return true;
  };
  const walk = (was: FormData, is: FormData, address: DraftAddress) => {
    const literals = literalKeys(modelOf(definitions, is));
    for (const key of new Set([...Object.keys(was), ...Object.keys(is)])) {
      if (address.steps.length === 0 && (key === "id" || key === "meta")) continue;
      const at: DraftAddress = { ...address, steps: [...address.steps, key] };
      const [old, now] = [was[key], is[key]];
      if (sameJson(old, now)) continue;
      if (now === undefined) {
        out.push({ op: "remove", ...at });
        continue;
      }
      if (!literals.has(key)) {
        if (isKeyed(definitions, now) && idOf(old) === idOf(now)) {
          walk(old as FormData, now, { node: idOf(now)!, steps: [] });
          continue;
        }
        if (Array.isArray(old) && Array.isArray(now) && list(old, now, at)) continue;
      }
      out.push({ op: "set", ...at, value: plainCopy(now) });
    }
  };
  walk(before, after, { steps: [] });
  return out;
}

const isStep = (step: unknown): step is KeyStep =>
  typeof step === "string" || (isObject(step) && typeof step.id === "string" && Object.keys(step).length === 1);

/** Whether `value` has the shape of a place in a draft (`node` and `steps`): what a server is sent is anything at all */
export function isDraftAddress(value: unknown): value is DraftAddress {
  if (!isObject(value)) return false;
  const { node, steps } = value;
  if (node !== undefined && typeof node !== "string") return false;
  return Array.isArray(steps) && steps.length > 0 && steps.every(isStep) && typeof steps[0] === "string";
}

/** The place `path` of `draft` is, by keys: where a change there would be said to be (`changeFor`) */
export function addressOf(definitions: ModelDefinitions, draft: FormData, path: Path): DraftAddress {
  const { node, steps } = changeFor(definitions, draft, { op: "remove", path });
  return node === undefined ? { steps } : { node, steps };
}

// (what is at a place, if it is there)
function valueAt(definitions: ModelDefinitions, draft: FormData, address: DraftAddress): unknown {
  let at: unknown = findNode(definitions, draft, address.node);
  for (const step of address.steps) {
    if (typeof step === "string") at = isObject(at) ? at[step] : undefined;
    else at = Array.isArray(at) ? at.find((item) => idOf(item) === step.id) : undefined;
    if (at === undefined || at === null) return undefined;
  }
  return at;
}

/**
 * Whether the place `inner` is `outer` or inside it, in `draft`: in the same node at or under its steps, or in a
 * part of the draft that is at or under `outer`
 */
export function addressInside(definitions: ModelDefinitions, draft: FormData, outer: DraftAddress, inner: DraftAddress): boolean {
  const head = idOf(draft);
  const nodeOf = (address: DraftAddress) => address.node ?? head;
  if (nodeOf(outer) === nodeOf(inner)) {
    return (
      outer.steps.length <= inner.steps.length &&
      outer.steps.every((step, index) => JSON.stringify(step) === JSON.stringify(inner.steps[index]))
    );
  }
  if (inner.node === undefined || inner.node === head) return false;
  const value = valueAt(definitions, draft, outer);
  return value !== undefined && partIds(definitions, value).has(inner.node);
}

/** Whether `value` has the shape of a change: what a server is sent is anything at all */
export function isDraftChange(value: unknown): value is DraftChange {
  if (!isObject(value)) return false;
  const { op, node, steps, after } = value;
  if (op !== "set" && op !== "remove" && op !== "add") return false;
  if (node !== undefined && typeof node !== "string") return false;
  if (!Array.isArray(steps) || steps.length === 0 || !steps.every(isStep)) return false;
  // (a node is an object, and its first step a key of it; what is added to is the list at a key)
  if (typeof steps[0] !== "string") return false;
  if (op === "add" && (typeof steps.at(-1) !== "string" || (after !== undefined && typeof after !== "string"))) return false;
  if (op !== "add" && after !== undefined) return false;
  return op === "remove" ? !("value" in value) : true;
}

// (keys every node may have that are no field of its model, and that a person writes)
const GENERAL_KEYS = new Set(["type", "label", "labelAuto", "edgeProperties"]);

/**
 * Why `change` may not be made to `draft`, if it may not: by its shape, by whether its node is there, and by the
 * models: the field it is in (the first step) is one a person writes, and one the node has (a field of its class, or
 * a key the node has already, which a read gave). What a node of an unknown class holds is not checked. A `remove`
 * whose node is gone is not refused: there is nothing left to do
 */
export function checkChange(definitions: ModelDefinitions, draft: FormData, change: unknown): DraftRefusal | undefined {
  if (!isDraftChange(change)) return "malformed";
  const node = findNode(definitions, draft, change.node);
  if (!node) return change.op === "remove" ? undefined : "gone";
  const key = change.steps[0] as string;
  if (key === "id" || key === "meta") return "read_only";
  const model = modelOf(definitions, node);
  if (!model) return undefined;
  if (model.incoming.some((incoming) => incoming.key === key)) return "read_only";
  const field = model.fields.find((each) => each.key === key);
  if (field) return field.readOnly || field.computed ? "read_only" : undefined;
  if (GENERAL_KEYS.has(key) || key in node || urlsField(model)?.key === key) return undefined;
  return "no_such_field";
}

/**
 * Makes `change` in `draft`, in place (a plain tree, or the draft of a store's setter), if `checkChange` allows it and
 * what it names is there; says why not otherwise, and then nothing is changed. A `set` makes the objects on its way
 * that are not there (the properties of a relation, an embedded value). A `remove` of what is not there does nothing
 */
export function applyChange(definitions: ModelDefinitions, draft: FormData, change: DraftChange): DraftRefusal | undefined {
  const refused = checkChange(definitions, draft, change);
  if (refused) return refused;
  const missing = change.op === "remove" ? undefined : "gone";
  let at: unknown = findNode(definitions, draft, change.node);
  if (at === undefined) return missing;
  const { steps } = change;
  for (let index = 0; index < steps.length - 1; index += 1) {
    const step = steps[index]!;
    let next: unknown;
    if (typeof step === "string") {
      if (!isObject(at)) return missing;
      next = at[step];
      if (next === null || next === undefined) {
        // (only an object is made on the way: an item of a list that is not there is gone)
        if (change.op === "remove" || typeof steps[index + 1] !== "string") return missing;
        next = at[step] = {};
      }
    } else {
      if (!Array.isArray(at)) return missing;
      next = at.find((item) => idOf(item) === step.id);
      if (next === undefined) return missing;
    }
    at = next;
  }
  const last = steps.at(-1)!;
  if (change.op === "add") {
    if (!isObject(at)) return "gone";
    const key = last as string;
    if (at[key] === null || at[key] === undefined) at[key] = [];
    const list = at[key];
    if (!Array.isArray(list)) return "not_a_list";
    const after = change.after === undefined ? -1 : list.findIndex((item) => idOf(item) === change.after);
    list.splice(after < 0 ? list.length : after + 1, 0, plainCopy(change.value));
    return undefined;
  }
  if (typeof last === "string") {
    if (!isObject(at)) return missing;
    if (change.op === "set") at[last] = plainCopy(change.value);
    else delete at[last];
    return undefined;
  }
  if (!Array.isArray(at)) return missing;
  const index = at.findIndex((item) => idOf(item) === last.id);
  if (index < 0) return missing;
  if (change.op === "set") at[index] = plainCopy(change.value);
  else at.splice(index, 1);
  return undefined;
}

/** What `applyChanges` gives: the draft with the changes, or why one of them (the one at `at`) was refused */
export type AppliedChanges = { draft: FormData } | { refused: DraftRefusal; at: number };

/**
 * `draft` with `changes` made in their order, all or none (the writes of one act of a form go together: a binding, a
 * share): a new tree, and `draft` is left as it was. Refused too if two parts of the draft would then have one id
 * (something pasted that is there already)
 */
export function applyChanges(definitions: ModelDefinitions, draft: FormData, changes: readonly unknown[]): AppliedChanges {
  const next = plainCopy(draft);
  for (const [at, change] of changes.entries()) {
    const refused = applyChange(definitions, next, change as DraftChange);
    if (refused) return { refused, at };
  }
  const keys = draftKeys(definitions, next);
  if (new Set(keys).size !== keys.length) return { refused: "duplicate_key", at: changes.length - 1 };
  return { draft: next };
}
