import { defineModule } from "@pangloss/interface-core";

// The e2e project's own interface module (copied to `roles/interface/` by conftest.py): a card of its own for `Codex`,
// whose rows in a list are drawn by it (`InterfaceMeta(view_card="roles:CodexCard")`): `test_found_by.py`
export default defineModule({
  name: "roles",
  requires: [],
  components: {
    CodexCard: () => import("./components/CodexCard"),
  },
  routes: [],
});
