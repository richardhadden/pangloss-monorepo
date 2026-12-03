import { DEGREE_STEPS } from "@pangloss/interface-core";
import type { ApiClient, DegreeStep, ModelDefinition, ModelDefinitions, WalkEntry } from "@pangloss/interface-core";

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

/** What a reason says (`expectations.Reason.when`): the guard's rules (what rules the statement out, or a fictional
 *  entity), a fact of a rule of expectation (`expects`), a statement that defeats one (`defeated_by`), or a fact of
 *  authority between who gave an order and whom it was given to (`authority`) */
export type ReasonKind = "before" | "after" | "during" | "fictional" | "expects" | "defeated_by" | "authority";

/** Why a proposal says what it says (`expectations.Reason`). Of the guard: an entity the statement names, and the
 *  statement that rules it out (`ground`) by its rule, or that the entity is of a class the project marks as
 *  fictional. Of the rules (`rules.py`): a derived fact of the class `factClass` between `entity` and `other`, and
 *  `ground`, a statement of one of its justifications; or a statement (`ground`) that defeats it, naming `entity` */
export interface Reason {
  entity: { id: string; type: string; label: string | null };
  when: ReasonKind;
  ground: string | null;
  /** Under every reading, and the entity no alternative (of a rule's: the dates overlap under every reading) */
  certain: boolean;
  /** Under every reading of the dates */
  datesCertain: boolean;
  /** The entity is only one of several alternatives of an identification, on either side */
  oneOf: boolean;
  /** Of a rule's reason: the class of the derived fact */
  factClass?: string | null;
  /** Of a rule's fact: its other end (the object) */
  other?: { id: string; type: string; label: string | null } | null;
  /** Of authority: the one who gave the order over the one it was given to (`over`), the other way (`under`), or
   *  both (`contested`) */
  direction?: "over" | "under" | "contested" | null;
  /** The statement asked about has no date: none was compared */
  undated?: boolean;
}

/** What the proposers give of the statement now (the guard of feasibility, `feasibility.py`; the project's rules,
 *  `rules.py`) */
