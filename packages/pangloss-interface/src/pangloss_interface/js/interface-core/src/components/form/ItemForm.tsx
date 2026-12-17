import { action, createEffect, createMemo, createOptimistic, createSignal, For, onSettled, Show, untrack } from "solid-js";
import { ApiError, citedBy, citedRefusal, createItem, createWithCompanions, updateItem } from "../../api";
import type { CitedBy, CitingDocument } from "../../api";
import { citedChanges, CitedByNotice, CitedDialog, CitedPartsProvider, citedPartsOf } from "../Citation";
import type { Summary } from "../../api";
import {
  createItemFormState,
  ItemFormProvider,
  useApi,
  useClipboard,
  useComponent,
  useItemName,
  useModels,
  useModules,
  useRoomForm,
  useStash,
  useToasts,
  useTranslations,
} from "../../context";
import { buttonClass, CloseIcon, ConsoleButton } from "../../primitives";
import { blankItem, cleanForSave, comparableItem, createFormHooks, getModel, itemTitle, readableTime } from "../../schema";
import type { FormData, Path, SetAside } from "../../schema";
import type { RoomSaveResult } from "../../context";
import type { ItemFormProps, NewItemForm } from "../../types";
import { StashIcon } from "./Clip";
import { dialogIsOpen, isSaveShortcut } from "../keys";
import { DeleteButton } from "./DeleteButton";
import { CompanionSections, ItemFields, useCompanions } from "./ModelFields";
import { RevealProvider } from "../nesting";
import { NewItemActions } from "./NewItemActions";
import { SavedValue, useSaveChecks } from "./Problems";
import { LeaveRoomDialog } from "./LeaveRoomDialog";
import { RoomEditors } from "./RoomEditors";
import { StashDialog } from "./StashDialog";

/**
 * The form to make an item or to change one. It edits a copy of `initial` (the edit view of an
 * item, or `{ type }` for a new one) in the fields of the model, and Save, on the right of the
 * console, sends it all: a create, or an update that says which version it is based on. It is
 * checked first, by the schemas of the models (`useSaveChecks`): what is wrong is not sent, but
 * shown at its fields, red, with a red toast; so is what the API refuses. An item someone else saved
 * meanwhile (a 412) is not overwritten, and the form offers to load the new version; a page that follows the item
 * gives each version saved meanwhile as `latest`, and the form takes it in under its own changes, says so in a toast
 * ("saved by"), marks each field both changed at its row (ours kept, theirs shown, to take or not), and lists in a
 * notice what we had changed in a part the saved version no longer has (it is set aside: not saved). A save that
 * worked is told in a toast (`useToasts`). With `onDeleted`, an item being edited has Delete too, which asks first
 * (`DeleteDialog`), or says why it cannot be deleted.
 *
 * Under a `RoomFormProvider` for its item, the form is of the item's room (several people edit one draft): Save asks
 * the room to save its draft as this person (`RoomFormState.save`), and nothing is sent from here. A version saved
 * just before (the room's `stale`) has been taken in by then, and a notice asks to look and save again. Leaving such
 * a form discards nothing while someone else is in it, and asks nothing; the last one out with changes not saved is
 * asked (`LeaveRoomDialog`: stay, leave them in the form, or discard them). A form opened on changes that were left
 * so says whose they were and since when, with "Discard changes" (`RoomFormState.kept`).
 *
 * Save is on only when the item has changed (`ItemFormState.changed`). A form with changes asks before the page is left
 * (`guardLeaving`, and the browser's own warning when the page is closed or reloaded): stay, leave without saving, or,
 * for a new head document that is not an entity, stash it and leave (`StashDialog`). Such a document also has a Stash
 * button beside Save (`onStashed`). See implementation_docs/interface-features.md
 */
