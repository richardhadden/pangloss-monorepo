// @vitest-environment happy-dom
import { ApiProvider, ComponentsProvider, ErrorMessage, ModelsProvider, NavExpandedProvider, SessionProvider } from "@pangloss/interface-core";
import type { ApiClient, ComponentMap, ListPageProps, ModelDefinition, ModelDefinitions } from "@pangloss/interface-core";
import { render } from "@solidjs/web";
import { afterEach, expect, test, vi } from "vitest";
import NoteList, { NOTES_PAGE } from "./NoteList";

const NOTES: Record<string, Record<string, unknown>> = {
  n1: {
    type: "ResearchNote",
    id: "n1",
    label: "Grimoald's oath",
    text: "The oath is told only by the Lorsch annals.\n\nThe Royal Frankish Annals are silent.",
    about: [{ type: "Person", id: "p1", label: "Grimoald" }],
    cites: [{ type: "AtPage", id: "a1", page: "12" }],
  },
  n2: { type: "ResearchNote", id: "n2", label: null, text: "To check.", about: [], cites: [] },
  n3: { type: "ResearchNote", id: "n3", label: null, text: "", about: [], cites: [] },
};

const settle = async () => {
  for (let i = 0; i < 5; i++) await new Promise((resolve) => setTimeout(resolve));
};

let dispose: (() => void) | undefined;
afterEach(() => {
  dispose?.();
  document.body.innerHTML = "";
});

function client(count = 3): ApiClient {
  return {
    baseUrl: "/api",
    get: vi.fn(async (path: string) => {
      if (path === "/ResearchNote")
        return { count, page: 1, results: Object.values(NOTES).map(({ type, id, label }) => ({ type, id, label })) };
      return NOTES[path.split("/").pop()!];
    }) as never,
    post: vi.fn() as never,
    put: vi.fn() as never,
    patch: vi.fn() as never,
    postForm: vi.fn() as never,
    delete: vi.fn() as never,
  };
}

// (the chip and the console as plain elements: what they are given is what is tested)
const components = {
  ErrorMessage,
  ReferenceChip: (props: { type: string; label: string; href?: string }) => (
    <a data-chip={props.type} href={props.href}>
      {props.label}
    </a>
  ),
  Console: (props: { type: string; count?: number }) => <div data-testid="console">{`${props.type} ${props.count}`}</div>,
} as unknown as ComponentMap;

async function show(api: ApiClient) {
  const host = document.createElement("div");
  document.body.append(host);
  const props: ListPageProps = {
    type: "ResearchNote",
    model: { name: "ResearchNote" } as unknown as ModelDefinition,
    search: { query: "", deep: false },
    onSearch: () => {},
  };
  dispose = render(
    () => (
      <ModelsProvider definitions={{ models: {}, enums: {} } as unknown as ModelDefinitions}>
        <SessionProvider user={() => undefined}>
          <ComponentsProvider components={components}>
            <ApiProvider client={api}>
              <NavExpandedProvider>
                <NoteList {...props} />
              </NavExpandedProvider>
            </ApiProvider>
          </ComponentsProvider>
        </SessionProvider>
      </ModelsProvider>
    ),
    host,
  );
  await settle();
  return host;
}

test("each note of the page is a card: its chip, what it is about, the start of its text, how many places it cites", async () => {
  const api = client();
  const host = await show(api);
  const cards = host.querySelectorAll('[data-testid="note-card"]');
  expect(cards).toHaveLength(3);
  const chips = [...cards[0]!.querySelectorAll("[data-chip]")].map((chip) => [
    chip.getAttribute("data-chip"),
    chip.textContent,
    chip.getAttribute("href"),
  ]);
  expect(chips).toEqual([
    ["ResearchNote", "Grimoald's oath", "/ResearchNote/n1"],
    ["Person", "Grimoald", "/Person/p1"],
  ]);
  expect(cards[0]!.textContent).toContain("The oath is told only by the Lorsch annals. The Royal Frankish Annals are silent.");
  expect(cards[0]!.textContent).toContain("Places cited: 1");
  // (a note needs no label: one without is named by the start of its text, which is then not said again)
  expect(cards[1]!.querySelector("[data-chip]")!.textContent).toBe("To check.");
  expect(cards[1]!.textContent).toBe("To check.");
  expect(cards[2]!.querySelector("[data-chip]")!.textContent).toBe("Untitled note");
  expect(host.querySelector('[data-testid="console"]')!.textContent).toBe("ResearchNote 3");
  // (the list a page at a time, and each note of it read whole, without what refers to it)
  expect(api.get).toHaveBeenCalledWith("/ResearchNote", expect.objectContaining({ page: 1, page_size: NOTES_PAGE }));
  expect(api.get).toHaveBeenCalledWith("/ResearchNote/n1", { incoming_limit: 0, extras: false });
});

test("a list of more than a page has a pager", async () => {
  const host = await show(client(NOTES_PAGE * 2 + 1));
  expect(host.textContent).toContain("Page 1 of 3");
});
