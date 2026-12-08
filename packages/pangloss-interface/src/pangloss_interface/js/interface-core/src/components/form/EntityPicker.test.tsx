// @vitest-environment happy-dom
import { createSignal } from "solid-js";
import { render } from "@solidjs/web";
import { afterEach, expect, test } from "vitest";
import type { ApiClient, Summary } from "../../api";
import { ApiProvider, ModelsProvider } from "../../context";
import type { ModelDefinition, ModelDefinitions } from "../../types";
import { EntityPicker } from "./EntityPicker";

const definitions = {
  models: { Person: { name: "Person", kind: "Entity", parent: null, abstract: false, fields: [] } as unknown as ModelDefinition },
  enums: {},
} as unknown as ModelDefinitions;

const person = (id: string, label: string): Summary => ({ id, type: "Person", label }) as Summary;

// A client whose searches are answered when the test says (`answer`), or fail (`fail`), each by its words
function slowClient() {
  const waiting = new Map<string, { resolve: (value: unknown) => void; reject: (error: unknown) => void }>();
  const asked: string[] = [];
  const client = {
    baseUrl: "/api",
    get: (path: string, params?: Record<string, unknown>) => {
      const q = params?.q as string | undefined;
      // (the most used, asked for as the box is drawn: none)
      if (path !== "/autocomplete" || q === undefined) return Promise.resolve({ results: [], count: 0 });
      asked.push(q);
      return new Promise((resolve, reject) => waiting.set(q, { resolve, reject }));
    },
  } as unknown as ApiClient;
  return {
    client,
    asked,
    answer: (q: string, results: Summary[]) => waiting.get(q)!.resolve({ results, count: results.length }),
    fail: (q: string) => waiting.get(q)!.reject(new Error("down")),
  };
}

const settle = (ms = 0) => new Promise((resolve) => setTimeout(resolve, ms));
let dispose: (() => void) | undefined;
afterEach(() => {
  dispose?.();
  document.body.innerHTML = "";
  localStorage.clear();
});

function show(client: ApiClient, picked: Summary[] = [], exclude?: string[]) {
  const container = document.createElement("div");
  document.body.append(container);
  dispose = render(
    () => (
      <ApiProvider client={client}>
        <ModelsProvider definitions={definitions}>
          <EntityPicker types={["Person"]} onPick={(entity) => picked.push(entity)} exclude={exclude} />
        </ModelsProvider>
      </ApiProvider>
    ),
    container,
  );
  return container.querySelector<HTMLInputElement>('[role="combobox"]')!;
}

function type(box: HTMLInputElement, text: string) {
  box.value = text;
  box.dispatchEvent(new InputEvent("input", { bubbles: true }));
}

const options = () => [...document.body.querySelectorAll('[role="option"]')].map((option) => option.textContent);
const spinning = () => document.body.querySelector(".animate-spin") !== null;

test("a search is made a moment after the last key, with a spinner until it is answered", async () => {
  const api = slowClient();
  const box = show(api.client);
  await settle();
  box.dispatchEvent(new FocusEvent("focus"));
  type(box, "al");
  type(box, "ali");
  await settle(300);
  expect(api.asked).toEqual(["ali"]);
  expect(spinning()).toBe(true);
  api.answer("ali", [person("p1", "Alice")]);
  await settle();
  expect(spinning()).toBe(false);
  expect(options()).toEqual(["PersonAlice"]);
});

test("an answer for words that have been typed over is not shown", async () => {
  const api = slowClient();
  const box = show(api.client);
  await settle();
  box.dispatchEvent(new FocusEvent("focus"));
  type(box, "al");
  await settle(300);
  type(box, "bo");
  await settle(300);
  expect(api.asked).toEqual(["al", "bo"]);
  api.answer("bo", [person("p2", "Bob")]);
  await settle();
  expect(options()).toEqual(["PersonBob"]);
  // (the older answer comes last, and is not shown)
  api.answer("al", [person("p1", "Alice")]);
  await settle();
  expect(options()).toEqual(["PersonBob"]);
  expect(spinning()).toBe(false);
});

