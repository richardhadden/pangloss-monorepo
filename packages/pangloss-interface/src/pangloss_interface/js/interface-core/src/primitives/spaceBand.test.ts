import { expect, test } from "vitest";
import type { ModelDefinitions } from "../types";
import { spaceBand, spaceColour } from "./kindTint";

const space = (name: string, said: Record<string, unknown> = {}, colour: string | null = null) => ({
  name,
  kind: "SemanticSpace",
  abstract: false,
  interfaceMeta: colour ? { colour } : null,
  veridical: 0,
  fit: "describes",
  logical: null,
  unary: false,
  degree: null,
  fields: [],
  incoming: [],
  ...said,
});

const definitions = {
  models: {
    Not: space("Not", { veridical: -1, logical: { not: true } }),
    Denied: space("Denied", { veridical: -1 }, "sky"),
    Might: space("Might", { logical: { force: "possibility", flavour: "epistemic", ofNot: false } }),
    Reported: space("Reported"),
  },
  enums: {},
} as unknown as ModelDefinitions;

test("a space has the colour its class chose, else its kind's", () => {
  expect(spaceColour(definitions, "Denied")).toBe("sky");
  expect(spaceColour(definitions, "Not")).toBe("rose");
  expect(spaceColour(definitions, "Might")).toBe("amber");
  expect(spaceColour(definitions, "Reported")).toBe("violet");
  expect(spaceColour(definitions, "Nowhere")).toBeUndefined();
});

test("its band is that colour as a flat tint, the same however deep it is, with no pattern", () => {
  expect(spaceBand(definitions, "Not", 0)).toContain("bg-rose-400/15 text-rose-950");
  // (sunk into the page: a shadow inside it)
  expect(spaceBand(definitions, "Not", 0)).toContain("shadow-[inset_");
  expect(spaceBand(definitions, "Not", 3)).toBe(spaceBand(definitions, "Not", 0));
  expect(spaceBand(definitions, "Denied", 1)).toContain("bg-sky-400/15 text-sky-950");
  for (const name of ["Not", "Denied", "Might", "Reported"]) expect(spaceBand(definitions, name, 0)).not.toContain("image");
});

test("what is no space among the models has a colour by how deep it is", () => {
  expect(spaceBand(definitions, "Nowhere", 0)).not.toBe(spaceBand(definitions, "Nowhere", 1));
});
