import { segmentClass, segmentedClass, useComponent, useIncomingView, useTranslations, useItemName } from "@pangloss/interface-core";
import type { ApiClient } from "@pangloss/interface-core";
import { useSearchParams } from "@solidjs/router";
import { createEffect, For, Show } from "solid-js";
import { clusterClaimHref, disputes, further, hasCluster, included as includedOf, saidDifferent, stepsOf } from "../identity";
import type { Cluster, Ref, Steps } from "../identity";

const refHref = (ref: Ref) => `/${encodeURIComponent(ref.type)}/${encodeURIComponent(ref.id)}`;

/** The cluster of an entity, as the API reads it; nothing if it cannot be read (it is a help on the page) */
export function readCluster(api: ApiClient, id: string, steps: Steps = "all"): Promise<Cluster | null> {
  return api.get<Cluster>(`/identity/${encodeURIComponent(id)}/cluster`, { steps }).catch(() => null);
}

/**
 * What a reader should know before trusting a cluster, or merging in it: that it is large (one mistaken statement
 * may have joined two groups), that there is more of it than was followed, and each statement in a semantic space
 * that is about two of its members: one its spaces deny says the two are different, and one they neither assert nor
 * deny joins nothing and may say they are not the same (its spaces are named)
 */
export function ClusterWarnings(props: { cluster: Cluster }) {
  const nameOf = useItemName();
  const ReferenceChip = useComponent("ReferenceChip");
  const { t, modelName } = useTranslations();
  return (
    <Show
      when={
        props.cluster.large ||
        props.cluster.truncated ||
        props.cluster.inSpaces.length > 0 ||
        saidDifferent(props.cluster).length > 0
      }
    >
      <ul class="flex flex-col gap-2 text-sm" data-testid="identity-warnings">
        <Show when={props.cluster.large}>
          <li class="text-amber-900" data-testid="identity-large">
            {t(
              "identity_large",
              "This is a large group ({count} entities). One mistaken statement may have joined two groups: check the statements before merging.",
              { count: props.cluster.size },
            )}
          </li>
        </Show>
        <Show when={props.cluster.truncated}>
          <li class="text-amber-900" data-testid="identity-truncated">
            {t("identity_truncated", "There are more entities in this group than were followed.")}
          </li>
        </Show>
        <For each={saidDifferent(props.cluster)}>
          {(different) => (
            <li class="flex flex-wrap items-center gap-2" data-testid="identity-said-different">
              <ReferenceChip type={different.between[0].type} label={nameOf(different.between[0])} href={refHref(different.between[0])} />
              <span class="text-amber-900">{t("identity_and", "and")}</span>
              <ReferenceChip type={different.between[1].type} label={nameOf(different.between[1])} href={refHref(different.between[1])} />
              <span class="text-amber-900">
                {t("identity_said_different", "are both in this group, though a statement says they are different:")}
              </span>
              <ReferenceChip
                type={different.claim.type}
                label={nameOf(different.claim)}
                href={clusterClaimHref(different.claim)}
              />
            </li>
          )}
        </For>
        <For each={disputes(props.cluster)}>
          {(dispute) => (
            <li class="flex flex-wrap items-center gap-2" data-testid="identity-dispute">
              <ReferenceChip type={dispute.between[0].type} label={nameOf(dispute.between[0])} href={refHref(dispute.between[0])} />
              <span class="text-amber-900">{t("identity_and", "and")}</span>
              <ReferenceChip type={dispute.between[1].type} label={nameOf(dispute.between[1])} href={refHref(dispute.between[1])} />
              <span class="text-amber-900">
                {t("identity_dispute", "are both in this group, though a statement in {spaces} is about the two:", {
                  spaces: dispute.claim.spaces.map((space) => modelName(space)).join(" › "),
                })}
              </span>
              <ReferenceChip
                type={dispute.claim.type}
                label={nameOf(dispute.claim)}
                href={clusterClaimHref(dispute.claim)}
              />
            </li>
          )}
        </For>
      </ul>
    </Show>
  );
}

