// @vitest-environment happy-dom
// The editor of an unreconciled mention (`Unreconciled`'s `edit_card`) in the real form of its document, over the
// document's room, as the application's edit page shows it (`editors.testing.tsx`)
import type { FieldDefinition, ModelDefinition, ModelDefinitions, ModuleManifest } from "@pangloss/interface-core";
import { afterEach, expect, test, vi } from "vitest";
import { showEditorForm } from "../editors.testing";

const base = { description: null, dbField: false, readOnly: false, required: false, nullable: false, validators: [] };
const model = (name: string, extra: Partial<ModelDefinition> = {}) =>
  ({
    name,
    kind: "Document",
    parent: null,
    abstract: false,
    concreteTypes: [name],
    description: null,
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
    ...extra,
  }) as ModelDefinition;

// (a letter names people: found by searching, or written down as the source has them, unreconciled)
const DEFINITIONS = {
  models: {
    Person: model("Person", { kind: "Entity" }),
    Unreconciled: model("Unreconciled", {
      createDirectly: false,
      interfaceMeta: {
        colour: "rose",
        listPage: null,
        itemPage: null,
        viewCard: { module: "pangloss_review", name: "UnreconciledCard" },
        editCard: { module: "pangloss_review", name: "UnreconciledEditor" },
      },
      fields: [
        { ...base, name: "unreconciled_type", key: "unreconciledType", kind: "literal", type: { type: "str" }, required: true },
        { ...base, name: "uris", key: "uris", kind: "list", item: { type: "str" } },
      ] as unknown as FieldDefinition[],
    }),
    Letter: model("Letter", {
      fields: [
        {
          ...base,
          name: "mentions",
          key: "mentions",
          kind: "relation",
          many: true,
          reverseName: "mentioned_in",
          subclasses: [],
          options: [
            { kind: "entity", type: "Person", edgeModel: null },
            { kind: "document", type: "Unreconciled", edgeModel: null, standsInFor: ["Person"] },
          ],
        },
      ] as unknown as FieldDefinition[],
    }),
  },
  enums: {},
} as unknown as ModelDefinitions;

const MODULES: ModuleManifest[] = [
  {
    name: "pangloss_review",
    components: {
      UnreconciledEditor: () => import("./UnreconciledEditor"),
      UnreconciledCard: () => import("./UnreconciledCard"),
    },
  },
];

const LETTER = { id: "l1", type: "Letter", label: "A letter", mentions: [] };

let shown: ReturnType<typeof showEditorForm> | undefined;
afterEach(() => {
  shown?.dispose();
  shown = undefined;
  document.body.innerHTML = "";
  localStorage.clear();
});

const settle = (ms = 60) => new Promise((resolve) => setTimeout(resolve, ms));
const box = () => document.body.querySelector<HTMLInputElement>('[aria-label="What the source calls it"]');
const type = (input: HTMLInputElement, text: string) => {
  input.value = text;
  input.dispatchEvent(new InputEvent("input", { bubbles: true }));
};
const button = (name: string) =>
  [...document.body.querySelectorAll<HTMLButtonElement>("button")].find(
    (b) => b.textContent?.trim() === name || b.getAttribute("aria-label") === name,
  );
/** The mentions in the room's draft, as everyone in it has them */
const drafted = () => (shown!.room.room.snapshot().draft as { mentions: Record<string, unknown>[] }).mentions;

async function addMention() {
  await vi.waitFor(() => expect(button("Add Unreconciled")).toBeTruthy());
  button("Add Unreconciled")!.click();
  await vi.waitFor(() => expect(box()).toBeTruthy());
}

test("what is typed in a new mention stays in its box when the room says it has the mention, and again with what was typed", async () => {
  shown = showEditorForm({ definitions: DEFINITIONS, modules: MODULES, initial: LETTER, version: 1 });
  await addMention();
  const input = box()!;
  // (typed before the room has said it has the new part: its answer comes back while the box holds this)
  type(input, "Anne");
  await settle();
  // (the room has the part, with its id from the start, of the relation's first type, and what was typed)
  await vi.waitFor(() =>
    expect(drafted()).toEqual([expect.objectContaining({ type: "Unreconciled", unreconciledType: "Person", label: "Anne" })]),
  );
  expect(box()).toBe(input);
  expect(input.value).toBe("Anne");
  // (typed on while the room's answers come back: none puts an older text in the box)
  type(input, "Anne of");
  await settle(2);
  type(input, "Anne of Ghent");
  await settle();
  await vi.waitFor(() => expect(drafted()[0]!.label).toBe("Anne of Ghent"));
  expect(box()).toBe(input);
  expect(input.value).toBe("Anne of Ghent");
  // (a new one is written, not reconciled: it has no spanner, and is not a chip)
  expect(document.body.querySelector('[data-testid="reconcile-button"]')).toBeNull();
  expect(document.body.querySelector('[data-testid="mention-chip"]')).toBeNull();
});

test("once saved, the mention is its chip with the spanner, not a box", async () => {
  shown = showEditorForm({ definitions: DEFINITIONS, modules: MODULES, initial: LETTER, version: 1 });
  await addMention();
  type(box()!, "Anne of Ghent");
  await settle();
  await vi.waitFor(() => expect(drafted()[0]?.label).toBe("Anne of Ghent"));
  button("Save")!.click();
  await vi.waitFor(() => expect(shown!.sent).toHaveLength(1));
  expect(shown.sent[0]!.body.mentions).toEqual([
    expect.objectContaining({ type: "Unreconciled", label: "Anne of Ghent", unreconciledType: "Person" }),
  ]);
  // (the room has taken the saved version: the mention is saved, so it is its chip, with what the source calls it)
  await vi.waitFor(() => expect(document.body.querySelector('[data-testid="mention-chip"]')).toBeTruthy());
  const chip = document.body.querySelector<HTMLElement>('[data-testid="mention-chip"]')!;
  expect(chip.textContent).toContain("Anne of Ghent");
  expect(chip.textContent).toContain("Person");
  expect(box()).toBeNull();
  expect(button("Reconcile Anne of Ghent")).toBeTruthy();
  expect(button("Remove Unreconciled")).toBeTruthy();
});
