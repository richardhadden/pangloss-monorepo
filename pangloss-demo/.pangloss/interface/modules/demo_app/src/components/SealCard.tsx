import { badgeClass, useTranslations } from "@pangloss/interface-core";
import type { ViewCardProps } from "@pangloss/interface-core";
import { Show } from "solid-js";

// The view card of a seal (`InterfaceMeta(view_card="demo_app:SealCard")` on `Seal`): where a source's page shows its
// seal, the seal is drawn as a line in the reader's language (a seal's mark, what it is made of, its legend as it
// stands, its size, and whether it is broken) instead of the rows of its fields.
export default function SealCard(props: ViewCardProps) {
  const { t } = useTranslations();
  const item = () => props.item ?? {};
  const material = () => {
    switch (item().material) {
      case "wax":
        return t("demo_seal_wax", "Wax seal");
      case "lead":
        return t("demo_seal_lead", "Lead seal");
      case "gold":
        return t("demo_seal_gold", "Gold seal");
      default:
        return props.label;
    }
  };
  const legend = () => (typeof item().legend === "string" && item().legend ? String(item().legend) : undefined);
  const diameter = () => (typeof item().diameterMm === "number" ? (item().diameterMm as number) : undefined);
  return (
    <span class="inline-flex flex-wrap items-center gap-2 text-sm" data-testid="seal-card">
      <svg
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        stroke-width="1.75"
        stroke-linecap="square"
        class="size-4 shrink-0 text-slate-500 select-none"
        aria-hidden="true"
      >
        <circle cx="12" cy="12" r="9" />
        <circle cx="12" cy="12" r="5" />
      </svg>
      <span>{material()}</span>
      <Show when={legend()}>{(text) => <span class="italic">{text()}</span>}</Show>
      <Show when={diameter()}>
        {(mm) => (
          <span class="text-slate-500 tabular-nums">{t("demo_seal_diameter", "{mm} mm across", { mm: mm() })}</span>
        )}
      </Show>
      <Show when={item().intact === false}>
        <span class={[badgeClass, "bg-slate-200 text-slate-700"]}>{t("demo_seal_broken", "Broken")}</span>
      </Show>
    </span>
  );
}