export function ItemForm(props: ItemFormProps) {
  const Console = useComponent("Console");
  const ReferenceChip = useComponent("ReferenceChip");
  const api = useApi();
  const definitions = useModels();
  const modules = useModules();
  const { t, modelName, fieldName, language } = useTranslations();
  const nameOf = useItemName();
  // (the draft of a room that several people edit, if the page gave one for this item (`RoomFormProvider`): the room
  // then keeps the versions, and the form makes no state of its own)
  const room = useRoomForm(untrack(() => (props.version === undefined ? undefined : String(props.initial.id))));
  const state = room ?? createItemFormState(untrack(() => props.initial), {
    headId: untrack(() => (props.version === undefined ? undefined : String(props.initial.id))),
    binder: createFormHooks(definitions, modules.labelFormatter),
    // (a new item has nothing to save while it is blank, whatever it was started with: a value a module filled in is
    // there to be saved)
    baseline: untrack(() => props.baseline ?? (props.version === undefined ? blankItem(definitions, props.type) : undefined)),
    // (what would be sent: a field typed in and emptied again is no change)
    comparable: (item) => comparableItem(definitions, item),
    definitions,
  });
  const model = () => getModel(definitions, props.type);
  // (while a save is being sent: it goes back to false when the save is over, whatever the answer)
  const [saving, setSaving] = createOptimistic(false);
  const [stale, setStale] = createSignal(false);
  const toasts = useToasts();
  // (saved, deleted or stashed: the page may go without asking, and what is saved underneath is no longer taken in)
  let done = false;
  // (the version an update is based on: the one the form was opened at, then each saved since that it took in)
  const [version, setVersion] = createSignal(untrack(() => props.version));
  // (the parts we had changed that a saved version no longer has, each with the fields we had changed in it: shown
  // until the notice is closed)
  const [setAside, setSetAside] = createSignal<SetAside[]>([]);
  // (in a room: the serial of the newest saved version that was told, or was there when the form opened; and of the
  // newest part set aside whose notice was closed)
  let told = untrack(() => room?.room().saved?.serial ?? -1);
  // (while a save of ours is with the room: a version it tells of meanwhile is ours, unless the save was not made,
  // and is then told after it)
  let ownSave = false;
  const held: { back?: { serial: number; by: string | null; with?: string[] } } = {};
  const takeHeld = () => {
    const back = held.back;
    held.back = undefined;
    return back;
  };
  const [closedTo, setClosedTo] = createSignal(-1);
  const asideShown = (): SetAside[] => (room ? room.room().setAside.filter((part) => part.serial > closedTo()) : setAside());
  const closeAside = () => {
    if (room) setClosedTo(Math.max(-1, ...untrack(() => room.room().setAside).map((part) => part.serial)));
    else setSetAside([]);
  };
  // (said once, in the language the page is in now)
  // (`others`: those whose changes the version wrote beside who saved it)
  const tellSaved = (label: string, by: string | undefined, others: string[] = []) =>
    untrack(() => {
      const named = { type: modelName(props.type), label, user: by ?? "", others: others.join(", ") };
      toasts?.show(
        by === undefined
          ? t("toast_saved_meanwhile", "{type} “{label}” was saved while you were editing", named)
          : others.length > 0
            ? t("toast_saved_by_with", "{type} “{label}” saved by {user}, with {others}", named)
            : t("toast_saved_by", "{type} “{label}” saved by {user}", named),
      );
    });
  const tellOf = (saved: { serial: number; by: string | null; with?: string[] }) => {
    told = saved.serial;
    tellSaved(String(untrack(() => state.get(["label"])) ?? ""), saved.by ?? undefined, saved.with);
  };
  if (room) {
    createEffect(
      () => {
        const saved = room.room().saved;
        return saved ? { ...saved } : undefined;
      },
      (saved) => {
        // (`done`: our own save, seen before the page has gone on)
        if (done || !saved || saved.serial <= told) return;
        if (ownSave) held.back = saved;
        else tellOf(saved);
      },
    );
  }
  createEffect(
    () => props.latest,
    (latest) => {
      const meta = latest?.meta as { version?: unknown; updatedBy?: unknown; updatedWith?: unknown } | undefined;
      const saved = meta?.version;
      // (`done`: our own save, seen by the page before it has gone on)
      if (done || !latest || typeof saved !== "number" || saved === untrack(version)) return;
      const by = typeof meta?.updatedBy === "string" && meta.updatedBy !== "" ? meta.updatedBy : undefined;
      const result = state.takeIn(latest, by);
      citedBase = latest;
      setVersion(saved);
      // (what a save was refused for is no longer so: it is based on the new version now)
      setStale(false);
      if (result.setAside.length > 0) setSetAside((all) => [...all, ...result.setAside]);
      const others = Array.isArray(meta?.updatedWith) ? meta.updatedWith.filter((name) => typeof name === "string") : [];
      tellSaved(String(latest.label ?? ""), by, others);
    },
  );
  const wherePath = (path: Path) =>
    path.map((key) => (typeof key === "number" ? `#${key + 1}` : fieldName("", key))).join(" › ");
  // (the fields of a part that we had changed, with what we had written)
  const writtenIn = (part: SetAside) =>
    Object.keys(part.ours)
      .filter((key) => key !== "meta" && JSON.stringify(part.ours[key]) !== JSON.stringify(part.base[key]))
      .map((key) => ({ key, value: part.ours[key] }));
  // (what a save would change, or was refused for, of what other documents cite: `CitedDialog` asks)
  const [cited, setCited] = createSignal<{ changed: CitingDocument[]; removed: CitingDocument[] }>();
  // Who cites the document and its parts, read once for the notice above the fields, the locks on the parts cited
  // (`CitedLock`: not removed or cut), and the question before a save that changes one. Nothing until it is read
  const headId = untrack(() => (props.version === undefined ? undefined : String(props.initial.id)));
  const citing = createMemo(
    (): CitedBy[] | Promise<CitedBy[]> =>
      headId === undefined || model()?.kind !== "Document"
        ? []
        : citedBy(api, props.type, headId).then(
            (rows) => (Array.isArray(rows) ? rows : []),
            // (a help: without it the save's refusal still asks)
            (): CitedBy[] => [],
          ),
    { loadingValue: [] as CitedBy[] },
  );
  const citedParts = citedPartsOf(citing, headId, untrack(() => props.type));
  // (the saved version the form is based on, which a save is compared with: the one it was opened at, then each it
  // took in. In a room, the one it was opened at while the room is still based on it: after another's save the form
  // does not have it, and the save's refusal asks instead)
  let citedBase: FormData | undefined = untrack(() => props.initial);
  const openedAt = untrack(() => props.version);
  const basedOn = (): FormData | undefined => (room ? (room.now().version === openedAt ? citedBase : undefined) : citedBase);
  let formElement: HTMLFormElement | undefined;
  const checks = useSaveChecks(state, () => formElement);
  const creating = () => props.version === undefined;
  // (a new entity made on its own: the companions offered so, implementation_docs/companion-documents.md)
  const companions = untrack(() => creating() && model()?.kind === "Entity")
    ? useCompanions(untrack(() => props.type), state, null, () => formElement)
    : undefined;
  // (tells the clipboard bar there is somewhere to paste, for as long as the page has this)
  const clipboard = useClipboard();
  onSettled(() => clipboard?.registerForm());
  const label = () => {
    const given = state.get(["label"]);
    return typeof given === "string" && given !== "" ? given : undefined;
  };

  // A new head document can be stashed, to be finished later; and what the page may do before it is left
  const stash = useStash();
  const stashedKey = untrack(() => props.stashed?.key);
  const canStash = () => creating() && !!stash && model() !== undefined && model()!.kind !== "Entity";
  const mayLeave = () => done || (!state.edited() && !companions?.edited());
  // (the dialog open: leaving, with how to go on, or stashing from the button)
  const [asking, setAsking] = createSignal<{ leave?: () => void }>();
  const guardLeaving = untrack(() => props.guardLeaving);
  onSettled(() => {
    const unguard = guardLeaving?.((leave) => {
      if (!room) {
        if (mayLeave()) return true;
        setAsking({ leave });
        return false;
      }
      room.flush();
      // (asked plainly, not of the store: what was typed a moment ago counts at once)
      if (done || (!room.ahead() && !room.now().changed)) return true;
      // (there are changes: whether this is the last one out is known once the room has all that was made here.
      // While someone else is in the form they stay with them, and nothing is asked)
      void room.settled().then(() => {
        const now = room.now();
        if (done || !now.changed || now.members > 1) {
          done = true;
          leave();
        } else setAsking({ leave });
      });
      return false;
    });
    const warn = (event: BeforeUnloadEvent) => {
      if (room) {
        room.flush();
        if (done || room.now().members > 1 || (!room.ahead() && !room.now().changed)) return;
      } else if (mayLeave()) return;
      event.preventDefault();
      event.returnValue = "";
    };
    window.addEventListener("beforeunload", warn);
    const unmark = stashedKey ? stash?.markOpen(stashedKey) : undefined;
    return () => {
      window.removeEventListener("beforeunload", warn);
      unmark?.();
      unguard?.();
    };
  });
  // In a room: what is not saved is given up, for everyone (the room does not do it while another person is in it)
  async function discardDraft(): Promise<boolean> {
    if (!room) return false;
    let result: Awaited<ReturnType<typeof room.discard>> | undefined;
    try {
      result = await room.discard();
    } catch {
      result = undefined;
    }
    if (result && "discarded" in result) {
      if (result.discarded) return true;
      toasts?.show(
        t("discard_others", "Nothing was discarded: {users} is in the form now", { users: result.others.join(", ") }),
        "error",
      );
      return false;
    }
    if (result?.status === "ended") return false;
    toasts?.show(t("discard_unsent", "Nothing was discarded: the form could not be reached. Try again in a moment."), "error");
    return false;
  }
  // (the changes this form found when it was opened, left by whoever was in it last: told until the notice is
  // closed, or there is nothing left to save)
  const [keptClosed, setKeptClosed] = createSignal(false);
  if (room?.kept) {
    createEffect(
      () => room.room().changed,
      (changed) => {
        if (!changed) setKeptClosed(true);
      },
    );
  }
  const keptShown = () => (room?.kept && !keptClosed() ? room.kept : undefined);

  function stashNow(given: string) {
    if (!stash) return;
    // (the label given goes into the form too; the stash has it at once, as the form's store may not yet)
    if (label() !== given) state.set(["label"], given);
    stash.put({ key: stashedKey, type: props.type, label: given, value: { ...state.plain(), label: given } });
    done = true;
    toasts?.show(t("toast_stashed", "{type} “{label}” stashed", { type: modelName(props.type), label: given }));
  }
  function stashFromButton() {
    const given = label();
    if (!given) {
      setAsking({});
      return;
    }
    stashNow(given);
    props.onStashed?.();
  }

  // (how a new item is sent instead of being made, if an interface module has said: `NewItemForm.sendBy`)
  let sender: Parameters<NewItemForm["sendBy"]>[0] = untrack(() => props.sendBy);
  const newItemForm: NewItemForm = {
    get: (path) => state.get(path),
    set: (path, value) => state.set(path, value),
    sendBy: (given) => {
      sender = given;
    },
  };

  // Sends the item: a create, or an update of the version it was loaded at. What comes of it is the caller's
  // (`save`), once it is over: a toast and `onSaved`, or what is wrong shown at the fields
  const send = action(function* (
    body: FormData,
    companionsSent: { name: string; document: FormData }[],
    acknowledge?: "changes" | "removals",
  ) {
    setSaving(true);
    if (props.version === undefined && companionsSent.length > 0) {
      delete body.type;
      return (yield createWithCompanions(api, props.type, body, companionsSent)) as {
        item: Summary;
        companions: Summary[];
      };
    }
    if (props.version === undefined && sender) {
      return { item: (yield sender(body)) as Summary, companions: [] as Summary[] };
    }
    if (props.version === undefined) {
      // (the type of what is made is the address's: the body of a create has none of its own)
      delete body.type;
      return { item: (yield createItem(api, props.type, body)) as Summary, companions: [] as Summary[] };
    }
    const item = (yield updateItem(
      api,
      props.type,
      String(props.initial.id),
      body,
      untrack(version) ?? props.version,
      acknowledge,
    )) as Summary;
    return { item, companions: [] as Summary[] };
  });
  // In a room it is the room that saves: its draft, as this person, based on the version it has. The browser sends
  // nothing but the word
  const sendRoom = action(function* (acknowledge?: "changes" | "removals") {
    setSaving(true);
    return (yield room!.save(acknowledge)) as RoomSaveResult;
  });
  // (what the item was saved as, or nothing: what is wrong is then shown, as for any save. A room that has ended
  // says so in place of the form)
  async function saveInRoom(acknowledge?: "changes" | "removals"): Promise<Summary | undefined> {
    ownSave = true;
    held.back = undefined;
    let result: RoomSaveResult | undefined;
    try {
      result = await sendRoom(acknowledge);
    } catch (error) {
      const citing = citedRefusal(error);
      if (citing) setCited(citing);
      else checks.refused(error);
    }
    if (result?.status === "saved") return result.item;
    ownSave = false;
    // (a version saved meanwhile, by someone else: said now)
    const meanwhile = takeHeld();
    if (meanwhile && meanwhile.serial > told) tellOf(meanwhile);
    if (result?.status === "stale") setStale(true);
    else if (result?.status === "unsent") {
      toasts?.show(
        t("save_unsent", "Not saved: your last changes could not be sent. Try again in a moment."),
        "error",
      );
    }
    return undefined;
  }

  async function save(acknowledge?: "changes" | "removals") {
    if (!state.changed()) return;
    setStale(false);
    setCited(undefined);
    if (!checks.check()) return;
    // (`null`: a companion that is filled in has something wrong, shown in it, and nothing is saved. Not `?? []`,
    // which would save the entity without it)
    const companionsSent = companions ? companions.prepare() : [];
    if (companionsSent === null) return;
    // (it changes or removes what published documents cite: asked first, and saved with the answer. What the form
    // cannot tell is refused by the save, and asked then)
    const base = acknowledge === undefined && headId !== undefined ? basedOn() : undefined;
    if (base) {
      const found = citedChanges(definitions, base, state.plain(), untrack(citing), headId!, props.type);
      if (found.changed.length > 0 || found.removed.length > 0) {
        setCited(found);
        return;
      }
    }
    if (companionsSent.length > 0 && sender) {
      // (a module sends the entity its own way: what is written with it cannot go that way too)
      toasts?.show(
        t("companion_not_sent", "Not saved: this {type} is sent another way, and cannot be made with what is filled in under it", {
          type: modelName(props.type),
        }),
        "error",
      );
      return;
    }
    let made: { item: Summary; companions: Summary[] };
    if (room) {
      const item = await saveInRoom(acknowledge);
      if (!item) return;
      made = { item, companions: [] };
    } else {
      try {
        made = await send(cleanForSave(definitions, state.plain()), companionsSent, acknowledge);
      } catch (error) {
        // (it changes what other documents cite: asked about, and saved again if the answer is yes)
        const citing = citedRefusal(error);
        if (citing) setCited(citing);
        else if (error instanceof ApiError && error.status === 412) setStale(true);
        else if (!companions?.refused(error, checks)) checks.refused(error);
        return;
      }
    }
    const saved = made.item;
    if (stashedKey) stash?.remove(stashedKey);
    done = true;
    const named = { type: modelName(saved.type), label: saved.label };
    toasts?.show(
      props.version === undefined
        ? (companions?.madeText(made) ?? t("toast_created", "{type} “{label}” created", named))
        : t("toast_saved", "{type} “{label}” saved", named),
    );
    props.onSaved(saved);
  }

  // Cmd/Ctrl+S is the Save button. (Taken even when there is nothing to save: the browser's own dialog for saving the
  // page is never what is meant here)
  onSettled(() => {
    const onKey = (event: KeyboardEvent) => {
      if (!isSaveShortcut(event)) return;
      event.preventDefault();
      if (!event.repeat && !dialogIsOpen() && !saving()) void save();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  });

  // (what was typed goes to the room when its box is left, without waiting for the pause: a button pressed next
  // reads it in the item. On the document: a box in a dialog is not inside the form's element)
  if (room) {
    onSettled(() => {
      const left = () => room.flush();
      document.addEventListener("focusout", left);
      return () => document.removeEventListener("focusout", left);
    });
  }

  // (`show` is read once: it is where the page scrolls to when the form first shows)
  return (
    <RevealProvider value={() => untrack(() => props.show ?? null)}>
      <ItemFormProvider state={state}>
        <CitedPartsProvider value={citedParts}>
          <Console
            type={props.type}
            label={label()}
            formMode={creating() ? "new" : "edit"}
            meta={props.meta}
            item={creating() ? undefined : { type: props.type, id: String(props.initial.id) }}
            page="edit"
          >
            <Show when={room}>
              {(joined) => <RoomEditors present={joined().room().present} self={joined().room().member} />}
            </Show>
            <Show when={state.folds.any()}>
              <ConsoleButton
                label={state.folds.allFolded() ? t("unfold_all", "Unfold all") : t("fold_all", "Fold all")}
                onClick={state.folds.toggle}
              >
                <svg
                  viewBox="0 0 24 24"
                  class="size-5 select-none fill-none stroke-current stroke-[1.5]"
                  stroke-linecap="square"
                  aria-hidden="true"
                >
                  <path d={state.folds.allFolded() ? "M7 9l5-5 5 5M7 15l5 5 5-5" : "M7 4l5 5 5-5M7 20l5-5 5 5"} />
                </svg>
              </ConsoleButton>
            </Show>
            <Show when={creating() && model()}>
              {(made) => <NewItemActions type={props.type} model={made()} form={newItemForm} />}
            </Show>
            <Show when={!creating() && props.onDeleted}>
              <DeleteButton
                type={props.type}
                id={String(props.initial.id)}
                // (what to call it: the label, or the start of its text; read when the dialog opens)
                label={itemTitle(definitions, { ...state.plain(), type: props.type })}
                version={room ? room.room().version : (version() ?? props.version)}
                onDeleted={() => {
                  done = true;
                  props.onDeleted?.();
                }}
              />
            </Show>
            <ConsoleButton label={t("cancel", "Cancel")} onClick={props.onCancel} tone="danger">
              <CloseIcon />
            </ConsoleButton>
            <Show when={canStash() && props.onStashed}>
              <ConsoleButton label={t("stash_this", "Stash this")} disabled={!state.edited()} onClick={stashFromButton}>
                <StashIcon class="size-5" />
              </ConsoleButton>
            </Show>
            <ConsoleButton
              label={t("save", "Save")}
              text
              disabled={saving() || !state.changed()}
              tone={model()?.kind === "Entity" ? "entity" : "document"}
              onClick={() => void save()}
            >
              <svg
                viewBox="0 0 24 24"
                class="size-5 select-none fill-none stroke-current stroke-[1.5]"
                stroke-linecap="square"
                aria-hidden="true"
              >
                <path d="M5 12.5l4.5 4.5L19 7.5" />
              </svg>
            </ConsoleButton>
          </Console>
          <form
            ref={formElement}
            class="@container flex flex-col gap-6"
            aria-label={t("edit_form", "{type} form", { type: modelName(props.type) })}
            onSubmit={(event) => {
              event.preventDefault();
              void save();
            }}
          >
            <Show when={props.stashed && props.stashed.gone.length > 0}>
              <div
                role="alert"
                class="flex flex-wrap items-center gap-2 rounded-xs border-[0.5px] border-amber-700/60 bg-amber-100/70 p-3 text-sm"
              >
                <span>
                  {t("stash_gone", "These were referred to when this was stashed, and are no longer there: they have been taken out.")}
                </span>
                <For each={props.stashed!.gone}>
                  {(reference) => <ReferenceChip type={reference.type} label={nameOf(reference)} />}
                </For>
              </div>
            </Show>
            <Show when={cited()}>
              {(citing) => (
                <CitedDialog
                  changed={citing().changed}
                  removed={citing().removed}
                  onClose={() => setCited(undefined)}
                  onSave={(acknowledge) => void save(acknowledge)}
                />
              )}
            </Show>
            <Show when={!creating() && model()?.kind === "Document"}>
              <CitedByNotice type={props.type} id={String(props.initial.id)} editing rows={citing} />
            </Show>
            <Show when={stale()}>
              <div
                role="alert"
                class="flex items-center gap-4 rounded-xs border-[0.5px] border-amber-700/60 bg-amber-100/70 p-3 text-sm"
              >
                <Show
                  when={!room}
                  fallback={
                    <span data-testid="stale-taken-in">
                      {t(
                        "stale_taken_in",
                        "Not saved: this item was saved by someone else just before. Nothing was overwritten. What they saved is in the form now, with the changes made here kept: look at it, and save again.",
                      )}
                    </span>
                  }
                >
                  <span>
                    {t(
                      "stale_version",
                      "Someone has saved this item since you opened it. Nothing was overwritten: load the new version, and make your changes again.",
                    )}
                  </span>
                  <button type="button" class={buttonClass("ordinary")} onClick={() => props.onReload?.()}>
                    {t("reload", "Load the new version")}
                  </button>
                </Show>
              </div>
            </Show>
            <Show when={keptShown()}>
              {(kept) => (
                <div
                  role="alert"
                  data-testid="kept-draft"
                  class="flex flex-wrap items-center gap-x-4 gap-y-2 rounded-xs border-[0.5px] border-amber-700/60 bg-amber-100/70 p-3 text-sm"
                >
                  <span>
                    <Show
                      when={kept().by.length > 0}
                      fallback={t(
                        "kept_draft_unnamed",
                        "This form has changes that were not saved, left here {when}. They are in the form now: save them, go on from them, or discard them.",
                        { when: readableTime(new Date(kept().since).toISOString(), language()) },
                      )}
                    >
                      {t(
                        "kept_draft",
                        "This form has changes that were not saved, made by {users} and left here {when}. They are in the form now: save them, go on from them, or discard them.",
                        { users: kept().by.join(", "), when: readableTime(new Date(kept().since).toISOString(), language()) },
                      )}
                    </Show>
                  </span>
                  <Show
                    when={room!.room().editors.length <= 1}
                    fallback={<span>{t("kept_draft_others", "Others are in the form now, so nothing can be discarded.")}</span>}
                  >
                    <button
                      type="button"
                      class={buttonClass("danger")}
                      onClick={() =>
                        void discardDraft().then((discarded) => {
                          if (!discarded) return;
                          setKeptClosed(true);
                          toasts?.show(t("toast_discarded", "Changes discarded"));
                        })
                      }
                    >
                      {t("discard_changes", "Discard changes")}
                    </button>
                  </Show>
                  <button type="button" class={buttonClass("ordinary")} onClick={() => setKeptClosed(true)}>
                    {t("set_aside_close", "Close this notice")}
                  </button>
                </div>
              )}
            </Show>
            <Show when={asideShown().length > 0}>
              <div
                role="alert"
                data-set-aside=""
                class="flex flex-col items-start gap-2 rounded-xs border-[0.5px] border-amber-700/60 bg-amber-100/70 p-3 text-sm"
              >
                <span>
                  {t(
                    "set_aside",
                    "You had changed these parts, and the version saved meanwhile no longer has them. What you had written in them is not in the form, and will not be saved:",
                  )}
                </span>
                <ul class="flex flex-col gap-1.5">
                  <For each={asideShown()}>
                    {(part) => (
                      <li class="flex flex-wrap items-center gap-x-2 gap-y-1">
                        <span class="text-xs font-semibold text-slate-600 uppercase">{wherePath(part.path)}</span>
                        <SavedValue value={part.ours} />
                        <For each={writtenIn(part)}>
                          {(written) => (
                            <span class="inline-flex flex-wrap items-center gap-1">
                              <span class="text-xs text-slate-600">{fieldName(String(part.ours.type ?? ""), written.key)}:</span>
                              <SavedValue value={written.value} />
                            </span>
                          )}
                        </For>
                      </li>
                    )}
                  </For>
                </ul>
                <button type="button" class={buttonClass("ordinary")} onClick={closeAside}>
                  {t("set_aside_close", "Close this notice")}
                </button>
              </div>
            </Show>
            <Show when={model()}>
              <ItemFields
                model={model()!}
                path={() => []}
                focusLabel={creating()}
                title
                newItem={creating() ? newItemForm : undefined}
                editing={!creating()}
              />
            </Show>
            <Show when={companions && companions.forms.length > 0}>
              <CompanionSections forms={companions!.forms} entity={props.type} />
            </Show>
          </form>
          <Show when={room && asking()}>
            {(open) => (
              <LeaveRoomDialog
                keepMs={room!.room().keepMs}
                onLeave={() => {
                  const leave = open().leave;
                  done = true;
                  setAsking(undefined);
                  leave?.();
                }}
                onDiscard={() => {
                  const leave = open().leave;
                  setAsking(undefined);
                  void discardDraft().then((discarded) => {
                    if (!discarded) return;
                    done = true;
                    toasts?.show(t("toast_discarded", "Changes discarded"));
                    leave?.();
                  });
                }}
                onClose={() => setAsking(undefined)}
              />
            )}
          </Show>
          <Show when={!room && asking()}>
            {(open) => (
              <StashDialog
                type={props.type}
                label={label()}
                leaving={open().leave !== undefined}
                canStash={canStash()}
                onStash={(given) => {
                  const leave = open().leave;
                  stashNow(given);
                  setAsking(undefined);
                  if (leave) leave();
                  else props.onStashed?.();
                }}
                onLeave={() => {
                  const leave = open().leave;
                  done = true;
                  setAsking(undefined);
                  leave?.();
                }}
                onClose={() => setAsking(undefined)}
              />
            )}
          </Show>
        </CitedPartsProvider>
      </ItemFormProvider>
    </RevealProvider>
  );
}

export default ItemForm;
