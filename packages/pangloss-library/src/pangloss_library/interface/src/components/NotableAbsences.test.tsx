// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from "vitest";
import { render } from "@solidjs/web";
import { flush, Loading } from "solid-js";
import type { JSX } from "@solidjs/web";
import { ApiProvider, ComponentsProvider, ModelsProvider, ReferenceChip, SessionProvider } from "@pangloss/interface-core";
import type { ApiClient, ComponentMap, ModelDefinition, ModelDefinitions } from "@pangloss/interface-core";
import type { Absence, Absences, Cited } from "../expectations";
import NotableAbsences from "./NotableAbsences";

const person = { name: "Person", kind: "Entity", fields: [], incoming: [] } as unknown as ModelDefinition;
const factoid = { name: "Factoid", kind: "Document", fields: [], incoming: [] } as unknown as ModelDefinition;
const negative = {
  name: "NegativeExpectation",
  kind: "Document",
  fields: [],
  incoming: [],
  extras: { expectation: true },
} as unknown as ModelDefinition;
const withExpectations = { models: { Person: person, Factoid: factoid, NegativeExpectation: negative }, enums: {} };
const without = { models: { Person: person, Factoid: factoid }, enums: {} };

const path = [
  { kind: "document", type: "Factoid", id: "f1", field: "statements" },
  { kind: "space", type: "Negative", id: "n1", field: "contents" },
];

const statement = (id: string, changes: Partial<Cited> = {}): Cited => ({
  id,
  type: "Battle",
  label: `Statement ${id}`,
  path,
  state: "there",
  changedSinceCited: false,
  ...changes,
});

const absence = (id: string, changes: Partial<Absence> = {}): Absence => ({
  statement: statement(id),
  howExpected: "expected",
  judged: false,
  expectation: null,
  others: [],
  ...changes,
});

const answer = (absences: Absence[], changes: Partial<Absences> = {}): Absences => ({
  entity: { id: "p1", type: "Person", label: "Ann" },
  absences,
  considered: absences.length,
  notConsidered: 0,
  ...changes,
});

let roots: HTMLElement[] = [];
afterEach(() => {
  for (const root of roots) root.remove();
  roots = [];
});

const tick = () => new Promise((resolve) => setTimeout(resolve, 0));

async function settle() {
  for (let n = 0; n < 6; n++) {
    await tick();
    flush();
  }
}

function show(read: () => Promise<Absences>, options: { model?: ModelDefinition; definitions?: object } = {}) {
  const get = vi.fn((_path: string) => read());
  const api = { get } as unknown as ApiClient;
  const root = document.createElement("div");
  document.body.append(root);
  roots.push(root);
  const definitions = (options.definitions ?? withExpectations) as unknown as ModelDefinitions;
  const Providers = (props: { children: JSX.Element }) => (
    <SessionProvider user={() => undefined as never}>
      <ApiProvider client={api}>
        <ComponentsProvider components={{ ReferenceChip } as ComponentMap}>
          <ModelsProvider definitions={definitions}>{props.children}</ModelsProvider>
        </ComponentsProvider>
      </ApiProvider>
    </SessionProvider>
  );
  render(
    () => (
      <Providers>
        <Loading fallback={null}>
          <NotableAbsences type="Person" id="p1" item={{ id: "p1", type: "Person" }} model={options.model ?? person} />
        </Loading>
      </Providers>
    ),
    root,
  );
  flush();
  return { root, get };
}

const rows = (root: HTMLElement) => [...root.querySelectorAll<HTMLElement>('[data-testid="absence"]')];

describe("NotableAbsences", () => {
  it("asks nothing of a document's page, nor in a project with no class of expectation", async () => {
    for (const options of [{ model: factoid }, { definitions: without }]) {
      const { root, get } = show(async () => answer([absence("s1")]), options);
      await settle();
      expect(get).not.toHaveBeenCalled();
      expect(root.textContent).toBe("");
    }
  });

  it("shows nothing where there is no absence, or the route fails", async () => {
    for (const read of [async () => answer([]), async () => Promise.reject(new Error("down"))]) {
      const { root, get } = show(read);
      await settle();
      expect(get).toHaveBeenCalledWith("/absences/p1");
      expect(root.querySelector('[data-testid="absences-section"]')).toBeNull();
    }
  });

  it("lists each: the statement as a chip, its step, whose it is, and the others it names as chips", async () => {
    const { root } = show(async () =>
      answer([
        absence("s1", { others: [{ id: "g1", type: "Group", label: "The army" }] }),
        absence("s2", {
          howExpected: "likely",
          judged: true,
          expectation: { id: "x1", type: "NegativeExpectation", label: "Judged" },
        }),
      ]),
    );
    await settle();
    expect(root.querySelector('[data-testid="absences-section"] h2')?.textContent).toBe("Expected, and not there");
    const [first, second] = rows(root);
    expect(rows(root).map((row) => row.dataset.id)).toEqual(["s1", "s2"]);
    expect(first.querySelector('[data-testid="absence-statement"] a[href="/Battle/s1"]')?.textContent).toContain("Statement s1");
    expect(first.querySelector<HTMLElement>('[data-testid="expectation-how"]')?.dataset.how).toBe("expected");
    expect(first.querySelector('[data-testid="absence-whose"]')?.textContent).toBe("suggested");
    expect(first.querySelector('[data-testid="absence-others"] a[href="/Group/g1"]')?.textContent).toContain("The army");
    expect(second.dataset.judged).toBe("true");
    expect(second.querySelector('[data-testid="absence-whose"]')?.textContent).toBe("judged");
    expect(second.querySelector<HTMLElement>('[data-testid="expectation-how"]')?.dataset.how).toBe("likely");
    expect(second.querySelector('[data-testid="absence-others"]')).toBeNull();
    expect(root.querySelector('[data-testid="absences-more"]')).toBeNull();
  });

  it("says a statement the reader may not see is so, with no link, and how many were not looked at", async () => {
    const { root } = show(async () =>
      answer([absence("s1", { statement: statement("s1", { state: "hidden", label: null, path: [] }) })], {
        considered: 50,
        notConsidered: 7,
      }),
    );
    await settle();
    const [row] = rows(root);
    expect(row.querySelector("a")).toBeNull();
    expect(row.textContent).toContain("Something in a document that is not yet published");
    expect(root.querySelector('[data-testid="absences-more"]')?.textContent).toBe(
      "7 more statements that deny something of this were not looked at",
    );
  });

  it("names a statement or an entity with no label by its class (`useItemName`), never by nothing", async () => {
    const { root } = show(async () =>
      answer([
        absence("s1", {
          statement: statement("s1", { state: "removed", label: "" }),
          others: [{ id: "g1", type: "Group", label: null }],
        }),
      ]),
    );
    await settle();
    const [row] = rows(root);
    // (the chip's label, not its type, which the chip says anyway)
    const labelOf = (chip: string) => row.querySelector(`${chip} span.truncate`)?.textContent;
    expect(labelOf('[data-testid="absence-statement"]')).toBe("Battle");
    expect(labelOf('[data-testid="absence-others"] a[href="/Group/g1"]')).toBe("Group");
  });
});
