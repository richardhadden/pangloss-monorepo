import { defineModule } from "@pangloss/interface-core";
import { shortPage } from "./collapse";
import { sealLabel } from "./seal";

// The demo's own interface module: what a project can add to the interface for its own models, one of each kind.
// - `ResearchNote` has its own list page (`NoteList`: the notes as cards, with the start of their text) and item page
//   (`NotePage`: the text as prose, what it is about as chips);
// - `Seal` has its own view card (`SealCard`: one line in the reader's language) and edit card (`SealEditor`: its
//   fields, under the label they make);
// - `AtPage` is folded into its source's chip where the page is short (`collapseRules.short_page`);
// - a seal's label is said by `labelFormatters.seal`, as the Python formatter `demo_app:seal` says it.
// Each is named from models.py (`InterfaceMeta(...)`, `Formatter("demo_app:seal")`); the words are in
// demo_app/translations/ui.jsonc.
export default defineModule({
  name: "demo_app",
  requires: [],
  components: {
    NoteList: () => import("./components/NoteList"),
    NotePage: () => import("./components/NotePage"),
    SealCard: () => import("./components/SealCard"),
    SealEditor: () => import("./components/SealEditor"),
  },
  collapseRules: {
    short_page: shortPage,
  },
  labelFormatters: {
    seal: (value) => sealLabel(value),
  },
  routes: [],
});
