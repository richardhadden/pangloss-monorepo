// @vitest-environment happy-dom
// The page of mentions to reconcile (`/review/reconciliations`): what a row says, the filters by type and by words,
// the dialog a row's Reconcile opens, and what is asked of the API (`api.py`: `GET /review/unreconciled`, its
// `types`, the mention and its similar ones, `POST .../reconcile`)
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
  useToasts,
} from "@pangloss/interface-core";
import type { ApiClient, ModelDefinition, ModelDefinitions, User } from "@pangloss/interface-core";
import { render } from "@solidjs/web";
import { flush, For } from "solid-js";
import { afterEach, expect, test, vi } from "vitest";
import type { Mention, Reconciled, SimilarMention } from "../api";

// (the address's search parameters, as a signal this test sets: the page reads them with `useSearchParams`, as
// `ReviewLists.test.tsx` does; what the page writes is kept, to be looked at)
const address = vi.hoisted(() => ({
  set: (_next: Record<string, string | undefined>, _options?: { replace?: boolean }) => {},
  reset: () => {},
  written: [] as { next: Record<string, string | undefined>; options?: { replace?: boolean } }[],
}));
vi.mock("@solidjs/router", async (original) => {
  const { createSignal } = await import("solid-js");
  const [params, setParams] = createSignal<Record<string, string | undefined>>({});
  address.set = (next) => setParams({ ...params(), ...next });
  address.reset = () => setParams({});
  const search = new Proxy({}, { get: (_target, key) => params()[key as string] });
  return {
    ...(await original<typeof import("@solidjs/router")>()),
    useSearchParams: () => [
      search,
      (next: Record<string, string | undefined>, options?: { replace?: boolean }) => {
        address.written.push({ next, options });
        address.set(next);
      },
    ],
    useNavigate: () => () => undefined,
  };
});

const { default: Reconciliations, MENTIONS_PAGE_SIZE } = await import("./Reconciliations");

const model = (name: string, kind: string) =>
  ({ name, kind, parent: null, abstract: false, concreteTypes: [name], fields: [], incoming: [] }) as unknown as ModelDefinition;
const DEFINITIONS = {
  models: {
    Person: model("Person", "Entity"),
    Place: model("Place", "Entity"),
    Letter: model("Letter", "Document"),
    Unreconciled: { ...model("Unreconciled", "Document"), interfaceMeta: { colour: "rose" } } as unknown as ModelDefinition,
  },
  enums: {},
} as unknown as ModelDefinitions;

const id = (n: number) => `0193b1a0-0000-7000-8000-${String(n).padStart(12, "0")}`;
const LETTER = { type: "Letter", id: id(100), label: "A letter" };
const KARL_ENTITY = { type: "Person", id: id(200), label: "Charlemagne" };

// (as `GET /review/unreconciled` sends them: `status.py`'s `Mention`, by its aliases)
const KARL: Mention = {
  id: id(1),
  label: "Karl",
  unreconciledType: "Person",
  uris: [],
  holder: LETTER,
  head: LETTER,
  assignedTo: "ann",
  known: [],
};
const AACHEN: Mention = {
  id: id(2),
  label: "Aachen",
  unreconciledType: "Place",
  uris: [],
  holder: { type: "Section", id: id(101), label: "First section" },
  head: LETTER,
  assignedTo: null,
  known: [],
};
// (another of the same label in another document: ticked in the dialog, reconciled in the background)
const KARL_AGAIN: SimilarMention = {
  ...KARL,
  id: id(3),
  holder: { type: "Letter", id: id(102), label: "Another letter" },
  head: { type: "Letter", id: id(102), label: "Another letter" },
  assignedTo: null,
  score: 1,
  exact: true,
  sameUri: false,
};

const page = (results: Mention[], count: number, at = 1) => ({
  results,
  count,
  page: at,
  pageSize: MENTIONS_PAGE_SIZE,
  nextPage: at * MENTIONS_PAGE_SIZE < count ? at + 1 : null,
  previousPage: at > 1 ? at - 1 : null,
});

const me = { username: "me", email: "m@example.org", fullName: null, admin: false } as User;

let dispose: (() => void) | undefined;
afterEach(() => {
  dispose?.();
  document.body.innerHTML = "";
  address.reset();
  address.written.length = 0;
  flush();
});

const settle = async () => {
  for (let n = 0; n < 6; n++) {
    await new Promise((resolve) => setTimeout(resolve, 0));
    flush();
  }
};

function ShownToasts() {
  const toasts = useToasts();
  return (
    <ul>
      <For each={toasts?.toasts() ?? []}>
        {(toast) => (
          <li data-testid="toast" data-tone={toast.tone}>
            {toast.message}
          </li>
        )}
      </For>
    </ul>
  );
}

