/**
 * The shape of a module's manifest (`ModuleManifest`, `types/modules.ts`) as a value, and the check of a manifest
 * against it, which `pangloss interface check` runs on every module (`interface-app/scripts/read-manifests.mjs`).
 *
 * `MODULE_SHAPE` is held to the type by `ShapeOf<ModuleManifest>`: a key of the type with no shape here, a shape with
 * no key there, a key whose optional/required differs, or a kind that does not fit the key's type (a list for a
 * function) does not type-check. What the kinds cannot tell apart at run time (a component, a loader and any other
 * function are all functions) they still name, for the words of the check.
 */
import type { ModuleManifest } from "../types";

/** What a value of a manifest is */
export type Shape =
  | { kind: "string" | "boolean" | "function" | "component" | "loader"; optional?: true }
  | { kind: "list" | "record"; of: Shape; optional?: true }
  | { kind: "object"; keys: { readonly [key: string]: Shape }; optional?: true }
  | { kind: "either"; of: readonly Shape[]; optional?: true };

type IsUnion<T, U = T> = T extends unknown ? ([U] extends [T] ? false : true) : never;
type MemberShape<V> = V extends unknown ? ShapeFor<V> : never;

/** The shapes a value of type `V` may be given */
type ShapeFor<V> = [V] extends [string]
  ? { kind: "string" }
  : [V] extends [boolean]
    ? { kind: "boolean" }
    : [V] extends [(...args: never[]) => unknown]
      ? { kind: "function" | "component" | "loader" }
      : [V] extends [readonly (infer U)[]]
        ? { kind: "list"; of: ShapeFor<U> }
        : true extends IsUnion<V>
          ? { kind: "either"; of: readonly MemberShape<V>[] }
          : string extends keyof V
            ? { kind: "record"; of: ShapeFor<V[string & keyof V]> }
            : { kind: "object"; keys: ShapeOf<V> };

/** The shape of each key of an object type: every key, `optional: true` exactly where the key is optional */
export type ShapeOf<T> = {
  readonly [K in keyof T]-?: ShapeFor<NonNullable<T[K]>> &
    ({} extends Pick<T, K> ? { optional: true } : { optional?: never });
};

const loader = { kind: "loader" } as const;
const component = { kind: "component" } as const;
const strings = { kind: "list", of: { kind: "string" } } as const;

/** Every part of a manifest, and the shape of what each holds (`ModuleManifest`) */
export const MODULE_SHAPE = {
  name: { kind: "string" },
  requires: { kind: "list", of: { kind: "string" }, optional: true },
  components: { kind: "record", of: loader },
  routes: {
    kind: "list",
    optional: true,
    of: {
      kind: "object",
      keys: {
        path: { kind: "string" },
        component: { kind: "string" },
        preload: { kind: "function", optional: true },
      },
    },
  },
  collapseRules: { kind: "record", of: { kind: "function" }, optional: true },
  labelFormatters: { kind: "record", of: { kind: "function" }, optional: true },
  consoleActions: {
    kind: "record",
    optional: true,
    of: {
      kind: "either",
      of: [
        loader,
        {
          kind: "object",
          keys: {
            loggedIn: { kind: "boolean", optional: true },
            load: loader,
            applies: { kind: "function", optional: true },
          },
        },
      ],
    },
  },
  jsonLinkIn: { kind: "string", optional: true },
  newItemActions: { kind: "record", of: loader, optional: true },
  newItemFields: { kind: "record", of: loader, optional: true },
  editItemFields: { kind: "record", of: loader, optional: true },
  itemSections: { kind: "record", of: loader, optional: true },
  itemNotices: { kind: "record", of: loader, optional: true },
  resultMarks: { kind: "record", of: component, optional: true },
  partActions: { kind: "record", of: component, optional: true },
  incomingViews: {
    kind: "record",
    optional: true,
    of: { kind: "object", keys: { takes: { kind: "function" }, component: loader } },
  },
  userHref: { kind: "function", optional: true },
  notOffered: { kind: "function", optional: true },
  listLabels: {
    kind: "record",
    optional: true,
    of: { kind: "object", keys: { lists: strings, applies: { kind: "function" }, component: loader } },
  },
  listFilters: {
    kind: "record",
    optional: true,
    of: {
      kind: "object",
      keys: { params: strings, loggedIn: { kind: "boolean", optional: true }, component: loader },
    },
  },
  slots: { kind: "record", optional: true, of: { kind: "record", of: loader } },
} as const satisfies ShapeOf<ModuleManifest>;

