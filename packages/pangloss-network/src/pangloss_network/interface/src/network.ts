import { getModel } from "@pangloss/interface-core";
import type { Colour, ModelDefinition, ModelDefinitions } from "@pangloss/interface-core";
import type { Network, NetworkEdge, NetworkKind, NetworkNode } from "./api";

// What the page of a network works out of the models and of a graph as the route sends it, with no drawing in it:
// which views a class has, the addresses, the colours, what the canvas is given to draw and what the list says.

/** A view of a class, as the models' export says it (`extras.network`, pangloss_network/meta.py) */
export interface NetworkView {
  name: string;
  kind: string;
  hops: number;
  default: boolean;
}

/** The views of a class: none for a class that has none, or whose export says something else there */
export function viewsOf(model: ModelDefinition | undefined): NetworkView[] {
  const said = model?.extras?.network;
  if (!Array.isArray(said)) return [];
  return said.filter(
    (view): view is NetworkView =>
      typeof view === "object" && view !== null && typeof view.name === "string" && typeof view.hops === "number",
  );
}

/** The view shown where none is asked for */
export const defaultView = (views: readonly NetworkView[]): NetworkView | undefined =>
  views.find((view) => view.default) ?? views[0];

/** What the address of a page asks, beside the item: each left out is the view's own */
export interface Asked {
  view?: string;
  hops?: number;
  kinds?: string[];
}

/** The page of the network of an item */
export function networkHref(type: string, id: string, asked: Asked = {}): string {
  const query = new URLSearchParams();
  if (asked.view) query.set("view", asked.view);
  if (asked.hops) query.set("hops", String(asked.hops));
  if (asked.kinds?.length) query.set("kinds", asked.kinds.join(","));
  const said = query.toString();
  return `/network/${type}/${encodeURIComponent(id)}${said ? `?${said}` : ""}`;
}

/**
 * What an address asks, read against the class's views: a view it has (else its default), fewer hops than the
 * view's (else the view's), and kinds as they are written (the route refuses one the view does not have)
 */
export function askedOf(
  views: readonly NetworkView[],
  search: { view?: string; hops?: string; kinds?: string },
): { view: NetworkView | undefined; hops: number | undefined; kinds: string[] | undefined } {
  const view = views.find((one) => one.name === search.view) ?? defaultView(views);
  const hops = Number(search.hops);
  const kinds = (search.kinds ?? "")
    .split(",")
    .map((name) => name.trim())
    .filter(Boolean);
  return {
    view,
    hops: view && Number.isInteger(hops) && hops >= 1 && hops < view.hops ? hops : undefined,
    kinds: kinds.length ? [...new Set(kinds)] : undefined,
  };
}

/**
 * The kinds to ask for once `name` is turned on or off among those shown: undefined when that is all of them (the
 * address then says nothing), and the kinds as they were when it would leave none (a graph of no kind is no graph)
 */
export function toggledKinds(
  available: readonly NetworkKind[],
  shown: readonly NetworkKind[],
  name: string,
): string[] | undefined {
  const now = new Set(shown.map((kind) => kind.name));
  if (now.has(name)) now.delete(name);
  else now.add(name);
  if (now.size === 0) return shown.length === available.length ? undefined : shown.map((kind) => kind.name);
  const next = available.map((kind) => kind.name).filter((kind) => now.has(kind));
  return next.length === available.length ? undefined : next;
}

/** A name of a class in words where it has no translation (`SameGroup`, "Same group") */
export function kindWords(modelName: (model: string) => string, name: string): string {
  const shown = modelName(name);
  if (shown !== name) return shown;
  return name.replace(/(?<=[a-z0-9])(?=[A-Z])/g, " ").replace(/ [A-Z](?=[a-z])/g, (letter) => letter.toLowerCase());
}

// --- colours ----------------------------------------------------------------------------------------------------

