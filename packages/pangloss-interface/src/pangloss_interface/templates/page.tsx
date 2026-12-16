import { PageTitle, usePagePending } from "@pangloss/interface-core";

export default function {{component}}() {
  // (greyed and busy while the page is read again after a login or logout, or a navigation to another page is held)
  const reading = usePagePending();
  return (
    <main
      aria-busy={reading() ? "true" : undefined}
      class={["mx-auto max-w-3xl px-6 py-12 transition-opacity", { "opacity-50": reading() }]}
    >
      <PageTitle section="{{title}}" />
      <h1 class="text-4xl font-semibold tracking-tight text-slate-800">{{title}}</h1>
    </main>
  );
}
