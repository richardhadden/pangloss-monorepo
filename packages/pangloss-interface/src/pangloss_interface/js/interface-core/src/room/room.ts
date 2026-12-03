// The room of a head that is being edited (implementation_docs/live-editing-plan.md, step 2.2): held in the memory of
// the interface's server, never in a browser. It has the saved version the editing is based on (the *base*), the
// unsaved *draft*, and who is in it (and whether each is here or away: step 3.1); it is the one thing that orders their changes. Nothing here knows of a request,
// a cookie or a feed: the API is asked through a `RoomApi` that each member brings (theirs: the API answers as it
// would that person), so that this is tried with a made-up one. The server functions and the feed are the
// application's (step 2.3).
import { ApiError } from "../api/client";
import { getContribution, getEditView, getHeadState, headEnding, updateItem } from "../api/fetch";
import type { ApiClient } from "../api/client";
import type { Contribution, HeadEnding, HeadState } from "../api/fetch";
import { pause } from "../api/poll";
import type { HeadView, ItemBody, Summary } from "../api/types";
import { isEmpty, sameValue } from "../schema/align";
import { addressInside, applyChanges, isDraftChange, newKey, partIds } from "../schema/draftChange";
import type { DraftAddress, DraftRefusal } from "../schema/draftChange";
import { cleanForSave, getAt } from "../schema/formValue";
import type { FormData } from "../schema/formValue";
import { anchorPath, findAnchored, mergeVersions } from "../schema/merge";
import type { AnchoredStep, SetAside } from "../schema/merge";
import { comparableItem } from "../schema/stash";
import type { ModelDefinitions } from "../types";

/** What a room asks of the API about its item, in the name of one person */
export interface RoomApi {
  editView: () => Promise<HeadView>;
  headState: () => Promise<HeadState>;
  /** `contributors`: the notes of the others whose changes the update writes (`contribution`, each asked as its own person) */
  update: (
    body: ItemBody,
    version: number,
    acknowledgeCitations?: "changes" | "removals",
    contributors?: readonly string[],
  ) => Promise<Summary>;
  /** A note, signed by the API, that this person has changed the draft: what names them on a version someone else saves */
  contribution: () => Promise<Contribution>;
}

/** The API for the item, asked through `client` (one that carries a person's cookies) */
export function roomApiOf(client: ApiClient, type: string, id: string): RoomApi {
  return {
    editView: () => getEditView(client, type, id),
    headState: () => getHeadState(client, type, id),
    update: (body, version, acknowledge, contributors) => updateItem(client, type, id, body, version, acknowledge, contributors),
    contribution: () => getContribution(client, type, id),
  };
}

/**
 * A value that the draft and a version saved meanwhile both changed: the draft keeps `ours`, at `steps` (the place by
 * the ids of the nodes on the way, `findAnchored`), and `theirs` is what was saved, `by` whoever saved it
 */
export interface RoomConflict {
  steps: AnchoredStep[];
  ours: unknown;
  theirs: unknown;
  by: string | null;
}

/**
 * One who is in the room, as the others are told of them (step 3.1): a person with the form open twice is two of
 * these. `member` is theirs for as long as they are in the room, and is not the token their calls carry
 */
export interface RoomPresence {
  member: string;
  /** The name of the user, and the full name the API has for them, if any */
  user: string;
  name: string | null;
  /** Their tab cannot be seen: their place is kept (for `awayMs`), and what they had claimed is let go */
  away: boolean;
  /** The place in the draft that is theirs for now (step 3.3), by keys, as a change says where it is */
  claim?: DraftAddress;
}

/** A person in the room, once however many times they have the form open: what is shown of who is there (step 3.2) */
export interface RoomEditor {
  user: string;
  name: string | null;
  /** None of their tabs can be seen */
  away: boolean;
  /** Whether this is whoever `self` (a `RoomPresence.member`) is */
  self: boolean;
}

/** The people `present` are of, each once, in the order they came in */
export function editorsOf(present: readonly RoomPresence[], self?: string): RoomEditor[] {
  const found = new Map<string, RoomEditor>();
  for (const each of present) {
    const has = found.get(each.user);
    if (!has) found.set(each.user, { user: each.user, name: each.name, away: each.away, self: each.member === self });
    else Object.assign(has, { name: has.name ?? each.name, away: has.away && each.away, self: has.self || each.member === self });
  }
  return [...found.values()];
}

/**
 * The letters a person is shown by: the first of the first and of the last word of their name ("Ann de Lee": "AL"),
 * or the first two of a name of one word, or of the user name if they have none
 */
export function initialsOf(user: string, name?: string | null): string {
  const words = (name ?? "").trim().split(/\s+/).filter(Boolean);
  const letters = words.length > 1 ? [words[0]!, words.at(-1)!].map((word) => [...word][0]!) : [...(words[0] ?? user)].slice(0, 2);
  return letters.join("").toLocaleUpperCase();
}

