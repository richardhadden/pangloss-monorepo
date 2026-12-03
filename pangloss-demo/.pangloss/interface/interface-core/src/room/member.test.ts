import { expect, test } from "vitest";
import { ApiError } from "../api/client";
import { definitions, madeUpApi } from "./madeUp";
import { callRenewed, followAsMember, inRoom, isRoomGone } from "./member";
import type { RoomFeedAnswer } from "./member";
import { Rooms } from "./room";

const rooms = () => new Rooms(definitions, { pollMs: 0 });
const set = (steps: string[], value: unknown) => ({ op: "set", steps, value });

// A wait that a test ends by hand: `tick()` lets the one that is waiting go on
function byHand() {
  let go: (() => void) | undefined;
  const wait = (_ms: number, signal?: AbortSignal) =>
    new Promise<void>((resolve) => {
      go = resolve;
      signal?.addEventListener("abort", () => resolve(), { once: true });
    });
  return { wait, tick: () => go?.() };
}

// Reads a feed in the background: what it has yielded, how it ended
function reading(feed: AsyncGenerator<RoomFeedAnswer>) {
  const seen: RoomFeedAnswer[] = [];
  const state: { done: boolean; error?: unknown } = { done: false };
  const run = (async () => {
    try {
      for await (const answer of feed) seen.push(answer);
    } catch (error) {
      state.error = error;
    }
    state.done = true;
  })();
  return { seen, state, run };
}
const settle = () => new Promise((resolve) => setTimeout(resolve, 0));

test("opening the feed joins the room; it sends the room with a token, and closing it leaves", async () => {
  const api = madeUpApi();
  const all = rooms();
  const closing = new AbortController();
  const ann = reading(followAsMember({ rooms: all, id: "f1", who: async () => ({ user: "ann", name: null }), api: api.as("ann"), signal: closing.signal, wait: byHand().wait }));
  await settle();
  expect(ann.seen).toHaveLength(1);
  expect(ann.seen[0]).toMatchObject({ editors: ["ann"], version: 1, changed: false });
  const token = ann.seen[0]!.token;
  expect(token).toMatch(/^[0-9a-f-]{36}$/);
  const room = all.find("f1")!;
  // (the token is the member's: a change made with it comes back down the feed)
  const applied = await room.apply(token, [set(["text"], "two")]);
  await settle();
  expect(ann.seen.at(-1)).toMatchObject({ token, serial: (applied as { serial: number }).serial, draft: { text: "two" } });
  closing.abort();
  await ann.run;
  expect(ann.state.error).toBeUndefined();
  expect(room.snapshot().editors).toEqual([]);
  await expect(room.apply(token, [])).rejects.toMatchObject({ code: "no_member" });
});

test("each feed is a member of its own: two tabs of one person have two tokens, and one may close", async () => {
  const api = madeUpApi();
  const all = rooms();
  const first = new AbortController();
  const one = reading(followAsMember({ rooms: all, id: "f1", who: async () => ({ user: "ann", name: null }), api: api.as("ann"), signal: first.signal, wait: byHand().wait }));
  const two = reading(followAsMember({ rooms: all, id: "f1", who: async () => ({ user: "ann", name: null }), api: api.as("ann"), wait: byHand().wait }));
  await settle();
  expect(one.seen[0]!.token).not.toBe(two.seen[0]!.token);
  first.abort();
  await one.run;
  const room = all.find("f1")!;
  expect(room.snapshot().editors).toEqual(["ann"]);
  expect(await room.apply(two.seen[0]!.token, [set(["text"], "two")])).toHaveProperty("serial");
});

test("someone the API does not know, or does not let edit, joins nothing: its refusal ends the feed", async () => {
  const api = madeUpApi();
  const all = rooms();
  const unknown = reading(
    followAsMember({ rooms: all, id: "f1", who: async () => Promise.reject(new ApiError(401, "Not authenticated")), api: api.as("eve") }),
  );
  await unknown.run;
  expect(unknown.state.error).toMatchObject({ status: 401 });
  expect(api.asked.editView).toBe(0);
  api.refuse("eve", new ApiError(403, "Not allowed"));
  const refused = reading(followAsMember({ rooms: all, id: "f1", who: async () => ({ user: "eve", name: null }), api: api.as("eve") }));
  await refused.run;
  expect(refused.state.error).toMatchObject({ status: 403 });
  expect(refused.seen).toEqual([]);
  expect(all.size).toBe(0);
});

