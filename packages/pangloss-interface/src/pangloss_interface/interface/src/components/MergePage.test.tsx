// @vitest-environment happy-dom
import {
  ApiError,
  ApiProvider,
  ComponentsProvider,
  ConsoleMountProvider,
  defaultComponents,
  LoginDialogProvider,
  ModelsProvider,
  NavExpandedProvider,
  SessionProvider,
  ToastsProvider,
  useToasts,
} from "@pangloss/interface-core";
import type { ApiClient, ModelDefinitions, User } from "@pangloss/interface-core";
import { render } from "@solidjs/web";
import { flush, For } from "solid-js";
import { afterEach, expect, test, vi } from "vitest";
import type { MergeRecord, UnmergeResult } from "../api";

// The page of one merge: undone, and what was written to the survivor since moved to the entity absorbed ("move to B")

vi.mock("@solidjs/router", async (original) => ({
  ...(await original<typeof import("@solidjs/router")>()),
  useNavigate: () => () => undefined,
  revalidate: vi.fn(),
}));

const { default: MergePage } = await import("./MergePage");

let dispose: (() => void) | undefined;
afterEach(() => {
  dispose?.();
  document.body.innerHTML = "";
});

const settle = async () => {
  for (let n = 0; n < 8; n++) {
    await new Promise((resolve) => setTimeout(resolve, 0));
    flush();
  }
};

const definitions = {
  models: {
    Person: {
      name: "Person",
      kind: "Entity",
      fields: [
        { name: "born", key: "born", description: null, dbField: false, computed: false, required: false, nullable: true, kind: "literal", type: { type: "str" }, validators: [], markers: [], default: null, readOnly: false },
      ],
      incoming: [],
      abstract: false,
      concreteTypes: ["Person"],
    },
    Factoid: { name: "Factoid", kind: "Document", fields: [], incoming: [], abstract: false, concreteTypes: ["Factoid"] },
  },
  enums: {},
} as unknown as ModelDefinitions;

const record = (state: MergeRecord["state"]): MergeRecord => ({
  id: "m1",
  survivor: "a",
  absorbed: "b",
  state,
  by: "me",
  when: new Date().toISOString(),
  survivorType: "Person",
  absorbedType: "Person",
  survivorLabel: "John Smith",
  absorbedLabel: "Jon Smyth",
  survivorVersion: 4,
  absorbedVersion: 2,
  heads: 1,
  moved: 1,
  dropped: 0,
});

const undone: UnmergeResult = {
  merge: record("undone"),
  restored: 1,
  heads: 1,
  unmatched: [],
  madeSince: [
    { id: "f9", type: "Factoid", label: "Written since" },
    { id: "f8", type: "Factoid", label: "Also since" },
  ],
  fieldsRestored: true,
};

const editView = {
  id: "f9",
  type: "Factoid",
  label: "Written since",
  meta: { version: 7 },
  subject: { type: "Person", id: "a", label: "John Smith" },
  witnesses: [{ type: "Person", id: "c", label: "Kate" }],
};

function Toasts() {
  const toasts = useToasts();
  return (
    <ul>
      <For each={toasts?.toasts() ?? []}>
        {(toast) => (
          <li data-testid="toast" data-tone={toast.tone}>
            {toast.message}
          </li>
        )}
      </For>
    </ul>
  );
}

