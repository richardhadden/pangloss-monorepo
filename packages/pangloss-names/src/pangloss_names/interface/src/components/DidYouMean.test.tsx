// @vitest-environment happy-dom
import {
  ApiProvider,
  ClipboardProvider,
  ComponentsProvider,
  ConsoleMountProvider,
  createItemFormState,
  ItemFormProvider,
  Modal,
  ModelsProvider,
  ModulesProvider,
  NavExpandedProvider,
  PickOrCreate,
  ReferenceChip,
  SessionProvider,
  ToastsProvider,
} from "@pangloss/interface-core";
import type { ApiClient, ComponentMap, ModelDefinition, ModelDefinitions, NewItemForm } from "@pangloss/interface-core";
import { render } from "@solidjs/web";
import { createSignal } from "solid-js";
import { afterEach, expect, test, vi } from "vitest";
import names from "../index";
import DidYouMean from "./DidYouMean";

const settle = async (ms = 400) => {
  await new Promise((resolve) => setTimeout(resolve, ms));
  await new Promise((resolve) => setTimeout(resolve));
};

const model = (name: string, extra: Partial<ModelDefinition> = {}): ModelDefinition =>
  ({
    name,
    kind: "Entity",
    abstract: false,
    description: null,
    parent: null,
    concreteTypes: [name],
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
    ...extra,
  }) as ModelDefinition;

// (as the export gives them with pangloss_names installed: a person has names, a place says it has none)
const definitions = {
  models: {
    Person: model("Person", { extras: { named: true }, concreteTypes: ["Person", "Saint"] }),
    Saint: model("Saint", { extras: { named: true }, parent: "Person" }),
    Place: model("Place"),
  },
  enums: {},
} as unknown as ModelDefinitions;

const found = {
  status: "ok",
  profile: "who",
  results: [
    { id: "p1", type: "Person", label: "Johann Schmidt", score: 0.9 },
    { id: "p2", type: "Person", label: "John Smith", score: 0.8 },
  ],
};

function client(answer: unknown = found) {
  const asked: { path: string; params?: Record<string, unknown> }[] = [];
  const api = {
    baseUrl: "/api",
    get: vi.fn(async (path: string, params?: Record<string, unknown>) => {
      asked.push({ path, params });
      return path === "/names/search" ? answer : { results: [], count: 0 };
    }),
    post: vi.fn(async () => ({ id: "new", type: "Person", label: "x" })),
  } as unknown as ApiClient;
  return { api, asked };
}

let dispose: (() => void) | undefined;
afterEach(() => {
  dispose?.();
  document.body.innerHTML = "";
});

function showPart(type: string, use?: NewItemForm["use"]) {
  const { api, asked } = client();
  const [label, setLabel] = createSignal("");
  const form: NewItemForm = {
    get: (path) => (path[0] === "label" ? label() : undefined),
    set: () => {},
    sendBy: () => {},
    use,
  };
  const container = document.createElement("div");
  document.body.append(container);
  dispose = render(
    () => (
      <ComponentsProvider components={{ ReferenceChip } as unknown as ComponentMap}>
        <ModelsProvider definitions={definitions}>
          <ApiProvider client={api}>
            <ItemFormProvider state={createItemFormState({ type })}>
              <dl>
                <DidYouMean type={type} model={definitions.models[type]!} form={form} />
              </dl>
            </ItemFormProvider>
          </ApiProvider>
        </ModelsProvider>
      </ComponentsProvider>
    ),
    container,
  );
  return { container, asked, setLabel };
}

const listed = (root: ParentNode = document.body) => root.querySelector("[data-testid=did-you-mean]");

test("on a new item's page: from the third letter, once the typing stops, those there by a like name, each a link", async () => {
  const { container, asked, setLabel } = showPart("Person");
  setLabel("Jo");
  await settle();
  expect(asked).toEqual([]);
  expect(listed(container)).toBeNull();
  setLabel("J");
  setLabel("Joh");
  setLabel("John Smi");
  await settle();
  // (asked once, for what was typed last, of the class, for five at most)
  expect(asked).toEqual([{ path: "/names/search", params: { text: "John Smi", type: "Person", k: 5 } }]);
  const links = [...listed(container)!.querySelectorAll("a")].map((a) => a.getAttribute("href"));
  expect(links).toEqual(["/Person/p1", "/Person/p2"]);
  expect(listed(container)!.querySelector("button")).toBeNull();
  // (the text taken back below three letters: nothing listed)
  setLabel("Jo");
  await settle();
  expect(listed(container)).toBeNull();
});

