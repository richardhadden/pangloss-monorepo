import {
  ApiError,
  barIconButtonClass,
  buttonClass,
  chipActionClass,
  CloseIcon,
  ConsoleButton,
  createInBrowser,
  firstParam,
  getModel,
  itemHref,
  MenuSelect,
  NotFound,
  PageFrame,
  PageTitle,
  sectionBarCaptionClass,
  segmentClass,
  segmentedClass,
  Spinner,
  useApi,
  useComponent,
  useModels,
  useModules,
  useSessionKey,
  useTranslations,
  useItemName,
} from "@pangloss/interface-core";
import type { RouteProps } from "@solidjs/router";
import { useSearchParams } from "@solidjs/router";
import { createEffect, createMemo, createSignal, Errored, For, isPending, Loading, Show } from "solid-js";
import type { JSX } from "@solidjs/web";
import type { Component } from "solid-js";
import { getDegrees, getNetwork } from "../api";
import type { Cut, Network, NetworkEdge, NetworkEdgeProps, NetworkKind, NetworkNode } from "../api";
import {
  EGO_COLOUR,
  MINUS,
  PLUS,
  askedOf,
  byHop,
  drawn,
  edgesOf,
  isFaint,
  kindColours,
  kindWords,
  marksOf,
  merged,
  networkHref,
  nodeColour,
  openedOf,
  toggledKinds,
  viewsOf,
  withDegrees,
  withoutEgo,
} from "../network";
import type { Added, ListedNode, Mark, NetworkView } from "../network";
import type { Focus } from "../sigma";
import { NetworkGraph } from "./NetworkGraph";
import type { Loader } from "./NetworkGraph";
import { NetworkIcon } from "./NetworkLink";

const quiet = "text-sm text-slate-500";
const caption = "text-xs font-semibold text-slate-500 uppercase select-none";
// (how many of a hop the list shows before it is asked for all)
const LISTED = 60;
const OTHER = "#94a3b8";

/** A view's name: its translation (`network_view_<name>`), or its own name in words */
function useViewName() {
  const { t } = useTranslations();
  return (name: string) => {
    const words = name.replace(/[-_]+/g, " ");
    return t(`network_view_${name.replace(/-/g, "_")}`, words.charAt(0).toUpperCase() + words.slice(1));
  };
}

function useHopWords() {
  const { t } = useTranslations();
  return (hop: number) =>
    hop === 1
      ? t("network_hop_1", "One step away")
      : hop === 2
        ? t("network_hop_2", "Two steps away")
        : hop === 3
          ? t("network_hop_3", "Three steps away")
          : t("network_hop_n", "{count} steps away", { count: hop });
}

/** The line of a kind of edge, in its colour, with an arrowhead where its edges have a direction */
function KindLine(props: { colour: string; directed: boolean }) {
  return (
    <svg viewBox="0 0 22 10" class="h-2.5 w-[22px] shrink-0 select-none" aria-hidden="true">
      <path d={props.directed ? "M1 5h15" : "M1 5h20"} fill="none" stroke={props.colour} stroke-width="2.5" />
      <Show when={props.directed}>
        <path d="M14 1l7 4-7 4z" fill={props.colour} />
      </Show>
    </svg>
  );
}

/** A caption and the menu it says the meaning of, in the page's bar */
function Captioned(props: { caption: string; children: JSX.Element }) {
  return (
    <div class="flex items-center gap-2">
      <span class={sectionBarCaptionClass}>{props.caption}</span>
      {props.children}
    </div>
  );
}

/** What a limit left out, in words */
function CutNotice(props: { cut: Network["cut"]; opened: number }) {
  const { t } = useTranslations();
  const said = (cut: Cut | null, slot: string, words: string) =>
    cut ? [t(slot, words, { shown: cut.shown, of: cut.of })] : [];
  const lines = () => [
    ...said(props.cut.neighbours, "network_cut_neighbours", "{shown} of the {of} one step away are shown: those with the strongest ties."),
    ...said(props.cut.nodes, "network_cut_nodes", "{shown} of {of} found are shown: those with the strongest ties."),
    ...said(props.cut.edges, "network_cut_edges", "{shown} of {of} connections are shown: the nearest, then the strongest."),
    ...(props.opened > 0
      ? [
          t(
            "network_cut_opened",
            "Of {count} that were opened, not every connection was added: those with the strongest ties.",
            { count: props.opened },
          ),
        ]
      : []),
  ];
  return (
    <Show when={lines().length > 0}>
      <ul class="mb-3 flex flex-col gap-0.5 text-sm text-amber-800" data-testid="network-cut">
        <For each={lines()}>{(line) => <li>{line}</li>}</For>
      </ul>
    </Show>
  );
}

