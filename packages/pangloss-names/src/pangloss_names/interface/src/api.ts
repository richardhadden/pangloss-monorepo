import type { ApiClient } from "@pangloss/interface-core";

// What `GET /api/names/search` sends (pangloss_names/api.py): the items nearest a name, as a list gives each, with its
// score, nearest first

/** One item found by a name: its reference, as a list gives it */
export interface NamedItem {
  id: string;
  type: string;
  label: string;
  score: number;
}

export interface NameSearch {
  /** "pending": the name part, or the profile, has not been built; "rebuild_due": the results are of the vectors in use */
  status: "ok" | "pending" | "rebuild_due";
  profile: string;
  results: NamedItem[];
}

/** The `k` items of `type` (or a class below it) nearest the name `text` */
export const searchByName = (api: ApiClient, text: string, type: string, k: number): Promise<NameSearch> =>
  api.get("/names/search", { text, type, k });
