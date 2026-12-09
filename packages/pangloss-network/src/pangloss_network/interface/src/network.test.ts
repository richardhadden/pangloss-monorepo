import { describe, expect, it } from "vitest";
import type { ModelDefinition, ModelDefinitions } from "@pangloss/interface-core";
import type { Network, NetworkEdge, NetworkKind, NetworkNode } from "./api";
import {
  askedOf,
  byHop,
  defaultView,
  drawn,
  edgesOf,
  isFaint,
  kindColours,
  kindWords,
  marksOf,
  merged,
  MINUS,
  networkHref,
  nodeColour,
  openedOf,
  placesBeside,
  PLUS,
  shownDegrees,
  shownNeighbours,
  startingPlaces,
  toggledKinds,
  withDegrees,
  withoutEgo,
  viewsOf,
} from "./network";

const model = (changes: object) => ({ name: "Person", kind: "Entity", ...changes }) as unknown as ModelDefinition;

const node = (id: string, hop: number, changes: Partial<NetworkNode> = {}): NetworkNode => ({
  id,
  type: "Person",
  label: id.toUpperCase(),
  hop,
  degree: null,
  ...changes,
});

const edge = (source: string, target: string, changes: Partial<NetworkEdge> = {}): NetworkEdge => {
  const kind = changes.kind ?? "SameGroup";
  return {
    id: `${kind}:${source}:${target}`,
    source,
    target,
    kind,
    directed: false,
    count: 1,
    weight: 1,
    status: "asserted",
    ids: [],
    ...changes,
  };
};

const KINDS: NetworkKind[] = [
  { name: "LordOf", directed: true, source: "derived" },
  { name: "SameGroup", directed: false, source: "derived" },
  { name: "GaveTo", directed: true, source: "derived" },
];

const network = (nodes: NetworkNode[], edges: NetworkEdge[], changes: Partial<Network> = {}): Network => ({
  ego: "ego",
  type: "Person",
  view: "relations",
  hops: 2,
  nodes,
  edges,
  kinds: KINDS,
  available: KINDS,
  cut: { neighbours: null, nodes: null, edges: null },
  limits: { neighbours: 100, nodes: 1000, edges: 5000 },
  ...changes,
});

// ego - a - c, ego - b, a - b, and a lord of the ego
const small = () =>
  network(
    [node("ego", 0, { degree: 3 }), node("a", 1, { degree: 9 }), node("b", 1), node("l", 1), node("c", 2)],
    [
      edge("ego", "a", { weight: 4, count: 2 }),
      edge("ego", "b"),
      edge("a", "b"),
      edge("a", "c", { status: "reported" }),
      edge("l", "ego", { kind: "LordOf", directed: true }),
    ],
  );

describe("the views of a class", () => {
  it("are what the models' export says under extras.network", () => {
    const views = [
      { name: "relations", kind: "ego", hops: 2, default: false },
      { name: "gifts", kind: "ego", hops: 1, default: true },
    ];
    expect(viewsOf(model({ extras: { network: views } }))).toEqual(views);
    expect(defaultView(views)?.name).toBe("gifts");
    expect(defaultView([views[0]!])?.name).toBe("relations");
  });

  it("are none for a class that says nothing, or something else", () => {
    expect(viewsOf(undefined)).toEqual([]);
    expect(viewsOf(model({}))).toEqual([]);
    expect(viewsOf(model({ extras: { network: true } }))).toEqual([]);
    expect(viewsOf(model({ extras: { network: [{ name: 3 }, null] } }))).toEqual([]);
  });
});