// (a canvas takes colours as values, not as classes: the hues of the interface's theme, at the strength of a mark)
const HUES: Record<Colour, string> = {
  slate: "#64748b",
  gray: "#6b7280",
  zinc: "#71717a",
  neutral: "#737373",
  stone: "#78716c",
  mauve: "#8a7a8f",
  olive: "#7b805c",
  mist: "#6e8790",
  taupe: "#85786b",
  red: "#ef4444",
  orange: "#f97316",
  amber: "#f59e0b",
  yellow: "#eab308",
  lime: "#84cc16",
  green: "#22c55e",
  emerald: "#10b981",
  teal: "#14b8a6",
  cyan: "#06b6d4",
  sky: "#0ea5e9",
  blue: "#3b82f6",
  indigo: "#6366f1",
  violet: "#8b5cf6",
  purple: "#a855f7",
  fuchsia: "#d946ef",
  pink: "#ec4899",
  rose: "#f43f5e",
};

/** The colour of a node: the one its model chose, else sky for an entity and green for a document, as a chip's is */
export function nodeColour(definitions: ModelDefinitions, type: string): string {
  const model = getModel(definitions, type);
  const chosen = model?.interfaceMeta?.colour;
  if (chosen) return HUES[chosen];
  return model?.kind === "Entity" ? HUES.sky : model?.kind === "Document" ? HUES.green : HUES.slate;
}

// (the colours of the kinds of edge, in the order a view lists them: apart from each other in hue and, each beside
// the next, in lightness, so that two are told apart by more than hue; none is the sky or green of the nodes)
const KIND_COLOURS = [
  "#4338ca",
  "#d97706",
  "#be123c",
  "#0f766e",
  "#7c3aed",
  "#a16207",
  "#c026d3",
  "#475569",
  "#ea580c",
  "#1d4ed8",
];

/** The colour of each kind of edge of a view, by its place among all the view has (so one hidden keeps the rest) */
export function kindColours(available: readonly NetworkKind[]): Record<string, string> {
  return Object.fromEntries(available.map((kind, index) => [kind.name, KIND_COLOURS[index % KIND_COLOURS.length]!]));
}

/** The colour of the item the graph is of, whatever its type: the page's legend shows the same */
export const EGO_COLOUR = "#0f172a";

// --- what the canvas draws --------------------------------------------------------------------------------------

export interface DrawnNode {
  id: string;
  label: string;
  x: number;
  y: number;
  size: number;
  color: string;
  hop: number;
  ego: boolean;
  /** The sign drawn in it: none, a plus (its own network can be added) or a minus (it was added, and can go) */
  mark: Mark;
}

export interface DrawnEdge {
  id: string;
  source: string;
  target: string;
  kind: string;
  directed: boolean;
  size: number;
  color: string;
  /** Drawn fainter: what its source says of it is something other than asserted */
  faint: boolean;
}

export interface Drawn {
  ego: string;
  nodes: DrawnNode[];
  edges: DrawnEdge[];
}

/** Whether an edge is drawn fainter: its source says a status of it, and not that it is asserted */
export const isFaint = (edge: NetworkEdge) => edge.status !== null && edge.status !== "asserted";

const TURN = Math.PI * 2;

/**
 * Where each node starts, before the layout moves it: the item in the middle, the first hop on a ring round it, and
 * each node further out beyond the nearer node it has an edge to, fanned out with that node's other such nodes. So
 * the layout starts from the shape it will end near, and does the same for the same graph every time.
 */
export function startingPlaces(network: Network): Map<string, { x: number; y: number }> {
  const hop = new Map(network.nodes.map((node) => [node.id, node.hop]));
  const angle = new Map<string, number>();
  const places = new Map<string, { x: number; y: number }>();
  const first = network.nodes.filter((node) => node.hop === 1);
  places.set(network.ego, { x: 0, y: 0 });
  first.forEach((node, index) => angle.set(node.id, (TURN * index) / Math.max(first.length, 1)));
  // (how wide a fan a node of each hop has for what is beyond it)
  let sector = TURN / Math.max(first.length, 1);
  const deepest = Math.max(0, ...network.nodes.map((node) => node.hop));
  for (let at = 2; at <= deepest; at++) {
    const beyond = new Map<string, string[]>();
    for (const node of network.nodes) {
      if (node.hop !== at) continue;
      const nearer = network.edges
        .filter((edge) => edge.source === node.id || edge.target === node.id)
        .map((edge) => (edge.source === node.id ? edge.target : edge.source))
        .find((other) => hop.get(other) === at - 1 && angle.has(other));
      if (nearer === undefined) continue;
      beyond.set(nearer, [...(beyond.get(nearer) ?? []), node.id]);
    }
    let widest = 1;
    for (const [nearer, nodes] of beyond) {
      widest = Math.max(widest, nodes.length);
      const step = Math.min(sector / nodes.length, 0.35);
      nodes.forEach((id, index) => angle.set(id, angle.get(nearer)! + (index - (nodes.length - 1) / 2) * step));
    }
    sector = sector / widest;
  }
  for (const node of network.nodes) {
    if (node.hop === 0) continue;
    const turned = angle.get(node.id) ?? 0;
    places.set(node.id, { x: Math.cos(turned) * node.hop, y: Math.sin(turned) * node.hop });
  }
  return places;
}

