# Editing together: implementation plan ⏳

*Written 2026-12-02 at the user's request. **Stage 1 is built** (steps 1.1 to 1.6; "As built" notes below); the
rest is not. It answers the questions that the first
specification, [live-editing.md](live-editing.md), left open, and sets out the steps. That page stays as written.*

## What was asked for

1. An open form takes a change that something else saves underneath it. The case that started this: a background
   worker puts a suggestion in the place of an unreconciled mention while a person has the document open.
2. Several people edit the same head document or entity at once, and each sees the others' changes as they are made.
3. Nothing is written to the database until one of them clicks Save. Everyone in the form then gets a toast,
   "⟨item⟩ saved by ⟨user⟩".
4. The page shows who is editing it (as the icons at the top of a Google Doc).
5. Each editor sees which field each other editor is in, and that field is perhaps locked.
6. A question: what happens when someone pushes a change through the API while the page is being edited?

## Decided by the user (2026-12-02)

- **A write in the browser is an optimistic update.** The form's store is derived from the `live()` feed
  (`createOptimisticStore`, as the typology tree's is); a change is shown at once, sent by an action, and gives way
  to what the feed brings back. This is the design, not one of two: the local store that takes changes one by one
  ("plan B" below) is only what is fallen back on if the spike of stage 0 shows the form cannot be made to work so.
- **Follow the write, no lock** against the API (the section below).
- **A draft outlives its editors by thirty minutes**, in memory, and is shown to whoever opens the form next (2.7).
- **A refused save is the saver's to see**, no one else's.
- **Presence**: a small icon for each user, in a cell in the console; and a small icon of the user at the top right
  of the field being edited. Autocomplete dropdowns do not count. (Read as: being in the dropdown of an entity
  search is not editing a field, so it shows no icon and claims nothing. To be confirmed when stage 3 is reached.)
- **Stage 1 first, then stop.** Stages 0 and 2 to 4 wait for the user's word. (Stage 0 serves stage 2 only, so
  stage 1 does not need it.)
- **Credit: "saved by A, with B".** Everyone who changed something is named on the version (step 2.9, in open
  point 3). Who made *which* change is not recorded, and need not be.

## The answer to the question: follow the write, do not lock

**Recommendation: no lock. A write that is committed while a form is open is taken into the form**, whoever made
it: another editor's Save, a worker, a restore from history, a merge, an API client.

- Point 1 needs this anyway. A worker's update and an API client's update are the same event to the form (a new
  version of the head), so one mechanism serves both.
- It has not been a problem of lost data: an update must say which version it is based on, and a stale one is refused
  (412). What was missing is that the form did not know, and that the person had to make their changes again.
- A lock would have to be stored in the database to bind every writer. Workers, the CLI, admin jobs and the SDK's
  server write through storage, not through the routes of the API, and some run in other processes. So it would be
  a new stored thing, checked inside every write's transaction on both backends, with an expiry for a tab someone
  forgot. It would also hold up the very workers this began with, and one forgotten tab would block a document.
- What an API client loses by this: it is not told that someone is editing. Its push succeeds. The editors see it
  at once, and where it changed a field they have also changed, the form says so before anyone saves over it.
  A client that sends `If-Match: *` overwrites whatever is there, as it does today.

## The design in one page

**A room for each head being edited, held in the memory of the interface's server.** The room has the saved version
it is based on (the *base*), the unsaved *draft*, who is in it, and what each has claimed. Browsers follow it through
a `live()` feed and send it their changes through server functions. It is the only thing that orders changes.

| Question of the first specification | Answer |
|---|---|
| Where an unsaved edit lives | In the room, on the interface's server. Not in the database: no draft is a stored thing, so review, publishing, history, search and the SDK know nothing of it |
| What a part is | A node, by its id (an update keeps the ids it is sent back). A node made in the draft gets a key from the room. A change is addressed by node key and field, never by a place in a list |
| How changes are joined | Field by field, in the order the room receives them. The field a person is in is theirs (claimed), so no two people type in one box and no merging of text is needed |
| The transport | Down: one `live()` feed for each open form. Up: a server function, called one at a time by each browser, with what has gathered since the last call |
| Validation | When someone saves: the saver's browser checks the draft, then the API. What is wrong is the saver's to see (open point 4) |
| History and versions | Only a save is a version. Its user is the one who clicked Save (open point 3) |
| What else writes | Not participants. Their writes are taken in after they commit (three-way merge, below) |
| Both backends, the SDK | Nothing here touches a backend. One small route is added to the API. An SDK client sees saved versions only |

