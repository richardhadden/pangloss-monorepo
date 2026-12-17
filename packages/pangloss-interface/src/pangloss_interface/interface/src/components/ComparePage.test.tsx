// @vitest-environment happy-dom
import {
  ApiProvider,
  ComponentsProvider,
  ConsoleMountProvider,
  defaultComponents,
  LoginDialogProvider,
  ModelsProvider,
  ModulesProvider,
  NavExpandedProvider,
  SessionProvider,
  ToastsProvider,
} from "@pangloss/interface-core";
import type { ApiClient, ModelDefinitions, ModuleManifest, User } from "@pangloss/interface-core";
import { render } from "@solidjs/web";
import { flush } from "solid-js";
import { afterEach, expect, test, vi } from "vitest";
import type { MergeComparisonProps } from "./Comparison";

// The comparison of two entities before a merge, with what other modules warn of (the place `mergeComparison`)

vi.mock("@solidjs/router", async (original) => ({
  ...(await original<typeof import("@solidjs/router")>()),
  useNavigate: () => () => undefined,
  revalidate: vi.fn(),
}));

const { default: ComparePage } = await import("./ComparePage");

let dispose: (() => void) | undefined;
afterEach(() => {
  dispose?.();
  document.body.innerHTML = "";
});

const settle = async () => {
  for (let n = 0; n < 8; n++) {
    await new Promise((resolve) => setTimeout(resolve, 0));
    flush();
  }
};

const definitions = {
  models: {
    Person: {
      name: "Person",
      kind: "Entity",
      parent: null,
      abstract: false,
      concreteTypes: ["Person"],
      fields: [],
      incoming: [],
    },
  },
  enums: {},
} as unknown as ModelDefinitions;

const entity = (id: string, label: string) => ({ id, type: "Person", label, meta: { version: 1 } });

const api = {
  baseUrl: "/api",
  get: vi.fn(async (path: string) => {
    if (path === "/Person/a" || path === "/Person/a/edit") return entity("a", "John Smith");
    if (path === "/Person/b" || path === "/Person/b/edit") return entity("b", "Jon Smyth");
    if (path === "/merges/permissions") return { direct: true, large: false, limit: 1000 };
    throw new Error(`not expected: GET ${path}`);
  }),
  post: vi.fn(async (path: string) => {
    if (path === "/Person/a/merge/preview") {
      return {
        survivor: "a",
        absorbed: "b",
        survivorType: "Person",
        possible: true,
        refused: [],
        heads: 2,
        limit: 1000,
        large: false,
        referToSurvivor: {},
        referToAbsorbed: {},
        collapsed: [],
        both: [],
        kept: 0,
        values: { type: "Person", label: "John Smith" },
      };
    }
    throw new Error(`not expected: POST ${path}`);
  }),
} as unknown as ApiClient;

function show(modules: ModuleManifest[]) {
  const me = { username: "me", email: "m@example.org", fullName: null, admin: true } as User;
  const container = document.createElement("div");
  document.body.append(container);
  dispose = render(
    () => (
      <ComponentsProvider components={defaultComponents}>
        <SessionProvider user={() => me}>
          <LoginDialogProvider>
            <ModelsProvider definitions={definitions}>
              <ModulesProvider modules={modules}>
                <ApiProvider client={api}>
                  <ToastsProvider>
                    <NavExpandedProvider>
                      <ConsoleMountProvider>
                        <ComparePage {...({ params: { type: "Person", id: "a", other: "b" } } as unknown as Parameters<typeof ComparePage>[0])} />
                      </ConsoleMountProvider>
                    </NavExpandedProvider>
                  </ToastsProvider>
                </ApiProvider>
              </ModulesProvider>
            </ModelsProvider>
          </LoginDialogProvider>
        </SessionProvider>
      </ComponentsProvider>
    ),
    container,
  );
}

const $ = (selector: string) => document.body.querySelector<HTMLElement>(selector);

/** A module that warns of something in the place `mergeComparison`, saying what it was given */
const warning = (given: MergeComparisonProps[], fails = false): ModuleManifest =>
  ({
    name: "warner",
    components: {},
    slots: {
      mergeComparison: {
        Warn: () =>
          Promise.resolve({
            default: (props: MergeComparisonProps) => {
              if (fails) throw new Error("broken");
              given.push(props);
              return (
                <p data-testid="a-warning">
                  {props.survivor.label} and {props.absorbed.label} are said to be different
                </p>
              );
            },
          }),
      },
    },
  }) as unknown as ModuleManifest;

test("what another module warns of is drawn above the buttons, given the two as they were read", async () => {
  const given: MergeComparisonProps[] = [];
  show([warning(given)]);
  await settle();
  const said = $('[data-testid="a-warning"]')!;
  expect(said.textContent).toBe("John Smith and Jon Smyth are said to be different");
  expect(given.at(-1)).toEqual({
    survivor: { type: "Person", id: "a", label: "John Smith" },
    absorbed: { type: "Person", id: "b", label: "Jon Smyth" },
  });
  // (above what the merge would write, and the buttons)
  const heads = $('[data-testid="merge-heads"]')!;
  expect(said.compareDocumentPosition(heads) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect($('[data-testid="merge-start"]')).not.toBeNull();
});

test("a part that fails shows nothing, and the comparison is there without it", async () => {
  const said = vi.spyOn(console, "error").mockImplementation(() => {});
  try {
    show([warning([], true)]);
    await settle();
    expect($('[data-testid="a-warning"]')).toBeNull();
    expect($('[data-testid="merge-comparison"]')).not.toBeNull();
    expect($('[data-testid="merge-start"]')).not.toBeNull();
  } finally {
    said.mockRestore();
  }
});

test("with no module in the place the comparison is as it was", async () => {
  show([]);
  await settle();
  expect($('[data-testid="merge-comparison"]')).not.toBeNull();
  expect($('[data-testid="a-warning"]')).toBeNull();
});
