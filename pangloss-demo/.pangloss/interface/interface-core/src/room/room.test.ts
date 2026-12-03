import { afterEach, expect, test, vi } from "vitest";
import { ApiError } from "../api/client";
import type { HeadState } from "../api/fetch";
import type { HeadView, ItemBody } from "../api/types";
import type { FormData } from "../schema/formValue";
import type { ModelDefinition, ModelDefinitions } from "../types";
import { editorsOf, initialsOf, Room, RoomError, Rooms, sharedRooms } from "./room";
import { activity, definitions, madeUpApi } from "./madeUp";
import type { RoomApi, RoomSnapshot } from "./room";

const rooms = () => new Rooms(definitions, { pollMs: 0 });
const set = (steps: (string | { id: string })[], value: unknown, node?: string) => ({ op: "set", ...(node && { node }), steps, value });

afterEach(() => {
  vi.useRealTimers();
});

test("the first to join makes the room from the edit view; the next is let into the same one", async () => {
  const api = madeUpApi();
  const all = rooms();
  const ann = await all.join("f1", "ann", api.as("ann"));
  const bob = await all.join("f1", "bob", api.as("bob"));
  expect(bob.room).toBe(ann.room);
  expect(bob.token).not.toBe(ann.token);
  expect(all.size).toBe(1);
  expect(all.find("f1")).toBe(ann.room);
  const now = ann.room.snapshot();
  expect(now).toMatchObject({ version: 1, changed: false, editors: ["ann", "bob"], contributors: [], conflicts: [], setAside: [] });
  expect(now.draft).toEqual(api.view());
  expect(now.saved).toBeUndefined();
  // (the same person in two tabs is two members, and one editor)
  await all.join("f1", "ann", api.as("ann"));
  expect(ann.room.snapshot().editors).toEqual(["ann", "bob"]);
});

test("the API decides who may join: what it refuses the joiner is thrown, and no room is made for them", async () => {
  const api = madeUpApi();
  const all = rooms();
  api.refuse("eve", new ApiError(401, "Not authenticated"));
  await expect(all.join("f1", "eve", api.as("eve"))).rejects.toMatchObject({ status: 401 });
  expect(all.size).toBe(0);
  // (and not let into one that is there)
  const ann = await all.join("f1", "ann", api.as("ann"));
  await expect(all.join("f1", "eve", api.as("eve"))).rejects.toMatchObject({ status: 401 });
  expect(ann.room.snapshot().editors).toEqual(["ann"]);
});

test("a change is made in the draft for everyone, and answers with the serial that has it", async () => {
  const api = madeUpApi();
  const all = rooms();
  const { room, token: ann } = await all.join("f1", "ann", api.as("ann"));
  const { token: bob } = await all.join("f1", "bob", api.as("bob"));
  const before = room.snapshot().serial;
  const applied = await room.apply(ann, [set(["place"], "Ripon", "a2"), set(["text"], "two")]);
  expect(applied).toEqual({ serial: before + 1 });
  const now = room.snapshot();
  expect(now).toMatchObject({ serial: before + 1, changed: true, contributors: ["ann"], version: 1 });
  expect(now.draft).toMatchObject({ text: "two", statements: [activity("a1", "York"), activity("a2", "Ripon")] });
  await room.apply(bob, [{ op: "remove", steps: ["statements", { id: "a1" }] }]);
  expect(room.snapshot().contributors).toEqual(["ann", "bob"]);
  // (nothing is written to the API by a change)
  expect(api.asked.update).toBe(0);
  expect(api.view().text).toBe("one");
  // (what is sent is a copy: changing it changes no room)
  now.draft.text = "mine alone";
  expect(room.snapshot().draft.text).toBe("two");
});

test("a batch that is refused changes nothing, and says which change and why", async () => {
  const api = madeUpApi();
  const { room, token } = await rooms().join("f1", "ann", api.as("ann"));
  const before = room.snapshot();
  expect(await room.apply(token, [set(["text"], "two"), set(["zoteroKey"], "x")])).toEqual({ refused: "read_only", at: 1 });
  expect(await room.apply(token, [set(["place"], "x", "gone")])).toEqual({ refused: "gone", at: 0 });
  expect(await room.apply(token, ["nonsense"])).toEqual({ refused: "malformed", at: 0 });
  expect(room.snapshot()).toEqual(before);
});

test("only a member changes or saves: a token that is not one's is refused", async () => {
  const api = madeUpApi();
  const { room, token } = await rooms().join("f1", "ann", api.as("ann"));
  await expect(room.apply("not-a-token", [set(["text"], "two")])).rejects.toThrow(RoomError);
  await expect(room.save("not-a-token")).rejects.toMatchObject({ code: "no_member" });
  expect(() => room.settle("not-a-token", ["text"])).toThrow(RoomError);
  expect(() => room.renew("not-a-token", api.as("ann"))).toThrow(RoomError);
  const { token: bob } = await rooms().join("f1", "bob", api.as("bob"));
  await expect(room.apply(bob, [set(["text"], "two")])).rejects.toMatchObject({ code: "no_member" });
  room.leave(token);
  await expect(room.apply(token, [set(["text"], "two")])).rejects.toMatchObject({ code: "no_member" });
});

test("a save writes the draft as the saver, based on the base; the saved version is the base from then on", async () => {
  const api = madeUpApi();
  const all = rooms();
  const { room, token: ann } = await all.join("f1", "ann", api.as("ann"));
  const { token: bob } = await all.join("f1", "bob", api.as("bob"));
  expect(await room.save(ann)).toEqual({ status: "unchanged" });
  expect(api.asked.update).toBe(0);
  await room.apply(ann, [set(["text"], "two")]);
  await room.apply(bob, [set(["place"], "Ripon", "a2")]);
  const saved = await room.save(bob);
  expect(saved).toMatchObject({ status: "saved", item: { id: "f1" }, contributors: ["ann", "bob"] });
  expect(api.view()).toMatchObject({ text: "two", meta: { version: 2, updatedBy: "bob" } });
  // (what the API is sent is cleaned as a form's is: no `meta`)
  const now = room.snapshot();
  expect(now).toMatchObject({ version: 2, changed: false, contributors: [], saved: { version: 2, by: "bob", outside: false, serial: now.serial } });
  expect(now.draft).toEqual(api.view());
  // (and the next save is based on it)
  await room.apply(ann, [set(["text"], "three")]);
  expect(await room.save(ann)).toMatchObject({ status: "saved" });
  expect(api.view()).toMatchObject({ text: "three", meta: { version: 3, updatedBy: "ann" } });
});

