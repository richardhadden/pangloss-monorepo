import {
  callRenewed,
  canEdit,
  canUpdate,
  createFeedReader,
  createFormHooks,
  createInBrowser,
  createRoomFormState,
  getEditView,
  loadFormParts,
  PageTitle,
  preload,
  references,
  RequireLogin,
  RoomFormProvider,
  roomSource,
  useComponent,
  useModels,
  useModules,
  useToasts,
  useTranslations,
  Spinner,
  PageFrame,
  buttonClass,
} from "@pangloss/interface-core";
import type { ChangeRefused, HeadView, LiveSource, RoomFeedAnswer, RoomLink, Summary } from "@pangloss/interface-core";
import { invoke } from "@solidjs/web/server-functions";
import { useNavigate, useSearchParams } from "@solidjs/router";
import type { RouteProps } from "@solidjs/router";
import { createEffect, createMemo, createSignal, Errored, Loading, onSettled, refresh, Show, untrack } from "solid-js";
import { apiClient, renewSession } from "../api";
import { attendRoom, changeRoom, claimRoom, discardRoom, restoreRoom, roomFeed, saveRoom, settleRoom } from "../room";
import { revalidateAll } from "../queries";
import { useLeaveGuard } from "../leaving";
import { ScrollToNested } from "../ScrollToNested";

// Change an item: /Person/<id>/edit (`?show=<id>`: of a document inside it, to scroll to; its own page's
// edit button comes here, as such a document is edited only as a part of the one it is in). Only for someone logged in.
//
// The form is of the item's **room** (implementation_docs/live-editing-plan.md, stage 2): the draft that everyone who
// has this page open edits together, kept on the interface's server and saved by whoever presses Save (the room
// writes its draft as that person: `saveRoom`). The page
// reads the item first, as any page does (the title, and what the API refuses, are drawn on the server); the form is
// drawn in the browser only, from the first answer of the room's feed, since the draft may already differ from what
// is saved. The room follows the item: a version saved underneath (a worker, another person, a restore) is taken in
// under the draft for everyone. An item that is deleted or merged into another while the form is open has no form any
// more: a notice is in its place (`Ended`). One made another class in place is edited as that class: the page goes
// to its form there, and says so.

/** Does `go` once it is on the page: when what was there before it, the form, has gone, and no longer asks before the page is left */
function Then(props: { go: () => void }) {
  onSettled(() => untrack(() => props.go()));
  return null;
}

/** What is in the place of the form of an item that was deleted, or merged into another, while it was open */
function Ended(props: { type: string; label: string; into?: Summary; merged: boolean }) {
  const ReferenceChip = useComponent("ReferenceChip");
  const { t, modelName } = useTranslations();
  const named = () => ({ type: modelName(props.type), label: props.label });
  return (
    <div
      role="alert"
      data-testid="edit-ended"
      class="flex flex-wrap items-center gap-2 rounded-xs border-[0.5px] border-amber-700/60 bg-amber-100/70 p-3 text-sm"
    >
      <Show
        when={props.merged}
        fallback={
          <span>
            {t(
              "edit_ended_deleted",
              "{type} “{label}” was deleted while you were editing it. What you had not saved is not kept.",
              named(),
            )}
          </span>
        }
      >
        <span>
          {t(
            "edit_ended_merged",
            "{type} “{label}” was merged into another while you were editing it, and is no longer changed by itself. What you had not saved is not kept. It is now:",
            named(),
          )}
        </span>
        <Show when={props.into}>
          {(into) => (
            <ReferenceChip
              type={into().type}
              label={into().label}
              href={`/${into().type}/${encodeURIComponent(into().id)}`}
            />
          )}
        </Show>
      </Show>
      <a class={buttonClass("ordinary")} href={`/${props.type}`}>
        {t("edit_ended_list", "To the list")}
      </a>
    </div>
  );
}

