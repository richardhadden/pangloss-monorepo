// @vitest-environment happy-dom
import { createEffect, createRoot, flush } from "solid-js";
import { expect, test } from "vitest";
import { definitions, madeUpApi } from "../room/madeUp";
import { followAsMember, inRoom } from "../room/member";
import { Rooms } from "../room/room";
import type { FormHook } from "../schema";
import { createRoomFormState } from "./roomForm";
import type { ChangeRefused, RoomFormOptions, RoomFormState } from "./roomForm";

const tick = (ms = 0) => new Promise((resolve) => setTimeout(resolve, ms));
const never = (_ms: number, signal?: AbortSignal) => new Promise<void>((resolve) => signal?.addEventListener("abort", () => resolve()));

// One made-up API and the rooms of one server; `open(user)` is a browser with the form of f1 open: its state, what
// its text box has shown, and the calls it made
function server() {
  const api = madeUpApi();
  const rooms = new Rooms(definitions, { pollMs: 0 });
  const open = async (user: string, more: Partial<RoomFormOptions> & { delay?: () => Promise<unknown>; late?: () => Promise<unknown> } = {}) => {
    const closing = new AbortController();
    const feed = followAsMember({ rooms, id: "f1", who: async () => ({ user, name: null }), api: api.as(user), signal: closing.signal, wait: never });
    const first = (await feed.next()).value!;
    const calls: unknown[][] = [];
    const refused: ChangeRefused[] = [];
    const shown: unknown[] = [];
    let state!: RoomFormState;
    const dispose = createRoot((dispose) => {
      state = createRoomFormState({
        definitions,
        pauseMs: 15,
        waitMs: 300,
        onRefused: (why) => refused.push(why),
        ...more,
        link: {
          first,
          rest: () => feed,
          change: async (token, changes) => {
            calls.push(changes);
            // (`delay`: the call is slow to arrive; `late`: its answer is slow to come back)
            await more.delay?.();
            const answer = await inRoom(rooms, "f1", (room) => room.apply(token, changes));
            await more.late?.();
            return answer;
          },
          restore: (token, version, changes) => inRoom(rooms, "f1", (room) => room.restore(token, version, changes)),
          settle: (token, steps) => inRoom(rooms, "f1", (room) => room.settle(token, steps)),
          save: (token, acknowledge) => inRoom(rooms, "f1", (room) => room.save(token, acknowledge)),
          discard: (token) => inRoom(rooms, "f1", (room) => room.discard(token)),
          claim: async (token, address) => inRoom(rooms, "f1", (room) => room.claim(token, address ?? undefined)),
        },
      });
      createEffect(
        () => state.get(["text"]),
        (text) => {
          shown.push(text);
        },
      );
      return dispose;
    });
    flush();
    await tick();
    return { state, calls, refused, shown, close: () => (dispose(), closing.abort()) };
  };
  return { api, rooms, open, room: () => rooms.find("f1")! };
}

test("a write is shown at once, made in the room, and seen by the other", async () => {
  const { open, room } = server();
  const ann = await open("ann");
  const bob = await open("bob");
  expect(ann.state.get(["text"])).toBe("one");
  expect(ann.state.changed()).toBe(false);
  ann.state.set(["statements", 1, "place"], "Ripon");
  ann.state.remove(["statements", 0]);
  flush();
  // (shown, and what a save would send, before the room has answered)
  expect(ann.state.plain().statements).toEqual([{ type: "Activity", id: "a2", place: "Ripon" }]);
  expect(ann.state.changed()).toBe(true);
  expect(await ann.state.settled()).toBe(true);
  await tick();
  expect(room().snapshot().draft.statements).toEqual([{ type: "Activity", id: "a2", place: "Ripon" }]);
  expect(ann.state.get(["statements", 0, "place"])).toBe("Ripon");
  expect(bob.state.get(["statements", 0, "place"])).toBe("Ripon");
  expect(bob.state.get(["statements"])).toHaveLength(1);
  expect(bob.state.changed()).toBe(true);
  expect(bob.state.room().contributors).toEqual(["ann"]);
  expect(ann.refused).toEqual([]);
  ann.close();
  bob.close();
});

test("what is typed is shown from beside the store and sent once, when the typing stops; nothing is held meanwhile", async () => {
  const { open, room } = server();
  const ann = await open("ann");
  const bob = await open("bob");
  const before = ann.calls.length;
  for (const text of ["o", "on", "one!", "one!!"]) {
    ann.state.set(["text"], text);
    flush();
    expect(ann.state.get(["text"])).toBe(text);
    await tick(2);
  }
  expect(ann.calls.length).toBe(before);
  expect(ann.state.changed()).toBe(true);
  expect(ann.state.plain().text).toBe("one!!");
  // (what the other does while we type is shown at once, and our box keeps what we typed)
  bob.state.set(["statements", 0, "place"], "Selby");
  await bob.state.settled();
  await tick(2);
  expect(ann.state.get(["statements", 0, "place"])).toBe("Selby");
  expect(ann.state.get(["text"])).toBe("one!!");
  await tick(40);
  expect(ann.calls.slice(before)).toEqual([[{ op: "set", steps: ["text"], value: "one!!" }]]);
  expect(room().snapshot().draft).toMatchObject({ text: "one!!", statements: [{ place: "Selby" }, { place: "Leeds" }] });
  expect(bob.state.get(["text"])).toBe("one!!");
  // (the box never showed anything but what was typed, in the order it was typed)
  expect(ann.shown.filter((text, at) => text !== ann.shown[at - 1])).toEqual(["one", "o", "on", "one!", "one!!"]);
  expect(ann.state.get(["text"])).toBe("one!!");
  // (a box emptied is typing too)
  ann.state.remove(["text"]);
  flush();
  expect(ann.state.get(["text"])).toBeUndefined();
  expect(await ann.state.settled()).toBe(true);
  expect(room().snapshot().draft.text).toBeUndefined();
  ann.close();
  bob.close();
});

