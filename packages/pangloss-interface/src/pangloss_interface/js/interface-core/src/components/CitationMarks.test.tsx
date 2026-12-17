// @vitest-environment happy-dom
import { render } from "@solidjs/web";
import { flush } from "solid-js";
import { expect, test, vi } from "vitest";
import { ComponentsProvider, ModelsProvider, ModulesProvider } from "../context";
import type { ComponentMap, ModelDefinitions, ModuleManifest, PartActionProps } from "../types";
import { CitationChips, CitationMarks } from "./Citation";
import { ReferenceChip } from "./ReferenceChip";

const citation = (extra: Record<string, unknown> = {}) => ({
  type: "PGCitation",
  targetId: "d1",
  targetType: "Description",
  targetLabel: "Maximilian's secretary",
  targetHeadId: "d1",
  targetHeadType: "Description",
  targetHeadLabel: "Maximilian's secretary",
  targetState: "there",
  changedSinceCited: false,
  ...extra,
});

function shown(view: () => unknown) {
  const root = document.createElement("div");
  render(
    () => (
      <ComponentsProvider components={{ ReferenceChip } as ComponentMap}>
        <ModelsProvider definitions={{ models: {} } as unknown as ModelDefinitions}>{view() as never}</ModelsProvider>
      </ComponentsProvider>
    ),
    root,
  );
  flush();
  return root;
}

const button = (root: HTMLElement, name: string) =>
  [...root.querySelectorAll("button")].find((each) => each.textContent?.trim() === name);

test("the marks alone: nothing for a citation of what is there as it was cited", () => {
  expect(shown(() => <CitationMarks value={citation()} onSeen={() => undefined} />).textContent).toBe("");
});

test("the marks alone: changed since cited, and Seen in a form, which takes it off", () => {
  const seen = vi.fn();
  const root = shown(() => <CitationMarks value={citation({ changedSinceCited: true })} onSeen={seen} />);
  expect(root.textContent).toContain("changed since cited");
  button(root, "Seen")!.click();
  expect(seen).toHaveBeenCalled();
  // (on a page that is read, no Seen)
  expect(button(shown(() => <CitationMarks value={citation({ changedSinceCited: true })} />), "Seen")).toBeUndefined();
});

test("the marks alone: removed since cited, and not changed since cited then", () => {
  const root = shown(() => <CitationMarks value={citation({ targetState: "removed", changedSinceCited: true })} />);
  expect(root.textContent).toBe("removed since cited");
});

test("the chips without their marks, for a caller that draws them elsewhere", () => {
  const root = shown(() => <CitationChips value={citation({ changedSinceCited: true })} marks={false} />);
  expect(root.querySelector("a")?.getAttribute("href")).toBe("/Description/d1");
  expect(root.textContent).not.toContain("changed since cited");
  // (and with them, as before)
  expect(shown(() => <CitationChips value={citation({ changedSinceCited: true })} />).textContent).toContain("changed since cited");
  expect(shown(() => <CitationChips value={citation({ targetState: "removed" })} />).textContent).toContain("removed since cited");
});

test("after changed since cited, what the modules add beside a citation as a part (`partActions` at inline), given it", () => {
  const given: PartActionProps[] = [];
  const Beside = (props: PartActionProps) => {
    given.push({ ...props });
    return <a href="/beside">beside</a>;
  };
  const modules = [{ name: "app", partActions: { Beside } } as unknown as ModuleManifest];
  const marked = (value: Record<string, unknown>, onSeen?: () => void) => {
    const root = document.createElement("div");
    render(
      () => (
        <ComponentsProvider components={{ ReferenceChip } as ComponentMap}>
          <ModelsProvider definitions={{ models: {}, enums: {} } as unknown as ModelDefinitions}>
            <ModulesProvider modules={modules}>
              <CitationMarks value={value} onSeen={onSeen} />
            </ModulesProvider>
          </ModelsProvider>
        </ComponentsProvider>
      ),
      root,
    );
    flush();
    return root;
  };
  const root = marked(citation({ changedSinceCited: true, citedVersion: 2 }));
  expect(root.querySelector('a[href="/beside"]')).not.toBeNull();
  expect(given[0]).toMatchObject({ type: "PGCitation", page: "item", place: "inline", item: { citedVersion: 2 } });
  // (in a form, of the form)
  marked(citation({ changedSinceCited: true }), () => undefined);
  expect(given[1]).toMatchObject({ page: "edit", place: "inline" });
  // (nothing beside a citation of what is as it was cited, or removed since)
  expect(marked(citation()).querySelector('a[href="/beside"]')).toBeNull();
  expect(marked(citation({ targetState: "removed", changedSinceCited: true })).querySelector('a[href="/beside"]')).toBeNull();
});
