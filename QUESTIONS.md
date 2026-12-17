# Questions to answer

Open questions from the work through `TODO.md` (branch `work-through-todos`, 2026-12-15). Tick one box per
question; the first option is the one recommended. Add a note under a question if none of the options fits.
Each answer is built, or recorded in `TODO.md`, in the next round.

## 1. Creator and times on an entity reference inside a document's read

An entity's `ReferenceView` now has `meta`. In lists, searches, saves, incoming relations and "Similar" it is
complete. Inside the read of a document (or of an entity) it has no creator and no times, because those are on
separate nodes (`PGCreation`, `PGUpdate`) and reading them is one more read per referenced entity. Not measured.

- [X] **Leave it (recommended).** The reference carries the shape with `is_head_node` true and nothing else;
  no page shows who made a referenced entity. Recorded in `implementation_docs/models.md`.
- [ ] Measure the cost on the 640,000-node database first, then decide.
- [ ] Read them always, whatever the cost.

## 2. A document's reference `meta` disagrees with itself between places

Found while building question 1, all older than it:

- `save()` and structured search say `is_head_node` false for a head document;
- `head_node_id` is null for a head in lists, but its own id in incoming relations;
- incoming relations give no `published` or `review_status`;
- `created_when` defaults to "now" when nothing was read, so it differs from one read to the next.

- [X] **Make every place give the same (recommended):** `is_head_node` true for a head, `head_node_id` null for
  a head, `published` and `review_status` in incoming relations, `created_when` null when not read. With
  conformance tests.
- [ ] Mend only the "now" default, which is plainly false; record the rest.
- [ ] Record all four in `TODO.md` and leave them.

## 3. `meta` on the two reference views that still have none

A `ReifiedRelationDocument`'s `ReferenceView`, and what refers to an entity through a wrapper.

- [X] **Leave them (recommended).** Nothing reads it there; record in `TODO.md`.
- [ ] Give both the same `meta`.

## 4. The page greyed after a logout and after a save, not only a login

The mend for the login hold greys `main` and sets `aria-busy` whenever the session is read again. A logout and
a save read it again too, so the page is briefly greyed there as well.

- [X] **Keep it (recommended).** It is the rule already followed elsewhere: a read made again shows that it is.
- [ ] After a login and logout only; a save does not grey the page.
- [ ] After a login only.

## 5. A judgement's `fields` when a client names the wrong class in the same batch

In a bulk create, a judgement's `fields` are now checked against the class each citation names, since the
statements are not stored yet. The server does not check that the named class is the statement's real class, so
a wrong `target_type` gets the fields checked against the wrong class. Closing it needs the batch visible to the
check, or a check inside the write (`hooks.in_write`): a change in core or `pangloss-cypher`.

- [X] **Check it inside the write (recommended):** a general check in `pangloss-cypher` that a citation's
  `target_type` is the real class of what is cited, for every citation and not only compare's. A wrong type is
  refused.
- [ ] Leave it and record it: only a client that sends a wrong type is affected, and only in a batch.

## 6. The far-description warning in the criteria dialog

The preview's answer now says `reach` (local or far), `anchored` and `maxCandidates`. The dialog shows none of
it.

- [X] **Show it (recommended):** a warning in the dialog when the criteria are far and not anchored, and
  "more than N" worded with the cap when too broad. With a browser test.
- [ ] Leave the dialog as it is; the answer is enough for now.

## 7. Zotero reads the item for classes that cannot be linked

To stop the sequential reads, the Zotero action now reads the classes and the item together. A logged-in reader
therefore reads the item on pages of classes that are not link targets, where no button is shown.

- [X] **Say in the manifest which classes are targets (recommended),** so the action is not loaded at all for
  other classes and neither read is made there. Needs the targets in the export or the manifest.
- [ ] Keep it as built: one read more per page for logged-in readers.
- [ ] Go back to classes first, then the item (the warning returns).

## 8. The `[STRICT_READ_UNTRACKED]` warning from `LiteralEditor`

It could not be reproduced: the line number in `TODO.md` is where the component was created, not where the read
was, and the list on the demo's `Source` form has been hidden since. One candidate is known (an event handler
that reads a prop, `onBeforeInput`).

- [X] **Mend the one candidate and close the item (recommended);** open it again if the warning is seen.
- [ ] Keep it open until someone sees it on the development server.
- [ ] Close it as not reproducible, changing nothing.

## 9. Modules' parts of the navigation bar and the filter box

