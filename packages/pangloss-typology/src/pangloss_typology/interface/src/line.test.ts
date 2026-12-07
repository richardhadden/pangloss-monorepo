import { expect, test } from "vitest";
import type { TreeNode } from "./api";
import { lineOf } from "./line";

const node = (id: string, ...children: TreeNode[]): TreeNode => ({ id, label: id, children });
const tree = [node("clerk", node("secretary", node("scribe"), node("notary")), node("usher")), node("advisor")];

test("the line of a type is what is above it and everything below it, not itself nor what is beside it", () => {
  expect(lineOf(tree, "secretary").sort()).toEqual(["clerk", "notary", "scribe"]);
  expect(lineOf(tree, "clerk").sort()).toEqual(["notary", "scribe", "secretary", "usher"]);
  expect(lineOf(tree, "scribe").sort()).toEqual(["clerk", "secretary"]);
  expect(lineOf(tree, "advisor")).toEqual([]);
});

test("a type that is not in the tree has no line", () => {
  expect(lineOf(tree, "nobody")).toEqual([]);
});
