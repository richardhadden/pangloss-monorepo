// The item of a form that several people edit: the draft of a room (implementation_docs/live-editing-plan.md, step
// 2.4). The same `ItemFormState` as a form of one's own (`createItemFormState`), so every field and every module's
// part reads and writes as it does there. What differs:
//
// - the item is an optimistic store over the room's feed: a write is shown at once, over the room's draft, until the
//   feed brings the draft that has it;
// - a write by path becomes a change by keys (`changeFor`), with what the form's hooks wrote after it
//   (`changesBetween`), and every new node in it given an id (`withKeys`). The writes of one handler are one batch,
//   made in the room whole or not at all; batches go up one at a time;
// - while a change of ours is on its way nothing the feed brings is shown (how Solid's transitions work: stage 0),
//   so what is typed is kept beside the store, shown from there, and sent when the typing stops for a moment.
import { action, createContext, createOptimisticStore, createSignal, createStore, onCleanup, untrack, until, useContext } from "solid-js";
import type { Accessor, ParentProps } from "solid-js";
import type { KeptDraft, RoomApplied, RoomClaimed, RoomDiscarded, RoomFeedAnswer, RoomGone, RoomLimit, RoomRestored, RoomSaved, RoomSnapshot } from "../room";
import { addressInside, addressOf, applyChange, changeFor, changesBetween, findAnchored, getAt, partIds, withKeys } from "../schema";
import type { AnchoredStep, DraftAddress, DraftChange, DraftEdit, DraftRefusal, FieldProblem, FormData, Path } from "../schema";
import type { ModelDefinitions } from "../types";
import { createFormChrome } from "./form";
import type { FormClaims, ItemFormOptions, ItemFormState } from "./form";

/** The room, as the browser reaches it (the application's feed and server functions) */
export interface RoomLink {
  /** The feed's first answer: what the form is drawn from */
  first: RoomFeedAnswer;
  /** The answers after it, for as long as the form is there */
  rest: () => AsyncIterable<RoomFeedAnswer>;
  change: (token: string, changes: DraftChange[]) => Promise<RoomApplied | RoomGone>;
  /**
   * Gives a room that was made again (the server started again while the form was open) the draft the form had: the
   * changes that make the saved `version` into it (`Room.restore`)
   */
  restore: (token: string, version: number, changes: DraftChange[]) => Promise<RoomRestored | RoomGone>;
  /** "Keep mine" at a conflict, by the steps the room said it at */
  settle: (token: string, steps: AnchoredStep[]) => Promise<unknown>;
  /** Saves the room's draft as whoever calls. What the API refuses is thrown, as its `ApiError` */
  save: (token: string, acknowledgeCitations?: "changes" | "removals") => Promise<RoomSaved | RoomGone>;
  /** Gives up what is not saved in the room's draft, unless another person is in the room */
  discard: (token: string) => Promise<RoomDiscarded | RoomGone>;
  /** Asks for a place in the draft for this connection (the field being written in), or, with null, lets go of it */
  claim: (token: string, address: DraftAddress | null) => Promise<RoomClaimed | RoomGone>;
}

/**
 * What a save through the room came to: what the room answers (`RoomSaved`: `saved`, `unchanged`, or `stale`, when
 * a version saved meanwhile was taken in first and the saver is to look and save again), or that it was not asked:
 * `unsent` (a change of ours did not reach the room, or the room could not be reached), `ended` (the item is no
 * longer what the form is of)
 */
export type RoomSaveResult = RoomSaved | { status: "unsent" } | { status: "ended" };

/**
 * What discarding the room's draft came to: what the room answers (`RoomDiscarded`: done, or not, as `others` are in
 * the room), or that it was not asked (`unsent`, `ended`, as for a save)
 */
export type RoomDiscardResult = RoomDiscarded | { status: "unsent" } | { status: "ended" };

/**
 * Why a change that was shown is taken back: the room refused it (`claimed`: it is in a field someone else is
 * writing in; `too_large`, `too_fast`: a limit of the room, `RoomLimit`), has ended, or could not be reached
 */
export type ChangeRefused = DraftRefusal | RoomLimit | "claimed" | "ended" | "unreachable";