The bar has a new `nav` slot for modules (criteria's "Descriptions out of date"). Its parts are not matched by
the bar's filter box and not reached by its arrow keys.

- [X] **Include them (recommended):** a part gives its label, the filter matches it, the arrow keys reach it.
- [ ] Leave them out: they are notices, not places to go.

## 10. `pangloss record-edge-models`: the builder's choices

Built as a core command for both backends. It refuses while migrations are pending (no sibling command does),
takes `migrate`'s lock, and when the migrations do not make the models as they are it says so and goes on.

- [X] **Keep all three (recommended).**
- [ ] Do not refuse on pending migrations; warn only.
- [ ] Other (say what):

## 11. An app's first migration after the backend's: by a rule, not in the file

Decided as "depends on the backend's `0001_initial`". A file cannot name a backend (it would fail on the other
one), so it is built as an ordering rule: the backend's migrations package says `BACKEND = True` and its first
migration comes before every other app's first.

- [X] **Accept the rule (recommended).** No shipped migration is edited; the same files run on either backend.
- [ ] Other (say what):

## 12. A warning for an undeclared setting in the environment

Built for `.env` (an undeclared name is left out with a warning that names it, never its value). Not built for
the process environment: add-ons read their settings by `getattr` and declare no names, so there is no list to
check against.

- [X] **Apps declare their setting names (recommended):** an app lists them (name, type, default) in one place,
  the settings object checks them at start, and an environment variable that looks like a Pangloss setting and
  is declared by no one gets the warning. Also gives `pangloss check` and the docs a list of every setting.
- [ ] Leave the environment unchecked; `.env` is where the mistakes are made.

## 13. `save()` says `published: true` for a class under review

Found while building question 2. Every other place now gives the head's `published` and `review_status`;
`save()` still answers `true` and null, so a create of a reviewed class says published while the next list says
unpublished and unchecked. An update's `save()` also gives no `uploaded_by`. Mending it means reading the head's
state back after the write.

- [X] **Mend it (recommended):** `save()` gives what the write stored (`published`, `review_status`,
  `uploaded_by`), with conformance tests. A save should not contradict the next read.
- [ ] Leave it and record it.

## 14. An unknown option in a model's `Meta` is accepted silently

Found during the rename to `create_on_reference`. `Entity.Meta(bogus_option=True)` raises nothing (pydantic's
default, extra keys ignored), which is against "fail early and loudly"; a misspelt option does nothing and says
nothing. For the rename, only the old name `create_inline` is refused, by a validator of its own.

- [X] **Refuse every unknown option (recommended):** `extra="forbid"` on the base of every meta class, core and
  add-ons, the error naming the class and the option; the validator for `create_inline` then goes.
- [ ] Keep it as it is: only `create_inline` is refused.

## 15. A change of `create_on_reference` and the migration planner

`implementation_docs/migrations.md` says a change of this option is detected ("meta differs"). The planner does
not list it among the options it compares, so a change plans nothing. Nothing stored depends on it.

- [X] **Correct the doc (recommended):** the option is not data, so it is no migration, like the interface
  settings.
- [ ] Make the planner detect it.

## 16. An add-on's range check quotes the value it refuses

Found while building question 12. A wrong *type* of a declared setting is refused without the value. The
add-ons' own range checks (about 35, in compare, fastrp, names, network, reconcile, vectors, dates-vectors) still
say "…, not 0.5" or "…, not ['Note', 3]". None of these settings is a secret (they are numbers, weights and
class names), and the value helps; but it is against the rule that an error about a setting never shows its
value.

- [X] **Keep the value in these (recommended):** the rule is for what may be a secret. A declaration gains
  `secret=True` (`ZOTERO_API_KEY`, `AUTHJWT_SECRET_KEY`, …), and a test fails for any error or warning that
  quotes the value of a setting so marked, or of an undeclared name.
- [ ] No error about any setting shows a value: reword all of them.

## 17. A warning for `DATABASE_URL` or `DB_HOST` set for something else

Found while building question 12. An undeclared environment variable gets the warning when it begins as a
declared setting does up to the first underscore. The core declares settings beginning `DATABASE_` and `DB_`, so
a variable such as `DATABASE_URL`, set on the machine for another program, gets a warning (never an error).

- [X] **Leave it (recommended):** it is a warning, it names the nearest setting, and a misspelt database setting
  is the mistake most worth catching.
- [ ] Leave the `DATABASE_` and `DB_` families out of the check.
- [ ] Warn only for a name within a small edit distance of a declared one, whatever its family.

## 18. A citation that names a parent class of what it cites

Built with question 5. A citation whose `target_type` is a parent class of the cited document's class is
accepted, and the real class is stored, because references to entities do the same. A class that is neither is
refused. (A history restore is exempt: it writes what an earlier write accepted, and records the class as it is
now.)

- [X] **Keep it (recommended):** the same rule as for every other reference.
- [ ] Refuse anything but the real class.

## 19. A client chooses the ids of heads in `POST /api/create-heads`

Built 2026-12-16 so that an SDK script can write several heads at once, all or none. A later head can name an
earlier one only if it knows its id, and a `Create` has no `id`, so each item may carry an `id` beside it, which
becomes its head's id (as a Python caller already does with a `CreateDB`). An id in use is a 409; an id given
twice is a 422. A login is needed, as for any create.

- [ ] **Keep it (recommended):** it is what `create_with_id` and the Python API already allow, and the write
  refuses an id in use.
- [ ] No ids from the client: items name each other by their place in the list (`{"item": 0}`), and the server
  gives the ids.
- [X] Ids from the client only for an admin.

## 20. A unique constraint on `PGJudgedStatements(expectation)`

The node fastrp keeps for each expectation now has an index (a migration of `pangloss_fastrp`). Reconcile's
like nodes have a unique constraint too, which would stop two writes at once making two.

- [X] **Add the constraint (recommended),** in the same first migration, before anyone has applied it.
- [ ] The index only.

## 21. Companions of a document made in a dialog

`TODO.md` has "companions of a document made in a dialog, not only of an entity". It is not a small addition:
companions are declared on `Entity.Meta(companions=...)` only, and a companion names its entity by a relation. A
document can be named from outside only by a citation, so a companion of a document would have to cite it
(a `Cites[...]` slot in place of `entity_field`), with `Document.Meta(companions=)`, its checks, export and route.

- [X] **Park it (recommended):** no project has asked for it; what belongs with a new document is usually
  contained in it. The item stays in `TODO.md` marked as waiting for a need.
- [ ] Build it: `Document.Meta(companions=)`, the companion cites the new document.
- [ ] Drop the item.

## 22. Two datetimes that are the same instant at different offsets

Found 2026-12-17. A datetime with a zone is stored with its offset. In a search, on both databases, `03:00+02:00`
and `01:00Z` are the same instant but are not equal, and an order by such a field goes by the written time, not
the instant.

- [X] **Store every aware datetime in UTC, and keep its offset beside it (recommended):** searches and orders
  go by the instant, and a read gives back the offset it was written with. One more property per aware
  datetime; a migration for projects with such fields (the demo can be reset).
- [ ] Store in UTC and drop the offset: simplest, but a read no longer says what offset was written.
- [ ] Leave it: documented as it is.

## 23. A second save of a document just saved sometimes waits a second (review's URIs)

Measured 2026-12-17 on Memgraph: an update made right after a create takes about a second in roughly 4% of tries
(15 to 30 ms otherwise). `pangloss-review`'s drain of URIs and the save both write the head's pending mark; when
the drain commits while the save's transaction is open, the save loses and is retried. A drain that only
completes the mark at its end made no real difference.

- [X] **Leave it (recommended):** a second is paid rarely, nothing is lost, and both mends touch every save.
- [ ] The save writes its mark first thing in its transaction, so the drain loses instead: a change to the core
  write path, about one more write per save.
- [ ] One mark node per write, not per head: a change of the design of pending marks.

## 24. The search form's edge menu and the classes below an edge model

Built 2026-12-17 as `TODO.md` asked: under "On the relation itself" the menu now offers each edge model on the way
and the classes below it. But a write refuses a value of a class below the edge model a field declares
(`refuse_edge_models_below`), so on such a field a search by a class below can find nothing.

- [X] **Take the classes below out again (recommended):** the menu lists only what can be stored; the earlier
  doc said this was right.
- [ ] Keep them: harmless, and right if a field of a parent class is ever searched across subclasses that
  declare narrower edge models.

## 25. "Cite…" from the page of the document to be cited

Not built: it needs a choice. Today a citation is made from the citing document's form, by finding the document.

- [X] **A "Cite" action that puts a citation on the clipboard (recommended):** on a document's page and its
  parts; pasted into a `Cites` field of a form. As `entity-identity.md` planned; the clipboard bar must show on
  item pages and a paste must check the class against the field.
- [ ] The citation picker offers recently viewed documents first: smaller, no clipboard work.
- [ ] Leave it.

## 26. Removing a cited part in the form

Built 2026-12-17: a part that something cites has a lock in the form; a change to it asks first ("Save anyway");
its remove and cut buttons are off for everyone. An admin can still remove it over the API.

- [X] **Keep it so (recommended):** nothing cited is lost from a form by a slip.
- [ ] Leave remove on for admins in the form, through the existing "Remove anyway" dialog.

## 27. A list that mixes datetimes with and without a zone

Found 2026-12-17, older than the change of question 22: Memgraph stores such a list, Neo4j refuses it with a
database error.

- [X] **Refuse it at validation on both (recommended):** a typed error naming the field; the two backends agree.
- [ ] Leave it.

## 28. On Neo4j, a change of enum values inside a list of annotated values

Neo4j keeps a list of annotated values (and of `TypedDict`s) as JSON text. A migration that changes an enum's
values inside one is now refused there (`PanglossMigrationNotSupported`; before, it ran, changed nothing, and the
next read failed). Memgraph rewrites each item.

- [ ] **Leave it refused until a project needs it (recommended).**
- [X] Build the rewrite for Neo4j (in Python, a page at a time, as `AlterAnnotatedValue` does).

## 29. A migration that removes a class while a merge of it stands

Built 2026-12-17: such a migration is refused, with the merges listed; the way on is to undo each merge. There is
no way to force it, and no "finish a merge" (close it and give up its undo). (A migration that removes a *cited*
class is refused too, unless `pangloss migrate --acknowledge-citations` is given.)

- [X] **Leave it (recommended):** build "finish a merge" when a project needs it, not a flag.
- [ ] Build "finish a merge" now.
- [ ] A flag to force the migration past standing merges.

## 30. Turning on CI

Written 2026-12-17, never run: a GitHub Actions workflow that runs what `./run_tests.sh` runs, in five jobs
(checks; tests without a database; Memgraph; Neo4j; the browser tests). It is committed as
`.github/workflows/tests.yml.disabled`, a name GitHub does not run, because a push of the real name starts it
on every push and uses the account's Actions minutes (a whole run is about 40 minutes of machine time, on
several machines).

