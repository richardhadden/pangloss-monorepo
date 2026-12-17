// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from "vitest";
import { render } from "@solidjs/web";
import { createEffect, createMemo, createSignal, flush, Loading } from "solid-js";
import type { JSX } from "@solidjs/web";
import {
  ApiProvider,
  ComponentsProvider,
  ModelsProvider,
  ModulesProvider,
  ReferenceChip,
  SessionProvider,
} from "@pangloss/interface-core";
import type {
  ApiClient,
  ComponentMap,
  ListedLabels,
  ListLabelsProps,
  ModelDefinition,
  ModelDefinitions,
  ModuleManifest,
} from "@pangloss/interface-core";
import type { SimilarAnswer } from "../api";
import SimilarSection from "./SimilarSection";

const person = { name: "Person", kind: "Entity", fields: [], incoming: [] } as unknown as ModelDefinition;

const answer = (changes: Partial<SimilarAnswer> = {}): SimilarAnswer => ({
  status: "ok",
  results: [],
  profiles: ["default"],
  groups: [],
  ...changes,
});

const listed = answer({
  results: [
    { id: "p2", type: "Person", label: "Bertha", similarity: 0.9 },
    { id: "s1", type: "Statement", label: "A statement", similarity: 0.5, meta: { isHeadNode: false, headNodeId: "f1", headNodeType: "Factoid" } },
    { id: "p3", type: "Person", label: "Carl", similarity: -0.2 },
  ],
});

let roots: HTMLElement[] = [];
afterEach(() => {
  for (const root of roots) root.remove();
  roots = [];
});

const tick = () => new Promise((resolve) => setTimeout(resolve, 0));

async function settle() {
  for (let n = 0; n < 4; n++) {
    await tick();
    flush();
  }
}

/** The section as `ItemSections` gives it: in a `Loading` with no fallback */
function show(
  get: (...args: never[]) => Promise<unknown>,
  options: { loggedIn?: boolean; modules?: ModuleManifest[]; model?: ModelDefinition } = {},
) {
  const api = { get } as unknown as ApiClient;
  const root = document.createElement("div");
  document.body.append(root);
  roots.push(root);
  const user = options.loggedIn ? { username: "e2e", admin: false } : undefined;
  const Providers = (props: { children: JSX.Element }) => (
    <SessionProvider user={() => user as never}>
      <ApiProvider client={api}>
        <ComponentsProvider components={{ ReferenceChip } as ComponentMap}>
          <ModelsProvider definitions={{ models: {} } as unknown as ModelDefinitions}>
            <ModulesProvider modules={options.modules ?? []}>{props.children}</ModulesProvider>
          </ModelsProvider>
        </ComponentsProvider>
      </ApiProvider>
    </SessionProvider>
  );
  render(
    () => (
      <Providers>
        <Loading fallback={null}>
          <SimilarSection type="Person" id="p1" item={{ id: "p1", type: "Person" }} model={options.model ?? person} />
        </Loading>
      </Providers>
    ),
    root,
  );
  flush();
  return root;
}

const section = (root: HTMLElement) => root.querySelector('[data-testid="similar-section"]');
const rows = (root: HTMLElement) => [...root.querySelectorAll<HTMLElement>('[data-testid="similar-row"]')];
const menu = (root: HTMLElement, name: string) =>
  root.querySelector<HTMLButtonElement>(`button[role="combobox"][aria-label="${name}"]`);

async function choose(root: HTMLElement, name: string, value: string) {
  menu(root, name)!.click();
  flush();
  root.querySelector<HTMLElement>(`[role="option"][data-value="${value}"]`)!.click();
  flush();
  await settle();
}

