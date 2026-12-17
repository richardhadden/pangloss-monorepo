// For tests of this module's editors (`edit_card`s): the real form of an item (core's `ItemForm`), over the item's
// room with one person in it, as the application's edit page shows it. The room is core's real `Room`; only the API
// behind it is made up (it keeps the item as last saved and sends an update through the test's client), as core's
// own `roomOfOne.testing.tsx`, which a module cannot import. The editors are this module's, given by its manifest's
// loaders, so a model's `editCard` names them as in a project.
import {
  ApiError,
  ApiProvider,
  ClipboardProvider,
  ComponentsProvider,
  ConsoleMountProvider,
  createFormHooks,
  createRoomFormState,
  defaultComponents,
  ItemForm,
  loadFormParts,
  ModelsProvider,
  ModulesProvider,
  NavExpandedProvider,
  Room,
  RoomError,
  RoomFormProvider,
  SessionProvider,
  ToastsProvider,
  updateItem,
  useModels,
  useModules,
  useToasts,
} from "@pangloss/interface-core";
import type {
  ApiClient,
  FormData,
  HeadView,
  ModelDefinitions,
  ModuleManifest,
  RoomApi,
  RoomFormState,
  RoomGone,
  RoomLink,
  Toast,
} from "@pangloss/interface-core";
import { render } from "@solidjs/web";
import { createMemo, Loading, Show, untrack } from "solid-js";
import type { ParentProps } from "solid-js";

const copy = <T,>(value: T): T => structuredClone(value);

/** The room of an item with one person in it, and the way the form reaches it */
export interface EditorRoom {
  room: Room;
  link: RoomLink;
  close: () => void;
}

/**
 * `late`: the room's answer to a change is slow to come back to the form, after the feed has brought the draft with
 * the change (as under load): the moment between the feed's answer and the store's, which a form must not show as
 * anything other than what was typed
 */
export function editorRoom(
  definitions: ModelDefinitions,
  client: ApiClient,
  initial: FormData,
  version: number,
  late?: () => Promise<unknown>,
): EditorRoom {
  const type = String(initial.type);
  const id = String(initial.id);
  let view = { ...copy(initial), meta: { version, updatedBy: null } } as unknown as HeadView;
  const api: RoomApi = {
    editView: async () => copy(view),
    headState: async () => ({
      type,
      version: view.meta.version,
      updatedBy: view.meta.updatedBy ?? null,
      updatedWhen: null,
      deleted: false,
      mergedInto: null,
    }),
    update: async (body, based, acknowledge, contributors) => {
      if (based !== view.meta.version) throw new ApiError(412, "stale", { currentVersion: view.meta.version });
      const item = await updateItem(client, type, id, body, based, acknowledge, contributors);
      view = { ...copy(body), id, type, meta: { ...view.meta, version: based + 1, updatedBy: "me" } } as unknown as HeadView;
      return item;
    },
    contribution: async () => ({ note: "me", version: view.meta.version, expires: new Date(Date.now() + 86_400_000).toISOString() }),
  };
  const room = new Room(definitions, view, { pollMs: 0 });
  const token = room.join("me", api);
  const closing = new AbortController();
  const asked = async <T,>(run: () => T | Promise<T>): Promise<T | RoomGone> => {
    try {
      return await run();
    } catch (error) {
      if (error instanceof RoomError) return { gone: error.code };
      throw error;
    }
  };
  const member = room.memberKey(token) ?? "";
  const first = { token, member, ...room.snapshot() };
  const link: RoomLink = {
    first,
    rest: async function* () {
      for await (const snapshot of room.follow(closing.signal)) {
        if (snapshot.serial > first.serial) yield { token, member, ...snapshot };
      }
    },
    change: async (with_, changes) => {
      const answer = await asked(() => room.apply(with_, changes));
      await late?.();
      return answer;
    },
    restore: (with_, based, changes) => asked(() => room.restore(with_, based, changes)),
    settle: (with_, steps) => asked(() => room.settle(with_, steps)),
    save: (with_, acknowledge) => asked(() => room.save(with_, acknowledge)),
    discard: (with_) => asked(() => room.discard(with_)),
    claim: (with_, address) => asked(() => room.claim(with_, address ?? undefined)),
  };
  return {
    room,
    link,
    close: () => {
      closing.abort();
      room.leave(token);
    },
  };
}

