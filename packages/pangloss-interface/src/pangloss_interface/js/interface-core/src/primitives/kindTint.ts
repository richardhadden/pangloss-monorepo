import { getModel, spaceKindOf } from "../schema";
import type { Colour, ModelDefinitions, SpaceKind } from "../types";

// (whole class names, so that Tailwind finds them)
const TINTS: Record<Colour, string> = {
  slate: "bg-slate-200 text-slate-950",
  gray: "bg-gray-200 text-gray-950",
  zinc: "bg-zinc-200 text-zinc-950",
  neutral: "bg-neutral-200 text-neutral-950",
  stone: "bg-stone-200 text-stone-950",
  mauve: "bg-mauve-200 text-mauve-950",
  olive: "bg-olive-200 text-olive-950",
  mist: "bg-mist-200 text-mist-950",
  taupe: "bg-taupe-200 text-taupe-950",
  red: "bg-red-200 text-red-950",
  orange: "bg-orange-200 text-orange-950",
  amber: "bg-amber-200 text-amber-950",
  yellow: "bg-yellow-200 text-yellow-950",
  lime: "bg-lime-200 text-lime-950",
  green: "bg-green-200 text-green-950",
  emerald: "bg-emerald-200 text-emerald-950",
  teal: "bg-teal-200 text-teal-950",
  cyan: "bg-cyan-200 text-cyan-950",
  sky: "bg-sky-200 text-sky-950",
  blue: "bg-blue-200 text-blue-950",
  indigo: "bg-indigo-200 text-indigo-950",
  violet: "bg-violet-200 text-violet-950",
  purple: "bg-purple-200 text-purple-950",
  fuchsia: "bg-fuchsia-200 text-fuchsia-950",
  pink: "bg-pink-200 text-pink-950",
  rose: "bg-rose-200 text-rose-950",
};

/** The tint of a colour a model chose (`InterfaceMeta(colour=...)`), or "" if it chose none */
export function colourTint(colour: Colour | null | undefined): string {
  return colour ? TINTS[colour] : "";
}

// (a reified relation that is a document is coloured as a document)
const isDocument = (kind: string | undefined) => kind === "Document" || kind === "ReifiedRelationDocument";

/**
 * The tint behind the name of a type: the colour its model chose, or else by what kind of
 * model it is: Entities are blue and Documents (and reified relations that are documents) green.
 * The theme of the interface; anything that shows a type uses it. (Whole class names, so that
 * Tailwind finds them.)
 */
export function kindTint(kind: string | undefined, colour?: Colour | null): string {
  if (colour) return TINTS[colour];
  if (kind === "Entity") return "bg-sky-200 text-sky-950";
  if (isDocument(kind)) return "bg-green-200 text-green-950";
  return "";
}

// (the same colours, solid: a type that is chosen, among others to choose from, in white on its colour; a light hue
// (yellow, amber, lime), which would be brown so dark, is its bright colour with dark text instead)
const SOLIDS: Record<Colour, string> = {
  slate: "border-slate-800 bg-slate-700 text-white",
  gray: "border-gray-800 bg-gray-700 text-white",
  zinc: "border-zinc-800 bg-zinc-700 text-white",
  neutral: "border-neutral-800 bg-neutral-700 text-white",
  stone: "border-stone-800 bg-stone-700 text-white",
  mauve: "border-mauve-800 bg-mauve-700 text-white",
  olive: "border-olive-800 bg-olive-700 text-white",
  mist: "border-mist-800 bg-mist-700 text-white",
  taupe: "border-taupe-800 bg-taupe-700 text-white",
  red: "border-red-800 bg-red-700 text-white",
  orange: "border-orange-800 bg-orange-700 text-white",
  amber: "border-amber-700 bg-amber-400 text-amber-950",
  yellow: "border-yellow-700 bg-yellow-400 text-yellow-950",
  lime: "border-lime-700 bg-lime-400 text-lime-950",
  green: "border-green-800 bg-green-700 text-white",
  emerald: "border-emerald-800 bg-emerald-700 text-white",
  teal: "border-teal-800 bg-teal-700 text-white",
  cyan: "border-cyan-800 bg-cyan-700 text-white",
  sky: "border-sky-800 bg-sky-700 text-white",
  blue: "border-blue-800 bg-blue-700 text-white",
  indigo: "border-indigo-800 bg-indigo-700 text-white",
  violet: "border-violet-800 bg-violet-700 text-white",
  purple: "border-purple-800 bg-purple-700 text-white",
  fuchsia: "border-fuchsia-800 bg-fuchsia-700 text-white",
  pink: "border-pink-800 bg-pink-700 text-white",
  rose: "border-rose-800 bg-rose-700 text-white",
};

