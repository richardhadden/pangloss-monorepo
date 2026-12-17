import { expect, test } from "vitest";
import type { ModelDefinition, ModelDefinitions } from "../types";
import { compileSearch, extraRowsOf, searchFieldsOf, widensOf } from "./searchForm";
import type { NodeSearch } from "./searchForm";
import { pickedIds, whereToForm, withLabels } from "./whereToForm";

// (the definitions of searchForm.test.ts, with the `kind` its cases use, and a type with a flag)
const model = (name: string, extra: Partial<ModelDefinition> = {}) =>
  ({ name, kind: "Entity", fields: [], incoming: [], ...extra }) as unknown as ModelDefinition;

const smith = { type: "Person", id: "p1", label: "Smith" };
const jones = { type: "Person", id: "p2", label: "Jones" };

const definitions = {
  models: {
    Person: model("Person", {
      incoming: [
        {
          name: "sent",
          key: "sent",
          sources: [
            { model: "Letter", field: "sender", viaReified: false },
            { model: "Letter", field: "sender", viaReified: true },
            { model: "Day", field: "who", viaReified: false },
          ],
        },
        { name: "knows_r", key: "knowsR", sources: [{ model: "Person", field: "knows", viaReified: false }] },
      ],
    }),
    Letter: model("Letter", {
      kind: "Document",
      fields: [
        {
          name: "statements",
          kind: "relation",
          options: [
            { kind: "document", type: "Activity", edgeModel: null },
            {
              kind: "semanticSpace",
              type: "Negative",
              edgeModel: null,
              params: {
                T: {
                  typeVar: "T",
                  options: [
                    { kind: "conjunction", type: "Causes", edgeModel: null, params: {} },
                    { kind: "document", type: "Activity", edgeModel: null },
                  ],
                },
              },
            },
          ],
        },
      ],
    } as never),
    Activity: model("Activity", { kind: "Document" }),
    Day: model("Day", { kind: "Embedded" }),
    AbstractFactoid: model("AbstractFactoid", { kind: "Document" }),
    Negative: model("Negative", { kind: "SemanticSpace" }),
    Spaces: model("Spaces", { kind: "SemanticSpace", abstract: true }),
  },
  enums: {},
  searchPatterns: {
    Letter: {
      kind: "document",
      fields: {
        year: { operators: "compare", value: { type: "int" } },
        kind: { operators: "choice", value: { type: "str" } },
        sender: { operators: "relation", targets: ["Person"] },
        statements: { operators: "relation", targets: ["Activity"] },
        when: { operators: "relation", targets: ["Day"] },
      },
      orderBy: ["year"],
    },
    Person: { kind: "entity", fields: { knows: { operators: "relation", targets: ["Person"] } }, orderBy: [] },
    Activity: { kind: "document", fields: {}, orderBy: [] },
    Day: { kind: "embedded", fields: { day: { operators: "compare", value: { type: "int" } } }, orderBy: [] },
    AbstractFactoid: { kind: "document", fields: {}, orderBy: [], flags: ["$derived_document"] },
  },
} as unknown as ModelDefinitions;

const year = (value: number): NodeSearch => ({ type: "Letter", fields: { year: { op: "eq", value } } });

