import { createContext, createMemo, isPending, useContext } from "solid-js";
import type { Accessor, ParentProps } from "solid-js";
import type { User } from "../api";

const SessionContext = createContext<Accessor<User | undefined>>();

/**
 * Says who is logged in, to everything below. The application gives it the user (it asks
 * the API, and asks again after logging in or out): `undefined` when no one is. Reading the
 * user may wait for the answer, so what reads it should be inside a `<Loading>`.
 */
export function SessionProvider(props: ParentProps<{ user: Accessor<User | undefined> }>) {
  return <SessionContext value={props.user}>{props.children}</SessionContext>;
}

/** Whoever is logged in, or `undefined`. Read it where it is shown, in JSX or a memo. */
export function useCurrentUser(): User | undefined {
  const user = useContext(SessionContext);
  if (!user) {
    throw new Error("useCurrentUser(): there is no <SessionProvider> above");
  }
  return user();
}

/**
 * Who is logged in, by username (`undefined`: no one), for what is read from the API with a login in mind.
 * The app asks again for its own (router) queries after logging in or out; what a module reads in a
 * memo of its own it has to ask for again itself, so the memo reads this first: it changes only when
 * someone logs in or out, not each time the session is asked for again (as it is after a save). Call
 * it in the component; read it in the memo.
 *
 *     const session = useSessionKey();
 *     const report = createMemo(() => {
 *       session();
 *       return getMonth(api, ...);
 *     });
 */
export function useSessionKey(): Accessor<string | undefined> {
  const user = useContext(SessionContext);
  if (!user) {
    throw new Error("useSessionKey(): there is no <SessionProvider> above");
  }
  return createMemo(() => user()?.username);
}

/**
 * Whether someone is logged in: for deciding what to show, such as a button that makes
 * something. (It is for the display: the API refuses what a login is needed for in any case.)
 *
 *     <Show when={userIsLoggedIn()}>…</Show>
 */
export function userIsLoggedIn(): boolean {
  return useCurrentUser() !== undefined;
}

/**
 * Whether who is logged in is being asked again while the page before stays on show (after a login, a logout or a
 * save, the application reads the session and the page again): what is on show then greys itself and says it is busy
 * (`aria-busy`), as `PageFrame` does. Without a reader of this the wait is a silent hold (`[SILENT_HOLD]` in the
 * development build). False with no `<SessionProvider>` above, and before the session was first known.
 */
export function useSessionPending(): Accessor<boolean> {
  let user: Accessor<User | undefined> | undefined;
  try {
    user = useContext(SessionContext);
  } catch {
    // (no provider: a page drawn by itself, in a test; Solid 2.0 throws for a context with no default)
  }
  return () => (user ? isPending(user) : false);
}

const NavigationPendingContext = createContext<Accessor<boolean>>(() => false);

/**
 * Says, to everything below, whether a navigation to another page is held while the page before stays on show (the
 * new page's reads are not in yet). The application gives it from its router (core has none): what is on show then
 * greys itself and says it is busy, as `PageFrame` does through `usePagePending`. The accessor should read where the
 * router is going (`latest` of the location) whatever it answers, so that the wait of any navigation has a reader on
 * screen. While one is held, the next page may be drawn and settled before it is put in the document: what it does in
 * `onSettled` to the document (the focus) waits until it is there.
 */
export function NavigationPendingProvider(props: ParentProps<{ pending: Accessor<boolean> }>) {
  return <NavigationPendingContext value={props.pending}>{props.children}</NavigationPendingContext>;
}

/**
 * Whether the page on show is waiting for what replaces it: who is logged in is being read again
 * (`useSessionPending`), or a navigation to another page is held (`NavigationPendingProvider`). A page's `main`
 * greys itself and sets `aria-busy` by it, as `PageFrame` does; a page that draws its own `main` reads this.
 * Without a reader of it the wait is a silent hold (`[SILENT_HOLD]` in the development build).
 */
export function usePagePending(): Accessor<boolean> {
  const session = useSessionPending();
  const navigation = useContext(NavigationPendingContext);
  // (both are read each time, so that each wait has its reader, whichever answers yes)
  return () => {
    const reading = session();
    const navigating = navigation();
    return reading || navigating;
  };
}
