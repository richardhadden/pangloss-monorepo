import { httpStatus } from "@solidjs/web";
import { useSessionPending, useTranslations } from "../context";
import { PageTitle } from "./PageTitle";

/** The page for an address where there is nothing: also for a page that someone must not know is there */
export function NotFound() {
  const { t } = useTranslations();
  httpStatus(404);
  // (greyed and busy while the page is read again as a new session, as `PageFrame` is)
  const reading = useSessionPending();
  return (
    <main aria-busy={reading() ? "true" : undefined} class={["transition-opacity", { "opacity-50": reading() }]}>
      <PageTitle action={t("title_not_found", "Not found")} />
      <h1>{t("page_not_found", "Page not found")}</h1>
    </main>
  );
}
