import { createMemo, createSignal, Errored, For, isPending, latest, Loading, Show, untrack } from "solid-js";
import type { JSX } from "@solidjs/web";
import {
  createInBrowser,
  MenuSelect,
  SectionBar,
  sectionBarCaptionClass,
  useApi,
  useComponent,
  useModules,
  userIsLoggedIn,
  useSessionKey,
  useTranslations,
} from "@pangloss/interface-core";
import type { ItemSectionProps, ListedLabels } from "@pangloss/interface-core";
import { getSimilar } from "../api";
import type { SimilarAnswer, SimilarResult } from "../api";
import {
  ALL_TYPES,
  barWidth,
  listedOf,
  profileOptions,
  resultHref,
  sectionShown,
  similarityText,
  similarPath,
  similarQuery,
  SIMILAR_LIST,
  typeOptions,
} from "../similar";

const quiet = "text-sm text-slate-500";

// (the list's grid; its columns, with a last one for labels where a module gives them)
const GRID = "grid items-center justify-start gap-x-3 gap-y-2";

/** One item found: its chip, a bar as long as its similarity, and the figure; and where another module labels the
 *  list (`labelled`), a last cell for what it says of the item, after the figure, where its arrival moves nothing */
function Row(props: { result: SimilarResult; labelled: boolean; label: () => JSX.Element }) {
  const ReferenceChip = useComponent("ReferenceChip");
  const { t, language } = useTranslations();
  const figure = () => similarityText(props.result.similarity, language());
  return (
    // (in a narrow section, below `@lg`, each row is the chip on a line of its own and the rest under it, so that no
    // chip is squeezed to nothing beside the bar and the labels; wider, the cells of the list's grid)
    <li
      class={[
        "flex flex-wrap items-center gap-x-3 gap-y-1 @lg:grid @lg:grid-cols-subgrid",
        { "@lg:col-span-3": !props.labelled, "@lg:col-span-4": props.labelled },
      ]}
      data-testid="similar-row"
      data-similarity={String(props.result.similarity)}
    >
      <span class="min-w-0 basis-full">
        {/* (a document inside another: in the bands of the spaces it is in, and marked by what its path says of it,
            as a list shows it. A statement that is denied is not read as one that is asserted) */}
        <ReferenceChip
          type={props.result.type}
          label={props.result.label}
          href={resultHref(props.result)}
          spaces={props.result.meta?.semanticSpaces}
          path={props.result.meta?.path}
        />
      </span>
      {/* (slate only: a colour here would mean nothing) */}
      <span
        class="block h-1 w-24 bg-slate-200"
        role="meter"
        aria-valuemin={0}
        aria-valuemax={1}
        aria-valuenow={props.result.similarity}
        aria-label={t("vectors_similarity", "Similarity {value}", { value: figure() })}
      >
        <span class="block h-full bg-slate-500" style={{ width: barWidth(props.result.similarity) }} />
      </span>
      <span class="text-xs text-slate-500 tabular-nums" aria-hidden="true">
        {figure()}
      </span>
      <Show when={props.labelled}>
        {/* (one line, cut where the room ends: a label never makes its row taller; stacked, its line is as tall as a
            chip from the start, so that nothing moves when the labels come) */}
        <span class="flex min-h-7.5 min-w-0 flex-1 items-center gap-1.5 overflow-hidden whitespace-nowrap" data-testid="similar-labels">
          {props.label()}
        </span>
      </Show>
    </li>
  );
}

/** A menu in the section's bar, after a caption that says what it chooses; the pointer on either says more */
function Captioned(props: { caption: string; help: string; children: JSX.Element }) {
  return (
    <div class="flex items-center gap-2" title={props.help} data-testid="similar-menu">
      <span class={sectionBarCaptionClass}>{props.caption}</span>
      {props.children}
    </div>
  );
}

/**
 * The menus of the section's bar, each after its caption: of the profile (when there are several: what the
 * similarity is measured by) and of the type (when there are groups: which similar items are listed)
 */
