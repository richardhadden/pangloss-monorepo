import { expect, test } from "vitest";
import { askedFor, askedHowMany, isNamed, MOST_SHOWN, offered } from "./likely";

test("asked for from the third letter, trimmed; nothing for less, or for what is not text", () => {
  expect(askedFor("Jo")).toBeUndefined();
  expect(askedFor("  Jo  ")).toBeUndefined();
  expect(askedFor(" Joh ")).toBe("Joh");
  expect(askedFor(undefined)).toBeUndefined();
  expect(askedFor(3)).toBeUndefined();
});

test("a class has names only where the export says so", () => {
  expect(isNamed({ extras: { named: true } })).toBe(true);
  expect(isNamed({ extras: { compared: true } })).toBe(false);
  expect(isNamed({})).toBe(false);
});

test("listed: only those the field would take, at most five, in the order found", () => {
  const found = ["a", "b", "c", "d", "e", "f", "g"].map((id) => ({ id, type: id === "b" ? "Place" : "Person" }));
  expect(offered(found).map((item) => item.id)).toEqual(["a", "b", "c", "d", "e"]);
  const usable = (item: { id: string; type: string }) => item.type === "Person" && item.id !== "c";
  expect(offered(found, usable).map((item) => item.id)).toEqual(["a", "d", "e", "f", "g"]);
  expect(askedHowMany(false)).toBe(MOST_SHOWN);
  expect(askedHowMany(true)).toBeGreaterThan(MOST_SHOWN);
});