describe("SimilarSection", () => {
  it("shows nothing while the answer is on its way", async () => {
    const get = vi.fn(() => new Promise<never>(() => undefined));
    const root = show(get);
    await settle();
    expect(get).toHaveBeenCalledWith("/Person/p1/similar", { limit: 10 });
    expect(root.textContent).toBe("");
  });

  it("shows nothing at all for an item whose class has no vectors", async () => {
    const root = show(vi.fn(async () => answer({ status: "excluded" })));
    await settle();
    expect(section(root)).toBeNull();
    expect(root.textContent).toBe("");
  });

  it("lists only what is very similar where the answer says so (an entity's page), and nothing below it", async () => {
    const root = show(vi.fn(async () => answer({ ...listed, listedFrom: 0.9 })));
    await settle();
    expect(rows(root)).toHaveLength(1);
    expect(section(root)?.textContent).toContain("Bertha");
    expect(section(root)?.textContent).not.toContain("A statement");
  });

  it("has no section where nothing is that similar, nor where the answer says none", async () => {
    const none = show(vi.fn(async () => answer({ ...listed, listedFrom: 0.95 })));
    const never = show(vi.fn(async () => answer({ ...listed, listedFrom: null })));
    await settle();
    expect(section(none)).toBeNull();
    expect(none.textContent).toBe("");
    expect(section(never)).toBeNull();
  });

  it("keeps the section when a choice in its menus finds nothing that similar", async () => {
    const get = vi.fn(async (_path: string, query: { profile?: string }) =>
      answer({ ...listed, profiles: ["default", "broad"], listedFrom: query.profile ? 0.95 : 0.9 }),
    );
    const root = show(get as never);
    await settle();
    expect(rows(root)).toHaveLength(1);
    await choose(root, "Profile", "broad");
    expect(rows(root)).toEqual([]);
    expect(section(root)?.textContent).toContain("Nothing similar found");
    expect(menu(root, "Profile")).not.toBeNull();
  });

  it("says that the similar are not worked out yet while the item is pending", async () => {
    const root = show(vi.fn(async () => answer({ status: "pending" })));
    await settle();
    expect(section(root)?.querySelector("h2")?.textContent).toBe("Similar");
    expect(section(root)?.textContent).toContain("Not worked out yet");
    expect(rows(root)).toEqual([]);
  });

  it("says when nothing similar was found", async () => {
    const root = show(vi.fn(async () => answer()));
    await settle();
    expect(section(root)?.textContent).toContain("Nothing similar found");
    expect(rows(root)).toEqual([]);
  });

  it("shows a statement inside a semantic space in the band of that space, as a list does", async () => {
    const denied = { id: "s2", type: "Statement", label: "It was not so", similarity: 0.4 };
    const meta = { isHeadNode: false, headNodeId: "f1", headNodeType: "Factoid", semanticSpaces: ["Denied"] };
    const root = show(vi.fn(async () => answer({ results: [{ ...denied, meta }, { ...denied, id: "s3" }] })));
    await settle();
    const [inSpace, plain] = rows(root);
    expect(inSpace.textContent).toContain("Denied");
    expect(plain.textContent).not.toContain("Denied");
  });

  it("lists the results nearest first, each a chip, a bar and the figure", async () => {
    const root = show(vi.fn(async () => listed));
    await settle();
    const shown = rows(root);
    expect(shown.map((row) => row.dataset.similarity)).toEqual(["0.9", "0.5", "-0.2"]);
    const links = shown.map((row) => row.querySelector("a")?.getAttribute("href"));
    // (a nested statement by its own page, as the lists link it)
    expect(links).toEqual(["/Person/p2", "/Statement/s1", "/Person/p3"]);
    expect(shown[0].textContent).toContain("Bertha");
    const bars = shown.map((row) => row.querySelector<HTMLElement>('[role="meter"]')!);
    expect(bars.map((bar) => bar.getAttribute("aria-label"))).toEqual([
      "Similarity 0.90",
      "Similarity 0.50",
      "Similarity -0.20",
    ]);
    expect(bars.map((bar) => (bar.firstElementChild as HTMLElement).style.width)).toEqual(["90%", "50%", "0%"]);
    expect(shown[1].lastElementChild?.textContent).toBe("0.50");
    // (one profile and no group: no menus)
    expect(menu(root, "Profile")).toBeNull();
    expect(menu(root, "Type")).toBeNull();
    expect(section(root)?.textContent).not.toContain("due for a rebuild");
  });

  it("says a rebuild is due under the list to someone logged in only", async () => {
    const due = answer({ ...listed, status: "rebuild_due" });
    const anyone = show(vi.fn(async () => due));
    const someone = show(vi.fn(async () => due), { loggedIn: true });
    await settle();
    expect(rows(anyone)).toHaveLength(3);
    expect(anyone.textContent).not.toContain("The similarity data is due for a rebuild");
    expect(rows(someone)).toHaveLength(3);
    expect(someone.textContent).toContain("The similarity data is due for a rebuild");
  });

  it("asks again with the profile and the type chosen, starting from all types", async () => {
    const get = vi.fn(async () => answer({ ...listed, profiles: ["default", "broad"], groups: ["Person"] }));
    const root = show(get);
    await settle();
    expect(get).toHaveBeenLastCalledWith("/Person/p1/similar", { limit: 10 });
    // (the person is in the group Person: it is not chosen for them)
    expect(menu(root, "Type")?.textContent).toContain("All types");
    expect(menu(root, "Profile")?.textContent).toContain("default");
    // (both in the section's bar, not in its heading, each after a caption that says what it is, with more on the pointer)
    const controls = section(root)!.querySelector<HTMLElement>('[data-testid="section-bar"] [data-testid="section-bar-controls"]')!;
    expect(section(root)?.querySelector("h2")?.textContent).toBe("Similar");
    const captioned = [...controls.querySelectorAll<HTMLElement>('[data-testid="similar-menu"]')];
    expect(captioned.map((each) => each.querySelector("span")?.textContent)).toEqual(["Similar by", "Show"]);
    expect(captioned.map((each) => each.querySelector("button")?.getAttribute("aria-label"))).toEqual(["Profile", "Type"]);
    expect(captioned[0].title).toContain("What makes two items similar");
    expect(captioned[1].title).toContain("of one type only");

    await choose(root, "Profile", "broad");
    expect(get).toHaveBeenLastCalledWith("/Person/p1/similar", { profile: "broad", limit: 10 });
    await choose(root, "Type", "Person");
    expect(get).toHaveBeenLastCalledWith("/Person/p1/similar", { profile: "broad", type: "Person", limit: 10 });
    expect(menu(root, "Type")?.dataset.value).toBe("Person");
    await choose(root, "Type", "");
    expect(get).toHaveBeenLastCalledWith("/Person/p1/similar", { profile: "broad", limit: 10 });
    // (the list stays on show)
    expect(rows(root)).toHaveLength(3);
  });

  it("with no module labelling the list, keeps no place for labels", async () => {
    const root = show(vi.fn(async () => listed), { modules: [{ name: "plain", components: {} }] });
    await settle();
    expect(rows(root)).toHaveLength(3);
    expect(root.querySelector('[data-testid="similar-labels"]')).toBeNull();
    // (nothing in the bar but the heading: one profile and no group)
    expect(section(root)?.querySelector('[data-testid="section-bar-controls"]')).toBeNull();
  });
});