export interface RoomFormOptions extends Pick<ItemFormOptions, "fill" | "binder" | "fixed"> {
  definitions: ModelDefinitions;
  link: RoomLink;
  /** How long typing must stop before what was typed is sent (300 ms) */
  pauseMs?: number;
  /** How long a change waits for the feed to bring it, or for a feed that comes back, before it is given up (15 s) */
  waitMs?: number;
  /** Told when changes that were shown are taken back; `by`: who holds the field, for `claimed` */
  onRefused?: (why: ChangeRefused, by?: string) => void;
  /**
   * Told when the room was made again under the form (the server started again) while there was something not saved:
   * `given`, the new room has it, from this form; `lost`, the item was saved meanwhile, and it could not be given
   */
  onRemade?: (what: "given" | "lost") => void;
}

/** What the room says beside the draft */
export type RoomState = Omit<RoomSnapshot, "draft"> & {
  /** Which of `present` this browser's connection is */
  member: string;
  /** How many times the room was made again while this form was open: a serial is of one of them */
  remade: number;
};

export interface RoomFormState extends ItemFormState {
  /** The room as the feed last said it (reactive): who is in it, the version, what was saved, what was set aside, whether it ended */
  room: Accessor<RoomState>;
  /** The token of the feed as it is now, for a call (a save) */
  token: () => string;
  /**
   * Sends what is typed now, and resolves when every change made so far has been answered by the room and brought
   * back by the feed (true), or was not in `waitMs` (false): what a save waits for
   */
  settled: () => Promise<boolean>;
  /**
   * Sends what is typed now, without waiting for the pause: when the box is left. What is done next (a button that
   * moves the part the box is in) then reads it in the item
   */
  flush: () => void;
  /**
   * Saves the room's draft as this person: sends what is typed, waits until the room has every change made here,
   * and asks the room to save. What the API refuses (a 422, cited documents to acknowledge) is thrown, to this
   * caller alone
   */
  save: (acknowledgeCitations?: "changes" | "removals") => Promise<RoomSaveResult>;
  /**
   * The room as the feed last said it, plain: not reactive, and not held back by a change of ours that is being
   * shown. After `settled()` it says whether there is something to save and how many are in the room: what is asked
   * before the form is left
   */
  now: () => RoomState;
  /** Whether a change made here has not come back down the feed yet (plain: not reactive, and true at once) */
  ahead: () => boolean;
  /**
   * The draft this form found when it was opened, if the room had been left with changes not saved and no one in
   * it: whose they were and since when
   */
  kept: KeptDraft | undefined;
  /**
   * Gives up what is not saved, for everyone: the draft is the saved version again. Sends what is typed first, so
   * that it goes too. Not done while another person is in the room
   */
  discard: () => Promise<RoomDiscardResult>;
}

interface Batch {
  changes: DraftChange[];
  /** The serial of the room that has it, once the room has said */
  serial?: number;
  /** Resolved when the room has answered: its serial, or nothing if the changes were not made */
  done: Promise<number | undefined>;
  answer: (serial: number | undefined) => void;
}

const copy = <T,>(value: T): T => structuredClone(value);
const keyOf = (value: unknown) => JSON.stringify(value);
const addressKey = (change: DraftChange) => keyOf([change.node ?? null, change.steps]);

function newBatch(changes: DraftChange[] = []): Batch {
  let answer!: Batch["answer"];
  const done = new Promise<number | undefined>((resolve) => (answer = resolve));
  return { changes, done, answer };
}

