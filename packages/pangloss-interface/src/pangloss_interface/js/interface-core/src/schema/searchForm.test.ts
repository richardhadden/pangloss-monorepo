import { expect, test } from "vitest";
import type { ModelDefinition, ModelDefinitions } from "../types";
import {
  combineWhere,
  compileRequest,
  compileSearch,
  decodeSearchForm,
  encodeSearchForm,
  extraRowsOf,
  flagsOf,
  flagWords,
  foundTargets,
  incomingSourcesOf,
  newCondition,
  operatorsOf,
  searchFieldsOf,
  semanticSpacesOf,
  spaceChoicesOf,
  throughChoicesOf,
  whereWithout,
  wrappersOf,
} from "./searchForm";
import type { NodeSearch } from "./searchForm";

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
    Negative: model("Negative", { kind: "SemanticSpace" }),
    Spaces: model("Spaces", { kind: "SemanticSpace", abstract: true }),
  },
  enums: {},
  searchPatterns: {
    Letter: {
      kind: "document",
      fields: {
        year: { operators: "compare", value: { type: "int" } },
        sender: { operators: "relation", targets: ["Person"] },
        statements: { operators: "relation", targets: ["Activity"] },
        when: { operators: "relation", targets: ["Day"] },
      },
      orderBy: [],
    },
    Person: { kind: "entity", fields: { knows: { operators: "relation", targets: ["Person"] } }, orderBy: [] },
    Activity: { kind: "document", fields: {}, orderBy: [] },
    Day: { kind: "embedded", fields: { day: { operators: "compare", value: { type: "int" } } }, orderBy: [] },
  },
} as unknown as ModelDefinitions;

test("a type's fields are its label, then those of its pattern; an embedded object has no label", () => {
  expect(searchFieldsOf(definitions, "Letter").map((field) => field.name)).toEqual([
    "label",
    "year",
    "sender",
    "statements",
    "when",
  ]);
  expect(searchFieldsOf(definitions, "Day").map((field) => field.name)).toEqual(["day"]);
  expect(searchFieldsOf(definitions, "Nothing")).toEqual([]);
});

test("a relation to entities can pick them; one to documents or embedded objects is described", () => {
  const [, , sender, statements, when] = searchFieldsOf(definitions, "Letter");
  expect(operatorsOf(definitions, sender!)).toEqual(["any", "all", "match", "exists", "missing"]);
  expect(operatorsOf(definitions, statements!)).toEqual(["match", "exists", "missing"]);
  expect(operatorsOf(definitions, when!)).toEqual(["match", "exists", "missing"]);
});

test("what can refer to an entity: each type and relation once, not from an embedded object", () => {
  expect(incomingSourcesOf(definitions, "Person")).toEqual([
    { model: "Letter", field: "sender" },
    { model: "Person", field: "knows" },
  ]);
});

test("a form with no complete condition is no search", () => {
  expect(compileSearch(undefined)).toBeUndefined();
  expect(compileSearch({ type: "Letter" })).toBeUndefined();
  const unfinished: NodeSearch = {
    type: "Letter",
    fields: {
      label: { op: "contains", value: "  " },
      year: { op: "between", value: ["", ""] },
      sender: { op: "any", entities: [] },
      statements: { op: "match" },
    },
    mentions: { op: "any", entities: [] },
    incoming: [],
  };
  expect(compileSearch(unfinished, "rome")).toBeUndefined();
});

test("each operator is the condition of the API", () => {
  const form: NodeSearch = {
    type: "Letter",
    fields: {
      label: { op: "starts_with", value: "To" },
      year: { op: "gt", value: 1500 },
      kind: { op: "in", value: ["a", "b"] },
      sender: { op: "any", entities: [smith, jones] },
      statements: { op: "exists" },
      when: { op: "missing" },
    },
  };
  expect(compileSearch(form)).toEqual({
    label: { starts_with: "To" },
    year: { gt: 1500 },
    kind: { in: ["a", "b"] },
    sender: { is_any: ["p1", "p2"] },
    statements: { exists: true },
    when: { exists: false },
  });
});

