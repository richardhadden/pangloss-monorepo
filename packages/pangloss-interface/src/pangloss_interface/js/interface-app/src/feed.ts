import { createRequestApiClient, getHeadState, pollChanges } from "@pangloss/interface-core";
import { getRequestEvent, respond } from "@solidjs/web";
import { live } from "@solidjs/web/server-functions";

const given = (value: unknown) => typeof value === "string" && value !== "" && value.length <= 2000;

/**
 * Where an item stands (its version, who updated it last, whether it is deleted or merged), as it changes, while a
 * form that edits it is open: the form then takes in what was saved underneath it
 * (implementation_docs/live-editing-plan.md, stage 1). The generator runs on the interface's server and asks the API
 * with the cookies of the request that opened the stream, every `PANGLOSS_EDIT_POLL_MS` (2000) ms: one read of the
 * head node alone.
 */
export const headStateFeed = live(async function* (type: string, id: string) {
  "use server";
  if (!given(type) || !given(id)) throw respond({ detail: "a type and an id are needed" }, { status: 400 });
  const event = getRequestEvent();
  const client = createRequestApiClient(event?.request);
  yield* pollChanges({
    read: () => getHeadState(client, type, id),
    every: Number(process.env.PANGLOSS_EDIT_POLL_MS) || 2000,
    signal: event?.request.signal,
  });
});
