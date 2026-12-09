import type { ApiClient } from "@pangloss/interface-core";

// What `GET /api/network/{type}/{id}` sends (pangloss_network/api.py; implementation_docs/network.md, "The route")

/** A node: an item, with how many edges it is from the item the graph is of */
export interface NetworkNode {
  id: string;
  type: string;
  label: string | null;
  /** 0 for the item the graph is of */
  hop: number;
  /** How many nodes it has an edge to in the whole graph, before any limit; null where that was not read (the last hop) */
  degree: number | null;
}

/** A line of the graph: every stored edge of one kind between two nodes */
export interface NetworkEdge {
  id: string;
  source: string;
  target: string;
  kind: string;
  directed: boolean;
  /** How many stored edges it stands for */
  count: number;
  weight: number;
  /** What its source says of it in a word (a derived edge: `asserted`, `contested`, `reported`...), or null */
  status: string | null;
  /** The first of the stored edges themselves */
  ids: string[];
}

/** A kind of edge of the view, and which source it is of (`"derived"`) */
export interface NetworkKind {
  name: string;
  directed: boolean;
  source: string;
}

/** What a limit left out: how many are shown, of how many */
export interface Cut {
  shown: number;
  of: number;
}

export interface Network {
  ego: string;
  /** The item's own type */
  type: string;
  view: string;
  hops: number;
  /** By hop, then by label */
  nodes: NetworkNode[];
  edges: NetworkEdge[];
  /** The kinds of edge that were read (those asked for, or all of the view's) */
  kinds: NetworkKind[];
  /** All the kinds of edge the view has */
  available: NetworkKind[];
  cut: { neighbours: Cut | null; nodes: Cut | null; edges: Cut | null };
  limits: { neighbours: number; nodes: number; edges: number };
}

/** What a page asks beside the type and the id: each left out is the view's own */
export interface Asked {
  view?: string;
  hops?: number;
  kinds?: readonly string[];
  /** Also the edges among the nodes of the last hop (asked to add one node's own network to a graph) */
  ties?: boolean;
}

export const getNetwork = (api: ApiClient, type: string, id: string, asked: Asked = {}): Promise<Network> =>
  api.get<Network>(`/network/${encodeURIComponent(type)}/${encodeURIComponent(id)}`, {
    ...(asked.view ? { view: asked.view } : {}),
    ...(asked.hops ? { hops: String(asked.hops) } : {}),
    ...(asked.kinds ? { kinds: asked.kinds.join(",") } : {}),
    ...(asked.ties ? { ties: "true" } : {}),
  });

/**
 * `GET /api/network/{type}/{id}/degrees`, with what the network itself was asked: for each node whose `degree` the
 * network does not say (the last hop's), how many nodes it has an edge to in the whole graph. A second read, asked
 * once the graph is drawn.
 */
export const getDegrees = (
  api: ApiClient,
  type: string,
  id: string,
  asked: Omit<Asked, "ties"> = {},
): Promise<{ ego: string; view: string; degrees: Record<string, number> }> =>
  api.get(`/network/${encodeURIComponent(type)}/${encodeURIComponent(id)}/degrees`, {
    ...(asked.view ? { view: asked.view } : {}),
    ...(asked.hops ? { hops: String(asked.hops) } : {}),
    ...(asked.kinds ? { kinds: asked.kinds.join(",") } : {}),
  });

/**
 * What a component another module gives for the place `networkEdge` is given: a selected edge, its kind and its two
 * ends. It shows nothing for an edge that is not of its own source (`kind.source`).
 */
export interface NetworkEdgeProps {
  edge: NetworkEdge;
  kind: NetworkKind;
  source: NetworkNode;
  target: NetworkNode;
}
