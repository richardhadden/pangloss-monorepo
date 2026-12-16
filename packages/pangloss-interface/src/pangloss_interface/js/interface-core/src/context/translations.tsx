import {
  createContext,
  createEffect,
  createMemo,
  createSignal,
  flush,
  isPending,
  onSettled,
  resolve,
  untrack,
  useContext,
} from "solid-js";
import type { Accessor, ParentProps } from "solid-js";
import type { ItemTexts, LoadTranslations, TranslationBundle } from "../types";

/** Where the language chosen is kept, so that it is the one next time */
const LANGUAGE_KEY = "pangloss.language";

/** What the words of the page are read through: see `useTranslations` */
export interface Translations {
  /** The language shown (the previous one, until the next has been loaded) */
  language: Accessor<string>;
  languages: Accessor<string[]>;
  /** True while the texts of another language are being fetched: the page fades its words meanwhile */
  loading: Accessor<boolean>;
  /** Show another language: its texts are fetched the first time (with the server function), and the page changes when they are here */
  setLanguage: (code: string) => Promise<void>;
  /**
   * The fixed text `key` of the interface, in the language. `english` is the text to use when
   * there is none (and what a page with no translations shows); `{name}` in a text is
   * replaced by `params.name`.
   */
  t: (key: string, english: string, params?: Record<string, string | number>) => string;
  /**
   * The same text in the project's default language, whatever the reader chose: for what is stored and read by
   * everyone (a label made for the reader, as comparison makes a judgement's). Absent where there is no provider
   */
  tDefault?: (key: string, english: string, params?: Record<string, string | number>) => string;
  /** The name of a model, in the singular or the plural (the name itself when it has no text) */
  modelName: (model: string, plural?: boolean) => string;
  /** Every name the model has: its own, and its names in all the languages (for searching the types) */
  modelNames: (model: string) => string[];
  /** The help text of a model, or else its description (empty if it has neither) */
  modelHelp: (model: string) => string;
  fieldName: (model: string, field: string) => string;
  /** A relation that other models make to this one, by its reverse name */
  incomingName: (model: string, reverse: string) => string;
  enumName: (name: string, plural?: boolean) => string;
  memberName: (name: string, member: string) => string;
  /**
   * What a fixed text a field is one of (`Literal["ground_failed", ...]`) is called, by the value stored: its
   * translation, or else the value as words ("Ground failed"). Never the value as it is stored
   */
  valueName: (model: string | undefined, field: string | undefined, value: string) => string;
  /**
   * The line a companion of an entity (`Entity.Meta(companions=...)`, by its name) has of its own over its section in
   * the form of a new entity, from `models.jsonc`; empty where it has none (the general line is then shown)
   */
  companionText: (entity: string, companion: string) => string;
}

/** A stored value as words, where it has no name: `ground_failed` is "Ground failed" (what is not a word of
 *  letters, digits and underscores is said as it is) */
