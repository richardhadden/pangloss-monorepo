import { autocomplete } from "../../api";
import type { ApiClient, Summary } from "../../api";

// (how many of the most used are offered before anything is typed)
const TOP_SHOWN = 10;
// (how long an answer is given again: a form opened later asks anew)
const KEPT_MS = 60_000;

const answers = new WeakMap<ApiClient, Map<string, { at: number; answer: Promise<Summary[]> }>>();

/**
 * The entities of `types` most used, which a search offers before anything is typed. Asked once for the same types, in
 * any order, however many fields of a form want them, and again after a minute; one that failed is not kept
 */
export function mostUsed(client: ApiClient, types: string[]): Promise<Summary[]> {
  let known = answers.get(client);
  if (!known) answers.set(client, (known = new Map()));
  const key = JSON.stringify([...types].sort());
  const kept = known.get(key);
  if (kept && Date.now() - kept.at < KEPT_MS) return kept.answer;
  const asked = { at: Date.now(), answer: autocomplete(client, { types, pageSize: TOP_SHOWN }).then((page) => page.results) };
  known.set(key, asked);
  asked.answer.catch(() => {
    if (known.get(key) === asked) known.delete(key);
  });
  return asked.answer;
}
