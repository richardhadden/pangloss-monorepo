import { ApiError, buttonClass, Modal, useApi, useToasts, useTranslations } from "@pangloss/interface-core";
import { createMemo, createSignal, Errored, Loading, Show } from "solid-js";
import { mergeHref, undoMerge } from "../api";
import type { MergeRecord, UnmergeResult } from "../api";
import { absorbedOf, HeadChip, Notice, reasonOf, survivorOf } from "./parts";

/** What undoing the merge would do, in a line: asked of the API (a dry run) where it is not known already */
function Counts(props: { result: UnmergeResult }) {
  const { t } = useTranslations();
  return (
    <p data-testid="merge-undo-dialog-counts">
      {t(
        "merge_undo_confirm_what",
        "{restored} references go back to it. {since} written to the survivor since the merge stay there.",
        {
          restored: props.result.restored.toLocaleString(),
          since: props.result.madeSince.length.toLocaleString(),
        },
      )}
    </p>
  );
}

function DryRun(props: { record: MergeRecord }) {
  const api = useApi();
  const dry = createMemo(() => undoMerge(api, props.record.id, { dryRun: true, confirmMigrated: true }));
  return <Counts result={dry()} />;
}

/**
 * The dialog that asks before a merge is undone, naming the two, with what the undo would do (`result`, the dry run
 * the page has made, or read here), then undoes it. If the database was migrated since the merge, it says so and the
 * undo is asked for a second time, pointing to the list of what can still be put back: on the page, where the page
 * that opens the dialog shows it (`listed`, the merge's own page), or else by a link to the merge's page (history's
 * panel, which has no such list). `onUndone` is given what the undo did; a refusal is said in a red toast and closes
 * the dialog
 */
export function UndoDialog(props: {
  record: MergeRecord;
  result?: UnmergeResult;
  /** (the page that opens the dialog lists what can still be put back: the merge's page) */
  listed?: boolean;
  onClose: () => void;
  onUndone: (result: UnmergeResult) => void;
}) {
  const api = useApi();
  const toasts = useToasts();
  const { t } = useTranslations();
  const [busy, setBusy] = createSignal(false);
  // (the database was migrated since the merge: the undo is asked for again, saying so)
  const [migrated, setMigrated] = createSignal(false);
  const undo = async () => {
    setBusy(true);
    try {
      const result = await undoMerge(api, props.record.id, { confirmMigrated: migrated() });
      toasts?.show(t("merge_undone", "The merge is undone"), "success");
      props.onUndone(result);
    } catch (error) {
      if (error instanceof ApiError && error.status === 409 && /migrated/.test(error.detail) && !migrated()) {
        setMigrated(true);
      } else {
        console.error(error);
        toasts?.show(t("merge_refused", "Not done: {reason}", { reason: reasonOf(error) }), "error");
        props.onClose();
      }
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal title={t("merge_undo_confirm_title", "Undo this merge?")} onClose={() => props.onClose()} size="lg">
      <div class="flex flex-col gap-4 p-4 text-sm" data-testid="merge-undo-dialog">
        <div class="flex flex-wrap items-center gap-2">
          <HeadChip head={absorbedOf(props.record)} />
          <span>{t("merge_undo_confirm_from", "will be an entity of its own again, apart from")}</span>
          <HeadChip head={survivorOf(props.record)} />
        </div>
        <Show when={props.result} fallback={
          // (what it would do: a help, read here; without it the dialog still asks)
          <Errored fallback={null}>
            <Loading fallback={null}>
              <DryRun record={props.record} />
            </Loading>
          </Errored>
        }>
          {(result) => <Counts result={result()} />}
        </Show>
        <Show when={migrated()}>
          <Notice tone="waiting" testid="merge-undo-migrated">
            <Show
              when={props.listed}
              fallback={
                <>
                  {t(
                    "merge_undo_migrated_elsewhere",
                    "The database has been migrated since this merge, so some of what it moved may be in fields that have changed. What can still be put back is listed on the merge's page. Undo again to go on.",
                  )}{" "}
                  <a
                    class={buttonClass("quiet")}
                    href={mergeHref(props.record.id)}
                    data-testid="merge-undo-migrated-open"
                  >
                    {t("merges_open", "Look at it")}
                  </a>
                </>
              }
            >
              {t(
                "merge_undo_migrated",
                "The database has been migrated since this merge, so some of what it moved may be in fields that have changed. What can still be put back is listed on the page. Undo again to go on.",
              )}
            </Show>
          </Notice>
        </Show>
        <div class="flex justify-end gap-2">
          <button type="button" class={buttonClass("ordinary", "md")} onClick={() => props.onClose()} autofocus>
            {t("cancel", "Cancel")}
          </button>
          <button
            type="button"
            class={buttonClass("danger", "md")}
            disabled={busy()}
            data-testid="merge-undo-confirm"
            onClick={() => void undo()}
          >
            {busy() ? t("merge_undoing", "Undoing…") : t("merge_undo", "Undo the merge")}
          </button>
        </div>
      </div>
    </Modal>
  );
}
