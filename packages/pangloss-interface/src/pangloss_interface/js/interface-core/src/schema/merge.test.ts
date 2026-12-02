import { expect, test } from "vitest";
import type { ModelDefinition, ModelDefinitions } from "../types";
import type { FormData } from "./formValue";
import { anchorPath, findAnchored, mergeVersions } from "./merge";

const model = (name: string, extra: Partial<ModelDefinition> = {}) =>
  ({ name, kind: "Document", parent: null, abstract: false, concreteTypes: [name], fields: [], incoming: [], ...extra }) as ModelDefinition;
const field = (key: string, kind: string) => ({ name: key, key, kind }) as never;

// A Factoid has a text, a stored search (a literal that is an object), tags, the person it is about (one: a Person,
// a mention of one not yet reconciled, or a toolchain's suggestion of who it is) and statements; an Activity has
// people, a place and a day
const definitions = {
  models: {
    Factoid: model("Factoid", {
      fields: [
        field("text", "literal"),
        field("note", "literal"),
        field("pattern", "literal"),
        field("tags", "list"),
        field("about", "relation"),
        field("statements", "relation"),
      ],
    }),
    Activity: model("Activity", {
      fields: [field("place", "literal"), field("people", "relation"), field("when", "embedded")],
    }),
    Unreconciled: model("Unreconciled", { kind: "ReifiedRelation" }),
    Identification: model("Identification", { kind: "ReifiedRelation", fields: [field("target", "relation")] }),
    Person: model("Person", { kind: "Entity" }),
    Day: model("Day", { kind: "Embedded" }),
  },
  enums: {},
} as unknown as ModelDefinitions;

const person = (id: string, label: string, extra: FormData = {}) => ({ type: "Person", id, label, ...extra });
const activity = (id: string, place: string, extra: FormData = {}): FormData => ({
  type: "Activity",
  id,
  label: `Activity ${id}`,
  place,
  people: [],
  meta: { headNodeId: "f1" },
  ...extra,
});
const mention = { type: "Unreconciled", id: "m1", label: "J. Smith", uris: [], meta: { headNodeId: "f1" } };
// (what the reconcile worker puts in the place of a mention: a new node, with a new id)
const suggestion = {
  type: "Identification",
  id: "s1",
  label: "J. Smith",
  text: "J. Smith",
  uris: [],
  identifiedBy: "pangloss",
  target: [{ type: "WeightedAlternative", id: "w1", weight: 100, target: person("p1", "John Smith") }],
  meta: { headNodeId: "f1" },
};

const factoid = (version: number, extra: FormData = {}): FormData => ({
  type: "Factoid",
  id: "f1",
  label: "A factoid",
  text: "one",
  tags: ["a"],
  about: mention,
  statements: [activity("a1", "York"), activity("a2", "Leeds"), activity("a3", "Hull")],
  meta: { version, updatedBy: version === 1 ? null : "worker" },
  ...extra,
});

const merge = (base: FormData, ours: FormData, theirs: FormData) => mergeVersions(definitions, base, ours, theirs);
const places = (item: FormData) => (item.statements as FormData[]).map((each) => each.place);

test("a form with no changes of its own becomes the saved version", () => {
  const theirs = factoid(2, { text: "two", statements: [activity("a2", "Leeds")] });
  const { merged, conflicts, setAside } = merge(factoid(1), factoid(1), theirs);
  expect(merged).toEqual(theirs);
  expect([conflicts, setAside]).toEqual([[], []]);
  // (a new tree: changing it changes nothing that was given)
  (merged.statements as FormData[])[0]!.place = "changed";
  expect(places(theirs)).toEqual(["Leeds"]);
});

test("a field only we changed keeps ours, and every other takes theirs: the version too", () => {
  const ours = factoid(1, { text: "ours" });
  const theirs = factoid(2, { label: "Renamed", note: "theirs" });
  const { merged, conflicts, setAside } = merge(factoid(1), ours, theirs);
  expect(merged).toEqual(factoid(2, { text: "ours", label: "Renamed", note: "theirs" }));
  expect([conflicts, setAside]).toEqual([[], []]);
});