/** A room as its members are sent it: all of it, each time */
export interface RoomSnapshot {
  /**
   * Which room this is: another one each time a room is made for the item (the one before was given up, or the
   * server started again). A form that finds itself in another room gives it the draft it had (`Room.restore`)
   */
  room: string;
  /** Counts up with everything that changes what is sent: a change answers with the serial that has it */
  serial: number;
  draft: FormData;
  /** The saved version the draft is a change of */
  version: number;
  /** Whether the draft is not the base: there is something to save */
  changed: boolean;
  /** The users in the room, each once */
  editors: string[];
  /** How many are in the room, a person with the form open twice counted twice: the last one out is asked before leaving */
  members: number;
  /** Each of them, in the order they came in */
  present: RoomPresence[];
  /** How long a draft with changes is kept after the last one left, in ms */
  keepMs: number;
  /** Those who have changed the draft since the base was saved */
  contributors: string[];
  /**
   * The last version that became the base while the room was open: saved from the room (by one of its members), or
   * from `outside` it and taken in under the draft. `serial` is the one that brought it: a browser tells it once
   */
  saved?: { serial: number; version: number; by: string | null; with: string[]; outside: boolean };
  /** The ids of the parts of the draft that the saved version has not: made in the room, and new until it is saved */
  unsaved: string[];
  /** What a version taken in changed that the draft had changed too, while it stands */
  conflicts: RoomConflict[];
  /** Parts the draft had changed that a version taken in no longer has, each with the serial that set it aside */
  setAside: (SetAside & { serial: number })[];
  /** The item is no longer what the room was made for (deleted, merged away, another class): nothing more is taken */
  ended?: HeadEnding;
}

/**
 * A draft that was left with changes in it and no one in the room: `by` those who had changed it, `since` when the
 * last of them left (ms since 1970). Told to whoever comes into the room next (`Room.keptFor`)
 */
export interface KeptDraft {
  by: string[];
  since: number;
}

/** Why a room does not do what it is asked: the token is of no member (left, or the room was made again), or it has ended */
export class RoomError extends Error {
  constructor(readonly code: "no_member" | "ended") {
    super(`room: ${code}`);
    this.name = "RoomError";
  }
}

/**
 * What `Room.apply` answers: the serial of the draft that has the changes, or why none of them was made. `claimed`:
 * the change at `at` is in a place that is someone else's for now, `by` that user
 */
export type RoomApplied =
  | { serial: number }
  | { refused: DraftRefusal; at: number }
  | { refused: "claimed"; at: number; by: string }
  | { refused: RoomLimit; at: number };

/**
 * A limit of the room that a call met (step 4.2). `too_large`: the draft would hold more that is not saved than a
 * room keeps (`maxUnsavedBytes`). `too_fast`: the member has called more often than a form does (`maxCallsPerSecond`)
 */
export type RoomLimit = "too_large" | "too_fast";

/**
 * What `Room.restore` answers: the serial of the draft that has what was given back, or that nothing was made of it:
 * the item is not at the version it was a draft of, or the room has been given a draft already (`restored: false`),
 * or one of the changes was refused
 */
export type RoomRestored = { serial: number } | { restored: false } | { refused: DraftRefusal | RoomLimit; at: number };

/** What `Room.claim` answers: the place is the member's (or let go), or it is not, as it is in or around the place of `by` */
export type RoomClaimed = { claimed: true } | { claimed: false; by: string } | { claimed: false; refused: "too_fast" };

/**
 * What `Room.save` answers. `saved`: written, and `item` is what the API said of it, `contributors` who had changed
 * the draft. `unchanged`: there was nothing to save. `stale`: something else was saved first; it has been taken in
 * under the draft, which the saver is to look at and save again. A refusal by the API is thrown, to the saver alone
 */
export type RoomSaved =
  | { status: "saved"; item: Summary; contributors: string[] }
  | { status: "unchanged" }
  | { status: "stale" };

/** What `Room.discard` answers: the draft is the saved version again, or nothing was done, as others are in the room */
export type RoomDiscarded = { discarded: true } | { discarded: false; others: string[] };

export interface RoomOptions {
  /** How often the API is asked where the item stands, while anyone is in the room; 0: never (a test asks itself, `check`) */
  pollMs?: number;
  /** How long a draft with changes is kept after the last member left */
  keepMs?: number;
  /** How long the place of a member who is away, and whose feed is closed, is kept: after it they have left */
  awayMs?: number;
  /** How long a place stays its holder's while they change nothing: a cursor left in a box must not block a field */
  claimIdleMs?: number;
  /**
   * How much bigger than the saved version the draft may be, in the characters of its JSON (2,000,000): a change that
   * would make it bigger still is refused, `too_large`. (An item may itself be of any size: the API's to say)
   */
  maxUnsavedBytes?: number;
  /**
   * How many changes and claims a second a member may make, over any five seconds (20; a form makes one call at a
   * time, and sends what is typed at a pause): more are refused, `too_fast`. 0: no limit
   */
  maxCallsPerSecond?: number;
  /** How many may be in the room at once, a person with the form open twice counted twice (50) */
  maxMembers?: number;
  /** The time now, in ms (a test says its own) */
  now?: () => number;
}

