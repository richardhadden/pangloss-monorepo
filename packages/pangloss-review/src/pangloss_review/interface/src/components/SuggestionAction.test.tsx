// @vitest-environment happy-dom
// The button that confirms an identification a toolchain suggested (review's `partActions`), in the real form of its
// document over the document's room (`editors.testing.tsx`), as the application's edit page shows it, with this
// module's own manifest. The definitions are those the export gives (`suggestions.testing.ts`); the API's answers are
// shaped as `api.py` sends them (`Suggestion`, `SimilarSuggestion`, `Mention`, `Given`)
import { ApiError, ModelsProvider, SessionProvider } from "@pangloss/interface-core";
import type { PartActionProps, User } from "@pangloss/interface-core";
import { render } from "@solidjs/web";
import { afterEach, expect, test, vi } from "vitest";
import type { Mention, Suggestion } from "../api";
import { showEditorForm } from "../editors.testing";
import review from "../index";
import { SuggestionAction } from "./SuggestionAction";
import { SUGGESTION_DEFINITIONS } from "./suggestions.testing";

const id = (n: number) => `0193b1a0-0000-7000-8000-${String(n).padStart(12, "0")}`;
const JOHN = { type: "Person", id: id(201), label: "John Smith" };
const JACK = { type: "Person", id: id(202), label: "Jack Smith" };
const LETTER_REF = { type: "Letter", id: id(100), label: "A letter" };
const OTHER_LETTER = { type: "Letter", id: id(101), label: "Another letter" };
const URI = "https://example.org/people/7";
const S1 = id(1);
const S2 = id(2);
const S3 = id(3);

/** A suggestion as the document holds it (the API's item, by its keys) */
const part = (at: string, target: unknown[], more: Record<string, unknown> = {}) => ({
  type: "IdentificationByToolchain",
  id: at,
  identifiedBy: "extractor",
  toolchainVersion: "1.2",
  uris: [],
  target,
  ...more,
});

const letter = (names: unknown[], readings: unknown[] = []) => ({ ...LETTER_REF, names, readings });

/** A suggestion as `GET /review/identifications/{id}` sends it */
const saved = (at: string, more: Partial<Suggestion> = {}): Suggestion => ({
  id: at,
  type: "IdentificationByToolchain",
  becomes: "Identification",
  identifiedBy: "extractor",
  toolchainVersion: "1.2",
  uris: [],
  text: null,
  candidates: [{ ...JOHN, percent: null }],
  holder: LETTER_REF,
  head: LETTER_REF,
  assignedTo: null,
  known: [],
  ...more,
});

interface Answers {
  suggestion?: (at: string) => unknown;
  similar?: (Suggestion & { sameUri?: boolean })[];
  mentions?: Mention[];
  give?: (body: Record<string, unknown>) => unknown;
}

// (this module's manifest, but for its console action, which follows a live feed a test has no server for)
const MODULES = [{ ...review, consoleActions: {} }];

let shown: ReturnType<typeof showEditorForm> | undefined;
let dispose: (() => void) | undefined;
afterEach(() => {
  shown?.dispose();
  shown = undefined;
  dispose?.();
  dispose = undefined;
  document.body.innerHTML = "";
  localStorage.clear();
  vi.restoreAllMocks();
});

const get = vi.fn();
const post = vi.fn();

// (the same letter where a person is also allowed to be left unreconciled, `ReviewMeta(allow_unreconciled=True)`: its
// `names` also takes an `Unreconciled`, as the export gives it, with the class it stands in for)
const UNRECONCILED_MODEL = {
  name: "Unreconciled",
  kind: "Document",
  abstract: false,
  description: null,
  parent: null,
  concreteTypes: ["Unreconciled"],
  typeParameters: [],
  createWithId: false,
  createDirectly: false,
  acceptUrlAsId: false,
  globalSearch: false,
  requireLabel: true,
  useInSemanticSpaceLabel: true,
  fields: [
    {"name": "unreconciled_type", "key": "unreconciledType", "description": null, "dbField": false, "computed": false, "required": true, "nullable": false, "kind": "literal", "type": {"type": "str"}, "validators": [], "markers": [], "default": null, "readOnly": false},
    {"name": "uris", "key": "uris", "description": null, "dbField": false, "computed": false, "required": false, "nullable": false, "kind": "list", "item": {"type": "str", "format": "url"}, "validators": [], "itemValidators": [], "default": [], "readOnly": false},
  ],
  incoming: [],
  traits: [],
  semanticTraits: [],
  interfaceMeta: {"colour": "rose", "navSection": null, "listPage": null, "itemPage": null, "viewCard": {"module": "pangloss_review", "name": "UnreconciledCard"}, "editCard": {"module": "pangloss_review", "name": "UnreconciledEditor"}, "collapse": null, "headless": null, "hideOnForms": null, "listUsedOnly": null},
};
const WITH_UNRECONCILED = (() => {
  const definitions = structuredClone(SUGGESTION_DEFINITIONS) as unknown as {
    models: Record<string, { fields: { name: string; options?: unknown[] }[] }>;
  };
  definitions.models.Unreconciled = UNRECONCILED_MODEL as never;
  const names = definitions.models.Letter!.fields.find((field) => field.name === "names")!;
  names.options!.push({ kind: "document", type: "Unreconciled", edgeModel: null, standsInFor: ["Person"] });
  return definitions as unknown as typeof SUGGESTION_DEFINITIONS;
})();

