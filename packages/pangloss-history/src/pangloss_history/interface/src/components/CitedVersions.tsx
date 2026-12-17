import { buttonClass, CITATION, itemHref, useTranslations } from "@pangloss/interface-core";
import type { PartActionProps } from "@pangloss/interface-core";
import { Show } from "solid-js";

/**
 * Beside a citation marked "changed since cited" (core draws the part actions of a citation there, `place: "inline"`):
 * a link to the history of the document it cites, from the version it cited to now (`?from=`). Nothing for any other
 * part, nor for a citation of what is gone, or that recorded no version. A part action, loaded with the manifest: keep
 * it small
 */
export default function CitedVersions(props: PartActionProps) {
  const { t } = useTranslations();
  const href = () => {
    const item = props.item;
    if (props.type !== CITATION || props.place !== "inline" || item.changedSinceCited !== true) return undefined;
    if ((item.targetState ?? "there") !== "there") return undefined;
    const type = item.targetHeadType;
    const id = item.targetHeadId;
    const version = item.citedVersion;
    if (typeof type !== "string" || typeof id !== "string" || typeof version !== "number") return undefined;
    return `${itemHref({ type, id })}/history?from=${version}`;
  };
  return (
    <Show when={href()}>
      {(to) => (
        <a class={buttonClass("ordinary", "sm")} href={to()} data-testid="citation-changes">
          {t("history_cited_changes", "What changed")}
        </a>
      )}
    </Show>
  );
}