test("what is typed is not held up by a search being answered", async () => {
  const api = slowClient();
  const box = show(api.client);
  await settle();
  box.dispatchEvent(new FocusEvent("focus"));
  type(box, "ali");
  await settle(300);
  type(box, "alic");
  await settle();
  expect(box.value).toBe("alic");
  // (no match is shown for words that have not been answered: Alice's answer was for "ali")
  api.answer("ali", [person("p1", "Alice")]);
  await settle();
  expect(box.value).toBe("alic");
  expect(options()).toEqual([]);
  expect(document.body.textContent).not.toContain("Nothing found");
});

test("nothing found is said once the search has answered", async () => {
  const api = slowClient();
  const box = show(api.client);
  await settle();
  box.dispatchEvent(new FocusEvent("focus"));
  type(box, "zz");
  await settle(300);
  expect(document.body.textContent).not.toContain("Nothing found");
  api.answer("zz", []);
  await settle();
  expect(document.body.textContent).toContain("Nothing found");
});

test("a search that fails says so, and the same words typed again are asked again", async () => {
  const api = slowClient();
  const picked: Summary[] = [];
  const box = show(api.client, picked);
  await settle();
  box.dispatchEvent(new FocusEvent("focus"));
  type(box, "ali");
  await settle(300);
  api.fail("ali");
  await settle();
  expect(document.body.querySelector('[role="alert"]')?.textContent).toBe("The search failed");
  expect(spinning()).toBe(false);
  type(box, "ali");
  await settle(300);
  expect(api.asked).toEqual(["ali", "ali"]);
  api.answer("ali", [person("p1", "Alice")]);
  await settle();
  expect(document.body.querySelector('[role="alert"]')).toBeNull();
  (document.body.querySelector('[role="option"]') as HTMLElement).click();
  await settle();
  expect(picked).toEqual([person("p1", "Alice")]);
  expect(box.value).toBe("");
});

test("clearing the box stops waiting for a search", async () => {
  const api = slowClient();
  const box = show(api.client);
  await settle();
  box.dispatchEvent(new FocusEvent("focus"));
  type(box, "ali");
  await settle(300);
  expect(spinning()).toBe(true);
  type(box, "");
  await settle();
  expect(spinning()).toBe(false);
});

// Boxes in one form, each of some types and perhaps filled; `asked` has the types of each request for the most used
function showSeveral(boxes: { types: string[]; filled?: () => boolean }[], fails = () => false) {
  const asked: string[][] = [];
  const client = {
    baseUrl: "/api",
    get: async (_path: string, params?: Record<string, unknown>) => {
      asked.push(params?.type as string[]);
      if (fails()) throw new Error("down");
      return { results: [person("p1", "Alice")], count: 1 };
    },
  } as unknown as ApiClient;
  const container = document.createElement("div");
  document.body.append(container);
  dispose = render(
    () => (
      <ApiProvider client={client}>
        <ModelsProvider definitions={definitions}>
          {boxes.map((box) => (
            <EntityPicker types={box.types} filled={box.filled?.()} onPick={() => {}} />
          ))}
        </ModelsProvider>
      </ApiProvider>
    ),
    container,
  );
  return { asked, boxes: [...container.querySelectorAll<HTMLInputElement>('[role="combobox"]')] };
}

test("the most used are asked for once for all the boxes of the same types, and each box offers them", async () => {
  const { asked, boxes } = showSeveral([
    { types: ["Person", "Group"] },
    { types: ["Group", "Person"] },
    { types: ["Person", "Group"] },
    { types: ["Place"] },
  ]);
  await settle();
  expect(asked).toEqual([["Person", "Group"], ["Place"]]);
  for (const box of boxes.slice(0, 3)) {
    box.dispatchEvent(new FocusEvent("focus"));
    await settle();
    expect(options()).toEqual(["PersonAlice"]);
    box.dispatchEvent(new FocusEvent("blur"));
    await settle();
  }
  expect(asked).toHaveLength(2);
});