interface Answers {
  /** A page of mentions, for what was asked */
  list?: (params: Record<string, unknown>) => unknown;
  /** One mention, by its id (`GET /review/unreconciled/{id}`) */
  mention?: (id: string) => unknown;
  similar?: SimilarMention[];
  reconcile?: (id: string, body: Record<string, unknown>) => unknown;
}

function show(answers: Answers = {}) {
  const list = answers.list ?? (() => page([KARL, AACHEN], 2));
  const get = vi.fn(async (path: string, params?: Record<string, unknown>) => {
    if (path === "/review/unreconciled") return list(params ?? {});
    if (path === "/review/unreconciled/types") return ["Person", "Place"];
    if (path === "/review/tasks/summary") return { documents: 0, reconciliations: 2, identifications: 0 };
    const similar = /^\/review\/unreconciled\/([^/]+)\/similar$/.exec(path);
    if (similar) return answers.similar ?? [];
    const one = /^\/review\/unreconciled\/([^/]+)$/.exec(path);
    if (one)
      return answers.mention
        ? answers.mention(decodeURIComponent(one[1]!))
        : { ...[KARL, AACHEN].find((each) => each.id === decodeURIComponent(one[1]!)), known: [KARL_ENTITY] };
    throw new Error(`not expected: GET ${path}`);
  });
  const post = vi.fn(async (path: string, body?: Record<string, unknown>) => {
    const reconcile = /^\/review\/unreconciled\/([^/]+)\/reconcile$/.exec(path);
    if (reconcile && answers.reconcile) return answers.reconcile(decodeURIComponent(reconcile[1]!), body ?? {});
    throw new Error(`not expected: POST ${path}`);
  });
  const api = { baseUrl: "/api", get, post } as unknown as ApiClient;
  const container = document.createElement("div");
  document.body.append(container);
  dispose = render(
    () => (
      <ComponentsProvider components={defaultComponents}>
        <SessionProvider user={() => me}>
          <LoginDialogProvider>
            <ModelsProvider definitions={DEFINITIONS}>
              <ApiProvider client={api}>
                <ToastsProvider>
                  <NavExpandedProvider>
                    <ConsoleMountProvider>
                      <Reconciliations />
                    </ConsoleMountProvider>
                  </NavExpandedProvider>
                  <ShownToasts />
                </ToastsProvider>
              </ApiProvider>
            </ModelsProvider>
          </LoginDialogProvider>
        </SessionProvider>
      </ComponentsProvider>
    ),
    container,
  );
  const calls = (wanted: string) => get.mock.calls.filter(([path]) => path === wanted);
  return {
    get,
    post,
    /** What the list was asked, each time */
    asked: () => calls("/review/unreconciled").map(([, params]) => params),
    counted: () => calls("/review/tasks/summary").length,
  };
}

const all = (testid: string, within: ParentNode = document.body) => [
  ...within.querySelectorAll<HTMLElement>(`[data-testid="${testid}"]`),
];
const one = (testid: string) => document.body.querySelector<HTMLElement>(`[data-testid="${testid}"]`);
const button = (name: string, within: ParentNode = document.body) =>
  [...within.querySelectorAll<HTMLButtonElement>("button")].find((each) => each.textContent?.trim() === name);
const toasts = () => all("toast").map((toast) => [toast.textContent, toast.dataset.tone]);
const everyone = { type: undefined, q: undefined, assigned_to: undefined, page: 1, page_size: 25 };

test("each mention is a row: its chip, the document it is in, to whom it is given, and a button to reconcile it", async () => {
  const { asked } = show();
  await settle();
  expect(document.body.querySelector("h1")?.textContent).toBe("Mentions to reconcile");
  expect(asked()).toEqual([everyone]);
  expect(one("reconciliations-count")?.textContent).toBe("Unreconciled: 2");
  const rows = all("reconciliations-row");
  expect(rows).toHaveLength(2);
  const [first, second] = rows as [HTMLElement, HTMLElement];
  const cells = (row: HTMLElement) => [...row.querySelectorAll("td")];
  // (the mention's two chips, "Unreconciled" and what it would be, then "in" and the chip of the document it is in)
  const chip = first.querySelector<HTMLElement>('[data-testid="mention-chip"]')!;
  expect([...chip.querySelectorAll<HTMLElement>("[data-type-info]")].map((node) => node.dataset.typeInfo)).toEqual([
    "Unreconciled",
    "Person",
  ]);
  expect(chip.textContent).toContain("Karl");
  const holder = [...cells(first)[0]!.querySelectorAll<HTMLAnchorElement>("a")].at(-1)!;
  expect(holder.getAttribute("href")).toBe(`/Letter/${LETTER.id}`);
  expect(holder.textContent).toContain("A letter");
  expect(cells(first)[0]!.textContent).toContain("in");
  expect(cells(first)[1]!.textContent).toBe("ann");
  // (the second is in a part of the document: that part is what it is in)
  expect([...cells(second)[0]!.querySelectorAll<HTMLAnchorElement>("a")].at(-1)!.getAttribute("href")).toBe(
    `/Section/${AACHEN.holder.id}`,
  );
  expect(cells(second)[1]!.textContent).toBe("");
  expect(all("reconciliations-choose").map((each) => each.textContent)).toEqual(["Reconcile", "Reconcile"]);
  expect(rows.map((row) => row.getAttribute("aria-selected"))).toEqual(["false", "false"]);
  expect(one("reconcile-dialog")).toBeNull();
});