/** The form of `initial`, the API answering as `answers` say */
function showForm(initial: Record<string, unknown>, answers: Answers = {}, definitions = SUGGESTION_DEFINITIONS) {
  get.mockReset();
  post.mockReset();
  get.mockImplementation(async (path: string) => {
    const asked = /^\/review\/identifications\/([^/]+)(\/similar|\/mentions)?$/.exec(path);
    if (!asked) return undefined;
    const at = decodeURIComponent(asked[1]!);
    if (asked[2] === "/similar") return answers.similar ?? [];
    if (asked[2] === "/mentions") return answers.mentions ?? [];
    return answers.suggestion ? answers.suggestion(at) : saved(at);
  });
  post.mockImplementation(async (path: string, body?: unknown) => {
    if (path === `/review/identifications/${S1}/give` && answers.give) return answers.give(body as Record<string, unknown>);
    throw new Error(`not expected: POST ${path}`);
  });
  shown = showEditorForm({
    definitions,
    modules: MODULES,
    initial,
    version: 1,
    get: (path, query) => get(path, query),
    post: (path, body) => post(path, body),
  });
  return shown;
}

const settle = (ms = 30) => new Promise((resolve) => setTimeout(resolve, ms));
const confirmButtons = () => [...document.body.querySelectorAll<HTMLButtonElement>('[data-testid="confirm-button"]')];
const one = (testid: string) => document.body.querySelector<HTMLElement>(`[data-testid="${testid}"]`);
const all = (testid: string) => [...document.body.querySelectorAll<HTMLElement>(`[data-testid="${testid}"]`)];
const button = (name: string) =>
  [...document.body.querySelectorAll<HTMLButtonElement>("button")].find(
    (each) => each.textContent?.trim() === name || each.getAttribute("aria-label") === name,
  );
/** The document as everyone in its room has it */
const drafted = () => shown!.room.room.snapshot().draft as { names: Record<string, unknown>[]; readings: Record<string, unknown>[] };
const toasts = () => shown!.toasts().map((toast) => [toast.message, toast.tone]);
const asked = () => get.mock.calls.map(([path]) => path).filter((path) => String(path).startsWith("/review/"));

async function ready() {
  await vi.waitFor(() => expect(confirmButtons().length).toBeGreaterThan(0));
}

test("in the form, each suggestion has a yellow Confirm identification at the start of its bar; an identification a person made has none", async () => {
  showForm(
    letter([
      part(S1, [JOHN]),
      { type: "Identification", id: id(9), identifiedBy: "ann", uris: [], target: [JACK] },
      part(S2, [JACK]),
    ]),
  );
  await ready();
  await settle();
  expect(confirmButtons()).toHaveLength(2);
  const first = confirmButtons()[0]!;
  expect(first.textContent).toBe("Confirm identification");
  expect(first.title).toBe("Confirm this identification as your own");
  expect(first.className).toContain("bg-yellow-300");
  expect(first.disabled).toBe(false);
  // (first in the bar, before the button that folds the part and those that cut, copy and remove it)
  const bar = first.parentElement!;
  expect(bar.firstElementChild).toBe(first);
  expect(bar.querySelector('[aria-label="Remove IdentificationByToolchain"]')).not.toBeNull();
  // (nothing is asked of the API until it is pressed)
  expect(asked()).toEqual([]);
});

