import { describe, expect, test } from "vitest";
import type { ModuleManifest } from "../types";
import { checkManifest, checkParts, checkSlots, loadersOf, MODULE_SHAPE, placesOf, type ShapeOf } from "./moduleShape";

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
      places: ["admin"],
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

test("a part given to a place is checked: what it loads must be a component, and a place nearly core's is a mistake", async () => {
  const told = async (manifest: unknown) =>
    (await checkSlots(manifest)).map(
      ({ path, problem, warning }) => `${warning ? "warning " : ""}${path.join(".")}: ${problem}`,
    );
  // (core's place, and the module's own: fine)
  expect(
    await told({ name: "app", components: {}, places: ["admin"], slots: { nav: { Link: loader }, admin: { Jobs: loader } } }),
  ).toEqual([]);
  // (nearly core's)
  for (const place of ["Nav", "navs", "nva", "NAV"]) {
    expect(await told({ name: "app", components: {}, slots: { [place]: { Link: loader } } })).toEqual([
      `slots.${place}: is a place no module draws: did you mean "nav"? (places drawn: nav)`,
    ]);
  }
  // (a loader of something that is not a component, or that fails)
  expect(
    await told({
      name: "app",
      components: {},
      slots: {
        nav: {
          Named: () => Promise.resolve({ Link: () => null }),
          Text: () => Promise.resolve({ default: "a link" }),
          Gone: () => Promise.reject(new Error("Failed to load url /app/src/Gone (resolved id: /app/src/Gone). Does the file exist?")),
          // (a file that does not compile: Vite's loader says which plugin failed on it)
          Broken: () =>
            Promise.reject(Object.assign(new Error("Unexpected token"), { plugin: "solid", id: "/app/src/Broken.tsx" })),
          // (a package that is not there)
          Missing: () =>
            Promise.reject(Object.assign(new Error("Cannot find package 'nowhere'"), { code: "ERR_MODULE_NOT_FOUND" })),
          // (one that throws as it runs, outside the application: not the module's fault, passed over)
          Live: () => Promise.reject(new Error("live expects a server function reference")),
          // (one that throws something else as it runs: it may be either, a warning)
          Throws: () => Promise.reject(new Error("the top of this file throws")),
          // (not a loader at all: said by the shape, not here)
          Plain: "x",
        },
      },
    }),
  ).toEqual([
    "slots.nav.Named: gives no component: the default export of what it loads is undefined, where it should be a component",
    'slots.nav.Text: gives no component: the default export of what it loads is a string ("a link"), where it should be a component',
    "slots.nav.Gone: could not be loaded: Failed to load url /app/src/Gone (resolved id: /app/src/Gone). Does the file exist?",
    "slots.nav.Broken: could not be loaded: Unexpected token (in /app/src/Broken.tsx)",
    "slots.nav.Missing: could not be loaded: Cannot find package 'nowhere'",
    "warning slots.nav.Throws: threw as it was loaded, outside the application (it may work in it, or be wrong): the top of this file throws",
  ]);
  expect(await told({ name: "app", components: {} })).toEqual([]);
  expect(await told(null)).toEqual([]);
});

