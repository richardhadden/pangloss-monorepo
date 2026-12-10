import { createMemo, createSignal, For, lazy, Show } from "solid-js";
import {
  ApiError,
  buttonClass,
  itemHref,
  readableTime,
  SectionBar,
  useApi,
  useComponent,
  useDegreeName,
  useItemName,
  useSessionKey,
  userIsLoggedIn,
  useTranslations,
} from "@pangloss/interface-core";
import type { ItemSectionProps } from "@pangloss/interface-core";
import {
  citingStatement,
  expectedBy,
  factClassName,
  getExpectations,
  HOW_DEFEATED_WORDS,
  HOW_EXPECTED,
  isGuards,
  reasonWords,
  ruleWords,
  stepOf,
  takingProposal,
} from "../expectations";
import type { Cited, Expectation, Expectations, Proposal, Reason } from "../expectations";

// (core's form, loaded only when "+" is pressed: never by a page someone logged out reads)
const NewEntityDialog = lazy(() => import("./NewExpectationDialog"));

/** Text of the frame (not content) */
const frame = "shrink-0 text-xs font-semibold text-slate-500 uppercase select-none";
const quiet = "text-sm text-slate-500";

/** A step of the five as a scale: five cells, those up to it filled, and its word (as a space's degree is said).
 *  Slate only: a colour would say something the step does not */
export function Scale(props: { how: Expectation["howExpected"] }) {
  const { t } = useTranslations();
  const degreeName = useDegreeName();
  const step = () => stepOf(props.how);
  const words = () => degreeName(props.how);
  return (
    <span class="flex items-center gap-2" data-testid="expectation-how" data-how={props.how}>
      <span
        class="flex gap-px"
        role="meter"
        aria-valuemin={1}
        aria-valuemax={HOW_EXPECTED.length}
        aria-valuenow={step()}
        aria-valuetext={words()}
        aria-label={t("expectation_how_label", "How expected")}
      >
        <For each={[...HOW_EXPECTED]}>
          {(_, index) => (
            <span class={["block h-2 w-4", { "bg-slate-600": index() < step(), "bg-slate-200": index() >= step() }]} />
          )}
        </For>
      </span>
      <span class="text-sm font-semibold text-slate-800">{words()}</span>
    </span>
  );
}

/** A statement an expectation rests on: its chip (with the mark of what its path says of it), or, where the reader
 *  may not see it or it is gone, that it is so */
export function Ground(props: { cited: Cited }) {
  const ReferenceChip = useComponent("ReferenceChip");
  const { t } = useTranslations();
  const nameOf = useItemName();
  // (a reference: only its class and label are the item's; `state` and `path` are the route's, not fields to read)
  const name = () => nameOf({ type: props.cited.type, label: props.cited.label });
  return (
    <span class="flex items-center gap-2" data-testid="expectation-ground" data-id={props.cited.id} data-state={props.cited.state}>
      <Show
        when={props.cited.state === "there"}
        fallback={
          <Show
            when={props.cited.state === "hidden"}
            fallback={<ReferenceChip type={props.cited.type} label={name()} />}
          >
            <span class="text-sm text-slate-600 italic">
              {t("expectation_hidden", "Something in a document that is not yet published")}
            </span>
          </Show>
        }
      >
        <ReferenceChip
          type={props.cited.type}
          label={name()}
          href={itemHref(props.cited)}
          path={props.cited.path}
        />
      </Show>
      <Show when={props.cited.changedSinceCited}>
        <span class="text-xs text-amber-800" data-testid="expectation-ground-changed">
          {t("expectation_ground_changed", "changed since cited")}
        </span>
      </Show>
    </span>
  );
}

/** One expectation: its chip (to its own page, where it is edited), the step, how it failed, who and when; the
 *  notices; the note; what it rests on, as chips */
