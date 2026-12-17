// @vitest-environment happy-dom
import { flush } from "solid-js";
import { render } from "@solidjs/web";
import { afterEach, expect, test } from "vitest";
import type { ApiClient } from "../../api";
import { ApiProvider, ComponentsProvider, ModelsProvider } from "../../context";
import { compileSearch } from "../../schema";
import type { NodeSearch } from "../../schema";
import type { ComponentMap, ModelDefinition, ModelDefinitions } from "../../types";
import { ReferenceChip } from "../ReferenceChip";
import { SearchFields } from "./SearchFields";
import type { SearchFieldsControl } from "./SearchFields";

const model = (name: string, kind: string) =>
  ({ name, kind, parent: null, abstract: false, concreteTypes: [name], fields: [], incoming: [], interfaceMeta: null }) as unknown as ModelDefinition;

// (a Letter has a year and a sender, and can be ordered by its year)
const definitions = {
  models: { Letter: model("Letter", "Document"), Person: model("Person", "Entity"), Certainty: model("Certainty", "EdgeModel") },
  enums: {},
  searchPatterns: {
    Letter: {
      kind: "document",
      fields: {
        year: { operators: "compare", value: { type: "int" } },
        // (its edge has a certainty: `ViaEdge[Person, Certainty]`)
        sender: { operators: "relation", targets: ["Person"], edges: ["Certainty"] },
      },
      orderBy: ["label", "year"],
    },
    Person: { kind: "entity", fields: {}, orderBy: [] },
  },
  edgePatterns: { Certainty: { fields: { level: { operators: "compare", value: { type: "int" } } } } },
} as unknown as ModelDefinitions;

const client = {
  baseUrl: "/api",
  get: async () => ({ results: [], count: 0 }),
  post: async () => ({ types: {} }),
} as unknown as ApiClient;

const settle = (ms = 0) => new Promise((resolve) => setTimeout(resolve, ms));
let dispose: (() => void) | undefined;
afterEach(() => {
  dispose?.();
  document.body.innerHTML = "";
});

function show(props: { initial?: NodeSearch; order?: boolean; invalid?: string[]; definitions?: ModelDefinitions } = {}) {
  const said: NodeSearch[] = [];
  const held: { control?: SearchFieldsControl } = {};
  const container = document.createElement("div");
  document.body.append(container);
  dispose = render(
    () => (
      <ComponentsProvider components={{ ReferenceChip } as unknown as ComponentMap}>
        <ModelsProvider definitions={props.definitions ?? definitions}>
          <ApiProvider client={client}>
            <SearchFields
              type="Letter"
              initial={props.initial}
              order={props.order}
              invalid={props.invalid}
              onChange={(form) => said.push(form)}
              control={(control) => (held.control = control)}
            />
          </ApiProvider>
        </ModelsProvider>
      </ComponentsProvider>
    ),
    container,
  );
  return { said, held };
}

const byLabel = <T extends HTMLElement>(label: string) => document.body.querySelector<T>(`[aria-label="${label}"]`)!;
const click = (element: Element | null | undefined) => {
  (element as HTMLElement).dispatchEvent(new MouseEvent("click", { bubbles: true }));
  flush();
};
const type = (label: string, text: string) => {
  const input = byLabel<HTMLInputElement>(label);
  input.value = text;
  input.dispatchEvent(new InputEvent("input", { bubbles: true }));
  flush();
};
const addMenu = () => document.body.querySelector<HTMLElement>('[role="combobox"][aria-label="Add a filter"]')!;
const options = () => {
  const menu = addMenu();
  if (menu.getAttribute("aria-expanded") !== "true") click(menu);
  return [...document.getElementById(menu.getAttribute("aria-controls")!)!.querySelectorAll<HTMLElement>('[role="option"]')];
};
const offered = () => {
  const texts = options().map((option) => option.textContent);
  click(addMenu());
  return texts;
};
const add = (name: string) => click(options().find((option) => option.dataset.value!.endsWith(`:${name}`)));
const names = () => [...document.body.querySelectorAll("dt:not(.sr-only)")].map((dt) => dt.textContent);