test("what the API refuses of a save is thrown to the saver, and the draft stays as it was", async () => {
  const api = madeUpApi();
  const { room, token } = await rooms().join("f1", "ann", api.as("ann"));
  await room.apply(token, [set(["text"], "REFUSE this")]);
  const before = room.snapshot();
  await expect(room.save(token)).rejects.toMatchObject({ status: 422 });
  expect(room.snapshot()).toEqual(before);
  // (and it can be changed and saved after)
  await room.apply(token, [set(["text"], "fine")]);
  expect(await room.save(token)).toMatchObject({ status: "saved" });
});

test("a change made while a save is under way waits for it, and is made in what the save left", async () => {
  const api = madeUpApi();
  const all = rooms();
  const { room, token: ann } = await all.join("f1", "ann", api.as("ann"));
  const { token: bob } = await all.join("f1", "bob", api.as("bob"));
  await room.apply(ann, [set(["text"], "two")]);
  const saving = room.save(ann);
  const typing = room.apply(bob, [set(["note"], "typed during the save")]);
  // (a second save at the same time waits too, and then has the change to save)
  const [saved, applied] = await Promise.all([saving, typing]);
  expect(saved).toMatchObject({ status: "saved", contributors: ["ann"] });
  expect(api.view()).toMatchObject({ text: "two", meta: { version: 2 } });
  expect(api.view().note).toBeUndefined();
  expect(applied).toEqual({ serial: room.snapshot().serial });
  expect(room.snapshot()).toMatchObject({ version: 2, changed: true, contributors: ["bob"], draft: { text: "two", note: "typed during the save" } });
  const both = await Promise.all([room.save(ann), room.save(bob)]);
  expect(both.map((each) => each.status).sort()).toEqual(["saved", "unchanged"]);
  expect(api.view().meta.version).toBe(3);
});

test("a version saved from outside is taken in under the draft, by one look for the room", async () => {
  const api = madeUpApi();
  const all = rooms();
  const { room, token: ann } = await all.join("f1", "ann", api.as("ann"));
  await all.join("f1", "bob", api.as("bob"));
  await room.apply(ann, [set(["text"], "ours")]);
  const asked = { ...api.asked };
  await room.check();
  // (nothing new: the head alone was asked, once, whoever is in the room)
  expect(api.asked).toEqual({ ...asked, headState: asked.headState + 1 });
  const quiet = room.snapshot();
  await room.check();
  expect(room.snapshot()).toEqual(quiet);
  // (a worker changes a field we did not)
  api.outside("worker", { note: "theirs", statements: [activity("a1", "York"), activity("a2", "Leeds"), activity("a3", "Hull")] });
  await room.check();
  const now = room.snapshot();
  expect(now).toMatchObject({
    version: 2,
    changed: true,
    contributors: ["ann"],
    conflicts: [],
    saved: { version: 2, by: "worker", outside: true, serial: now.serial },
    draft: { text: "ours", note: "theirs" },
  });
  expect((now.draft.statements as FormData[]).map((each) => each.id)).toEqual(["a1", "a2", "a3"]);
  // (and the save is based on it: not refused as stale)
  expect(await room.save(ann)).toMatchObject({ status: "saved" });
  expect(api.view()).toMatchObject({ text: "ours", note: "theirs", meta: { version: 3 } });
});

test("a look while the room is saving asks nothing: the version the save makes is its own, not one from outside", async () => {
  const api = madeUpApi();
  const { room, token } = await rooms().join("f1", "ann", api.as("ann"));
  await room.apply(token, [set(["text"], "two")]);
  const asked = api.asked.headState;
  const [saved] = await Promise.all([room.save(token), room.check()]);
  expect(saved).toMatchObject({ status: "saved" });
  expect(api.asked.headState).toBe(asked);
  expect(room.snapshot()).toMatchObject({ version: 2, changed: false, saved: { by: "ann", outside: false } });
});

test("what both changed keeps ours and is a conflict while it stands; a part of ours that is gone is set aside", async () => {
  const api = madeUpApi();
  const { room, token } = await rooms().join("f1", "ann", api.as("ann"));
  await room.apply(token, [set(["text"], "ours"), set(["place"], "Ripon", "a2"), set(["place"], "Selby", "a1")]);
  api.outside("worker", { text: "theirs", statements: [{ ...activity("a1", "Goole") }] });
  await room.check();
  const now = room.snapshot();
  expect(now.draft).toMatchObject({ text: "ours", statements: [activity("a1", "Selby")] });
  expect(now.conflicts).toEqual([
    { steps: ["text"], ours: "ours", theirs: "theirs", by: "worker" },
    { steps: ["statements", { id: "a1" }, "place"], ours: "Selby", theirs: "Goole", by: "worker" },
  ]);
  expect(now.setAside).toMatchObject([{ path: ["statements"], ours: activity("a2", "Ripon"), base: activity("a2", "Leeds"), serial: now.serial }]);
  // ("Keep mine" ends one; changing the value ends the other)
  room.settle(token, ["text"]);
  expect(room.snapshot().conflicts.map((each) => each.steps)).toEqual([["statements", { id: "a1" }, "place"]]);
  await room.apply(token, [set(["place"], "Goole", "a1")]);
  expect(room.snapshot().conflicts).toEqual([]);
  // (what was set aside is told until the next save)
  expect(room.snapshot().setAside).toHaveLength(1);
  await room.save(token);
  expect(room.snapshot().setAside).toEqual([]);
});

test("a save that a write got in before is not made: the write is taken in, and the saver is told to look", async () => {
  const api = madeUpApi();
  const { room, token } = await rooms().join("f1", "ann", api.as("ann"));
  await room.apply(token, [set(["text"], "ours")]);
  api.outside("worker", { text: "theirs", note: "theirs too" });
  expect(await room.save(token)).toEqual({ status: "stale" });
  expect(api.view()).toMatchObject({ text: "theirs", meta: { version: 2 } });
  const now = room.snapshot();
  expect(now).toMatchObject({ version: 2, changed: true, draft: { text: "ours", note: "theirs too" }, saved: { outside: true, by: "worker" } });
  expect(now.conflicts).toEqual([{ steps: ["text"], ours: "ours", theirs: "theirs", by: "worker" }]);
  // (saved again, it is based on what was taken in)
  expect(await room.save(token)).toMatchObject({ status: "saved" });
  expect(api.view()).toMatchObject({ text: "ours", note: "theirs too", meta: { version: 3 } });
});