function show(
  put: (path: string, body: unknown, options?: unknown) => Promise<unknown>,
  migrated = false,
  result: UnmergeResult = undone,
  found: { id: string; type: string; label: string }[] = [],
) {
  let state: MergeRecord["state"] = "done";
  const api = {
    baseUrl: "/api",
    get: vi.fn(async (path: string) => {
      if (path === "/merges/m1") return record(state);
      if (path === "/merges/permissions") return { direct: true, large: false, limit: 1000 };
      if (path === "/Factoid/f9/edit") return structuredClone(editView);
      throw new Error(`not expected: GET ${path}`);
    }),
    post: vi.fn(async (path: string, body: { dryRun?: boolean; confirmMigrated?: boolean }) => {
      if (path === "/merges/m1/undo") {
        if (migrated && !body.dryRun && !body.confirmMigrated) {
          throw new ApiError(409, "The database was migrated since the merge: undo again to go on");
        }
        if (!body.dryRun) state = "undone";
        return result;
      }
      if (path === "/references") return { found };
      throw new Error(`not expected: POST ${path}`);
    }),
    put: vi.fn(put),
  } as unknown as ApiClient;
  const me = { username: "me", email: "m@example.org", fullName: null, admin: true } as User;
  const container = document.createElement("div");
  document.body.append(container);
  dispose = render(
    () => (
      <ComponentsProvider components={defaultComponents}>
        <SessionProvider user={() => me}>
          <LoginDialogProvider>
            <ModelsProvider definitions={definitions}>
              <ApiProvider client={api}>
                <ToastsProvider>
                  <NavExpandedProvider>
                    <ConsoleMountProvider>
                      <MergePage {...({ params: { merge: "m1" } } as unknown as Parameters<typeof MergePage>[0])} />
                    </ConsoleMountProvider>
                  </NavExpandedProvider>
                  <Toasts />
                </ToastsProvider>
              </ApiProvider>
            </ModelsProvider>
          </LoginDialogProvider>
        </SessionProvider>
      </ComponentsProvider>
    ),
    container,
  );
  return api;
}

const $ = (selector: string) => document.body.querySelector<HTMLElement>(selector);
const $$ = (selector: string) => [...document.body.querySelectorAll<HTMLElement>(selector)];

const undo = async () => {
  $('[data-testid="merge-undo-start"]')!.click();
  await settle();
  $('[data-testid="merge-undo-confirm"]')!.click();
  await settle();
};

test("before the undo what was written to the survivor since is listed, with nothing to move it by", async () => {
  show(async () => ({}));
  await settle();
  expect($$('[data-testid="merge-made-since-head"]')).toHaveLength(2);
  expect($('[data-testid="merge-move"]')).toBeNull();
});

test("once undone, each can be moved to the other: asked first, then its references to the survivor are the other's, saved at its version", async () => {
  const put = vi.fn(async () => ({ id: "f9", type: "Factoid", label: "Written since" }));
  const api = show(put);
  await settle();
  await undo();
  expect($('[data-testid="merge-undo-report"]')).not.toBeNull();
  const moves = $$('[data-testid="merge-move"]');
  expect(moves).toHaveLength(2);
  expect(moves[0]!.textContent).toBe("Move to the other");
  // (a part of the chip, which still leads to the document)
  expect(moves[0]!.closest('[data-testid="merge-made-since-head"]')!.querySelector("a")!.getAttribute("href")).toBe(
    "/Factoid/f9",
  );

  moves[0]!.click();
  await settle();
  const dialog = $('[data-testid="merge-move-dialog"]')!;
  // (it names the document, the survivor and the other)
  expect(dialog.textContent).toContain("Written since");
  expect(dialog.textContent).toContain("John Smith");
  expect(dialog.textContent).toContain("Jon Smyth");
  expect(put).not.toHaveBeenCalled();

  $('[data-testid="merge-move-confirm"]')!.click();
  await settle();
  expect(api.get).toHaveBeenCalledWith("/Factoid/f9/edit");
  expect(put).toHaveBeenCalledTimes(1);
  const [path, body, options] = put.mock.calls[0] as unknown as [string, Record<string, unknown>, { headers: Record<string, string> }];
  expect(path).toBe("/Factoid/f9");
  expect(options.headers["If-Match"]).toBe('"7"');
  expect(body.subject).toEqual({ type: "Person", id: "b", label: "Jon Smyth" });
  expect(body.witnesses).toEqual([{ type: "Person", id: "c", label: "Kate" }]);
  expect($('[data-testid="merge-move-dialog"]')).toBeNull();
  // (moved: said so, and not offered again; the other still is)
  const heads = $$('[data-testid="merge-made-since-head"]');
  expect(heads[0]!.querySelector('[data-testid="merge-moved"]')!.textContent).toBe("moved to the other");
  expect(heads[0]!.querySelector('[data-testid="merge-move"]')).toBeNull();
  expect(heads[1]!.querySelector('[data-testid="merge-move"]')).not.toBeNull();
  expect($$('[data-testid="toast"]').map((toast) => toast.textContent)).toContain("Moved");
});