export interface Proposal {
  howExpected: HowExpected;
  /** What it rests on, as the reader sees it */
  grounds: Cited[];
  reasons: Reason[];
  /** How the expectation failed, where the data says (a rule's, and a statement that defeats it: `exception`) */
  howDefeated?: HowDefeated | null;
  /** The statements its reasons say defeat it, as the reader sees them (not what it rests on) */
  defeaters?: Cited[];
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
  // (how it failed, where the data says: a rule held, and a statement defeats it)
  ...(proposal.howDefeated ? { howDefeated: proposal.howDefeated } : {}),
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

/** Whether a reason is one of the guard's (what rules the statement out), not of the project's rules */
export const isGuards = (reason: Reason): boolean =>
  reason.when === "before" || reason.when === "after" || reason.when === "during" || reason.when === "fictional";

/** The words of a guard's reason, as slots with their English: what the ground rules out of the entity, and how sure
 *  that is (null: nothing more to say). Shown as "[entity] nothing after [ground]: this is later, by every reading
 *  of the dates"; "[entity] is of a kind the project marks as fictional" */
export const reasonWords = (reason: Reason): { rule: [string, string]; how: [string, string] | null } => {
  // (a guard's reason: `isGuards`)
  const when = reason.when as "before" | "after" | "during" | "fictional";
  const rule = when === "fictional" ? FICTIONAL_WORDS : RULE_WORDS[when];
  if (reason.oneOf) return { rule, how: ONE_OF_WORDS };
  if (when === "fictional") return { rule, how: null };
  return { rule, how: reason.datesCertain ? CERTAIN_WORDS[when] : SOME_WORDS[when] };
};

/** A derived class's name: its translation, or its own name in words (`ExpectedWith`, "Expected with"), as
 *  derived's own section says it */
export const factClassName = (modelName: (model: string) => string, name: string) => {
  const shown = modelName(name);
  return shown !== name
    ? shown
    : name.replace(/(?<=[a-z0-9])(?=[A-Z])/g, " ").replace(/ [A-Z](?=[a-z])/g, (c) => c.toLowerCase());
};

const AUTHORITY_WORDS: Record<"over" | "under" | "contested", [string, string]> = {
  over: ["expectation_reason_authority_over", "ordered by someone with authority over the addressee"],
  under: ["expectation_reason_authority_under", "ordered to someone with authority over the one who ordered"],
  contested: ["expectation_reason_authority_contested", "authority runs both ways between the two: contested"],
};

/** The words of a reason of the project's rules, as slots with their English: what it says (`what`: "defeated by"
 *  before the statement that defeats it; of authority, which way it runs) and how sure its dates are (`how`: null
 *  where they overlap under every reading). Shown as "[Ann] Expected with [The army] [Ann in the army]",
 *  "[Ann] defeated by [Ann ill]: uncertain: the dates may not overlap", "[The king] Has authority over [The reeve]
 *  [Reports]: ordered by someone with authority over the addressee" */
export const ruleWords = (reason: Reason): { what: [string, string] | null; how: [string, string] | null } => {
  const what: [string, string] | null =
    reason.when === "defeated_by"
      ? ["expectation_reason_defeated_by", "defeated by"]
      : reason.when === "authority"
        ? AUTHORITY_WORDS[reason.direction ?? "over"]
        : null;
  const how: [string, string] | null = reason.undated
    ? ["expectation_reason_undated", "uncertain: the date of this is not known"]
    : reason.datesCertain
      ? null
      : ["expectation_reason_uncertain", "uncertain: the dates may not overlap"];
  return { what, how };
};

// What `GET /api/absences/{id}` and `GET /api/impossible-denials/{id}` send (pangloss_library/absences.py;
// implementation_docs/expectations.md, "Notable absences, and denials worth recording")

/** An item named by reference: an entity, or an expectation */
export interface Named {
  id: string;
  type: string;
  label: string | null;
}

/** A denied statement naming the entity whose positive was likely or expected: judged so by a person (the newest
 *  expectation the reader sees), or, with no judgement, suggested; and the other entities it names */
export interface Absence {
  /** As the reader sees it: `hidden` with no label and no path */
  statement: Cited;
  howExpected: HowExpected;
  judged: boolean;
  expectation: Named | null;
  /** None of a statement the reader may not see */
  others: Named[];
}

export interface Absences {
  entity: Named;
  /** Expected first, then likely */
  absences: Absence[];
  /** How many denied statements were looked at, and how many were left (past the cap) */
  considered: number;
  notConsidered: number;
}

/** A denied statement of the document whose positive was impossible: judged so (`expectation`), or suggested (with
 *  the reasons, and the grounds as the reader sees them) */
export interface Denial {
  statement: Cited;
  judged: boolean;
  expectation: Named | null;
  reasons: Reason[];
  grounds: Cited[];
}

export interface Denials {
  document: Named;
  denials: Denial[];
  considered: number;
  notConsidered: number;
}

/** Whether the project has a class of expectation (`extras.expectation`, from `expectations.definition_extras`):
 *  without one there are no absences or denials to read, and nothing is asked */
export const hasExpectations = (definitions: ModelDefinitions): boolean =>
  Object.values(definitions.models).some((model) => model.extras?.expectation === true);

/** Whether a class is one of expectation (an expectation denies nothing) */
export const isExpectation = (model: ModelDefinition | undefined): boolean => model?.extras?.expectation === true;

export const absencesPath = (id: string) => `/absences/${encodeURIComponent(id)}`;
export const denialsPath = (id: string) => `/impossible-denials/${encodeURIComponent(id)}`;

// (the client's base is `/api`)
export const getAbsences = (api: ApiClient, id: string): Promise<Absences> => api.get(absencesPath(id));
export const getDenials = (api: ApiClient, id: string): Promise<Denials> => api.get(denialsPath(id));

/** The words that say whose the step is: a person's judgement, or what the data suggests */
export const JUDGED_WORDS: Record<"judged" | "suggested", [string, string]> = {
  judged: ["absence_judged", "judged"],
  suggested: ["absence_suggested", "suggested"],
};
