import type { ModelDefinitions } from "@pangloss/interface-core";
import { stands } from "./api";
import type { MergeRecord } from "./api";

// What the undo of a merge works out apart from drawing it (tested without a DOM): moving what was written to the
// survivor since the merge to the entity that was absorbed ("move to B", implementation_docs/entity-identity.md,
// "Undoing a merge", 3), and which entry of an item's history a merge that stands is of

type Data = Record<string, unknown>;

const isObject = (value: unknown): value is Data => typeof value === "object" && value !== null && !Array.isArray(value);

/** An entity, as a reference names it */
export interface Named {
  type: string;
  id: string;
  label?: string | null;
}

/**
 * `value` (an item as its edit view has it) with every reference to the entity `from` made a reference to `to`: its
 * type, id and label are `to`'s, anything else on it (the properties of its edge) is kept. Only a reference is
 * changed: an object of an entity class with `from`'s id, below the item itself (an item is not a reference to
 * itself), never under `meta`. A new object; `value` is not changed. `moved` is how many were changed
 */
export function moveReferences(
  definitions: ModelDefinitions,
  value: Data,
  from: string,
  to: Named,
): { value: Data; moved: number } {
  let moved = 0;
  const walk = (inner: unknown): unknown => {
    if (Array.isArray(inner)) return inner.map(walk);
    if (!isObject(inner)) return inner;
    if (inner.id === from && definitions.models[String(inner.type ?? "")]?.kind === "Entity") {
      moved += 1;
      const { mergedInto: _mergedInto, ...rest } = inner;
      return { ...rest, type: to.type, id: to.id, label: to.label ?? rest.label ?? null };
    }
    return Object.fromEntries(Object.entries(inner).map(([key, nested]) => [key, key === "meta" ? nested : walk(nested)]));
  };
  const changed = Object.fromEntries(
    Object.entries(value).map(([key, nested]) => [key, key === "meta" ? nested : walk(nested)]),
  );
  return { value: changed, moved };
}

/** The part of an entry of history that matters here: as `pangloss_history` lists them */
export interface HistoryEntry {
  seq?: number;
  version: number;
  op: string;
}

/**
 * The merge that stands that an entry of the history of the entity `id` is of, if any: for the survivor, the update
 * the merge wrote (its version after the merge, `survivorVersion`); for the entity absorbed, its record of the merge
 * (`op` "merge", at the version it had, `absorbedVersion`), the last such record, as one merged, brought back and
 * merged again has one for each time. `entries` are every entry of the item, oldest first
 */
export function mergeOfEntry(
  merges: readonly MergeRecord[],
  id: string,
  entry: HistoryEntry,
  entries: readonly HistoryEntry[],
): MergeRecord | undefined {
  const standing = merges.filter(stands);
  if (entry.op === "merge") {
    const last = entries.findLast((each) => each.op === "merge");
    if (last !== entry && (last?.seq === undefined || last.seq !== entry.seq)) return undefined;
    return standing.find((merge) => merge.absorbed === id && merge.absorbedVersion === entry.version);
  }
  if (entry.op !== "update") return undefined;
  return standing.find((merge) => merge.survivor === id && merge.survivorVersion === entry.version);
}
