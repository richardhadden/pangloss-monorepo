import type { ModelDefinition } from "@pangloss/interface-core";
import { expect, test } from "vitest";
import { SHORT_PAGE, shortPage } from "./collapse";

const model = { name: "AtPage", kind: "ReifiedRelation" } as unknown as ModelDefinition;
const atPage = (page: unknown) => ({ type: "AtPage", page, target: [{ type: "Source", id: "s", label: "ARF" }] });

test("a source cited at a plain page is folded into its chip", () => {
  for (const page of ["12", "fol. 3r", "pp. 101-104", "s.a. 800"]) expect(shortPage(atPage(page), model)).toBe(true);
});

test("a longer place keeps its block, where it can be read", () => {
  expect(shortPage(atPage("fol. 12r, in the margin, in a later hand"), model)).toBe(false);
  expect(shortPage(atPage("x".repeat(SHORT_PAGE + 1)), model)).toBe(false);
  expect(shortPage(atPage("12\n13"), model)).toBe(false);
});

test("an AtPage with no page as text is not folded", () => {
  expect(shortPage(atPage(undefined), model)).toBe(false);
  expect(shortPage(atPage(12), model)).toBe(false);
});