describe("the address of a network", () => {
  it("names the item, and what is asked only where something is", () => {
    expect(networkHref("Person", "p1")).toBe("/network/Person/p1");
    expect(networkHref("Person", "http://x/a b", { view: "gifts" })).toBe(
      "/network/Person/http%3A%2F%2Fx%2Fa%20b?view=gifts",
    );
    expect(networkHref("Person", "p1", { hops: 1, kinds: ["LordOf", "GaveTo"], view: undefined })).toBe(
      "/network/Person/p1?hops=1&kinds=LordOf%2CGaveTo",
    );
    expect(networkHref("Person", "p1", { kinds: [] })).toBe("/network/Person/p1");
  });

  it("is read against the class's views", () => {
    const views = [
      { name: "relations", kind: "ego", hops: 2, default: true },
      { name: "wide", kind: "ego", hops: 3, default: false },
    ];
    expect(askedOf(views, {})).toEqual({ view: views[0], hops: undefined, kinds: undefined });
    expect(askedOf(views, { view: "wide", hops: "2", kinds: "LordOf, GaveTo,LordOf" })).toEqual({
      view: views[1],
      hops: 2,
      kinds: ["LordOf", "GaveTo"],
    });
    // (a view it has not is its default; hops that are the view's own, or more, or no number, are not asked)
    expect(askedOf(views, { view: "none", hops: "2" })).toEqual({ view: views[0], hops: undefined, kinds: undefined });
    for (const hops of ["3", "0", "-1", "1.5", "two"]) expect(askedOf(views, { hops }).hops).toBeUndefined();
    expect(askedOf(views, { hops: "1" }).hops).toBe(1);
    expect(askedOf([], {}).view).toBeUndefined();
  });
});

describe("the kinds shown", () => {
  const [lord, group, gave] = KINDS as [NetworkKind, NetworkKind, NetworkKind];

  it("lose one, in the view's order", () => {
    expect(toggledKinds(KINDS, KINDS, "SameGroup")).toEqual(["LordOf", "GaveTo"]);
    expect(toggledKinds(KINDS, [lord, gave], "LordOf")).toEqual(["GaveTo"]);
  });

  it("gain one, and say nothing once they are all there", () => {
    expect(toggledKinds(KINDS, [gave], "LordOf")).toEqual(["LordOf", "GaveTo"]);
    expect(toggledKinds(KINDS, [lord, gave], "SameGroup")).toBeUndefined();
  });

  it("never lose the last", () => {
    expect(toggledKinds(KINDS, [group], "SameGroup")).toEqual(["SameGroup"]);
    expect(toggledKinds([group], [group], "SameGroup")).toBeUndefined();
  });
});

describe("the name of a kind", () => {
  it("is its translation, else its own name in words", () => {
    expect(kindWords((name) => (name === "LordOf" ? "Lord of" : name), "LordOf")).toBe("Lord of");
    expect(kindWords((name) => name, "SameGroup")).toBe("Same group");
    expect(kindWords((name) => name, "CoParticipants")).toBe("Co participants");
  });
});

describe("colours", () => {
  const definitions = {
    models: {
      Person: model({}),
      King: model({ name: "King", interfaceMeta: { colour: "amber" } }),
      Letter: model({ name: "Letter", kind: "Document" }),
    },
    enums: {},
  } as unknown as ModelDefinitions;

  it("of a node are its model's, else sky for an entity and green for a document", () => {
    expect(nodeColour(definitions, "King")).toBe("#f59e0b");
    expect(nodeColour(definitions, "Person")).toBe("#0ea5e9");
    expect(nodeColour(definitions, "Letter")).toBe("#22c55e");
    expect(nodeColour(definitions, "Nothing")).toBe("#64748b");
  });

  it("of the kinds are by their place among all the view has, each its own", () => {
    const colours = kindColours(KINDS);
    expect(Object.keys(colours)).toEqual(["LordOf", "SameGroup", "GaveTo"]);
    expect(new Set(Object.values(colours)).size).toBe(3);
    // (one hidden keeps the others' colours: they are by the view's kinds, not the ones read)
    expect(kindColours(KINDS).GaveTo).toBe(colours.GaveTo);
  });
});

describe("where the nodes start", () => {
  it("is the item in the middle, the first hop on a ring and the rest beyond what leads to them", () => {
    const places = startingPlaces(small());
    expect(places.get("ego")).toEqual({ x: 0, y: 0 });
    const far = (id: string) => Math.hypot(places.get(id)!.x, places.get(id)!.y);
    for (const id of ["a", "b", "l"]) expect(far(id)).toBeCloseTo(1);
    expect(far("c")).toBeCloseTo(2);
    // (c is out beyond a, the one it has an edge to)
    const turn = (id: string) => Math.atan2(places.get(id)!.y, places.get(id)!.x);
    expect(turn("c")).toBeCloseTo(turn("a"));
    // (no two of the ring in one place)
    expect(new Set(["a", "b", "l"].map((id) => turn(id).toFixed(3))).size).toBe(3);
  });

  it("is the same for the same graph, and fans out the nodes one node leads to", () => {
    const fan = network(
      [node("ego", 0), node("a", 1), node("x", 2), node("y", 2), node("z", 2)],
      [edge("ego", "a"), edge("a", "x"), edge("a", "y"), edge("a", "z")],
    );
    const places = startingPlaces(fan);
    expect(startingPlaces(fan)).toEqual(places);
    const spots = ["x", "y", "z"].map((id) => `${places.get(id)!.x.toFixed(3)},${places.get(id)!.y.toFixed(3)}`);
    expect(new Set(spots).size).toBe(3);
    expect([...places.values()].every((place) => Number.isFinite(place.x) && Number.isFinite(place.y))).toBe(true);
  });

  it("of a graph of the item alone is the middle", () => {
    expect([...startingPlaces(network([node("ego", 0)], [])).entries()]).toEqual([["ego", { x: 0, y: 0 }]]);
  });
});