// (every form searchForm.test.ts compiles, with the words of the text box where it gives them; and more that put
// conditions in `$all` in ways the order of the form has to keep)
const cases: [string, NodeSearch, string?][] = [
  [
    "unfinished: no search",
    {
      type: "Letter",
      fields: {
        label: { op: "contains", value: "  " },
        year: { op: "between", value: ["", ""] },
        sender: { op: "any", entities: [] },
        statements: { op: "match" },
      },
      mentions: { op: "any", entities: [] },
      incoming: [],
    },
    "rome",
  ],
  [
    "each operator",
    {
      type: "Letter",
      fields: {
        label: { op: "starts_with", value: "To" },
        year: { op: "gt", value: 1500 },
        kind: { op: "in", value: ["a", "b"] },
        sender: { op: "any", entities: [smith, jones] },
        statements: { op: "exists" },
        when: { op: "missing" },
      },
    },
  ],
  ["between", { type: "Letter", fields: { year: { op: "between", value: [1500, 1600] } } }],
  ["between, from", { type: "Letter", fields: { year: { op: "between", value: [1500, ""] } } }],
  ["between, to", { type: "Letter", fields: { year: { op: "between", value: [null, 1600] } } }],
  ["all of several", { type: "Letter", fields: { sender: { op: "all", entities: [smith, jones] } } }],
  [
    "not",
    {
      type: "Letter",
      fields: {
        year: { op: "eq", value: 1500, not: true },
        sender: { op: "all", entities: [smith, jones], not: true },
      },
    },
  ],
  [
    "nested",
    {
      type: "Letter",
      fields: {
        statements: { op: "match", node: { type: "Activity" } },
        when: { op: "match", node: { type: "Day", fields: { day: { op: "lt", value: 3 } } } },
      },
    },
  ],
  ["mentions, any", { type: "Letter", mentions: { op: "any", entities: [smith, jones] } }],
  ["mentions, all, not", { type: "Letter", mentions: { op: "all", entities: [smith, jones], not: true } }],
  [
    "incoming",
    {
      type: "Person",
      incoming: [
        { field: "sender", node: { type: "Letter", fields: { year: { op: "lt", value: 1600 } } } },
        { node: { type: "Person" } },
        { field: "knows", not: true, node: { type: "Person" } },
      ],
    },
  ],
  ["the words of the text box", { type: "Letter", fields: { label: { op: "contains", value: "to" } } }, " rome  paris "],
  [
    "two conditions on one field",
    { type: "Letter", fields: { year: { op: "gte", value: 1500, and: [{ op: "eq", value: 1550, not: true }, { op: "lt", value: "" }] } } },
  ],
  ["any of", { type: "Letter", anyOf: [[year(1500), year(1600), { type: "Letter" }]] }],
  ["any of, one alternative", { type: "Letter", anyOf: [[year(1500), { type: "Letter" }]] }],
  ["any of, none", { type: "Letter", anyOf: [[{ type: "Letter" }]] }],
  [
    "somewhere",
    {
      type: "Letter",
      somewhere: [{ node: { type: "Activity" } }, { not: true, node: { type: "Day", fields: { day: { op: "eq", value: 1 } } } }],
    },
  ],
  [
    "through, and spaces",
    {
      type: "Letter",
      fields: {
        statements: { op: "match", through: ["Negative"], node: { type: "Activity", spaces: ["Negative"] } },
        sender: { op: "any", through: ["Negative"], entities: [] },
      },
    },
  ],
  ["a flag", { type: "AbstractFactoid", flags: { $derived_document: false } }],
  ["a flag, and words", { type: "AbstractFactoid", flags: { $derived_document: true } }, "rome"],
  // (more: what `$all` gets, in an order that the form's order has to give again)
  [
    "fields whose conditions go into $all in turn",
    {
      type: "Letter",
      fields: {
        label: { op: "contains", value: "x" },
        year: { op: "gte", value: 1, and: [{ op: "lt", value: 9 }] },
        kind: { op: "in", value: ["a"], not: true, and: [{ op: "exists", not: true }] },
        sender: { op: "all", entities: [smith, jones] },
      },
    },
  ],
  [
    "a field with no first condition, then one with both",
    {
      type: "Letter",
      fields: {
        year: { op: "eq", value: 1, not: true },
        sender: { op: "any", entities: [smith], not: true },
        kind: { op: "in", value: ["a"], and: [{ op: "exists", not: true }] },
      },
    },
  ],
  [
    "a field, and an alternative on it, apart",
    { type: "Letter", fields: { year: { op: "gte", value: 1500 } }, mentions: { op: "any", entities: [smith], not: true }, anyOf: [[year(1600), { type: "Letter" }]] },
  ],
  [
    "groups of alternatives, one of several keys",
    {
      type: "Letter",
      fields: { year: { op: "gt", value: 1 } },
      anyOf: [
        [{ type: "Letter", fields: { year: { op: "lt", value: 9 }, kind: { op: "in", value: ["a"] } } }, { type: "Letter" }],
        [year(3), year(4)],
        [year(5), year(6)],
      ],
    },
  ],
  [
    "everything a document can have, negated where it can be",
    {
      type: "Letter",
      fields: { year: { op: "eq", value: 1, not: true } },
      mentions: { op: "all", entities: [smith, jones] },
      somewhere: [
        { node: { type: "Activity" } },
        { not: true, node: { type: "Activity" } },
        { not: true, node: { type: "Day" } },
      ],
    },
  ],
  [
    "an entity referred to in several ways, and alternatives that refer to it",
    {
      type: "Person",
      fields: { knows: { op: "match", node: { type: "Person", fields: { label: { op: "eq", value: "Smith" } } } } },
      incoming: [{ field: "sender", not: true, node: { type: "Letter" } }, { field: "knows", node: { type: "Person" } }],
      anyOf: [[{ type: "Person", incoming: [{ field: "sender", node: year(1500) }] }, { type: "Person" }]],
    },
  ],
];