test("with nothing to reconcile, the page says so and has no table", async () => {
  show({ list: () => page([], 0) });
  await settle();
  expect(one("reconciliations-count")?.textContent).toBe("Unreconciled: 0");
  expect(one("reconciliations")?.textContent).toContain("Nothing here");
  expect(document.body.querySelector("table")).toBeNull();
});

test("the menu of types has every type that may be left unreconciled, and choosing one asks for its mentions from the first page", async () => {
  address.set({ page: "2" });
  flush();
  const { asked } = show({ list: (params) => page([KARL], 30, Number(params.page)) });
  await settle();
  expect(asked()).toEqual([{ ...everyone, page: 2 }]);
  const menu = document.body.querySelector<HTMLElement>('[role="combobox"][aria-label="Type"]')!;
  expect(menu.textContent).toContain("All types");
  menu.click();
  await settle();
  const options = [...document.body.querySelectorAll<HTMLElement>('[role="option"]')];
  expect(options.map((option) => option.textContent)).toEqual(["All types", "Person", "Place"]);
  options[1]!.click();
  await settle();
  expect(address.written.at(-1)).toEqual({ next: { type: "Person", page: undefined }, options: undefined });
  expect(asked().at(-1)).toEqual({ ...everyone, type: "Person" });
  // (and back to all of them: no type in the address)
  document.body.querySelector<HTMLElement>('[role="combobox"][aria-label="Type"]')!.click();
  await settle();
  [...document.body.querySelectorAll<HTMLElement>('[role="option"]')][0]!.click();
  await settle();
  expect(address.written.at(-1)!.next).toEqual({ type: undefined, page: undefined });
  expect(asked().at(-1)).toEqual(everyone);
});

test("the words typed in the search are asked for a moment after the last key, or at once on Enter, replacing the address", async () => {
  const { asked } = show();
  await settle();
  const box = one("reconciliations-search") as HTMLInputElement;
  expect(box.getAttribute("aria-label")).toBe("Search the mentions");
  expect(box.value).toBe("");
  box.value = "Ka";
  box.dispatchEvent(new InputEvent("input", { bubbles: true }));
  box.value = "Karl ";
  box.dispatchEvent(new InputEvent("input", { bubbles: true }));
  await settle();
  // (nothing yet: it waits for the typing to stop)
  expect(asked()).toEqual([everyone]);
  await vi.waitFor(() => expect(asked().at(-1)).toEqual({ ...everyone, q: "Karl" }));
  expect(asked()).toHaveLength(2);
  expect(address.written.at(-1)).toEqual({ next: { q: "Karl", page: undefined }, options: { replace: true } });
  box.value = "";
  box.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
  await settle();
  expect(asked().at(-1)).toEqual(everyone);
});

test("the search box starts with the words in the address", async () => {
  address.set({ q: "Aachen" });
  flush();
  const { asked } = show();
  await settle();
  expect((one("reconciliations-search") as HTMLInputElement).value).toBe("Aachen");
  expect(asked()).toEqual([{ ...everyone, q: "Aachen" }]);
});

