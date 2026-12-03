import { createEffect, flush, For, Show } from "solid-js";
import { ApiError } from "../../api";
import { useClipboard, useComponent, useItemForm, useModels, useToasts, useTranslations } from "../../context";
import type { ItemFormState } from "../../context";
import { buttonClass, useErrorText } from "../../primitives";
import { ItemSchemas, serverProblems, setValidationMessages, validateItem } from "../../schema";
import type { FieldProblem, FormData, Path, SayProblem } from "../../schema";
import { forgetEntities, missingIds } from "./recent";

/** Whether `value`, or anything inside it, has one of `ids` */
function holds(value: unknown, ids: Set<string>): boolean {
  if (Array.isArray(value)) return value.some((item) => holds(item, ids));
  if (typeof value !== "object" || value === null) return false;
  return Object.entries(value).some(([key, inner]) => (key === "id" && ids.has(String(inner))) || holds(inner, ids));
}

/**
 * What a problem says, by its code, in the language of the page (a UI string, `invalid_<code>`):
 * what valibot is given as its messages for the language (`setValidationMessages`)
 */
export function useSayProblem(): SayProblem {
  const { t } = useTranslations();
  return (code, params) => {
    switch (code) {
      case "required":
        return t("invalid_required", "Required");
      case "too_short":
        return t("invalid_too_short", "At least {n} characters", params);
      case "too_long":
        return t("invalid_too_long", "At most {n} characters", params);
      case "too_few":
        return t("invalid_too_few", "At least {n} needed", params);
      case "too_many":
        return t("invalid_too_many", "At most {n} allowed", params);
      case "shares_total":
        return t("invalid_shares_total", "Must add up to {n} (now {sum})", params);
      case "too_small":
        return t("invalid_too_small", "Must be {n} or more", params);
      case "must_exceed":
        return t("invalid_must_exceed", "Must be more than {n}", params);
      case "too_large":
        return t("invalid_too_large", "Must be {n} or less", params);
      case "must_be_under":
        return t("invalid_must_be_under", "Must be less than {n}", params);
      case "not_whole":
        return t("invalid_not_whole", "Must be a whole number");
      case "not_multiple":
        return t("invalid_not_multiple", "Must be a multiple of {n}", params);
      case "not_number":
        return t("invalid_not_number", "Must be a number");
      case "not_date":
        return t("invalid_not_date", "Must be a date");
      case "not_datetime":
        return t("invalid_not_datetime", "Must be a date and time");
      case "not_uuid":
        return t("invalid_not_uuid", "Must be a UUID");
      case "not_url":
        return t("invalid_not_url", "Must be a URL");
      case "not_email":
        return t("invalid_not_email", "Must be an email address");
      case "not_time":
        return t("invalid_not_time", "Must be a time");
      case "not_duration":
        return t("invalid_not_duration", "Must be a duration, such as P1DT2H30M");
      case "not_unique":
        return t("invalid_not_unique", "No two the same");
      case "not_choice":
        return t("invalid_not_choice", "Not one of the choices");
      case "type_not_allowed":
        return t("invalid_type_not_allowed", "This type is not allowed here");
      case "bound_not_held":
        return t("invalid_bound_not_held", "{value} is given to this from above, but cannot go here: choose one that can", params);
      case "saved_differently":
        return params.user === undefined
          ? t("conflict_saved", "You changed this, and so does a version saved meanwhile. Yours is kept. Saved:")
          : t("conflict_saved_by", "You changed this, and so does the version {user} saved. Yours is kept. Saved:", params);
      case "server":
        // (the API's own words: it is English)
        return String(params.message ?? "");
      case "wrong_type":
      case "invalid":
        return t("invalid_value", "Not a valid value");
    }
  };
}

/**
 * What a problem says to a person: its text, by its code, in the language of the page (read where it is
 * shown, it follows the language), after the keys between the row it is shown at and where it is (`under`: a
 * date's year, the second of a list)
 */
export function useProblemText() {
  const { fieldName } = useTranslations();
  const say = useSayProblem();
  return (problem: FieldProblem, under: Path = []): string => {
    const message = say(problem.code, problem.params);
    const where = problem.path
      .slice(under.length)
      .map((key) => (typeof key === "number" ? `#${key + 1}` : fieldName("", key)));
    return where.length > 0 ? `${where.join(" › ")}: ${message}` : message;
  };
}

/**
 * Makes the row of the field at `path` one that problems are shown at, for as long as it is on the
 * page (and at its path as that changes, an item of a list moving up), and gives what is wrong there.
 */
export function useRowProblems(path: () => Path | undefined): () => FieldProblem[] {
  const form = useItemForm();
  createEffect(
    () => {
      const at = path();
      return at === undefined ? undefined : JSON.stringify(at);
    },
    (key) => (key === undefined ? undefined : form.registerRow(JSON.parse(key) as Path)),
  );
  return () => {
    const at = path();
    return at === undefined ? [] : form.problemsAt(at);
  };
}

/** Whether a notice at a row says something is wrong (red, and not saved), and not only that a saved version differs */
export const isWrong = (problem: FieldProblem) => problem.code !== "saved_differently";

/**
 * A value of an item, said in a line: a text or number as it is, a node or a reference as a chip, a list as its
 * items, nothing as the word. What a version saved meanwhile has where we changed too, and what was set aside
 */