test.each(cases)("what the form makes, read back, makes the same: %s", (_, form, q) => {
  const where = compileSearch(form, q ?? "");
  const read = whereToForm(definitions, form.type, where ?? {});
  expect(read).not.toBeNull();
  expect(compileSearch(read!)).toEqual(where);
});

// (as a stored pattern comes back from the API: its keys sorted at every depth, as the server keeps its text)
const sorted = (value: unknown): unknown =>
  Array.isArray(value)
    ? value.map(sorted)
    : typeof value === "object" && value !== null
      ? Object.fromEntries(Object.keys(value).sort().map((key) => [key, sorted((value as Record<string, unknown>)[key])]))
      : value;

test.each(cases)("and as it is stored, with its keys sorted: %s", (_, form, q) => {
  const where = compileSearch(form, q ?? "");
  const read = whereToForm(definitions, form.type, sorted(where ?? {}) as Record<string, unknown>);
  expect(read).not.toBeNull();
  expect(compileSearch(read!)).toEqual(where);
});

test("read back, a form is as it was, but for the labels of what is picked", () => {
  const form: NodeSearch = {
    type: "Letter",
    fields: {
      year: { op: "gte", value: 1500, and: [{ op: "lt", value: 1600 }] },
      sender: { op: "any", entities: [smith], through: ["Negative"] },
      statements: { op: "match", node: { type: "Activity", spaces: ["Negative"] } },
    },
    mentions: { op: "all", entities: [jones] },
  };
  expect(whereToForm(definitions, "Letter", compileSearch(form))).toEqual({
    ...form,
    fields: { ...form.fields, sender: { op: "any", entities: [{ type: "Person", id: "p1", label: "" }], through: ["Negative"] } },
    // (anything can be mentioned: the type is not known)
    mentions: { op: "all", entities: [{ type: "", id: "p2", label: "" }] },
  });
  expect(whereToForm(definitions, "AbstractFactoid", { $derived_document: true })).toEqual({
    type: "AbstractFactoid",
    flags: { $derived_document: true },
  });
  // (nothing: a form with nothing in it)
  expect(whereToForm(definitions, "Letter", {})).toEqual({ type: "Letter" });
});