test("one candidate, no URIs, nothing like it: a click confirms it at once, in the form, saved with the document", async () => {
  const form = showForm(letter([part(S1, [JOHN])]));
  await ready();
  confirmButtons()[0]!.click();
  // (the part becomes an identification: the same part, with what it is of; who identified it is the server's to say)
  await vi.waitFor(() => expect(drafted().names[0]!.type).toBe("Identification"));
  expect(asked()).toEqual([
    `/review/identifications/${S1}`,
    `/review/identifications/${S1}/similar`,
    `/review/identifications/${S1}/mentions`,
  ]);
  expect(drafted().names[0]).toMatchObject({ type: "Identification", id: S1, target: [JOHN] });
  expect(drafted().names[0]).not.toHaveProperty("identifiedBy");
  expect(drafted().names[0]).not.toHaveProperty("toolchainVersion");
  expect(one("confirm-dialog")).toBeNull();
  expect(post).not.toHaveBeenCalled();
  expect(toasts()).toEqual([["Confirmed: it is saved with the document", "success"]]);
  // (it is no longer a suggestion: no button)
  await vi.waitFor(() => expect(confirmButtons()).toHaveLength(0));
  // (and the document is written with it when it is saved)
  await settle();
  button("Save")!.click();
  await vi.waitFor(() => expect(form.sent).toHaveLength(1));
  const names = form.sent[0]!.body.names as Record<string, unknown>[];
  expect(names).toHaveLength(1);
  expect(names[0]).toMatchObject({ type: "Identification", id: S1, target: [expect.objectContaining({ id: JOHN.id })] });
  expect(names[0]).not.toHaveProperty("identifiedBy");
});

test("one that would give URIs to its one candidate is asked first: Cancel leaves it as it was, Confirm confirms it", async () => {
  showForm(letter([part(S1, [JOHN], { uris: [URI] })]), { suggestion: (at) => saved(at, { uris: [URI] }) });
  await ready();
  confirmButtons()[0]!.click();
  await vi.waitFor(() => expect(one("confirm-panel")).not.toBeNull());
  expect(one("confirm-uris")?.textContent).toContain(URI);
  // (the dialog's Cancel, not the form's)
  [...one("confirm-panel")!.querySelectorAll("button")].find((each) => each.textContent === "Cancel")!.click();
  await vi.waitFor(() => expect(one("confirm-dialog")).toBeNull());
  await settle();
  expect(drafted().names[0]!.type).toBe("IdentificationByToolchain");
  expect(toasts()).toEqual([]);
  expect(confirmButtons()[0]!.disabled).toBe(false);

  confirmButtons()[0]!.click();
  await vi.waitFor(() => expect(one("confirm-submit")).not.toBeNull());
  one("confirm-submit")!.click();
  await vi.waitFor(() => expect(drafted().names[0]!.type).toBe("Identification"));
  expect(one("confirm-dialog")).toBeNull();
  // (one candidate: the URIs are not kept on the identification, the server gives them to the one it is of)
  expect(drafted().names[0]).not.toHaveProperty("uris");
  expect(post).not.toHaveBeenCalled();
  expect(toasts()).toEqual([["Confirmed: it is saved with the document", "success"]]);
});

test("one like it in another document, ticked, is given the same identification by the server in the background", async () => {
  showForm(letter([part(S1, [JOHN])]), {
    similar: [saved(S2, { holder: OTHER_LETTER, head: OTHER_LETTER })],
    give: async () => ({ queued: 1 }),
  });
  await ready();
  confirmButtons()[0]!.click();
  await vi.waitFor(() => expect(all("confirm-similar-row")).toHaveLength(1));
  // (not of the same URI: not ticked until the reader ticks it)
  const box = all("confirm-similar-row")[0]!.querySelector<HTMLInputElement>('input[type="checkbox"]')!;
  expect(box.checked).toBe(false);
  expect(all("confirm-similar-row")[0]!.textContent).not.toContain("in this document");
  box.click();
  await settle();
  expect(box.checked).toBe(true);
  one("confirm-submit")!.click();
  await vi.waitFor(() => expect(post).toHaveBeenCalled());
  expect(post).toHaveBeenCalledWith(`/review/identifications/${S1}/give`, {
    also: [S2],
    target: [JOHN],
    mentions: [],
    entity: { type: "Person", id: JOHN.id },
  });
  await vi.waitFor(() => expect(drafted().names[0]!.type).toBe("Identification"));
  await vi.waitFor(() =>
    expect(toasts()).toEqual([
      ["Confirmed: it is saved with the document", "success"],
      ["1 more are being given the same, in the background", "success"],
    ]),
  );
});

