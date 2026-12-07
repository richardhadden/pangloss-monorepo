// @vitest-environment happy-dom
import { ModelsProvider } from "@pangloss/interface-core";
import type { ModelDefinition } from "@pangloss/interface-core";
import { render } from "@solidjs/web";
import { createSignal, flush } from "solid-js";
import { afterEach, expect, test } from "vitest";
import ListStatusFilter, { nextStatus, statusAsked } from "./ListStatusFilter";

let dispose: (() => void) | undefined;
afterEach(() => dispose?.());

const model = (kind: string) => ({ name: "Letter", kind }) as unknown as ModelDefinition;

test("the statuses go round: any, errors found, published, any", () => {
  expect(nextStatus(undefined)).toBe("errors_found");
  expect(nextStatus("errors_found")).toBe("published");
  expect(nextStatus("published")).toBeUndefined();
  // (a status in the address that the button does not go round is none to it: the next is the first)
  expect(statusAsked("unchecked")).toBeUndefined();
  expect(statusAsked("published")).toBe("published");
  expect(statusAsked(undefined)).toBeUndefined();
});

test("the button says the status that is on, is pressed while one is, and asks for the next", () => {
  const [value, setValue] = createSignal<string | undefined>(undefined);
  const asked: Record<string, string | null>[] = [];
  const host = document.createElement("div");
  document.body.append(host);
  dispose = render(
    () => (
      <ModelsProvider definitions={{ models: {}, enums: {} }}>
        <ListStatusFilter
          type="Letter"
          model={model("Document")}
          values={{ review_status: value() }}
          set={(changes) => asked.push(changes)}
        />
      </ModelsProvider>
    ),
    host,
  );
  const button = () => host.querySelector("button")!;
  expect(button().getAttribute("aria-label")).toBe("Review status: any");
  expect(button().getAttribute("aria-pressed")).toBe("false");
  expect(button().querySelector("svg")!.dataset.status).toBe("any");
  button().click();
  expect(asked.at(-1)).toEqual({ review_status: "errors_found" });
  setValue("errors_found");
  flush();
  expect(button().getAttribute("aria-label")).toBe("Review status: Errors found");
  expect(button().getAttribute("aria-pressed")).toBe("true");
  expect(button().querySelector("svg")!.dataset.status).toBe("errors_found");
  button().click();
  expect(asked.at(-1)).toEqual({ review_status: "published" });
  setValue("published");
  flush();
  expect(button().getAttribute("aria-label")).toBe("Review status: Published");
  button().click();
  expect(asked.at(-1)).toEqual({ review_status: null });
});

test("a list of entities has no such button", () => {
  const host = document.createElement("div");
  dispose = render(
    () => (
      <ModelsProvider definitions={{ models: {}, enums: {} }}>
        <ListStatusFilter type="Person" model={model("Entity")} values={{}} set={() => {}} />
      </ModelsProvider>
    ),
    host,
  );
  expect(host.querySelector("button")).toBeNull();
});
