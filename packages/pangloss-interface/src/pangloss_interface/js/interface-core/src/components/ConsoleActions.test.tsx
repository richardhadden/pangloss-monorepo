// @vitest-environment happy-dom
import { render } from "@solidjs/web";
import { afterEach, expect, test } from "vitest";
import {
  ConsoleMountProvider,
  loadFormParts,
  ModelsProvider,
  ModulesProvider,
  NavExpandedProvider,
  SessionProvider,
  useModules,
} from "../context";
import type {
  ConsoleActionProps,
  ConsoleProps,
  ModelDefinition,
  ModelDefinitions,
  ModuleManifest,
} from "../types";
import { Console } from "./Console";
import { ConsoleBar } from "./ConsoleBar";

const model = (name: string): ModelDefinition => ({
  name,
  kind: "Document",
  abstract: false,
  description: null,
  parent: null,
  concreteTypes: [],
  typeParameters: [],
  createWithId: false,
  createDirectly: true,
  globalSearch: true,
  acceptUrlAsId: false,
  requireLabel: true,
  useInSemanticSpaceLabel: true,
  interfaceMeta: null,
  fields: [],
  incoming: [],
});

const definitions: ModelDefinitions = { models: { Letter: model("Letter") }, enums: {} };

// (a module whose action shows what it was given; and one whose action fails)
const seen: ConsoleActionProps[] = [];
function Shows(props: ConsoleActionProps) {
  seen.push({ ...props });
  return (
    <button type="button" data-testid="module-action">
      {props.type} {props.id} {props.page} {props.model.name}
    </button>
  );
}
function Fails(): never {
  throw new Error("broken");
}
const modules: ModuleManifest[] = [
  { name: "first", components: {}, consoleActions: { Shows: async () => ({ default: Shows }) } },
  { name: "second", components: {}, consoleActions: { Fails: async () => ({ default: Fails }) } },
];

const settle = () => new Promise((resolve) => setTimeout(resolve, 10));

let dispose: (() => void) | undefined;
afterEach(() => {
  dispose?.();
  document.body.innerHTML = "";
  seen.length = 0;
});

function show(props: ConsoleProps, given: { modules?: ModuleManifest[]; loggedIn?: boolean } = {}) {
  const user = given.loggedIn ? { username: "ann", admin: false } : undefined;
  const container = document.createElement("div");
  document.body.append(container);
  dispose = render(
    () => (
      <SessionProvider user={() => user as never}>
        <ModelsProvider definitions={definitions}>
          <ModulesProvider modules={given.modules ?? modules}>
            <NavExpandedProvider>
              <ConsoleMountProvider>
                <ConsoleBar />
                <Console {...props}>
                  <button type="button" data-testid="page-button">
                    Save
                  </button>
                </Console>
              </ConsoleMountProvider>
            </NavExpandedProvider>
          </ModulesProvider>
        </ModelsProvider>
      </SessionProvider>
    ),
    container,
  );
}

test("the console of an item shows the modules' actions, given the item, before the page's own buttons", async () => {
  show({ type: "Letter", item: { type: "Letter", id: "abc" }, page: "edit" });
  await settle();
  const action = document.querySelector('[data-testid="module-action"]');
  expect(action?.textContent).toBe("Letter abc edit Letter");
  expect(seen.at(-1)).toMatchObject({ type: "Letter", id: "abc", page: "edit" });
  // (before the page's buttons; and the one that failed shows nothing, without taking the console down)
  const buttons = [...document.querySelectorAll("header button")].map((b) => b.getAttribute("data-testid"));
  expect(buttons.filter(Boolean)).toEqual(["module-action", "page-button"]);
});

test("the page is the item page unless said", async () => {
  show({ type: "Letter", item: { type: "Letter", id: "abc" } });
  await settle();
  expect(seen.at(-1)?.page).toBe("item");
});

test("a console without an item (a list, a new item) has none", async () => {
  show({ type: "Letter", list: true });
  await settle();
  expect(document.querySelector('[data-testid="module-action"]')).toBeNull();
  expect(document.querySelector('[data-testid="page-button"]')).not.toBeNull();
});

test("what shows the item another way is together, then what is done to it, whatever the order of the modules", async () => {
  const named = (name: string) => async () => ({
    default: () => (
      <button type="button" data-testid={name}>
        {name}
      </button>
    ),
  });
  // (as installed: an action, a view, an action, a view)
  const mixed: ModuleManifest[] = [
    { name: "review", components: {}, consoleActions: { Review: { loggedIn: true, load: named("review") } } },
    { name: "dates", components: {}, consoleActions: { Timeline: named("timeline") } },
    { name: "history", components: {}, consoleActions: { History: { loggedIn: true, load: named("history") } } },
    { name: "network", components: {}, consoleActions: { Network: named("network") } },
  ];
  show(
    { type: "Letter", item: { type: "Letter", id: "abc" }, editHref: "/Letter/abc/edit", page: "item" },
    { modules: mixed, loggedIn: true },
  );
  await settle();
  const order = [...document.querySelectorAll("header button, header a")].map(
    (button) => button.getAttribute("data-testid") ?? button.getAttribute("aria-label"),
  );
  // (the views, the item as JSON among them; then the modules' actions, the page's own buttons, and Edit last)
  expect(order).toEqual(["timeline", "network", "View as JSON", "review", "history", "page-button", "Edit"]);
  const views = document.querySelector('[data-testid="console-views"]')!;
  const actions = document.querySelector('[data-testid="console-actions"]')!;
  expect([...views.querySelectorAll("button")].map((button) => button.textContent)).toEqual(["timeline", "network"]);
  expect(actions.querySelector('[data-testid="review"]')).not.toBeNull();
  expect(views.nextElementSibling).toBe(actions);
});