test("one like it that is not ticked is left alone: nothing is sent", async () => {
  showForm(letter([part(S1, [JOHN])]), { similar: [saved(S2, { holder: OTHER_LETTER, head: OTHER_LETTER })] });
  await ready();
  confirmButtons()[0]!.click();
  await vi.waitFor(() => expect(all("confirm-similar-row")).toHaveLength(1));
  one("confirm-submit")!.click();
  await vi.waitFor(() => expect(drafted().names[0]!.type).toBe("Identification"));
  await settle();
  expect(post).not.toHaveBeenCalled();
});

test("one of the same URI in this document is confirmed in the form with it, and not sent to the server", async () => {
  showForm(letter([part(S1, [JOHN], { uris: [URI] }), part(S3, [JOHN], { uris: [URI] })]), {
    suggestion: (at) => saved(at, { uris: [URI] }),
    similar: [{ ...saved(S3, { uris: [URI] }), sameUri: true }],
  });
  await ready();
  confirmButtons()[0]!.click();
  await vi.waitFor(() => expect(all("confirm-similar-row")).toHaveLength(1));
  const row = all("confirm-similar-row")[0]!;
  expect(row.querySelector<HTMLInputElement>('input[type="checkbox"]')!.checked).toBe(true);
  expect(row.querySelector('[data-testid="same-uri"]')).not.toBeNull();
  expect(row.querySelector('[data-testid="in-this-document"]')).not.toBeNull();
  one("confirm-submit")!.click();
  await vi.waitFor(() => expect(drafted().names.map((each) => each.type)).toEqual(["Identification", "Identification"]));
  expect(drafted().names.map((each) => each.id)).toEqual([S1, S3]);
  expect(drafted().names[1]).toMatchObject({ target: [expect.objectContaining({ type: "Person", id: JOHN.id })] });
  expect(post).not.toHaveBeenCalled();
  expect(toasts()).toEqual([
    ["Confirmed: it is saved with the document", "success"],
    ["1 more in this document are done with it", "success"],
  ]);
});

test("an unreconciled mention elsewhere that names its URI is reconciled with the one it is of, by the server", async () => {
  const mention: Mention = {
    id: id(50),
    label: "J. Smith",
    unreconciledType: "Person",
    uris: [URI],
    holder: OTHER_LETTER,
    head: OTHER_LETTER,
    assignedTo: null,
    known: [],
  };
  showForm(letter([part(S1, [JOHN], { uris: [URI] })]), {
    suggestion: (at) => saved(at, { uris: [URI] }),
    mentions: [mention],
    give: async () => ({ queued: 1 }),
  });
  await ready();
  confirmButtons()[0]!.click();
  await vi.waitFor(() => expect(all("confirm-mentions-row")).toHaveLength(1));
  expect(all("confirm-mentions-row")[0]!.querySelector<HTMLInputElement>('input[type="checkbox"]')!.checked).toBe(true);
  one("confirm-submit")!.click();
  await vi.waitFor(() => expect(post).toHaveBeenCalled());
  expect(post).toHaveBeenCalledWith(`/review/identifications/${S1}/give`, {
    also: [],
    target: [JOHN],
    mentions: [mention.id],
    entity: { type: "Person", id: JOHN.id },
  });
  await vi.waitFor(() => expect(drafted().names[0]!.type).toBe("Identification"));
});

test("an unreconciled mention in the same document that names its URI is put in place as the one it is of, in the form", async () => {
  const mentioned = { type: "Unreconciled", id: id(60), label: "J. Smith", unreconciledType: "Person", uris: [URI] };
  const mention: Mention = {
    id: mentioned.id,
    label: mentioned.label,
    unreconciledType: "Person",
    uris: [URI],
    holder: LETTER_REF,
    head: LETTER_REF,
    assignedTo: null,
    known: [],
  };
  const form = showForm(
    letter([part(S1, [JOHN], { uris: [URI] }), mentioned]),
    { suggestion: (at) => saved(at, { uris: [URI] }), mentions: [mention] },
    WITH_UNRECONCILED,
  );
  await ready();
  confirmButtons()[0]!.click();
  await vi.waitFor(() => expect(all("confirm-mentions-row")).toHaveLength(1));
  expect(all("confirm-mentions-row")[0]!.querySelector<HTMLInputElement>('input[type="checkbox"]')!.checked).toBe(true);
  one("confirm-submit")!.click();
  await vi.waitFor(() => expect(drafted().names[0]!.type).toBe("Identification"));
  // (the mention is the person now, where it was in the letter: nothing asked of the server for it)
  expect(drafted().names[1]).toEqual({ type: "Person", id: JOHN.id, label: "John Smith" });
  expect(post).not.toHaveBeenCalled();
  expect(toasts()).toEqual([
    ["Confirmed: it is saved with the document", "success"],
    ["1 more in this document are done with it", "success"],
  ]);
  await settle();
  button("Save")!.click();
  await vi.waitFor(() => expect(form.sent).toHaveLength(1));
  const names = form.sent[0]!.body.names as Record<string, unknown>[];
  expect(names[1]).toMatchObject({ type: "Person", id: JOHN.id });
});

