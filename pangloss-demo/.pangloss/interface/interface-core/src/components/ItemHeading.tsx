import { createSignal, createUniqueId, onSettled, Show } from "solid-js";
import { useTranslations } from "../context";
import { buttonClass } from "../primitives";

/** How many lines of a long label are shown before it is opened (`line-clamp-5` below is the same) */
export const LABEL_LINES = 5;

/**
 * The size of type of a label that heads a page or a form: smaller for a long one (a factoid's label worked out from
 * all its statements), so that its five lines say more. (Whole class names, so that Tailwind finds them.)
 */
export function headingSize(text: string): string {
  if (text.length <= 200) return "text-2xl";
  if (text.length <= 500) return "text-xl";
  return "text-base";
}

/** Opens a long label, and folds it to its first lines again */
export function LabelToggle(props: { open: boolean; controls?: string; onToggle: () => void }) {
  const { t } = useTranslations();
  return (
    <button
      type="button"
      // (its words, not its edge, in line with the label)
      class={[buttonClass("quiet"), "-ml-2.5"]}
      aria-expanded={props.open ? "true" : "false"}
      aria-controls={props.controls}
      data-testid="label-toggle"
      onClick={() => props.onToggle()}
    >
      <span aria-hidden="true">{props.open ? "▾" : "▸"}</span>
      {props.open ? t("label_show_less", "Show less") : t("label_show_all", "Show all")}
    </button>
  );
}

/**
 * The label of an item as the heading of its page: smaller if it is long (`headingSize`), and no more than five lines
 * of it, with a button to open the rest. For a page of an interface module that heads itself with an item's label
 */
export function ItemHeading(props: { text: string }) {
  const id = createUniqueId();
  // (the label it was opened for: another item's, in the same place, starts folded)
  const [openFor, setOpenFor] = createSignal<string>();
  const open = () => openFor() === props.text;
  // (whether there is more than is shown is measured in the browser. Until then, a label that cannot fit has its
  // button already, from the server too, so that the page does not move when it comes)
  const [measured, setMeasured] = createSignal<{ text: string; cut: boolean }>();
  const cut = () => {
    const known = measured();
    return known?.text === props.text ? known.cut : props.text.length > 1500;
  };
  let heading: HTMLHeadingElement | undefined;
  onSettled(() => {
    if (!heading || typeof ResizeObserver === "undefined") return;
    const element = heading;
    // (open, it is all there: what was measured stands. Called when the heading is first seen, and when its size
    // changes: the window's width, another label)
    const observer = new ResizeObserver(() => {
      if (open()) return;
      setMeasured({ text: props.text, cut: element.scrollHeight > element.clientHeight + 1 });
    });
    observer.observe(element);
    return () => observer.disconnect();
  });
  return (
    // (more room below the button, which is small, than below the rule)
    <div class={cut() || open() ? "mb-10" : "mb-8"}>
      <div class="border-b-[0.5px] border-slate-400/70 pt-1 pb-2">
        <h1 id={id} ref={heading} class={["font-semibold wrap-break-word", headingSize(props.text), { "line-clamp-5": !open() }]}>
          {props.text}
        </h1>
      </div>
      <Show when={cut() || open()}>
        <div class="mt-1 flex">
          <LabelToggle open={open()} controls={id} onToggle={() => setOpenFor(open() ? undefined : props.text)} />
        </div>
      </Show>
    </div>
  );
}
