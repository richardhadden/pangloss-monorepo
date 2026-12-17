// @vitest-environment happy-dom
// The page of identifications to confirm (`/review/identifications`): what a row says, where it leads, what is asked
// of the API (`GET /review/identifications`, `api.py`'s `Suggestions`) and the page's own states
import {
  ApiError,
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
import type { ApiClient, ModelDefinition, ModelDefinitions, User } from "@pangloss/interface-core";
import { render } from "@solidjs/web";
import { flush } from "solid-js";
import { afterEach, expect, test, vi } from "vitest";
import type { Suggestion } from "../api";

// (the address's search parameters, as a signal this test sets: the page reads them with `useSearchParams`, as
// `ReviewLists.test.tsx` does)
const address = vi.hoisted(() => ({
  set: (_next: Record<string, string | undefined>) => {},
  reset: () => {},
}));
vi.mock("@solidjs/router", async (original) => {
  const { createSignal } = await import("solid-js");
  const [params, setParams] = createSignal<Record<string, string | undefined>>({});
  address.set = (next) => setParams({ ...params(), ...next });
  address.reset = () => setParams({});
  const search = new Proxy({}, { get: (_target, key) => params()[key as string] });
  return {
    ...(await original<typeof import("@solidjs/router")>()),
    useSearchParams: () => [search, (next: Record<string, string | undefined>) => address.set(next)],
    useNavigate: () => () => undefined,
  };
});

const { default: Identifications, formOf, SUGGESTIONS_PAGE_SIZE } = await import("./Identifications");

const DEFINITIONS = {
  models: {
    Person: { name: "Person", kind: "Entity", parent: null, abstract: false, fields: [], incoming: [] } as unknown as ModelDefinition,
  },
  enums: {},
} as unknown as ModelDefinitions;

// (as `GET /review/identifications` sends them: `status.py`'s `Suggestion`, by its aliases)
const ONE: Suggestion = {
  id: "0193b1a0-0000-7000-8000-000000000001",
  type: "IdentificationByToolchainFromText",
  becomes: "IdentificationFromText",
  identifiedBy: "extractor",
  toolchainVersion: "1.2",
  uris: [],
  text: "Jon Smyth",
  candidates: [
    { type: "Person", id: "0193b1a0-0000-7000-8000-0000000000a1", label: "John Smith", percent: 70 },
    { type: "Person", id: "0193b1a0-0000-7000-8000-0000000000a2", label: "Jack Smith", percent: 30 },
  ],
  holder: { type: "Activity", id: "0193b1a0-0000-7000-8000-0000000000b1", label: "A sale" },
  head: { type: "Factoid", id: "0193b1a0-0000-7000-8000-0000000000c1", label: "A sale of land" },
  assignedTo: "ann",
  known: [],
};
const TWO: Suggestion = {
  id: "0193b1a0-0000-7000-8000-000000000002",
  type: "IdentificationByToolchain",
  becomes: "Identification",
  identifiedBy: "extractor",
  toolchainVersion: null,
  uris: ["https://example.org/people/7"],
  text: null,
  candidates: [{ type: "Person", id: "0193b1a0-0000-7000-8000-0000000000a3", label: "Anne", percent: null }],
  holder: { type: "Letter", id: "0193b1a0-0000-7000-8000-0000000000c2", label: "A letter" },
  head: { type: "Letter", id: "0193b1a0-0000-7000-8000-0000000000c2", label: "A letter" },
  assignedTo: null,
  known: [],
};

const page = (results: Suggestion[], count: number, at = 1) => ({
  results,
  count,
  page: at,
  pageSize: SUGGESTIONS_PAGE_SIZE,
  nextPage: at * SUGGESTIONS_PAGE_SIZE < count ? at + 1 : null,
  previousPage: at > 1 ? at - 1 : null,
});

const me = { username: "me", email: "m@example.org", fullName: null, admin: false } as User;

let dispose: (() => void) | undefined;
afterEach(() => {
  dispose?.();
  document.body.innerHTML = "";
  address.reset();
  flush();
});

const settle = async () => {
  for (let n = 0; n < 6; n++) {
    await new Promise((resolve) => setTimeout(resolve, 0));
    flush();
  }
};

/** The address before the page is drawn (written through, as the router's is before a page reads it) */
const at = (params: Record<string, string>) => {
  address.set(params);
  flush();
};

/** The page, its suggestions answered by `list` (given what was asked); `user: null` is no one logged in */
function show(list: (params: Record<string, unknown>) => unknown, user: User | null = me) {
  const get = vi.fn(async (path: string, params?: Record<string, unknown>) => {
    if (path === "/review/identifications") return list(params ?? {});
    if (path === "/review/tasks/summary") return { documents: 0, reconciliations: 4, identifications: 2 };
    throw new Error(`not expected: ${path}`);
  });
  const api = { baseUrl: "/api", get, post: vi.fn() } as unknown as ApiClient;
  const container = document.createElement("div");
  document.body.append(container);
  dispose = render(
    () => (
      <ComponentsProvider components={defaultComponents}>
        <SessionProvider user={() => user ?? undefined}>
          <LoginDialogProvider>
            <ModelsProvider definitions={DEFINITIONS}>
              <ApiProvider client={api}>
                <ToastsProvider>
                  <NavExpandedProvider>
                    <ConsoleMountProvider>
                      <Identifications />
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
  return { get, asked: () => get.mock.calls.filter(([path]) => path === "/review/identifications").map(([, params]) => params) };
}

const all = (testid: string, within: ParentNode = document.body) => [
  ...within.querySelectorAll<HTMLElement>(`[data-testid="${testid}"]`),
];
const one = (testid: string) => document.body.querySelector<HTMLElement>(`[data-testid="${testid}"]`);
const button = (name: string) =>
  [...document.body.querySelectorAll<HTMLButtonElement>("button")].find((each) => each.textContent?.trim() === name);

test("each suggestion is a row: what the source wrote, who it could be, where it is, by whom, to whom, and a link to its form", async () => {
  const { asked } = show(() => page([ONE, TWO], 2));
  await settle();
  expect(document.body.querySelector("h1")?.textContent).toBe("Identifications to confirm");
  expect(one("identifications-count")?.textContent).toBe("To confirm: 2");
  // (everyone's, the first page, a page of 25)
  expect(asked()).toEqual([{ assigned_to: undefined, page: 1, page_size: 25 }]);
  const rows = all("identifications-row");
  expect(rows).toHaveLength(2);
  const [first, second] = rows as [HTMLElement, HTMLElement];
  const cells = (row: HTMLElement) => [...row.querySelectorAll("td")];

  // (what the source wrote, quoted; the candidates, each a chip with how likely; then the document it is in)
  expect(all("source-text", first).map((node) => node.textContent)).toEqual(["“Jon Smyth”"]);
  const candidates = one("suggestion-candidates")!;
  const chips = [...candidates.querySelectorAll<HTMLAnchorElement>("a")];
  expect(chips.map((chip) => chip.getAttribute("href"))).toEqual([
    `/Person/${ONE.candidates[0]!.id}`,
    `/Person/${ONE.candidates[1]!.id}`,
  ]);
  expect(candidates.textContent).toContain("John Smith70%");
  expect(candidates.textContent).toContain("Jack Smith30%");
  const holder = [...cells(first)[0]!.querySelectorAll<HTMLAnchorElement>("a")].at(-1)!;
  expect(holder.getAttribute("href")).toBe(`/Activity/${ONE.holder.id}`);
  expect(holder.textContent).toContain("A sale");
  // (the toolchain and its version; who it is given to)
  expect(cells(first)[1]!.textContent).toBe("extractor 1.2");
  expect(cells(first)[2]!.textContent).toBe("ann");

  // (one that keeps no text has none; a candidate with no likelihood has no per cent; no version, no one given it)
  expect(all("source-text", second)).toEqual([]);
  expect(cells(second)[0]!.textContent).not.toContain("%");
  expect(cells(second)[1]!.textContent).toBe("extractor");
  expect(cells(second)[2]!.textContent).toBe("");

  // (none is confirmed from the table: each leads to the form of its document, at the suggestion)
  expect(document.body.querySelector('[data-testid="confirm-button"]')).toBeNull();
  const links = all("identifications-open") as HTMLAnchorElement[];
  expect(links.map((link) => link.textContent)).toEqual(["Check it in the form", "Check it in the form"]);
  expect(links.map((link) => link.getAttribute("href"))).toEqual([
    `/Factoid/${ONE.head.id}/edit?show=${ONE.id}`,
    `/Letter/${TWO.head.id}/edit?show=${TWO.id}`,
  ]);
  // (one page: no pager)
  expect(document.body.querySelector('nav[aria-label="Pages"]')).toBeNull();
});

test("the form a row leads to is its head's, with the suggestion's id to show, each part escaped", () => {
  expect(formOf({ ...ONE, id: "a/b", head: { type: "Letter", id: "c d" } })).toBe("/Letter/c%20d/edit?show=a%2Fb");
});

test("with nothing to confirm, the page says so and has no table", async () => {
  show(() => page([], 0));
  await settle();
  expect(one("identifications-count")?.textContent).toBe("To confirm: 0");
  expect(one("identifications")?.textContent).toContain("Nothing here");
  expect(document.body.querySelector("table")).toBeNull();
  expect(all("identifications-row")).toEqual([]);
});

test("whose tasks and which page are the address's, and the pager asks for the next page", async () => {
  at({ assigned: "me" });
  const { asked } = show((params) => page([ONE], 60, Number(params.page)));
  await settle();
  expect(asked()).toEqual([{ assigned_to: "me", page: 1, page_size: 25 }]);
  expect(document.body.querySelector('nav[aria-label="Pages"]')?.textContent).toContain("Page 1 of 3");
  expect(button("Previous")!.disabled).toBe(true);
  button("Next")!.click();
  await settle();
  expect(asked().at(-1)).toEqual({ assigned_to: "me", page: 2, page_size: 25 });
  expect(document.body.querySelector('nav[aria-label="Pages"]')?.textContent).toContain("Page 2 of 3");
  expect(button("Previous")!.disabled).toBe(false);
  // (back to the first: the address has no page then)
  button("Previous")!.click();
  await settle();
  expect(asked().at(-1)).toEqual({ assigned_to: "me", page: 1, page_size: 25 });
});

test("a page that is not a number is the first", async () => {
  at({ page: "nonsense" });
  const { asked } = show(() => page([ONE], 1));
  await settle();
  expect(asked()).toEqual([{ assigned_to: undefined, page: 1, page_size: 25 }]);
});

test("what the API refuses is said in place of the table", async () => {
  // (someone else's tasks, asked by one who is not an admin: `PanglossAssignmentError`, a 403)
  at({ assigned: "bob" });
  show(() => Promise.reject(new ApiError(403, "Only an admin can see the tasks of someone else")));
  await settle();
  expect(document.body.querySelector('[role="alert"]')?.textContent).toBe("You are not allowed to do this.");
  expect(one("identifications")).toBeNull();
});

test("for no one logged in, nothing of the page is drawn and nothing is asked", async () => {
  const { get } = show(() => page([ONE], 1), null);
  await settle();
  expect(one("identifications")).toBeNull();
  expect(document.body.querySelector("h1")).toBeNull();
  expect(get).not.toHaveBeenCalled();
});