test("someone who joins when the API has a newer version than the room brings it in", async () => {
  const api = madeUpApi();
  const all = rooms();
  const { room, token } = await all.join("f1", "ann", api.as("ann"));
  await room.apply(token, [set(["text"], "ours")]);
  api.outside("worker", { note: "theirs" });
  await all.join("f1", "bob", api.as("bob"));
  expect(room.snapshot()).toMatchObject({ version: 2, draft: { text: "ours", note: "theirs" }, editors: ["ann", "bob"] });
});

test("a look goes on with another member's way to the API when one's fails, and a renewed way is used", async () => {
  const api = madeUpApi();
  const all = rooms();
  const { room, token: ann } = await all.join("f1", "ann", api.as("ann"));
  await all.join("f1", "bob", api.as("bob"));
  api.refuse("bob", new ApiError(401, "Not authenticated"));
  api.outside("worker", { note: "theirs" });
  await room.check();
  expect(room.snapshot()).toMatchObject({ version: 2, draft: { note: "theirs" } });
  // (no one's works: nothing happens, and nothing is thrown)
  api.refuse("ann", new ApiError(401, "Not authenticated"));
  api.outside("worker", { note: "again" });
  await room.check();
  expect(room.snapshot().version).toBe(2);
  room.renew(ann, api.as("ann again"));
  await room.check();
  expect(room.snapshot()).toMatchObject({ version: 3, draft: { note: "again" } });
});

test("an item deleted, merged away or made another class ends the room; whoever opens it next gets a new one", async () => {
  for (const [state, ending] of [
    [{ deleted: true }, { kind: "deleted" }],
    [{ mergedInto: "p2" }, { kind: "merged", into: "p2" }],
    [{ type: "Other" }, { kind: "reclassed", type: "Other" }],
  ] as const) {
    const api = madeUpApi();
    const all = rooms();
    const { room, token } = await all.join("f1", "ann", api.as("ann"));
    await room.apply(token, [set(["text"], "ours")]);
    api.become(state);
    await room.check();
    // (what was unsaved is still there to be seen)
    expect(room.snapshot()).toMatchObject({ ended: ending, draft: { text: "ours" } });
    await expect(room.apply(token, [set(["text"], "more")])).rejects.toMatchObject({ code: "ended" });
    await expect(room.save(token)).rejects.toMatchObject({ code: "ended" });
    expect(all.find("f1")).toBeUndefined();
    api.become({});
    const next = await all.join("f1", "bob", api.as("bob"));
    expect(next.room).not.toBe(room);
    expect(next.room.snapshot()).toMatchObject({ editors: ["bob"], changed: false });
  }
});

test("the last one out: a draft with nothing to save is given up at once, one with changes is kept for a time", async () => {
  vi.useFakeTimers();
  const api = madeUpApi();
  const all = new Rooms(definitions, { pollMs: 0, keepMs: 30 * 60 * 1000 });
  const first = await all.join("f1", "ann", api.as("ann"));
  first.room.leave(first.token);
  first.room.leave(first.token);
  expect(all.size).toBe(0);
  // (with changes: kept, and whoever comes within the time finds them)
  const second = await all.join("f1", "ann", api.as("ann"));
  expect(second.room).not.toBe(first.room);
  await second.room.apply(second.token, [set(["text"], "unsaved")]);
  const bob = await all.join("f1", "bob", api.as("bob"));
  second.room.leave(second.token);
  expect(second.room.snapshot().editors).toEqual(["bob"]);
  second.room.leave(bob.token);
  expect(all.size).toBe(1);
  await vi.advanceTimersByTimeAsync(29 * 60 * 1000);
  const back = await all.join("f1", "cat", api.as("cat"));
  expect(back.room).toBe(second.room);
  expect(back.room.snapshot()).toMatchObject({ editors: ["cat"], contributors: ["ann"], draft: { text: "unsaved" } });
  // (the time starts again when they leave; after it, the draft is gone)
  back.room.leave(back.token);
  await vi.advanceTimersByTimeAsync(29 * 60 * 1000);
  expect(all.size).toBe(1);
  await vi.advanceTimersByTimeAsync(2 * 60 * 1000);
  expect(all.size).toBe(0);
  expect((await all.join("f1", "ann", api.as("ann"))).room.snapshot().draft.text).toBe("one");
});

test("the room asks the API on its own while someone is in it, once for all of them, and stops when no one is", async () => {
  vi.useFakeTimers();
  const api = madeUpApi();
  const all = new Rooms(definitions, { pollMs: 2000 });
  const { room, token: ann } = await all.join("f1", "ann", api.as("ann"));
  const { token: bob } = await all.join("f1", "bob", api.as("bob"));
  expect(api.asked.headState).toBe(0);
  await vi.advanceTimersByTimeAsync(2000);
  expect(api.asked.headState).toBe(1);
  api.outside("worker", { note: "theirs" });
  await vi.advanceTimersByTimeAsync(2000);
  expect(api.asked.headState).toBe(2);
  expect(room.snapshot()).toMatchObject({ version: 2, draft: { note: "theirs" } });
  room.leave(ann);
  room.leave(bob);
  await vi.advanceTimersByTimeAsync(10_000);
  expect(api.asked.headState).toBe(2);
});

test("a reader is sent the room now and after each thing that changes it, and ends when it is aborted or the room given up", async () => {
  const api = madeUpApi();
  const { room, token } = await rooms().join("f1", "ann", api.as("ann"));
  const abort = new AbortController();
  const seen: RoomSnapshot[] = [];
  const reading = (async () => {
    for await (const each of room.follow(abort.signal)) seen.push(each);
  })();
  const settle = () => new Promise((resolve) => setTimeout(resolve, 0));
  await settle();
  expect(seen).toHaveLength(1);
  const applied = await room.apply(token, [set(["text"], "two")]);
  await settle();
  expect(seen).toHaveLength(2);
  expect(seen[1]).toMatchObject({ serial: "serial" in applied ? applied.serial : -1, draft: { text: "two" } });
  // (a refused change sends nothing)
  await room.apply(token, [set(["zoteroKey"], "x")]);
  await settle();
  expect(seen).toHaveLength(2);
  abort.abort();
  await reading;
  // (given up: a reader ends by itself)
  const other: RoomSnapshot[] = [];
  const second = (async () => {
    for await (const each of room.follow()) other.push(each);
  })();
  await settle();
  room.drop();
  await second;
  expect(other.length).toBeGreaterThanOrEqual(1);
  expect(room.open).toBe(false);
});

