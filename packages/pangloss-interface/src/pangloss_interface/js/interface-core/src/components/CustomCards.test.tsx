// @vitest-environment happy-dom
import { render } from "@solidjs/web";
import { createSignal, flush } from "solid-js";
import { expect, test } from "vitest";
import type { ApiClient } from "../api";
import { ApiProvider, ComponentsProvider, ModelsProvider, ModulesProvider } from "../context";
import { defineModule } from "../schema";
import type { ComponentMap, ModelDefinitions } from "../types";
import { ReferenceChip } from "./ReferenceChip";
import { ResultButton } from "./ResultButton";

const model = (name: string, viewCard: { module: string; name: string } | null) =>
  ({
    name,
    kind: "Entity",
    interfaceMeta: { colour: null, listPage: null, itemPage: null, viewCard, editCard: null },
  }) as never;

const definitions: ModelDefinitions = {
  models: {
    Manuscript: model("Manuscript", { module: "ms", name: "Card" }),
    Letter: model("Letter", null),
    Broken: model("Broken", { module: "ms", name: "Missing" }),
  },
  enums: {},
};

const ms = defineModule({
  name: "ms",
  components: {
    Card: () =>
      Promise.resolve({
        default: (props: {
          label: string;
          context: string;
          type: string;
          selected?: boolean;
          foundBy?: readonly string[] | null;
        }) => (
          <p
            data-card={props.context}
            data-selected={props.selected ? "" : undefined}
            data-found-by={props.foundBy ? props.foundBy.join(" ") : undefined}
          >
            card of {props.type}: {props.label}
          </p>
        ),
      }),
  },
});

async function show(body: () => any, modules = [ms]) {
  const host = document.createElement("div");
  render(
    () => (
      <ModelsProvider definitions={definitions}>
        <ModulesProvider modules={modules}>{body()}</ModulesProvider>
      </ModelsProvider>
    ),
    host,
  );
  await new Promise((resolve) => setTimeout(resolve, 20)); // (the card is lazy)
  return host;
}

test("a model's own card is used for it in a list", async () => {
  const host = await show(() => <ResultButton href="/Manuscript/1" type="Manuscript" label="Codex A" />);
  expect(host.querySelector("[data-card=result]")?.textContent).toBe("card of Manuscript: Codex A");
  expect(host.querySelector("a")).toBeNull();
});

test("a card in a list is told whether the keyboard has it selected, as that changes", async () => {
  const [selected, setSelected] = createSignal(false);
  const host = await show(() => (
    <ResultButton href="/Manuscript/1" type="Manuscript" label="Codex A" selected={selected()} />
  ));
  expect(host.querySelector("[data-card=result]")?.hasAttribute("data-selected")).toBe(false);
  setSelected(true);
  flush();
  expect(host.querySelector("[data-card=result]")?.hasAttribute("data-selected")).toBe(true);
});

test("and in a reference", async () => {
  const host = await show(() => <ReferenceChip type="Manuscript" label="Codex A" href="/Manuscript/1" />);
  expect(host.querySelector("[data-card=reference]")).not.toBeNull();
});

test("a reference to an entity merged into another says so beside a model's own card, which is not told of it", async () => {
  const client = {
    baseUrl: "/api",
    post: async () => ({ found: [{ type: "Manuscript", id: "m2", label: "Codex B" }] }),
  } as unknown as ApiClient;
  const host = await show(() => (
    <ComponentsProvider components={{ ReferenceChip } as unknown as ComponentMap}>
      <ApiProvider client={client}>
        <ReferenceChip type="Manuscript" label="Codex A" href="/Manuscript/1" mergedInto="m2" />
      </ApiProvider>
    </ComponentsProvider>
  ));
  await new Promise((resolve) => setTimeout(resolve, 20));
  const marks = host.querySelectorAll("[data-testid='merged-into']");
  expect(marks).toHaveLength(1);
  // (the card itself, then the words and the survivor's chip, which is a card too, after it)
  const card = host.querySelector("[data-card=reference]")!;
  expect(card.textContent).toBe("card of Manuscript: Codex A");
  expect(card.contains(marks[0]!)).toBe(false);
  expect(marks[0]!.textContent).toContain("merged into");
  expect(marks[0]!.textContent).toContain("card of Manuscript: Codex B");
  // (one not merged has the card alone)
  const plain = await show(() => <ReferenceChip type="Manuscript" label="Codex C" href="/Manuscript/3" />);
  expect(plain.querySelector("[data-testid='merged-into']")).toBeNull();
});

test("a model with no card, or one that does not exist, is shown as ever", async () => {
  const letter = await show(() => <ResultButton href="/Letter/1" type="Letter" label="Dear X" />);
  expect(letter.querySelector("a")?.textContent).toContain("Dear X");
  const broken = await show(() => <ResultButton href="/Broken/1" type="Broken" label="Oops" />);
  expect(broken.querySelector("a")?.textContent).toContain("Oops");
});

test("with no modules at all nothing changes", async () => {
  const host = document.createElement("div");
  render(
    () => (
      <ModelsProvider definitions={definitions}>
        <ResultButton href="/Manuscript/1" type="Manuscript" label="Codex A" />
      </ModelsProvider>
    ),
    host,
  );
  expect(host.querySelector("a")?.textContent).toContain("Codex A");
});


test("a model's own card in a list is given the words the item was found by, and the list draws none for it", async () => {
  const host = await show(() => (
    <ResultButton href="/Manuscript/1" type="Manuscript" label="Codex A" foundBy={["karolus", "karl"]} />
  ));
  expect(host.querySelector("[data-card=result]")?.getAttribute("data-found-by")).toBe("karolus karl");
  expect(host.querySelector("[data-testid=found-by]")).toBeNull();
});
