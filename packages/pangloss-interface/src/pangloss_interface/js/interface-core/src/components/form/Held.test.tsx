// @vitest-environment happy-dom
// What is wider than a row, in a form several people edit (implementation_docs/live-editing-plan.md, step 3.4): rows
// held as one, and a part held while a dialog is open
import { render } from "@solidjs/web";
import { createSignal, Show } from "solid-js";
import type { ParentProps } from "solid-js";
import { afterEach, expect, test } from "vitest";
import type { ApiClient } from "../../api";
import { ApiProvider, ItemFormProvider, ModelsProvider, useRoomForm } from "../../context";
import type { FieldDefinition, ModelDefinition, ModelDefinitions } from "../../types";
import { HeldAsOne, useClaim } from "./Held";
import { FieldRow } from "./ModelFields";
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
      interfaceMeta: null,
      fields: [literal("text"), literal("remark"), literal("when")],
      incoming: [],
    } as unknown as ModelDefinition,
  },
  enums: {},
} as unknown as ModelDefinitions;
const note = { id: "n1", type: "Note", label: "A note", text: "one", remark: "", when: "", meta: { version: 2 } };

const settle = (ms = 40) => new Promise((resolve) => setTimeout(resolve, ms));
let dispose: (() => void) | undefined;
let of: RoomOfOne | undefined;
afterEach(() => {
  of?.close();
  of = undefined;
  dispose?.();
  document.body.innerHTML = "";
});

// (a card of two rows that are one value, `when`; and a button whose dialog changes `remark` when it is confirmed)
function Remark() {
  const [open, setOpen] = createSignal(false);
  const held = useClaim(
    () => (open() ? ["remark"] : undefined),
    () => ["remark"],
  );
  return (
    <>
      <button type="button" data-testid="open" disabled={!!held()} title={held()?.says} onClick={() => setOpen(!open())}>
        Edit
      </button>
      <Show when={open()}>
        <input aria-label="in the dialog" />
      </Show>
    </>
  );
}

// (as `ItemForm` does: the form's state is the room's)
function OverRoom(props: ParentProps) {
  const state = useRoomForm("n1")!;
  return <ItemFormProvider state={state}>{props.children}</ItemFormProvider>;
}

function show() {
  const client = { baseUrl: "/api", get: async () => ({ results: [], count: 0 }) } as unknown as ApiClient;
  const room = (of = roomOfOne(definitions, client, note, 2));
  const container = document.createElement("div");
  document.body.append(container);
  dispose = render(
    () => (
      <ModelsProvider definitions={definitions}>
        <ApiProvider client={client}>
          <InRoomOfOne of={room}>
            <OverRoom>
            <FieldRow name="When" path={["when"]}>
              <HeldAsOne path={["when"]}>
                <FieldRow name="Year" path={["text"]}>
                  <input aria-label="year" />
                </FieldRow>
                <FieldRow name="Month" path={["remark"]}>
                  <input aria-label="month" />
                </FieldRow>
              </HeldAsOne>
            </FieldRow>
            <Remark />
            </OverRoom>
          </InRoomOfOne>
        </ApiProvider>
      </ModelsProvider>
    ),
    container,
  );
  return room;
}
const box = (name: string) => document.body.querySelector<HTMLInputElement>(`[aria-label="${name}"]`)!;
const marks = () => [...document.body.querySelectorAll<HTMLElement>('[data-testid="field-held"]')];

test("rows held as one are one claim, of the part they are, whichever box has the focus; to the others it is marked once", async () => {
  const shown = show();
  await settle();
  const { room } = shown;
  const mine = () => room.snapshot().present[0]!.claim;
  box("year").focus();
  await settle();
  expect(mine()).toEqual({ steps: ["when"] });
  // (to the next box of it: not let go between)
  const serial = room.snapshot().serial;
  box("month").focus();
  await settle();
  expect(mine()).toEqual({ steps: ["when"] });
  expect(room.snapshot().serial).toBe(serial);
  box("month").blur();
  await settle();
  expect(mine()).toBeUndefined();

  // (someone else's: the row around the card says whose, and the rows in it do not say it again)
  const bob = shown.join("bob");
  room.claim(bob, { steps: ["when"] });
  await settle();
  expect(marks().map((mark) => mark.dataset.user)).toEqual(["bob"]);
  expect(box("year").closest("[inert]")).not.toBeNull();
  expect(box("month").closest("[inert]")).not.toBeNull();
  room.claim(bob, { steps: ["remark"] });
  await settle();
  expect(marks()).toHaveLength(1);
  expect(box("year").closest("[inert]")).toBeNull();
  expect(box("month").closest("[inert]")).not.toBeNull();
});

test("a part is held for as long as its dialog is open, and the dialog is not to be opened on a part someone else writes in", async () => {
  const shown = show();
  await settle();
  const { room } = shown;
  const mine = () => room.snapshot().present[0]!.claim;
  const open = document.body.querySelector<HTMLButtonElement>('[data-testid="open"]')!;
  open.click();
  await settle();
  expect(mine()).toEqual({ steps: ["remark"] });
  // (a box of the dialog, which is in no row, has the focus and loses it: the part is still held)
  box("in the dialog").focus();
  box("in the dialog").blur();
  await settle();
  expect(mine()).toEqual({ steps: ["remark"] });
  open.click();
  await settle();
  expect(mine()).toBeUndefined();

  const bob = shown.join("bob");
  room.claim(bob, { steps: ["remark"] });
  await settle();
  expect(open.disabled).toBe(true);
  expect(open.title).toBe("bob is writing in this");
  room.claim(bob);
  await settle();
  expect(open.disabled).toBe(false);
});