test("the writes of one handler are one batch, with what the form's hooks wrote; a hook is not run where it arrives", async () => {
  const { open, room } = server();
  let ran = 0;
  // (a hook that keeps `note` the length of the statements)
  const binder: FormHook<string> = {
    before: (_root, path) => (path[0] === "statements" ? ["count"] : []),
    after: (root, pending) => {
      if (pending.length === 0) return;
      ran += 1;
      root.note = `${(root.statements as unknown[]).length} statements`;
    },
  };
  const ann = await open("ann", { binder: binder as FormHook<unknown> });
  let ranAtBob = 0;
  const bob = await open("bob", { binder: { before: () => [], after: () => void (ranAtBob += 1) } });
  ann.state.set(["statements", 2], { type: "Activity", place: "Hull" });
  ann.state.set(["statements", 2, "label"], true);
  ann.state.remove(["statements", 0]);
  expect(await ann.state.settled()).toBe(true);
  await tick();
  expect(ann.calls).toHaveLength(1);
  const [batch] = ann.calls as { op: string; value?: { id?: string }; node?: string }[][];
  // (the new statement was given an id by this browser, and what is written in it next is said by that id)
  const id = batch![0]!.value!.id!;
  expect(id).toMatch(/^[0-9a-f-]{36}$/);
  expect(batch).toEqual([
    { op: "add", steps: ["statements"], value: { type: "Activity", place: "Hull", id } },
    { op: "set", steps: ["note"], value: "3 statements", derived: true },
    { op: "set", node: id, steps: ["label"], value: true },
    { op: "remove", steps: ["statements", { id: "a1" }] },
    { op: "set", steps: ["note"], value: "2 statements", derived: true },
  ]);
  expect(ran).toBe(3);
  const draft = room().snapshot().draft;
  expect(draft.note).toBe("2 statements");
  expect(draft.statements).toEqual([{ type: "Activity", id: "a2", place: "Leeds" }, { type: "Activity", place: "Hull", id, label: true }]);
  expect(bob.state.get(["note"])).toBe("2 statements");
  expect(bob.state.get(["statements", 1, "place"])).toBe("Hull");
  expect(ranAtBob).toBe(0);
  ann.close();
  bob.close();
});

test("a change the form may not make is not sent; one the room refuses is taken back, and both are told", async () => {
  const { open, room } = server();
  const ann = await open("ann");
  const bob = await open("bob", { delay: () => tick(5) });
  ann.state.set(["zoteroKey"], { key: "x" });
  await ann.state.settled();
  expect(ann.refused).toEqual(["read_only"]);
  expect(ann.calls).toEqual([]);
  expect(ann.state.changed()).toBe(false);
  // (bob writes in a statement that ann removes while his change is on its way)
  bob.state.set(["statements", 0, "people"], []);
  flush();
  expect(bob.state.get(["statements", 0, "people"])).toEqual([]);
  ann.state.remove(["statements", 0]);
  expect(await bob.state.settled()).toBe(true);
  await tick();
  expect(bob.refused).toEqual(["gone"]);
  expect(room().snapshot().draft.statements).toEqual([{ type: "Activity", id: "a2", place: "Leeds" }]);
  expect(bob.state.get(["statements"])).toHaveLength(1);
  expect(bob.state.plain().statements).toEqual([{ type: "Activity", id: "a2", place: "Leeds" }]);
  ann.close();
  bob.close();
});

test("the room's answer may come after the draft that has the change: nothing is made twice", async () => {
  const { open } = server();
  const ann = await open("ann", { late: () => tick(10) });
  ann.state.set(["statements", 2], { type: "Activity", place: "Hull" });
  flush();
  // (the feed has brought the statement; the call has not been answered)
  await tick(3);
  expect(ann.state.plain().statements).toHaveLength(3);
  ann.state.set(["statements", 3], { type: "Activity", place: "Selby" });
  expect(await ann.state.settled()).toBe(true);
  await tick();
  expect((ann.state.plain().statements as { place: string }[]).map((each) => each.place)).toEqual(["York", "Leeds", "Hull", "Selby"]);
  expect((ann.state.get(["statements"]) as unknown[]).length).toBe(4);
  expect(ann.calls).toHaveLength(2);
  ann.close();
});