test("the rooms of a process are made once, and found again by a module made anew", () => {
  delete (globalThis as { __panglossRooms?: Rooms }).__panglossRooms;
  const first = sharedRooms(rooms);
  expect(sharedRooms(() => {
    throw new Error("made twice");
  })).toBe(first);
  delete (globalThis as { __panglossRooms?: Rooms }).__panglossRooms;
});

test("a room made by hand takes its type and id from the edit view", () => {
  const room = new Room(definitions, madeUpApi().view());
  expect([room.type, room.id, room.open]).toEqual(["Factoid", "f1", true]);
});

test("whoever comes first into a room left with changes is told whose they were and since when; no one after them", async () => {
  const api = madeUpApi();
  let time = 1_000;
  const all = new Rooms(definitions, { pollMs: 0, now: () => time });
  const ann = await all.join("f1", "ann", api.as("ann"));
  const bob = await all.join("f1", "bob", api.as("bob"));
  expect(ann.room.keptFor(ann.token)).toBeUndefined();
  expect(ann.room.snapshot()).toMatchObject({ members: 2, keepMs: 30 * 60 * 1000 });
  await ann.room.apply(ann.token, [set(["text"], "ann's")]);
  await ann.room.apply(bob.token, [set(["note"], "bob's")]);
  ann.room.leave(ann.token);
  time = 2_000;
  ann.room.leave(bob.token);
  time = 9_000;
  const cat = await all.join("f1", "cat", api.as("cat"));
  expect(cat.room).toBe(ann.room);
  expect(cat.room.keptFor(cat.token)).toEqual({ by: ["ann", "bob"], since: 2_000 });
  const dan = await all.join("f1", "dan", api.as("dan"));
  expect(dan.room.keptFor(dan.token)).toBeUndefined();
  expect(cat.room.keptFor(cat.token)).toEqual({ by: ["ann", "bob"], since: 2_000 });
  expect(cat.room.snapshot().members).toBe(2);
});

test("one person with the form open twice is two members, and one editor", async () => {
  const api = madeUpApi();
  const all = rooms();
  const one = await all.join("f1", "ann", api.as("ann"));
  await all.join("f1", "ann", api.as("ann"));
  expect(one.room.snapshot()).toMatchObject({ editors: ["ann"], members: 2 });
});

test("a draft left with changes that a version saved meanwhile also has is no longer one: the next one in is told nothing", async () => {
  const api = madeUpApi();
  const all = rooms();
  const ann = await all.join("f1", "ann", api.as("ann"));
  await ann.room.apply(ann.token, [set(["text"], "same")]);
  ann.room.leave(ann.token);
  api.outside("worker", { text: "same" });
  const bob = await all.join("f1", "bob", api.as("bob"));
  expect(bob.room.snapshot()).toMatchObject({ changed: false, version: 2 });
  expect(bob.room.keptFor(bob.token)).toBeUndefined();
});

test("discarding makes the draft the saved version again, for the one person in the room; with another in it nothing is done", async () => {
  const api = madeUpApi();
  const all = rooms();
  const ann = await all.join("f1", "ann", api.as("ann"));
  const again = await all.join("f1", "ann", api.as("ann"));
  const bob = await all.join("f1", "bob", api.as("bob"));
  const room = ann.room;
  await room.apply(ann.token, [set(["text"], "ours")]);
  await room.apply(bob.token, [set(["note"], "bob's")]);
  expect(await room.discard(ann.token)).toEqual({ discarded: false, others: ["bob"] });
  expect(room.snapshot()).toMatchObject({ changed: true, draft: { text: "ours", note: "bob's" } });
  room.leave(bob.token);
  // (the same person in another tab is no one else)
  const before = room.snapshot().serial;
  expect(await room.discard(again.token)).toEqual({ discarded: true });
  const now = room.snapshot();
  expect(now).toMatchObject({ changed: false, contributors: [], conflicts: [], setAside: [], unsaved: [], version: 1 });
  expect(now.draft.text).toBe("one");
  expect(now.draft.note).toBe("");
  expect(now.serial).toBe(before + 1);
  // (nothing to discard: done, and nothing is sent)
  expect(await room.discard(ann.token)).toEqual({ discarded: true });
  expect(room.snapshot().serial).toBe(before + 1);
  expect(api.asked.update).toBe(0);
  await expect(room.discard(bob.token)).rejects.toMatchObject({ code: "no_member" });
});

test("discarding also ends what stood in conflict with a version taken in", async () => {
  const api = madeUpApi();
  const { room, token } = await rooms().join("f1", "ann", api.as("ann"));
  await room.apply(token, [set(["text"], "ours")]);
  api.outside("worker", { text: "theirs" });
  await room.check();
  expect(room.snapshot().conflicts).toHaveLength(1);
  expect(await room.discard(token)).toEqual({ discarded: true });
  expect(room.snapshot()).toMatchObject({ changed: false, conflicts: [], version: 2, draft: { text: "theirs" } });
});

// (lets the notes that were asked for come: a change does not wait for its person's)
const noted = () => new Promise((resolve) => setTimeout(resolve, 0));