test("a move refused because the document was saved meanwhile is said in a red toast, and it can be tried again", async () => {
  const { ApiError } = await import("@pangloss/interface-core");
  show(async () => {
    throw new ApiError(412, "changed");
  });
  await settle();
  await undo();
  $$('[data-testid="merge-move"]')[0]!.click();
  await settle();
  $('[data-testid="merge-move-confirm"]')!.click();
  await settle();
  const toast = $$('[data-testid="toast"]').find((each) => each.dataset.tone === "error")!;
  expect(toast.textContent).toBe("Not moved: it was changed meanwhile. Try again.");
  expect($('[data-testid="merge-move-dialog"]')).toBeNull();
  expect($$('[data-testid="merge-move"]')).toHaveLength(2);
});

test("an undo refused as the database was migrated since says that what can go back is listed on this page, with no link away", async () => {
  show(async () => ({}), true);
  await settle();
  await undo();
  const notice = $('[data-testid="merge-undo-migrated"]')!;
  expect(notice.textContent).toContain("is listed on the page.");
  expect($('[data-testid="merge-undo-migrated-open"]')).toBeNull();
  // (the list it means is on the page, under the dialog)
  expect($('[data-testid="merge-undo-screen"]')).not.toBeNull();
});

// (as `pangloss_cypher.merge` answers an undo that cannot put everything back: a document since deleted, one whose
// holder is gone altogether, one changed since; and a survivor changed since the merge, whose fields stay as they are)
const partly: UnmergeResult = {
  ...undone,
  restored: 3,
  heads: 2,
  madeSince: [],
  unmatched: [
    { reason: "deleted", source: "s1", sourceType: "Factoid", head: "f3", field: "said_by" },
    { reason: "gone", source: "s2", sourceType: "Factoid", head: "f4", field: "about" },
    { reason: "changed", source: "s3", sourceType: "Factoid", head: "f5", field: "witnesses" },
  ],
  fieldsRestored: false,
  draft: { label: "Jon Smyth of Leith", born: "1580" },
  draftType: "Person",
  draftReason: null,
};

test("before an undo, what cannot be put back is listed, each by its document where it is still there, and why", async () => {
  show(async () => ({}), false, partly, [
    { id: "f3", type: "Factoid", label: "A sale" },
    { id: "f5", type: "Factoid", label: "A hearing" },
  ]);
  await settle();
  expect($('[data-testid="merge-undo-restored"]')!.textContent).toBe("3 references go back, in 2 documents and entities.");
  expect(document.body.textContent).toContain("Cannot be put back (3)");
  const rows = $$('[data-testid="merge-undo-unmatched"] li');
  expect(rows).toHaveLength(3);
  expect(rows[0]!.querySelector("a")!.getAttribute("href")).toBe("/Factoid/f3");
  expect(rows[0]!.textContent).toContain("A sale");
  expect(rows[0]!.textContent).toContain("said by: deleted since");
  // (a document no longer there: said by its class)
  expect(rows[1]!.querySelector("a")).toBeNull();
  expect(rows[1]!.textContent).toContain("Factoid");
  expect(rows[1]!.textContent).toContain("about: no longer there");
  expect(rows[2]!.textContent).toContain("witnesses: changed since, and no longer refers to the survivor there");
});

test("an undo that cannot put the survivor's fields back shows what they were, to put back by hand", async () => {
  show(async () => ({}), false, partly);
  await settle();
  expect($('[data-testid="merge-undo-fields"]')).toBeNull();
  expect($('[data-testid="merge-undo-draft"]')!.textContent).toBe(
    "The survivor has changed since the merge. What they were before the merge, to put back by hand where it is wanted:",
  );
  const shown = $('[data-testid="merge-undo-draft"]')!.nextElementSibling!.textContent!;
  expect(shown).toContain("Jon Smyth of Leith");
  expect(shown).toContain("1580");
});

test("the chips of what cannot be put back are a help: when they cannot be read, each is still listed, by its class", async () => {
  const api = show(async () => ({}), false, partly);
  const post = api.post as ReturnType<typeof vi.fn>;
  const before = post.getMockImplementation()! as (path: string, body: unknown) => Promise<unknown>;
  post.mockImplementation(async (path: string, body: unknown) => {
    if (path === "/references") throw new Error("unreachable");
    return before(path, body);
  });
  await settle();
  const rows = $$('[data-testid="merge-undo-unmatched"] li');
  expect(rows).toHaveLength(3);
  expect(rows.every((row) => row.querySelector("a") === null)).toBe(true);
  expect(rows[0]!.textContent).toContain("said by: deleted since");
});
