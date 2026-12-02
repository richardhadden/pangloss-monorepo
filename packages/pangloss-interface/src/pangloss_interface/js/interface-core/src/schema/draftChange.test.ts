import { expect, test } from "vitest";
import type { ModelDefinition, ModelDefinitions } from "../types";
import {
  applyChange,
  applyChanges,
  changeFor,
  changesBetween,
  checkChange,
  draftKeys,
  findNode,
  isDraftChange,
  newKey,
  withKeys,
} from "./draftChange";
import type { DraftChange, DraftEdit } from "./draftChange";
import type { FormData } from "./formValue";
import { getAt, removeAt, setAt } from "./formValue";

const model = (name: string, extra: Partial<ModelDefinition> = {}) =>
  ({ name, kind: "Document", parent: null, abstract: false, concreteTypes: [name], fields: [], incoming: [], ...extra }) as ModelDefinition;
const field = (key: string, kind: string, extra: object = {}) => ({ name: key, key, kind, readOnly: false, ...extra }) as never;

// A Factoid has a text, a stored search (a literal that is an object with a `type`), tags, a field something else
// keeps, a source (one) and statements; an Activity has a place, people (entities, with properties of the relation),
// roles (reified relations) and a day (embedded)
const definitions = {
  models: {
    Factoid: model("Factoid", {
      fields: [
        field("text", "literal"),
        field("pattern", "literal"),
        field("tags", "list"),
        field("zoteroKey", "literal", { readOnly: true }),
        field("count", "literal", { readOnly: true, computed: true }),
        field("source", "relation"),
        field("statements", "relation"),
      ],
      incoming: [{ key: "citedIn" }] as never,
    }),
    Activity: model("Activity", {
      fields: [field("place", "literal"), field("people", "relation"), field("roles", "relation"), field("when", "embedded")],
    }),
    InRole: model("InRole", { kind: "ReifiedRelation", fields: [field("role", "literal"), field("target", "relation")] }),
    Hypothetical: model("Hypothetical", { kind: "SemanticSpace", fields: [field("contents", "relation")] }),
    Person: model("Person", { kind: "Entity", fields: [field("memberOf", "relation")] }),
    Day: model("Day", { kind: "Embedded", fields: [field("year", "literal")] }),
  },
  enums: {},
} as unknown as ModelDefinitions;

const person = (id: string, extra: FormData = {}): FormData => ({ type: "Person", id, label: `Person ${id}`, ...extra });
const activity = (id: string, place: string, extra: FormData = {}): FormData => ({
  type: "Activity",
  id,
  place,
  people: [],
  roles: [],
  ...extra,
});
const factoid = (extra: FormData = {}): FormData => ({
  type: "Factoid",
  id: "f1",
  label: "A factoid",
  text: "one",
  tags: ["a", "b"],
  changedSinceCited: true,
  statements: [
    activity("a1", "York", { people: [person("p1"), person("p2", { edgeProperties: { level: 1 } })], when: { type: "Day", id: "d1", year: 1500 } }),
    activity("a2", "Leeds", { roles: [{ type: "InRole", id: "r1", role: "witness", target: [person("p1")] }] }),
    { type: "Hypothetical", id: "h1", contents: [activity("a3", "Hull")] },
  ],
  meta: { version: 1 },
  ...extra,
});

const change = (draft: FormData, edit: DraftEdit) => changeFor(definitions, draft, edit);
const set = (path: (string | number)[], value: unknown): DraftEdit => ({ op: "set", path, value });
const remove = (path: (string | number)[]): DraftEdit => ({ op: "remove", path });
// (what a form does to its own copy: by path)
const byPath = (draft: FormData, edit: DraftEdit): FormData => {
  const next = structuredClone(draft);
  if (edit.op === "set") setAt(next, edit.path, edit.value);
  else removeAt(next, edit.path);
  return next;
};
const applied = (draft: FormData, ...changes: unknown[]): FormData => {
  const result = applyChanges(definitions, draft, changes);
  if ("refused" in result) throw new Error(`refused: ${result.refused} at ${result.at}`);
  return result.draft;
};

