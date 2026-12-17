import type { ModelDefinitions } from "@pangloss/interface-core";
import { describe, expect, it } from "vitest";
import type { MergeRecord } from "./api";
import { mergeOfEntry, moveReferences } from "./undo";

const definitions = {
  models: {
    Person: { name: "Person", kind: "Entity", fields: [] },
    Poet: { name: "Poet", kind: "Entity", fields: [] },
    Factoid: { name: "Factoid", kind: "Document", fields: [] },
    Naming: { name: "Naming", kind: "ReifiedRelation", fields: [] },
  },
  enums: {},
} as unknown as ModelDefinitions;

describe("moveReferences", () => {
  const factoid = {
    type: "Factoid",
    id: "f1",
    label: "A factoid",
    meta: { version: 3, note: { type: "Person", id: "a" } },
    subject: { type: "Person", id: "a", label: "John Smith", mergedInto: null },
    others: [
      { type: "Person", id: "c", label: "Kate" },
      { type: "Person", id: "a", label: "John Smith", certainty: 0.5 },
    ],
    namings: [{ type: "Naming", id: "n1", target: [{ type: "Person", id: "a", label: "John Smith" }] }],
  };
  const b = { type: "Poet", id: "b", label: "Jon Smyth" };

  it("makes every reference to the survivor one to the entity absorbed, at any depth, keeping its edge's properties", () => {
    const { value, moved } = moveReferences(definitions, factoid, "a", b);
    expect(moved).toBe(3);
    expect(value.subject).toEqual({ type: "Poet", id: "b", label: "Jon Smyth" });
    expect(value.others).toEqual([
      { type: "Person", id: "c", label: "Kate" },
      { type: "Poet", id: "b", label: "Jon Smyth", certainty: 0.5 },
    ]);
    expect((value.namings as { target: unknown[] }[])[0]!.target).toEqual([{ type: "Poet", id: "b", label: "Jon Smyth" }]);
  });

  it("leaves meta, and the item itself, alone, and does not change what it was given", () => {
    const { value } = moveReferences(definitions, factoid, "a", b);
    expect(value.meta).toBe(factoid.meta);
    expect(factoid.subject.id).toBe("a");
    // (an entity is not a reference to itself)
    const person = { type: "Person", id: "a", label: "John Smith", knows: [{ type: "Person", id: "a", label: "x" }] };
    const moved = moveReferences(definitions, person, "a", b);
    expect(moved.value.id).toBe("a");
    expect(moved.moved).toBe(1);
  });

  it("changes nothing that is not an entity, nor what names another", () => {
    const part = { type: "Factoid", id: "f2", parts: [{ type: "Factoid", id: "a" }, { type: "Unknown", id: "a" }] };
    expect(moveReferences(definitions, part, "a", b).moved).toBe(0);
    expect(moveReferences(definitions, factoid, "zzz", b).moved).toBe(0);
  });
});

describe("mergeOfEntry", () => {
  const merge = (changes: Partial<MergeRecord> = {}): MergeRecord => ({
    id: "m1",
    survivor: "a",
    absorbed: "b",
    state: "done",
    survivorVersion: 4,
    absorbedVersion: 2,
    heads: 1,
    moved: 1,
    dropped: 0,
    ...changes,
  });
  const entry = (seq: number, version: number, op: string) => ({ seq, version, op });

  it("of the survivor: the update the merge wrote, at its version after the merge", () => {
    const entries = [entry(1, 1, "create"), entry(2, 3, "update"), entry(3, 4, "update")];
    expect(mergeOfEntry([merge()], "a", entries[2]!, entries)?.id).toBe("m1");
    expect(mergeOfEntry([merge()], "a", entries[1]!, entries)).toBeUndefined();
  });

  it("of the entity absorbed: its last record of a merge, at the version it had", () => {
    const entries = [entry(1, 2, "create"), entry(2, 2, "merge"), entry(3, 2, "unmerge"), entry(4, 2, "merge")];
    expect(mergeOfEntry([merge()], "b", entries[3]!, entries)?.id).toBe("m1");
    // (the merge brought back is not the one that stands)
    expect(mergeOfEntry([merge()], "b", entries[1]!, entries)).toBeUndefined();
  });

  it("nothing of a merge that does not stand, nor of another entity's, nor of another kind of entry", () => {
    const entries = [entry(1, 4, "update")];
    expect(mergeOfEntry([merge({ state: "undone" })], "a", entries[0]!, entries)).toBeUndefined();
    expect(mergeOfEntry([merge({ state: "proposed" })], "a", entries[0]!, entries)).toBeUndefined();
    expect(mergeOfEntry([merge()], "c", entries[0]!, entries)).toBeUndefined();
    const restored = [entry(1, 4, "restore")];
    expect(mergeOfEntry([merge()], "a", restored[0]!, restored)).toBeUndefined();
    // (a merge not finished stands, and is undone as one that is)
    expect(mergeOfEntry([merge({ state: "running" })], "a", entries[0]!, entries)?.id).toBe("m1");
  });
});
