import { defineModule } from "@pangloss/interface-core";
import type { ApiClient } from "@pangloss/interface-core";

// The interface of a typology (an entity made by `class RoleTypology(Typology)`): its list page is the
// hierarchy as a tree, its item page shows where a type sits and what has it, and its card marks it as a
// type. `pangloss_typology` points the generated entity at these in its `InterfaceMeta`.
export default defineModule({
  name: "pangloss_typology",
  requires: [],
  components: {
    TypeTree: () => import("./components/TypeTree"),
    TypeItem: () => import("./components/TypeItem"),
    TypeCard: () => import("./components/TypeCard"),
  },
  routes: [],
  // (the form of a type that is also an entity of a class with types: the search for its type does not offer the
  // types above and below it. Nothing is loaded or asked for any other field of any other form)
  notOffered: ({ api, type, model, id, path }) =>
    path[0] === "hasType" && model.fields.some((field) => field.name === "is_subtype_of" && field.readOnly)
      ? import("./line").then((line) => line.typesInLine(api as ApiClient, type, id))
      : undefined,
  // (the type a new type is below, where it is made outside the tree: its own page, or the dialog of a relation)
  newItemFields: {
    Supertype: () => import("./components/NewTypeSupertype"),
  },
});
