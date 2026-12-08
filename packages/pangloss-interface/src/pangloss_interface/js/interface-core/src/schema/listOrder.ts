import type { ListOrder, ModelKind } from "../types";

/** Every order a list that is not searched can be asked for */
export const LIST_ORDERS: readonly ListOrder[] = ["label", "newest", "recent", "oldest"];

/**
 * The order of a list of a type when none is asked for: by the labels for an entity, the newest made first for
 * anything else. (As the API decides it: `default_list_order` in `pangloss_models.search`; change both together)
 */
export function defaultOrderOf(kind: ModelKind | undefined): ListOrder {
  return kind === "Entity" ? "label" : "newest";
}

/** The order in the address of a list (`?order=recent`), or "" for none: the type's own (anything else is none) */
export function orderOf(value: string | undefined): ListOrder | "" {
  return (LIST_ORDERS as readonly string[]).includes(value ?? "") ? (value as ListOrder) : "";
}

/** The orders a list offers, its own first, then the other of the labels and the newest, then by the last change */
export function ordersOffered(defaultOrder: ListOrder): ListOrder[] {
  return [defaultOrder, ...LIST_ORDERS.filter((order) => order !== defaultOrder)];
}

/**
 * What the address says of an order chosen: nothing (null) for the type's own, so that the address of a list in its
 * own order is the same whichever way it was reached
 */
export function orderParam(order: ListOrder, defaultOrder: ListOrder): ListOrder | null {
  return order === defaultOrder ? null : order;
}

/**
 * The order a list is asked for in: the address's, unless something is searched for (what is found has its own);
 * "" asks for none, the type's own
 */
export function orderAsked(order: ListOrder | "", q: string, request: string): ListOrder | "" {
  return q.trim() === "" && request === "" ? order : "";
}
