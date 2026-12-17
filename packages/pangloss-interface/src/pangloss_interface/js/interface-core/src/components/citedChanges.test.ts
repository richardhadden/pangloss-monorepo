import { describe, expect, it } from "vitest";
import type { CitedBy } from "../api";
import type { ModelDefinition, ModelDefinitions } from "../types";
import { CITED_WITH_KEY, citedChanges, citedWithOf } from "./Citation";

// Shaped as the export gives them: a field has the model's `name` and the form's `key`; `citedWith` names fields
const field = (name: string, key: string) => ({ name, key, kind: "literal", type: "str", required: false });
const model = (name: string, kind: ModelDefinition["kind"], extra: Record<string, unknown> = {}) =>
  ({
    name,
    kind,
    parent: null,
    abstract: false,
    concreteTypes: [name],
    fields: [field("cited_on", "citedOn"), field("note", "note")],
    incoming: [],
    ...extra,
  }) as unknown as ModelDefinition;

const definitions = {
  models: {
    Deed: model("Deed", "Document", { [CITED_WITH_KEY]: ["cited_on", 3, "unknown_field"] }),
    Plain: model("Plain", "Document"),
    Odd: model("Odd", "Document", { [CITED_WITH_KEY]: "cited_on" }),
    Provision: model("Provision", "Document"),
    Person: model("Person", "Entity"),
  },
  enums: {},
} as unknown as ModelDefinitions;

const row = (target: string, id: string, extra: Partial<CitedBy> = {}): CitedBy => ({
  citation: `c-${id}`,
  target,
  targetLabel: `label of ${target}`,
  changed: false,
  id,
  type: "Gloss",
  label: `Gloss ${id}`,
  published: true,
  hidden: false,
  ...extra,
});

const deed = (provisions: Record<string, unknown>[], extra: Record<string, unknown> = {}) => ({
  type: "Deed",
  id: "head",
  label: "A deed",
  citedOn: "1200",
  note: "n",
  provisions,
  ...extra,
});
const provision = (id: string, text: string, extra: Record<string, unknown> = {}) => ({
  type: "Provision",
  id,
  text,
  ...extra,
});

describe("the head's fields a citation covers too", () => {
  it("are the form's keys of the names the export gives, strings only, an unknown name kept as it is", () => {
    expect(citedWithOf(definitions, "Deed")).toEqual(["citedOn", "unknown_field"]);
  });

  it("are none for a class the export says nothing of, one it gives no list for, or an unknown class", () => {
    expect(citedWithOf(definitions, "Plain")).toEqual([]);
    expect(citedWithOf(definitions, "Odd")).toEqual([]);
    expect(citedWithOf(definitions, "Nowhere")).toEqual([]);
  });
});

describe("what a save changes of what is cited", () => {
  it("names each citing document of a changed part, and nothing of an unchanged one", () => {
    const base = deed([provision("p1", "old"), provision("p2", "same")]);
    const now = deed([provision("p1", "new"), provision("p2", "same")]);
    const result = citedChanges(definitions, base, now, [row("p1", "g1"), row("p1", "g2"), row("p2", "g3")], "head");
    expect(result.removed).toEqual([]);
    expect(result.changed).toEqual([
      { target: "p1", targetLabel: "label of p1", id: "g1", type: "Gloss", label: "Gloss g1" },
      { target: "p1", targetLabel: "label of p1", id: "g2", type: "Gloss", label: "Gloss g2" },
    ]);
  });

  it("does not count a part's ids or meta as a change", () => {
    const base = deed([provision("p1", "same", { meta: { a: 1 }, inner: { id: "x", v: 1 } })]);
    const now = deed([provision("p1", "same", { meta: { a: 2 }, inner: { id: "y", v: 1 } })]);
    expect(citedChanges(definitions, base, now, [row("p1", "g1")], "head").changed).toEqual([]);
  });

  it("names a removed part as removed", () => {
    const base = deed([provision("p1", "a")]);
    const result = citedChanges(definitions, base, deed([]), [row("p1", "g1", { label: null })], "head");
    expect(result.changed).toEqual([]);
    expect(result.removed).toEqual([{ target: "p1", targetLabel: "label of p1", id: "g1", type: "Gloss", label: "" }]);
  });

  it("compares the head itself where it is what is cited", () => {
    const base = deed([]);
    const now = deed([], { note: "changed" });
    expect(citedChanges(definitions, base, now, [row("head", "g1")], "head").changed.map((c) => c.id)).toEqual(["g1"]);
    expect(citedChanges(definitions, base, base, [row("head", "g1")], "head").changed).toEqual([]);
  });

  it("leaves out a part the saved version has not, and citations that protect nothing", () => {
    const base = deed([provision("p1", "a")]);
    const now = deed([provision("p1", "b"), provision("p9", "new")]);
    const rows = [
      row("p9", "g0"),
      row("p1", "g1", { published: false }),
      row("p1", "g2", { hidden: true }),
      row("p1", "g3", { id: null }),
      row("p1", "g4", { type: null }),
    ];
    expect(citedChanges(definitions, base, now, rows, "head")).toEqual({ changed: [], removed: [] });
  });

  it("does not look for a part inside an entity", () => {
    const person = { type: "Person", id: "e1", label: "Anna", inner: { id: "p1", text: "a" } };
    const base = deed([], { witness: person });
    const now = deed([], { witness: { ...person, inner: { id: "p1", text: "b" } } });
    expect(citedChanges(definitions, base, now, [row("p1", "g1")], "head")).toEqual({ changed: [], removed: [] });
  });

  it("changes every cited part when a head's field the class is cited with changes, and only then", () => {
    const base = deed([provision("p1", "same"), provision("p2", "same")]);
    const rows = [row("p1", "g1"), row("p2", "g2")];
    const dated = deed([provision("p1", "same"), provision("p2", "same")], { citedOn: "1201" });
    expect(citedChanges(definitions, base, dated, rows, "head", "Deed").changed.map((c) => c.id)).toEqual([
      "g1",
      "g2",
    ]);
    const noted = deed([provision("p1", "same"), provision("p2", "same")], { note: "other" });
    expect(citedChanges(definitions, base, noted, rows, "head", "Deed").changed).toEqual([]);
    // Without the head's class, its fields are not compared
    expect(citedChanges(definitions, base, dated, rows, "head").changed).toEqual([]);
  });

  it("counts a head's field cited with as unchanged between absent and empty", () => {
    const base = deed([provision("p1", "same")], { citedOn: undefined });
    const now = deed([provision("p1", "same")], { citedOn: null });
    expect(citedChanges(definitions, base, now, [row("p1", "g1")], "head", "Deed").changed).toEqual([]);
  });
});
