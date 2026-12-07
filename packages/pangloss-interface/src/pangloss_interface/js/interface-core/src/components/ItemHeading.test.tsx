// @vitest-environment happy-dom
import { createSignal, flush } from "solid-js";
import { render } from "@solidjs/web";
import { afterEach, expect, test } from "vitest";
import { headingSize, ItemHeading } from "./ItemHeading";

let dispose: (() => void) | undefined;
afterEach(() => {
  dispose?.();
  document.body.innerHTML = "";
});

function show(text: () => string) {
  const root = document.createElement("div");
  document.body.append(root);
  dispose = render(() => <ItemHeading text={text()} />, root);
  flush();
  const heading = () => root.querySelector("h1")!;
  const toggle = () => root.querySelector<HTMLButtonElement>("[data-testid=label-toggle]");
  return { heading, toggle };
}

test("the longer the label, the smaller its type", () => {
  expect(["a".repeat(200), "a".repeat(201), "a".repeat(500), "a".repeat(501)].map(headingSize)).toEqual([
    "text-2xl",
    "text-xl",
    "text-xl",
    "text-base",
  ]);
});

test("a short label is all there, with no button", () => {
  const { heading, toggle } = show(() => "Charlemagne");
  expect(heading().textContent).toBe("Charlemagne");
  expect(toggle()).toBeNull();
});

test("a very long label is cut to five lines, opened and folded by its button; another label starts folded", () => {
  const [text, setText] = createSignal("long ".repeat(1000));
  const { heading, toggle } = show(text);
  expect(heading().classList.contains("line-clamp-5")).toBe(true);
  expect(toggle()!.getAttribute("aria-expanded")).toBe("false");
  expect(toggle()!.getAttribute("aria-controls")).toBe(heading().id);
  toggle()!.click();
  flush();
  expect(heading().classList.contains("line-clamp-5")).toBe(false);
  expect(toggle()!.getAttribute("aria-expanded")).toBe("true");
  toggle()!.click();
  flush();
  expect(heading().classList.contains("line-clamp-5")).toBe(true);
  toggle()!.click();
  flush();
  setText("other ".repeat(1000));
  flush();
  expect(heading().classList.contains("line-clamp-5")).toBe(true);
});
