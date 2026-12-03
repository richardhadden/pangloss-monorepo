// A room as one person's browser reaches it (implementation_docs/live-editing-plan.md, step 2.3): the body of the
// feed that lets them in and sends them the room, how a call of theirs is answered when the room will not take it,
// and the browser's side of a call the API refused for a cookie that ran out. The `live()` feed and the server
// functions themselves are the application's (`interface-app/src/room.ts`): what is here knows of no request.
import { ApiError, apiStatusOf } from "../api/client";
import { pause } from "../api/poll";
import { whileVisible } from "../api/whileVisible";
import type { LiveSource } from "../api/whileVisible";
import { RoomError } from "./room";
import type { KeptDraft, Room, RoomApi, RoomSnapshot, Rooms } from "./room";

/** What the feed sends: the room, and the token that this connection's calls carry (a new one for each connection) */
export interface RoomFeedAnswer extends RoomSnapshot {
  token: string;
  /** Which of `present` this connection is */
  member: string;
  /**
   * The room had been left with changes not saved and no one in it, and this connection is the first into it since:
   * whose they were and since when. (A feed that comes back after its connection dropped finds the draft so too: the
   * page tells of it only from the first answer it ever had)
   */
  kept?: KeptDraft;
}

export interface RoomWho {
  user: string;
  name: string | null;
}

export interface FollowAsMember {
  rooms: Rooms;
  /** The id of the head */
  id: string;
  /**
   * Who is asking, by the API (`/users/me` with their cookies): the name of the user, and their full name if they
   * have one; refused if no one is logged in
   */
  who: () => Promise<RoomWho>;
  /**
   * The token this browser's last connection had, if it closed it because its tab could not be seen: the person
   * comes back to their place, if it is still kept (`Room.resume`), and is otherwise let in anew
   */
  token?: string;
  /** The API for the item, asked as that person */
  api: RoomApi;
  /** Aborted when the connection is closed: the person then leaves the room */
  signal?: AbortSignal;
  /** How often the API is asked whether they are still who they were (60,000) */
  checkMs?: number;
  /** (for a test, which has no time to lose) */
  wait?: (ms: number, signal?: AbortSignal) => Promise<void>;
}

// (what the API says of someone it no longer takes: not logged in, or not let in)
const putOut = (error: unknown) => {
  const status = apiStatusOf(error);
  return status === 401 || status === 403;
};

/**
 * Lets the person into the room of the item and yields it to them, now and after each thing that changes it, until
 * `signal` is aborted: they are a member for as long as this runs, and leave when it ends, however it ends (but for
 * one who said they were away first, `Room.attend`: their place is kept a while, and a later call with `token` is
 * them again).
 *
 * The API decides who they are and whether they may edit (`who`, and the edit view that `Rooms.join` reads): what it
 * refuses is thrown, and nothing is joined. It is asked who they are again every `checkMs`; when it no longer knows
 * them (the access cookie ran out; the user was disabled) they are put out and its refusal is thrown, so that the
 * browser gets a new cookie and opens the feed again (`createFeedReader`), which joins again with it, or is refused
 * for good. An API that cannot be reached puts no one out.
 */
export async function* followAsMember(options: FollowAsMember): AsyncGenerator<RoomFeedAnswer> {
  const wait = options.wait ?? pause;
  const { user, name } = await options.who();
  const { room, token } = await options.rooms.join(options.id, user, options.api, { name, token: options.token });
  const stop = new AbortController();
  const closed = () => stop.abort();
  options.signal?.addEventListener("abort", closed, { once: true });
  if (options.signal?.aborted) stop.abort();
  let refusal: unknown;
  void (async () => {
    while (!stop.signal.aborted) {
      await wait(options.checkMs ?? 60_000, stop.signal);
      if (stop.signal.aborted) return;
      try {
        if ((await options.who()).user === user) continue;
        refusal = new ApiError(401, "Not the user who joined");
      } catch (error) {
        if (!putOut(error)) continue;
        refusal = error;
      }
      stop.abort();
    }
  })();
  try {
    const kept = room.keptFor(token);
    const member = room.memberKey(token) ?? "";
    for await (const snapshot of room.follow(stop.signal)) yield { token, member, ...snapshot, ...(kept && { kept }) };
  } finally {
    stop.abort();
    options.signal?.removeEventListener("abort", closed);
    // (put out: gone. A connection that closed: gone too, unless they had said they were away)
    if (refusal !== undefined) room.leave(token);
    else room.disconnect(token);
  }
  if (refusal !== undefined) throw refusal;
}

/**
 * In the browser: the feed of a room, connected only while the tab can be seen (`whileVisible`: a feed holds one of
 * the browser's few connections to the host). A tab that stays hidden first says that its reader is away (`attend`), so
 * that closing the feed is not leaving the room, and the feed it opens when it is seen again carries the token of the
 * one before, which is the same member if their place was kept. `open` is given that token, or none the first time
 */
export function roomSource(
  open: (signal: AbortSignal, token: string | undefined) => AsyncIterable<RoomFeedAnswer> | PromiseLike<AsyncIterable<RoomFeedAnswer>>,
  attend: (token: string, away: boolean) => unknown,
  signal: AbortSignal,
  /**
   * How long the tab is hidden before it says so (2000). A tab that is closed, or goes to another page, is hidden
   * for a moment first: it never gets this far, its feed closes with nothing said, and its person has left
   */
  hiddenMs = 2000,
): LiveSource<RoomFeedAnswer> {
  let token: string | undefined;
  const visible = whileVisible((connection) => open(connection, token), signal, {
    hiding: async () => {
      await pause(hiddenMs, signal);
      if (document.hidden && !signal.aborted && token !== undefined) await attend(token, true);
    },
    stayed: () => token !== undefined && void Promise.resolve(attend(token, false)).catch(() => undefined),
  });
  const source: LiveSource<RoomFeedAnswer> = {
    async *[Symbol.asyncIterator]() {
      for await (const answer of visible) {
        token = answer.token;
        yield answer;
      }
    },
  };
  visible.onstatus = (state, error) => source.onstatus?.(state, error);
  return source;
}

/**
 * What a call answers when the room does not take it. `no_member`: the token is of no one in the room (the feed it
 * came with was closed, or there is no such room: the server started again), so the browser is to call again with
 * the token of the feed it has now. `ended`: the item is no longer what the room was made for
 */
export interface RoomGone {
  gone: RoomError["code"];
}

export const isRoomGone = (answer: unknown): answer is RoomGone =>
  typeof answer === "object" && answer !== null && typeof (answer as RoomGone).gone === "string";

/** Does `run` in the room of the item, for a call from a browser: what the room refuses is an answer, not an error */
export async function inRoom<T>(rooms: Rooms, id: string, run: (room: Room) => T | Promise<T>): Promise<T | RoomGone> {
  const room = rooms.held(id);
  if (!room) return { gone: "no_member" };
  try {
    return await run(room);
  } catch (error) {
    if (error instanceof RoomError) return { gone: error.code };
    throw error;
  }
}

/**
 * In the browser: a call to the room that the API may refuse because the access cookie ran out (a save, which is
 * written as the saver). The 401 comes back as it is; a new cookie is asked for (`renew`, which says nothing if none
 * could be had) and the call is made once more, with it
 */
export async function callRenewed<T>(call: () => Promise<T>, renew: () => Promise<unknown>): Promise<T> {
  try {
    return await call();
  } catch (error) {
    if (apiStatusOf(error) !== 401) throw error;
    if ((await renew()) === undefined) throw error;
    return call();
  }
}