**Why the interface's server and not the API.** The feeds already run there, the user asked for a `live()` view, and
the browser talks only to that server. The API holds no open streams today. The cost: the API cannot know that a
document is being edited (which the recommendation above does not need), and there must be one interface server
process (pitfall 1).

**Taking in a saved version (three-way merge).** The room keeps the base, so "what we changed" is the difference
between base and draft, node by node and field by field. When version N+1 arrives:

- a field we did not change takes the new version's value;
- a field we changed and they did not keeps ours;
- a field both changed keeps ours and is marked, with their value shown and a button to take it;
- a node we changed that is gone from the new version is set aside: listed in a notice with what we had written,
  not dropped quietly;
- a list of nodes is merged by membership: their order, less what we removed, plus what we added.

The base becomes N+1 and the draft is what is left of our changes on top of it. The worker's case is the first
line: the mention's place is a field we did not change, so the suggestion simply appears. This is pure code with
no room in it, and it is what stage 1 ships alone.

**The form.** `ItemFormState` (`context/form.tsx`) is the seam. Every field and every module's form part reads and
writes through `get`, `set`, `remove`. A second implementation of the same interface, backed by the room, leaves
them unchanged. A form for a new item keeps the local state it has now: it has no id to share.

## Stages

Each stage is useful without the next. Stop and commit after each step.

### Stage 0: a spike and three measurements (decides the shape of stage 2)

