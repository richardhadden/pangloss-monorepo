import { ConsoleButton, numberBadgeClass, useApi, useTranslations } from "@pangloss/interface-core";
import { createMemo, Loading } from "solid-js";
import { listMerges } from "../api";

/**
 * The merges that wait for someone (proposed, or proposed to be undone), as a kind of task among review's (the place
 * `reviewTasks` of pangloss_review, in the console of its pages): a link to the list of them, `/merges`, with how many
 * there are. Each is verified or rejected on its own page, by someone other than who proposed it
 */
export default function MergesReviewTask() {
  const api = useApi();
  const { t } = useTranslations();
  const waiting = createMemo(() => listMerges(api, { open: true, page: 1, pageSize: 1 }).then((list) => list.count));
  return (
    <ConsoleButton
      label={t("merges_review_task", "Merges")}
      href="/merges"
      text
      badge={
        <Loading fallback={null}>
          <span class={[numberBadgeClass, "bg-slate-200 text-slate-700"]} data-testid="review-count-merges">
            {waiting()}
          </span>
        </Loading>
      }
    />
  );
}