// Step 2.9: a version saved by one names the others whose changes it writes. The API names only those whose notes it
// is sent, and gives a note only to the person it is of: the room asks for each as that person
test("a save sends the notes of the others who changed the draft, each asked of the API as that person at their first change", async () => {
  const api = madeUpApi();
  const all = rooms();
  const { room, token: ann } = await all.join("f1", "ann", api.as("ann"));
  const { token: bob } = await all.join("f1", "bob", api.as("bob"));
  const { token: cy } = await all.join("f1", "cy", api.as("cy"));
  // (nobody has changed anything: nothing is asked)
  expect(api.asked.contribution).toBe(0);
  await room.apply(ann, [set(["text"], "two")]);
  await room.apply(bob, [set(["place"], "Ripon", "a2")]);
  await room.apply(cy, [set(["place"], "Hull", "a1")]);
  await room.apply(ann, [set(["note"], "more")]);
  expect(await room.save(bob)).toMatchObject({ status: "saved", contributors: ["ann", "bob", "cy"] });
  // (once each; the saver's own is not sent)
  expect(api.asked.contribution).toBe(3);
  expect(api.sent).toEqual([["note:ann:1", "note:cy:3"]]);
  expect(api.view().meta).toMatchObject({ version: 2, updatedBy: "bob", updatedWith: ["ann", "cy"] });
  expect(room.snapshot().saved).toMatchObject({ by: "bob", with: ["ann", "cy"], outside: false });

  // A save of one person's changes alone sends none; a note that lasts is not asked for again
  await room.apply(ann, [set(["text"], "three")]);
  expect(await room.save(ann)).toMatchObject({ status: "saved" });
  expect(api.sent[1]).toBeUndefined();
  expect(api.view().meta).toMatchObject({ updatedBy: "ann", updatedWith: [] });
  expect(room.snapshot().saved).toMatchObject({ by: "ann", with: [] });
  await room.apply(bob, [set(["text"], "four")]);
  await room.save(ann);
  expect(api.sent[2]).toEqual(["note:bob:2"]);
  expect(api.asked.contribution).toBe(3);
});

test("someone who changed the draft and left is named by the save of whoever stayed", async () => {
  const api = madeUpApi();
  const all = rooms();
  const { room, token: ann } = await all.join("f1", "ann", api.as("ann"));
  const { token: bob } = await all.join("f1", "bob", api.as("bob"));
  await room.apply(ann, [set(["text"], "two")]);
  // (left in the tick of the change: the note was asked while they were here, and the save waits for it)
  room.leave(ann);
  await room.save(bob);
  expect(api.sent).toEqual([["note:ann:1"]]);
  expect(api.view().meta).toMatchObject({ updatedBy: "bob", updatedWith: ["ann"] });
});

test("a version saved from outside says who it was made with", async () => {
  const api = madeUpApi();
  const all = rooms();
  const { room, token: ann } = await all.join("f1", "ann", api.as("ann"));
  await room.apply(ann, [set(["note"], "mine")]);
  await api.as("bob").update({ ...api.view(), text: "theirs" } as ItemBody, 1, undefined, ["note:cy:9"]);
  await room.check();
  expect(room.snapshot().saved).toMatchObject({ by: "bob", with: ["cy"], outside: true });
});

test("someone the API gave no note is not named, and is asked for again at their next change", async () => {
  const api = madeUpApi();
  const all = rooms();
  const { room, token: ann } = await all.join("f1", "ann", api.as("ann"));
  const { token: bob } = await all.join("f1", "bob", api.as("bob"));
  api.noNote("ann");
  await room.apply(ann, [set(["text"], "two")]);
  expect(await room.save(bob)).toMatchObject({ status: "saved" });
  expect(api.sent).toEqual([undefined]);
  expect(api.view().meta).toMatchObject({ updatedBy: "bob", updatedWith: [] });
  api.noNote("ann", false);
  await room.apply(ann, [set(["text"], "three")]);
  await room.save(bob);
  expect(api.sent[1]).toEqual(["note:ann:2"]);
});

test("a note that has run out is not sent; one that soon will is asked for again at its person's next change", async () => {
  let now = 1_000_000;
  const api = madeUpApi(() => now);
  const all = new Rooms(definitions, { pollMs: 0, now: () => now });
  const { room, token: ann } = await all.join("f1", "ann", api.as("ann"));
  const { token: bob } = await all.join("f1", "bob", api.as("bob"));
  api.notesLast(2 * 60 * 60 * 1000);
  await room.apply(ann, [set(["text"], "two")]);
  await noted();
  // (half an hour on: it lasts long enough, and is not asked for again)
  now += 30 * 60 * 1000;
  await room.apply(ann, [set(["text"], "three")]);
  expect(api.asked.contribution).toBe(1);
  // (within an hour of its end: asked again)
  now += 45 * 60 * 1000;
  await room.apply(ann, [set(["text"], "four")]);
  await room.save(bob);
  expect(api.asked.contribution).toBe(2);
  expect(api.sent).toEqual([["note:ann:2"]]);
  // (run out, and they change nothing more: the save is made, without their name)
  await room.apply(ann, [set(["text"], "five")]);
  now += 3 * 60 * 60 * 1000;
  await room.apply(bob, [set(["note"], "n")]);
  expect(await room.save(bob)).toMatchObject({ status: "saved" });
  expect(api.sent[1]).toBeUndefined();
});

test("a save the API refuses for its notes is made once more with new ones from those who are here: it is not lost to the credit", async () => {
  const api = madeUpApi();
  const all = rooms();
  const { room, token: ann } = await all.join("f1", "ann", api.as("ann"));
  const { token: bob } = await all.join("f1", "bob", api.as("bob"));
  const { token: cy } = await all.join("f1", "cy", api.as("cy"));
  await room.apply(ann, [set(["text"], "two")]);
  await room.apply(cy, [set(["note"], "n")]);
  room.leave(cy);
  // (wait for the notes, then the API takes none of them any more: its key changed)
  await noted();
  api.spoil("note:ann:1");
  api.spoil("note:cy:2");
  expect(await room.save(bob)).toMatchObject({ status: "saved" });
  // (Cy has left, and cannot be asked again)
  expect(api.sent).toEqual([["note:ann:1", "note:cy:2"], ["note:ann:3"]]);
  expect(api.view().meta).toMatchObject({ version: 2, updatedBy: "bob", updatedWith: ["ann"] });
  // (what else the API refuses is thrown as before, with no second try)
  await room.apply(bob, [set(["text"], "REFUSE")]);
  await room.apply(ann, [set(["note"], "m")]);
  await expect(room.save(bob)).rejects.toMatchObject({ status: 422 });
  expect(api.sent).toHaveLength(3);
});

