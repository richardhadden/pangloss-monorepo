// For tests: the room of an item with one person in it, over a client a test made up, and the form state over it
// (implementation_docs/live-editing-plan.md, step 2.8). What a form does on its own it is to do in a room of one, so
// the tests of an edit form are run both ways. The room is a real `Room`; only the API behind it is made up: it
// keeps the item as it was last saved, and sends an update through the test's client, so that a test sees the PUT as
// it would the form's own.
import { untrack } from "solid-js";
import type { ParentProps } from "solid-js";
import { test } from "vitest";
import { ApiError, updateItem } from "../../api";
import type { ApiClient, HeadView } from "../../api";
import { createRoomFormState, RoomFormProvider, useApi, useModels, useModules } from "../../context";
import type { RoomFormState, RoomLink } from "../../context";
import { Room, RoomError } from "../../room";
import type { RoomApi, RoomGone } from "../../room";
import { createFormHooks } from "../../schema";
import type { FormData } from "../../schema";
import type { ItemFormProps, ModelDefinitions } from "../../types";
import { ItemForm } from "./ItemForm";

const copy = <T,>(value: T): T => structuredClone(value);

export interface RoomOfOne {
  room: Room;
  link: RoomLink;
  /** A way into the room for someone else (a test of what another editor does): their token */
  join: (user: string) => string;
  /** Something else saves the item (a worker, an API client): the room finds it at its next look (`room.check()`) */
  outside: (user: string, change: FormData) => void;
  close: () => void;
}

export function roomOfOne(
  definitions: ModelDefinitions,
  client: ApiClient,
  initial: FormData,
  version: number,
  user = "me",
  /** The room was left before, by `by`, with `changes` not saved: the form is the first into it since */
  left?: { by: string; changes: unknown[] },
): RoomOfOne {
  const type = String(initial.type);
  const id = String(initial.id);
  let view = { ...copy(initial), meta: { ...(initial.meta as object | undefined), version, updatedBy: null } } as unknown as HeadView;
  const api = (as: string): RoomApi => ({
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
      // (as the API: an update must be based on the version there is)
      if (based !== view.meta.version) throw new ApiError(412, "stale", { currentVersion: view.meta.version });
      const item = await updateItem(client, type, id, body, based, acknowledge, contributors);
      // (a note is the name of whose it is)
      const others = (contributors ?? []).filter((name) => name !== as);
      view = { ...copy(body), id, type, meta: { ...view.meta, version: based + 1, updatedBy: as, updatedWith: others } } as unknown as HeadView;
      return item;
    },
    contribution: async () => ({ note: as, version: view.meta.version, expires: new Date(Date.now() + 86_400_000).toISOString() }),
  });
  const room = new Room(definitions, view, { pollMs: 0 });
  if (left) {
    const theirs = room.join(left.by, api(left.by));
    // (made at once: nothing is being saved)
    void room.apply(theirs, left.changes);
    room.leave(theirs);
  }
  const token = room.join(user, api(user));
  const kept = room.keptFor(token);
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
  const first = { token, member, ...room.snapshot(), ...(kept && { kept }) };
  const link: RoomLink = {
    first,
    rest: async function* () {
      for await (const snapshot of room.follow(closing.signal)) {
        if (snapshot.serial > first.serial) yield { token, member, ...snapshot };
      }
    },
    change: (with_, changes) => asked(() => room.apply(with_, changes)),
    restore: (with_, based, changes) => asked(() => room.restore(with_, based, changes)),
    settle: (with_, steps) => asked(() => room.settle(with_, steps)),
    save: (with_, acknowledge) => asked(() => room.save(with_, acknowledge)),
    discard: (with_) => asked(() => room.discard(with_)),
    claim: (with_, address) => asked(() => room.claim(with_, address ?? undefined)),
  };
  return {
    room,
    link,
    join: (other) => room.join(other, api(other)),
    outside: (other, change) => {
      view = { ...view, ...copy(change), meta: { ...view.meta, version: view.meta.version + 1, updatedBy: other } } as HeadView;
    },
    close: () => {
      closing.abort();
      room.leave(token);
    },
  };
}

/** Gives the form below it the draft of `room` (as the application's edit page does); `ready` is told the state */
export function InRoomOfOne(props: ParentProps<{ of: RoomOfOne; pauseMs?: number; ready?: (state: RoomFormState) => void }>) {
  const definitions = useModels();
  const modules = useModules();
  const state = createRoomFormState({
    definitions,
    link: untrack(() => props.of.link),
    pauseMs: untrack(() => props.pauseMs) ?? 5,
    waitMs: 500,
    binder: createFormHooks(definitions, modules.labelFormatter),
  });
  untrack(() => props.ready)?.(state);
  return <RoomFormProvider state={state}>{props.children}</RoomFormProvider>;
}

// A test of an edit form run both ways: `both(name, run)` is the test as it is (the form's own state), and again with
// the form over its item's room (`EitherWay` in place of `ItemForm`). What the form does is to be the same; where it
// is not (a new part has an id from the start in a room), the test asks `inRoom()`
let together = false;
let open: RoomOfOne[] = [];

/** Whether the test running now is the one over a room */
export const inRoom = () => together;
/** The rooms the test running now has made (one for each form of an item that exists) */
export const roomsNow = () => open;
/** What a test waits longer for in a room: a change goes to the room and comes back down its feed */
export const roomWait = () => (together ? 30 : 0);

export function both(name: string, run: () => Promise<void>) {
  test(name, run);
  test(`${name} (in a room of one)`, async () => {
    together = true;
    try {
      await run();
    } finally {
      together = false;
      for (const each of open) each.close();
      open = [];
    }
  });
}

/** `ItemForm`, over the room of its item when the test is the one in a room and the item exists */
export function EitherWay(props: ItemFormProps) {
  const definitions = useModels();
  const client = useApi();
  const initial = untrack(() => props.initial) as FormData;
  const version = untrack(() => props.version);
  if (!together || version === undefined || initial.id === undefined) return <ItemForm {...props} />;
  const of = roomOfOne(definitions, client, { type: untrack(() => props.type), ...initial }, version);
  open.push(of);
  return (
    <InRoomOfOne of={of}>
      <ItemForm {...props} />
    </InRoomOfOne>
  );
}

/**
 * `value` with every id a room gave (a UUID) said as "new": in a room a new part has an id from the start, and is
 * sent with it, where a form on its own sends it with none
 */
export function newIdsNamed<T>(value: T): T {
  if (Array.isArray(value)) return value.map(newIdsNamed) as T;
  if (typeof value !== "object" || value === null) return value;
  const named = Object.entries(value).map(([key, inner]) => [
    key,
    key === "id" && typeof inner === "string" && /^[0-9a-f]{8}-[0-9a-f-]{27}$/.test(inner) ? "new" : newIdsNamed(inner),
  ]);
  return Object.fromEntries(named) as T;
}
