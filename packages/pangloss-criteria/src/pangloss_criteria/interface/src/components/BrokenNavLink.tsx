import {
  NavPartLink,
  NavPartSection,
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
    // (drawn only while something is out of date: only then is the link matched by the bar's filter and reached by its
    // arrows, `NavPartLink`)
    <Show when={found().count > 0}>
      <NavPartSection title={t("criteria_nav_section", "Admin")} data-testid="nav-criteria-broken">
        <NavPartLink href="/criteria/broken" label={t("criteria_broken_title", "Descriptions out of date")}>
          <span class="min-w-0 truncate">{t("criteria_broken_title", "Descriptions out of date")}</span>
          <span class={numberBadgeClass}>{found().count}</span>
        </NavPartLink>
      </NavPartSection>
    </Show>
  );
}

/**
 * In the navigation bar (`slots.nav`), for an admin only, and only when a description is out of date after a
 * migration: a link to the page that lists them (`/criteria/broken`), with how many there are. Read each time the bar
 * is opened (the bar draws its modules' parts only while it is expanded), and again on login and logout. The bar's
 * filter box matches it by "Descriptions out of date", and its arrow keys reach it, while it is there.
 */
export default function BrokenNavLink() {
  const isAdmin = createMemo(() => useCurrentUser()?.admin === true);
  return (
    <Show when={isAdmin()}>
      <WhenBroken />
    </Show>
  );
}