test("a field both changed keeps ours and is in conflict, with their value; changed to the same, it is not", () => {
  const ours = factoid(1, { text: "ours", label: "Both" });
  const theirs = factoid(2, { text: "theirs", label: "Both" });
  const { merged, conflicts } = merge(factoid(1), ours, theirs);
  expect(merged.text).toBe("ours");
  expect(merged.label).toBe("Both");
  expect(conflicts).toEqual([{ path: ["text"], ours: "ours", theirs: "theirs" }]);
});

test("a box left empty is not a change of what was never given", () => {
  const ours = factoid(1, { note: "", extra: [] });
  const { merged, conflicts } = merge(factoid(1), ours, factoid(2, { note: "theirs" }));
  expect(merged.note).toBe("theirs");
  expect(conflicts).toEqual([]);
  // (and emptied by us, it is a change: theirs does not come back)
  const emptied = merge(factoid(1, { note: "was" }), factoid(1, { note: "" }), factoid(2, { note: "was", text: "two" }));
  expect([emptied.merged.note, emptied.merged.text]).toEqual(["", "two"]);
});

test("a literal is one value whatever it holds, and so is a list of values: both changed, in conflict as a whole", () => {
  const pattern = (name: string) => ({ type: "Person", id: "not-a-node", where: { name } });
  const base = factoid(1, { pattern: pattern("a") });
  const ours = factoid(1, { pattern: pattern("b"), tags: ["a", "ours"] });
  const theirs = factoid(2, { pattern: { ...pattern("a"), limit: 5 }, tags: ["theirs", "a"] });
  const { merged, conflicts } = merge(base, ours, theirs);
  expect(merged.pattern).toEqual(pattern("b"));
  expect(merged.tags).toEqual(["a", "ours"]);
  expect(conflicts).toEqual([
    { path: ["tags"], ours: ["a", "ours"], theirs: ["theirs", "a"] },
    { path: ["pattern"], ours: pattern("b"), theirs: { ...pattern("a"), limit: 5 } },
  ]);
});

test("a node both changed is merged field by field, and a conflict in it is at its place in the merged item", () => {
  const ours = factoid(1, {
    statements: [activity("a1", "York"), activity("a2", "Ours", { label: "Ours" }), activity("a3", "Hull")],
  });
  const theirs = factoid(2, {
    statements: [
      activity("a0", "Bath"),
      activity("a1", "York"),
      activity("a2", "Theirs", { people: [person("p1", "John")] }),
      activity("a3", "Hull"),
    ],
  });
  const { merged, conflicts, setAside } = merge(factoid(1), ours, theirs);
  expect(places(merged)).toEqual(["Bath", "York", "Ours", "Hull"]);
  const second = (merged.statements as FormData[])[2]!;
  expect([second.label, second.people]).toEqual(["Ours", [person("p1", "John")]]);
  expect(conflicts).toEqual([{ path: ["statements", 2, "place"], ours: "Ours", theirs: "Theirs" }]);
  expect(setAside).toEqual([]);
});

test("a list of nodes is merged by membership: their order, less what we removed, plus what we added", () => {
  const added = { type: "Activity", place: "New", people: [] };
  // we took out York and added one after Leeds; they moved Hull first, added Bath last and changed Leeds
  const ours = factoid(1, { statements: [activity("a2", "Leeds"), added, activity("a3", "Hull")] });
  const theirs = factoid(2, {
    statements: [activity("a3", "Hull"), activity("a1", "York"), activity("a2", "Leeds", { label: "L" }), activity("a4", "Bath")],
  });
  const { merged, conflicts, setAside } = merge(factoid(1), ours, theirs);
  expect(places(merged)).toEqual(["Hull", "Leeds", "New", "Bath"]);
  expect((merged.statements as FormData[])[1]!.label).toBe("L");
  expect((merged.statements as FormData[])[2]).toEqual(added);
  expect([conflicts, setAside]).toEqual([[], []]);
});

test("what they took out of a list is gone, quietly if we had not changed it", () => {
  const ours = factoid(1, { text: "ours", statements: [...(factoid(1).statements as FormData[]), { type: "Activity", place: "New" }] });
  const theirs = factoid(2, { statements: [activity("a1", "York"), activity("a3", "Hull")] });
  const { merged, setAside } = merge(factoid(1), ours, theirs);
  expect(places(merged)).toEqual(["York", "Hull", "New"]);
  expect(setAside).toEqual([]);
});