test("a feed that came back has a new token: a change refused with the old one is sent again with it", async () => {
  const api = madeUpApi();
  const rooms = new Rooms(definitions, { pollMs: 0 });
  const closing = new AbortController();
  const feeds = [0, 1].map(() => followAsMember({ rooms, id: "f1", who: async () => ({ user: "ann", name: null }), api: api.as("ann"), signal: closing.signal, wait: never }));
  const first = (await feeds[0]!.next()).value!;
  let comeBack!: () => void;
  const back = new Promise<void>((resolve) => (comeBack = resolve));
  const tokens: string[] = [];
  let state!: RoomFormState;
  const dispose = createRoot((dispose) => {
    state = createRoomFormState({
      definitions,
      waitMs: 300,
      link: {
        first,
        // (the first feed is given up, as a connection that dropped; the second is opened when the test says)
        rest: async function* () {
          await back;
          yield* feeds[1]!;
        },
        change: async (token, changes) => {
          tokens.push(token);
          return inRoom(rooms, "f1", (room) => room.apply(token, changes));
        },
        settle: async () => undefined,
        restore: async () => ({ restored: false }),
        discard: async (token) => inRoom(rooms, "f1", (room) => room.discard(token)),
        claim: async (token, address) => inRoom(rooms, "f1", (room) => room.claim(token, address ?? undefined)),
        save: async () => ({ status: "unchanged" }),
      },
    });
    createEffect(() => state.get(["text"]), () => {});
    return dispose;
  });
  flush();
  await tick();
  rooms.find("f1")!.leave(first.token);
  state.set(["statements", 0, "people"], []);
  await tick(5);
  expect(tokens).toEqual([first.token]);
  comeBack();
  expect(await state.settled()).toBe(true);
  expect(tokens).toHaveLength(2);
  expect(tokens[1]).toBe(state.token());
  expect(tokens[1]).not.toBe(first.token);
  expect(rooms.find("f1")!.snapshot().draft.statements).toMatchObject([{ id: "a1", people: [] }, { id: "a2" }]);
  dispose();
  closing.abort();
});

test("what a saved version changed that the draft changed too is said at its row, and settled through the room", async () => {
  const { open, room, api } = server();
  const ann = await open("ann");
  ann.state.registerRow(["text"]);
  ann.state.set(["text"], "ours");
  await ann.state.settled();
  api.outside("worker", { text: "theirs", note: "also theirs" });
  await room().check();
  await tick();
  expect(ann.state.get(["text"])).toBe("ours");
  expect(ann.state.get(["note"])).toBe("also theirs");
  expect(ann.state.room()).toMatchObject({ version: 2, saved: { by: "worker", outside: true } });
  expect(ann.state.problemsAt(["text"])).toEqual([
    { path: ["text"], code: "saved_differently", params: { user: "worker" }, message: "", theirs: "theirs" },
  ]);
  // ("Keep mine")
  ann.state.settleConflict(["text"], false);
  await tick();
  expect(room().snapshot().conflicts).toEqual([]);
  expect(ann.state.problemsAt(["text"])).toEqual([]);
  expect(ann.state.get(["text"])).toBe("ours");
  // ("Take theirs" is a change like any other)
  api.outside("worker", { text: "theirs again" });
  await room().check();
  await tick();
  expect(ann.state.problemsAt(["text"])).toHaveLength(1);
  ann.state.settleConflict(["text"], true);
  await ann.state.settled();
  await tick();
  expect(room().snapshot()).toMatchObject({ draft: { text: "theirs again" }, conflicts: [] });
  expect(ann.state.problemsAt(["text"])).toEqual([]);
  ann.close();
});

test("a form that is left sends what was typed and not sent yet", async () => {
  const { open, room } = server();
  const ann = await open("ann", { pauseMs: 10_000 });
  const bob = await open("bob");
  ann.state.set(["text"], "typed and left");
  ann.close();
  await tick(5);
  expect(room().snapshot().draft.text).toBe("typed and left");
  expect(bob.state.get(["text"])).toBe("typed and left");
  bob.close();
});

test("a room that has ended takes nothing more, and the form says so", async () => {
  const { open, room, api } = server();
  const ann = await open("ann");
  api.become({ deleted: true });
  const held = room();
  await held.check();
  await tick();
  expect(ann.state.room().ended).toEqual({ kind: "deleted" });
  ann.state.set(["statements", 0, "people"], []);
  expect(await ann.state.settled()).toBe(true);
  expect(ann.refused).toEqual(["ended"]);
  ann.close();
});

test("a change the room alone refuses is taken out of what a save would send, with no draft to say so", async () => {
  const { open, room } = server();
  const ann = await open("ann");
  // (a statement pasted with the id of one that is there: only the whole batch shows it)
  ann.state.set(["statements", 2], { type: "Activity", id: "a1", place: "Twice" });
  expect(ann.state.plain().statements).toHaveLength(3);
  expect(await ann.state.settled()).toBe(true);
  await tick();
  expect(ann.refused).toEqual(["duplicate_key"]);
  expect(ann.state.plain().statements).toHaveLength(2);
  expect(ann.state.get(["statements"])).toHaveLength(2);
  expect(ann.state.changed()).toBe(false);
  expect(room().snapshot().changed).toBe(false);
  ann.close();
});

