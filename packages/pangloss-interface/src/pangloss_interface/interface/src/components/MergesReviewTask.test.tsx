// @vitest-environment happy-dom
import {
  ApiProvider,
  ComponentsProvider,
  ConsoleBar,
  ConsoleMountProvider,
  defaultComponents,
  ModelsProvider,
  NavExpandedProvider,
  SessionProvider,
  useComponent,
} from "@pangloss/interface-core";
import type { ApiClient, ModelDefinitions } from "@pangloss/interface-core";
import { render } from "@solidjs/web";
import { flush } from "solid-js";
import { afterEach, expect, test, vi } from "vitest";
import MergesReviewTask from "./MergesReviewTask";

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

function InConsole() {
  const Console = useComponent("Console");
  return (
    <Console type="Review">
      <MergesReviewTask />
    </Console>
  );
}

test("among review's kinds of task: a link to the merges, with how many wait for someone", async () => {
  const asked: unknown[] = [];
  const api = {
    baseUrl: "/api",
    get: vi.fn(async (path: string, params?: unknown) => {
      asked.push([path, params]);
      return { results: [], count: 4, page: 1, pageSize: 1 };
    }),
  } as unknown as ApiClient;
  const container = document.createElement("div");
  document.body.append(container);
  dispose = render(
    () => (
      <ComponentsProvider components={defaultComponents}>
        <SessionProvider user={() => undefined}>
          <ModelsProvider definitions={{ models: {}, enums: {} } as ModelDefinitions}>
            <ApiProvider client={api}>
              <NavExpandedProvider>
                <ConsoleMountProvider>
                  <ConsoleBar />
                  <InConsole />
                </ConsoleMountProvider>
              </NavExpandedProvider>
            </ApiProvider>
          </ModelsProvider>
        </SessionProvider>
      </ComponentsProvider>
    ),
    container,
  );
  await settle();
  const link = document.body.querySelector<HTMLAnchorElement>('a[aria-label="Merges"]')!;
  expect(link.getAttribute("href")).toBe("/merges");
  expect(link.querySelector('[data-testid="review-count-merges"]')!.textContent).toBe("4");
  expect(asked).toEqual([["/merges", { state: undefined, open: true, page: 1, page_size: 1 }]]);
});
