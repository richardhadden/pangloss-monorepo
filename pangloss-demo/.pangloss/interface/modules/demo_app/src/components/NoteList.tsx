import { getItem, listItems, PageFrame, PageTitle, Pager, Spinner, useApi, useComponent, useSessionKey, useTranslations } from "@pangloss/interface-core";
import type { ListPageProps } from "@pangloss/interface-core";
import { createMemo, createSignal, Errored, For, Loading, Show } from "solid-js";
import { aboutOf, citedCount, excerptOf, hrefOf, titleOf } from "../notes";

/** Notes on a page of the list: each is read whole, for its text and what it is about */
export const NOTES_PAGE = 20;

// The list page of research notes (`InterfaceMeta(list_page="demo_app:NoteList")` on `ResearchNote`): the notes as
// cards, each its chip (a note needs no label: one without is named by the start of its text), what it is about as
// chips, the start of its text where there is more of it than the chip says, and how many places it cites. A list of the type gives only labels, so each note of the page is read
// whole, all at once; a page is twenty notes. The console's search searches as on any list.
export default function NoteList(props: ListPageProps) {
  const Console = useComponent("Console");
  const ErrorMessage = useComponent("ErrorMessage");
  const ReferenceChip = useComponent("ReferenceChip");
  const api = useApi();
  const { t } = useTranslations();
  // (what a reader may see changes when they log in or out)
  const session = useSessionKey();
  const [page, setPage] = createSignal(1);
  const notes = createMemo(async () => {
    session();
    const type = props.type;
    const asked = { q: props.search.query, deep: props.search.deep, page: page() };
    const listed = await listItems(api, type, { ...asked, pageSize: NOTES_PAGE });
    const items = await Promise.all(
      listed.results.map((note) => getItem(api, note.type, note.id, { incomingLimit: 0, extras: false })),
    );
    return { count: listed.count, items: items as unknown as Record<string, unknown>[] };
  });
  const pages = () => Math.max(1, Math.ceil(notes().count / NOTES_PAGE));
  return (
    <PageFrame>
      <PageTitle type={props.type} plural />
      <Console
        type={props.type}
        list
        query={props.search.query}
        deep={props.search.deep}
        onSearch={(search) => {
          setPage(1);
          props.onSearch(search);
        }}
        count={notes().count}
      />
      <Errored fallback={(error) => <ErrorMessage error={error()} />}>
        <Loading fallback={<p class="mx-6 pt-2 text-slate-500"><Spinner class="size-5" /></p>}>
          <Show
            when={notes().items.length > 0}
            fallback={<p class="mx-6 text-sm text-slate-500">{t("demo_notes_none", "No notes.")}</p>}
          >
            <ul class="mx-6 flex flex-col gap-3" data-testid="note-list">
              <For each={notes().items}>
                {(note) => (
                  <li
                    class="flex flex-col gap-2 rounded-xs border-[0.5px] border-slate-400/70 bg-white px-4 py-3"
                    data-testid="note-card"
                  >
                    <div class="flex flex-wrap items-center gap-1.5">
                      <ReferenceChip
                        type={String(note.type)}
                        label={titleOf(note) ?? t("demo_note_untitled", "Untitled note")}
                        href={hrefOf({ type: String(note.type), id: String(note.id) })}
                      />
                      <For each={aboutOf(note)}>
                        {(entity) => <ReferenceChip type={entity.type} label={entity.label} href={hrefOf(entity)} />}
                      </For>
                    </div>
                    <Show when={excerptOf(note.text) !== titleOf(note)}>
                      <p class="text-sm leading-relaxed text-slate-700">{excerptOf(note.text)}</p>
                    </Show>
                    <Show when={citedCount(note) > 0}>
                      <p class="text-xs font-semibold text-slate-500 uppercase select-none">
                        {t("demo_note_cites", "Places cited: {count}", { count: citedCount(note) })}
                      </p>
                    </Show>
                  </li>
                )}
              </For>
            </ul>
            <Pager page={page()} pages={pages()} onPage={setPage} />
          </Show>
        </Loading>
      </Errored>
    </PageFrame>
  );
}