- **0.1** In the real form, on the dev server, with two browsers: a store made with `createOptimisticStore` over a
  feed of draft snapshots (reconciled by key), a text field, a list of nested documents, a module card with state of
  its own. Does focus survive a snapshot? Does a card keep its state? Do the known traps bite (a write held in an
  action's transition, a pending action holding up later reverts, a feed never opened after a server render)?
  If it fights the form, plan B: the form keeps its local store and applies the room's changes to it one by one.
  The stages below are the same either way; only step 2.4 differs.
- **0.2** The size of the largest edit view in the demo, and the time to send and reconcile it. This decides whether
  the feed sends the whole draft each time or a snapshot on connecting and changes after.
- **0.3** Whether an update may carry a new nested node with an id the client chose (`validate_write` reads as if it
  may; the form's rule "no id inside a node that has none" suggests the generated models may refuse it). If it may,
  the room's keys are simply ids. If not, keys are the room's own, stripped on save, and matched back by place to
  the version the save made.

### Stage 1: a form knows, and takes the change (no room yet)

This mends the worker problem by itself, for one editor.

- **1.1** `GET /api/NAME/{id}/version`: `{version, updatedBy, updatedWhen, deleted, mergedInto}`, login required, one
  read of the head's properties. Cheap enough to ask every two seconds. A conformance test if it needs a new storage
  read.
  *As built (2026-12-02):* the route is there, with a new storage read, `operations.head_state(id)` (one statement;
  conformance `test_head_state.py`, and a budget in `test_query_costs.py`). The answer also has `type`: the head is
  matched by its id alone, so after a change of class in place the route of the old class still answers, with the
  class it is now (what 1.5 needs). A deleted or merged head is found and said to be so. Not in the SDK.
- **1.2** `schema/merge.ts` in core: the three-way merge above over form data, pure. Vitest, including the
  reconcile worker's exact change (a mention replaced by a suggestion with a new id) and a restore.
  *As built (2026-12-02):* `mergeVersions(definitions, base, ours, theirs)` gives `{merged, conflicts, setAside}`
  (`merge.test.ts`). Beyond the rules above: a literal (whatever it holds), a list of values and a list of annotated
  values are each one value, in conflict as a whole; an embedded object and a relation's properties are merged by
  their parts; "" and an empty list are the same as nothing. One thing in a single relation follows the rules of a
  list of one: a node we changed that they replaced is set aside and theirs stands (the worker's case when the
  mention was being edited), and one both replaced is a conflict. Order: theirs, unless they moved nothing, then
  ours; what the other side added comes straight after what it follows there, so a suggestion is where its mention
  was. Not marked: that both moved things (their order stands), and a node we removed that they changed (it stays
  removed). A conflict's path is a place in the merged item, so taking theirs is `set(path, theirs)`.
- **1.3** A feed of the head's version (in the application, as the other feeds: `pollChanges`, `createFeedReader`,
  `whileVisible`, drawn only in the browser). When it moves, the form reads the new edit view and merges.
  *As built (2026-12-02):* the feed is `headStateFeed(type, id)` in `interface-app/src/feed.ts`, asking
  `/version` every `PANGLOSS_EDIT_POLL_MS` (2000) ms; core has `getHeadState`. The edit page (`pages/Edit.tsx`)
  follows it (`FollowHead`), reads the new edit view when the version moves and gives it to the form as the prop
  `latest`; the form takes it in with `ItemFormState.takeIn` (the merge of 1.2, written into the store by
  `reconcile` by id, so the box being typed in is not made again and keeps the focus) and bases its save on that
  version: this part of 1.4 came with the merge, since a merged form on the old version would only be refused.
  `changed` and `edited` are then against the version taken in. A feed that cannot be opened leaves the form as it
  was before this step (the 412 notice). Not yet: nothing is said or marked (1.4), and a head deleted, merged away
  or of another class is not read (1.5). Only the edit page follows: a form shown elsewhere gets no `latest`.
  Tests: `formTakeIn.test.ts`, one in `ItemForm.test.tsx`, and the browser test of 1.6
  (`test_a_version_saved_underneath_an_open_form_is_taken_in_and_the_save_is_based_on_it`), written now to see the
  feed work.
- **1.4** In the form: the toast "⟨item⟩ saved by ⟨user⟩" (`updatedBy`), the marks on fields both changed (through
  the notices the form already shows at a row, `problemsAt`), the notice of what was set aside. Save is then based
  on the new version, so the 412 notice becomes a rare race and not the usual path.

  *As built (2026-12-02):* the form says each version it takes in, in a toast: "⟨type⟩ “⟨label⟩” saved by ⟨user⟩"
  (`meta.updatedBy` of the edit view; without one, "was saved while you were editing"); not for its own save.
  `takeIn(theirs, by)` keeps what both changed, each by the ids of the nodes on its path (`anchorPath`,
  `findAnchored` in `schema/merge.ts`), so a mark follows its node when the list around it changes and goes when
  the node does. `problemsAt` gives each as a notice of the code `saved_differently` with `theirs`, at the row it
  is under; `FieldProblems` shows it in amber under the field's name, with their value (`SavedValue`: a text as it
  is, a node or reference as a chip) and two buttons, "Take theirs" and "Keep mine" (`settleConflict`). Such a
  notice is not something wrong: the row is not red and a save is not stopped (ours is what is saved). Changing
  the value by hand settles it too. One not settled stands through later versions unless they change the value
  again (then the newer value is shown) or make it ours. What was set aside is listed in an amber notice at the top
  of the form: where it was, the part as a chip, and each field we had changed in it with what we had written; it
  stays until closed. Not done: what was set aside cannot be put back with a click (it can be written again by
  hand), and a conflict inside a row that is folded away is said at the row above it.
  Tests: `formTakeIn.test.ts`, `merge.test.ts`, one in `ItemForm.test.tsx`, and the browser test
  `test_a_field_changed_in_the_form_and_in_a_version_saved_underneath_is_marked_and_theirs_can_be_taken`.
- **1.5** Endings: the head was deleted (the form closes with a notice), merged into another (a notice with a chip of
  the survivor), or its class was changed in place (the form is made again on the new class, our changes set aside).

  *As built (2026-12-02):* core's `headEnding(type, state)` says what the feed's state means for an item read as a
  class: deleted, merged into an id, or of another class. The edit page (`pages/Edit.tsx`) acts on it. Deleted or
  merged: the form is taken off the page and an amber notice is in its place (`Ended`), saying which, that what
  was not saved is not kept, with a link to the list and, for a merge, a chip of the entity it is now (read by
  `references`) that leads to its page. Another class: the form is taken off, the page goes to
  `/NEWTYPE/ID/edit`, where the form is made from the item as it is, and a toast says so and that what was not
  saved is not kept. With the form gone the page is left without the question about unsaved changes. The form's
  own save and delete are not endings (the page is going on already). What was unsaved is not listed in any of the
  three: the form closes, as planned; who deleted or merged it is not said (the route does not say).
  Tests: `fetch.test.ts` (`headEnding`), and three browser tests, each with an unsaved change in the form:
  deleted (`test_editing.py`), merged (`test_merges.py`), made another class by Zotero's `base-on`
  (`test_zotero.py`).
