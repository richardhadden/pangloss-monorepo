// @vitest-environment happy-dom
import {
  ApiError,
  ApiProvider,
  ComponentsProvider,
  defaultComponents,
  ModelsProvider,
  SessionProvider,
  ToastsProvider,
} from "@pangloss/interface-core";
import type { ApiClient, ModelDefinition, ModelDefinitions, User } from "@pangloss/interface-core";
import { render } from "@solidjs/web";
import { flush, For, Loading } from "solid-js";
import { afterEach, expect, test, vi } from "vitest";
import type { MergeRecord } from "../api";
import HistoryMergeEntry from "./HistoryMergeEntry";
import type { HistoryEntryProps } from "./HistoryMergeEntry";

// Under the entries of an entity's history (history's place `historyEntry`), drawn as the panel draws its parts: one
// for each entry, sharing their reads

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

const person = { name: "Person", kind: "Entity", fields: [], incoming: [] } as unknown as ModelDefinition;
const factoid = { name: "Factoid", kind: "Document", fields: [], incoming: [] } as unknown as ModelDefinition;
const definitions = { models: { Person: person, Factoid: factoid }, enums: {} } as unknown as ModelDefinitions;

const merge = (changes: Partial<MergeRecord> = {}): MergeRecord => ({
  id: "m1",
  survivor: "a",
  absorbed: "b",
  state: "done",
  by: "ann",
  survivorType: "Person",
  absorbedType: "Person",
  survivorLabel: "John Smith",
  absorbedLabel: "Jon Smyth",
  survivorVersion: 3,
  absorbedVersion: 1,
  heads: 1,
  moved: 2,
  dropped: 0,
  ...changes,
});

const ENTRIES = [
  { seq: 1, version: 1, op: "create" },
  { seq: 2, version: 2, op: "update" },
  { seq: 3, version: 3, op: "update" },
];

function show(
  options: {
    model?: ModelDefinition;
    id?: string;
    merges?: MergeRecord[];
    direct?: boolean;
    user?: string;
    entries?: typeof ENTRIES;
    migrated?: boolean;
  } = {},
) {
  const api = {
    baseUrl: "/api",
    get: vi.fn(async (path: string) => {
      if (path === `/Person/${options.id ?? "a"}/merges`) return { merges: options.merges ?? [merge()] };
      if (path === "/merges/permissions") return { direct: options.direct ?? true, large: false, limit: 1000 };
      throw new Error(`not expected: GET ${path}`);
    }),
    post: vi.fn(async (path: string, body: { dryRun?: boolean; confirmMigrated?: boolean }) => {
      if (path === "/merges/m1/undo") {
        // (as the API refuses an undo of a merge the database was migrated since, until it is asked again)
        if (options.migrated && !body.dryRun && !body.confirmMigrated) {
          throw new ApiError(409, "The database was migrated since the merge: undo again to go on");
        }
        return { merge: merge({ state: body.dryRun ? "done" : "undone" }), restored: 2, heads: 1, unmatched: [], madeSince: [], fieldsRestored: true };
      }
      throw new Error(`not expected: POST ${path}`);
    }),
  } as unknown as ApiClient;
  const changed = vi.fn();
  // (as the panel shares reads among its entries)
  const reads = new Map<string, Promise<unknown>>();
  const shared = <T,>(key: string, read: () => Promise<T>): Promise<T> => {
    if (!reads.has(key)) reads.set(key, read());
    return reads.get(key) as Promise<T>;
  };
  const entries = options.entries ?? ENTRIES;
  const me = { username: options.user ?? "me", email: "m@example.org", fullName: null, admin: true } as User;
  const container = document.createElement("div");
  document.body.append(container);
  dispose = render(
    () => (
      <ComponentsProvider components={defaultComponents}>
        <SessionProvider user={() => me}>
          <ModelsProvider definitions={definitions}>
            <ApiProvider client={api}>
              <ToastsProvider>
                <ol>
                  <For each={[...entries].reverse()}>
                    {(entry) => (
                      <li data-version={entry.version}>
                        <Loading fallback={null}>
                          <HistoryMergeEntry
                            {...({
                              type: options.model === factoid ? "Factoid" : "Person",
                              id: options.id ?? "a",
                              model: options.model ?? person,
                              record: entry,
                              records: entries,
                              shared,
                              onChanged: changed,
                            } satisfies HistoryEntryProps)}
                          />
                        </Loading>
                      </li>
                    )}
                  </For>
                </ol>
              </ToastsProvider>
            </ApiProvider>
          </ModelsProvider>
        </SessionProvider>
      </ComponentsProvider>
    ),
    container,
  );
  return { api, changed };
}

const $ = (selector: string) => document.body.querySelector<HTMLElement>(selector);
const $$ = (selector: string) => [...document.body.querySelectorAll<HTMLElement>(selector)];

