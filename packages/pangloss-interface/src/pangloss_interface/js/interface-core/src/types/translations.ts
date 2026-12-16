/** The texts of one model or enum, in one language (what `pangloss interface translations gather` writes) */
export interface ItemTexts {
  name: string;
  plural: string;
  description?: string;
  help?: string;
  /** `values`: the names of the fixed texts a field is one of (`Literal["wax", "lead"]`), by the value stored */
  fields?: Record<string, { name: string; plural: string; help: string; values?: Record<string, string> }>;
  incoming?: Record<string, { name: string; plural: string; help: string }>;
  members?: Record<string, { name: string }>;
  /** (an entity) The line over the section of each of its companions, by the companion's name (empty: none of its own) */
  companions?: Record<string, { text: string }>;
}

/**
 * Everything in one language: what a server function sends when the language is asked for.
 * Where a text is missing in the language the gathered file already has the default
 * language's, so a bundle is complete.
 */
export interface TranslationBundle {
  language: string;
  /** The default language, and all the languages there are (the same in every bundle) */
  default: string;
  languages: string[];
  ui: Record<string, string>;
  models: Record<string, ItemTexts>;
  enums: Record<string, ItemTexts>;
  /**
   * Every name of each model (singular and plural) in every language, so that the types can be
   * searched for in any of them without sending the other languages' texts. Optional: a bundle
   * made without it searches the language shown and the default.
   */
  modelNames?: Record<string, string[]>;
}

export type LoadTranslations = (language?: string) => Promise<TranslationBundle>;
