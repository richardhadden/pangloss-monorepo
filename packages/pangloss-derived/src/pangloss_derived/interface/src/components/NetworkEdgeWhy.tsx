import { ApiError, useApi, useComponent, useTranslations, useItemName } from "@pangloss/interface-core";
import { createMemo, For, Show } from "solid-js";
import { isRef, Justifications, StatusMark } from "./DerivedSection";
import type { DerivedRef, FactStatus, Justification } from "./DerivedSection";

/**
 * What `pangloss_network` gives a component in its place `networkEdge` (declared here, as a module does not import
 * another's files): a line of a graph that is selected, its kind and the source the kind is of
 */
export interface NetworkEdgeProps {
  edge: { kind: string; count: number; status: string | null; ids: string[] };
  kind: { name: string; source: string };
}

/** A derived edge as `GET /api/derived/{Class}/{id}` sends it: its qualifiers, and why it is there */
interface Stored {
  id: string;
  status: FactStatus;
  qualifiers?: Record<string, DerivedRef | string | number | boolean | null>;
  justifications?: Justification[] | null;
}

const href = (ref: DerivedRef) => `/${ref.type}/${encodeURIComponent(ref.id)}`;

/** One stored edge of the line: what else it names (the group of two members), and the rules and documents it rests on */
function StoredEdge(props: { type: string; id: string }) {
  const nameOf = useItemName();
  const api = useApi();
  const ReferenceChip = useComponent("ReferenceChip");
  const { fieldName } = useTranslations();
  // (one the reader can no longer see, deleted since the graph was read: nothing)
  const stored = createMemo(() =>
    api
      .get<Stored>(`/derived/${encodeURIComponent(props.type)}/${encodeURIComponent(props.id)}`)
      .catch((error: unknown) => {
        if (error instanceof ApiError && error.status === 404) return null;
        throw error;
      }),
  );
  const qualifiers = () =>
    Object.entries(stored()?.qualifiers ?? {}).filter(([, value]) => value !== null && value !== undefined);
  return (
    <Show when={stored()}>
      {(fact) => (
        <li class="flex flex-col gap-1 border-t-[0.5px] border-slate-300 pt-3" data-testid="network-derived-edge">
          <span class="flex flex-wrap items-center gap-x-4 gap-y-1.5">
            <For each={qualifiers()}>
              {([name, value]) => (
                <span class="flex min-w-0 items-center gap-2">
                  <span class="text-xs font-semibold text-slate-500 uppercase select-none">
                    {fieldName(props.type, name)}
                  </span>
                  <Show when={isRef(value) && value} fallback={<span class="text-sm">{String(value)}</span>}>
                    {(ref) => (
                      <span class="flex min-w-0">
                        <ReferenceChip type={ref().type} label={nameOf(ref())} href={href(ref())} />
                      </span>
                    )}
                  </Show>
                </span>
              )}
            </For>
            <StatusMark status={fact().status} />
          </span>
          <Justifications type={props.type} justifications={fact().justifications ?? []} />
        </li>
      )}
    </Show>
  );
}

/**
 * In the panel of a selected line of a network graph (`pangloss_network`'s place `networkEdge`): for a line of
 * derived edges, each stored edge it stands for, with its qualifiers and the rules and documents it rests on, as the
 * section "Derived" of an item's page says them under "Why". Nothing for a line of another source.
 */
export default function NetworkEdgeWhy(props: NetworkEdgeProps) {
  const { t } = useTranslations();
  const more = () => props.edge.count - props.edge.ids.length;
  return (
    <Show when={props.kind.source === "derived"}>
      <ul class="flex flex-col gap-3" data-testid="network-derived-why">
        <For each={props.edge.ids}>{(id) => <StoredEdge type={props.edge.kind} id={id} />}</For>
      </ul>
      <Show when={more() > 0}>
        <p class="text-xs text-slate-500">{t("derived_more", "and {count} more", { count: more() })}</p>
      </Show>
    </Show>
  );
}