function InRoom(props: ParentProps<{ of: EditorRoom; ready?: (state: RoomFormState) => void }>) {
  const definitions = useModels();
  const modules = useModules();
  const state = createRoomFormState({
    definitions,
    link: untrack(() => props.of.link),
    pauseMs: 5,
    waitMs: 500,
    binder: createFormHooks(definitions, modules.labelFormatter),
  });
  untrack(() => props.ready)?.(state);
  // (as the edit page: what the modules draw in a form is loaded before there is a form. A lazy editor loaded for the
  // first time inside the room's optimistic write recurses for ever, `loadFormParts`)
  const ready = createMemo(async () => {
    await loadFormParts(modules, definitions);
    return true;
  });
  return (
    <RoomFormProvider state={state}>
      <Loading fallback={null}>
        <Show when={ready()}>{props.children}</Show>
      </Loading>
    </RoomFormProvider>
  );
}

/** The PUTs the client was sent */
export interface Sent {
  path: string;
  body: Record<string, unknown>;
}

/**
 * The form of `initial` (a saved item, at `version`) over its room, in `document.body`, with this module's manifest
 * (`modules`) giving the editors. What the client is sent, the room, and a way to take it all down
 */
export function showEditorForm(options: {
  definitions: ModelDefinitions;
  modules: ModuleManifest[];
  initial: FormData;
  version: number;
  /** (the room's answer to a change slow to come back: `editorRoom`) */
  late?: () => Promise<unknown>;
  /** The API's answers to what the module asks (anything else: an empty page, or nothing) */
  get?: (path: string, query?: Record<string, unknown>) => Promise<unknown> | undefined;
  post?: (path: string, body?: unknown) => Promise<unknown>;
}) {
  const sent: Sent[] = [];
  const client = {
    baseUrl: "/api",
    get: async (path: string, query?: Record<string, unknown>) =>
      (await options.get?.(path, query)) ?? { results: [], count: 0 },
    put: async (path: string, body: unknown) => {
      sent.push({ path, body: body as Record<string, unknown> });
      return { id: options.initial.id, type: options.initial.type, label: (body as { label?: string }).label };
    },
    post: async (path: string, body?: unknown) => options.post?.(path, body),
    patch: async () => undefined,
    delete: async () => undefined,
    postForm: async () => undefined,
  } as unknown as ApiClient;
  const of = editorRoom(options.definitions, client, options.initial, options.version, options.late);
  const shown: {
    sent: Sent[];
    saved: unknown[];
    room: EditorRoom;
    state?: RoomFormState;
    /** The toasts the page shows now */
    toasts: () => Toast[];
    dispose: () => void;
  } = {
    sent,
    saved: [],
    room: of,
    toasts: () => [],
    dispose: () => {},
  };
  // (the page's toasts, as the test reads them: the application draws them, not the form)
  const Toasts = () => {
    const toasts = useToasts();
    shown.toasts = () => toasts?.toasts() ?? [];
    return null;
  };
  const container = document.createElement("div");
  document.body.append(container);
  const dispose = render(
    () => (
      <ComponentsProvider components={defaultComponents}>
        <SessionProvider user={() => ({ username: "me", admin: false }) as never}>
          <ModelsProvider definitions={options.definitions}>
            <ModulesProvider modules={options.modules}>
              <ApiProvider client={client}>
                <NavExpandedProvider>
                  <ConsoleMountProvider>
                    <ClipboardProvider>
                      <ToastsProvider>
                        <Toasts />
                        <defaultComponents.ConsoleBar />
                        <InRoom of={of} ready={(state) => (shown.state = state)}>
                          <ItemForm
                            type={String(options.initial.type)}
                            initial={of.link.first.draft}
                            version={of.link.first.version}
                            onSaved={(summary) => shown.saved.push(summary)}
                            onCancel={() => {}}
                          />
                        </InRoom>
                      </ToastsProvider>
                    </ClipboardProvider>
                  </ConsoleMountProvider>
                </NavExpandedProvider>
              </ApiProvider>
            </ModulesProvider>
          </ModelsProvider>
        </SessionProvider>
      </ComponentsProvider>
    ),
    container,
  );
  shown.dispose = () => {
    of.close();
    dispose();
  };
  return shown;
}
