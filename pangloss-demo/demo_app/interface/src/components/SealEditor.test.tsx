// @vitest-environment happy-dom
import { createItemFormState, ItemFormProvider, ModelsProvider } from "@pangloss/interface-core";
import type { FieldDefinition, ModelDefinition, ModelDefinitions } from "@pangloss/interface-core";
import { render } from "@solidjs/web";
import { afterEach, expect, test } from "vitest";
import SealEditor from "./SealEditor";

let dispose: (() => void) | undefined;
afterEach(() => {
  dispose?.();
  document.body.innerHTML = "";
});

const field = (key: string, type: object): FieldDefinition =>
  ({
    name: key,
    key,
    description: null,
    dbField: false,
    readOnly: false,
    required: false,
    nullable: true,
    kind: "literal",
    type,
    validators: [],
  }) as FieldDefinition;
const seal = {
  name: "Seal",
  kind: "Embedded",
  abstract: false,
  description: null,
  parent: null,
  concreteTypes: ["Seal"],
  typeParameters: [],
  createWithId: false,
  acceptUrlAsId: false,
  requireLabel: false,
  useInSemanticSpaceLabel: true,
  interfaceMeta: null,
  fields: [field("material", { type: "str" }), field("legend", { type: "str" }), field("intact", { type: "bool" })],
  incoming: [],
} as unknown as ModelDefinition;
const definitions = { models: { Seal: seal }, enums: {} } as unknown as ModelDefinitions;

const settle = () => new Promise((resolve) => setTimeout(resolve));

function show(value: Record<string, unknown>) {
  const path = ["seal"];
  const state = createItemFormState({ type: "Source", seal: value });
  const host = document.createElement("div");
  document.body.append(host);
  dispose = render(
    () => (
      <ModelsProvider definitions={definitions}>
        <ItemFormProvider state={state}>
          <SealEditor
            type="Seal"
            model={seal}
            label="Seal"
            path={path}
            value={(state.get(path) ?? {}) as Record<string, unknown>}
            onChange={(next) => state.set(path, next)}
          />
        </ItemFormProvider>
      </ModelsProvider>
    ),
    host,
  );
  return { host, state };
}

const label = () => document.body.querySelector('[data-testid="seal-label"]')!.textContent;

test("the seal's fields are edited as any are, under the label they make, which follows them", async () => {
  const { host, state } = show({ type: "Seal", material: "wax", legend: "+KAROLUS", intact: true });
  await settle();
  expect(label()).toBe("wax seal, +KAROLUS");
  // (each field has its row, as the form would draw it)
  for (const name of ["material", "legend", "intact"]) expect(host.textContent).toContain(name);
  state.set(["seal", "intact"], false);
  await settle();
  expect(label()).toBe("wax seal, +KAROLUS (broken)");
});

test("a seal with no material yet says when it will have a label", async () => {
  show({ type: "Seal" });
  await settle();
  expect(label()).toBe("(once its material is chosen)");
});