test("a between with one end is that end, inclusive", () => {
  const on = (value: unknown) => compileSearch({ type: "Letter", fields: { year: { op: "between", value } } });
  expect(on([1500, 1600])).toEqual({ year: { between: [1500, 1600] } });
  expect(on([1500, ""])).toEqual({ year: { gte: 1500 } });
  expect(on([null, 1600])).toEqual({ year: { lte: 1600 } });
});

test("all of several entities is a condition for each, in an $all", () => {
  expect(compileSearch({ type: "Letter", fields: { sender: { op: "all", entities: [smith, jones] } } })).toEqual({
    sender: { is: "p1" },
    $all: [{ sender: { is: "p2" } }],
  });
});

test("not negates the whole condition of the field", () => {
  expect(
    compileSearch({
      type: "Letter",
      fields: {
        year: { op: "eq", value: 1500, not: true },
        sender: { op: "all", entities: [smith, jones], not: true },
      },
    }),
  ).toEqual({
    $not: { year: { eq: 1500 } },
    $all: [{ $not: { sender: { is: "p1" }, $all: [{ sender: { is: "p2" } }] } }],
  });
});

test("a nested form is a pattern for what the field points at, and a type alone is one of that type", () => {
  expect(
    compileSearch({
      type: "Letter",
      fields: {
        statements: { op: "match", node: { type: "Activity" } },
        when: { op: "match", node: { type: "Day", fields: { day: { op: "lt", value: 3 } } } },
      },
    }),
  ).toEqual({
    statements: { type: "Activity" },
    when: { type: "Day", where: { day: { lt: 3 } } },
  });
});

test("mentions are of the whole document; any of them, or all", () => {
  expect(compileSearch({ type: "Letter", mentions: { op: "any", entities: [smith, jones] } })).toEqual({
    $mentions: { is_any: ["p1", "p2"] },
  });
  expect(compileSearch({ type: "Letter", mentions: { op: "all", entities: [smith, jones], not: true } })).toEqual({
    $not: { $mentions: { is: "p1" }, $all: [{ $mentions: { is: "p2" } }] },
  });
});

test("what refers to an entity: each pattern must be met; a negated one, by nothing", () => {
  expect(
    compileSearch({
      type: "Person",
      incoming: [
        { field: "sender", node: { type: "Letter", fields: { year: { op: "lt", value: 1600 } } } },
        { node: { type: "Person" } },
        { field: "knows", not: true, node: { type: "Person" } },
      ],
    }),
  ).toEqual({
    $incoming: [
      { type: "Letter", field: "sender", where: { year: { lt: 1600 } } },
      { type: "Person" },
    ],
    $not: { $incoming: [{ type: "Person", field: "knows" }] },
  });
});

test("the words of the text box narrow the form's search, each a condition on the label", () => {
  expect(
    compileSearch({ type: "Letter", fields: { label: { op: "contains", value: "to" } } }, " rome  paris "),
  ).toEqual({
    label: { contains: "to" },
    $all: [{ label: { contains: "rome" } }, { label: { contains: "paris" } }],
  });
});

test("conditions on different keys are one where; the same key again goes into $all", () => {
  expect(combineWhere([{ a: 1 }, { b: 2 }, { a: 3 }, { $all: [{ c: 4 }] }])).toEqual({
    a: 1,
    b: 2,
    $all: [{ c: 4 }, { a: 3 }],
  });
});

test("the form goes into the address and back; an empty one, or one of another type, is none", () => {
  const form: NodeSearch = { type: "Letter", fields: { year: { op: "eq", value: 1500 } } };
  const text = encodeSearchForm(form);
  expect(decodeSearchForm(text, "Letter")).toEqual(form);
  expect(decodeSearchForm(text, "Person")).toBeUndefined();
  expect(encodeSearchForm({ type: "Letter", fields: {}, incoming: [] })).toBeUndefined();
  expect(decodeSearchForm("{not json", "Letter")).toBeUndefined();
  expect(decodeSearchForm("[1]", "Letter")).toBeUndefined();
});

test("two conditions on one field are both needed, each negated on its own", () => {
  expect(
    compileSearch({
      type: "Letter",
      fields: { year: { op: "gte", value: 1500, and: [{ op: "eq", value: 1550, not: true }, { op: "lt", value: "" }] } },
    }),
  ).toEqual({ year: { gte: 1500 }, $not: { year: { eq: 1550 } } });
});