test("an order we made is kept when they changed the list without moving anything", () => {
  const ours = factoid(1, { statements: [activity("a3", "Hull"), activity("a1", "York"), activity("a2", "Leeds")] });
  const theirs = factoid(2, {
    statements: [activity("a1", "York", { label: "Y" }), activity("a2", "Leeds"), activity("a3", "Hull"), activity("a4", "Bath")],
  });
  const { merged, conflicts } = merge(factoid(1), ours, theirs);
  expect(places(merged)).toEqual(["Hull", "Bath", "York", "Leeds"]);
  expect((merged.statements as FormData[])[2]!.label).toBe("Y");
  expect(conflicts).toEqual([]);
});

test("a node we changed that is gone from their version is set aside, with what we had written", () => {
  const changed = activity("a2", "Ours");
  const ours = factoid(1, { statements: [activity("a1", "York"), changed, activity("a3", "Hull")] });
  const theirs = factoid(2, { statements: [activity("a1", "York"), activity("a3", "Hull")] });
  const { merged, conflicts, setAside } = merge(factoid(1), ours, theirs);
  expect(places(merged)).toEqual(["York", "Hull"]);
  expect(setAside).toEqual([{ path: ["statements"], ours: changed, base: activity("a2", "Leeds") }]);
  expect(conflicts).toEqual([]);
});

test("the reconcile worker's change, a mention replaced by a suggestion with a new id, simply appears", () => {
  const ours = factoid(1, { text: "typed meanwhile", statements: [activity("a1", "York")] });
  const theirs = factoid(2, { about: suggestion });
  const { merged, conflicts, setAside } = merge(factoid(1), ours, theirs);
  expect(merged.about).toEqual(suggestion);
  expect(merged.text).toBe("typed meanwhile");
  expect(places(merged)).toEqual(["York"]);
  expect((merged.meta as FormData).version).toBe(2);
  expect([conflicts, setAside]).toEqual([[], []]);
});

test("a mention among others in a list is replaced where it was, and what we added to the list stays", () => {
  const people = (...items: FormData[]) => ({ statements: [activity("a1", "York", { people: items })] });
  const base = factoid(1, people(person("p0", "Ann"), mention));
  const ours = factoid(1, people(person("p0", "Ann"), mention, person("p9", "Zoe")));
  const theirs = factoid(2, people(person("p0", "Ann"), suggestion));
  const { merged, conflicts, setAside } = merge(base, ours, theirs);
  expect((merged.statements as FormData[])[0]!.people).toEqual([person("p0", "Ann"), suggestion, person("p9", "Zoe")]);
  expect([conflicts, setAside]).toEqual([[], []]);
});

test("a mention we had changed when the worker replaced it is set aside, and the suggestion is in its place", () => {
  const changed = { ...mention, label: "John Smith of York" };
  const { merged, conflicts, setAside } = merge(factoid(1), factoid(1, { about: changed }), factoid(2, { about: suggestion }));
  expect(merged.about).toEqual(suggestion);
  expect(setAside).toEqual([{ path: ["about"], ours: changed, base: mention }]);
  expect(conflicts).toEqual([]);
});

test("one thing replaced by both with different things keeps ours, in conflict", () => {
  const ours = factoid(1, { about: person("p2", "Jane") });
  const { merged, conflicts, setAside } = merge(factoid(1), ours, factoid(2, { about: suggestion }));
  expect(merged.about).toEqual(person("p2", "Jane"));
  expect(conflicts).toEqual([{ path: ["about"], ours: person("p2", "Jane"), theirs: suggestion }]);
  expect(setAside).toEqual([]);
});

test("a restore of an older version is taken in as any save: ours where only we changed, theirs elsewhere", () => {
  const base = factoid(3, {
    text: "three",
    label: "Third",
    statements: [activity("a1", "York"), activity("a2", "Leeds"), activity("a5", "Ripon")],
  });
  const ours: FormData = { ...structuredClone(base), text: "ours", note: "ours" };
  (ours.statements as FormData[])[2]!.place = "Ripon, changed";
  // (the first version restored: its text and label back, the statement made since gone, one it had back)
  const restored = factoid(4, { meta: { version: 4, updatedBy: "ann" } });
  const { merged, conflicts, setAside } = merge(base, ours, restored);
  expect(merged).toEqual({ ...restored, text: "ours", note: "ours" });
  expect(conflicts).toEqual([{ path: ["text"], ours: "ours", theirs: "one" }]);
  expect(setAside).toEqual([
    { path: ["statements"], ours: { ...activity("a5", "Ripon"), place: "Ripon, changed" }, base: activity("a5", "Ripon") },
  ]);
});

