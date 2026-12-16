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
  ToastsProvider,
} from "@pangloss/interface-core";
import type { ApiClient, ModelDefinitions, User } from "@pangloss/interface-core";
import { render } from "@solidjs/web";
import { flush } from "solid-js";
import type { Component } from "solid-js";
import { afterEach, expect, test, vi } from "vitest";

// (the address's search parameters, as a signal this test sets: the pages read them with `useSearchParams`)
const address = vi.hoisted(() => ({ set: (_next: Record<string, string | undefined>) => {} }));
vi.mock("@solidjs/router", async (original) => {
  const { createSignal } = await import("solid-js");
  const [params, setParams] = createSignal<Record<string, string | undefined>>({});
  address.set = (next) => setParams({ ...params(), ...next });
  const search = new Proxy({}, { get: (_target, key) => params()[key as string] });
  return {
    ...(await original<typeof import("@solidjs/router")>()),
    useSearchParams: () => [search, (next: Record<string, string | undefined>) => address.set(next)],
    useNavigate: () => () => undefined,
  };
});

const { default: ReviewQueue } = await import("./ReviewQueue");
const { default: Reconciliations } = await import("./Reconciliations");
const { default: Identifications } = await import("./Identifications");

let dispose: (() => void) | undefined;
afterEach(() => {
  dispose?.();
  document.body.innerHTML = "";
  address.set({ page: undefined });
});

const settle = async () => {
  for (let n = 0; n < 5; n++) {
    await new Promise((resolve) => setTimeout(resolve, 0));
    flush();
  }
};

const empty = (page: number) => ({ results: [], count: 60, page, pageSize: 25 });

test.each([
  ["the queue of documents", ReviewQueue, "/review/queue", "review-queue"],
  ["the mentions to reconcile", Reconciliations, "/review/unreconciled", "reconciliations"],
  ["the identifications to confirm", Identifications, "/review/identifications", "identifications"],
] as [string, Component, string, string][])(
  "while another page of %s (`?page=`) is read, the one on show is greyed and said to be busy",
  async (_name, Page, listPath, testid) => {
    let answer: (found: unknown) => void = () => {};
    const api = {
      baseUrl: "/api",
      get: vi.fn(async (path: string, params?: { page?: number }) => {
        if (path === listPath) return params?.page === 2 ? new Promise((resolve) => (answer = resolve)) : empty(1);
        if (path === "/review/tasks/summary") return { documents: 0, reconciliations: 0, identifications: 0 };
        if (path === "/review/types" || path === "/review/unreconciled/types") return [];
        throw new Error(`not expected: ${path}`);
      }),
    } as unknown as ApiClient;
    const me = { username: "me", email: "m@example.org", fullName: null, admin: false } as User;
    const container = document.createElement("div");
    document.body.append(container);
    dispose = render(
      () => (
        <ComponentsProvider components={defaultComponents}>
          <SessionProvider user={() => me}>
            <LoginDialogProvider>
              <ModelsProvider definitions={{ models: {}, enums: {} } as ModelDefinitions}>
                <ApiProvider client={api}>
                  <ToastsProvider>
                    <NavExpandedProvider>
                      <ConsoleMountProvider>
                        <Page />
                      </ConsoleMountProvider>
                    </NavExpandedProvider>
                  </ToastsProvider>
                </ApiProvider>
              </ModelsProvider>
            </LoginDialogProvider>
          </SessionProvider>
        </ComponentsProvider>
      ),
      container,
    );
    await settle();
    const list = () => document.body.querySelector<HTMLElement>(`[data-testid="${testid}"]`)!;
    expect(list()).not.toBeNull();
    expect(list().getAttribute("aria-busy")).toBeNull();

    address.set({ page: "2" });
    await settle();
    expect(list().getAttribute("aria-busy")).toBe("true");
    expect(list().className).toContain("opacity-50");

    answer(empty(2));
    await settle();
    expect(list().getAttribute("aria-busy")).toBeNull();
    expect(list().className).not.toContain("opacity-50");
  },
);