/**
 * Under what an entity is said to be the same as: those it is the same as only through others ("C, through B"),
 * how many entities the statements join in all, what to be warned of, and the choice to have what is said of the
 * others on this page too (kept in the page's address, `?same=all` or `?same=one`): the page then shows it among what
 * is said of this one, in the same rows or the same timeline, each thing marked with whom it is said of
 */
export function ClusterPart(props: { cluster: Cluster | null }) {
  const ReferenceChip = useComponent("ReferenceChip");
  const nameOf = useItemName();
  const { t } = useTranslations();
  const [search, setSearch] = useSearchParams();
  const included = () => stepsOf(search.same) ?? "off";
  const incoming = useIncomingView();
  createEffect(
    () => {
      const steps = stepsOf(search.same);
      // (each named as its chip is, by its class where it has no label)
      return steps && hasCluster(props.cluster)
        ? { id: props.cluster.entity.id, others: includedOf(props.cluster, steps).map((other) => ({ ...other, label: nameOf(other) })) }
        : null;
    },
    (wanted) => (wanted ? incoming.include(wanted.id, wanted.others) : undefined),
  );
  const choices = () => [
    { value: "off", label: t("identity_include_off", "No") },
    { value: "all", label: t("identity_include_all", "Of all of them") },
    { value: "one", label: t("identity_include_one", "Only of those named directly") },
  ];
  return (
    <Show when={hasCluster(props.cluster) && props.cluster}>
      {(cluster) => (
        <div class="flex flex-col gap-3 border-t-[0.5px] border-slate-400/70 pt-3" data-testid="identity-cluster">
          <Show when={further(cluster()).length > 0}>
            <div class="flex flex-col gap-2">
              <h2 class="text-xs font-semibold text-slate-700 uppercase select-none">
                {t("identity_further", "And so, through others, the same as")}
              </h2>
              <ul class="flex flex-col gap-2">
                <For each={further(cluster())}>
                  {(found) => (
                    <li class="flex flex-wrap items-center gap-2" data-testid="identity-further" data-id={found.member.id}>
                      <ReferenceChip type={found.member.type} label={nameOf(found.member)} href={refHref(found.member)} />
                      <span class="text-xs font-semibold text-slate-500 uppercase select-none">
                        {t("identity_through", "through")}
                      </span>
                      <For each={found.through}>
                        {(step) => <ReferenceChip type={step.type} label={nameOf(step)} href={refHref(step)} />}
                      </For>
                    </li>
                  )}
                </For>
              </ul>
            </div>
          </Show>
          <p class="text-sm text-slate-700" data-testid="identity-size">
            {t("identity_size", "These statements join {count} entities.", { count: cluster().size })}
          </p>
          <ClusterWarnings cluster={cluster()} />
          <div class="flex flex-wrap items-center gap-2">
            <span class="text-sm text-slate-700">{t("identity_include", "Show what is said of them on this page:")}</span>
            <div role="radiogroup" aria-label={t("identity_include_label", "What is said of the entities said to be the same")} class={segmentedClass}>
              <For each={choices()}>
                {(choice) => (
                  <button
                    type="button"
                    role="radio"
                    aria-checked={included() === choice.value ? "true" : "false"}
                    data-value={choice.value}
                    class={segmentClass(included() === choice.value, true)}
                    onClick={() => setSearch({ same: choice.value === "off" ? undefined : choice.value }, { replace: true, scroll: false })}
                  >
                    {choice.label}
                  </button>
                )}
              </For>
            </div>
          </div>
          <Show when={included() !== "off"}>
            <p class="text-sm text-slate-700" data-testid="identity-included-note">
              {t(
                "identity_included_note",
                "It is shown below with what is said of this one. What is said of another is marked with whom it is said of.",
              )}
            </p>
          </Show>
        </div>
      )}
    </Show>
  );
}