// --- labelled by another module (`listLabels`, the list "similar") ----------------------------------------------

/** A module that labels "Similar" on the page of a statement: each listed Statement "Agrees". It records what it was given */
function labelling(record: ListLabelsProps[], read: (props: ListLabelsProps) => ListedLabels | undefined): ModuleManifest {
  function Labels(props: ListLabelsProps) {
    record.push(props);
    createEffect(
      () => read(props),
      (found) => {
        props.onRead(found);
      },
    );
    return null;
  }
  return {
    name: "labeller",
    components: {},
    listLabels: {
      Similar: {
        lists: ["similar"],
        applies: (model) => model.name === "Statement",
        component: () => Promise.resolve({ default: Labels }),
      },
    },
  };
}

const statement = { name: "Statement", kind: "Document", fields: [], incoming: [] } as unknown as ModelDefinition;

const labels: (props: ListLabelsProps) => ListedLabels = (props) => ({
  of: props.id,
  label: (id) =>
    props.items.find((item) => item.id === id)?.type === "Statement" ? <span data-testid="agrees">Agrees</span> : undefined,
});

describe("SimilarSection labelled by another module", () => {
  it("is not asked of the page of an item of a class it does not apply to", async () => {
    const record: ListLabelsProps[] = [];
    const root = show(vi.fn(async () => listed), { modules: [labelling(record, labels)] });
    await settle();
    expect(record).toEqual([]);
    expect(root.querySelector('[data-testid="similar-labels"]')).toBeNull();
  });

  it("is given the list in its order, and each row has its label at its end, after the figure", async () => {
    const record: ListLabelsProps[] = [];
    const get = vi.fn(async () => listed);
    const root = show(get, { modules: [labelling(record, labels)], model: statement });
    await settle();
    expect(record.length).toBeGreaterThan(0);
    const given = record.at(-1)!;
    expect(given.list).toBe("similar");
    expect([given.type, given.id]).toEqual(["Person", "p1"]);
    // (and the item as the section was given it: its meta says what holds it)
    expect(given.item).toEqual({ id: "p1", type: "Person" });
    expect(given.items).toEqual([
      { id: "p2", type: "Person" },
      { id: "s1", type: "Statement" },
      { id: "p3", type: "Person" },
    ]);
    const shown = rows(root);
    expect(shown).toHaveLength(3);
    const cells = shown.map((row) => row.querySelector('[data-testid="similar-labels"]'));
    expect(cells.every((cell) => cell !== null)).toBe(true);
    // (the label in the last cell, after the figure; the other rows' cells empty)
    expect(shown[1].lastElementChild?.textContent).toBe("Agrees");
    expect(shown[1].lastElementChild?.previousElementSibling?.textContent).toBe("0.50");
    expect(cells[0]!.textContent).toBe("");
    expect(get).toHaveBeenCalledTimes(1);
  });

  it("with nothing to say leaves the list as it is, with no row under the bar", async () => {
    const record: ListLabelsProps[] = [];
    const root = show(vi.fn(async () => listed), { modules: [labelling(record, () => undefined)], model: statement });
    await settle();
    expect(record.length).toBeGreaterThan(0);
    expect(rows(root)).toHaveLength(3);
    expect(root.querySelector('[data-testid="similar-labels"]')!.textContent).toBe("");
    expect(section(root)?.querySelector('[data-testid="section-bar"]')?.nextElementSibling?.tagName).toBe("UL");
  });

  it("does not show what it read of another item's list after a link to this one (the section is drawn again, not anew)", async () => {
    // (labels for the page of p1 at once; for any other page, never)
    const { root, setId } = showWithId(
      labellerOf((props) => (props.id === "p1" ? Promise.resolve(labels(props)) : new Promise<never>(() => undefined))),
    );
    await settle();
    expect(root.querySelectorAll('[data-testid="agrees"]')).toHaveLength(1);
    setId("p9");
    flush();
    await settle();
    expect(rows(root)).toHaveLength(3);
    expect(root.querySelectorAll('[data-testid="agrees"]')).toHaveLength(0);
  });

  it("shows only what is told of its own item (`of`)", async () => {
    const { root } = showWithId(labellerOf(async (props) => ({ ...labels(props), of: "elsewhere" })));
    await settle();
    expect(rows(root)).toHaveLength(3);
    expect(root.querySelectorAll('[data-testid="agrees"]')).toHaveLength(0);
  });

  it("a labeller that fails says so in the console, leaves the list as it is, and is tried again on the next item", async () => {
    const said = vi.spyOn(console, "error").mockImplementation(() => {});
    try {
      // (it throws while it is drawn for p1: its code is broken there, or not to be had)
      const { root, setId } = showWithId(
        labellerOf((props) => {
          if (props.id === "p1") throw new Error("broken");
          return Promise.resolve(labels(props));
        }, true),
      );
      await settle();
      expect(rows(root)).toHaveLength(3);
      expect(root.querySelectorAll('[data-testid="agrees"]')).toHaveLength(0);
      expect(said.mock.calls.some((call) => String(call[0]).includes("A list labeller of an interface module (labeller:Similar) failed"))).toBe(true);
      setId("p2");
      flush();
      await settle();
      expect(root.querySelectorAll('[data-testid="agrees"]')).toHaveLength(1);
    } finally {
      said.mockRestore();
    }
  });

  it("with no labeller, the menus are in the bar", async () => {
    const root = show(vi.fn(async () => ({ ...listed, profiles: ["default", "broad"] })), { modules: [] });
    await settle();
    expect(section(root)?.querySelector('[data-testid="section-bar-controls"] button[aria-label="Profile"]')).not.toBeNull();
  });
});

