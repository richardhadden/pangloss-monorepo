// The room of an item being edited, as a browser reaches it (implementation_docs/live-editing-plan.md, step 2.3):
// a `live()` feed that lets the person in and sends them the room, and the server functions their changes and
// their save go up by. The rooms are in the memory of this server (one process: two would be two rooms for one
// item). Solid refuses a call that is not from this origin (its `csrf`, on by default; tried: 403 for another origin
// and for none), and a call carries the token that only the feed's reader was given. A feed is a GET, which Solid
// does not check so: this one, which joins, refuses a request the browser says is from another site.
import {
  createRequestApiClient,
  followAsMember,
  inRoom,
  roomApiOf,
  Rooms,
  sharedRooms,
} from "@pangloss/interface-core";
import type { RoomApplied, RoomDiscarded, RoomGone, RoomSaved, User } from "@pangloss/interface-core";
import { definitions } from "@generated/models";
import { getRequestEvent, respond } from "@solidjs/web";
import { live } from "@solidjs/web/server-functions";

const given = (value: unknown): value is string => typeof value === "string" && value !== "" && value.length <= 2000;

// (the API is asked where an item stands every `PANGLOSS_EDIT_POLL_MS` (2000) ms, once for a room)
const rooms = () =>
  sharedRooms(() => new Rooms(definitions, { pollMs: Number(process.env.PANGLOSS_EDIT_POLL_MS) || 2000 }));

const refuse = (detail: string) => respond({ detail }, { status: 400 });

/**
 * The room of the item, to someone who edits it: joined when the feed is opened, with the cookies of the request
 * (the API says who they are and whether they may edit: what it refuses ends the feed with its error), left when it
 * is closed. Each answer is the whole room (`RoomSnapshot`) and `token`, which the calls below carry. A cookie that
 * ran out ends the feed with the API's 401, and the browser opens it again with a new one (`createFeedReader`): a
 * new joining, and a new token.
 */
export const roomFeed = live(async function* (type: string, id: string) {
  "use server";
  if (!given(type) || !given(id)) throw refuse("a type and an id are needed");
  const event = getRequestEvent();
  // (a page elsewhere could not read the answer, but would have put its visitor in the room)
  if (event?.request.headers.get("sec-fetch-site") === "cross-site") {
    throw respond({ detail: "not from another site" }, { status: 403 });
  }
  const client = createRequestApiClient(event?.request);
  yield* followAsMember({
    rooms: rooms(),
    id,
    who: async () => (await client.get<User>("/users/me")).username,
    api: roomApiOf(client, type, id),
    signal: event?.request.signal,
  });
});

/**
 * Makes changes in the draft (`DraftChange`s, all or none): answers the serial of the room that has them, which
 * change was refused and why, or that the room does not take the call (`RoomGone`)
 */
export async function changeRoom(id: string, token: string, changes: unknown[]): Promise<RoomApplied | RoomGone> {
  "use server";
  if (!given(id) || !given(token) || !Array.isArray(changes)) throw refuse("an id, a token and changes are needed");
  return inRoom(rooms(), id, (room) => room.apply(token, changes));
}

/** Ends a conflict with the draft's value kept ("Keep mine"); `steps` as the room sent them */
export async function settleRoom(id: string, token: string, steps: unknown[]): Promise<{ settled: true } | RoomGone> {
  "use server";
  if (!given(id) || !given(token) || !Array.isArray(steps)) throw refuse("an id, a token and steps are needed");
  return inRoom(rooms(), id, (room) => {
    room.settle(token, steps as never);
    return { settled: true as const };
  });
}

/**
 * Saves the draft as whoever calls (the cookies of this request, which may be newer than those the feed was opened
 * with). What the API refuses is thrown as its `ApiError`, to the caller alone; a 401 is for `callRenewed`
 */
export async function saveRoom(
  type: string,
  id: string,
  token: string,
  acknowledgeCitations?: "changes" | "removals",
): Promise<RoomSaved | RoomGone> {
  "use server";
  if (!given(type) || !given(id) || !given(token)) throw refuse("a type, an id and a token are needed");
  if (acknowledgeCitations !== undefined && acknowledgeCitations !== "changes" && acknowledgeCitations !== "removals") {
    throw refuse("acknowledgeCitations is 'changes' or 'removals'");
  }
  const client = createRequestApiClient(getRequestEvent()?.request);
  return inRoom(rooms(), id, (room) => {
    room.renew(token, roomApiOf(client, type, id));
    return room.save(token, acknowledgeCitations);
  });
}

/**
 * Gives up what is not saved in the room's draft, for everyone in it: the draft is the saved version again. Nothing
 * is done while another person is in the room; the answer then says who
 */
export async function discardRoom(id: string, token: string): Promise<RoomDiscarded | RoomGone> {
  "use server";
  if (!given(id) || !given(token)) throw refuse("an id and a token are needed");
  return inRoom(rooms(), id, (room) => room.discard(token));
}
