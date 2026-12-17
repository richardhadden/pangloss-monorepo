# The interface

What is particular to Pangloss's web interface: where things are, the rules of its code and its look, how a package
adds to it, and how it is tested. For the Solid 2.0 API itself use the `solidjs-v2` skills; for Tailwind, `tailwind-ops`.
The reference is `implementation_docs/interface.md` (architecture), `implementation_docs/interface-modules-implementation.md` (modules),
`implementation_docs/interface-features.md` (features, as built) and `implementation_docs/translations.md`; `implementation_docs/interface.md` also says what is built, part by part.

## Contents

- Where things are
- The stack, and what it rules out
- How the interface knows the models
- The layers of `interface-core`
- Rules of the code
- Rules of the look
- Text: every fixed string is a slot
- Interface modules: how a package adds pages and parts
- Running it
- Tests

## Where things are

```
packages/pangloss-interface/src/pangloss_interface/
  cli.py, api.py, meta.py, config.py, modules.py, workspace.py, typescript.py   the Python side
  translations/ui.jsonc                                                          the words of core and app
  js/                                                                            an npm workspace
    interface-core/src/    the library (@pangloss/interface-core)
      types/ schema/ api/ room/ context/ primitives/ components/ registry.ts
    interface-app/src/     the application: App.tsx, routes.ts, pages/, queries.ts, styles.css

<app>/interface/           an interface module of an installed app (pangloss_dates, pangloss_review, …)
  interface/                                                                     pangloss_interface's own module: the pages for merging entities
<project>/.pangloss/interface/   the copy that is built and run. Written over by every command: never edit it
```

## The stack, and what it rules out

- **Solid 2.0** (released: `solid-js`/`@solidjs/web`/`@solidjs/signals` 2.0.4, pinned, `@solidjs/router` 2.0.1, `@solidjs/vite-plugin` 3.0.1,
  `@solidjs/meta` 2.0.0 since 2026-11-18; released in lockstep). Not Solid 1.x, not SolidStart, never React. Most examples on the web, and much of what a model
  remembers, are 1.x: check the API in the `solidjs-v2` skill or at v2.solidjs.com before using it.
  **Not 2.0.5**: it hydrates server-rendered pages wrongly (68 browser tests failed in production builds; the unit
  tests did not show it). Run all of e2e before taking a later one. The code is ready for what 2.0.5 changed: a store write, like a signal's, is read back only after the flush (a form's `plain()` has it at once,
  its `get()` does not), and an `onCleanup` may not write state (an error on the dev server only): return the cleanup
  from `onSettled` or an effect, or make the signal `ownedWrite`.
- **Tailwind v4 for all CSS.** Utility classes only; `interface-app/src/styles.css` holds the theme.
- **Server-rendered** (streaming SSR, then hydration) by the Solid Vite plugin. Node is the default runtime; Bun is
  allowed.
- **The browser talks only to the interface's server**, which passes `/api` to the Pangloss API. One origin: no CORS,
  first-party cookies. Login is the API's cookie session, through a dialog (`useLoginDialog().openLogin()`); there is
  no `/login` page. A server render passes the request's cookies on, so the page is rendered for the user. The
  browser's client renews the access cookie by itself and, when the session cannot be renewed, opens the dialog over
  the page and makes the request wait (`withSessionRenewal`): a page or module does nothing about a 401 of a write.

## How the interface knows the models

`pangloss_models.export.export_models()` turns the initialised models into plain data: every model's kind, fields
(with the JSON `key`, validators, markers, bindings), the types a relation can hold, incoming relations, traits,
subclasses, and what other packages add through `InterfaceMeta`. `typescript.py` writes it as `generated/models.ts`.
Pages, forms and the search form are all made from it, read through `useModels()` / `useModel(name)` and the pure
functions of `schema/`.

So a new thing the interface must know about a model is **exported from Python**, typed in
`interface-core/src/types/models.ts`, and guarded by `test_models_match_typescript.py`. The interface does not keep
its own description of a model. The models are exported when a command starts: restart `pangloss interface dev`
after changing them.

## The layers of `interface-core`

```
types  <  schema  <  api  <  room  <  context  <  primitives  <  components  <  registry  <  index
```

A layer imports only from layers below it; the library never imports the application or a module. `npm run
check:layers` (and `pangloss interface check`) fails otherwise. `schema/` is pure functions over the definitions, and
is where logic goes so that it can be tested without a DOM.

**A component that could be replaced is never imported by another**: it is taken from the map,
`useComponent("ReferenceChip")`. The application builds the map (`createComponentMap`), so a project's replacement is
used everywhere, inside the library's own components too.

## Rules of the code

Components run on the server as well as in the browser, and Solid 2.0's development build stops on mistakes its
production build lets through.

- Never destructure props; read `props.x` where it is used. A snapshot of a prop in a component body needs `untrack`.
  **An event handler reads props inside itself**: `onBeforeInput={(event) => allowOnly(props.allowed)(event)}`, not
  `onBeforeInput={allowOnly(props.allowed)}` or `onX={props.kind === "a" ? f : undefined}`, which read the prop where
  the handler is given, outside any tracking scope: `[STRICT_READ_UNTRACKED]` on the development server (a component
  prop as `onRemove={...}` of a child component is not a handler of an element, and is fine).
- No `window`, `document` or `localStorage` outside an effect or `onSettled`. No per-request state at module level.
- Choose between elements with `<Show when fallback>`, never a ternary or `&&` in JSX. Conditional classes use the
  object form, one class per key; a ternary is only for a plain attribute value.
- Effects are split: `createEffect(() => tracked, (value) => { … })`. A signal read in the second function needs
  `untrack`.
- **Never write a signal while rendering** (in a component body, an `Errored` fallback, a `ref` that sets state). The
  dev build halts the whole application. Writes go in event handlers, the second function of an effect, `onSettled`
  or a microtask.
- **Make no reactive primitive inside `onSettled`**, and do not read the router's `useSearchParams()` there (it makes
  some lazily): read it in the component body.
- An async read is a `createMemo` shown inside `<Loading>`; errors in `<Errored>` (whose fallback gets an accessor,
  `err()`). Saves are actions. Setters are batched: a read straight after a write is the old value.
- `For` gives the item as a plain value and the index as an accessor. Key a list whose items are made anew on each
  update (`keyed={(item) => item.value}`), or every row is made again. **With `keyed={fn}` the item is an accessor, `item()`**: read as a plain value it is silently empty, and a module's types are checked only by `pangloss interface check`.
- **The text of an `<option>` that other options follow is `textContent={...}`, not a child expression**: the browser
  counts the expression and the server does not, and the options after it are not taken over on hydration.