test("what is typed after a pause, while the first part is on its way, stays in the box when that part arrives", async () => {
  const { open, room } = server();
  const ann = await open("ann", { pauseMs: 5, late: () => tick(20) });
  ann.state.set(["text"], "a");
  await tick(12);
  expect(ann.calls).toHaveLength(1);
  ann.state.set(["text"], "ab");
  flush();
  // (what a save would send has it at once. The box's value as the form reads it follows only when the first part
  // has arrived: a write made while an action is on its way is held with it, and the box itself keeps what was typed)
  expect(ann.state.plain().text).toBe("ab");
  await tick(25);
  expect(await ann.state.settled()).toBe(true);
  await tick();
  expect(ann.state.get(["text"])).toBe("ab");
  expect(room().snapshot().draft.text).toBe("ab");
  const shown = ann.shown.filter((text, at) => text !== ann.shown[at - 1]);
  expect(shown).toEqual(["one", "a", "ab"]);
  ann.close();
});

test("what is typed while the first part is on its way, and not sent yet when it arrives, is still what the box shows", async () => {
  const { open, room } = server();
  const ann = await open("ann", { pauseMs: 30, late: () => tick(6) });
  ann.state.set(["text"], "a");
  await tick(33);
  expect(ann.calls).toHaveLength(1);
  ann.state.set(["text"], "ab");
  // (the first part has arrived; the pause after "ab" has not ended)
  await tick(15);
  expect(ann.calls).toHaveLength(1);
  expect(room().snapshot().draft.text).toBe("a");
  expect(ann.state.get(["text"])).toBe("ab");
  expect(await ann.state.settled()).toBe(true);
  await tick();
  expect(room().snapshot().draft.text).toBe("ab");
  expect(ann.shown.filter((text, at) => text !== ann.shown[at - 1])).toEqual(["one", "a", "ab"]);
  ann.close();
});

test("a part made in the form is not a saved one, here at once and for the other, though it has an id; one the item had is", async () => {
  const { open, room } = server();
  const ann = await open("ann");
  const bob = await open("bob");
  expect(ann.state.isSaved(ann.state.get(["statements", 0]))).toBe(true);
  ann.state.set(["statements", 2], { type: "Activity", place: "York" });
  flush();
  const added = ann.state.plain().statements as { id: string }[];
  expect(typeof added[2]!.id).toBe("string");
  expect(ann.state.isSaved(added[2])).toBe(false);
  expect(ann.state.isSaved({ type: "Activity" })).toBe(false);
  await ann.state.settled();
  await tick();
  // (said by the room now, to both)
  expect(room().snapshot().unsaved).toEqual([added[2]!.id]);
  expect(ann.state.isSaved(ann.state.get(["statements", 2]))).toBe(false);
  expect(bob.state.isSaved(bob.state.get(["statements", 2]))).toBe(false);
  expect(bob.state.isSaved(bob.state.get(["statements", 1]))).toBe(true);
  // saved: it is one the item has
  await room().save(ann.state.token());
  await tick();
  expect(bob.state.isSaved(bob.state.get(["statements", 2]))).toBe(true);
  ann.close();
  bob.close();

});

test("what is typed is sent when the box is left, without waiting for the pause", async () => {
  const { open, room } = server();
  const ann = await open("ann", { pauseMs: 10_000 });
  const before = ann.calls.length;
  ann.state.set(["text"], "one, and more");
  flush();
  await tick(5);
  expect(ann.calls.length).toBe(before);
  ann.state.flush();
  await tick(5);
  expect(ann.calls.slice(before)).toEqual([[{ op: "set", steps: ["text"], value: "one, and more" }]]);
  expect(room().snapshot().draft.text).toBe("one, and more");
  expect(ann.state.get(["text"])).toBe("one, and more");
  ann.close();
});

test("a save sends what is typed first, is written as the saver from the room's draft, and is told to the other", async () => {
  const { open, room, api } = server();
  const ann = await open("ann");
  const bob = await open("bob");
  bob.state.set(["statements", 0, "place"], "Selby");
  await bob.state.settled();
  ann.state.set(["text"], "typed a moment ago");
  flush();
  // (not waited for the pause: the save sends it)
  const result = await ann.state.save();
  expect(result).toMatchObject({ status: "saved", item: { id: "f1" }, contributors: ["bob", "ann"] });
  expect(api.view()).toMatchObject({ text: "typed a moment ago", statements: [{ place: "Selby" }, { place: "Leeds" }] });
  expect(api.view().meta).toMatchObject({ version: 2, updatedBy: "ann" });
  await tick();
  expect(bob.state.changed()).toBe(false);
  expect(bob.state.room().saved).toMatchObject({ version: 2, by: "ann", outside: false });
  expect(bob.state.room().version).toBe(2);
  // nothing more to save
  expect(await bob.state.save()).toEqual({ status: "unchanged" });
  ann.close();
  bob.close();
});

test("a save the API refuses is thrown to the saver alone, and the draft stays for both", async () => {
  const { open, room, api } = server();
  const ann = await open("ann");
  const bob = await open("bob");
  ann.state.set(["text"], "REFUSE this");
  flush();
  await expect(ann.state.save()).rejects.toMatchObject({ name: "ApiError", status: 422 });
  await tick();
  expect(api.view().meta.version).toBe(1);
  expect(room().snapshot().draft.text).toBe("REFUSE this");
  expect(bob.state.get(["text"])).toBe("REFUSE this");
  expect(bob.state.changed()).toBe(true);
  expect(bob.state.room().saved).toBeUndefined();
  ann.close();
  bob.close();
});

