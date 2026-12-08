// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from "vitest";
import { render } from "@solidjs/web";
import { flush, Loading } from "solid-js";
import type { JSX } from "@solidjs/web";
import { ApiProvider, ComponentsProvider, ModelsProvider, ReferenceChip, SessionProvider } from "@pangloss/interface-core";
import type { ApiClient, ComponentMap, ModelDefinition, ModelDefinitions } from "@pangloss/interface-core";
import type { Cited, Denial, Denials } from "../expectations";
import ImpossibleDenial from "./ImpossibleDenial";

const factoid = { name: "Factoid", kind: "Document", fields: [], incoming: [] } as unknown as ModelDefinition;
const derived = {
  name: "Derived",
  kind: "Document",
  fields: [],
  incoming: [],
  writtenByPeople: false,
} as unknown as ModelDefinition;
const person = { name: "Person", kind: "Entity", fields: [], incoming: [] } as unknown as ModelDefinition;
const negative = {
  name: "NegativeExpectation",
  kind: "Document",
  fields: [],
  incoming: [],
  extras: { expectation: true },
} as unknown as ModelDefinition;
const definitions = {
  models: { Factoid: factoid, Derived: derived, Person: person, NegativeExpectation: negative },
  enums: {},
} as unknown as ModelDefinitions;

const cited = (id: string, type: string, label: string): Cited => ({
  id,
  type,
  label,
  path: [{ kind: "document", type: "Factoid", id: "f1", field: "statements" }],
  state: "there",
  changedSinceCited: false,
});

const suggested: Denial = {
  statement: cited("s1", "Activity", "At the coronation"),
  judged: false,
  expectation: null,
  reasons: [
    {
      entity: { id: "p1", type: "Person", label: "Hadrian I" },
      when: "after",
      ground: "d1",
      certain: true,
      datesCertain: true,
      oneOf: false,
    },
  ],
  grounds: [cited("d1", "Death", "Hadrian dies")],
};

const judged: Denial = {
  statement: cited("s2", "Activity", "On the moon"),
  judged: true,
  expectation: { id: "x1", type: "NegativeExpectation", label: "Could not be on the moon" },
  reasons: [],
  grounds: [],
};

const answer = (denials: Denial[]): Denials => ({
  document: { id: "f1", type: "Factoid", label: "Annals" },
  denials,
  considered: denials.length,
  notConsidered: 0,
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

function show(read: () => Promise<Denials>, options: { loggedIn?: boolean; type?: string } = {}) {
  const get = vi.fn((_path: string) => read());
  const api = { get } as unknown as ApiClient;
  const root = document.createElement("div");
  document.body.append(root);
  roots.push(root);
  const user = options.loggedIn === false ? undefined : { username: "e2e", admin: false };
  const type = options.type ?? "Factoid";
  const model = definitions.models[type]!;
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
          <ImpossibleDenial type={type} id="f1" item={{ id: "f1", type }} model={model} />
        </Loading>
      </Providers>
    ),
    root,
  );
  flush();
  return { root, get };
}

const notice = (root: HTMLElement) => root.querySelector<HTMLElement>('[data-testid="impossible-denials"]');

describe("ImpossibleDenial", () => {
  it("asks nothing for someone logged out, of an entity, an expectation, or what people do not write", async () => {
    for (const options of [{ loggedIn: false }, { type: "Person" }, { type: "NegativeExpectation" }, { type: "Derived" }]) {
      const { root, get } = show(async () => answer([suggested]), options);
      await settle();
      expect(get).not.toHaveBeenCalled();
      expect(root.textContent).toBe("");
    }
  });

  it("shows nothing where nothing is impossible", async () => {
    const { root, get } = show(async () => answer([]));
    await settle();
    expect(get).toHaveBeenCalledWith("/impossible-denials/f1");
    expect(notice(root)).toBeNull();
  });

  it("says which denials are of what could not have happened, with the reason as chips", async () => {
    const { root } = show(async () => answer([suggested, judged]));
    await settle();
    const found = notice(root)!;
    expect(found.querySelector('[data-testid="impossible-denials-heading"]')?.textContent).toBe(
      "This document denies what could not have happened anyway",
    );
    expect(found.querySelector('[data-testid="impossible-denials-ask"]')).toBeNull();
    const [first, second] = [...found.querySelectorAll<HTMLElement>('[data-testid="impossible-denial"]')];
    expect(first.textContent).toContain("Impossible because");
    expect(first.querySelector('[data-testid="impossible-denial-statement"] a[href="/Activity/s1"]')?.textContent).toContain(
      "At the coronation",
    );
    const reason = first.querySelector<HTMLElement>('[data-testid="expectation-reason"]')!;
    expect(reason.dataset.when).toBe("after");
    expect(reason.querySelector('a[href="/Person/p1"]')?.textContent).toContain("Hadrian I");
    expect(reason.querySelector('a[href="/Death/d1"]')?.textContent).toContain("Hadrian dies");
    expect(reason.textContent).toContain("nothing after");
    expect(second.dataset.judged).toBe("true");
    expect(second.querySelector('[data-testid="impossible-denial-judged"]')?.textContent).toContain("judged impossible in");
    expect(second.querySelector('a[href="/NegativeExpectation/x1"]')?.textContent).toContain("Could not be on the moon");
    expect(second.querySelector('[data-testid="expectation-reason"]')).toBeNull();
    expect(second.textContent).not.toContain("Impossible because");
  });
});
