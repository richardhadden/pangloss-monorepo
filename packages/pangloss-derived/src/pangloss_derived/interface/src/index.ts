import { defineModule } from "@pangloss/interface-core";

// The interface of derived facts: on an item's page, after its contents, what the rules derive about it, apart from
// what its documents say (`_derived` of its view), each fact with the rules and documents it rests on; and the same
// "why" of a line of a network graph (`slots.networkEdge`).
// (implementation_docs/interface-features.md)
export default defineModule({
  name: "pangloss_derived",
  requires: [],
  components: { ConvertPage: () => import("./components/ConvertPage") },
  itemSections: {
    Derived: () => import("./components/DerivedSection"),
    DerivedDocument: () => import("./components/DerivedDocumentSection"),
    DerivedFromThis: () => import("./components/DerivedFromThis"),
  },
  routes: [{ path: "/derived/convert/:type/:id/:to", component: "ConvertPage" }],
  // (in `pangloss_network`'s panel of a selected line: why the derived edges it stands for are there. Nothing reads
  // the place where that app is not installed)
  slots: { networkEdge: { DerivedWhy: () => import("./components/NetworkEdgeWhy") } },
});