test("a class with no names asks nothing", async () => {
  const { container, asked, setLabel } = showPart("Place");
  setLabel("Vienna");
  await settle();
  expect(asked).toEqual([]);
  expect(listed(container)).toBeNull();
});

test("none to be found (the name part not built, no profile weighs it): nothing is said", async () => {
  const { api } = client();
  (api.get as ReturnType<typeof vi.fn>).mockRejectedValue(new Error("422"));
  const [label, setLabel] = createSignal("");
  const form: NewItemForm = { get: () => label(), set: () => {}, sendBy: () => {} };
  const container = document.createElement("div");
  document.body.append(container);
  dispose = render(
    () => (
      <ComponentsProvider components={{ ReferenceChip } as unknown as ComponentMap}>
        <ModelsProvider definitions={definitions}>
          <ApiProvider client={api}>
            <dl>
              <DidYouMean type="Person" model={definitions.models.Person!} form={form} />
            </dl>
          </ApiProvider>
        </ModelsProvider>
      </ComponentsProvider>
    ),
    container,
  );
  setLabel("John");
  await settle();
  expect(listed(container)).toBeNull();
});

function showDialog(api: ApiClient, picked: unknown[], exclude?: string[]) {
  const container = document.createElement("div");
  document.body.append(container);
  dispose = render(
    () => (
      <ComponentsProvider components={{ ReferenceChip, Modal } as unknown as ComponentMap}>
        <SessionProvider user={() => undefined}>
          <ModelsProvider definitions={definitions}>
            <ModulesProvider modules={[names]}>
              <ApiProvider client={api}>
                <NavExpandedProvider>
                  <ConsoleMountProvider>
                    <ClipboardProvider>
                      <ToastsProvider>
                        <PickOrCreate
                          types={["Person"]}
                          createTypes={["Person"]}
                          exclude={exclude}
                          onPick={(entity) => picked.push(entity)}
                        />
                      </ToastsProvider>
                    </ClipboardProvider>
                  </ConsoleMountProvider>
                </NavExpandedProvider>
              </ApiProvider>
            </ModulesProvider>
          </ModelsProvider>
        </SessionProvider>
      </ComponentsProvider>
    ),
    container,
  );
}

async function typeInDialog(text: string) {
  await settle(50);
  document.body.querySelector<HTMLElement>('button[aria-label="Make a new one"]')!.click();
  await settle(50);
  const box = document.body.querySelector<HTMLInputElement>('[role="dialog"] [aria-label="Label"]')!;
  box.value = text;
  box.dispatchEvent(new InputEvent("input", { bubbles: true }));
  await settle();
}

test("in the dialog of a relation's field: chips that are not links, and Use this one picks it and closes the dialog", async () => {
  const { api } = client();
  const picked: unknown[] = [];
  showDialog(api, picked);
  await typeInDialog("John Smi");
  const list = listed(document.body.querySelector('[role="dialog"]')!)!;
  expect(list).not.toBeNull();
  expect(list.querySelectorAll("a")).toHaveLength(0);
  const use = [...list.querySelectorAll<HTMLButtonElement>("button")];
  expect(use.map((b) => b.textContent)).toEqual(["Use this one", "Use this one"]);
  use[1]!.click();
  await settle(50);
  expect(picked).toEqual([{ id: "p2", type: "Person", label: "John Smith" }]);
  expect(document.body.querySelector('[role="dialog"]')).toBeNull();
});

test("in the dialog of a relation's field: only those the field would take, of its types or below, none it never offers", async () => {
  const { api, asked } = client({
    status: "ok",
    profile: "who",
    results: [
      { id: "p1", type: "Person", label: "Johann Schmidt", score: 0.9 },
      { id: "s1", type: "Saint", label: "St John", score: 0.85 },
      { id: "x1", type: "Place", label: "Johnstown", score: 0.8 },
      { id: "p2", type: "Person", label: "John Smith", score: 0.7 },
    ],
  });
  showDialog(api, [], ["p1"]);
  await typeInDialog("John");
  const list = listed(document.body.querySelector('[role="dialog"]')!)!;
  const offeredIds = [...list.querySelectorAll<HTMLButtonElement>("button")].map((b) => b.getAttribute("aria-label"));
  expect(offeredIds).toEqual(["Use St John instead of making a new one", "Use John Smith instead of making a new one"]);
  // (more asked for than are shown, as some may not be taken)
  expect(asked.find((a) => a.path === "/names/search")?.params?.k).toBe(10);
});
