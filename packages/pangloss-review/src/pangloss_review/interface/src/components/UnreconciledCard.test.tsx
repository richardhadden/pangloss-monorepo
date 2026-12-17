// @vitest-environment happy-dom
// An unreconciled mention where it is read (`Unreconciled`'s `view_card`): its two chips, and no way to reconcile it
import { ComponentsProvider, defaultComponents, ModelsProvider } from "@pangloss/interface-core";
import type { ModelDefinition, ModelDefinitions, ViewCardProps } from "@pangloss/interface-core";
import { render } from "@solidjs/web";
import { afterEach, expect, test } from "vitest";
import UnreconciledCard from "./UnreconciledCard";

// (as `UnreconciledEditor.test.tsx`: the export's shape of the two models, with the colour and cards of `Unreconciled`)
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

const DEFINITIONS = {
  models: {
    Person: model("Person", { kind: "Entity", acceptUrlAsId: true }),
    Unreconciled: model("Unreconciled", {
      createDirectly: false,
      globalSearch: false,
      interfaceMeta: {
        colour: "rose",
        listPage: null,
        itemPage: null,
        viewCard: { module: "pangloss_review", name: "UnreconciledCard" },
        editCard: { module: "pangloss_review", name: "UnreconciledEditor" },
      },
    }),
  },
  enums: {},
} as unknown as ModelDefinitions;

const MENTION_ID = "0193b1a0-0000-7000-8000-00000000000a";

let dispose: (() => void) | undefined;
afterEach(() => {
  dispose?.();
  document.body.innerHTML = "";
});

function show(props: ViewCardProps) {
  const container = document.createElement("div");
  document.body.append(container);
  dispose = render(
    () => (
      <ComponentsProvider components={defaultComponents}>
        <ModelsProvider definitions={DEFINITIONS}>
          <UnreconciledCard {...props} />
        </ModelsProvider>
      </ComponentsProvider>
    ),
    container,
  );
  return container;
}

const card = () => document.querySelector<HTMLElement>('[data-testid="unreconciled"]')!;
const chip = () => card().querySelector<HTMLElement>('[data-testid="mention-chip"]')!;
// (the type of each chip, in order: "Unreconciled", then what it would be)
const types = () => [...chip().querySelectorAll<HTMLElement>("[data-type-info]")].map((node) => node.dataset.typeInfo);

test("a mention that is part of what is shown is its chip: Unreconciled, then the type it would be and what the source calls it", () => {
  show({
    type: "Unreconciled",
    id: MENTION_ID,
    label: "Karl",
    context: "embedded",
    item: { type: "Unreconciled", id: MENTION_ID, label: "Karl", unreconciledType: "Person", uris: [] },
  });
  // (found by its id, as any part is: `?show=` and the comments that name it)
  expect(card().dataset.itemId).toBe(MENTION_ID);
  expect(types()).toEqual(["Unreconciled", "Person"]);
  expect(chip().textContent).toBe("UnreconciledPersonKarl");
  // (the first chip in the colour of the model, rose)
  expect(chip().querySelector<HTMLElement>('[data-type-info="Unreconciled"]')!.className).toContain("rose");
  // (it is not reconciled from here: no spanner, no button at all)
  expect(card().querySelector("button")).toBeNull();
  expect(card().querySelector('[data-testid="reconcile-button"]')).toBeNull();
});

test("a bare reference to one has only its own type, and is a link where it is given somewhere to go", () => {
  show({ type: "Unreconciled", id: MENTION_ID, label: "Karl", href: `/Unreconciled/${MENTION_ID}`, context: "reference" });
  expect(card().dataset.itemId).toBe(MENTION_ID);
  expect(types()).toEqual(["Unreconciled", "Unreconciled"]);
  const link = chip().querySelector<HTMLAnchorElement>("a");
  expect(link?.getAttribute("href")).toBe(`/Unreconciled/${MENTION_ID}`);
  expect(link?.textContent).toContain("Karl");
});

test("without an address it is not a link; the id of the item it shows wins over the one it was given", () => {
  show({
    type: "Unreconciled",
    id: "another",
    label: "Anne of Ghent",
    context: "page",
    item: { type: "Unreconciled", id: MENTION_ID, label: "Anne of Ghent", unreconciledType: "Person" },
  });
  expect(card().dataset.itemId).toBe(MENTION_ID);
  expect(chip().querySelector("a")).toBeNull();
  expect(chip().textContent).toContain("Anne of Ghent");
});
