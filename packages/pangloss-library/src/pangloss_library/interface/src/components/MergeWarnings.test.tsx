// @vitest-environment happy-dom
import { afterEach, expect, it, vi } from "vitest";
import { render } from "@solidjs/web";
import { flush, Loading } from "solid-js";
import { ApiProvider, ComponentsProvider, ModelsProvider, ReferenceChip, SessionProvider } from "@pangloss/interface-core";
import type { ApiClient, ComponentMap, FieldDefinition, ModelDefinition, ModelDefinitions } from "@pangloss/interface-core";
import type { Cluster } from "../identity";
import MergeWarnings from "./MergeWarnings";

// On the comparison of two entities before a merge (the place `mergeComparison`): what statements of identity say
// against merging them, as the comparison page draws the part

const base = { description: null, dbField: false, readOnly: false, required: false, nullable: true };
const relation = (name: string, options: unknown[], markers?: unknown[]): FieldDefinition =>
  ({ ...base, name, key: name, kind: "relation", many: true, reverseName: `${name}_reverse`, options, validators: [], subclasses: [], markers }) as FieldDefinition;
const model = (name: string, kind: ModelDefinition["kind"], fields: FieldDefinition[], incoming: unknown[] = []): ModelDefinition =>
  ({ name, kind, abstract: false, parent: null, concreteTypes: [name], fields, incoming, interfaceMeta: null }) as unknown as ModelDefinition;

const CLAIM = [{ name: "IdentityClaim", keepOnMerge: true, identityClaim: true }];
const sameEntity = { kind: "reifiedRelationDocument", type: "SameEntity", edgeModel: null, params: {} };
const not = { kind: "semanticSpace", type: "Not", edgeModel: null, params: { T: { typeVar: "T", options: [sameEntity] } } };

const DEFINITIONS = {
  models: {
    Person: model("Person", "Entity", [], [
      { name: "statements_reverse", key: "statementsReverse", sources: [{ model: "Factoid", field: "statements", viaReified: true }] },
    ]),
    Place: model("Place", "Entity", [], []),
    SameEntity: model("SameEntity", "ReifiedRelationDocument", [relation("target", [{ kind: "typeVar", name: "T", edgeModel: null }], CLAIM)]),
    Not: { ...model("Not", "SemanticSpace", []), veridical: -1, fit: "describes", logical: { not: true }, unary: true, degree: null },
    Factoid: model("Factoid", "Document", [relation("statements", [sameEntity, not])]),
  },
  enums: {},
} as unknown as ModelDefinitions;

const ref = (id: string, label = id.toUpperCase()) => ({ type: "Person", id, label, mergedInto: null });
const denial = {
  type: "Factoid",
  id: "f1",
  label: "Charter",
  meta: {},
  statements: [
    { type: "Not", id: "n1", contents: [{ type: "SameEntity", id: "s1", label: "A is not B", meta: {}, target: [ref("a"), ref("b")] }] },
  ],
};

const cluster = (entity: string, members: string[], more: Partial<Cluster> = {}): Cluster => ({
  entity: ref(entity),
  steps: "all",
  members: members.map((id) => ({ ...ref(id), distance: 1, through: [] })),
  size: members.length + 1,
  warningSize: 3,
  large: false,
  claims: [],
  inSpaces: [],
  saidDifferent: [],
  truncated: false,
  ...more,
});

let roots: HTMLElement[] = [];
afterEach(() => {
  for (const root of roots) root.remove();
  roots = [];
});

async function settle() {
  for (let n = 0; n < 8; n++) {
    await new Promise((resolve) => setTimeout(resolve, 0));
    flush();
  }
}

function show(answers: { incoming?: unknown[]; a?: Cluster | "fails"; b?: Cluster | "fails" }, type = "Person") {
  const get = vi.fn(async (path: string) => {
    if (path === "/Person/a/incoming/statementsReverse") {
      const results = answers.incoming ?? [];
      return { results, count: results.length, page: 1, pageSize: 100 };
    }
    const cluster = /^\/identity\/(\w+)\/cluster$/.exec(path);
    if (cluster) {
      const found = answers[cluster[1] as "a" | "b"];
      if (!found || found === "fails") throw new Error("no cluster");
      return found;
    }
    throw new Error(`not expected: ${path}`);
  });
  const api = { get } as unknown as ApiClient;
  const root = document.createElement("div");
  document.body.append(root);
  roots.push(root);
  render(
    () => (
      <SessionProvider user={() => undefined}>
        <ApiProvider client={api}>
          <ComponentsProvider components={{ ReferenceChip } as ComponentMap}>
            <ModelsProvider definitions={DEFINITIONS}>
              <Loading fallback={null}>
                <MergeWarnings
                  survivor={{ type, id: "a", label: "Ann" }}
                  absorbed={{ type, id: "b", label: "Anna" }}
                />
              </Loading>
            </ModelsProvider>
          </ComponentsProvider>
        </ApiProvider>
      </SessionProvider>
    ),
    root,
  );
  return { root, get };
}

const $ = (root: HTMLElement, testid: string) => root.querySelector<HTMLElement>(`[data-testid="${testid}"]`);

it("says that a statement says the two are different, with the statement and its document as chips", async () => {
  const { root } = show({ incoming: [denial], a: cluster("a", []), b: cluster("b", []) });
  await settle();
  const said = $(root, "merge-said-different")!;
  expect(said.textContent).toContain("A statement says these two are different:");
  const links = [...said.querySelectorAll("a")].map((link) => link.getAttribute("href"));
  expect(links).toEqual(["/Factoid/f1?show=s1", "/Factoid/f1"]);
  expect($(root, "merge-group-large")).toBeNull();
});

it("says how large a group of entities said to be the same the merge makes, where it is large, and what was not followed", async () => {
  const { root } = show({ a: cluster("a", ["c"]), b: cluster("b", ["d"], { truncated: true }) });
  await settle();
  expect($(root, "merge-group-large")!.textContent).toContain("a group of 4 entities");
  expect($(root, "merge-group-truncated")).not.toBeNull();
  expect($(root, "merge-said-different")).toBeNull();
});

it("names two of the group that a statement says are different", async () => {
  const contradiction = {
    id: "s7",
    type: "SameEntity",
    label: "C is not D",
    head: { type: "Factoid", id: "f7", label: "Another" },
    spaces: ["Not"],
    between: ["c", "d"] as [string, string],
    argument: null,
  };
  const { root } = show({ a: cluster("a", ["c", "d"], { saidDifferent: [contradiction], warningSize: 10 }), b: cluster("b", []) });
  await settle();
  const line = $(root, "merge-group-contradiction")!;
  expect([...line.querySelectorAll("a")].map((link) => link.getAttribute("href"))).toEqual([
    "/Person/c",
    "/Person/d",
    "/Factoid/f7?show=s7",
  ]);
});

it("shows nothing where there is nothing to warn of, or nothing could be read", async () => {
  const quiet = show({ a: cluster("a", []), b: cluster("b", []) });
  await settle();
  expect($(quiet.root, "merge-identity-warnings")).toBeNull();
  const failing = show({ a: "fails", b: "fails" });
  await settle();
  expect($(failing.root, "merge-identity-warnings")).toBeNull();
});

it("asks nothing of a class no statement of identity can name", async () => {
  const { root, get } = show({}, "Place");
  await settle();
  expect(get).not.toHaveBeenCalled();
  expect(root.textContent).toBe("");
});