function Row(props: { expectation: Expectation }) {
  const ReferenceChip = useComponent("ReferenceChip");
  const { t, language } = useTranslations();
  const nameOf = useItemName();
  const x = () => props.expectation;
  return (
    <li
      class="flex flex-col gap-2 border-t-[0.5px] border-slate-300 py-3 first:border-t-0 first:pt-0"
      data-testid="expectation"
      data-id={x().id}
    >
      <div class="flex flex-wrap items-center gap-x-4 gap-y-2">
        <ReferenceChip type={x().type} label={nameOf(x())} href={itemHref(x())} />
        <Scale how={x().howExpected} />
        <span class="text-sm text-slate-700" data-testid="expectation-defeated" data-how={x().howDefeated}>
          {t(...HOW_DEFEATED_WORDS[x().howDefeated])}
        </span>
        <span class="text-xs text-slate-500">
          <Show when={x().createdBy.length > 0}>
            {t("expectation_by", "by")} {x().createdBy[0]!.username}{" "}
          </Show>
          <Show when={x().createdWhen}>{(when) => <span>{readableTime(when(), language())}</span>}</Show>
        </span>
      </div>
      <Show when={x().changedSinceCited || x().newEvidence}>
        <div class="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-amber-800">
          <Show when={x().changedSinceCited}>
            <span data-testid="expectation-changed">
              {t("expectation_changed", "What it cites has changed since it was judged")}
            </span>
          </Show>
          <Show when={x().newEvidence}>
            <span data-testid="expectation-new-evidence">
              {t("expectation_new_evidence", "New evidence since this was judged")}
            </span>
          </Show>
        </div>
      </Show>
      <Show when={x().note}>
        <p class="max-w-3xl text-sm whitespace-pre-line text-slate-700" data-testid="expectation-note">
          {x().note}
        </p>
      </Show>
      <Show when={x().grounds.length > 0}>
        <div class="flex flex-wrap items-center gap-2" data-testid="expectation-grounds">
          <span class={frame}>{t("expectation_rests_on", "Rests on")}</span>
          <For each={x().grounds}>{(cited) => <Ground cited={cited} />}</For>
        </div>
      </Show>
    </li>
  );
}

/** Why the guard proposes it, in words: the entity as a chip, what the ground rules out of it and the ground as a
 *  chip, and how sure that is ("[Hadrian I] nothing after [Hadrian dies]: this is later, by every reading of the
 *  dates") */
function GuardReasonLine(props: { reason: Reason; cited: Cited[] }) {
  const ReferenceChip = useComponent("ReferenceChip");
  const { t } = useTranslations();
  const nameOf = useItemName();
  const words = () => reasonWords(props.reason);
  const ground = () => props.cited.find((each) => each.id === props.reason.ground);
  const entity = () => props.reason.entity;
  return (
    <li
      class="flex flex-wrap items-center gap-2 text-sm text-slate-700"
      data-testid="expectation-reason"
      data-when={props.reason.when}
      data-certain={String(props.reason.certain)}
    >
      <ReferenceChip type={entity().type} label={nameOf(entity())} href={itemHref(entity())} />
      <span>{t(...words().rule)}</span>
      <Show when={ground()}>{(cited) => <Ground cited={cited()} />}</Show>
      <Show when={words().how}>{(how) => <span class="text-slate-500">{t(...how())}</span>}</Show>
    </li>
  );
}

/** Why a rule of the project proposes it, in words, with chips: a fact of a class marked as an expectation, its two
 *  ends and the statement it rests on ("[Ann] Expected with [The army] [Ann in the army]"); of authority, which way
 *  it runs ("…: ordered by someone with authority over the addressee"); a statement that defeats it ("[Ann] defeated
 *  by [Ann ill]"); and "uncertain" where the dates only may overlap, or the statement asked about has no date */
