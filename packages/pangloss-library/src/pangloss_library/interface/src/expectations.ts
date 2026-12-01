import { DEGREE_STEPS } from "@pangloss/interface-core";
import type { ApiClient, DegreeStep, ModelDefinition, WalkEntry } from "@pangloss/interface-core";

// What `GET /api/expectations/{type}/{ref}` sends (pangloss_library/expectations.py, `Expectations.as_json`;
// implementation_docs/expectations.md, "The route"), and what the section "How expected was it?" works out of it

/** The five steps, least first (`expectations.HOW_EXPECTED`): the steps of a degree, as a space's, an ordinal scale
 *  with no "unknown" */
export const HOW_EXPECTED = DEGREE_STEPS;
export type HowExpected = DegreeStep;

/** How the expectation failed, by the reason the source gives (`expectations.HOW_DEFEATED`) */
export const HOW_DEFEATED = ["ground_failed", "exception", "not_said"] as const;
export type HowDefeated = (typeof HOW_DEFEATED)[number];

/** A statement an expectation cites, as the reader sees it now */
export interface Cited {
  id: string;
  type: string;
  /** Null where it is `hidden` */
  label: string | null;
  path: WalkEntry[];
  /** `there`; `hidden`: in a document the reader may not see; `removed`: no longer there */
  state: "there" | "hidden" | "removed";
  changedSinceCited: boolean;
}

/** Who made an expectation (`meta.createdBy`) */
export interface Creator {
  username: string;
  kind: string;
  version: string | null;
  date: string | null;
}

export interface Expectation {
  id: string;
  type: string;
  label: string | null;
  howExpected: HowExpected;
  howDefeated: HowDefeated;
  note: string;
  statement: Cited;
  grounds: Cited[];
  /** The statement, or a ground, changed since it was cited */
  changedSinceCited: boolean;
  /** What the proposers give now is not what they gave when it was judged */
  newEvidence: boolean;
  createdBy: Creator[];
  createdWhen: string | null;
}

/** Why a proposal says what it says (`expectations.Reason`): an entity the statement names, and the statement that
 *  rules it out (`ground`) by its rule, or that the entity is of a class the project marks as fictional */
export interface Reason {
  entity: { id: string; type: string; label: string | null };
  when: "before" | "after" | "during" | "fictional";
  ground: string | null;
  /** Under every reading, and the entity no alternative */
  certain: boolean;
  /** Under every reading of the dates */
  datesCertain: boolean;
  /** The entity is only one of several alternatives of an identification, on either side */
  oneOf: boolean;
}

/** What the proposers give of the statement now (the guard of feasibility, `feasibility.py`) */
export interface Proposal {
  howExpected: HowExpected;
  /** What it rests on, as the reader sees it */
  grounds: Cited[];
  reasons: Reason[];
}

export interface Expectations {
  statement: { id: string; type: string; label: string | null; path: WalkEntry[] };
  /** The classes of expectation that may cite the statement: what "+" makes */
  classes: string[];
  /** Whether one may be written of it: its path denies or prescribes it (one that is asserted is refused) */
  expectable: boolean;
  /** Newest first */
  expectations: Expectation[];
  /** What is proposed of it now, or null (asked only where it may be judged, or has been) */
  proposal?: Proposal | null;
}

/** The classes of expectation that may cite a statement of this class (`extras.expectedBy`, from
 *  `expectations.definition_extras`): none, and the section asks nothing */
export const expectedBy = (model: ModelDefinition | undefined): string[] => {
  const found = model?.extras?.expectedBy;
  return Array.isArray(found) ? found.filter((name): name is string => typeof name === "string") : [];
};

/** The route of a statement's expectations, by its own class (it may be a document nested in another) */
export const expectationsPath = (type: string, id: string) =>
  `/expectations/${encodeURIComponent(type)}/${encodeURIComponent(id)}`;

// (the client's base is `/api`)
export const getExpectations = (api: ApiClient, type: string, id: string): Promise<Expectations> =>
  api.get(expectationsPath(type, id));

