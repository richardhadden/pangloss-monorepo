import { MultiGraph } from "graphology";
import forceAtlas2 from "graphology-layout-forceatlas2";
import FA2Layout from "graphology-layout-forceatlas2/worker";
import Sigma from "sigma";
import { extremityArrow, layerFill, pathCurved, pathLine, pathLoop } from "sigma/rendering";
import type { FragmentLayer } from "sigma/rendering";
import { placesBeside } from "./network";
import type { Drawn, DrawnEdge, DrawnNode } from "./network";

// The drawing of a graph with Sigma.js 4 (WebGL 2), graphology and ForceAtlas2. This is the one file that imports
// them: it is fetched by `import()` in the browser, by the component that shows a graph, so no other page has their
// code. It knows nothing of what a graph is of: it is given nodes and edges to draw (`network.ts`: `drawn`) and
// tells what is clicked. (implementation_docs/network.md, "The drawing")

type NodeAttributes = Omit<DrawnNode, "id"> & { fixed?: boolean };
type EdgeAttributes = Omit<DrawnEdge, "id" | "source" | "target">;

/** What is lit: a node (with what it has an edge to) or an edge (with its two ends) */
export type Focus = { node: string } | { edge: string } | null;

export interface Handlers {
  /** A node or an edge was clicked, or the space between them (null) */
  onSelect: (focus: Focus) => void;
  /**
   * Where the selected node is in the container after each time the graph is drawn, in pixels from its top left
   * corner, with the node's radius; null when no node is selected. For what is drawn beside the selected node
   * (the button that opens or closes it), which is the page's and not Sigma's.
   */
  onPlace?: (place: Place | null) => void;
  /** The layout has started or stopped moving the nodes */
  onLayout: (running: boolean) => void;
}

export interface Place {
  x: number;
  y: number;
  size: number;
}

export interface Drawing {
  /** Draw another graph: a node drawn already stays where it is */
  setGraph: (data: Drawn) => void;
  /** Light the selection (and what it touches), and dim the rest; null for none */
  select: (focus: Focus) => void;
  /** Start the layout again, or stop it */
  layout: (run: boolean) => void;
  /** Show all of the graph again, after zooming or moving */
  fit: () => void;
  /** How many nodes and edges are drawn (for the tests of the page) */
  size: () => { nodes: number; edges: number };
  kill: () => void;
}

const DIM = 0.12;

/** How long the layout moves the nodes of a graph of this size, in milliseconds */
export const layoutTime = (nodes: number) => Math.min(1500 + nodes * 6, 8000);

/**
 * The sign in a node, drawn over its colour in white: a plus where the node's `mark` is 1, a minus where it is 2,
 * nothing where it is 0. Its lines are a pixel and a half thick at least; in a node too small to hold it (under
 * some ten pixels across: `pixelToUV` is one pixel as a part of the node's radius) it is not drawn, and a node that is hovered is made large enough.
 */
function layerMark(): FragmentLayer {
  return {
    name: "mark",
    uniforms: [],
    attributes: [{ name: "mark", size: 1, type: WebGL2RenderingContext.FLOAT, source: "mark" }],
    // language=GLSL
    glsl: `
vec4 layer_mark(float v_mark) {
  if (v_mark < 0.5) return vec4(0.0);
  float arm = 0.5 * context.shapeSize;
  float thick = max(0.75 * context.pixelToUV, 0.085 * context.shapeSize);
  vec2 at = abs(context.uv);
  float away = max(at.x - arm, at.y - thick);
  if (v_mark < 1.5) away = min(away, max(at.y - arm, at.x - thick));
  float edge = 0.5 * context.pixelToUV;
  float alpha = smoothstep(edge, -edge, away) * smoothstep(4.0, 5.5, 1.0 / context.pixelToUV);
  return vec4(1.0, 1.0, 1.0, alpha);
}
`,
  };
}

function fill(graph: MultiGraph<NodeAttributes, EdgeAttributes>, data: Drawn): void {
  // (a node that was drawn keeps its place, and stays put if it was dragged, so that a graph read again does not
  // jump; a node new to the drawing starts beside the one that leads to it)
  const kept = new Map<string, { x: number; y: number; fixed?: boolean }>();
  graph.forEachNode((key, attributes) =>
    kept.set(key, { x: attributes.x, y: attributes.y, ...(attributes.fixed ? { fixed: true } : {}) }),
  );
  const beside = placesBeside(
    kept,
    // (the item itself, brought back into a graph drawn without it, starts in the middle, where it was)
    data.nodes.filter((node) => !kept.has(node.id) && node.id !== data.ego).map((node) => node.id),
    data.edges,
    data.ego,
  );
  graph.clear();
  for (const { id, ...attributes } of data.nodes) {
    graph.addNode(id, { ...attributes, ...beside.get(id), ...kept.get(id) });
  }
  for (const { id, source, target, ...attributes } of data.edges) {
    if (!graph.hasNode(source) || !graph.hasNode(target)) continue;
    if (attributes.directed) graph.addDirectedEdgeWithKey(id, source, target, attributes);
    else graph.addUndirectedEdgeWithKey(id, source, target, attributes);
  }
}

