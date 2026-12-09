// @vitest-environment happy-dom
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { revealAdded } from "./reveal";

// (the frame the reveal waits for, run when the test says)
let frames: FrameRequestCallback[] = [];
beforeEach(() => {
  frames = [];
  vi.stubGlobal("requestAnimationFrame", (callback: FrameRequestCallback) => frames.push(callback));
});
afterEach(() => {
  vi.unstubAllGlobals();
  document.body.innerHTML = "";
});
const nextFrame = () => frames.splice(0).forEach((callback) => callback(0));

/** The form as two rows just added by a button (the second the newer), and a box elsewhere */
function form() {
  document.body.innerHTML = `
    <input aria-label="Label">
    <div id="first"><input aria-label="Names 1"></div>
    <div id="second"><input aria-label="Names 2"></div>
    <button>Add</button>`;
  const get = (selector: string) => document.querySelector<HTMLElement>(selector)!;
  return { get, add: get("button"), first: get("#first input"), second: get("#second input"), label: get("[aria-label=Label]") };
}

test("the cursor goes into what was added once it is drawn, when nothing else has been done", () => {
  const { get, add, second } = form();
  add.focus();
  revealAdded(() => get("#second"));
  expect(document.activeElement).toBe(add);
  nextFrame();
  expect(document.activeElement).toBe(second);
});

test("a box typed in before the frame comes keeps the cursor: what is typed does not go into the new item", () => {
  // (two quick adds, then the first box is clicked and typed in before the second add's frame: as the browser
  // tests did, where "Karolus" ended up in the second value and the first was empty)
  const { get, add, first } = form();
  add.focus();
  revealAdded(() => get("#second"));
  first.focus();
  nextFrame();
  expect(document.activeElement).toBe(first);
  // (and a box outside the list, too)
  const { label } = form();
  get("button").focus();
  revealAdded(() => get("#second"));
  label.focus();
  nextFrame();
  expect(document.activeElement).toBe(label);
});

test("a button that takes the focus meanwhile (a menu closing) does not stop the cursor going in", () => {
  const { get, first, second } = form();
  first.focus();
  revealAdded(() => get("#second"));
  get("button").focus();
  nextFrame();
  expect(document.activeElement).toBe(second);
});

test("the box that had the focus when the item was added is not taken for one typed in since", () => {
  const { get, first, second } = form();
  first.focus();
  revealAdded(() => get("#second"));
  nextFrame();
  expect(document.activeElement).toBe(second);
});
