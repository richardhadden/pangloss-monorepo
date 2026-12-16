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
import type { UserItems } from "../api";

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
    useParams: () => ({ username: "ann" }),
    useNavigate: () => () => undefined,
  };
});

const { default: UserPage, ITEMS_PAGE_SIZE } = await import("./UserPage");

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

const items = (page: number): UserItems => ({
  user: { username: "ann", fullName: "Ann" } as UserItems["user"],
  results: [{ id: `p${page}`, type: "Person", label: `Person on page ${page}`, action: "created", when: null }],
  count: ITEMS_PAGE_SIZE * 2,
  page,
  pageSize: ITEMS_PAGE_SIZE,
});

test("while another page of what a user made (`?page=`) is read, the page on show is greyed and said to be busy", async () => {
  let answer: (found: UserItems) => void = () => {};
  const api = {
    baseUrl: "/api",
    get: vi.fn(async (path: string, params?: { page?: number }) => {
      if (path !== "/users/ann/items") throw new Error(`not expected: ${path}`);
      return params?.page === 2 ? new Promise<UserItems>((resolve) => (answer = resolve)) : items(1);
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
              <NavExpandedProvider>
                <ConsoleMountProvider>
                  <UserPage />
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
  const list = () => document.body.querySelector<HTMLElement>('[data-testid="user-items"]')!;
  expect(list().getAttribute("aria-busy")).toBeNull();
  expect(list().textContent).toContain("Person on page 1");

  address.set({ page: "2" });
  await settle();
  expect(list().getAttribute("aria-busy")).toBe("true");
  expect(list().className).toContain("opacity-50");
  expect(list().textContent).toContain("Person on page 1");

  answer(items(2));
  await settle();
  expect(list().getAttribute("aria-busy")).toBeNull();
  expect(list().className).not.toContain("opacity-50");
  expect(list().textContent).toContain("Person on page 2");
});