- [ ] **Turn it on for pushes to `main` and for pull requests only (recommended):** not for every push to a
  working branch. I rename the file and set the triggers; its first run needs watching (the doc says what to
  check: above all that the database tests ran and were not skipped for lack of Docker).
- [ ] Turn it on for every push.
- [ ] Leave it off for now.

## 31. A project that replaces a library component everywhere

`interface.md` had "a project's overrides folder" as an open decision. Today a project can give its own
component per model (`InterfaceMeta`'s `list_page`, `item_page`, `view_card`, `edit_card`), its own pages and
its own module; what it cannot do is replace a library component (say, the chip) everywhere.

- [ ] **Through a module's manifest (recommended):** a module gives `components: {...}`, taken by the
  component map as the interface starts and checked by `pangloss interface check`. No new mechanism: a
  project's own module already exists.
- [ ] An overrides folder in the project, as first planned.
- [ ] Neither: no project has asked.

## 32. What the generated models do that the docs did not say

Writing down what the generated models promise (`implementation_docs/generated-models.md`, "What is promised")
found nine inconsistencies, all recorded there, none changed. One looks like a fault:

**A declared `= []` on a list of relations is dropped**: `friends: list[Person] = []` is still required in
`Create`, while a list of literals keeps its default, and `relations.md` says a declared default is carried.

- [ ] **Mend that one, leave the rest recorded (recommended):** the others are names of internal classes or
  differences between kinds that nothing depends on (an entity's `View` has no `meta`; `Where` for every kind
  but `Order` only for documents and entities; and so on).
- [ ] Mend it, and also give `Entity.View` and a reified relation document's `ReferenceView` their `meta`.
- [ ] Leave all as recorded.

## 33. A long word in a label is never found on Memgraph

Memgraph's text index keeps no word of 40 bytes or more (still so in 3.15.0). A search for such a word is no
longer an error (the search word is cut), but a label word that long cannot be found there at all; Neo4j finds
it. The limit is in bytes, so by that reading a word in Greek or Cyrillic letters (two bytes each) would be
lost from about 20 letters: that has not been measured.

- [ ] **Measure first, then cut long words as they are stored (recommended):** I try a 20-letter Greek word
  on the test database; if it is lost, Memgraph's `label_folded` is written with each word cut below 40 bytes
  at a letter, search words are cut the same way, and a migration writes the stored labels again. About 20
  lines, a migration and a conformance test.
- [ ] Leave it, documented: words that long are rare in Latin script.

## Decided today, here for the record

- **Julian and Gregorian date families:** opt-in. A project turns a family on and the family ships its own
  migration; a project that does not sees no change. Being built.
- **A subclass edge model's value:** refused at the write. Being built.
- **No CSRF token; a merged entity's RDF URI stays a 303.** Recorded in the docs.
