import { describe, expect, test } from "vitest";
import type { ModelDefinitions } from "../types";
import { spaceKind, spaceKindOf } from "./spaces";
import type { SpaceFacts } from "./spaces";

const facts = (given: Partial<SpaceFacts> = {}): SpaceFacts => ({
  veridical: 0,
  fit: "describes",
  logical: null,
  degree: null,
  ...given,
});
const modal = (force: "necessity" | "possibility", ofNot = false) => ({ force, flavour: "epistemic", ofNot });

describe("the kind of a space, from its class's options", () => {
  test("each of the six kinds", () => {
    expect(spaceKind(facts({ veridical: -1, logical: { not: true } }))).toBe("denies");
    expect(spaceKind(facts({ veridical: -1 }))).toBe("denies");
    expect(spaceKind(facts({ fit: "prescribes", logical: { ...modal("necessity", true), flavour: "command" } }))).toBe(
      "forbids",
    );
    expect(spaceKind(facts({ fit: "prescribes", logical: { ...modal("necessity"), flavour: "command" } }))).toBe(
      "prescribes",
    );
    expect(spaceKind(facts({ fit: "prescribes" }))).toBe("prescribes");
    expect(spaceKind(facts({ logical: modal("necessity") }))).toBe("necessity");
    expect(spaceKind(facts({ logical: modal("possibility") }))).toBe("possibility");
    expect(spaceKind(facts({ veridical: 1 }))).toBe("asserts");
    expect(spaceKind(facts())).toBe("plain");
  });

  test("the first that fits wins", () => {
    // (a "not" that prescribes denies; a necessity that commits is a necessity, not an assertion)
    expect(spaceKind(facts({ veridical: -1, logical: { not: true }, fit: "prescribes" }))).toBe("denies");
    expect(spaceKind(facts({ veridical: 1, logical: modal("necessity") }))).toBe("necessity");
    // (a necessity of the negation that commits denies)
    expect(spaceKind(facts({ veridical: -1, logical: modal("necessity", true) }))).toBe("denies");
    // (a modality that prescribes is by its fit)
    expect(spaceKind(facts({ fit: "prescribes", logical: modal("possibility") }))).toBe("prescribes");
    // (a possibility of the negation, "need not", is a permission and forbids nothing)
    expect(spaceKind(facts({ fit: "prescribes", logical: modal("possibility", true) }))).toBe("prescribes");
  });
});

const space = (name: string, said: Partial<SpaceFacts>) => ({
  name,
  kind: "SemanticSpace",
  abstract: false,
  interfaceMeta: null,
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
    Might: space("Might", { logical: modal("possibility") }),
    Reported: space("Reported", {}),
    Claim: { name: "Claim", kind: "Document", abstract: false, interfaceMeta: null, fields: [], incoming: [] },
  },
  enums: {},
} as unknown as ModelDefinitions;

describe("the kind of a space class among the models", () => {
  test("by its name", () => {
    expect(spaceKindOf(definitions, "Not")).toBe("denies");
    expect(spaceKindOf(definitions, "Might")).toBe("possibility");
    expect(spaceKindOf(definitions, "Reported")).toBe("plain");
  });

  test("none for a name that is not a space among the models", () => {
    for (const name of ["Claim", "Nowhere", "", "toString"]) expect(spaceKindOf(definitions, name)).toBeUndefined();
  });
});
