# Review: checking documents before they are published ✅

**Status: built and tested: the `published` flag, the package, the API routes, the commands, the guide ([guide/review](../guide/review/README.md)), and the interface: a review button and panel in the console of a reviewed document, kept up to date while the page is open, the queue page and comments on a part (`#`). Since 2026-11-10 ([the review update](review-update-plan.md), built): the status of a published document is `published` (it was `checked`); a document is given to someone to review, and the Review page shows the tasks of one person; an entity class may be left **unreconciled** in a document (`Unreconciled`, reconciled in a dialog or on its own page, others like it in one go); an identification that a toolchain suggested is confirmed by a person. Since 2026-11-23 (step 10.5a' of [the similarity build plan](similarity-build-plan.md)): a suggestion is confirmed as it is or as one of its alternatives ("Confirm as this one"), the source's text is shown with it, and every confirmation by a person is told to `hooks.confirmed`. Not built: notices by email.** (Below, "checked" as a status is what is now called `published`.)
decisions marked **(decided)** were made by the user; **(open)** ones are still to settle; the rest follow from how
`deleted`, meta slots and `pangloss-history` already work.

## What is wanted

- A head document can be checked by another user before it is published. A document that is not published cannot be
  seen (like one that is deleted), except by those who review or wrote it.
- Status: **unchecked** (the default), **checked, errors found**, **checked, no errors found** (which publishes it).
- Comments on a document: a list of (user, date, text), optionally about one of the documents nested in it.
- A project that does not install the package sees no difference: everything is published.

## `published`: the core part

`deleted` is not a model field. It is a property of the head node that the Cypher builders test
(`NOT coalesce(n.deleted, false)`, with a nested document taking its head's): `read_query`,
`list_query` (five places), `search_query` (three), `autocomplete_query` (all in `pangloss-cypher` since 2026-11-01, and the rule itself in `fragments`), `validate_write`,
`build_update_query`. `published` is the same kind of thing, so it goes in the same places:

- Stored on the head node as `published`. **No property means published** (`coalesce(head.published, true)`), so
  existing data and projects without review are untouched, and nothing needs migrating.
- Read, list, search, autocomplete and "what refers to this" skip a document that is not published, or nested in
  one, exactly as for `deleted`.
- Unlike `deleted`, some people must see them. **(decided)** A user who is logged in sees unpublished documents
  (in reads, lists and searches); a request that is not logged in does not. The ContextVar
  `pangloss_users.see_unpublished` says which (default `True`, so scripts, commands and tests see everything);
  the API sets it on every request (`dependencies.set_visibility`, an app-wide dependency: a valid token is
  `True`, none or a bad one `False`, and reading is still open). The Memgraph builders pass it as the query
  parameter `$see_unpublished`. A later `only` mode (the reviewers' queue) is the review package's, not the core's.
- New documents are written `published = false` **only when the review package is installed and the class is
  reviewable** (a listener on the write event, as history does, sets it in the same transaction); otherwise
  nothing is written, which is "published".
- An unpublished document may refer to published entities, and may be referred to by other unpublished
  documents; a published document refers to entities only, so nothing published points at it. (Documents are
  never the target of a relation, so hiding one hides no edge of anything else.)
- Entities are not reviewed (they are shared, and not part of any one document).
- **A change of whether a document is published is, for what works in the background, a write of it** (2026-11-17):
  `review.set_review_status` marks the head with the work the installed apps ask after a write
  (`hooks.pending_work`), in its transaction, and `hooks.work_marked` is told after it. (What `pangloss-derived`
  derives as a document is published when what it rests on is, so it has to follow.) In the same transaction, after
  the mark, each function of `hooks.status_changed` is awaited with the head's class and id (2026-12-16), for what an
  app keeps of *other* heads that follows the document: `pangloss-fastrp` marks the statements an expectation judges.
  It must be safe to run twice; one that raises refuses the change.
- **A document of a class that is not reviewed can be unpublished** by the package that makes it:
  `set_published_in_db(cls, id, published)` sets `published` and nothing else (no review status, so it is not in the
  queue), and marks the head in the same way. `pangloss-derived` uses it for derived documents.

## The review state

On the head node (plain properties, so it can be filtered and indexed): `review_status` (`unchecked`,
`errors_found`, `checked`), `reviewed_by`, `reviewed_at`. `published` is `true` exactly when the status is `checked`
(set in one transaction with it). A status change is an event of its own and is written to the history of the
document if `pangloss-history` is there.

Which documents are reviewed is a meta slot on the class, `_review_meta = ReviewMeta(reviewable=True)` (meta slots
already exist for this), inherited. **(decided)** Opt-in: the default is not reviewable, so installing the package
changes nothing until models are marked.

## Comments

Memgraph properties cannot hold a list of maps, so a comment is a node, `(:PGReviewComment)` linked to the head
document, with `id`, `username`, `at`, `text`, and optionally `target_id` and `target_label`:

- `target_id` is the id of a nested document. Nested documents have ids, so a comment can name one. What the label
  of the part was **when the comment was made** is kept in `target_label`, so a comment still reads right if the
  part is later changed.
- If the part is later removed, nothing breaks: the comment is shown as being about a part that is no longer
  there ("orphaned"). Whether an id survives an update of the document has to be checked in the update builder before
  this is promised. **(to check)**
- A comment can be marked resolved (by anyone who can comment). Comments are not edited or deleted; a resolved one
  is just hidden by default.
- Comments belong to the head document and go with it when deleted; they are not part of the document's content,
  so they do not make a history version.

## Who may review **(decided)**

Permissions are not written yet (`implementation_docs/users.md`), and users have only `admin`. Anyone may check a document. The
setting `REVIEW_ALLOW_SELF_REVIEW` is **true by default**; set to false, a user may not check a document they
created or last edited (`PGCreation` / `PGUpdate`). A "reviewer" group is added when permissions exist.

## After a published document is edited **(decided)**

Editing does not change the review state: a document that was published and checked stays so. If the change is one
that should be checked again, the person who made it sets the status back (to `unchecked`, or `errors_found`),
which unpublishes it, as the status always decides `published`. (A later improvement: an "edited since checked"
marker in the queue, from the version number; not part of the first build.)

## API (under `/api/review`, added by the package)

| Route | |
|-------|-|
| `GET /api/review/queue?status=&type=&assigned_to=&q=` | Documents to check (unpublished, by status), newest first; `assigned_to` a username, `me` or `none`; `q`: only those whose label has each of its words |
| `GET /api/review/types` | The classes that are reviewed (for the interface's filter) |
| `GET /api/review/{id}` | Status, who and when, and the comments |
| `POST /api/review/{id}/status` | `{status, comment?}`; refused for the author unless allowed |
| `POST /api/review/{id}/comments` | `{text, target_id?}` |
| `POST /api/review/{id}/comments/{cid}/resolve` | |
| `POST /api/review/{id}/assign` | `{username}` (or `null`: no one): anyone logged in may take a task for themselves; giving it to another is an admin's |
| `GET /api/review/tasks/summary?assigned_to=` | How many documents, mentions and suggestions wait |
| `GET /api/review/unreconciled?type=&q=&assigned_to=&page=` , `/unreconciled/types`, `/unreconciled/{id}` | The mentions (`Unreconciled`) still in documents, each with the document it is in |
| `GET /api/review/unreconciled/{id}/similar` | Others of the same or a similar label (exact ones `same: true`, near ones with a `score`), within the model's `reconcile_together` rule |
| `POST /api/review/unreconciled/{id}/reconcile` | `{entity: {type, id}, also: [ids], inForm?}`: this one at once, `also` in the background; the URIs go to the entity. `inForm` (the interface's form, which puts the entity in the mention's place and saves it with its other changes): the mention's own document is not written, here or for the others of it |
| `GET /api/review/identifications?…`, `/identifications/{id}`, `/{id}/similar` | Suggestions of a toolchain (`IdentificationByToolchain`) not yet confirmed |
| `POST /api/review/identifications/{id}/confirm` | `{also: [ids], entity?: {type, id}}`: becomes an identification by the person, of the class the suggestion's class names (`confirmed_as`: `Identification`, or `IdentificationFromText` for an `IdentificationByToolchainFromText`), with the same id; with one candidate its URIs go to the entity, with several the identification keeps them. With `entity`, it is confirmed as that one entity alone (one of its alternatives, or any its place takes; one it does not take is a 422 that says why), which is given its URIs; the `also` are given that one too |
| `GET /api/review/identifications/{id}/mentions`, `/unreconciled/{id}/suggestions` | The parts of the other kind that name a URI of this one: of the same person |
| `POST /api/review/identifications/{id}/give` | `{also: [ids], target}`: for one confirmed in a form that is not saved yet, the others (not those of its document) are given what the form holds, in the background |

**A URI in common (2026-11-11).** Two parts that name the same URI (`uris` of an `Unreconciled`, of an
`IdentificationByToolchain`) are of the same person, whoever that is in the database, so that is asked before any
likeness of labels or candidates, and across the two kinds:

- `similar` of a mention puts the mentions of its URI first (`sameUri`; whatever their labels, and whatever
  `reconcile_together` says, which is a rule for labels); `similar` of a suggestion, the suggestions of its URI,
  whoever their candidates are. The interface ticks them.
- A mention reconciled with an entity can confirm the suggestions of its URI as that entity (`suggestions` of
  `/reconcile`: `identify.target_of_one` makes the target, the one alternative at 100% where the identification
  holds `WeightedAlternative`s); a suggestion confirmed as one candidate can reconcile the mentions of its URI with
  that candidate (`mentions` and `entity` of `/give`).
- One asked for by its id says who has its URI already (`known`: the entities with it among their URLs). The
  reconcile dialog puts that entity forward; the confirm dialog warns if it is not among the candidates.
- **Found by** `pangloss_review.uris`: a node `(:PGUriClaim {uri, part_id, head_id, kind})` for each URI a part
  names, with no edges (nothing that reads or rewrites a document meets it), indexed by `uri` and by `head_id`
  (`structure.py`, migration `0003_uri_claims`, which also makes the claims of the data there is). The list on the
  part cannot be found by a member (a scan: [large-data.md](large-data.md)). A write of a document marks its head
  pending in its own transaction (`pangloss_cypher.pending`, kind `review-uris`), so no write is forgotten; the
  marks are worked off (`uris.drain`: the claims of the head replaced by what its parts name now) in the background
  by the process that wrote, and first by whatever asks who names a URI. What a claim finds is read again as it is
  now, so a stale one finds nothing. `pangloss review index-uris` makes them all again (after a bulk load; for a
  project's own subclasses of suggestion in data from before the index).
- **A mention reconciled is told to `hooks.resolved` ✅ (2026-11-23)** ([models.md](models.md), "A stand-in
  resolved"): `reconcile` tells of the mention asked about (`direct`) after its document is written and before its
  URIs are given, and of each other mention written with it in the background, or by `reconcile_with` (not
  `direct`). Never of a mention reconciled `in_form` (its document is not written here; the form's later save is an
  ordinary update nobody is told of); the others of it in other documents are told. A reconciliation that fails tells
  nothing, and a listener that fails does not fail it. The event is made of what was read already (no query more):
  `stand_in_type` is `Unreconciled`, `stood_for` its `unreconciled_type`, the user the request's. Conformance:
  `test_resolved_live.py`.
- Background batches (`reconcile.one_by_one`) run one after another in a process: a suggestion and a mention of one
  URI in the same document are two updates of it, and at once the second would be refused as stale.
- In a form, what is offered that is in the same document is changed in the form with it (found by id:
  `confirming.ts` `pathOf`), not by the server; the URIs of a suggestion are shown in its form and not edited
  (`hide_on_forms`, and the library's `SuggestionUris` part action at `place: "body"`).

**Confirming in the form (2026-11-11).** The interface no longer calls `confirm`: its button replaces the part in the
form by the identification it becomes (`PartActionProps.replace`, the class from `Suggestion.becomes`), so it works in
a form that holds other changes, and is saved with them. The server knows a save confirmed something without being
told: `Identification` has a `@before_update` (`note_if_confirmed`, in `pangloss-library`) that notes a node that
was a suggestion and is written as one that is not (`confirmed_in_write`, a context variable), and review's listener
to writes (`identify.on_write`, installed by `pangloss_review.models`) gives the stored URIs to the one candidate
after the write, in the background, having checked that the node is no longer a suggestion (the write was made). So
a script that saves a suggestion as an identification confirms it too. What is not said to the person, unlike
`confirm`: URIs that were not given because another entity has them (logged).

**Confirmed, told to `hooks.confirmed` ✅ (2026-11-23)** ([models.md](models.md), "A suggestion confirmed"). Every
way a person confirms a suggestion tells of it, after its document is written and before its URIs are given, with
what was read already (the row; the target written; after a save, the entities of the target that save wrote, noted
in its write, `ConfirmedInWrite.entities`, so that a later save before the background work runs does not change them): the
suggestion's id and the class it was, the class it is now, its head, the user, `at`, the entities of the confirmed
target (id and class each, in order: one, or the alternatives still open) and `direct`. `confirm` tells of the one
asked about `direct`, and of each `also` in the background not; `give_to_others` and `confirm_as_entity` (the
suggestions a reconciled mention names) not `direct`; **a save of the document** that writes a suggestion again as
an identification (in the form, which is how the interface confirms, or by a script), in the background, not
`direct`, the user the writer of the save (`writer()`, noted with it). For that `note_if_confirmed` notes every
identification whose node was a suggestion before (`ConfirmedInWrite.was`, the class it was; `type`, the class it
is; `by`, who writes), with URIs or not, and still notes one that only keeps URIs, which confirms nothing and tells
nothing. `on_write` takes only what is in the write's payload as what was noted (a write refused after its checks
leaves its note in the context, and the next write must not take it), and in the background checks that the node is
no longer a suggestion. `confirm`'s own writes are not told twice (`_confirming_here`). **A write by a toolchain** (its
user of kind `toolchain`, read with `pangloss_users.service.get_user`, only when something was noted): review gives
no URIs and tells nothing (a worker that rewrites whole documents would otherwise give the URIs of an identification
it keeps "as" the toolchain). An update an admin makes in a toolchain's name (`?toolchain=` on the `PUT`,
`Update.save(toolchain=...)`: [users.md](users.md#toolchains-and-who-made-an-item-)) is such a write too: its write
event's user is the toolchain. `pangloss-reconcile`'s worker writes as such a user (`RECONCILE_TOOLCHAIN`), so its
update, which writes the whole document again with suggestions in the place of mentions, gives no entity URIs and
confirms nothing ([reconcile.md](reconcile.md)). Not told: a suggestion deleted, or its document, or edited away to something that is not
the same node as an identification (an entity, an `Unreconciled`), or a confirmation that fails. **A restore is no
judgement** (2026-11-24): a write that puts back an earlier version (`WriteEvent.restored_from`, history's restore) in
which the node was an identification, over one in which it is a suggestion, tells nothing (the one who restored
judged nothing of the suggestion now there); its URIs are given as for any save. Conformance:
`test_confirmed_live.py`; the hook alone: `pangloss-models/tests/test_confirmed_hook.py`.

**Confirm as this one ✅ (2026-11-23).** A suggestion of several candidates may be confirmed as one of them alone.
Over the API, `entity` of `/confirm` (`_confirm_one(entity=)`: the target collapsed by `target_of_one`). In the
interface the Confirm button of a suggestion with several candidates now always opens the dialog (before, it
confirmed at once when there was nothing else to ask), which lists the candidates, each with its likelihood and
"Confirm as this one": the same in-form confirmation as Confirm, with the target collapsed to that one
(`confirming.ts` `confirmedAsOne`); the others ticked are given that one too, those of other documents by `/give`
with it as the target and the entity. Its URIs go to that one when the document is saved. Since the interface
confirms through the save, what it confirms is told not `direct`; `direct` comes only from the route.

**The text of the source ✅ (2026-11-23).** A suggestion of a class that keeps what the source wrote
(`IdentificationByToolchainFromText`, [shares-plan.md](shares-plan.md)) has it as `text` in what review lists and
gives (`Suggestion.text`, `null` for the others). The interface shows it, quoted (`review_suggestion_text`, the
quotation marks of each language), before the candidates wherever a suggestion is shown where it is (`SuggestionWhere`:
the list of identifications, the confirm dialog, the suggestions offered with a mention or another suggestion).

The two classes that keep the text are the library's (step 10.5a): `IdentificationFromText[T]` (`text: str`, which
a person may also make by hand in a form) and `IdentificationByToolchainFromText[T]` (`text: str`, `confirmed_as =
IdentificationFromText`). A confirmation by `/confirm` (`_confirm_one`) makes the class `confirmed_as` names
(`identify.confirmed_class`) and keeps every field the two classes have but those of the library's `NOT_KEPT`
(`type`, `id`, `identified_by`, `target`, `toolchain_version`, `uris`), so the text stays with the id. A confirmation
by a save keeps the class and the fields the save writes: the server enforces neither `confirmed_as` nor the text
(`note_if_confirmed` notes any class of identification that is not a suggestion written over a suggestion's node,
and `hooks.confirmed` is told the class written). The review form writes the `confirmed_as` class
(`confirming.ts`'s `confirmedPart`, with its own copy of `NOT_KEPT`), so a confirmation in the form keeps the text; a
script that saves a plain `Identification` over it drops it. In a form the
suggestion's `text` is hidden and shown, not to be changed, by the library's `SuggestionText`. The suggestion reads
as its text in the label of what holds it (`label_template="{text}"`, inherited by a project's subclass as the other options of a `Meta` are), so a head whose template names the field keeps
the name the source wrote until a person confirms who it is; confirmed, it reads as the person identified. What is
checked of the two classes at `initialise()` is in [shares-plan.md](shares-plan.md). Review's queries of suggestions
already read every class below `IdentificationByToolchain` by its own label (`_match_suggestions`, `has_a_label`);
the second class costs one or two milliseconds a page on Memgraph and about seven on Neo4j (12,000 suggestions,
measured 2026-11-23), and the queries stay as they were.

**Not mended: a mention replaced by a suggestion is no longer offered with its namesakes.** `similar` of an
unreconciled mention offers the other mentions of the same or a like label; a suggestion is offered only by a URI in
common or by the same candidates (`identify.similar`), never by its text. So once a toolchain's worker (step 10.5d of
[similarity-build-plan.md](similarity-build-plan.md)) has put a suggestion in the place of a mention, that place is
no longer among the like-named mentions offered when one of them is reconciled, nor are they offered with it. Said,
not mended (decided, 2026-11-23; row 21 of the challenger's reading of step 10.5, where offering suggestions "alike
by text" was the other way). A suggestion that keeps its URIs is still offered with the mentions of those URIs ("A
URI in common", above).

**URIs kept while there are several candidates (2026-11-11).** `uris` is a field of `Identification` (it was of
`IdentificationByToolchain` only; `pangloss_library` migration `0003_identification_uris`, which leaves the nodes that
have URIs as they are). A suggestion confirmed with more than one candidate has nobody to give its URIs to, so the
identification it becomes keeps them: `identify._confirm_one` (`several`) on the server, `confirmedPart` in the form.
With one candidate they go to the entity and the identification does not keep them, as before. `note_if_confirmed`
also notes any identification written with URIs, so a later save that leaves one candidate gives them to that
candidate (they stay on the identification too). The form shows them as links and does not ask for them
(`hide_on_forms`, the library's `SuggestionUris`, for any identification that has some). A confirmed identification
is not in the index of URIs (`PGUriClaim` is of tasks), so it is not offered when another part of its URI is done.

**Label tests after `UNWIND` on Memgraph (2026-11-11).** `WHERE i:A OR i:B` after `UNWIND $ids AS id MATCH (i {id:
id})` found one id of several where both labels have a label index (a migrated project): Memgraph plans the two
labels as a union of scans by label, and `id` is lost to the filter after it. Two things were wrong by it: the
suggestions read by id where a project has its own class of suggestion, and the claims made for several documents
in one batch (`Unreconciled OR IdentificationByToolchain`: one document's were made; a batch of one, the usual case,
was right, and `pangloss review index-uris` was never affected). The label tests of nodes already found are now
`graph.has_a_label` (a test of `labels(i)`). Measured on 733,000 nodes: wrong only after `UNWIND`; right when negated
(`not_of` in the migrations) and on a node reached along an edge (`wrapper` in the search). Tests:
`test_the_parts_of_several_documents_are_found_where_their_labels_are_indexed` (it makes the two indexes itself),
and the browser test `test_parts_that_name_one_uri_are_done_with_the_one_that_is_confirmed`.

and `pangloss review queue|status|publish-all` commands (`publish-all` for a project that adopts review late: it
marks the reviewable documents there as `published`).

## Since the review update (2026-11-10)

Design, decisions and what differs from the plan: [review-update-plan.md](review-update-plan.md). In short:

| Part | Where |
|---|---|
| `ReviewStatus.PUBLISHED` (`checked` still taken), migration `0002_review_status_published` | `status.py`, `pangloss_models.hooks.review_status_name` |
| Who a document is given to: head properties `review_assigned_to` / `_by` / `_at`, kept by an update | `meta.py` (`requested_assignment`), `service.assign`, `POST /api/review/{id}/assign`, `?assigned_to=` |
| `Unreconciled` (a document in the place of an entity) and `ReviewMeta(allow_unreconciled=True)`, `NoUnreconciled()` | `models.py`, `meta.py`; the core's `hooks.stand_ins` |
| The tasks that are parts of documents, read from the graph | `graph.py` (its own Cypher: `requires = {"cypher"}`) |
| Reconciling, similar mentions, the rule `reconcile_together`, the background work | `reconcile.py`; `/api/review/unreconciled…` |
| Confirming an `IdentificationByToolchain` (of `pangloss-library`, known by name) | `identify.py`; `/api/review/identifications…` |
| `GET /api/review/tasks/summary` | `reconcile.task_counts` |
| Interface: tabs and "Tasks of", `/review/reconciliations`, `/review/identifications`, the chip with a spanner, the form's row, the Confirm button | the module's `ReviewTabs`, `Reconciliations`, `Identifications`, `UnreconciledCard`, `UnreconciledEditor`, `ReconcilePanel`, `ConfirmDialog`, `SuggestionAction` |
| Other modules' links among the tabs (2026-12-17): the place `reviewTasks` (`places` of the manifest), drawn after the three tabs, each part in its own `Loading` and `Errored`, given no props; the core interface module fills it with **Merges** (`MergesReviewTask`: to `/merges`, with the count of open proposals) | `ReviewTabs` |

## Not in this package

The interface is the package's interface module ([review.md#the-interface-the-review-panel-and-the-queue-plan-of-2026-11-03-built](review.md#the-interface-the-review-panel-and-the-queue-plan-of-2026-11-03-built)); still not built there:
comments shown next to the parts they are about (they are in the panel, and a click shows the part). Email or other notices.

## Build order

0. ✅ Ids of nested documents. An update deletes the tree under the head and writes it again, but a nested
   document in the `Update` must carry its `id` (required), so a part sent back with its id **keeps it**; a new part
   needs an id from the client; a part left out is gone. A comment's `target_id` is therefore stable as long as
   the client sends parts back unchanged (the interface does). This turned up a defect: the update **replaced all
   properties of the head node**, which would have published an unpublished document when it was edited, and lost
   the review state. `KEPT_PROPERTIES` (`published`, `review_status`, `reviewed_by`, `reviewed_at`) in
   `build_update_query.py` are now kept; tested in `test_unpublished_live.py`.
1. ✅ Core: `published` in the read, list and search builders with `$see_unpublished`, the API dependency, and `test_unpublished_live.py`. (Not filtered, on purpose: autocomplete and entities, `validate_write`, deletion's "what refers to this", which must still count an unpublished document.)
2. ✅ The package (`packages/pangloss-review`): `ReviewMeta` (slot `_review_meta`), `service` (`get_state`, `set_status`, `add_comment`, `list_comments`, `resolve_comment`, `queue`), the Memgraph side (`databases/memgraph/review.py`, `*_in_db` in `exposed_functions`), tests in `pangloss-memgraph/tests/test_review_live.py`. Two differences from the plan above: a new document is made unpublished by a **new core hook, `hooks.new_head_properties`**, called by the create query (a listener to `after_write` runs after the commit, so the document would have been visible for a moment); and the hook is installed when `pangloss_review.meta` is imported, which a model that is marked has done, so it works even if the app is not in `INSTALLED_APPS`. A document of a class that became reviewable later has no status and counts as published and checked.
3. ✅ (done, with the meta change below) The API routes, the commands, the guide page, settings (`REVIEW_ALLOW_SELF_REVIEW`).

## Reading the state: in the `meta`, and the comments apart **(decided)**

`published` (default true) and `review_status` (`null` unless review keeps one) are in `meta` of a head view, read
by the same query as the document (`build_read_query`), so a page can show "unchecked" without another request.
They are read only: `Create` and `Update` have no review fields, the create hook sets the state, and an update keeps
it (`KEPT_PROPERTIES`). A document of a class that became reviewable later reads `reviewStatus: null`, though
`GET /api/review/{id}` says `checked`. Comments are not in the view: `GET /api/review/{id}` has them. The reference view carries them too (`meta.published`, `meta.reviewStatus`: the list, search and queue queries fill them in), and a list can be filtered by them: `?published=` and `?review_status=` on `GET /api/<Model>`, `published=` and `review_status=` on `Model.list(...)`, in the SDK and the type stubs. The filter is applied to the head document after the visibility test, so a request that is not logged in finds no unpublished document whatever it asks. Structured search can too: `published` and `review_status` are conditions of a head document's `where` (see [structured search](structured-search.md#published-and-reviewed-built-with-pangloss-review)).
Tests: the parts that need no database are in `packages/pangloss-review/tests`; the rest, including the `pangloss review` commands run through their own event loop (`test_review_cli_live.py`), are in `pangloss-memgraph/tests` (`test_review_live.py`, `test_unpublished_live.py`).
**Writing with a status (decided later):** for data made outside the system and known to be right, `save(published=True)` (= `published`) or `save(review_status=...)` on a Create or Update of the SDK, and the same in the in-process database module. Over HTTP it is `?review_status=` on the `POST`/`PUT` (an ASGI middleware of the review package, `api.RequestedStatus`, so the model routes are unchanged; it reads the parameter, and `?review_assigned_to=`, only on a model's create and update, `POST /api/NAME`, `POST /api/NAME/with-companions`, `POST /api/create-heads` (since 2026-12-16) and `PUT /api/NAME/{id}`, and passes every other request on untouched, so on another app's route the parameter is one the route does not have, a 422; until 2026-12-09 it read them on every `POST` and `PUT` under `/api/`), in the core a ContextVar `hooks.requested_review_status`; `hooks.new_head_properties` (create) and the new `hooks.updated_head_properties` (update, applied after the kept properties in `build_update_query`) are what the package answers with. Ignored for classes that are not reviewed; refused with `REVIEW_ALLOW_SELF_REVIEW` false.
**And in the document itself (decided later):** `Create` and `Update` of every Document have an optional `review_status` (`unchecked`, `errors_found`, `published`, and `checked` as its old name; `reviewStatus` in JSON), for a load in which each item has its own. It is a field of the base classes (`_DocumentCreateBase`, `_DocumentUpdateBase` and their DB forms), not stored as a field: the builders pass it to the same hooks (`hooks.requesting_review_status`), so the review package writes `published`, `reviewed_by`, `reviewed_at` as for any other way of asking, and what the document says wins over what the call says. Without review, or for a class it does not review, it is ignored. This makes it a reserved word in a way it already was (`RESERVED_PROPERTIES`). A `bulk-load` record is the fields of a `Create`, so a line can say `"review_status": "checked"`; a line that does not gets the default (`unchecked` for a reviewed class).
`publish-all` was dropped from the plan: a document with no status counts as published already.

## The interface: the review panel and the queue (plan of 2026-11-03, built)

**Status: built and tested 2026-11-03** (what differs from the plan is in "As built" at the end). The review package ([review.md](review.md)) has its API; this is
its interface: a button in the console of a reviewed document, and a panel that slides out from the right with the
status and the comments, kept up to date while the page is open.

### Decisions (the user's, 2026-11-03)

| Question | Decided |
|---|---|
| Where it lives | **An interface module of `pangloss_review`** (`pangloss_review/interface/`), with a new general extension point in core: **`consoleActions`** in a module's manifest. A project without the package sees nothing. |
| How the page hears of changes | **`live()`** (a Solid 2 server function that yields snapshots). Its generator runs on the interface's Node server, asks `GET /api/review/{id}` every few seconds with the reader's cookies, and yields only when the answer changed. No change to the Python side. |
| Which pages | **The item page and the edit page.** Review has its own API, so on the edit page it is independent of saving. |
| How much of the comments | **A conversation, a box to add one, resolve on each, and "show resolved".** A comment about a nested part shows the part's label as a tag; choosing a part is not in this build. |

### Core: `consoleActions`

A module's manifest may name components for the console of an item:

```ts
defineModule({
  name: "pangloss_review",
  components: {},
  consoleActions: { Review: () => import("./components/ReviewAction") },
});
```

Each is rendered (lazily, in a `Loading` of its own) at the right of the console of every item page and every edit
page of an existing item, before the page's own buttons, with `ConsoleActionProps`:

```ts
interface ConsoleActionProps {
  type: string;            // the item's own type
  id: string;
  model: ModelDefinition;  // its definition
  page: "item" | "edit";
}
```

It decides itself whether to show anything (review shows nothing for an entity, a class that is not reviewed, or a
reader who is not logged in). The `Console` gets the item as a new prop, `item?: { type; id }`, and `page`; the item
page passes them, and so does `ItemForm` when it edits an existing item. The manifest reader and `Manifest` in Python
learn the key (`console_actions`), so `pangloss interface check` lists them.

### The status button of a list ✅

The console of a list of documents has, for someone logged in, a button that goes round which the list shows by
status: any; errors found; published; and round again (`listFilters: { Status }`, `ListStatusFilter`; its flag is the
status's, a dashed outline for any, and its label says which is on). It sets `?review_status=` in the address, which
the list page sends as the list's parameter of that name; while the search form is in use it goes in the body of
`POST /api/search`, which takes `review_status` as the list does (`Model.search(review_status=...)`). `unchecked` is
not one it goes round: the page of tasks (`/review`) is where what is unchecked is worked through. A list of entities
has no such button.

### The flag in lists ✅

A list's row shows the review status at its right (`resultMarks: { StatusFlag }`, `ListStatusFlag`): from
`meta.reviewStatus`, which the list already sends, so no request of its own. An item inside a reviewed document has its
head's status. Someone not logged in sees none, as with the rest of review, and is only ever shown what is checked. A
document of a reviewed class written before the class was marked has no stored status, so no flag, though its item page
counts it as checked if it is published.

### The review module

```
pangloss_review/interface/
  package.json  tsconfig.json  vitest.config.ts  README.md
  src/index.ts                     the manifest
  src/api.ts                       types of the review API, and its calls (status, comment, resolve)
  src/feed.ts                      reviewFeed: live(async function* (id) { "use server"; ... })
  src/state.ts                     createReview(id): the store over the feed, and the actions (optimistic)
  src/components/ReviewAction.tsx  the console button (flag + count) and the panel
  src/components/ReviewPanel.tsx   status buttons, the conversation, the comment box
  src/**/*.test.ts(x)
```

#### The feed (server function)

```ts
export const reviewFeed = live(async function* (id: string) {
  "use server";
  // the API on the server (PANGLOSS_API_URL), with the cookies of the request that opened the stream
  // GET /api/review/{id}?resolved=true; yield { reviewable: false } and stop on a 404 (or 401);
  // otherwise yield the detail when it differs from the last one, and wait PANGLOSS_REVIEW_POLL_MS (3000)
  // until the request is aborted (the page closed it)
});
```

All comments are fetched (resolved too), so that "show resolved" is a filter and does not open a new connection.
The interval is `PANGLOSS_REVIEW_POLL_MS` on the interface's server (default 3000 ms). A later improvement, if many
people have pages open: `broadcast()` to share one poller between the readers of a document, or a change feed in
the API.

The console is a portal, which the server does not render, so the feed is only ever opened by the browser (one
connection for each item page, in `ReviewAction`, which passes the state down to the panel).

#### State and writes

`createReview(id)` is a `createOptimisticStore` over the feed (the pattern in Solid's docs for live
acknowledgements). Writes are `action`s that go to the review API directly (`POST /api/review/...` with `useApi()`):

- **Comment**: the comment is shown at once (an optimistic row, marked as being sent), the POST is made, and the
  action waits (`until`) for the feed to bring the comment back, with a timeout; a timeout is not an error (the
  next poll brings it).
- **Status**: the same, for the status; a refusal (403: `REVIEW_ALLOW_SELF_REVIEW` false and the reader made the
  document) reverts it and is shown in a red toast with the API's message.
- **Resolve**: the same, for the comment's `resolved`.

#### The button

A `ConsoleButton` with a flag icon, coloured by status (unchecked: slate outline; errors found: a red flag;
checked: a green flag), and a small badge with the number of open comments when there are any. Its label (tooltip,
screen reader) says the status and the count. It toggles the panel (`pressed`).

#### The panel

Fixed on the right, below the console bar, the height of the window, sliding in (`translate-x`) when the button is
pressed; Escape and a close button shut it. From the top:

1. The status: three buttons (Unchecked, Errors found, Published; "Checked" until 2026-11-10), the current one pressed; who reviewed it and
   when. Pressing another changes it at once (its own API: nothing to do with Save).
2. The conversation: the comments, oldest first; the reader's own on the right, others' on the left (name, time,
   text, the part's label as a tag if it is about one, resolve). Resolved ones are hidden unless "show resolved"
   is on, and then shown faded. It scrolls to the newest as one arrives.
3. A box to write a comment, and Send (⌘/Ctrl+Enter sends).

### Tests

- **Core (vitest)**: `Console` renders the module actions of an item, with the props, before its own buttons, and
  none without an item; `ItemForm` passes the item when editing.
- **Python**: the manifest reader and `Manifest` keep `consoleActions` (`test_interface_modules.py`).
- **The module (vitest, in a built project)**: the button's colour/label/badge per status, nothing for a class
  that is not reviewed, the panel's conversation alignment, resolved filter, optimistic comment and status, the
  error toast; the state functions (merging, filtering).
- **e2e (Playwright)**: the e2e project gets `pangloss_review` and a reviewed `Statement`: the button and badge,
  changing the status (and the list's published state with it), adding a comment, resolving; **a comment added
  through the API by another user appears in the open panel without a reload** (the live feed); and the module's
  own vitest run in the built project. The dev-mode test opens the panel too.

### Third change (2026-11-03): references inline, documents only

**Decided by the user:** a reference to a part stays where it is written, not in an "About: …" chip over the box; the
text holds just `#<id>`, shown as a chip where the comment is read; and only documents can be referred to, reified
relations that are documents (`ReifiedRelationDocument`) included.

- Choosing in the `#` list replaces the `#words` with `#<id> ` (`withReference`); the box shows the raw id until it is
  sent. A comment may refer to several parts. A finished `#<id>` is not taken for a `#` being typed.
- Read, each `#<uuid>` in a comment's text is a chip in its place (`CommentText`, `PartChip`: the type, tinted as a
  document, and the label, shortened; a click shows the part on the page). A part no longer in the document is struck
  through, "(no longer there)". Before the parts are read, a chip shows the label the server kept (for the `targetId`)
  or the start of the id.
- The API still keeps one part per comment: the interface sends the **first** reference as `targetId`, so the server
  keeps its label at the time. A comment made through the API with a `targetId` and no reference in its text has the
  chip first.
- The parts offered (`partsOf`) are only nodes whose model is a **Document** or a **ReifiedRelationDocument** (any depth,
  through plain reified relations, conjunctions and spaces, which are not offered themselves). A chip is tinted by its
  part's kind. While the parts are still being read, Enter in the open list waits rather than making a new line.
- The chip over the box, and its strings `review_about` and `review_part_clear`, are gone; the button is "Refer to a
  part…".

### Not in the first build (built after it, below)

Choosing a part to comment on, highlighting it; a review queue page. (Notices by email are not planned here.)

### Second build (2026-11-03): comments on a part, the queue, self-review in the browser

**Decisions (the user's).** A part is chosen by typing `#` in the comment box (the user's idea; a dropdown was the
fallback): a list of the document's parts appears, type and label shortened. The queue is a page, `/review`, linked
from the navigation bar, read when it is shown (not live: going back and forth reads it again).

- **`#` in the box.** At the start or after a space, `#` opens a list over the box of the parts of the document: every
  node with an id inside it that is not an entity, an embedded value or what refers to it from elsewhere (`partsOf`, from
  the document as saved, read when the panel is first opened). Words typed after it filter (by label and type name, in
  any language; spaces allowed while something still matches, so the list closes once the text has moved on). ↑/↓ and
  Enter or Tab (or a click) choose; the `#words` are taken out of the text and the part becomes a chip, "About: Report
  section · Costs", with ✕. A comment is about one part (the API's `targetId`), so a second `#` replaces the chip:
  an inline token in a plain textarea could not be styled, and would suggest several. Escape closes the list and not the
  panel. A button beside Send ("About a part…", now "Refer to a part…") puts a `#` at the caret, for those who do not
  know it. (Superseded by the third change above: the reference is now inline.)
- **The part on the page.** The view page's nested blocks are now marked `data-item-id` as the form's are
  (`ItemContents`); choosing a part, or clicking a comment's "About: …", scrolls to it and lights it up. A comment about
  a part that is no longer in the document is struck through, "(no longer there)".
- **The queue** (`ReviewQueue`, the module's route `/review`; `pangloss_review/interface_config.py` adds the link
  "Review", for someone logged in). Status tabs (Unchecked first), a filter by type (the reviewed classes: a new route,
  `GET /api/review/types`), a table (status flag, type, label linking to the document, who made it, when it changed, who
  reviewed it, open comments), the oldest change first, 25 to a page with Previous / Next. Status, type and page are in
  the address. Needs a login (the login dialog otherwise).
- **Self-review in the browser.** The e2e project now has `REVIEW_ALLOW_SELF_REVIEW = False`; its reports are made by a
  third user, `ann`, and a test checks that checking one's own report is refused, undone and said in a red toast.

Tests: Vitest `parts.test.ts`, `Composer.test.tsx`, more in `ReviewPanel.test.tsx` (44 in the module), core
`ItemContents.test.tsx` (the marks); Python `test_meta_and_status.py` (the types, the nav link); e2e `test_review.py`
(15) and the dev-build test (the `#` list and the queue).

### As built (2026-11-03)

- **Modules' server functions had to be compiled.** The Solid plugin compiles `"use server"` only in `src/**` of the Vite root, so
  `vite.config.ts` now adds `../modules/*/src` and the `--link` roots to `serverFunctions.filter`. Without it `live()` gets a plain
  function and throws "live expects a server function reference".
- **The feed is opened with `invoke(reviewFeed, { signal }, id)`**, and `createReview` aborts it when its owner goes, or before a
  re-run: a generator waiting in `for await` for the next snapshot cannot be stopped from outside, so without the signal the stream
  (and the poll on the server) would stay open until the next change.
- **The poll is its own function** (`poll.ts`: `pollReview`), so it is unit-tested without a server; `feed.ts` only adds the request's
  cookies, the API's address and the interval.
- **A 401 later in the stream is thrown** (the access cookie ran out while the page was open). A 401 on the first ask is "no review".
  *Corrected 2026-11-10:* `live()` does not reconnect after an error the feed's server throws: it passes it to the reader, so the
  review button failed after half an hour on a page and nothing more came (found by the first browser test of it,
  `e2e/test_changed_project.py`). `createFeedReader` (core) now does it, for every feed: on a 401 it asks for a new access cookie
  (`POST /users/session/refresh`) and opens the feed again; refused again at once, the reader is logged out and the error is passed on.
  (`onstatus` still asks for a new cookie when a connection drops and comes back by itself.)
- **The username is read once in a memo** in `ReviewAction`: a prop is a getter, and reading the session in it from inside an action
  (no owner there) failed.
- **Errors**: a console action that fails is logged in the browser's console by `Console`; a refused write is logged and shown in a red
  toast with the API's message.
- **The e2e proxy streams** a response without a `Content-Length` (it used to read the whole of it first, so a live stream never
  arrived), and the e2e project polls every 300 ms (`PANGLOSS_REVIEW_POLL_MS`).

Tests: Vitest in the module (`poll.test.ts`, `state.test.ts`, `ReviewPanel.test.tsx`, `ReviewAction.test.tsx`: 29), in core
(`ConsoleActions.test.tsx`), Python (`test_interface_modules.py`), e2e (`test_review.py`: 8, and `test_dev_mode.py::test_the_review_panel`).

## Notices (2026-11-18)

`pangloss_models.hooks.give_notice(tx, Notice(head_id, head_type, kind, text, target_id, target_label, clears, user))`
is what an installed app says of a document that a person should look at, in the transaction it comes from (the core
gives `derivation_lost` and `derivation_changed` of a document that cites through a derivation; `pangloss-derived`
gives `converted`). `pangloss_review/notices.py` listens (`hooks.notices`): for a document of a reviewed class it
writes an **open comment** with the `kind` (`Comment.kind`; a comment a person writes has none), by the user who did
it or by `pangloss`, about the part if one is named. Nothing for a class that is not reviewed.

- One notice of a kind about a part is one comment: its id is worked out (a UUID5), so a transaction run again
  writes it once, and a notice given again after it was resolved opens the same comment.
- `clears` resolves the open notices of those kinds about the same part (a lost derivation that is back; a mark the
  author took off).
- The status is not touched: a published document stays published (D15).
- `GET /api/review/queue?commented=true` (`service.queue(commented=True)`): only the documents with a comment that
  is not resolved, in the statuses asked for. On the Review page it is the choice **Show: With open comments**
  (`?commented=true`). There is no tab or count of its own for notices.

Conformance: `test_review_live.py::test_a_notice_is_an_open_comment_that_the_queue_can_be_asked_for`,
`test_citations_basis.py` (the two tests of notices); with derived documents: `pangloss-derived/tests/live/test_derived_with_packages_live.py`.

## A document whose class is changed in place (2026-11-18)

`changing_class_from` (a document of a derived class made a person's own; any document, from Python) keeps `published`
and the review properties. `meta.class_changed` (`hooks.in_write`) puts them right in the same write where the two
classes differ: into a class that is not reviewed, the document is published and its review state removed (its
review would be refused, and it would wait in the queue for ever); into a reviewed class from one that is not, it
gets `published` or `unchecked` by whether it is published. Conformance: `test_published_without_review.py`.
