import { describe, expect, it } from "vitest";
import type { ModelDefinition } from "@pangloss/interface-core";
import { citingStatement, expectationsPath, expectedBy, HOW_DEFEATED, HOW_DEFEATED_WORDS, HOW_EXPECTED, stepOf } from "./expectations";

const model = (extras?: Record<string, unknown>) => ({ name: "MemberOf", kind: "Document", fields: [], extras }) as unknown as ModelDefinition;

describe("the classes of expectation a statement may be cited by", () => {
  it("are what the server tells of its class, and none where it tells nothing", () => {
    expect(expectedBy(model({ expectedBy: ["NegativeExpectation"] }))).toEqual(["NegativeExpectation"]);
    expect(expectedBy(model({ compared: true }))).toEqual([]);
    expect(expectedBy(model())).toEqual([]);
    expect(expectedBy(undefined)).toEqual([]);
    expect(expectedBy(model({ expectedBy: "NegativeExpectation" }))).toEqual([]);
  });
});

describe("the five steps", () => {
  it("are in order, least first, and each of the three ways of failing has its words", () => {
    expect(HOW_EXPECTED).toEqual(["impossible", "unlikely", "possible", "likely", "expected"]);
    expect(HOW_EXPECTED.map(stepOf)).toEqual([1, 2, 3, 4, 5]);
    expect(stepOf("unknown")).toBe(0);
    expect(Object.keys(HOW_DEFEATED_WORDS).sort()).toEqual([...HOW_DEFEATED].sort());
  });
});

describe("the route and the form", () => {
  it("asks by the statement's own class and id", () => {
    expect(expectationsPath("MemberOf", "a b")).toBe("/expectations/MemberOf/a%20b");
  });

  it("starts a new expectation citing the statement, in the head it is in", () => {
    const path = [
      { kind: "document", type: "Factoid", id: "f1", field: "statements" },
      { kind: "space", type: "Negative", id: "n1", field: "contents" },
    ];
    expect(citingStatement({ id: "s1", type: "MemberOf", label: "Grimoald in the army", path })).toEqual({
      statement: {
        type: "PGCitation",
        targetId: "s1",
        targetType: "MemberOf",
        targetLabel: "Grimoald in the army",
        targetHeadId: "f1",
        targetHeadType: "Factoid",
        targetState: "there",
      },
    });
    // (a statement that is a head itself)
    expect(citingStatement({ id: "s2", type: "Order", label: null, path: [] }).statement).toMatchObject({
      targetHeadId: "s2",
      targetHeadType: "Order",
      targetLabel: "",
    });
  });
});