test("what the form cannot show is no form at all", () => {
  const none = (where: Record<string, unknown>, type = "Letter") => expect(whereToForm(definitions, type, where)).toBeNull();
  // (a type that cannot be searched)
  expect(whereToForm(definitions, "Nothing", {})).toBeNull();
  // (an operator the form does not make, or that the field does not have)
  none({ year: { regex: "1.*" } });
  none({ year: { contains: "15" } });
  none({ sender: { eq: "p1" } });
  none({ year: { eq: { nested: true } } });
  // (a field the type does not have; a key the form does not make)
  none({ colour: { eq: "red" } });
  none({ $foo: [] });
  none({ $any: { label: { eq: "x" } } });
  // (a step of `through` with conditions; a condition on the edge)
  none({ statements: { type: "Activity", through: [{ type: "Negative", where: { label: { eq: "x" } } }] } });
  none({ sender: { is: "p1", edge: { type: "Certainty", where: { level: { gte: 2 } } } } });
  none({ sender: { type: "Person", edge: { type: "Certainty" } } });
  // (a `via`, the edges and wrappers of a relation's way: on a field, alone or with anything else, negated; on `$any`,
  // `$mentions`, and what refers to an entity)
  const via = [
    { type: "Certainty", where: { value: { gte: 8 } } },
    { type: "InRole", where: { role: { is: "r1" } } },
  ];
  none({ sender: { via } });
  none({ sender: { is: "p1", via } });
  none({ sender: { is_any: ["p1", "p2"], via } });
  none({ sender: { exists: true, via } });
  none({ sender: { exists: false, via } });
  none({ sender: { through: ["Negative"], via } });
  none({ sender: { through: ["Negative"], is: "p1", via } });
  none({ statements: { type: "Activity", via: [{ type: "Negative" }] } });
  none({ $not: { sender: { is: "p1", via } } });
  none({ year: { eq: 1 }, $all: [{ sender: { is: "p1", via } }] });
  none({ $any: { is: "p1", via } });
  none({ $mentions: { is: "p1", via } });
  none({ $mentions: { is_any: ["p1"], via } });
  none({ $not: { $mentions: { is: "p1", via } } });
  none({ $incoming: [{ type: "Letter", field: "sender", via }] }, "Person");
  none({ $incoming: [{ type: "Letter", via }] }, "Person");
  none({ $not: { $incoming: [{ type: "Letter", field: "sender", via }] } }, "Person");
  // (each of these, without its `via`, is one the form shows)
  expect(whereToForm(definitions, "Letter", { sender: { is: "p1" } })).not.toBeNull();
  expect(whereToForm(definitions, "Letter", { $mentions: { is: "p1" } })).not.toBeNull();
  expect(whereToForm(definitions, "Person", { $incoming: [{ type: "Letter", field: "sender" }] })).not.toBeNull();
  // (`through` on a field that is no relation; on what refers to an entity)
  none({ year: { eq: 1, through: ["Negative"] } });
  none({ $incoming: [{ type: "Letter", field: "sender", through: ["Negative"] }] }, "Person");
  // (a nested type that is not one of what the relation points at; something that does not refer to it)
  none({ statements: { type: "Day" } });
  none({ $incoming: [{ type: "Activity" }] }, "Person");
  // (somewhere, by a type that cannot be searched; spaces at the root, or one that is not a space)
  none({ $somewhere: [{ type: "Negative" }] });
  none({ $spaces: ["Negative"] });
  none({ statements: { type: "Activity", where: { $spaces: ["Hypothetical"] } } });
  // (a flag the type does not have, or not yes or no; a variable of a rule; a $not of two things)
  none({ $derived_document: true });
  none({ $derived_document: "yes" }, "AbstractFactoid");
  none({ sender: { is: { $var: "a" } } });
  none({ $not: { year: { eq: 1 }, sender: { is: "p1" } } });
  // (something the form can show, beside something it cannot, is not shown in part)
  none({ year: { eq: 1500 }, $all: [{ colour: { eq: "red" } }] });
  none({ $any_of: [{ year: { eq: 1 } }, { colour: { eq: 1 } }] });
  none({ when: { type: "Day", where: { day: { eq: 1 }, month: { eq: 2 } } } });
});

test("the ids of the entities a form picks, at any depth, each once; then their labels and types", () => {
  const form = whereToForm(
    definitions,
    "Letter",
    compileSearch({
      type: "Letter",
      fields: { sender: { op: "all", entities: [smith, jones], and: [{ op: "any", entities: [smith] }] } },
      mentions: { op: "any", entities: [{ type: "Place", id: "x1", label: "Rome" }] },
      anyOf: [[{ type: "Letter", mentions: { op: "any", entities: [jones] } }, { type: "Letter" }]],
    }),
  )!;
  expect(pickedIds(form).sort()).toEqual(["p1", "p2", "x1"]);
  const labelled = withLabels(form, [
    { id: "p1", type: "Person", label: "Smith" },
    { id: "x1", type: "Place", label: "Rome" },
  ]);
  expect(labelled.mentions?.entities).toEqual([{ type: "Place", id: "x1", label: "Rome" }]);
  // (p2 is not found: it keeps no label, which says the pattern names a deleted entity)
  const senders = [labelled.fields!.sender!, ...(labelled.fields!.sender!.and ?? [])].flatMap((search) => search.entities ?? []);
  expect(senders).toContainEqual({ type: "Person", id: "p1", label: "Smith" });
  expect(senders).toContainEqual({ type: "Person", id: "p2", label: "" });
  // (the form it was given is as it was)
  expect(form.mentions?.entities).toEqual([{ type: "", id: "x1", label: "" }]);
});

test("a form that is not of a list offers no order", () => {
  expect(extraRowsOf(definitions, "Letter", { root: true })).toContain("order");
  expect(extraRowsOf(definitions, "Letter", { root: true, order: false })).not.toContain("order");
});

