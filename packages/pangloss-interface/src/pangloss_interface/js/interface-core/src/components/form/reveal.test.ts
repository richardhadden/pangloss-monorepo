// @vitest-environment happy-dom
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { revealAdded, rowAt } from "./reveal";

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

/** A list whose rows the test adds as the form would draw them, before an Add button in the same element */
function list() {
  document.body.innerHTML = `<div id="list"><div><input aria-label="Names 1"></div><button>Add</button></div>`;
  const rows = document.querySelector<HTMLElement>("#list")!;
  const add = rows.querySelector("button")!;
  const flashed: Element[] = [];
  const draw = (n: number) => {
    const row = document.createElement("div");
    row.innerHTML = `<input aria-label="Names ${n}">`;
    // (happy-dom has no animation: the flash is counted)
    (row as unknown as { animate: () => void }).animate = () => flashed.push(row);
    add.before(row);
    return row;
  };
  return { rows, add, draw, flashed };
}

test("two adds before the frame each reveal the row they made, and the cursor goes into the last", () => {
  const { rows, add, draw, flashed } = list();
  add.focus();
  // (each add pins the place it gives its row; the form draws both before the frame)
  revealAdded(rowAt(() => rows, 1));
  revealAdded(rowAt(() => rows, 2));
  const second = draw(2);
  const third = draw(3);
  nextFrame();
  expect(flashed).toEqual([second, third]);
  expect(document.activeElement).toBe(third.querySelector("input"));
});

test("two quick adds, then a box typed in before the frame: each flashes, and the cursor stays where it was put", () => {
  const { rows, add, draw, flashed } = list();
  add.focus();
  revealAdded(rowAt(() => rows, 1));
  revealAdded(rowAt(() => rows, 2));
  const second = draw(2);
  const third = draw(3);
  const typing = second.querySelector("input")!;
  typing.focus();
  nextFrame();
  expect(flashed).toEqual([second, third]);
  expect(document.activeElement).toBe(typing);
});

test("a row is found in a list drawn only after the add (the first row of a list that had none)", () => {
  document.body.innerHTML = `<button>Add</button>`;
  let drawn: HTMLElement | undefined;
  revealAdded(rowAt(() => drawn, 0));
  drawn = document.createElement("div");
  drawn.innerHTML = `<div><input aria-label="Thing 1"></div>`;
  document.body.prepend(drawn);
  nextFrame();
  expect(document.activeElement).toBe(drawn.querySelector("input"));
});

test("an add that does not move the cursor, after one that does, leaves the cursor to the first", () => {
  const { rows, add, draw } = list();
  add.focus();
  revealAdded(rowAt(() => rows, 1));
  revealAdded(rowAt(() => rows, 2), false);
  const second = draw(2);
  draw(3);
  nextFrame();
  expect(document.activeElement).toBe(second.querySelector("input"));
});
