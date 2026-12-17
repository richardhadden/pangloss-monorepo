// The claims of identity read for an entity's section (`readClaims`): whether there are more statements than were read,
// which the section says ("There are more statements than are shown here."), so that a group is not taken as complete
import type { ApiClient, FieldDefinition, ModelDefinition, ModelDefinitions } from "@pangloss/interface-core";
import { expect, test, vi } from "vitest";
import { readClaims } from "./IdentitySection";

// (shaped as the export gives them: `identity.test.ts` has the same models and more)
const base = { description: null, dbField: false, readOnly: false, required: false, nullable: true };
const relation = (name: string, options: unknown[], markers?: unknown[]): FieldDefinition =>
  ({ ...base, name, key: name, kind: "relation", many: true, reverseName: `${name}_reverse`, options, validators: [], subclasses: [], markers }) as FieldDefinition;
const model = (name: string, kind: ModelDefinition["kind"], fields: FieldDefinition[], incoming: unknown[] = []): ModelDefinition =>
  ({ name, kind, abstract: false, parent: null, concreteTypes: [name], fields, incoming, interfaceMeta: null }) as unknown as ModelDefinition;
const CLAIM = [{ name: "IdentityClaim", keepOnMerge: true, identityClaim: true }];
const sameEntity = { kind: "reifiedRelationDocument", type: "SameEntity", edgeModel: null, params: {} };

const DEFINITIONS = {
  models: {
    Person: model("Person", "Entity", [], [
      { name: "statements_reverse", key: "statementsReverse", sources: [{ model: "Factoid", field: "statements", viaReified: true }] },
    ]),
    SameEntity: model("SameEntity", "ReifiedRelationDocument", [relation("target", [{ kind: "typeVar", name: "T", edgeModel: null }], CLAIM)]),
    Factoid: model("Factoid", "Document", [relation("statements", [sameEntity])]),
  },
  enums: {},
} as unknown as ModelDefinitions;

const ref = (id: string) => ({ type: "Person", id, label: id.toUpperCase(), mergedInto: null });
const factoid = (n: number) => ({
  type: "Factoid",
  id: `f${n}`,
  label: `Factoid ${n}`,
  meta: {},
  statements: [{ type: "SameEntity", id: `s${n}`, label: "Same", argument: null, meta: { semanticSpaces: [] }, target: [ref("a"), ref(`p${n}`)] }],
});

function client(count: number, shown: number) {
  const get = vi.fn(async (_path: string, _query?: unknown) => ({
    results: Array.from({ length: shown }, (_, n) => factoid(n)),
    count,
    page: 1,
    pageSize: 100,
  }));
  return { api: { baseUrl: "/api", get } as unknown as ApiClient, get };
}

const FIELDS = [{ key: "statementsReverse", direct: false }];

test("more statements than were read (over a page of a reverse field) are said to be more", async () => {
  const { api, get } = client(150, 100);
  const read = await readClaims(api, DEFINITIONS, "Person", "a", FIELDS);
  expect(get).toHaveBeenCalledWith("/Person/a/incoming/statementsReverse", { page: 1, page_size: 100 });
  expect(read.claims).toHaveLength(100);
  expect(read.more).toBe(true);
});

test("all of them read: there are no more", async () => {
  const { api } = client(3, 3);
  const read = await readClaims(api, DEFINITIONS, "Person", "a", FIELDS);
  expect(read.claims).toHaveLength(3);
  expect(read.more).toBe(false);
});
