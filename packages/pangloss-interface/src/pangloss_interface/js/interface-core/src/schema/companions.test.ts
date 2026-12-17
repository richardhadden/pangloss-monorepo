import { expect, test } from "vitest";
import type { CompanionDefinition, FieldDefinition, ModelDefinition, ModelDefinitions, RelationOption } from "../types";
import {
  NEW_ENTITY_ID,
  companionHref,
  companionToSend,
  companionsForExisting,
  creationContext,
  entitySlotPaths,
  formPathOf,
  isEntitySlot,
  offeredCompanions,
  refusalsByForm,
  sentPartIndexes,
  startCompanion,
  startCompanionFor,
  touchedParts,
  withNewEntity,
} from "./companions";
import type { CreationContext } from "./companions";
import { getAt } from "./formValue";

function model(name: string, kind: ModelDefinition["kind"], given: Partial<ModelDefinition> = {}): ModelDefinition {
  return {
    name,
    kind,
    abstract: false,
    description: null,
    parent: null,
    concreteTypes: [name],
    typeParameters: [],
    createWithId: false,
    createDirectly: true,
    globalSearch: true,
    acceptUrlAsId: false,
    requireLabel: true,
    useInSemanticSpaceLabel: true,
    interfaceMeta: null,
    fields: [],
    incoming: [],
    ...given,
  };
}

const base = { description: null, dbField: false, readOnly: false, nullable: false };
const text = (key: string, required = false): FieldDefinition =>
  ({ ...base, name: key, key, kind: "literal", type: { type: "str" }, validators: [], required, default: null }) as FieldDefinition;
const relation = (
  name: string,
  key: string,
  options: RelationOption[],
  given: { many?: boolean; subclasses?: string[] } = {},
): FieldDefinition =>
  ({
    ...base,
    name,
    key,
    kind: "relation",
    many: given.many ?? false,
    required: true,
    reverseName: `${name}_reverse`,
    options,
    validators: [],
    subclasses: given.subclasses ?? [],
  }) as FieldDefinition;
const entity = (type: string): RelationOption => ({ kind: "entity", type, edgeModel: null });
const document = (type: string): RelationOption => ({ kind: "document", type, edgeModel: null });
const atPage: RelationOption = { kind: "reifiedRelation", type: "AtPage", edgeModel: null, params: {} };

const namingAndGender: CompanionDefinition = {
  name: "naming_and_gender",
  document: "Factoid",
  field: { name: "statements", key: "statements" },
  parts: [
    { type: "Naming", entityField: { name: "named", key: "named" } },
    { type: "Gendering", entityField: { name: "gendered", key: "gendered" } },
  ],
  entityField: null,
  copies: [{ field: { name: "source", key: "source" }, to: { name: "source", key: "source" } }],
  offered: [{ kind: "within", heads: ["Factoid"], fields: [], holders: [] }, { kind: "standalone" }],
};

const definitions: ModelDefinitions = {
  enums: {},
  models: {
    Person: model("Person", "Entity", { companions: [namingAndGender] }),
    Woman: model("Woman", "Entity", { parent: "Person", companions: [namingAndGender] }),
    Place: model("Place", "Entity"),
    Source: model("Source", "Entity"),
    AtPage: model("AtPage", "ReifiedRelation", {
      fields: [text("page", true), relation("target", "target", [entity("Source")], { many: true })],
    }),
    Statement: model("Statement", "Document", {
      abstract: true,
      fields: [relation("involves", "involves", [entity("Person")], { many: true })],
    }),
    Activity: model("Activity", "Document", {
      parent: "Statement",
      fields: [
        relation("carried_out_by", "carriedOutBy", [entity("Person")], { subclasses: ["involves"] }),
        relation("places", "places", [entity("Place")], { many: true }),
        relation("witnesses", "witnesses", [entity("Person")], { many: true }),
      ],
    }),
    Naming: model("Naming", "Document", {
      parent: "Statement",
      fields: [relation("named", "named", [entity("Person")]), text("firstName"), text("familyName")],
    }),
    Gendering: model("Gendering", "Document", {
      parent: "Statement",
      fields: [relation("gendered", "gendered", [entity("Person")]), text("gender", true)],
    }),
    Factoid: model("Factoid", "Document", {
      fields: [
        relation("source", "source", [atPage]),
        relation("statements", "statements", [document("Activity"), document("Naming"), document("Gendering")], {
          many: true,
        }),
      ],
    }),
    Letter: model("Letter", "Document", { fields: [relation("source", "source", [atPage])] }),
  },
};

