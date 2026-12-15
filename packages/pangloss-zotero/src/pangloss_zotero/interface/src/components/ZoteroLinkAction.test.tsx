// @vitest-environment happy-dom
import {
  ApiProvider,
  ComponentsProvider,
  defaultComponents,
  ModelsProvider,
  ModulesProvider,
  SessionProvider,
  ToastsProvider,
} from "@pangloss/interface-core";
import type { ApiClient, ModelDefinition, ModelDefinitions, User } from "@pangloss/interface-core";
import { render } from "@solidjs/web";
import { flush, Loading } from "solid-js";
import { afterEach, expect, test, vi } from "vitest";

vi.mock("@solidjs/router", async (original) => ({
  ...(await original<typeof import("@solidjs/router")>()),
  revalidate: vi.fn(),
  useNavigate: () => vi.fn(),
}));

const { default: ZoteroLinkAction } = await import("./ZoteroLinkAction");

const book = { name: "Book", kind: "Entity", fields: [], incoming: [] } as unknown as ModelDefinition;
const ann = { username: "ann", admin: false } as unknown as User;

let roots: HTMLElement[] = [];
afterEach(() => {
  for (const root of roots) root.remove();
  roots = [];
});

const settle = async () => {
  for (let n = 0; n < 4; n++) {
    await new Promise((resolve) => setTimeout(resolve, 0));
    flush();
  }
};

/** The action in a console, with an API whose answers are let go by hand: what was asked, and how to answer it */
function show(type: string, loggedIn = true) {
  const user = loggedIn ? ann : undefined;
  const asked: { path: string; answer: (value: unknown) => void }[] = [];
  const api = {
    get: (path: string) => new Promise((resolve) => asked.push({ path, answer: resolve })),
  } as unknown as ApiClient;
  const root = document.createElement("div");
  document.body.append(root);
  roots.push(root);
  render(
    () => (
      <SessionProvider user={() => user}>
        <ApiProvider client={api}>
          <ComponentsProvider components={defaultComponents}>
            <ModelsProvider definitions={{ models: { Book: book } } as unknown as ModelDefinitions}>
              <ModulesProvider modules={[]}>
                <ToastsProvider>
                  <Loading fallback={null}>
                    <ZoteroLinkAction type={type} id="b1" model={book} page="item" />
                  </Loading>
                </ToastsProvider>
              </ModulesProvider>
            </ModelsProvider>
          </ComponentsProvider>
        </ApiProvider>
      </SessionProvider>
    ),
    root,
  );
  flush();
  return { root, asked };
}

const classes = { targets: ["Book"], fallback: "ZoteroObject" };

test("the classes and the item are asked for together, not the item once the classes have come", async () => {
  const { root, asked } = show("Book");
  await settle();
  expect(asked.map((each) => each.path).sort()).toEqual(["/Book/b1", "/zotero/classes"]);
  for (const each of asked) each.answer(each.path === "/zotero/classes" ? classes : { id: "b1", type: "Book", label: "A book" });
  await settle();
  expect(root.querySelector('[data-testid="zotero-link"]')).not.toBeNull();
  expect(asked).toHaveLength(2);
});

test("a linked item has Unlink in place of Link", async () => {
  const { root, asked } = show("Book");
  await settle();
  for (const each of asked)
    each.answer(each.path === "/zotero/classes" ? classes : { id: "b1", type: "Book", label: "A book", zoteroUrl: "https://example.org/1" });
  await settle();
  expect(root.querySelector('[data-testid="zotero-unlink"]')).not.toBeNull();
  expect(root.querySelector('[data-testid="zotero-link"]')).toBeNull();
});

test("an item of a class that is no target has no buttons", async () => {
  const { root, asked } = show("Book");
  await settle();
  for (const each of asked) each.answer(each.path === "/zotero/classes" ? { targets: ["Codex"], fallback: "ZoteroObject" } : { id: "b1" });
  await settle();
  expect(root.textContent).toBe("");
});

test("nothing is asked for someone not logged in", async () => {
  const { root, asked } = show("Book", false);
  await settle();
  expect(asked).toHaveLength(0);
  expect(root.textContent).toBe("");
});
