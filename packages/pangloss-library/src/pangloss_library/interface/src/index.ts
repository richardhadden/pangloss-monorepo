import { defineModule } from "@pangloss/interface-core";
import { SuggestionText } from "./components/SuggestionText";
import { SuggestionUris } from "./components/SuggestionUris";

export default defineModule({
  name: "pangloss_library",
  requires: [],
  components: {
    WeightedAlternativeCard: () => import("./components/WeightedAlternativeCard"),
  },
  // (in the form of an identification a toolchain suggested: what the source wrote and its URIs, shown and not changed)
  partActions: { SuggestionText, SuggestionUris },
  // (above an entity's contents: what it is said to be the same as, by statements with an `IdentityClaim()` relation)
  // (and, on a document's page for someone who may edit it: a denial of what could not have happened, "worth
  // recording?")
  itemNotices: {
    Identity: () => import("./components/IdentitySection"),
    ImpossibleDenial: () => import("./components/ImpossibleDenial"),
  },
  // (after them, on a statement that a class of expectation may cite: how expected it was, as people judged it; on an
  // entity's: the denied statements naming it that were likely or expected, "Expected, and not there")
  itemSections: {
    Expectations: () => import("./components/ExpectationsSection"),
    NotableAbsences: () => import("./components/NotableAbsences"),
  },
  routes: [],
  // (on the comparison of two entities before they are merged, where the module that draws it is installed: what the
  // statements of identity say against merging them)
  slots: {
    mergeComparison: { IdentityWarnings: () => import("./components/MergeWarnings") },
  },
});
