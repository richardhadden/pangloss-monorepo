import type { ListField, ModelDefinition, ModelDefinitions } from "../types";

export function getModel(definitions: ModelDefinitions, name: string): ModelDefinition | undefined {
  return Object.hasOwn(definitions.models, name) ? definitions.models[name] : undefined;
}

/**
 * The list of URIs of something that can have them, an entity that takes URLs: it is not a field of the model (every
 * entity's API has it, as `urls`) but is edited and checked as one. Undefined for anything else.
 */
export function urlsField(model: ModelDefinition): ListField | undefined {
  if (model.kind !== "Entity" || !model.acceptUrlAsId) return undefined;
  return {
    kind: "list",
    name: "urls",
    key: "urls",
    item: { type: "str", format: "url" },
    description: null,
    dbField: false,
    readOnly: false,
    required: false,
    nullable: false,
    validators: [],
    itemValidators: [],
  };
}

/** A label short enough for the title of a window: cut at a word, if there is one near the end */
export function shortenLabel(text: string, length = 40): string {
  const whole = text.replace(/\s+/g, " ").trim();
  if (whole.length <= length) return whole;
  const cut = whole.slice(0, length);
  const word = cut.lastIndexOf(" ");
  return `${(word > length / 2 ? cut.slice(0, word) : cut).trimEnd()}…`;
}

/**
 * What to call an item where its label would be (the heading of its page, the console, the window's title): its label;
 * or, for one that has none (a class with `require_label=False`), the start of the first text field of its class that
 * has something in it, shortened as `shortenLabel` does. Undefined if neither: name it by its class (`modelName`), never
 * by its id
 */
export function itemTitle(
  definitions: ModelDefinitions,
  item: { type: string; label?: unknown; [key: string]: unknown },
  length = 60,
): string | undefined {
  if (typeof item.label === "string" && item.label.trim() !== "") return item.label;
  const model = getModel(definitions, item.type);
  for (const field of model?.fields ?? []) {
    // (a text of a kind, a URL or a uuid, is no name for it)
    if (field.key === "label" || field.kind !== "literal" || field.type.type !== "str" || field.type.format) continue;
    const value = item[field.key];
    if (typeof value === "string" && value.trim() !== "") return shortenLabel(value, length);
  }
  return undefined;
}

/**
 * What to call an item wherever it is shown to a person (a chip, a heading, a dialog's words): `itemTitle`, or, for
 * one that has neither a label nor a text (or a reference, which has no fields to read: only `type`, `id` and
 * `label`), the name of its class (`modelName` of `useTranslations`; `useItemName` has both). Never its id
 */
export function itemName<Item extends { type: string; label?: unknown }>(
  definitions: ModelDefinitions,
  modelName: (model: string) => string,
  item: Item,
  length?: number,
): string {
  // (a reference's interface has no index: its fields are read as the item's)
  return itemTitle(definitions, item as { type: string; label?: unknown; [key: string]: unknown }, length) ?? modelName(item.type);
}

// (what the name of a model is when the translations have no plural for it: an English stand-in)
function pluralOf(name: string): string {
  if (/(s|x|ch|sh)$/.test(name)) return `${name}es`;
  if (/[^aeiou]y$/.test(name)) return `${name.slice(0, -1)}ies`;
  return `${name}s`;
}

/** The name of a model in the plural, in the language of the page (given as `modelName` of `useTranslations`) */
export function pluralNameOf(modelName: (model: string, plural?: boolean) => string, type: string): string {
  const named = modelName(type, true);
  return named !== type ? named : pluralOf(modelName(type));
}

// (two that are not of the models, kept here and not in a file of their own: each file shared by the frame and by code
// loaded later is a request on every page)

/** A parameter of the address as the router gives it: given more than once, it is the first */
export function firstParam(value: string | string[] | undefined): string | undefined {
  return Array.isArray(value) ? value[0] : value;
}

/** The page of an item (`/TYPE/ID`), each part encoded: the one place the interface and its modules make it */
export function itemHref(item: { type: string; id: string }): string {
  return `/${encodeURIComponent(item.type)}/${encodeURIComponent(item.id)}`;
}

/**
 * A time (an ISO text, as the API sends it) as it is said in the language of the page; what cannot be read is left
 * as it came, and nothing is the empty text. `dateStyle`: how the day is written (`medium`: 5 Nov 2026)
 */
export function readableTime(
  value: string | null | undefined,
  language: string,
  dateStyle: "medium" | "long" = "medium",
): string {
  if (!value) return "";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString(language, { dateStyle, timeStyle: "short" });
}