const source = { type: "AtPage", id: "at-page-1", page: "12", target: [{ type: "Source", id: "s1", label: "Chronicle" }] };
const fromFactoid = (holder = "Activity", field = "carriedOutBy"): CreationContext => ({
  head: { type: "Factoid", value: { type: "Factoid", id: "f1", source, statements: [] } },
  holder,
  field,
});
const john = { type: "Person", label: "John of Gaunt" };

test("a companion is offered within a head it names, and on its own when it says so", () => {
  expect(offeredCompanions(definitions, "Person", fromFactoid()).map((c) => c.name)).toEqual(["naming_and_gender"]);
  expect(offeredCompanions(definitions, "Person", null).map((c) => c.name)).toEqual(["naming_and_gender"]);
  const inALetter: CreationContext = { head: { type: "Letter", value: { type: "Letter" } }, holder: "Letter", field: "x" };
  expect(offeredCompanions(definitions, "Person", inALetter)).toEqual([]);
  expect(offeredCompanions(definitions, "Place", fromFactoid())).toEqual([]);
});

test("a companion that says nothing of where is offered everywhere", () => {
  const anywhere = { ...namingAndGender, offered: [] };
  const defs = { ...definitions, models: { ...definitions.models, Place: model("Place", "Entity", { companions: [anywhere] }) } };
  const inALetter: CreationContext = { head: { type: "Letter", value: { type: "Letter" } }, holder: "Letter", field: "x" };
  expect(offeredCompanions(defs, "Place", inALetter)).toHaveLength(1);
  expect(offeredCompanions(defs, "Place", null)).toHaveLength(1);
});

test("the heads and holders offered within include the types below them, and a field the fields that stand for it", () => {
  const within = (offer: Partial<{ heads: string[]; fields: { model: string; name: string; key: string }[]; holders: string[] }>) => ({
    ...definitions,
    models: {
      ...definitions.models,
      Person: model("Person", "Entity", {
        companions: [{ ...namingAndGender, offered: [{ kind: "within", heads: [], fields: [], holders: [], ...offer }] }],
      }),
    },
  });
  const involves = [{ model: "Statement", name: "involves", key: "involves" }];
  expect(offeredCompanions(within({ holders: ["Statement"] }), "Person", fromFactoid())).toHaveLength(1);
  expect(offeredCompanions(within({ holders: ["Naming"] }), "Person", fromFactoid())).toHaveLength(0);
  // (`carriedOutBy` of an activity stands for `involves` of a statement)
  expect(offeredCompanions(within({ fields: involves }), "Person", fromFactoid())).toHaveLength(1);
  expect(offeredCompanions(within({ fields: involves }), "Person", fromFactoid("Activity", "involves"))).toHaveLength(1);
  expect(offeredCompanions(within({ fields: involves }), "Person", fromFactoid("Activity", "places"))).toHaveLength(0);
  // (not offered on its own, when it names only where in a document)
  expect(offeredCompanions(within({ holders: ["Statement"] }), "Person", null)).toHaveLength(0);
});

test("a companion starts with its parts, the new entity in each, and what it copies from the head", () => {
  const started = startCompanion(definitions, namingAndGender, john, fromFactoid());

  expect(started.type).toBe("Factoid");
  // (a reified relation is copied as one of its own, without its id)
  expect(started.source).toEqual({ type: "AtPage", page: "12", target: [{ type: "Source", id: "s1", label: "Chronicle" }] });
  const [naming, gendering] = started.statements as Record<string, unknown>[];
  expect(naming).toMatchObject({ type: "Naming", named: { type: "Person", id: NEW_ENTITY_ID, label: "John of Gaunt" } });
  expect(gendering).toMatchObject({ type: "Gendering", gendered: { type: "Person", id: NEW_ENTITY_ID } });
});