/** The components other modules give for the place `networkEdge`: each shows what it knows of an edge of its own */
function EdgeParts(props: NetworkEdgeProps) {
  const parts = useModules().slot("networkEdge") as Component<NetworkEdgeProps>[];
  return (
    <For each={parts}>
      {(Part) => (
        <Errored
          fallback={(error) => {
            // (so that a module's author sees why there is nothing)
            console.error("A part of an interface module in the place networkEdge failed:", error());
            return null;
          }}
        >
          <Loading fallback={null}>
            <Part edge={props.edge} kind={props.kind} source={props.source} target={props.target} />
          </Loading>
        </Errored>
      )}
    </For>
  );
}

/** Beside the graph: what is selected. A node with its edges here, or an edge with its two ends and why it is there */
function Panel(props: {
  network: Network;
  focus: Focus;
  colours: Record<string, string>;
  asked: { view?: string };
  marks: ReadonlyMap<string, Mark>;
  onSelect: (focus: Focus) => void;
  onToggle: (node: string) => void;
}) {
  const nameOf = useItemName();
  const { t, modelName } = useTranslations();
  const definitions = useModels();
  const ReferenceChip = useComponent("ReferenceChip");
  const hopWords = useHopWords();
  const nodes = createMemo(() => new Map(props.network.nodes.map((node) => [node.id, node])));
  const node = () => (props.focus && "node" in props.focus ? nodes().get(props.focus.node) : undefined);
  const edge = () => {
    const focus = props.focus;
    return focus && "edge" in focus ? props.network.edges.find((one) => one.id === focus.edge) : undefined;
  };
  const kindOf = (name: string): NetworkKind =>
    props.network.available.find((kind) => kind.name === name) ?? { name, directed: true, source: "" };
  const chip = (shown: NetworkNode) => (
    <ReferenceChip type={shown.type} label={nameOf(shown)} href={itemHref(shown)} />
  );
  const glyph = (line: NetworkEdge, from: string) => (line.directed ? (line.source === from ? "→" : "←") : "—");
  return (
    <aside
      class="flex max-h-[70vh] min-h-96 min-w-0 flex-col rounded-xs border-[0.5px] border-slate-400/70 bg-white"
      data-testid="network-panel"
    >
      <div class="flex h-9 shrink-0 items-center border-b-[0.5px] border-slate-400/70 bg-slate-100 pl-3">
        <h2 class="text-xs font-semibold tracking-wide text-slate-700 uppercase">
          <Show when={node()} fallback={t("network_selected_edge", "Connection")}>
            {t("network_selected_node", "Selected")}
          </Show>
        </h2>
        <button
          type="button"
          class={`${barIconButtonClass} ml-auto`}
          aria-label={t("network_panel_close", "Close")}
          title={t("network_panel_close", "Close")}
          onClick={() => props.onSelect(null)}
        >
          <CloseIcon />
        </button>
      </div>
      <div class="flex min-h-0 flex-col gap-3 overflow-y-auto p-3">
        <Show when={node()}>
          {(shown) => (
            <>
              <div class="flex min-w-0">{chip(shown())}</div>
              <p class={quiet}>
                <Show when={shown().hop > 0} fallback={t("network_ego", "The network is drawn from here")}>
                  {hopWords(shown().hop)}
                </Show>
                <Show when={shown().degree !== null && shown().degree! > edgesOf(props.network, shown().id).length}>
                  {" · "}
                  <span data-testid="network-degree">
                    {t("network_degree", "{count} connected in all", { count: shown().degree! })}
                  </span>
                </Show>
              </p>
              <Show when={shown().hop > 0 && viewsOf(getModel(definitions, shown().type)).length > 0}>
                <a
                  class={`${buttonClass("ordinary")} self-start`}
                  href={networkHref(shown().type, shown().id, props.asked)}
                  data-testid="network-centre"
                >
                  <NetworkIcon class="size-3.5 stroke-2" />
                  {t("network_centre", "Centre the network here")}
                </a>
              </Show>
              <Show when={props.marks.get(shown().id)}>
                {(mark) => (
                  <button
                    type="button"
                    class={`${buttonClass("ordinary")} self-start`}
                    data-testid="network-toggle"
                    data-open={mark() === MINUS ? "true" : "false"}
                    onClick={() => props.onToggle(shown().id)}
                  >
                    <svg viewBox="0 0 24 24" class="size-3.5 select-none fill-none stroke-current stroke-2" stroke-linecap="square" aria-hidden="true">
                      <path d={mark() === PLUS ? "M12 5v14M5 12h14" : "M5 12h14"} />
                    </svg>
                    <Show when={mark() === PLUS} fallback={t("network_close", "Remove the connections added from here")}>
                      {t("network_open", "Add the connections from here")}
                    </Show>
                  </button>
                )}
              </Show>
              <ul class="flex flex-col gap-1.5 border-t-[0.5px] border-slate-300 pt-3">
                <For each={edgesOf(props.network, shown().id)}>
                  {(row) => (
                    <li class="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1" data-testid="network-panel-edge">
                      <button
                        type="button"
                        class="inline-flex shrink-0 cursor-pointer items-center gap-1.5 rounded-xs px-1 py-0.5 text-xs text-slate-700 select-none hover:bg-slate-200/70"
                        title={t("network_show_edge", "Show this connection")}
                        onClick={() => props.onSelect({ edge: row.edge.id })}
                      >
                        <KindLine colour={props.colours[row.edge.kind] ?? OTHER} directed={false} />
                        {kindWords(modelName, row.edge.kind)}
                        <span aria-hidden="true">{glyph(row.edge, shown().id)}</span>
                      </button>
                      <span class="flex min-w-0">{chip(row.other)}</span>
                    </li>
                  )}
                </For>
              </ul>
            </>
          )}
        </Show>
        <Show when={edge()}>
          {(shown) => (
            <Show when={nodes().get(shown().source) && nodes().get(shown().target)}>
              <p class="flex items-center gap-2 text-sm font-semibold text-slate-800" data-testid="network-edge-kind">
                <KindLine colour={props.colours[shown().kind] ?? OTHER} directed={shown().directed} />
                {kindWords(modelName, shown().kind)}
              </p>
              <div class="flex min-w-0 flex-wrap items-center gap-2">
                <span class="flex min-w-0">{chip(nodes().get(shown().source)!)}</span>
                <span class="text-slate-500 select-none" aria-hidden="true">
                  {glyph(shown(), shown().source)}
                </span>
                <span class="flex min-w-0">{chip(nodes().get(shown().target)!)}</span>
              </div>
              <Show when={shown().count > 1}>
                <p class={quiet} data-testid="network-edge-count">
                  {t("network_edge_count", "This line stands for {count} connections of the kind", { count: shown().count })}
                </p>
              </Show>
              <EdgeParts
                edge={shown()}
                kind={kindOf(shown().kind)}
                source={nodes().get(shown().source)!}
                target={nodes().get(shown().target)!}
              />
            </Show>
          )}
        </Show>
      </div>
    </aside>
  );
}

