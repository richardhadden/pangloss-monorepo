import {
  ApiError,
  buttonClass,
  chipActionClass,
  getEditView,
  getModel,
  inputClass,
  itemHref,
  ItemValue,
  Modal,
  references,
  updateItem,
  useApi,
  useComponent,
  useCurrentUser,
  useItemName,
  useModels,
  useToasts,
  useTranslations,
} from "@pangloss/interface-core";
import { createMemo, createSignal, For, Show } from "solid-js";
import { getPermissions, proposeUndo, rejectUndo, undoMerge } from "../api";
import type { HeadRef, MergeRecord, UnmergeResult } from "../api";
import { daysSince, isEmpty } from "../compare";
import { moveReferences } from "../undo";
import { absorbedOf, HeadChip, Heading, Notice, reasonOf, survivorOf, valuesClass } from "./parts";
import { UndoDialog } from "./UndoDialog";

/**
 * Moves what one document or entity says of the survivor to the entity the merge absorbed ("move to B"), asked first
 * in a dialog that names the three: its edit view is read, every reference it makes to the survivor is made one to
 * the other (`moveReferences`), and it is saved as a new version (at the version read: a 412 if it was saved since)
 */
function MoveDialog(props: { head: HeadRef; record: MergeRecord; onClose: () => void; onMoved: () => void }) {
  const api = useApi();
  const definitions = useModels();
  const toasts = useToasts();
  const { t } = useTranslations();
  const [busy, setBusy] = createSignal(false);
  const move = async () => {
    setBusy(true);
    try {
      const view = await getEditView(api, props.head.type, props.head.id);
      const absorbed = absorbedOf(props.record);
      const { value, moved } = moveReferences(
        definitions,
        view as unknown as Record<string, unknown>,
        props.record.survivor,
        absorbed,
      );
      if (moved === 0) {
        toasts?.show(t("merge_move_none", "It no longer refers to the survivor: nothing to move"), "success");
      } else {
        await updateItem(api, view.type, view.id, value, view.meta.version);
        toasts?.show(t("merge_move_done", "Moved"), "success");
      }
      props.onMoved();
    } catch (error) {
      console.error(error);
      const stale = error instanceof ApiError && error.status === 412;
      toasts?.show(
        stale
          ? t("merge_move_stale", "Not moved: it was changed meanwhile. Try again.")
          : t("merge_refused", "Not done: {reason}", { reason: reasonOf(error) }),
        "error",
      );
      props.onClose();
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal title={t("merge_move_title", "Move it to the other entity?")} onClose={() => props.onClose()} size="lg">
      <div class="flex flex-col gap-4 p-4 text-sm" data-testid="merge-move-dialog">
        <div class="flex flex-wrap items-center gap-2">
          <span>{t("merge_move_what", "What")}</span>
          <HeadChip head={props.head} />
          <span>{t("merge_move_says", "says of")}</span>
          <HeadChip head={survivorOf(props.record)} />
          <span>{t("merge_move_to", "will be said of")}</span>
          <HeadChip head={absorbedOf(props.record)} />
        </div>
        <p class="text-xs text-slate-500">
          {t(
            "merge_move_help",
            "Every reference it makes to the first is made to the second, and it is saved as a new version. Move only what was meant for the second.",
          )}
        </p>
        <div class="flex justify-end gap-2">
          <button type="button" class={buttonClass("ordinary", "md")} onClick={() => props.onClose()} autofocus>
            {t("cancel", "Cancel")}
          </button>
          <button
            type="button"
            class={buttonClass("primary", "md")}
            disabled={busy()}
            data-testid="merge-move-confirm"
            onClick={() => void move()}
          >
            {busy() ? t("merge_moving", "Moving…") : t("merge_move", "Move")}
          </button>
        </div>
      </div>
    </Modal>
  );
}

/** What was written to the survivor since the merge, each a chip; once the merge is undone, each with "Move", until moved */
function MadeSince(props: { heads: HeadRef[]; record?: MergeRecord; done: boolean }) {
  const ReferenceChip = useComponent("ReferenceChip");
  const nameOf = useItemName();
  const { t } = useTranslations();
  // (those moved, by id; and the one whose dialog is open)
  const [moved, setMoved] = createSignal<ReadonlySet<string>>(new Set());
  const [moving, setMoving] = createSignal<HeadRef>();
  return (
    <>
      <div class="flex flex-wrap gap-2" data-testid="merge-undo-made-since">
        <For each={props.heads}>
          {(head) => (
            <Show
              when={props.done && props.record && !moved().has(head.id)}
              fallback={
                <span class="inline-flex min-w-0 items-center gap-2" data-testid="merge-made-since-head" data-id={head.id}>
                  <HeadChip head={head} />
                  <Show when={moved().has(head.id)}>
                    <span class="text-xs text-slate-500" data-testid="merge-moved">
                      {t("merge_moved_to_other", "moved to the other")}
                    </span>
                  </Show>
                </span>
              }
            >
              <span class="inline-flex min-w-0" data-testid="merge-made-since-head" data-id={head.id}>
                <ReferenceChip
                  type={head.type}
                  label={nameOf(head)}
                  href={itemHref(head)}
                  actions={
                    <button
                      type="button"
                      class={chipActionClass}
                      aria-label={t("merge_move_named", "Move {label} to the other entity", { label: nameOf(head) })}
                      data-testid="merge-move"
                      onClick={() => setMoving(head)}
                    >
                      {t("merge_move_to_other", "Move to the other")}
                    </button>
                  }
                />
              </span>
            </Show>
          )}
        </For>
      </div>
      <Show when={props.record && moving()}>
        {(head) => (
          <MoveDialog
            head={head()}
            record={props.record!}
            onClose={() => setMoving(undefined)}
            onMoved={() => {
              setMoved((was) => new Set([...was, head().id]));
              setMoving(undefined);
            }}
          />
        )}
      </Show>
    </>
  );
}

/**
 * What an undo puts back and what it leaves: said before it is made (`done` false) and after. Once it is made, with
 * the merge's `record`, what was written to the survivor since can be moved to the entity absorbed, one at a time
 */
export function UndoReport(props: {
  result: UnmergeResult;
  done: boolean;
  heads: Record<string, HeadRef>;
  record?: MergeRecord;
}) {
  const definitions = useModels();
  const { t, modelName, fieldName } = useTranslations();
  const result = () => props.result;
  const draftModel = () => (result().draftType ? getModel(definitions, result().draftType!) : undefined);
  const draftRows = () =>
    (draftModel()?.fields ?? []).filter((field) => !isEmpty(result().draft?.[field.key]));
  const why = (reason: string) => {
    switch (reason) {
      case "gone":
        return t("merge_unmatched_gone", "no longer there");
      case "deleted":
        return t("merge_unmatched_deleted", "deleted since");
      case "changed":
        return t("merge_unmatched_changed", "changed since, and no longer refers to the survivor there");
      default:
        return reason;
    }
  };
  return (
    <div class="flex flex-col gap-3 text-sm" data-testid="merge-undo-report">
      <p data-testid="merge-undo-restored">
        {props.done
          ? t("merge_undo_restored", "{restored} references went back, in {heads} documents and entities.", {
              restored: result().restored.toLocaleString(),
              heads: result().heads.toLocaleString(),
            })
          : t("merge_undo_would_restore", "{restored} references go back, in {heads} documents and entities.", {
              restored: result().restored.toLocaleString(),
              heads: result().heads.toLocaleString(),
            })}
      </p>
      <Show when={result().unmatched.length > 0}>
        <Heading>
          {t("merge_undo_unmatched", "Cannot be put back ({count}): what held them was changed or removed since the merge", {
            count: result().unmatched.length.toLocaleString(),
          })}
        </Heading>
        <ul class="flex flex-col gap-2" data-testid="merge-undo-unmatched">
          <For each={result().unmatched}>
            {(move) => (
              <li class="flex flex-wrap items-center gap-2">
                <Show
                  when={move.head ? props.heads[move.head] : undefined}
                  fallback={<span>{modelName(move.sourceType ?? "")}</span>}
                >
                  {(head) => <HeadChip head={head()} />}
                </Show>
                <span class="text-slate-600">
                  {(move.field ?? "").replaceAll("_", " ")}: {why(move.reason)}
                </span>
              </li>
            )}
          </For>
        </ul>
      </Show>
      <Show when={result().madeSince.length > 0}>
        <Heading>
          {t("merge_undo_made_since", "Written to the survivor since the merge ({count}): they stay on it", {
            count: result().madeSince.length.toLocaleString(),
          })}
        </Heading>
        <p class="text-xs text-slate-500">
          <Show
            when={props.done && props.record}
            fallback={t(
              "merge_undo_made_since_help",
              "Some may have been meant for the entity absorbed, and only a person can tell: look at each, and change it by hand.",
            )}
          >
            {t(
              "merge_undo_made_since_move",
              "Some may have been meant for the entity absorbed, and only a person can tell: look at each, and move what was meant for it.",
            )}
          </Show>
        </p>
        <MadeSince heads={result().madeSince} record={props.record} done={props.done} />
      </Show>
      <Show when={result().fieldsRestored}>
        <p data-testid="merge-undo-fields">
          {props.done
            ? t("merge_undo_fields_restored", "The survivor's own fields are as they were before the merge.")
            : t("merge_undo_fields_would_restore", "The survivor's own fields go back to what they were before the merge.")}
        </p>
      </Show>
      <Show when={!result().fieldsRestored && result().draft}>
        <Heading>{t("merge_undo_draft", "The survivor's own fields stay as they are")}</Heading>
        <p data-testid="merge-undo-draft">
          {t("merge_undo_draft_why", "{reason}. What they were before the merge, to put back by hand where it is wanted:", {
            reason: result().draftReason ?? t("merge_undo_draft_changed", "The survivor has changed since the merge"),
          })}
        </p>
        <dl class="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2">
          <dt class="text-xs font-semibold text-slate-600 uppercase">{t("label", "Label")}</dt>
          <dd>{String(result().draft?.label ?? "")}</dd>
          <For each={draftRows()}>
            {(field) => (
              <>
                <dt class="text-xs font-semibold text-slate-600 uppercase">
                  {fieldName(draftModel()!.name, field.name)}
                </dt>
                <dd class={valuesClass}>
                  <ItemValue value={result().draft![field.key]} field={field} />
                </dd>
              </>
            )}
          </For>
        </dl>
      </Show>
    </div>
  );
}

/** The heads of what could not be put back, by id, where they are still there (for their chips) */
export async function headsOf(api: Parameters<typeof references>[0], result: UnmergeResult): Promise<Record<string, HeadRef>> {
  const ids = [...new Set(result.unmatched.map((move) => move.head).filter((id): id is string => !!id))];
  try {
    const found = await references(api, ids);
    return Object.fromEntries(found.map((head) => [head.id, { id: head.id, type: head.type, label: head.label }]));
  } catch {
    // (their chips are a help, not the point: without them each is said by its type)
    return {};
  }
}

/**
 * A merge that stands, and what undoing it would do: how old it is, what goes back, what cannot, and what was
 * written to the survivor since, which stays on it. Then the undo, asked again in a dialog; or, for someone who may
 * not undo alone, the proposal that it be undone, which someone else accepts (by undoing it) or rejects.
 *
 * It reads what the user may do and a dry run of the undo: draw it in a `Loading`.
 */
export function UndoScreen(props: {
  record: MergeRecord;
  onChanged: () => void;
  onUndone: (result: UnmergeResult, heads: Record<string, HeadRef>) => void;
}) {
  const api = useApi();
  const toasts = useToasts();
  const { t } = useTranslations();
  const record = () => props.record;
  const user = () => useCurrentUser()?.username;
  const plan = createMemo(() =>
    Promise.all([
      // (a dry run shows what would still go back whatever has been migrated; what refuses the undo is said)
      undoMerge(api, props.record.id, { dryRun: true, confirmMigrated: true }).then(
        async (result) => ({ result, heads: await headsOf(api, result), refused: undefined }),
        (error: unknown) => ({ result: undefined, heads: {}, refused: reasonOf(error) }),
      ),
      getPermissions(api),
    ]).then(([dry, permissions]) => ({ ...dry, permissions })),
  );
  const [confirming, setConfirming] = createSignal(false);
  const [rejecting, setRejecting] = createSignal(false);
  const [text, setText] = createSignal("");
  const [busy, setBusy] = createSignal(false);

  const proposedByOther = () => !!record().undoProposedBy && record().undoProposedBy !== user();
  const proposedByMe = () => !!record().undoProposedBy && record().undoProposedBy === user();
  const mayUndo = () => plan().permissions.direct || proposedByOther();
  const days = () => daysSince(record().when, Date.now());

  const refused = (error: unknown) => {
    console.error(error);
    toasts?.show(t("merge_refused", "Not done: {reason}", { reason: reasonOf(error) }), "error");
  };
  // (undone in the dialog: what it did is said on the page, with the chips of what could not go back)
  const undone = async (result: UnmergeResult) => {
    const heads = await headsOf(api, result);
    setConfirming(false);
    props.onUndone(result, heads);
  };
  const send = async (request: () => Promise<unknown>, said: string) => {
    setBusy(true);
    try {
      await request();
      setRejecting(false);
      setText("");
      toasts?.show(said, "success");
      props.onChanged();
    } catch (error) {
      refused(error);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div class="flex flex-col gap-4" data-testid="merge-undo-screen">
      <p class="text-sm" data-testid="merge-age">
        {days() === 0
          ? t("merge_age_today", "This merge was made today.")
          : t("merge_age_days", "This merge was made {days} days ago.", { days: days().toLocaleString() })}{" "}
        {t("merge_moved", "It moved {moved} references, in {heads} documents and entities.", {
          moved: record().moved.toLocaleString(),
          heads: record().heads.toLocaleString(),
        })}
      </p>
      <Heading>{t("merge_undo_heading", "If it is undone")}</Heading>
      <Show
        when={plan().result}
        fallback={
          <Notice tone="refused" testid="merge-undo-impossible">
            {t("merge_undo_impossible", "It cannot be undone as things are: {reason}", { reason: plan().refused ?? "" })}
          </Notice>
        }
      >
        {(result) => (
          <>
            <UndoReport result={result()} done={false} heads={plan().heads} />
            <Show when={proposedByMe()}>
              <Notice tone="waiting" testid="merge-undo-own-proposal">
                {t("merge_undo_own_proposal", "You proposed that this merge be undone: someone else undoes it, or rejects that.")}
              </Notice>
            </Show>
            <Show when={!plan().permissions.direct && !record().undoProposedBy}>
              <label class="flex flex-col gap-1.5 text-xs font-semibold text-slate-600 uppercase">
                {t("merge_undo_note", "Why it should be undone (for whoever undoes it)")}
                <textarea
                  class={[inputClass, "h-20 font-normal normal-case"]}
                  data-testid="merge-undo-note-box"
                  value={text()}
                  onInput={(event) => setText(event.currentTarget.value)}
                />
              </label>
            </Show>
            <div class="flex flex-wrap justify-end gap-2">
              <Show when={record().undoProposedBy}>
                <button
                  type="button"
                  class={buttonClass("ordinary", "md")}
                  disabled={busy()}
                  data-testid="merge-undo-reject"
                  onClick={() => setRejecting(true)}
                >
                  {proposedByMe()
                    ? t("merge_undo_withdraw", "Withdraw the proposal")
                    : t("merge_undo_reject", "Leave it merged")}
                </button>
              </Show>
              <Show
                when={mayUndo()}
                fallback={
                  <Show when={!record().undoProposedBy}>
                    <button
                      type="button"
                      class={buttonClass("primary", "md")}
                      disabled={busy()}
                      data-testid="merge-undo-propose"
                      onClick={() =>
                        void send(
                          () => proposeUndo(api, record().id, text().trim()),
                          t("merge_undo_proposed", "Proposed: someone else undoes it"),
                        )
                      }
                    >
                      {t("merge_undo_propose", "Propose undoing it")}
                    </button>
                  </Show>
                }
              >
                <button
                  type="button"
                  class={buttonClass("danger", "md")}
                  disabled={busy()}
                  data-testid="merge-undo-start"
                  onClick={() => setConfirming(true)}
                >
                  {t("merge_undo", "Undo the merge")}
                </button>
              </Show>
            </div>
          </>
        )}
      </Show>

      <Show when={confirming()}>
        <UndoDialog
          record={record()}
          result={plan().result}
          listed
          onClose={() => setConfirming(false)}
          onUndone={(result) => void undone(result)}
        />
      </Show>
      <Show when={rejecting()}>
        <Modal title={t("merge_undo_reject_title", "Leave it merged?")} onClose={() => setRejecting(false)}>
          <div class="flex flex-col gap-4 p-4 text-sm" data-testid="merge-undo-reject-dialog">
            <label class="flex flex-col gap-1.5 text-xs font-semibold text-slate-600 uppercase">
              {t("merge_undo_reject_reason", "Why (kept with the merge)")}
              <textarea
                class={[inputClass, "h-20 font-normal normal-case"]}
                data-testid="merge-undo-reject-reason"
                value={text()}
                onInput={(event) => setText(event.currentTarget.value)}
              />
            </label>
            <div class="flex justify-end gap-2">
              <button type="button" class={buttonClass("ordinary", "md")} onClick={() => setRejecting(false)}>
                {t("cancel", "Cancel")}
              </button>
              <button
                type="button"
                class={buttonClass("primary", "md")}
                disabled={busy()}
                data-testid="merge-undo-reject-confirm"
                onClick={() =>
                  void send(
                    () => rejectUndo(api, record().id, text().trim()),
                    t("merge_undo_rejected", "It stays merged"),
                  )
                }
              >
                {t("merge_undo_reject", "Leave it merged")}
              </button>
            </div>
          </div>
        </Modal>
      </Show>
    </div>
  );
}