/** Options of the rooms of a server, beside those of each room */
export interface RoomsOptions extends RoomOptions {
  /**
   * How many rooms there may be (500). When there are as many, a room that no one is in (a draft that was left, and
   * is kept) is given up for a new one, the longest left first; with none such, no one is let into a new room
   */
  maxRooms?: number;
}

/**
 * Why no one more is let in (step 4.2): there are as many rooms as the server keeps, all with someone in them, or as
 * many in this room as a room takes. Thrown by `Rooms.join` as the API's own refusals are, so a feed ends with it and
 * the page says it (a 409: a feed that ends with a 5xx, a 408, a 425 or a 429 is opened again by the browser, for ever)
 */
export class RoomsFull extends ApiError {
  constructor(readonly what: "rooms" | "members") {
    super(
      409,
      what === "rooms"
        ? "Too many items are being edited at once. Try again in a little while."
        : "Too many people are editing this item at once. Try again in a little while.",
    );
  }
}

// (the length of time a member's calls are counted over, in ms)
const RATE_WINDOW_MS = 5000;

const DEFAULTS: Required<RoomOptions> = {
  pollMs: 2000,
  keepMs: 30 * 60 * 1000,
  awayMs: 30 * 60 * 1000,
  claimIdleMs: 2 * 60 * 1000,
  maxUnsavedBytes: 2_000_000,
  maxCallsPerSecond: 20,
  maxMembers: 50,
  now: () => Date.now(),
};
// (an option that was not given, or is not a number that can be one, is the default: what the environment says is anything)
const withDefaults = <T extends object>(defaults: Required<T>, given: T): Required<T> => {
  const out = { ...defaults };
  for (const [key, value] of Object.entries(given)) {
    if (typeof value === "number" ? Number.isFinite(value) && value >= 0 : value !== undefined) (out as Record<string, unknown>)[key] = value;
  }
  return out;
};
// (a note that runs out within this is asked for again at its person's next change: a save may be a while off)
const NOTE_MARGIN_MS = 60 * 60 * 1000;

interface Member {
  /** What the others know them by (`RoomPresence.member`) */
  key: string;
  user: string;
  name: string | null;
  api: RoomApi;
  away: boolean;
  /** Whether a feed is sending them the room: not so while a tab that is away has closed its own */
  connected: boolean;
  claim?: DraftAddress;
  /** What lets go of their claim, if they change nothing */
  idling?: ReturnType<typeof setTimeout>;
  /** What takes them out, if they do not come back */
  leaving?: ReturnType<typeof setTimeout>;
  /** The draft they found when they came into a room with no one in it */
  kept?: KeptDraft;
  /** Their calls in the time they are counted over: since when, and how many */
  calls?: { since: number; count: number };
}

const copy = <T>(value: T): T => structuredClone(value);
const sameOrBothEmpty = (a: unknown, b: unknown) => (isEmpty(a) && isEmpty(b)) || sameValue(a, b);
const keyOf = (steps: AnchoredStep[]) => JSON.stringify(steps);

export class Room {
  readonly id: string;
  readonly type: string;
  private base: HeadView;
  // (the size of the base, as the characters of its JSON: what the draft's is held against)
  private baseSize: number;
  private draft: FormData;
  /** Which room this is (`RoomSnapshot.room`) */
  readonly made = newKey();
  private serial = 0;
  // (whether a form that was in the room before this one has given it the draft it had)
  private given = false;
  private readonly members = new Map<string, Member>();
  private contributors = new Set<string>();
  // (each person's note that they have changed the draft, from the API as them, with when it runs out, in ms; and
  // the asking for one that is under way. Step 2.9: a version saved by one names the others)
  private readonly notes = new Map<string, { note: string; expires: number }>();
  private readonly noting = new Map<string, Promise<void>>();
  private saved: RoomSnapshot["saved"];
  private conflicts: RoomConflict[] = [];
  private setAside: RoomSnapshot["setAside"] = [];
  private ended: HeadEnding | undefined;
  private dropped = false;
  // (whose the draft was, and since when, while no one is in the room)
  private left: KeptDraft | undefined;
  // (a save under way: changes wait for it)
  private saving: Promise<void> | undefined;
  private polling: AbortController | undefined;
  private keeping: ReturnType<typeof setTimeout> | undefined;
  private readonly waiting = new Set<() => void>();
  private readonly options: Required<RoomOptions>;