test("the room says who is in it: each member, with their name, here or away (step 3.1)", async () => {
  const api = madeUpApi();
  const all = rooms();
  const ann = await all.join("f1", "ann", api.as("ann"), { name: "Ann Lee" });
  const bob = await all.join("f1", "bob", api.as("bob"));
  const again = await all.join("f1", "ann", api.as("ann"), { name: "Ann Lee" });
  const { room } = ann;
  const present = room.snapshot().present;
  expect(present).toMatchObject([
    { user: "ann", name: "Ann Lee", away: false },
    { user: "bob", name: null, away: false },
    { user: "ann", name: "Ann Lee", away: false },
  ]);
  // (each has a key of their own, which is not their token)
  expect(new Set(present.map((each) => each.member)).size).toBe(3);
  expect(present.map((each) => each.member)).toEqual([ann, bob, again].map((each) => room.memberKey(each.token)));
  for (const each of [ann, bob, again]) expect(JSON.stringify(room.snapshot())).not.toContain(each.token);

  const before = room.snapshot().serial;
  room.attend(bob.token, true);
  expect(room.snapshot()).toMatchObject({ serial: before + 1, members: 3, editors: ["ann", "bob"] });
  expect(room.snapshot().present[1]).toMatchObject({ user: "bob", away: true });
  // (said twice: nothing is sent)
  room.attend(bob.token, true);
  expect(room.snapshot().serial).toBe(before + 1);
  // (away, they are in the room still: their changes are taken, and no one else discards under them)
  expect(await room.apply(bob.token, [set(["text"], "two")])).toHaveProperty("serial");
  expect(await room.discard(ann.token)).toEqual({ discarded: false, others: ["bob"] });
  room.attend(bob.token, false);
  expect(room.snapshot().present[1]).toMatchObject({ user: "bob", away: false });
  room.leave(bob.token);
  expect(room.snapshot().present.map((each) => each.user)).toEqual(["ann", "ann"]);
  expect(() => room.attend(bob.token, true)).toThrow(RoomError);
});

test("a claimed place is its member's: told to the others, let go when they are away, and no one else's change is made in it (step 3.3)", async () => {
  const api = madeUpApi();
  const all = rooms();
  const { room, token: ann } = await all.join("f1", "ann", api.as("ann"));
  const { token: bob } = await all.join("f1", "bob", api.as("bob"));
  const place = { node: "a1", steps: ["place"] };
  const before = room.snapshot().serial;
  expect(room.claim(ann, place)).toEqual({ claimed: true });
  expect(room.snapshot()).toMatchObject({ serial: before + 1, present: [{ user: "ann", claim: place }, { user: "bob" }] });
  // (said again: nothing is sent)
  room.claim(ann, place);
  expect(room.snapshot().serial).toBe(before + 1);

  // (theirs to change; not bob's, and none of what bob sent with it is made)
  expect(await room.apply(ann, [set(["place"], "Ripon", "a1")])).toHaveProperty("serial");
  expect(await room.apply(bob, [set(["text"], "bob's"), set(["place"], "Hull", "a1")])).toEqual({ refused: "claimed", at: 1, by: "ann" });
  expect(room.snapshot().draft).toMatchObject({ text: "one", statements: [activity("a1", "Ripon"), activity("a2", "Leeds")] });
  // (beside it, bob changes what he likes; and what a hook of his form wrote after a change of his goes in)
  expect(await room.apply(bob, [set(["place"], "Hull", "a2")])).toHaveProperty("serial");
  expect(await room.apply(bob, [set(["text"], "bob's"), { ...set(["place"], "Derived", "a1"), derived: true }])).toHaveProperty("serial");
  expect(room.snapshot().draft).toMatchObject({ text: "bob's", statements: [activity("a1", "Derived"), activity("a2", "Hull")] });

  // (a place is one person's: not given in it, nor around it; beside it, it is)
  expect(room.claim(bob, place)).toEqual({ claimed: false, by: "ann" });
  expect(room.claim(bob, { steps: ["statements", { id: "a1" }] })).toEqual({ claimed: false, by: "ann" });
  expect(room.claim(bob, { steps: ["statements"] })).toEqual({ claimed: false, by: "ann" });
  expect(room.claim(bob, { node: "a2", steps: ["place"] })).toEqual({ claimed: true });
  // (and what is in a part that is claimed whole is in the claim)
  room.claim(ann, { steps: ["statements", { id: "a1" }] });
  expect(await room.apply(bob, [set(["place"], "Hull", "a1")])).toMatchObject({ refused: "claimed", by: "ann" });
  expect(await room.apply(bob, [{ op: "remove", steps: ["statements", { id: "a1" }] }])).toMatchObject({ refused: "claimed" });

  // (one claim each: the next takes the place of the last. Away, or gone, it is let go)
  room.claim(ann, { steps: ["text"] });
  expect(room.snapshot().present[0]!.claim).toEqual({ steps: ["text"] });
  expect(await room.apply(bob, [set(["place"], "Hull", "a1")])).toHaveProperty("serial");
  room.attend(ann, true);
  expect(room.snapshot().present[0]).not.toHaveProperty("claim");
  expect(await room.apply(bob, [set(["text"], "bob's again")])).toHaveProperty("serial");
  // (claiming is being here)
  room.claim(ann, { steps: ["text"] });
  expect(room.snapshot().present[0]).toMatchObject({ away: false, claim: { steps: ["text"] } });
  room.claim(ann);
  expect(room.snapshot().present[0]).not.toHaveProperty("claim");
  room.claim(ann, { steps: ["text"] });
  room.leave(ann);
  expect(await room.apply(bob, [set(["text"], "bob's once more")])).toHaveProperty("serial");
});

test("a block that holds someone's claim is not taken out, replaced or given another type; something is added beside it (step 3.4)", async () => {
  const api = madeUpApi();
  const all = rooms();
  const { room, token: ann } = await all.join("f1", "ann", api.as("ann"));
  const { token: bob } = await all.join("f1", "bob", api.as("bob"));
  room.claim(ann, { node: "a1", steps: ["place"] });
  const a1 = { steps: ["statements", { id: "a1" }] };
  // (removed, or cut: a removal)
  expect(await room.apply(bob, [{ op: "remove", ...a1 }])).toEqual({ refused: "claimed", at: 0, by: "ann" });
  // (given another type: put in anew, whole)
  expect(await room.apply(bob, [{ op: "set", ...a1, value: { ...activity("a1", "York"), type: "Other" } }])).toMatchObject({ refused: "claimed", by: "ann" });
  // (and the list it is in, replaced or emptied)
  expect(await room.apply(bob, [{ op: "set", steps: ["statements"], value: [] }])).toMatchObject({ refused: "claimed" });
  expect(await room.apply(bob, [{ op: "remove", steps: ["statements"] }])).toMatchObject({ refused: "claimed" });
  expect(room.snapshot().draft).toMatchObject({ statements: [activity("a1", "York"), activity("a2", "Leeds")] });
  // (the one beside it is taken out, and one added to the list: neither is in ann's way)
  expect(await room.apply(bob, [{ op: "remove", steps: ["statements", { id: "a2" }] }])).toHaveProperty("serial");
  expect(await room.apply(bob, [{ op: "add", steps: ["statements"], value: activity("a3", "Hull") }])).toHaveProperty("serial");
  // (its holder takes it out themselves; and once let go, anyone)
  room.claim(ann);
  expect(await room.apply(bob, [{ op: "remove", ...a1 }])).toHaveProperty("serial");
  expect(room.snapshot().draft).toMatchObject({ statements: [activity("a3", "Hull")] });
});

