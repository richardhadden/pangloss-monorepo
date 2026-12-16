// @vitest-environment happy-dom
import { render } from "@solidjs/web";
import { afterEach, expect, test, vi } from "vitest";
import type { ApiClient } from "../../api";
import {
  ApiProvider,
  ClipboardProvider,
  ComponentsProvider,
  ConsoleMountProvider,
  ModelsProvider,
  NavExpandedProvider,
  SessionProvider,
  ToastsProvider,
} from "../../context";
import type { ComponentMap, FieldDefinition, ModelDefinition, ModelDefinitions } from "../../types";
import { Console } from "../Console";
import { ReferenceChip } from "../ReferenceChip";
import { Modal } from "../../primitives";
import { ItemForm } from "./ItemForm";

const literal = (name: string, type: object) =>
  ({ description: null, dbField: false, readOnly: false, required: false, nullable: true, name, key: name, kind: "literal", type, validators: [] }) as FieldDefinition;

const definitions = {
  models: {
    Payment: {
      name: "Payment",
      kind: "Document",
      parent: null,
      abstract: false,
      concreteTypes: ["Payment"],
      description: null,
      typeParameters: [],
      createWithId: false,
      createDirectly: true,
      globalSearch: true,
      acceptUrlAsId: false,
      requireLabel: false,
      useInSemanticSpaceLabel: true,
      interfaceMeta: null,
      fields: [literal("amount", { type: "decimal" }), literal("count", { type: "int" }), literal("note", { type: "str" })],
      incoming: [],
    } as unknown as ModelDefinition,
  },
  enums: {},
} as unknown as ModelDefinitions;

let dispose: (() => void) | undefined;
afterEach(() => {
  dispose?.();
  document.body.innerHTML = "";
  vi.restoreAllMocks();
});

const typing = (data: string) => new InputEvent("beforeinput", { data, cancelable: true, bubbles: true });

test("a decimal's box refuses what is not in a number as it is typed, a text box does not, and neither reads its field's type where its handler is made", async () => {
  const warn = vi.spyOn(console, "warn");
  const client = { baseUrl: "/api", get: async () => ({ results: [], count: 0 }) } as unknown as ApiClient;
  const container = document.createElement("div");
  document.body.append(container);
  dispose = render(
    () => (
      <ComponentsProvider components={{ Console, ReferenceChip, Modal } as unknown as ComponentMap}>
        <SessionProvider user={() => undefined}>
          <ModelsProvider definitions={definitions}>
            <ApiProvider client={client}>
              <NavExpandedProvider>
                <ConsoleMountProvider>
                  <ClipboardProvider>
                    <ToastsProvider>
                      <ItemForm type="Payment" initial={{ type: "Payment" }} onSaved={() => {}} onCancel={() => {}} />
                    </ToastsProvider>
                  </ClipboardProvider>
                </ConsoleMountProvider>
              </NavExpandedProvider>
            </ApiProvider>
          </ModelsProvider>
        </SessionProvider>
      </ComponentsProvider>
    ),
    container,
  );
  await new Promise((resolve) => setTimeout(resolve));
  const box = (label: string) => document.body.querySelector<HTMLInputElement>(`input[aria-label="${label}"]`)!;
  const refused = (label: string, data: string) => {
    const event = typing(data);
    box(label).dispatchEvent(event);
    return event.defaultPrevented;
  };
  expect([refused("amount", "1.5"), refused("amount", "x")]).toEqual([false, true]);
  expect([refused("count", "7"), refused("count", "1.5")]).toEqual([false, true]);
  expect(refused("note", "x")).toBe(false);
  expect(warn.mock.calls.map((call) => String(call[0])).filter((said) => said.includes("STRICT_READ_UNTRACKED"))).toEqual([]);
});
