import { ConsoleButton, useTranslations } from "@pangloss/interface-core";
import type { ListFilterProps } from "@pangloss/interface-core";
import { Show } from "solid-js";
import type { ReviewStatus } from "../api";
import { STATUS_WORDS, StatusFlag, statusSlot } from "./StatusFlag";

/** The parameter of a list that asks for one review status (the API's own name for it) */
export const STATUS_PARAM = "review_status";

/** What the button goes round, after "any" (no status asked for): the documents to put right, then those that are done */
export const FILTERED: readonly ReviewStatus[] = ["errors_found", "published"];

/** The status in the address, if it is one the button goes round */
export function statusAsked(value: string | undefined): ReviewStatus | undefined {
  return FILTERED.find((status) => status === value);
}

/** The status after this one: any, errors found, published, and round again */
export function nextStatus(status: ReviewStatus | undefined): ReviewStatus | undefined {
  return FILTERED[status === undefined ? 0 : FILTERED.indexOf(status) + 1];
}

/**
 * A button in the console of a list of documents (a `listFilters` entry, for someone logged in) that goes round which
 * documents the list shows by their review status: any; those with errors found; those published. It says the one
 * that is on, and is pressed while one is. An entity has no status, so a list of entities has no such button.
 */
export default function ListStatusFilter(props: ListFilterProps) {
  const { t } = useTranslations();
  const status = () => statusAsked(props.values[STATUS_PARAM]);
  const label = () => {
    const now = status();
    const words = now ? t(statusSlot(now), STATUS_WORDS[now]) : t("review_filter_any", "any");
    return t("review_filter", "Review status: {status}", { status: words });
  };
  return (
    <Show when={props.model.kind !== "Entity"}>
      <ConsoleButton
        label={label()}
        pressed={status() !== undefined}
        onClick={() => props.set({ [STATUS_PARAM]: nextStatus(status()) ?? null })}
      >
        <Show
          when={status()}
          fallback={
            // (no status asked for: the flag as a dashed outline, which is no status's flag)
            <svg
              viewBox="0 0 24 24"
              class="size-5 select-none fill-none stroke-slate-500 stroke-[1.5]"
              stroke-linecap="square"
              aria-hidden="true"
              data-status="any"
            >
              <path d="M5 21V4" />
              <path d="M5 4h12l-2.5 4.5L17 13H5z" stroke-dasharray="2.5 2.5" />
            </svg>
          }
        >
          {(now) => <StatusFlag status={now()} class="size-5" />}
        </Show>
      </ConsoleButton>
    </Show>
  );
}