/** The nodes of one hop, as a list: each a chip, with the kinds of its edges here and a link to its own network */
function Hop(props: {
  hop: number;
  nodes: ListedNode[];
  asked: { view?: string };
  onSelect: (focus: Focus) => void;
}) {
  const nameOf = useItemName();
  const { t, modelName } = useTranslations();
  const definitions = useModels();
  const ReferenceChip = useComponent("ReferenceChip");
  const hopWords = useHopWords();
  const [all, setAll] = createSignal(false);
  const shown = () => (all() ? props.nodes : props.nodes.slice(0, LISTED));
  const hasNetwork = (type: string) => viewsOf(getModel(definitions, type)).length > 0;
  return (
    <section data-testid="network-hop" data-hop={props.hop}>
      <h3 class={`${caption} mb-2`}>
        {hopWords(props.hop)} <span class="font-normal">({props.nodes.length})</span>
      </h3>
      <ul class="flex flex-col gap-1.5">
        <For each={shown()} keyed={(row) => row.node.id}>
          {(row) => (
            <li class="flex max-w-full min-w-0 flex-wrap items-center gap-x-3 gap-y-1" data-testid="network-listed">
              <span class="flex max-w-full min-w-0">
                <ReferenceChip
                  type={row().node.type}
                  label={nameOf(row().node)}
                  href={itemHref(row().node)}
                  actions={
                    <>
                      <button
                        type="button"
                        class={chipActionClass}
                        title={t("network_select", "Show in the graph")}
                        aria-label={t("network_select", "Show in the graph")}
                        data-testid="network-select"
                        onClick={() => props.onSelect({ node: row().node.id })}
                      >
                        <svg viewBox="0 0 24 24" class="size-3.5 select-none fill-none stroke-current stroke-2" stroke-linecap="square" aria-hidden="true">
                          <circle cx="12" cy="12" r="6" />
                          <path d="M12 2v4M12 18v4M2 12h4M18 12h4" />
                        </svg>
                      </button>
                      <Show when={hasNetwork(row().node.type)}>
                        <a
                          class={chipActionClass}
                          href={networkHref(row().node.type, row().node.id, props.asked)}
                          title={t("network_centre", "Centre the network here")}
                          aria-label={t("network_centre", "Centre the network here")}
                          data-testid="network-recentre"
                        >
                          <NetworkIcon class="size-3.5 stroke-2" />
                        </a>
                      </Show>
                    </>
                  }
                />
              </span>
              <span class="text-xs text-slate-500">
                {row().kinds.map((kind) => kindWords(modelName, kind)).join(", ")}
              </span>
            </li>
          )}
        </For>
      </ul>
      <Show when={!all() && props.nodes.length > LISTED}>
        <button type="button" class={`${buttonClass("ordinary")} mt-3`} onClick={() => setAll(true)}>
          {t("network_list_all", "Show all {count}", { count: props.nodes.length })}
        </button>
      </Show>
    </section>
  );
}

