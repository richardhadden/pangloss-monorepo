// What the pages of research notes read of a note (`ResearchNote`, as the API sends it)

export interface Reference {
  type: string;
  id: string;
  label: string;
}

/** The note's text in paragraphs: split at blank lines, each trimmed, none empty */
export function paragraphsOf(text: unknown): string[] {
  if (typeof text !== "string") return [];
  return text
    .split(/\n\s*\n/)
    .map((part) => part.trim())
    .filter((part) => part !== "");
}

/** The start of the note's text, for a list: whole words, up to `length` characters, and "…" if there is more */
export function excerptOf(text: unknown, length = 220): string {
  if (typeof text !== "string") return "";
  const flat = text.replace(/\s+/g, " ").trim();
  if (flat.length <= length) return flat;
  const cut = flat.slice(0, length);
  const space = cut.lastIndexOf(" ");
  return `${(space > length / 2 ? cut.slice(0, space) : cut).trimEnd()}…`;
}

/** How long the start of a note's text that names a note with no label may be */
export const TITLE_LENGTH = 60;

/**
 * What names a note: its label, or (a note needs none, and the demo's notes have no label field) the start of its
 * text; `undefined` if it has neither
 */
export function titleOf(item: Record<string, unknown>): string | undefined {
  if (typeof item.label === "string" && item.label) return item.label;
  return excerptOf(item.text, TITLE_LENGTH) || undefined;
}

/** The entities a note is about (its field `about`), as references */
export function aboutOf(item: Record<string, unknown>): Reference[] {
  const about = item.about;
  if (!Array.isArray(about)) return [];
  return about
    .filter((entry): entry is Record<string, unknown> => typeof entry === "object" && entry !== null)
    .filter((entry) => typeof entry.type === "string" && typeof entry.id === "string")
    .map((entry) => ({
      type: String(entry.type),
      id: String(entry.id),
      label: typeof entry.label === "string" && entry.label ? entry.label : String(entry.id),
    }));
}

/** How many places a note cites (its field `cites`) */
export function citedCount(item: Record<string, unknown>): number {
  return Array.isArray(item.cites) ? item.cites.length : 0;
}

/** The page of an item */
export const hrefOf = (reference: { type: string; id: string }) =>
  `/${encodeURIComponent(reference.type)}/${encodeURIComponent(reference.id)}`;
