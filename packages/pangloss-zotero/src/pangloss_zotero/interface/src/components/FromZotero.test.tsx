// @vitest-environment happy-dom
import { ApiProvider, ComponentsProvider, createItemFormState, defaultComponents, ItemFormProvider, ModelsProvider } from "@pangloss/interface-core";
import type { ApiClient, ModelDefinition, ModelDefinitions, NewItemForm } from "@pangloss/interface-core";
import { render } from "@solidjs/web";
import { flush } from "solid-js";
import { afterEach, expect, test } from "vitest";
import FromZotero from "./FromZotero";

const book = { name: "Book", kind: "Entity", fields: [], incoming: [], extras: { zoteroTarget: true } } as unknown as ModelDefinition;
const items = { name: "ZoteroObject", kind: "Entity", fields: [], incoming: [], extras: { zoteroFallback: true } } as unknown as ModelDefinition;
const person = { name: "Person", kind: "Entity", fields: [], incoming: [] } as unknown as ModelDefinition;

let roots: HTMLElement[] = [];
afterEach(() => {
  for (const root of roots) root.remove();
  roots = [];
});

const form = { get: () => undefined, set: () => {}, sendBy: () => {} } as unknown as NewItemForm;

/** The row on the new form of `model`, with an API that records what it is asked */
function show(model: ModelDefinition, models: Record<string, ModelDefinition>) {
  const asked: string[] = [];
  const api = {
    get: (path: string) => {
      asked.push(path);
      return new Promise(() => {});
    },
    post: (path: string) => {
      asked.push(path);
      return new Promise(() => {});
    },
  } as unknown as ApiClient;
  const root = document.createElement("div");
  document.body.append(root);
  roots.push(root);
  render(
    () => (
      <ApiProvider client={api}>
        <ComponentsProvider components={defaultComponents}>
          <ModelsProvider definitions={{ models, enums: {} } as unknown as ModelDefinitions}>
            <ItemFormProvider state={createItemFormState({ type: model.name })}>
              <FromZotero type={model.name} model={model} form={form} />
            </ItemFormProvider>
          </ModelsProvider>
        </ComponentsProvider>
      </ApiProvider>
    ),
    root,
  );
  flush();
  return { root, asked };
}

test("the row is on the form of a class an item can be made into, as the export says, and asks the API nothing", () => {
  const { root, asked } = show(book, { Book: book, ZoteroObject: items, Person: person });
  expect(root.querySelector('[data-testid="zotero-from"]')).not.toBeNull();
  expect(asked).toEqual([]);
});

test("not on the form of any other class, nor where there is no class of the items", () => {
  const other = show(person, { Book: book, ZoteroObject: items, Person: person });
  expect(other.root.querySelector('[data-testid="zotero-from"]')).toBeNull();
  const noItems = show(book, { Book: book, Person: person });
  expect(noItems.root.querySelector('[data-testid="zotero-from"]')).toBeNull();
  expect([...other.asked, ...noItems.asked]).toEqual([]);
});
