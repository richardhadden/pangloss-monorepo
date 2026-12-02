// SPIKE (implementation_docs/live-editing-plan.md, step 0.1): a shared draft of an item, in the memory of the
// interface's server, followed by a `live()` feed and changed through a server function. Not for keeping.
import { createRequestApiClient, getEditView, removeAt, setAt } from "@pangloss/interface-core";
import type { DraftChange, FormData } from "@pangloss/interface-core";
import { getRequestEvent } from "@solidjs/web";
import { live } from "@solidjs/web/server-functions";

interface Room {
  draft: FormData;
  serial: number;
  waiting: Set<() => void>;
}

const rooms: Map<string, Room> = ((globalThis as { __panglossSpikeRooms?: Map<string, Room> }).__panglossSpikeRooms ??=
  new Map());

/** The draft of the item, at first and after every change */
export const roomFeed = live(async function* (type: string, id: string) {
  "use server";
  const event = getRequestEvent();
  const signal = event?.request.signal;
  let room = rooms.get(id);
  if (!room) {
    const view = await getEditView(createRequestApiClient(event?.request), type, id);
    room = rooms.get(id) ?? { draft: view as unknown as FormData, serial: 0, waiting: new Set() };
    rooms.set(id, room);
  }
  let sent = -1;
  while (!signal?.aborted) {
    if (room.serial !== sent) {
      sent = room.serial;
      yield { serial: sent, draft: structuredClone(room.draft) };
      continue;
    }
    const here = room;
    await new Promise<void>((resolve) => {
      here.waiting.add(resolve);
      signal?.addEventListener("abort", () => resolve(), { once: true });
    });
  }
});

/** Applies the changes to the draft; gives the serial of the draft that has them */
export async function roomApply(id: string, changes: DraftChange[], delay = 0): Promise<number> {
  "use server";
  const room = rooms.get(id);
  if (!room) throw new Error("no room");
  if (delay > 0) await new Promise((resolve) => setTimeout(resolve, delay));
  if (changes.some((change) => change.op === "set" && typeof change.value === "string" && change.value.includes("REFUSE"))) {
    throw new Error("refused");
  }
  for (const change of changes) {
    if (change.op === "set") setAt(room.draft, change.path, change.value);
    else removeAt(room.draft, change.path);
  }
  room.serial += 1;
  const waiting = [...room.waiting];
  room.waiting.clear();
  for (const wake of waiting) wake();
  return room.serial;
}
