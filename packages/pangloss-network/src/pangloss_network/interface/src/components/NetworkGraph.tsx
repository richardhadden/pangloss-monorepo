import { barIconButtonClass, Spinner, useTranslations } from "@pangloss/interface-core";
import { createEffect, createSignal, onSettled, Show, untrack } from "solid-js";
import type { Drawn } from "../network";
import { MINUS, NO_MARK } from "../network";
import type { Drawing, Focus, Place } from "../sigma";

/** What the graph asks of the file that draws it: the one that imports Sigma, or a test's stand-in */
export type Loader = () => Promise<Pick<typeof import("../sigma"), "draw">>;

const drawer: Loader = () => import("../sigma");

/**
 * A graph drawn with Sigma.js: nodes and edges as they are given (`network.ts`: `drawn`), a click told to
 * `onSelect`, the selection lit. A selected node with a sign in it (a plus or a minus) has a button beside it, of
 * the same sign, which tells `onToggle`: an ordinary button over the canvas, moved with the node. It knows nothing
 * of what the graph is of.
 *
 * Only for the browser: draw it inside `<Show when={inBrowser()}>`. Sigma's code is fetched when the graph is first
 * shown, by a plain `import()` (not `lazy`: the server never draws it). Sigma empties its container when it is
 * killed, so what Solid draws (the buttons, the notice) is beside the container, never in it. How to zoom is said
 * in a line under the graph (Sigma's own notice over the graph is turned off). Where the graph
 * cannot be drawn (no WebGL 2), it says so and the page's list stands in for it.
 */