// (the definitions with an edge model on the way of `sender` (`ViaEdge[Person, Certainty]`), and of `statements`
// through a wrapper (`Negative[ViaEdge[Activity, Weight]]`): what `via` can ask of)
const withEdges = {
  ...definitions,
  models: {
    ...definitions.models,
    Certainty: model("Certainty", { kind: "EdgeModel" }),
    Weight: model("Weight", { kind: "EdgeModel" }),
  },
  searchPatterns: {
    ...definitions.searchPatterns,
    Letter: {
      ...definitions.searchPatterns!.Letter!,
      fields: {
        ...definitions.searchPatterns!.Letter!.fields,
        sender: { operators: "relation", targets: ["Person"], edges: ["Certainty"] },
        statements: { operators: "relation", targets: ["Activity"], edges: ["Certainty", "Weight"] },
      },
    },
  },
  edgePatterns: {
    Certainty: { fields: { value: { operators: "compare", value: { type: "int" } } } },
    Weight: { fields: { note: { operators: "text", value: { type: "str" } }, heavy: { operators: "choice", value: { type: "bool" } } } },
  },
} as unknown as ModelDefinitions;

const sure = (value: number): NodeSearch => ({ type: "Certainty", fields: { value: { op: "gte", value } } });

const viaCases: [string, NodeSearch][] = [
  ["any of, by an edge", { type: "Letter", fields: { sender: { op: "any", entities: [smith], via: [sure(8)] } } }],
  ["all of, by an edge", { type: "Letter", fields: { sender: { op: "all", entities: [smith, jones], via: [sure(8)] } } }],
  ["has any, by an edge", { type: "Letter", fields: { sender: { op: "exists", via: [sure(3)] } } }],
  ["by an edge alone", { type: "Letter", fields: { sender: { op: "any", entities: [], via: [sure(3)] } } }],
  ["an edge with nothing asked of it", { type: "Letter", fields: { sender: { op: "exists", via: [{ type: "Certainty" }] } } }],
  [
    "negated, with through",
    { type: "Letter", fields: { sender: { op: "any", entities: [smith], through: ["Negative"], via: [sure(8)], not: true } } },
  ],
  [
    "two edges in order, a nested pattern",
    {
      type: "Letter",
      fields: {
        statements: {
          op: "match",
          node: { type: "Activity" },
          via: [{ type: "Weight", fields: { note: { op: "contains", value: "x" }, heavy: { op: "in", value: [true] } } }, sure(2)],
        },
      },
    },
  ],
  [
    "an edge's condition negated, and another on the same field",
    {
      type: "Letter",
      fields: {
        sender: {
          op: "exists",
          via: [{ type: "Certainty", fields: { value: { op: "lt", value: 3, not: true, and: [{ op: "gt", value: 0 }] } } }],
        },
      },
    },
  ],
  [
    "a second condition on the field with an edge of its own",
    { type: "Letter", fields: { sender: { op: "any", entities: [smith], via: [sure(8)], and: [{ op: "any", entities: [jones], via: [sure(2)] }] } } },
  ],
];

test("an edge of a relation's way is a `via` of the relation's condition, in the order added", () => {
  expect(compileSearch(viaCases[0]![1])).toEqual({
    sender: { is_any: ["p1"], via: [{ type: "Certainty", where: { value: { gte: 8 } } }] },
  });
  expect(compileSearch(viaCases[4]![1])).toEqual({ sender: { exists: true, via: [{ type: "Certainty" }] } });
  // (alone, it asks only that there is a relation by such a way)
  expect(compileSearch(viaCases[3]![1])).toEqual({ sender: { via: [{ type: "Certainty", where: { value: { gte: 3 } } }] } });
  expect(compileSearch(viaCases[6]![1])).toEqual({
    statements: {
      type: "Activity",
      via: [
        { type: "Weight", where: { note: { contains: "x" }, heavy: { in: [true] } } },
        { type: "Certainty", where: { value: { gte: 2 } } },
      ],
    },
  });
  // (has none: of any way, as with through)
  expect(compileSearch({ type: "Letter", fields: { sender: { op: "missing", via: [sure(8)] } } })).toEqual({
    sender: { exists: false },
  });
});

test.each(viaCases)("a `via` read back, as it is stored, keys sorted: %s", (_, form) => {
  const where = compileSearch(form);
  const read = whereToForm(withEdges, form.type, sorted(where ?? {}) as Record<string, unknown>);
  expect(read).not.toBeNull();
  expect(compileSearch(read!)).toEqual(where);
});

test("a `via` read back is the form's edges, as they were", () => {
  const form: NodeSearch = { type: "Letter", fields: { sender: { op: "exists", through: ["Negative"], via: [sure(8)] } } };
  expect(whereToForm(withEdges, "Letter", compileSearch(form))).toEqual(form);
});