test("a save after a version was saved underneath is not written: the version is taken in, and the next save is", async () => {
  const { open, room, api } = server();
  const ann = await open("ann");
  ann.state.set(["text"], "ours");
  flush();
  await ann.state.settled();
  // (saved from outside, and the room has not looked yet)
  api.outside("worker", { note: "theirs" });
  expect(await ann.state.save()).toEqual({ status: "stale" });
  await tick();
  expect(api.view()).toMatchObject({ text: "one", note: "theirs" });
  expect(ann.state.get(["note"])).toBe("theirs");
  expect(ann.state.get(["text"])).toBe("ours");
  expect(ann.state.room().saved).toMatchObject({ version: 2, by: "worker", outside: true });
  expect(await ann.state.save()).toMatchObject({ status: "saved" });
  expect(api.view()).toMatchObject({ text: "ours", note: "theirs" });
  expect(room().snapshot().version).toBe(3);
  ann.close();
});

test("a save with the token of a feed that was closed is sent again with the token of the feed that took its place", async () => {
  const api = madeUpApi();
  const rooms = new Rooms(definitions, { pollMs: 0 });
  const closing = new AbortController();
  const feeds = [0, 1].map(() => followAsMember({ rooms, id: "f1", who: async () => ({ user: "ann", name: null }), api: api.as("ann"), signal: closing.signal, wait: never }));
  const first = (await feeds[0]!.next()).value!;
  let comeBack!: () => void;
  const back = new Promise<void>((resolve) => (comeBack = resolve));
  const tokens: string[] = [];
  let state!: RoomFormState;
  const dispose = createRoot((dispose) => {
    state = createRoomFormState({
      definitions,
      waitMs: 300,
      link: {
        first,
        rest: async function* () {
          await back;
          yield* feeds[1]!;
        },
        change: async (token, changes) => inRoom(rooms, "f1", (room) => room.apply(token, changes)),
        settle: async () => undefined,
        restore: async () => ({ restored: false }),
        discard: async (token) => inRoom(rooms, "f1", (room) => room.discard(token)),
        claim: async (token, address) => inRoom(rooms, "f1", (room) => room.claim(token, address ?? undefined)),
        save: async (token) => {
          tokens.push(token);
          return inRoom(rooms, "f1", (room) => room.save(token));
        },
      },
    });
    createEffect(() => state.get(["text"]), () => {});
    return dispose;
  });
  flush();
  await tick();
  rooms.find("f1")!.leave(first.token);
  const saving = state.save();
  await tick(5);
  expect(tokens).toEqual([first.token]);
  comeBack();
  expect(await saving).toEqual({ status: "unchanged" });
  expect(tokens).toHaveLength(2);
  expect(tokens[1]).toBe(state.token());
  expect(tokens[1]).not.toBe(first.token);
  dispose();
  closing.abort();
});

test("a save is not asked for when the feed does not come back: it is not sent", async () => {
  const api = madeUpApi();
  const rooms = new Rooms(definitions, { pollMs: 0 });
  const closing = new AbortController();
  const feed = followAsMember({ rooms, id: "f1", who: async () => ({ user: "ann", name: null }), api: api.as("ann"), signal: closing.signal, wait: never });
  const first = (await feed.next()).value!;
  let state!: RoomFormState;
  const dispose = createRoot((dispose) => {
    state = createRoomFormState({
      definitions,
      waitMs: 40,
      link: {
        first,
        rest: async function* () {
          await new Promise<void>((resolve) => closing.signal.addEventListener("abort", () => resolve()));
        },
        change: async (token, changes) => inRoom(rooms, "f1", (room) => room.apply(token, changes)),
        settle: async () => undefined,
        restore: async () => ({ restored: false }),
        discard: async (token) => inRoom(rooms, "f1", (room) => room.discard(token)),
        claim: async (token, address) => inRoom(rooms, "f1", (room) => room.claim(token, address ?? undefined)),
        save: async (token) => inRoom(rooms, "f1", (room) => room.save(token)),
      },
    });
    createEffect(() => state.get(["text"]), () => {});
    return dispose;
  });
  flush();
  await tick();
  rooms.find("f1")!.leave(first.token);
  expect(await state.save()).toEqual({ status: "unsent" });
  expect(api.asked.update).toBe(0);
  dispose();
  closing.abort();
});

test("the room as the feed last said it is there plain: how many are in it, and whether there is something to save", async () => {
  const { open } = server();
  const ann = await open("ann");
  expect(ann.state.now()).toMatchObject({ members: 1, changed: false });
  const bob = await open("bob");
  ann.state.set(["text"], "typed");
  expect(await ann.state.settled()).toBe(true);
  expect(ann.state.now()).toMatchObject({ members: 2, changed: true, editors: ["ann", "bob"] });
  bob.close();
  await tick();
  expect(ann.state.now()).toMatchObject({ members: 1, changed: true });
  ann.close();
});