/** One thing wrong with a manifest: where (`["listFilters", "Status", "params"]`), and what */
export interface ManifestProblem {
  path: string[];
  problem: string;
}

function describe(shape: Shape): string {
  switch (shape.kind) {
    case "string":
      return "a string";
    case "boolean":
      return "true or false";
    case "function":
      return "a function";
    case "component":
      return "a component";
    case "loader":
      return 'a loader (() => import("./…"))';
    case "list":
      return `a list of ${plural(shape.of)}`;
    case "record":
      return `an object of named ${plural(shape.of)}`;
    case "object":
      return `an object with ${Object.keys(shape.keys).join(", ")}`;
    case "either":
      return shape.of.map(describe).join(", or ");
  }
}

function plural(shape: Shape): string {
  switch (shape.kind) {
    case "string":
    case "function":
    case "component":
    case "loader":
      return `${shape.kind}s`;
    case "boolean":
      return "booleans";
    case "list":
      return "lists";
    default:
      return "objects";
  }
}

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function what(value: unknown): string {
  if (value === null || value === undefined) return String(value);
  if (Array.isArray(value)) return "a list";
  if (typeof value === "function") return "a function";
  if (typeof value === "object") return "an object";
  return `${typeof value === "string" ? "a string" : `a ${typeof value}`} (${JSON.stringify(value)})`;
}

/** Whether the value is of the kind at all (what `either` chooses its member by) */
function fits(shape: Shape, value: unknown): boolean {
  switch (shape.kind) {
    case "string":
      return typeof value === "string";
    case "boolean":
      return typeof value === "boolean";
    case "function":
    case "component":
    case "loader":
      return typeof value === "function";
    case "list":
      return Array.isArray(value);
    case "record":
    case "object":
      return isObject(value);
    case "either":
      return shape.of.some((member) => fits(member, value));
  }
}

function checkValue(shape: Shape, value: unknown, path: string[], found: ManifestProblem[]): void {
  if (shape.kind === "either") {
    const members = shape.of.filter((member) => fits(member, value));
    if (members.length === 0) {
      found.push({ path, problem: `is ${what(value)}, where it should be ${describe(shape)}` });
      return;
    }
    // (the first member it fits without a problem; otherwise what is wrong by the first it fits at all)
    const tried = members.map((member) => {
      const problems: ManifestProblem[] = [];
      checkValue(member, value, path, problems);
      return problems;
    });
    found.push(...(tried.find((problems) => problems.length === 0) ?? tried[0]!));
    return;
  }
  if (!fits(shape, value)) {
    found.push({ path, problem: `is ${what(value)}, where it should be ${describe(shape)}` });
    return;
  }
  if (shape.kind === "list") {
    (value as unknown[]).forEach((item, index) => checkValue(shape.of, item, [...path, String(index)], found));
  } else if (shape.kind === "record") {
    for (const [key, item] of Object.entries(value as Record<string, unknown>)) {
      checkValue(shape.of, item, [...path, key], found);
    }
  } else if (shape.kind === "object") {
    checkKeys(shape.keys, value as Record<string, unknown>, path, found);
  }
}

function checkKeys(
  keys: { readonly [key: string]: Shape },
  value: Record<string, unknown>,
  path: string[],
  found: ManifestProblem[],
): void {
  for (const [key, shape] of Object.entries(keys)) {
    if (value[key] === undefined) {
      if (!shape.optional) found.push({ path: [...path, key], problem: `is missing: it should be ${describe(shape)}` });
    } else {
      checkValue(shape, value[key], [...path, key], found);
    }
  }
  for (const key of Object.keys(value)) {
    if (!Object.hasOwn(keys, key)) {
      found.push({
        path: [...path, key],
        problem: `is not known here (${path.length ? "it takes" : "a manifest has"}: ${Object.keys(keys).join(", ")})`,
      });
    }
  }
}

/**
 * What is wrong with the shape of a module's manifest, as it is at run time: a part or a key that is not known, one
 * that is required and missing, a value of the wrong kind. Nothing, for a manifest that fits `MODULE_SHAPE`
 */
export function checkManifest(
  manifest: unknown,
  shape: { readonly [key: string]: Shape } = MODULE_SHAPE,
): ManifestProblem[] {
  if (!isObject(manifest)) {
    return [{ path: [], problem: `the default export is ${what(manifest)}, where it should be defineModule({...})` }];
  }
  const found: ManifestProblem[] = [];
  checkKeys(shape, manifest, [], found);
  return found;
}
