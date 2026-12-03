// @vitest-environment happy-dom
import { ComponentsProvider, ModelsProvider, ModulesProvider } from "@pangloss/interface-core";
import type { ComponentMap, ItemPageProps, ModelDefinition, ModelDefinitions } from "@pangloss/interface-core";
import { render } from "@solidjs/web";
import { afterEach, expect, test } from "vitest";
import NotePage from "./NotePage";

const settle = async () => {
  for (let i = 0; i < 5; i++) await new Promise((resolve) => setTimeout(resolve));
};

let dispose: (() => void) | undefined;
afterEach(() => {
  dispose?.();
  document.body.innerHTML = "";
});

const model = { name: "ResearchNote", kind: "Document", interfaceMeta: null, fields: [] } as unknown as ModelDefinition;
const definitions = { models: { ResearchNote: model }, enums: {} } as unknown as ModelDefinitions;

// (what the page gives the generic contents is what is tested: the keys it leaves out)
const components = {
  ReferenceChip: (props: { type: string; label: string; href?: string }) => (
    <a data-chip={props.type} href={props.href}>
      {props.label}
    </a>
  ),
  ItemContents: (props: { item: Record<string, unknown>; exclude?: readonly string[] }) => (
    <div data-testid="contents">{(props.exclude ?? []).join(",")}</div>
  ),
} as unknown as ComponentMap;

async function show(item: Record<string, unknown>) {
  const host = document.createElement("div");
  document.body.append(host);
  const props: ItemPageProps = { type: "ResearchNote", id: String(item.id), item, model };
  dispose = render(
    () => (
      <ModelsProvider definitions={definitions}>
        <ModulesProvider modules={[]}>
          <ComponentsProvider components={components}>
            <NotePage {...props} />
          </ComponentsProvider>
        </ModulesProvider>
      </ModelsProvider>
    ),
    host,
  );
  await settle();
  return host;
}

test("a note is its title, what it is about as chips, its text as paragraphs, then the rest of its fields", async () => {
  const host = await show({
    type: "ResearchNote",
    id: "n1",
    label: "Grimoald's oath",
    text: "Told only by the Lorsch annals.\n\nThe Royal Frankish Annals are silent.",
    about: [
      { type: "Person", id: "p1", label: "Grimoald" },
      { type: "Place", id: "pl1", label: "Benevento" },
    ],
    cites: [],
  });
  expect(host.querySelector("h1")!.textContent).toBe("Grimoald's oath");
  const chips = [...host.querySelectorAll('[data-testid="note-about"] [data-chip]')].map((chip) => chip.textContent);
  expect(chips).toEqual(["Grimoald", "Benevento"]);
  const paragraphs = [...host.querySelectorAll('[data-testid="note-text"] p')].map((p) => p.textContent);
  expect(paragraphs).toEqual(["Told only by the Lorsch annals.", "The Royal Frankish Annals are silent."]);
  // (the text and what it is about are shown above: the generic contents leave them out)
  expect(host.querySelector('[data-testid="contents"]')!.textContent).toBe("text,about");
});

test("a note with no label is titled by its type, and one about nothing has no row of chips", async () => {
  const host = await show({ type: "ResearchNote", id: "n2", label: null, text: "To check.", about: [], cites: [] });
  expect(host.querySelector("h1")!.textContent).toBe("ResearchNote");
  expect(host.querySelector('[data-testid="note-about"]')).toBeNull();
});