describe("what the canvas is given", () => {
  const colours = { node: () => "#111111", kind: (name: string) => (name === "LordOf" ? "#aa0000" : "#0000aa") };

  it("has each node with its place, its colour and a size by its edges here", () => {
    const data = drawn(small(), colours);
    expect(data.ego).toBe("ego");
    expect(data.nodes.map((one) => one.id)).toEqual(["ego", "a", "b", "l", "c"]);
    const by = Object.fromEntries(data.nodes.map((one) => [one.id, one]));
    // (the item itself is the one dark node, whatever its type)
    expect(by.ego).toMatchObject({ label: "EGO", x: 0, y: 0, color: "#0f172a", hop: 0, ego: true });
    expect(by.a).toMatchObject({ color: "#111111", ego: false });
    // (a has three edges here, c one; the item itself is never small)
    expect(by.a!.size).toBeGreaterThan(by.c!.size);
    expect(by.ego!.size).toBeGreaterThanOrEqual(12);
    expect(shownDegrees(small()).get("a")).toBe(3);
  });

  it("has each edge with its kind's colour, a width by its weight, and fainter where it is not asserted", () => {
    const data = drawn(small(), colours);
    const by = Object.fromEntries(data.edges.map((one) => [one.id, one]));
    expect(by["SameGroup:ego:a"]).toMatchObject({ source: "ego", target: "a", color: "#0000aa", directed: false, faint: false });
    expect(by["SameGroup:ego:a"]!.size).toBeGreaterThan(by["SameGroup:ego:b"]!.size);
    expect(by["LordOf:l:ego"]).toMatchObject({ color: "#aa0000", directed: true });
    expect(by["SameGroup:a:c"]!.faint).toBe(true);
  });

  it("draws the nodes of a graph of many smaller, so that they do not cover each other", () => {
    const star = (count: number) =>
      network(
        [node("ego", 0), ...Array.from({ length: count }, (_, index) => node(`n${index}`, 1))],
        Array.from({ length: count }, (_, index) => edge("ego", `n${index}`)),
      );
    const few = drawn(star(20), colours).nodes[1]!.size;
    const many = drawn(star(600), colours).nodes[1]!.size;
    const most = drawn(star(5000), colours).nodes[1]!.size;
    expect(many).toBeLessThan(few);
    // (and never to nothing)
    expect(most).toBeCloseTo(few * 0.45);
  });

  it("has a node with no label by its class, never its id, and never a width past the widest", () => {
    const data = drawn(
      network([node("ego", 0, { label: null }), node("a", 1)], [edge("ego", "a", { weight: 100000 })]),
      colours,
    );
    expect(data.nodes[0]!.label).toBe("Person");
    // (the page gives the reader's words for it: core's `useItemName`)
    const named = drawn(
      network([node("ego", 0, { label: null }), node("a", 1)], []),
      colours,
      new Map(),
      (shown) => shown.label || `the ${shown.type}`,
    );
    expect(named.nodes.map((each) => each.label)).toEqual(["the Person", data.nodes[1]!.label]);
    expect(data.edges[0]!.size).toBe(6);
  });

  it("takes an edge with no status as it is", () => {
    expect(isFaint(edge("a", "b", { status: null }))).toBe(false);
    expect(isFaint(edge("a", "b", { status: "contested" }))).toBe(true);
  });
});

