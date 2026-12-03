import { PageTitle, useTranslations } from "@pangloss/interface-core";

// A draft (`/draft`): a page whose file name starts with `_` has an address and no link in the console, so a page can
// be written and looked at before anyone is led to it. Rename it (`20-Sources.tsx`) to link it
export default function Draft() {
  const { t } = useTranslations();
  return (
    <main class="mx-auto max-w-3xl px-6 py-12">
      <PageTitle section={t("page_draft", "Draft")} />
      <h1 class="text-4xl font-semibold tracking-tight text-slate-800">{t("page_draft", "Draft")}</h1>
      <p class="mt-8 leading-relaxed text-slate-700">
        {t(
          "demo_draft_text",
          "A page of the editors' that is not finished: it can be opened at its address, and no link leads to it yet. A guide to the sources of the demo will be written here.",
        )}
      </p>
    </main>
  );
}