/** The form over the room, once its feed has answered */
function EditRoom(props: { link: RoomLink; loaded: HeadView; show: string | undefined; onReload: () => void }) {
  const ItemForm = useComponent("ItemForm");
  const navigate = useNavigate();
  const guardLeaving = useLeaveGuard();
  const definitions = useModels();
  const modules = useModules();
  const toasts = useToasts();
  const { t, modelName } = useTranslations();
  const loaded = untrack(() => props.loaded);
  const link = untrack(() => props.link);
  // (a change that was shown and is taken back. An ended room says so in place of the form)
  const refused = (why: ChangeRefused, by?: string) => {
    if (why === "ended") return;
    toasts?.show(
      untrack(() =>
        why === "claimed"
          ? t("change_refused_claimed", "Not changed: {user} is writing in that field. Your change has been taken back", { user: by ?? "" })
          : why === "gone"
          ? t("change_refused_gone", "Not changed: what you were changing is no longer in the form (someone removed it)")
          : why === "too_large"
          ? t("change_refused_too_large", "Not changed: there is too much in this form that is not saved. Save it, and make the change again")
          : why === "too_fast"
          ? t("change_refused_too_fast", "Not changed: too many changes were made at once. Your change has been taken back")
          : why === "unreachable"
            ? t("change_refused_unreachable", "Your last change could not be sent, and has been taken back")
            : t("change_refused", "That change was not taken, and has been taken back"),
      ),
      "error",
    );
  };
  const state = createRoomFormState({
    definitions,
    link,
    binder: createFormHooks(definitions, modules.labelFormatter),
    onRefused: refused,
    // (the room was made again under the form: the server started again)
    onRemade: (what) =>
      toasts?.show(
        untrack(() =>
          what === "given"
            ? t("room_remade_given", "The server was restarted. What had not been saved is still here, from this form")
            : t("room_remade_lost", "The server was restarted, and this item was saved meanwhile: what had not been saved is lost"),
        ),
        what === "given" ? "success" : "error",
      ),
  });
  // (the form's own save or delete, after which the page goes on and nothing more is said)
  let going = false;
  // (how the item has ended as what the form is of, and the entity it was merged into, once read)
  const ended = createMemo(() => {
    const ending = state.room().ended;
    return ending ? { ...ending } : undefined;
  });
  const [into, setInto] = createSignal<Summary>();
  createEffect(
    () => {
      const ending = ended();
      return ending?.kind === "merged" ? ending.into : undefined;
    },
    (id) => {
      if (!id || going) return;
      references(apiClient(), [id])
        .then(([found]) => setInto(() => found))
        // (not read: the notice is without it)
        .catch(() => undefined);
    },
  );
  // (the item is of another class now: its form is that class's, made from the item as it is)
  const editAs = (type: string) => {
    toasts?.show(
      t("edit_reclassed", "{was} “{label}” is now a {type}, and is edited as one. What you had not saved is not kept.", {
        was: modelName(loaded.type),
        type: modelName(type),
        label: loaded.label ?? "",
      }),
      "error",
    );
    void revalidateAll();
    navigate(`/${type}/${encodeURIComponent(loaded.id)}/edit`, { replace: true });
  };
  const reclassed = () => {
    const ending = ended();
    return ending?.kind === "reclassed" ? ending.type : undefined;
  };
  return (
    <Show
      when={!ended() || going}
      fallback={
        <Show
          when={reclassed()}
          fallback={<Ended type={loaded.type} label={loaded.label ?? ""} merged={ended()?.kind === "merged"} into={into()} />}
        >
          {(type) => <Then go={() => editAs(type())} />}
        </Show>
      }
    >
      <RoomFormProvider state={state}>
      <ItemForm
        type={loaded.type}
        initial={link.first.draft}
        version={link.first.version}
        meta={(state.get(["meta"]) as HeadView["meta"] | undefined) ?? loaded.meta}
        guardLeaving={guardLeaving}
        show={props.show}
        onSaved={(saved) => {
          going = true;
          void revalidateAll();
          navigate(`/${saved.type}/${encodeURIComponent(saved.id)}`);
        }}
        onCancel={() => navigate(`/${loaded.type}/${encodeURIComponent(loaded.id)}`)}
        onDeleted={() => {
          going = true;
          void revalidateAll();
          navigate(`/${loaded.type}`, { replace: true });
        }}
        onReload={props.onReload}
      />
      </RoomFormProvider>
      <ScrollToNested id={props.show} />
    </Show>
  );
}

