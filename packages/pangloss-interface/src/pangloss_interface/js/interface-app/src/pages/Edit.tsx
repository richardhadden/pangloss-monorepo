import {
  canEdit,
  canUpdate,
  createFeedReader,
  createInBrowser,
  getEditView,
  headEnding,
  PageTitle,
  preload,
  references,
  RequireLogin,
  useComponent,
  useModels,
  useToasts,
  useTranslations,
  Spinner,
  PageFrame,
  buttonClass,
  whileVisible,
} from "@pangloss/interface-core";
import type { HeadState, HeadView, Summary } from "@pangloss/interface-core";
import { invoke } from "@solidjs/web/server-functions";
import { useNavigate, useSearchParams } from "@solidjs/router";
import type { RouteProps } from "@solidjs/router";
import { createEffect, createMemo, createSignal, createStore, Errored, Loading, onSettled, refresh, Show, untrack } from "solid-js";
import { headStateFeed } from "../feed";
import { roomApply, roomFeed } from "../spikeRoom";
import { apiClient } from "../api";
import { revalidateAll } from "../queries";
import { useLeaveGuard } from "../leaving";
import { ScrollToNested } from "../ScrollToNested";

// Change an item: /Person/<id>/edit (`?show=<id>`: of a document inside it, to scroll to; its own page's
// edit button comes here, as such a document is edited only as a part of the one it is in). Only for someone logged in. The form works on a copy of the
// edit view, and saving sends it back with the version it was loaded at; if someone saved
// meanwhile, the form offers to load the item again (`reload`). That is the rare case: the page follows the item
// (`FollowHead`), and when a version is saved underneath the form (a worker, another person, a restore) it reads
// the new edit view and gives it to the form, which takes it in under its own changes. An item that is deleted or
// merged into another while the form is open has no form any more: a notice is in its place (`Ended`). One made
// another class in place is edited as that class: the page goes to its form there, and says so.

/** Tells `onState` where the item stands, at first and whenever it changes: one connection to the feed, in the browser only */
function FollowHead(props: { type: string; id: string; onState: (state: HeadState) => void }) {
  const type = untrack(() => props.type);
  const id = untrack(() => props.id);
  const read = createFeedReader<HeadState>(
    (leaving) => whileVisible((signal) => invoke(headStateFeed, { signal }, type, id), leaving),
    apiClient(),
  );
  const [view] = createStore<{ state: HeadState | undefined }>(
    async function* () {
      // (one connection, closed when the page is left: `createFeedReader`)
      for await (const state of read()) yield { state };
    },
    { state: undefined },
    { seedLoadingValue: true },
  );
  createEffect(
    () => (view.state ? { ...view.state } : undefined),
    (state) => {
      if (state) props.onState(state);
    },
  );
  return null;
}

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

/** The form of an item that was read, kept up with what is saved underneath it */
function EditLoaded(props: { loaded: HeadView; show: string | undefined; onReload: () => void }) {
  const ItemForm = useComponent("ItemForm");
  const navigate = useNavigate();
  const guardLeaving = useLeaveGuard();
  const inBrowser = createInBrowser();
  const loaded = untrack(() => props.loaded);
  // (the newest version read since the form was made, and the version of what was read or is being read)
  const [latest, setLatest] = createSignal<HeadView>();
  let asked = loaded.meta.version;
  const toasts = useToasts();
  const { t, modelName } = useTranslations();
  // (how the item has ended as what the form is of, and the entity it was merged into, once read. `going`: the
  // form's own save or delete, after which the page goes on and nothing more is said)
  const [ended, setEnded] = createSignal<{ merged: boolean; reclassed?: string }>();
  const [into, setInto] = createSignal<Summary>();
  let going = false;
  const follow = (state: HeadState) => {
    if (going || untrack(ended)) return;
    const api = apiClient();
    const ending = headEnding(loaded.type, state);
    if (ending) {
      setEnded({ merged: ending.kind === "merged", reclassed: ending.kind === "reclassed" ? ending.type : undefined });
      if (ending.kind === "merged") {
        references(api, [ending.into])
          .then(([found]) => setInto(() => found))
          // (not read: the notice is without it)
          .catch(() => undefined);
      }
      return;
    }
    if (state.version === asked) return;
    asked = state.version;
    getEditView(api, loaded.type, loaded.id)
      .then((view) => {
        // (two reads may answer out of order: only a later version is taken)
        if (view.meta.version > (untrack(latest) ?? loaded).meta.version) setLatest(() => view);
      })
      // (not read: the form is as it was, and a save says so if it is stale)
      .catch(() => undefined);
  };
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
  // SPIKE: `?together=plain|micro`: the form's item is a draft shared through the server
  const [search] = useSearchParams();
  const together = untrack(() => (typeof search.together === "string" ? search.together : undefined));
  const readRoom = createFeedReader<{ serial: number; draft: Record<string, unknown> }>(
    (leaving) => whileVisible((signal) => invoke(roomFeed, { signal }, loaded.type, loaded.id), leaving),
    apiClient(),
  );
  const shared = together
    ? {
        source: () => readRoom(),
        send: (changes: Parameters<typeof roomApply>[1]) => roomApply(loaded.id, changes, Number(untrack(() => search.delay)) || 0),
        mode: together as "plain" | "micro" | "pause",
      }
    : undefined;
  return (
    <>
      <Show
        when={!ended() && (!together || inBrowser())}
        fallback={
          <Show when={ended()}>
          <Show
            when={ended()?.reclassed}
            fallback={<Ended type={loaded.type} label={loaded.label ?? ""} merged={!!ended()?.merged} into={into()} />}
          >
            {(type) => <Then go={() => editAs(type())} />}
          </Show>
          </Show>
        }
      >
      <ItemForm
        type={loaded.type}
        initial={loaded}
        version={loaded.meta.version}
        meta={(latest() ?? loaded).meta}
        latest={together ? undefined : latest()}
        shared={shared}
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
      </Show>
      {/* (a feed is opened only in the browser; one that fails leaves the form as it would be without it) */}
      <Show when={inBrowser()}>
        <Errored fallback={() => null}>
          <Loading>
            <FollowHead type={loaded.type} id={loaded.id} onState={follow} />
          </Loading>
        </Errored>
      </Show>
    </>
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
          <Loading fallback={<p class="pt-2 text-slate-500"><Spinner class="size-5" /></p>}>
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
            <Show when={item()}>
              <ScrollToNested id={typeof search.show === "string" ? search.show : undefined} />
            </Show>
          </Loading>
        </Errored>
      </PageFrame>
    </RequireLogin>
    </Show>
  );
}