- **1.6** Tests: Vitest for the form; one e2e test that updates through the API while a form is open.

  *As built (2026-12-02):* the tests were written with each step. Vitest: `merge.test.ts` (the merge and the
  anchored paths), `formTakeIn.test.ts` (the form's state: taking in, conflicts kept, settled, following a node),
  `ItemForm.test.tsx` (focus kept, the toast, the marks, the notice of what was set aside, the worker's case: a
  node replaced in a part we had not touched), `fetch.test.ts` (`headEnding`). Browser tests, each writing
  through the API while a form is open: taken in and saved on the new version; a conflict marked and theirs
  taken; deleted; merged; made another class. One more on the development server
  (`test_a_form_whose_item_is_saved_and_then_deleted_underneath_it` in `test_dev_mode.py`), which found two
  untracked reads in the toast of 1.4, since corrected. Not tested in a browser: the notice of what was set aside,
  "Keep mine", and a feed that fails (Vitest has the first two).

### Stage 2: the shared draft

- **2.1** Pure parts in core `schema/`: keys, a change (`set` or `remove` at node key + field, `add` to a list after
  a key), applying one, checking one against the models (a field that exists, not `readOnly`). Vitest, with a test
  that changes applied in any interleaving the room could produce give every browser the same draft.
- **2.2** The room (core, server only): made on first join from the edit view; `join`, `apply`, `save`, `leave`; the
  version poll of stage 1 moved into it (one poll for a room, not one for each editor); the merge of 1.2 on a new
  version. Kept on `globalThis` so that a hot reload of the dev server does not empty it. Vitest with a made-up API.
- **2.3** The feed and the server functions (application). Joining reads the edit view from the API with the
  joiner's cookies, so the API decides who may edit; the room gives back a random token that the later calls carry,
  and asks `/api/users/me` again every minute. A 401 from the API is passed back so that the browser renews its
  cookie and calls again, as `createFeedReader` does for a feed.
- **2.4** The room-backed `ItemFormState`. `set` and `remove` turn a path into a keyed change, show it at once, and
  queue it; the writes of one handler go as one batch, applied whole or not at all (bindings, shares and criteria's
  `same_one` write several fields together). `changed` is "the draft is not the base", so Save is on for everyone
  once anyone has changed something. The hooks of a form (bindings, label templates) run in the browser that made
  the change and their results travel with it; they are never run again on a browser that receives it.
- **2.5** `Edit.tsx` draws the form from the feed's first answer, in the browser only (no server render of the form:
  the draft may already differ from the saved item).
- **2.6** Save goes through the room: the saver's browser runs the checks it runs now, then the room stops taking
  changes, sends its own draft as the saver (their cookies, `If-Match` the base), reads the saved version, makes it
  the base, and tells everyone. The saver goes to the item's page as now; the others stay, with the toast. A refusal
  (422, cited documents to acknowledge) goes back to the saver alone. A 412 means a write got in between: the room
  merges it and the saver is asked to look and save again, never saved over unseen.
- **2.7** Leaving: Cancel leaves the room and discards nothing while others are in it. The warning on leaving is
  shown only to the last person out with changes unsaved. A draft with no one in it is kept for a time (open point
  2), and whoever opens the form next is told whose it was and from when, with "Discard changes".
- **2.8** The whole existing form suite passes against a room of one; e2e with two browser contexts.

### Stage 3: who is here, and where

- **3.1** Presence in the room: user, name, connected or away, the path they have claimed. Sent with the feed.
- **3.2** The editors in the console of the edit page: initials, the name on hover, linked through `userHref`. One
  person in two tabs is shown once. (The look is to be agreed: open point 5.)
