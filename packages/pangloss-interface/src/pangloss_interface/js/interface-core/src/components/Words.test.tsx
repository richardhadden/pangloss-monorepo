// @vitest-environment happy-dom
import { render } from "@solidjs/web";
import { afterEach, expect, test } from "vitest";
import { Words } from "./AlignedCell";

let dispose: (() => void) | undefined;
afterEach(() => {
  dispose?.();
  document.body.innerHTML = "";
});

function show(before: string, after: string, beside = false) {
  const host = document.createElement("div");
  document.body.append(host);
  dispose = render(() => <Words before={before} after={after} beside={beside} />, host);
  return host;
}

const one = "Charlemagne would not have entered St Peter's on Christmas morning, knowing that the church, had he known";
const other = "The king came to St Peter's on Christmas morning, knowing that the pope would crown him";

test("a text with a word changed has that word struck through and the new one beside it", () => {
  const host = show("Marie held court at Ghent", "Marie held court at Lille");
  const kinds = [...host.querySelectorAll("[data-testid=history-words] [data-kind]")].map(
    (piece) => `${(piece as HTMLElement).dataset.kind}:${piece.textContent}`,
  );
  expect(kinds).toEqual(["same:Marie held court at ", "removed:Ghent", "added:Lille"]);
});

test("another text altogether is not mixed word by word: what it was, whole and struck through, then what it is", () => {
  const host = show(one, other);
  expect(host.querySelector("[data-testid=history-words]")).toBeNull();
  expect(host.querySelector("[data-kind]")).toBeNull();
  const replaced = host.querySelector("[data-testid=history-replaced]")!;
  expect(replaced.querySelector("[data-testid=history-was]")?.textContent).toBe(one);
  expect(replaced.lastElementChild?.textContent).toBe(other);
});

test("where the other is shown beside it, only the text itself", () => {
  const host = show(one, other, true);
  expect(host.querySelector("[data-testid=history-was]")).toBeNull();
  expect(host.textContent).toBe(other);
});
