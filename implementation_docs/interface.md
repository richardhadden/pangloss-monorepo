# The interface (`pangloss-interface`)

The web interface of Pangloss. **Status (corrected 2026-11-10): 🚧 reading and writing are built** (lists, item pages, forms to make and edit any item, the search form, and the pages and panels of history, review, the calendar, typologies, users and admin: see [status](status.md#the-interface) for the page of each). The structure, the tooling, the build in the
project and the export of the models are in place, and so are: the home page and navigation bar, a list page for every model (search, deep search, counts), an item page (fields, references, reverse relations: the first 25 of each, with "and N more" that reads the rest a hundred at a time, see [large data](large-data.md#reading-an-entity-that-thousands-of-documents-refer-to); nested documents laid out, semantic-space bands, model colours), the login dialog (cookie session), pages that need a login, server rendering with prefetching, and **interface modules** (`pangloss interface new-module`; the typology's tree and type pages are built as one). **Forms to create and edit an item** are built (see [forms](#forms-making-and-editing-an-item-)). **Review** of documents has a button and a panel in the console, and a queue page, `/review` (the module of `pangloss_review`, [review.md#the-interface-the-review-panel-and-the-queue-plan-of-2026-11-03-built](review.md#the-interface-the-review-panel-and-the-queue-plan-of-2026-11-03-built)). What is tested, and what is not built, feature by feature, is [`e2e/COVERAGE.md`](../e2e/COVERAGE.md); how to use it is the [guide](../guide/interface/README.md). The page you are reading is the architecture, followed by [what is built, part by part](#what-is-built-part-by-part).

It is a Python package (so that it installs and is configured like the other parts) that holds a
JavaScript workspace:

```
packages/pangloss-interface/
  pyproject.toml
  src/pangloss_interface/
    cli.py            pangloss interface <command>: wraps the JavaScript tools
    api.py            endpoints the interface needs, under /api/interface
    runtime.py        finds and runs Node (or Bun)
    workspace.py      the project's working directory (.pangloss/interface)
    typescript.py     the models as a TypeScript module
    paths.py          where the JavaScript is
    js/               an npm workspace
      package.json    workspaces; scripts: typecheck, check:layers, build, dev
      .dependency-cruiser.cjs   the rules of the layers (see below)
      interface-core/ the LIBRARY (@pangloss/interface-core): components, API client, types
      interface-app/  the APPLICATION (@pangloss/interface-app): Solid 2.0, SSR, routing
```

Add `"pangloss_interface"` to `INSTALLED_APPS`. Its `cli.py` adds `pangloss interface …`, and its
`api.py` router is included by the API (see [REST API](api.md)).

## Solid 2.0, not 1.x

Everything here is **Solid 2.0** (released: `solid-js` 2.0.4 since 2026-12-07). Take
care with documentation, examples and AI suggestions that are for 1.x. [SolidStart v2 is built on
Solid **1.x**](https://docs.solidjs.com/solid-start/v2) (and is in maintenance), so it is **not**
used. Solid 2.0 has its own turnkey SSR in its Vite plugin, which is what the application uses.

Packages (released versions: `interface-app` pins `solid-js`, `@solidjs/signals` and `@solidjs/web` at 2.0.4,
`@solidjs/router` ^2.0.1, `@solidjs/meta` ^2.0.0 and `@solidjs/vite-plugin` ^3.0.1; `solid-js`, `@solidjs/signals` and
`@solidjs/web` are released in lockstep and must match):

| Package | Is |
|---------|----|
| `solid-js` | the core (also the stores: `createStore` is here, not in `solid-js/store`) |
| `@solidjs/web` | `render`, `hydrate`, `renderToStream`, `HydrationScript`, `httpStatus`, and the `JSX` types (not `solid-js/web`) |
| `@solidjs/vite-plugin` | the Vite plugin (was `vite-plugin-solid`): `solid({ ssr: true, start: { node: true } })` generates the client and server entries around `src/App.tsx` in the shell `src/Document.tsx` |
| `@solidjs/router` | `createRouter({ routes })` (config-based), typed `paths`; `@solidjs/router/fs` for file routes |
| `@solidjs/meta` | `<Title>` and the like |

[Rules from the 2.0 migration](https://v2.solidjs.com/migration/from-solid-1) to keep to in this code:

- `tsconfig`: `"jsx": "preserve"`, `"jsxImportSource": "@solidjs/web"`.
- **Effects are split**: `createEffect(() => tracked, (value) => { effect })`; no `createComputed`, no
  `on`. `onMount` is `onSettled`. Cleanup is returned from the effect.
- Setters are **batched to the next microtask** (a read straight after a write is the old value; `flush()`
  is for tests). No `batch`.
- **No `createResource`**: an async read is `createMemo(() => fetch…)`, shown in a `<Loading>` (was
  `Suspense`); `<Errored>` (was `ErrorBoundary`); `Reveal` (was `SuspenseList`).
- Stores: draft setters (`setState(draft => { draft.a.b = 1 })`); no path arguments, `produce` or
  `createMutable`. `merge` / `omit` replace `mergeProps` / `splitProps`.
- A context is its own provider: `<MyContext value={x}>` (no `.Provider`).
- Never destructure props; read `props.x` where it is used. Event props are camel case (`onClick`);
  no `classList` or `use:`.
- Components and module state run on the server too: no `window` outside an effect/`onSettled`, and no
  per-request state at module level.

## Bun or Node?

**Node is the default; Bun is supported as a choice** (`--runtime bun` or
`PANGLOSS_INTERFACE_RUNTIME=bun`).

Why Node:

- It is what the toolchain is built and tested on: Vite 8, the Solid plugin and the server it builds
  (`dist/server/node.js`) target Node first, and Solid's own deployment docs treat Node as the main path.
  Bun runs them, but a bug in a dev tool is then yours to work out.
- It is already there. People installing a Python package are likelier to have Node than Bun, and every CI
  image, Docker base and host can run it. The interface is *part of a Python package*; the fewer extra
  things to install, the better.
- It is predictable in production, where a server-rendering process that fails in a Bun-only way costs
  more than a slower install.
- `npm` ships with it, and npm workspaces are enough for two packages (no pnpm, which Node 25+ no longer
  has `corepack` to provide).

Why still allow Bun: installs and start-up are much faster, it runs TypeScript directly, and
`package.json` and the workspaces are the same, so there is no cost to allowing it. The same
`dist/server/node.js` runs under Bun, so a deployment can choose. If its use grows, a CI job should run the
checks under both.

Requires Node ≥ 22.12 (Vite 8).

## Building in the project

The interface is not built in the installed package (which should not be written to), but in
**`.pangloss/interface/` in the project**. Every command that needs it first:

1. copies the package's JavaScript there (`interface-core`, `interface-app`, `package.json`, ...), writing
   only what changed and removing what a newer package no longer has (`.synced.json` lists what came from
   the package, so the project's own files are left alone);
2. **exports the definitions of the project's models** (see below) to
   `.pangloss/interface/interface-app/src/generated/models.ts`;
3. installs the packages if they are not (`node_modules`), and then runs the tool.

`.pangloss/interface/.gitignore` ignores `node_modules`, `dist` and `.env` and nothing else: the copied
sources and the generated models can be committed (to see what changed in the interface with a new
version of Pangloss), or `.pangloss` ignored as a whole. Nothing there should be edited, as the next command
writes over it; project overrides will be laid over it from a folder of the project's own (not yet).

## The models in the interface

`pangloss_models.export.export_models()` turns the `ModelFields` of every initialised model into plain
data (no database is needed): for each model its kind, whether it is abstract, its docstring, parent and
concrete subtypes, type parameters, and every field with its `kind` (`literal`, `list`, `relation`, `embedded`,
`annotatedValue`, `typeVar`), its Python name and the `key` it has in the JSON of the API (`born_in` is
`bornIn`), whether it is required or nullable, its type or the types it can relate to (including those
through reified relations, semantic spaces and conjunctions), its validators, and the relations *to* the
model (`incoming`). A semantic space also has what it says of its contents (`veridical`, `fit`, `logical`, `unary`,
`degree`), and a relation that holds one may have `attribution` ([semantic spaces](semantic-spaces.md#exported-and-not-data-));
the interface's port of the walk reads them (`schema/spaces.ts`, step 7.3 of the spaces plan). The enums are listed with their members. The shape is documented in the module's
docstring and typed in `interface-core/src/types/models.ts`.

`typescript.py` writes it as `generated/models.ts`:

```ts
export type ModelName = "Person" | "Place" | "Statement";
export const definitions: ModelDefinitions = { models: {...}, enums: {...} };
```

`interface-app/src/App.tsx` gives `definitions` to `<ModelsProvider>`, and what is shown is decided from it:
the home page lists `headModels(useModels())`, and `FieldList` shows the fields of `/:type`. The library
reads it only through `useModels()` / `useModel(name)` and the helpers of `schema/` (it never imports the
generated file, which belongs to the application). The package has an empty `generated/models.ts`, so that
it builds by itself.

Restart `pangloss interface dev` after changing the models: they are exported when it starts.

## Commands

`pangloss interface …` (each takes `--runtime`; each needs the project's settings, as other `pangloss` commands do):

| Command | Does |
|---------|------|
| `info` | the working directory, whether it is installed and built, and the runtime found |
| `export-models [--format ts\|json] [-o FILE]` | prints (or writes) the exported models, without building |
| `install` | prepares the working directory, and installs its packages |
| `dev [--api-url] [--port] [--link]` | prepares it, then the Vite dev server with HMR and SSR; passes `/api` on to the API (`pangloss dev`). `--link`: see below |
| `build` | prepares it, then `vite build` → `.pangloss/interface/interface-app/dist/{client,server}` |
| `serve [--host] [--port]` | runs the built `dist/server/node.js` |
| `check` | prepares it, type-checks both packages (with the project's models), and checks the layers of the library |

For development: `pangloss dev` (API, port 8000) and `pangloss interface dev` (interface, port 3000).

### Working on the interface: `dev --link`

The copy in `.pangloss/interface` is overwritten by every command, so edits to `interface-core` and
`interface-app` would not show in it. For working on the interface itself, `pangloss interface dev --link`
runs Vite **from the package's own source** (`packages/pangloss-interface/src/pangloss_interface/js`), with
HMR, while the models come from the project: they are exported to `.pangloss/interface/linked/models.ts` and
the app's `@generated/models` alias is pointed at it (`PANGLOSS_MODELS_MODULE`, in `vite.config.ts`). Edit
the package, and the page in the project changes at once; the package's own empty `generated/models.ts` is
not touched. It needs a checkout of the source (an editable install), and installs the packages in the
package's `js/` the first time. (Symlinking the copy was not used: Vite follows a link to its real path, so
`solid-js` and the rest would be looked for next to the package, not the project.)

## Architecture

**The browser only talks to the interface's server**, on one origin; `/api` is passed on to the Pangloss
API. The Vite dev server does it in development, and in production the interface's own server does ✅
(`interface-app/serve.mjs`, which `pangloss interface serve` runs): a request for `/api` goes to the API at
`--api-url` (or `PANGLOSS_API_URL`; `http://127.0.0.1:8000` by default) with the browser's headers, its `Host`
among them, and `X-Forwarded-For`; the answer comes back as it is sent, so a stream of events stays a stream, and
it is not compressed again (the API compresses its own answers). So `pangloss run` and `pangloss interface serve`
are a whole site with nothing in front of them. If the API cannot be reached the answer is a 502 whose `detail`
says where it was looked for, and the interface says that it cannot reach the API (not a bare "Not Found", which
is what a login said before). Where a reverse proxy in front passes `/api` on itself, `--no-api-proxy` turns this
off: a request for `/api` that still arrives is a 502 that says so. So: no CORS, cookies are first-party, and the
server-side render can call the API as the user. (The API's CORS settings are for other frontends.)

**Rendering**: streaming SSR (`ssr: true`), hydrated in the browser. The routes are written in code, in
`interface-app/src/routes.ts` (`defineRoutes` / `defineRoute`, so that `params` are typed from the path); the pages are in
`interface-app/src/pages`, each `lazy` (a chunk of its own). `/:type` is the list of a type and `/:type/:id` one item.

**Prefetching**: `router.ts` has `preloadLinks: intentPreload()`: a link that is hovered, focused or touched fetches the
page's code and runs the route's `preload`, which calls the page's queries (`void listQuery(...)`; the page reads the same
`query` in a memo, so there is one request). The `query` cache keeps the result for a few seconds, so the click that follows
is instant. A list's `preload` reads the search from the address (`searchOf` in `queries.ts`, shared with the page). A link
that must not do this has `preload="false"`.

### One process

**The interface's server must be one process** ✅. The edit form of an item is over a *room* that is in the memory of
that server ([editing together](interface-features.md#editing-together-)): with two processes behind one address
there would be two rooms for one item, and two people in one form would not see each other's changes. It cannot be
detected from inside, so it is a rule of deployment, as "the background workers run in the API's process" is.
Nothing wrong is saved if the rule is broken (an update says which version it is based on, and a stale one is
refused); what is lost is the editing together. A restart loses the drafts that no open form has: a form that stayed
open gives its draft back. A proxy in front of the interface must not buffer its feeds (`text/event-stream`). The
limits of the rooms are environment variables of this server (`PANGLOSS_EDIT_MAX_ROOMS` and others: the table in
[editing together](interface-features.md#deploying-it)).

### Sessions

The interface uses **the API's own cookie session** (`POST /api/users/session` puts the access and refresh tokens in HTTP-only
cookies; `DELETE` ends it; `GET /api/users/me` says who it is: see [api.md](api.md)). Because the browser only talks to the interface's
origin, which passes `/api` on, the cookies are first-party. A server render passes the request's `Cookie` header on to the API, so the
page is rendered for the user. See [sessions and logging in](#sessions-and-logging-in-) below. (The opaque
session token that `api.py` was to give is not needed; its stubs at `/api/interface/session`, which answered 501, were
removed from `pangloss_interface/api.py` on 2026-12-10.) (The API refuses a write with the cookies from another site: see api.md.) A 401 in the middle of a
session renews the session unseen, or asks to log in over the page (below).

### Layers of `interface-core`

`interface-core` is a library that anything may import and that imports nothing of the application, so that
an application, or a user's project, can override components without a circular dependency. It is **source,
not a build**: its `exports` point at `src` (with the `solid` condition), and the application compiles it
(`ssr.noExternal` in `vite.config.ts`).

```
types  <  schema  <  api  <  context  <  primitives  <  components  <  registry  <  index
```

A layer may import only from the layers *below* it. `types` imports nothing (the props of every component,
the `ComponentMap` of overridable ones, and the types of the exported models are here); `schema` is pure
functions over the definitions of the models; `registry.ts` (the only module that names every
component) is above all of them, so nothing needs it. `npm run check:layers` (dependency-cruiser; also
`pangloss interface check`) fails on a cycle, a wrong direction, or an import of the application.

**Overrides**: a component never imports another that could be replaced; it gets it with
`useComponent("Button")`, from a `<ComponentsProvider>`. The application builds the map with
`createComponentMap({ Button: MyButton })` (`interface-app/src/components.ts`), so a replacement is used
everywhere, including inside the library's own components. The library depends on nothing that overrides it.

## Interface modules

An installed app can ship its own pages and cards: a Solid library in `<app>/interface/` (`pangloss interface new-module <app>`)
whose `src/index.ts` is `defineModule({ name, requires, components, routes })`. A model names a component in its
`InterfaceMeta` (`list_page`, `item_page`, `view_card`, `edit_card`, as `"app:Name"`), and an app's `interface_config.py`
(`InterfaceConfig`, `NavModel`, `NavLink`) places links in the navigation bar. `prepare` copies the modules to
`.pangloss/interface/modules/<app>/`, adds them to the npm workspaces, and writes `generated/modules.ts` (the manifests; the
components are lazy) and `generated/sources.css` (for Tailwind). `pangloss interface check` type-checks the modules, checks the
layers (a module may not import the application or another module's files; the library may not import a module), checks that
every component a model names is in the module's `components`, and checks the **shape** of each manifest: every part of it
(`consoleActions`, `listFilters`, `slots`, …) against `MODULE_SHAPE`, which `interface-core` exports beside `checkManifest`
(`schema/moduleShape.ts`). A part or a key the shape does not know, a key an entry needs and lacks, and a value of the wrong
kind (a string where a loader goes) are each reported with the module, the place and what is wrong
(`pangloss_review: listFilters.Status.params: is missing: it should be a list of strings`), and fail the command. The shape
is a value held to the type `ModuleManifest` by `ShapeOf<ModuleManifest>`: a key of the type with no shape, a shape with no
key, an optional key said to be required or the reverse, or a kind that does not fit the key's type does not type-check, so
the two cannot drift apart. At run time a component, a loader and any other function are all functions: the check tells
them apart by name only. ✅ (2026-12-16) A module declares the places it draws (those it reads with `useModules().slot(name)`) in its
manifest's `places`: `admin` (pangloss_admin), `reconcileCandidates` (pangloss_review), `networkEdge` (pangloss_network);
core's own are `CORE_PLACES` (`nav`) and are not declared. The parts of `slots` are checked further, by `checkSlots`
(`schema/moduleShape.ts`), against the places of every installed module (`placesOf`: `read-manifests.mjs` reads every
manifest first) and core's:
- a place that two modules declare is a problem, said by each with both names; so is a module's declaring one of core's;
- a part given to a place nearly a known one (another case, a letter off; two off in a name of six letters or more:
  `Nav`, `admn`, `networkedges`) is a problem, with the name meant;
- a part given to a place that no installed module declares, and that is near none, is a **warning**: the module that
  draws it may be one the project has not installed (pangloss_derived fills `networkEdge`, and pangloss_network is
  optional), which cannot be told apart from a module that does not exist; its parts are then never drawn. The reader
  gives these as `shapeWarnings`, Python as `Manifest.shape_warnings` and `modules.warnings()`, and `pangloss interface
  check` prints them in yellow, `warning: …`, without failing;
- each part's loader is called in Vite's server, and what it loads must have a component as its default export;
- ✅ (2026-12-16) a part that cannot be imported is a problem: its file, or a file or package it imports, is not there,
  or it does not compile (a syntax error, said with its file). `whyNotLoaded` tells this apart from a part that is
  imported and throws as it runs: what app code throws outside the application (a `live()` feed or a server function
  at the top of its file, as the admin sections have: `OUTSIDE_THE_APP`) is passed over, and anything else is a
  **warning**, as it may work in the application or be wrong. Calling the loaders adds about 0.1 s to reading every
  module of the repository (0.97 s against 0.88 s, the median of five runs of the test that reads them all).
- ✅ (2026-12-17) **every** part of a manifest is loaded and checked so, not only those of `slots`: a component, a
  console action's `load`, an item section, a list filter's `component`... (`checkParts`, `loadersOf`: wherever
  `MODULE_SHAPE` says a loader goes). This finds what the type check that `pangloss interface check` runs first
  cannot see, such as a stylesheet a part imports that is not there; a broken import (a file a part imports that is
  not there, or one deeper) the type check finds too.
- ✅ (2026-12-17) **a name imported that its file does not export.** Vite's loader gives it as `undefined` and goes
  on, so after every part is loaded `read-manifests.mjs` reads what the loader compiled of each file of a module
  (`__vite_ssr_import__(url, {importedNames})`) and asks the file imported from, if the loader evaluated it, for each
  name (`missingNames`): one it lacks is a problem of the module at the file, `src/parts/X.tsx: imports "notThere"
  from "./helper.ts", which does not export it` (from core too). A file that failed as it ran is not asked, nor a
  package Node loads. In TypeScript the type check finds it first (`TS2305`, checked 2026-12-17); this finds it in
  what the type check passes over (a part loaded with `any`, a `// @ts-ignore`). Loading every part and looking for
  names takes reading the repository's 18 modules from 0.95–1.1 s to 1.38–1.45 s (three runs each, 2026-12-17,
  `read_manifests` alone).
- ✅ (2026-12-17) **a place a module reads that it does not declare.** In what Vite's loader compiled of each file of a
  module that its parts load, `read-manifests.mjs` looks for a place read by a name written out (`.slot("admin")`,
  `placesRead`): one the module does not declare in `places`, nor core, is a problem ("src/components/X.tsx: reads
  the place "admin", which its manifest does not declare: add it to `places`"), or a warning if another module
  declares it (a place is declared by the module that draws it). A name worked out as the code runs is not seen, nor a
  file no part loads. It adds nothing measurable to reading the repository's modules (1.60–1.65 s with it, 1.60–1.61 s
  without, the test that reads them all, three runs each).
Not checked: a place read by a name worked out as the code runs (in Solid's development build `slot(name)` warns in
the console, once a place, when no installed module declares the place read, nor core), what a part draws (that a part of
`nav` draws `NavPartLink` under `NavPartSection`, so that the bar's filter and keys reach it, is only seen in a browser),
and whom it shows to. Spec and what is built: [interface-modules-implementation.md](interface-modules-implementation.md).

## Packaging

The JavaScript is in the Python package (`js/`); `node_modules` and `dist` are left out of the wheel and
sdist (`[tool.uv.build-backend]`). `package-lock.json` is committed, and copied to the project. To work on
the interface itself, run `npm install` and `npm run dev` / `npm run check:layers` in the package's `js/`.

## What is built, part by part

This part was a separate running list (`interface-to-document.md`) until 2026-12-10, when it was checked against the
code and moved here. Larger features have pages of their own and are only pointed to: [interface
features](interface-features.md) (collapsed relations, form validation, unsaved changes and the stash, editing together,
the modules' hooks, the colours of space bands, why an item was found, the order of a list), [the search
form](search-form.md), [implied types](implied-types.md), [translations](translations.md). The rules of the code and
of the look (Solid 2.0 traps, chrome text, `select-none` on icons, chips, `data-type-info`) are in the skill's
interface reference, `.claude/skills/pangloss/references/interface.md`.

### Styling ✅

Tailwind 4 (`tailwindcss`, `@tailwindcss/vite`), utility classes only. `interface-app/src/styles.css`, imported by
`Document.tsx`, points Tailwind at `interface-core/src` with `@source` (Tailwind scans only the app by itself, so a
class used only in the library would not be made) and imports `@generated/sources.css`, the modules' `@source` lines.

### The frame ✅

`Frame` in `interface-app/src/App.tsx` holds the providers (session, clipboard, stash, toasts and others), the
navigation bar, the console bar, the clipboard bar, `TypeInfoPopup`, the quick search and the login dialog. `Padded`
gives the page its padding: `pl-12` beside the retracted bar, `pl-72` while the bar is pinned open. A page with a
console is in `PageFrame` (`interface-core/src/context/navbar.tsx`), inset like the console bar (`px-20`, or `px-8`
while the bar is pinned).

### The navigation bar ✅

`NavBar` (`interface-core/src/components/NavBar.tsx`, overridable; props `NavBarProps` in `types/components.ts`) is
fixed down the left, 3rem wide when retracted, and lies over the page when expanded: on hover, by its button, or by
Cmd/Ctrl+K; it closes when the focus leaves it. Expanded, its button pins it open (kept in local storage), and the
page and the console move over. `NavExpandedProvider` / `useNavExpanded` (`context/navbar.tsx`; a context, so that
server renders share nothing) hold whether it is expanded and pinned; `setNavExpanded(false)` closes it, except while
it is pinned. The bar is translucent slate with a blur (`bg-slate-300/60 backdrop-blur-md`), the console one shade
lighter (`bg-slate-200/60`).

Its rows, top to bottom: the link home (the project's name, else "Home") and the pin button; the login row (a person
with a red ✕ or a green ✓, and Log in or Log out); the language row (a flag for `en`, `de` and `fr`, the code of any
other; the other languages named in themselves); then the sections of `navSections` (`schema/nav.ts`, from the apps'
`InterfaceConfig`): the types of entity and of document in their hierarchy (indented 0.75rem a level, named in the
plural; an abstract type with no concrete type below it left out), and the links, some only for someone logged in.

At the top, a box filters the types: each word typed must be part of one of a type's names in *any* language,
regardless of case and accents (the names in other languages come as `modelNames`, made by `loadTranslations`;
`useTranslations().modelNames(model)`). Matches are listed without indents, or "No types match"; ✕ or Escape clears
it; the arrow keys choose a type, Enter opens its list and Cmd/Ctrl+Enter makes a new one; it is emptied when a type is
gone to.

A new row is made of the primitives `NavRow` (3rem high, a hairline along its bottom), `NavIconCell` (a 3rem square
cell; a button with `onClick`) and `NavRowButton` (a link with `href`, else a button; `inRow`, `indent`, `selected`,
`typeInfo`, `linkRef`). A link closes the bar.

After the types and links, and only while the bar is expanded, the bar draws what the interface modules give for the
place `nav` (`slots: { nav: { Name: loader } }`), each in a boundary of its own: a part decides for itself what it
shows and to whom (criteria's link to the descriptions out of date, for an admin while any are). Its code and its
reads wait until the bar is opened. ✅ (2026-12-16) A part draws each of its links as core's `NavPartLink` (`label`,
`href`; `children` for what it shows, a count beside the words) and a heading as `NavPartSection` (`title`): the bar's
filter box matches a link by its `label` (the words as the reader sees them: give it translated), as it matches a link
of an app's `InterfaceConfig`, and the arrow keys reach it after the types (Enter follows it); a section's title is
shown while one of its links matches. A link is one of these **only while it is drawn**: it is given to the list when
it is made and taken back when it goes, so a part that shows its link only sometimes (criteria's, while something is
out of date) is matched only then. The parts are drawn inside `NavModelList` (its `children`), which keeps the filter
and the keys. A plain `NavRowButton` in a part is still drawn, but neither filtered nor reached.

### The console ✅

`ConsoleBar`, `Console` and `ConsoleMountProvider`: a bar fixed along the top, 3rem high (`left-32 right-20`, or
`left-80 right-8` while the navigation bar is pinned). A page renders `<Console>` anywhere in its markup, and a
`Portal` puts it in the bar, so it appears after hydration. The bar is hidden (`aria-hidden`, not clickable) unless a
page has a `Console` (each counts itself in `onSettled`), and slides in over 300 ms when one does. On the left: the
type (plural for a list, from the translations), the semantic spaces round an item as tabs before its type, the
item's label, and who made it and who last changed it (`HistoryRow`). On the right: the modules' `consoleActions`
([modules](interface-modules-implementation.md), §14: views for anyone, then the JSON link, then the actions for
someone logged in), the page's own buttons, Delete and Edit.

`ConsoleButton` (primitive): as high as the bar, with a rule on its left; `label`, `tone` (`neutral`, `entity`,
`document`, `danger`), `disabled`, `pressed` (a toggle), `href` or `onClick`, `text`, `current`, `badge`, `newTab`,
`elementRef`; a square unless `text`. A list's console has a *new* button (to `/<Type>/new`) when the type can be
made and someone is logged in.

The colours of kinds are in `primitives/kindTint.ts`: an entity sky (`bg-sky-200`), a document green
(`bg-green-200`), a reified relation that is a document (`ReifiedRelationDocument`) green too, and a model's own
`colour` before either; `kindRule` for the rules, `spaceTint` and `spaceBand` for spaces ([what kind of space a band
is](interface-features.md#what-kind-of-space-a-band-is-)).

### Lists ✅

- **Search** (`ConsoleSearch`): a text box in the console (at most `max-w-xl`) and a *Deep search* toggle. Typing
  searches 250 ms after the last key, or at once on Enter; deep search, which is slow, runs only by its run button or
  Enter. One callback, `onSearch({ query, deep })`; the list page keeps them in the address (`?q=rome&deep=1`, written
  with `replace: true`). Beside the box, how many were found: dark red at 0, with `+` when a word had more hits than
  the API looks at, in a `Loading` and `Errored` of its own so the page does not wait for it. The order menu, the
  modules' filters and the search form: [the order of a list](interface-features.md#the-order-of-a-list-),
  [modules](interface-modules-implementation.md) §14 (`listFilters`), [search form](search-form.md).
- **Results** (`ResultButton`, overridable; a model's `view_card` replaces it): a row for each item, its type a chip
  (`kindTint` and `kindRule`) and its label, in bands for the semantic spaces it is in. A document inside another has a
  button with a layers icon at the right end, to its head document; what modules add (`resultMarks`) is inside the
  link.
- **Scrolling**: the list is as long as all its items and scrolled by the window, but only the rows on show, and 10
  beyond each end, are rendered (`createWindowVirtualizer` in core's `primitives`, a small Solid 2.0 wrapper of
  `@tanstack/virtual-core`). Items are asked for 50 at a time (`LIST_PAGE_SIZE`) as their rows come on show; a row not
  yet come is a grey placeholder. The first item on show is kept in the address (`?at=740`, written with
  `history.replaceState` when scrolling stops), so a reload or going back asks only for the pages on show. Before it
  is measured, the list renders from `at` as for a window 1000px high.
- **Pending**: while a new search is answered, the old results stay, dimmed (`isPending`, `opacity-50`), and the
  console shows a `Spinner` in place of the count.

### An item's page ✅

- **Where it is**: a document inside another has "Contained in" and a `ReferenceChip` to its head (`?show=<id>`
  opens the head's page at it, lit up for a moment), and it is wrapped in what its path (`meta.path`) has after the
  head (`contextPath`, `ContextFrames`): a band for each semantic space, a frame for each document, headed by a link to
  it and the name of its field that holds what follows. Reified relations, conjunctions and embedded objects on the
  path are passed over, and so is a document of a class with `use_in_semantic_space_label=False`.
- **Its contents** (`ItemContents`, overridable): the fields in their order, in a grid of a key column (10rem) and the
  contents; an empty field is left out. An entity is a `ReferenceChip`, chips side by side; an embedded object is its
  rows, indented; a document inside, a reified relation, an annotated value and a conjunction are blocks headed as in
  the form (below), to any depth; a semantic space is a band. A reified relation or conjunction that holds one thing
  can be folded into it ([collapse](interface-features.md#interface-collapsed-reified-relations-and-conjunctions-view-only)).
- **What refers to it** (`IncomingRelations`, exported): after the fields, as chips, the first 25 of each field with
  "and N more" ([large data](large-data.md#reading-an-entity-that-thousands-of-documents-refer-to)); read by itself
  in a `Loading` of its own, so that the item shows first; from 200 references on, only the rows on show are rendered
  (`VirtualRows`). Then the sections modules add (`itemSections`).
- **Not done**: a layout of its own for a conjunction; dates and numbers formatted by language.

### Toasts ✅

`ToastsProvider` / `useToasts` (`context/toasts.tsx`) and `Toasts` (overridable): short messages at the bottom right,
kept clear of the clipboard bar, above a dialog (`z-60`); each goes after 4 s (`TOAST_MS`; an error, `tone: "error"`,
twice as long) or when clicked; the region is `role="status"`. A save says so ("Person “Alcuin” saved"), a form that
is not saved says why. The provider is in the frame, so a toast outlives its page; without one, `useToasts()` is
null and nothing is shown.

### Sessions and logging in 🚧

- **The API's cookie session as it is** (`POST`/`DELETE /api/users/session`, `POST /api/users/session/refresh`,
  `GET /api/users/me`: [api.md](api.md)): HTTP-only cookies, `pangloss_access` (30 minutes, path `/`) and
  `pangloss_refresh` (14 days, path `/api/users/session`), on the interface's own origin. The page cannot read them: it
  asks `/users/me`. `logIn`, `logOut` and `getCurrentUser` are in `interface-core/src/api/fetch.ts`; `ApiClient` has
  `postForm` (logging in is an OAuth2 form) and `delete`.
- **On the server**, `apiClient()` (`interface-app/src/api.ts`) makes a client for the request being rendered, passing
  on its `Cookie` header, so the page is rendered for the user; it must be called when the request is made, not at the
  top of a module. It asks the API at `PANGLOSS_API_URL`; the browser asks `/api`.
- **Kept going** (2026-11-13): the browser's client is `withSessionRenewal(createApiClient(...))`
  (`api/client.ts`): a request refused with a 401 asks for a new access cookie and is sent again, unseen (requests
  refused together share one renewal; the 401s of `/users/session…` and `/users/me` are answers). Only if that fails
  is the person asked: the frame (`onSessionLost`) opens the login dialog over the page and the request waits; logged
  in, it goes on; declined, it fails and the page is read again as for no one. While someone is logged in,
  `keepSessionAlive` renews the cookie at once, at three quarters of its life, and when the tab is looked at again.
  Each renewal gives a new refresh cookie too (the user's decision, 2026-11-13), so a session lasts 14 days from its
  last use; the one replaced is not revoked (two tabs renewing at once would log each other out).
- **State**: `sessionQuery` (a router `query`), read in `Frame` in a memo with `{ deferStream: true }`, so the bar is
  not sent "not logged in" and then changed; after logging in or out the app reads everything again
  (`revalidateAll()`). `userIsLoggedIn()` and `useCurrentUser()` (`SessionProvider`) are for what to show (the API
  refuses what needs a login anyway); reading the user may wait, so it is read inside a `<Loading>`. `useSessionKey()`
  changes only on logging in or out: a module's own `createMemo` that is not a router query reads it first, so it is
  asked again.
- **The login dialog** (no `/login` page): `useLoginDialog().openLogin(onCancel, onLoggedIn)`, from
  `LoginDialogProvider`, opens `LoginDialog` (app) over the page. `Modal` (primitive, overridable): a `Portal`; a
  backdrop that covers the page and does *not* close it when clicked; Escape and the close button call `onClose`; Tab
  stays inside; the focus goes in and comes back; the page behind does not scroll; client-only, so shown after a click.
  Logged in with it, **the dialog goes at once** (its close is committed, `flush()`, before anything is read again),
  and while the session and the page are read again the page's `main` is greyed and `aria-busy`:
  `usePagePending()` (`context/session.tsx`: `useSessionPending()`, `isPending` of the session, or a navigation held)
  read by `PageFrame`, the homepage, the 404 page and a page made by `new-page` (a project's page with its own `main`
  should read it too). The same shows after a logout or a save, which read the session again. Without it the wait is a
  silent hold, which the development build reports as `[SILENT_HOLD]` (2026-12-15).
- **A link followed to another page** (2026-12-16): while the next page's reads are held, the page before stays on
  show greyed and `aria-busy`, by the same `usePagePending()`. Core has no router, so the app says where the router is
  going (`NavigationPendingProvider`, `RoutingPending` in `interface-app/src/App.tsx`): only a change of path counts,
  `latest(() => location.pathname)` against the path on show, so a search or a list's place replaced in the address
  as it is typed greys nothing; it is read whatever it answers, so the wait of every navigation has a reader on
  screen. Only a link to a page of the same route is held (`/Statement/a` to `/Person/b`); one to another route
  (`/Person` to `/Person/b`) shows that page's own spinner at once. Not `useIsRouting()`: its memo is computed at
  once, and with it a page reached by a link was settled before it was put in the document, so a new form's label
  (focused in `onSettled`) missed the focus. With any reader of a held navigation the next page may be settled before
  it is in the document: the label (`TitleBox`) takes the focus once it is there. Tests: Vitest `session.test.tsx`,
  `ItemForm.test.tsx` (the focus of a form settled before it is in the document); dev build
  `e2e/test_dev_mode.py::test_a_link_followed_while_the_next_page_is_read_slowly`.
- **A change of the address's search parameters alone** (2026-12-16) greys nothing of the page, as above: each read
  that follows them greys what it drew and sets `aria-busy` (`isPending` of its memo) while the new answer is read,
  the old one on show. The list page (its filters, order, form and words), the homepage's search (a spinner), the
  calendar's month and years (`?calendar=`), the network page (`?view=`, `?hops=`, `?kinds=`, `?open=`: the graph and
  its list, `network-body`), review's documents, reconciliations and identifications, `/merges` and a user's page
  (`?page=` and their filters). Tests: each page's Vitest, the address changed by the test (`NetworkPage.test.tsx`,
  `YearsPage.test.tsx`, `ReviewLists.test.tsx`, `MergesPage.test.tsx`, `UserPage.test.tsx`); browser:
  `e2e/test_network.py::test_while_a_network_opened_is_read_the_graph_before_is_greyed`.
- **`RequireLogin`**: wraps a page that needs a login (`/:type/new`, `/:type/:id/edit`). No one logged in: none of it
  is shown, the dialog opens, and giving up goes home (`replace`, so Back does not return). The server renders none of
  it for an anonymous visitor.
- **Not done**: a page loaded by the server after the access cookie has run out is drawn as for no one, then changes
  when the browser renews the cookie, because the refresh cookie is sent only to `/api/users/session` (widening its path
  was declined by the user, 2026-11-13). The old stubs `/api/interface/session` (501) were removed from
  `pangloss_interface/api.py` on 2026-12-10.

### Reading and writing ✅

`interface-core/src/api/fetch.ts` has a function for each route the interface uses, each taking the client: reads
(`listItems`, `getItem`, `getEditView`, `getIncoming`, `autocomplete`, `searchItems`, `searchEverything`,
`getCurrentUser`, which is undefined on a 401, and others) and writes (`createItem`, `updateItem` with `If-Match`,
`deleteItem` with `If-Match` when given the version; there is no undelete). A failure is an `ApiError` (`status`,
`detail`, and the rest of the answer as `body`); `problemsOf` reads a 422 into lines, `serverProblems` into paths.
The app wraps the reads in the router's `query` (`interface-app/src/queries.ts`), and a page reads them in an async
`createMemo` inside `<Loading>` and `<Errored>` (whose fallback is given the error as an accessor). The read routes of
abstract types exist, so the list of an abstract type holds the items of its subtypes. Tests: `api/fetch.test.ts`
(a fake `fetch`) and `api/fetch.live.test.ts`, which runs against a real API only when `PANGLOSS_LIVE_API` is set.

### Forms: making and editing an item ✅

- **Routes**: `/:type/new` and `/:type/:id/edit` (`New.tsx`, `Edit.tsx`, both in `RequireLogin`), each `ItemForm`
  (overridable); Save goes to the item's page, Cancel to the item or the list; Cancel and Save are at the far right of
  the console. An item's console has Edit for someone logged in; a document inside another is edited in its head's
  form, at `?show=<id>`, which scrolls to its block and lights it up. The edit form is over a room shared by everyone
  who has the item open ([editing together](interface-features.md#editing-together-)).
- **State**: a Solid store (`createItemFormState`, `ItemFormProvider` / `useItemForm` in `context/form.tsx`), read and
  written by path (`schema/formValue.ts`: `getAt`, `setAt`, `removeAt`), so typing changes one leaf. It starts as the
  edit view, or `blankItem()`; `cleanForSave` makes the body. What counts as changed, the warning on leaving and the
  stash: [unsaved changes](interface-features.md#unsaved-changes-and-stashed-items). Checks before saving (valibot
  schemas made from the export) and how a problem is shown: [form
  validation](interface-features.md#form-validation-in-the-interface).
- **Editors** (`components/form/`): `ItemFields` (the label, an entity's URIs, then the fields), `ModelFields` and
  `FieldEditor` choose by the kind of field: `LiteralEditor` (text, numbers as `NumberInput` with joined up and down
  buttons, checkbox, date, an enum or `Literal` as pills, `ChoicePills`, or a select past eight values, a typed dict,
  lists of these), `AnnotatedEditor`, `EmbeddedEditor` (a menu of its types; a model may give an editor of its own
  with `InterfaceMeta(edit_card=...)`, as `pangloss_dates` does for `Date`, [dates](dates-implementation.md)),
  `RelationEditor`, and `JsonEditor` for anything else, so nothing is uneditable. `allowOnly(pattern)` refuses
  characters that cannot be in a value. The label is a large box (`TitleBox`) whose text the console shows as it is
  typed. A field's row has its name in a 10rem column while there is room (a container query: narrower, the name goes
  above and the indents shrink), its description under it, and a `*` that turns green when a required field has
  something in it.
- **Nesting**: a document inside is edited in place in a `Block`, to any depth: a head bar (the type as a chip, the
  label, fold, cut, copy and remove), and its fields indented under a rule in the colour of its type; a block five
  deep starts folded, and what is in it is made when it is unfolded (`components/nesting.ts`). A semantic space is a
  band; a reified relation and a conjunction are blocks of their own fields.
- **Relations**: a relation that can hold entities has their search at once (`EntityPicker`, the API's autocomplete;
  never the item itself), with a button for each other type it can hold (`ChoiceButton`); with `default_reified_type`
  an entity found is put in that reified relation (`schema/relationLayout.ts`). A **+** joined to the search makes a
  new entity in a dialog (`PickOrCreate`, `EntityCreateDialog`). A field bound to fields of what a relation holds is
  copied there as it is typed ([field binding](relations.md#field-binding), `schema/binding.ts`).
- **The type menu** (`TypeMenu`; `schema/typeChoices.ts`): wherever a type is chosen, the plain types and the same
  types inside each semantic space the field takes, by the hierarchy (abstract classes shown, not chosen), in columns
  split at the last ancestor all have in common; with one choice there is no menu. Keys as in any menu.
- **Narrowing and widening** a document inside another (`RetypeButtons` in `form/Retype.tsx`, `schema/retype.ts`):
  ↧ to a concrete type below, ↥ to a concrete ancestor, where the field allows one. Only in the client: the document
  keeps its id. A field of the new type takes the value of the field of the same name or the one it stands for (the
  export's `subclasses`). A narrowing never loses anything: a type below that has no room for what is filled in is
  greyed in the menu with what it would lose ([implied types](implied-types.md)); a widening that would lose something
  asks first. Not for the item a form is for, nor for reified relations, conjunctions or spaces.
- **Not done**: reordering the items of a list.

### Pages of modules

The review panel and queue are in [review.md](review.md#the-interface-the-review-panel-and-the-queue-plan-of-2026-11-03-built),
the calendar's pages in [calendar-implementation.md](calendar-implementation.md) (phase 5), the typology's in
[typology-implementation.md](typology-implementation.md).

### Working on it

`pangloss dev` and `pangloss interface dev --link` in `pangloss-demo`, then `http://localhost:3000`. The demo's copy in
`.pangloss/interface` is written over by every command. Every fixed text is a `t()` slot with its translations
([translations](translations.md)). A component's test is a `*.test.tsx` that starts `// @vitest-environment happy-dom`
and renders with `render` from `@solidjs/web` (Vitest; `vitest.config.ts` gives Solid its browser build).

## Decisions to make next

Checked against the code 2026-12-17, item by item (the list in `TODO.md`, "Interface decisions", and the one this
section had). ✅ built, ❓ open.

| Decision | State | Where |
|---|---|---|
| Solid 2.0, Vite, Node | ✅ | above; `interface-app/package.json` |
| Styling: Tailwind, utility classes only | ✅ | `interface-app/src/styles.css`; "Styling" above |
| Sessions: the API's cookies, renewed unseen, the login dialog | ✅ (🚧 only for a server render after the access cookie ran out: declined, above) | `interface-app/src/api.ts`, `interface-core/src/api/client.ts`, `context/session.tsx`, `interface-app/src/LoginDialog.tsx` |
| The production proxy for `/api` | ✅ the interface's server passes `/api` (and `--api-path` paths) on to `PANGLOSS_API_URL` | `interface-app/serve.mjs` (production), `interface-app/vite.config.ts` (development) |
| Forms from the models | ✅ | `interface-core/src/components/form/` ("Forms" above) |
| Per-model components (a model to a component, falling back up its parents, carried by `ComponentsProvider`) | ✅ as `InterfaceMeta`'s `list_page`, `item_page`, `view_card`, `edit_card`, naming a module's component | `interface-core/src/context/modules.tsx` (`useCustom`); [modules](interface-modules-implementation.md) |
| Replacing a library component everywhere | ✅ in the code only: `createComponentMap(overrides)` | `interface-core/src/registry.ts`; the map is made in `interface-app/src/components.ts`, which is in the wheel |
| A project's own pages | ✅ `<project>/pages/*.tsx` | `interface-app/src/projectPages.tsx`; [homepage and pages](homepage-and-pages.md) |
| A project's own code otherwise: an interface module in a project app | ✅ an installed app of the project with an `interface/` folder is a module like any add-on's (the demo's `demo_app/interface`) | [modules](interface-modules-implementation.md) |
| **Project overrides**: a folder of the project's files laid over `.pangloss/interface` when it is prepared | ❓ not built | below |
| `@pangloss/interface-core` stays in the wheel (not published to npm) | ✅ for now | `pangloss_interface/js/` |
| `Fulfils` in the export | ❓ not exported; what it would need and do is below | `pangloss_interface/meta.py`, `pangloss_models/export.py` |

**`Fulfils`: what the interface would need, and what it would do** (2026-12-17, not built). A class that fulfils
another (`Activity(Document, Fulfils[PersonInPlace])`, [relations](relations.md#fulfils)) is already drawn correctly
where it is its own class: its form has the fulfilled class's fields (they are its fields in the export), and a list or
search of `PersonInPlace` that finds an `Activity` gives it as an `Activity`, which the interface shows by its own
type. What it cannot say is *why* it is there, or offer it where a reader looks from the fulfilled side. The export
would need two things: on the model, `fulfils: ["PersonInPlace"]` (and, on the fulfilled one, `fulfilledBy:
["Activity"]`, as `get_listed_types` works it out); on a field that stands in for one of the fulfilled class's
(`subclasses_parent_fields`), `standsFor: {model: "PersonInPlace", field: "located_person"}`. With them the interface
would: (1) let the list page and the search form of `PersonInPlace` narrow to `Activity` too (their type menus offer
`concreteTypes` only, so the fulfilling class is found but cannot be chosen); (2) say on the form and the page of an
`Activity` that it is also a `PersonInPlace`, and on `person_responsible` that it is that class's `located_person`;
(3) leave relation fields alone: a relation to `PersonInPlace` takes the class and its subclasses only, not a class
that fulfils it (`get_listed_types`' docstring), so the pickers and the paste checks are right as they are.

**Project overrides: what exists instead, and the question.** A project already changes its interface without a
folder laid over the copy: a model's pages and cards by `InterfaceMeta` naming a module's components; anything a
module may add (sections, notices, actions, rows of a new item, list labels, slots) by an interface module in one of
its own apps; whole pages by `pages/`; words by `translations/`. What it cannot do is **replace a library component
everywhere** (the `ReferenceChip`, the `NavBar`, the `Modal`): the map that would take its replacement is made in
`interface-app/src/components.ts`, inside the wheel, and an overrides folder was meant for that, and for styling.
*For the user:* is an overrides folder still wanted? **Recommendation:** no folder; instead, let a module's manifest
give `components: { ReferenceChip: … }`, which `createComponentMap` takes as it starts (the one place it is made),
checked by `pangloss interface check` as the other keys are. It keeps one way of adding code (modules), and a file laid
over the app's own would break at each upgrade without saying so.

## Known issues

None known (2026-12-10). `braces`, which `npm audit` reported, is no longer in `package-lock.json`. Solid is released:
`solid-js`, `@solidjs/web` and `@solidjs/signals` are pinned at 2.0.4 in `interface-app` (not 2.0.5, which hydrates
wrongly: see the skill's interface reference), and the router, meta and Vite plugin are on `^2`/`^3` ranges.
