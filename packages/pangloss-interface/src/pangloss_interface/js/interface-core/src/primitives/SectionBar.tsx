import { children, Show } from "solid-js";
import type { ParentProps } from "solid-js";
import type { JSX } from "@solidjs/web";

/** A caption before a control in a section's bar (`SectionBar controls`): small and plain, not the heading's capitals */
export const sectionBarCaptionClass = "text-xs text-slate-600 select-none";

/**
 * The heading of a section of an item's page (its timeline, what is derived of it): a bar across the page, as the console
 * is, with a hairline round it, well apart from what comes before (the item's own facts have none). `controls` are
 * what chooses what the section shows (a small `MenuSelect`, each with a caption that says what it is), at the right
 * end of the bar and not in the heading; on a narrow page they go under it, in the bar
 */
export function SectionBar(props: ParentProps<{ controls?: JSX.Element }>) {
  // (made once: asked whether there are any, and drawn)
  const controls = children(() => props.controls);
  return (
    <div
      class="mt-16 mb-6 flex min-h-10 flex-wrap items-center gap-x-6 gap-y-1.5 rounded-xs border-[0.5px] border-slate-400/70 bg-slate-200/70 px-4 py-1.5"
      data-testid="section-bar"
    >
      <h2 class="flex min-w-0 items-center text-sm font-semibold tracking-wide text-slate-700 uppercase">
        {props.children}
      </h2>
      <Show when={controls()}>
        <div class="ml-auto flex flex-wrap items-center gap-x-5 gap-y-1.5" data-testid="section-bar-controls">
          {controls()}
        </div>
      </Show>
    </div>
  );
}