export function NetworkGraph(props: {
  data: Drawn;
  selected: Focus;
  onSelect: (focus: Focus) => void;
  /** The button beside a selected node with a plus or a minus in it was clicked */
  onToggle?: (node: string) => void;
  /** (for tests) */
  loader?: Loader;
}) {
  const { t } = useTranslations();
  let container!: HTMLDivElement;
  let drawing: Drawing | undefined;
  const [state, setState] = createSignal<"loading" | "drawn" | "failed">("loading");
  const [running, setRunning] = createSignal(false);
  // (the selected node, where it has a sign: what the button beside it opens or closes)
  const signed = () => {
    const selected = props.selected;
    if (!props.onToggle || !selected || !("node" in selected)) return undefined;
    const node = props.data.nodes.find((one) => one.id === selected.node);
    return node && node.mark !== NO_MARK ? node : undefined;
  };
  // (the button follows its node as the graph is drawn, many times a second: moved by hand, not by a signal)
  let beside: HTMLButtonElement | undefined;
  let place: Place | null = null;
  const put = () => {
    if (!beside) return;
    beside.style.visibility = place ? "visible" : "hidden";
    if (place) beside.style.transform = `translate(${Math.round(place.x + place.size + 2)}px, ${Math.round(place.y - place.size - 18)}px)`;
  };

  onSettled(() => {
    let gone = false;
    const load = untrack(() => props.loader) ?? drawer;
    void load().then(
      (module) => {
        if (gone) return;
        try {
          drawing = module.draw(container, untrack(() => props.data), {
            onSelect: (focus) => props.onSelect(focus),
            onPlace: (now) => {
              place = now;
              put();
            },
            onLayout: setRunning,
          });
          drawing.select(untrack(() => props.selected));
          setState("drawn");
        } catch (error) {
          // (so that its reason can be found: the page says only that it cannot be drawn)
          console.error("The network graph could not be drawn:", error);
          setState("failed");
        }
      },
      (error: unknown) => {
        if (gone) return;
        console.error("The code that draws the network graph could not be loaded:", error);
        setState("failed");
      },
    );
    return () => {
      gone = true;
      drawing?.kill();
      drawing = undefined;
    };
  });

  // (a graph read again, with other kinds or hops: the same drawing, given the new one)
  let given = untrack(() => props.data);
  createEffect(
    () => props.data,
    (data) => {
      if (data === given) return;
      given = data;
      drawing?.setGraph(data);
    },
  );
  createEffect(
    () => props.selected,
    (selected) => {
      drawing?.select(selected);
    },
  );

  return (
    <div class="flex min-w-0 flex-col gap-1.5">
      <div
        class="relative h-[70vh] min-h-96 overflow-hidden rounded-xs border-[0.5px] border-slate-400/70 bg-white"
        data-testid="network-graph"
        data-state={state()}
      >
        <div ref={container} class="absolute inset-0" data-testid="network-canvas" />
        <Show when={state() === "loading"}>
          <p class="absolute inset-0 flex items-center justify-center text-slate-500">
            <Spinner class="size-5" />
          </p>
        </Show>
        <Show when={state() === "failed"}>
          <p
            class="absolute inset-0 flex items-center justify-center bg-slate-50 px-6 text-center text-sm text-slate-600"
            data-testid="network-undrawn"
          >
            {t("network_undrawn", "The graph cannot be drawn in this browser. It is listed below.")}
          </p>
        </Show>
        <Show when={state() === "drawn" ? signed() : undefined}>
          {(node) => (
            <button
              ref={(element) => {
                beside = element;
                put();
              }}
              type="button"
              class="absolute top-0 left-0 flex size-4 cursor-pointer items-center justify-center rounded-full border-[0.5px] border-slate-500 bg-white text-slate-800 select-none hover:bg-slate-200"
              style={{ visibility: "hidden" }}
              title={
                node().mark === MINUS
                  ? t("network_close", "Remove the connections added from here")
                  : t("network_open", "Add the connections from here")
              }
              aria-label={
                node().mark === MINUS
                  ? t("network_close", "Remove the connections added from here")
                  : t("network_open", "Add the connections from here")
              }
              data-testid="network-node-toggle"
              data-open={node().mark === MINUS ? "true" : "false"}
              onClick={() => props.onToggle?.(node().id)}
            >
              <svg viewBox="0 0 24 24" class="size-2.5 select-none fill-none stroke-current stroke-[3]" stroke-linecap="square" aria-hidden="true">
                <path d={node().mark === MINUS ? "M5 12h14" : "M12 5v14M5 12h14"} />
              </svg>
            </button>
          )}
        </Show>
        <Show when={state() === "drawn"}>
          <div class="absolute top-0 right-0 flex h-9 border-b-[0.5px] border-l-[0.5px] border-slate-400/70 bg-slate-100">
            <button
              type="button"
              class={barIconButtonClass}
              title={running() ? t("network_layout_stop", "Stop arranging") : t("network_layout_start", "Arrange again")}
              aria-label={running() ? t("network_layout_stop", "Stop arranging") : t("network_layout_start", "Arrange again")}
              aria-pressed={running() ? "true" : "false"}
              data-testid="network-layout"
              onClick={() => drawing?.layout(!running())}
            >
              <Show
                when={running()}
                fallback={
                  <svg viewBox="0 0 24 24" class="size-4 select-none fill-none stroke-current stroke-[1.75]" stroke-linecap="square" aria-hidden="true">
                    <path d="M7 5l11 7-11 7z" />
                  </svg>
                }
              >
                <svg viewBox="0 0 24 24" class="size-4 select-none fill-none stroke-current stroke-[1.75]" stroke-linecap="square" aria-hidden="true">
                  <path d="M8 5v14M16 5v14" />
                </svg>
              </Show>
            </button>
            <button
              type="button"
              class={barIconButtonClass}
              title={t("network_fit", "Show the whole graph")}
              aria-label={t("network_fit", "Show the whole graph")}
              data-testid="network-fit"
              onClick={() => drawing?.fit()}
            >
              <svg viewBox="0 0 24 24" class="size-4 select-none fill-none stroke-current stroke-[1.75]" stroke-linecap="square" aria-hidden="true">
                <path d="M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5" />
              </svg>
            </button>
          </div>
        </Show>
      </div>
      <Show when={state() === "drawn"}>
        <p class="text-xs text-slate-500" data-testid="network-zoom-hint">
          {t("network_zoom_hint", "To zoom, hold Ctrl (⌘ on a Mac) and scroll, or pinch with two fingers.")}
        </p>
      </Show>
    </div>
  );
}
