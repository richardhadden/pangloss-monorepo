// @vitest-environment happy-dom
// The head of review's pages: whose tasks are shown. Everyone's, the reader's own and no one's for anyone; for an
// admin, anyone else by name too, from `GET /users/directory` (as `pangloss_users.models.UserSummary` gives each), the
// toolchains and the admin themself left out. The directory is not asked for someone who is not an admin
import {
  ApiProvider,
  ComponentsProvider,
  ConsoleBar,
  ConsoleMountProvider,
  defaultComponents,
  ModelsProvider,
  ModulesProvider,
  NavExpandedProvider,
  SessionProvider,
} from "@pangloss/interface-core";
import type { ApiClient, ModelDefinitions, User } from "@pangloss/interface-core";
import { render } from "@solidjs/web";
import { flush } from "solid-js";
import { afterEach, expect, test, vi } from "vitest";

const chosen: unknown[] = [];
vi.mock("@solidjs/router", async (original) => ({
  ...(await original<typeof import("@solidjs/router")>()),
  useSearchParams: () => [{}, (next: unknown) => chosen.push(next)],
}));

const { ReviewTabs } = await import("./ReviewTabs");

let dispose: (() => void) | undefined;
afterEach(() => {
  dispose?.();
  document.body.innerHTML = "";
  chosen.length = 0;
});

const settle = async () => {
  for (let n = 0; n < 6; n++) {
    await new Promise((resolve) => setTimeout(resolve, 0));
    flush();
  }
};

const DIRECTORY = [
  { username: "ann", fullName: "Ann Admin", kind: "user" },
  { username: "bob", fullName: null, kind: "user" },
  { username: "extractor", fullName: "The extractor", kind: "toolchain" },
  { username: "cat", fullName: null, kind: "user" },
];

function show(user: User) {
  const asked: string[] = [];
  const api = {
    baseUrl: "/api",
    get: vi.fn(async (path: string) => {
      asked.push(path);
      if (path === "/users/directory") return DIRECTORY;
      return { documents: 1, reconciliations: 0, identifications: 0 };
    }),
  } as unknown as ApiClient;
  const container = document.createElement("div");
  document.body.append(container);
  dispose = render(
    () => (
      <ComponentsProvider components={defaultComponents}>
        <SessionProvider user={() => user}>
          <ModelsProvider definitions={{ models: {}, enums: {} } as ModelDefinitions}>
            <ModulesProvider modules={[]}>
              <ApiProvider client={api}>
                <NavExpandedProvider>
                  <ConsoleMountProvider>
                    <ConsoleBar />
                    <ReviewTabs kind="documents" />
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
  return asked;
}

const whose = () => document.body.querySelector<HTMLElement>('[data-testid="review-whose"]')!;
const offered = async () => {
  whose().querySelector<HTMLElement>('[role="combobox"]')!.click();
  await settle();
  return [...document.body.querySelectorAll<HTMLElement>('[role="listbox"][aria-label="Tasks of"] [role="option"]')].map(
    (option) => option.dataset.value,
  );
};

test("for an admin, whose tasks may be anyone else's by name: not a toolchain's, nor the admin's own (that is Me)", async () => {
  const asked = show({ username: "ann", email: "a@example.org", fullName: null, admin: true } as User);
  await settle();
  expect(asked).toContain("/users/directory");
  expect(await offered()).toEqual(["", "me", "none", "bob", "cat"]);
  [...document.body.querySelectorAll<HTMLElement>('[role="option"]')].find((option) => option.dataset.value === "cat")!.click();
  await settle();
  // (chosen: in the address, from the first page)
  expect(chosen).toEqual([{ assigned: "cat", page: undefined }]);
});

test("for someone who is not an admin, only everyone's, their own and no one's: the directory is not asked for", async () => {
  const asked = show({ username: "bob", email: "b@example.org", fullName: null, admin: false } as User);
  await settle();
  expect(asked).not.toContain("/users/directory");
  expect(await offered()).toEqual(["", "me", "none"]);
});
