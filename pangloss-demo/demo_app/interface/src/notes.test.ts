import { expect, test } from "vitest";
import { aboutOf, citedCount, excerptOf, hrefOf, paragraphsOf, TITLE_LENGTH, titleOf } from "./notes";

test("a note's text is in paragraphs at its blank lines", () => {
  expect(paragraphsOf("First.\n\n  Second,\nstill second.\n \n\nThird. ")).toEqual([
    "First.",
    "Second,\nstill second.",
    "Third.",
  ]);
  expect(paragraphsOf(undefined)).toEqual([]);
  expect(paragraphsOf("")).toEqual([]);
});

test("an excerpt is the start of the text, in whole words, with … when there is more", () => {
  expect(excerptOf("A short\nnote.")).toBe("A short note.");
  const long = "word ".repeat(100);
  const excerpt = excerptOf(long, 22);
  expect(excerpt).toBe("word word word word…");
  expect(excerptOf(null)).toBe("");
});

test("what a note is about is its references, labelled by their id when they have no label", () => {
  const note = {
    about: [
      { type: "Person", id: "p1", label: "Charlemagne" },
      { type: "Place", id: "pl1", label: null },
      "not a reference",
    ],
    cites: [{ type: "AtPage" }, { type: "AtPage" }],
  };
  expect(aboutOf(note)).toEqual([
    { type: "Person", id: "p1", label: "Charlemagne" },
    { type: "Place", id: "pl1", label: "pl1" },
  ]);
  expect(aboutOf({})).toEqual([]);
  expect(citedCount(note)).toBe(2);
  expect(citedCount({})).toBe(0);
});

test("an item's page is at its type and id, the id encoded (an entity's id can be a URL)", () => {
  expect(hrefOf({ type: "Source", id: "https://example.org/s/1" })).toBe("/Source/https%3A%2F%2Fexample.org%2Fs%2F1");
});

test("a note is named by its label, or by the start of its text", () => {
  expect(titleOf({ label: "Grimoald's oath", text: "The oath." })).toBe("Grimoald's oath");
  expect(titleOf({ label: null, text: "The oath." })).toBe("The oath.");
  expect(titleOf({ text: "word ".repeat(40) })!.length).toBeLessThanOrEqual(TITLE_LENGTH + 1);
  expect(titleOf({ text: "  " })).toBeUndefined();
});