test("on its own, nothing is copied", () => {
  const started = startCompanion(definitions, namingAndGender, john, null);
  // (the source is blank, as in a new factoid's form)
  expect(started.source).toEqual({ type: "AtPage", target: [] });
});

test("the new entity follows its label as it is typed", () => {
  const started = startCompanion(definitions, namingAndGender, john, null);
  const renamed = withNewEntity(definitions, namingAndGender, started, { type: "Woman", label: "Katherine" });
  const [naming] = renamed.statements as Record<string, Record<string, unknown>>[];
  expect(naming!.named).toEqual({ type: "Woman", id: NEW_ENTITY_ID, label: "Katherine" });
  // (the one given is left as it was)
  expect((started.statements as Record<string, Record<string, unknown>>[])[0]!.named!.label).toBe("John of Gaunt");
});

test("the entity's place in a part is known, so that the form shows it and not a search", () => {
  const started = startCompanion(definitions, namingAndGender, john, null);
  expect(isEntitySlot(definitions, namingAndGender, (path) => getAt(started, path), ["statements", 0, "named"])).toBe(true);
  expect(isEntitySlot(definitions, namingAndGender, (path) => getAt(started, path), ["statements", 1, "gendered"])).toBe(true);
  expect(isEntitySlot(definitions, namingAndGender, (path) => getAt(started, path), ["statements", 0, "firstName"])).toBe(false);
  expect(isEntitySlot(definitions, namingAndGender, (path) => getAt(started, path), ["source"])).toBe(false);
});

test("a part is touched once something of it is changed, and not by what the companion was given", () => {
  const started = startCompanion(definitions, namingAndGender, john, fromFactoid());
  expect(touchedParts(definitions, namingAndGender, started, started)).toEqual([false, false]);

  const renamed = withNewEntity(definitions, namingAndGender, started, { type: "Person", label: "Johan" });
  // (and a label the template worked out again is not a change of the person's)
  const relabelled = structuredClone(renamed);
  (relabelled.statements as Record<string, unknown>[])[0]!.label = "Johan named";
  (relabelled.statements as Record<string, unknown>[])[0]!.labelAuto = true;
  expect(touchedParts(definitions, namingAndGender, started, relabelled)).toEqual([false, false]);

  const named = structuredClone(started);
  (named.statements as Record<string, unknown>[])[0]!.firstName = "John";
  expect(touchedParts(definitions, namingAndGender, started, named)).toEqual([true, false]);
});

test("what is sent is the touched parts, without the entity, and nothing when none is touched", () => {
  const started = startCompanion(definitions, namingAndGender, john, fromFactoid());
  expect(companionToSend(definitions, namingAndGender, started, started)).toBeNull();

  const named = structuredClone(started);
  (named.statements as Record<string, unknown>[])[0]!.firstName = "John";
  const sent = companionToSend(definitions, namingAndGender, started, named)!;
  expect(sent.source).toEqual(started.source);
  expect(sent.statements).toEqual([{ type: "Naming", firstName: "John" }]);
});

test("a companion that is itself the part is touched by a change to it, and sent without the entity", () => {
  const note: CompanionDefinition = {
    name: "note",
    document: "Letter",
    field: null,
    parts: [],
    entityField: { name: "about", key: "about" },
    copies: [],
    offered: [],
  };
  const defs = {
    ...definitions,
    models: {
      ...definitions.models,
      Letter: model("Letter", "Document", {
        fields: [relation("about", "about", [entity("Person")]), text("body")],
      }),
    },
  };
  const started = startCompanion(defs, note, john, null);
  expect(started.about).toEqual({ type: "Person", id: NEW_ENTITY_ID, label: "John of Gaunt" });
  expect(isEntitySlot(defs, note, (path) => getAt(started, path), ["about"])).toBe(true);
  expect(touchedParts(defs, note, started, started)).toEqual([false]);
  expect(companionToSend(defs, note, started, started)).toBeNull();
  const written = { ...started, body: "A letter" };
  expect(touchedParts(defs, note, started, written)).toEqual([true]);
  expect(companionToSend(defs, note, started, written)).toEqual({ type: "Letter", body: "A letter" });
});

