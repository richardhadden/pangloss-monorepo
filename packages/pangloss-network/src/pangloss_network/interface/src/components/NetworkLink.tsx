import { ConsoleButton, useTranslations } from "@pangloss/interface-core";
import type { ConsoleActionProps } from "@pangloss/interface-core";
import { Show } from "solid-js";
import { networkHref, viewsOf } from "../network";

/** Three nodes joined: the mark of a network, in the console and on its page */
export function NetworkIcon(props: { class?: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      class={["select-none fill-none stroke-current stroke-[1.5]", props.class ?? "size-5"]}
      stroke-linecap="square"
      aria-hidden="true"
    >
      <path d="M8.1 7.5l7.8 1.1M6.8 9.2l2.4 6.6M11.7 16.3l4.9-5.6" />
      <circle cx="6" cy="7" r="2.25" />
      <circle cx="18" cy="9" r="2.25" />
      <circle cx="10" cy="18" r="2.25" />
    </svg>
  );
}

/**
 * In the console of an item's page: a link to the page of its network, where its class has a view
 * (`_network_meta`). Not on its form, and nothing for a class with none.
 */
export default function NetworkLink(props: ConsoleActionProps) {
  const { t } = useTranslations();
  return (
    <Show when={props.page === "item" && viewsOf(props.model).length > 0}>
      {/* (the icon alone: its name is the button's tooltip, and what a screen reader says) */}
      <ConsoleButton label={t("network_link", "Network")} href={networkHref(props.type, props.id)}>
        <NetworkIcon />
      </ConsoleButton>
    </Show>
  );
}