- **3.3** Claims. A row of the form claims its field on focus and lets go on blur; the room refuses a change inside
  another's claim, and the change shown in the sender's browser is undone with a toast naming who holds it. Others
  see the row marked with the name and its boxes turned off. A claim also ends when its holder disconnects (after
  ten seconds' grace) or has changed nothing for two minutes: a cursor left in a box must not block a field.
- **3.4** `claim(path)` on `ItemFormState` for what is wider than a row: a module's card with several boxes (a date),
  or a dialog that holds changes until it is confirmed (criteria, reconcile). Removing, cutting or retyping a block
  that holds someone else's claim is refused.
- **3.5** Go through every module's form part with two browsers (list below) and fix what does not behave.

### Stage 4: holding up

- **4.1** Reconnecting: a feed that comes back gets the whole draft. If the room is gone (the server restarted) and
  the head is still at the version the browser's draft was based on, the first browser back gives the room its copy.
- **4.2** Limits: rooms, size of a draft, changes per second for each token; idle rooms dropped.
- **4.3** Docs (this page "as built", `live-editing.md` marked, `interface-features.md`, `interface.md` for the
  one-process rule, `status.md`, the skill), strings in `ui.jsonc` in three languages, `e2e/COVERAGE.md`, the edit
  page in `e2e/test_dev_mode.py`.

## Pitfalls and difficulties

1. **One interface server process.** Rooms are in memory, so two processes are two rooms for one document, and the
   editors do not see each other (the saves are still safe: `If-Match`). It cannot be detected from inside. It has to
   be a stated rule of deployment, as "background workers run in the API process" is. A restart loses drafts unless
   4.1 gives them back.
2. **Text boxes and the feed.** A box bound to a value that a feed replaces loses what is being typed (the known
   trap, seen on the users admin table). The claim is what makes this safe, not only a courtesy: a focused box is
   its editor's, takes no value from the feed, and sends what is typed after a short pause and on blur. So claims
   (3.3) are needed for text even if locking were otherwise thought optional. Until stage 3, stage 2 must treat the
   focused box the same way locally.
3. **Solid 2.0.** The form was not written to have its store replaced from outside. Whole snapshots must be
   reconciled by key or every card is drawn again without its state ("a new object in a list is a new item"). The
   dev-only errors do not show in e2e. Hence stage 0, and a plan B.
4. **Lists.** Paths with numbers in them are wrong the moment someone else adds or removes an item above. Changes
   must be addressed by key, which means a translation at the edge of the form state (paths inside, keys on the
   wire) and a reserved key on new nodes that `cleanForSave`, `comparableItem`, the clipboard and the stash must all
   leave out. A list of literals has no keys: it is claimed and changed as one field.
5. **Who gets the credit.** A save has one user. What another editor did in the draft is saved in the saver's name:
   in history, in `updatedBy`, and in review's `hooks.confirmed` and `hooks.resolved`. Reconciliation learns only
   from a resolution by the user it showed candidates to, so a mention reconciled by B and saved by A teaches it
   nothing (lost learning, not wrong data). See open point 3.
6. **Things done at once from a form.** Review's reconcile dialog gives the same answer to mentions in *other*
   documents immediately; history restores; Zotero links and unlinks; Delete. These are ordinary writes: every room
   on the documents they touch takes them in as it would a worker's. They need no new code but each needs a test.
7. **Each browser's own state stays its own.** Folds, the scroll to `?show=`, problems found on save, criteria's
   "not saved yet" preview, an open dialog. Another editor sees the result only when it is written to the draft.
8. **Bindings and shares across editors.** A bound field may be claimed by someone else when its source changes.
   Proposed: the write that follows from a binding goes through a claim (it is not a person typing), and the
   holder's box takes the value when they leave it. To be tried in 3.5.
9. **A save while others type.** Changes are refused for the moment of the save and sent again after it. The saver
   may save a change made a tenth of a second before, which they have not seen. Accepted.
10. **A class changed in place** (`changing_class_from`, Zotero's base-on) changes which form is drawn. The room is
    made again on the new class and what was unsaved is set aside for each editor to see.
11. **Connections.** A feed holds one of the browser's six connections to the host. An edit page may already have
    review's feed and one for each criteria card. This adds one. `whileVisible` closes it in a hidden tab, so a
    hidden editor is "away": their claims end, their place in the room is kept.
12. **Proxies** in front of the interface must not buffer the feed. True of the feeds there are now, but a form
    that waits on its feed to draw at all makes it a harder failure. The deployment notes should say so.
13. **Safety.** A draft may hold unpublished material: only someone the API let read the edit view may join. Changes
    are checked for shape and size. The token is not a cookie, so a page elsewhere cannot send changes in a
    person's name; whether Solid's server functions check the origin themselves is to be confirmed in 2.3.
14. **Tests share a stack.** The e2e workers use one interface server: rooms are by head id, so tests must not edit
    the same item. The poll interval needs an environment variable, as review's has.

## Other packages

| Package | What happens |
|---|---|
| `pangloss-api` | One new route (1.1). No lock, no knowledge of rooms |
| `pangloss-models`, `pangloss-cypher`, backends | Nothing, unless 0.3 finds that new nodes cannot carry ids, which changes only the room's keys |
| `pangloss-review` | The motivating case, mended by stage 1. The review panel keeps its own feed. Confirm and reconcile in a form are ordinary changes to the draft; the dialog claims the part while open (3.4). Credit: pitfall 5 |
| `pangloss-reconcile` | Its worker's update is merged in. It still sees a version conflict when a person saves first, and keeps its mark, as now. It is not told a document is being edited and does not wait. "Suggested" in the dialog is each browser's own read |
| `pangloss-criteria` | The card follows the worker by its own feed, by the ids of saved nodes: unchanged. Its several writes for one act must go as one batch (2.4). The worker's `computed` writes change no version, so no merge |
| `pangloss-dates` | The editor writes several keys of one node, and changes its `type`: it claims the node (3.4). Its boxes are the most exposed to pitfall 2 |
| `pangloss-library` | Sliders that give way write several fields together: one batch. Dragging sends many changes: send at the end of the drag, or at most a few a second |
| `pangloss-zotero` | Protected fields are refused by the room as by the form (2.1). Link, unlink, base-on: pitfalls 6 and 10 |
| `pangloss-history` | A restore is taken in like any write. A version is the saver's. Nothing to change |
| `pangloss-typology` | A type's own page keeps its form and its tree feed. A rename in the tree is a write the room takes in, if the type is also open in a form |
| `pangloss-derived`, `pangloss-compare` | Their classes are not edited by people or are never updated: no form, no room |
| `pangloss-vectors`, `fastrp`, `names`, `dates-vectors` | They act on saved writes only. Nothing |
| Entity merge | The absorbed entity's room ends with a notice (1.5); the survivor's takes the merge in |
| `pangloss-users` | Names and `userHref` for the editors' icons. A user disabled while in a room is put out at the next check (2.3) |
| `pangloss-sdk`, `sdk-server`, `rdf`, `admin`, `lsp`, CLI | Nothing. (A list of open rooms on `/admin` would be a slot, later) |
| Stash, clipboard, companions | Stash and companions are for new items: untouched. A cut is a removal and a paste an addition in the draft; the id rule of a paste now has to hold against the room's draft, not one browser's |

## Open points for the user

*All answered on 2026-12-02: see "Decided by the user" at the top, which overrides what is recommended here.*

1. **Lock against the API, or follow it?** Follow (reasons above).
2. **How long a draft outlives its editors.** Recommended: thirty minutes after the last one left, in memory only,
   and shown to whoever comes next with its author and time. The alternative is to drop it when the last editor
   leaves, which loses work on a reload or a dropped connection.
3. **Whose name is on a jointly made version.** *The user, 2026-12-02: everyone who changed something gets the
   credit.* Proposed, as a step 2.9 after the shared draft works: the saver stays the version's user, and the write
   also records its *contributors*. So that the list is one the server can trust and not the saver's word, the room
   asks the API, with each contributor's own cookies at their first change, for a short-lived signed note ("this
   user contributes to this head from this version": the API already signs tokens), and sends the notes with the
   save. The API checks them and writes the names; `WriteEvent`, the head's meta, history's record of the version
   and the interface's "updated by" each gain the list. Not in this: who made *which* change. The API sees only the
   result, so review's and reconciliation's "who confirmed this" stay the saver's (pitfall 5). The user: this need
   not be worried about.
4. **Who sees what is wrong when a save is refused.** Recommended: the saver, with the fields in red as now. The
   others see nothing until it is saved. Showing everyone is possible later (the problems are the draft's).
5. **The look of presence and of a claimed field.** The rule so far is that colour says what a thing is for, which
   speaks against a colour for each person. Recommended: initials in the console, and one "someone else is here"
   treatment of a claimed row with the name on it. To be settled with a screenshot in stage 3.
6. **Stop after stage 1, or go on?** Stage 1 mends the worker problem and is small. Stages 2 and 3 are the large
   part, and stage 0 says how large.
