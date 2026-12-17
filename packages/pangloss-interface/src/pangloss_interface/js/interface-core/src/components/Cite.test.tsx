// @vitest-environment happy-dom
import { render } from "@solidjs/web";
import { flush } from "solid-js";
import { afterEach, beforeEach, expect, test } from "vitest";
import type { User } from "../api";
import {
  ClipboardProvider,
  ComponentsProvider,
  ConsoleMountProvider,
  ModelsProvider,
  ModulesProvider,
  NavExpandedProvider,
  SessionProvider,
  ToastsProvider,
  useClipboard,
  userIsLoggedIn,
} from "../context";
import type { ClipEntry } from "../context";
import { CITATION } from "../schema";
import type { CiteTarget, ComponentMap, FieldDefinition, ModelDefinition, ModelDefinitions } from "../types";
import { useBottomBar } from "./bottomBar";
import { pageCiteTarget } from "./Cite";
import { Console } from "./Console";
import { ConsoleBar } from "./ConsoleBar";
import { ItemContents } from "./ItemContents";
import { ReferenceChip } from "./ReferenceChip";
import { Toasts } from "./Toasts";

const model = (name: string, kind: ModelDefinition["kind"], fields: FieldDefinition[] = []): ModelDefinition => ({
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
  fields,
  incoming: [],
});
const relation = (key: string, options: unknown[]) =>
  ({ name: key, key, kind: "relation", many: true, options, dbField: false, readOnly: false }) as unknown as FieldDefinition;

// A Charter holds Deeds (some inside a Rumour) and Clauses; a Gloss cites Deeds; nothing cites a Clause
const definitions: ModelDefinitions = {
  models: {
    Charter: model("Charter", "Document", [
      relation("deeds", [
        { kind: "document", type: "Deed", edgeModel: null },
        { kind: "semanticSpace", type: "Rumour", edgeModel: null, params: { T: { typeVar: "T", options: [{ kind: "document", type: "Deed", edgeModel: null }] } } },
      ]),
      relation("clauses", [{ kind: "document", type: "Clause", edgeModel: null }]),
    ]),
    Deed: model("Deed", "Document"),
    Clause: model("Clause", "Document"),
    Rumour: model("Rumour", "SemanticSpace", [relation("contents", [{ kind: "typeVar", name: "T", edgeModel: null }])]),
    Gloss: model("Gloss", "Document", [relation("glosses", [{ kind: "document", type: CITATION, cites: ["Deed"] }])]),
  },
  enums: {},
};

const demo = { username: "demo", email: "d@example.org", fullName: null, admin: false } as User;

const charter = {
  id: "c1",
  type: "Charter",
  label: "Charter of 1200",
  deeds: [
    { id: "d1", type: "Deed", label: "Gift" },
    { id: "r1", type: "Rumour", contents: [{ id: "d2", type: "Deed", label: "Sale" }] },
  ],
  clauses: [{ id: "k1", type: "Clause", label: "Witnesses" }],
};
const asWhole: CiteTarget = {
  head: { type: "Charter", id: "c1", label: "Charter of 1200" },
  part: { type: "Charter", id: "c1", label: "Charter of 1200", spaces: [] },
};

let entries: () => ClipEntry[];
let bar: ReturnType<typeof useBottomBar>;
let registerPage: () => () => void;
function Probe() {
  const clipboard = useClipboard()!;
  entries = clipboard.entries;
  registerPage = clipboard.registerPage;
  bar = useBottomBar();
  return null;
}

let dispose: (() => void) | undefined;
beforeEach(() => localStorage.clear());
afterEach(() => {
  dispose?.();
  document.body.innerHTML = "";
});

