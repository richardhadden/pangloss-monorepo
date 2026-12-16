import { useLocation, useNavigate, useSearchParams } from "@solidjs/router";
import {
  ApiProvider,
  ClipboardProvider,
  SearchAddressProvider,
  ComponentsProvider,
  ConsoleMountProvider,
  ModelsProvider,
  ModulesProvider,
  getCurrentUser,
  keepSessionAlive,
  logOut,
  useLoginDialog,
  LoginDialogProvider,
  NavigationPendingProvider,
  NavExpandedProvider,
  useNavExpanded,
  TranslationsProvider,
  SessionProvider,
  SidePanelProvider,
  StashProvider,
  PageTitle,
  QuickSearch,
  ToastsProvider,
  TypeInfoPopup,
  useBottomBar,
  useComponent,
  useTranslations,
  Spinner,
  firstParam,
  getModel,
  kindPage,
} from "@pangloss/interface-core";
import { createEffect, createMemo, latest, Loading, onSettled } from "solid-js";
import type { ParentProps } from "solid-js";
import { apiClient, onSessionLost, renewSession } from "./api";
import { components } from "./components";
import { LoginDialog } from "./LoginDialog";
import { definitions } from "@generated/models";
import { modules } from "@generated/modules";
import { revalidateAll, sessionQuery } from "./queries";
import { paths, Router } from "./router";
import { loadTranslations } from "./translations";

// Where a `GlobalSearch` keeps its search: in the address, replaced as it changes, as a list's is
function GlobalSearchAddress(props: ParentProps) {
  const [search, setSearch] = useSearchParams();
  return (
    <SearchAddressProvider
      value={{
        q: () => firstParam(search.q) ?? "",
        type: () => firstParam(search.type),
        set: ({ q, type }) => setSearch({ q: q || null, type: type ?? null }, { replace: true }),
      }}
    >
      {props.children}
    </SearchAddressProvider>
  );
}

// The frame of every page: the navigation bar, fixed on the left, and the page beside it
function Frame(props: ParentProps) {
  const NavBar = useComponent("NavBar");
  const ConsoleBar = useComponent("ConsoleBar");
  const ClipboardBar = useComponent("ClipboardBar");
  const Toasts = useComponent("Toasts");
  const navigate = useNavigate();
  const { openLogin } = useLoginDialog();
  const { navPinned } = useNavExpanded();
  const { t } = useTranslations();
  // Who is logged in (an async memo: what reads `user()` waits for it, inside a `Loading`).
  // The server holds back the first part of the page until it is known, so the bar is not
  // sent as "not logged in" and then changed.
  const user = createMemo(() => sessionQuery(), { deferStream: true });
  // Who is logged in now, for what the client asks when a session has run out (not tracked: read when asked)
  let current: string | undefined;
  // While someone is logged in, the access cookie is renewed before it runs out (in the browser: effects run there)
  createEffect(
    () => user()?.username,
    (name) => {
      current = name;
      if (name) return keepSessionAlive(renewSession);
    },
  );
  // A session that has run out and cannot be renewed: the log in dialog over the page, which stays as it is while
  // the request waits. Logged in again, the request goes on; declined, the page is read again as for no one
  onSettled(() =>
    onSessionLost(() => {
      const was = current;
      if (!was) return Promise.resolve(false);
      return new Promise<boolean>((resolve) => {
        openLogin(
          () => {
            resolve(false);
            revalidateAll();
          },
          () => {
            resolve(true);
            // (someone else logged in: what they may see is not what is on show)
            void getCurrentUser(apiClient()).then((now) => {
              if (now?.username !== was) revalidateAll();
            });
          },
        );
      });
    }),
  );
  async function logOutHere() {
    await logOut(apiClient());
    revalidateAll();
  }
  return (
    <SessionProvider user={user}>
      {/* (each user has their own clipboard) */}
      <ClipboardProvider owner={() => user()?.username}>
       <StashProvider owner={() => user()?.username}>
        {/* (the frame outlives the pages, so a toast stays when a save goes to another page) */}
        <ToastsProvider>
          {/* (the bar reads the user, so it waits for it: until then, one with no one logged in) */}
          <Loading fallback={<NavBar homeHref={paths()} onLogin={openLogin} />}>
            <NavBar
              homeHref={paths()}
              user={user()?.username}
              onLogin={openLogin}
              onLogout={logOutHere}
              onNavigate={(href) => navigate(href)}
            />
          </Loading>
          <ConsoleBar />
          <Padded navPinned={navPinned()}>
            <GlobalSearchAddress><Loading fallback={<main class="p-6 text-slate-500"><Spinner class="size-5" /></main>}>{props.children}</Loading></GlobalSearchAddress>
          </Padded>
          <ClipboardBar />
          <Toasts />
          <TypeInfoPopup />
          {/* (outside `GlobalSearchAddress`: its search is not the page's, and is not put in the address) */}
          <QuickSearch onNavigate={(href) => navigate(href)} />
          <LoginDialog />
        </ToastsProvider>
       </StashProvider>
      </ClipboardProvider>
    </SessionProvider>
  );
}