function RuleReasonLine(props: { reason: Reason; cited: Cited[] }) {
  const ReferenceChip = useComponent("ReferenceChip");
  const { t, modelName } = useTranslations();
  const nameOf = useItemName();
  const words = () => ruleWords(props.reason);
  const ground = () => props.cited.find((each) => each.id === props.reason.ground);
  const entity = () => props.reason.entity;
  const defeating = () => props.reason.when === "defeated_by";
  return (
    <li
      class="flex flex-wrap items-center gap-2 text-sm text-slate-700"
      data-testid="expectation-reason"
      data-when={props.reason.when}
      data-certain={String(props.reason.certain)}
      data-direction={props.reason.direction ?? undefined}
    >
      <ReferenceChip type={entity().type} label={nameOf(entity())} href={itemHref(entity())} />
      <Show
        when={!defeating()}
        fallback={<span data-testid="expectation-reason-defeated">{t("expectation_reason_defeated_by", "defeated by")}</span>}
      >
        <Show when={props.reason.factClass}>
          {(name) => <span data-testid="expectation-reason-class">{factClassName(modelName, name())}</span>}
        </Show>
        <Show when={props.reason.other}>
          {(other) => <ReferenceChip type={other().type} label={nameOf(other())} href={itemHref(other())} />}
        </Show>
      </Show>
      <Show when={ground()}>{(cited) => <Ground cited={cited()} />}</Show>
      <Show when={!defeating() && words().what}>{(what) => <span>{t(...what())}</span>}</Show>
      <Show when={words().how}>
        {(how) => (
          <span class="text-slate-500" data-testid="expectation-reason-uncertain">
            {t(...how())}
          </span>
        )}
      </Show>
    </li>
  );
}

/** Why it is proposed: a reason of the guard's, or of the project's rules */
export function ReasonLine(props: { reason: Reason; cited: Cited[] }) {
  return (
    <Show when={isGuards(props.reason)} fallback={<RuleReasonLine reason={props.reason} cited={props.cited} />}>
      <GuardReasonLine reason={props.reason} cited={props.cited} />
    </Show>
  );
}

/** What the data says of the statement, with nobody judging (the guard of feasibility, the project's rules):
 *  "Suggested", the step, how it failed where the data says, why (each reason, with what it rests on and what
 *  defeats it as chips), and, for someone who may judge it, a button that opens the form of a new expectation with
 *  the proposal filled in */
function Suggested(props: { proposal: Proposal; offer: boolean; onTake: () => void }) {
  const { t } = useTranslations();
  // (what the reasons name: what it rests on, and what defeats it)
  const cited = createMemo(() => [...props.proposal.grounds, ...(props.proposal.defeaters ?? [])]);
  return (
    <div class="mb-4 flex flex-col gap-2" data-testid="expectation-proposal" data-how={props.proposal.howExpected}>
      <div class="flex flex-wrap items-center gap-x-4 gap-y-2">
        <span class={frame}>{t("expectation_suggested", "Suggested")}</span>
        <Scale how={props.proposal.howExpected} />
        <Show when={props.proposal.howDefeated}>
          {(how) => (
            <span class="text-sm text-slate-700" data-testid="expectation-proposal-defeated" data-how={how()}>
              {t(...HOW_DEFEATED_WORDS[how()])}
            </span>
          )}
        </Show>
        <Show when={props.offer}>
          <button
            type="button"
            class={buttonClass()}
            aria-haspopup="dialog"
            data-testid="expectation-take"
            onClick={() => props.onTake()}
          >
            {t("expectation_take", "Judge as suggested")}
          </button>
        </Show>
      </div>
      <ul class="flex flex-col gap-1">
        <For each={props.proposal.reasons}>{(reason) => <ReasonLine reason={reason} cited={cited()} />}</For>
      </ul>
    </div>
  );
}

/** Null where the route has none of this statement (a 404: a statement the reader may not see, or no longer there) */
const orNone = (found: Promise<Expectations>): Promise<Expectations | null> =>
  found.catch((error: unknown) => {
    if (error instanceof ApiError && error.status === 404) return null;
    throw error;
  });

/** The answer, where there is a section to show of it: expectations, or a statement that may be judged */
const shown = (found: Expectations | null) =>
  found !== null && (found.expectable || found.expectations.length > 0) ? found : undefined;

