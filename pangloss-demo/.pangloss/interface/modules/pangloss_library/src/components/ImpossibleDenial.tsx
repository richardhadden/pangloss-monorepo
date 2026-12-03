import { createMemo, For, Show } from "solid-js";
import {
  canEdit,
  useApi,
  useComponent,
  useModels,
  useSessionKey,
  userIsLoggedIn,
  useTranslations,
} from "@pangloss/interface-core";
import type { ItemSectionProps } from "@pangloss/interface-core";
import { getDenials, hasExpectations, isExpectation, itemHref } from "../expectations";
import type { Denial, Denials } from "../expectations";
import { Ground, ReasonLine } from "./ExpectationsSection";

/** One denial: the statement as a chip, and why it could not have happened: a person's judgement (the expectation as
 *  a chip), or the data's reasons in words with their chips */
function One(props: { denial: Denial }) {
  const ReferenceChip = useComponent("ReferenceChip");
  const { t, modelName } = useTranslations();
  const denial = () => props.denial;
  return (
    <li class="flex flex-col gap-1" data-testid="impossible-denial" data-id={denial().statement.id} data-judged={String(denial().judged)}>
      <div class="flex flex-wrap items-center gap-2">
        <span>{t("impossible_denial_denies", "This denies something that could not have happened anyway:")}</span>
        <span data-testid="impossible-denial-statement">
          <Ground cited={denial().statement} />
        </span>
      </div>
      <Show
        when={denial().expectation}
        fallback={
          <ul class="flex flex-col gap-1">
            <For each={denial().reasons}>{(reason) => <ReasonLine reason={reason} cited={denial().grounds} />}</For>
          </ul>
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
          class="mb-6 flex flex-col gap-2 rounded-xs border-[0.5px] border-yellow-600/50 bg-yellow-100 px-3 py-2 text-sm text-yellow-950"
          data-testid="impossible-denials"
        >
          <ul class="flex flex-col gap-3">
            <For each={found().denials} keyed={(each) => each.statement.id}>
              {(each) => <One denial={each()} />}
            </For>
          </ul>
          <p class="font-semibold" data-testid="impossible-denials-ask">
            {t("impossible_denial_ask", "Is it worth recording?")}
          </p>
        </div>
      )}
    </Show>
  );
}

/**
 * "Worth recording?" (`itemNotices.ImpossibleDenial`), above the contents of a document's page, for someone logged in
 * who may edit it, in a project with a class of expectation: the statements the document holds (itself, or in its
 * contents) that deny something whose positive was impossible, judged so by a person (the expectation as a chip) or,
 * with no judgement, so suggested (the guard of feasibility's reasons, with their chips). A prompt to whoever reviews
 * it, with no action of its own: it denies something that could not have happened anyway. Nothing where there is none.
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