test("a claim is let go when its holder has changed nothing for a while: a cursor left in a box blocks no one", async () => {
  vi.useFakeTimers();
  const api = madeUpApi();
  const all = new Rooms(definitions, { pollMs: 0, claimIdleMs: 120_000 });
  const { room, token: ann } = await all.join("f1", "ann", api.as("ann"));
  const { token: bob } = await all.join("f1", "bob", api.as("bob"));
  room.claim(ann, { steps: ["text"] });
  await vi.advanceTimersByTimeAsync(100_000);
  // (a change of theirs, and it is theirs for as long again)
  await room.apply(ann, [set(["text"], "two")]);
  await vi.advanceTimersByTimeAsync(100_000);
  expect(await room.apply(bob, [set(["text"], "bob's")])).toMatchObject({ refused: "claimed" });
  const before = room.snapshot().serial;
  await vi.advanceTimersByTimeAsync(20_000);
  expect(room.snapshot()).toMatchObject({ serial: before + 1, present: [{ user: "ann" }, { user: "bob" }] });
  expect(room.snapshot().present[0]).not.toHaveProperty("claim");
  expect(await room.apply(bob, [set(["text"], "bob's")])).toHaveProperty("serial");
});

test("a feed that closes is a leaving, but for one who was away: their place is kept a while, and they come back to it", async () => {
  vi.useFakeTimers();
  const api = madeUpApi();
  const all = new Rooms(definitions, { pollMs: 0, awayMs: 60_000 });
  const ann = await all.join("f1", "ann", api.as("ann"));
  const bob = await all.join("f1", "bob", api.as("bob"));
  const { room } = ann;
  const bobKey = room.memberKey(bob.token);
  // (not away: gone at once)
  room.disconnect(ann.token);
  expect(room.snapshot().present.map((each) => each.user)).toEqual(["bob"]);

  room.attend(bob.token, true);
  room.disconnect(bob.token);
  expect(room.snapshot()).toMatchObject({ members: 1, present: [{ user: "bob", away: true }] });
  // (the token is theirs alone, and only while their feed is closed)
  expect(room.resume(bob.token, "ann", api.as("ann"))).toBe(false);
  await vi.advanceTimersByTimeAsync(59_000);
  const back = await all.join("f1", "bob", api.as("bob"), { name: "Bob", token: bob.token });
  expect(back).toEqual({ room, token: bob.token });
  expect(room.snapshot().present).toEqual([{ member: bobKey, user: "bob", name: "Bob", away: false }]);
  expect(room.resume(bob.token, "bob", api.as("bob"))).toBe(false);
  // (back: the time that would have taken them out no longer runs)
  await vi.advanceTimersByTimeAsync(120_000);
  expect(room.snapshot().members).toBe(1);

  // (away for longer than their place is kept: they have left, and what they changed is kept as for anyone who leaves)
  await room.apply(bob.token, [set(["text"], "two")]);
  room.attend(bob.token, true);
  room.disconnect(bob.token);
  await vi.advanceTimersByTimeAsync(60_000);
  expect(room.snapshot()).toMatchObject({ members: 0, present: [], changed: true });
  expect(room.open).toBe(true);
  // (and a feed with their old token is a new member, who is told of the draft that was left)
  const anew = await all.join("f1", "bob", api.as("bob"), { token: bob.token });
  expect(anew.room).toBe(room);
  expect(anew.token).not.toBe(bob.token);
  expect(room.keptFor(anew.token)).toMatchObject({ by: ["bob"] });
});

test("one who comes back finds what was saved while they were away", async () => {
  const api = madeUpApi();
  const all = rooms();
  const ann = await all.join("f1", "ann", api.as("ann"));
  ann.room.attend(ann.token, true);
  ann.room.disconnect(ann.token);
  api.outside("worker", { text: "saved meanwhile" });
  const back = await all.join("f1", "ann", api.as("ann"), { token: ann.token });
  expect(back.token).toBe(ann.token);
  expect(ann.room.snapshot()).toMatchObject({ version: 2, draft: { text: "saved meanwhile" }, present: [{ user: "ann", away: false }] });
});

test("the people who are there are each one once, away only if every tab of theirs is; and the letters they are shown by", async () => {
  const api = madeUpApi();
  const all = rooms();
  const ann = await all.join("f1", "ann", api.as("ann"));
  const bob = await all.join("f1", "bob", api.as("bob"), { name: "Bob van Dyck" });
  const again = await all.join("f1", "ann", api.as("ann"), { name: "Ann" });
  const { room } = ann;
  const self = room.memberKey(again.token);
  expect(editorsOf(room.snapshot().present, self)).toEqual([
    { user: "ann", name: "Ann", away: false, self: true },
    { user: "bob", name: "Bob van Dyck", away: false, self: false },
  ]);
  room.attend(ann.token, true);
  room.attend(bob.token, true);
  expect(editorsOf(room.snapshot().present).map((each) => [each.user, each.away, each.self])).toEqual([
    ["ann", false, false],
    ["bob", true, false],
  ]);
  room.attend(again.token, true);
  expect(editorsOf(room.snapshot().present)[0]).toMatchObject({ user: "ann", away: true });

  expect(initialsOf("bob", "Bob van Dyck")).toBe("BD");
  expect(initialsOf("ann", "Ann")).toBe("AN");
  expect(initialsOf("e2e")).toBe("E2");
  expect(initialsOf("x", "  ")).toBe("X");
  expect(initialsOf("eo", "Éloïse Ødegård")).toBe("ÉØ");
});

