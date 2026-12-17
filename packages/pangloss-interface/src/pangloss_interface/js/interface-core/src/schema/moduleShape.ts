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
  places: { ...strings, optional: true },
} as const satisfies ShapeOf<ModuleManifest>;

/** One thing wrong with a manifest: where (`["listFilters", "Status", "params"]`), and what; a `warning` does not
 *  fail the check */
export interface ManifestProblem {
  path: string[];
  problem: string;
  warning?: true;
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

/**
 * The places of `slots` that core itself draws (`useModules().slot(...)` in core: the navigation bar's `nav`). The
 * other places are a module's own, each declared by the module that draws it (the manifest's `places`: `admin` of
 * pangloss_admin, `reconcileCandidates` and `reviewTasks` of pangloss_review, `networkEdge` of pangloss_network)
 */
export const CORE_PLACES: readonly string[] = ["nav"];

/** The places the modules given declare (`places`), each with the names of the modules that declare it */
export function placesOf(manifests: readonly unknown[]): ReadonlyMap<string, string[]> {
  const found = new Map<string, string[]>();
  for (const manifest of manifests) {
    if (!isObject(manifest) || !Array.isArray(manifest.places)) continue;
    const name = typeof manifest.name === "string" ? manifest.name : "?";
    for (const place of manifest.places) {
      if (typeof place !== "string") continue;
      const by = found.get(place) ?? [];
      if (!by.includes(name)) by.push(name);
      found.set(place, by);
    }
  }
  return found;
}

// (what Vite, Node and the bundlers say of an import whose file is not there)
const MISSING_FILE = /Failed to load url|Does the file exist|Cannot find module|ERR_MODULE_NOT_FOUND|Failed to resolve import/;
// (the codes Vite's loader and Node give an import that does not resolve, or whose package does not export it)
const NOT_RESOLVED = new Set([
  "ERR_MODULE_NOT_FOUND",
  "ERR_LOAD_URL",
  "ERR_UNSUPPORTED_DIR_IMPORT",
  "ERR_PACKAGE_PATH_NOT_EXPORTED",
  "ERR_INVALID_PACKAGE_TARGET",
]);
// (what app code throws when it runs outside the application: a `live()` feed or a server function made or called at
// the top of a file, which needs the application's server functions and their request)
const OUTSIDE_THE_APP =
  /expects a server function reference|Cannot call server function outside of a request|No request event provider/;

/**
 * Why a part's loader failed: `"not imported"`, the module's fault (a file or package that is not there, a file that
 * does not compile: Vite's loader says which plugin failed on it, `plugin`, or gives a code of `NOT_RESOLVED`, or
 * a `SyntaxError`); `"outside the app"`, app code that runs only in the application (`OUTSIDE_THE_APP`); or `"threw"`,
 * anything else the part threw as it ran.
 */
export function whyNotLoaded(error: unknown): "not imported" | "outside the app" | "threw" {
  const message = error instanceof Error ? error.message : String(error);
  const said = isObject(error) ? error : {};
  if (
    typeof said.plugin === "string" ||
    (typeof said.code === "string" && NOT_RESOLVED.has(said.code)) ||
    (error instanceof Error && error.name === "SyntaxError") ||
    MISSING_FILE.test(message)
  ) {
    return "not imported";
  }
  return OUTSIDE_THE_APP.test(message) ? "outside the app" : "threw";
}

// (how many letters two names are apart: put in, taken out, changed, or two side by side swapped)
function distance(a: string, b: string): number {
  const d = Array.from({ length: a.length + 1 }, (_, i) => Array.from({ length: b.length + 1 }, (_, j) => (i === 0 ? j : j === 0 ? i : 0)));
  for (let i = 1; i <= a.length; i++) {
    for (let j = 1; j <= b.length; j++) {
      const cost = a[i - 1] === b[j - 1] ? 0 : 1;
      d[i]![j] = Math.min(d[i - 1]![j]! + 1, d[i]![j - 1]! + 1, d[i - 1]![j - 1]! + cost);
      if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) d[i]![j] = Math.min(d[i]![j]!, d[i - 2]![j - 2]! + 1);
    }
  }
  return d[a.length]![b.length]!;
}