test("a list slot holds the entity as its one member", () => {
  const among: CompanionDefinition = {
    ...namingAndGender,
    parts: [{ type: "Activity", entityField: { name: "witnesses", key: "witnesses" } }],
  };
  const started = startCompanion(definitions, among, john, null);
  expect((started.statements as Record<string, unknown>[])[0]!.witnesses).toEqual([
    { type: "Person", id: NEW_ENTITY_ID, label: "John of Gaunt" },
  ]);
});

test("what is checked before sending keeps the entity in the parts, so that a required place for it is met", () => {
  const started = startCompanion(definitions, namingAndGender, john, null);
  const named = structuredClone(started);
  (named.statements as Record<string, unknown>[])[1]!.gender = "male";
  const checked = companionToSend(definitions, namingAndGender, started, named, { keepEntity: true })!;
  expect(checked.statements).toEqual([{ type: "Gendering", gendered: { type: "Person", id: NEW_ENTITY_ID, label: "John of Gaunt" }, gender: "male" }]);
  // (the one sent first is the second of the form)
  expect(sentPartIndexes(definitions, namingAndGender, started, named)).toEqual([1]);
  expect(formPathOf(namingAndGender, [1], ["statements", 0, "gender"])).toEqual(["statements", 1, "gender"]);
  expect(formPathOf(namingAndGender, [1], ["source", "page"])).toEqual(["source", "page"]);
});

test("the problems of a refusal are given to the form they are about, at the place in it", () => {
  const detail = JSON.stringify([
    { loc: ["body", "item", "label"], msg: "a" },
    { loc: ["body", "companions", 0, "document", "statements", 0, "gender"], msg: "b" },
    { loc: ["body", "companions", 1, "document", "body"], msg: "c" },
  ]);
  const sending = [
    { companion: namingAndGender, parts: [1] },
    { companion: { ...namingAndGender, field: null }, parts: [] },
  ];
  const [item, first, second] = refusalsByForm(detail, sending);
  expect(JSON.parse(item!)).toEqual([{ loc: ["body", "label"], msg: "a" }]);
  expect(JSON.parse(first!)).toEqual([{ loc: ["body", "statements", 1, "gender"], msg: "b" }]);
  expect(JSON.parse(second!)).toEqual([{ loc: ["body", "body"], msg: "c" }]);
  // (a refusal that is not about a field is the item's)
  expect(refusalsByForm("Nothing was written", sending)).toEqual(["Nothing was written", null, null]);
});

test("where an entity is made is the head of the form, and the item and relation it is made from", () => {
  const root = {
    type: "Factoid",
    source,
    statements: [{ type: "Negative", contents: [{ type: "Activity", carriedOutBy: {} }] }],
  };
  expect(creationContext(root, ["statements", 0, "contents", 0, "carriedOutBy"])).toEqual({
    head: { type: "Factoid", value: root },
    holder: "Activity",
    field: "carriedOutBy",
  });
  // (a place in a list of the relation)
  expect(creationContext(root, ["statements", 0, "contents", 0, "witnesses", 2])).toMatchObject({
    holder: "Activity",
    field: "witnesses",
  });
  expect(creationContext({}, ["x"])).toBeNull();
});

