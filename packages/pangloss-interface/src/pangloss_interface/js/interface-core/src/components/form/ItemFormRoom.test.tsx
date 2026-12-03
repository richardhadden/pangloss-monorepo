// @vitest-environment happy-dom
// The edit form over its item's room, where it differs from a form on its own: what someone else in the form does,
// a save that is the room's, leaving, and a draft that was left (implementation_docs/live-editing-plan.md, stage 2).
// What is the same either way is in the form's other tests, each run both ways (`both`, `roomOfOne.testing.tsx`)
import { render } from "@solidjs/web";
import { afterEach, expect, test } from "vitest";
import type { ApiClient } from "../../api";
import {
  ApiProvider,
  ClipboardProvider,
  ComponentsProvider,
  ConsoleMountProvider,
  ModelsProvider,
  NavExpandedProvider,
  SessionProvider,
  ToastsProvider,
} from "../../context";
import type { RoomFormState } from "../../context";
import { Modal } from "../../primitives";
import type { ComponentMap, FieldDefinition, ModelDefinition, ModelDefinitions } from "../../types";
import { Console } from "../Console";
import { ConsoleBar } from "../ConsoleBar";
import { ReferenceChip } from "../ReferenceChip";
import { Toasts } from "../Toasts";
import { ItemForm } from "./ItemForm";
import { InRoomOfOne, roomOfOne } from "./roomOfOne.testing";
import type { RoomOfOne } from "./roomOfOne.testing";

const literal = (name: string) =>
  ({ description: null, dbField: false, readOnly: false, required: false, nullable: false, name, key: name, kind: "literal", type: { type: "str" }, validators: [] }) as unknown as FieldDefinition;
const definitions = {
  models: {
    Note: {
      name: "Note",
      kind: "Document",
      parent: null,
      abstract: false,
      concreteTypes: ["Note"],
      description: null,
      typeParameters: [],
      createWithId: false,
      createDirectly: true,
      globalSearch: true,
      acceptUrlAsId: false,
      requireLabel: true,
      useInSemanticSpaceLabel: true,
      interfaceMeta: null,
      fields: [literal("text"), literal("remark")],
      incoming: [],
    } as unknown as ModelDefinition,
  },
  enums: {},
} as unknown as ModelDefinitions;

const note = { id: "n1", type: "Note", label: "A note", text: "one", remark: "", meta: { version: 2 } };
const set = (key: string, value: unknown) => ({ op: "set", steps: [key], value });

type Sent = { path: string; body: Record<string, unknown>; headers?: Record<string, string> };
const settle = (ms = 40) => new Promise((resolve) => setTimeout(resolve, ms));
let dispose: (() => void) | undefined;
let of: RoomOfOne | undefined;
afterEach(() => {
  of?.close();
  of = undefined;
  dispose?.();
  document.body.innerHTML = "";
  localStorage.clear();
});

function show(left?: { by: string; changes: unknown[] }) {
  const sent: Sent[] = [];
  const client = {
    baseUrl: "/api",
    get: async () => ({ results: [], count: 0 }),
    put: async (path: string, body: unknown, options?: { headers?: Record<string, string> }) => {
      sent.push({ path, body: body as Record<string, unknown>, headers: options?.headers });
      return { id: "n1", type: "Note", label: (body as { label: string }).label };
    },
    post: async () => undefined,
    patch: async () => undefined,
    delete: async () => undefined,
    postForm: async () => undefined,
  } as unknown as ApiClient;
  const room = (of = roomOfOne(definitions, client, note, 2, "me", left));
  const shown: { sent: Sent[]; saved: unknown[]; guard?: (leave: () => void) => boolean; state?: RoomFormState; room: RoomOfOne } = {
    sent,
    saved: [],
    room,
  };
  const container = document.createElement("div");
  document.body.append(container);
  dispose = render(
    () => (
      <ComponentsProvider components={{ Console, ReferenceChip, Modal } as unknown as ComponentMap}>
        <SessionProvider user={() => undefined}>
          <ModelsProvider definitions={definitions}>
            <ApiProvider client={client}>
              <NavExpandedProvider>
                <ConsoleMountProvider>
                  <ClipboardProvider>
                    <ToastsProvider>
                      <ConsoleBar />
                      <InRoomOfOne of={room} ready={(state) => (shown.state = state)}>
                        <ItemForm
                          type="Note"
                          initial={room.link.first.draft}
                          version={room.link.first.version}
                          onSaved={(summary) => shown.saved.push(summary)}
                          onCancel={() => {}}
                          guardLeaving={(given) => {
                            shown.guard = given;
                            return () => (shown.guard = undefined);
                          }}
                        />
                      </InRoomOfOne>
                      <Toasts />
                    </ToastsProvider>
                  </ClipboardProvider>
                </ConsoleMountProvider>
              </NavExpandedProvider>
            </ApiProvider>
          </ModelsProvider>
        </SessionProvider>
      </ComponentsProvider>
    ),
    container,
  );
  return shown;
}