test("under the survivor's entry the merge wrote: the entity absorbed, the merge's page, and Undo; the reads made once", async () => {
  const { api } = show();
  await settle();
  const entries = $$('[data-testid="history-merge-entry"]');
  expect(entries).toHaveLength(1);
  expect(entries[0]!.closest("li")!.dataset.version).toBe("3");
  expect(entries[0]!.textContent).toContain("Jon Smyth");
  expect(entries[0]!.textContent).toContain("was merged into this");
  expect($('[data-testid="history-merge-open"]')!.getAttribute("href")).toBe("/merges/m1");
  expect($('[data-testid="history-merge-undo"]')!.textContent).toBe("Undo the merge");
  // (one read of the merges and one of what the user may do, for the three entries)
  expect((api.get as ReturnType<typeof vi.fn>).mock.calls.map(([path]) => path).sort()).toEqual([
    "/Person/a/merges",
    "/merges/permissions",
  ]);
});

test("Undo asks first, naming the two and what it would do, then undoes it and says the item changed", async () => {
  const { api, changed } = show();
  await settle();
  $('[data-testid="history-merge-undo"]')!.click();
  await settle();
  const dialog = $('[data-testid="merge-undo-dialog"]')!;
  expect(dialog.textContent).toContain("Jon Smyth");
  expect(dialog.textContent).toContain("John Smith");
  // (what it would do, from a dry run: nothing undone yet)
  expect($('[data-testid="merge-undo-dialog-counts"]')!.textContent).toContain("2 references go back to it");
  expect(api.post).toHaveBeenCalledWith("/merges/m1/undo", { dryRun: true, confirmMigrated: true });
  expect(changed).not.toHaveBeenCalled();

  $('[data-testid="merge-undo-confirm"]')!.click();
  await settle();
  expect(api.post).toHaveBeenCalledWith("/merges/m1/undo", { confirmMigrated: false });
  expect(changed).toHaveBeenCalledTimes(1);
  expect($('[data-testid="merge-undo-dialog"]')).toBeNull();
});

test("who may not undo alone has the merge's page, where it is proposed, and no Undo", async () => {
  show({ direct: false });
  await settle();
  expect($('[data-testid="history-merge-entry"]')).not.toBeNull();
  expect($('[data-testid="history-merge-undo"]')).toBeNull();
  dispose?.();
  document.body.innerHTML = "";
  // (but anyone else may undo one that someone proposed undoing)
  show({ direct: false, merges: [merge({ undoProposedBy: "bob" })] });
  await settle();
  expect($('[data-testid="history-merge-undo"]')).not.toBeNull();
});

test("under the absorbed entity's record of the merge: the survivor it was merged into", async () => {
  show({
    id: "b",
    merges: [merge()],
    entries: [
      { seq: 1, version: 1, op: "create" },
      { seq: 2, version: 1, op: "merge" },
    ],
  });
  await settle();
  const entry = $('[data-testid="history-merge-entry"]')!;
  expect(entry.closest("li")!.dataset.version).toBe("1");
  expect(entry.closest("li")!.previousElementSibling).toBeNull();
  expect(entry.textContent).toContain("Merged into");
  expect(entry.textContent).toContain("John Smith");
});

test("nothing for a merge undone, nor for a document, whose merges are not asked", async () => {
  show({ merges: [merge({ state: "undone" })] });
  await settle();
  expect($('[data-testid="history-merge-entry"]')).toBeNull();
  dispose?.();
  document.body.innerHTML = "";
  const { api } = show({ model: factoid });
  await settle();
  expect($('[data-testid="history-merge-entry"]')).toBeNull();
  expect(api.get).not.toHaveBeenCalled();
});

test("an undo refused as the database was migrated since points to the merge's page, which lists what can go back, not to a list not on view", async () => {
  const { api, changed } = show({ migrated: true });
  await settle();
  $('[data-testid="history-merge-undo"]')!.click();
  await settle();
  $('[data-testid="merge-undo-confirm"]')!.click();
  await settle();
  const notice = $('[data-testid="merge-undo-migrated"]')!;
  expect(notice.textContent).toContain("listed on the merge's page");
  expect(notice.textContent).not.toContain("listed on the page.");
  expect($('[data-testid="merge-undo-migrated-open"]')!.getAttribute("href")).toBe("/merges/m1");
  expect(changed).not.toHaveBeenCalled();
  // (asked again, it is undone)
  $('[data-testid="merge-undo-confirm"]')!.click();
  await settle();
  expect(api.post).toHaveBeenLastCalledWith("/merges/m1/undo", { confirmMigrated: true });
  expect(changed).toHaveBeenCalledTimes(1);
});