/** How many edges of the graph as it is shown each node has */
export function shownDegrees(network: Network): Map<string, number> {
  const found = new Map<string, number>();
  for (const edge of network.edges) {
    found.set(edge.source, (found.get(edge.source) ?? 0) + 1);
    found.set(edge.target, (found.get(edge.target) ?? 0) + 1);
  }
  return found;
}

/**
 * What the canvas is given: each node with where it starts, its size (by how many edges it has here; the item
 * itself never small) and the colour of its type (the item itself dark), each edge with its width (by its weight, slowly) and the colour of
 * its kind
 */
export function drawn(
  network: Network,
  colours: { node: (type: string) => string; kind: (name: string) => string },
  marks: ReadonlyMap<string, Mark> = new Map(),
  // (what a node is called on the canvas: its label, or the name of its class, never its id: core's `useItemName`)
  name: (node: { type: string; label?: string | null }) => string = (node) => node.label || node.type,
): Drawn {
  const places = startingPlaces(network);
  const degrees = shownDegrees(network);
  // (sizes are pixels: a graph of many nodes has them smaller, or they cover each other)
  const many = Math.max(0.45, Math.min(1, Math.sqrt(150 / Math.max(network.nodes.length, 1))));
  return {
    ego: network.ego,
    nodes: network.nodes.map((node) => {
      const size = Math.min(4 + 2 * Math.sqrt(degrees.get(node.id) ?? 0), 18) * many;
      return {
        id: node.id,
        label: name(node),
        ...places.get(node.id)!,
        size: node.hop === 0 ? Math.max(size, 12 * many) : size,
        // (the item the graph is of is the one dark node)
        color: node.hop === 0 ? EGO_COLOUR : colours.node(node.type),
        hop: node.hop,
        ego: node.hop === 0,
        mark: marks.get(node.id) ?? NO_MARK,
      };
    }),
    edges: network.edges.map((edge) => ({
      id: edge.id,
      source: edge.source,
      target: edge.target,
      kind: edge.kind,
      directed: edge.directed,
      size: Math.min(1 + Math.log2(Math.max(edge.weight, 1)), 6),
      color: colours.kind(edge.kind),
      faint: isFaint(edge),
    })),
  };
}

// --- a node's own network, added to the graph ---------------------------------------------------------------------

/** The network of one node of the graph, one step out with the ties among those it found, read to be added */
export interface Added {
  id: string;
  network: Network;
}

/** A graph with the networks of some of its nodes added */
export interface Merged {
  network: Network;
  /** The nodes whose networks are in it, in the order they were added */
  opened: string[];
  /** Those of them whose own network a limit cut */
  cut: string[];
}

/** The ids an address names as opened (`?open=a,b`), each once */
export const openedOf = (said: string | undefined): string[] => [
  ...new Set((said ?? "").split(",").map((id) => id.trim()).filter(Boolean)),
];

/**
 * The graph with the networks of some of its nodes added to it: the nodes and edges of both, each once. A network is
 * added only while its node is in the graph (so one that hung from a network since taken out goes with it), and
 * never that of the item the graph is of. A node that was added is as many steps away as the shortest way to it
 * here; a node of the graph itself stays as far as the server said.
 */
