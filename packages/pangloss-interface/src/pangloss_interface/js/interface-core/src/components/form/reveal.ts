/**
 * Shows what was just added (or pasted), which is otherwise easy to miss: once the form has drawn it
 * (`find`, called then), it is scrolled into view if it is not, and flashes, a ring round it and a
 * wash over it that fade, with rounded corners, in the colour of what was added (the tint of the
 * first thing marked `data-tint` in it, the outermost: a space, the type of a block, a chip; sky
 * for what has none); and (`focus`) the cursor goes in the first thing in it that takes a value, so
 * it can be filled in at once, unless the person has meanwhile put it in another box that is typed in
 * (`typedElsewhere`), or something else has been added since that will take it (several adds before
 * the frame: the cursor goes into the last, and each flashes).
 *
 * `find` must name what this add made, not what is last when the frame comes: a row of a list is
 * found by the place it was given (`rowAt`), or a second add before the frame reveals the second row twice.
 */
export function revealAdded(find: () => Element | null | undefined, focus = true): void {
  const focusedThen = document.activeElement;
  // (only called from the browser's events: a count of the reveals that move the cursor, not state of a request)
  const turn = focus ? ++focusing : focusing;
  // (after the form has drawn the new item)
  requestAnimationFrame(() => {
    const added = find();
    if (!(added instanceof HTMLElement)) return;
    // (an inset shadow is drawn over the background and under what is in it: the wash)
    const colour = tintOf(added);
    const shade = (alpha: number) => `rgb(from ${colour} r g b / ${alpha})`;
    const lit = `0 0 0 3px ${shade(0.55)}, inset 0 0 0 100vmax ${shade(0.12)}`;
    const out = `0 0 0 3px ${shade(0)}, inset 0 0 0 100vmax ${shade(0)}`;
    // (the shadow follows the corners: what has square ones has them rounded while it flashes)
    const radius = getComputedStyle(added).borderRadius;
    const borderRadius = radius === "" || /^0(px)?$/.test(radius) ? "2px" : radius;
    // (not where there is no animation, as in the tests)
    added.animate?.(
      [
        { boxShadow: out, borderRadius, offset: 0 },
        { boxShadow: lit, borderRadius, offset: 0.12 },
        { boxShadow: lit, borderRadius, offset: 0.35 },
        { boxShadow: out, borderRadius, offset: 1 },
      ],
      { duration: 1000, easing: "ease-out" },
    );
    // (the frame comes when it comes, later on a busy machine: a box clicked into and typed in since the add keeps
    // the cursor, and the page stays where it is, or what is typed goes into the new item; seen in the browser tests,
    // where a fill of the first of two values just added put its text in the second)
    if (typedElsewhere(focusedThen, added)) return;
    // (a later add will put the cursor in what it made, and scroll there: this one only flashes)
    if (turn !== focusing) return;
    if (!focus) {
      added.scrollIntoView?.({ block: "nearest", behavior: "smooth" });
      return;
    }
    // (not a box that cannot be typed in: a label worked out by its template)
    const field =
      added.querySelector<HTMLElement>("input:not([type=hidden]):not([readonly]), textarea:not([readonly]), select") ??
      added.querySelector<HTMLElement>('[role="radio"]');
    // (focusing scrolls to the field; with nothing to focus, to what was added)
    if (field) field.focus();
    else added.scrollIntoView?.({ block: "nearest", behavior: "smooth" });
  });
}

// (how many reveals that move the cursor have been asked for: the latest one does)
let focusing = 0;

/**
 * What an add of a row to a list reveals: the row at `index` of `list` (the place the new row was given,
 * taken when it is added) once it is drawn. `list` is asked then, as the element may only be drawn with
 * its first row
 */
export function rowAt(list: () => Element | null | undefined, index: number): () => Element | undefined {
  return () => list()?.children[index];
}

/**
 * Whether the focus is now in a box that is typed in (text, a number, a choice of a `<select>`), outside what was
 * added, and was not there when it was added: the person has gone on, and the cursor is theirs. A button or a menu
 * that takes the focus as it closes does not count
 */
function typedElsewhere(focusedThen: Element | null, added: Element): boolean {
  const now = document.activeElement;
  if (!(now instanceof HTMLElement) || now === focusedThen || added.contains(now)) return false;
  return now.matches("input:not([type=button]):not([type=submit]):not([type=checkbox]):not([type=radio]), textarea, select") || now.isContentEditable;
}

// (the interface's own colour, for what has no tint)
const SKY = "rgb(14 165 233)";

/** The background of the first element marked `data-tint` (the element itself, or the first inside it), or sky */
function tintOf(element: HTMLElement): string {
  const tinted = element.matches("[data-tint]") ? element : element.querySelector("[data-tint]");
  if (!tinted) return SKY;
  const background = getComputedStyle(tinted).backgroundColor;
  // (nothing behind it, or a browser that cannot say: sky)
  if (!background || background === "transparent" || /^rgba\(0, 0, 0, 0\)$/.test(background)) return SKY;
  return background;
}