  constructor(
    private readonly definitions: ModelDefinitions,
    base: HeadView,
    options: RoomOptions = {},
    /** Called when the room is given up: no one is in it, and nothing is kept */
    private readonly onDrop: (room: Room) => void = () => {},
  ) {
    this.id = base.id;
    this.type = base.type;
    this.base = copy(base);
    this.draft = copy(base);
    this.options = withDefaults(DEFAULTS, options);
    this.baseSize = JSON.stringify(base).length;
  }

  /** Whether no one is in the room: a draft that was left, and is kept; since when (ms since 1970) */
  get leftSince(): number | undefined {
    return this.members.size === 0 ? (this.left?.since ?? 0) : undefined;
  }

  // (whether the member has called more often than a form does: counted over `RATE_WINDOW_MS`, from their first call in it)
  private tooFast(member: Member): boolean {
    const most = this.options.maxCallsPerSecond * (RATE_WINDOW_MS / 1000);
    if (most <= 0) return false;
    const now = this.options.now();
    if (!member.calls || now - member.calls.since >= RATE_WINDOW_MS) member.calls = { since: now, count: 0 };
    member.calls.count += 1;
    return member.calls.count > most;
  }

  // (whether `draft` holds more that is not saved than a room keeps. One that is no bigger than the draft there is
  // is taken whatever its size: a draft is not held where it is by its own weight)
  private tooLarge(draft: FormData): boolean {
    const size = JSON.stringify(draft).length;
    return size > this.baseSize + this.options.maxUnsavedBytes && size > JSON.stringify(this.draft).length;
  }

  /** Whether a new member may come in: a room that has ended, or been given up, is made again */
  get open(): boolean {
    return !this.dropped && this.ended === undefined;
  }

  private get changed(): boolean {
    return !sameValue(comparableItem(this.definitions, this.draft), comparableItem(this.definitions, this.base));
  }

  private bump(): void {
    this.serial += 1;
    const waiting = [...this.waiting];
    this.waiting.clear();
    for (const wake of waiting) wake();
  }

  private member(token: string): Member {
    const member = this.members.get(token);
    if (!member) throw new RoomError("no_member");
    return member;
  }

  private unsaved(): string[] {
    // (not only when there is something to save: a part just added, with nothing in it yet, is no change to save)
    const saved = partIds(this.definitions, this.base);
    return [...partIds(this.definitions, this.draft)].filter((id) => !saved.has(id));
  }

  snapshot(): RoomSnapshot {
    return {
      room: this.made,
      serial: this.serial,
      draft: copy(this.draft),
      version: this.base.meta.version,
      changed: this.changed,
      editors: [...new Set([...this.members.values()].map((member) => member.user))],
      members: this.members.size,
      present: [...this.members.values()].map((member) => ({
        member: member.key,
        user: member.user,
        name: member.name,
        away: member.away,
        ...(member.claim && { claim: copy(member.claim) }),
      })),
      keepMs: this.options.keepMs,
      contributors: [...this.contributors],
      ...(this.saved && { saved: { ...this.saved } }),
      unsaved: this.unsaved(),
      conflicts: copy(this.conflicts),
      setAside: copy(this.setAside),
      ...(this.ended && { ended: this.ended }),
    };
  }

  /**
   * The room, now and after everything that changes it, until `signal` is aborted or the room is given up: what a
   * feed sends. (A reader that is slow gets the room as it is when it asks next, not every state between)
   */
  async *follow(signal?: AbortSignal): AsyncGenerator<RoomSnapshot> {
    let sent = -1;
    while (!signal?.aborted) {
      if (this.serial !== sent) {
        sent = this.serial;
        yield this.snapshot();
        continue;
      }
      if (this.dropped) return;
      await new Promise<void>((resolve) => {
        const wake = () => {
          signal?.removeEventListener("abort", wake);
          this.waiting.delete(wake);
          resolve();
        };
        this.waiting.add(wake);
        signal?.addEventListener("abort", wake, { once: true });
      });
    }
  }

  /**
   * Lets `user` in, who asks the API through `api`; gives the token their later calls carry. (That they may edit the
   * item is for whoever calls this to have asked the API: `Rooms.join`)
   */
  join(user: string, api: RoomApi, name: string | null = null): string {
    if (!this.open) throw new RoomError("ended");
    if (this.members.size >= this.options.maxMembers) throw new RoomsFull("members");
    const token = newKey();
    // (the first one into a room that was left with changes is told whose they were)
    const kept = this.members.size === 0 && this.changed ? this.left : undefined;
    this.left = undefined;
    this.members.set(token, { key: newKey(), user, name, api, away: false, connected: true, ...(kept && { kept }) });
    if (this.keeping !== undefined) clearTimeout(this.keeping);
    this.keeping = undefined;
    this.startPolling();
    this.bump();
    return token;
  }