/**
 * A type chosen among others (a chip pressed): its colour, solid, the text white, and a darker frame. The colour its
 * model chose, or else by its kind, as `kindTint`; a type with neither is slate. (Whole class names, so that Tailwind
 * finds them.)
 */
export function kindSolid(kind: string | undefined, colour?: Colour | null): string {
  if (colour) return SOLIDS[colour];
  if (kind === "Entity") return SOLIDS.sky;
  if (isDocument(kind)) return SOLIDS.green;
  return SOLIDS.slate;
}

// (the same colours, lighter, for a semantic space: a box with no line round it)
const SPACE_TINTS: Record<Colour, string> = {
  slate: "bg-slate-400/15 text-slate-950",
  gray: "bg-gray-400/15 text-gray-950",
  zinc: "bg-zinc-400/15 text-zinc-950",
  neutral: "bg-neutral-400/15 text-neutral-950",
  stone: "bg-stone-400/15 text-stone-950",
  mauve: "bg-mauve-400/15 text-mauve-950",
  olive: "bg-olive-400/15 text-olive-950",
  mist: "bg-mist-400/15 text-mist-950",
  taupe: "bg-taupe-400/15 text-taupe-950",
  red: "bg-red-400/15 text-red-950",
  orange: "bg-orange-400/15 text-orange-950",
  amber: "bg-amber-400/15 text-amber-950",
  yellow: "bg-yellow-400/15 text-yellow-950",
  lime: "bg-lime-400/15 text-lime-950",
  green: "bg-green-400/15 text-green-950",
  emerald: "bg-emerald-400/15 text-emerald-950",
  teal: "bg-teal-400/15 text-teal-950",
  cyan: "bg-cyan-400/15 text-cyan-950",
  sky: "bg-sky-400/15 text-sky-950",
  blue: "bg-blue-400/15 text-blue-950",
  indigo: "bg-indigo-400/15 text-indigo-950",
  violet: "bg-violet-400/15 text-violet-950",
  purple: "bg-purple-400/15 text-purple-950",
  fuchsia: "bg-fuchsia-400/15 text-fuchsia-950",
  pink: "bg-pink-400/15 text-pink-950",
  rose: "bg-rose-400/15 text-rose-950",
};

// (for what is named as a space and is none among the models, by how deep it is)
const DEPTH_TINTS = [SPACE_TINTS.amber, SPACE_TINTS.violet, SPACE_TINTS.rose, SPACE_TINTS.teal];

/**
 * The tint of a semantic space of this colour (`spaceColour`), lighter than the tint of a type; with no colour, one
 * by how deep it is (`depth` 0 is the outermost).
 */
export function spaceTint(colour: Colour | null | undefined, depth: number): string {
  return colour ? SPACE_TINTS[colour] : DEPTH_TINTS[depth % DEPTH_TINTS.length]!;
}

// What a space says of what it holds, as a colour: for a space whose class chose none. Each kind its own, so that a
// band reads the same wherever it is drawn (a page, a form, the tab of a chip, a menu), and two kinds are told apart
// at a glance: what is denied in the red of a refusal, what is forbidden beside it, what is ordered and what is
// asserted in the greens, what must be and what may be apart from both, and a plain space (a report, a vision) in the
// one hue that says nothing of truth.
const KIND_COLOURS: Record<SpaceKind, Colour> = {
  denies: "rose",
  forbids: "orange",
  prescribes: "emerald",
  necessity: "indigo",
  possibility: "amber",
  asserts: "teal",
  plain: "violet",
};

/**
 * The colour of the semantic space `spaceName`: the one its model chose (`InterfaceMeta(colour=...)`), else its
 * kind's (`spaceKind`). `undefined` for a name that is not a space among the models.
 */
export function spaceColour(definitions: ModelDefinitions, spaceName: string): Colour | undefined {
  const chosen = getModel(definitions, spaceName)?.interfaceMeta?.colour;
  if (chosen) return chosen;
  const kind = spaceKindOf(definitions, spaceName);
  return kind ? KIND_COLOURS[kind] : undefined;
}