test("a `via` the form cannot show is no form", () => {
  const none = (where: Record<string, unknown>, type = "Letter") => expect(whereToForm(withEdges, type, where)).toBeNull();
  // (a wrapper in it; an edge model the field's way cannot have; on a field that has no edges)
  none({ sender: { is: "p1", via: [{ type: "Negative" }] } });
  none({ sender: { is: "p1", via: [{ type: "Weight" }] } });
  none({ year: { eq: 1, via: [{ type: "Certainty" }] } });
  // (a key an item does not have; a field its edge model does not have; an empty or a wrong `via`)
  none({ sender: { is: "p1", via: [{ type: "Certainty", edge: {} }] } });
  none({ sender: { is: "p1", via: [{ type: "Certainty", where: { colour: { eq: "red" } } }] } });
  none({ sender: { is: "p1", via: [{ type: "Certainty", where: { label: { eq: "x" } } }] } });
  none({ sender: { is: "p1", via: [] } });
  none({ sender: { is: "p1", via: { type: "Certainty" } } });
  // (rows that are not fields in an edge's where: the form has none there)
  none({ sender: { is: "p1", via: [{ type: "Certainty", where: { $any_of: [{ value: { eq: 1 } }, { value: { eq: 2 } }] } }] } });
  // (has none, by such a way: the form's "has none" is of any way)
  none({ sender: { exists: false, via: [{ type: "Certainty" }] } });
  // (all of several, each by another way)
  none({ $not: { $all: [{ sender: { is: "p1", via: [{ type: "Certainty" }] } }, { sender: { is: "p2" } }] } });
  // (on what a document mentions, or what refers to an entity)
  none({ $mentions: { is: "p1", via: [{ type: "Certainty" }] } });
  none({ $incoming: [{ type: "Letter", field: "sender", via: [{ type: "Certainty" }] }] }, "Person");
  // (and the last edge alone, `edge`, still is not)
  none({ sender: { is: "p1", edge: { type: "Certainty" } } });
});

test("an edge model's fields are its own values: no label", () => {
  expect(searchFieldsOf(withEdges, "Weight")).toEqual([
    { name: "note", operators: "text", value: { type: "str" } },
    { name: "heavy", operators: "choice", value: { type: "bool" } },
  ]);
  expect(searchFieldsOf(withEdges, "Letter").find((field) => field.name === "sender")?.edges).toEqual(["Certainty"]);
});

// (the definitions with `$same_as` offered for a Person, as `pangloss-library` offers it for a class a claim of
// identity can name; and the edges of the way, which a widened entity keeps)
const withWidens = {
  ...withEdges,
  searchPatterns: {
    ...withEdges.searchPatterns,
    Person: { ...withEdges.searchPatterns!.Person!, widens: ["$same_as"] },
  },
} as unknown as ModelDefinitions;

const widenCases: [string, NodeSearch][] = [
  ["any of one, widened", { type: "Letter", fields: { sender: { op: "any", entities: [smith], widen: "$same_as" } } }],
  ["any of two, widened", { type: "Letter", fields: { sender: { op: "any", entities: [smith, jones], widen: "$same_as" } } }],
  ["all of two, widened", { type: "Letter", fields: { sender: { op: "all", entities: [smith, jones], widen: "$same_as" } } }],
  [
    "not all of two, widened",
    { type: "Letter", fields: { sender: { op: "all", entities: [smith, jones], widen: "$same_as", not: true } } },
  ],
  ["not any, widened", { type: "Letter", fields: { sender: { op: "any", entities: [smith, jones], widen: "$same_as", not: true } } }],
  [
    "widened, with through and an edge",
    { type: "Letter", fields: { sender: { op: "any", entities: [smith], widen: "$same_as", through: ["Negative"], via: [sure(8)] } } },
  ],
  [
    "widened, and another that is not",
    { type: "Letter", fields: { sender: { op: "any", entities: [smith], widen: "$same_as", and: [{ op: "any", entities: [jones] }] } } },
  ],
  ["of an entity's own relation", { type: "Person", fields: { knows: { op: "any", entities: [jones], widen: "$same_as" } } }],
];