// (whether a name is nearly another: another case, a letter off, or two off in a longer name)
const nearly = (known: string, name: string) =>
  known.toLowerCase() === name.toLowerCase() ||
  distance(known, name) <= (Math.min(known.length, name.length) >= 6 ? 2 : 1);

/**
 * What is wrong with the places a manifest declares and the parts it gives to named places (`slots`), beyond their
 * shape (`checkManifest`), among the places of the installed modules (`places`, by `placesOf` of every manifest; by
 * default this one's own):
 *
 * - a place it declares that is core's, or that another module declares too (said with both names);
 * - a part given to a place neither core nor any installed module draws. One nearly a known place's name (another
 *   case, a letter off: `Nav`, `admn`) is a mistake for it, and fails. Another is a warning only (`warning: true`): it
 *   may be the place of a module that is simply not installed (pangloss_derived fills `networkEdge` of
 *   pangloss_network, which a project may leave out), which cannot be told from here; its parts are never drawn then;
 * - a part whose loader does not give a component: it is called (the check of `pangloss interface check` calls it in
 *   Vite's server), and the default export of its module must be a function;
 * - a part that cannot be imported (`notImported`): its file, or a file or package it imports, is not there, or does
 *   not compile (a syntax error).
 *
 * A part that is imported and then throws as it runs is told apart (`whyNotLoaded`): outside the application, one that
 * makes a `live()` feed or calls a server function at the top of its file throws, and works in the application, so
 * that is passed over (`OUTSIDE_THE_APP`); anything else it throws is a warning (`warning: true`), as it may be either.
 *
 * What cannot be checked so: what the component draws (that a part of `nav` is a `NavPartLink` under a
 * `NavPartSection`, so that the bar's filter and keys reach it), and whom it shows to. A name a part imports that
 * the file it imports from does not export is not seen by loading (Vite's loader gives it as `undefined`): the type
 * check finds it, and `read-manifests.mjs` looks for it in what Vite's loader has loaded. Nor which module reads a
 * place: `useModules().slot(name)` does not know its caller, so the development build warns only of a place that no
 * module declares at all; `read-manifests.mjs` finds, in the loaded files of a module, a place read by a name written
 * out (`.slot("admin")`) that the module does not declare (`placesRead`).
 */
export async function checkSlots(manifest: unknown, places?: ReadonlyMap<string, readonly string[]>): Promise<ManifestProblem[]> {
  if (!isObject(manifest)) return [];
  const declared = places ?? placesOf([manifest]);
  const self = typeof manifest.name === "string" ? manifest.name : "?";
  const found: ManifestProblem[] = [];
  if (Array.isArray(manifest.places)) {
    for (const place of manifest.places) {
      if (typeof place !== "string") continue;
      if (CORE_PLACES.includes(place)) {
        found.push({ path: ["places"], problem: `"${place}" is a place core draws: a module does not declare it` });
        continue;
      }
      const others = (declared.get(place) ?? []).filter((name) => name !== self);
      if (others.length > 0) {
        found.push({
          path: ["places"],
          problem: `"${place}" is declared by ${[self, ...others].join(" and ")}: a place is drawn by one module only`,
        });
      }
    }
  }
  if (!isObject(manifest.slots)) return found;
  const known = [...CORE_PLACES, ...declared.keys()];
  const said = `places drawn: ${known.join(", ")}`;
  for (const [place, parts] of Object.entries(manifest.slots)) {
    if (!known.includes(place)) {
      const meant = known.find((each) => nearly(each, place));
      found.push(
        meant
          ? { path: ["slots", place], problem: `is a place no module draws: did you mean "${meant}"? (${said})` }
          : {
              path: ["slots", place],
              problem: `is a place no installed module draws: its parts are drawn only where the module that declares it is installed (${said})`,
              warning: true,
            },
      );
    }
    if (!isObject(parts)) continue;
    for (const [name, load] of Object.entries(parts)) {
      // (one that is not a loader is said by the shape)
      if (typeof load !== "function") continue;
      found.push(...(await checkLoader(["slots", place, name], load as () => unknown)));
    }
  }
  return found;
}