test("for an entity that exists, the companions offered on its own, of a document that can be made, and where its form is", () => {
  expect(companionsForExisting(definitions, "Person").map((c) => c.name)).toEqual(["naming_and_gender"]);
  expect(companionsForExisting(definitions, "Place")).toEqual([]);
  // (one offered only in the form of a document: there is none behind the entity's page)
  const onlyWithin = { ...namingAndGender, offered: [namingAndGender.offered[0]!] };
  const within = { ...definitions, models: { ...definitions.models, Person: model("Person", "Entity", { companions: [onlyWithin] }) } };
  expect(companionsForExisting(within, "Person")).toEqual([]);
  // (one of a document that cannot be made on its own page)
  const notMade = { ...definitions, models: { ...definitions.models, Factoid: { ...definitions.models.Factoid!, createDirectly: false } } };
  expect(companionsForExisting(notMade, "Person")).toEqual([]);
  expect(companionHref(namingAndGender, { type: "Woman", id: "p 1" })).toBe(
    "/Factoid/new?companion=naming_and_gender&for=Woman&id=p+1",
  );
});

test("the new form of a companion for an entity that exists starts with its parts, the entity in each by its id", () => {
  expect(startCompanionFor(definitions, "Factoid", "naming_and_gender", { type: "Person", id: "p1" })).toEqual({
    ...startCompanion(definitions, namingAndGender, { type: "Person", label: "" }, null),
    statements: [
      expect.objectContaining({ type: "Naming", named: { type: "Person", id: "p1", label: "" } }),
      expect.objectContaining({ type: "Gendering", gendered: { type: "Person", id: "p1", label: "" } }),
    ],
  });
  // (nothing is copied: there is no document behind it)
  expect(startCompanionFor(definitions, "Factoid", "naming_and_gender", { type: "Person", id: "p1" })?.source).not.toEqual(source);
  // (a companion the class does not have, or of another document)
  expect(startCompanionFor(definitions, "Factoid", "other", { type: "Person", id: "p1" })).toBeUndefined();
  expect(startCompanionFor(definitions, "Letter", "naming_and_gender", { type: "Person", id: "p1" })).toBeUndefined();
  expect(startCompanionFor(definitions, "Factoid", "naming_and_gender", { type: "Place", id: "x" })).toBeUndefined();
});

// --- through wrappers, and parts in a semantic space -----------------------------------------------------------------

const inRole: RelationOption = { kind: "reifiedRelation", type: "InRole", edgeModel: null, params: {} };
const negative: RelationOption = {
  kind: "semanticSpace",
  type: "Negative",
  edgeModel: null,
  params: { T: { typeVar: "T", options: [document("Naming")] } },
} as RelationOption;
const wrapped: ModelDefinitions = {
  enums: {},
  models: {
    ...definitions.models,
    InRole: model("InRole", "ReifiedRelation", {
      fields: [text("role", true), relation("target", "target", [entity("Person")], { many: true })],
    }),
    Negative: model("Negative", "SemanticSpace", {
      fields: [relation("contents", "contents", [{ kind: "typeVar", name: "T", edgeModel: null } as RelationOption], { many: true })],
    }),
    Meeting: model("Meeting", "Document", {
      fields: [relation("met_by", "metBy", [inRole], { many: true }), text("place")],
    }),
    Factoid: model("Factoid", "Document", {
      fields: [
        relation("source", "source", [atPage]),
        relation("statements", "statements", [document("Meeting"), document("Naming"), negative], { many: true }),
      ],
    }),
  },
};
const facts: CompanionDefinition = {
  ...namingAndGender,
  name: "facts",
  parts: [
    { type: "Meeting", entityField: { name: "met_by", key: "metBy" }, through: ["InRole"], space: null },
    { type: "Naming", entityField: { name: "named", key: "named" }, through: [], space: "Negative" },
  ],
};
const newJohn = { type: "Person", id: NEW_ENTITY_ID, label: "John of Gaunt" };

test("the entity is put in the wrappers its place declares, and a part in its semantic space", () => {
  const started = startCompanion(wrapped, facts, john, null);
  const [meeting, negated] = started.statements as Record<string, unknown>[];
  expect(meeting).toMatchObject({ type: "Meeting", metBy: [{ type: "InRole", target: [newJohn] }] });
  expect(negated).toMatchObject({ type: "Negative", contents: [{ type: "Naming", named: newJohn }] });
  expect(entitySlotPaths(wrapped, facts, started)).toEqual([
    ["statements", 0, "metBy", 0, "target", 0],
    ["statements", 1, "contents", 0, "named"],
  ]);
});