test("the API is asked again who they are: one it no longer knows is put out, and its refusal ends the feed", async () => {
  const api = madeUpApi();
  const all = rooms();
  const clock = byHand();
  let known: "yes" | "down" | "no" = "yes";
  let asked = 0;
  const who = async () => {
    asked += 1;
    if (known === "down") throw new ApiError(502, "Bad gateway");
    if (known === "no") throw new ApiError(401, "Not authenticated");
    return { user: "ann", name: null };
  };
  const ann = reading(followAsMember({ rooms: all, id: "f1", who, api: api.as("ann"), wait: clock.wait }));
  const bob = reading(followAsMember({ rooms: all, id: "f1", who: async () => ({ user: "bob", name: null }), api: api.as("bob"), wait: byHand().wait }));
  await settle();
  expect(asked).toBe(1);
  clock.tick();
  await settle();
  expect(asked).toBe(2);
  expect(ann.state.done).toBe(false);
  // (an API that cannot be reached puts no one out)
  known = "down";
  clock.tick();
  await settle();
  expect(asked).toBe(3);
  expect(ann.state.done).toBe(false);
  known = "no";
  clock.tick();
  await ann.run;
  expect(ann.state.error).toMatchObject({ status: 401 });
  expect(all.find("f1")!.snapshot().editors).toEqual(["bob"]);
  expect(bob.state.done).toBe(false);
  // (and the other is told they left)
  await settle();
  expect(bob.seen.at(-1)!.editors).toEqual(["bob"]);
});

test("cookies that have become someone else's put the member out", async () => {
  const api = madeUpApi();
  const all = rooms();
  const clock = byHand();
  let name = "ann";
  const ann = reading(followAsMember({ rooms: all, id: "f1", who: async () => ({ user: name, name: null }), api: api.as("ann"), wait: clock.wait }));
  await settle();
  name = "bob";
  clock.tick();
  await ann.run;
  expect(ann.state.error).toMatchObject({ status: 401 });
  expect(all.size).toBe(0);
});

test("a feed that comes back joins again: the draft kept is the one it finds, under a new token", async () => {
  const api = madeUpApi();
  const all = rooms();
  const first = new AbortController();
  const before = reading(followAsMember({ rooms: all, id: "f1", who: async () => ({ user: "ann", name: null }), api: api.as("ann"), signal: first.signal, wait: byHand().wait }));
  await settle();
  const old = before.seen[0]!.token;
  await all.find("f1")!.apply(old, [set(["text"], "two")]);
  first.abort();
  await before.run;
  const after = reading(followAsMember({ rooms: all, id: "f1", who: async () => ({ user: "ann", name: null }), api: api.as("ann"), wait: byHand().wait }));
  await settle();
  expect(after.seen[0]).toMatchObject({ draft: { text: "two" }, changed: true, editors: ["ann"] });
  expect(after.seen[0]!.token).not.toBe(old);
  // (a call still on its way with the old token is told so, and is not an error)
  expect(await inRoom(all, "f1", (room) => room.apply(old, [set(["text"], "three")]))).toEqual({ gone: "no_member" });
  expect(await inRoom(all, "f1", (room) => room.apply(after.seen[0]!.token, [set(["text"], "three")]))).toHaveProperty("serial");
});

test("a call is answered by the room; what the room will not take is an answer, anything else is thrown", async () => {
  const api = madeUpApi();
  const all = rooms();
  expect(await inRoom(all, "f1", () => "never")).toEqual({ gone: "no_member" });
  const { room, token } = await all.join("f1", "ann", api.as("ann"));
  expect(await inRoom(all, "f1", (found) => found === room)).toBe(true);
  const refused = await inRoom(all, "f1", (found) => found.apply(token, [set(["zoteroKey"], "x")]));
  expect(refused).toEqual({ refused: "read_only", at: 0 });
  expect(isRoomGone(refused)).toBe(false);
  // (what the API refuses of a save is the saver's to see, as it is)
  await room.apply(token, [set(["text"], "REFUSE")]);
  await expect(inRoom(all, "f1", (found) => found.save(token))).rejects.toMatchObject({ status: 422 });
  // (an ended room is still the one that answers, and says so)
  api.become({ deleted: true });
  await room.check();
  const gone = await inRoom(all, "f1", (found) => found.apply(token, [set(["text"], "two")]));
  expect(gone).toEqual({ gone: "ended" });
  expect(isRoomGone(gone)).toBe(true);
});

test("in the browser, a call refused for a cookie that ran out is made once more with a new one", async () => {
  let calls = 0;
  let renewals = 0;
  const refusedOnce = async () => {
    calls += 1;
    if (calls === 1) throw new ApiError(401, "Not authenticated");
    return "saved";
  };
  const renew = async () => {
    renewals += 1;
    return 1800;
  };
  expect(await callRenewed(refusedOnce, renew)).toBe("saved");
  expect([calls, renewals]).toEqual([2, 1]);
  // (no new cookie could be had: the refusal is the answer)
  calls = 0;
  await expect(callRenewed(refusedOnce, async () => undefined)).rejects.toMatchObject({ status: 401 });
  expect(calls).toBe(1);
  // (refused again with the new cookie: no third call)
  calls = 0;
  const always = async () => {
    calls += 1;
    throw new ApiError(401, "Not authenticated");
  };
  await expect(callRenewed(always, renew)).rejects.toMatchObject({ status: 401 });
  expect(calls).toBe(2);
  // (any other refusal is not a matter of cookies; an error that crossed the wire is a plain one with a name)
  renewals = 0;
  await expect(callRenewed(async () => Promise.reject(new ApiError(422, "no")), renew)).rejects.toMatchObject({ status: 422 });
  expect(renewals).toBe(0);
  calls = 0;
  const crossed = async () => {
    calls += 1;
    if (calls === 1) throw Object.assign(new Error("401 Not authenticated"), { name: "ApiError" });
    return "saved";
  };
  expect(await callRenewed(crossed, renew)).toBe("saved");
});

