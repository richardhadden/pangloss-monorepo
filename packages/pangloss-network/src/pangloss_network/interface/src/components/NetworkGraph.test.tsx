// @vitest-environment happy-dom
import { render } from "@solidjs/web";
import { createSignal, flush } from "solid-js";
import { afterEach, expect, test, vi } from "vitest";
import type { Drawn } from "../network";
import type { Drawing, Focus, Handlers } from "../sigma";
import { NetworkGraph } from "./NetworkGraph";
import type { Loader } from "./NetworkGraph";

let dispose: (() => void) | undefined;
afterEach(() => {
  dispose?.();
  dispose = undefined;
  document.body.innerHTML = "";
  vi.restoreAllMocks();
});

const tick = () => new Promise((resolve) => setTimeout(resolve, 0));
async function settle() {
  for (let n = 0; n < 4; n++) {
    await tick();
    flush();
  }
}

const graph = (...ids: string[]): Drawn => ({
  ego: ids[0]!,
  nodes: ids.map((id, index) => ({ id, label: id, x: index, y: 0, size: 5, color: "#000", hop: index ? 1 : 0, ego: !index, mark: 0 })),
  edges: [],
});

/** A stand-in for the file that draws: what it was given, and what was asked of the drawing */
function standIn(fail?: "load" | "draw") {
  const drawing = {
    setGraph: vi.fn(),
    select: vi.fn(),
    layout: vi.fn(),
    fit: vi.fn(),
    size: () => ({ nodes: 0, edges: 0 }),
    kill: vi.fn(),
  } satisfies Drawing;
  const given: { container?: HTMLElement; data?: Drawn; handlers?: Handlers } = {};
  const draw = vi.fn((container: HTMLElement, data: Drawn, handlers: Handlers) => {
    if (fail === "draw") throw new Error("no WebGL 2");
    Object.assign(given, { container, data, handlers });
    return drawing;
  });
  const loader: Loader = () => (fail === "load" ? Promise.reject(new Error("no chunk")) : Promise.resolve({ draw }));
  return { drawing, given, draw, loader };
}

function show(
  loader: Loader,
  first: Drawn,
  onSelect: (focus: Focus) => void = () => {},
  onToggle?: (node: string) => void,
) {
  const [data, setData] = createSignal(first);
  const [selected, setSelected] = createSignal<Focus>(null);
  const host = document.createElement("div");
  document.body.append(host);
  dispose = render(
    () => <NetworkGraph data={data()} selected={selected()} onSelect={onSelect} onToggle={onToggle} loader={loader} />,
    host,
  );
  flush();
  const box = () => host.querySelector<HTMLElement>('[data-testid="network-graph"]')!;
  return { host, box, setData, setSelected };
}

test("the graph is drawn in its container once the code has come, with the data and the selection as they are then", async () => {
  const { draw, given, drawing, loader } = standIn();
  const first = graph("ego", "a");
  const shown = show(loader, first);
  expect(shown.box().dataset.state).toBe("loading");
  await settle();
  expect(draw).toHaveBeenCalledTimes(1);
  expect(given.data).toBe(first);
  expect(given.container).toBe(shown.host.querySelector('[data-testid="network-canvas"]'));
  // (what Solid draws is beside the container, never in it: Sigma empties it)
  expect(given.container!.children).toHaveLength(0);
  expect(drawing.select).toHaveBeenCalledWith(null);
  expect(shown.box().dataset.state).toBe("drawn");
  expect(given.handlers!.words.wheel).toContain("Ctrl");
});

test("a graph read again is given to the same drawing, and the selection is lit", async () => {
  const { draw, drawing, loader } = standIn();
  const shown = show(loader, graph("ego", "a"));
  await settle();
  const next = graph("ego", "a", "b");
  shown.setData(next);
  await settle();
  expect(draw).toHaveBeenCalledTimes(1);
  expect(drawing.setGraph).toHaveBeenCalledTimes(1);
  expect(drawing.setGraph).toHaveBeenCalledWith(next);
  shown.setSelected({ node: "a" });
  await settle();
  expect(drawing.select).toHaveBeenLastCalledWith({ node: "a" });
});

test("a click in the graph is told, and the buttons arrange and fit", async () => {
  const { drawing, given, loader } = standIn();
  const onSelect = vi.fn();
  const onToggle = vi.fn();
  const shown = show(loader, graph("ego", "a"), onSelect, onToggle);
  await settle();
  given.handlers!.onSelect({ edge: "e1" });
  expect(onSelect).toHaveBeenCalledWith({ edge: "e1" });
  // (two clicks on a node with a sign)
  given.handlers!.onToggle!("a");
  expect(onToggle).toHaveBeenCalledWith("a");

  const layout = shown.host.querySelector<HTMLButtonElement>('[data-testid="network-layout"]')!;
  expect(layout.getAttribute("aria-pressed")).toBe("false");
  layout.click();
  expect(drawing.layout).toHaveBeenLastCalledWith(true);
  // (the drawing says when the layout runs: the button then stops it)
  given.handlers!.onLayout(true);
  flush();
  expect(layout.getAttribute("aria-pressed")).toBe("true");
  layout.click();
  expect(drawing.layout).toHaveBeenLastCalledWith(false);

  shown.host.querySelector<HTMLButtonElement>('[data-testid="network-fit"]')!.click();
  expect(drawing.fit).toHaveBeenCalledTimes(1);
});

test("leaving kills the drawing, and one whose code comes after is never made", async () => {
  const { drawing, loader } = standIn();
  show(loader, graph("ego"));
  await settle();
  dispose!();
  dispose = undefined;
  expect(drawing.kill).toHaveBeenCalledTimes(1);

  const late = standIn();
  show(late.loader, graph("ego"));
  dispose!();
  dispose = undefined;
  await settle();
  expect(late.draw).not.toHaveBeenCalled();
});

test.each(["load", "draw"] as const)("where it cannot be drawn (%s) it says so and has no buttons", async (fail) => {
  vi.spyOn(console, "error").mockImplementation(() => {});
  const { loader } = standIn(fail);
  const shown = show(loader, graph("ego", "a"));
  await settle();
  expect(shown.box().dataset.state).toBe("failed");
  expect(shown.host.querySelector('[data-testid="network-undrawn"]')!.textContent).toContain("cannot be drawn");
  expect(shown.host.querySelector('[data-testid="network-layout"]')).toBeNull();
  expect(console.error).toHaveBeenCalled();
});
