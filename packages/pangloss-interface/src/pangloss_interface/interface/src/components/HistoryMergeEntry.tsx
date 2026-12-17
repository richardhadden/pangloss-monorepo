import { buttonClass, useApi, useCurrentUser, useTranslations } from "@pangloss/interface-core";
import type { ModelDefinition } from "@pangloss/interface-core";
import { createMemo, createSignal, Show } from "solid-js";
import { getPermissions, mergeHref, mergesOf } from "../api";
import type { MergeRecord, Permissions } from "../api";
import { mergeOfEntry } from "../undo";
import type { HistoryEntry } from "../undo";
import { absorbedOf, HeadChip, survivorOf } from "./parts";
import { UndoDialog } from "./UndoDialog";

/**
 * What a part of the place `historyEntry` is given (declared here, as a module does not import the module that draws
 * the place): one entry of an item's history, every entry of it, a read shared by the entries of the panel, and what
 * to call when the item has changed
 */
export interface HistoryEntryProps {
  type: string;
  id: string;
  model: ModelDefinition;
  record: HistoryEntry;
  records: readonly HistoryEntry[];
  shared: <T>(key: string, read: () => Promise<T>) => Promise<T>;
  onChanged: () => void;
}

/** One entry that a merge that stands is of: which merge, the other entity, and the undo */
function Entry(props: HistoryEntryProps & { merge: MergeRecord; permissions: Permissions }) {
  const { t } = useTranslations();
  const [confirming, setConfirming] = createSignal(false);
  const user = () => useCurrentUser()?.username;
  // (as on the merge's page: those who may undo alone, or anyone but whoever proposed undoing it)
  const mayUndo = () =>
    props.permissions.direct || (!!props.merge.undoProposedBy && props.merge.undoProposedBy !== user());
  const absorbed = () => props.merge.absorbed === props.id;
  return (
    <div
      class="mt-1 flex min-w-0 flex-wrap items-center gap-2 rounded-xs border-[0.5px] border-slate-400/70 bg-white px-3 py-2 text-xs"
      data-testid="history-merge-entry"
      data-merge={props.merge.id}
    >
      <Show
        when={absorbed()}
        fallback={
          <>
            <HeadChip head={absorbedOf(props.merge)} plain />
            <span class="text-slate-600">{t("merge_history_absorbed", "was merged into this")}</span>
          </>
        }
      >
        <span class="text-slate-600">{t("merge_history_into", "Merged into")}</span>
        <HeadChip head={survivorOf(props.merge)} />
      </Show>
      <span class="ml-auto flex items-center gap-2">
        <a class={buttonClass("quiet")} href={mergeHref(props.merge.id)} data-testid="history-merge-open">
          {t("merges_open", "Look at it")}
        </a>
        <Show when={mayUndo()}>
          <button
            type="button"
            class={buttonClass("danger")}
            data-testid="history-merge-undo"
            onClick={() => setConfirming(true)}
          >
            {t("merge_undo", "Undo the merge")}
          </button>
        </Show>
      </span>
      <Show when={confirming()}>
        <UndoDialog
          record={props.merge}
          onClose={() => setConfirming(false)}
          onUndone={() => {
            setConfirming(false);
            props.onChanged();
          }}
        />
      </Show>
    </div>
  );
}

/**
 * Under an entry of an entity's history that a merge that stands is of (a part of history's place `historyEntry`):
 * the survivor's update that the merge wrote, or the absorbed entity's record of the merge. It names the other entity,
 * links to the merge's page, and, for whoever may undo it, has **Undo the merge**, which asks first in the dialog the
 * merge's page asks in, then undoes it, and the page and the history are read again. Who may not undo alone proposes
 * it on the merge's page. The merges of the entity and what the user may do are read once for all its entries; for a
 * document nothing is asked, and the other entries draw nothing
 */
export default function HistoryMergeEntry(props: HistoryEntryProps) {
  const api = useApi();
  const read = createMemo(() =>
    props.model.kind === "Entity"
      ? Promise.all([
          props.shared("pangloss_interface:merges", () =>
            // (a help: if they cannot be read, the history is shown without)
            mergesOf(api, props.type, props.id).catch((): MergeRecord[] => []),
          ),
          props.shared("pangloss_interface:permissions", () => getPermissions(api).catch(() => undefined)),
        ])
      : undefined,
  );
  const found = () => {
    const both = read();
    const merge = both ? mergeOfEntry(both[0], props.id, props.record, props.records) : undefined;
    return merge && both?.[1] ? { merge, permissions: both[1] } : undefined;
  };
  return (
    <Show when={found()}>
      {(entry) => <Entry {...props} merge={entry().merge} permissions={entry().permissions} />}
    </Show>
  );
}