describe("the list", () => {
  it("is the nodes but the item, by hop, each with the kinds of its edges here in the view's order", () => {
    const hops = byHop(small());
    expect(hops.map((group) => group.hop)).toEqual([1, 2]);
    expect(hops[0]!.nodes.map((row) => row.node.id)).toEqual(["a", "b", "l"]);
    expect(hops[0]!.nodes.map((row) => row.kinds)).toEqual([["SameGroup"], ["SameGroup"], ["LordOf"]]);
    expect(hops[0]!.nodes.map((row) => row.edges)).toEqual([3, 2, 1]);
    expect(hops[1]!.nodes.map((row) => row.node.id)).toEqual(["c"]);
    expect(byHop(network([node("ego", 0)], []))).toEqual([]);
  });

  it("of a node's edges has the node at each one's other end, the nearest to the item first", () => {
    const rows = edgesOf(small(), "a");
    expect(rows.map((row) => [row.other.id, row.edge.id])).toEqual([
      ["ego", "SameGroup:ego:a"],
      ["b", "SameGroup:a:b"],
      ["c", "SameGroup:a:c"],
    ]);
    expect(edgesOf(small(), "nobody")).toEqual([]);
  });
});

describe("a node's own network added to the graph", () => {
  // The graph: ego - a, ego - b, a - c (c two away, not asked). a's own network: a - ego, a - c, a - x, c - x.
  const base = () =>
    network(
      [node("ego", 0, { degree: 2 }), node("a", 1, { degree: 3 }), node("b", 1, { degree: 1 }), node("c", 2)],
      [edge("ego", "a"), edge("ego", "b"), edge("a", "c")],
    );
  const ofA = () =>
    network(
      [node("a", 0, { degree: 3 }), node("c", 1, { degree: 2 }), node("ego", 1, { degree: 2 }), node("x", 1, { degree: 3 })],
      [edge("ego", "a"), edge("a", "c"), edge("a", "x"), edge("c", "x")],
      { ego: "a", hops: 1 },
    );
  // (x's own: x - a, x - c, x - y)
  const ofX = () =>
    network(
      [node("x", 0, { degree: 3 }), node("a", 1, { degree: 3 }), node("c", 1, { degree: 2 }), node("y", 1, { degree: 1 })],
      [edge("a", "x"), edge("c", "x"), edge("x", "y")],
      { ego: "x", hops: 1 },
    );

  it("has the nodes and edges of both, each once, and what was added is a step beyond its node", () => {
    const found = merged(base(), [{ id: "a", network: ofA() }]);
    expect(found.opened).toEqual(["a"]);
    expect(found.network.nodes.map((one) => [one.id, one.hop])).toEqual([["ego", 0], ["a", 1], ["b", 1], ["c", 2], ["x", 2]]);
    expect(found.network.edges.map((one) => one.id).sort()).toEqual(
      ["SameGroup:a:c", "SameGroup:a:x", "SameGroup:c:x", "SameGroup:ego:a", "SameGroup:ego:b"].sort(),
    );
    // (what the added network knows of a node of the graph, the graph now knows: c was not asked before)
    expect(found.network.nodes.find((one) => one.id === "c")!.degree).toBe(2);
    expect(found.network.ego).toBe("ego");
    expect(found.cut).toEqual([]);
  });

  it("adds a network from a node that was itself added, in any order, and drops it with the one it hung from", () => {
    const both = merged(base(), [{ id: "x", network: ofX() }, { id: "a", network: ofA() }]);
    expect(both.opened).toEqual(["a", "x"]);
    expect(both.network.nodes.find((one) => one.id === "y")!.hop).toBe(3);
    // (a taken out: x is no node of the graph, so its network is not added)
    const without = merged(base(), [{ id: "x", network: ofX() }]);
    expect(without.opened).toEqual([]);
    expect(without.network.nodes.map((one) => one.id)).toEqual(["ego", "a", "b", "c"]);
  });

  it("never adds the item's own, nor one twice, and says which were cut", () => {
    const cut = { ...ofA(), cut: { neighbours: { shown: 3, of: 9 }, nodes: null, edges: null } };
    const found = merged(base(), [
      { id: "ego", network: base() },
      { id: "a", network: cut },
      { id: "a", network: ofA() },
    ]);
    expect(found.opened).toEqual(["a"]);
    expect(found.cut).toEqual(["a"]);
  });

  it("a node added is as far as the shortest way to it", () => {
    // (b's own network has x too: x is two away by b, whichever was opened first)
    const ofB = network([node("b", 0), node("x", 1), node("ego", 1)], [edge("ego", "b"), edge("b", "x")], { ego: "b" });
    const deep = merged(base(), [{ id: "a", network: ofA() }, { id: "x", network: ofX() }, { id: "b", network: ofB }]);
    expect(deep.network.nodes.find((one) => one.id === "x")!.hop).toBe(2);
    expect(deep.network.nodes.find((one) => one.id === "y")!.hop).toBe(3);
  });

  it("without the item itself: its neighbours and the edges among them, one with no other edge still there", () => {
    const found = withoutEgo(merged(base(), [{ id: "a", network: ofA() }]).network);
    expect(found.nodes.map((one) => [one.id, one.hop])).toEqual([["a", 1], ["b", 1], ["c", 2], ["x", 2]]);
    expect(found.edges.map((one) => one.id).sort()).toEqual(["SameGroup:a:c", "SameGroup:a:x", "SameGroup:c:x"]);
    expect(found.ego).toBe("ego");
    // (drawn: every node has a place; in the list b, which had an edge to the item alone, has none)
    const shown = drawn(found, { node: () => "#000", kind: () => "#000" });
    expect(shown.nodes.map((one) => one.id)).toEqual(["a", "b", "c", "x"]);
    expect(shown.nodes.every((one) => Number.isFinite(one.x) && Number.isFinite(one.y) && !one.ego)).toBe(true);
    expect(byHop(found).map((group) => group.nodes.map((row) => [row.node.id, row.edges]))).toEqual([
      [["a", 2], ["b", 0]],
      [["c", 2], ["x", 2]],
    ]);
  });

  it("reads the ids an address names, each once", () => {
    expect(openedOf(undefined)).toEqual([]);
    expect(openedOf(" a, b ,a,,")).toEqual(["a", "b"]);
  });

  it("marks with a plus what may have more, with a minus what was opened, and never the item itself", () => {
    const found = merged(base(), [{ id: "a", network: ofA() }]);
    expect(shownNeighbours(found.network).get("a")).toBe(3);
    const marks = marksOf(found.network, found.opened, () => true);
    // (b is known to be connected to one, which is shown; c to two, both shown; x to three, of which two are)
    expect([...marks]).toEqual([["a", MINUS], ["x", PLUS]]);
    // (before: a's three are not all shown; c, of the last hop, is not known, and has no sign until it is)
    expect([...marksOf(base(), [], () => true)]).toEqual([["a", PLUS]]);
    // (its degree read after the graph: two, of which one is shown; or one, the one shown)
    expect([...marksOf(withDegrees(base(), { c: 2, a: 99 }), [], () => true)]).toEqual([["a", PLUS], ["c", PLUS]]);
    expect([...marksOf(withDegrees(base(), { c: 1 }), [], () => true)]).toEqual([["a", PLUS]]);
    expect(withDegrees(base(), { c: 2, a: 99 }).nodes.map((one) => one.degree)).toEqual([2, 3, 1, 2]);
    expect(withDegrees(base(), undefined)).toEqual(base());
    // (the degrees could not be read: what is not known may have more)
    expect([...marksOf(base(), [], () => true, true)]).toEqual([["a", PLUS], ["c", PLUS]]);
    // (a type with no such view cannot be opened)
    expect([...marksOf(base(), [], () => false, true)]).toEqual([]);
    const marked = drawn(found.network, { node: () => "#000", kind: () => "#000" }, marks);
    expect(marked.nodes.map((one) => one.mark)).toEqual([0, 2, 0, 0, 1]);
  });

  it("starts new nodes beside the drawn node that leads to them, on its far side from the item", () => {
    const kept = new Map([["ego", { x: 0, y: 0 }], ["a", { x: 100, y: 0 }], ["b", { x: -100, y: 0 }]]);
    const places = placesBeside(kept, ["x", "y", "lone"], [edge("a", "x"), edge("a", "y"), edge("x", "y")], "ego");
    expect([...places.keys()]).toEqual(["x", "y"]);
    for (const place of places.values()) {
      expect(place.x).toBeGreaterThan(100);
      expect(Math.hypot(place.x - 100, place.y)).toBeLessThan(40);
    }
    expect(places.get("x")).not.toEqual(places.get("y"));
    expect(placesBeside(new Map(), ["x"], [edge("a", "x")], "ego").size).toBe(0);
  });
});