test("a write is said by the nearest part with an id around it, and never by a place in a list", () => {
  const draft = factoid();
  expect(change(draft, set(["text"], "two"))).toEqual({ op: "set", steps: ["text"], value: "two" });
  expect(change(draft, set(["statements", 1, "place"], "Ripon"))).toEqual({ op: "set", node: "a2", steps: ["place"], value: "Ripon" });
  // (inside a reified relation inside a statement, and inside a statement inside a semantic space)
  expect(change(draft, set(["statements", 1, "roles", 0, "role"], "host"))).toEqual({ op: "set", node: "r1", steps: ["role"], value: "host" });
  expect(change(draft, set(["statements", 2, "contents", 0, "place"], "Hedon"))).toEqual({ op: "set", node: "a3", steps: ["place"], value: "Hedon" });
  // (an embedded value that was saved has an id, and is a part)
  expect(change(draft, set(["statements", 0, "when", "year"], 1501))).toEqual({ op: "set", node: "d1", steps: ["year"], value: 1501 });
  // (a part itself is said from what it is in: put another in its place, or take it out)
  expect(change(draft, set(["statements", 1], activity("a2", "Ripon")))).toMatchObject({ op: "set", steps: ["statements", { id: "a2" }] });
  expect(change(draft, remove(["statements", 2, "contents", 0]))).toEqual({ op: "remove", node: "h1", steps: ["contents", { id: "a3" }] });
});

test("a reference to an entity is no part: it is an item of its list, by the entity's id", () => {
  const draft = factoid();
  expect(change(draft, set(["statements", 0, "people", 1, "edgeProperties", "level"], 2))).toEqual({
    op: "set",
    node: "a1",
    steps: ["people", { id: "p2" }, "edgeProperties", "level"],
    value: 2,
  });
  expect(change(draft, remove(["statements", 0, "people", 0]))).toEqual({ op: "remove", node: "a1", steps: ["people", { id: "p1" }] });
  // (the same person in two places of the draft: each is found in its own list)
  const next = applied(draft, change(draft, remove(["statements", 0, "people", 0])));
  expect(getAt(next, ["statements", 0, "people"])).toEqual([person("p2", { edgeProperties: { level: 1 } })]);
  expect(getAt(next, ["statements", 1, "roles", 0, "target"])).toEqual([person("p1")]);
});

test("a write just past the end of a list is an add, and goes to the end of the list as it then is", () => {
  const draft = factoid();
  const added = change(draft, set(["statements", 3], activity("a9", "Selby")));
  expect(added).toEqual({ op: "add", steps: ["statements"], value: activity("a9", "Selby") });
  // (someone else added one first)
  const other = applied(draft, { op: "add", steps: ["statements"], value: activity("a8", "Goole") });
  expect((applied(other, added).statements as FormData[]).map((each) => each.id)).toEqual(["a1", "a2", "h1", "a8", "a9"]);
  // (after a named item; one that is gone by then, at the end)
  const after = (id: string) => applied(draft, { op: "add", steps: ["statements"], value: activity("a9", "Selby"), after: id });
  expect((after("a1").statements as FormData[]).map((each) => each.id)).toEqual(["a1", "a9", "a2", "h1"]);
  expect((after("zz").statements as FormData[]).map((each) => each.id)).toEqual(["a1", "a2", "h1", "a9"]);
  // (a list that is not there yet is made)
  const first = change(factoid({ source: undefined }), set(["notes", 0], "x"));
  expect(first).toEqual({ op: "add", steps: ["notes"], value: "x" });
  expect(change(draft, set(["tags", 2], "c"))).toEqual({ op: "add", steps: ["tags"], value: "c" });
  expect(applied(draft, change(draft, set(["tags", 2], "c"))).tags).toEqual(["a", "b", "c"]);
});

test("what has no id is changed as its whole list", () => {
  const draft = factoid();
  expect(change(draft, set(["tags", 0], "z"))).toEqual({ op: "set", steps: ["tags"], value: ["z", "b"] });
  expect(change(draft, remove(["tags", 0]))).toEqual({ op: "set", steps: ["tags"], value: ["b"] });
  // (an entity not yet chosen in a list, then chosen)
  const picking = factoid({ statements: [activity("a1", "York", { people: [person("p1"), { type: "Person" }] })] });
  expect(change(picking, set(["statements", 0, "people", 1], person("p3")))).toEqual({
    op: "set",
    node: "a1",
    steps: ["people"],
    value: [person("p1"), person("p3")],
  });
  // (deep inside a new node with no id: the whole list it is in)
  const fresh = factoid({ statements: [activity("a1", "York"), { type: "Activity", place: "", people: [] }] });
  expect(change(fresh, set(["statements", 1, "place"], "Thirsk"))).toEqual({
    op: "set",
    steps: ["statements"],
    value: [activity("a1", "York"), { type: "Activity", place: "Thirsk", people: [] }],
  });
  // (an entity twice in one list: which one is meant cannot be said by its id)
  const twice = factoid({ statements: [activity("a1", "York", { people: [person("p1"), person("p1")] })] });
  expect(change(twice, remove(["statements", 0, "people", 1]))).toEqual({ op: "set", node: "a1", steps: ["people"], value: [person("p1")] });
});