  /** The draft the member found when they came in, if the room had been left with changes and no one in it */
  keptFor(token: string): KeptDraft | undefined {
    const kept = this.members.get(token)?.kept;
    return kept && { by: [...kept.by], since: kept.since };
  }

  /** What the others know the member by (`RoomPresence.member`): told to the member too, who is then told who they are */
  memberKey(token: string): string | undefined {
    return this.members.get(token)?.key;
  }

  /**
   * Says that the member's tab cannot be seen (`away`), or can again. Being away lets go of what they had claimed.
   * Nothing else changes: they are in the room as before, and their changes are taken
   */
  attend(token: string, away: boolean): void {
    const member = this.member(token);
    if (member.away === away) return;
    member.away = away;
    if (away) this.letGo(member);
    this.bump();
  }

  // (the claim is no longer the member's; whoever calls says so to the others, `bump`)
  private letGo(member: Member): void {
    if (member.idling !== undefined) clearTimeout(member.idling);
    delete member.idling;
    delete member.claim;
  }

  // (a claim lasts `claimIdleMs` from when it was made, and from each change its holder makes)
  private holding(member: Member): void {
    if (member.idling !== undefined) clearTimeout(member.idling);
    member.idling = setTimeout(() => {
      delete member.idling;
      if (!member.claim) return;
      delete member.claim;
      this.bump();
    }, this.options.claimIdleMs);
  }

  // (the other member whose place `address` is in, or, with `around`, is around)
  private holder(asking: Member, address: DraftAddress, around = false): Member | undefined {
    for (const each of this.members.values()) {
      if (each === asking || !each.claim) continue;
      if (addressInside(this.definitions, this.draft, each.claim, address)) return each;
      if (around && addressInside(this.definitions, this.draft, address, each.claim)) return each;
    }
    return undefined;
  }

  /**
   * Makes a place in the draft the member's for now (the field they write in: step 3.3), or, with none, lets go of
   * the one they have. While it is theirs the room makes no one else's change in it (`apply`), and the others are
   * told (`RoomPresence.claim`). Not given if it is in, or around, the place of another member: the answer says
   * whose. It is let go when they are away or leave, and when they have changed nothing for `claimIdleMs`
   */
  claim(token: string, address?: DraftAddress): RoomClaimed {
    const member = this.member(token);
    if (address === undefined) {
      if (!member.claim) return { claimed: true };
      this.letGo(member);
      this.bump();
      return { claimed: true };
    }
    if (!this.open) throw new RoomError("ended");
    if (this.tooFast(member)) return { claimed: false, refused: "too_fast" };
    const other = this.holder(member, address, true);
    if (other) return { claimed: false, by: other.user };
    const place: DraftAddress = { ...(address.node !== undefined && { node: address.node }), steps: copy(address.steps) };
    const same = member.claim && JSON.stringify(member.claim) === JSON.stringify(place);
    member.claim = place;
    this.holding(member);
    if (!same || member.away) {
      member.away = false;
      this.bump();
    }
    return { claimed: true };
  }

  /**
   * The member's feed was closed. One who had said they were away (a tab that cannot be seen closes its feed, so as
   * not to hold a connection) keeps their place for `awayMs`, to come back to (`resume`); anyone else has left
   */
  disconnect(token: string): void {
    const member = this.members.get(token);
    if (!member) return;
    if (!member.away || !this.open) return this.leave(token);
    member.connected = false;
    if (member.leaving !== undefined) clearTimeout(member.leaving);
    member.leaving = setTimeout(() => this.leave(token), this.options.awayMs);
  }

  /**
   * A member who was away, with their feed closed, is back with a new one: whether there was such a member, and of
   * that user. (Not while their feed is open: one member is one feed)
   */
  resume(token: string, user: string, api: RoomApi, name: string | null = null): boolean {
    const member = this.members.get(token);
    if (!this.open || !member || member.user !== user || member.connected) return false;
    if (member.leaving !== undefined) clearTimeout(member.leaving);
    delete member.leaving;
    Object.assign(member, { api, name, connected: true, away: false });
    this.bump();
    return true;
  }

  /** A member's way to the API as it is now (their cookies were renewed) */
  renew(token: string, api: RoomApi): void {
    this.member(token).api = api;
  }

