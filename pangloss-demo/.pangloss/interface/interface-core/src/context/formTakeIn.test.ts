// @vitest-environment happy-dom
import { createRoot, flush } from "solid-js";
import { expect, test } from "vitest";
import type { FormData } from "../schema";
import { createItemFormState } from "./form";

test("a version saved since is taken in under the form's changes, and is what the form is then a change of", () => {
  {
    const saved = (version: number, extra: FormData = {}): FormData => ({
      type: "Factoid",
      id: "f1",
      label: "F",
      text: "one",
      statements: [
        { type: "Activity", id: "a1", place: "York" },
        { type: "Activity", id: "a2", place: "Leeds" },
      ],
      meta: { version },
      ...extra,
    });
    // (made under a root; written to outside it, as an event would)
    const { state, dispose } = createRoot((dispose) => ({ state: createItemFormState(saved(1)), dispose }));
    state.set(["text"], "ours");
    state.set(["statements", 1, "place"], "Ours");
    flush();
    expect(state.changed()).toBe(true);
    // (the store's own objects, to see that what did not change is not made again)
    const second = state.get(["statements", 1]);

    const result = state.takeIn(
      saved(2, {
        label: "Theirs",
        text: "theirs",
        statements: [
          { type: "Activity", id: "a0", place: "Bath" },
          { type: "Activity", id: "a1", place: "York", note: "theirs" },
          { type: "Activity", id: "a2", place: "Leeds" },
        ],
      }),
    );
    flush();
    expect(result.conflicts).toEqual([{ path: ["text"], ours: "ours", theirs: "theirs" }]);
    expect(state.plain()).toEqual(
      saved(2, {
        label: "Theirs",
        text: "ours",
        statements: [
          { type: "Activity", id: "a0", place: "Bath" },
          { type: "Activity", id: "a1", place: "York", note: "theirs" },
          { type: "Activity", id: "a2", place: "Ours" },
        ],
      }),
    );
    // (the node we were in is the same one, moved: a box in it keeps what is typed and the focus)
    expect(state.get(["statements", 2])).toBe(second);
    expect([state.changed(), state.edited()]).toEqual([true, true]);

    // what is left of our changes is all there is to save: undone, there is nothing
    state.set(["text"], "theirs");
    state.set(["statements", 2, "place"], "Leeds");
    flush();
    expect([state.changed(), state.edited()]).toEqual([false, false]);

    // and a form with no changes becomes the next version, with nothing to save
    const third = saved(3, { label: "Third", statements: [] });
    expect(state.takeIn(third)).toMatchObject({ conflicts: [], setAside: [] });
    flush();
    expect(state.plain()).toEqual(third);
    expect(state.changed()).toBe(false);
    dispose();
  }
});

const item = (version: number, extra: FormData = {}): FormData => ({
  type: "Factoid",
  id: "f1",
  label: "F",
  text: "one",
  statements: [
    { type: "Activity", id: "a1", place: "York" },
    { type: "Activity", id: "a2", place: "Leeds" },
  ],
  meta: { version },
  ...extra,
});

// (made under a root, with a row for each field a notice could be shown at; written to outside it, as an event would)
function form(rows: (string | number)[][]) {
  return createRoot((dispose) => {
    const state = createItemFormState(item(1));
    for (const row of rows) state.registerRow(row);
    return { state, dispose };
  });
}

test("a field both changed is said at its row with their value and who saved it, until theirs is taken or ours kept", () => {
  const { state, dispose } = form([["text"], ["label"]]);
  state.set(["text"], "ours");
  state.set(["label"], "Ours");
  flush();
  state.takeIn(item(2, { text: "theirs", label: "Theirs" }), "ada");
  flush();
  expect(state.problemsAt(["text"])).toEqual([
    { path: ["text"], code: "saved_differently", params: { user: "ada" }, message: "", theirs: "theirs" },
  ]);
  expect(state.problemsAt(["label"])).toMatchObject([{ code: "saved_differently", theirs: "Theirs" }]);
  // (not something wrong found by a save: those are apart)
  expect(state.problems()).toEqual([]);

  state.settleConflict(["text"], true);
  state.settleConflict(["label"], false);
  flush();
  expect([state.get(["text"]), state.get(["label"])]).toEqual(["theirs", "Ours"]);
  expect([state.problemsAt(["text"]), state.problemsAt(["label"])]).toEqual([[], []]);
  dispose();
});