test("an entity picked and widened is a pattern of what the relation points at, one of several an alternative", () => {
  expect(compileSearch(widenCases[0]![1])).toEqual({ sender: { where: { $same_as: "p1" } } });
  expect(compileSearch(widenCases[1]![1])).toEqual({
    sender: { where: { $any_of: [{ $same_as: "p1" }, { $same_as: "p2" }] } },
  });
  expect(compileSearch(widenCases[2]![1])).toEqual({
    sender: { where: { $same_as: "p1" } },
    $all: [{ sender: { where: { $same_as: "p2" } } }],
  });
  expect(compileSearch(widenCases[5]![1])).toEqual({
    sender: {
      where: { $same_as: "p1" },
      through: ["Negative"],
      via: [{ type: "Certainty", where: { value: { gte: 8 } } }],
    },
  });
  // (nothing picked: no condition, widened or not)
  expect(compileSearch({ type: "Letter", fields: { sender: { op: "any", entities: [], widen: "$same_as" } } })).toBeUndefined();
});

test.each(widenCases)("a widened entity read back, as it is stored, keys sorted: %s", (_, form) => {
  const where = compileSearch(form);
  for (const given of [where, sorted(where)]) {
    const read = whereToForm(withWidens, form.type, given as Record<string, unknown>);
    expect(read).not.toBeNull();
    expect(compileSearch(read!)).toEqual(where);
  }
});

test("read back, a widened entity is as it was, but for its label", () => {
  const form: NodeSearch = { type: "Letter", fields: { sender: { op: "any", entities: [smith, jones], widen: "$same_as" } } };
  expect(whereToForm(withWidens, "Letter", compileSearch(form))).toEqual({
    type: "Letter",
    fields: {
      sender: {
        op: "any",
        entities: [
          { type: "Person", id: "p1", label: "" },
          { type: "Person", id: "p2", label: "" },
        ],
        widen: "$same_as",
      },
    },
  });
});

test("a widening the form does not offer there is no form", () => {
  const none = (where: Record<string, unknown>, given = withWidens) => expect(whereToForm(given, "Letter", where)).toBeNull();
  // (not offered for the targets: the library not installed, or a class no claim names)
  none({ sender: { where: { $same_as: "p1" } } }, withEdges);
  // (a key no app offers; two keys; a value that is not an id; an alternative of one, which the form never writes)
  none({ sender: { where: { $alike: "p1" } } });
  none({ sender: { where: { $same_as: "p1", label: { eq: "x" } } } });
  none({ sender: { where: { $same_as: { id: "p1", steps: "one" } } } });
  none({ sender: { where: { $any_of: [{ $same_as: "p1" }] } } });
  none({ sender: { where: { $any_of: [{ $same_as: "p1" }, { $alike: "p2" }] } } });
  // (all of two, one widened and one not: not one condition of the form)
  none({ $not: { $all: [{ sender: { where: { $same_as: "p1" } } }, { sender: { is: "p2" } }] } });
});

test("a relation to entities is offered what its targets are widened by, and one to documents or values nothing", () => {
  const field = (type: string, name: string) => searchFieldsOf(withWidens, type).find((each) => each.name === name)!;
  expect(widensOf(withWidens, field("Letter", "sender"))).toEqual(["$same_as"]);
  expect(widensOf(withWidens, field("Person", "knows"))).toEqual(["$same_as"]);
  expect(widensOf(withWidens, field("Letter", "statements"))).toEqual([]);
  expect(widensOf(withWidens, field("Letter", "year"))).toEqual([]);
  expect(widensOf(withEdges, field("Letter", "sender"))).toEqual([]);
});

// (the definitions with a relation to two kinds of thing, and a subclass of Activity that can be searched and one that
// cannot: what the type of a nested form is checked against)
const twoTargets = (() => {
  const given = structuredClone(definitions) as unknown as {
    models: Record<string, unknown>;
    searchPatterns: Record<string, { fields: Record<string, unknown> }>;
  };
  given.models.Meeting = model("Meeting", { kind: "Document", parent: "Activity" } as never);
  given.models.Hidden = model("Hidden", { kind: "Document", parent: "Activity" } as never);
  given.searchPatterns.Meeting = { kind: "document", fields: {}, orderBy: [] } as never;
  given.searchPatterns.Letter!.fields.about = { operators: "relation", targets: ["Person", "Activity"] };
  return given as unknown as ModelDefinitions;
})();