test("discarding sends what is typed first, and the draft is the saved version again; not while another person is in the form", async () => {
  const { open, room, api } = server();
  const ann = await open("ann");
  const bob = await open("bob");
  ann.state.set(["text"], "not wanted");
  expect(await ann.state.discard()).toEqual({ discarded: false, others: ["bob"] });
  expect(room().snapshot().draft.text).toBe("not wanted");
  bob.close();
  await tick();
  ann.state.set(["text"], "not wanted at all");
  expect(await ann.state.discard()).toEqual({ discarded: true });
  await tick();
  expect(room().snapshot()).toMatchObject({ changed: false, contributors: [], draft: { text: "one" } });
  expect(ann.state.get(["text"])).toBe("one");
  expect(ann.state.changed()).toBe(false);
  expect(api.asked.update).toBe(0);
  ann.close();
});

test("a form opened on changes that were left with no one in the form is told whose they were, and since when", async () => {
  const { open, room } = server();
  const ann = await open("ann");
  expect(ann.state.kept).toBeUndefined();
  ann.state.set(["text"], "left behind");
  await ann.state.settled();
  const before = Date.now();
  ann.close();
  await tick();
  const bob = await open("bob");
  expect(bob.state.kept).toMatchObject({ by: ["ann"] });
  expect(bob.state.kept!.since).toBeGreaterThanOrEqual(before);
  expect(bob.state.get(["text"])).toBe("left behind");
  // (the next one in, while someone is there, is not told)
  const cat = await open("cat");
  expect(cat.state.kept).toBeUndefined();
  expect(room().snapshot().members).toBe(2);
  bob.close();
  cat.close();
});

test("a field held here is this person's: the other sees whose it is, and a change of theirs in it is taken back, with who holds it (step 3.3)", async () => {
  const { open, room } = server();
  const told: [ChangeRefused, string | undefined][] = [];
  const ann = await open("ann");
  const bob = await open("bob", { onRefused: (why, by) => told.push([why, by]) });
  expect(bob.state.claims!.heldBy(["text"])).toBeUndefined();
  ann.state.claims!.hold(["statements", 0, "place"]);
  await tick(20);
  expect(room().snapshot().present[0]).toMatchObject({ user: "ann", claim: { node: "a1", steps: ["place"] } });
  expect(bob.state.claims!.heldBy(["statements", 0, "place"])).toEqual({ user: "ann", name: null });
  expect(bob.state.claims!.heldBy(["statements", 1, "place"])).toBeUndefined();
  // (the holder is not told their own field is held)
  expect(ann.state.claims!.heldBy(["statements", 0, "place"])).toBeUndefined();

  // (a change that got past the row that is off: shown, refused by the room, and taken back)
  bob.state.set(["statements", 0, "place"], "Hull");
  await tick(60);
  expect(told).toEqual([["claimed", "ann"]]);
  expect(bob.state.get(["statements", 0, "place"])).toBe("York");
  expect(room().snapshot().draft).toMatchObject({ statements: [{ place: "York" }, { place: "Leeds" }] });
  ann.state.set(["statements", 0, "place"], "Ripon");
  await tick(60);
  expect(bob.state.get(["statements", 0, "place"])).toBe("Ripon");

  // (letting go of another field is nothing; of this one, it is anyone's again)
  ann.state.claims!.release(["text"]);
  await tick(20);
  expect(room().snapshot().present[0]).toHaveProperty("claim");
  ann.state.claims!.release(["statements", 0, "place"]);
  await tick(20);
  expect(room().snapshot().present[0]).not.toHaveProperty("claim");
  expect(bob.state.claims!.heldBy(["statements", 0, "place"])).toBeUndefined();
  bob.state.set(["statements", 0, "place"], "Hull");
  await tick(60);
  expect(ann.state.get(["statements", 0, "place"])).toBe("Hull");
  ann.close();
  bob.close();
});

test("a part asked for whole is held whatever row has the focus; what is inside it is its holder's, and it is not taken out or replaced (step 3.4)", async () => {
  const { open, room } = server();
  const told: [ChangeRefused, string | undefined][] = [];
  const ann = await open("ann");
  const bob = await open("bob", { onRefused: (why, by) => told.push([why, by]) });
  const mine = () => room().snapshot().present[0]!.claim;
  // (a dialog on the first statement is opened: the statement is ann's, whole)
  const done = ann.state.claims!.claim(["statements", 0]);
  await tick(20);
  expect(mine()).toEqual({ steps: ["statements", { id: "a1" }] });
  // (a row in it, or beside it, has the focus meanwhile: the part is still what is held)
  ann.state.claims!.hold(["statements", 0, "place"]);
  ann.state.claims!.release(["statements", 0, "place"]);
  ann.state.claims!.hold(["text"]);
  await tick(20);
  expect(mine()).toEqual({ steps: ["statements", { id: "a1" }] });

  // (to the other, every field in it is ann's; it holds a claim, and so does the list it is in; not what is beside it)
  expect(bob.state.claims!.heldBy(["statements", 0, "place"])).toEqual({ user: "ann", name: null });
  expect(bob.state.claims!.heldBy(["statements", 1, "place"])).toBeUndefined();
  expect(bob.state.claims!.heldBy(["statements"])).toBeUndefined();
  expect(bob.state.claims!.heldIn(["statements", 0])).toEqual({ user: "ann", name: null });
  expect(bob.state.claims!.heldIn(["statements"])).toEqual({ user: "ann", name: null });
  expect(bob.state.claims!.heldIn(["statements", 1])).toBeUndefined();
  expect(bob.state.claims!.heldIn(["text"])).toBeUndefined();
  expect(ann.state.claims!.heldIn(["statements", 0])).toBeUndefined();

  // (the dialog is closed: what is held is the row with the focus)
  done();
  done();
  await tick(20);
  expect(mine()).toEqual({ steps: ["text"] });
  ann.state.claims!.hold(["statements", 0, "place"]);
  await tick(20);
  // (a block someone writes in is not removed, nor given another type: taken back, with who holds it)
  expect(bob.state.claims!.heldIn(["statements", 0])).toEqual({ user: "ann", name: null });
  bob.state.remove(["statements", 0]);
  await tick(60);
  bob.state.set(["statements", 0], { ...(bob.state.get(["statements", 0]) as object), type: "Other" });
  await tick(60);
  expect(told).toEqual([["claimed", "ann"], ["claimed", "ann"]]);
  expect(bob.state.get(["statements"])).toMatchObject([{ id: "a1", type: "Activity" }, { id: "a2" }]);
  // (the one beside it is)
  bob.state.remove(["statements", 1]);
  await tick(60);
  expect(ann.state.get(["statements"])).toMatchObject([{ id: "a1" }]);
  ann.close();
  bob.close();
});