function show(
  cite: CiteTarget | undefined,
  consoleCite?: CiteTarget,
  user: User | null = demo,
  /** As the item page gives it: only for someone logged in, the session read where the prop is */
  bySession = false,
) {
  const container = document.createElement("div");
  document.body.append(container);
  dispose = render(
    () => (
      <SessionProvider user={() => user ?? undefined}>
        <ToastsProvider>
          <ClipboardProvider owner={() => user?.username}>
            <NavExpandedProvider>
              <ConsoleMountProvider>
                <ComponentsProvider components={{ ReferenceChip } as ComponentMap}>
                  <ModelsProvider definitions={definitions}>
                    <Probe />
                    <ModulesProvider modules={[]}>
                      <ConsoleBar />
                      <Toasts />
                      <Console type="Charter" label="Charter of 1200" item={{ type: "Charter", id: "c1" }} page="item" cite={consoleCite} />
                      <ItemContents item={charter} cite={bySession ? (userIsLoggedIn() ? cite : undefined) : cite} />
                    </ModulesProvider>
                  </ModelsProvider>
                </ComponentsProvider>
              </ConsoleMountProvider>
            </NavExpandedProvider>
          </ClipboardProvider>
        </ToastsProvider>
      </SessionProvider>
    ),
    container,
  );
  return container;
}

const settle = () => new Promise((resolve) => setTimeout(resolve));
const citeButtons = () => [...document.body.querySelectorAll<HTMLButtonElement>("button[data-cite]")];

test("on a read page each part a Cites field may cite has a Cite button on its head; others have none", async () => {
  show(asWhole);
  await settle();
  expect(citeButtons().map((button) => button.getAttribute("aria-label"))).toEqual(["Cite Gift", "Cite Sale"]);
  // (beside the link of the part's head, not in it)
  expect(citeButtons()[0]!.closest("a")).toBeNull();
});

test("Cite puts a citation of the part on the clipboard, with its document and the spaces round it", async () => {
  show(asWhole);
  await settle();
  citeButtons()[1]!.click();
  flush();
  expect(entries()).toHaveLength(1);
  expect(entries()[0]).toMatchObject({
    cut: false,
    source: "c1",
    value: {
      type: CITATION,
      targetId: "d2",
      targetType: "Deed",
      targetLabel: "Sale",
      targetHeadId: "c1",
      targetHeadType: "Charter",
      targetHeadLabel: "Charter of 1200",
      targetSpaces: ["Rumour"],
      targetState: "there",
      changedSinceCited: false,
    },
  });
  // (and says so)
  expect(document.body.querySelector('[role="status"]')!.textContent).toContain("A citation of Sale is on the clipboard");
});

test("a target the page works out from the session is read where the page is, not on the click (no owner there)", async () => {
  show(asWhole, undefined, demo, true);
  await settle();
  expect(citeButtons()).toHaveLength(2);
  citeButtons()[0]!.click();
  flush();
  expect(entries()[0]?.value).toMatchObject({ targetId: "d1" });
});

test("a page that does not offer it (no one logged in: no target given) has no Cite buttons", async () => {
  show(undefined);
  await settle();
  expect(citeButtons()).toHaveLength(0);
});

test("the console has Cite for the item when the page gives it, for someone logged in", async () => {
  show(undefined, asWhole);
  await settle();
  const button = document.body.querySelector<HTMLButtonElement>('button[aria-label="Cite Charter of 1200"]');
  expect(button).not.toBeNull();
  button!.click();
  flush();
  expect(entries()[0]!.value).toMatchObject({ targetId: "c1", targetHeadId: "c1", targetType: "Charter", targetSpaces: [] });
});

test("and none for no one, even if given", async () => {
  show(undefined, asWhole, null);
  await settle();
  expect(document.body.querySelector('button[aria-label="Cite Charter of 1200"]')).toBeNull();
});

test("the clipboard's bar is wanted on a read page that registers, when something is on it, and not after", async () => {
  show(asWhole);
  await settle();
  citeButtons()[0]!.click();
  flush();
  expect(entries()).toHaveLength(1);
  expect(bar.clipShown()).toBe(false);
  const gone = registerPage();
  flush();
  expect(bar.clipShown()).toBe(true);
  gone();
  flush();
  expect(bar.clipShown()).toBe(false);
});