export function merged(base: Network, added: readonly Added[]): Merged {
  const nodes = new Map(base.nodes.map((node) => [node.id, { ...node }]));
  const edges = new Map(base.edges.map((edge) => [edge.id, edge]));
  const own = new Set(nodes.keys());
  const opened: string[] = [];
  const cut: string[] = [];
  let waiting = added.filter((one, index) => one.id !== base.ego && added.findIndex((other) => other.id === one.id) === index);
  for (;;) {
    const next = waiting.find((one) => nodes.has(one.id));
    if (!next) break;
    waiting = waiting.filter((one) => one !== next);
    opened.push(next.id);
    if (Object.values(next.network.cut).some((said) => said !== null)) cut.push(next.id);
    const from = nodes.get(next.id)!.hop;
    for (const node of next.network.nodes) {
      const had = nodes.get(node.id);
      if (had) had.degree ??= node.degree;
      else nodes.set(node.id, { ...node, hop: from + Math.max(node.hop, 1) });
    }
    for (const edge of next.network.edges) {
      if (!edges.has(edge.id) && nodes.has(edge.source) && nodes.has(edge.target)) edges.set(edge.id, edge);
    }
  }
  // (what was added may be nearer by another way than the one it was added by)
  for (let changed = true; changed; ) {
    changed = false;
    for (const edge of edges.values()) {
      const source = nodes.get(edge.source)!;
      const target = nodes.get(edge.target)!;
      for (const [near, far] of [[source, target], [target, source]] as const) {
        if (!own.has(far.id) && far.hop > near.hop + 1) {
          far.hop = near.hop + 1;
          changed = true;
        }
      }
    }
  }
  return {
    network: {
      ...base,
      nodes: [...nodes.values()].sort(
        (a, b) =>
          a.hop - b.hop ||
          (a.label ?? "").toLowerCase().localeCompare((b.label ?? "").toLowerCase()) ||
          a.id.localeCompare(b.id),
      ),
      edges: [...edges.values()],
    },
    opened,
    cut,
  };
}

/** The graph with the degrees read after it (`getDegrees`) said of the nodes that had none */
export function withDegrees(network: Network, degrees: Readonly<Record<string, number>> | undefined): Network {
  if (!degrees) return network;
  return {
    ...network,
    nodes: network.nodes.map((node) =>
      node.degree === null && degrees[node.id] !== undefined ? { ...node, degree: degrees[node.id]! } : node,
    ),
  };
}

/**
 * The graph without the item it is of, and without that item's edges: what its neighbours are to each other, which
 * the item's own edges, one to each of them, otherwise hide. The others stay as far from it as they were, and one
 * that had an edge to it alone stays, with none.
 */
export function withoutEgo(network: Network): Network {
  return {
    ...network,
    nodes: network.nodes.filter((node) => node.id !== network.ego),
    edges: network.edges.filter((edge) => edge.source !== network.ego && edge.target !== network.ego),
  };
}

/** The sign drawn in a node (the numbers are what the drawing's shader is given) */
export type Mark = 0 | 1 | 2;
export const NO_MARK = 0;
export const PLUS = 1;
export const MINUS = 2;

/** How many different nodes each node has an edge to in the graph as it is shown */
export function shownNeighbours(network: Network): Map<string, number> {
  const beside = new Map<string, Set<string>>();
  for (const edge of network.edges) {
    if (edge.source === edge.target) continue;
    for (const [here, there] of [[edge.source, edge.target], [edge.target, edge.source]] as const) {
      if (!beside.has(here)) beside.set(here, new Set());
      beside.get(here)!.add(there);
    }
  }
  return new Map([...beside].map(([id, others]) => [id, others.size]));
}

/**
 * The sign of each node that has one: a minus where its own network was added (it can be taken out), a plus where it
 * can be added and brings something: it is known to be connected to more than is shown. The item the graph is of
 * has none: its network is the graph. `canOpen` says whether a type has the view at all. A node of which it is not
 * known how many it is connected to (the last hop's, until their degrees are read) has none, unless `unknown` says
 * that it will not be known (the read of the degrees failed): then it has a plus, which may bring nothing.
 */