export function createRoomFormState(options: RoomFormOptions): RoomFormState {
  const { definitions, link, fill, binder } = options;
  const pauseMs = options.pauseMs ?? 300;
  const waitMs = options.waitMs ?? 15_000;
  // (how many rooms this form has been in but the first: a serial counts within one)
  let remade = 0;
  const shaped = ({ draft, token: _token, kept: _kept, ...room }: RoomFeedAnswer) => ({ item: draft, room: { ...room, remade } as RoomState });

  // What the feed last said, and that with our changes that it does not have yet (`mirror`): plain, and what every
  // change is worked out from, since the store shows a write only after the tick it was made in
  let last = copy(link.first.draft);
  let lastSerial = link.first.serial;
  let lastRoom: RoomState = shaped(link.first).room;
  let mirror = copy(last);
  let token = link.first.token;
  let tokenChanged: (() => void)[] = [];
  // (batches in the order they were made: answered by the room and not yet in the feed; waiting to be sent, the
  // first of them on its way; being gathered in this tick; typed and not sent yet)
  let answered: Batch[] = [];
  const queue: Batch[] = [];
  let open: Batch | undefined;
  let typed: DraftChange[] = [];
  let typingTimer: ReturnType<typeof setTimeout> | undefined;
  let flight: Promise<void> | undefined;
  let idle: (() => void)[] = [];
  let gone = false;
  // (how many batches of ours the feed does not have)
  let ahead = 0;
  // (the ids of the parts made here that the feed may not have said are new yet)
  let madeHere = new Set<string>();
  const count = () => {
    ahead = answered.length + queue.length + (open ? 1 : 0) + (typed.length > 0 ? 1 : 0);
    if (ahead === 0) {
      // (the feed has all of ours: what is new, it says)
      madeHere = new Set();
      const waiting = idle;
      idle = [];
      for (const wake of waiting) wake();
    }
  };
  // (whether something typed has not been sent: there is then something to save, whatever the room says. What was
  // sent says so in the store, with the change: a signal written in the tick that starts an action is held with it. `ownedWrite`: a
  // form that is left sends what was typed as it goes, in its cleanup)
  const [typedAhead, setTypedAhead] = createSignal(false, { ownedWrite: true });
  const rebuild = () => {
    mirror = copy(last);
    const ours = [...answered, ...queue, ...(open ? [open] : [])].flatMap((batch) => batch.changes);
    for (const change of [...ours, ...typed]) applyChange(definitions, mirror, change);
  };

  // The room was made again under the form (step 4.1: the server started again, or the room was given up while the
  // form's feed was down). Its serials start again. If there was something not saved, and the item is at the version
  // it was a draft of, the new room is given it: the changes from the saved version, which is the new room's draft,
  // to the draft this form last had, sent before anything else of ours (`send`)
  let giving: { version: number; changes: DraftChange[] } | undefined;
  // (the serial of the new room that has what was given: no draft of that room before it is shown)
  let givenAt: number | undefined;
  let lost = false;
  const madeAgain = (answer: RoomFeedAnswer) => {
    const had = lastRoom.changed || answered.length > 0;
    const was = copy(last);
    for (const change of answered.flatMap((batch) => batch.changes)) applyChange(definitions, was, change);
    remade += 1;
    answered = [];
    lastSerial = -1;
    giving = undefined;
    givenAt = undefined;
    if (!had) return;
    if (answer.version !== lastRoom.version) {
      lost = true;
      return;
    }
    // (a room that has changes already was given them by a form that was back before this one, which had the same
    // draft; what this one had not sent, it sends as it would have)
    if (answer.changed) return;
    const changes = changesBetween(definitions, answer.draft, was);
    if (changes.length === 0) return;
    giving = { version: answer.version, changes };
    // (sent with the first batch there is, and on its way before this draft is looked at: a batch of nothing, if
    // none is waiting)
    if (queue.length === 0) {
      queue.push(newBatch());
      void pump();
    }
  };

  const [view, setView] = createOptimisticStore<{ item: FormData; room: RoomState }>(
    async function* () {
      yield shaped(link.first);
      for await (const answer of link.rest()) {
        // (before the token is told: a change that waits for it goes after what is given back)
        if (answer.room !== lastRoom.room) madeAgain(answer);
        if (answer.token !== token) {
          token = answer.token;
          const waiting = tokenChanged;
          tokenChanged = [];
          for (const wake of waiting) wake();
          // (what is held here is asked for again: a new member holds nothing)
          told = "";
          if (wanted) void tellClaim();
        }
        // (a change on its way may or may not be in this draft: the room's answer says which)
        while (flight) await flight;
        last = copy(answer.draft);
        lastSerial = answer.serial;
        lastRoom = shaped(answer).room;
        answered = answered.filter((batch) => batch.serial! > lastSerial);
        rebuild();
        count();
        // (the new room as it was before it was given the draft is not shown: the form would be the saved version
        // for a moment)
        if (givenAt !== undefined) {
          if (answer.serial < givenAt) continue;
          givenAt = undefined;
        }
        yield shaped(answer);
        if (lost) {
          lost = false;
          options.onRemade?.("lost");
        }
      }
    },
    shaped(copy(link.first)),
    { key: "id", seedLoadingValue: true },
  );

  // What is typed, by where it is (the key of its change): shown in place of the store's value while it is there
  const [typing, setTyping] = createStore<Record<string, { value: unknown }>>({});
  const [typingCount, setTypingCount] = createSignal(0);
  const overlay = new Set<string>();
  const dropTyping = (key: string, unless?: (value: unknown) => boolean) => {
    if (!overlay.has(key)) return;
    if (unless?.(untrack(() => typing[key]?.value))) return;
    overlay.delete(key);
    setTyping((draft) => {
      delete draft[key];
    });
    setTypingCount(overlay.size);
  };

  // Shows changes over the room's draft until the feed has them (or the room did not make them: they are then gone)
  const show = action(function* (changes: DraftChange[], done: Promise<number | undefined>) {
    setView((draft) => {
      for (const change of changes) applyChange(definitions, draft.item, change);
      draft.room.changed = true;
    });
    const serial: number | undefined = yield done;
    if (serial === undefined) return;
    // (the serial is of the room there is now: a room made after it has the change, or it was given up)
    const of = remade;
    try {
      yield until(() => view.room.remade > of || (view.room.remade === of && view.room.serial >= serial), { timeout: waitMs });
    } catch {
      // (the feed is down: the draft it brings when it is back has the change)
    }
  });
  const shown = (changes: DraftChange[], done: Promise<number | undefined>) => show(changes, done).catch(() => undefined);

  const untilTokenChanges = () =>
    new Promise<boolean>((resolve) => {
      const timer = setTimeout(() => resolve(false), waitMs);
      tokenChanged.push(() => {
        clearTimeout(timer);
        resolve(true);
      });
    });
  // (a call that did not reach the server, which is down or being started again, is made again for a while: what
  // the server itself refused is thrown at once. A change that was made, and whose answer was lost, is refused the
  // second time if it added something, by its id, and is otherwise made twice to no effect)
  async function reached<T>(call: () => Promise<T>): Promise<T> {
    const until_ = Date.now() + waitMs;
    while (true) {
      try {
        return await call();
      } catch (error) {
        const refused = error instanceof Response || typeof (error as { status?: unknown } | null)?.status === "number";
        if (refused || gone || Date.now() >= until_) throw error;
        await new Promise((resolve) => setTimeout(resolve, Math.min(500, waitMs / 4)));
      }
    }
  }
  // (the room's serial that has the changes, or why they were not made)
  async function send(changes: DraftChange[]): Promise<number | ChangeRefused | { claimedBy: string }> {
    while (true) {
      const with_ = token;
      if (giving) {
        // (first, to a room made again: the draft this form had in the one before)
        const back = giving;
        let given: RoomRestored | RoomGone;
        try {
          given = await reached(() => link.restore(with_, back.version, back.changes));
        } catch {
          return "unreachable";
        }
        if ("gone" in given) {
          if (given.gone === "ended") return "ended";
          if (token === with_ && !(await untilTokenChanges())) return "unreachable";
          continue;
        }
        if (giving === back) {
          giving = undefined;
          // (not taken: another form was back first, and the room has the draft from it; or the item was saved)
          if ("serial" in given) {
            givenAt = given.serial;
            answered.push({ ...newBatch(back.changes), serial: given.serial });
            options.onRemade?.("given");
          }
        }
      }
      // (a batch of nothing: only there to carry what was given back)
      if (changes.length === 0) return givenAt ?? 0;
      let answer: RoomApplied | RoomGone;
      try {
        answer = await reached(() => link.change(with_, changes));
      } catch {
        return "unreachable";
      }
      if ("serial" in answer) return answer.serial;
      if ("refused" in answer) return answer.refused === "claimed" ? { claimedBy: answer.by } : answer.refused;
      if (answer.gone === "ended") return "ended";
      // (the feed this token came with was closed: with the token of the one that takes its place)
      if (token === with_ && !(await untilTokenChanges())) return "unreachable";
    }
  }
  let pumping = false;
  async function pump() {
    if (pumping) return;
    pumping = true;
    while (queue.length > 0) {
      const batch = queue[0]!;
      let landed!: () => void;
      flight = new Promise<void>((resolve) => (landed = resolve));
      const result = gone ? "ended" : await send(batch.changes);
      queue.shift();
      if (typeof result === "number") {
        batch.serial = result;
        if (result > lastSerial) answered.push(batch);
      } else {
        if (result === "ended") gone = true;
        rebuild();
        if (typeof result === "object") options.onRefused?.("claimed", result.claimedBy);
        else options.onRefused?.(result);
      }
      batch.answer(typeof result === "number" ? result : undefined);
      flight = undefined;
      landed();
      count();
    }
    pumping = false;
  }
  // (the batch of this tick: what one handler writes goes together)
  const gather = (changes: DraftChange[]): Batch => {
    if (!open) {
      const batch = (open = newBatch());
      queueMicrotask(() => {
        open = undefined;
        queue.push(batch);
        void pump();
      });
    }
    open.changes.push(...changes);
    count();
    return open;
  };
  // (what was typed goes up: one change for each place, the last, unless something was added between)
  const sendTyped = (display = true) => {
    clearTimeout(typingTimer);
    typingTimer = undefined;
    if (typed.length === 0) return;
    let changes = typed;
    typed = [];
    setTypedAhead(false);
    if (changes.every((change) => change.op !== "add")) {
      const lastAt = new Map(changes.map((change, at) => [addressKey(change), at]));
      changes = changes.filter((change, at) => lastAt.get(addressKey(change)) === at);
    }
    const batch = gather(changes);
    const values = new Map(changes.filter((change) => change.op === "set").map((change) => [addressKey(change), change.value]));
    if (!display) return;
    // (the text stays beside the store until the feed has it: taken away before, the box is written with the old
    // value for a moment and the cursor goes to its end)
    void shown(changes, batch.done).then(() => {
      for (const [key, value] of values) dropTyping(key, (now) => now !== value);
    });
  };

  // One write of the form: the change it is, with what the hooks do after it, made in the mirror
  const write = (edit: DraftEdit) => {
    if (gone) return;
    const adding = edit.op === "set" && typeof edit.value === "object" && edit.value !== null;
    const pending = binder?.before(mirror, edit.path, adding) ?? [];
    const main = changeFor(definitions, mirror, edit);
    const before = mirror;
    const made = copy(mirror);
    const refused = applyChange(definitions, made, main);
    if (refused) {
      options.onRefused?.(refused);
      return;
    }
    const changes = [main];
    if (binder) {
      const after = copy(made);
      binder.after(after, pending);
      // (what a hook copies is new, and has an id like anything new)
      mirror = withKeys(definitions, after);
      // (not this person's own: made where someone else is writing too, `Room.claim`)
      changes.push(...changesBetween(definitions, made, mirror).map((change) => ({ ...change, derived: true as const })));
    } else mirror = made;
    if (adding || changes.length > 1) {
      const had = partIds(definitions, before);
      for (const id of partIds(definitions, mirror)) if (!had.has(id)) madeHere.add(id);
    }
    const key = addressKey(main);
    // (what a box holds as it is typed in: a text or a number at a key, and such a value emptied again)
    const plainValue = (value: unknown) => typeof value === "string" || typeof value === "number";
    const text =
      typeof edit.path.at(-1) === "string" &&
      typeof main.steps.at(-1) === "string" &&
      main.steps.at(-1) !== "type" &&
      (main.op === "set" ? plainValue(main.value) : main.op === "remove" && plainValue(getAt(before, edit.path)));
    if (text) {
      // (the field being written in is this person's again, if it was let go meanwhile: nothing changed for a while)
      reclaim();
      typed.push(...changes);
      overlay.add(key);
      setTyping((draft) => {
        draft[key] = { value: main.op === "set" ? main.value : undefined };
      });
      setTypingCount(overlay.size);
      setTypedAhead(true);
      clearTimeout(typingTimer);
      typingTimer = setTimeout(sendTyped, pauseMs);
      count();
      return;
    }
    // (in the order they were made: what was typed before this goes first)
    sendTyped();
    dropTyping(key);
    void shown(changes, gather(changes).done);
  };

  // The place this person holds: the part something asked for whole (`claims.claim`: the last one), or else the
  // field they write in (the row that has the focus). Asked of the room, one call at a time, the last one wanted
  // winning. What the room does not give is someone else's, and the feed says whose
  type Wanted = { key: string; address: DraftAddress };
  let wanted: Wanted | undefined;
  let row: Wanted | undefined;
  const whole: Wanted[] = [];
  let told = "";
  let telling = false;
  const tellClaim = async () => {
    if (telling) return;
    telling = true;
    while (!gone && (wanted?.key ?? "") !== told) {
      const now = wanted;
      try {
        const answer = await link.claim(token, now?.address ?? null);
        if ("gone" in answer && answer.gone === "ended") break;
      } catch {
        break;
      }
      told = now?.key ?? "";
    }
    telling = false;
  };
  const mine = () => lastRoom.present.find((each) => each.member === lastRoom.member)?.claim;
  const reclaim = () => {
    if (!wanted || telling || mine() !== undefined) return;
    told = "";
    void tellClaim();
  };
  // (asked a moment later, once: the cursor going from one box to the next is a letting go and an asking, and rows
  // one in another each ask for their own, the outermost last. What is wanted then is what the room is told)
  let asking: ReturnType<typeof setTimeout> | undefined;
  const want = () => {
    clearTimeout(asking);
    asking = setTimeout(() => {
      wanted = whole.at(-1) ?? row;
      void tellClaim();
    }, 0);
  };
  const placeOf = (path: Path): Wanted => {
    const address = addressOf(definitions, mirror, path);
    return { key: keyOf(address), address };
  };
  const others = () => view.room.present.filter((each) => each.claim && each.member !== view.room.member);
  const said = (holder: { user: string; name: string | null } | undefined) => holder && { user: holder.user, name: holder.name };
  const claims: FormClaims = {
    hold: (path) => {
      row = placeOf(path);
      want();
    },
    release: (path) => {
      if (row?.key !== placeOf(path).key) return;
      row = undefined;
      want();
    },
    claim: (path) => {
      const place = placeOf(path);
      whole.push(place);
      want();
      return () => {
        const at = whole.indexOf(place);
        if (at < 0) return;
        whole.splice(at, 1);
        want();
      };
    },
    heldBy: (path) => {
      const theirs = others();
      if (theirs.length === 0) return undefined;
      const address = addressOf(definitions, view.item, path);
      return said(theirs.find((each) => addressInside(definitions, view.item, each.claim!, address)));
    },
    heldIn: (path) => {
      const theirs = others();
      if (theirs.length === 0) return undefined;
      const address = addressOf(definitions, view.item, path);
      const near = (claim: DraftAddress) =>
        addressInside(definitions, view.item, claim, address) || addressInside(definitions, view.item, address, claim);
      return said(theirs.find((each) => near(each.claim!)));
    },
  };

  onCleanup(() => {
    // (the form is left: what was typed and not sent yet is sent, and not shown)
    clearTimeout(asking);
    sendTyped(false);
  });

  const chrome = createFormChrome(() => untrack(() => view.room.conflicts.length) > 0);
  const notices = () => binder?.notices?.(view.item) ?? [];
  // (what both the draft and a saved version changed, as the room says it, each where it is now)
  const conflicts = () =>
    view.room.conflicts.flatMap((conflict) => {
      const path = findAnchored(view.item, conflict.steps);
      return path ? [{ ...conflict, path }] : [];
    });
  const conflictsAt = (key: string): FieldProblem[] => {
    const standing = conflicts();
    if (standing.length === 0) return [];
    chrome.rowsChanged();
    return standing
      .filter((conflict) => {
        const row = chrome.rowOf(conflict.path);
        return row !== undefined && keyOf(row) === key;
      })
      .map((conflict): FieldProblem => ({
        path: conflict.path,
        code: "saved_differently",
        params: conflict.by === null ? {} : { user: conflict.by },
        message: "",
        theirs: conflict.theirs,
      }));
  };
  // (where `path` is by keys, if what is typed there could be kept: read only while something is)
  const typedAt = (path: Path): { value: unknown } | undefined => {
    if (typingCount() === 0 || typeof path.at(-1) !== "string") return undefined;
    const change = changeFor(definitions, view.item, { op: "remove", path });
    return change.op === "remove" ? typing[addressKey(change)] : undefined;
  };
  const remove = (path: Path) => {
    write({ op: "remove", path });
    // (the places after it in a list move up: what was found in the list is no longer where it was)
    chrome.clearAt(typeof path.at(-1) === "number" ? path.slice(0, -1) : path);
  };
  const set = (path: Path, value: unknown) => {
    write({ op: "set", path, value });
    chrome.clearAt(path);
  };

  const settled = (): Promise<boolean> => {
    sendTyped();
    if (ahead === 0) return Promise.resolve(true);
    return new Promise<boolean>((resolve) => {
      const timer = setTimeout(() => resolve(false), waitMs);
      idle.push(() => {
        clearTimeout(timer);
        resolve(true);
      });
    });
  };
  // (what the room says, or what is typed and not sent yet. `typed` is asked too, plainly: a signal written in this
  // tick is not read back in it, and Save may be pressed in the tick the last key was)
  const changed = () => {
    const said = view.room.changed || typedAhead();
    return said || typed.length > 0;
  };
  // (a call that is the room's to make, once it has all of ours; with the token of a feed that came back, if the
  // one it was made with was closed)
  async function ask<T extends object>(call: (token: string) => Promise<T | RoomGone>): Promise<T | { status: "unsent" } | { status: "ended" }> {
    if (!(await settled())) return { status: "unsent" };
    while (true) {
      const with_ = token;
      const answer = await call(with_);
      if (!("gone" in answer)) return answer;
      if (answer.gone === "ended") return { status: "ended" };
      if (token === with_ && !(await untilTokenChanges())) return { status: "unsent" };
    }
  }
  return {
    get: (path) => {
      const kept = typedAt(path);
      return kept ? kept.value : getAt(view.item, path);
    },
    set: (path, value) => {
      const object = typeof value === "object" && value !== null;
      if (object) chrome.unfold();
      const filled = fill && object && !Array.isArray(value) ? fill(value as FormData) : value;
      set(path, object ? withKeys(definitions, filled) : filled);
    },
    remove,
    plain: () => copy(mirror),
    headId: link.first.draft.id as string,
    isSaved: (part) => {
      const id = (part as FormData | null | undefined)?.id;
      if (typeof id !== "string" || id === "") return false;
      // (new while the store says so, or the feed's last answer does, or it was made here and the feed may not have
      // said so yet. The feed's answer clears `madeHere` before the store shows that answer: asked of the store alone
      // in between, a new part was saved for a moment, and an editor that draws a saved part otherwise drew its box
      // again, empty, under what was being typed)
      const unsaved = view.room.unsaved.includes(id);
      return !unsaved && !lastRoom.unsaved.includes(id) && !madeHere.has(id);
    },
    // (the room takes in what is saved underneath, for everyone: there is nothing for a form to do)
    takeIn: () => ({ merged: copy(mirror), conflicts: [], setAside: [] }),
    settleConflict: (path, take) => {
      const conflict = untrack(conflicts).find((one) => keyOf(one.path) === keyOf(path));
      if (!conflict) return;
      if (!take) void link.settle(token, conflict.steps).catch(() => undefined);
      else if (conflict.theirs === undefined && typeof path.at(-1) === "string") remove(path);
      else set(path, copy(conflict.theirs));
    },
    fixed: options.fixed,
    problems: chrome.problems,
    setProblems: chrome.setProblems,
    problemsAt: (path) => {
      const key = keyOf(path);
      return [...chrome.placedAt(key), ...notices().filter((notice) => keyOf(notice.path) === key), ...conflictsAt(key)];
    },
    changed,
    edited: changed,
    folds: chrome.folds,
    registerRow: chrome.registerRow,
    claims,
    room: () => view.room,
    token: () => token,
    flush: () => sendTyped(),
    save: (acknowledgeCitations) => ask((with_) => link.save(with_, acknowledgeCitations)),
    now: () => lastRoom,
    ahead: () => ahead > 0,
    kept: link.first.kept,
    discard: () => ask((with_) => link.discard(with_)),
    settled,
  };
}

const RoomFormContext = createContext<RoomFormState | null>(null);

/**
 * Gives the form of the item below it the draft of the item's room. `ItemForm` uses it, and makes no state of its
 * own, if it is the form of that item (an item that exists, with the id of the draft's): a form inside it, of an
 * entity made in a dialog, is its own
 */
export function RoomFormProvider(props: ParentProps<{ state: RoomFormState }>) {
  return <RoomFormContext value={props.state}>{props.children}</RoomFormContext>;
}

/** The draft of a room for the form of the item `id`, if one was given above for that item */
export function useRoomForm(id: string | undefined): RoomFormState | undefined {
  const state = useContext(RoomFormContext);
  return state && id !== undefined && state.headId === id ? state : undefined;
}
