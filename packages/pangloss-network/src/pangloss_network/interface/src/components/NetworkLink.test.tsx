// @vitest-environment happy-dom
import { render } from "@solidjs/web";
import { flush } from "solid-js";
import { afterEach, expect, test } from "vitest";
import type { ConsoleActionProps } from "@pangloss/interface-core";
import NetworkLink from "./NetworkLink";

let dispose: (() => void) | undefined;
afterEach(() => {
  dispose?.();
  document.body.innerHTML = "";
});

const VIEWS = [{ name: "relations", kind: "ego", hops: 2, default: true }];

function show(page: string, extras: object | undefined, id = "p1") {
  const host = document.createElement("div");
  document.body.append(host);
  const props = { type: "Person", id, page, model: { name: "Person", extras } } as unknown as ConsoleActionProps;
  dispose = render(() => <NetworkLink {...props} />, host);
  flush();
  return host;
}

test("an item whose class has a view has a link to its network", () => {
  const link = show("item", { network: VIEWS }).querySelector("a")!;
  expect(link.getAttribute("href")).toBe("/network/Person/p1");
  // (an icon alone, named for a screen reader and in its tooltip)
  expect(link.getAttribute("aria-label")).toBe("Network");
  expect(link.textContent).toBe("");
});

test("an id that is an address is escaped in the link", () => {
  const link = show("item", { network: VIEWS }, "http://example.org/a b").querySelector("a")!;
  expect(link.getAttribute("href")).toBe("/network/Person/http%3A%2F%2Fexample.org%2Fa%20b");
});

test("a class with no view has none, and nor has a form", () => {
  expect(show("item", undefined).querySelector("a")).toBeNull();
  expect(show("item", { network: [] }).querySelector("a")).toBeNull();
  expect(show("edit", { network: VIEWS }).querySelector("a")).toBeNull();
});