test("the cursor going from one box of a field to the next keeps the field: it is not let go between", async () => {
  const { open, room } = server();
  const ann = await open("ann");
  ann.state.claims!.hold(["text"]);
  await tick(20);
  const serial = room().snapshot().serial;
  ann.state.claims!.release(["text"]);
  ann.state.claims!.hold(["text"]);
  await tick(20);
  expect(room().snapshot().serial).toBe(serial);
  expect(room().snapshot().present[0]!.claim).toEqual({ steps: ["text"] });
  ann.close();
});

test("going from one box to the next asks the room for the one arrived at; a field let go for idleness is asked for again when written in", async () => {
  const { open, room } = server();
  const ann = await open("ann");
  ann.state.claims!.hold(["text"]);
  ann.state.claims!.release(["text"]);
  ann.state.claims!.hold(["statements", 1, "place"]);
  await tick(30);
  expect(room().snapshot().present[0]!.claim).toEqual({ node: "a2", steps: ["place"] });
  // (the room let it go, as it does after two minutes with nothing changed: the cursor is still in the box)
  room().attend(ann.state.token(), true);
  room().attend(ann.state.token(), false);
  await tick(20);
  expect(room().snapshot().present[0]).not.toHaveProperty("claim");
  ann.state.set(["statements", 1, "place"], "Ripon");
  await tick(60);
  expect(room().snapshot().present[0]!.claim).toEqual({ node: "a2", steps: ["place"] });
  expect(room().snapshot().draft).toMatchObject({ statements: [{ place: "York" }, { place: "Ripon" }] });
  ann.close();
});

// A server that can be started again: its rooms are made anew (what was in memory is lost), the feeds it had end, and
// each form's reader opens one on the rooms there are then, as `createFeedReader` does. `open(user)` is a browser
function restartable() {
  const api = madeUpApi();
  let rooms = new Rooms(definitions, { pollMs: 0 });
  let down = new AbortController();
  let up: Promise<void> = Promise.resolve();
  let start!: () => void;
  const stop = () => {
    down.abort();
    down = new AbortController();
    rooms = new Rooms(definitions, { pollMs: 0 });
    up = new Promise<void>((resolve) => (start = resolve));
  };
  const open = async (user: string) => {
    const closing = new AbortController();
    const feed = () => {
      const ending = new AbortController();
      const end = () => ending.abort();
      down.signal.addEventListener("abort", end, { once: true });
      closing.signal.addEventListener("abort", end, { once: true });
      return followAsMember({ rooms, id: "f1", who: async () => ({ user, name: null }), api: api.as(user), signal: ending.signal, wait: never });
    };
    const firstFeed = feed();
    const first = (await firstFeed.next()).value!;
    const remade: string[] = [];
    const shown: unknown[][] = [];
    let state!: RoomFormState;
    const dispose = createRoot((dispose) => {
      state = createRoomFormState({
        definitions,
        pauseMs: 15,
        waitMs: 300,
        onRemade: (what) => remade.push(what),
        link: {
          first,
          rest: async function* () {
            yield* firstFeed;
            while (!closing.signal.aborted) {
              await up;
              yield* feed();
            }
          },
          change: (token, changes) => inRoom(rooms, "f1", (room) => room.apply(token, changes)),
          restore: (token, version, changes) => inRoom(rooms, "f1", (room) => room.restore(token, version, changes)),
          settle: (token, steps) => inRoom(rooms, "f1", (room) => room.settle(token, steps)),
          save: (token, acknowledge) => inRoom(rooms, "f1", (room) => room.save(token, acknowledge)),
          discard: (token) => inRoom(rooms, "f1", (room) => room.discard(token)),
          claim: async (token, address) => inRoom(rooms, "f1", (room) => room.claim(token, address ?? undefined)),
        },
      });
      createEffect(
        () => [state.get(["text"]), (state.get(["statements"]) as unknown[]).length] as unknown[],
        (now) => {
          shown.push(now);
        },
      );
      return dispose;
    });
    flush();
    await tick();
    return { state, remade, shown, close: () => (dispose(), closing.abort()) };
  };
  return { api, open, stop, start: () => start(), room: () => rooms.find("f1")! };
}

