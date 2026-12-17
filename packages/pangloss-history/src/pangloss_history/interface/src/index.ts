import { defineModule } from "@pangloss/interface-core";
import CitedVersions from "./components/CitedVersions";

// The interface of history: a button in the console of an item that has history, which opens a panel of its versions;
// a version slides out beside it, and can be restored; and a page that shows every version side by side, with what
// changed marked, /<type>/<id>/history. (implementation_docs/history.md) Under each entry of the panel, what other
// modules give the place `historyEntry` (`HistoryEntryProps`): a way to undo what another module recorded there. Beside
// a citation "changed since cited", a link to the versions of what it cites from the one it cited (`partActions`).
export default defineModule({
  name: "pangloss_history",
  requires: [],
  places: ["historyEntry"],
  components: {
    HistoryPage: () => import("./components/HistoryPage"),
  },
  consoleActions: {
    History: { loggedIn: true, load: () => import("./components/HistoryAction") },
  },
  routes: [{ path: "/:type/:id/history", component: "HistoryPage" }],
  partActions: { CitedVersions },
});