/** The page of one item's network, once its class is known to have a view */
export function Loaded(props: { type: string; id: string; loader?: Loader }) {
  const nameOf = useItemName();
  const api = useApi();
  const session = useSessionKey();
  const inBrowser = createInBrowser();
  const definitions = useModels();
  const { t, modelName } = useTranslations();
  const viewName = useViewName();
  const Console = useComponent("Console");
  const ReferenceChip = useComponent("ReferenceChip");
  const [search, setSearch] = useSearchParams();
  const views = (): NetworkView[] => viewsOf(getModel(definitions, props.type));
  const asked = createMemo(() =>
    askedOf(views(), {
      view: firstParam(search.view),
      hops: firstParam(search.hops),
      kinds: firstParam(search.kinds),
    }),
  );
  // (the nodes whose own networks are added to the graph: opened by the button beside the selected node, or the panel's)
  const open = createMemo(() => openedOf(firstParam(search.open)).filter((id) => id !== props.id));
  // (each network is read once while the page is of one reader: opening one more does not read the rest again)
  let held: { reader: unknown; reads: Map<string, Promise<Network>> } | undefined;
  const once = (reader: unknown, id: string, asks: Parameters<typeof getNetwork>[3]): Promise<Network> => {
    if (!held || held.reader !== reader) held = { reader, reads: new Map() };
    const reads = held.reads;
    const key = JSON.stringify([id, asks]);
    if (!reads.has(key)) {
      const read = getNetwork(api, props.type, id, asks);
      reads.set(key, read);
      read.catch(() => reads.delete(key));
    }
    return reads.get(key)!;
  };
  // (read again on login and logout: what is unpublished is for someone logged in. The item's own network and
  // those added start together; one added that is not there, or not the reader's to see, is left out)
  const parts = createMemo(() => {
    const reader = session();
    const now = asked();
    const same = { view: now.view?.name, kinds: now.kinds };
    const added = open().map((id) =>
      once(reader, id, { ...same, hops: 1, ties: true }).then(
        (network): Added | null => ({ id, network }),
        (error: unknown) => {
          if (error instanceof ApiError && [404, 422].includes(error.status)) return null;
          throw error;
        },
      ),
    );
    return Promise.all([once(reader, props.id, { ...same, hops: now.hops }), Promise.all(added)]).then(
      ([base, found]) => ({ base, added: found.filter((one): one is Added => one !== null) }),
    );
  });
  // (how many each node of the last hop is connected to is not in the network: read after it, in the browser, so
  // that the page does not wait for it. Until it has come those nodes have no sign; if it cannot be read, each
  // has a plus, which may bring nothing)
  const [counted, setCounted] = createSignal<{ of: string; degrees?: Record<string, number>; failed?: boolean }>();
  const counting = createMemo(() => {
    const now = asked();
    return JSON.stringify([session(), props.type, props.id, now.view?.name, now.hops, now.kinds]);
  });
  createEffect(
    // (everything the read needs is said here: a prop read in the second function is not followed)
    () => ({
      of: counting(),
      now: asked(),
      type: props.type,
      id: props.id,
      unknown: parts().base.nodes.some((node) => node.degree === null),
    }),
    ({ of, now, type, id, unknown }) => {
      if (!unknown) return;
      getDegrees(api, type, id, { view: now.view?.name, hops: now.hops, kinds: now.kinds }).then(
        (found) => setCounted({ of, degrees: found.degrees }),
        (error: unknown) => {
          console.error("How many each node of the network is connected to could not be read:", error);
          setCounted({ of, failed: true });
        },
      );
    },
  );
  // (another view, number of steps, kinds, or networks opened (`?open=`) being read, the graph before still on show:
  // the graph and its list greyed, and said to be busy)
  const pending = () => isPending(parts);
  const degrees = () => (counted()?.of === counting() ? counted() : undefined);
  // (what is read is what the server writes into the page; the one graph of it is worked out on each side)
  const read = createMemo(() => {
    const base = withDegrees(parts().base, degrees()?.degrees);
    return { base, added: parts().added, ...merged(base, parts().added) };
  });
  const network = () => read().network;
  const canOpen = (type: string) =>
    viewsOf(getModel(definitions, type)).some((view) => view.name === network().view);
  const marks = createMemo(() => marksOf(network(), read().opened, canOpen, degrees()?.failed === true));
  // (a network taken out takes with it those that were opened from its own nodes)
  const toggle = (id: string) => {
    const now = read();
    const mark = marks().get(id);
    if (!mark) return;
    const next =
      mark === MINUS
        ? merged(now.base, now.added.filter((one) => one.id !== id)).opened
        : [...now.opened, id];
    setSearch({ open: next.length ? next.join(",") : undefined }, { replace: true });
  };
  // (the item itself left out of its own network, with its edges: what its neighbours are to each other. Only what
  // is shown changes: what is read, and which nodes have more than is shown, are as they were)
  const egoHidden = () => firstParam(search.ego) === "off";
  const shown = createMemo(() => (egoHidden() ? withoutEgo(network()) : network()));
  const colours = createMemo(() => kindColours(network().available));
  const data = createMemo(() =>
    drawn(
      shown(),
      {
        node: (type) => nodeColour(definitions, type),
        kind: (name) => colours()[name] ?? OTHER,
      },
      marks(),
      nameOf,
    ),
  );
  const ego = () => network().nodes.find((node) => node.hop === 0);
  // (what is selected, while the graph still has it)
  const [chosen, setChosen] = createSignal<Focus>(null);
  const focus = createMemo((): Focus => {
    const now = chosen();
    if (!now) return null;
    if ("node" in now) return shown().nodes.some((node) => node.id === now.node) ? now : null;
    return shown().edges.some((edge) => edge.id === now.edge) ? now : null;
  });
  // (chosen in the list, which is under the graph: the graph and its panel are brought back into sight)
  let graphBox: HTMLDivElement | undefined;
  const selectListed = (now: Focus) => {
    setChosen(now);
    graphBox?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  };
  const shownKinds = () => new Set(network().kinds.map((kind) => kind.name));
  const viewOptions = () => views().map((view) => ({ value: view.name, label: viewName(view.name) }));
  const hopOptions = () =>
    Array.from({ length: asked().view?.hops ?? 1 }, (_, index) => ({
      value: String(index + 1),
      label:
        index === 0
          ? t("network_hops_1", "1 step")
          : t("network_hops_n", "{count} steps", { count: index + 1 }),
    }));
  // (a link to another's network keeps the view, where it is not the default)
  const kept = () => ({ view: firstParam(search.view) });
  return (
    <Show when={ego()} fallback={<NotFound />}>
      {(item) => (
        <PageFrame>
          <PageTitle action={t("network_title", "Network")} type={item().type} label={item().label ?? undefined} />
          <Console type={item().type} label={item().label ?? undefined}>
            <ConsoleButton label={t("network_back", "Back to the item")} href={itemHref(item())}>
              <svg viewBox="0 0 24 24" class="size-5 select-none fill-none stroke-current stroke-[1.5]" stroke-linecap="square" aria-hidden="true">
                <path d="M15 6l-6 6 6 6" />
              </svg>
            </ConsoleButton>
          </Console>
          <div
            class="mb-4 flex min-h-10 flex-wrap items-center gap-x-6 gap-y-1.5 rounded-xs border-[0.5px] border-slate-400/70 bg-slate-200/70 px-4 py-1.5"
            data-testid="network-page"
          >
            <h1 class="flex min-w-0 items-center gap-3 text-sm font-semibold tracking-wide text-slate-700 uppercase">
              <span class="shrink-0">{t("network_heading", "Network of")}</span>
              <span class="flex min-w-0 font-normal tracking-normal normal-case">
                <ReferenceChip
                  type={item().type}
                  label={nameOf(item())}
                  href={itemHref(item())}
                />
              </span>
            </h1>
            <div class="ml-auto flex flex-wrap items-center gap-x-5 gap-y-1.5">
              <Show when={views().length > 1}>
                <Captioned caption={t("network_view_caption", "Showing")}>
                  <MenuSelect
                    label={t("network_view", "View")}
                    look="small"
                    options={viewOptions()}
                    value={network().view}
                    onChoose={(view) => setSearch({ view, hops: undefined, kinds: undefined, open: undefined })}
                  />
                </Captioned>
              </Show>
              <Show when={(asked().view?.hops ?? 1) > 1}>
                <Captioned caption={t("network_hops_caption", "As far as")}>
                  <MenuSelect
                    label={t("network_hops", "Steps")}
                    look="small"
                    options={hopOptions()}
                    value={String(network().hops)}
                    onChoose={(hops) => setSearch({ hops: Number(hops) < (asked().view?.hops ?? 1) ? hops : undefined })}
                  />
                </Captioned>
              </Show>
            </div>
          </div>
          <div class="mb-3 flex flex-wrap items-center gap-x-4 gap-y-2">
            <div class={segmentedClass} role="group" aria-label={t("network_kinds", "Kinds of connection")} data-testid="network-legend">
              <For each={network().available}>
                {(kind) => (
                  <button
                    type="button"
                    class={[segmentClass(false), "h-7", { "opacity-45": !shownKinds().has(kind.name) }]}
                    aria-pressed={shownKinds().has(kind.name) ? "true" : "false"}
                    title={
                      shownKinds().has(kind.name)
                        ? t("network_kind_hide", "Leave these out")
                        : t("network_kind_show", "Show these too")
                    }
                    data-testid="network-kind"
                    data-kind={kind.name}
                    onClick={() =>
                      setSearch({ kinds: toggledKinds(network().available, network().kinds, kind.name)?.join(",") })
                    }
                  >
                    <KindLine colour={colours()[kind.name] ?? OTHER} directed={kind.directed} />
                    {kindWords(modelName, kind.name)}
                  </button>
                )}
              </For>
            </div>
            <div class={segmentedClass}>
              <button
                type="button"
                class={[segmentClass(false), "h-7", { "opacity-45": egoHidden() }]}
                aria-pressed={egoHidden() ? "false" : "true"}
                title={
                  egoHidden()
                    ? t("network_ego_show", "Show it in its own network")
                    : t("network_ego_hide", "Leave it out of its own network")
                }
                data-testid="network-ego"
                onClick={() => setSearch({ ego: egoHidden() ? undefined : "off" }, { replace: true })}
              >
                <svg viewBox="0 0 10 10" class="size-2.5 shrink-0 select-none" aria-hidden="true">
                  <circle cx="5" cy="5" r="5" fill={EGO_COLOUR} />
                </svg>
                <span class="max-w-48 truncate">{item().label ?? t("network_ego_itself", "The item itself")}</span>
              </button>
            </div>
            <span class={quiet} data-testid="network-counts">
              {t("network_counts", "{nodes} shown, {edges} connections", {
                nodes: shown().nodes.length,
                edges: shown().edges.length,
              })}
            </span>
            <Show when={shown().edges.some(isFaint)}>
              <span class={quiet}>{t("network_faint", "A fainter line is not simply asserted.")}</span>
            </Show>
            <Show when={marks().size > 0}>
              <span class={quiet} data-testid="network-marks">
                {t("network_marks", "A + has more connections: select it to add them. A − has had its own added.")}
              </span>
            </Show>
          </div>
          <CutNotice cut={network().cut} opened={read().cut.length} />
          <div
            class={["transition-opacity", { "opacity-50": pending() }]}
            aria-busy={pending() ? "true" : undefined}
            data-testid="network-body"
          >
          <Show
            when={network().edges.length > 0}
            fallback={
              <p class={quiet} data-testid="network-none">
                {t("network_none", "No connections found.")}
              </p>
            }
          >
            <div ref={graphBox} class={["grid gap-3", { "lg:grid-cols-[minmax(0,1fr)_22rem]": focus() !== null }]}>
              <Show
                when={inBrowser()}
                fallback={
                  <div
                    class="flex h-[70vh] min-h-96 items-center justify-center rounded-xs border-[0.5px] border-slate-400/70 bg-white text-slate-500"
                    data-testid="network-graph"
                    data-state="waiting"
                  >
                    <Spinner class="size-5" />
                  </div>
                }
              >
                <NetworkGraph data={data()} selected={focus()} onSelect={setChosen} onToggle={toggle} loader={props.loader} />
              </Show>
              <Show when={focus()}>
                <Panel
                  network={shown()}
                  focus={focus()}
                  colours={colours()}
                  asked={kept()}
                  marks={marks()}
                  onSelect={setChosen}
                  onToggle={toggle}
                />
              </Show>
            </div>
            <div class="mt-10 flex flex-col gap-8" data-testid="network-list">
              <For each={byHop(shown())} keyed={(group) => group.hop}>
                {(group) => <Hop hop={group().hop} nodes={group().nodes} asked={kept()} onSelect={selectListed} />}
              </For>
            </div>
          </Show>
          </div>
        </PageFrame>
      )}
    </Show>
  );
}