export function SavedValue(props: { value: unknown }) {
  const ReferenceChip = useComponent("ReferenceChip");
  const { t } = useTranslations();
  const node = () => {
    const value = props.value;
    return typeof value === "object" && value !== null && !Array.isArray(value) && typeof (value as FormData).type === "string"
      ? (value as FormData)
      : undefined;
  };
  // (an annotated value is said by its value)
  const plain = () => {
    const value = props.value;
    if (typeof value === "object" && value !== null && !Array.isArray(value) && "value" in value) return (value as FormData).value;
    return value;
  };
  return (
    <Show
      when={!(props.value === undefined || props.value === null || props.value === "" || (Array.isArray(props.value) && props.value.length === 0))}
      fallback={<span class="italic">{t("nothing_there", "nothing")}</span>}
    >
      <Show
        when={Array.isArray(props.value)}
        fallback={
          <Show
            when={node()}
            fallback={
              <span class="font-medium break-words" data-saved-value>
                {typeof plain() === "object" ? JSON.stringify(plain()) : String(plain())}
              </span>
            }
          >
            {(found) => (
              <ReferenceChip
                type={found().type as string}
                label={typeof found().label === "string" && found().label !== "" ? (found().label as string) : String(found().id ?? "")}
              />
            )}
          </Show>
        }
      >
        <span class="inline-flex flex-wrap items-center gap-1">
          <For each={props.value as unknown[]}>{(item) => <SavedValue value={item} />}</For>
        </span>
      </Show>
    </Show>
  );
}

/**
 * What is said at a row, under its name: what is wrong, in red; and what a version saved meanwhile changed that we
 * changed too, with its value and the two ways to settle it (`ItemFormState.settleConflict`)
 */
export function FieldProblems(props: { problems: FieldProblem[]; path: Path }) {
  const text = useProblemText();
  const form = useItemForm();
  const { t } = useTranslations();
  return (
    <Show when={props.problems.length > 0}>
      <ul class="mt-0.5 flex flex-col text-xs font-normal normal-case">
        <For each={props.problems}>
          {(problem) => (
            <Show when={!isWrong(problem)} fallback={<li class="text-red-700">{text(problem, props.path)}</li>}>
              <li
                data-conflict=""
                class="my-0.5 flex flex-wrap items-center gap-x-2 gap-y-1 rounded-xs border-[0.5px] border-amber-700/60 bg-amber-100/70 p-1.5 text-slate-800"
              >
                <span>{text(problem, props.path)}</span>
                <SavedValue value={problem.theirs} />
                <span class="flex flex-wrap gap-1">
                  <button type="button" class={buttonClass("ordinary")} onClick={() => form.settleConflict(problem.path, true)}>
                    {t("conflict_take", "Take theirs")}
                  </button>
                  <button type="button" class={buttonClass("ordinary")} onClick={() => form.settleConflict(problem.path, false)}>
                    {t("conflict_keep", "Keep mine")}
                  </button>
                </span>
              </li>
            </Show>
          )}
        </For>
      </ul>
    </Show>
  );
}

/**
 * The checks of a form around its save. `check()` before sending: what is wrong in the form (by the
 * models' schemas), shown at its fields, with a red toast; false if there is anything, and then
 * nothing is to be sent. `refused(error)` when the API says no: a 422 shown at the fields in the
 * same way, anything else in the toast. `root` is what the form is in: the first field with a
 * problem is scrolled into view. The check is in the language of the page (valibot is given its
 * texts, and the language); if the language changes while what it found is shown, it is said again in the new one.
 */
export function useSaveChecks(
  state: ItemFormState,
  root: () => HTMLElement | undefined,
  /**
   * What is checked, if not the whole item (a companion: the parts that are sent), and where a problem found in it is
   * in the form (`place`: the same, by default)
   */
  options: { item?: () => FormData; place?: (path: Path) => Path } = {},
) {
  const definitions = useModels();
  const toasts = useToasts();
  const { t, language } = useTranslations();
  const text = useProblemText();
  const say = useSayProblem();
  const errorText = useErrorText();
  const clipboard = useClipboard();
  const schemas = new ItemSchemas(definitions);

  // (the problems are kept by their codes, and worded where they are shown: valibot's own messages are in the
  // language too, for what reads them)
  const validate = () => {
    const lang = language();
    setValidationMessages(lang, say);
    const found = validateItem(definitions, options.item?.() ?? state.plain(), { lang, schemas });
    return options.place ? found.map((problem) => ({ ...problem, path: options.place!(problem.path) })) : found;
  };

  const show = (problems: FieldProblem[]) => {
    // (what has no field to be shown at is said in the toast)
    const unplaced = state
      .setProblems(problems)
      .filter(({ row }) => row === undefined)
      .map(({ problem }) => text(problem));
    const placed = problems.length - unplaced.length;
    const parts = [
      ...(placed > 0
        ? [
            placed === 1
              ? t("not_saved_problem", "Not saved: a field has a problem, marked in red")
              : t("not_saved_problems", "Not saved: {count} problems, marked in red", { count: placed }),
          ]
        : [t("not_saved", "Not saved")]),
      ...unplaced,
    ];
    toasts?.show(parts.join(" · "), "error");
    // (once the rows are red)
    flush();
    root()?.querySelector("[data-problem]")?.scrollIntoView({ block: "center", behavior: "smooth" });
  };

  return {
    check(): boolean {
      const problems = validate();
      if (problems.length === 0) {
        state.setProblems([]);
        return true;
      }
      show(problems);
      return false;
    },
    refused(error: unknown): void {
      // (what the database does not have, such as an entity picked before it was made again, is not offered again)
      const missing = new Set(missingIds(error));
      if (missing.size > 0) {
        forgetEntities(missing);
        for (const entry of clipboard?.entries() ?? []) {
          if (holds(entry.value, missing)) clipboard?.remove(entry.key);
        }
      }
      if (error instanceof ApiError && error.status === 422) {
        show(serverProblems(definitions, error.detail));
        return;
      }
      toasts?.show(errorText(error), "error");
    },
  };
}
