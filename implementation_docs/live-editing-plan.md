# Editing together: implementation plan ✅

*Written 2026-12-02 at the user's request. **All of it is built** (2026-12-03, on the branch `live-editing`):
stage 1 (steps 1.1 to 1.6), stage 2 (2.1 to 2.9), stage 3 (3.1 to 3.5), stage 4 (4.1 to 4.3), and stage 0 before
them (a spike and two measurements: "What stage 0 found", which changes steps 2.1, 2.3 and 2.4). Each step has "As
built" notes below; what there is now, in one place, is
[interface-features.md](interface-features.md#editing-together-). It answers the questions that the first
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
- **The 300 ms conflict gap is accepted** (2026-12-03; found in 2.5, "A gap found, not closed"): a version that
  changes a field saved underneath while what was typed in it has not yet gone up is not marked as a conflict.
  Nothing wrong is saved by it. Not to be closed unless it is asked for.
- **The leave dialog keeps its third choice** (2026-12-03): *Stay*, *Discard changes*, *Leave them here* (2.7),
  one more than the plan said.
- **The choices of stage 4 are agreed** (2026-12-03): no grace for a dropped connection; a tab open and in view
  keeps its room; the default limits; the size limit held against the saved version; a draft lost to a save during
  a restart is said, not merged.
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

#### What stage 0 found (2026-12-02)

Nothing of stage 0 is in the code. The spike is on the branch `live-editing-spike` (not for merging): a room in
memory (`interface-app/src/spikeRoom.ts`), a form state over `createOptimisticStore` (`?together=plain|pause&delay=MS`
on the edit page), and `e2e/test_zz_spike.py`, which drives two browsers on the development server and prints what
it sees.

**0.1: the optimistic store works in the real form, on one condition. Plan B is not needed.**

- *Works.* With a feed of whole drafts reconciled by `id`: the box being typed in keeps the focus and the cursor
  when a draft arrives, with a server made 400 ms slow as well (no value seen in the box but what was typed); the
  other browser sees each change; a block folded in one browser stays folded when the other changes another
  block; the date editor (a module's card over an embedded object, which has no id) keeps focus while the other
  browser changes another part of the same date; a block whose node has an id keeps its box and its focus when a
  block above it is removed; picking an entity and removing one show at once with a server 2 s slow. No error
  of the development build of Solid; two of its warnings at the loading of the page (`ABANDONED_FLIGHTS` of the
  user's query, `SILENT_HOLD` of the session's), not looked into, and not known to be the spike's.
- *The condition: an action must be short, and there must be few.* While any change of ours is on its way,
  **nothing the feed brings is shown**: what another person changed appeared only when every one of our actions
  had ended. With an action for each keystroke and a round trip of 60 ms (longer than the gap between keystrokes),
  their change waited until we stopped typing; with 400 ms, 97 keystrokes took 13 s to settle and their change was
  shown at 13.4 s. A change the server refused stayed in the box for the same time (11 s in the trial). With no
  delay at all there is no wait. This is the known trap (a pending action holds what comes after it), and it is
  how Solid's transitions are meant to work, not a fault to be mended.
- *The remedy, tried:* a text being typed is kept beside the store (by path), read first by `get`, and sent as one
  action when the typing stops for 300 ms; it is taken away when that action has ended (the feed then has it).
  With that, nothing is held while a person types, their box never shows any value but their own, and the other's
  change was shown at once. Two orders that do **not** work: taking the kept text away before the action starts
  (the box is written with the old value for a moment and the cursor goes to its end: characters typed next land
  in the wrong place), and taking it away in the tick that starts the action (later typing is held behind the
  action: `STACKED_HOLDS`).
- *As expected, and the plan's answers stand:* two people typing in one box at once lose one side's text (the
  claims of 3.3, pitfall 2); a change addressed by a path with a number in it goes to the wrong place when the list
  changes above it, and a new node with no id is drawn again when its list changes, losing the focus and what was
  being typed (keys, pitfall 4).
- *Not tried:* the form drawn on the server and the feed opened after (the spike draws the form in the browser
  only, as 2.5 says, because of the known trap); a hot reload of the server; bindings and shares across browsers
  (the spike sends only the change itself, not what a hook wrote after it); Save.

**0.2: the feed sends the whole draft each time.** The largest edit view in the demo (182,000 nodes in all) is a
factoid of 16 nodes below its head: 5.4 kB of JSON. Measured in Node with Solid's browser build, medians of 21:

| Size | JSON, there and back | Serialised for the wire (seroval) | Copied and reconciled into a store, one field changed |
|---|---|---|---|
| The demo's largest (33 ids, 5 kB) | 0.02 ms | 0.05 ms | 0.03 ms |
| × 10 (46 kB) | 0.15 ms | 0.24 ms | 0.17 ms |
| × 100 (455 kB, 3,000 nodes) | 1.5 ms | 1.5 ms | 1.6 ms |
| × 1,000 (4.6 MB) | 15 ms | 35 ms | 17 ms |

The time is nothing at any size a person edits; what grows is the bytes sent to each editor at each change (half a
megabyte at 100 times the demo's largest). So: whole drafts, which is also what the optimistic store wants, a
change sent at a pause and not at a keystroke (0.1), and the limit on the size of a draft of step 4.2 (suggested:
1 MB). Changes one by one after a first snapshot are not built unless a project meets that limit. (The time to
read a serialised draft back could not be measured in a loop: the engine keeps the parsed text. It is of the order
of the JSON figure.)

**0.3: a new node may carry an id the client chose, so the room's keys are ids.** Tried against the API (a
`Report` with sections and findings):

- an update with a new nested node that has an id nobody has used: accepted, and the node is stored under that id;
- a new node with an id, holding another new node with an id: accepted, both kept;
- a new node **without** an id holding a node with one: refused (422, "Extra inputs are not permitted": the outer
  node is read as a `Create`, which has no `id`). So every new node of a draft gets an id, from the top down, or
  none does;
- an id that belongs to a node of another head: refused (409).

One thing follows that is not the room's to mend: a node new to its head but given an id gets neither its
`@before_create` nor its `@before_update` run (`TODO.md`, found in step 10.5 of the similarity plan, item 8). A
form that saves through the room would send every new node so. **To do before 2.6, in `pangloss-models`
(`write_checks.check_before_update`): run `@before_create` for an `UpdateDB` the head did not have.** (Done
with 2.6.) The other
way, to take the ids of new nodes off again on save and match the saved nodes back by place, loses each new block's
state in every browser at every save.

**What this changes in stage 2:**

- 2.1: a key is the node's id; the room (or the browser that adds the node) gives every new node a UUID. The
  reserved key of pitfall 4 is not needed; `cleanForSave` must then keep the id of a new node inside a new node
  (today it takes it out, as the API refuses it under a node with no id).
- 2.3: the feed yields the whole draft with a serial number; a call that changes the draft answers with the serial
  that has the change, and the action waits for the feed to reach it (`until`), as in the spike.
- 2.4: one action for each change that is not typing; typing is kept beside the store and sent at a pause, on
  blur, and before a save (the remedy above). What a form's hooks write after a change travels in the same call.
- New, before 2.6: the mend in `pangloss-models` above.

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
  *As built (2026-12-02): `schema/draftChange.ts` in core, all pure.*
  - A change is `{ op: "set" | "remove" | "add", node?, steps, value?, after? }`. `node` is the id of the nearest
    part with an id around what is changed (none: the head); `steps` go from there, each a key or `{ id }` for an
    item of a list (a reference to an entity by the entity's id). There is never a number in a change. A saved
    embedded value has an id in the edit view, so it is a part too.
  - `changeFor(definitions, draft, edit)` turns a form's write by path into a change. A write just past the end of
    a list is an `add`, which goes to the end of the list as it then is (`after`, an id to follow, is there for
    later and is not used by the form). An item with no id (a value in a list of literals, an entity not yet
    chosen, anything inside a new node that was given no id), or an entity that is in one list twice, cannot be
    said by a key: the change is then of the whole list, and the last one written wins. That is the plan's "a list
    of literals is claimed and changed as one field"; the claims of 3.3 are what keep two people out of one list.
  - `withKeys(definitions, value)` gives every new document, reified relation, semantic space and conjunction in
    a value a UUID, from the top down (`newKey`, which also works on a page not served securely). Tried against the
    API beyond what 0.3 tried: a new semantic space holding a new document, a new reified relation and a new
    citation are each accepted with an id the client chose, and stored under it. A new embedded value is given
    none. `cleanForSave` needed no change: it takes an id out only under a node that has none, and now none is.
  - `checkChange` refuses by shape (`isDraftChange`: what a server is sent is anything), a node that is gone, and
    by the models: the first step must be a field a person writes (not `readOnly` or computed, not `id`, `meta` or
    an incoming relation) that the node has. "Has" is a field of its class, a key the node already holds (what a
    read gave: `changedSinceCited`), or one of `type`, `label`, `labelAuto`, `edgeProperties`, `urls`. What is
    deeper than the first step is not checked here; the save checks the whole. The codes: `malformed`, `gone`,
    `read_only`, `no_such_field`, `not_a_list`, `duplicate_key`.
  - `applyChange` makes one change in place (for a store's setter); `applyChanges` makes a batch on a copy, all or
    none, and refuses a draft in which two parts would have one id. A `remove` of what is no longer there is not
    refused: there is nothing left to do. A `set` or an `add` in a node that is gone is refused, with its batch.
  - The test of interleavings: the room is what orders and every browser is sent its draft, so that all show the
    same is by construction. What Vitest tries, over all 70 orders of two editors' four batches each: changes that
    do not touch the same thing end the same in every order with none refused; changes that do (a statement
    removed while the other writes in it) leave each change in the node it was meant for, or refused whole, with
    one node for each key.
- **2.2** The room (core, server only): made on first join from the edit view; `join`, `apply`, `save`, `leave`; the
  version poll of stage 1 moved into it (one poll for a room, not one for each editor); the merge of 1.2 on a new
  version. Kept on `globalThis` so that a hot reload of the dev server does not empty it. Vitest with a made-up API.
  *As built (2026-12-02): `room/room.ts` in core (`Room`, `Rooms`, `sharedRooms`, `roomApiOf`).*
  - The room knows nothing of a request or a cookie. Each member brings a `RoomApi` (the edit view, the head's
    state, an update, each asked as that person), so Vitest gives it a made-up API that keeps versions as the real
    one does. `renew(token, api)` is for a member whose cookies were renewed (2.3).
  - `Rooms.join(id, user, api)` reads the edit view through the joiner's `api` every time, not only for the first:
    that is the API deciding who may edit, and a joiner who brings a newer version than the room's base brings it
    in. It gives back the room and a random token. Rooms are by the id of the head.
  - `apply(token, changes)` is `applyChanges` of 2.1 on the draft; it answers `{ serial }` or `{ refused, at }`,
    and waits while a save is under way. A token that is no member's is a `RoomError` (`no_member`).
  - `save(token, acknowledge?)` sends `cleanForSave` of the draft as the saver, `If-Match` the base, reads the
    saved version back, and makes it base and draft. It answers `saved` (with who had changed the draft, for 2.9),
    `unchanged`, or `stale` (a 412: the write that got in is taken in first). Anything else the API refuses is
    thrown to the saver.
  - `check()` is the poll: one read of the head for the room, through the member who joined last, the next one if
    that fails; a new version is merged by `mergeVersions`. What both changed is kept by the room as conflicts,
    anchored by node ids as the form of stage 1 keeps them, until the value is changed or `settle` ("Keep mine");
    what was set aside is listed until the next save. The loop runs only while someone is in the room
    (`pollMs`, 2,000; the application will read the environment variable).
  - An item deleted, merged away or made another class **ends** the room: the draft stays to be read, nothing more
    is taken, and whoever opens the form next gets a new room. Setting the unsaved aside for a class changed in
    place (pitfall 10) is left to 2.5, which draws it.
  - `leave`: the last one out gives up a draft with nothing to save at once; one with changes is kept for
    `keepMs` (thirty minutes) and found by whoever joins within it. Who it was and since when (2.7) is not kept
    yet beyond `contributors`.
  - A `RoomSnapshot` is the whole of what a member is sent: `serial`, `draft`, `version`, `changed`, `editors`,
    `contributors`, `saved` (the last version that became the base, by whom, from the room or from outside),
    `conflicts`, `setAside`, `ended`. `follow(signal)` yields it now and after each change: the body of the feed.
- **2.3** The feed and the server functions (application). Joining reads the edit view from the API with the
  joiner's cookies, so the API decides who may edit; the room gives back a random token that the later calls carry,
  and asks `/api/users/me` again every minute. A 401 from the API is passed back so that the browser renews its
  cookie and calls again, as `createFeedReader` does for a feed.
  *As built (2026-12-02): `room/member.ts` in core, `interface-app/src/room.ts`. Nothing in the form uses them yet.*
  - **The feed is the membership.** `roomFeed(type, id)` joins when it is opened and leaves when it is closed,
    however it ends; each answer is the whole `RoomSnapshot` and `token`. There is no call to join and none to
    leave, so no member can be left behind by a tab that was closed. A feed that comes back (a new cookie, a
    connection dropped) is a new joining with a new token; a call still on its way with the old one is answered
    `{ gone: "no_member" }`, not with an error, and the browser sends it again with the token it has now (2.4).
    A hidden tab (`whileVisible`) therefore leaves; its draft is the room's and is there when it comes back
    (pitfall 11's "their place is kept" is for 3.1 to decide).
  - The body of the feed is core's `followAsMember`, which knows of no request (Vitest, with the made-up API of
    2.2): who the person is (`/users/me` with their cookies) and the edit view are asked first, and what the API
    refuses ends the feed with nothing joined. Every minute it asks who they are again: a 401 or 403 puts them out
    and ends the feed with that error, so that `createFeedReader` gets a new cookie and opens it again, or is
    refused for good (a user disabled). An API that cannot be reached puts no one out.
  - The calls: `changeRoom(id, token, changes)`, `settleRoom(id, token, steps)` ("Keep mine"),
    `saveRoom(type, id, token, acknowledgeCitations?)`. Each answers what the room answers, or `{ gone }`
    (`inRoom`). A save is written with the cookies of the call itself, not those the feed was opened with. What
    the API refuses of a save is thrown as its `ApiError`, which reaches the browser with its status, detail and
    body (tried, on the development and the built server); for a 401 the browser has `callRenewed(call, renew)`:
    a new cookie, and the call once more.
  - **The origin (pitfall 13), tried:** Solid refuses a call that says another origin, or none (403: its `csrf`,
    on by default). It does not check a feed, which is a GET. A page elsewhere could not read the feed, and with
    the cookies' default `SameSite=lax` would not be logged in, but it would otherwise have put its visitor in
    the room: `roomFeed` refuses a request the browser marks `Sec-Fetch-Site: cross-site`. Solid also limits a
    call to 1 MB and 1,000 arguments; the limits of 4.2 are still to do.
  - The room's poll reads `PANGLOSS_EDIT_POLL_MS`, as stage 1's feed does. The rooms are made with the models the
    server started with (`sharedRooms` keeps them over a hot reload, so a change of the models in development wants
    the server started again).
  - Not tested in the browser suite: nothing draws from the feed until 2.5. It was tried by hand from two browsers
    on both servers (join, a change seen by the other, a refusal, a refused save, a save, leaving, not logged in,
    another origin).
- **2.4** The room-backed `ItemFormState`. `set` and `remove` turn a path into a keyed change, show it at once, and
  queue it; the writes of one handler go as one batch, applied whole or not at all (bindings, shares and criteria's
  `same_one` write several fields together). `changed` is "the draft is not the base", so Save is on for everyone
  once anyone has changed something. The hooks of a form (bindings, label templates) run in the browser that made
  the change and their results travel with it; they are never run again on a browser that receives it.
  *As built (2026-12-02): `createRoomFormState` in core `context/roomForm.tsx`; `changesBetween` in
  `schema/draftChange.ts`. No page uses it yet (2.5).*
  - It is an `ItemFormState` like the form's own, and more: `room()` (what the feed says beside the draft: who is
    in it, the version, what was saved, set aside, whether it ended), `token()`, and `settled()` (sends what is
    typed and resolves when the feed has every change made so far: what a save waits for). It is given a
    `RoomLink`: the feed's first answer, the answers after it, and the calls. What both kinds of form state share
    (problems and their rows, folds) is `createFormChrome`.
  - **The store** is `createOptimisticStore` over the feed, reconciled by `id`. Beside it the state keeps a plain
    `mirror`: the feed's last draft with our changes that it does not have yet. Every change is worked out from
    the mirror, because the store shows a write only after the tick it was made in, and one handler may write
    several times. `plain()` is the mirror, so a save sends what was typed a moment ago too.
  - **A write** becomes `changeFor` of it, then the hooks run on a copy and what they wrote is found by
    `changesBetween` (a diff by id: a value, a part looked into, items of a list removed and added; another order,
    or an item with no id, the list whole). A new node, the form's or a hook's, is given its id here (`withKeys`).
    A change the models do not allow is not sent (`onRefused`).
  - **Batches.** The writes of one tick are one call. Each write is shown by an action of its own, and all of a
    tick's actions wait for the one answer. Calls go one at a time, in order.
  - **The room's answer and the feed may come in either order.** A draft that arrives while a call is unanswered
    waits for the answer, which says whether the draft has the change (otherwise an item added would be in the
    mirror twice). The token of a feed that came back is read at once, and a call refused with the old one
    (`no_member`) is sent again with it.
  - **Typing** (a text or a number at a key, and such a value emptied) is kept beside the store by the key of its
    change, read first by `get`, and sent when it stops for `pauseMs` (300), before any other write, by
    `settled()`, and when the form is left. Only the last value for each place is sent. The kept text is taken
    away when its action has ended, and only if nothing was typed since. A hook's writes for a typed change go
    with it at the pause, so a bound field follows a moment late.
  - Found, as stage 0 foresaw: a signal written in the tick that starts an action is held with the action. So
    "there is something to save" is written into the optimistic store with the change (`room.changed`), not kept
    in a signal; and what is typed while an earlier part is on its way is read by the form only when that part has
    arrived (the box itself keeps what was typed; `plain()` has it at once).
  - A refusal by the room takes the change back (the optimistic write ends) and is told through `onRefused`
    (a code of 2.1, `ended`, or `unreachable`); 2.5 says it in a toast.
  - Conflicts are the room's (`room.conflicts`), shown at their rows as stage 1's are. "Keep mine" is `settleRoom`;
    "Take theirs" is a change. `takeIn` does nothing: the room takes in what is saved underneath.
  - Vitest (in a DOM, with Solid's browser build) against a real `Room` over the made-up API, two forms at once.
    Not yet run in a browser: 2.5 draws it, and `e2e/test_dev_mode.py` is what finds the development build's
    errors.
- **2.5** `Edit.tsx` draws the form from the feed's first answer, in the browser only (no server render of the form:
  the draft may already differ from the saved item).
  *As built (2026-12-02): `pages/Edit.tsx` in the application; `ItemForm` takes the state from a `RoomFormProvider` above it.*
  - The page still reads the item first, as it did (the title, and what the API refuses, a 404 or a class not
    edited, are drawn on the server as before). The form is then drawn in the browser only: the page opens
    `roomFeed` (through `createFeedReader`, so a cookie that ran out is renewed and the feed opened again), waits for
    its first answer, and makes `createRoomFormState` from it. One read of the edit view more than before for each
    opening of the form (the page's, then the room's when it is joined).
  - The feed is the membership, and is open for as long as the page is, in a hidden tab too (not `whileVisible`): a
    room is asked about once for all its members, and stage 3 wants to say who is away.
  - The page puts the state in a `RoomFormProvider`, and `ItemForm` asks `useRoomForm(id)`: if a state is given
    for the item it is the form of, it makes none of its own (a form inside it, of an entity made in a dialog, is
    its own). Not a prop: the props are of the bottom layer of the library, which knows nothing of a room. `room/`
    is now a layer of core, between `api` and `context` (`.dependency-cruiser.cjs`). Its save is based on
    the version the room says; "saved by" is told from the room's `saved` (once for each, not for what was there
    when the form opened, nor for its own save); the notice of what was set aside lists the room's `setAside`, and
    closing it hides what was set aside up to then. `latest` and the form's own `takeIn` are still there for a form
    with no room, which nothing in the application is now.
  - The feed of stage 1 (`headStateFeed`) and the page's following of it are gone: the room follows the item. An
    item deleted or merged, or made another class, is the room's `ended`, shown as in stage 1.
  - A change taken back is said in a red toast (`change_refused`, `change_refused_gone`,
    `change_refused_unreachable`).
  - **Save is still the form's own until 2.6**: the browser sends the draft as it has it (`plain()`, with what was
    typed a moment ago), based on the room's version. The room then learns of it as of any version saved from
    outside, at its next look, and its draft is then the base. So for now a new node's `@before_create` does not
    run (the mend of 2.6), and a 412 shows stage 1's notice with "Load the new version", which joins the room again.
  - **New and saved are no longer told apart by an id.** Every part made in a room has an id from the start, so a
    part "with an id" is not "one the saved item has". The room says which parts of its draft the saved version has
    not (`RoomSnapshot.unsaved`, ids), and a form's state answers `isSaved(part)` (in a form of one's own: it has
    an id; over a room: it has one, and neither the room nor this browser, for what it made a moment ago, says it
    is new). Review's editor of a mention asked for an id, and drew a new mention as a saved one; it asks
    `isSaved` now. The whole suite found no other, but anything else that asks for an id to mean "saved" is wrong
    in the same way.
    **2026-12-16:** the feed's answer cleared what this browser made (`madeHere`) before the store showed that
    answer, so in between a new part was saved for a moment; under load the review's mention was drawn as saved and
    again as new, its box empty under what was being typed (`e2e/test_reconcile.py`, twice in full runs). `isSaved`
    now counts the feed's last answer too (`lastRoom.unsaved`), and the mention's box starts from what the form has
    when it is drawn. Test: `roomForm.test.ts`, "a part made here is never a saved one while it is typed in".
  - **What is typed is also sent when its box is left** (`RoomFormState.flush`, at `focusout` on the document), as
    stage 0 said. Without it a button pressed straight after typing, which moves the part the box is in, read the
    part without the text. A key pressed in the box that does such a thing within the pause would still read it so.
  - **What the modules draw in a form is loaded before the form is drawn** (`loadFormParts` in core: the edit cards
    the models name, the actions beside a part, the rows modules add). Found in the browser: a lazy component
    loaded for the first time inside the optimistic write of a pending action (a mention added, whose editor is
    review's) sends Solid's scheduler round for ever ("Maximum call stack size exceeded" in `linkBlocked`, Solid
    2.0.1; the page stops). Not reported to Solid yet, and no small case made of it. Anything else lazy that a
    change of the draft draws for the first time would do the same.
  - **A gap found, not closed** (*accepted by the user, 2026-12-03*)**:** what is typed reaches the room a pause later (300 ms). If a version that changes
    the same field is saved underneath in that time, the room has no change of ours to compare it with: it takes
    theirs, then ours arrives as a change of the new version and replaces it in the draft, with no mark. Nothing is
    saved by it, and the toast "saved by" is shown, but the field is not marked. The two browser tests of a conflict
    wait for the change to have gone up (`helpers.sent`). To close it, a change would say the version it was typed
    at, and the room would keep what the last version taken in had changed.
  - The whole suite was run once before these mends (three failures, which are the three points above and the
    layer rule), and all the browser tests after them (419 passed), with core's Vitest, the typecheck and the
    layer check.
  - Tested in the browser: the tests of stage 1 now run through the room (`test_editing.py`, and
    `test_dev_mode.py` on the development server). The test of a 412 with the feed held off is gone (without the
    feed there is no form now; the room's own test of a stale save is in Vitest, and 2.6 shows it); in its place two
    tabs on one item: what is typed in one is in the other, a form opened later starts from the draft, and a save
    in one is told in the other, which has nothing left to save.
- **2.6** Save goes through the room: the saver's browser runs the checks it runs now, then the room stops taking
  changes, sends its own draft as the saver (their cookies, `If-Match` the base), reads the saved version, makes it
  the base, and tells everyone. The saver goes to the item's page as now; the others stay, with the toast. A refusal
  (422, cited documents to acknowledge) goes back to the saver alone. A 412 means a write got in between: the room
  merges it and the saver is asked to look and save again, never saved over unseen.
  *As built (2026-12-02): `RoomLink.save` and `RoomFormState.save` in core `context/roomForm.tsx`; `ItemForm`
  saves so when it has a room; first, the mend in `pangloss-models`.*
  - **The mend** (`pangloss_models.write_checks.check_before_update`): a nested node an update gives an id the
    head does not have is new, and its class's `@before_create`s run, given its `UpdateDB`. Before, neither kind
    of check ran for it. If there is no such head nothing with an id is checked, as before (the write refuses it),
    and the head itself is never "new" in an update. The head is now read once whenever a nested node with an id
    is of a class that has a `@before_create`, not only for a `@before_update`. It holds for every such write, not
    only the form's: the reconcile worker's suggestions (a test there said the old behaviour and now says the
    new: a judge's value the suggestion's own `@before_create` refuses is found by the trial, and that mention
    alone is left), and any other update that gives a new part an id. Tests: `test_write_checks.py`,
    the conformance suite's `test_write_checks_live.py` (refused, then made, with the id given).
  - **The browser sends the word, not the item.** `RoomFormState.save(acknowledge?)` sends what is typed, waits
    until the room has every change made here (`settled`), and calls `saveRoom`, which writes the room's draft as
    whoever called (their cookies; a 401 is renewed and the call made once more, `callRenewed`). It answers the
    room's `saved`, `unchanged` or `stale`, or `unsent` (a change of ours did not reach the room in 15 s, or the
    feed did not come back) or `ended`. A call refused with the token of a feed that was closed is made again with
    the token of the feed that took its place, as a change is.
  - `ItemForm` over a room: the checks of the browser run first, as before, on the draft as this browser has it.
    `saved`: the toast, and the page goes to the item, as before. `stale`: a notice in the form
    (`stale_taken_in`: not saved, nothing overwritten, what was saved is in the form now with the changes made
    here kept, look and save again), with no button, as there is nothing to load; it goes at the next save.
    `unsent`: a red toast. `unchanged` and `ended`: nothing (an ended room says so in place of the form).
  - **A refusal is the saver's alone.** What the API refuses is thrown by `saveRoom` and reaches the browser as an
    `ApiError` (status, detail, body), so a 422 is shown at its fields and a change to what other documents cite
    opens the dialog, and "save anyway" saves again with the acknowledgement, all as before. The others see
    nothing of it; the draft stays as it is for everyone.
  - **"Saved by" is not told to the one who saved.** The feed may bring the saved version before the call is
    answered, so what the room tells of while a save of ours is with it is held: dropped if the save was made, told
    after it if it was not (a `stale` save is told who saved just before). The others are told by the room's
    `saved`, as in 2.5, now at once and not at the room's next look.
  - Found in the browser: an argument that is `undefined` is not JSON, and Solid refuses the whole call in the
    browser ("Server function arguments are sent as JSON by default"), so a save with nothing to acknowledge is
    called with three arguments. Typing and then Ctrl+S, with the box not left, saves what was typed.
  - The strings are in `ui.jsonc` in three languages (`stale_taken_in`, `save_unsent`), with those of 2.5's red
    toasts (`change_refused`, `change_refused_gone`, `change_refused_unreachable`), which had not been added.
  - Not closed: what another person changes between this browser's checks and the room's save is saved without
    this browser having checked it (the API checks the whole, and a refusal comes to the saver). The gap of 2.5 (a
    version saved underneath within the pause before typed text is sent) is as it was. The form's own `stale`
    notice with "Load the new version" is now only for a form with no room, which nothing in the application is.
  - Tested: Vitest `roomForm.test.ts` (a save sends what is typed first and is told to the other; a refusal is
    thrown to the saver and the draft stays; a stale save is not written and the next is; the token of a feed
    that came back; `unsent`). In the browser, every test that saves an item that exists now saves through the
    room (the citation tests among them: the dialog, the acknowledgement); new,
    `test_a_save_just_after_a_version_was_saved_underneath_is_not_made_and_is_made_once_looked_at`, which is a
    race with the room's look at the API (every 300 ms there) and tries again when the room saw the version first.
    Five browser tests waited for the browser's own PUT, which is no more: they wait for the room's save
    (`helpers.room_saved`). The whole suite ran before that mend (all else green but one Neo4j test of
    `pangloss-compare`, `test_the_floor_and_k_are_kept_to`, which passed alone), and all 420 browser tests after it.
    There is still no Vitest test of `ItemForm` itself over a room.
- **2.7** Leaving: Cancel leaves the room and discards nothing while others are in it. The warning on leaving is
  shown only to the last person out with changes unsaved. A draft with no one in it is kept for a time (open point
  2), and whoever opens the form next is told whose it was and from when, with "Discard changes".
  *As built (2026-12-03): the room says how many are in it, whose a draft left in it was, and can discard;
  `ItemForm` over a room asks only the last one out, and tells of a draft it found.*
  - **The room** (`room/room.ts`). A snapshot has `members` (connections: one person with the form open twice is
    two, and one of `editors`) and `keepMs`. When the last member leaves a draft with changes the room notes
    `{ by, since }` (those who had changed it since the base, and the time). The first one into the room after
    that is told (`Room.keptFor(token)`, sent as `kept` with every answer of that connection's feed,
    `RoomFeedAnswer`); whoever comes in while they are there is not. A draft that is no longer a change when it is
    joined (a version saved meanwhile has the same) is told to no one.
  - **Discard** (`Room.discard(token)`, the application's `discardRoom`, `RoomFormState.discard()`): the draft is
    the saved version again, for everyone, with the room's conflicts and what was set aside ended. It is **not done
    while another person is in the room** (their changes are in the draft too): the answer then names them. The
    same person in another tab is no one else. The form's side sends what is typed first, so that it goes too.
  - **Leaving** (`ItemForm`'s leave guard, over a room). What is typed is sent. With nothing to save the page
    goes. Otherwise the navigation is held until the room has every change made here (`settled()`), and then: if
    someone else is in the room (`RoomFormState.now()`, the room as the feed last said it, plain), the page goes
    and nothing is asked: the changes stay with them. The last one out is asked (`LeaveRoomDialog`): *Stay*,
    *Discard changes* (discarded, then the page goes) or *Leave them here* (the room keeps them for `keepMs`, which
    the dialog says in minutes). This is one choice more than the plan said (*kept, the user, 2026-12-03*): before the room, leaving discarded,
    and without the choice someone who wants their changes gone would have to come back to discard them. Whoever
    is last out is asked, though the changes may be someone else's.
  - Reload, closing the tab, an address typed: the browser's own warning, now only for the last one out with
    changes; it can offer nothing, and the draft is kept.
  - **A form opened on a kept draft** says so in a notice (`kept-draft`: "made by … and left here …", from the
    first answer of the feed only, so a feed that comes back after its connection dropped says nothing), with
    *Discard changes* (not offered while others are in the form) and *Close this notice*. It goes when there is
    nothing left to save. One's own draft, found after a reload, is told the same way.
  - Not done: the kept draft is in memory only (pitfall 1: a restart loses it; 4.1). No one is told when a kept
    draft is given up after its thirty minutes. A person in two tabs who closes one is not asked, as the other tab
    has the draft. "Since when" is when the last one left, not when the last change was made.
  - Tested: Vitest `room.test.ts` (whose and since when, told once; two tabs; a draft that is no change any more;
    discard, refused with another in the room; conflicts ended), `member.test.ts` (`kept` in the feed's answers),
    `roomForm.test.ts` (`now()`, `discard()`, `kept`). In the browser, `test_editing.py`:
    `test_cancel_goes_back_without_saving` (discard on the way out),
    `test_changes_left_in_a_form_are_found_by_whoever_opens_it_next_and_can_be_discarded`,
    `test_leaving_a_form_someone_else_is_in_asks_nothing_and_discards_nothing` (two users, two browser contexts);
    on the development server `test_changes_left_in_a_form_found_again_and_discarded`. There is no Vitest test of
    `ItemForm` over a room.
- **2.8** The whole existing form suite passes against a room of one; e2e with two browser contexts.
  *As built (2026-12-03): the Vitest tests of an edit form run both ways; new tests of the form over a room; a
  browser test of two people in two browsers.*
  - The browser suite has gone through the room since 2.5 (every edit page is one), so what was left was Vitest,
    where `ItemForm` had only been tried with its own state. `components/form/roomOfOne.testing.tsx`: a real `Room`
    with one person in it over the made-up client a test already has (an update goes through that client, so a test
    sees the PUT as before; it is refused as stale when it should be), `InRoomOfOne` (the provider, as the edit
    page), and `both(name, run)`, which is the test as it is and again with `EitherWay` (the form over its item's
    room) in place of `ItemForm`. Every test that draws the form of an item that exists is run so: 14 of
    `ItemForm.test.tsx`, all of `NotToggle`, `HeadDegree` and `Retype`, one of `Stash` (30 tests twice). Not run
    both ways, as they are of the form's own state: a 412 with "Load the new version", the three of `latest` taken
    in, and leaving an edit form with its own dialog.
  - **What differs in a room, and is said in the tests** (`inRoom()`): a new part has an id from the start and is
    sent with it. So a copy pasted in is sent with an id of its own; and a saved part put in a new space (pasted
    into one, or by the "not" toggle) **stays the part it was**, where a form on its own sends it without its id
    and the API makes it anew. Nothing else differed.
  - **Found by it, and mended:** "is there something to save" was asked of a signal, which is not read back in the
    tick it was written in. Save in the tick of the last key did nothing, and the leave guard let the page go. No
    person is that fast, but `changed()` now also asks plainly whether something typed is unsent, and the guard and
    the browser's warning ask `RoomFormState.ahead()` and `now()`, neither reactive.
  - `ItemFormRoom.test.tsx` (11 tests) is what the form does only over a room: another person's change in the form
    with the box being typed in and its focus left alone, Save on for both; a save here writes the other's changes
    too and is not told here as "saved by"; someone else's save told here; a stale save's notice and the next save;
    a conflict marked and theirs taken; leaving (nothing to save, Stay, leave them, discard, with someone else in
    the form); the notice of a draft that was left. This is the test of `ItemForm` over a room that 2.5 to 2.7
    said was missing.
  - In the browser, `e2e/test_editing_together.py`: two users, each in a browser context of their own, in one
    will. One adds a bequest and writes in it, the other writes in the one that was there and chooses who the new
    one is for, the first removes the other's; each sees it as it is made, with the labels worked out in whichever
    browser made the change (the will's from its bequests'); one saves for both, the other is told, and the API has
    one version in the saver's name.
  - Not done: the modules' form parts (dates, criteria, review's mention editor, shares) with two browsers: that is
    3.5. The modules' own Vitest tests of form parts are not run over a room.
- **2.9** The credit: a version saved from a draft that several people changed is the saver's, **with** the others
  (open point 3; "Decided by the user").
  *As built (2026-12-03): the API signs a note for each contributor, the room sends the others' notes with the save,
  and the version names them: `meta.updated_with`.*
  - **The models** (`pangloss_models.creators`): `writing_with(usernames)`, a block in which an update is recorded
    as made by its user with those others (the saver left out, each once, in the order named). `WriteEvent` has
    `contributors`; the meta of a read, and of what a write answers, has `updated_with` (a list, empty for a version
    one person made). A create takes no notice. Who made *which* change is not recorded.
  - **Storage** (`pangloss-cypher`, so both backends): an edge `(:PGUpdate)-[:updated_with {position}]->(:PGUser)`
    for each, beside `updated_by`. Each must be a user and a person, or the update is refused in its transaction
    (`PanglossWriteRefused`, field `updated_with`). The head's read, the incoming relations' and `head_state` give
    the latest update's. What a user has made or changed (`list_user_items`, the user's page) counts an update made
    with them as theirs. Conformance: `test_contributors.py`.
  - **The API**: `POST /api/NAME/{id}/contribution`, logged in, answers `{note, version, expires}`: a JWT of a
    type of its own (`tokens.create_contribution`: no login; the user, the head, the version the head has), good
    for 24 hours. `PUT /api/NAME/{id}` takes the header `Pangloss-Contributors`, the notes with commas between,
    and names those it can check: a note it did not sign, that has run out or that is of another item is a 400 and
    nothing is written; one given at a later version than the update is based on shows the update to be stale, and
    is a 412, as the write would answer. `GET .../version` has `updatedWith`.
    *Differs from the proposal:* the note is good for a day, not "short-lived": a draft may wait that long for its
    save, and a note is asked for once. The version in the note refuses nothing an `If-Match` would not.
  - **The room** asks for a member's note through their own `RoomApi` at their first change (not waited for by the
    change; a save waits for those under way), keeps it while it lasts, asks again at a change within an hour of
    its end, and sends with a save the notes of those who changed the draft other than the saver. Someone who
    changed the draft and left is still named. Someone the API gave no note, or whose note ran out, is not named,
    and the save is made. A save refused with a 400 while notes went with it is tried once more with new notes
    from those who are still there (the API's key may have changed): a save is not lost to the credit for it.
    `RoomSnapshot.saved` has `with`.
  - **History**: a record has `contributors` (a column added to a store that has none), the API gives it as
    `with`, `pangloss history list` prints it, a baseline takes it from the meta. A restore is the restorer's alone.
  - **Seen**: the console's "Modified" row says "bob with ann, cy" (each a link to their page, as the saver is);
    the toast to the others is "saved by bob, with ann"; history's panel, page, drawer and restore dialog say
    "bob with ann".
  - Tests: conformance (storage and the API, on both backends), history's own, Vitest (the room with a made-up
    API, the client, the console, the form over a room, history's panel), and the two-browser test, which now
    reads the credit from the API, the page and the history panel.
  - Not done: review's "who confirmed this" and reconciliation's learning stay the saver's (pitfall 5; the user:
    need not be worried about). The SDK does not send notes. RDF's `modified_by` is the saver only.

### Stage 3: who is here, and where

- **3.1** Presence in the room: user, name, connected or away, the path they have claimed. Sent with the feed.

  **As built (2026-12-03).**
  - **What is sent.** `RoomSnapshot.present`: one `RoomPresence` for each member, in the order they came in:
    `{ member, user, name, away, claim? }`. `member` is a key the room gives each member, not their token (a token
    is told to its own feed only), and the feed's answer says which one its reader is (`RoomFeedAnswer.member`, in
    the form as `state.room().member`). A person with the form open twice is there twice: showing them once is
    3.2's. `name` is the full name the API has (`/users/me`), or null. `editors` and `members` are as they were.
  - **Away is a hidden tab.** The room's feed is now connected only while its tab can be seen (`whileVisible`,
    pitfall 11), as every other feed is. So that closing it is not leaving the room, the tab first says it is away
    (the server function `attendRoom(id, token, away)`, `Room.attend`) and waits for the answer; a feed that closes
    after that keeps its member's place (`Room.disconnect`). The feed the tab opens when it is seen again carries
    the token (`roomFeed(type, id, token?)`), and is the same member again (`Room.resume`: same token, same key,
    only for the user the token was given to, and only while that member has no feed). In the browser this is
    core's `roomSource`, between `createFeedReader` and the feed. A tab seen again before the room has heard keeps
    its feed and says it is here. **A tab says it is away only once it has been hidden for two seconds**
    (`roomSource`'s `hiddenMs`): a tab that is closed, or goes to another page, is hidden for a moment first, and
    one that said "away" then was kept in the room as a ghost (found by the browser test of leaving).
  - **A feed that closes with nothing said is a leaving, as before**: a closed tab, a reload, a page left, a
    dropped connection. (A grace for a dropped connection is 3.3's and 4.1's.) So is one put out by the API.
  - **Someone away is in the room in every other way**: their changes are taken (what was typed as the tab was
    hidden still goes up), the draft is not discarded under them, and the last one out is not the last while they
    are there. This is what a hidden tab was before, when its feed stayed open.
  - **A place is kept for thirty minutes** (`RoomOptions.awayMs`; my choice, agreed by the user 2026-12-03: the plan gave no time, and it is how
    long a draft outlives its editors). After it the member has left, as anyone does, and a tab that comes back
    later joins anew.
  - **A tab opened in the background** joins when it is first seen, and shows the spinner until then.
  - **The claim is only held and told so far** (made real in 3.3, and by keys, not anchored steps): `Room.claim(token, steps?)` keeps one place for a member, by the
    ids of the nodes on the way (as a conflict's), and lets it go when they are away. No browser calls it, and
    nothing is refused by it: 3.3.
  - Tests: Vitest (`room.test.ts`, `member.test.ts`, `roomSource.test.ts`), and two browsers
    (`e2e/test_editing_together.py`): one tab hidden, told nothing meanwhile, seen again with what was changed,
    and saving as the member it was. Nothing is drawn of presence yet (3.2).
- **3.2** The editors in the console of the edit page: initials, the name on hover, linked through `userHref`. One
  person in two tabs is shown once. (The look was agreed by the user, 2026-12-03.)

  **As built (2026-12-03).**
  - `RoomEditors` (`components/form/RoomEditors.tsx`), drawn by `ItemForm` over a room as a cell of the console,
    left of its buttons: a round icon for each person, with the letters of their name (`initialsOf`: the first of
    the first and of the last word of the full name, else the first two of the user name), in the order they came
    in. The tooltip and the name for a screen reader are the full name with the user name, "(you)" for whoever
    looks, "(away)" for someone away. It is a link where a module gives `userHref`.
  - **Once each** (`editorsOf`): a person with the form open twice is one icon, and is away only when every tab of
    theirs is.
  - **The look** (open point 5; my choices, agreed by the user 2026-12-03): everyone is shown, the one who looks included, so the
    cell is there with one icon when no one else is; a dark filled circle for someone here, an outline for someone
    away; no colour for each person. Round, so that it is not taken for one of the bar's square buttons.
  - Tests: Vitest (`room.test.ts` for the two functions, `ItemFormRoom.test.tsx` for the cell), and the two
    browsers of `e2e/test_editing_together.py` (each sees both; the hidden one is away to the other, and here
    again when seen). `PANGLOSS_E2E_SHOTS=<directory>` makes that test leave two screenshots of the console.
- **3.3** Claims. A row of the form claims its field on focus and lets go on blur; the room refuses a change inside
  another's claim, and the change shown in the sender's browser is undone with a toast naming who holds it. Others
  see the row marked with the name and its boxes turned off. A claim also ends when its holder disconnects (after
  ten seconds' grace) or has changed nothing for two minutes: a cursor left in a box must not block a field.

  **As built (2026-12-03).**
  - **A claim is a place by keys**, as a change says where it is (`DraftAddress`: the node and the steps from
    it; `addressOf(definitions, draft, path)`), not by a path with numbers in it. So a row inside a list of values
    with no ids claims the list's field whole, as the plan said of lists of literals. (3.1 held it as anchored
    steps; that is changed.)
  - **The room** (`Room.claim(token, address?)`): one claim for each member; not given if it is in, or around,
    the place of another member (the answer says whose: two people who go into one box at once). `Room.apply`
    makes none of a batch if one of its changes is in another member's place, and answers
    `{ refused: "claimed", at, by }`. "In" is at or under the place, or in a part of the draft that is at or under
    it (`addressInside`). A person's other tab is another member: two tabs do not write in one box either.
  - **What a hook wrote is not held back.** A form's hooks write after a person's change (a bound field, a label
    worked out), and those changes go up marked `derived`; the room makes them in a claimed place too. Otherwise
    a cursor left in a label box would refuse every change the label is worked out from (pitfall 8, decided here
    this way and not through a claim; the mark is the browser's word, and a claim is a courtesy between people
    who may all edit).
  - **It ends** when its holder leaves the box, claims another, is away or leaves the room, or has changed
    nothing for two minutes (`RoomOptions.claimIdleMs`; each change of theirs starts the time again). The form
    asks for it again when its person writes in a box whose claim was let go.
  - **No ten seconds' grace.** A feed that closes with nothing said is still a leaving (3.1), so the claim ends
    with it; the form that comes back is a new member, and claims again when written in. A grace belongs with 4.1.
  - **The form** (`ItemFormState.claims`, only over a room: `hold`, `release`, `heldBy`). `FieldRow` holds its
    field while a box for writing in it has the focus (`focusin`/`focusout`, the nearest row around the box), so a
    module's row does too, and a card of several boxes in one row is one claim. **What counts as writing**: a box
    for text or a number (`input`, `textarea`, `contenteditable`), not read-only. Not the box of a search for an
    entity (the user: autocomplete dropdowns do not count), nor a tick box, a pill, a menu or a button, which
    change at a click (my reading, agreed by the user 2026-12-03).
  - **What the others see**: the holder's icon at the top right of the field (the user's choice; the icon of the
    console, smaller, with "⟨name⟩ is writing here"), and the field's side of the row `inert` and dimmed: nothing
    in it takes the pointer or the focus. What the holder writes arrives in it as before.
  - **A change that is refused** (a race, or a box written in by other means) is taken back in the sender's
    browser, with a toast: "Not changed: ⟨user⟩ is writing in that field".
  - The server function is `claimRoom(id, token, address | null)`.
  - Tests: Vitest (`room.test.ts`: given and refused, changes refused, hooks' changes made, idleness;
    `roomForm.test.ts`: the form state over a real room; `ItemFormRoom.test.tsx`: the row), and two browsers
    (`e2e/test_editing_together.py`): the icon and the box off for the other, writing beside it, a part added, the
    search box holding nothing. An existing browser test had to move a cursor out of a box first: after "Add", the
    cursor is in the new part, and that field is its adder's.
  - Not done: a claim wider than a row, and refusing the removal of a block that holds a claim (3.4).
- **3.4** `claim(path)` on `ItemFormState` for what is wider than a row: a module's card with several boxes (a date),
  or a dialog that holds changes until it is confirmed (criteria, reconcile). Removing, cutting or retyping a block
  that holds someone else's claim is refused.
  **As built (2026-12-03).**
  - **It is on `ItemFormState.claims`**, with the row's two: `claims.claim(path)` asks for the part at `path`
    whole and gives back what lets it go; while it is held, it is what the person holds, whatever row has the focus
    (a member has one claim). The room is asked a moment after (a timer of 0 ms), once: the cursor going from one
    box of a field to the next no longer lets the field go between, and rows one inside another, which each ask
    for their own, end with the outermost.
  - **Two things for whoever draws a part** (core, `components/form/Held.tsx`, both exported):
    `<HeldAsOne path>` around rows that are one value, which holds the part while a box anywhere in it has the
    focus; and `useClaim(path, at?)`, which holds the part at `path()` while it gives one (while a dialog is open)
    and gives back who else holds something in or around `at()`, with it said in words (`says`), for the button
    that opens the dialog to be off.
  - **Used by**: the date editor (`HeldAsOne`: the whole date, of whatever kind); the criteria dialog (the
    description while it is open; "the same one as": the place that holds the criteria, where it writes); review's
    reconcile dialog (the mention) and its confirm dialog (the identification). Their buttons (pencil, ✕, spanner,
    "Confirm identification") are off while someone else writes there. A dialog that also writes to *other* places
    of the form (the others of a mark, the mentions ticked) holds only its own: the room makes the batch whole or
    not at all, and says who is in the way.
  - **What the others see.** `claims.heldBy(path)` is now who holds the field *or something it is inside*: every
    row in a held part is off. The icon is on the outermost such row only (a row inside one that is marked does
    not say it again: `HeldAboveProvider`).
  - **The room** (`Room.apply`): a `set` or a `remove` that is *around* another member's place is refused as one in
    it is (`refused: "claimed"`): the removal of a block, a cut, a block put in anew with another type, a list
    replaced. An `add` to a list is not: a part is added beside the one someone writes in.
  - **The form**: the head of a nested part (`Block`) has its remove and cut buttons off, and its type buttons
    (↧ ↥, the "not" toggle) inert, while someone else holds something in it or around it (`claims.heldIn(path)`),
    with "⟨name⟩ is writing in this" as their title. A race that gets past them is taken back with the toast of
    3.3.
  - Not done here: the frames that are not a `Block` (the chip of an entity with properties on its relation, an
    embedded value's ✕) keep their buttons on, and rely on the room's refusal. For 3.5.
  - Tests: Vitest (`room.test.ts`; `roomForm.test.ts`: a whole claim, inside and around, the cursor going on;
    `Held.test.tsx`: rows held as one, a dialog), and two browsers (`e2e/test_editing_together.py`: a part's remove
    and cut off while the other writes in it, the one beside it removed; a date held whole from any of its boxes).
    The criteria and review dialogs are not tested with two browsers: 3.5.
- **3.5** Go through every module's form part with two browsers (list below) and fix what does not behave.

  **As built (2026-12-03).** Each was tried with two browsers (`e2e/test_editing_together_modules.py`). The tests
  passed as first written but for their own mistakes: nothing in the modules had to be mended beyond what 3.4 gave
  them. What was added is the rest of 3.4's "not done".
  - **Tried, and behaving**:
    - criteria: the description is its person's while its dialog is open (the other's pencil and ✕ off), nothing
      of it is in the form until Done, then the other has it and opens it in turn;
    - review: a mention reconciled in the form, and an identification confirmed in it, each through its dialog
      (the other's spanner, ✕ and "Confirm identification" off meanwhile), done for both;
    - library: a share dragged by one gives way in both forms, also the share whose slider the other is at (what
      gives way is a hook's change, which passes a claim: pitfall 8 holds as decided in 3.3);
    - dates: a date made another kind by one is that kind for both, and is one person's whole while they write in
      it (its menu of kinds off for the other);
    - a bound field: the thing chosen for a provenance by one is its step's object in both forms, while the other
      holds a box of that step;
    - retyping: the type buttons of a part are off for the other while someone writes in it;
    - Zotero: an item made another class under two open forms takes both to the form of the new class, where they
      are in one room again (pitfall 10).
  - **Added**:
    - an embedded value is held whole by core (`EmbeddedEditor` wraps what it draws in `HeldAsOne`), not only a
      date: its menu of kinds, cut and ✕ are in the row that is then off;
    - the chip of an entity (`ReferenceChipProps.held`) and the frame of a semantic space have their remove and cut
      buttons off while someone else writes in what they hold (the properties of the relation: a share);
    - the ✕ of review's mention is off while someone else writes in it or has its dialog open.
  - **Not tried with two browsers**: a restore from the history panel while two are in the form, Zotero's link and
    unlink (both are writes made at once to the saved item, from the item's page: each room takes them in as it
    does any save underneath, which stage 2 tests), the recurrence editor, a "same one as" description's dialog,
    and a type's own page (`pangloss-typology`), which has no room.
  - **Left as it is**: a part drawn with no head, and one drawn as its item under a "not" toggle, have no button
    that is turned off; the room refuses and the toast says who.

### Stage 4: holding up

- **4.1** Reconnecting: a feed that comes back gets the whole draft. If the room is gone (the server restarted) and
  the head is still at the version the browser's draft was based on, the first browser back gives the room its copy.
  *As built (2026-12-03):*
  - **A feed that comes back got the whole draft already** (every answer of the feed is the whole room, 2.3), and a
    call made with the token of the feed before is sent again with the new one (2.4). What was missing was the room
    that is no longer there.
  - **A room says which room it is** (`RoomSnapshot.room`, a random key for each `Room` made). The form's state
    (`createRoomFormState`) sees a feed answer of another room than the last one: the server started again, or the
    room was given up while the form's feed was down. A room's serials start again, so the form counts the rooms
    it has been in (`RoomState.remade`), and a change waits for the feed of *its* room.
  - **The first form back gives the new room the draft it had.** If the old room had something unsaved, the new
    one has none, and the item is at the version the draft was of, the form works out the changes from the saved
    version (which is the new room's draft) to the draft the feed last brought it, with its changes the old room
    had answered (`changesBetween`), and sends them before anything else of its own (`RoomLink.restore`, the
    application's `restoreRoom(id, token, version, changes)`, `Room.restore`). The room takes them as it takes
    any batch (shape, fields, all or none), **once**, and only at that version; a second form back is answered
    `{ restored: false }` and has the room's draft, which is the same one but for what it had not sent, and that
    it sends as it would have. A new room that already has changes is given nothing.
  - **The form is not shown the saved version in between**: the answers of the new room from before it had the
    draft are not drawn.
  - **A toast says so**: "The server was restarted. What had not been saved is still here, from this form"
    (`room_remade_given`), or, when the item was saved while the room was gone, "…what had not been saved is
    lost" (`room_remade_lost`; the form is then the new version). The draft cannot be merged with a newer version
    in that case: the browser has the draft, not the version it was a draft of.
  - **A call that does not reach the server is made again** for `waitMs` (15 s), every half second, before the
    change is taken back as "could not be sent" (it was given up at once before): what is written while the
    server is down goes up when it is back, after the draft. What the server itself refuses is not tried again.
  - **What a form holds is asked for again** when its feed comes back (a new member holds nothing).
  - **Lost with the old room, and not given back**: who else had changed the draft (the version saved from the new
    room names whoever gave the draft, and those who change it after), the marks of what a saved version and the
    draft both changed (the draft keeps ours, as before; the "Take theirs" is gone), what was set aside, and
    whose a kept draft was.
  - **No grace for a dropped connection** (my choice, agreed by the user 2026-12-03; 3.1 and 3.3 left it to this step): a feed that closes with
    nothing said is still a leaving, and the feed that comes back a new member. It costs a claim let go for a
    moment, and a new icon; a grace would keep everyone who closes a tab in the room for its length, which the
    server cannot tell apart from a dropped connection.
  - **A tab left open longer than the room is kept** (an hour hidden: thirty minutes away, thirty kept) comes back
    to a new room and gives it its draft in the same way, if the item was not saved since.
  - Tests: Vitest (`room.test.ts`: once, at the version, refused as a change is; `roomForm.test.ts`: a server
    that is started again, with one form and with two, an item saved meanwhile, a form with nothing unsaved), and
    in a browser `e2e/test_editing_restart.py`, which has an interface server of its own that it stops and starts
    under an open form.
- **4.2** Limits: rooms, size of a draft, changes per second for each token; idle rooms dropped.
  *As built (2026-12-03): in the room (`room/room.ts`), each limit an option, and in the application an
  environment variable of the interface's server (`interface-app/src/room.ts`; what is not a number is the default).*
  - **Rooms**: at most `maxRooms` (500, `PANGLOSS_EDIT_MAX_ROOMS`). When there are as many, a new one takes the
    place of a room no one is in (a draft that was left and is kept, the longest left first: it is lost before its
    thirty minutes). With someone in every room, no one is let into a new one: the feed ends with a 409
    (`RoomsFull`) and the page says "Too many items are being edited at once. Try again in a little while." (in
    English only, as the API's own refusals are). Not a 503 or a 429: Solid's feed client opens a feed that ends
    with a 5xx, 408, 425 or 429 again, for ever, and the page would only spin.
  - **Members of a room**: at most `maxMembers` (50, `PANGLOSS_EDIT_MAX_MEMBERS`), a person's every tab counted;
    one more is refused in the same way.
  - **Size of a draft**: the draft may be at most `maxUnsavedBytes` (2,000,000 characters of JSON,
    `PANGLOSS_EDIT_MAX_UNSAVED_BYTES`) bigger than the saved version. A change that would make it bigger still is
    refused (`too_large`), taken back in the form, and a toast says to save first. Held against the saved version
    and not a fixed size, so that a large item can be edited; a change that makes a draft no bigger is always
    taken. (One call is at most 1 MB already: Solid's.)
  - **Calls per second**: a member may make `maxCallsPerSecond` (20, `PANGLOSS_EDIT_MAX_CALLS_PER_SECOND`; 0 for
    no limit) changes and claims a second, counted over five seconds (so 100 in five seconds). More are refused
    (`too_fast`), a change taken back with a toast. For each token, as the plan said: a person's two tabs are two.
    A form makes one call at a time and sends typing at a pause, so it is far from this.
  - **Idle rooms**: nothing new was needed, and nothing built. A room no one is in is given up at once if it has
    nothing to save and after thirty minutes if it has (2.2); a hidden tab leaves after thirty minutes (3.1). **A
    tab left open and in view keeps its room**, and its feed, for as long as it is: not dropped (my choice, agreed by the user 2026-12-03). To
    end it the server would have to put out someone whose form is on their screen.
  - Tests: Vitest (`room.test.ts`: each limit), and in a browser the limit on rooms
    (`e2e/test_editing_restart.py`, its server started with `PANGLOSS_EDIT_MAX_ROOMS=1`).
- **4.3** Docs (this page "as built", `live-editing.md` marked, `interface-features.md`, `interface.md` for the
  one-process rule, `status.md`, the skill), strings in `ui.jsonc` in three languages, `e2e/COVERAGE.md`, the edit
  page in `e2e/test_dev_mode.py`.
  *As built (2026-12-03):* what there is, in one place, is a section of
  [interface-features.md](interface-features.md#editing-together-) (what a person sees, where the code is, how to
  deploy it with the table of limits, what is not done, the tests). The one-process rule is in
  [interface.md](interface.md#one-process); `status.md` has a row; `live-editing.md` is marked as built and left as
  written; the skill's interface reference no longer says "being built". The strings were added with each step
  (`ui.jsonc` in three languages, `interface-strings.md`), and `e2e/COVERAGE.md` likewise. The development server
  had the edit page over a room already (stage 2); it now has two people in one form too
  (`test_dev_mode.py::test_two_people_in_one_form`: who is there, a field held, a part not removed meanwhile, a
  change and a new part seen), with nothing reported by Solid's development build.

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
| `pangloss-api` | One new route (1.1), and for the credit a second and a header (2.9). No lock, no knowledge of rooms |
| `pangloss-models`, `pangloss-cypher`, backends | Nothing, unless 0.3 finds that new nodes cannot carry ids, which changes only the room's keys |
| `pangloss-review` | The motivating case, mended by stage 1. The review panel keeps its own feed. Confirm and reconcile in a form are ordinary changes to the draft; the dialog claims the part while open (3.4). Credit: pitfall 5 |
| `pangloss-reconcile` | Its worker's update is merged in. It still sees a version conflict when a person saves first, and keeps its mark, as now. It is not told a document is being edited and does not wait. "Suggested" in the dialog is each browser's own read |
| `pangloss-criteria` | The card follows the worker by its own feed, by the ids of saved nodes: unchanged. Its several writes for one act must go as one batch (2.4). The worker's `computed` writes change no version, so no merge |
| `pangloss-dates` | The editor writes several keys of one node, and changes its `type`: it claims the node (3.4). Its boxes are the most exposed to pitfall 2 |
| `pangloss-library` | Sliders that give way write several fields together: one batch. Dragging sends many changes: send at the end of the drag, or at most a few a second |
| `pangloss-zotero` | Protected fields are refused by the room as by the form (2.1). Link, unlink, base-on: pitfalls 6 and 10 |
| `pangloss-history` | A restore is taken in like any write. A version is the saver's, with the others whose changes it wrote (2.9: `contributors`) |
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
