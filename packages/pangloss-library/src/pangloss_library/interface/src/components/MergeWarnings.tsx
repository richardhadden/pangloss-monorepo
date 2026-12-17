import { itemHref, useApi, useComponent, useItemName, useModels, useTranslations } from "@pangloss/interface-core";
import { createMemo, For, Show } from "solid-js";
import { claimHref, clusterClaimHref, hasMergeWarnings, identityIncoming, mergeWarnings } from "../identity";
import type { Claim } from "../identity";
import { readCluster } from "./IdentityCluster";
import { readClaims } from "./IdentitySection";

/**
 * What a part of the place `mergeComparison` is given (declared here, as a module does not import the module that
 * draws the place): the two entities of a merge's comparison
 */
export interface MergeComparisonProps {
  survivor: { type: string; id: string; label: string | null };
  absorbed: { type: string; id: string; label: string | null };
}

/** A statement, as a chip to its place in its document, and the document it is in where it is a part of one */
function Statement(props: { claim: Claim }) {
  const ReferenceChip = useComponent("ReferenceChip");
  const nameOf = useItemName();
  const { t } = useTranslations();
  return (
    <>
      <ReferenceChip
        type={props.claim.statement.type}
        label={nameOf(props.claim.statement)}
        href={claimHref(props.claim)}
      />
      <Show when={props.claim.head.id !== props.claim.statement.id}>
        <span class="text-xs font-semibold text-slate-500 uppercase select-none">{t("identity_in", "in")}</span>
        <ReferenceChip type={props.claim.head.type} label={nameOf(props.claim.head)} href={itemHref(props.claim.head)} />
      </Show>
    </>
  );
}

/**
 * Above the buttons of the comparison of two entities before they are merged (the place `mergeComparison`): what the
 * statements of identity say against merging them. Each statement that says the two are different, and each about
 * the two in a semantic space that neither asserts nor denies it; how large a group of entities said to be the same
 * the merge makes, where it is large; that there is more of their groups than was followed; and each statement that
 * two of that group are different. Read in the browser: the claims about the survivor (as its page reads them) and
 * the cluster of each, all at once. Nothing is asked of a class that no claim of identity can name, and nothing is
 * shown where there is nothing to warn of, or it cannot be read
 */
export default function MergeWarnings(props: MergeComparisonProps) {
  const api = useApi();
  const definitions = useModels();
  const ReferenceChip = useComponent("ReferenceChip");
  const nameOf = useItemName();
  const { t, modelName } = useTranslations();
  const fields = () => identityIncoming(definitions, props.survivor.type);
  const read = createMemo(() =>
    fields().length === 0
      ? undefined
      : Promise.all([
          // (a help on the page: if they cannot be read, the comparison is shown without)
          readClaims(api, definitions, props.survivor.type, props.survivor.id, fields()).catch(() => ({
            claims: [] as Claim[],
            more: false,
          })),
          readCluster(api, props.survivor.id),
          readCluster(api, props.absorbed.id),
        ]),
  );
  const warnings = () => {
    const found = read();
    return found
      ? mergeWarnings(props.survivor.id, props.absorbed.id, found[0].claims, [found[1], found[2]])
      : undefined;
  };
  return (
    <Show when={warnings() && hasMergeWarnings(warnings()!) && warnings()}>
      {(found) => (
        <div
          role="status"
          class="flex flex-col gap-2 rounded-xs border-[0.5px] border-amber-600/50 bg-amber-50 px-3 py-2 text-sm text-amber-950"
          data-testid="merge-identity-warnings"
        >
          <For each={found().different}>
            {(claim) => (
              <p class="flex flex-wrap items-center gap-2" data-testid="merge-said-different">
                <span>{t("identity_merge_said_different", "A statement says these two are different:")}</span>
                <Statement claim={claim} />
              </p>
            )}
          </For>
          <For each={found().disputed}>
            {(claim) => (
              <p class="flex flex-wrap items-center gap-2" data-testid="merge-said-in-spaces">
                <span>
                  {t("identity_merge_in_spaces", "A statement in {spaces} is about the two:", {
                    spaces: claim.spaces.map((space) => modelName(space)).join(" › "),
                  })}
                </span>
                <Statement claim={claim} />
              </p>
            )}
          </For>
          <Show when={found().large}>
            <p data-testid="merge-group-large">
              {t(
                "identity_merge_large",
                "Merged, they are one of a group of {count} entities that statements say are the same. One mistaken statement may have joined two groups: check the statements before merging.",
                { count: found().size },
              )}
            </p>
          </Show>
          <Show when={found().truncated}>
            <p data-testid="merge-group-truncated">
              {t("identity_merge_truncated", "There are more entities in their groups than were followed.")}
            </p>
          </Show>
          <For each={found().contradictions}>
            {(different) => (
              <p class="flex flex-wrap items-center gap-2" data-testid="merge-group-contradiction">
                <ReferenceChip
                  type={different.between[0].type}
                  label={nameOf(different.between[0])}
                  href={itemHref(different.between[0])}
                />
                <span>{t("identity_and", "and")}</span>
                <ReferenceChip
                  type={different.between[1].type}
                  label={nameOf(different.between[1])}
                  href={itemHref(different.between[1])}
                />
                <span>
                  {t(
                    "identity_merge_contradiction",
                    "would be in the group the merge makes, though a statement says they are different:",
                  )}
                </span>
                <ReferenceChip
                  type={different.claim.type}
                  label={nameOf(different.claim)}
                  href={clusterClaimHref(different.claim)}
                />
              </p>
            )}
          </For>
        </div>
      )}
    </Show>
  );
}