test("the wrappers on the way, the entity and a part's space are given, and the wrapper's own fields are not", () => {
  const started = startCompanion(wrapped, facts, john, null);
  const fixed = (path: (string | number)[]) => isEntitySlot(wrapped, facts, (at) => getAt(started, at), path);
  expect(fixed(["statements", 0, "metBy"])).toBe(true);
  expect(fixed(["statements", 0, "metBy", 0, "target"])).toBe(true);
  expect(fixed(["statements", 0, "metBy", 0, "role"])).toBe(false);
  expect(fixed(["statements", 1, "contents"])).toBe(true);
  expect(fixed(["statements", 1, "contents", 0, "named"])).toBe(true);
  expect(fixed(["statements", 1, "contents", 0, "firstName"])).toBe(false);
});

test("the label typed reaches the entity inside its wrapper, and leaves the wrapper's own fields as they are", () => {
  const started = startCompanion(wrapped, facts, john, null);
  const withRole = structuredClone(started);
  ((withRole.statements as Record<string, unknown>[])[0]!.metBy as Record<string, unknown>[])[0]!.role = "host";
  const renamed = withNewEntity(wrapped, facts, withRole, { type: "Person", label: "Johan" });
  const [meeting, negated] = renamed.statements as Record<string, unknown>[];
  expect(meeting!.metBy).toEqual([{ type: "InRole", role: "host", target: [{ ...newJohn, label: "Johan" }] }]);
  expect((negated!.contents as Record<string, unknown>[])[0]!.named).toEqual({ ...newJohn, label: "Johan" });
});

test("a wrapper's own field is a change, and what is sent is the wrapper without the entity, a part in its space", () => {
  const started = startCompanion(wrapped, facts, john, null);
  expect(touchedParts(wrapped, facts, started, started)).toEqual([false, false]);
  const renamed = withNewEntity(wrapped, facts, started, { type: "Person", label: "Johan" });
  expect(touchedParts(wrapped, facts, started, renamed)).toEqual([false, false]);

  const now = structuredClone(started);
  ((now.statements as Record<string, unknown>[])[0]!.metBy as Record<string, unknown>[])[0]!.role = "host";
  ((now.statements as Record<string, unknown>[])[1]!.contents as Record<string, unknown>[])[0]!.firstName = "John";
  expect(touchedParts(wrapped, facts, started, now)).toEqual([true, true]);
  expect(companionToSend(wrapped, facts, started, now)!.statements).toEqual([
    { type: "Meeting", metBy: [{ type: "InRole", role: "host" }] },
    { type: "Negative", contents: [{ type: "Naming", firstName: "John" }] },
  ]);
  // (checked with the entity kept in)
  expect(companionToSend(wrapped, facts, started, now, { keepEntity: true })!.statements).toEqual([
    { type: "Meeting", metBy: [{ type: "InRole", role: "host", target: [newJohn] }] },
    { type: "Negative", contents: [{ type: "Naming", firstName: "John", named: newJohn }] },
  ]);
});

test("a companion through a wrapper is started for an entity that exists, with it in the wrapper by its id", () => {
  const defs = { ...wrapped, models: { ...wrapped.models, Person: model("Person", "Entity", { companions: [facts] }) } };
  expect(companionsForExisting(defs, "Person").map((c) => c.name)).toEqual(["facts"]);
  const started = startCompanionFor(defs, "Factoid", "facts", { type: "Person", id: "p1" })!;
  const [meeting, negated] = started.statements as Record<string, unknown>[];
  expect(meeting!.metBy).toEqual([{ type: "InRole", target: [{ type: "Person", id: "p1", label: "" }] }]);
  expect((negated!.contents as Record<string, unknown>[])[0]!.named).toEqual({ type: "Person", id: "p1", label: "" });
});