/** A module whose labeller tells what `read` gives of its props (a promise) */
function labellerOf(read: (props: ListLabelsProps) => Promise<ListedLabels>, throwsWhileDrawn = false): ModuleManifest[] {
  function Labels(props: ListLabelsProps) {
    if (throwsWhileDrawn) read(props);
    const found = createMemo(() => read(props));
    createEffect(
      () => found(),
      (told) => {
        props.onRead(told);
      },
    );
    return null;
  }
  return [
    {
      name: "labeller",
      components: {},
      listLabels: { Similar: { lists: ["similar"], applies: () => true, component: () => Promise.resolve({ default: Labels }) } },
    },
  ];
}

/** The section on a statement's page whose id can change, as a link to another item's page changes it */
function showWithId(modules: ModuleManifest[]) {
  const api = { get: vi.fn(async () => listed) } as unknown as ApiClient;
  const root = document.createElement("div");
  document.body.append(root);
  roots.push(root);
  const [id, setId] = createSignal("p1");
  render(
    () => (
      <SessionProvider user={() => undefined}>
        <ApiProvider client={api}>
          <ComponentsProvider components={{ ReferenceChip } as ComponentMap}>
            <ModelsProvider definitions={{ models: {} } as unknown as ModelDefinitions}>
              <ModulesProvider modules={modules}>
                <Loading fallback={null}>
                  <SimilarSection type="Statement" id={id()} item={{ id: id(), type: "Statement" }} model={statement} />
                </Loading>
              </ModulesProvider>
            </ModelsProvider>
          </ComponentsProvider>
        </ApiProvider>
      </SessionProvider>
    ),
    root,
  );
  flush();
  return { root, setId };
}

