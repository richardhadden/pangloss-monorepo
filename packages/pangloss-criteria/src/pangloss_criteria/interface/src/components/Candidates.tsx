import { Pager, useApi, useComponent, useTranslations, useItemName } from "@pangloss/interface-core";
import { createMemo, createSignal, For, Loading, Show } from "solid-js";
import type { JSX } from "@solidjs/web";
import { candidatesPage, hrefOf, SHOWN } from "../api";
import type { Candidate } from "../api";

/** How many candidates a page of the whole list has */
export const PAGE_SIZE = 25;

/**
 * Every linked candidate of a saved description, a page at a time, by label (`GET /api/criteria/{id}/candidates`):
 * chips; or, with `action`, a row for each: its chip, not a link, ending in what `action` draws (the "This is the
 * one" of resolving, a button of `chipActionClass`). `empty` is said when there are none
 */
export function CandidatePages(props: { id: string; action?: (candidate: Candidate) => JSX.Element; empty?: string }) {
  const nameOf = useItemName();
  const ReferenceChip = useComponent("ReferenceChip");
  const api = useApi();
  const { t } = useTranslations();
  const [page, setPage] = createSignal(1);
  const read = createMemo(() => candidatesPage(api, props.id, page(), PAGE_SIZE));
  const chip = (candidate: Candidate) => (
    <ReferenceChip type={candidate.type} label={nameOf(candidate)} href={hrefOf(candidate)} />
  );
  return (
    <div class="flex flex-col gap-3" data-testid="criteria-all-candidates">
      <Loading fallback={<p class="text-sm text-slate-500">{t("loading", "Loading…")}</p>}>
        <Show
          when={read().candidates.length > 0}
          fallback={
            <p class="text-sm text-slate-500" data-testid="criteria-no-candidates">
              {props.empty ?? t("criteria_no_candidates", "No candidates")}
            </p>
          }
        >
          <Show
            when={props.action}
            fallback={
              <div class="flex flex-wrap gap-2">
                <For each={read().candidates}>{(candidate) => chip(candidate)}</For>
              </div>
            }
          >
            {(action) => (
              <ul class="flex flex-col gap-2">
                <For each={read().candidates}>
                  {(candidate) => (
                    <li class="flex min-w-0" data-testid="criteria-candidate-row">
                      <ReferenceChip
                        type={candidate.type}
                        label={nameOf(candidate)}
                        actions={action()(candidate)}
                      />
                    </li>
                  )}
                </For>
              </ul>
            )}
          </Show>
        </Show>
        <Pager page={page()} pages={Math.max(1, Math.ceil(read().count / PAGE_SIZE))} onPage={setPage} />
      </Loading>
    </div>
  );
}

/**
 * The first candidates, each a chip, then what follows them (`after`: "and N more"); `faded`: they are the last found
 * of a description that is no longer evaluated
 */
export function CandidateChips(props: { candidates: Candidate[]; after?: JSX.Element; faded?: boolean }) {
  const nameOf = useItemName();
  const ReferenceChip = useComponent("ReferenceChip");
  return (
    <Show when={props.candidates.length > 0}>
      <div
        class={["flex flex-wrap items-center gap-2", { "opacity-60": !!props.faded }]}
        data-faded={props.faded ? "" : undefined}
        data-testid="criteria-candidates"
      >
        <For each={props.candidates.slice(0, SHOWN)}>
          {(candidate) => <ReferenceChip type={candidate.type} label={nameOf(candidate)} href={hrefOf(candidate)} />}
        </For>
        {props.after}
      </div>
    </Show>
  );
}

/**
 * Said where criteria are edited when a description with them would be `far` and not anchored (the preview's `reach`
 * and `anchored`): they go on through other items and name no entity to start from, so the server evaluates them in
 * full, against every candidate, after every write of a class they depend on (implementation_docs/matches-criteria.md,
 * "Choosing"). Nothing for any other
 */
export function FarWarning(props: { reach?: "local" | "far" | null; anchored?: boolean }) {
  const { t } = useTranslations();
  return (
    <Show when={props.reach === "far" && props.anchored === false}>
      <div
        role="note"
        class="flex flex-col gap-1 rounded-xs border-[0.5px] border-amber-700/60 bg-amber-100/70 p-3 text-sm text-slate-800"
        data-testid="criteria-far"
      >
        <p class="font-semibold">{t("criteria_far_title", "These criteria may be slow to keep up to date")}</p>
        <p class="text-slate-700">
          {t(
            "criteria_far_explained",
            "They reach through other items and name no entity to start from, so each time something they depend on is saved they are checked again against every possible candidate. Naming a particular entity in them narrows that.",
          )}
        </p>
      </div>
    </Show>
  );
}

/**
 * What a preview found, as the dialog and the closed card in a form say it: up to five chips and how many, or that
 * there are none yet, or that there are too many to link (then no chips: they would be the first of too many).
 * `note` follows the count ("not saved yet")
 */
export function PreviewResult(props: {
  count: number;
  tooBroad: boolean;
  candidates: Candidate[];
  /** How many a description links (a preview's `maxCandidates`): too broad, the count is said against it */
  cap?: number;
  note?: string;
  /** They are the last found of a description that is no longer evaluated */
  faded?: boolean;
}) {
  const { t } = useTranslations();
  const said = () => {
    if (props.tooBroad)
      return props.cap === undefined
        ? t("criteria_too_broad_preview", "Too broad: {count} found, more than are linked", { count: String(props.count) })
        : t("criteria_too_broad_cap", "Too broad: {count} found, more than the {cap} a description links", {
            count: String(props.count),
            cap: String(props.cap),
          });
    if (props.count === 0) return t("criteria_none_yet", "No candidates yet: it will update as data is added");
    return props.count === 1
      ? t("criteria_found_one", "1 candidate found")
      : t("criteria_found", "{count} candidates found", { count: String(props.count) });
  };
  return (
    <div class="flex flex-col gap-2" data-testid="criteria-preview">
      <Show when={!props.tooBroad}>
        <CandidateChips candidates={props.candidates} faded={props.faded} />
      </Show>
      <p class="text-xs text-slate-500" data-testid="criteria-count">
        {said()}
        <Show when={props.note}>
          {" · "}
          <span class="font-semibold text-slate-600">{props.note}</span>
        </Show>
      </p>
    </div>
  );
}