test("a server that started again has lost the draft: the first form back gives its room the one it had, and is never shown without it (step 4.1)", async () => {
  const { open, stop, start, room } = restartable();
  const ann = await open("ann");
  ann.state.set(["text"], "two");
  ann.state.set(["statements", 2], { type: "Activity", place: "Hull" });
  expect(await ann.state.settled()).toBe(true);
  await tick();
  const before = ann.state.room().room;
  stop();
  await tick(5);
  // (written while the server is down: sent when it is back, after what is given back, and made in it)
  ann.state.set(["statements", 2, "place"], "Selby");
  await tick(5);
  start();
  await tick(40);
  expect(await ann.state.settled()).toBe(true);
  await tick();
  const now = room().snapshot();
  expect(now.room).not.toBe(before);
  expect(now).toMatchObject({ version: 1, changed: true, contributors: ["ann"] });
  expect(now.draft).toMatchObject({ text: "two", statements: [{ id: "a1" }, { id: "a2" }, { type: "Activity", place: "Selby" }] });
  expect(ann.state.room().room).toBe(now.room);
  expect(ann.state.room().remade).toBe(1);
  expect(ann.state.plain()).toMatchObject({ text: "two", statements: [{}, {}, { place: "Selby" }] });
  expect(ann.remade).toEqual(["given"]);
  // (the form was the draft all along: once it was written in, at no time the saved version)
  const written = ann.shown.findIndex(([text]) => text === "two");
  expect(written).toBeGreaterThan(0);
  expect(ann.shown.slice(written).every(([text]) => text === "two")).toBe(true);
  expect(ann.shown.at(-1)).toEqual(["two", 3]);
  // (and it is saved from the new room as it would have been from the old)
  expect(await ann.state.save()).toMatchObject({ status: "saved" });
  ann.close();
});

test("the form that is back second does not give its draft: it has the room's, and what it had not sent is sent", async () => {
  const { open, stop, start, room } = restartable();
  const ann = await open("ann");
  const bob = await open("bob");
  ann.state.set(["text"], "two");
  expect(await ann.state.settled()).toBe(true);
  await tick(20);
  expect(bob.state.get(["text"])).toBe("two");
  stop();
  await tick(5);
  bob.state.set(["note"], "of bob");
  start();
  await tick(60);
  expect(await ann.state.settled()).toBe(true);
  expect(await bob.state.settled()).toBe(true);
  await tick(20);
  expect(room().snapshot().draft).toMatchObject({ text: "two", note: "of bob" });
  expect([...ann.remade, ...bob.remade]).toEqual(["given"]);
  expect(ann.state.get(["note"])).toBe("of bob");
  expect(bob.state.get(["text"])).toBe("two");
  expect(room().snapshot().members).toBe(2);
  ann.close();
  bob.close();
});

test("a draft is not given back if the item was saved meanwhile: the form is the new version, and says what was lost", async () => {
  const { api, open, stop, start, room } = restartable();
  const ann = await open("ann");
  ann.state.set(["text"], "two");
  expect(await ann.state.settled()).toBe(true);
  await tick();
  stop();
  api.outside("worker", { note: "from outside" });
  start();
  await tick(40);
  expect(ann.remade).toEqual(["lost"]);
  expect(room().snapshot()).toMatchObject({ version: 2, changed: false });
  expect(ann.state.get(["text"])).toBe("one");
  expect(ann.state.get(["note"])).toBe("from outside");
  expect(ann.state.changed()).toBe(false);
  ann.close();
});

test("a form with nothing unsaved gives nothing to a room made again, and says nothing", async () => {
  const { open, stop, start, room } = restartable();
  const ann = await open("ann");
  stop();
  start();
  await tick(40);
  expect(ann.remade).toEqual([]);
  expect(room().snapshot()).toMatchObject({ changed: false, members: 1 });
  ann.state.set(["text"], "two");
  expect(await ann.state.settled()).toBe(true);
  expect(room().snapshot().draft.text).toBe("two");
  ann.close();
});

test("a part made here is never a saved one while it is typed in, not even between the feed's answer and the store's", async () => {
  // (the feed's answer that has the part cleared what was made here before the store showed that answer: for a moment
  // the part was saved, and the review's mention drew its box again, empty, under what was being typed)
  for (const late of [undefined, () => tick(30)]) {
    const { open } = server();
    const ann = await open("ann", late ? { late } : {});
    const seen: unknown[] = [];
    const dispose = createRoot((dispose) => {
      createEffect(
        () => {
          const part = ann.state.get(["statements", 2]);
          return part ? ann.state.isSaved(part) : "none";
        },
        (saved) => {
          seen.push(saved);
        },
      );
      return dispose;
    });
    ann.state.set(["statements", 2], { type: "Activity", place: "" });
    flush();
    for (let at = 0; at < 12; at += 1) {
      await tick(5);
      ann.state.set(["statements", 2, "place"], "York".slice(0, (at % 4) + 1));
      flush();
    }
    await ann.state.settled();
    await tick(50);
    expect(seen).not.toContain(true);
    expect(seen.at(-1)).toBe(false);
    dispose();
    ann.close();
  }
});