  /**
   * Takes the member out. The last one out: a draft with nothing to save is given up at once, one with changes is
   * kept for `keepMs`, for whoever comes next. Leaving twice is nothing
   */
  leave(token: string): void {
    const member = this.members.get(token);
    if (!member) return;
    if (member.leaving !== undefined) clearTimeout(member.leaving);
    if (member.idling !== undefined) clearTimeout(member.idling);
    this.members.delete(token);
    if (this.members.size === 0) {
      this.polling?.abort();
      this.polling = undefined;
      if (!this.open || !this.changed) this.drop();
      else {
        this.left = { by: [...this.contributors], since: this.options.now() };
        this.keeping = setTimeout(() => this.drop(), this.options.keepMs);
      }
    }
    if (!this.dropped) this.bump();
  }

  /** Gives the room up: its readers end, and nothing more is taken */
  drop(): void {
    if (this.dropped) return;
    this.dropped = true;
    this.polling?.abort();
    if (this.keeping !== undefined) clearTimeout(this.keeping);
    for (const member of this.members.values()) {
      if (member.leaving !== undefined) clearTimeout(member.leaving);
      if (member.idling !== undefined) clearTimeout(member.idling);
    }
    this.members.clear();
    this.bump();
    this.onDrop(this);
  }

  /**
   * Makes the member's changes in the draft, in their order, all or none (`applyChanges`). While a save is under way
   * they wait for it, and are then made in what it left. None is made if one of them is in a place another member
   * has claimed (`claim`), or takes out or replaces something such a place is in
   */
  async apply(token: string, changes: readonly unknown[]): Promise<RoomApplied> {
    this.member(token);
    while (this.saving) await this.saving;
    const member = this.member(token);
    if (!this.open) throw new RoomError("ended");
    if (this.tooFast(member)) return { refused: "too_fast", at: 0 };
    // (a place that is someone else's for now takes no change of a person's: what a hook wrote after one, it does)
    for (const [at, change] of changes.entries()) {
      if (!isDraftChange(change) || change.derived) continue;
      // (and nothing that holds such a place is taken out or put in anew: a block removed, cut or given another type)
      const other = this.holder(member, change, change.op !== "add");
      if (other) return { refused: "claimed", at, by: other.user };
    }
    const result = applyChanges(this.definitions, this.draft, changes);
    if ("refused" in result) return result;
    if (this.tooLarge(result.draft)) return { refused: "too_large", at: changes.length - 1 };
    this.draft = result.draft;
    if (member.claim) this.holding(member);
    this.contributors.add(member.user);
    this.note(member);
    this.prune();
    this.bump();
    return { serial: this.serial };
  }

  /**
   * Takes back the draft of the room there was before this one (step 4.1): the server started again, or the room was
   * given up, while the member's form stayed open, and the form is the first one back. `changes` are what makes the
   * saved version into the draft the form had, and `version` the one it was a draft of. Made only if the item is
   * still at that version, and only once: whoever comes back after has the same draft, but for what they had not
   * sent, which they send as they would have. All or none, as `apply`; whoever gives it is the one who changed it
   */
  async restore(token: string, version: number, changes: readonly unknown[]): Promise<RoomRestored> {
    this.member(token);
    while (this.saving) await this.saving;
    const member = this.member(token);
    if (!this.open) throw new RoomError("ended");
    if (this.given || version !== this.base.meta.version) return { restored: false };
    const result = applyChanges(this.definitions, this.draft, changes);
    if ("refused" in result) return result;
    if (this.tooLarge(result.draft)) return { refused: "too_large", at: changes.length - 1 };
    this.given = true;
    this.draft = result.draft;
    this.contributors.add(member.user);
    this.note(member);
    this.bump();
    return { serial: this.serial };
  }

  // (asks the API, as the member, for their note, if there is none that will last: at their first change, so while
  // they are certainly here. Not waited for by the change; a save waits for it. One that is not given is asked for
  // again at their next change, and until then a save does not name them)
  private note(member: Member): void {
    const { user } = member;
    const has = this.notes.get(user);
    if (this.noting.has(user) || (has && has.expires - this.options.now() > NOTE_MARGIN_MS)) return;
    const asking = member.api
      .contribution()
      .then((given) => void this.notes.set(user, { note: given.note, expires: Date.parse(given.expires) }))
      .catch(() => undefined)
      .finally(() => {
        if (this.noting.get(user) === asking) this.noting.delete(user);
      });
    this.noting.set(user, asking);
  }

  // (the notes of those who changed the draft, other than `saver`, that have not run out: what a save sends)
  private async notesBeside(saver: string): Promise<string[]> {
    const others = [...this.contributors].filter((user) => user !== saver);
    await Promise.all(others.map((user) => this.noting.get(user)));
    const now = this.options.now();
    return others.flatMap((user) => {
      const has = this.notes.get(user);
      return has && has.expires > now ? [has.note] : [];
    });
  }

  /** Ends the conflict at `steps` with the draft's value kept ("Keep mine"; taking theirs is a change like any other) */
  settle(token: string, steps: AnchoredStep[]): void {
    this.member(token);
    const key = keyOf(steps);
    const left = this.conflicts.filter((conflict) => keyOf(conflict.steps) !== key);
    if (left.length === this.conflicts.length) return;
    this.conflicts = left;
    this.bump();
  }

