// Whose a place of a form is, in a form several people edit (implementation_docs/live-editing-plan.md, steps 3.3 and
// 3.4): the row that holds its field while its person writes in it, a card of several rows held as one, a dialog
// that holds a part while it is open, and the mark of who else is writing somewhere
import { createContext, createEffect, untrack, useContext, Show } from "solid-js";
import type { ParentProps } from "solid-js";
import { useItemForm, useTranslations } from "../../context";
import type { Path } from "../../schema";
import { EditorIcon } from "./RoomEditors";

// (what a person writes in: a box for text or a number. Not the box of a search for an entity, whose list is no
// editing of a field; nor a tick box, a pill or a button, which change at a click)
const WRITTEN_IN =
  'input:not([type="checkbox"]):not([type="radio"]):not([type="button"]):not([type="submit"]):not([type="file"]):not([role="combobox"]):not([readonly]), textarea:not([readonly]), [contenteditable]:not([contenteditable="false"])';

// (whether a row around this one is marked as someone else's already: the mark is not said again inside it)
const HeldAbove = createContext<() => boolean>(() => false);
/** Around what a row holds: `value` is whether the row, or one around it, is marked as someone else's */
export const HeldAboveProvider = HeldAbove;

/**
 * In a form several people edit, makes the row of the field at `path` its person's while a box in it has the focus
 * (`FormClaims`: implementation_docs/live-editing-plan.md, step 3.3): `row` goes on the row's element, and `by` is who
 * else holds the field, or something it is inside (step 3.4), if anyone and if no row around this one says so
 * already; `within` is for `HeldAboveProvider`, around what the row holds. In any other form it does nothing
 */
export function useRowClaim(path: () => Path | undefined) {
  const form = useItemForm();
  const claims = form.claims;
  // (the row a box is in is the nearest one around it: a row of a document inside this field is its own)
  const own = (event: FocusEvent) => written(event) && (event.target as Element).closest("[data-field-row]") === (event.currentTarget as Element);
  const at = () => untrack(path);
  const above = useContext(HeldAbove);
  const by = () => {
    const where = path();
    return claims && where && !above() ? claims.heldBy(where) : undefined;
  };
  return {
    by,
    within: () => above() || !!by(),
    row: claims
      ? {
          "data-field-row": "",
          onFocusIn: (event: FocusEvent) => {
            const where = at();
            if (where && own(event)) claims.hold(where);
          },
          onFocusOut: (event: FocusEvent) => {
            const where = at();
            if (where && own(event)) claims.release(where);
          },
        }
      : {},
  };
}

/** Who else is writing in a row, at its top right: their icon, with their name */
export function HeldBy(props: { by: { user: string; name: string | null } | undefined }) {
  const { t } = useTranslations();
  return (
    <Show when={props.by}>
      {(by) => (
        <span class="absolute top-0.5 right-0 z-10" data-testid="field-held" data-user={by().user}>
          <EditorIcon
            small
            user={by().user}
            name={by().name}
            title={t("field_held", "{name} is writing here", { name: by().name ? `${by().name} (${by().user})` : by().user })}
          />
        </span>
      )}
    </Show>
  );
}

const written = (event: FocusEvent) => !!(event.target as Element | null)?.matches?.(WRITTEN_IN);

/**
 * Several rows that are one value (a date, whose boxes write several keys of one part, and its type): the part at
 * `path` is its person's, whole, while a box anywhere in it has the focus, and not the one row the box is in. To the
 * others every row of it is off. In a form that is not several people's it does nothing
 */
export function HeldAsOne(props: ParentProps<{ path: Path }>) {
  const claims = useItemForm().claims;
  if (!claims) return <>{props.children}</>;
  return (
    // (the rows inside ask first, each for its own field: what is asked for last is what is held)
    <div
      class="contents"
      data-held-as-one=""
      onFocusIn={(event) => {
        if (written(event)) claims.hold(untrack(() => props.path));
      }}
      onFocusOut={(event) => {
        if (written(event)) claims.release(untrack(() => props.path));
      }}
    >
      {props.children}
    </div>
  );
}

/** Who else is writing somewhere, with it said in words (`says`: for the title of a button that is off meanwhile) */
export interface HeldSaid {
  user: string;
  name: string | null;
  says: string;
}

/** Says in words who is writing in something: for the title of what is off meanwhile */
export function useHeldSaying() {
  const { t } = useTranslations();
  return (by: { user: string; name: string | null } | undefined): HeldSaid | undefined =>
    by && { ...by, says: t("block_held", "{name} is writing in this", { name: by.name ? `${by.name} (${by.user})` : by.user }) };
}

/**
 * Holds the part at `path()` of the form for this person for as long as it gives one (while a dialog that will
 * change the part is open: what it changes is written only when it is confirmed, and no one else should be writing
 * there meanwhile). Gives back who else holds something in or around the part `at()`: the button that opens the
 * dialog is to be off then, with `says` as its title. In a form that is not several people's it does nothing
 */
export function useClaim(path: () => Path | undefined, at: () => Path | undefined = path): () => HeldSaid | undefined {
  const claims = useItemForm().claims;
  const saying = useHeldSaying();
  if (claims) {
    createEffect(path, (where) => (where ? claims.claim(where) : undefined));
  }
  return () => {
    const where = at();
    return saying(claims && where ? claims.heldIn(where) : undefined);
  };
}
