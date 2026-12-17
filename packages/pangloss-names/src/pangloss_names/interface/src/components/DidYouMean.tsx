import { chipActionClass, FieldRow, itemHref, useApi, useComponent, useItemName, useTranslations } from "@pangloss/interface-core";
import type { NewItemActionProps } from "@pangloss/interface-core";
import { createEffect, createSignal, For, Show } from "solid-js";
import { searchByName } from "../api";
import type { NamedItem } from "../api";
import { askedFor, askedHowMany, isNamed, offered, PAUSE_MS } from "../likely";

function Likely(props: NewItemActionProps) {
  const api = useApi();
  const { t } = useTranslations();
  const nameOf = useItemName();
  const ReferenceChip = useComponent("ReferenceChip");
  const [found, setFound] = createSignal<NamedItem[]>([]);
  // (what is typed, asked for once the typing stops: the answer to an older text is dropped)
  let asked = 0;
  createEffect(
    () => askedFor(props.form.get(["label"])),
    (text) => {
      const mine = ++asked;
      if (!text) {
        setFound([]);
        return;
      }
      const timer = setTimeout(() => {
        const usable = props.form.use ? props.form.usable : undefined;
        searchByName(api, text, props.type, askedHowMany(!!usable)).then(
          (answer) => {
            // (in the dialog of a field: only those the field would take)
            if (mine === asked) setFound(offered(answer.results, usable));
          },
          // (none can be found by a name here: no profile weighs it, or it is not built. Nothing is said)
          () => {
            if (mine === asked) setFound([]);
          },
        );
      }, PAUSE_MS);
      return () => clearTimeout(timer);
    },
  );
  return (
    <Show when={found().length > 0}>
      <FieldRow name={t("names_did_you_mean", "Did you mean…?")} description={t("names_did_you_mean_note", "Already there, by a name like the one typed")}>
        <ul class="flex w-full min-w-0 flex-col items-start gap-2" data-testid="did-you-mean">
          <For each={found()}>
            {(item) => (
              <li class="flex max-w-full min-w-0">
                {/* (in the dialog of a relation's field, one to choose: not a link, and what chooses it is a part of
                    the chip. On a new item's page, a link to its page) */}
                <Show
                  when={props.form.use}
                  fallback={<ReferenceChip type={item.type} label={nameOf(item)} href={itemHref(item)} />}
                >
                  {(use) => (
                    <ReferenceChip
                      type={item.type}
                      label={nameOf(item)}
                      actions={
                        <button
                          type="button"
                          class={chipActionClass}
                          aria-label={t("names_use_named", "Use {label} instead of making a new one", { label: nameOf(item) })}
                          title={t("names_use_named", "Use {label} instead of making a new one", { label: nameOf(item) })}
                          onClick={() => use()({ id: item.id, type: item.type, label: item.label })}
                        >
                          {t("names_use_this_one", "Use this one")}
                        </button>
                      }
                    />
                  )}
                </Show>
              </li>
            )}
          </For>
        </ul>
      </FieldRow>
    </Show>
  );
}

/**
 * "Did you mean…?" (a `newItemFields` entry: a row first among the fields of a new item, on its page and in the dialog
 * of a relation's field): as the label is typed (from the third letter, once the typing stops), the items of the class
 * already there by a name like it (`GET /api/names/search`), up to five, each a chip. In the dialog, "Use this one"
 * takes it in the place of the one being made (`NewItemForm.use`), and only those the field would take are listed
 * (`NewItemForm.usable`: of its types, and not one it never offers); on the page, the chip leads to it. Only for a class
 * that has names (`extras.named`); nothing when none is found, or none can be
 */
export default function DidYouMean(props: NewItemActionProps) {
  return (
    <Show when={isNamed(props.model)}>
      <Likely type={props.type} model={props.model} form={props.form} />
    </Show>
  );
}