const box = (label: string) => document.body.querySelector<HTMLInputElement>(`[aria-label="${label}"]`)!;
const type = (label: string, text: string) => {
  const input = box(label);
  input.value = text;
  input.dispatchEvent(new InputEvent("input", { bubbles: true }));
};
const button = (name: string) =>
  [...document.body.querySelectorAll<HTMLButtonElement>("button")].find(
    (b) => b.textContent?.trim() === name || b.getAttribute("aria-label") === name,
  );
const click = (element: Element | null | undefined) =>
  (element as HTMLElement).dispatchEvent(new MouseEvent("click", { bubbles: true }));
const toasts = () => [...document.body.querySelectorAll('[role="status"]')].map((toast) => toast.textContent ?? "");
const dialog = () => document.body.querySelector('[role="dialog"]');
const notice = (id: string) => document.body.querySelector(`[data-testid="${id}"]`);
// (asks the form whether the page may be left: what it answered at once, and whether it let the page go)
const leave = (shown: ReturnType<typeof show>) => {
  const result = { went: false, atOnce: false };
  result.atOnce = shown.guard!(() => (result.went = true));
  if (result.atOnce) result.went = true;
  return result;
};

test("what someone else in the form changes is in the form, with the box being typed in left alone; Save is on for both", async () => {
  const shown = show();
  await settle();
  expect(box("text").value).toBe("one");
  expect(button("Save")!.disabled).toBe(true);
  const bob = shown.room.join("bob");
  box("text").focus();
  type("text", "one, typed here");
  await shown.room.room.apply(bob, [set("remark", "bob's")]);
  await settle();
  expect(box("remark").value).toBe("bob's");
  expect(box("text").value).toBe("one, typed here");
  expect(document.activeElement).toBe(box("text"));
  expect(button("Save")!.disabled).toBe(false);
  expect(shown.room.room.snapshot()).toMatchObject({ draft: { text: "one, typed here", remark: "bob's" }, contributors: ["bob", "me"] });
});

test("a save here writes the room's draft, with what the other changed, and is told here as saved, not as saved by", async () => {
  const shown = show();
  await settle();
  const bob = shown.room.join("bob");
  await shown.room.room.apply(bob, [set("remark", "bob's")]);
  type("text", "mine");
  // (the button is on a moment after the key, and before what was typed has been sent)
  await settle(0);
  click(button("Save"));
  await settle();
  expect(shown.sent).toHaveLength(1);
  expect(shown.sent[0]).toMatchObject({ path: "/Note/n1", headers: { "If-Match": '"2"' }, body: { text: "mine", remark: "bob's" } });
  // (the other's note that they changed the draft goes with it: the version names them. Here a note is the name)
  expect(shown.sent[0]!.headers).toMatchObject({ "Pangloss-Contributors": "bob" });
  expect(shown.saved).toEqual([{ id: "n1", type: "Note", label: "A note" }]);
  expect(toasts().join("|")).toContain("saved");
  expect(toasts().join("|")).not.toContain("saved by");
  expect(shown.room.room.snapshot()).toMatchObject({ version: 3, changed: false });
});

test("a save by someone else in the form is told here, and leaves nothing to save", async () => {
  const shown = show();
  await settle();
  const bob = shown.room.join("bob");
  type("text", "mine");
  await settle();
  expect(button("Save")!.disabled).toBe(false);
  await shown.room.room.save(bob);
  await settle();
  expect(shown.sent[0]!.body.text).toBe("mine");
  // (and whose changes it wrote beside the saver's: this person's)
  expect(toasts().join("|")).toContain("“A note” saved by bob, with me");
  expect(button("Save")!.disabled).toBe(true);
  expect(box("text").value).toBe("mine");
  // (it was not this form's save: the page stays)
  expect(shown.saved).toEqual([]);
});