test("an unreconciled mention in the same document is left alone when it is not ticked", async () => {
  const mentioned = { type: "Unreconciled", id: id(60), label: "J. Smith", unreconciledType: "Person", uris: [URI] };
  const mention: Mention = { ...mentioned, holder: LETTER_REF, head: LETTER_REF, assignedTo: null, known: [] };
  showForm(
    letter([part(S1, [JOHN], { uris: [URI] }), mentioned]),
    { suggestion: (at) => saved(at, { uris: [URI] }), mentions: [mention] },
    WITH_UNRECONCILED,
  );
  await ready();
  confirmButtons()[0]!.click();
  await vi.waitFor(() => expect(all("confirm-mentions-row")).toHaveLength(1));
  const box = all("confirm-mentions-row")[0]!.querySelector<HTMLInputElement>('input[type="checkbox"]')!;
  box.click();
  await settle();
  expect(box.checked).toBe(false);
  one("confirm-submit")!.click();
  await vi.waitFor(() => expect(drafted().names[0]!.type).toBe("Identification"));
  expect(drafted().names[1]).toMatchObject({ type: "Unreconciled", id: mentioned.id, label: "J. Smith" });
  expect(toasts()).toEqual([["Confirmed: it is saved with the document", "success"]]);
});

test("with several candidates it is asked: confirmed as one of them alone, that one is all it is of", async () => {
  const alternatives = {
    type: "WeightedAlternative",
    alternatives: [
      { ...JOHN, edgeProperties: { percent: 70 } },
      { ...JACK, edgeProperties: { percent: 30 } },
    ],
  };
  showForm(letter([], [part(S1, [alternatives])]), {
    suggestion: (at) =>
      saved(at, {
        candidates: [
          { ...JOHN, percent: 70 },
          { ...JACK, percent: 30 },
        ],
      }),
  });
  await ready();
  confirmButtons()[0]!.click();
  await vi.waitFor(() => expect(all("confirm-alternative")).toHaveLength(2));
  // (the candidates are the form's, each with how likely)
  expect(all("confirm-alternative").map((row) => row.dataset.id)).toEqual([JOHN.id, JACK.id]);
  expect(all("confirm-alternative")[1]!.textContent).toContain("30%");
  all("confirm-alternative")[1]!.querySelector<HTMLButtonElement>('[data-testid="confirm-as-one"]')!.click();
  await vi.waitFor(() => expect(drafted().readings[0]!.type).toBe("Identification"));
  expect(drafted().readings[0]).toMatchObject({
    id: S1,
    target: [
      {
        type: "WeightedAlternative",
        alternatives: [{ type: "Person", id: JACK.id, label: JACK.label, edgeProperties: { percent: 100 } }],
      },
    ],
  });
  expect(post).not.toHaveBeenCalled();
});

test("with several candidates, Confirm confirms it as it is, keeping its URIs, which nobody can be given yet", async () => {
  const alternatives = {
    type: "WeightedAlternative",
    alternatives: [
      { ...JOHN, edgeProperties: { percent: 70 } },
      { ...JACK, edgeProperties: { percent: 30 } },
    ],
  };
  showForm(letter([], [part(S1, [alternatives], { uris: [URI] })]), {
    suggestion: (at) =>
      saved(at, {
        uris: [URI],
        candidates: [
          { ...JOHN, percent: 70 },
          { ...JACK, percent: 30 },
        ],
      }),
  });
  await ready();
  confirmButtons()[0]!.click();
  await vi.waitFor(() => expect(one("confirm-submit")).not.toBeNull());
  one("confirm-submit")!.click();
  await vi.waitFor(() => expect(drafted().readings[0]!.type).toBe("Identification"));
  const confirmed = drafted().readings[0]!;
  expect(confirmed.uris).toEqual([URI]);
  const target = confirmed.target as { alternatives: { id: string }[] }[];
  expect(target[0]!.alternatives.map((each) => each.id)).toEqual([JOHN.id, JACK.id]);
});