// (the e2e project's shape, as `export_models()` gives it: a Deed holds Provisions, plain or Denied; a Gloss cites
// Provisions, `{"kind": "document", "type": "PGCitation", "cites": ["Provision"]}`; nothing cites a Deed)
const deedProject: ModelDefinitions = {
  models: {
    Deed: model("Deed", "Document", [
      relation("provisions", [
        { kind: "document", type: "Provision", edgeModel: null },
        { kind: "semanticSpace", type: "Denied", edgeModel: null, params: { T: { typeVar: "T", options: [{ kind: "document", type: "Provision", edgeModel: null }] } } },
      ]),
    ]),
    Provision: model("Provision", "Document"),
    Denied: model("Denied", "SemanticSpace", [relation("contents", [{ kind: "typeVar", name: "T", edgeModel: null }])]),
    Gloss: model("Gloss", "Document", [relation("cites", [{ kind: "document", type: CITATION, edgeModel: null, cites: ["Provision"] }])]),
    PGCitation: model("PGCitation", "Document"),
    Person: model("Person", "Entity"),
  },
  enums: {},
};

test("a read page's item that nothing cites still offers its parts that can be cited; the console offers it only if it can be", () => {
  const deed = { id: "d1", type: "Deed", label: "Deed of Ghent", meta: { semanticSpaces: [] } as never };
  // (the page: its parts, whatever its own class)
  expect(pageCiteTarget(deedProject, deed)).toEqual({
    head: { type: "Deed", id: "d1", label: "Deed of Ghent" },
    part: { type: "Deed", id: "d1", label: "Deed of Ghent", spaces: [] },
  });
  // (the console: the item itself, which no field cites)
  expect(pageCiteTarget(deedProject, deed, true)).toBeUndefined();
  // (a provision's own page: as a part of its deed, in the space round it there)
  const provision = {
    id: "p2",
    type: "Provision",
    label: "The toll is owed",
    meta: { headNodeType: "Deed", headNodeId: "d1", headNodeLabel: "Deed of Ghent", semanticSpaces: ["Denied"] } as never,
  };
  expect(pageCiteTarget(deedProject, provision, true)).toEqual({
    head: { type: "Deed", id: "d1", label: "Deed of Ghent" },
    part: { type: "Provision", id: "p2", label: "The toll is owed", spaces: ["Denied"] },
  });
  // (an entity is never cited)
  expect(pageCiteTarget(deedProject, { id: "x", type: "Person", label: "Ann" })).toBeUndefined();
});

test("a reified relation document a Cites field may cite has Cite on its head too", async () => {
  const project: ModelDefinitions = {
    models: {
      Charter: model("Charter", "Document", [
        relation("witnessed", [{ kind: "reifiedRelationDocument", type: "Witnessing", edgeModel: null, params: {} }]),
      ]),
      Witnessing: model("Witnessing", "ReifiedRelationDocument", [relation("target", [{ kind: "entity", type: "Person", edgeModel: null }])]),
      Person: model("Person", "Entity"),
      Gloss: model("Gloss", "Document", [relation("glosses", [{ kind: "document", type: CITATION, edgeModel: null, cites: ["Witnessing"] }])]),
    },
    enums: {},
  };
  const item = {
    id: "c1",
    type: "Charter",
    label: "Charter",
    witnessed: [{ id: "w1", type: "Witnessing", label: "Witnessed by Ann", target: [{ id: "p1", type: "Person", label: "Ann" }] }],
  };
  const container = document.createElement("div");
  document.body.append(container);
  dispose = render(
    () => (
      <SessionProvider user={() => demo}>
        <ToastsProvider>
          <ClipboardProvider owner={() => "demo"}>
            <ComponentsProvider components={{ ReferenceChip } as ComponentMap}>
              <ModelsProvider definitions={project}>
                <ModulesProvider modules={[]}>
                  <ItemContents item={item} cite={pageCiteTarget(project, item)} />
                </ModulesProvider>
              </ModelsProvider>
            </ComponentsProvider>
          </ClipboardProvider>
        </ToastsProvider>
      </SessionProvider>
    ),
    container,
  );
  await settle();
  expect(citeButtons().map((button) => button.getAttribute("aria-label"))).toEqual(["Cite Witnessed by Ann"]);
});
