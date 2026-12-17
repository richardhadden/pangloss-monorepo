import { expect, test } from "vitest";
import type { EmbeddedField, ModelDefinition, ModelDefinitions, RelationOption } from "../types";
import { clipValue, fitEdge, fitsEmbedded, fitsRelation, forPaste, nodeIds, outline } from "./clipboard";

const model = (name: string, extra: Partial<ModelDefinition> = {}) =>
  ({ name, kind: "Document", parent: null, abstract: false, concreteTypes: [name], fields: [], incoming: [], ...extra }) as ModelDefinition;

const doc = (type: string): RelationOption => ({ kind: "document", type, edgeModel: null });
const person: RelationOption = { kind: "entity", type: "Person", edgeModel: "Certainty" };
const relation = (name: string, options: RelationOption[], many = true) =>
  ({ name, key: name, kind: "relation", many, options }) as never;
const negative = (inside: RelationOption[]): RelationOption => ({
  kind: "semanticSpace",
  type: "Negative",
  edgeModel: null,
  params: { T: { typeVar: "T", options: inside } },
});
const when = { name: "when", key: "when", kind: "embedded", types: ["Day"] } as unknown as EmbeddedField;

// Activity has people and a date; a Factoid's statements are Activities, plain or Negative; a Note
// holds Transfers, which a Factoid does not
const definitions = {
  models: {
    Activity: model("Activity", {
      fields: [relation("people", [person]), when],
      incoming: [{ name: "cited_in", key: "cited_in" }] as never,
    }),
    Transfer: model("Transfer"),
    Negative: model("Negative", {
      kind: "SemanticSpace",
      fields: [relation("contents", [{ kind: "typeVar", name: "T", edgeModel: null }])],
    }),
    Person: model("Person", { kind: "Entity" }),
    Day: model("Day", { kind: "Embedded" }),
    Week: model("Week", { kind: "Embedded" }),
  },
  enums: {},
} as unknown as ModelDefinitions;

const statements = [doc("Activity"), negative([doc("Activity")])];

const activity = {
  type: "Activity",
  id: "a1",
  label: "Meeting",
  meta: { created_by: "x" },
  cited_in: [{ type: "Note", id: "n9" }],
  people: [{ type: "Person", id: "p1", label: "Alice", meta: {}, extra: 1, edgeProperties: { level: 2 } }],
  when: { type: "Day", id: "d1", day: 3 },
};

test("what is kept leaves out what the API only reads, at every level; an entity is a reference", () => {
  expect(clipValue(definitions, activity)).toEqual({
    type: "Activity",
    id: "a1",
    label: "Meeting",
    people: [{ type: "Person", id: "p1", label: "Alice", edgeProperties: { level: 2 } }],
    when: { type: "Day", id: "d1", day: 3 },
  });
});

test("a thing fits where its type is offered, and all inside it is allowed there too", () => {
  const kept = clipValue(definitions, activity);
  expect(fitsRelation(definitions, kept, statements, {})).toBe(true);
  expect(fitsRelation(definitions, { type: "Transfer" }, statements, {})).toBe(false);
  // (a space fits by what is inside it: an Activity is allowed in the factoid's Negative, a Transfer not)
  expect(fitsRelation(definitions, { type: "Negative", contents: [kept] }, statements, {})).toBe(true);
  expect(fitsRelation(definitions, { type: "Negative", contents: [{ type: "Transfer" }] }, statements, {})).toBe(false);
  // (an Activity whose date is a Week does not fit, nor one with a Transfer among its people)
  expect(fitsRelation(definitions, { ...kept, when: { type: "Week" } }, statements, {})).toBe(false);
  expect(fitsRelation(definitions, { ...kept, people: [{ type: "Transfer" }] }, statements, {})).toBe(false);
  // (an entity fits a relation to its type, once it is chosen)
  expect(fitsRelation(definitions, { type: "Person", id: "p1" }, [person], {})).toBe(true);
  expect(fitsRelation(definitions, { type: "Person" }, [person], {})).toBe(false);
  expect(fitsRelation(definitions, { type: "Person", id: "p1" }, statements, {})).toBe(false);
  expect(fitsEmbedded(definitions, { type: "Day" }, when)).toBe(true);
  expect(fitsEmbedded(definitions, { type: "Week" }, when)).toBe(false);
});

