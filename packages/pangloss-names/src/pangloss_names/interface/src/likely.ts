// When the form of a new item asks for the items already there by the name typed ("Did you mean…?"): no components.

/** The fewest letters typed before anything is asked */
export const LEAST_TYPED = 3;
/** How many are listed at most */
export const MOST_SHOWN = 5;
/** How long the typing must stop before it is asked, in ms */
export const PAUSE_MS = 300;

/** What is asked for the text typed: it trimmed, if it is long enough to ask by; else nothing */
export function askedFor(typed: unknown): string | undefined {
  if (typeof typed !== "string") return undefined;
  const text = typed.trim();
  return text.length >= LEAST_TYPED ? text : undefined;
}

/**
 * Of what was found, those to list: only those the field would take (`usable`, in the dialog of a relation's field:
 * of its types, and none it never offers), at most `MOST_SHOWN`, in the order found
 */
export function offered<T extends { id: string; type: string }>(
  found: readonly T[],
  usable?: (item: { id: string; type: string }) => boolean,
): T[] {
  return (usable ? found.filter((item) => usable(item)) : [...found]).slice(0, MOST_SHOWN);
}

/** How many to ask for: more than are listed where some may not be taken, so that as many as can be are listed */
export const askedHowMany = (filtered: boolean): number => (filtered ? MOST_SHOWN * 2 : MOST_SHOWN);

/** Whether items of a class have names, so may be found by one (the export's `extras.named`, from pangloss_names) */
export const isNamed = (model: { extras?: Record<string, unknown> | null }): boolean => model.extras?.named === true;