test("the fields of a type, with nothing round them: no panel, no saved searches, no Clear or Close", () => {
  show();
  expect(document.body.querySelector("section")).toBeNull();
  expect([...document.body.querySelectorAll("button")].map((b) => b.textContent?.trim())).not.toContain("Clear");
  expect(offered()).toEqual(["Label", "year", "sender", "Mentions", "Contains", "Any of", "Order by"]);
});

test("with order={false} no Order by is offered", () => {
  show({ order: false });
  expect(offered()).toEqual(["Label", "year", "sender", "Mentions", "Contains", "Any of"]);
});

test("a change is said a moment later as the form, which compiles to the pattern; Enter says it at once", async () => {
  const { said } = show({ order: false });
  add("year");
  type("year", "1500");
  expect(said).toHaveLength(0);
  await settle(300);
  expect(compileSearch(said.at(-1))).toEqual({ year: { eq: 1500 } });
  type("year", "1600");
  byLabel("year").dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
  expect(compileSearch(said.at(-1))).toEqual({ year: { eq: 1600 } });
});

test("what it is given to start with is shown, and a holder can read and replace it", async () => {
  const initial: NodeSearch = { type: "Letter", fields: { year: { op: "gt", value: 1600 } } };
  const { said, held } = show({ initial });
  expect(names()).toEqual(["year"]);
  expect(byLabel<HTMLInputElement>("year").value).toBe("1600");
  expect(held.control!.current()).toEqual(initial);
  held.control!.replace({ type: "Letter" });
  flush();
  expect(names()).toEqual([]);
  expect(said.at(-1)).toEqual({ type: "Letter" });
});

test("the rows of the fields of the root it is told are wrong are red; the others are not", () => {
  show({
    initial: { type: "Letter", fields: { year: { op: "gt", value: 1600 }, label: { op: "contains", value: "To" } } },
    invalid: ["year"],
  });
  expect(names()).toEqual(["year", "Label"]);
  const rows = [...document.body.querySelectorAll<HTMLElement>("[data-invalid]")];
  expect(rows.map((row) => row.querySelector("dt")?.textContent)).toEqual(["year"]);
  expect(rows[0]!.querySelector("dt")!.classList.contains("text-red-800")).toBe(true);
  const label = [...document.body.querySelectorAll("dt")].find((dt) => dt.textContent === "Label")!;
  expect(label.classList.contains("text-red-800")).toBe(false);
});

// (a menu of the form by its name, and its options)
const menuOptions = (label: string) => {
  const menu = document.body.querySelector<HTMLElement>(`[role="combobox"][aria-label="${label}"]`)!;
  if (menu.getAttribute("aria-expanded") !== "true") click(menu);
  return [...document.getElementById(menu.getAttribute("aria-controls")!)!.querySelectorAll<HTMLElement>('[role="option"]')];
};

test("a relation whose way has an edge model offers conditions on the edge's fields: a `via`", async () => {
  const { said } = show({ order: false });
  add("sender");
  const edges = menuOptions("Add a condition on the relation itself, for sender");
  expect(edges.map((option) => option.textContent)).toEqual(["Certainty"]);
  click(edges[0]);
  const box = document.body.querySelector<HTMLElement>('[data-search-node="Certainty"]')!;
  expect(box).not.toBeNull();
  // (the edge's own fields, and nothing else: no label, no group of alternatives)
  const inner = box.querySelector<HTMLElement>('[role="combobox"][aria-label="Add a filter"]')!;
  click(inner);
  const fields = [...document.getElementById(inner.getAttribute("aria-controls")!)!.querySelectorAll<HTMLElement>('[role="option"]')];
  expect(fields.map((option) => option.textContent)).toEqual(["level"]);
  click(fields[0]);
  type("level", "3");
  await settle(300);
  // (alone: a relation by such a way)
  expect(compileSearch(said.at(-1))).toEqual({ sender: { via: [{ type: "Certainty", where: { level: { eq: 3 } } }] } });
  // (has none: of any way, so the edge is not asked)
  click(menuOptions("Condition on sender").find((option) => option.dataset.value === "missing"));
  expect(document.body.querySelector('[data-search-node="Certainty"]')).toBeNull();
  await settle(300);
  expect(compileSearch(said.at(-1))).toEqual({ sender: { exists: false } });
});