test("a group of alternatives is an $any_of of those with something in them", () => {
  const year = (value: number): NodeSearch => ({ type: "Letter", fields: { year: { op: "eq", value } } });
  expect(compileSearch({ type: "Letter", anyOf: [[year(1500), year(1600), { type: "Letter" }]] })).toEqual({
    $any_of: [{ year: { eq: 1500 } }, { year: { eq: 1600 } }],
  });
  // (one alternative is that alternative)
  expect(compileSearch({ type: "Letter", anyOf: [[year(1500), { type: "Letter" }]] })).toEqual({ year: { eq: 1500 } });
  expect(compileSearch({ type: "Letter", anyOf: [[{ type: "Letter" }]] })).toBeUndefined();
});

test("documents somewhere inside; a negated one, nowhere", () => {
  expect(
    compileSearch({
      type: "Letter",
      somewhere: [
        { node: { type: "Activity" } },
        { not: true, node: { type: "Day", fields: { day: { op: "eq", value: 1 } } } },
      ],
    }),
  ).toEqual({
    $not: { $somewhere: [{ type: "Day", where: { day: { eq: 1 } } }] },
    $somewhere: [{ type: "Activity" }],
  });
});

test("through goes with the relation's condition, or alone; spaces are of the node", () => {
  expect(
    compileSearch({
      type: "Letter",
      fields: {
        statements: { op: "match", through: ["Negative"], node: { type: "Activity", spaces: ["Negative"] } },
        sender: { op: "any", through: ["Negative"], entities: [] },
      },
    }),
  ).toEqual({
    statements: { type: "Activity", where: { $spaces: ["Negative"] }, through: ["Negative"] },
    sender: { through: ["Negative"] },
  });
});

test("the wrappers a relation can pass through, and the semantic spaces of the project", () => {
  expect(wrappersOf(definitions, "Letter", "statements")).toEqual(["Causes", "Negative"]);
  expect(wrappersOf(definitions, "Letter", "year")).toEqual([]);
  expect(semanticSpacesOf(definitions)).toEqual(["Negative"]);
});

test("an order alone is a search; the words of the text box are its conditions", () => {
  expect(compileRequest({ type: "Letter" })).toBeUndefined();
  expect(compileRequest({ type: "Letter", order: [{ field: "year", direction: "desc" }, { field: "" }] }, "rome")).toEqual({
    where: { label: { contains: "rome" } },
    orderBy: [{ field: "year", direction: "desc" }],
  });
  expect(compileRequest({ type: "Letter", fields: { year: { op: "eq", value: 1 } } })).toEqual({
    where: { year: { eq: 1 } },
  });
  expect(encodeSearchForm({ type: "Letter", order: [{ field: "year" }] })).toBeDefined();
});

test("of the types a relation can point at, those found: a type below one of them too, and nothing else", () => {
  const tree = {
    models: {
      Statement: { name: "Statement", parent: null },
      Transfer: { name: "Transfer", parent: "Statement" },
      Gift: { name: "Gift", parent: "Transfer" },
      Meeting: { name: "Meeting", parent: "Statement" },
      Person: { name: "Person", parent: null },
    },
  } as unknown as ModelDefinitions;
  // (not known yet: all of them)
  expect(foundTargets(tree, ["Transfer", "Meeting"], undefined)).toEqual(["Transfer", "Meeting"]);
  expect(foundTargets(tree, ["Transfer", "Meeting"], { Meeting: 2, Gift: 1, Person: 5 })).toEqual(["Gift", "Meeting"]);
  expect(foundTargets(tree, ["Statement"], {})).toEqual([]);
});

test("the types found in a field depend on the rest of its node's form, not on the field itself", () => {
  const node: NodeSearch = {
    type: "Letter",
    fields: {
      year: { op: "gt", value: 1500 },
      statements: { op: "match", node: { type: "Activity" } },
    },
    order: [{ field: "year" }],
  };
  expect(whereWithout(node, "statements")).toEqual({ year: { gt: 1500 } });
  expect(whereWithout(node, "year")).toEqual({ statements: { type: "Activity" } });
  expect(whereWithout(undefined, "year")).toEqual({});
});

