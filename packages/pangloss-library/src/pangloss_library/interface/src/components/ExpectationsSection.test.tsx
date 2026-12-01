// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from "vitest";
import { render } from "@solidjs/web";
import { flush, Loading } from "solid-js";
import type { JSX } from "@solidjs/web";
import { ApiError, ApiProvider, ComponentsProvider, ModelsProvider, ReferenceChip, SessionProvider } from "@pangloss/interface-core";
import type { ApiClient, ComponentMap, ModelDefinition, ModelDefinitions } from "@pangloss/interface-core";
import type { Cited, Expectation, Expectations, Proposal } from "../expectations";
import ExpectationsSection from "./ExpectationsSection";

const memberOf = {
  name: "MemberOf",
  kind: "Document",
  fields: [],
  incoming: [],
  extras: { expectedBy: ["NegativeExpectation"] },
} as unknown as ModelDefinition;
const note = { name: "Note", kind: "Document", fields: [], incoming: [] } as unknown as ModelDefinition;
const definitions = { models: { MemberOf: memberOf, Note: note }, enums: {} } as unknown as ModelDefinitions;

const path = [
  { kind: "document", type: "Factoid", id: "f1", field: "statements" },
  { kind: "space", type: "Negative", id: "n1", field: "contents" },
];

const cited = (id: string, changes: Partial<Cited> = {}): Cited => ({
  id,
  type: "MemberOf",
  label: `Statement ${id}`,
  path: [{ kind: "document", type: "Factoid", id: `${id}-f`, field: "statements" }],
  state: "there",
  changedSinceCited: false,
  ...changes,
});

const expectation = (id: string, changes: Partial<Expectation> = {}): Expectation => ({
  id,
  type: "NegativeExpectation",
  label: `Expectation ${id}`,
  howExpected: "expected",
  howDefeated: "not_said",
  note: "",
  statement: cited("s1", { path }),
  grounds: [],
  changedSinceCited: false,
  newEvidence: false,
  createdBy: [{ username: "ann", kind: "user", version: null, date: null }],
  createdWhen: "2026-11-29T10:00:00+00:00",
  ...changes,
});

const answer = (expectations: Expectation[] = [], changes: Partial<Expectations> = {}): Expectations => ({
  statement: { id: "s1", type: "MemberOf", label: "Grimoald in the army", path },
  classes: ["NegativeExpectation"],
  expectable: true,
  expectations,
  ...changes,
});

let roots: HTMLElement[] = [];
afterEach(() => {
  for (const root of roots) root.remove();
  roots = [];
});

const tick = () => new Promise((resolve) => setTimeout(resolve, 0));

async function settle() {
  for (let n = 0; n < 6; n++) {
    await tick();
    flush();
  }
}

/** The section as `ItemSections` gives it (in a `Loading` with no fallback), the route answered by `read` */
function show(read: () => Promise<Expectations>, options: { loggedIn?: boolean; model?: ModelDefinition } = {}) {
  const get = vi.fn((_path: string) => read());
  const api = { get } as unknown as ApiClient;
  const root = document.createElement("div");
  document.body.append(root);
  roots.push(root);
  const user = options.loggedIn ? { username: "e2e", admin: false } : undefined;
  const Providers = (props: { children: JSX.Element }) => (
    <SessionProvider user={() => user as never}>
      <ApiProvider client={api}>
        <ComponentsProvider components={{ ReferenceChip } as ComponentMap}>
          <ModelsProvider definitions={definitions}>{props.children}</ModelsProvider>
        </ComponentsProvider>
      </ApiProvider>
    </SessionProvider>
  );
  render(
    () => (
      <Providers>
        <Loading fallback={null}>
          <ExpectationsSection type="MemberOf" id="s1" item={{ id: "s1", type: "MemberOf" }} model={options.model ?? memberOf} />
        </Loading>
      </Providers>
    ),
    root,
  );
  flush();
  return { root, get };
}

const section = (root: HTMLElement) => root.querySelector<HTMLElement>('[data-testid="expectations-section"]');
const rows = (root: HTMLElement) => [...root.querySelectorAll<HTMLElement>('[data-testid="expectation"]')];