export function valueWords(value: string): string {
  if (!/^[A-Za-z0-9]+(_[A-Za-z0-9]+)*$/.test(value)) return value;
  const words = value.replaceAll("_", " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
}

/** Replaces `{name}` in `text` by the parameters (one that is not given stays as it is) */
export function interpolate(text: string, params?: Record<string, string | number>): string {
  if (!params) return text;
  return text.replace(/\{(\w+)\}/g, (whole, name: string) =>
    Object.hasOwn(params, name) ? String(params[name]) : whole,
  );
}

/** What there is with no `TranslationsProvider`: the English given, and the names as they are */
const untranslated: Translations = {
  language: () => "en",
  languages: () => ["en"],
  loading: () => false,
  setLanguage: async () => {},
  t: (_key, english, params) => interpolate(english, params),
  modelName: (model) => model,
  modelNames: (model) => [model],
  modelHelp: () => "",
  fieldName: (_model, field) => field.replaceAll("_", " "),
  incomingName: (_model, reverse) => reverse.replaceAll("_", " "),
  enumName: (name) => name,
  memberName: (_name, member) => member,
  valueName: (_model, _field, value) => valueWords(value),
  companionText: () => "",
};

const TranslationsContext = createContext<Translations>(untranslated);

/**
 * The translations of the page. Pass the bundle of the default language as `initial` (it
 * is always there), and `load`, which fetches the bundle of another language: in the
 * application that is a `"use server"` function, so the texts of a language that nobody
 * chose are not sent to the browser. A language is fetched once, the first time it is
 * chosen; the page shows the previous one until it is here (while `loading()` is true), so
 * that it can fade its words out and back in. The choice is kept in `localStorage`. It is a
 * context, not module state, so that server-side renders do not share it.
 */
export function TranslationsProvider(
  props: ParentProps<{ initial: TranslationBundle; load: LoadTranslations }>,
) {
  // The language chosen last (each choice is one, the same again too: after one that could not be loaded)
  const [chosen, setChosen] = createSignal<string>(untrack(() => props.initial.language), { equals: false });
  // (each language fetched once: those fetched, by code)
  const fetched = new Map<string, TranslationBundle>();
  // The texts on show: those of the language chosen, once they are here. While they are being fetched the page keeps
  // the words it has (and `loading()` is true); a choice made meanwhile replaces it; one that cannot be fetched
  // leaves the page as it was
  const bundle = createMemo((shown?: TranslationBundle): TranslationBundle | Promise<TranslationBundle> => {
    const code = chosen();
    if (code === props.initial.language) return props.initial;
    const known = fetched.get(code);
    if (known) return known;
    return props.load(code).then(
      (texts) => {
        fetched.set(code, texts);
        return texts;
      },
      (error) => {
        console.error(`The ${code} translations could not be loaded`, error);
        return shown ?? props.initial;
      },
    );
  });
  const language = () => bundle().language;
  const loading = () => isPending(bundle);

  function setLanguage(code: string): Promise<void> {
    if (!props.initial.languages.includes(code)) return Promise.resolve();
    setChosen(code);
    // (once what is on show is what was chosen, or what was chosen since)
    flush();
    return resolve(bundle).then(() => undefined);
  }

  // The language last chosen (read once settled, so that the server-side render and the first client render agree)
  onSettled(() => {
    try {
      const saved = localStorage.getItem(LANGUAGE_KEY);
      if (saved) void setLanguage(saved);
    } catch {
      // (as above)
    }
  });

  // The page says which language it is in (for the reader, and so that CSS capitalises it correctly), and that
  // it is being changed (styles.css fades the page while it is)
  createEffect(
    () => ({ language: language(), loading: loading() }),
    ({ language, loading }) => {
      document.documentElement.lang = language;
      document.documentElement.toggleAttribute("data-translating", loading);
    },
  );
  // A language shown that was chosen is kept for next time (not the first: that is what the page was made in). The
  // last one kept is compared by hand: an effect runs again whenever its sources settle, even on the same value (a
  // language that could not be loaded leaves the one on show, and must not be kept as a choice)
  let kept = untrack(() => props.initial.language);
  createEffect(language, (code) => {
    if (code === kept) return;
    kept = code;
    try {
      localStorage.setItem(LANGUAGE_KEY, code);
    } catch {
      // (storage unavailable: the choice is just not remembered)
    }
  });

  const texts = (section: "models" | "enums", name: string): ItemTexts | undefined =>
    bundle()[section][name] ?? props.initial[section][name];
  const plural = (text: ItemTexts | undefined, fallback: string, wanted?: boolean) =>
    wanted ? text?.plural || text?.name || fallback : text?.name || fallback;
  const words = (name: string) => name.replaceAll("_", " ");

  const value: Translations = {
    language,
    languages: () => props.initial.languages,
    loading,
    setLanguage,
    t: (key, english, params) =>
      interpolate(bundle().ui[key] || props.initial.ui[key] || english, params),
    tDefault: (key, english, params) => interpolate(props.initial.ui[key] || english, params),
    modelName: (model, wanted) => plural(texts("models", model), model, wanted),
    modelNames: (model) => {
      const shown = texts("models", model);
      const all = [
        model,
        ...(props.initial.modelNames?.[model] ?? []),
        shown?.name,
        shown?.plural,
      ].filter((name): name is string => !!name);
      return [...new Set(all)];
    },
    modelHelp: (model) => texts("models", model)?.help || texts("models", model)?.description || "",
    fieldName: (model, field) =>
      texts("models", model)?.fields?.[field]?.name || words(field),
    incomingName: (model, reverse) =>
      texts("models", model)?.incoming?.[reverse]?.name || words(reverse),
    enumName: (name, wanted) => plural(texts("enums", name), name, wanted),
    memberName: (name, member) => texts("enums", name)?.members?.[member]?.name || member,
    valueName: (model, field, value) =>
      (model !== undefined && field !== undefined && texts("models", model)?.fields?.[field]?.values?.[value]) ||
      valueWords(value),
    companionText: (entity, companion) => texts("models", entity)?.companions?.[companion]?.text || "",
  };
  return <TranslationsContext value={value}>{props.children}</TranslationsContext>;
}

/**
 * The translations of the page: `const { t, modelName } = useTranslations()`. Without a
 * `TranslationsProvider` above it gives the English that is passed to `t`, so a component
 * works (and is tested) on its own.
 */
export function useTranslations(): Translations {
  return useContext(TranslationsContext);
}