test("what a form can add, as it is added", () => {
  // (an order only where the type has fields to order by: this Letter has none)
  expect(extraRowsOf(definitions, "Letter", { root: true })).toEqual(["mentions", "somewhere", "anyOf"]);
  expect(extraRowsOf(definitions, "Letter", { root: true, alternative: true })).toEqual(["mentions", "somewhere"]);
  expect(extraRowsOf(definitions, "Person", {})).toEqual(["incoming", "anyOf"]);
  const [year, sender] = ["year", "sender"].map((name) => searchFieldsOf(definitions, "Letter").find((f) => f.name === name)!);
  expect(newCondition(definitions, year!)).toEqual({ op: "eq" });
  expect(newCondition(definitions, sender!)).toEqual({ op: "any" });
});

test("a wrapper is offered to pass through only if some value of the relation does not: else it is no condition", () => {
  const document = (type: string) => ({ kind: "document", type, edgeModel: null });
  const wrapper = (kind: string, type: string, ...inner: unknown[]) => ({
    kind,
    type,
    edgeModel: null,
    params: { T: { typeVar: "T", options: inner } },
  });
  const models = {
    models: {
      Factoid: {
        name: "Factoid",
        kind: "Document",
        fields: [
          // (only ever at a page: AtPage is passed through by every source)
          { name: "source", kind: "relation", options: [wrapper("reifiedRelation", "AtPage", document("Book"))] },
          // (a statement plain, or in a Negative, or a Hypothetical inside a Negative)
          {
            name: "statements",
            kind: "relation",
            options: [
              document("Statement"),
              wrapper("semanticSpace", "Negative", document("Statement"), wrapper("semanticSpace", "Hypothetical", document("Statement"))),
            ],
          },
          // (only ever in a Negative, then perhaps a Hypothetical inside it)
          {
            name: "denied",
            kind: "relation",
            options: [wrapper("semanticSpace", "Negative", document("Statement"), wrapper("semanticSpace", "Hypothetical", document("Statement")))],
          },
        ],
      },
      Negative: { name: "Negative", kind: "SemanticSpace" },
      Hypothetical: { name: "Hypothetical", kind: "SemanticSpace" },
      AtPage: { name: "AtPage", kind: "ReifiedRelation" },
    },
  } as unknown as ModelDefinitions;
  expect(wrappersOf(models, "Factoid", "source")).toEqual(["AtPage"]);
  expect(throughChoicesOf(models, "Factoid", "source")).toEqual([]);
  expect(throughChoicesOf(models, "Factoid", "statements")).toEqual(["Hypothetical", "Negative"]);
  expect(throughChoicesOf(models, "Factoid", "denied")).toEqual(["Hypothetical"]);
  // (the spaces what it points at can be inside: the same, the spaces only)
  expect(spaceChoicesOf(models, "Factoid", "statements")).toEqual(["Hypothetical", "Negative"]);
  expect(spaceChoicesOf(models, "Factoid", "source")).toEqual([]);
  expect(spaceChoicesOf(models, "Factoid", "denied")).toEqual(["Hypothetical"]);
});

test("a yes-or-no filter an installed app adds is a key of the where, as it is set", () => {
  const withFlags = {
    ...definitions,
    searchPatterns: { AbstractFactoid: { kind: "document", fields: {}, orderBy: [], flags: ["$derived_document"] } },
  } as unknown as ModelDefinitions;
  expect(flagsOf(withFlags, "AbstractFactoid")).toEqual(["$derived_document"]);
  expect(flagsOf(withFlags, "Letter")).toEqual([]);
  expect(flagWords("$derived_document")).toBe("Derived document");
  const form: NodeSearch = { type: "AbstractFactoid", flags: { $derived_document: false } };
  expect(compileSearch(form)).toEqual({ $derived_document: false });
  expect(compileSearch({ ...form, flags: { $derived_document: true } }, "rome")).toEqual({
    $derived_document: true,
    label: { contains: "rome" },
  });
  // (it is kept in the address, alone too; with none set there is nothing to keep)
  expect(decodeSearchForm(encodeSearchForm(form), "AbstractFactoid")).toEqual(form);
  expect(encodeSearchForm({ type: "AbstractFactoid", flags: {} })).toBeUndefined();
  expect(compileSearch({ type: "AbstractFactoid", flags: {} })).toBeUndefined();
});

