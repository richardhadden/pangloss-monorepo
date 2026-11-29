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

export interface Expectations {
  statement: { id: string; type: string; label: string | null; path: WalkEntry[] };
  /** The classes of expectation that may cite the statement: what "+" makes */
  classes: string[];
  /** Whether one may be written of it: its path denies or prescribes it (one that is asserted is refused) */
  expectable: boolean;
  /** Newest first */
  expectations: Expectation[];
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

/** What the form of a new expectation starts with: its `statement` citing the statement of the page (the citation
 *  as the form's own picker makes it, so that it is shown as a chip and sent as it is) */
export const citingStatement = (statement: Expectations["statement"]) => {
  // (the head it is in: the first entry of its path, or itself where it is a head)
  const head = statement.path[0];
  return {
    statement: {
      type: "PGCitation",
      targetId: statement.id,
      targetType: statement.type,
      targetLabel: statement.label ?? "",
      targetHeadId: head?.id ?? statement.id,
      targetHeadType: head?.type ?? statement.type,
      targetState: "there",
    },
  };
};

/** The words of each way of failing, as slots with their English (a step's are core's, `useDegreeName`) */
export const HOW_DEFEATED_WORDS: Record<HowDefeated, [string, string]> = {
  ground_failed: ["expectation_ground_failed", "What it rested on did not hold"],
  exception: ["expectation_exception", "It held, and this was the exception"],
  not_said: ["expectation_not_said", "No reason given"],
};
