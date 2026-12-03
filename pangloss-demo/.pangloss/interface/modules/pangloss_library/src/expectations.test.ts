import { describe, expect, it } from "vitest";
import type { ModelDefinition, ModelDefinitions } from "@pangloss/interface-core";
import {
  absencesPath,
  citingStatement,
  denialsPath,
  expectationsPath,
  expectedBy,
  factClassName,
  HOW_DEFEATED,
  HOW_DEFEATED_WORDS,
  HOW_EXPECTED,
  hasExpectations,
  isExpectation,
  isGuards,
  reasonWords,
  ruleWords,
  stepOf,
  takingProposal,
} from "./expectations";
import type { Reason } from "./expectations";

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

describe("a proposal", () => {
  const path = [
    { kind: "document", type: "Factoid", id: "f1", field: "statements" },
    { kind: "space", type: "Negative", id: "n1", field: "contents" },
  ];
  const statement = { id: "s1", type: "Activity", label: "Hadrian at the coronation", path };
  const ground = (id: string, state: "there" | "hidden" | "removed" = "there") => ({
    id,
    type: "Death",
    label: state === "there" ? `Death ${id}` : null,
    path: state === "there" ? [{ kind: "document", type: "Factoid", id: `${id}-f`, field: "statements" }] : [],
    state,
    changedSinceCited: false,
  });

  it("is taken into the form: the statement, the step and the grounds the reader sees", () => {
    const taken = takingProposal(statement, {
      howExpected: "impossible",
      grounds: [ground("d1"), ground("d2", "hidden")],
      reasons: [],
    });
    expect(taken.statement.targetId).toBe("s1");
    expect(taken.howExpected).toBe("impossible");
    expect(taken.grounds).toEqual([
      {
        type: "PGCitation",
        targetId: "d1",
        targetType: "Death",
        targetLabel: "Death d1",
        targetHeadId: "d1-f",
        targetHeadType: "Factoid",
        targetState: "there",
      },
    ]);
  });

  it("says each reason in words: the rule, and how sure it is", () => {
    const reason = (changes: Partial<Reason>): Reason => ({
      entity: { id: "e1", type: "Person", label: "Hadrian I" },
      when: "after",
      ground: "d1",
      certain: true,
      datesCertain: true,
      oneOf: false,
      ...changes,
    });
    expect(reasonWords(reason({}))).toEqual({
      rule: ["expectation_reason_after", "nothing after"],
      how: ["expectation_reason_certain_after", "this is later, by every reading of the dates"],
    });
    expect(reasonWords(reason({ when: "before", certain: false, datesCertain: false })).how?.[1]).toBe(
      "this may be earlier, by some readings of the dates",
    );
    expect(reasonWords(reason({ when: "during" })).rule[1]).toBe("nothing during");
    expect(reasonWords(reason({ certain: false, oneOf: true })).how?.[0]).toBe("expectation_reason_one_of");
    expect(reasonWords(reason({ when: "fictional", ground: null }))).toEqual({
      rule: ["expectation_reason_fictional", "is of a kind the project marks as fictional"],
      how: null,
    });
  });

  it("of a rule, is taken into the form with how it failed where something defeats it", () => {
    const taken = takingProposal(statement, {
      howExpected: "expected",
      grounds: [ground("m1")],
      reasons: [],
      howDefeated: "exception",
      defeaters: [ground("ill")],
    });
    expect(taken.howExpected).toBe("expected");
    expect(taken).toMatchObject({ howDefeated: "exception" });
    expect(taken.grounds.map((g) => g.targetId)).toEqual(["m1"]);
    expect("howDefeated" in takingProposal(statement, { howExpected: "likely", grounds: [], reasons: [] })).toBe(false);
  });

  it("of a rule, says what defeats it, which way authority runs, and how sure the dates are", () => {
    const reason = (changes: Partial<Reason>): Reason => ({
      entity: { id: "e1", type: "Person", label: "Ann" },
      when: "expects",
      ground: "m1",
      certain: true,
      datesCertain: true,
      oneOf: false,
      factClass: "ExpectedWith",
      other: { id: "g1", type: "Group", label: "The army" },
      direction: null,
      undated: false,
      ...changes,
    });
    expect(isGuards(reason({}))).toBe(false);
    expect(isGuards(reason({ when: "after" }))).toBe(true);
    expect(ruleWords(reason({}))).toEqual({ what: null, how: null });
    expect(ruleWords(reason({ certain: false, datesCertain: false })).how?.[1]).toBe("uncertain: the dates may not overlap");
    expect(ruleWords(reason({ certain: false, datesCertain: false, undated: true })).how?.[1]).toBe(
      "uncertain: the date of this is not known",
    );
    expect(ruleWords(reason({ when: "defeated_by" })).what?.[1]).toBe("defeated by");
    expect(ruleWords(reason({ when: "authority", direction: "over" })).what?.[1]).toBe(
      "ordered by someone with authority over the addressee",
    );
    expect(ruleWords(reason({ when: "authority", direction: "under" })).what?.[1]).toBe(
      "ordered to someone with authority over the one who ordered",
    );
    expect(ruleWords(reason({ when: "authority", direction: "contested" })).what?.[0]).toBe(
      "expectation_reason_authority_contested",
    );
    expect(factClassName((name) => name, "ExpectedWith")).toBe("Expected with");
    expect(factClassName((name) => (name === "ExpectedWith" ? "Erwartet bei" : name), "ExpectedWith")).toBe("Erwartet bei");
  });
});

describe("whether a project has expectations, and the routes seen from an entity and a document", () => {
  it("is whether some class is one of expectation", () => {
    const definitions = (models: Record<string, ModelDefinition>) => ({ models, enums: {} }) as unknown as ModelDefinitions;
    expect(hasExpectations(definitions({ MemberOf: model({ expectedBy: ["NegativeExpectation"] }) }))).toBe(false);
    expect(hasExpectations(definitions({ MemberOf: model(), NegativeExpectation: model({ expectation: true }) }))).toBe(true);
    expect(isExpectation(model({ expectation: true }))).toBe(true);
    expect(isExpectation(model())).toBe(false);
    expect(isExpectation(undefined)).toBe(false);
  });

  it("are paths of their own, not below a statement's expectations", () => {
    expect(absencesPath("p 1")).toBe("/absences/p%201");
    expect(denialsPath("f1")).toBe("/impossible-denials/f1");
  });
});