test("the feed of the first one into a room left with changes says whose they were; a feed opened after it does not", async () => {
  const api = madeUpApi();
  const all = rooms();
  const leaving = new AbortController();
  const ann = reading(followAsMember({ rooms: all, id: "f1", who: async () => ({ user: "ann", name: null }), api: api.as("ann"), signal: leaving.signal, wait: byHand().wait }));
  await settle();
  expect(ann.seen[0]!.kept).toBeUndefined();
  await all.find("f1")!.apply(ann.seen[0]!.token, [set(["text"], "left")]);
  leaving.abort();
  await ann.run;
  const bob = reading(followAsMember({ rooms: all, id: "f1", who: async () => ({ user: "bob", name: null }), api: api.as("bob"), wait: byHand().wait }));
  await settle();
  expect(bob.seen[0]).toMatchObject({ kept: { by: ["ann"] }, draft: { text: "left" }, changed: true, members: 1 });
  const cat = reading(followAsMember({ rooms: all, id: "f1", who: async () => ({ user: "cat", name: null }), api: api.as("cat"), wait: byHand().wait }));
  await settle();
  expect(cat.seen[0]!.kept).toBeUndefined();
  // (it is of the connection: every answer of bob's has it)
  expect(bob.seen.at(-1)).toMatchObject({ kept: { by: ["ann"] }, members: 2 });
});

test("the feed says which of those present its reader is, with the name the API has for them", async () => {
  const api = madeUpApi();
  const all = rooms();
  const ann = reading(followAsMember({ rooms: all, id: "f1", who: async () => ({ user: "ann", name: "Ann Lee" }), api: api.as("ann"), wait: byHand().wait }));
  const bob = reading(followAsMember({ rooms: all, id: "f1", who: async () => ({ user: "bob", name: null }), api: api.as("bob"), wait: byHand().wait }));
  await settle();
  const last = ann.seen.at(-1)!;
  expect(last.present).toMatchObject([
    { user: "ann", name: "Ann Lee", away: false },
    { user: "bob", name: null, away: false },
  ]);
  expect(last.member).toBe(last.present[0]!.member);
  expect(bob.seen.at(-1)!.member).toBe(last.present[1]!.member);
});

test("a feed closed by one who said they were away keeps their place: the next, with the token, is them again", async () => {
  const api = madeUpApi();
  const all = rooms();
  const who = async () => ({ user: "ann", name: null });
  const bob = reading(followAsMember({ rooms: all, id: "f1", who: async () => ({ user: "bob", name: null }), api: api.as("bob"), wait: byHand().wait }));
  const hiding = new AbortController();
  const ann = reading(followAsMember({ rooms: all, id: "f1", who, api: api.as("ann"), signal: hiding.signal, wait: byHand().wait }));
  await settle();
  const { token, member } = ann.seen[0]!;
  const room = all.find("f1")!;
  room.attend(token, true);
  hiding.abort();
  await ann.run;
  await settle();
  expect(bob.seen.at(-1)!.present).toMatchObject([{ user: "bob" }, { user: "ann", away: true }]);
  // (what they had typed as the tab was hidden still goes up)
  expect(await room.apply(token, [set(["text"], "two")])).toHaveProperty("serial");

  const back = reading(followAsMember({ rooms: all, id: "f1", who, api: api.as("ann"), token, wait: byHand().wait }));
  await settle();
  expect(back.seen[0]).toMatchObject({ token, member, draft: { text: "two" } });
  expect(bob.seen.at(-1)!.present).toMatchObject([{ user: "bob" }, { member, user: "ann", away: false }]);

  // (someone else's token is no way in as them: a member of their own)
  const eve = reading(followAsMember({ rooms: all, id: "f1", who: async () => ({ user: "eve", name: null }), api: api.as("eve"), token, wait: byHand().wait }));
  await settle();
  expect(eve.seen[0]!.token).not.toBe(token);
  expect(eve.seen[0]!.present.map((each) => each.user)).toEqual(["bob", "ann", "eve"]);
});

test("one who is put out is gone, away or not", async () => {
  const api = madeUpApi();
  const all = rooms();
  const clock = byHand();
  let known = true;
  const who = async () => {
    if (!known) throw new ApiError(401, "Not authenticated");
    return { user: "ann", name: null };
  };
  const ann = reading(followAsMember({ rooms: all, id: "f1", who, api: api.as("ann"), wait: clock.wait }));
  const bob = reading(followAsMember({ rooms: all, id: "f1", who: async () => ({ user: "bob", name: null }), api: api.as("bob"), wait: byHand().wait }));
  await settle();
  all.find("f1")!.attend(ann.seen[0]!.token, true);
  known = false;
  clock.tick();
  await ann.run;
  expect(ann.state.error).toMatchObject({ status: 401 });
  await settle();
  expect(bob.seen.at(-1)!.present.map((each) => each.user)).toEqual(["bob"]);
});