export function marksOf(
  network: Network,
  opened: readonly string[],
  canOpen: (type: string) => boolean,
  unknown = false,
): Map<string, Mark> {
  const shown = shownNeighbours(network);
  const has = new Set(opened);
  const marks = new Map<string, Mark>();
  for (const node of network.nodes) {
    if (node.id === network.ego) continue;
    if (has.has(node.id)) marks.set(node.id, MINUS);
    else if (canOpen(node.type) && (node.degree === null ? unknown : node.degree > (shown.get(node.id) ?? 0)))
      marks.set(node.id, PLUS);
  }
  return marks;
}

/**
 * Where nodes new to a drawing start: beside the node already drawn that they have an edge to (the first, as the
 * edges are listed), fanned out on its far side from the item the graph is of, a small part of the drawing's width
 * away. A node with no such neighbour has no place said (it keeps the one the graph's shape gives it).
 */
export function placesBeside(
  kept: ReadonlyMap<string, { x: number; y: number }>,
  fresh: readonly string[],
  edges: readonly { source: string; target: string }[],
  ego: string,
): Map<string, { x: number; y: number }> {
  const places = new Map<string, { x: number; y: number }>();
  if (kept.size === 0 || fresh.length === 0) return places;
  const wanted = new Set(fresh);
  const beside = new Map<string, string[]>();
  for (const edge of edges) {
    for (const [here, there] of [[edge.source, edge.target], [edge.target, edge.source]] as const) {
      if (!wanted.has(here) || !kept.has(there)) continue;
      wanted.delete(here);
      beside.set(there, [...(beside.get(there) ?? []), here]);
    }
  }
  const xs = [...kept.values()].map((place) => place.x);
  const ys = [...kept.values()].map((place) => place.y);
  const width = Math.max(Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys), 1);
  const middle = kept.get(ego) ?? { x: 0, y: 0 };
  for (const [anchor, nodes] of beside) {
    const at = kept.get(anchor)!;
    const away = Math.atan2(at.y - middle.y, at.x - middle.x);
    const fan = Math.min(TURN * 0.6, nodes.length * 0.3);
    nodes.forEach((id, index) => {
      const turned = away + (nodes.length === 1 ? 0 : (index / (nodes.length - 1) - 0.5) * fan);
      const far = width * (0.08 + 0.02 * (index % 3));
      places.set(id, { x: at.x + Math.cos(turned) * far, y: at.y + Math.sin(turned) * far });
    });
  }
  return places;
}

// --- what the list and the panel say ----------------------------------------------------------------------------

/** A node of the list: with the kinds of its edges here, in the view's order, and how many edges it has here */
export interface ListedNode {
  node: NetworkNode;
  kinds: string[];
  edges: number;
}

/** The nodes but the item itself, by how many edges they are from it, as the route orders them (by label) */
export function byHop(network: Network): { hop: number; nodes: ListedNode[] }[] {
  const order = network.available.map((kind) => kind.name);
  const kinds = new Map<string, Set<string>>();
  const degrees = shownDegrees(network);
  for (const edge of network.edges) {
    for (const end of [edge.source, edge.target]) {
      if (!kinds.has(end)) kinds.set(end, new Set());
      kinds.get(end)!.add(edge.kind);
    }
  }
  const hops = new Map<number, ListedNode[]>();
  for (const node of network.nodes) {
    if (node.hop === 0) continue;
    const had = kinds.get(node.id) ?? new Set<string>();
    const listed = { node, kinds: order.filter((kind) => had.has(kind)), edges: degrees.get(node.id) ?? 0 };
    hops.set(node.hop, [...(hops.get(node.hop) ?? []), listed]);
  }
  return [...hops].sort(([a], [b]) => a - b).map(([hop, nodes]) => ({ hop, nodes }));
}

/** The edges of a node here, each with the node at its other end, the nearest to the item first */
export function edgesOf(network: Network, id: string): { edge: NetworkEdge; other: NetworkNode }[] {
  const nodes = new Map(network.nodes.map((node) => [node.id, node]));
  return network.edges
    .filter((edge) => edge.source === id || edge.target === id)
    .map((edge) => ({ edge, other: nodes.get(edge.source === id ? edge.target : edge.source)! }))
    .filter((row) => row.other !== undefined)
    .sort((a, b) => a.other.hop - b.other.hop || (a.other.label ?? "").localeCompare(b.other.label ?? ""));
}
