import {
  NavRowButton,
  numberBadgeClass,
  useApi,
  useCurrentUser,
  useSessionKey,
  useTranslations,
} from "@pangloss/interface-core";
import { createMemo, Show } from "solid-js";
import { brokenDescriptions } from "../api";

/** The link, when something is out of date: one answer of the route, the count alone (as `/admin` reads it) */
function WhenBroken() {
  const api = useApi();
  const session = useSessionKey();
  const { t } = useTranslations();
  const found = createMemo(() => {
    session();
    return brokenDescriptions(api, 1, 1);
  });
  return (
    <Show when={found().count > 0}>
      <section aria-label={t("criteria_nav_section", "Admin")} data-testid="nav-criteria-broken">
        <h2 class="px-3 pt-3 pb-1 text-xs text-slate-500">{t("criteria_nav_section", "Admin")}</h2>
        <NavRowButton href="/criteria/broken">
          <span class="min-w-0 truncate">{t("criteria_broken_title", "Descriptions out of date")}</span>
          <span class={numberBadgeClass}>{found().count}</span>
        </NavRowButton>
      </section>
    </Show>
  );
}

/**
 * In the navigation bar (`slots.nav`), for an admin only, and only when a description is out of date after a
 * migration: a link to the page that lists them (`/criteria/broken`), with how many there are. Read each time the bar
 * is opened (the bar draws its modules' parts only while it is expanded), and again on login and logout.
 */
export default function BrokenNavLink() {
  const isAdmin = createMemo(() => useCurrentUser()?.admin === true);
  return (
    <Show when={isAdmin()}>
      <WhenBroken />
    </Show>
  );
}