// (found by Stryker, 2026-12-17: the operators of a list of values, the keys that widen an entity, the order of what
// can refer to an entity, which rows a form has, a group's first alternatives, empty and malformed values, and what
// the address may hold)
import {
  compileOrder,
  documentTypesOf,
  newRow,
  orderFieldsOf,
  targetsEntities,
  widensOf,
} from "./searchForm";

const widening = {
  ...definitions,
  searchPatterns: {
    ...definitions.searchPatterns,
    Person: { ...definitions.searchPatterns!.Person!, widens: ["$same_as", "$kin"] },
    Group: { kind: "entity", fields: {}, orderBy: ["label"], widens: ["$same_as"] },
  },
} as unknown as ModelDefinitions;

test("each kind of field has its operators, the first the one it starts with", () => {
  expect(operatorsOf(definitions, { name: "x", operators: "text", value: { type: "str" } } as never)).toEqual([
    "contains", "starts_with", "eq", "exists", "missing",
  ]);
  expect(operatorsOf(definitions, { name: "x", operators: "choice" } as never)).toEqual(["in", "exists", "missing"]);
  expect(operatorsOf(definitions, { name: "x", operators: "items" } as never)).toEqual(["contains", "exists", "missing"]);
});

test("an entity picked is widened by the keys the export names for every target, each once, in order; none where a target is no entity", () => {
  const field = (targets: string[] | undefined) => ({ name: "x", operators: "relation", targets }) as never;
  expect(widensOf(widening, field(["Person", "Group"]))).toEqual(["$kin", "$same_as"]);
  expect(widensOf(widening, field(["Person", "Activity"]))).toEqual([]);
  expect(widensOf(widening, field([]))).toEqual([]);
  expect(widensOf(widening, field(undefined))).toEqual([]);
  // (a relation with no targets, or one target that is no entity, is described, not picked)
  expect(targetsEntities(widening, field([]))).toBe(false);
  expect(targetsEntities(widening, field(["Person", "Activity"]))).toBe(false);
  expect(targetsEntities(widening, field(["Person", "Group"]))).toBe(true);
});

test("what can refer to an entity is in order of the class, then the field", () => {
  const two = {
    ...definitions,
    models: {
      ...definitions.models,
      Person: model("Person", {
        incoming: [
          { name: "b", key: "b", sources: [{ model: "Letter", field: "sender", viaReified: false }] },
          { name: "a", key: "a", sources: [{ model: "Activity", field: "doer", viaReified: false }, { model: "Letter", field: "about", viaReified: false }] },
        ],
      }),
    },
  } as unknown as ModelDefinitions;
  expect(incomingSourcesOf(two, "Person")).toEqual([
    { model: "Activity", field: "doer" },
    { model: "Letter", field: "about" },
    { model: "Letter", field: "sender" },
  ]);
  expect(incomingSourcesOf(two, "Nothing")).toEqual([]);
});

test("an entity nothing can refer to has no row for it; a nested document has no row of spaces where there are none", () => {
  const lonely = {
    ...definitions,
    models: { ...definitions.models, Person: model("Person") },
  } as unknown as ModelDefinitions;
  expect(extraRowsOf(lonely, "Person", {})).not.toContain("incoming");
  expect(extraRowsOf(definitions, "Person", {})).toContain("incoming");
  expect(extraRowsOf(definitions, "Activity", { spaces: [] })).not.toContain("spaces");
  expect(extraRowsOf(definitions, "Activity", { spaces: ["Negative"] })).toContain("spaces");
});

test("a group of alternatives starts with two of the type, each its own; other rows start empty", () => {
  const group = newRow(definitions, "Letter", "anyOf") as unknown[][];
  expect(group).toEqual([[{ type: "Letter" }, { type: "Letter" }]]);
  expect(group[0]![0]).not.toBe(group[0]![1]);
  expect(newRow(definitions, "Letter", "incoming")).toEqual([]);
});