test("pasted into the document it came from, a node keeps an id that is not there already; elsewhere it has none", () => {
  const kept = clipValue(definitions, activity);
  expect(forPaste(definitions, kept, true, new Set())).toMatchObject({ id: "a1", when: { id: "d1" } });
  // (copied, the first is still there: the copy is new; a part that is not there any more keeps its id)
  const again = forPaste(definitions, kept, true, new Set(["a1"]));
  expect(again).not.toHaveProperty("id");
  expect(again.when).toEqual({ type: "Day", id: "d1", day: 3 });
  const elsewhere = forPaste(definitions, kept, false, new Set());
  expect(elsewhere).not.toHaveProperty("id");
  expect(elsewhere.when).toEqual({ type: "Day", day: 3 });
  // (an entity is a reference, and keeps its id wherever it goes)
  expect(elsewhere.people).toEqual([{ type: "Person", id: "p1", label: "Alice", edgeProperties: { level: 2 } }]);
});

test("the ids of a document are its nodes', not the entities'", () => {
  expect([...nodeIds(definitions, { type: "Factoid", id: "f1", statements: [clipValue(definitions, activity)] })].sort()).toEqual([
    "a1",
    "d1",
    "f1",
  ]);
});

test("an entity keeps the properties of its relation only where the relation has the same", () => {
  const alice = { type: "Person", id: "p1", edgeProperties: { level: 2 } };
  expect(fitEdge(alice, [person], {}, "Certainty")).toEqual(alice);
  expect(fitEdge(alice, [{ ...person, edgeModel: null }], {}, "Certainty")).toEqual({ type: "Person", id: "p1" });
});

test("the outline is each thing with a type, under what it is in", () => {
  expect(outline(definitions, { type: "Negative", contents: [clipValue(definitions, activity)] })).toEqual([
    { depth: 0, type: "Negative", label: undefined, field: undefined },
    { depth: 1, type: "Activity", label: "Meeting", field: "contents" },
    { depth: 2, type: "Person", label: "Alice", field: "people" },
    { depth: 2, type: "Day", label: undefined, field: "when" },
  ]);
  expect(outline(definitions, { type: "Negative", contents: [activity] }, 1)).toHaveLength(2);
});

test("what the server works out (a computed field) is not pasted, at any level, and does not decide what fits", () => {
  const described: RelationOption = {
    kind: "reifiedRelation",
    type: "Description",
    edgeModel: null,
    params: { T: { typeVar: "T", options: [person] } },
  };
  const computed = (field: object) => ({ ...field, computed: true, readOnly: true }) as never;
  const withComputed = {
    ...definitions,
    models: {
      ...definitions.models,
      // (a description of someone: its criteria, and the candidates and their count, which the server finds)
      Description: model("Description", {
        kind: "ReifiedRelation",
        typeParameters: ["T"],
        fields: [
          { name: "criteria", key: "criteria", kind: "literal", type: { type: "str" } } as never,
          computed(relation("target", [{ kind: "typeVar", name: "T", edgeModel: null }])),
          computed({ name: "candidate_count", key: "candidateCount", kind: "literal", type: { type: "int" } }),
        ],
      }),
      Holder: model("Holder", { fields: [relation("who", [described])] }),
    },
  } as unknown as ModelDefinitions;
  const description = {
    type: "Description",
    id: "d1",
    criteria: "N. N.",
    target: [{ type: "Person", id: "p1", label: "Alice" }],
    candidateCount: 1,
  };
  expect(forPaste(withComputed, description, false, new Set())).toEqual({ type: "Description", criteria: "N. N." });
  expect(forPaste(withComputed, { type: "Holder", who: [description] }, true, new Set())).toEqual({
    type: "Holder",
    who: [{ type: "Description", id: "d1", criteria: "N. N." }],
  });
  // (what a computed field holds is not checked: a candidate the relation could not hold does not stop the paste)
  const odd = { ...description, target: [{ type: "Transfer" }] };
  expect(fitsRelation(withComputed, odd, [described], {})).toBe(true);
  expect(fitsRelation(withComputed, { type: "Holder", who: [odd] }, [doc("Holder")], {})).toBe(true);
});