test("a change made by keys leaves the draft as the write by path does", () => {
  const draft = factoid();
  const edits: DraftEdit[] = [
    set(["text"], "two"),
    set(["label"], "Another"),
    set(["tags", 1], "z"),
    remove(["tags", 0]),
    set(["tags", 2], "c"),
    set(["source"], { type: "Activity", id: "s1", place: "Bath" }),
    set(["statements", 0, "place"], "Ripon"),
    set(["statements", 0, "people", 1, "edgeProperties", "level"], 3),
    set(["statements", 0, "people", 0, "edgeProperties", "level"], 3),
    set(["statements", 0, "when", "year"], 1600),
    set(["statements", 0, "when"], { type: "Day", year: 1700 }),
    set(["statements", 1, "roles", 0, "target", 1], person("p4")),
    set(["statements", 1, "roles", 1], { type: "InRole", id: "r2", role: "host", target: [] }),
    remove(["statements", 1, "roles", 0]),
    remove(["statements", 1]),
    remove(["statements", 0, "when"]),
    set(["statements", 2], { type: "Hypothetical", id: "h1", contents: [] }),
    set(["statements", 3], activity("a9", "Selby")),
  ];
  for (const edit of edits) expect(applied(draft, change(draft, edit)), JSON.stringify(edit)).toEqual(byPath(draft, edit));
});

test("a change finds its node wherever the node is by then", () => {
  const draft = factoid();
  const typed = change(draft, set(["statements", 2, "contents", 0, "place"], "Hedon"));
  // (meanwhile: a statement added and one removed above it, and the node moved out of its space into the statements)
  const moved = applied(
    draft,
    { op: "remove", steps: ["statements", { id: "a1" }] },
    { op: "remove", node: "h1", steps: ["contents", { id: "a3" }] },
    { op: "add", steps: ["statements"], value: activity("a3", "Hull"), after: "a2" },
  );
  const next = applied(moved, typed);
  expect((next.statements as FormData[]).map((each) => [each.id, each.place])).toEqual([["a2", "Leeds"], ["a3", "Hedon"], ["h1", undefined]]);
  // (by path, it would have gone to the wrong place, or nowhere)
  expect(findNode(definitions, next, "a3")?.place).toBe("Hedon");
});

test("what a change names that is gone: a set and an add are refused, a remove has nothing to do", () => {
  const draft = factoid();
  const gone = applied(draft, { op: "remove", steps: ["statements", { id: "a2" }] });
  const refusal = (given: unknown) => {
    const result = applyChanges(definitions, gone, [given]);
    return "refused" in result ? result.refused : undefined;
  };
  expect(refusal({ op: "set", node: "a2", steps: ["place"], value: "Ripon" })).toBe("gone");
  expect(refusal({ op: "set", node: "r1", steps: ["role"], value: "host" })).toBe("gone");
  expect(refusal({ op: "add", node: "a2", steps: ["people"], value: person("p5") })).toBe("gone");
  expect(refusal({ op: "set", steps: ["statements", { id: "a2" }], value: activity("a2", "Ripon") })).toBe("gone");
  expect(refusal({ op: "set", node: "a1", steps: ["people", { id: "p9" }, "edgeProperties", "level"], value: 1 })).toBe("gone");
  expect(applied(gone, { op: "remove", node: "a2", steps: ["place"] })).toEqual(gone);
  expect(applied(gone, { op: "remove", steps: ["statements", { id: "a2" }] })).toEqual(gone);
  expect(applied(gone, { op: "remove", node: "a1", steps: ["people", { id: "p9" }] })).toEqual(gone);
  expect(applied(gone, { op: "remove", steps: ["source", "place"] })).toEqual(gone);
  expect(refusal({ op: "add", steps: ["text"], value: "x" })).toBe("not_a_list");
});