  /**
   * Gives up what is not saved: the draft is the saved version again, for everyone. Not while another person is in
   * the room (their changes are in the draft too): it then answers who, and does nothing. While a save is under way
   * it waits for it
   */
  async discard(token: string): Promise<RoomDiscarded> {
    this.member(token);
    while (this.saving) await this.saving;
    const member = this.member(token);
    if (!this.open) throw new RoomError("ended");
    const others = [...new Set([...this.members.values()].map((each) => each.user))].filter((user) => user !== member.user);
    if (others.length > 0) return { discarded: false, others };
    if (!this.changed && this.conflicts.length === 0 && this.setAside.length === 0) return { discarded: true };
    this.draft = copy(this.base);
    this.contributors = new Set();
    this.conflicts = [];
    this.setAside = [];
    this.bump();
    return { discarded: true };
  }

  // (a conflict stands while its place is there and still holds what we had: changed, or its node taken out, it is
  // no longer one)
  private prune(): void {
    this.conflicts = this.conflicts.filter((conflict) => {
      const path = findAnchored(this.draft, conflict.steps);
      return path !== undefined && sameOrBothEmpty(getAt(this.draft, path), conflict.ours);
    });
  }

  /**
   * Saves the draft as the member (their way to the API), based on the base. While it is under way no change is
   * made. The saved version is read back and is the base, and the draft, from then on
   */
  async save(token: string, acknowledgeCitations?: "changes" | "removals"): Promise<RoomSaved> {
    this.member(token);
    // (someone else's save first: what is left to save after it, if anything)
    while (this.saving) await this.saving;
    const member = this.member(token);
    if (!this.open) throw new RoomError("ended");
    if (!this.changed) return { status: "unchanged" };
    let done!: () => void;
    this.saving = new Promise<void>((resolve) => (done = resolve));
    try {
      const body = cleanForSave(this.definitions, this.draft);
      const update = (notes: string[]) =>
        member.api.update(body, this.base.meta.version, acknowledgeCitations, notes.length > 0 ? notes : undefined);
      const notes = await this.notesBeside(member.user);
      let item: Summary;
      try {
        item = await update(notes);
      } catch (error) {
        // (refused as it was asked, and notes went with it: they may be what was wrong, signed with a key the API no
        // longer has. Those who are here are asked for new ones, and it is tried once more with what they give: a
        // save is not lost to the credit for it)
        if (!(error instanceof ApiError) || error.status !== 400 || notes.length === 0) throw error;
        this.notes.clear();
        for (const each of this.members.values()) if (this.contributors.has(each.user)) this.note(each);
        item = await update(await this.notesBeside(member.user));
      }
      const contributors = [...this.contributors];
      let view: HeadView;
      try {
        view = await member.api.editView();
      } catch {
        // (written, but not read back: the next look at the API takes it in as any saved version)
        return { status: "saved", item, contributors };
      }
      this.base = copy(view);
      this.baseSize = JSON.stringify(view).length;
      this.draft = copy(view);
      this.contributors = new Set();
      this.conflicts = [];
      this.setAside = [];
      this.saved = { serial: this.serial + 1, version: view.meta.version, by: view.meta.updatedBy ?? member.user, with: view.meta.updatedWith ?? [], outside: false };
      this.bump();
      return { status: "saved", item, contributors };
    } catch (error) {
      if (!(error instanceof ApiError) || error.status !== 412) throw error;
      // (a write got in between: taken in, and the saver looks before saving over it)
      await this.look(member.api);
      return { status: "stale" };
    } finally {
      this.saving = undefined;
      done();
    }
  }

  /**
   * Asks the API where the item stands, and takes in what was saved since the base: what the poll does, and what a
   * test calls. Nothing while a save of the room's own is under way (it reads the version it made itself). What goes
   * wrong with one member's way to the API (their cookie ran out) is tried with the next
   */
  async check(): Promise<void> {
    if (this.saving || !this.open) return;
    for (const member of [...this.members.values()].reverse()) {
      try {
        await this.look(member.api, true);
        return;
      } catch {
        continue;
      }
    }
  }

  // (`unlessSaving`: what was read while a save began is the save's to deal with)
  private async look(api: RoomApi, unlessSaving = false): Promise<void> {
    const state = await api.headState();
    const ending = headEnding(this.type, state);
    if (ending) {
      if (unlessSaving && this.saving) return;
      this.end(ending);
      return;
    }
    if (state.version === this.base.meta.version) return;
    const view = await api.editView();
    if (unlessSaving && this.saving) return;
    this.takeIn(view);
  }

