// @vitest-environment happy-dom
import {
  ApiProvider,
  ComponentsProvider,
  ConsoleBar,
  ConsoleMountProvider,
  defaultComponents,
  defineModule,
  ModelsProvider,
  ModulesProvider,
  NavExpandedProvider,
  SessionProvider,
} from "@pangloss/interface-core";
import type { ApiClient, ModelDefinitions, User } from "@pangloss/interface-core";
import { render } from "@solidjs/web";
import { flush } from "solid-js";
import { afterEach, expect, test, vi } from "vitest";

vi.mock("@solidjs/router", async (original) => ({
  ...(await original<typeof import("@solidjs/router")>()),
  useSearchParams: () => [{}, () => undefined],
}));

const { ReviewTabs } = await import("./ReviewTabs");

let dispose: (() => void) | undefined;
afterEach(() => {
  dispose?.();
  document.body.innerHTML = "";
});

const settle = async () => {
  for (let n = 0; n < 5; n++) {
    await new Promise((resolve) => setTimeout(resolve, 0));
    flush();
  }
};

// (another module's kind of task, as the merges module adds its own: a link in the console after review's three)
const other = defineModule({
  name: "other",
  components: {},
  routes: [],
  slots: {
    reviewTasks: {
      Things: async () => ({ default: () => <a href="/things" data-testid="other-task">Things</a> }),
    },
  },
});

test("the console of the pages of review has review's kinds of task, then what other modules add in `reviewTasks`", async () => {
  const api = {
    baseUrl: "/api",
    get: vi.fn(async () => ({ documents: 1, reconciliations: 2, identifications: 3 })),
  } as unknown as ApiClient;
  const me = { username: "me", email: "m@example.org", fullName: null, admin: false } as User;
  const container = document.createElement("div");
  document.body.append(container);
  dispose = render(
    () => (
      <ComponentsProvider components={defaultComponents}>
        <SessionProvider user={() => me}>
          <ModelsProvider definitions={{ models: {}, enums: {} } as ModelDefinitions}>
            <ModulesProvider modules={[other]}>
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
  await settle();
  const links = [...document.body.querySelectorAll("a")].map((a) => a.getAttribute("href"));
  expect(links).toEqual(["/review", "/review/reconciliations", "/review/identifications", "/things"]);
});