/**
 * What is wrong with one part as it is loaded (`checkSlots`, `checkParts`): what it loads must have a component as its
 * default export; one that cannot be imported is a problem, one that throws as it runs is told apart (`whyNotLoaded`)
 */
async function checkLoader(path: string[], load: () => unknown): Promise<ManifestProblem[]> {
  try {
    const loaded: unknown = await load();
    const given = isObject(loaded) || typeof loaded === "function" ? (loaded as { default?: unknown }).default : undefined;
    if (typeof given !== "function") {
      return [
        {
          path,
          problem: `gives no component: the default export of what it loads is ${what(given)}, where it should be a component`,
        },
      ];
    }
  } catch (error) {
    const why = whyNotLoaded(error);
    let message = error instanceof Error ? error.message : String(error);
    // (a file that does not compile: Vite's message may not say which file)
    const file = isObject(error) && typeof error.id === "string" ? error.id : undefined;
    if (file && !message.includes(file)) message = `${message} (in ${file})`;
    if (why === "not imported") return [{ path, problem: `could not be loaded: ${message}` }];
    if (why === "threw") {
      return [
        { path, problem: `threw as it was loaded, outside the application (it may work in it, or be wrong): ${message}`, warning: true },
      ];
    }
  }
  return [];
}

function collectLoaders(shape: Shape, value: unknown, path: string[], found: [string[], () => unknown][]): void {
  if (value === undefined || value === null) return;
  if (shape.kind === "loader") {
    if (typeof value === "function") found.push([path, value as () => unknown]);
  } else if (shape.kind === "either") {
    const member = shape.of.find((each) => fits(each, value));
    if (member) collectLoaders(member, value, path, found);
  } else if (shape.kind === "list" && Array.isArray(value)) {
    value.forEach((item, index) => collectLoaders(shape.of, item, [...path, String(index)], found));
  } else if (shape.kind === "record" && isObject(value)) {
    for (const [key, item] of Object.entries(value)) collectLoaders(shape.of, item, [...path, key], found);
  } else if (shape.kind === "object" && isObject(value)) {
    for (const [key, each] of Object.entries(shape.keys)) collectLoaders(each, value[key], [...path, key], found);
  }
}

/**
 * Every loader of a manifest with where it is (`["components", "Card"]`, `["consoleActions", "Review", "load"]`), where
 * `MODULE_SHAPE` says a loader goes; what is not a loader there is said by the shape (`checkManifest`)
 */
export function loadersOf(manifest: unknown): [string[], () => unknown][] {
  const found: [string[], () => unknown][] = [];
  if (!isObject(manifest)) return found;
  for (const [key, shape] of Object.entries(MODULE_SHAPE as { readonly [key: string]: Shape })) {
    collectLoaders(shape, manifest[key], [key], found);
  }
  return found;
}

/**
 * Every part of a manifest that is not given to a named place (those `checkSlots` loads), loaded as the application
 * would load it, and checked as `checkSlots` checks a part: a file, or a file or package it imports, that is not
 * there or does not compile is a problem; a default export that is not a component too. So what the type check
 * cannot see (an import of a stylesheet or other asset that is not there) is found in every part, not only in a
 * place's. Loading them all adds about 0.6 s to the check of the repository's modules (2026-12-17)
 */
export async function checkParts(manifest: unknown): Promise<ManifestProblem[]> {
  const found: ManifestProblem[] = [];
  for (const [path, load] of loadersOf(manifest)) {
    if (path[0] === "slots") continue;
    found.push(...(await checkLoader(path, load)));
  }
  return found;
}
