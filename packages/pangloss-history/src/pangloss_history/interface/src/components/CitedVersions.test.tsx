// @vitest-environment happy-dom
import {
  ApiProvider,
  CitationChips,
  CitedByNotice,
  ComponentsProvider,
  defaultComponents,
  ModelsProvider,
  ModulesProvider,
  SessionProvider,
} from "@pangloss/interface-core";
import type { ApiClient, CitedBy, PartActionProps } from "@pangloss/interface-core";
import { render } from "@solidjs/web";
import { flush } from "solid-js";
import { afterEach, expect, test, vi } from "vitest";
import { DEFINITIONS } from "../fixtures";
import history from "../index";
import CitedVersions from "./CitedVersions";

// Beside a citation marked "changed since cited": the versions of what it cites, from the one it cited

let dispose: (() => void) | undefined;
afterEach(() => {
  dispose?.();
  document.body.innerHTML = "";
});

const citation = (extra: Record<string, unknown> = {}) => ({
  type: "PGCitation",
  id: "c1",
  targetId: "s1",
  targetType: "Statement",
  targetHeadId: "f1",
  targetHeadType: "Factoid",
  targetState: "there",
  changedSinceCited: true,
  citedVersion: 4,
  ...extra,
});

function shown(props: Partial<PartActionProps>) {
  const container = document.createElement("div");
  document.body.append(container);
  dispose?.();
  dispose = render(
    () => (
      <ComponentsProvider components={defaultComponents}>
        <ModelsProvider definitions={DEFINITIONS}>
          <ModulesProvider modules={[]}>
            <CitedVersions type="PGCitation" item={citation()} page="item" place="inline" {...props} />
          </ModulesProvider>
        </ModelsProvider>
      </ComponentsProvider>
    ),
    container,
  );
  flush();
  return container.querySelector<HTMLAnchorElement>('[data-testid="citation-changes"]');
}

test("a link to the history of the document cited, from the version it cited", () => {
  const link = shown({})!;
  expect(link.getAttribute("href")).toBe("/Factoid/f1/history?from=4");
  expect(link.textContent).toBe("What changed");
  // (in a form too)
  expect(shown({ page: "edit" })!.getAttribute("href")).toBe("/Factoid/f1/history?from=4");
});

test("nothing for another part, another place, a citation not changed, of what is gone, or with no version recorded", () => {
  expect(shown({ type: "Statement" })).toBeNull();
  expect(shown({ place: "bar" })).toBeNull();
  expect(shown({ item: citation({ changedSinceCited: false }) })).toBeNull();
  expect(shown({ item: citation({ targetState: "removed" }) })).toBeNull();
  expect(shown({ item: citation({ citedVersion: null }) })).toBeNull();
});

test("core's citation, with this module installed, has the link after its mark; without it, none", () => {
  const drawn = (modules: typeof history[]) => {
    const container = document.createElement("div");
    document.body.append(container);
    dispose?.();
    dispose = render(
      () => (
        <ComponentsProvider components={defaultComponents}>
          <ModelsProvider definitions={DEFINITIONS}>
            <ModulesProvider modules={modules}>
              <CitationChips value={{ ...citation(), targetLabel: "The coronation", targetHeadLabel: "Crowned" }} />
            </ModulesProvider>
          </ModelsProvider>
        </ComponentsProvider>
      ),
      container,
    );
    flush();
    return container;
  };
  const with_ = drawn([history]);
  expect(with_.textContent).toContain("changed since cited");
  expect(with_.querySelector('[data-testid="citation-changes"]')!.getAttribute("href")).toBe("/Factoid/f1/history?from=4");
  const without = drawn([]);
  expect(without.textContent).toContain("changed since cited");
  expect(without.querySelector('[data-testid="citation-changes"]')).toBeNull();
});

test("on the page of what is cited, the notice links a citer marked changed to the versions since the one it cited", async () => {
  const rows: CitedBy[] = [
    { citation: "c1", target: "s1", targetLabel: "The coronation", changed: true, id: "g1", type: "Gloss", label: "A gloss", published: true, hidden: false, citedVersion: 2 },
    // (no version given by the API: no link)
    { citation: "c2", target: "s1", targetLabel: "The coronation", changed: true, id: "g2", type: "Gloss", label: "Another", published: true, hidden: false },
  ];
  const drawn = (modules: typeof history[]) => {
    const container = document.createElement("div");
    document.body.append(container);
    dispose?.();
    dispose = render(
      () => (
        <ComponentsProvider components={defaultComponents}>
          <SessionProvider user={() => undefined}>
            <ApiProvider client={{ baseUrl: "/api" } as unknown as ApiClient}>
              <ModelsProvider definitions={DEFINITIONS}>
                <ModulesProvider modules={modules}>
                  <CitedByNotice type="Factoid" id="f1" rows={() => rows} />
                </ModulesProvider>
              </ModelsProvider>
            </ApiProvider>
          </SessionProvider>
        </ComponentsProvider>
      ),
      container,
    );
    flush();
    return container;
  };
  const with_ = drawn([history]);
  await vi.waitFor(() => expect(with_.querySelector("[data-cited-by]")).not.toBeNull());
  expect([...with_.querySelectorAll('[data-testid="citation-changes"]')].map((link) => link.getAttribute("href"))).toEqual([
    "/Factoid/f1/history?from=2",
  ]);
  const without = drawn([]);
  await vi.waitFor(() => expect(without.querySelector("[data-cited-by]")).not.toBeNull());
  expect(without.querySelector('[data-testid="citation-changes"]')).toBeNull();
});