test("a change is checked against the models", () => {
  const draft = factoid();
  const check = (given: unknown) => checkChange(definitions, draft, given);
  expect(check({ op: "set", steps: ["text"], value: "x" })).toBeUndefined();
  expect(check({ op: "set", steps: ["label"], value: "x" })).toBeUndefined();
  expect(check({ op: "set", node: "d1", steps: ["type"], value: "Day" })).toBeUndefined();
  // (a key the read gave, which is no field)
  expect(check({ op: "set", steps: ["changedSinceCited"], value: false })).toBeUndefined();
  expect(check({ op: "set", steps: ["nothing"], value: 1 })).toBe("no_such_field");
  expect(check({ op: "add", node: "a1", steps: ["nothing"], value: 1 })).toBe("no_such_field");
  expect(check({ op: "set", steps: ["zoteroKey"], value: "x" })).toBe("read_only");
  expect(check({ op: "remove", steps: ["count"] })).toBe("read_only");
  expect(check({ op: "set", steps: ["citedIn"], value: [] })).toBe("read_only");
  expect(check({ op: "set", node: "a1", steps: ["id"], value: "a2" })).toBe("read_only");
  expect(check({ op: "set", steps: ["meta", "version"], value: 9 })).toBe("read_only");
  // (a node of a class the models do not have: only its id and its meta are kept from it)
  const unknown = factoid({ source: { type: "Elsewhere", id: "e1" } });
  expect(checkChange(definitions, unknown, { op: "set", node: "e1", steps: ["anything"], value: 1 })).toBeUndefined();
  expect(checkChange(definitions, unknown, { op: "set", node: "e1", steps: ["id"], value: 1 })).toBe("read_only");
  // (refused, and nothing changed)
  const before = structuredClone(draft);
  expect(applyChange(definitions, draft, { op: "set", steps: ["zoteroKey"], value: "x" })).toBe("read_only");
  expect(draft).toEqual(before);
});

test("what is not a change is refused by its shape", () => {
  const bad: unknown[] = [
    null,
    "set",
    {},
    { op: "move", steps: ["text"] },
    { op: "set", steps: [], value: 1 },
    { op: "set", steps: "text", value: 1 },
    { op: "set", steps: ["statements", 1, "place"], value: 1 },
    { op: "set", steps: [{ id: "a1" }, "place"], value: 1 },
    { op: "set", steps: ["statements", { id: 1 }], value: 1 },
    { op: "set", steps: ["statements", { id: "a1", more: 1 }], value: 1 },
    { op: "set", node: 1, steps: ["text"], value: 1 },
    { op: "set", steps: ["text"], value: 1, after: "a1" },
    { op: "remove", steps: ["text"], value: 1 },
    { op: "add", steps: ["statements", { id: "a1" }], value: 1 },
    { op: "add", steps: ["statements"], value: 1, after: 1 },
  ];
  for (const each of bad) {
    expect(isDraftChange(each), JSON.stringify(each)).toBe(false);
    expect(checkChange(definitions, factoid(), each)).toBe("malformed");
  }
  expect(isDraftChange({ op: "set", steps: ["text"], value: undefined })).toBe(true);
  expect(isDraftChange({ op: "set", steps: ["text"] })).toBe(true);
});

test("the changes of one act are made all or none, and the draft given is left as it was", () => {
  const draft = factoid();
  const before = structuredClone(draft);
  const result = applyChanges(definitions, draft, [
    { op: "set", steps: ["text"], value: "two" },
    { op: "set", node: "zz", steps: ["place"], value: "Ripon" },
  ]);
  expect(result).toEqual({ refused: "gone", at: 1 });
  expect(draft).toEqual(before);
  // (a later change of the act may be in what an earlier one added)
  const next = applied(
    draft,
    { op: "add", steps: ["statements"], value: activity("a9", "Selby") },
    { op: "set", node: "a9", steps: ["place"], value: "Goole" },
  );
  expect(findNode(definitions, next, "a9")?.place).toBe("Goole");
  expect(draft).toEqual(before);
  // (what is put in is a copy: changing it afterwards changes no draft)
  const value = activity("a7", "Howden");
  const held = applied(draft, { op: "add", steps: ["statements"], value });
  value.place = "changed";
  expect(findNode(definitions, held, "a7")?.place).toBe("Howden");
});

