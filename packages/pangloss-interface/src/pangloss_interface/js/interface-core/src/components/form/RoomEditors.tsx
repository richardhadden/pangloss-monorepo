import { For, Loading, Show } from "solid-js";
import { useModules } from "../../context/modules";
import { userIsLoggedIn } from "../../context/session";
import { useTranslations } from "../../context/translations";
import { editorsOf, initialsOf } from "../../room/room";
import type { RoomEditor, RoomPresence } from "../../room/room";

/** The round icon of a person in a form several people edit: the letters of their name, dark, or an outline when `away` */
export function EditorIcon(props: { user: string; name: string | null; away?: boolean; title: string; href?: string; small?: boolean }) {
  const icon = () => [
    "flex items-center justify-center rounded-full border-[0.5px] leading-none font-medium tracking-normal normal-case select-none",
    props.small ? "size-5 text-[0.55rem]" : "size-6 text-[0.6rem]",
    props.away ? "border-slate-500 text-slate-500" : "border-slate-600 bg-slate-600 text-white",
  ];
  return (
    <Show
      when={props.href}
      fallback={
        <span class={icon()} title={props.title} aria-label={props.title} role="img">
          {initialsOf(props.user, props.name)}
        </span>
      }
    >
      {(href) => (
        <a href={href()} class={[...icon(), "hover:ring-1 hover:ring-slate-500"]} title={props.title} aria-label={props.title}>
          {initialsOf(props.user, props.name)}
        </a>
      )}
    </Show>
  );
}

/**
 * Who is in the form of an item several people edit, as a cell of the console (implementation_docs/live-editing-plan.md,
 * step 3.2): a small round icon for each person, with the letters of their name, and the name itself to a pointer
 * and a screen reader; a link to their page, if a module gives one. One person with the form open twice is one icon.
 * Someone whose tab cannot be seen is drawn as an outline. No colour of their own for each: colour says what a thing is for.
 */
export function RoomEditors(props: { present: readonly RoomPresence[]; self?: string }) {
  const { t } = useTranslations();
  const { userHref } = useModules();
  const editors = () => editorsOf(props.present, props.self);
  const said = (editor: RoomEditor) => {
    const name = editor.name ? `${editor.name} (${editor.user})` : editor.user;
    if (editor.self) return t("editor_you", "{name} (you)", { name });
    return editor.away ? t("editor_away", "{name} (away)", { name }) : name;
  };
  return (
    <Show when={editors().length > 0}>
      <ul
        aria-label={t("editors_here", "Editing now")}
        data-testid="console-editors"
        class="flex h-full shrink-0 items-center gap-1 border-l-[0.5px] border-slate-400/70 px-3"
      >
        <For each={editors()} keyed={(editor) => editor.user}>
          {(editor) => (
            <li data-testid="console-editor" data-user={editor().user} data-away={editor().away ? "" : undefined}>
              {/* (reading who is logged in may wait, so it has a boundary of its own) */}
              <Loading fallback={<EditorIcon user={editor().user} name={editor().name} away={editor().away} title={said(editor())} />}>
                <EditorIcon
                  user={editor().user}
                  name={editor().name}
                  away={editor().away}
                  title={said(editor())}
                  href={userIsLoggedIn() ? userHref(editor().user) : undefined}
                />
              </Loading>
            </li>
          )}
        </For>
      </ul>
    </Show>
  );
}