test("a save just after a version was saved underneath is not made: a notice says so, what was saved is in the form, and the next save is made", async () => {
  const shown = show();
  await settle();
  type("text", "mine");
  await settle();
  // (saved from outside, and the room has not looked yet)
  shown.room.outside("worker", { remark: "theirs" });
  click(button("Save"));
  await settle();
  // (refused by the API as stale: nothing was written)
  expect(shown.sent).toEqual([]);
  expect(shown.saved).toEqual([]);
  expect(notice("stale-taken-in")?.textContent).toContain("Nothing was overwritten");
  expect(box("remark").value).toBe("theirs");
  expect(box("text").value).toBe("mine");
  expect(toasts().join("|")).toContain("saved by worker");
  click(button("Save"));
  await settle();
  expect(notice("stale-taken-in")).toBeNull();
  expect(shown.sent[0]).toMatchObject({ headers: { "If-Match": '"3"' }, body: { text: "mine", remark: "theirs" } });
  expect(shown.saved).toHaveLength(1);
});

test("a field changed here and in a version saved underneath is marked, ours kept, and theirs can be taken", async () => {
  const shown = show();
  await settle();
  type("text", "mine");
  await settle();
  shown.room.outside("ada", { text: "theirs" });
  await shown.room.room.check();
  await settle();
  expect(box("text").value).toBe("mine");
  const mark = document.body.querySelector("[data-conflict]")!;
  expect(mark.textContent).toContain("theirs");
  expect(toasts().join("|")).toContain("saved by ada");
  click(button("Take theirs"));
  await settle();
  expect(box("text").value).toBe("theirs");
  expect(document.body.querySelector("[data-conflict]")).toBeNull();
  expect(button("Save")!.disabled).toBe(true);
});

test("a form with nothing to save is left at once; with changes and no one else in it, leaving asks, and Stay keeps it", async () => {
  const shown = show();
  await settle();
  expect(leave(shown)).toEqual({ went: true, atOnce: true });
  type("text", "mine");
  const asked = leave(shown);
  expect(asked.atOnce).toBe(false);
  await settle();
  expect(asked.went).toBe(false);
  expect(dialog()?.textContent).toContain("they are kept for 30 minutes");
  // (what was typed went to the room before it was asked)
  expect(shown.room.room.snapshot().draft.text).toBe("mine");
  click(button("Stay"));
  await settle();
  expect(dialog()).toBeNull();
  expect(asked.went).toBe(false);
  expect(box("text").value).toBe("mine");
});

test("leaving the changes in the form lets the page go with the draft kept; discarding them makes it the saved item first", async () => {
  const shown = show();
  await settle();
  type("text", "mine");
  const keeping = leave(shown);
  await settle();
  click(button("Leave them here"));
  await settle();
  expect(keeping.went).toBe(true);
  expect(shown.room.room.snapshot()).toMatchObject({ changed: true, draft: { text: "mine" } });
  expect(shown.sent).toEqual([]);
});

test("discarding on the way out makes the draft the saved item again, and the page goes", async () => {
  const shown = show();
  await settle();
  type("text", "mine");
  const discarding = leave(shown);
  await settle();
  click(button("Discard changes"));
  await settle();
  expect(discarding.went).toBe(true);
  expect(shown.room.room.snapshot()).toMatchObject({ changed: false, draft: { text: "one" } });
  expect(toasts().join("|")).toContain("Changes discarded");
  expect(shown.sent).toEqual([]);
});

test("with someone else in the form, leaving asks nothing and discards nothing: what was typed is sent first", async () => {
  const shown = show();
  await settle();
  shown.room.join("bob");
  await settle();
  type("text", "mine");
  const leaving = leave(shown);
  expect(leaving.atOnce).toBe(false);
  await settle();
  expect(leaving.went).toBe(true);
  expect(dialog()).toBeNull();
  expect(shown.room.room.snapshot()).toMatchObject({ changed: true, draft: { text: "mine" } });
});