test("the order of a search: each field chosen, ascending unless said; one without a field is left out", () => {
  expect(
    compileOrder({ type: "Letter", order: [{ field: "year" }, { field: "label", direction: "desc" }, { field: "" }] } as never),
  ).toEqual([
    { field: "year", direction: "asc" },
    { field: "label", direction: "desc" },
  ]);
  expect(compileOrder(undefined)).toEqual([]);
  expect(orderFieldsOf(widening, "Group")).toEqual(["label"]);
  expect(orderFieldsOf(widening, "Nothing")).toEqual([]);
  expect(documentTypesOf(definitions)).toEqual(["Activity", "Letter"]);
});

test("an empty choice, a negated condition with nothing in it, and a flag that is not yes or no are no conditions", () => {
  const search = (fields: Record<string, unknown>, more: Record<string, unknown> = {}) =>
    compileSearch({ type: "Letter", fields, ...more } as never);
  expect(search({ kind: { op: "in", value: [] } })).toBeUndefined();
  expect(search({ kind: { op: "in", value: ["a"] } })).toEqual({ kind: { in: ["a"] } });
  expect(search({ year: { op: "eq", value: "", not: true } })).toBeUndefined();
  expect(search({}, { flags: { $derived_document: "yes" } })).toBeUndefined();
  expect(search({}, { flags: { $derived_document: false } })).toEqual({ $derived_document: false });
});

test("the edges of a relation's way leave out an item with no type", () => {
  expect(
    compileSearch({
      type: "Letter",
      fields: { sender: { op: "any", entities: [smith], via: [null, { type: "" }, { type: "Likelihood" }] } },
    } as never),
  ).toEqual({ sender: { is_any: ["p1"], via: [{ type: "Likelihood" }] } });
});

test("a group of alternatives with one that has something in it is that one, not an $any_of", () => {
  const year = (value: number) => ({ type: "Letter", fields: { year: { op: "eq", value } } });
  expect(compileSearch({ type: "Letter", anyOf: [[year(1500), { type: "Letter" }]] } as never)).toEqual({ year: { eq: 1500 } });
});

test("all of no entities, with no way asked of, is no condition", () => {
  expect(compileSearch({ type: "Letter", fields: { sender: { op: "all", entities: [] } } } as never)).toBeUndefined();
  expect(compileSearch({ type: "Letter", fields: { sender: { op: "all" } } } as never)).toBeUndefined();
});

test("the words of the text box are split on any run of space", () => {
  const form = { type: "Letter", fields: { year: { op: "eq", value: 1500 } } } as never;
  // (three words, whatever is between them: no empty word, no word that is a space)
  expect(compileSearch(form, "  John   of\tLeith ")).toEqual({
    year: { eq: 1500 },
    label: { contains: "John" },
    $all: [{ label: { contains: "of" } }, { label: { contains: "Leith" } }],
  });
});

test("a form kept in the address only when something is in it; what the address holds is read only as a form of the type", () => {
  expect(encodeSearchForm({ type: "Letter", incoming: [{ node: { type: "Person" } }] } as never)).toBeDefined();
  expect(encodeSearchForm({ type: "Letter", somewhere: [{ node: { type: "Activity" } }] } as never)).toBeDefined();
  expect(encodeSearchForm({ type: "Letter", anyOf: [[{ type: "Letter" }]] } as never)).toBeDefined();
  expect(encodeSearchForm({ type: "Letter", flags: { $x: true } } as never)).toBeDefined();
  expect(encodeSearchForm({ type: "Letter" } as never)).toBeUndefined();
  expect(decodeSearchForm("", "Letter")).toBeUndefined();
  expect(decodeSearchForm("null", "Letter")).toBeUndefined();
  expect(decodeSearchForm("[]", "Letter")).toBeUndefined();
  expect(decodeSearchForm("3", "Letter")).toBeUndefined();
  expect(decodeSearchForm("{not json", "Letter")).toBeUndefined();
  expect(decodeSearchForm('{"type":"Letter"}', "Letter")).toEqual({ type: "Letter" });
});
