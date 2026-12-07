import { ConsoleButton, MenuSelect, useApi, useSessionKey, useTranslations } from "@pangloss/interface-core";
import type { ListFilterProps, MenuOption } from "@pangloss/interface-core";
import { createMemo, Errored, Loading } from "solid-js";
import { getUsers } from "../api";
import type { UserSummary } from "../api";

/** The parameter of a list that asks for what one user made or changed (the API's own name for it) */
export const BY_PARAM = "by";

/** The name a user is chosen by: their full name, with the username where the two differ */
export function nameOf(user: UserSummary): string {
  return user.fullName && user.fullName !== user.username ? `${user.fullName} (${user.username})` : user.username;
}

/**
 * What the menu offers: anyone (no user asked for), then the people, then the toolchains, each group by name. A user
 * in the address whom the directory does not have is offered too, so that the menu says who the list is of
 */
export function optionsOf(
  users: readonly UserSummary[],
  chosen: string | undefined,
  words: { anyone: string; people: string; toolchains: string },
): MenuOption[] {
  const byName = (a: UserSummary, b: UserSummary) => nameOf(a).localeCompare(nameOf(b));
  const known = users.some((user) => user.username === chosen);
  const people = [...users.filter((user) => user.kind !== "toolchain"), ...(chosen && !known ? [{ username: chosen }] : [])];
  const toolchains = users.filter((user) => user.kind === "toolchain");
  return [
    { value: "", label: words.anyone },
    ...people.sort(byName).map((user) => ({ value: user.username, label: nameOf(user), group: words.people })),
    ...toolchains.sort(byName).map((user) => ({ value: user.username, label: nameOf(user), group: words.toolchains })),
  ];
}

/**
 * In the console of a list (a `listFilters` entry, for someone logged in): a button that shows only what the reader
 * made or has changed, and beside it a menu that chooses anyone else to show that of. Both set the one parameter, so
 * the button is pressed, and the menu says the reader's name, while the list is of what the reader made or changed.
 */
export default function ListByFilter(props: ListFilterProps) {
  const api = useApi();
  const { t } = useTranslations();
  // (who is logged in, read here: a click has no context to read it from)
  const me = useSessionKey();
  const chosen = () => props.values[BY_PARAM];
  const users = createMemo(() => getUsers(api));
  const words = () => ({
    anyone: t("users_by_anyone", "Anyone"),
    people: t("users_by_people", "People"),
    toolchains: t("users_by_toolchains", "Toolchains"),
  });
  const choose = (username: string | undefined) => props.set({ [BY_PARAM]: username || null });
  return (
    <>
      <ConsoleButton
        label={t("users_by_me", "Made or changed by me")}
        pressed={chosen() !== undefined && chosen() === me()}
        onClick={() => choose(chosen() === me() ? undefined : me())}
      >
        {/* (a person) */}
        <svg
          viewBox="0 0 24 24"
          class="size-5 select-none fill-none stroke-current stroke-[1.5]"
          stroke-linecap="square"
          aria-hidden="true"
        >
          <circle cx="12" cy="8" r="3.5" />
          <path d="M5 20c0-3.9 3.1-6.5 7-6.5s7 2.6 7 6.5" />
        </svg>
      </ConsoleButton>
      <div class="flex h-full shrink-0 items-center border-l-[0.5px] border-slate-400/70 px-2 font-normal normal-case">
        {/* (the directory may wait, or fail: the menu then offers anyone, and whoever the address names) */}
        <Errored
          fallback={
            <ByMenu options={optionsOf([], chosen(), words())} chosen={chosen()} onChoose={choose} />
          }
        >
          <Loading
            fallback={
              <ByMenu options={optionsOf([], chosen(), words())} chosen={chosen()} onChoose={choose} />
            }
          >
            <ByMenu options={optionsOf(users(), chosen(), words())} chosen={chosen()} onChoose={choose} />
          </Loading>
        </Errored>
      </div>
    </>
  );
}

function ByMenu(props: { options: MenuOption[]; chosen: string | undefined; onChoose: (username: string) => void }) {
  const { t } = useTranslations();
  return (
    <MenuSelect
      label={t("users_by", "Made or changed by")}
      look="small"
      class="w-40"
      over
      options={props.options}
      value={props.chosen ?? ""}
      onChoose={props.onChoose}
    />
  );
}
