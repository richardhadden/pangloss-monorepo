import { expect, test } from "vitest";
import type { ModelDefinition, ModelDefinitions, RelationOption } from "../types";
import { citationFits, citationOf, citeTargets } from "./cite";
import { fitsRelation } from "./clipboard";
import { CITATION } from "./typeChoices";

const model = (name: string, extra: Partial<ModelDefinition> = {}) =>
  ({ name, kind: "Document", parent: null, abstract: false, concreteTypes: [name], fields: [], incoming: [], ...extra }) as ModelDefinition;
const relation = (name: string, options: RelationOption[]) =>
  ({ name, key: name, kind: "relation", many: true, options }) as never;
const cites = (...names: string[]): RelationOption => ({ kind: "document", type: CITATION, cites: names }) as RelationOption;

// A Gloss cites Events (a Deed is one); a Judgement, inside a Negative, cites Statements; a Note cites nothing
const definitions = {
  models: {
    Event: model("Event", { abstract: true, concreteTypes: ["Deed", "Meeting"] }),
    Deed: model("Deed", { parent: "Event" }),
    Meeting: model("Meeting", { parent: "Event" }),
    Statement: model("Statement"),
    Note: model("Note", { fields: [relation("about", [{ kind: "document", type: "Deed", edgeModel: null }])] }),
    Gloss: model("Gloss", { fields: [relation("glosses", [cites("Event")])] }),
    Judgement: model("Judgement", {
      fields: [
        relation("on", [
          {
            kind: "semanticSpace",
            type: "Negative",
            edgeModel: null,
            params: { T: { typeVar: "T", options: [cites("Statement")] } },
          } as RelationOption,
        ]),
      ],
    }),
    Person: model("Person", { kind: "Entity" }),
  },
  enums: {},
} as unknown as ModelDefinitions;

const deed = citationOf({
  head: { type: "Charter", id: "c1", label: "Charter of 1200" },
  part: { type: "Deed", id: "d1", label: "Gift", spaces: ["Rumour"] },
});

test("what can be cited: every class a Cites field names, with those below it, inside a space's options too", () => {
  expect([...citeTargets(definitions)].sort()).toEqual(["Deed", "Event", "Meeting", "Statement"]);
});

test("a citation is made as the citation picker makes one", () => {
  expect(deed).toEqual({
    type: CITATION,
    targetId: "d1",
    targetType: "Deed",
    targetLabel: "Gift",
    targetHeadId: "c1",
    targetHeadType: "Charter",
    targetHeadLabel: "Charter of 1200",
    targetSpaces: ["Rumour"],
    targetState: "there",
    changedSinceCited: false,
  });
});

test("a citation fits a field that cites its class or a class above it, and no other", () => {
  expect(citationFits(definitions, deed, cites("Event"))).toBe(true);
  expect(citationFits(definitions, deed, cites("Deed"))).toBe(true);
  expect(citationFits(definitions, deed, cites("Statement"))).toBe(false);
  expect(citationFits(definitions, deed, { kind: "document", type: "Deed", edgeModel: null } as RelationOption)).toBe(false);
  // (one that does not say what it cites is not pasted)
  expect(citationFits(definitions, { ...deed, targetId: undefined }, cites("Event"))).toBe(false);
});

test("pasting: a Cites field takes the citation; a field of documents does not, nor one citing something else", () => {
  expect(fitsRelation(definitions, deed, [cites("Event")], {})).toBe(true);
  expect(fitsRelation(definitions, deed, [cites("Statement")], {})).toBe(false);
  expect(fitsRelation(definitions, deed, [{ kind: "document", type: "Deed", edgeModel: null } as RelationOption], {})).toBe(
    false,
  );
});