test("Reconcile opens the dialog with that mention; reconciling it there closes it and reads the list again, and again later for those done in the background", async () => {
  const reconciled: Reconciled = {
    id: KARL.id,
    entity: KARL_ENTITY,
    head: LETTER,
    urisAdded: [],
    urisTaken: [],
    queued: 1,
  };
  const reconcile = vi.fn(async () => reconciled);
  const { get, post, asked, counted } = show({ similar: [KARL_AGAIN], reconcile });
  await settle();
  expect(counted()).toBe(1);
  all("reconciliations-choose")[0]!.click();
  await vi.waitFor(() => expect(one("reconcile-panel")).not.toBeNull());
  await settle();
  // (the row chosen is marked, and its button is the primary one)
  expect(all("reconciliations-row").map((row) => row.getAttribute("aria-selected"))).toEqual(["true", "false"]);
  // (the mention as it is saved, and those like it, are read for the dialog)
  expect(get).toHaveBeenCalledWith(`/review/unreconciled/${KARL.id}`);
  expect(get).toHaveBeenCalledWith(`/review/unreconciled/${KARL.id}/similar`);
  // (its URI's entity is put forward; the other Karl, the same label, is ticked)
  expect(one("reconcile-chosen")?.textContent).toContain("Charlemagne");
  expect(all("reconcile-similar-row")).toHaveLength(1);
  const submit = one("reconcile-submit") as HTMLButtonElement;
  expect(submit.disabled).toBe(false);
  submit.click();
  await settle();
  expect(post).toHaveBeenCalledWith(`/review/unreconciled/${KARL.id}/reconcile`, {
    entity: { type: "Person", id: KARL_ENTITY.id },
    also: [KARL_AGAIN.id],
    inForm: false,
    suggestions: [],
  });
  expect(toasts()).toEqual([["Reconciled with Charlemagne; 1 more in the background", "success"]]);
  // (the dialog is closed, no row is chosen, and the list and the counts of the tabs are read again)
  await vi.waitFor(() => expect(one("reconcile-dialog")).toBeNull());
  expect(all("reconciliations-row").map((row) => row.getAttribute("aria-selected"))).toEqual(["false", "false"]);
  expect(asked()).toHaveLength(2);
  expect(counted()).toBe(2);
  // (once more when what was done in the background is likely done)
  await vi.waitFor(() => expect(asked()).toHaveLength(3), { timeout: 3000 });
  expect(counted()).toBe(3);
});

test("a reconciliation with nothing in the background reads the list again once only", async () => {
  const { asked } = show({
    reconcile: async () => ({ id: AACHEN.id, entity: KARL_ENTITY, head: LETTER, urisAdded: [], urisTaken: [], queued: 0 }),
  });
  await settle();
  all("reconciliations-choose")[1]!.click();
  await vi.waitFor(() => expect(one("reconcile-submit")).not.toBeNull());
  await settle();
  (one("reconcile-submit") as HTMLButtonElement).click();
  await vi.waitFor(() => expect(one("reconcile-dialog")).toBeNull());
  expect(asked()).toHaveLength(2);
  expect(toasts()).toEqual([["Reconciled with Charlemagne", "success"]]);
  await new Promise((resolve) => setTimeout(resolve, 2300));
  expect(asked()).toHaveLength(2);
});

test("Cancel closes the dialog and reads nothing again", async () => {
  const { asked, post } = show();
  await settle();
  all("reconciliations-choose")[0]!.click();
  await vi.waitFor(() => expect(one("reconcile-panel")).not.toBeNull());
  await settle();
  button("Cancel", one("reconcile-panel")!)!.click();
  await settle();
  expect(one("reconcile-dialog")).toBeNull();
  expect(all("reconciliations-row").map((row) => row.getAttribute("aria-selected"))).toEqual(["false", "false"]);
  expect(asked()).toHaveLength(1);
  expect(post).not.toHaveBeenCalled();
});

test("a mention reconciled meanwhile (the API has it no more) is said to be so in the dialog", async () => {
  show({
    mention: () => Promise.reject(new ApiError(404, "There is no such unreconciled mention or identification")),
  });
  await settle();
  all("reconciliations-choose")[0]!.click();
  await vi.waitFor(() => expect(one("reconcile-not-saved")).not.toBeNull());
  expect(one("reconcile-not-saved")?.textContent).toBe(
    "This is not in the saved document (any more). Save the document first.",
  );
  expect(one("reconcile-panel")).toBeNull();
});

test("a reconciliation the API refuses is said in a toast; the dialog stays open and the list is not read again", async () => {
  const said = vi.spyOn(console, "error").mockImplementation(() => {});
  const { asked } = show({
    reconcile: () => Promise.reject(new ApiError(422, "Person is not a type this mention may be")),
  });
  await settle();
  all("reconciliations-choose")[0]!.click();
  await vi.waitFor(() => expect(one("reconcile-submit")).not.toBeNull());
  await settle();
  (one("reconcile-submit") as HTMLButtonElement).click();
  await settle();
  expect(toasts()).toEqual([["Not reconciled: Person is not a type this mention may be", "error"]]);
  expect(one("reconcile-dialog")).not.toBeNull();
  expect((one("reconcile-submit") as HTMLButtonElement).disabled).toBe(false);
  expect(asked()).toHaveLength(1);
  expect(said).toHaveBeenCalled();
  said.mockRestore();
});

test("what the API refuses of the list is said in place of the table", async () => {
  show({ list: () => Promise.reject(new ApiError(403, "Only an admin can see the tasks of someone else")) });
  await settle();
  expect(document.body.querySelector('[role="alert"]')?.textContent).toBe("You are not allowed to do this.");
  expect(one("reconciliations")).toBeNull();
});