test("a form opened on changes that were left says whose they were, and they can be discarded", async () => {
  const shown = show({ by: "ada", changes: [set("text", "ada's")] });
  await settle();
  expect(box("text").value).toBe("ada's");
  expect(button("Save")!.disabled).toBe(false);
  expect(notice("kept-draft")?.textContent).toContain("made by ada and left here");
  click(button("Discard changes"));
  await settle();
  expect(notice("kept-draft")).toBeNull();
  expect(box("text").value).toBe("one");
  expect(button("Save")!.disabled).toBe(true);
  expect(toasts().join("|")).toContain("Changes discarded");
  // (and a change made after it does not bring the notice back)
  type("text", "mine");
  await settle();
  expect(notice("kept-draft")).toBeNull();
});

test("the notice of changes that were left can be closed; with someone else in the form it offers no discarding", async () => {
  const shown = show({ by: "ada", changes: [set("text", "ada's")] });
  await settle();
  const bob = shown.room.join("bob");
  await settle();
  expect(notice("kept-draft")?.textContent).toContain("Others are in the form now");
  expect(button("Discard changes")).toBeUndefined();
  shown.room.room.leave(bob);
  await settle();
  expect(button("Discard changes")).toBeTruthy();
  click(button("Close this notice"));
  await settle();
  expect(notice("kept-draft")).toBeNull();
  expect(box("text").value).toBe("ada's");
});

test("the console says who is in the form: each person once, by the letters of their name, and drawn apart while away", async () => {
  const shown = show();
  await settle();
  const editors = () =>
    [...document.body.querySelectorAll<HTMLElement>('[data-testid="console-editor"]')].map((each) => ({
      user: each.dataset.user,
      away: each.dataset.away !== undefined,
      letters: each.textContent?.trim(),
      said: each.querySelector("[title]")?.getAttribute("title"),
    }));
  expect(editors()).toEqual([{ user: "me", away: false, letters: "ME", said: "me (you)" }]);
  expect(notice("console-editors")!.getAttribute("aria-label")).toBe("Editing now");
  const { room } = shown.room;
  const bob = shown.room.join("bob");
  const again = shown.room.join("bob");
  await settle();
  expect(editors()).toEqual([
    { user: "me", away: false, letters: "ME", said: "me (you)" },
    { user: "bob", away: false, letters: "BO", said: "bob" },
  ]);
  // (one of their two tabs is hidden: they are here; both: away)
  room.attend(bob, true);
  await settle();
  expect(editors()[1]).toMatchObject({ away: false });
  room.attend(again, true);
  await settle();
  expect(editors()[1]).toEqual({ user: "bob", away: true, letters: "BO", said: "bob (away)" });
  room.leave(bob);
  room.leave(again);
  await settle();
  expect(editors().map((each) => each.user)).toEqual(["me"]);
});

test("the field whose box has the focus is this person's; one someone else writes in is marked with who, and off", async () => {
  const shown = show();
  await settle();
  const { room } = shown.room;
  const claimOf = (user: string) => room.snapshot().present.find((each) => each.user === user)?.claim;
  box("text").focus();
  await settle();
  expect(claimOf("me")).toEqual({ steps: ["text"] });
  expect(document.body.querySelector('[data-testid="field-held"]')).toBeNull();
  box("text").blur();
  await settle();
  expect(claimOf("me")).toBeUndefined();

  const bob = shown.room.join("bob");
  expect(room.claim(bob, { steps: ["remark"] })).toEqual({ claimed: true });
  await settle();
  const mark = document.body.querySelector<HTMLElement>('[data-testid="field-held"]')!;
  expect(mark.dataset.user).toBe("bob");
  expect(mark.querySelector("[title]")!.getAttribute("title")).toBe("bob is writing here");
  expect(mark.textContent?.trim()).toBe("BO");
  const row = mark.closest("[data-field-row]")!;
  expect(row.contains(box("remark"))).toBe(true);
  expect(box("remark").closest("[inert]")).not.toBeNull();
  // (the mark itself can be pointed at; the other rows are as they were)
  expect(mark.closest("[inert]")).toBeNull();
  expect(box("text").closest("[inert]")).toBeNull();
  // (what they write there arrives as before)
  await room.apply(bob, [set("remark", "bob's")]);
  await settle();
  expect(box("remark").value).toBe("bob's");
  room.claim(bob);
  await settle();
  expect(document.body.querySelector('[data-testid="field-held"]')).toBeNull();
  expect(box("remark").closest("[inert]")).toBeNull();
});