function Menus(props: {
  answer: SimilarAnswer;
  profile: string | undefined;
  group: string;
  onProfile: (profile: string) => void;
  onGroup: (group: string) => void;
}) {
  const { t, modelName } = useTranslations();
  return (
    <>
      <Show when={props.answer.profiles.length > 1}>
        <Captioned
          caption={t("vectors_profile_caption", "Similar by")}
          help={t(
            "vectors_profile_help",
            "What makes two items similar. Each profile weighs differently what an item is, what it is connected to, its name and its dates.",
          )}
        >
          <MenuSelect
            label={t("vectors_profile", "Profile")}
            look="small"
            options={profileOptions(props.answer.profiles)}
            value={props.profile ?? props.answer.profiles[0]}
            onChoose={props.onProfile}
          />
        </Captioned>
      </Show>
      <Show when={props.answer.groups.length > 0}>
        <Captioned
          caption={t("vectors_type_caption", "Show")}
          help={t("vectors_type_help", "Which similar items are listed: of every type, or of one type only.")}
        >
          <MenuSelect
            label={t("vectors_type", "Type")}
            look="small"
            options={typeOptions(props.answer.groups, t("vectors_all_types", "All types"), modelName)}
            value={props.group}
            onChoose={props.onGroup}
          />
        </Captioned>
      </Show>
    </>
  );
}

/**
 * The items most like this one (`itemSections.Similar`), after the item's contents, on the page of every document and
 * entity, a head's or a nested document's: nearest first, each a chip with a bar of its similarity. The menus in its
 * bar, each after a caption that says what it is, choose the profile and narrow to a type (a group); a choice
 * changes the request, not the address.
 *
 * It reads `GET /api/{type}/{id}/similar` itself, directly in a memo: the boundary is the one `ItemSections` gives
 * every section (a boundary of its own, nested in that one, hydrated wrongly), so nothing shows until the answer has
 * come, and it never shows before what refers to the item. Read again on login and logout (`useSessionKey`): what a
 * reader may see among the results is not the same. An item whose class has no vectors shows nothing at all.
 *
 * On an entity's page only what is very similar is listed (the answer's `listedFrom`: a likely duplicate), and with
 * nothing that similar there is no section; a document's page lists everything.
 *
 * Another module may say something of what is listed (`listLabels` of the list `"similar"`: comparison labels each
 * statement with its relation to this one): its component is drawn in the browser only, after the list, in a boundary
 * of its own, and tells the section what it read; each row then has its label at its end. With no such module, or none that applies to the
 * item's class, the section is as it would be without them: no place kept, nothing asked.
 */