describe("ExpectationsSection", () => {
  it("asks nothing, and shows nothing, for a class no expectation may cite", async () => {
    const { root, get } = show(async () => answer(), { model: note });
    await settle();
    expect(get).not.toHaveBeenCalled();
    expect(root.textContent).toBe("");
  });

  it("says that no one has judged it, and offers no + to someone not logged in", async () => {
    const { root, get } = show(async () => answer());
    await settle();
    expect(get).toHaveBeenCalledWith("/expectations/MemberOf/s1");
    expect(section(root)?.querySelector("h2")?.textContent).toBe("How expected was it?");
    expect(root.querySelector('[data-testid="expectations-none"]')?.textContent).toBe("No one has judged how expected this was");
    expect(root.querySelector('[data-testid="expectation-add"]')).toBeNull();
  });

  it("lists each expectation: its chip, its step of five, how it failed, who, its note and its grounds as chips", async () => {
    const { root } = show(async () =>
      answer([
        expectation("x2", { howExpected: "unlikely", howDefeated: "ground_failed" }),
        expectation("x1", {
          note: "A hostage among them",
          grounds: [cited("g1"), cited("g2", { state: "hidden", label: null, path: [] })],
        }),
      ]),
    );
    await settle();
    const [newer, older] = rows(root);
    expect(rows(root).map((row) => row.dataset.id)).toEqual(["x2", "x1"]);
    expect(newer.querySelector('a[href="/NegativeExpectation/x2"]')?.textContent).toContain("Expectation x2");
    const scale = newer.querySelector<HTMLElement>('[data-testid="expectation-how"]')!;
    expect(scale.dataset.how).toBe("unlikely");
    expect(scale.textContent).toBe("unlikely");
    const meter = scale.querySelector('[role="meter"]')!;
    expect(meter.getAttribute("aria-valuenow")).toBe("2");
    expect([...meter.children].map((cell) => cell.classList.contains("bg-slate-600"))).toEqual([true, true, false, false, false]);
    expect(newer.querySelector('[data-testid="expectation-defeated"]')?.textContent).toBe("What it rested on did not hold");
    expect(newer.textContent).toContain("by ann");
    expect(newer.querySelector('[data-testid="expectation-grounds"]')).toBeNull();

    expect(older.querySelector('[data-testid="expectation-how"]')?.textContent).toBe("expected");
    expect(older.querySelector('[data-testid="expectation-defeated"]')?.textContent).toBe("No reason given");
    expect(older.querySelector('[data-testid="expectation-note"]')?.textContent).toBe("A hostage among them");
    const grounds = [...older.querySelectorAll<HTMLElement>('[data-testid="expectation-ground"]')];
    expect(grounds.map((ground) => ground.dataset.state)).toEqual(["there", "hidden"]);
    // (a ground is a chip, a link to it; one the reader may not see is said to be so)
    expect(grounds[0]!.querySelector('a[href="/MemberOf/g1"]')?.textContent).toContain("Statement g1");
    expect(grounds[1]!.textContent).toBe("Something in a document that is not yet published");
    expect(older.querySelector('[data-testid="expectation-changed"]')).toBeNull();
    expect(older.querySelector('[data-testid="expectation-new-evidence"]')).toBeNull();
  });

  it("says what changed since it was cited, and new evidence since it was judged", async () => {
    const { root } = show(async () =>
      answer([
        expectation("x1", {
          changedSinceCited: true,
          newEvidence: true,
          grounds: [cited("g1", { changedSinceCited: true }), cited("g2")],
        }),
      ]),
    );
    await settle();
    const [row] = rows(root);
    expect(row!.querySelector('[data-testid="expectation-changed"]')?.textContent).toBe(
      "What it cites has changed since it was judged",
    );
    expect(row!.querySelector('[data-testid="expectation-new-evidence"]')?.textContent).toBe("New evidence since this was judged");
    const marked = [...row!.querySelectorAll('[data-testid="expectation-ground"]')].map(
      (ground) => ground.querySelector('[data-testid="expectation-ground-changed"]') !== null,
    );
    expect(marked).toEqual([true, false]);
  });

  it("offers + to someone logged in, where a class may cite it", async () => {
    const { root } = show(async () => answer(), { loggedIn: true });
    await settle();
    const add = root.querySelector<HTMLButtonElement>('[data-testid="expectation-add"]');
    expect(add?.textContent).toBe("+ Judge how expected it was");
    expect(add?.getAttribute("aria-haspopup")).toBe("dialog");
  });

  it("offers no + where the route names no class", async () => {
    const { root } = show(async () => answer([], { classes: [] }), { loggedIn: true });
    await settle();
    expect(section(root)).not.toBeNull();
    expect(root.querySelector('[data-testid="expectation-add"]')).toBeNull();
  });

  it("is no section for a statement that is asserted and that no one has judged, and offers no + on one that has some", async () => {
    const { root } = show(async () => answer([], { expectable: false }), { loggedIn: true });
    await settle();
    expect(section(root)).toBeNull();
    const judged = show(async () => answer([expectation("x1")], { expectable: false }), { loggedIn: true });
    await settle();
    expect(rows(judged.root).map((row) => row.dataset.id)).toEqual(["x1"]);
    expect(judged.root.querySelector('[data-testid="expectation-add"]')).toBeNull();
  });

  it("shows what is suggested: the step, each reason with its entity and its ground as chips, and no button logged out", async () => {
    const proposal: Proposal = {
      howExpected: "impossible",
      grounds: [cited("d1", { type: "Death", label: "Hadrian dies" })],
      reasons: [
        {
          entity: { id: "e1", type: "Person", label: "Hadrian I" },
          when: "after",
          ground: "d1",
          certain: true,
          datesCertain: true,
          oneOf: false,
        },
        {
          entity: { id: "e2", type: "Martian", label: "Zarglqwargl" },
          when: "fictional",
          ground: null,
          certain: true,
          datesCertain: true,
          oneOf: false,
        },
      ],
    };
    const { root } = show(async () => answer([], { proposal }));
    await settle();
    const suggested = root.querySelector<HTMLElement>('[data-testid="expectation-proposal"]')!;
    expect(suggested.dataset.how).toBe("impossible");
    expect(suggested.textContent).toContain("Suggested");
    expect(suggested.querySelector('[data-testid="expectation-how"]')?.textContent).toBe("impossible");
    const [after, fictional] = [...suggested.querySelectorAll<HTMLElement>('[data-testid="expectation-reason"]')];
    expect(after!.dataset.when).toBe("after");
    expect(after!.querySelector('a[href="/Person/e1"]')?.textContent).toContain("Hadrian I");
    expect(after!.querySelector('[data-testid="expectation-ground"] a[href="/Death/d1"]')?.textContent).toContain("Hadrian dies");
    expect(after!.textContent).toContain("nothing after");
    expect(after!.textContent).toContain("this is later, by every reading of the dates");
    expect(fictional!.querySelector('a[href="/Martian/e2"]')).not.toBeNull();
    expect(fictional!.textContent).toContain("is of a kind the project marks as fictional");
    expect(fictional!.querySelector('[data-testid="expectation-ground"]')).toBeNull();
    expect(root.querySelector('[data-testid="expectation-take"]')).toBeNull();
    // (and nothing suggested: nothing of it)
    const none = show(async () => answer([], { proposal: null }));
    await settle();
    expect(none.root.querySelector('[data-testid="expectation-proposal"]')).toBeNull();
  });

  it("offers to judge as suggested to someone logged in, where it may be judged", async () => {
    const proposal: Proposal = { howExpected: "possible", grounds: [], reasons: [] };
    const { root } = show(async () => answer([], { proposal }), { loggedIn: true });
    await settle();
    const take = root.querySelector<HTMLButtonElement>('[data-testid="expectation-take"]');
    expect(take?.textContent).toBe("Judge as suggested");
    expect(take?.getAttribute("aria-haspopup")).toBe("dialog");
    const judged = show(async () => answer([expectation("x1")], { proposal, expectable: false }), { loggedIn: true });
    await settle();
    expect(judged.root.querySelector('[data-testid="expectation-proposal"]')).not.toBeNull();
    expect(judged.root.querySelector('[data-testid="expectation-take"]')).toBeNull();
  });

  it("shows a rule's suggestion: the class, its two ends, its ground and what defeats it as chips, and how it failed", async () => {
    const proposal: Proposal = {
      howExpected: "expected",
      grounds: [cited("m1", { label: "Ann in the army" })],
      howDefeated: "exception",
      defeaters: [cited("ill", { type: "Illness", label: "Ann ill" })],
      reasons: [
        {
          entity: { id: "ann", type: "Person", label: "Ann" },
          when: "expects",
          ground: "m1",
          certain: true,
          datesCertain: true,
          oneOf: false,
          factClass: "ExpectedWith",
          other: { id: "army", type: "Group", label: "The army" },
          direction: null,
          undated: false,
        },
        {
          entity: { id: "ann", type: "Person", label: "Ann" },
          when: "defeated_by",
          ground: "ill",
          certain: false,
          datesCertain: false,
          oneOf: false,
          factClass: "ExpectedWith",
          other: null,
          direction: null,
          undated: false,
        },
      ],
    };
    const { root } = show(async () => answer([], { proposal }));
    await settle();
    const suggested = root.querySelector<HTMLElement>('[data-testid="expectation-proposal"]')!;
    expect(suggested.querySelector('[data-testid="expectation-proposal-defeated"]')?.textContent).toBe(
      "It held, and this was the exception",
    );
    const [expects, defeated] = [...suggested.querySelectorAll<HTMLElement>('[data-testid="expectation-reason"]')];
    expect(expects!.dataset.when).toBe("expects");
    expect(expects!.querySelector('a[href="/Person/ann"]')?.textContent).toContain("Ann");
    expect(expects!.querySelector('[data-testid="expectation-reason-class"]')?.textContent).toBe("Expected with");
    expect(expects!.querySelector('a[href="/Group/army"]')?.textContent).toContain("The army");
    expect(expects!.querySelector('[data-testid="expectation-ground"] a[href="/MemberOf/m1"]')?.textContent).toContain(
      "Ann in the army",
    );
    expect(expects!.querySelector('[data-testid="expectation-reason-uncertain"]')).toBeNull();
    expect(defeated!.dataset.when).toBe("defeated_by");
    expect(defeated!.querySelector('[data-testid="expectation-reason-defeated"]')?.textContent).toBe("defeated by");
    expect(defeated!.querySelector('[data-testid="expectation-ground"] a[href="/Illness/ill"]')?.textContent).toContain("Ann ill");
    expect(defeated!.querySelector('[data-testid="expectation-reason-uncertain"]')?.textContent).toBe(
      "uncertain: the dates may not overlap",
    );
  });

  it("says which way authority runs over an order", async () => {
    const proposal: Proposal = {
      howExpected: "likely",
      grounds: [cited("r1", { type: "ReportsTo", label: "The reeve reports to the king" })],
      reasons: [
        {
          entity: { id: "king", type: "Person", label: "The king" },
          when: "authority",
          ground: "r1",
          certain: false,
          datesCertain: false,
          oneOf: false,
          factClass: "HasAuthorityOver",
          other: { id: "reeve", type: "Person", label: "The reeve" },
          direction: "over",
          undated: true,
        },
      ],
    };
    const { root } = show(async () => answer([], { proposal }));
    await settle();
    const [reason] = [...root.querySelectorAll<HTMLElement>('[data-testid="expectation-reason"]')];
    expect(reason!.dataset.direction).toBe("over");
    expect(reason!.querySelector('a[href="/Person/king"]')).not.toBeNull();
    expect(reason!.querySelector('a[href="/Person/reeve"]')).not.toBeNull();
    expect(reason!.textContent).toContain("ordered by someone with authority over the addressee");
    expect(reason!.querySelector('[data-testid="expectation-reason-uncertain"]')?.textContent).toBe(
      "uncertain: the date of this is not known",
    );
    expect(root.querySelector('[data-testid="expectation-proposal-defeated"]')).toBeNull();
  });

  it("is no section where the route has none of the statement", async () => {
    const { root } = show(async () => {
      throw new ApiError(404, "There are no expectations of a MemberOf with id s1");
    });
    await settle();
    expect(section(root)).toBeNull();
    expect(root.textContent).toBe("");
  });
});
