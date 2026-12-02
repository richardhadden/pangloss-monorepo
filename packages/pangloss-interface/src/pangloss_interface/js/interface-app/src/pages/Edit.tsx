import {
  canEdit,
  canUpdate,
  createFeedReader,
  createInBrowser,
  getEditView,
  PageTitle,
  preload,
  RequireLogin,
  useComponent,
  useModels,
  useTranslations,
  Spinner,
  PageFrame,
  whileVisible,
} from "@pangloss/interface-core";
import type { HeadState, HeadView } from "@pangloss/interface-core";
import { invoke } from "@solidjs/web/server-functions";
import { useNavigate, useSearchParams } from "@solidjs/router";
import type { RouteProps } from "@solidjs/router";
import { createEffect, createMemo, createSignal, createStore, Errored, Loading, refresh, Show, untrack } from "solid-js";
import { headStateFeed } from "../feed";
import { apiClient } from "../api";
import { revalidateAll } from "../queries";
import { useLeaveGuard } from "../leaving";
import { ScrollToNested } from "../ScrollToNested";

// Change an item: /Person/<id>/edit (`?show=<id>`: of a document inside it, to scroll to; its own page's
// edit button comes here, as such a document is edited only as a part of the one it is in). Only for someone logged in. The form works on a copy of the
// edit view, and saving sends it back with the version it was loaded at; if someone saved
// meanwhile, the form offers to load the item again (`reload`). That is the rare case: the page follows the item
// (`FollowHead`), and when a version is saved underneath the form (a worker, another person, a restore) it reads
// the new edit view and gives it to the form, which takes it in under its own changes.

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
  const follow = (state: HeadState) => {
    // (an item deleted, merged away or made another class is not read again here: the form is left as it is)
    if (state.deleted || state.mergedInto || state.type !== loaded.type || state.version === asked) return;
    asked = state.version;
    const api = apiClient();
    getEditView(api, loaded.type, loaded.id)
      .then((view) => {
        // (two reads may answer out of order: only a later version is taken)
        if (view.meta.version > (untrack(latest) ?? loaded).meta.version) setLatest(() => view);
      })
      // (not read: the form is as it was, and a save says so if it is stale)
      .catch(() => undefined);
  };
  return (
    <>
      <ItemForm
        type={loaded.type}
        initial={loaded}
        version={loaded.meta.version}
        meta={(latest() ?? loaded).meta}
        latest={latest()}
        guardLeaving={guardLeaving}
        show={props.show}
        onSaved={(saved) => {
          void revalidateAll();
          navigate(`/${saved.type}/${encodeURIComponent(saved.id)}`);
        }}
        onCancel={() => navigate(`/${loaded.type}/${encodeURIComponent(loaded.id)}`)}
        onDeleted={() => {
          void revalidateAll();
          navigate(`/${loaded.type}`, { replace: true });
        }}
        onReload={props.onReload}
      />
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
