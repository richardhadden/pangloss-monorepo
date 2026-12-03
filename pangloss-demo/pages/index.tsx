import { GlobalSearch, PageTitle, readableName, useModels, useTranslations } from "@pangloss/interface-core";

const linkClass = "font-medium text-slate-900 underline underline-offset-2 hover:text-slate-600";

// The demo's homepage (made by `pangloss interface new-homepage`, then changed): the name of the project, what it is in
// a sentence, the box that searches everything, and the way to the tour of what it shows
export default function Home() {
  const definitions = useModels();
  const { t } = useTranslations();
  return (
    <main class="mx-auto flex max-w-4xl flex-col gap-10 px-6 pt-24 pb-12">
      <PageTitle />
      <div class="flex flex-col items-center gap-4">
        <h1 class="text-center text-7xl font-semibold tracking-tight wrap-break-word text-slate-800">
          {readableName(definitions.projectName ?? "Pangloss")}
        </h1>
        <p class="max-w-2xl text-center text-lg leading-relaxed text-slate-600">
          {t(
            "demo_home_intro",
            "A factoid database of Carolingian sources, about 770 to 830: what each source says of people, groups and places, and what has been made of it.",
          )}
        </p>
      </div>
      <GlobalSearch />
      <p class="text-center text-sm text-slate-600">
        <a href="/tour" class={linkClass} data-testid="home-tour">
          {t("demo_home_tour", "Take the tour: where each feature of Pangloss is seen in the demo")}
        </a>
      </p>
    </main>
  );
}