test("the menu of edges offers the edge models below the one on the way, with their own fields", async () => {
  const withFiner = {
    ...definitions,
    models: { ...definitions.models, FirmCertainty: { ...model("FirmCertainty", "EdgeModel"), parent: "Certainty" } },
    edgePatterns: {
      ...definitions.edgePatterns,
      FirmCertainty: {
        fields: { level: { operators: "compare", value: { type: "int" } }, note: { operators: "text", value: { type: "str" } } },
      },
    },
  } as unknown as ModelDefinitions;
  const { said } = show({ order: false, definitions: withFiner });
  add("sender");
  const edges = menuOptions("Add a condition on the relation itself, for sender");
  expect(edges.map((option) => option.textContent)).toEqual(["Certainty", "FirmCertainty"]);
  click(edges[1]);
  const box = document.body.querySelector<HTMLElement>('[data-search-node="FirmCertainty"]')!;
  expect(box).not.toBeNull();
  const inner = box.querySelector<HTMLElement>('[role="combobox"][aria-label="Add a filter"]')!;
  click(inner);
  const fields = [...document.getElementById(inner.getAttribute("aria-controls")!)!.querySelectorAll<HTMLElement>('[role="option"]')];
  expect(fields.map((option) => option.textContent)).toEqual(["level", "note"]);
  click(fields[1]);
  type("note", "sure");
  await settle(300);
  expect(compileSearch(said.at(-1))).toEqual({ sender: { via: [{ type: "FirmCertainty", where: { note: { contains: "sure" } } }] } });
});

test("a form with a `via` is shown with its edges, which can be taken out", async () => {
  const initial: NodeSearch = {
    type: "Letter",
    fields: { sender: { op: "exists", via: [{ type: "Certainty", fields: { level: { op: "gte", value: 2 } } }] } },
  };
  const { said } = show({ initial });
  expect(byLabel<HTMLInputElement>("level").value).toBe("2");
  click(byLabel("Remove Certainty"));
  expect(document.body.querySelector('[data-search-node="Certainty"]')).toBeNull();
  await settle(300);
  expect(compileSearch(said.at(-1))).toEqual({ sender: { exists: true } });
});

test("an entity picked can be widened by what an installed app offers for its class, and the search says so", async () => {
  const smith = { type: "Person", id: "p1", label: "Smith" };
  const initial: NodeSearch = { type: "Letter", fields: { sender: { op: "any", entities: [smith] } } };
  // (no app offers anything for a Person: no toggle)
  show({ initial });
  expect(document.body.querySelector("[data-widen]")).toBeNull();
  dispose?.();
  dispose = undefined;
  document.body.innerHTML = "";

  // (`$same_as`, as `pangloss-library` offers it for a class a claim of identity can name)
  const widened = {
    ...definitions,
    searchPatterns: { ...definitions.searchPatterns, Person: { kind: "entity", fields: {}, orderBy: [], widens: ["$same_as"] } },
  } as unknown as ModelDefinitions;
  const { said } = show({ initial, definitions: widened });
  const toggle = () => document.body.querySelector<HTMLButtonElement>('[data-widen="$same_as"]')!;
  // (named by its app's words, which a test has none of: the key in words)
  expect(toggle().textContent).toBe("Same as");
  expect(toggle().getAttribute("aria-pressed")).toBe("false");
  click(toggle());
  expect(toggle().getAttribute("aria-pressed")).toBe("true");
  await settle(300);
  expect(compileSearch(said.at(-1))).toEqual({ sender: { where: { $same_as: "p1" } } });
  // (and off again: the entity alone)
  click(toggle());
  await settle(300);
  expect(compileSearch(said.at(-1))).toEqual({ sender: { is_any: ["p1"] } });
});