test("two parts of a draft may not have one id; two references to one entity may", () => {
  const draft = factoid();
  expect(applyChanges(definitions, draft, [{ op: "add", steps: ["statements"], value: activity("a1", "York again") }])).toEqual({
    refused: "duplicate_key",
    at: 0,
  });
  expect(applyChanges(definitions, draft, [{ op: "add", node: "h1", steps: ["contents"], value: activity("a2", "Leeds again") }])).toEqual({
    refused: "duplicate_key",
    at: 0,
  });
  // (cut and pasted in one act: taken out, then put in elsewhere with its ids)
  const moved = applied(
    draft,
    { op: "remove", steps: ["statements", { id: "a2" }] },
    { op: "add", node: "h1", steps: ["contents"], value: getAt(draft, ["statements", 1]) },
  );
  expect(draftKeys(definitions, moved).sort()).toEqual(draftKeys(definitions, draft).sort());
  expect("draft" in applyChanges(definitions, draft, [{ op: "add", node: "a2", steps: ["people"], value: person("p1") }])).toBe(true);
});

test("the keys of a draft are of its parts: not of entities referred to, nor of what a literal holds", () => {
  const draft = factoid({ pattern: { type: "Activity", id: "not-a-part" }, source: person("p7", { memberOf: [{ type: "InRole", id: "not-ours" }] }) });
  expect(draftKeys(definitions, draft).sort()).toEqual(["a1", "a2", "a3", "d1", "f1", "h1", "r1"]);
  expect(findNode(definitions, draft, "p1")).toBeUndefined();
  expect(findNode(definitions, draft, "not-a-part")).toBeUndefined();
  expect(findNode(definitions, draft, undefined)).toBe(draft);
  expect(findNode(definitions, draft, "f1")).toBe(draft);
  // (the head of an entity's form is the entity, and what it holds are parts)
  const head = person("p7", { memberOf: [{ type: "InRole", id: "r7", role: "x", target: [person("p1")] }] });
  expect(draftKeys(definitions, head).sort()).toEqual(["p7", "r7"]);
  expect(changeFor(definitions, head, set(["memberOf", 0, "role"], "y"))).toEqual({ op: "set", node: "r7", steps: ["role"], value: "y" });
});

test("every new node is given an id, from the top down; what is no node is left alone", () => {
  let count = 0;
  const makeId = () => `new-${(count += 1)}`;
  const value = {
    type: "Hypothetical",
    contents: [
      {
        type: "Activity",
        place: "",
        people: [{ type: "Person" }, person("p1", { edgeProperties: { level: 1 } })],
        roles: [{ type: "InRole", role: "", target: [person("p2")] }, { type: "InRole", id: "kept", target: [] }],
        when: { type: "Day", year: 1500 },
      },
    ],
  };
  const keyed = withKeys(definitions, value, makeId);
  expect(keyed).toEqual({
    id: "new-1",
    type: "Hypothetical",
    contents: [
      {
        id: "new-2",
        type: "Activity",
        place: "",
        people: [{ type: "Person" }, person("p1", { edgeProperties: { level: 1 } })],
        roles: [{ id: "new-3", type: "InRole", role: "", target: [person("p2")] }, { type: "InRole", id: "kept", target: [] }],
        when: { type: "Day", year: 1500 },
      },
    ],
  });
  // (a copy: what was given is as it was)
  expect(value).not.toHaveProperty("id");
  // (a literal that is an object with a type gets none)
  expect(withKeys(definitions, { type: "Factoid", id: "f1", pattern: { type: "Activity" } }, makeId)).toEqual({
    type: "Factoid",
    id: "f1",
    pattern: { type: "Activity" },
  });
  expect(withKeys(definitions, "text", makeId)).toBe("text");
  expect(newKey()).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
  expect(newKey()).not.toBe(newKey());
});

// Two editors, each with changes of their own made from the same draft, in every order the room could receive them
// (each editor's own in the order they were made). The room is what orders, and every browser is sent its draft, so
// all show the same: what is tried here is that whatever the order, each change that is made is made where it was
// meant, the draft keeps one node for each key, and changes that do not touch the same thing end the same.
function interleavings<T>(a: T[], b: T[]): T[][] {
  if (a.length === 0) return [b];
  if (b.length === 0) return [a];
  return [
    ...interleavings(a.slice(1), b).map((rest) => [a[0]!, ...rest]),
    ...interleavings(a, b.slice(1)).map((rest) => [b[0]!, ...rest]),
  ];
}
// (as the room does: each batch whole, a refused one left out)
const room = (draft: FormData, batches: DraftChange[][]) => {
  let now = draft;
  const refused: DraftChange[][] = [];
  for (const batch of batches) {
    const result = applyChanges(definitions, now, batch);
    if ("draft" in result) now = result.draft;
    else refused.push(batch);
  }
  return { draft: now, refused };
};