describe("SimilarSection when the page's item is read again", () => {
  /**
   * The section as the item page gives it, whose item is a read of the page made again on login (as `revalidateAll`
   * does) and on a link to another item: every read is held until let go, and what was asked is logged in order
   */
  function onItemPage() {
    const log: string[] = [];
    const waiting: { name: string; go: () => void }[] = [];
    const hold = <T,>(name: string, value: T) =>
      new Promise<T>((resolve) => {
        log.push(name);
        waiting.push({ name, go: () => resolve(value) });
      });
    const api = { get: (path: string) => hold(`similar ${path}`, listed) } as unknown as ApiClient;
    const [user, setUser] = createSignal<{ username: string; admin: boolean } | undefined>();
    const [id, setId] = createSignal("p1");
    const root = document.createElement("div");
    document.body.append(root);
    roots.push(root);
    render(
      () => (
        <SessionProvider user={() => user() as never}>
          <ApiProvider client={api}>
            <ComponentsProvider components={{ ReferenceChip } as ComponentMap}>
              <ModelsProvider definitions={{ models: {} } as unknown as ModelDefinitions}>
                <ModulesProvider modules={[]}>
                  {(() => {
                    const item = createMemo(() => {
                      user();
                      return hold(`item ${id()}`, { id: id(), type: "Person" });
                    });
                    return (
                      <Loading fallback={null}>
                        <SimilarSection type={item().type} id={item().id} item={item()} model={person} />
                      </Loading>
                    );
                  })()}
                </ModulesProvider>
              </ModelsProvider>
            </ComponentsProvider>
          </ApiProvider>
        </SessionProvider>
      ),
      root,
    );
    const letGo = async () => {
      while (waiting.length > 0) {
        waiting.shift()!.go();
        await settle();
      }
    };
    const asked = () => waiting.map((each) => each.name);
    return { root, log, asked, letGo, setUser, setId };
  }

  it("on login asks for the similar items beside the item, not once it has come, and only once", async () => {
    const page = onItemPage();
    await settle();
    await page.letGo();
    expect(rows(page.root)).toHaveLength(3);
    page.log.length = 0;
    page.setUser({ username: "ann", admin: false });
    await settle();
    // (both in the air at once)
    expect(page.asked().sort()).toEqual(["item p1", "similar /Person/p1/similar"]);
    await page.letGo();
    expect(page.log).toEqual(["item p1", "similar /Person/p1/similar"]);
    expect(rows(page.root)).toHaveLength(3);
  });

  it("on a link to another item asks for that item's similar items once it has come", async () => {
    const page = onItemPage();
    await settle();
    await page.letGo();
    page.log.length = 0;
    page.setId("p9");
    await settle();
    expect(page.asked()).toEqual(["item p9"]);
    await page.letGo();
    expect(page.log).toEqual(["item p9", "similar /Person/p9/similar"]);
  });
});