describe("the places modules declare", () => {
  const admin = { name: "pangloss_admin", components: {}, places: ["admin"], slots: { admin: { Jobs: loader } } };
  const network = { name: "pangloss_network", components: {}, places: ["networkEdge"] };
  const derived = { name: "pangloss_derived", components: {}, slots: { networkEdge: { Why: loader } } };
  const told = async (manifest: unknown, all: unknown[]) =>
    (await checkSlots(manifest, placesOf(all))).map(
      ({ path, problem, warning }) => `${warning ? "warning " : ""}${path.join(".")}: ${problem}`,
    );

  test("are gathered with the modules that declare them", () => {
    expect([...placesOf([admin, network, derived, null, { name: "odd", places: [3, "x"] }])]).toEqual([
      ["admin", ["pangloss_admin"]],
      ["networkEdge", ["pangloss_network"]],
      ["x", ["odd"]],
    ]);
  });

  test("a part given to a place another installed module declares is fine", async () => {
    expect(await told(derived, [admin, network, derived])).toEqual([]);
    expect(await told(admin, [admin, network, derived])).toEqual([]);
  });

  test("a place nearly a declared one is a mistake for it", async () => {
    const typo = { name: "app", components: {}, slots: { admn: { Jobs: loader }, networkedges: { Why: loader } } };
    expect(await told(typo, [admin, network, typo])).toEqual([
      'slots.admn: is a place no module draws: did you mean "admin"? (places drawn: nav, admin, networkEdge)',
      'slots.networkedges: is a place no module draws: did you mean "networkEdge"? (places drawn: nav, admin, networkEdge)',
    ]);
  });

  test("a place no installed module declares is a warning: its module may simply not be installed", async () => {
    expect(await told(derived, [admin, derived])).toEqual([
      "warning slots.networkEdge: is a place no installed module draws: its parts are drawn only where the module " +
        "that declares it is installed (places drawn: nav, admin)",
    ]);
  });

  test("a place two modules declare, or core's, is a problem naming both", async () => {
    const other = { name: "other", components: {}, places: ["admin", "nav"] };
    expect(await told(other, [admin, other])).toEqual([
      'places: "admin" is declared by other and pangloss_admin: a place is drawn by one module only',
      'places: "nav" is a place core draws: a module does not declare it',
    ]);
    expect(await told(admin, [admin, other])).toEqual([
      'places: "admin" is declared by pangloss_admin and other: a place is drawn by one module only',
    ]);
  });
});

describe("every part of a manifest", () => {
  const every = {
    name: "app",
    components: { Page: loader },
    consoleActions: { Plain: loader, Mine: { loggedIn: true, load: loader, applies: () => true } },
    incomingViews: { Timeline: { takes: () => true, component: loader } },
    listFilters: { Status: { params: ["status"], component: loader } },
    resultMarks: { Flag: Mark },
    labelFormatters: { seal: () => "a seal" },
    slots: { admin: { Jobs: loader } },
  };

  test("its loaders are where the shape says a loader goes, and nothing else is", () => {
    expect(loadersOf(every).map(([path]) => path.join("."))).toEqual([
      "components.Page",
      "consoleActions.Plain",
      "consoleActions.Mine.load",
      "incomingViews.Timeline.component",
      "listFilters.Status.component",
      "slots.admin.Jobs",
    ]);
    expect(loadersOf(null)).toEqual([]);
  });

  test("each part not given to a place is loaded and checked as a place's part is", async () => {
    const told = async (manifest: unknown) =>
      (await checkParts(manifest)).map(
        ({ path, problem, warning }) => `${warning ? "warning " : ""}${path.join(".")}: ${problem}`,
      );
    expect(await told(every)).toEqual([]);
    expect(
      await told({
        name: "app",
        components: {
          Gone: () => Promise.reject(new Error("Failed to load url ./gone (resolved id: ./gone). Does the file exist?")),
          Live: () => Promise.reject(new Error("live expects a server function reference")),
        },
        itemSections: { Named: () => Promise.resolve({ Section: () => null }) },
        consoleActions: { Mine: { load: () => Promise.reject(new Error("the top of this file throws")) } },
        // (a place's parts are `checkSlots`' to load)
        slots: { nav: { Text: () => Promise.resolve({ default: "a link" }) } },
      }),
    ).toEqual([
      "components.Gone: could not be loaded: Failed to load url ./gone (resolved id: ./gone). Does the file exist?",
      "warning consoleActions.Mine.load: threw as it was loaded, outside the application (it may work in it, or be wrong): the top of this file throws",
      "itemSections.Named: gives no component: the default export of what it loads is undefined, where it should be a component",
    ]);
  });
});