/** The place of a step on the scale, 1 (impossible) to 5 (expected); 0 for what is no step */
export const stepOf = (how: string): number => HOW_EXPECTED.indexOf(how as DegreeStep) + 1;

/** The page of an item */
export const itemHref = (item: { type: string; id: string }) =>
  `/${encodeURIComponent(item.type)}/${encodeURIComponent(item.id)}`;

/** A citation of a statement, as the form's own picker makes it, so that it is shown as a chip and sent as it is */
export const citationOf = (statement: { id: string; type: string; label: string | null; path: WalkEntry[] }) => {
  // (the head it is in: the first entry of its path, or itself where it is a head)
  const head = statement.path[0];
  return {
    type: "PGCitation",
    targetId: statement.id,
    targetType: statement.type,
    targetLabel: statement.label ?? "",
    targetHeadId: head?.id ?? statement.id,
    targetHeadType: head?.type ?? statement.type,
    targetState: "there",
  };
};

/** What the form of a new expectation starts with: its `statement` citing the statement of the page */
export const citingStatement = (statement: Expectations["statement"]) => ({ statement: citationOf(statement) });

/** What the form of a new expectation starts with, taking what is proposed: the statement, the step proposed, and
 *  its grounds that the reader sees (one hidden or gone cannot be cited from here) */
export const takingProposal = (statement: Expectations["statement"], proposal: Proposal) => ({
  ...citingStatement(statement),
  howExpected: proposal.howExpected,
  grounds: proposal.grounds.filter((ground) => ground.state === "there").map(citationOf),
});

const FICTIONAL_WORDS: [string, string] = [
  "expectation_reason_fictional",
  "is of a kind the project marks as fictional",
];

const ONE_OF_WORDS: [string, string] = [
  "expectation_reason_one_of",
  "if it is the one meant: it is one of several it may be",
];

const RULE_WORDS: Record<"before" | "after" | "during", [string, string]> = {
  before: ["expectation_reason_before", "nothing before"],
  after: ["expectation_reason_after", "nothing after"],
  during: ["expectation_reason_during", "nothing during"],
};

const CERTAIN_WORDS: Record<"before" | "after" | "during", [string, string]> = {
  before: ["expectation_reason_certain_before", "this is earlier, by every reading of the dates"],
  after: ["expectation_reason_certain_after", "this is later, by every reading of the dates"],
  during: ["expectation_reason_certain_during", "this falls within it, by every reading of the dates"],
};

const SOME_WORDS: Record<"before" | "after" | "during", [string, string]> = {
  before: ["expectation_reason_some_before", "this may be earlier, by some readings of the dates"],
  after: ["expectation_reason_some_after", "this may be later, by some readings of the dates"],
  during: ["expectation_reason_some_during", "this may fall within it, by some readings of the dates"],
};

/** The words of each way of failing, as slots with their English (a step's are core's, `useDegreeName`) */
export const HOW_DEFEATED_WORDS: Record<HowDefeated, [string, string]> = {
  ground_failed: ["expectation_ground_failed", "What it rested on did not hold"],
  exception: ["expectation_exception", "It held, and this was the exception"],
  not_said: ["expectation_not_said", "No reason given"],
};

/** The words of a reason, as slots with their English: what the ground rules out of the entity, and how sure that
 *  is (null: nothing more to say). Shown as "[entity] nothing after [ground]: this is later, by every reading of the
 *  dates"; "[entity] is of a kind the project marks as fictional" */
export const reasonWords = (reason: Reason): { rule: [string, string]; how: [string, string] | null } => {
  const rule = reason.when === "fictional" ? FICTIONAL_WORDS : RULE_WORDS[reason.when];
  if (reason.oneOf) return { rule, how: ONE_OF_WORDS };
  if (reason.when === "fictional") return { rule, how: null };
  return { rule, how: reason.datesCertain ? CERTAIN_WORDS[reason.when] : SOME_WORDS[reason.when] };
};