- **A prop that is elements is read once**: each `props.buttons` makes them again. To ask whether there are any and
  then show them, `const buttons = children(() => props.buttons)` and read `buttons()`.
- **On the server nothing is written to a signal, not even from an `onCleanup`** (the server discards each pass of a
  boundary): register such a cleanup only `if (!isServer)`.
- A `lazy` must be given a file's module as it is (it carries `$$moduleUrl`): a `lazy` that returns a wrapper of its own hydrates as a key miss (`[LAZY_ASSET_UNMAPPED]`). Put what goes round it outside the `lazy`.
- Code a page needs only once its data has come (a module's `lazy` components) is started with the data, not after
  it: `useModules().preloadItemPage(type)` on an item's page. Otherwise the server renders the page in one pass for
  each thing it waits for.
- An error thrown while the server renders reaches the page as "Internal Server Error" in the built interface unless
  it is marked `markSafeError` (as `ApiError` is). Test such a page in the built interface, not only in development.
- What most pages do not show is `lazy`, so that it is not in every page's code: in the map, `ItemForm` and `ItemContents`; also `SearchPanel` (and `SearchFields`, its fields alone), the virtualised branch of `VirtualRows`, the delete dialog and a chip's clip buttons. A page that shows one of the map's after reading data starts it with the data (`preload(ItemContents)`). A new import from a page-wide component can undo this: `e2e/test_code_splitting.py` guards it. A `lazy` first rendered while hydrating must also have been rendered on the server, or the page crashes: what depends only on the browser (the clipboard bar) uses a plain `import()` in an effect instead.
- **A box that is the reader's once it is drawn gets its starting text from a plain name**: `const starting = untrack(() => props.initial.label)`, then `value={starting}`. Written `value={props.initial.label}` (or `initial.q`: anything but a plain name) it is taken for something that changes, and is put in the box again whenever another attribute of the box is drawn again (a translated placeholder or label, when the language changes) or the object is a new one (a page that follows a feed): what was being typed is lost. A box bound to a signal that typing sets is not affected.
- A `live()` feed is opened only in the browser: draw what reads it inside `<Show when={inBrowser()}>` (`const inBrowser = createInBrowser()`, core). Rendered on the server it gets a first answer, and the browser never opens the feed. Open it through `whileVisible(...)` (core): an open feed holds one of the browser's six connections to the host, and feeds in background tabs left new pages stalled. The parts every feed needs are core's, and a module writes only what is its own: on the server `createRequestApiClient(getRequestEvent()?.request)` (the API, asked with the reader's cookies) and `pollChanges({ read, every, signal })`; in the store, `createFeedReader(open, api)` (one connection, closed on leaving; when the access cookie has run out, which the feed's server meets as a 401 from the API, it asks for a new one and opens the feed again: `live()` itself passes an error on and does not reconnect, so a feed read without it dies after half an hour).
- **A page's reads that do not need each other's answers start together**: one memo with `Promise.all` of them,
  not a memo keyed on another's answer. Each read that waits for another is a pass of the server's render, which the
  development build reports as `[SSR_BOUNDARY_WATERFALL]` (comparison's page of two was four passes before it did: the
  statements waited for the comparison to name their classes). In the browser, three reads one after another are
  `[ASYNC_WATERFALL]`: a section that is read again on login (`useSessionKey`) waits for the page's read of the item
  again, as its `props.type`/`props.id` come from it; "Similar" asks at once with the type and id the item had
  (`isPending(read) ? latest(read) : read()`, only when the session changed; comparison's `Compared` section the same, `readOnce`) and hands a read made again with the same
  of everything the one already made (no second request). A read that needs another's answer (the labels of a list)
  follows it: two in a row is said only as `info`. Hard-load a new page on the dev server several times and
  read its log (`server_reports` in `e2e/test_dev_mode.py` holds a test to its own pages).
- A module-level memo that depends on who is logged in reads `useSessionKey()`, so it is fetched again on login and
  logout. **A read that is made again while the old answer stays on show** (a login, a version counter bumped after
  a write) shows that it is: `isPending(memo)` greys what it drew and sets `aria-busy` (`MonthPage`, `List`,
  comparison's section and page of two, and every read that follows the address's search parameters: the calendar's
  years, the network's view and `?open=`, review's three lists, `/merges`, a user's page; a change of them alone greys
  nothing else, as it is no change of page; the whole page after a login, logout or save, or while a link's next page is
  read: `usePagePending()` (the session's `useSessionPending()`, or where the router is going, which the app gives by
  `NavigationPendingProvider`), which `PageFrame` reads, so a page with a `main` of its own reads it too). While a
  navigation is held the next page may be settled before it is in the document: what `onSettled` does to the document
  (a focus) must wait until the element `isConnected`. Without it the writes of that tick are held silently, and past 200 ms the
  development build reports `[SILENT_HOLD]` (the browser tests fail on it): never mend that by committing a write
  earlier.
- **A link from one item's page to another's gives the item page's sections new props, not a new instance**: what a
  section keeps (signals, what a child told it) is of the page before until it is read again, and while the page
  changes, props read outside a computation (an event, an effect's second function) are still the page before's. Tag
  what is told with the item it is of, from inside the computation, and show it only while it matches (`listLabels`'
  `of`). Reading a prop such as `props.model` in a section's body is a `[STRICT_READ_UNTRACKED]` (it is `ItemSections`'
  accessor): read it in a memo.
- **Text that is stored and read by everyone** (a label made for the reader, as comparison makes a judgement's) is in
  the project's default language, `tDefault` of `useTranslations()`, not the reader's `t`.
- Decide what a logged-in user sees with `userIsLoggedIn()`. It reads a context each time it is called: call it in JSX or a memo, never in what a click may read (a prop getter passed down and read in a handler throws "Context can only be accessed under a reactive root"); for a value read later, take `useSessionKey()` in the component.
- A page that shows an `ItemForm` gives it `guardLeaving={useLeaveGuard()}` (`interface-app/src/leaving.ts`), so a
  form with changes asks before it is left (implementation_docs/interface-features.md#unsaved-changes-and-stashed-items).

Known traps of the current release candidate are listed in `implementation_docs/code-reviews.md`. The development server
says when one is met (`[SSR_BOUNDARY_WATERFALL]`, `[SERVER_WRITE]`, `[STRICT_READ_UNTRACKED]`, "Hydration key miss"):
read its output after clicking through what you changed. The browser tests fail on them (`dev_url` in
`e2e/conftest.py`).

## Rules of the look

- **An item shown as a reference is a `ReferenceChip`** (`useComponent("ReferenceChip")`, with `type`, `label`,
  `href`): in lists of what refers to something, dialogs, panels, toasts, search results. Never a plain link, never
  "TYPE label" as text. The user asked for this to hold everywhere unless they say otherwise for a case. What is
  said of an item goes beside its chip, never in its label: the words a search found it by (`foundBy`, "found by
  "karolus"", `foundByWords`) are small and muted after the chip, the list's `ResultButton` or a picker's label; an
  entity merged into another but kept where it is named (`mergedInto` of the reference, the chip's prop of that name)
  has "merged into" and the survivor's chip after its own (after a module's own `viewCard` too: the chip draws it, the
  card is not told).
- **A button that stands by itself takes `buttonClass(kind, size)`** (or is a `Button`): `ordinary`, `primary`
  (slate-700: never sky, which is the entities' colour), `danger`, `quiet` (actions in each row of a table), `add`; `sm`
  26px, `md` 32px in a dialog's footer. A button in a bar (a panel's or dialog's head: Close) is as tall as the bar,
  `barButtonClass` / `barIconButtonClass`. One of several chosen is `segmentedClass` + `segmentClass(chosen)`; a state
  is `badgeClass`, a number `numberBadgeClass`; a table uses `tableClass` and its fellows. All in core `primitives/`.
  The look is flat: no gradients or shadows of light (tried and taken out, `implementation_docs/look-and-feel.md`).
- **Before building a control, find the one the interface already has, and use it.** The corrections that cost
  the user most were controls built afresh beside an existing one. In particular:
  - *choosing one of a few things* is `MenuSelect` (the menu of the search form; exported from core), never a native
    `<select>`;
  - *a box that filters a table* filters as it is typed (a moment after the last key, the address replaced, not
    added to), with no Search button; asked of the server where the table is a page of something longer;
  - *going between pages of one part of the interface* is links in the console (`ConsoleButton` with `href`, `text`,
    `current`, and a `badge` for a count), not tabs or a button group in the page. What only filters the page
    (a status, a type, whose tasks) stays in the page;
  - *an action on a part of a document* is in that part's head bar (an interface module: `partActions`,
    `place: "bar"`), not a wide button in the body under it. **One that matters (confirming) is first in the bar,
    after the type, and says what it does in words** ("Confirm identification"), at the other end from the square
    icons that cut, copy and remove: an icon beside those was "too easy to click Cut". Keep icon-only for the
    ordinary, familiar ones.
  - *what is done to a part in a form is an edit of the form* (`PartActionProps.replace`), saved with the rest: not
    a request that rewrites the saved document, which would make the person save first and read the page again.
    Someone works through a document and saves once (review's Confirm; the server acts on the save).
- **What chooses what a section shows is in the section's bar** (`SectionBar controls`): a small `MenuSelect` at the
  right end, each after a caption (`sectionBarCaptionClass`) that says what it chooses, never a bare menu whose
  value ("default") has to be guessed at, and never a row of their own under the bar.
- **Chips.** A type is always a tinted chip, in the colour of its model: give a new model its colour with
  `InterfaceMeta(colour=...)` and do not leave it the default green or blue where it means something else (an
  `Unreconciled` is rose). Something that is two things is two chips joined as one, the qualifier first
  (`Unreconciled` then `Person` and the label), not one chip that hides one of them. **Where chips or their buttons
  touch there is no rounding and one hairline**: only the outer corners of the whole are rounded. Every chip is the
  same height (30px), whatever is in it: do not put a text box in a chip's row. A button that ends a chip is as
  wide as the chip is tall. **Where a chip is one of several to choose from** ("This is the one", "Choose", "Cite",
  "Use", "Confirm as this one"), **the chip is not a link** (no `href`: one does not leave a list one is choosing
  from) **and the button that chooses it is a part of the chip**: given as its `actions`, with `chipActionClass`
  (core), never a button beside it.
- **The form of an entity never offers that entity** in the searches of its relations (`EntityPicker exclude`, given
  `form.headId` by `ModelFields`): nothing is related to itself. A module leaves out more with `notOffered` (a
  typology: the types above and below a type). Only the interface: the API refuses it where a package says so (a
  typology's type is not its own type, nor that of a type above or below it).
- **A chip never makes the page wider.** A chip cuts its label short (`max-w-full min-w-0 truncate`), but only if
  everything round it lets it: a flex or grid item that holds a chip has `min-w-0` (and `max-w-full` where it is
  sized by its content, a row of an `items-start` list), and a grid column beside a chip's that must not be
  squeezed to nothing has a least width that is not its content's (`minmax(min(12rem,30%),1fr)`, the labels of
  Similar: a least width of `max-content` moves the chips when the labels come), not `minmax(0,…)`. Where a row is
  too narrow for a chip beside the rest, stack it (a container query: Similar below `@lg` puts each chip on a line
  of its own), rather than cut the chip to nothing. Try a label of 300 characters, with the navigation bar
  pinned open.
- **A search in a form looks as the search for an entity does** (`EntityPicker`: as tall as a field, the results
  rows in a list that drops under the box, a button joined on to its right end). The homepage's search is reused
  there as `GlobalSearch inForm` with a `placeholder` that says what it finds (the citation picker); "Quick search"
  and the tall box are the homepage's and the popup's only.
- **What a nested item's path says of it** (the walk, ported to `schema/spaces.ts`: `signatureOf`, `statusOf`,
  `markOf`, which pass the models' `space_cases.json`) is marked by `AssertionMark` (in `SpaceBands.tsx`). Where an
  item is shown away from the document that holds it, give its `meta.path` to `ReferenceChip` or `ResultButton` as
  `path`, and they draw the mark: nothing for what is asserted or what a plain space gives, so a project with no
  space options or grounds sees none. A space's degree (`Degree()`) is in words (`useDegreeName`), beside the space's head.
  A head's own ground is said under its title (`Item.tsx`): its mark (`AssertionMark` with `head`) and, where the
  ground names whose claim it is, "According to" and those entities as chips (`accordingTo`, which reads the field as
  the server does: through what a wrapper holds, never through a stand-in, `standIn`, nor a guess no person has
  confirmed, `unconfirmed`); that field's own row is then not drawn again (`ItemContents`' `exclude`,
  `accordingToField`), in the view only. A module that is told what something is draws the same mark by its name
  (`AssertionMark` with `status`, no path): do not make a look-alike badge.
  A band is a flat, faint tint and nothing else: no shadow inside it or under it (sunk and glass were both tried and rejected, 2026-12-07), and **no pattern** (the patterns by kind were taken out, 2026-12-07: thin lines and
  dots are a blur on an ordinary screen; do not bring texture back). What the space itself says (denies, forbids, a
  possibility...) is its colour, where its class chose none (`spaceColour`): draw a band with `spaceBand`
  (`primitives/kindTint.ts`), never `spaceTint` alone, so that a space is the same colour wherever it is drawn
  (implementation_docs/interface-features.md#what-kind-of-space-a-band-is-).
- **What is saved and should not be rewritten is shown, not offered in a box**: a chip, with buttons for what can
  be done to it. A box is for what can be changed.
- **Colour says what a thing is for**: yellow for what waits for a person to confirm, red for removing, slate for
  the ordinary. Do not pick a colour for decoration.
- **Nothing consequential is done unseen, or by a slip.** An action that changes something elsewhere (gives URIs to
  an entity) asks first in a dialog that names what and whom; one that changes only what is on the screen does not
  ask. A dialog, not a panel beside a table: the table keeps the width of the page. A table of tasks leads to the place where the thing is seen (the form, at the part: `/Type/id/edit?show=<id>`
  scrolls to it and lights it up) and does not do the task from the row. A row of something to be worked on links to
  its form, not its view. **A page that is read changes nothing**: what is done to a part of a document (reconcile,
  confirm) is offered in its form only; the view shows it, and the review flag counts what is outstanding.
- **A correction is a rule, not a patch.** When the user corrects one place, find every place with the same pattern
  and change them all in the same turn (the other pages of the same part of the interface, the dialog, the form),
  and say which. Being told the same thing twice about two pages is the failure to avoid.
- Text of the frame (not content) is `uppercase font-semibold`. Every icon has `select-none`. Icons are drawn thin and sharp: `stroke-linecap="square"`, mitred joins (the default), and on a 24-unit viewBox `stroke-[1.5]` at `size-5`, `stroke-[1.75]` at `size-4`, `stroke-2` at `size-3.5` and smaller, so that the line is the same weight on screen.
- **Anything that names a type carries `data-type-info={modelName}`** (the raw name of the model). The one `TypeInfoPopup` in the frame then describes it on hover + Alt; a new chip needs nothing else. Add `data-type-info-side="right"` to place it beside rather than under.
- A page says its window title with `PageTitle` (core), not `Title`: `Function | label | type | project`.
- Colours of types come from `InterfaceMeta(colour=...)`: blue for entities and green for documents by default.
- Extract a repeated piece into a component, but ask the user before adding a new shared one. Core has, for any page: `PageFrame` (the `main`, inset as the console is), `Pager`, `CloseIcon`, `Spinner`, `readableTime(value, language())`, `firstParam(search.x)`, `itemHref({type, id})` (an item's page: do not write `/${type}/${id}` again), `itemTitle(definitions, item)` (what to call an item where its label goes: the label, or for one with none the start of its first text, else undefined) and `useItemName()` (`itemName` with the page's words: that, or else its class's name; never its id. Every chip, heading and dialog that names an item uses it, a reference too, which has no fields to read; a label that is stored for everyone gives `itemName` the class's own name, `(model) => model`, not the reader's). **A new shared file is a request more** on every page that reaches it, as the build stands (a file used by the frame and by lazy code becomes a chunk of its own): put a small shared thing in a file that those pages already load, and measure (`implementation_docs/code-reviews.md`).
- **Nesting is bounded by folding, not by depth.** A block five deep starts folded, in the view and the form
  (`components/nesting.ts`), and what is folded is not made: a document can nest without limit, and making sixty
  levels at once overran the call stack. The rows of fields are a container query of what they are in
  (`fieldGridClass`, `nestedClass` in `form/styles.ts`): keep new layout inside those classes' tiers.
- The user works on a retina screen and sees half-pixel faults. `border-[0.5px]` draws a full CSS pixel in Chrome,
  so nested boxes must not rely on a half-pixel negative margin to overlap: draw the outer hairline as an
  `after:absolute after:inset-0` overlay. Check thickness in a screenshot's pixels, not by eye. Vertical rhythm was
  reviewed in `notes/vertical-rhythm-2026-11-03.md`.
- Look at what you built. Take a screenshot of the page with real data (the demo's models) before saying a visual
  change is done, and of a join or a corner at 4x (`document.body.style.zoom = 4`, then a screenshot of the
  element): rounding, doubled hairlines and a button that is not square do not show at full size. Compare it with
  the nearest thing of the same kind already in the interface, side by side: height, corners, hairlines, colour.

## Text: every fixed string is a slot

No English in a component. A string a person reads or hears (labels, placeholders, tooltips, `aria-label`s) is
`t("slot_name")` from `useTranslations()`, with its texts in a `ui.jsonc`:

- core and the application: `packages/pangloss-interface/src/pangloss_interface/translations/ui.jsonc`;
- an interface module: **its own app's** `translations/ui.jsonc` (`review_*` in `pangloss_review`, and so on);
- a project's own words and overrides: `<project>/translations/ui.jsonc`.

Give each new slot its text in every language the file has (English, German and French at present);
`pangloss interface translations check` reports a slot without one. Names of models, fields, enum members and the fixed texts of a `Literal[...]` field (`values`; the form and the page
say the name, `valueName`, never the stored `ground_failed`) come from `models.jsonc`, which `pangloss interface translations generate` keeps in step with the models while keeping
manual edits. See `implementation_docs/translations.md`.

## Interface modules: how a package adds pages and parts

An installed app ships a small Solid library in `<app>/interface/` (`pangloss interface new-module <app>`). Its
`src/index.ts` is a manifest:

```ts
export default defineModule({
  name: "pangloss_calendar",              // the app's name
  requires: [],                           // other modules it uses
  components: { MonthPage: () => import("./components/MonthPage") },   // lazy
  routes: [{ path: "/calendar/:calendar/:year/:month", component: "MonthPage" }],
  // also: collapseRules, consoleActions, newItemActions, newItemFields, editItemFields, itemSections, itemNotices, incomingViews, resultMarks, userHref, notOffered, partActions, listLabels, listFilters, labelFormatters, slots
});
```

| The package wants | It uses |
|---|---|
| Its own list page, item page, view card or edit card for a model | `InterfaceMeta(list_page="app:Name", item_page=…, view_card=…, edit_card=…)` on the model |
| A page not about one type (a month, a tree, a queue) | `routes` in the manifest |
| Links and sections in the navigation bar | `<app>/interface_config.py`: `config = InterfaceConfig(nav=[NavModel(...), NavLink(...)], sections=[...])` |
| A button or panel in the console of a page | `consoleActions` (`{ loggedIn: true, load }` if only for someone logged in: no one else fetches its code; `applies: (model) => boolean` if only for some classes, decided by what the export says of the class, `model.extras` from `hooks.definition_extras`: on any other class's page and form its code is not fetched and nothing of it runs, as Zotero's link action, `extras.zoteroTarget`). The console draws the two kinds apart, whatever the order of the modules: the plain ones, which show the item another way (network, RDF, timeline), together; a small space; then those for someone logged in, which do something to it (review, history, merge), with Delete and Edit last. An icon alone, no word, unless the action matters enough to say (`text`) |
| A button on the form of a new item that fills it in, or sends it another way | `newItemActions` (`NewItemForm`: `get`, `set`, `sendBy`) |
| A row among the fields of a new item's form (page and relation dialog), with the same powers | `newItemFields` (draw a `FieldRow`); in the dialog, `form.use(item)` takes an existing item instead, `form.usable(item)` saying whether the field would (pangloss_names' "Did you mean…?") |
| Fields a form must not edit (kept up to date by the package) | `Protection(read_only=...)` on the model: exported as `readOnly`, left off every form |
| Fields a person may set but forms need not show (per class) | `InterfaceMeta(hide_on_forms=(...) or a function of the class)` |
| A row first among the fields of the form that edits an item, to show what it holds | `editItemFields` (`EditItemFieldProps`; draw a `FieldRow`) |
| To know something of a class that the export does not say (which classes `pangloss_compare` compares), so as not to ask a route that would 404 | a function in `pangloss_models.hooks.definition_extras` (given the class, gives keys): exported as the model's `extras` (`extras.compared`), in `export_definitions()` only, not the migrations' snapshot |
| A section after an item's own contents | `itemSections` (a section that is only for a head document: `!meta.headNodeId \|\| meta.headNodeId === props.id`, as a head's meta names itself) |
| Columns of several items lined up row by row, each cell marked against the one before (history's versions, comparison's two statements) | core's `align(definitions, type, items, { pair })` (`schema/align.ts`; `pair: "place"` matches parts by place where two items share no ids) and `CELL_TONE`, `ChangedValue`, `RowValue`, `useFieldName` (`components/AlignedCell.tsx`) |
| A newly saved version of an item taken into a form that has changes of its own (`implementation_docs/live-editing-plan.md`, stage 1; what there is, `implementation_docs/interface-features.md`, "Editing together") | `ItemForm`'s prop `latest` (the new edit view; the form takes it in and bases its save on it), which is `ItemFormState.takeIn(theirs)`: core's `mergeVersions(definitions, base, ours, theirs)` (`schema/merge.ts`, a three-way merge by node id, giving `{merged, conflicts, setAside}`: a field both changed keeps ours; a node we changed that is gone is set aside), written into the form's store by `reconcile`. The application's edit page no longer gives `latest`: its form is over the item's room, which takes a saved version in for everyone (the next row); a form a module shows itself is not followed unless the module follows the item (`getHeadState`, `pollChanges`) and gives `latest`. The form says it in a toast ("saved by", `meta.updatedBy`), and `takeIn(theirs, by)` keeps what both changed: `problemsAt` gives each as a notice of the code `saved_differently` with `theirs` (not wrong: `isWrong` in `form/Problems.tsx` tells the two apart, so a row is red only for a real problem), shown by `FieldProblems` in amber with "Take theirs" and "Keep mine" (`ItemFormState.settleConflict(path, take)`); a conflict is kept by the ids of the nodes on its path (`anchorPath`, `findAnchored`), so it follows its node in a list. What was set aside is listed in a notice at the top of the form. A value of an item said in a line (text, or a chip for a node) is `SavedValue`. An item deleted, merged away or made another class while its form is open (`headEnding(type, state)` in core): the edit page takes the form off and shows a notice (`Ended` in `pages/Edit.tsx`, with a chip of the survivor of a merge), or goes to the form of the new class with a toast. A browser test that looks for the Save button says `exact=True` (the toast's button is named by its text, "… saved by …"). |
| A change of a draft that several people edit (`implementation_docs/live-editing-plan.md`, all built; the edit page's form is over it, and Save is the room's. **One interface server process**: the rooms are in its memory) | Core's `schema/draftChange.ts`, pure: a `DraftChange` says where it is by the id of the part it is in (`node`) and `steps` of keys and `{ id }`, never a place in a list. `changeFor` (a form's write by path, as a change; what has no id is changed as its whole list), `withKeys` (every new node given a UUID, top down: the API takes a new node's id if every new node above it has one), `checkChange` (shape, and the field against the models: not `readOnly`), `applyChange` (in place), `applyChanges` (a batch on a copy, all or none; no id twice). The room of a head being edited is core's `room/room.ts` (`Rooms.join(id, user, api)`, `Room.apply`, `save`, `check`, `leave`, `follow`): in the memory of the interface's server, asked of the API only through the `RoomApi` each member brings, so its tests use a made-up one. A browser reaches it through the application's `room.ts`: the `live()` feed `roomFeed(type, id)` is the membership (joined when opened, as the API says who the person is and that they may edit; left when closed; each answer the whole room and a `token`), and `changeRoom`, `settleRoom`, `saveRoom` carry the token and answer `{ gone }` when the room does not take them (core's `room/member.ts`: `followAsMember`, `inRoom`, `callRenewed`). A feed is a GET, which Solid's origin check does not cover: one that changes something checks `Sec-Fetch-Site` itself. The form's side is core's `createRoomFormState` (`context/roomForm.tsx`), an `ItemFormState` over `createOptimisticStore` of the feed: writes of one tick are one batch of changes (with what the hooks wrote, `changesBetween`), typing is kept beside the store and sent at a pause, and a plain `mirror` is what changes are worked out from and what `plain()` gives. A signal written in the tick that starts an action is held with the action: say it in the optimistic store instead. The application's edit page (`pages/Edit.tsx`) reads the item, then, in the browser only, opens the feed, makes the state from its first answer and puts it in a `RoomFormProvider` over `ItemForm`, which asks `useRoomForm(id)` (given one for its item, the form makes no state of its own, and tells "saved by" and what was set aside from the room). **Save is the room's**: the form runs its checks, then `RoomFormState.save()` sends what is typed, waits for the room to have it, and calls `saveRoom`, which writes the room's draft as whoever called; the browser sends no item. It answers `saved`, `unchanged`, `stale` (a version saved just before was taken in: a notice asks to look and save again), `unsent` or `ended`; what the API refuses is thrown to the saver alone as its `ApiError` (a 422 at the fields, the dialog of cited documents). **Leaving** such a form discards nothing and asks nothing while someone else is in it; the last one out with changes (`RoomFormState.now().members`, read after `settled()`) is asked by `LeaveRoomDialog`: stay, discard (`RoomFormState.discard()`, the application's `discardRoom`, `Room.discard`: the draft is the saved version again, not done while another person is in the room), or leave them, which the room keeps for `keepMs` (thirty minutes). The first one into a room left so is told whose the changes were and since when (`RoomFeedAnswer.kept`, `RoomFormState.kept`: the notice `kept-draft`, with "Discard changes"). So a browser test that changes an edit form and leaves by Cancel meets that dialog, and a form opened again on the same item starts from what was left. **A Vitest test of an edit form is run both ways** (`both(name, run)` and `<EitherWay>` in place of `<ItemForm>`, `components/form/roomOfOne.testing.tsx`: the form's own state, and a real room of one over the test's made-up client); where the two differ the test asks `inRoom()` (a new part is sent with an id; a saved part put in a new space keeps its id); what the form does only over a room is in `ItemFormRoom.test.tsx`. A signal written in a tick is not read back in it: what an event handler must know at once (is something typed unsent) is asked plainly (`RoomFormState.ahead()`, `now()`). An argument of a server function that is `undefined` is not JSON and Solid refuses the call in the browser: leave it out. **A lazy component must not load for the first time inside an optimistic write of a pending action** (Solid 2.0.1 then recurses for ever in its scheduler, "Maximum call stack size exceeded"): the edit page waits for `loadFormParts(modules, definitions)` (the modules' edit cards, part actions, form rows and console actions: left to the console, an action's code and then its own read waited for the room one after another, `[ASYNC_WATERFALL]`) before it draws the form. **Whether a part of a form's item is new or saved: ask `useItemForm().isSaved(part)`, never whether it has an id** (in a room what is new has an id from the start; the room says which, `RoomSnapshot.unsaved`; until the store shows the feed's answer, the answer itself and the parts made here count too, so a new part is never saved for a moment). A box drawn again starts from what the form has (`value={untrack(...)}` in the JSX), not from a value kept from the first drawing. What is typed reaches the room about 300 ms after the typing stops, or when its box is left (`flush`): a browser test that then writes to the item some other way and means the room to have the form's change first says `with sent(page): field.fill(...)` (`e2e/helpers.py`); one that waits for a save of an item that exists waits for the room's (`with room_saved(page) as answer: save.click()`), as the browser sends no PUT. **The credit**: a version saved from a room is the saver's (`meta.updatedBy`) with the others who changed the draft (`meta.updatedWith`). The API names only those whose signed note it is sent, and gives a note only to the person it is of, so the room asks for each member's through their own `RoomApi.contribution()` at their first change and sends the others' with the save (`updateItem(..., contributors)`, the header `Pangloss-Contributors`); a save is never lost to it (no note, no name). The console's "Modified" row, the "saved by" toast and history's panel say "bob with ann". **Who is there** (stage 3): `RoomSnapshot.present` has each member (`member`, a key that is not their token; `user`, `name`, `away`, `claim?`), and `state.room().member` says which one this browser is. The room's feed is connected only while its tab can be seen: a hidden tab first says it is away (`attendRoom`), then closes the feed, keeps its place for `awayMs` (thirty minutes) and comes back with its token (`roomSource` in the browser, `Room.attend`, `disconnect`, `resume`); a feed that closes with nothing said is a leaving (a tab says "away" only after two seconds hidden, as a tab being closed is hidden for a moment too). The console of the edit page has an icon for each person (`RoomEditors`: `editorsOf` makes one of a person's several tabs, `initialsOf` the letters; `data-testid="console-editor"`, `data-user`, `data-away`). **A field is its writer's** (3.3): `FieldRow` claims its field while a box for writing in it has the focus (text and number boxes; not an entity search, a tick box, a pill or a button), through `ItemFormState.claims` (only over a room) and `Room.claim`, by keys (`DraftAddress`, `addressOf`). The others see the holder's icon on the row (`data-testid="field-held"`, `data-user`) and the field `inert`; the room refuses a change in someone else's place (`refused: "claimed"`), except what a form's hook wrote (`derived`). A claim ends on blur, away, leaving, or two minutes with nothing changed. Wider than a row (3.4): `claims.claim(path)` holds a part whole until the function it gives back is called; a module wraps rows that are one value in `<HeldAsOne path>` (the date editor) and calls `useClaim(() => open() ? path : undefined, () => path)` for a dialog that changes a part when confirmed (criteria, review), turning its button off with the `says` it gives back. `heldBy` is the field or anything around it (the icon only on the outermost row), `heldIn` anything in or around a part: the room refuses a `set` or `remove` around someone's place (not an `add`), and a `Block`'s remove, cut and type buttons are off meanwhile, as are those of an entity's chip (`ReferenceChipProps.held`) and a semantic space; an embedded value is held whole by core (`EmbeddedEditor`). Two browsers in the modules' form parts: `e2e/test_editing_together_modules.py` (it imports the fixtures of the modules' own test files). **A server started again** (stage 4, 4.1) has no rooms: a room says which one it is (`RoomSnapshot.room`), and a form that finds itself in another one, with something unsaved and the item still at the version it was a draft of, gives the new room its draft as changes (`RoomLink.restore`, the application's `restoreRoom`, `Room.restore`: taken once, at that version), and says so in a toast (`onRemade`); a room's serials start again, so the form counts its rooms (`RoomState.remade`). A call that does not reach the server is made again for `waitMs` before the change is taken back. **Limits** (4.2; options of `Rooms`, read by the application from the environment of the interface's server): `PANGLOSS_EDIT_MAX_ROOMS` (500; a kept draft no one is in gives way first, then `RoomsFull`), `PANGLOSS_EDIT_MAX_MEMBERS` (50), `PANGLOSS_EDIT_MAX_UNSAVED_BYTES` (2,000,000 over the saved version: `refused: "too_large"`), `PANGLOSS_EDIT_MAX_CALLS_PER_SECOND` (20 for each member over five seconds: `refused: "too_fast"`). **An error that is to end a `live()` feed for good must be a 4xx other than 408, 425 and 429**: Solid's client opens the feed again after anything else, for ever (`RoomsFull` is a 409). The browser test `e2e/test_editing_restart.py` has an interface server of its own to stop and start (`own_server`). In a browser test, a cursor left in a box (after "Add", it is in the new part) holds that field against the other browser: blur it first. In a browser test a tab is hidden by redefining `document.hidden` and dispatching `visibilitychange` (`SEEN` in `e2e/test_editing_together.py`) |
| To delete an item from a row of its own (not the console) | `DeleteItemDialog` (lazy: draw it inside a `Loading`), which asks `/deletable` first, as the console's Delete does; give it as `label` what to call the item (`itemTitle`: an item with none is "this {type}"); give it the item's `version` (`meta.version`) and the delete is refused, and says so, if the item was saved since (`If-Match`, as the console's and the form's Delete send it) |
| A class whose items are never changed once made (a judgement) | `pangloss_models.hooks.not_updated` (a function of the class): exported as `updatable: false`; core's `canUpdate` then gives the item page no Edit (Delete stays), its `/edit` a line, and history's drawer no Restore (anything else that would update: ask `canUpdate`). Refusing the update is the package's own (`@before_update`) |
| Something a reader should see first, above an item's contents (a merge that waits on it) | `itemNotices` (the same props; most show nothing) |
| A button in the head bar of a part of a document, on the page and in the form (review's Confirm tick) | `partActions: { Name: Component }` (`PartActionProps`: it is offered every part and decides by `type`; `place` says bar, inline, or in a form `body`: a `FieldRow` first among the part's fields, for what is shown and not edited; `replace` edits the part in the form). Also drawn `inline` after a citation's "changed since cited" (type `PGCitation`), and beside a citer marked so in the notice "Cited by" and the form's lock (`CitedRowActions`, from the row's `citedVersion`): history's link to the versions since |
| Its own form row for a document, reified relation or conjunction that a relation holds | the model's `edit_card` (`EditCardProps`: `onRemove`, `option`); the `view_card` replaces its block on the item page (and is told `incoming` where it is part of a document listed among what refers to the page's entity). A card that keeps state of its own (what a dialog found) writes the parts at `path` (`useItemForm().set([...path, key])`), not a new whole by `onChange`: a new object in a list is a new item, and the card is drawn again without its state |
| The search form of a type in a dialog of its own (and `TypeGrid` to choose the type first) | `SearchFields` from core (`type`, `initial`, `onChange`, `order={false}`, `control`, `invalid`: the names of root rows shown in red); `compileSearch` makes the pattern, `whereToForm` reads a pattern back into the form (`null`: the form cannot show it), `pickedIds` / `withLabels` with `/api/references` |
| Another way to show what refers to an item (a timeline) | `incomingViews` (`takes` chooses the items; the rest stay by field) |
| Something small at the right end of each row of a list (a status flag) | `resultMarks` (a component, not a loader: `ResultMarkProps`, `type` and `item`) |
| A person's name in the console to link to a page (`pangloss_users`) | `userHref` (a function of the username; for someone logged in) |
| Entities the search of a relation does not offer on the form of an item that exists (`pangloss_typology`: the types above and below a type, as its type) | `notOffered` (a function of the item and the path of the field: a promise of ids, or nothing at once where it has nothing to say) |
| Labels on the items another module lists (each statement "Similar" lists labelled with its relation, by `pangloss_compare`) | `listLabels: { Name: { lists: ["similar"], applies(model), component } }` (`ListLabeller`): drawn by the list in the browser after itself, a boundary per labeller and item, its props are `list`, the page's `type`, `id`, `model`, `item` (as sent, `meta.path` included), the `items`; it tells the list `{of, label(id)}` by `onRead` (`of` the id it was given); the list keeps their place from the start where one `applies`, and shows a read only while `of` is its own item |
| A control in the console of every list that narrows the list (review's status button, users' "by me" and menu of people) | `listFilters: { Name: { params: ["by"], loggedIn: true, component: loader } }` (`ListFilterControl`): the list page keeps each parameter in the address and sends it with every read, to the list's route and to `POST /api/search`, so the API must take it in both. The component gets `values` and `set` (`ListFilterProps`) and draws `ConsoleButton`s; a menu there is `MenuSelect` with `over` (the bar clips what is inside it). Read who is logged in in the component's body, never in a click |
| A part of a page that another module draws (`/admin`; review's reconcile dialog, `reconcileCandidates`, which `pangloss_reconcile` fills; the panel of a selected line of a network graph, `networkEdge`, which `pangloss_derived` fills; the navigation bar, `nav`, drawn while it is open, each part deciding whom it shows to: criteria's link for an admin) | `slots: { place: { Name: loader } }`, read with `useModules().slot("place")`; no change to core for a new place. A module cannot import the module that offers the place: it declares the props it is given itself. In `nav`, a link is core's `NavPartLink` (`label`, `href`) under a `NavPartSection` (`title`): the bar's filter matches it by its label and the arrow keys reach it, only while it is drawn (a plain `NavRowButton` is neither) |
| A rule for folding a wrapper into the one thing it holds | `collapseRules`, named from `InterfaceMeta(collapse="app:rule")` |

Other `InterfaceMeta` options: `list_used_only` (an Entity's list shows what something refers to until *Show all*, each with a count; `True`, `False`, or a function of the class; unset, the class's `Usage`), `colour`, `nav_section`, `collapse=True | Collapse(...)`, `headless=True` (a reified
relation or a semantic space shown without its head bar where it is a field's only, single, required type; a space
keeps its band in the view). `InterfaceMeta` is resolved
field by field through the parents: a subclass that sets only `colour` keeps its parent's `item_page`.

A project turns off what a module adds with `InterfaceConfig(disabled=["app:key"])`.

A **project's own pages** are not modules: `<project>/pages/*.tsx` (`pangloss interface new-homepage`, `new-page NAME`), found by `import.meta.glob` (there is no filesystem router), compiled where they are. `index.tsx` replaces `/`; `About.tsx` is `/about`, linked in the console (`10-About.tsx` orders it, `_About.tsx` has no link). A page imports only `@pangloss/interface-core` and Solid. See `implementation_docs/homepage-and-pages.md`.

The rule that matters: **`interface-core` has only generic hooks.** What belongs to a package (the timeline to dates,
the Derived section to derived, the review panel to review) lives in that package's module, with its strings and its
tests. If core would have to know a package's trait, field names or API to do something, add or use a hook instead.

A module may import `@pangloss/interface-core`, Solid, the router and its own dependencies; not the application, not
another module's files. **Its own npm packages are `dependencies` of its `package.json`** (`pangloss_network`: Sigma,
graphology), pinned: a project's interface installs them with the rest, as a module is an npm workspace of it, but
`pangloss interface dev --link` runs a module where it is, with no `node_modules`, and does not. **A library that
only a browser can run** (WebGL) is imported in one file of the module, fetched by a plain `import()` from
`onSettled` in a component drawn inside `<Show when={inBrowser()}>`, which returns the cleanup that kills it; what
Solid draws is beside the element the library owns, never in it (`pangloss_network`'s `NetworkGraph.tsx` and
`sigma.ts`; its tests give the component a stand-in for that file, as happy-dom has no WebGL). `pangloss interface check` type-checks the modules, checks the layers, reports a model
that names a component, collapse rule or label formatter (`Formatter("app:name")`, the manifest's `labelFormatters`) no manifest has,
and checks each manifest at run time against the shape core exports (`MODULE_SHAPE`, `checkManifest` in
`schema/moduleShape.ts`): an unknown part or key, a missing required key or a value of the wrong kind is reported as
`app: listFilters.Status.params: …` and fails it. **A new key of `ModuleManifest` (or of an entry's type) needs its
shape in `MODULE_SHAPE`**: `ShapeOf<ModuleManifest>` makes the two fail to type-check until they agree; add the key to
`read-manifests.mjs` and `Manifest` in `modules.py` too if Python is to know its names. A module declares the places it draws (reads with
`useModules().slot(name)`) in its manifest's `places` (`admin` of pangloss_admin, `reconcileCandidates` and `reviewTasks` (links beside the review tabs: core's Merges) of pangloss_review,
`networkEdge` of pangloss_network, `historyEntry` of pangloss_history (under a chosen entry: `HistoryEntryProps`), `mergeComparison` of pangloss_interface (above the comparison's buttons); core's own, `CORE_PLACES`, are `nav`). `checkSlots(manifest, placesOf(all))` (same
file; `read-manifests.mjs` gives it every module's places) fails a place two modules declare (naming both) or that is
core's, a part given to a place nearly a known one (`admn`: "did you mean"), a part whose loader gives no component, and a
part that cannot be imported (a file or package not there, a syntax error); a part given to a place no installed module
declares is a **warning** (`shapeWarnings`, printed yellow by `pangloss interface check`, which does not fail on it), as
its module may simply not be installed, and so is a part that throws something else as it runs. `whyNotLoaded` tells
these apart; what app code throws outside the app (a `live()` feed or server function at the top of its file,
`OUTSIDE_THE_APP`) is passed over. In the development build `slot(name)` warns in the console of a place no module
declares; `read-manifests.mjs` finds a place a module's loaded files read by a name written out (`.slot("admin")`)
that the module does not declare (`placesRead`: a problem, a warning if another module declares it); not what a part
draws (that a `nav` part uses `NavPartLink` under `NavPartSection`). Every other part (a component, a console action's `load`...) is loaded and checked as a place's is
(`checkParts`, `loadersOf`), and `read-manifests.mjs` finds a name a module's file imports that the file it imports
from does not export (`missingNames`: Vite's loader gives it as `undefined`). A module that draws a new place declares it in `places`.
`pangloss interface modules` lists what is installed.

## Running it

```sh
pangloss dev                       # the API, port 8000
pangloss interface dev             # the interface with hot reload, port 3000; passes /api on
pangloss interface dev --link      # the same, run from the package's source: for working on the interface itself
pangloss interface build && pangloss interface serve   # the built one; it passes /api on too (--api-url)
pangloss interface check           # types with the project's models, layers, modules
```

Run them in a project (the demo: from `pangloss-demo/`, as `../.venv/bin/pangloss …`). The user may have their own
dev servers on 3000 and 8000: use them if they are up, and do not stop them. The demo's password is not known to
you: to see pages that need a login, use the e2e stack with its own user, not a guess.

## Tests

| What | Where | Run |
|---|---|---|
| Logic and components of core and the application | `*.test.ts(x)` beside the source (Vitest; components start `// @vitest-environment happy-dom` and use `render` from `@solidjs/web`) | `npm test` in `packages/pangloss-interface/src/pangloss_interface/js`; also run by pytest (`test_javascript.py`, with `typecheck` and `check:layers`) |
| A module's own tests | `<app>/interface/src/**.test.ts(x)` | They have no `node_modules` in the source: run them in a prepared workspace (a project's `.pangloss/interface`, `npx vitest run --root modules/<app>`) whose `interface-core` is a fresh copy |
| The Python side (export, meta, config, modules, translations) | `packages/pangloss-interface/tests/` | `uv run pytest packages/pangloss-interface` |
| The built interface in a browser | `e2e/` (Playwright; a real project, API and the test Memgraph) | `uv run pytest e2e` |

- **`e2e/COVERAGE.md` is kept current**: a new page or feature gets a row; a new test changes its row and names the
  test.
- **The e2e stack is a production build**, which does not show Solid's development-only errors. Any new page is also
  loaded in `e2e/test_dev_mode.py` (the `dev_url` fixture), which looks for errors in the page as well as thrown ones.
  All tests passing has, before now, coexisted with a dev server that would not render.
- Keep e2e tests few: what only a browser shows (drag and drop, hydration, built chunks). Logic belongs in Vitest and
  API tests. Notes on writing them are in `e2e/README.md`.
- In a module's Vitest, a lazy view needs `vi.waitFor`, not one tick.
- **The parts of the item page that read for themselves are boundaries in a `Reveal`.** The page reads the item
  alone; what refers to it (`IncomingRelations`) and each module section (`ItemSections` gives each a `Loading` with
  no fallback) read in a `Loading` of their own, streamed after the item, and the page's `Reveal` shows them in page
  order, so a section never appears before what is above it and then moves down. Rules learnt there: a `Loading` the
  `Reveal` is to order must be the outermost boundary of its part (an `Errored` between severs it: put it inside); a
  section reads its data directly, with no boundary of its own nested in the one it is given (the nested one hydrated
  wrongly, its server nodes unclaimed); a `lazy` component's code is started with the page (`preloadItemPage`) and
  awaited under the page's boundary as a serialisable value (`ItemSections.ready`), never resolved by hand into a
  component (a function is not written into the page for hydration), so that the section's own boundary waits only
  for its read (each wait after another is a pass on the server, and three are `[SSR_BOUNDARY_WATERFALL]`). A new
  part of the item page that reads something should follow the same shape; a list that can be thousands of rows is
  `VirtualRows` (implementation_docs/large-data.md).
- **A test on the development server that leaves an item's page by a link waits for the page first** (`hydrated`, and
  the last section, `similar-section` in the e2e project): left while its sections are still arriving, the page reports
  "Hydration completed with N unclaimed server-rendered node(s)" and "A section of an interface module failed", once
  in a few runs, at the end of the session and not in the test that did it.
- **Save is off until the item has changed** (`ItemFormState.changed`): a test that saves must change something
  first, and in Vitest wait a tick after typing before clicking Save (the memo and the button follow after a flush).
