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