test("changes that do not touch the same thing give the same draft in every order", () => {
  const draft = factoid();
  const mine: DraftChange[][] = [
    [change(draft, set(["statements", 1, "place"], "Ripon"))],
    [change(draft, set(["statements", 3], activity("m1", "Selby"))), { op: "set", node: "m1", steps: ["place"], value: "Goole" }],
    [change(draft, remove(["statements", 0, "people", 0]))],
    [change(draft, set(["statements", 2, "contents", 0, "roles", 0], { type: "InRole", id: "m2", role: "host", target: [] }))],
  ];
  const theirs: DraftChange[][] = [
    [change(draft, set(["text"], "two"))],
    [change(draft, set(["statements", 0, "people", 1, "edgeProperties", "level"], 5))],
    [change(draft, set(["statements", 0, "when", "year"], 1501))],
    [change(draft, set(["statements", 1, "roles", 0, "role"], "host"))],
  ];
  const orders = interleavings(mine, theirs);
  expect(orders.length).toBe(70);
  const results = orders.map((order) => room(draft, order));
  for (const result of results) {
    expect(result.refused).toEqual([]);
    expect(result.draft).toEqual(results[0]!.draft);
  }
  const end = results[0]!.draft;
  expect(findNode(definitions, end, "a2")).toMatchObject({ place: "Ripon", roles: [{ id: "r1", role: "host" }] });
  expect(findNode(definitions, end, "m1")?.place).toBe("Goole");
  expect(findNode(definitions, end, "a1")).toMatchObject({ people: [person("p2", { edgeProperties: { level: 5 } })], when: { year: 1501 } });
  expect(end.text).toBe("two");
});

test("changes that do touch the same thing: in every order each is made where it was meant, or refused whole", () => {
  const draft = factoid();
  // (one removes a statement and adds two; the other writes in the statement removed, in one below it, adds one of
  // their own and takes a person out)
  const mine: DraftChange[][] = [
    [change(draft, remove(["statements", 1]))],
    [change(draft, set(["statements", 3], activity("m1", "Selby")))],
    [{ op: "add", steps: ["statements"], value: activity("m2", "Goole"), after: "a1" }],
    [change(draft, set(["text"], "mine"))],
  ];
  const theirs: DraftChange[][] = [
    [change(draft, set(["statements", 1, "place"], "Ripon")), change(draft, set(["label"], "Ripon factoid"))],
    [change(draft, set(["statements", 2, "contents", 0, "place"], "Hedon"))],
    [change(draft, set(["statements", 3], activity("t1", "Thirsk")))],
    [change(draft, set(["text"], "theirs"))],
  ];
  for (const order of interleavings(mine, theirs)) {
    const { draft: end, refused } = room(draft, order);
    const keys = draftKeys(definitions, end);
    expect(new Set(keys).size).toBe(keys.length);
    // (the statement is gone in every order: the write in it was made before it went, or refused with its batch)
    expect(findNode(definitions, end, "a2")).toBeUndefined();
    const wroteFirst = order.indexOf(theirs[0]!) < order.indexOf(mine[0]!);
    expect(refused).toEqual(wroteFirst ? [] : [theirs[0]]);
    expect(end.label).toBe(wroteFirst ? "Ripon factoid" : "A factoid");
    // (what was written in the node below went to that node, wherever it is in its list by then)
    expect(findNode(definitions, end, "a3")?.place).toBe("Hedon");
    const ids = (end.statements as FormData[]).map((each) => each.id);
    expect(ids.slice(0, 3)).toEqual(["a1", "m2", "h1"]);
    expect([...ids.slice(3)].sort()).toEqual(["m1", "t1"]);
    // (the one field both wrote has the value written last)
    expect(end.text).toBe(order.indexOf(mine[3]!) > order.indexOf(theirs[3]!) ? "mine" : "theirs");
  }
});

// (what the diff says, applied to the first state, gives the second)
function diffed(before: FormData, after: FormData) {
  const changes = changesBetween(definitions, before, after);
  const made = applyChanges(definitions, before, changes);
  expect(made).toEqual({ draft: after });
  expect(changes.every(isDraftChange)).toBe(true);
  return changes;
}