test("a conflict is settled by changing the value, and typing ours again does not bring it back", () => {
  const { state, dispose } = form([["text"]]);
  state.set(["text"], "ours");
  flush();
  state.takeIn(item(2, { text: "theirs" }));
  flush();
  expect(state.problemsAt(["text"])).toMatchObject([{ params: {}, theirs: "theirs" }]);
  state.set(["text"], "another");
  flush();
  expect(state.problemsAt(["text"])).toEqual([]);
  state.set(["text"], "ours");
  flush();
  expect(state.problemsAt(["text"])).toEqual([]);
  dispose();
});

test("a conflict in a node of a list follows the node as the list changes, and goes with it", () => {
  const { state, dispose } = form([["statements", 0, "place"], ["statements", 1, "place"], ["statements", 2, "place"], ["statements"]]);
  state.set(["statements", 1, "place"], "Ours");
  flush();
  // they changed the same place, and put a node before it
  state.takeIn(
    item(2, {
      statements: [
        { type: "Activity", id: "a0", place: "Bath" },
        { type: "Activity", id: "a1", place: "York" },
        { type: "Activity", id: "a2", place: "Theirs" },
      ],
    }),
  );
  flush();
  expect(state.problemsAt(["statements", 2, "place"])).toMatchObject([{ path: ["statements", 2, "place"], theirs: "Theirs" }]);
  // the first is taken out: the notice is where the node now is
  state.remove(["statements", 0]);
  flush();
  expect(state.problemsAt(["statements", 2, "place"])).toEqual([]);
  expect(state.problemsAt(["statements", 1, "place"])).toMatchObject([{ path: ["statements", 1, "place"], theirs: "Theirs" }]);
  // taking theirs writes where the node now is
  state.settleConflict(["statements", 1, "place"], true);
  flush();
  expect(state.get(["statements", 1, "place"])).toBe("Theirs");
  expect(state.problemsAt(["statements", 1, "place"])).toEqual([]);
  dispose();

  const second = form([["statements", 1, "place"], ["statements"]]);
  second.state.set(["statements", 1, "place"], "Ours");
  flush();
  second.state.takeIn(item(2, { statements: [{ type: "Activity", id: "a1", place: "York" }, { type: "Activity", id: "a2", place: "Theirs" }] }));
  flush();
  second.state.remove(["statements", 1]);
  flush();
  expect([second.state.problemsAt(["statements", 1, "place"]), second.state.problemsAt(["statements"])]).toEqual([[], []]);
  second.dispose();
});

test("a conflict not yet settled stands through the next version, unless they changed the value again", () => {
  const { state, dispose } = form([["text"], ["label"]]);
  state.set(["text"], "ours");
  state.set(["label"], "Ours");
  flush();
  state.takeIn(item(2, { text: "theirs", label: "Theirs" }), "ada");
  flush();
  // the next version leaves the text, and makes the label what we have
  state.takeIn(item(3, { text: "theirs", label: "Ours", statements: [] }), "bob");
  flush();
  expect(state.problemsAt(["text"])).toMatchObject([{ params: { user: "ada" }, theirs: "theirs" }]);
  expect(state.problemsAt(["label"])).toEqual([]);
  // and one that changes the text again says the newer value
  state.takeIn(item(4, { text: "theirs again", label: "Ours", statements: [] }), "bob");
  flush();
  expect(state.problemsAt(["text"])).toMatchObject([{ params: { user: "bob" }, theirs: "theirs again" }]);
  expect(state.problemsAt(["text"])).toHaveLength(1);
  dispose();
});

test("a conflict whose field has no row of its own is said at the row it is under", () => {
  const { state, dispose } = form([["statements"]]);
  state.set(["statements", 1, "place"], "Ours");
  flush();
  state.takeIn(item(2, { statements: [{ type: "Activity", id: "a1", place: "York" }, { type: "Activity", id: "a2", place: "Theirs" }] }));
  flush();
  expect(state.problemsAt(["statements"])).toMatchObject([{ path: ["statements", 1, "place"] }]);
  dispose();
});
