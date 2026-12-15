import { GlobalSearch, PageTitle, readableName, useModels, useSessionPending } from "@pangloss/interface-core";

// The homepage: the name of the project, and a box that searches everything
export default function Home() {
  const definitions = useModels();
  // (greyed and busy while the page is read again as a new session, as `PageFrame` is)
  const reading = useSessionPending();
  return (
    <main
      aria-busy={reading() ? "true" : undefined}
      class={["mx-auto flex max-w-4xl flex-col gap-10 px-6 pt-24 pb-12 transition-opacity", { "opacity-50": reading() }]}
    >
      <PageTitle />
      <h1 class="text-center text-7xl font-semibold tracking-tight wrap-break-word text-slate-800">
        {readableName(definitions.projectName ?? "Pangloss")}
      </h1>
      <GlobalSearch />
    </main>
  );
}
