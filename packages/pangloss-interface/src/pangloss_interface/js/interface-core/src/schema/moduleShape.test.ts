import { expect, test } from "vitest";
import type { ModuleManifest } from "../types";
import { checkManifest, MODULE_SHAPE, type ShapeOf } from "./moduleShape";

const loader = () => Promise.resolve({ default: () => null });
const Mark = () => null;

const said = (manifest: unknown) =>
  checkManifest(manifest).map(({ path, problem }) => `${path.join(".")}: ${problem}`);

test("a manifest that uses every part as its type says has no problem", () => {
  expect(
    checkManifest({
      name: "app",
      requires: ["other"],
      components: { Page: loader },
      routes: [{ path: "/app", component: "Page", preload: () => undefined }],
      collapseRules: { short: () => true },
      labelFormatters: { seal: () => "a seal" },
      consoleActions: { Plain: loader, Mine: { loggedIn: true, load: loader } },
      jsonLinkIn: "Plain",
      newItemActions: { Fill: loader },
      newItemFields: { Row: loader },
      editItemFields: { Row: loader },
      itemSections: { Section: loader },
      itemNotices: { Notice: loader },
      resultMarks: { Flag: Mark },
      partActions: { Tick: Mark },
      incomingViews: { Timeline: { takes: () => true, component: loader } },
      userHref: (name: string) => `/users/${name}`,
      notOffered: () => undefined,
      listLabels: { Relation: { lists: ["similar"], applies: () => true, component: loader } },
      listFilters: { Status: { params: ["status"], loggedIn: true, component: loader } },
      slots: { admin: { Jobs: loader } },
    }),
  ).toEqual([]);
});

test("only name and components are required", () => {
  expect(checkManifest({ name: "app", components: {} })).toEqual([]);
  expect(said({})).toEqual([
    "name: is missing: it should be a string",
    'components: is missing: it should be an object of named loaders',
  ]);
});

test("a part a manifest does not have is named, with the parts it has", () => {
  const [problem, ...rest] = checkManifest({ name: "app", components: {}, itemSection: { S: loader } });
  expect(rest).toEqual([]);
  expect(problem!.path).toEqual(["itemSection"]);
  expect(problem!.problem).toMatch(/^is not known here \(a manifest has: name, requires, components, .*itemSections/);
});

test("a key an entry does not take, and a key it needs and lacks, are said where they are", () => {
  expect(
    said({
      name: "app",
      components: {},
      listFilters: { Status: { param: ["status"], component: loader } },
    }),
  ).toEqual([
    "listFilters.Status.params: is missing: it should be a list of strings",
    "listFilters.Status.param: is not known here (it takes: params, loggedIn, component)",
  ]);
});

test("a value of the wrong kind says what it is and what it should be", () => {
  expect(
    said({
      name: "app",
      components: { Page: "./Page" },
      routes: [{ path: "/a", component: 3 }],
      listLabels: { L: { lists: "similar", applies: () => true, component: loader } },
      requires: "other",
    }),
  ).toEqual([
    "requires: is a string (\"other\"), where it should be a list of strings",
    'components.Page: is a string ("./Page"), where it should be a loader (() => import("./…"))',
    "routes.0.component: is a number (3), where it should be a string",
    'listLabels.L.lists: is a string ("similar"), where it should be a list of strings',
  ]);
});

test("a console action is a loader, or an object with load (and loggedIn, applies), checked as such", () => {
  expect(said({ name: "app", components: {}, consoleActions: { A: { loggedIn: true, lod: loader } } })).toEqual([
    "consoleActions.A.load: is missing: it should be a loader (() => import(\"./…\"))",
    "consoleActions.A.lod: is not known here (it takes: loggedIn, load, applies)",
  ]);
  expect(said({ name: "app", components: {}, consoleActions: { A: "x" } })).toEqual([
    'consoleActions.A: is a string ("x"), where it should be a loader (() => import("./…")), or an object with loggedIn, load, applies',
  ]);
  expect(said({ name: "app", components: {}, consoleActions: { A: { load: loader, applies: () => true } } })).toEqual([]);
  expect(said({ name: "app", components: {}, consoleActions: { A: { load: loader, applies: true } } })).toHaveLength(1);
});

test("the parts offered to a named place are by name", () => {
  // (a component is a function as a loader is: the two cannot be told apart without calling them)
  expect(said({ name: "app", components: {}, slots: { admin: { Jobs: Mark, Other: loader }, x: [] } })).toEqual([
    "slots.x: is a list, where it should be an object of named loaders",
  ]);
});

test("what is not an object is not a manifest", () => {
  expect(said(undefined)).toEqual([": the default export is undefined, where it should be defineModule({...})"]);
});

// The shape is held to `ModuleManifest` by the type checker: these lines are checked by `npm run typecheck`
type Missing = Omit<typeof MODULE_SHAPE, "slots">;
// @ts-expect-error a part of the type with no shape
const missing: ShapeOf<ModuleManifest> = {} as Missing;
void missing;
// @ts-expect-error a shape with no part in the type
const extra = { ...MODULE_SHAPE, itemSection: { kind: "record", of: { kind: "loader" }, optional: true } } as const satisfies ShapeOf<ModuleManifest>;
void extra;
// @ts-expect-error a required part said to be optional
const optional = { ...MODULE_SHAPE, name: { kind: "string", optional: true } } as const satisfies ShapeOf<ModuleManifest>;
void optional;
// @ts-expect-error a kind that does not fit the type (a list where the type has a function)
const kind = { ...MODULE_SHAPE, userHref: { kind: "list", of: { kind: "string" }, optional: true } } as const satisfies ShapeOf<ModuleManifest>;
void kind;