test("someone not logged in is shown the views and none of the actions", async () => {
  const one = (name: string) => async () => ({ default: () => <button type="button" data-testid={name} /> });
  const mixed: ModuleManifest[] = [
    { name: "review", components: {}, consoleActions: { Review: { loggedIn: true, load: one("review") } } },
    { name: "network", components: {}, consoleActions: { Network: one("network") } },
  ];
  show({ type: "Letter", item: { type: "Letter", id: "abc" } }, { modules: mixed });
  await settle();
  expect(document.querySelector('[data-testid="network"]')).not.toBeNull();
  expect(document.querySelector('[data-testid="review"]')).toBeNull();
});

test("the code of the console's actions is loaded with the other parts of a form, before the form is drawn", async () => {
  // (left to the console, each action's code was fetched only once the form was drawn, and its own read after that:
  // `[ASYNC_WATERFALL]` on the development server)
  const asked: string[] = [];
  const loading = (name: string) => async () => {
    asked.push(name);
    return { default: Shows };
  };
  const loaded: ModuleManifest[] = [
    { name: "zotero", components: {}, consoleActions: { Link: { loggedIn: true, load: loading("link") } } },
    { name: "dates", components: {}, consoleActions: { Timeline: loading("timeline") } },
  ];
  let modules: ReturnType<typeof useModules> | undefined;
  function Take() {
    modules = useModules();
    return null;
  }
  dispose = render(
    () => (
      <ModelsProvider definitions={definitions}>
        <ModulesProvider modules={loaded}>
          <Take />
        </ModulesProvider>
      </ModelsProvider>
    ),
    document.body,
  );
  await loadFormParts(modules!, definitions);
  expect(asked.sort()).toEqual(["link", "timeline"]);
});

test("an action that applies only to some classes is not drawn, nor its code fetched, for an item of another", async () => {
  const asked: string[] = [];
  const loading = (name: string) => async () => {
    asked.push(name);
    return { default: () => <button type="button" data-testid={name} /> };
  };
  const targets: ModuleManifest[] = [
    {
      name: "zotero",
      components: {},
      consoleActions: {
        Link: { loggedIn: true, load: loading("link"), applies: (model) => model.extras?.target === true },
      },
    },
    { name: "network", components: {}, consoleActions: { Network: { load: loading("network"), applies: () => true } } },
  ];
  const withBook: ModelDefinitions = {
    models: { Letter: model("Letter"), Book: { ...model("Book"), extras: { target: true } } },
    enums: {},
  };
  const draw = (type: string) => {
    const container = document.createElement("div");
    document.body.append(container);
    dispose = render(
      () => (
        <SessionProvider user={() => ({ username: "ann", admin: false }) as never}>
          <ModelsProvider definitions={withBook}>
            <ModulesProvider modules={targets}>
              <NavExpandedProvider>
                <ConsoleMountProvider>
                  <ConsoleBar />
                  <Console type={type} item={{ type, id: "abc" }} page="item" />
                </ConsoleMountProvider>
              </NavExpandedProvider>
            </ModulesProvider>
          </ModelsProvider>
        </SessionProvider>
      ),
      container,
    );
  };
  draw("Letter");
  await settle();
  // (an object without `loggedIn` is a view, for anyone)
  expect(document.querySelector('[data-testid="network"]')).not.toBeNull();
  expect(document.querySelector('[data-testid="link"]')).toBeNull();
  expect(asked).toEqual(["network"]);
  dispose?.();
  document.body.innerHTML = "";
  draw("Book");
  await settle();
  expect(document.querySelector('[data-testid="link"]')).not.toBeNull();

  // (nor loaded with the parts of the form of a Letter; with a Book's, it is)
  asked.length = 0;
  let modules: ReturnType<typeof useModules> | undefined;
  function Take() {
    modules = useModules();
    return null;
  }
  dispose?.();
  dispose = render(
    () => (
      <ModelsProvider definitions={withBook}>
        <ModulesProvider modules={targets}>
          <Take />
        </ModulesProvider>
      </ModelsProvider>
    ),
    document.body,
  );
  await loadFormParts(modules!, withBook, "Letter");
  expect(asked).toEqual(["network"]);
  await loadFormParts(modules!, withBook, "Book");
  expect(asked).toContain("link");
});