/**
 * Draw the graph in the container, which must have a size and nothing else in it (Sigma empties it when killed).
 * Throws where the browser has no WebGL 2.
 */
export function draw(container: HTMLElement, data: Drawn, handlers: Handlers): Drawing {
  const graph = new MultiGraph<NodeAttributes, EdgeAttributes>();
  fill(graph, data);

  const sigma = new Sigma(graph, container, {
    // (arrows and curves are not among Sigma's default primitives)
    primitives: {
      // (the sign of a node that can be opened or closed is a layer over its colour, given the node's `mark`)
      nodes: { variables: { mark: { type: "number", default: 0 } }, layers: [layerFill(), layerMark()] },
      edges: { paths: [pathLine(), pathCurved(), pathLoop()], extremities: [extremityArrow()] },
    },
    styles: {
      nodes: {
        x: { attribute: "x" },
        y: { attribute: "y" },
        label: { attribute: "label" },
        color: { attribute: "color", defaultValue: "#64748b" },
        // (hovered, a node with a sign is large enough to show it)
        size: (attributes, state) =>
          state.isHovered ? Math.max(attributes.size + 2, attributes.mark ? 7 : 0) : attributes.size,
        // (while something is lit, the rest steps back)
        opacity: (_attributes, state, graphState) =>
          graphState.hasHighlighted && !state.isHighlighted && !state.isHovered ? DIM : 1,
        visibility: { whenState: "isHidden", then: "hidden", else: "visible" },
        depth: (_attributes, state) => (state.isHighlighted || state.isHovered ? "topNodes" : "nodes"),
        labelVisibility: (attributes, state) =>
          attributes.ego || state.isHovered || state.isHighlighted ? "visible" : "auto",
        // (a label that is hovered is set on white, as Sigma's own default has it)
        backdropVisibility: { whenState: "isHovered", then: "visible", else: "hidden" },
        backdropColor: "#ffffff",
        backdropShadowColor: "rgba(15, 23, 42, 0.35)",
        backdropShadowBlur: 8,
        backdropPadding: 5,
      },
      edges: {
        color: { attribute: "color", defaultValue: "#94a3b8" },
        size: (attributes, state) => attributes.size + (state.isHighlighted || state.isHovered ? 1 : 0),
        opacity: (attributes, state, graphState) => {
          if (state.isHighlighted || state.isHovered) return 1;
          if (graphState.hasHighlighted) return DIM;
          return attributes.faint ? 0.35 : 0.75;
        },
        head: { whenData: "directed", then: "arrow", else: "none" },
        path: "straight",
        // (two kinds between one pair are drawn apart)
        parallelPath: "curved",
        visibility: { whenState: "isHidden", then: "hidden", else: "visible" },
        depth: (_attributes, state) => (state.isHighlighted || state.isHovered ? "topEdges" : "edges"),
      },
    },
    settings: {
      // (off by default)
      enableEdgeEvents: true,
      enableNodeDrag: true,
      // (sizes are pixels on the screen: Sigma 4's own default is the graph's units, which a layout stretches)
      itemSizesReference: "screen",
      labelDensity: 0.6,
      labelRenderedSizeThreshold: 7,
      minEdgeThickness: 1,
      stagePadding: 40,
      // (the page scrolls under the graph: the wheel zooms it only with Ctrl or ⌘ held. Sigma would say so over
      // the whole graph, darkened, each time the page is scrolled past it: with no words it says nothing, and the
      // page says it once, under the graph)
      gestureTarget: "shared",
      sharedGestureWheelMessage: "",
      sharedGestureAppleWheelMessage: "",
      sharedGestureTouchMessage: "",
    },
  });

  // --- what is lit ---------------------------------------------------------------------------------------------
  let selected: Focus = null;
  let lit: { nodes: string[]; edges: string[] } = { nodes: [], edges: [] };
  const light = (focus: Focus) => {
    sigma.setNodesState(lit.nodes.filter((key) => graph.hasNode(key)), { isHighlighted: false });
    sigma.setEdgesState(lit.edges.filter((key) => graph.hasEdge(key)), { isHighlighted: false });
    lit = { nodes: [], edges: [] };
    if (focus && "node" in focus && graph.hasNode(focus.node)) {
      lit = { nodes: [focus.node, ...graph.neighbors(focus.node)], edges: graph.edges(focus.node) };
    } else if (focus && "edge" in focus && graph.hasEdge(focus.edge)) {
      lit = { nodes: [...graph.extremities(focus.edge)], edges: [focus.edge] };
    }
    sigma.setNodesState(lit.nodes, { isHighlighted: true });
    sigma.setEdgesState(lit.edges, { isHighlighted: true });
  };
  sigma.on("enterNode", ({ node }) => light({ node }));
  sigma.on("leaveNode", () => light(selected));
  sigma.on("enterEdge", ({ edge }) => light({ edge }));
  sigma.on("leaveEdge", () => light(selected));
  sigma.on("clickNode", ({ node }) => handlers.onSelect({ node }));
  sigma.on("clickEdge", ({ edge }) => handlers.onSelect({ edge }));
  sigma.on("clickStage", () => handlers.onSelect(null));
  // (the selected node's place is told after every drawing: it moves with the layout, the camera and a drag)
  if (handlers.onPlace) {
    const tell = handlers.onPlace;
    sigma.on("afterRender", () => {
      if (!selected || !("node" in selected) || !graph.hasNode(selected.node)) return tell(null);
      const attributes = graph.getNodeAttributes(selected.node);
      const at = sigma.graphToViewport({ x: attributes.x, y: attributes.y });
      tell({ x: at.x, y: at.y, size: sigma.getNodeDisplayData(selected.node)?.size ?? attributes.size });
    });
  }
  // (a node that is dragged stays where it is put: the layout leaves a `fixed` node alone)
  sigma.on("nodeDragStart", ({ node }) => graph.setNodeAttribute(node, "fixed", true));

  // --- the layout ----------------------------------------------------------------------------------------------
  let supervisor: FA2Layout | undefined;
  let stopping: ReturnType<typeof setTimeout> | undefined;
  const settingsOf = () => ({
    ...forceAtlas2.inferSettings(graph),
    gravity: 1,
    scalingRatio: 8,
    slowDown: 4 + Math.log(Math.max(graph.order, 2)),
    barnesHutOptimize: graph.order > 300,
  });
  const stop = () => {
    clearTimeout(stopping);
    stopping = undefined;
    if (supervisor) {
      supervisor.kill();
      supervisor = undefined;
      handlers.onLayout(false);
    }
  };
  const start = () => {
    stop();
    if (graph.order < 3) return;
    // (the item itself stays in the middle)
    if (graph.hasNode(data.ego)) graph.setNodeAttribute(data.ego, "fixed", true);
    const still =
      typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;
    try {
      if (still) throw new Error("no motion");
      // (the weights are not given to it: a pair with many justifications would be pulled on top of each other)
      supervisor = new FA2Layout(graph, { settings: settingsOf(), getEdgeWeight: null });
      supervisor.start();
      handlers.onLayout(true);
      stopping = setTimeout(stop, layoutTime(graph.order));
    } catch {
      // (no worker, or no motion wanted: worked out at once)
      supervisor = undefined;
      forceAtlas2.assign(graph, {
        iterations: Math.max(50, Math.min(300, Math.round(60000 / graph.order))),
        settings: settingsOf(),
        getEdgeWeight: null,
      });
    }
  };
  start();

  // (Sigma follows the window's size, not its container's: a panel opening beside it changes only the container)
  const watcher = typeof ResizeObserver === "function" ? new ResizeObserver(() => sigma.resize()) : undefined;
  watcher?.observe(container);

  return {
    setGraph(next) {
      // (the same nodes and edges, said differently (a sign that has come): nothing moves, and the layout goes on)
      if (
        next.nodes.length === graph.order &&
        next.edges.length === graph.size &&
        next.nodes.every((node) => graph.hasNode(node.id)) &&
        next.edges.every((edge) => graph.hasEdge(edge.id))
      ) {
        data = next;
        for (const { id, x: _x, y: _y, ...attributes } of next.nodes) graph.mergeNodeAttributes(id, attributes);
        for (const { id, source: _source, target: _target, ...attributes } of next.edges)
          graph.mergeEdgeAttributes(id, attributes);
        // (Sigma does not draw a changed variable of a layer, the sign, again by itself: found on a network
        // centred anew, whose signs come after its drawing)
        sigma.refresh();
        return;
      }
      stop();
      data = next;
      fill(graph, next);
      lit = { nodes: [], edges: [] };
      sigma.refresh();
      light(selected);
      start();
    },
    select(focus) {
      selected = focus;
      light(focus);
      // (drawn again, so that the selected node's place is told even where nothing else changed)
      sigma.scheduleRefresh();
    },
    layout(run) {
      if (run) start();
      else stop();
    },
    fit() {
      void sigma.getCamera().reset({ duration: 300 });
    },
    size: () => ({ nodes: graph.order, edges: graph.size }),
    kill() {
      stop();
      watcher?.disconnect();
      sigma.kill();
    },
  };
}
