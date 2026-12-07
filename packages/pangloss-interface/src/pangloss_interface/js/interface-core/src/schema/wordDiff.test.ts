import { expect, test } from "vitest";
import { alike, wordDiff } from "./wordDiff";

test("the words taken out and put in, with what is in both between them", () => {
  expect(wordDiff("Marie held court at Ghent", "Marie held court at Lille")).toEqual([
    { text: "Marie held court at ", kind: "same" },
    { text: "Ghent", kind: "removed" },
    { text: "Lille", kind: "added" },
  ]);
});

test("a text with a word changed, or a clause added, is the same text changed", () => {
  expect(alike("Marie held court at Ghent", "Marie held court at Lille")).toBe(true);
  expect(alike("Court at Ghent", "Court at Lille")).toBe(true);
  expect(alike("Marie held court at Ghent", "Marie held court at Ghent, in the spring of that year")).toBe(false);
  expect(alike("Marie held court at Ghent in the spring", "Marie held court at Ghent in the spring, they say")).toBe(true);
  expect(alike("the same", "the same")).toBe(true);
  expect(alike("", "")).toBe(true);
});

test("two sentences that share a phrase and the small words are two texts", () => {
  const counterfactual =
    "Charlemagne would not have entered St Peter's on Christmas morning, knowing that the church, had he known";
  const fact = "The king came to St Peter's on Christmas morning, knowing that the pope would crown him";
  expect(alike(counterfactual, fact)).toBe(false);
  expect(alike("The mill was granted to the abbey", "A toll is owed on the bridge")).toBe(false);
  expect(alike("something", "")).toBe(false);
  expect(alike("", "something")).toBe(false);
});
