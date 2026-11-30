import { createMemo, createSignal, For, lazy, Show } from "solid-js";
import {
  ApiError,
  buttonClass,
  readableTime,
  SectionBar,
  useApi,
  useComponent,
  useDegreeName,
  useSessionKey,
  userIsLoggedIn,
  useTranslations,
} from "@pangloss/interface-core";
import type { ItemSectionProps } from "@pangloss/interface-core";
import {
  citingStatement,
  expectedBy,
  getExpectations,
  HOW_DEFEATED_WORDS,
  HOW_EXPECTED,
  itemHref,
  stepOf,
} from "../expectations";
import type { Cited, Expectation, Expectations } from "../expectations";

// (core's form, loaded only when "+" is pressed: never by a page someone logged out reads)
const NewEntityDialog = lazy(() => import("./NewExpectationDialog"));

/** Text of the frame (not content) */
const frame = "shrink-0 text-xs font-semibold text-slate-500 uppercase select-none";
const quiet = "text-sm text-slate-500";

/** A step of the five as a scale: five cells, those up to it filled, and its word (as a space's degree is said).
 *  Slate only: a colour would say something the step does not */
function Scale(props: { how: Expectation["howExpected"] }) {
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
function Ground(props: { cited: Cited }) {
  const ReferenceChip = useComponent("ReferenceChip");
  const { t, modelName } = useTranslations();
  return (
    <span class="flex items-center gap-2" data-testid="expectation-ground" data-id={props.cited.id} data-state={props.cited.state}>
      <Show
        when={props.cited.state === "there"}
        fallback={
          <Show
            when={props.cited.state === "hidden"}
            fallback={<ReferenceChip type={props.cited.type} label={props.cited.label ?? modelName(props.cited.type)} />}
          >
            <span class="text-sm text-slate-600 italic">
              {t("expectation_hidden", "Something in a document that is not yet published")}
            </span>
          </Show>
        }
      >
        <ReferenceChip
          type={props.cited.type}
          label={props.cited.label ?? modelName(props.cited.type)}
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
  const { t, language, modelName } = useTranslations();
  const x = () => props.expectation;
  return (
    <li
      class="flex flex-col gap-2 border-t-[0.5px] border-slate-300 py-3 first:border-t-0 first:pt-0"
      data-testid="expectation"
      data-id={x().id}
    >
      <div class="flex flex-wrap items-center gap-x-4 gap-y-2">
        <ReferenceChip type={x().type} label={x().label ?? modelName(x().type)} href={itemHref(x())} />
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

/** Null where the route has none of this statement (a 404: a statement the reader may not see, or no longer there) */
const orNone = (found: Promise<Expectations>): Promise<Expectations | null> =>
  found.catch((error: unknown) => {
    if (error instanceof ApiError && error.status === 404) return null;
    throw error;
  });

/** The answer, where there is a section to show of it: expectations, or a statement that may be judged */
const shown = (found: Expectations | null) =>
  found !== null && (found.expectable || found.expectations.length > 0) ? found : undefined;

function Judged(props: { type: string; id: string }) {
  const api = useApi();
  const session = useSessionKey();
  const { t } = useTranslations();
  // (read again on login and logout, and after one is made here)
  const [version, setVersion] = createSignal(0);
  const [making, setMaking] = createSignal(false);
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
          <Show when={userIsLoggedIn() && found().expectable && found().classes.length > 0}>
            <div class="mt-4">
              <button
                type="button"
                class={buttonClass("add")}
                aria-haspopup="dialog"
                data-testid="expectation-add"
                onClick={() => setMaking(true)}
              >
                {t("expectation_add", "+ Judge how expected it was")}
              </button>
            </div>
          </Show>
          <Show when={making()}>
            <NewEntityDialog
              types={found().classes}
              initial={() => citingStatement(found().statement)}
              onClose={() => setMaking(false)}
              onCreated={() => {
                setMaking(false);
                setVersion((n) => n + 1);
              }}
            />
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
 * that what is proposed of the statement now is not what was proposed when it was judged ("new evidence"). For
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