test("a filled field asks for nothing until its box is gone into", async () => {
  const { asked, boxes } = showSeveral([{ types: ["Person"], filled: () => true }]);
  await settle();
  expect(asked).toEqual([]);
  boxes[0]!.dispatchEvent(new FocusEvent("focus"));
  await settle();
  expect(asked).toEqual([["Person"]]);
  expect(options()).toEqual(["PersonAlice"]);
});

test("a field that is emptied asks then", async () => {
  const [filled, setFilled] = createSignal(true);
  const { asked } = showSeveral([{ types: ["Person"], filled }]);
  await settle();
  expect(asked).toEqual([]);
  setFilled(false);
  await settle();
  expect(asked).toEqual([["Person"]]);
});

test("the most used that could not be had are asked for again when a box is gone into", async () => {
  let down = true;
  const { asked, boxes } = showSeveral([{ types: ["Person"] }], () => down);
  await settle();
  expect(asked).toHaveLength(1);
  down = false;
  boxes[0]!.dispatchEvent(new FocusEvent("focus"));
  await settle();
  expect(asked).toHaveLength(2);
  expect(options()).toEqual(["PersonAlice"]);
});

test("the entity the form is of is not offered, and Enter chooses the first of the rest", async () => {
  const { client, answer } = slowClient();
  const picked: Summary[] = [];
  const box = show(client, picked, ["1"]);
  box.focus();
  type(box, "smi");
  await settle(300);
  answer("smi", [person("1", "Smith"), person("2", "Smithson")]);
  await settle();
  expect(options()).toEqual(["PersonSmithson"]);
  box.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
  expect(picked.map((entity) => entity.id)).toEqual(["2"]);
});

test("an entity found by other words than its label says them after the label; picked, it is the entity", async () => {
  const { client, answer } = slowClient();
  const picked: Summary[] = [];
  const box = show(client, picked);
  box.focus();
  box.dispatchEvent(new FocusEvent("focus"));
  type(box, "karol");
  await settle(300);
  answer("karol", [
    { ...person("1", "Charlemagne"), foundBy: ["karolus"] },
    person("2", "Karolus the Bald"),
  ]);
  await settle();
  expect(options()).toEqual(['PersonCharlemagnefound by "karolus"', "PersonKarolus the Bald"]);
  const said = document.body.querySelector("[data-testid=found-by]")!;
  expect(said.getAttribute("title")).toBe('found by "karolus"');
  box.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
  expect(picked.map((entity) => [entity.id, entity.label])).toEqual([["1", "Charlemagne"]]);
});

test("an entity found by the label of one merged into it says so first, then the words; picked, it is the entity", async () => {
  const { client, answer } = slowClient();
  const picked: Summary[] = [];
  const box = show(client, picked);
  box.focus();
  box.dispatchEvent(new FocusEvent("focus"));
  type(box, "karol");
  await settle(300);
  answer("karol", [
    { ...person("1", "Charlemagne"), mergedLabel: "Karolus Rex", foundBy: ["karolus"] },
    { ...person("2", "Carloman"), mergedLabel: "Karolus minor" },
  ]);
  await settle();
  expect(options()).toEqual([
    'PersonCharlemagnemerged: Karolus Rexfound by "karolus"',
    "PersonCarlomanmerged: Karolus minor",
  ]);
  const said = document.body.querySelector("[data-testid=merged-label]")!;
  expect(said.getAttribute("title")).toBe("merged: Karolus Rex");
  expect(said.className).toContain("text-slate-500");
  box.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
  expect(picked.map((entity) => [entity.id, entity.label])).toEqual([["1", "Charlemagne"]]);
});
