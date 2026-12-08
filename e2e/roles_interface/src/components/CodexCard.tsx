import { foundByWords, useTranslations } from "@pangloss/interface-core";
import type { ViewCardProps } from "@pangloss/interface-core";
import { Show } from "solid-js";

// The card of a codex, wherever one is shown: its label in small capitals, a link where it has somewhere to go; in a
// list that was searched, the words it was found by after it, as the interface's own row says them (`foundByWords`,
// the slot `found_by`)
export default function CodexCard(props: ViewCardProps) {
  const { t } = useTranslations();
  const words = () => foundByWords(props.foundBy);
  return (
    <span class="inline-flex items-baseline gap-2 text-sm" data-testid="codex-card" data-card={props.context}>
      <Show when={props.href} fallback={<span class="small-caps">{props.label}</span>}>
        {(href) => (
          <a class="small-caps underline" href={href()}>
            {props.label}
          </a>
        )}
      </Show>
      <Show when={words()}>
        {(said) => (
          <span class="text-xs text-slate-500" data-testid="codex-card-found-by">
            {t("found_by", "found by {words}", { words: said() })}
          </span>
        )}
      </Show>
    </span>
  );
}