test("while someone else in the room holds the suggestion, the button is off and says who has it", async () => {
  const form = showForm(letter([part(S1, [JOHN]), part(S2, [JACK])]));
  await ready();
  // (another person in the room of the document, with the first suggestion open in their own dialog)
  const room = form.room.room;
  const bob = room.join("bob", {} as never, "Bob");
  expect(room.claim(bob, { node: S1, steps: [] })).toEqual({ claimed: true });
  await vi.waitFor(() => expect(confirmButtons()[0]!.disabled).toBe(true));
  expect(confirmButtons()[0]!.title).toContain("Bob");
  // (the other suggestion is not held)
  expect(confirmButtons()[1]!.disabled).toBe(false);
  room.claim(bob);
  await vi.waitFor(() => expect(confirmButtons()[0]!.disabled).toBe(false));
  expect(confirmButtons()[0]!.title).toBe("Confirm this identification as your own");
});

test("one that is not in the saved document is not confirmed: the reader is told to save first", async () => {
  vi.spyOn(console, "error").mockImplementation(() => {});
  showForm(letter([part(S1, [JOHN])]), {
    suggestion: () => Promise.reject(new ApiError(404, `There is no identification by a toolchain ${S1}`)),
  });
  await ready();
  confirmButtons()[0]!.click();
  await vi.waitFor(() =>
    expect(toasts()).toEqual([["This is not in the saved document (any more). Save the document first.", "error"]]),
  );
  await settle();
  expect(drafted().names[0]!.type).toBe("IdentificationByToolchain");
  expect(one("confirm-dialog")).toBeNull();
  // (it may be pressed again)
  expect(confirmButtons()[0]!.disabled).toBe(false);
});

test("what the server refuses of the others is said; the one in the form is confirmed all the same", async () => {
  vi.spyOn(console, "error").mockImplementation(() => {});
  showForm(letter([part(S1, [JOHN])]), {
    similar: [{ ...saved(S2, { holder: OTHER_LETTER, head: OTHER_LETTER }), sameUri: true }],
    give: () => Promise.reject(new ApiError(403, "You may not edit Another letter")),
  });
  await ready();
  confirmButtons()[0]!.click();
  await vi.waitFor(() => expect(one("confirm-submit")).not.toBeNull());
  one("confirm-submit")!.click();
  await vi.waitFor(() => expect(drafted().names[0]!.type).toBe("Identification"));
  await vi.waitFor(() =>
    expect(toasts()).toEqual([
      ["Confirmed: it is saved with the document", "success"],
      [
        "This one is confirmed, and saved with the document; the others, in other documents, were not: You may not edit Another letter",
        "error",
      ],
    ]),
  );
});

// (where the button is not drawn at all: decided before anything of the form is asked, so drawn on its own)
const me = { username: "me", email: "m@example.org", fullName: null, admin: false } as User;
const props = (more: Partial<PartActionProps> = {}): PartActionProps => ({
  type: "IdentificationByToolchain",
  item: part(S1, [JOHN]),
  page: "edit",
  place: "bar",
  replace: () => {},
  ...more,
});

test.each([
  ["on the page that reads the item", props({ page: "item", replace: undefined }), me],
  ["among the rows of the part's fields", props({ place: "body" }), me],
  ["with no way to replace the part", props({ replace: undefined }), me],
  ["on an identification a person made", props({ type: "Identification" }), me],
  ["on a part that has no id", props({ item: { type: "IdentificationByToolchain", target: [JOHN] } }), me],
  ["for no one logged in", props(), null],
] as [string, PartActionProps, User | null][])("there is no button %s", async (_where, given, user) => {
  const container = document.createElement("div");
  document.body.append(container);
  dispose = render(
    () => (
      <SessionProvider user={() => user ?? undefined}>
        <ModelsProvider definitions={SUGGESTION_DEFINITIONS}>
          <SuggestionAction {...given} />
        </ModelsProvider>
      </SessionProvider>
    ),
    container,
  );
  await settle(5);
  expect(container.innerHTML).toBe("");
});