export default function SimilarSection(props: ItemSectionProps) {
  const api = useApi();
  const session = useSessionKey();
  const { t } = useTranslations();
  const loggedIn = createMemo(() => userIsLoggedIn());
  const inBrowser = createInBrowser();
  // (what labels the list, for this item's class: known as the page is drawn, so that its place is kept)
  const modules = useModules();
  const labellers = createMemo(() => modules.listLabels(SIMILAR_LIST, props.model));
  const labelled = () => labellers().length > 0;
  // (what each has told, by the labeller's name, of this item only: a link to another item's page draws this section
  // again with new props, not anew, and what was read of the last item's list is not this one's)
  const [told, setTold] = createSignal<ReadonlyMap<string, ListedLabels | undefined>>(new Map());
  const reads = createMemo(() =>
    labellers().map(({ name }) => {
      const found = told().get(name);
      return { name, read: found?.of === props.id ? found : undefined };
    }),
  );
  // (none chosen: the API's default profile, and all types, even where the item's class is in one group)
  const [profile, setProfile] = createSignal<string | undefined>();
  const [group, setGroup] = createSignal(ALL_TYPES);
  // (on a login or a logout the page reads its item again, and the same item's similar items are asked for at once,
  // beside it, with the type and id it had (`latest`, while the item is being read), not once it has come; otherwise,
  // as a link to another item's page, with the item's when it has come. A read made again with the same of everything
  // (as when the item has come again) is handed the one already made, not asked again: so there is no second request,
  // and Solid's development build sees it begun beside the item, not after it (`[ASYNC_WATERFALL]`: the item, then
  // this, then comparison's labels))
  const settledOr = (read: () => string) => (isPending(read) ? latest(read) : read());
  let asked: { who: string | undefined; key: string; read: Promise<SimilarAnswer> } | undefined;
  const answer = createMemo(() => {
    const who = session();
    const again = asked !== undefined && asked.who !== who;
    const type = again ? settledOr(() => props.type) : props.type;
    const id = again ? settledOr(() => props.id) : props.id;
    const query = similarQuery(profile(), group());
    const key = JSON.stringify([who ?? null, type, id, query]);
    if (asked?.key !== key) asked = { who, key, read: getSimilar(api, similarPath(type, id), query) };
    return asked.read;
  });
  // (what the page lists: on an entity's page only what is very similar, `listedFrom`)
  const results = createMemo(() => listedOf(answer().results, answer().listedFrom));
  const chosen = () => profile() !== undefined || group() !== ALL_TYPES;
  // (what the labellers are told is listed: the same array while the answer is)
  const items = createMemo(() => results().map((result) => ({ id: result.id, type: result.type })));
  const read = (name: string, found: ListedLabels | undefined) => setTold((was) => new Map(was).set(name, found));
  const labelOf = (id: string) => () => reads().map((each) => each.read?.label(id));
  return (
    <Show when={sectionShown(answer(), results().length, chosen())}>
      <section class="@container" data-testid="similar-section">
        <SectionBar
          controls={
            (answer().profiles.length > 1 || answer().groups.length > 0) && (
              <Menus answer={answer()} profile={profile()} group={group()} onProfile={setProfile} onGroup={setGroup} />
            )
          }
        >
          {t("vectors_heading", "Similar")}
        </SectionBar>
        <Show
          when={answer().status !== "pending"}
          fallback={<p class={quiet}>{t("vectors_pending", "Not worked out yet")}</p>}
        >
          <Show when={results().length > 0} fallback={<p class={quiet}>{t("vectors_none", "Nothing similar found")}</p>}>
              {/* (a grid: the chips are one column, the bars another; and the labels, where a module gives them. In a
                  narrow section, one column, each row stacked: `Row`) */}
              <ul
                class={[
                  GRID,
                  "grid-cols-[minmax(0,1fr)]",
                  {
                    "@lg:grid-cols-[minmax(0,max-content)_auto_auto]": !labelled(),
                    // (the labels take what room is left, so that their arrival squeezes no chip; and are never squeezed
                    // out by a long chip: their column has a least width that is not theirs (so nothing moves when
                    // they come), in which a longer label is cut short, and the chip gives way to it)
                    "@lg:grid-cols-[minmax(0,max-content)_auto_auto_minmax(min(12rem,30%),1fr)]": labelled(),
                  },
                ]}
              >
                <For each={results()} keyed={(result) => result.id}>
                  {(result) => <Row result={result()} labelled={labelled()} label={labelOf(result().id)} />}
                </For>
              </ul>
          </Show>
          <Show when={answer().status === "rebuild_due" && loggedIn()}>
            <p class={[quiet, "mt-3"]}>{t("vectors_rebuild_due", "The similarity data is due for a rebuild")}</p>
          </Show>
        </Show>
        {/* (what labels the list: read in the browser once the list is drawn, each in a boundary of its own, made anew
            for each item (so that one that failed on the page before is tried again), drawing nothing; one that fails
            leaves the list as it is, and says why in the console) */}
        <Show when={labelled() && inBrowser()}>
          <For each={labellers()} keyed={(labeller) => labeller.name}>
            {(labeller) => {
              const name = untrack(labeller).name;
              const Labeller = untrack(labeller).component;
              return (
                <Show when={props.id} keyed>
                  {(id) => (
                    <Errored
                      fallback={(error) => {
                        // (said in the browser's console, as a section of a module that failed is)
                        console.error(`A list labeller of an interface module (${name}) failed:`, error());
                        return null;
                      }}
                    >
                      <Loading fallback={null}>
                        <Labeller
                          list={SIMILAR_LIST}
                          type={props.type}
                          id={id}
                          model={props.model}
                          item={props.item}
                          items={items()}
                          onRead={(found) => read(name, found)}
                        />
                      </Loading>
                    </Errored>
                  )}
                </Show>
              );
            }}
          </For>
        </Show>
      </section>
    </Show>
  );
}
