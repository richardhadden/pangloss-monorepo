import { defineModule } from "@pangloss/interface-core";

// The interface of the names: in the form of a new item of a class that has names (`extras.named`), on its own page and
// in the dialog of a relation's field, the items already there by a name like the one typed ("Did you mean…?"), so
// that one is not made twice (implementation_docs/names.md, "Did you mean…?")
export default defineModule({
  name: "pangloss_names",
  requires: [],
  components: {},
  routes: [],
  newItemFields: {
    DidYouMean: () => import("./components/DidYouMean"),
  },
});
