import { expect, test } from "vitest";
import { nameOf, optionsOf } from "./ListByFilter";

const words = { anyone: "Anyone", people: "People", toolchains: "Toolchains" };

test("a user is named in full, with the username where the two differ", () => {
  expect(nameOf({ username: "ann", fullName: "Ann Author" })).toBe("Ann Author (ann)");
  expect(nameOf({ username: "bob", fullName: null })).toBe("bob");
  expect(nameOf({ username: "cat", fullName: "cat" })).toBe("cat");
});

test("the menu offers anyone, then the people and the toolchains, each by name", () => {
  const users = [
    { username: "zed", fullName: null },
    { username: "extractor", fullName: "The extractor", kind: "toolchain" as const },
    { username: "ann", fullName: "Ann Author" },
  ];
  expect(optionsOf(users, undefined, words)).toEqual([
    { value: "", label: "Anyone" },
    { value: "ann", label: "Ann Author (ann)", group: "People" },
    { value: "zed", label: "zed", group: "People" },
    { value: "extractor", label: "The extractor (extractor)", group: "Toolchains" },
  ]);
});

test("someone the address names whom the directory does not have is offered too", () => {
  expect(optionsOf([], "gone", words)).toEqual([
    { value: "", label: "Anyone" },
    { value: "gone", label: "gone", group: "People" },
  ]);
  expect(optionsOf([{ username: "ann" }], "ann", words)).toHaveLength(2);
});
