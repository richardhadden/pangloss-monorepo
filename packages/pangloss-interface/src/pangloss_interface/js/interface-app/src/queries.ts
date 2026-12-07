// What the pages read, as the router's `query`: each is cached by its name and arguments
// (on the server for one request; in the browser for a few seconds, then while it is used),
// so two components asking for the same thing share one request, and `revalidate` can
// ask again. The arguments have to be plain values, as they make the key.
import {
  compileRequest,
  decodeSearchForm,
  getCurrentUser,
  getItem,
  getModel,
  listItems,
  searchItems,
  firstParam,
} from "@pangloss/interface-core";
import type { ListOrder, ModelDefinitions } from "@pangloss/interface-core";
import { query, revalidate } from "@solidjs/router";
import { isServer } from "@solidjs/web";
import { apiClient } from "./api";

/** How many items a list asks for at a time (a page); more are asked for as it is scrolled */
export const LIST_PAGE_SIZE = 50;

/** `InterfaceMeta(list_used_only=...)`: not for this type; only what is used, with the counts; everything, with the counts */
export type ListUses = "none" | "used" | "all";

/** What a list of the type asks for, with `?all=1` in the address or not */
export function usesOf(definitions: ModelDefinitions, type: string, showAll: boolean): ListUses {
  if (!getModel(definitions, type)?.interfaceMeta?.listUsedOnly) return "none";
  return showAll ? "all" : "used";
}

/**
 * A page of the list of a type: searched by the text `q` (deeply, with `deep`), or, with a `request` (the search
 * form's `where` and order, as JSON: `requestOf`), by that, which has the words of `q` in it already
 */
export const listQuery = query(
  (
    type: string,
    q: string,
    deep: boolean,
    request: string,
    page: number,
    uses: ListUses,
    order: ListOrder | "",
    // (what the modules' controls narrow the list by, as JSON: `filtersKey`; "" for nothing)
    filters: string,
  ) => {
    const wanted = {
      usedOnly: uses === "used",
      useCounts: uses !== "none",
      filters: filters ? (JSON.parse(filters) as Record<string, string>) : undefined,
    };
    if (!request)
      return listItems(apiClient(), type, { q, deep, page, pageSize: LIST_PAGE_SIZE, order: order || undefined, ...wanted });
    const { where, orderBy } = JSON.parse(request);
    return searchItems(apiClient(), { type, where, orderBy, page, pageSize: LIST_PAGE_SIZE, ...wanted });
  },
  "list",
);

/** The search form in the address, with the words of `q`, as JSON for `listQuery` ("" if it has no condition nor order) */
export function requestOf(type: string, form: string, q: string): string {
  const request = compileRequest(decodeSearchForm(form, type), q);
  return request ? JSON.stringify(request) : "";
}

// (the item alone: without what refers to it, and without what the installed apps add to its view, each of which
// the page's parts read for themselves (`IncomingRelations`, a module's `itemSections`), so that the item is on show
// at once however much refers to it)
export const itemQuery = query(
  (type: string, id: string) => getItem(apiClient(), type, id, { incomingLimit: 0, extras: false }),
  "item",
);

/**
 * Who is logged in, or undefined. `revalidateAll()` after logging in or out.
 * The browser also refreshes an access cookie that has run out; the server cannot, as it
 * cannot give the browser the new cookie.
 */
export const sessionQuery = query(
  () => getCurrentUser(apiClient(), { refresh: !isServer }),
  "session",
);

/**
 * Asks again for everything on show, after logging in or out: what a person may see depends on
 * who they are (a list of documents that are not published yet is empty until someone logs in), and
 * the queries of the interface modules are read again as well.
 */
export function revalidateAll() {
  return revalidate();
}

/**
 * The search in the address of a list (`?q=rome&deep=1`, the search form's `?form={...}`, and `?order=recent`), as the list query takes
 * it. (A parameter given more than once is the first.) The list page and its preload read it alike.
 */
export function searchOf(search: Record<string, string | string[] | undefined>) {
  return {
    q: firstParam(search.q) ?? "",
    deep: firstParam(search.deep) === "1",
    form: firstParam(search.form) ?? "",
    all: firstParam(search.all) === "1",
    order: orderOf(firstParam(search.order)),
  };
}

/** The orders a list goes through, from its own (""): the newest made first; what was last made or changed first; the same last */
export const LIST_ORDERS: (ListOrder | "")[] = ["", "recent", "oldest"];

/** The order in the address of a list (`?order=recent`); anything else is the list's own, "" */
export function orderOf(value: string | undefined): ListOrder | "" {
  return value === "recent" || value === "oldest" ? value : "";
}

/** The order after this one, round again after the last */
export function nextOrder(order: ListOrder | ""): ListOrder | "" {
  return LIST_ORDERS[(LIST_ORDERS.indexOf(order) + 1) % LIST_ORDERS.length];
}

/** What narrows a list (`listFiltersOf`), as a plain value for `listQuery`: "" for nothing */
export function filtersKey(filters: Record<string, string>): string {
  return Object.keys(filters).length > 0 ? JSON.stringify(filters) : "";
}

/** The order a list is asked for in: the address's, unless something is searched for (what is found has its own) */
export function orderAsked(order: ListOrder | "", q: string, request: string): ListOrder | "" {
  return q.trim() === "" && request === "" ? order : "";
}

/**
 * The item at the top of a list when it was last looked at (`?at=40`), which the list starts from,
 * so that only the page it is on is asked for first: 0 if there is none.
 */
export function startOf(search: Record<string, string | string[] | undefined>) {
  const value = Array.isArray(search.at) ? search.at[0] : search.at;
  const at = Number.parseInt(value ?? "", 10);
  return Number.isFinite(at) && at > 0 ? at : 0;
}

/** The page of a list that the item at that index is on (counting from 1, as the API does) */
export function pageOf(index: number) {
  return Math.floor(index / LIST_PAGE_SIZE) + 1;
}