/** Whether the reader may judge it here: logged in, the statement one that may be judged, and a class to judge it by */
const offered = (found: Expectations) => userIsLoggedIn() && found.expectable && found.classes.length > 0;

function Judged(props: { type: string; id: string }) {
  const api = useApi();
  const session = useSessionKey();
  const { t } = useTranslations();
  // (read again on login and logout, and after one is made here)
  const [version, setVersion] = createSignal(0);
  // (the form open: a new expectation, or one that takes what is proposed)
  const [making, setMaking] = createSignal<"new" | "proposed" | null>(null);
  const answer = createMemo(() => {
    session();
    version();
    return orNone(getExpectations(api, props.type, props.id));
  });
  return (
    // (a statement that is plainly asserted, of which no one has judged anything: nothing to say, nothing to offer)
    <Show when={shown(answer())}>
      {(found) => (
        <section data-testid="expectations-section">
          <SectionBar>{t("expectation_heading", "How expected was it?")}</SectionBar>
          <Show when={found().proposal}>
            {(proposal) => (
              <Suggested proposal={proposal()} offer={offered(found())} onTake={() => setMaking("proposed")} />
            )}
          </Show>
          <Show
            when={found().expectations.length > 0}
            fallback={
              <p class={quiet} data-testid="expectations-none">
                {t("expectation_none", "No one has judged how expected this was")}
              </p>
            }
          >
            <ul class="flex flex-col">
              <For each={found().expectations} keyed={(each) => each.id}>
                {(each) => <Row expectation={each()} />}
              </For>
            </ul>
          </Show>
          <Show when={offered(found())}>
            <div class="mt-4">
              <button
                type="button"
                class={buttonClass("add")}
                aria-haspopup="dialog"
                data-testid="expectation-add"
                onClick={() => setMaking("new")}
              >
                {t("expectation_add", "+ Judge how expected it was")}
              </button>
            </div>
          </Show>
          <Show when={making()}>
            {(kind) => (
              <NewEntityDialog
                types={found().classes}
                initial={() => {
                  const proposal = found().proposal;
                  return kind() === "proposed" && proposal
                    ? takingProposal(found().statement, proposal)
                    : citingStatement(found().statement);
                }}
                onClose={() => setMaking(null)}
                onCreated={() => {
                  setMaking(null);
                  setVersion((n) => n + 1);
                }}
              />
            )}
          </Show>
        </section>
      )}
    </Show>
  );
}

/**
 * "How expected was it?" (`itemSections.Expectations`), after the contents of a statement's page, where some class of
 * expectation of the project may cite its class (`extras.expectedBy`: no other is asked): each expectation people
 * made of it, newest first, with its step of the five, how it failed, who made it and when, its note, what it rests
 * on as chips, and the notices that what it cites has changed since ("changed since cited", the citations' mark) or
 * that what is proposed of the statement now is not what was proposed when it was judged ("new evidence"). Above
 * them, what the data proposes of it with nobody judging (the route's `proposal`: the guard of feasibility, the
 * project's rules of expectation and of authority): "Suggested", its step, how it failed where a statement defeats a
 * rule, each reason in words with the entities, what it rests on and what defeats it as chips, and "Judge as
 * suggested", which opens the form with the statement, the step, the grounds and how it failed filled in. For
 * someone logged in, where the statement may be judged (the route's `expectable`: its path denies or prescribes it),
 * "+" opens the form of a new expectation in a dialog (the type first, if several may cite it), its `statement` filled
 * with this one. A statement that is plainly asserted, which no one has judged, has no section. An expectation is edited on its own page, to which its chip links.
 *
 * It reads `GET /api/expectations/{type}/{id}` itself, directly in a memo, under the boundary `ItemSections` gives
 * every section; read again on login and logout (`useSessionKey`) and after one is made. A 404 (a statement the reader
 * may not see) is no section.
 */
export default function ExpectationsSection(props: ItemSectionProps) {
  const citing = createMemo(() => expectedBy(props.model).length > 0);
  return (
    <Show when={citing()}>
      <Judged type={props.type} id={props.id} />
    </Show>
  );
}