test("the changes between two states of a draft are said part by part, by id", () => {
  const person = (id: string, extra: object = {}) => ({ type: "Person", id, label: id, ...extra });
  const act = (id: string, place: string, extra: object = {}) => ({ type: "Activity", id, place, ...extra });
  const before: FormData = {
    type: "Factoid",
    id: "f1",
    meta: { version: 1 },
    text: "one",
    tags: ["a", "b"],
    statements: [act("a1", "York", { people: [person("p1"), person("p2")] }), act("a2", "Leeds", { when: { type: "Day", id: "d1", year: 1500 } }), act("a3", "Hull")],
  };
  expect(diffed(before, structuredClone(before))).toEqual([]);
  // (a value of the head, a value of a part two levels down, a key taken out)
  const after = structuredClone(before) as any;
  after.text = "two";
  after.statements[1].when.year = 1501;
  delete after.statements[2].place;
  expect(diffed(before, after)).toEqual([
    { op: "set", steps: ["text"], value: "two" },
    { op: "set", node: "d1", steps: ["year"], value: 1501 },
    { op: "remove", node: "a3", steps: ["place"] },
  ]);
  // (a list of literals is one value; an item gone, one added after another, one at the end)
  const lists = structuredClone(before) as any;
  lists.tags = ["a", "b", "c"];
  lists.statements.splice(1, 1);
  lists.statements.splice(1, 0, act("a4", "Ripon"));
  lists.statements.push(act("a5", "Selby"));
  lists.statements[0].people = [person("p2", { edgeProperties: { certainty: 1 } }), person("p3")];
  expect(diffed(before, lists)).toEqual([
    { op: "set", steps: ["tags"], value: ["a", "b", "c"] },
    { op: "remove", steps: ["statements", { id: "a2" }] },
    { op: "remove", node: "a1", steps: ["people", { id: "p1" }] },
    { op: "set", node: "a1", steps: ["people", { id: "p2" }], value: person("p2", { edgeProperties: { certainty: 1 } }) },
    { op: "add", node: "a1", steps: ["people"], value: person("p3"), after: "p2" },
    { op: "add", steps: ["statements"], value: act("a4", "Ripon"), after: "a1" },
    { op: "add", steps: ["statements"], value: act("a5", "Selby"), after: "a3" },
  ]);
});

test("what cannot be said item by item is set whole: another order, an item with no id, one put first", () => {
  const act = (id: string | undefined, place: string) => ({ type: "Activity", ...(id && { id }), place });
  const before: FormData = { type: "Factoid", id: "f1", statements: [act("a1", "York"), act("a2", "Leeds")] };
  const turned = { ...before, statements: [act("a2", "Leeds"), act("a1", "York")] };
  expect(diffed(before, turned)).toEqual([{ op: "set", steps: ["statements"], value: turned.statements }]);
  const unkeyed = { ...before, statements: [act("a1", "York"), act("a2", "Leeds"), act(undefined, "Hull")] };
  expect(diffed(before, unkeyed)).toEqual([{ op: "set", steps: ["statements"], value: unkeyed.statements }]);
  const first = { ...before, statements: [act("a0", "Hull"), act("a1", "York"), act("a2", "Leeds")] };
  expect(diffed(before, first)).toEqual([{ op: "set", steps: ["statements"], value: first.statements }]);
  // (a list that was empty, or not there, takes what is added)
  const empty: FormData = { type: "Factoid", id: "f1", statements: [] };
  expect(diffed(empty, before)).toEqual([
    { op: "add", steps: ["statements"], value: act("a1", "York") },
    { op: "add", steps: ["statements"], value: act("a2", "Leeds"), after: "a1" },
  ]);
  // (one part in the place of another is a new value; a literal that is an object is one value)
  const one: FormData = { type: "Factoid", id: "f1", source: act("a1", "York"), pattern: { type: "Person", id: "x", where: 1 } };
  const other = { ...one, source: act("a9", "York"), pattern: { type: "Person", id: "x", where: 2 } };
  expect(diffed(one, other)).toEqual([
    { op: "set", steps: ["source"], value: act("a9", "York") },
    { op: "set", steps: ["pattern"], value: { type: "Person", id: "x", where: 2 } },
  ]);
});