test("entities referred to are members by their ids: each side's additions stay, and a relation's properties are merged", () => {
  const people = (...items: FormData[]) => ({ statements: [activity("a1", "York", { people: items })] });
  const base = factoid(1, people(person("p1", "John", { edgeProperties: { certainty: 1, role: "host" } })));
  const ours = factoid(
    1,
    people(person("p1", "John", { edgeProperties: { certainty: 2, role: "host" } }), { type: "Person" }, person("p2", "Jane")),
  );
  const theirs = factoid(
    2,
    people(person("p3", "Ann"), person("p1", "John Smith", { edgeProperties: { certainty: 1, role: "guest" } })),
  );
  const { merged, conflicts } = merge(base, ours, theirs);
  expect((merged.statements as FormData[])[0]!.people).toEqual([
    person("p3", "Ann"),
    person("p1", "John Smith", { edgeProperties: { certainty: 2, role: "guest" } }),
    { type: "Person" },
    person("p2", "Jane"),
  ]);
  expect(conflicts).toEqual([]);
});

test("an embedded object is merged by its parts", () => {
  const day = (extra: FormData) => ({ statements: [activity("a1", "York", { when: { type: "Day", year: 1500, ...extra } })] });
  const { merged, conflicts } = merge(
    factoid(1, day({ month: 1, day: 1 })),
    factoid(1, day({ month: 2, day: 1 })),
    factoid(2, day({ month: 3, day: 9 })),
  );
  expect((merged.statements as FormData[])[0]!.when).toEqual({ type: "Day", year: 1500, month: 2, day: 9 });
  expect(conflicts).toEqual([{ path: ["statements", 0, "when", "month"], ours: 2, theirs: 3 }]);
});

test("merged again with the same version, on it as the base, nothing changes and nothing is in conflict", () => {
  const ours = factoid(1, {
    text: "ours",
    statements: [activity("a2", "Ours"), { type: "Activity", place: "New" }, activity("a3", "Hull")],
  });
  const theirs = factoid(2, {
    text: "theirs",
    about: suggestion,
    statements: [activity("a3", "Hull"), activity("a2", "Theirs"), activity("a4", "Bath")],
  });
  const first = merge(factoid(1), ours, theirs);
  expect(first.conflicts).toHaveLength(2);
  const again = merge(theirs, first.merged, theirs);
  expect(again.merged).toEqual(first.merged);
  expect([again.conflicts, again.setAside]).toEqual([[], []]);
  // (and taking theirs at a conflict is setting their value there: then it is no change of ours)
  const taken = { ...first.merged, text: "theirs" };
  expect(merge(theirs, taken, factoid(3, { ...theirs, text: "three", meta: { version: 3 } })).merged.text).toBe("three");
});

test("a path is kept by the ids of the nodes on it, and found again when the lists have changed", () => {
  const root = {
    statements: [
      { id: "a1", type: "Activity", tags: ["x", "y"], parts: [{ id: "p1", type: "Part", text: "one" }] },
      { id: "a2", type: "Activity" },
    ],
  };
  const steps = anchorPath(root, ["statements", 0, "parts", 0, "text"]);
  expect(steps).toEqual(["statements", { id: "a1" }, "parts", { id: "p1" }, "text"]);
  // (a place in a list of values stays a number)
  expect(anchorPath(root, ["statements", 0, "tags", 1])).toEqual(["statements", { id: "a1" }, "tags", 1]);
  const moved = { statements: [root.statements[1], { id: "new", type: "Activity" }, root.statements[0]] };
  expect(findAnchored(moved, steps)).toEqual(["statements", 2, "parts", 0, "text"]);
  expect(findAnchored({ statements: [root.statements[1]] }, steps)).toBeUndefined();
  expect(findAnchored({ statements: "gone" }, steps)).toBeUndefined();
});
