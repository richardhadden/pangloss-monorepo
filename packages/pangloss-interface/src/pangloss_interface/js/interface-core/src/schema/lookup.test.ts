import { expect, test } from "vitest";
import type { ModelDefinitions } from "../types";
import { firstParam, itemHref, itemName, itemTitle, readableTime } from "./lookup";

test("an item's page encodes both its type and its id", () => {
  expect(itemHref({ type: "Person", id: "abc" })).toBe("/Person/abc");
  expect(itemHref({ type: "Person", id: "a b/c?d#e" })).toBe("/Person/a%20b%2Fc%3Fd%23e");
  expect(itemHref({ type: "A/B C", id: "x" })).toBe("/A%2FB%20C/x");
});

test("a parameter given more than once is the first", () => {
  expect(firstParam("a")).toBe("a");
  expect(firstParam(["a", "b"])).toBe("a");
  expect(firstParam([])).toBeUndefined();
  expect(firstParam(undefined)).toBeUndefined();
});

test("a time is said in the language asked for", () => {
  const value = "2026-11-05T14:30:00Z";
  const date = new Date(value);
  expect(readableTime(value, "en-GB")).toBe(date.toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" }));
  expect(readableTime(value, "de")).toBe(date.toLocaleString("de", { dateStyle: "medium", timeStyle: "short" }));
  expect(readableTime(value, "en-GB", "long")).toBe(date.toLocaleString("en-GB", { dateStyle: "long", timeStyle: "short" }));
  expect(readableTime(value, "en-GB")).toContain("2026");
});

test("what cannot be read is left as it came, and nothing is the empty text", () => {
  expect(readableTime("last Tuesday", "en")).toBe("last Tuesday");
  expect(readableTime("", "en")).toBe("");
  expect(readableTime(null, "en")).toBe("");
  expect(readableTime(undefined, "en")).toBe("");
});

test("an item is called by its label; one with none by the start of its first text that has something in it; else nothing", () => {
  const literal = (key: string, type: Record<string, unknown>) => ({
    kind: "literal",
    name: key,
    key,
    type,
    description: null,
    dbField: false,
    readOnly: false,
    required: false,
    nullable: true,
    validators: [],
  });
  const definitions = {
    models: {
      Note: {
        name: "Note",
        kind: "Document",
        requireLabel: false,
        fields: [literal("count", { type: "int" }), literal("source", { type: "str", format: "url" }), literal("heading", { type: "str" }), literal("text", { type: "str" })],
      },
    },
  } as unknown as ModelDefinitions;
  expect(itemTitle(definitions, { type: "Note", label: "Kept", text: "The text" })).toBe("Kept");
  // (a URL is no name; an empty text is passed over)
  expect(itemTitle(definitions, { type: "Note", label: null, source: "https://example.org", heading: " ", text: "The text" })).toBe("The text");
  expect(itemTitle(definitions, { type: "Note", label: "", text: `${"word ".repeat(30)}end` })).toBe(`${"word ".repeat(12).trim()}…`);
  expect(itemTitle(definitions, { type: "Note", count: 3 })).toBeUndefined();
  expect(itemTitle(definitions, { type: "Unknown", text: "x" })).toBeUndefined();
});

test("what an item is called where it is shown is its title, or else its class's name in the reader's words, never its id", () => {
  const definitions = {
    models: {
      Note: {
        name: "Note",
        kind: "Document",
        requireLabel: false,
        fields: [{ name: "text", key: "text", kind: "literal", type: { type: "str" }, validators: [] }],
      },
    },
  } as unknown as ModelDefinitions;
  const modelName = (model: string) => ({ Note: "Notiz", Person: "Person" })[model] ?? model;
  expect(itemName(definitions, modelName, { type: "Note", label: "Kept", text: "The text" })).toBe("Kept");
  expect(itemName(definitions, modelName, { type: "Note", label: null, text: "The text" })).toBe("The text");
  // (an item with neither, and a reference, which has only a type, an id and a label that may be missing)
  expect(itemName(definitions, modelName, { type: "Note", id: "4a1c", label: null })).toBe("Notiz");
  expect(itemName(definitions, modelName, { type: "Person", id: "4a1c" })).toBe("Person");
  expect(itemName(definitions, modelName, { type: "Person", id: "4a1c", label: "" })).toBe("Person");
});