// (found by Stryker, 2026-12-17: what fits was not checked for a field of one, a list with one wrong item, or a value
// left empty; ids met twice, or that are no ids; and where the outline stops)
const withOne = {
  ...definitions,
  models: {
    ...definitions.models,
    Witnessing: model("Witnessing", { fields: [relation("witness", [{ ...person, edgeModel: null }], false)] }),
    Gathering: model("Gathering", { fields: [relation("people", [{ ...person, edgeModel: null }])] }),
  },
} as unknown as ModelDefinitions;
const alice = { type: "Person", id: "p1", label: "Alice" };
const bob = { type: "Person", id: "p2", label: "Bob" };

test("a field of one takes one thing, never a list, and only what is offered there", () => {
  const fits = (value: Record<string, unknown>) => fitsRelation(withOne, value, [doc("Witnessing")], {});
  expect(fits({ type: "Witnessing", witness: alice })).toBe(true);
  expect(fits({ type: "Witnessing", witness: [alice] })).toBe(false);
  expect(fits({ type: "Witnessing", witness: { type: "Transfer" } })).toBe(false);
  // (left empty, or never given: it fits, as the form has it so)
  expect(fits({ type: "Witnessing", witness: null })).toBe(true);
  expect(fits({ type: "Witnessing" })).toBe(true);
});

test("a list fits only if every one of it does", () => {
  const fits = (people: unknown[]) => fitsRelation(withOne, { type: "Gathering", people }, [doc("Gathering")], {});
  expect(fits([alice, bob])).toBe(true);
  expect(fits([alice, { type: "Transfer" }])).toBe(false);
  expect(fits([{ type: "Transfer" }, alice])).toBe(false);
  // (an entity without an id is no reference)
  expect(fits([{ type: "Person", label: "Nobody" }])).toBe(false);
  expect(fits(["p1"])).toBe(false);
});

test("pasted into its own document, an id met twice is kept the first time only; what is no id is never kept", () => {
  const part = { type: "Transfer", id: "t1" };
  const pasted = forPaste(definitions, { type: "Negative", contents: [part, { ...part }, { type: "Transfer", id: 7 }] }, true, new Set());
  expect(pasted).toEqual({ type: "Negative", contents: [{ type: "Transfer", id: "t1" }, { type: "Transfer" }, { type: "Transfer" }] });
});

test("the ids of a document leave out an empty one, one that is no text, and what is in `meta`", () => {
  const ids = nodeIds(definitions, {
    type: "Negative",
    id: "",
    meta: { type: "Transfer", id: "m1" },
    contents: [{ type: "Transfer", id: 3 }, { type: "Transfer", id: "t1" }],
  });
  expect([...ids]).toEqual(["t1"]);
});

test("an entity is kept as a reference without a label that is no text", () => {
  expect(clipValue(definitions, { type: "Person", id: "p1", label: 3 })).toEqual({ type: "Person", id: "p1" });
});

test("the outline does not go inside an entity, nor one whose class is not known, nor below the depth asked for", () => {
  const value = {
    type: "Gathering",
    label: "A gathering",
    people: [{ ...alice, people: [bob] }],
  };
  expect(outline(withOne, value).map((line) => [line.depth, line.type, line.label])).toEqual([
    [0, "Gathering", "A gathering"],
    [1, "Person", "Alice"],
  ]);
  expect(outline(withOne, { type: "Unknown", people: [alice] })).toEqual([{ depth: 0, type: "Unknown", label: undefined, field: undefined }]);
  expect(outline(withOne, value, 0)).toHaveLength(1);
  // (what has no type is not a line, and a label that is no text is not given)
  expect(outline(withOne, { label: "x" })).toEqual([]);
  expect(outline(withOne, { type: "Gathering", label: 5 })[0]!.label).toBeUndefined();
});

test("an entity reference without relation properties is given back as it is", () => {
  expect(fitEdge(alice, [person], {}, null)).toBe(alice);
});