// Whether a navigation to another page is held while the page before is on show, for the page to grey itself and say
// it is busy (`usePagePending`). Only a change of page counts: a search or a list's place replaced in the address
// (as it is typed) is not a page being left, and greying the page for each would be wrong. The address being gone to
// (`latest`) is read whatever the answer, so that the wait of every navigation has a reader on screen. (Not the
// router's `useIsRouting()`: its memo of whether the routes are pending is computed at once, which made a page reached
// by a link settle before it was put in the document, and a new form's label miss the focus.)
function RoutingPending(props: ParentProps) {
  const location = useLocation();
  const pending = () => latest(() => location.pathname) !== location.pathname;
  return <NavigationPendingProvider pending={pending}>{props.children}</NavigationPendingProvider>;
}

// The page beside the nav bar, clear of the console bar, and of the bar of the clipboard and stash when it is showing
function Padded(props: ParentProps<{ navPinned: boolean }>) {
  const bottomBar = useBottomBar();
  const barShown = bottomBar.shown;
  // (a page about a type, `/:type`, `/:type/:id`, `/:type/new`, `/:type/:id/edit`, has the colour of its chip, very
  // pale, behind it; any other page, none)
  const location = useLocation();
  const pageTint = () => {
    const first = decodeURIComponent(location.pathname.split("/")[1] ?? "");
    const model = first ? getModel(definitions, first) : undefined;
    return model ? kindPage(model.kind, model.interfaceMeta?.colour) : "";
  };
  return (
    <div
      class={[
        "min-h-screen pt-12 transition-[padding,background-color] duration-150",
        pageTint(),
        {
          "pl-72": props.navPinned,
          "pl-12": !props.navPinned,
          "pb-48": barShown() && !bottomBar.collapsed(),
          "pb-12": barShown() && bottomBar.collapsed(),
        },
      ]}
    >
      {props.children}
    </div>
  );
}

export default function App() {
  // (the default language is read before the page is sent; the others, when someone chooses them)
  const initialTranslations = createMemo(() => loadTranslations(), {
    deferStream: true,
  });
  return (
    <ComponentsProvider components={components}>
      <ApiProvider client={apiClient()}>
        <ModelsProvider definitions={definitions}>
          <ModulesProvider modules={modules}>
            <Loading fallback={null}>
              <TranslationsProvider
                initial={initialTranslations()}
                load={loadTranslations}
              >
                <NavExpandedProvider>
                  <LoginDialogProvider>
                    <ConsoleMountProvider>
                      {/* (one panel on the right at a time: review, history, ...) */}
                      <SidePanelProvider>
                        <Router>
                          {(props) => (
                            <RoutingPending>
                              <PageTitle />
                              <Frame>{props.children}</Frame>
                            </RoutingPending>
                          )}
                        </Router>
                      </SidePanelProvider>
                    </ConsoleMountProvider>
                  </LoginDialogProvider>
                </NavExpandedProvider>
              </TranslationsProvider>
            </Loading>
          </ModulesProvider>
        </ModelsProvider>
      </ApiProvider>
    </ComponentsProvider>
  );
}
