// @vitest-environment happy-dom
import {
  ApiProvider,
  ComponentsProvider,
  ConsoleMountProvider,
  defaultComponents,
  ModelsProvider,
  NavExpandedProvider,
  SessionProvider,
} from "@pangloss/interface-core";
import type { ApiClient, ModelDefinition, ModelDefinitions } from "@pangloss/interface-core";
import { render } from "@solidjs/web";
import { flush } from "solid-js";
import { afterEach, expect, test, vi } from "vitest";
import type { Network, NetworkEdge, NetworkNode } from "../api";
import type { Loader } from "./NetworkGraph";

// (the address's search parameters, as a signal this test sets: the page reads them with `useSearchParams`)
const address = vi.hoisted(() => ({ set: (_next: Record<string, string | undefined>) => {} }));
vi.mock("@solidjs/router", async (original) => {
  const { createSignal } = await import("solid-js");
  const [params, setParams] = createSignal<Record<string, string | undefined>>({});
  address.set = (next) => setParams({ ...params(), ...next });
  const search = new Proxy({}, { get: (_target, key) => params()[key as string] });
  return {
    ...(await original<typeof import("@solidjs/router")>()),
    useSearchParams: () => [search, (next: Record<string, string | undefined>) => address.set(next)],
  };
});

const { Loaded } = await import("./NetworkPage");

const KINDS = [{ name: "SameGroup", directed: false, source: "derived" }];
const node = (id: string, hop: number): NetworkNode => ({ id, type: "Person", label: id, hop, degree: 1 });
const edge = (source: string, target: string): NetworkEdge => ({
  id: `SameGroup:${source}:${target}`,
  source,
  target,
  kind: "SameGroup",
  directed: false,
  count: 1,
  weight: 1,
  status: "asserted",
  ids: [],
});
const network = (ego: string, others: string[]): Network => ({
  ego,
  type: "Person",
  view: "relations",
  hops: 1,
  nodes: [node(ego, 0), ...others.map((other) => node(other, 1))],
  edges: others.map((other) => edge(ego, other)),
  kinds: KINDS,
  available: KINDS,
  cut: { neighbours: null, nodes: null, edges: null },
  limits: { neighbours: 100, nodes: 1000, edges: 5000 },
});

const DEFINITIONS = {
  models: {
    Person: {
      name: "Person",
      kind: "Entity",
      fields: [],
      interfaceMeta: null,
      extras: { network: [{ name: "relations", kind: "ego", hops: 1, default: true }] },
    } as unknown as ModelDefinition,
  },
  enums: {},
} as unknown as ModelDefinitions;

// (a stand-in for the file that draws with WebGL, which happy-dom has not)
const loader: Loader = () =>
  Promise.resolve({
    draw: () => ({
      setGraph: () => {},
      select: () => {},
      layout: () => {},
      fit: () => {},
      size: () => ({ nodes: 0, edges: 0 }),
      kill: () => {},
    }),
  });

let dispose: (() => void) | undefined;
afterEach(() => {
  dispose?.();
  document.body.innerHTML = "";
  address.set({ open: undefined });
});

const settle = async () => {
  for (let n = 0; n < 5; n++) {
    await new Promise((resolve) => setTimeout(resolve, 0));
    flush();
  }
};

test("while the network of a node opened (`?open=`) is read, the graph before is greyed and said to be busy", async () => {
  // (the item's own network at once; the one opened when the test says)
  let answer: (network: Network) => void = () => {};
  const asked: string[] = [];
  const api = {
    baseUrl: "/api",
    get: vi.fn(async (path: string) => {
      asked.push(path);
      if (path === "/network/Person/ego") return network("ego", ["a", "b"]);
      if (path === "/network/Person/a") return new Promise<Network>((resolve) => (answer = resolve));
      throw new Error(`not expected: ${path}`);
    }),
  } as unknown as ApiClient;
  const host = document.createElement("div");
  document.body.append(host);
  dispose = render(
    () => (
      <ComponentsProvider components={defaultComponents}>
        <SessionProvider user={() => undefined}>
          <ModelsProvider definitions={DEFINITIONS}>
            <ApiProvider client={api}>
              <NavExpandedProvider>
                <ConsoleMountProvider>
                  <Loaded type="Person" id="ego" loader={loader} />
                </ConsoleMountProvider>
              </NavExpandedProvider>
            </ApiProvider>
          </ModelsProvider>
        </SessionProvider>
      </ComponentsProvider>
    ),
    host,
  );
  await settle();
  const body = () => host.querySelector<HTMLElement>('[data-testid="network-body"]')!;
  expect(body()).not.toBeNull();
  expect(body().getAttribute("aria-busy")).toBeNull();
  expect(body().className).not.toContain("opacity-50");

  // (a's own network added: asked for, and until it comes the graph of two is on show, greyed)
  address.set({ open: "a" });
  await settle();
  expect(asked).toContain("/network/Person/a");
  expect(body().getAttribute("aria-busy")).toBe("true");
  expect(body().className).toContain("opacity-50");
  expect(host.querySelectorAll('[data-testid="network-list"] li, [data-testid="network-list"] a').length).toBeGreaterThan(0);

  answer(network("a", ["c"]));
  await settle();
  expect(body().getAttribute("aria-busy")).toBeNull();
  expect(body().className).not.toContain("opacity-50");
  expect(host.querySelector('[data-testid="network-counts"]')!.textContent).toContain("4");
});
