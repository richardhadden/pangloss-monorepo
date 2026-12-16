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

- [ ] **Check it inside the write (recommended):** a general check in `pangloss-cypher` that a citation's
  `target_type` is the real class of what is cited, for every citation and not only compare's. A wrong type is
  refused.
- [ ] Leave it and record it: only a client that sends a wrong type is affected, and only in a batch.

## 6. The far-description warning in the criteria dialog

The preview's answer now says `reach` (local or far), `anchored` and `maxCandidates`. The dialog shows none of
it.

- [ ] **Show it (recommended):** a warning in the dialog when the criteria are far and not anchored, and
  "more than N" worded with the cap when too broad. With a browser test.
- [ ] Leave the dialog as it is; the answer is enough for now.

## 7. Zotero reads the item for classes that cannot be linked

To stop the sequential reads, the Zotero action now reads the classes and the item together. A logged-in reader
therefore reads the item on pages of classes that are not link targets, where no button is shown.

- [ ] **Say in the manifest which classes are targets (recommended),** so the action is not loaded at all for
  other classes and neither read is made there. Needs the targets in the export or the manifest.
- [ ] Keep it as built: one read more per page for logged-in readers.
- [ ] Go back to classes first, then the item (the warning returns).

## 8. The `[STRICT_READ_UNTRACKED]` warning from `LiteralEditor`

It could not be reproduced: the line number in `TODO.md` is where the component was created, not where the read
was, and the list on the demo's `Source` form has been hidden since. One candidate is known (an event handler
that reads a prop, `onBeforeInput`).

- [ ] **Mend the one candidate and close the item (recommended);** open it again if the warning is seen.
- [ ] Keep it open until someone sees it on the development server.
- [ ] Close it as not reproducible, changing nothing.

## 9. Modules' parts of the navigation bar and the filter box

The bar has a new `nav` slot for modules (criteria's "Descriptions out of date"). Its parts are not matched by
the bar's filter box and not reached by its arrow keys.

- [ ] **Include them (recommended):** a part gives its label, the filter matches it, the arrow keys reach it.
- [ ] Leave them out: they are notices, not places to go.

## 10. `pangloss record-edge-models`: the builder's choices

Built as a core command for both backends. It refuses while migrations are pending (no sibling command does),
takes `migrate`'s lock, and when the migrations do not make the models as they are it says so and goes on.

- [ ] **Keep all three (recommended).**
- [ ] Do not refuse on pending migrations; warn only.
- [ ] Other (say what):

## 11. An app's first migration after the backend's: by a rule, not in the file

Decided as "depends on the backend's `0001_initial`". A file cannot name a backend (it would fail on the other
one), so it is built as an ordering rule: the backend's migrations package says `BACKEND = True` and its first
migration comes before every other app's first.

- [ ] **Accept the rule (recommended).** No shipped migration is edited; the same files run on either backend.
- [ ] Other (say what):

## 12. A warning for an undeclared setting in the environment

Built for `.env` (an undeclared name is left out with a warning that names it, never its value). Not built for
the process environment: add-ons read their settings by `getattr` and declare no names, so there is no list to
check against.

- [ ] **Apps declare their setting names (recommended):** an app lists them (name, type, default) in one place,
  the settings object checks them at start, and an environment variable that looks like a Pangloss setting and
  is declared by no one gets the warning. Also gives `pangloss check` and the docs a list of every setting.
- [ ] Leave the environment unchecked; `.env` is where the mistakes are made.

## 13. `save()` says `published: true` for a class under review

Found while building question 2. Every other place now gives the head's `published` and `review_status`;
`save()` still answers `true` and null, so a create of a reviewed class says published while the next list says
unpublished and unchecked. An update's `save()` also gives no `uploaded_by`. Mending it means reading the head's
state back after the write.

- [ ] **Mend it (recommended):** `save()` gives what the write stored (`published`, `review_status`,
  `uploaded_by`), with conformance tests. A save should not contradict the next read.
- [ ] Leave it and record it.

## 14. An unknown option in a model's `Meta` is accepted silently

Found during the rename to `create_on_reference`. `Entity.Meta(bogus_option=True)` raises nothing (pydantic's
default, extra keys ignored), which is against "fail early and loudly"; a misspelt option does nothing and says
nothing. For the rename, only the old name `create_inline` is refused, by a validator of its own.

- [ ] **Refuse every unknown option (recommended):** `extra="forbid"` on the base of every meta class, core and
  add-ons, the error naming the class and the option; the validator for `create_inline` then goes.
- [ ] Keep it as it is: only `create_inline` is refused.

## 15. A change of `create_on_reference` and the migration planner

`implementation_docs/migrations.md` says a change of this option is detected ("meta differs"). The planner does
not list it among the options it compares, so a change plans nothing. Nothing stored depends on it.

- [ ] **Correct the doc (recommended):** the option is not data, so it is no migration, like the interface
  settings.
- [ ] Make the planner detect it.

## Decided today, here for the record

- **Julian and Gregorian date families:** opt-in. A project turns a family on and the family ships its own
  migration; a project that does not sees no change. Being built.
- **A subclass edge model's value:** refused at the write. Being built.
- **No CSRF token; a merged entity's RDF URI stays a 303.** Recorded in the docs.
