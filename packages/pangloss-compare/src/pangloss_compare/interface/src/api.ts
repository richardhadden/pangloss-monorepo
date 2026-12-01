import { createItem } from "@pangloss/interface-core";
import type { ApiClient, Summary } from "@pangloss/interface-core";

// What `GET /api/compare/{type}/{ref}` sends (pangloss_compare/compare.py, `Comparison.as_json`; implementation_docs/
// compare.md, "The comparison and its route" and "The route: `?near=true`")

/** An entity as a chip shows it (null where it was not read) */
export interface EntityChip {
  id: string;
  type: string | null;
  label: string | null;
}

/** What kind of prescription a statement is (`maths.prescription`): what may be said of what came of it */
export type Prescription = "order" | "prohibition" | "permission";

/** A statement as a chip shows it, with its head's, whose claim it is and whether it prescribes its contents */
export interface StatementChip {
  id: string;
  type: string;
  label: string | null;
  head: { id: string | null; type: string | null; label: string | null };
  /** Every entity its head's ground names (`Ground(by=...)`): none, one, or several */
  sources: EntityChip[];
  prescribes: boolean;
  /** Of one that prescribes: an order, a prohibition or a permission; null otherwise (or where it leans neither way) */
  prescription: Prescription | null;
  /** What it says of its contents (`maths.stance`): `neither` says nothing either way */
  says: "asserts" | "denies" | "for" | "against" | "neither";
  /** Of one that denies or leans against: how expected its positive was, judged by a person or proposed (step 6.7);
   *  null where it has none */
  liveness: Liveness | null;
}

/** The steps of how expected something was (a degree's steps), least first */
export type HowExpected = "impossible" | "unlikely" | "possible" | "likely" | "expected";

/** A denial's liveness: how expected its positive was, and whether a person judged so (an `Expectation`) */
export interface Liveness {
  howExpected: HowExpected;
  judged: boolean;
}

/** The relations of the maths (`maths.RELATIONS`) */
export type Relation =
  | "agree"
  | "disagree"
  | "two"
  | "contradiction"
  | "support"
  | "tension"
  | "compatible"
  | "at_odds"
  | "notable_absence"
  | "carried_out"
  | "carried_out_otherwise"
  | "done_not_carried_out"
  | "not_carried_out"
  | "breach"
  | "complied"
  | "permission_used"
  | "conflict"
  | "orders_at_odds"
  | "nothing";

/** Of a field in `fields`: how it differs (`different`), of a target missed `late`, `early`, `in_part`, or of a notable
 *  absence what the denial names there that the assertion does not (`absent`) */
export type How = "different" | "late" | "early" | "in_part" | "absent";

/** What an entry says of the pair (the maths', or a person's) */
export interface Said {
  relation: Relation;
  /** The fields disagreed on, or the targets missed: camelCase, as a payload's keys */
  fields: string[];
  how: Record<string, How>;
  reported: boolean;
}

/** Who made a judgement (`meta.createdBy`) */
export interface Creator {
  username: string;
  kind: string;
  version: string | null;
  date: string | null;
}

/** A person's judgement of a pair (`EventJudgement`) */
export interface Judgement {
  id: string;
  type: string;
  /** Its own label, for its chip */
  label: string | null;
  /** `two_events`, or a relation's name */
  verdict: string;
  fields: string[];
  note: string;
  createdBy: Creator[];
  createdWhen: string | null;
  changedSinceCited: boolean;
}

/** A reason a pair was found: by rule, the entity both name; through near entities, the one each names, and the score */
export interface Reason {
  field: string;
  kind: "rule" | "addressee" | "near";
  entity: EntityChip;
  near?: EntityChip;
  score?: number;
}

export interface PairEntry extends Said {
  other: StatementChip;
  likelihood: number;
  /** `factoid`: of one head; `source`: of one source; null */
  within: "factoid" | "source" | null;
  strength: number;
  /** What this only reports of a prescription, another entry tells */
  superseded: boolean;
  /** The two ids: of a prescription and what came of it, the prescription first */
  first: string;
  second: string;
  /** The nearest class both are */
  common: string | null;
  workedOut: Said;
  /** By rule, through near entities, or asked for by itself (`?other=`) */
  found: "rule" | "near" | "asked";
  by: Reason[];
  /** The newest judgement's verdict, or null */
  judged: string | null;
  /** Newest first */
  judgements: Judgement[];
}

/** How the pairs through near entities were sought */
export type NearState = "ok" | "pending" | "rebuild_due" | "none";

export interface Comparison {
  statement: StatementChip;
  /** By strength, strongest first */
  pairs: PairEntry[];
  /** Some pairs were cut */
  more: boolean;
  model: Record<string, unknown> | null;
  /** Of the pairs through near entities only; null for the pairs by rule */
  near: { profile: string | null; k: number; floor: number; state: NearState } | null;
}

// (the client's base is `/api`)
export const getComparison = (api: ApiClient, path: string, near = false): Promise<Comparison> =>
  api.get(path, near ? { near: "true" } : {});

/** The pair of the statement with one other statement only, whether the comparison finds it or not (`?other=`):
 *  what the maths says of the two, and every judgement of them */
export const getPair = (api: ApiClient, path: string, other: string): Promise<Comparison> => api.get(path, { other });

/** The pairs of the statement with each of several statements at once, found or not (`?others=`, at most
 *  `MOST_OTHERS`): an entry for each that is a statement the reader may see of a compared class, in the order asked */
export const getPairs = (api: ApiClient, path: string, others: readonly string[]): Promise<Comparison> =>
  api.get(path, { others: others.join(",") });

/** The verdicts a person may give (`EventJudgement.verdict`, D7 widened) */
export type Verdict =
  | "agree"
  | "disagree"
  | "two_events"
  | "carried_out"
  | "carried_out_otherwise"
  | "not_carried_out"
  | "done_not_carried_out"
  | "breach"
  | "complied"
  | "permission_used";

/** What a new judgement says: by the ordinary create of the project's class (`POST /api/NAME`), the prescription in
 *  `statement` where one of the two is; `fields` in camelCase, as a payload's keys are */
export interface NewJudgement {
  label: string;
  verdict: Verdict;
  fields: string[];
  note: string;
  statement: { type: string; id: string };
  other: { type: string; id: string };
}

export const recordJudgement = (api: ApiClient, type: string, judgement: NewJudgement): Promise<Summary> =>
  createItem(api, type, { ...judgement });
