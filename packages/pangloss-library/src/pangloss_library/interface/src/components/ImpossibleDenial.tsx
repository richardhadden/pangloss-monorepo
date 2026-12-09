import { createMemo, For, Show } from "solid-js";
import {
  canEdit,
  itemHref,
  useApi,
  useComponent,
  useModels,
  useSessionKey,
  userIsLoggedIn,
  useTranslations,
} from "@pangloss/interface-core";
import type { ItemSectionProps } from "@pangloss/interface-core";
import { getDenials, hasExpectations, isExpectation } from "../expectations";
import type { Denial, Denials } from "../expectations";
import { Ground, ReasonLine } from "./ExpectationsSection";

/** One denial: the statement as a chip, and under it, set in from a rule, why it could not have happened: a person's
 *  judgement (the expectation as a chip), or the data's reasons in words with their chips */
function One(props: { denial: Denial }) {
  const ReferenceChip = useComponent("ReferenceChip");
  const { t, modelName } = useTranslations();
  const denial = () => props.denial;
  return (
    <li
      class="flex flex-col gap-3 border-t border-yellow-600/30 py-4 last:pb-1"
      data-testid="impossible-denial"
      data-id={denial().statement.id}
      data-judged={String(denial().judged)}
    >
      <span data-testid="impossible-denial-statement">
        <Ground cited={denial().statement} />
      </span>
      <div class="ml-1 flex flex-col gap-2 border-l-2 border-yellow-600/40 pl-4">
        <Show
          when={denial().expectation}
          fallback={
            <>
              <span class="text-xs font-semibold tracking-wide text-yellow-900/80 uppercase">
                {t("impossible_denial_because", "Impossible because")}
              </span>
              <ul class="flex flex-col gap-2">
                <For each={denial().reasons}>{(reason) => <ReasonLine reason={reason} cited={denial().grounds} />}</For>
              </ul>
            </>
          }
        >
          {(expectation) => (
            <div class="flex flex-wrap items-center gap-2" data-testid="impossible-denial-judged">
              <span>{t("impossible_denial_judged", "judged impossible in")}</span>
              <ReferenceChip
                type={expectation().type}
                label={expectation().label ?? modelName(expectation().type)}
                href={itemHref(expectation())}
              />
            </div>
          )}
        </Show>
      </div>
    </li>
  );
}

/** The answer, where there is something to show of it */
const withDenials = (found: Denials | null) => (found !== null && found.denials.length > 0 ? found : undefined);

function Notice(props: { id: string }) {
  const api = useApi();
  const session = useSessionKey();
  const { t } = useTranslations();
  const answer = createMemo(() => {
    session();
    // (a help on the page: if it cannot be read, the page is shown without)
    return getDenials(api, props.id).catch(() => null);
  });
  return (
    <Show when={withDenials(answer())}>
      {(found) => (
        <div
          role="status"
          class="mb-6 flex flex-col rounded-xs border-[0.5px] border-yellow-600/50 bg-yellow-100 px-4 pt-3 pb-2 text-sm text-yellow-950"
          data-testid="impossible-denials"
        >
          <p class="mb-3 font-semibold" data-testid="impossible-denials-heading">
            {t("impossible_denial_heading", "This document denies what could not have happened anyway")}
          </p>
          <ul class="flex flex-col">
            <For each={found().denials} keyed={(each) => each.statement.id}>
              {(each) => <One denial={each()} />}
            </For>
          </ul>
        </div>
      )}
    </Show>
  );
}

/**
 * The notice of denials of the impossible (`itemNotices.ImpossibleDenial`), above the contents of a document's page, for someone logged in
 * who may edit it, in a project with a class of expectation: the statements the document holds (itself, or in its
 * contents) that deny something whose positive was impossible, judged so by a person (the expectation as a chip) or,
 * with no judgement, so suggested (the guard of feasibility's reasons, with their chips). A prompt to whoever reviews
 * it, with no action of its own: a heading, then each denial under a rule of its own. Nothing where there is none.
 *
 * It reads `GET /api/impossible-denials/{id}` itself, under the boundary `ItemSections` gives every notice.
 */
export default function ImpossibleDenial(props: ItemSectionProps) {
  const definitions = useModels();
  const asked = createMemo(
    () =>
      props.model.kind === "Document" &&
      !isExpectation(props.model) &&
      userIsLoggedIn() &&
      canEdit(definitions, props.type) &&
      hasExpectations(definitions),
  );
  return (
    <Show when={asked()}>
      <Notice id={props.id} />
    </Show>
  );
}
