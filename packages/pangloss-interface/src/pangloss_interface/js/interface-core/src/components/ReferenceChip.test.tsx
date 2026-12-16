// @vitest-environment happy-dom
import { render } from "@solidjs/web";
import { afterEach, expect, test } from "vitest";
import type { ApiClient } from "../api";
import { ApiProvider, ComponentsProvider, ModelsProvider } from "../context";
import type { ComponentMap, ModelDefinitions } from "../types";
import { DefaultReferenceChip, ReferenceChip } from "./ReferenceChip";

const base = { description: null, dbField: false, readOnly: false, required: false, nullable: false, validators: [] };
const model = (name: string, kind: string, fields: object[] = []) => ({ name, kind, fields, concreteTypes: [name] });
const definitions = {
  models: {
    Person: model("Person", "Entity"),
    // (one written with its unit, `Slider(unit="%")`; one by its name)
    Likelihood: model("Likelihood", "EdgeModel", [
      { ...base, name: "percent", key: "percent", kind: "literal", type: { type: "int" }, markers: [{ name: "Slider", unit: "%" }] },
    ]),
    Certainty: model("Certainty", "EdgeModel", [
      { ...base, name: "level", key: "level", kind: "literal", type: { type: "int" }, markers: [] },
    ]),
  },
  enums: {},
} as unknown as ModelDefinitions;

let dispose: (() => void) | undefined;
afterEach(() => {
  dispose?.();
  document.body.innerHTML = "";
});

const chip = (edgeModel: string | undefined, edgeProperties: Record<string, unknown>) => {
  const host = document.createElement("div");
  document.body.append(host);
  dispose = render(
    () => (
      <ModelsProvider definitions={definitions}>
        <DefaultReferenceChip type="Person" label="Charlemagne" href="/Person/p1" edgeModel={edgeModel} edgeProperties={edgeProperties} />
      </ModelsProvider>
    ),
    host,
  );
  return host;
};

const parts = (host: HTMLElement) => [...host.querySelectorAll("[data-edge-property]")];

test("the properties of the edge are the end of the chip, inside its frame: a value with a unit is the value and the unit", () => {
  const host = chip("Likelihood", { percent: 19 });
  expect(parts(host).map((part) => part.textContent)).toEqual(["19%"]);
  // (inside the frame, after the link, not a pill beside it)
  const link = host.querySelector("a")!;
  expect(link.parentElement).toBe(parts(host)[0]!.parentElement);
});

test("a value without a unit is said with the name of its field; one not given is left out", () => {
  expect(parts(chip("Certainty", { level: 3 })).map((part) => part.textContent)).toEqual(["level 3"]);
  dispose?.();
  expect(parts(chip("Certainty", { level: null }))).toHaveLength(0);
  dispose?.();
  // (no edge model known: the key and the value)
  expect(parts(chip(undefined, { level: 3 })).map((part) => part.textContent)).toEqual(["level 3"]);
});

test("an entity merged into another is marked beside its chip with the chip of the one it was merged into", async () => {
  const asked: unknown[] = [];
  const client = {
    baseUrl: "/api",
    post: async (path: string, body: unknown) => {
      asked.push([path, body]);
      return { found: [{ type: "Person", id: "a1", label: "Anna of Ghent" }] };
    },
  } as unknown as ApiClient;
  const host = document.createElement("div");
  document.body.append(host);
  dispose = render(
    () => (
      <ComponentsProvider components={{ ReferenceChip } as unknown as ComponentMap}>
        <ModelsProvider definitions={definitions}>
          <ApiProvider client={client}>
            <DefaultReferenceChip type="Person" label="Anna" href="/Person/b1" mergedInto="a1" />
            <DefaultReferenceChip type="Person" label="Bertha" href="/Person/b2" />
          </ApiProvider>
        </ModelsProvider>
      </ComponentsProvider>
    ),
    host,
  );
  const mark = () => host.querySelectorAll<HTMLElement>("[data-testid='merged-into']");
  expect(mark()).toHaveLength(1);
  expect(mark()[0]!.textContent).toContain("merged into");
  // (the survivor read in the browser, by its id: then its chip, a link to it)
  await new Promise((resolve) => setTimeout(resolve, 20));
  expect(asked).toEqual([["/references", { ids: ["a1"] }]]);
  const link = mark()[0]!.querySelector("a")!;
  expect(link.getAttribute("href")).toBe("/Person/a1");
  expect(link.textContent).toContain("Anna of Ghent");
  // (beside the chip, not in its label: the absorbed entity's own link is its own)
  expect(host.querySelector("a[href='/Person/b1']")!.textContent).toContain("Anna");
  expect(host.querySelector("a[href='/Person/b1'] [data-testid='merged-into']")).toBeNull();
});
