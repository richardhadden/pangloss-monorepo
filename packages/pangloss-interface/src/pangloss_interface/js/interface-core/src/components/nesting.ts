import { createContext, useContext } from "solid-js";

/**
 * How many blocks (a document inside a document, a reified relation, a conjunction) a thing is inside: each
 * block gives what is in it one more. A block `FOLD_FROM` deep starts folded, in the view and in the form, and
 * what it holds is not made until it is unfolded; unfolded, it shows the next `FOLD_EVERY` levels, and the one
 * after them starts folded again.
 *
 * (Documents nest without limit, and each level costs the browser hundreds of synchronous frames to make: a chain
 * of sixty reached the limit of the call stack, in the browser and on the server, where one request took minutes
 * (PROBLEMS.md #38, #39 of the smoke test). Unfolding starts a new stack from the click, so what is shown at once is
 * what is bounded, not the depth. Five levels is also about as deep as the indentation leaves room for.)
 */
const NestingContext = createContext(0);

export const FOLD_FROM = 5;
export const FOLD_EVERY = 5;

export const useNesting = () => useContext(NestingContext);
// (in Solid 2 the context is its own provider: `<NestingProvider value={n}>`)
export const NestingProvider = NestingContext;

export const startsFolded = (depth: number) => depth >= FOLD_FROM && (depth - FOLD_FROM) % FOLD_EVERY === 0;

/**
 * The id of a part of the item that the page is to show (`?show=<id>` of the edit page): a block that starts
 * folded but has it inside starts open instead, so that it can be scrolled to.
 */
// (an accessor: the page can stay as one item follows another, and a block asks when it is made)
const RevealContext = createContext<() => string | null>(() => null);

export const useRevealed = () => useContext(RevealContext);
export const RevealProvider = RevealContext;

/** Whether something with the id `id` is in `value`, at any depth */
export function holdsId(value: unknown, id: string): boolean {
  if (Array.isArray(value)) return value.some((item) => holdsId(item, id));
  if (typeof value !== "object" || value === null) return false;
  const object = value as Record<string, unknown>;
  if (object.id === id) return true;
  return Object.values(object).some((inner) => typeof inner === "object" && inner !== null && holdsId(inner, id));
}

/**
 * Whether what is drawn is in a list of what refers to the page's item (`IncomingRelations`): a part of another
 * document there is shown for what it says of the item, not as it is on its own document's page. A card a model
 * names for itself is told so (`ViewCardProps.incoming`)
 */
const IncomingContext = createContext(false);

export const useInIncoming = () => useContext(IncomingContext);
export const InIncomingProvider = IncomingContext;

/**
 * The id of the entity whose page it is, for what is drawn in the list of what refers to it (`IncomingRelations`, a
 * module's view of it too): a chip for the entity itself there is where the reader is, not somewhere to go
 * (`ReferenceChip`). Undefined anywhere else
 */
const PageEntityContext = createContext<() => string | undefined>(() => undefined);

export const usePageEntity = () => useContext(PageEntityContext);
export const PageEntityProvider = PageEntityContext;