  /** Takes a saved version in under the draft (a three-way merge from the base, `mergeVersions`), if it is not the base */
  takeIn(theirs: HeadView): void {
    if (!this.open || theirs.meta.version === this.base.meta.version) return;
    const by = theirs.meta.updatedBy ?? null;
    const result = mergeVersions(this.definitions, this.base, this.draft, theirs);
    const found: RoomConflict[] = result.conflicts.map((conflict) => ({
      steps: anchorPath(result.merged, conflict.path),
      ours: conflict.ours,
      theirs: conflict.theirs,
      by,
    }));
    // (what was in conflict before and is not said again: still one if they have not changed theirs since)
    const again = new Set(found.map((conflict) => keyOf(conflict.steps)));
    const kept = this.conflicts.filter((conflict) => {
      if (again.has(keyOf(conflict.steps))) return false;
      const place = findAnchored(theirs, conflict.steps);
      return place !== undefined && sameOrBothEmpty(getAt(theirs, place), conflict.theirs);
    });
    this.base = copy(theirs);
    this.baseSize = JSON.stringify(theirs).length;
    this.draft = result.merged;
    this.conflicts = [...kept, ...found];
    this.prune();
    const serial = this.serial + 1;
    this.setAside = [...this.setAside, ...result.setAside.map((part) => ({ ...part, serial }))];
    if (!this.changed) this.contributors = new Set();
    this.saved = { serial, version: theirs.meta.version, by, with: theirs.meta.updatedWith ?? [], outside: true };
    this.bump();
  }

  private end(ending: HeadEnding): void {
    this.ended = ending;
    this.polling?.abort();
    this.polling = undefined;
    this.bump();
  }

  private startPolling(): void {
    if (this.polling || this.options.pollMs <= 0) return;
    const polling = (this.polling = new AbortController());
    void (async () => {
      while (!polling.signal.aborted) {
        await pause(this.options.pollMs, polling.signal);
        if (polling.signal.aborted) return;
        await this.check();
      }
    })();
  }
}

/** The rooms of a server, by the id of the head each is for */
export class Rooms {
  private readonly rooms = new Map<string, Room>();

  constructor(
    private readonly definitions: ModelDefinitions,
    private readonly options: RoomsOptions = {},
  ) {}

  // (makes room for one more room, if there are as many as may be: gives up the one that was left longest ago)
  private makeRoom(): void {
    const most = typeof this.options.maxRooms === "number" && this.options.maxRooms > 0 ? this.options.maxRooms : 500;
    if (this.rooms.size < most) return;
    let oldest: Room | undefined;
    for (const room of this.rooms.values()) {
      const since = room.leftSince;
      if (since !== undefined && (oldest === undefined || since < oldest.leftSince!)) oldest = room;
    }
    if (!oldest) throw new RoomsFull("rooms");
    oldest.drop();
    this.rooms.delete(oldest.id);
  }

  /**
   * Lets `user` into the room of the item, made if there is none (or the one there has ended). The edit view is read
   * through `api`, the joiner's own, every time: the API decides who may edit, and what goes wrong there is thrown.
   * If it is a newer version than the room's base, the room takes it in
   */
  async join(
    id: string,
    user: string,
    api: RoomApi,
    /** `name`: their full name. `token`: the one they had, if they were away and are back (`Room.resume`) */
    as: { name?: string | null; token?: string } = {},
  ): Promise<{ room: Room; token: string }> {
    const view = await api.editView();
    const name = as.name ?? null;
    let room = this.rooms.get(id);
    if (room?.open && as.token !== undefined) {
      if (view.meta.version > room.snapshot().version) room.takeIn(view);
      if (room.resume(as.token, user, api, name)) return { room, token: as.token };
    }
    if (!room?.open) {
      if (room) this.rooms.delete(id);
      this.makeRoom();
      room = new Room(this.definitions, view, this.options, (dropped) => {
        if (this.rooms.get(id) === dropped) this.rooms.delete(id);
      });
      this.rooms.set(id, room);
    } else if (view.meta.version > room.snapshot().version) room.takeIn(view);
    return { room, token: room.join(user, api, name) };
  }

  /** The room of the item, if there is one that is open */
  find(id: string): Room | undefined {
    const room = this.rooms.get(id);
    return room?.open ? room : undefined;
  }

  /** The room of the item as it is held, ended or not: what a call from one of its members is answered by */
  held(id: string): Room | undefined {
    return this.rooms.get(id);
  }

  /** How many rooms there are */
  get size(): number {
    return this.rooms.size;
  }
}

/**
 * The rooms of this process, made by `make` the first time: kept on `globalThis`, so that a hot reload of the
 * development server (which makes this module again) does not empty them
 */
export function sharedRooms(make: () => Rooms): Rooms {
  const holder = globalThis as { __panglossRooms?: Rooms };
  return (holder.__panglossRooms ??= make());
}