/** Joins the room of the item (the feed is the membership: it is left when the page is) and draws the form from its first answer */
function EditTogether(props: { loaded: HeadView; show: string | undefined; onReload: () => void }) {
  const ErrorMessage = useComponent("ErrorMessage");
  const loaded = untrack(() => props.loaded);
  const read = createFeedReader<RoomFeedAnswer>(
    // (typed as the server's function, which answers a promise; in the browser, where this runs, it is the feed itself)
    // (connected only while the tab can be seen: hidden, the person is away, and comes back to their place)
    (signal) =>
      roomSource(
        (connection, token) =>
          (token === undefined
            ? invoke(roomFeed, { signal: connection }, loaded.type, loaded.id)
            : invoke(roomFeed, { signal: connection }, loaded.type, loaded.id, token)) as unknown as LiveSource<RoomFeedAnswer>,
        (token, away) => attendRoom(loaded.id, token, away),
        signal,
      ),
    apiClient(),
  );
  const definitions = useModels();
  const modules = useModules();
  const link = createMemo(async (): Promise<RoomLink> => {
    // (one connection for as long as the page is there: its first answer here, the rest read by the form's store)
    const answers = read();
    // (what the modules draw in a form is loaded before there is a form: `loadFormParts` says why)
    const [first] = await Promise.all([answers.next(), loadFormParts(modules, definitions, loaded.type)]);
    if (first.done) throw new Error("the feed of the item's room ended before it said anything");
    return {
      first: first.value,
      rest: () => answers,
      change: (token, changes) => changeRoom(loaded.id, token, changes),
      restore: (token, version, changes) => restoreRoom(loaded.id, token, version, changes),
      settle: (token, steps) => settleRoom(loaded.id, token, steps),
      // (written as whoever saves: a cookie that ran out is renewed, and the save asked for once more)
      save: (token, acknowledge) =>
        callRenewed(
          // (an argument that is not given is not sent: `undefined` is not JSON, and the call would be refused)
          () => (acknowledge ? saveRoom(loaded.type, loaded.id, token, acknowledge) : saveRoom(loaded.type, loaded.id, token)),
          renewSession,
        ),
      discard: (token) => discardRoom(loaded.id, token),
      claim: (token, address) => claimRoom(loaded.id, token, address),
    };
  });
  return (
    <Errored fallback={(error) => <ErrorMessage error={error()} />}>
      <Loading fallback={<Waiting />}>
        <Show when={link()} keyed>
          {(joined) => <EditRoom link={joined} loaded={loaded} show={props.show} onReload={props.onReload} />}
        </Show>
      </Loading>
    </Errored>
  );
}

const Waiting = () => (
  <p class="pt-2 text-slate-500">
    <Spinner class="size-5" />
  </p>
);

/** The form of an item that was read: drawn in the browser only (a feed is opened only there) */
function EditLoaded(props: { loaded: HeadView; show: string | undefined; onReload: () => void }) {
  const inBrowser = createInBrowser();
  return (
    <Show when={inBrowser()} fallback={<Waiting />}>
      <EditTogether loaded={props.loaded} show={props.show} onReload={props.onReload} />
    </Show>
  );
}
export default function EditItem(props: RouteProps<"/:type/:id/edit">) {
  const ItemForm = useComponent("ItemForm");
  const ErrorMessage = useComponent("ErrorMessage");
  const navigate = useNavigate();
  const [search] = useSearchParams();
  const { t, modelName } = useTranslations();
  const item = createMemo(() => {
    // (the form's code is loaded while the item is read)
    preload(ItemForm);
    return getEditView(apiClient(), props.params.type, props.params.id);
  });
  const definitions = useModels();
  const Console = useComponent("Console");
  return (
    <Show
      when={canUpdate(definitions, props.params.type)}
      fallback={
        // (a class that something else writes, a derived document, or one never changed once made: nothing to edit)
        <PageFrame>
          <PageTitle action={t("title_edit", "Edit")} type={props.params.type} />
          <Console type={props.params.type} list />
          <Show
            when={canEdit(definitions, props.params.type)}
            fallback={
              <p data-testid="cannot-edit">
                {t("cannot_edit_not_written", "A {type} is not edited by hand: it is made and kept by what derives it.", {
                  type: modelName(props.params.type),
                })}
              </p>
            }
          >
            <p data-testid="cannot-edit">
              {t("cannot_edit_not_updated", "A {type} is not changed once made: make a new one instead.", {
                type: modelName(props.params.type),
              })}
            </p>
          </Show>
        </PageFrame>
      }
    >
    <RequireLogin onCancel={() => navigate("/", { replace: true })}>
      <PageFrame>
        <PageTitle action={t("title_edit", "Edit")} type={props.params.type} />
        <Errored fallback={(error) => <ErrorMessage error={error()} />}>
          <Loading fallback={<Waiting />}>
            {/* (the form starts from a copy of the item, so it is made once the item is here, and again for a new one) */}
            <Show when={item()} keyed>
              {(loaded) => (
                <>
                <PageTitle action={t("title_edit", "Edit")} type={loaded.type} label={loaded.label} />
                <EditLoaded
                  loaded={loaded}
                  show={typeof search.show === "string" ? search.show : undefined}
                  onReload={() => void refresh(item)}
                />
                </>
              )}
            </Show>
          </Loading>
        </Errored>
      </PageFrame>
    </RequireLogin>
    </Show>
  );
}
