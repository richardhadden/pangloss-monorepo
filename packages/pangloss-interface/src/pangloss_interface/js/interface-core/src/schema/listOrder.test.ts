import { expect, test } from "vitest";
import { defaultOrderOf, LIST_ORDERS, orderAsked, orderOf, orderParam, ordersOffered } from "./listOrder";

test("a list of entities is by the labels unless asked, and of anything else the newest first", () => {
  expect(defaultOrderOf("Entity")).toBe("label");
  expect(defaultOrderOf("Document")).toBe("newest");
  expect(defaultOrderOf(undefined)).toBe("newest");
});

test("the order in the address is one of the orders, or none", () => {
  for (const order of LIST_ORDERS) expect(orderOf(order)).toBe(order);
  expect(orderOf(undefined)).toBe("");
  expect(orderOf("")).toBe("");
  expect(orderOf("alphabetical")).toBe("");
});

test("the orders offered start with the type's own", () => {
  expect(ordersOffered("label")).toEqual(["label", "newest", "recent", "oldest"]);
  expect(ordersOffered("newest")).toEqual(["newest", "label", "recent", "oldest"]);
});

test("the address names an order only when it is not the type's own", () => {
  expect(orderParam("label", "label")).toBeNull();
  expect(orderParam("newest", "label")).toBe("newest");
  expect(orderParam("newest", "newest")).toBeNull();
  expect(orderParam("label", "newest")).toBe("label");
  expect(orderParam("recent", "label")).toBe("recent");
});

test("an order is asked for only while nothing is searched for", () => {
  expect(orderAsked("newest", "", "")).toBe("newest");
  expect(orderAsked("newest", "  ", "")).toBe("newest");
  expect(orderAsked("newest", "ada", "")).toBe("");
  expect(orderAsked("recent", "", '{"where":{}}')).toBe("");
  expect(orderAsked("", "", "")).toBe("");
});
