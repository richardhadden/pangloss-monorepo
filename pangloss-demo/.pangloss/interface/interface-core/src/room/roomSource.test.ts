// @vitest-environment happy-dom
import { afterEach, expect, test } from "vitest";
import { roomSource } from "./member";
import type { RoomFeedAnswer } from "./member";

let hidden = false;
Object.defineProperty(document, "hidden", { configurable: true, get: () => hidden });

function setHidden(value: boolean) {
  hidden = value;
  document.dispatchEvent(new Event("visibilitychange"));
}

const tick = () => new Promise((resolve) => setTimeout(resolve, 10));

afterEach(() => {
  hidden = false;
});

/** Feeds that each say one answer, with a token of their own unless they were given one, and wait to be aborted */
function feeds() {
  const opened: { signal: AbortSignal; token: string | undefined }[] = [];
  const open = (signal: AbortSignal, token: string | undefined): AsyncIterable<RoomFeedAnswer> => {
    opened.push({ signal, token });
    const mine = token ?? `t${opened.length}`;
    return {
      async *[Symbol.asyncIterator]() {
        yield { token: mine } as RoomFeedAnswer;
        await new Promise<void>((_, reject) => signal.addEventListener("abort", () => reject(new Error("aborted"))));
      },
    };
  };
  return { open, opened };
}

function read(source: AsyncIterable<RoomFeedAnswer>) {
  const seen: string[] = [];
  const finished = (async () => {
    for await (const answer of source) seen.push(answer.token);
  })();
  return { seen, finished };
}

test("a hidden tab says it is away before it closes its feed, and opens the next with the token it had", async () => {
  const { open, opened } = feeds();
  const told: [string, boolean][] = [];
  const abort = new AbortController();
  let answer!: () => void;
  const attend = (token: string, away: boolean) => {
    told.push([token, away]);
    return new Promise<void>((resolve) => (answer = resolve));
  };
  const { seen, finished } = read(roomSource(open, attend, abort.signal, 0));
  await tick();
  expect(opened).toEqual([expect.objectContaining({ token: undefined })]);
  expect(seen).toEqual(["t1"]);

  setHidden(true);
  await tick();
  // (told, and the feed open until the room has heard)
  expect(told).toEqual([["t1", true]]);
  expect(opened[0]!.signal.aborted).toBe(false);
  answer();
  await tick();
  expect(opened[0]!.signal.aborted).toBe(true);

  setHidden(false);
  await tick();
  expect(opened[1]).toMatchObject({ token: "t1" });
  expect(seen).toEqual(["t1", "t1"]);
  abort.abort();
  await finished;
});

test("a tab seen again before the room has heard keeps its feed, and says it is here", async () => {
  const { open, opened } = feeds();
  const told: [string, boolean][] = [];
  const abort = new AbortController();
  let answer!: () => void;
  const attend = (token: string, away: boolean) => {
    told.push([token, away]);
    return away ? new Promise<void>((resolve) => (answer = resolve)) : Promise.resolve();
  };
  const { finished } = read(roomSource(open, attend, abort.signal, 0));
  await tick();
  setHidden(true);
  await tick();
  setHidden(false);
  answer();
  await tick();
  expect(opened).toHaveLength(1);
  expect(opened[0]!.signal.aborted).toBe(false);
  expect(told).toEqual([
    ["t1", true],
    ["t1", false],
  ]);
  abort.abort();
  await finished;
});

test("a room that cannot be told still has its feed closed", async () => {
  const { open, opened } = feeds();
  const abort = new AbortController();
  const { finished } = read(roomSource(open, () => Promise.reject(new Error("unreachable")), abort.signal, 0));
  await tick();
  setHidden(true);
  await tick();
  expect(opened[0]!.signal.aborted).toBe(true);
  abort.abort();
  await finished;
});

test("a tab hidden for a moment only (as one that is closed is) says nothing", async () => {
  const { open, opened } = feeds();
  const told: [string, boolean][] = [];
  const abort = new AbortController();
  const { finished } = read(roomSource(open, (token, away) => void told.push([token, away]), abort.signal, 50));
  await tick();
  setHidden(true);
  await tick();
  // (the page is gone before the time is up)
  abort.abort();
  await finished;
  await new Promise((resolve) => setTimeout(resolve, 80));
  expect(told).toEqual([]);
  expect(opened).toHaveLength(1);
});