// (a band is sunk into the page, not raised from it as a chip or a bar is: a soft shadow inside its top edge, and
// the faintest line inside the rest, so that what is in a space reads as set into it, a level below what is round it,
// and a band is told from a tinted bar even where the two are the same hue. A whole class, so that Tailwind finds it)
const SUNK = "shadow-[inset_0_1.5px_3px_rgb(15_23_42/0.13),inset_0_0_0_0.5px_rgb(15_23_42/0.07)]";

/**
 * The band of the semantic space `spaceName` round what it holds: a flat, faint tint of its colour (`spaceColour`).
 * Wherever a space's band is drawn, it uses this, so the bands look alike, and a space is the same colour everywhere.
 * A band inside another of the same colour is darker by the one under it, which is how deep it is. (`depth`, 0 the
 * outermost, gives a colour only to a name that is no space among the models. The bands had a pattern by kind once,
 * lines and dots a pixel wide, which were a blur on an ordinary screen: the colour says the kind now, and the space's
 * name in the band.)
 */
export function spaceBand(definitions: ModelDefinitions, spaceName: string, depth: number): string {
  return `${spaceTint(spaceColour(definitions, spaceName), depth)} ${SUNK}`;
}

// (the same colours as a rule: the line down the side of what is nested in a form)
const RULES: Record<Colour, string> = {
  slate: "border-slate-400/60",
  gray: "border-gray-600/40",
  zinc: "border-zinc-600/40",
  neutral: "border-neutral-600/40",
  stone: "border-stone-600/40",
  mauve: "border-mauve-600/40",
  olive: "border-olive-600/40",
  mist: "border-mist-600/40",
  taupe: "border-taupe-600/40",
  red: "border-red-600/40",
  orange: "border-orange-600/40",
  amber: "border-amber-600/40",
  yellow: "border-yellow-600/40",
  lime: "border-lime-600/40",
  green: "border-green-600/40",
  emerald: "border-emerald-600/40",
  teal: "border-teal-600/40",
  cyan: "border-cyan-600/40",
  sky: "border-sky-600/40",
  blue: "border-blue-600/40",
  indigo: "border-indigo-600/40",
  violet: "border-violet-600/40",
  purple: "border-purple-600/40",
  fuchsia: "border-fuchsia-600/40",
  pink: "border-pink-600/40",
  rose: "border-rose-600/40",
};

/**
 * The rule down the left of a nested item in a form, in the colour of its type's tint: the
 * colour its model chose, else Entities sky and Documents (and reified relations that are
 * documents) green; anything else slate.
 */
export function kindRule(kind: string | undefined, colour?: Colour | null): string {
  if (colour) return RULES[colour];
  if (kind === "Entity") return RULES.sky;
  if (isDocument(kind)) return RULES.green;
  return "border-slate-400/60";
}

// (the same colours, very pale: the background of a page about an item of the type)
const PAGES: Record<Colour, string> = {
  slate: "bg-slate-50",
  gray: "bg-gray-50",
  zinc: "bg-zinc-50",
  neutral: "bg-neutral-50",
  stone: "bg-stone-50",
  mauve: "bg-mauve-50",
  olive: "bg-olive-50",
  mist: "bg-mist-50",
  taupe: "bg-taupe-50",
  red: "bg-red-50",
  orange: "bg-orange-50",
  amber: "bg-amber-50",
  yellow: "bg-yellow-50",
  lime: "bg-lime-50",
  green: "bg-green-50",
  emerald: "bg-emerald-50",
  teal: "bg-teal-50",
  cyan: "bg-cyan-50",
  sky: "bg-sky-50",
  blue: "bg-blue-50",
  indigo: "bg-indigo-50",
  violet: "bg-violet-50",
  purple: "bg-purple-50",
  fuchsia: "bg-fuchsia-50",
  pink: "bg-pink-50",
  rose: "bg-rose-50",
};

/**
 * The background of a page about a type (its list, an item of it, its form): the colour of its chip (`kindTint`),
 * very pale, so that it is plain what kind of page one is on. "" for a type with neither colour nor kind's colour.
 */
export function kindPage(kind: string | undefined, colour?: Colour | null): string {
  if (colour) return PAGES[colour];
  if (kind === "Entity") return PAGES.sky;
  if (isDocument(kind)) return PAGES.green;
  return "";
}
