import { createMemo, For, Show } from "solid-js";
import {
  itemHref,
  SectionBar,
  useApi,
  useComponent,
  useItemName,
  useModels,
  useSessionKey,
  useTranslations,
} from "@pangloss/interface-core";
import type { ItemSectionProps } from "@pangloss/interface-core";
import { getAbsences, hasExpectations, JUDGED_WORDS } from "../expectations";
import type { Absence, Absences as AbsencesRead } from "../expectations";
import { Ground, Scale } from "./ExpectationsSection";

/** One absence: the statement (with the mark of what its path says), its step, whose the step is, and the other
 *  entities it names */
function Row(props: { absence: Absence }) {
  const ReferenceChip = useComponent("ReferenceChip");
  const { t } = useTranslations();
  const nameOf = useItemName();
  const absence = () => props.absence;
  return (
    <li
      class="flex flex-wrap items-center gap-x-4 gap-y-2 border-t-[0.5px] border-slate-300 py-2 first:border-t-0 first:pt-0"
      data-testid="absence"
      data-id={absence().statement.id}
      data-judged={String(absence().judged)}
    >
      <span data-testid="absence-statement">
        <Ground cited={absence().statement} />
      </span>
      <Scale how={absence().howExpected} />
      <span class="text-xs text-slate-500" data-testid="absence-whose">
        {t(...JUDGED_WORDS[absence().judged ? "judged" : "suggested"])}
      </span>
      <Show when={absence().others.length > 0}>
        <span class="flex flex-wrap items-center gap-2" data-testid="absence-others">
          <span class="shrink-0 text-xs font-semibold text-slate-500 uppercase select-none">
            {t("absence_with", "with")}
          </span>
          <For each={absence().others}>
            {(other) => (
              <ReferenceChip type={other.type} label={nameOf(other)} href={itemHref(other)} />
            )}
          </For>
        </span>
      </Show>
    </li>
  );
}

/** The answer, where there is something to show of it */
const withAbsences = (found: AbsencesRead | null) => (found !== null && found.absences.length > 0 ? found : undefined);

function Absences(props: { id: string }) {
  const api = useApi();
  const session = useSessionKey();
  const { t } = useTranslations();
  // (read again on login and logout: what is not published is seen only by someone logged in)
  const answer = createMemo(() => {
    session();
    // (a help on the page: if it cannot be read, the page is shown without)
    return getAbsences(api, props.id).catch(() => null);
  });
  return (
    <Show when={withAbsences(answer())}>
      {(found) => (
        <section data-testid="absences-section">
          <SectionBar>{t("absence_heading", "Expected, and not there")}</SectionBar>
          <p class="mb-3 text-sm text-slate-500">
            {t(
              "absence_note",
              "Statements that say this did not happen, where it was likely or expected: as someone judged it, or as the data suggests",
            )}
          </p>
          <ul class="flex flex-col">
            <For each={found().absences} keyed={(each) => each.statement.id}>
              {(each) => <Row absence={each()} />}
            </For>
          </ul>
          <Show when={found().notConsidered > 0}>
            <p class="mt-3 text-xs text-slate-500" data-testid="absences-more">
              {t("absence_more", "{count} more statements that deny something of this were not looked at", {
                count: String(found().notConsidered),
              })}
            </p>
          </Show>
        </section>
      )}
    </Show>
  );
}

/**
 * "Expected, and not there" (`itemSections.NotableAbsences`), after the contents of an entity's page, in a project
 * with a class of expectation (`extras.expectation` on some class: no other asks): the statements that deny something
 * of the entity (denied, or "perhaps not"; not what is prescribed) whose positive was likely or expected, by a
 * person's judgement or, where no one has judged, as the data suggests. Each: the statement as a chip (with the mark
 * of what its path says; one the reader may not see said to be so), its step (five cells and the word), "judged" or
 * "suggested", and the other entities it names as chips. Expected first. How many were not looked at, past the
 * route's cap. Nothing where there is none.
 *
 * It reads `GET /api/absences/{id}` itself, directly in a memo, under the boundary `ItemSections` gives every
 * section; read again on login and logout (`useSessionKey`).
 */
export default function NotableAbsences(props: ItemSectionProps) {
  const definitions = useModels();
  const asked = createMemo(() => props.model.kind === "Entity" && hasExpectations(definitions));
  return (
    <Show when={asked()}>
      <Absences id={props.id} />
    </Show>
  );
}