test("a nested form may be of any target of its relation, or of a subclass of one that can be searched", () => {
  // (of the second target: one of them is enough)
  expect(whereToForm(twoTargets, "Letter", { about: { type: "Activity" } })).toEqual({
    type: "Letter",
    fields: { about: { op: "match", node: { type: "Activity" } } },
  });
  // (below a target)
  expect(whereToForm(twoTargets, "Letter", { about: { type: "Meeting" } })?.fields?.about?.node?.type).toBe("Meeting");
  // (below a target, but not to be searched)
  expect(whereToForm(twoTargets, "Letter", { about: { type: "Hidden" } })).toBeNull();
});

test("a relation asked of only by the wrappers it passes through is a match with nothing in it, or any of no entities", () => {
  expect(whereToForm(definitions, "Letter", { statements: { through: ["Negative"] } })).toEqual({
    type: "Letter",
    fields: { statements: { op: "match", through: ["Negative"] } },
  });
  expect(whereToForm(definitions, "Letter", { sender: { through: ["Negative"] } })).toEqual({
    type: "Letter",
    fields: { sender: { op: "any", entities: [], through: ["Negative"] } },
  });
  // (an empty `through` is none the form makes)
  expect(whereToForm(definitions, "Letter", { sender: { is: "p1", through: [] } })).toBeNull();
});

test("values the form cannot hold are no form", () => {
  const none = (where: Record<string, unknown>) => expect(whereToForm(definitions, "Letter", where)).toBeNull();
  none({ year: { between: [1500] } });
  none({ year: { between: [1500, { gte: 1 }] } });
  none({ kind: { in: [] } });
  none({ kind: { in: ["a", { b: 1 }] } });
  none({ sender: { is_any: ["p1", 2] } });
  none({ sender: { is_any: [] } });
  none({ year: { exists: "yes" } });
  none({ $all: [{}] });
  none({ $all: [{ year: { eq: 1 } }, "x"] });
  none({ $all: { year: { eq: 1 } } });
  // (but each of these the form holds)
  expect(whereToForm(definitions, "Letter", { year: { between: [1500, 1600] } })?.fields?.year).toEqual({ op: "between", value: [1500, 1600] });
  expect(whereToForm(definitions, "Letter", { kind: { in: ["a", "b"] } })?.fields?.kind).toEqual({ op: "in", value: ["a", "b"] });
  expect(whereToForm(definitions, "Letter", { year: { exists: true } })?.fields?.year).toEqual({ op: "exists" });
  expect(whereToForm(definitions, "Letter", { year: { exists: false } })?.fields?.year).toEqual({ op: "missing" });
  expect(whereToForm(definitions, "Letter", { year: { eq: 1 }, $all: [{ year: { lt: 5 } }] })?.fields?.year).toEqual({
    op: "eq",
    value: 1,
    and: [{ op: "lt", value: 5 }],
  });
});

test("no where at all is a form of the type with nothing in it", () => {
  expect(whereToForm(definitions, "Letter", null)).toEqual({ type: "Letter" });
  expect(whereToForm(definitions, "Letter", undefined)).toEqual({ type: "Letter" });
});

test("the entities picked in what refers to it, somewhere, and in a nested form are found and labelled", () => {
  const form: NodeSearch = {
    type: "Person",
    incoming: [{ field: "sender", not: true, node: { type: "Letter", mentions: { op: "any", entities: [{ type: "", id: "i1", label: "" }] } } }],
    somewhere: [{ not: true, node: { type: "Letter", fields: { sender: { op: "all", entities: [{ type: "Person", id: "s1", label: "" }] } } } }],
    fields: { knows: { op: "match", node: { type: "Person", fields: { knows: { op: "all", entities: [{ type: "Person", id: "n1", label: "" }] } } } } },
  };
  expect(pickedIds(form).sort()).toEqual(["i1", "n1", "s1"]);
  const labelled = withLabels(form, [
    { id: "i1", type: "Place", label: "Rome" },
    { id: "s1", type: "Person", label: "Smith" },
    { id: "n1", type: "Person", label: "Nash" },
  ]);
  expect(labelled.incoming?.[0]).toMatchObject({ field: "sender", not: true });
  expect(labelled.incoming?.[0]?.node.mentions?.entities).toEqual([{ type: "Place", id: "i1", label: "Rome" }]);
  expect(labelled.somewhere?.[0]?.not).toBe(true);
  expect(labelled.somewhere?.[0]?.node.fields?.sender?.entities).toEqual([{ type: "Person", id: "s1", label: "Smith" }]);
  expect(labelled.fields?.knows?.node?.fields?.knows?.entities).toEqual([{ type: "Person", id: "n1", label: "Nash" }]);
});
