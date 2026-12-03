import { ItemSections, useComponent, useTranslations } from "@pangloss/interface-core";
import type { ItemPageProps } from "@pangloss/interface-core";
import { createMemo, For, Reveal, Show } from "solid-js";
import { aboutOf, hrefOf, paragraphsOf } from "../notes";

// The item page of a research note (`InterfaceMeta(item_page="demo_app:NotePage")` on `ResearchNote`): a note is read,
// so its text comes first, as prose, with what it is about as chips above it. Then what any item page has, for the
// rest of its fields (the places it cites, a short one folded into its source's chip by `demo_app:short_page`), and the
// modules' sections.
export default function NotePage(props: ItemPageProps) {
  const ItemContents = useComponent("ItemContents");
  const ReferenceChip = useComponent("ReferenceChip");
  const { fieldName, modelName } = useTranslations();
  const about = createMemo(() => aboutOf(props.item));
  const paragraphs = createMemo(() => paragraphsOf(props.item.text));
  // (a note needs no label, and the demo's have none: the text that follows says what it is)
  const title = () =>
    typeof props.item.label === "string" && props.item.label ? props.item.label : modelName(props.type);
  return (
    <>
      <h1 class="mb-6 border-b-[0.5px] border-slate-400/70 pt-1 pb-2 text-2xl font-semibold">{title()}</h1>
      <Show when={about().length > 0}>
        <div class="mb-6 flex flex-wrap items-center gap-1.5" data-testid="note-about">
          <span class="mr-1.5 shrink-0 text-xs font-semibold text-slate-500 uppercase select-none">
            {fieldName(props.type, "about")}
          </span>
          <For each={about()}>
            {(entity) => <ReferenceChip type={entity.type} label={entity.label} href={hrefOf(entity)} />}
          </For>
        </div>
      </Show>
      <article class="mb-8 flex max-w-prose flex-col gap-4 text-base leading-relaxed text-slate-800" data-testid="note-text">
        <For each={paragraphs()}>{(paragraph) => <p class="whitespace-pre-line">{paragraph}</p>}</For>
      </article>
      <Reveal>
        <ItemContents item={props.item} exclude={["text", "about"]} />
        <ItemSections item={props.item} />
      </Reveal>
    </>
  );
}