test("a room made again takes the draft of the one before, once, and only at the version it was a draft of (step 4.1)", async () => {
  const api = madeUpApi();
  const first = await rooms().join("f1", "ann", api.as("ann"));
  // (the server started again: other rooms)
  const all = rooms();
  const ann = await all.join("f1", "ann", api.as("ann"));
  const bob = await all.join("f1", "bob", api.as("bob"));
  expect(ann.room.snapshot().room).not.toBe(first.room.snapshot().room);
  // (not at another version; not what the room would refuse of a change)
  expect(await ann.room.restore(ann.token, 7, [set(["text"], "two")])).toEqual({ restored: false });
  expect(await ann.room.restore(ann.token, 1, [set(["zoteroKey"], "X")])).toEqual({ refused: "read_only", at: 0 });
  expect(ann.room.snapshot().changed).toBe(false);
  const given = await ann.room.restore(ann.token, 1, [set(["text"], "two"), { op: "add", steps: ["statements"], value: activity("a9", "Hull") }]);
  expect(given).toEqual({ serial: ann.room.snapshot().serial });
  expect(ann.room.snapshot()).toMatchObject({ changed: true, contributors: ["ann"], unsaved: ["a9"], draft: { text: "two" } });
  // (the next one back had the same draft: theirs is not made over it)
  expect(await bob.room.restore(bob.token, 1, [set(["text"], "three")])).toEqual({ restored: false });
  expect(ann.room.snapshot().draft.text).toBe("two");
  await expect(ann.room.restore("no such token", 1, [])).rejects.toMatchObject({ code: "no_member" });
});

test("a draft may hold only so much that is not saved: a change past it is refused, one that makes it smaller is not (step 4.2)", async () => {
  const api = madeUpApi();
  const all = new Rooms(definitions, { pollMs: 0, maxUnsavedBytes: 200 });
  const ann = await all.join("f1", "ann", api.as("ann"));
  expect(await ann.room.apply(ann.token, [set(["note"], "n".repeat(150))])).toMatchObject({ serial: expect.any(Number) });
  expect(await ann.room.apply(ann.token, [set(["text"], "t".repeat(100))])).toEqual({ refused: "too_large", at: 0 });
  expect(ann.room.snapshot().draft.text).toBe("one");
  expect(await ann.room.apply(ann.token, [set(["note"], "short")])).toMatchObject({ serial: expect.any(Number) });
  // (once saved it is the item's own size, and as much again may be added)
  expect(await ann.room.apply(ann.token, [set(["note"], "n".repeat(190))])).toMatchObject({ serial: expect.any(Number) });
  await ann.room.save(ann.token);
  expect(await ann.room.apply(ann.token, [set(["text"], "t".repeat(150))])).toMatchObject({ serial: expect.any(Number) });
  // (nor is a draft that is too big given back to a room made again)
  const again = await new Rooms(definitions, { pollMs: 0, maxUnsavedBytes: 50 }).join("f1", "ann", api.as("ann"));
  expect(await again.room.restore(again.token, 2, [set(["text"], "t".repeat(400))])).toEqual({ refused: "too_large", at: 0 });
});

test("a member who calls more often than a form does is refused for a while; the others are not", async () => {
  let now = 1000;
  const api = madeUpApi();
  const all = new Rooms(definitions, { pollMs: 0, maxCallsPerSecond: 2, now: () => now });
  const ann = await all.join("f1", "ann", api.as("ann"));
  const bob = await all.join("f1", "bob", api.as("bob"));
  for (let call = 0; call < 10; call += 1) {
    expect(await ann.room.apply(ann.token, [set(["text"], `t${call}`)])).toMatchObject({ serial: expect.any(Number) });
  }
  expect(await ann.room.apply(ann.token, [set(["text"], "more")])).toEqual({ refused: "too_fast", at: 0 });
  expect(ann.room.claim(ann.token, { steps: ["note"] })).toEqual({ claimed: false, refused: "too_fast" });
  expect(await bob.room.apply(bob.token, [set(["note"], "of bob")])).toMatchObject({ serial: expect.any(Number) });
  expect(ann.room.snapshot().draft).toMatchObject({ text: "t9", note: "of bob" });
  now += 5000;
  expect(await ann.room.apply(ann.token, [set(["text"], "later")])).toMatchObject({ serial: expect.any(Number) });
  // (no limit, where 0 is said; and what is no number is the default)
  const free = await new Rooms(definitions, { pollMs: 0, maxCallsPerSecond: 0, maxUnsavedBytes: Number.NaN }).join("f1", "ann", api.as("ann"));
  for (let call = 0; call < 150; call += 1) await free.room.apply(free.token, [set(["text"], `t${call}`)]);
  expect(free.room.snapshot().draft.text).toBe("t149");
});

test("a server keeps only so many rooms, and a room only so many members: a draft that was left gives way, people do not", async () => {
  let now = 1000;
  const item = (id: string) => {
    const api = madeUpApi();
    const as = (user: string): RoomApi => ({ ...api.as(user), editView: async () => ({ ...(await api.as(user).editView()), id }) });
    return { as };
  };
  const all = new Rooms(definitions, { pollMs: 0, maxRooms: 2, maxMembers: 2, now: () => now });
  const [one, two, three] = [item("f1"), item("f2"), item("f3")];
  const first = await all.join("f1", "ann", one.as("ann"));
  const second = await all.join("f2", "ann", two.as("ann"));
  // (both have someone in them: no third)
  await expect(all.join("f3", "bob", three.as("bob"))).rejects.toMatchObject({ status: 409, what: "rooms", name: "ApiError" });
  expect(all.size).toBe(2);
  // (one more into a room there is, is no new room; a third member is one too many)
  await all.join("f1", "bob", one.as("bob"));
  await expect(all.join("f1", "cat", one.as("cat"))).rejects.toMatchObject({ status: 409, what: "members" });
  // (a room left with changes is kept, until its place is wanted)
  await second.room.apply(second.token, [set(["text"], "left")]);
  second.room.leave(second.token);
  expect(all.find("f2")).toBe(second.room);
  now += 1000;
  const third = await all.join("f3", "bob", three.as("bob"));
  expect(all.find("f2")).toBeUndefined();
  expect(second.room.open).toBe(false);
  expect(all.find("f3")).toBe(third.room);
  expect(all.find("f1")).toBe(first.room);
  expect(all.size).toBe(2);
});
