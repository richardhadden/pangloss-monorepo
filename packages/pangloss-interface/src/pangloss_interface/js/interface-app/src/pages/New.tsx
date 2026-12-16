import {
  PageTitle,
  blankItem,
  canCreate,
  firstParam,
  getModel,
  RequireLogin,
  useComponent,
  useModels,
  useStash,
  useTranslations,
  withCurrentReferences,
  startCompanionFor,
  Spinner,
  PageFrame,
} from "@pangloss/interface-core";
import type { FormData } from "@pangloss/interface-core";
import { useNavigate, useSearchParams } from "@solidjs/router";
import type { RouteProps } from "@solidjs/router";
import { createEffect, createSignal, Show, untrack } from "solid-js";
import { apiClient } from "../api";
import { useLeaveGuard } from "../leaving";
import { revalidateAll } from "../queries";

// What the form starts with: a blank item, one taken from the stash (`key`), or a companion of an entity that exists,
// with the entities it refers to brought up to date (`gone`: those no longer there, taken out)
interface Start {
  key?: string;
  value?: FormData;
  gone: { type: string; id: string; label?: string }[];
}

// Make a new Document or Entity: /Person/new. Only for someone logged in: without a login the
// log in dialog opens over the page, and giving up goes home. Saving goes to the new item.
// A type that cannot be made on its own (abstract, or `create_directly=False`) says so instead.
// `?stash=<key>`: go on with a stashed item (stashing one goes to the list of the type, where the stash is shown).
// `?companion=<name>&for=<Type>&id=<id>`: the companion `name` of that entity (the link in its console), its parts
// added and the entity in each (implementation_docs/companion-documents.md).
export default function NewItem(props: RouteProps<"/:type/new">) {
  const definitions = useModels();
  const model = () => getModel(definitions, props.params.type);
  const { t } = useTranslations();
  return (
    <>
      <PageTitle action={t("title_new", "New")} type={props.params.type} />
      <Show
        when={model() === undefined || canCreate(model()!)}
        fallback={
          <CannotCreate
            type={props.params.type}
            abstract={model()!.abstract}
            notWritten={model()!.writtenByPeople === false}
          />
        }
      >
        <NewItemForm {...props} />
      </Show>
    </>
  );
}

function NewItemForm(props: RouteProps<"/:type/new">) {
  const ItemForm = useComponent("ItemForm");
  const definitions = useModels();
  const navigate = useNavigate();
  const [search] = useSearchParams();
  const { t } = useTranslations();
  const stash = useStash();
  const guardLeaving = useLeaveGuard();
  const stashKey = () => (typeof search.stash === "string" && search.stash !== "" ? search.stash : undefined);
  // (a companion of an entity that exists: its name, the entity's type and id, and the type of the page, as one key)
  const companionKey = () => {
    const name = firstParam(search.companion);
    const of = firstParam(search.for);
    const id = firstParam(search.id);
    return name && of && id ? JSON.stringify([props.params.type, name, of, id]) : undefined;
  };
  // (the stash is the browser's: what is in it is read once settled, so the server renders "Loading" for it; and the
  // entity of a companion is asked for its label, in the browser too)
  const [start, setStart] = createSignal<Start | undefined>(
    untrack(() => (stashKey() || companionKey() ? undefined : { gone: [] })),
  );
  // (the stashed items of this type are shown beside the clipboard, while the page is about it)
  createEffect(
    () => props.params.type,
    (type) => stash?.showFor(type),
  );
  // (a blank form stays the one it is: it is not made again when nothing has changed)
  const blank = () => {
    const now = untrack(start);
    if (!now || now.key !== undefined || now.value !== undefined) setStart({ gone: [] });
  };
  // (what is asked of the form at its start: a stashed item, or else a companion)
  const asked = () => {
    const key = stashKey();
    if (key) return { stash: key };
    const companion = companionKey();
    return companion ? { companion } : undefined;
  };
  createEffect(
    () => JSON.stringify(asked() ?? null),
    (given) => {
      const wanted = JSON.parse(given) as { stash?: string; companion?: string } | null;
      const key = wanted?.stash;
      const entry = key ? untrack(() => stash?.get(key)) : undefined;
      let value = entry?.value;
      if (wanted?.companion) {
        const [type, name, of, id] = JSON.parse(wanted.companion) as string[];
        value = startCompanionFor(definitions, type!, name!, { type: of!, id: id! });
      }
      if (!value) {
        blank();
        return;
      }
      const from = value;
      setStart(undefined);
      let current = true;
      withCurrentReferences(apiClient(), definitions, from).then(
        (refreshed) => current && setStart({ key, value: refreshed.value, gone: refreshed.gone }),
        // (the API cannot be asked: the item as it was; saving it will say what is wrong)
        () => current && setStart({ key, value: from, gone: [] }),
      );
      return () => {
        current = false;
      };
    },
  );
  return (
    <RequireLogin onCancel={() => navigate("/", { replace: true })}>
      <PageFrame>
        <Show when={start()} keyed fallback={<p class="pt-2 text-slate-500"><Spinner class="size-5" /></p>}>
          {(begin) => (
            <ItemForm
              type={props.params.type}
              initial={begin.value ?? blankItem(definitions, props.params.type)}
              baseline={begin.value ? blankItem(definitions, props.params.type) : undefined}
              stashed={begin.key ? { key: begin.key, gone: begin.gone } : undefined}
              guardLeaving={guardLeaving}
              onSaved={(saved) => {
                void revalidateAll();
                navigate(`/${saved.type}/${encodeURIComponent(saved.id)}`);
              }}
              onCancel={() => navigate(`/${props.params.type}`)}
              onStashed={() => navigate(`/${props.params.type}`)}
            />
          )}
        </Show>
      </PageFrame>
    </RequireLogin>
  );
}

function CannotCreate(props: { type: string; abstract: boolean; notWritten: boolean }) {
  const Console = useComponent("Console");
  const { t, modelName } = useTranslations();
  return (
    <PageFrame>
      <Console type={props.type} list />
      <p data-testid="cannot-create">
        {props.abstract
          ? t(
              "cannot_create_abstract",
              "{type} is an abstract type: a new one is made as one of its types.",
              { type: modelName(props.type) },
            )
          : props.notWritten
            ? t("cannot_create_not_written", "A {type} is not made by hand: it is made and kept by what derives it.", {
                type: modelName(props.type),
              })
            : t(
              "cannot_create_directly",
              "{type} cannot be made on its own, only as part of another document.",
              { type: modelName(props.type) },
            )}
      </p>
    </PageFrame>
  );
}
