// @vitest-environment happy-dom
import {
  ApiProvider,
  ComponentsProvider,
  ConsoleMountProvider,
  defaultComponents,
  LoginDialogProvider,
  ModelsProvider,
  NavExpandedProvider,
  SessionProvider,
} from "@pangloss/interface-core";
import type { ApiClient, ModelDefinitions, User } from "@pangloss/interface-core";
import { render } from "@solidjs/web";
import { flush } from "solid-js";
import { afterEach, expect, test, vi } from "vitest";
import type { MergeList } from "../api";

// (the address's search parameters, as a signal this test sets: the page reads them with `useSearchParams`)
const address = vi.hoisted(() => ({ set: (_next: Record<string, string | null | undefined>) => {} }));
vi.mock("@solidjs/router", async (original) => {
  const { createSignal } = await import("solid-js");
  const [params, setParams] = createSignal<Record<string, string | null | undefined>>({});
  address.set = (next) => setParams({ ...params(), ...next });
  const search = new Proxy({}, { get: (_target, key) => params()[key as string] ?? undefined });
  return {
    ...(await original<typeof import("@solidjs/router")>()),
    useSearchParams: () => [search, (next: Record<string, string | null | undefined>) => address.set(next)],
    useNavigate: () => () => undefined,
  };
});

const { default: MergesPage } = await import("./MergesPage");

let dispose: (() => void) | undefined;
afterEach(() => {
  dispose?.();
  document.body.innerHTML = "";
  address.set({ show: undefined });
});

const settle = async () => {
  for (let n = 0; n < 5; n++) {
    await new Promise((resolve) => setTimeout(resolve, 0));
    flush();
  }
};

const none = (): MergeList => ({ results: [], count: 0, page: 1, pageSize: 25 });

test("while the merges of another state (`?show=`) are read, the list on show is greyed and said to be busy", async () => {
  let answer: (found: MergeList) => void = () => {};
  const asked: unknown[] = [];
  const api = {
    baseUrl: "/api",
    get: vi.fn(async (path: string, params?: { open?: boolean }) => {
      if (path !== "/merges") throw new Error(`not expected: ${path}`);
      asked.push(params);
      return params?.open ? none() : new Promise<MergeList>((resolve) => (answer = resolve));
    }),
  } as unknown as ApiClient;
  const me = { username: "me", email: "m@example.org", fullName: null, admin: true } as User;
  const container = document.createElement("div");
  document.body.append(container);
  dispose = render(
    () => (
      <ComponentsProvider components={defaultComponents}>
        <SessionProvider user={() => me}>
          <LoginDialogProvider>
            <ModelsProvider definitions={{ models: {}, enums: {} } as ModelDefinitions}>
              <ApiProvider client={api}>
                <NavExpandedProvider>
                  <ConsoleMountProvider>
                    <MergesPage />
                  </ConsoleMountProvider>
                </NavExpandedProvider>
              </ApiProvider>
            </ModelsProvider>
          </LoginDialogProvider>
        </SessionProvider>
      </ComponentsProvider>
    ),
    container,
  );
  await settle();
  const list = () => document.body.querySelector<HTMLElement>('[data-testid="merges-list"]')!;
  expect(list().getAttribute("aria-busy")).toBeNull();
  expect(document.body.querySelector('[data-testid="merges-none"]')).not.toBeNull();

  address.set({ show: "all" });
  await settle();
  expect(asked).toHaveLength(2);
  expect(list().getAttribute("aria-busy")).toBe("true");
  expect(list().className).toContain("opacity-50");

  answer({ ...none(), count: 0 });
  await settle();
  expect(list().getAttribute("aria-busy")).toBeNull();
  expect(list().className).not.toContain("opacity-50");
});