/**
 * `/network/:type/:id` (the link "Network" in the console of an item's page): the item's ego network by a view of
 * its class, drawn with Sigma.js, and the same graph as a list under it (what the server renders, and what is read
 * where the graph cannot be drawn). The address says the view (`?view=`), fewer steps than the view's (`?hops=`) and
 * some of its kinds of connection (`?kinds=`); a click on a node or a line shows it beside the graph. A node with a
 * plus has more than is shown: selected, it has a button beside it (and one in its panel) that adds its own network, one step out with
 * the ties among those it finds, and it then has a minus, which takes it out again (`?open=`, the ids). A class with no
 * view, an item not there or not the reader's to see: the interface's ordinary not-found.
 * (implementation_docs/network.md, "The page")
 */
export default function NetworkPage(props: RouteProps<"/network/:type/:id">) {
  const definitions = useModels();
  const ErrorMessage = useComponent("ErrorMessage");
  const known = () => viewsOf(getModel(definitions, props.params.type)).length > 0;
  return (
    <Show when={known()} fallback={<NotFound />}>
      <Errored
        fallback={(error) => (
          <Show
            when={error() instanceof ApiError && [404, 422].includes((error() as ApiError).status)}
            fallback={
              <PageFrame>
                <ErrorMessage error={error()} />
              </PageFrame>
            }
          >
            <NotFound />
          </Show>
        )}
      >
        <Loading fallback={<PageFrame><p class="pt-2 text-slate-500"><Spinner class="size-5" /></p></PageFrame>}>
          <Show when={`${props.params.type}/${props.params.id}`} keyed>
            {(_item: string) => <Loaded type={props.params.type!} id={props.params.id!} />}
          </Show>
        </Loading>
      </Errored>
    </Show>
  );
}
