import type { CollapseRule } from "@pangloss/interface-core";

/** How long a page reference may be and still be folded into its source's chip ("12", "fol. 3r", "pp. 101-104") */
export const SHORT_PAGE = 16;

/**
 * `demo_app:short_page`, the rule of `AtPage` (`InterfaceMeta(collapse="demo_app:short_page")`): a source cited at a
 * plain page is shown as the source's chip with the page after it; one cited at a longer place ("fol. 12r, in the
 * margin, in a later hand") keeps its block, where the place can be read. Asked only of an `AtPage` that holds one
 * source, on the item page (the form always shows the block).
 */
export const shortPage: CollapseRule = (item) => {
  const page = item.page;
  return typeof page === "string" && page.trim().length <= SHORT_PAGE && !page.includes("\n");
};
