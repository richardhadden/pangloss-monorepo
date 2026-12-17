# Matches criteria: someone described, not identified 🚧

**A specification, 2026-11-17, being built since 2026-11-19: what is built, step by step, and where it differs
from what is written here, is in [As built](#as-built) at the end.** (`same_as` in what follows was built as a
shared mark, `same_one`: [step 9](#step-9-the-same-one-in-several-places-and-identical-criteria-evaluated-once--2026-11-20).) It follows the user's request of 2026-11-17 and their answers to
28 questions (the [Decisions](#decisions) at the end), and it was checked against the code the same day. It takes up
[notes/descriptions-and-assertions.md](../notes/descriptions-and-assertions.md), and departs from that record in one
main point: the description is **part of the document that mentions it**, not an entity of its own.

This page says what is to be built. How it came to be (each question with its options, the first plan, the review
of it against the code) is in [notes/matches-criteria-draft-2026-11-17.md](../notes/matches-criteria-draft-2026-11-17.md).

**Reviewed 2026-11-19** against `pangloss-derived` as it now is (derived edges, edges declared on documents, derived
documents: [derived-edges-and-documents.md](derived-edges-and-documents.md), built 2026-11-18), and corrected in
place. Nothing of this plan was built then. What changed:

- A new section, [With derived edges and documents](#with-derived-edges-and-documents), and a new
  [step 6](#steps-each-working-alone) for it. The later steps are one number higher (`$derived` is now step 13).
- `MatchesCriteria` is **`exclusive`** for rules: one justification takes at most one candidate of a description.
  The plan had missed this, and an edge declared on a document (`CoParticipants`) makes it matter at once.
- A rule that derives a **document** does not read through a description unless it says so, and criteria do not read
  a document derived through one (decided in the other plan, D10 and D19; how it is done is now said here).
- The mark on a change of review status, and `hooks.work_marked`, are **built** (by the other plan). `set_computed`
  uses them.
- Search patterns have gained `Through` steps with conditions, conditions on an edge, and flags
  (`$derived_document`). What a stored pattern may hold, the migrations of patterns and the form's decompiler take
  them into account.
- Four calls of the author, listed at the end of [Decisions](#decisions), for the user to confirm.

## Contents

- [The problem](#the-problem) and the feature [in short](#in-short)
- [What it looks like](#what-it-looks-like)
- [The model](#the-model)
- [What the core gains](#what-the-core-gains)
- [What is searched](#what-is-searched)
- [When it is evaluated](#when-it-is-evaluated)
- [The worker](#the-worker), [why it is exact](#why-it-is-exact), [measured](#measured-2026-11-17-before-building)
- [Derived facts in the criteria](#derived-facts-in-the-criteria)
- [With derived edges and documents](#with-derived-edges-and-documents)
- [Conditions relative to the document](#conditions-relative-to-the-document)
- [The same one in several places of a document](#the-same-one-in-several-places-of-a-document)
- [Shared descriptions](#shared-descriptions)
- [Identical criteria](#identical-criteria-evaluated-once)
- [Migrations](#migrations-that-make-a-pattern-invalid)
- [The API](#the-api), [the interface](#the-interface)
- [Other parts of Pangloss](#other-parts-of-pangloss), [where the code goes](#where-the-code-goes)
- [Steps](#steps-each-working-alone), [who builds each](#who-builds-each-step), [what is not yet known](#what-is-not-yet-known), [not in this plan](#not-in-this-plan)
- [Decisions](#decisions)
- [As built](#as-built)

## The problem

Old data is full of "N. N., Maximilian's secretary". Neither way of entering it today is right:

| Way | What is wrong |
|---|---|
| A new `Person` for each mention | A singleton: one document, no other links. A dead end for networks, and it inflates counts |
| One `Person` "Maximilian's secretary" for all of them | Joins people who were probably different (he had several secretaries) |
| `Unreconciled` (`pangloss-review`) | The right kind of thing (part of the document, in an entity's place), but it holds only a label and waits for someone to choose one person |

What the source gives is a **description**: some person who was Maximilian's secretary. The wish is to store that
description as a search, and to have it **linked to every person it fits**, now and as data is added.

## In short

- **`MatchesCriteria[T]`** is a generic reified relation, shown as "Matches criteria". It holds the **criteria** (a
  structured-search pattern, the JSON of `POST /api/search`), an optional **wording** (what the source says), and a
  **`target`** list that the server fills: the **candidates**.
- A relation that takes a `Person` also takes a `MatchesCriteria[Person]`, when the entity class says so
  (`CriteriaMeta(allowed=True)`). It is offered as `Unreconciled` is.
- **A save only marks** the document as pending. A **background worker** runs the criteria, and runs them again
  whenever a write could change their result.
- The candidates are **computed, not asserted**. They are no part of a version: no `PGUpdate`, no history entry,
  no new `meta.version`. They are no references either: being a candidate does not protect an entity from deletion,
  and a merge does not move them.
- Because it is a reified relation, reads, the incoming lists of a candidate, the search form's "Through" and
  derived rules work with it as they do with any other. For rules its candidates are alternatives: a derived edge
  through one is qualified, and a derived document is made through one only by a rule that says so.
- A new app, **`pangloss-criteria`**, holds the class, the worker, the routes, the commands and the interface module.
  The core gains general hooks, chiefly a field marker **`Computed()`** and **generic stand-ins**.

## What it looks like

```python
from pangloss_criteria import CriteriaMeta

class Person(Entity):
    _criteria_meta = CriteriaMeta(allowed=True)      # every relation that takes a Person takes a description too


class Activity(Statement):
    carried_out_by: list[InRole[Agent]]               # unchanged
```

Written from Python, or in a batch upload (the payload has the same shape):

```python
Activity(
    label="A letter carried to Innsbruck",
    carried_out_by=[InRole(
        role=courier,
        target=[MatchesCriteria[Person](
            wording="N. N., secretarius Maximiliani",
            criteria=Person.Where(incoming_=[Incoming(
                field="holder",
                from_=HoldsOffice.Where(office=secretary, employer=Rel(is_=maximilian)),
            )]),
        )],
    )],
)
```

As stored, and as the API reads it:

```json
{"type": "MatchesCriteria",
 "wording": "N. N., secretarius Maximiliani",
 "criteria": {"type": "Person", "$incoming": [{"field": "holder",
              "from": {"type": "HoldsOffice", "where": {"office": {"is": "…"}, "employer": {"is": "…"}}}}]},
 "target": [{"type": "Person", "id": "…", "label": "Johann Waldauf"}, {"type": "Person", "id": "…", "label": "…"}],
 "candidateCount": 3,
 "evaluatedWhen": "2026-11-17T10:12:00Z"}
```

`target`, `candidateCount` and `evaluatedWhen` are read-only. They may be sent back in an `Update` unchanged, as a
`DBField` may, and are ignored there.

## The model

```python
class MatchesCriteria[T](ReifiedRelation[T]):
    """Someone or something the source describes but does not name: whoever fits the criteria"""

    _meta = ReifiedRelation.Meta(label_index=True)        # the worker reads all of them by label
    # rules derive through it and say so; its candidates are alternatives (one of them for each justification)
    _derived_meta = DerivedMeta(derivation="qualify", exclusive=True)
    locals().update(interface_meta())                     # view_card / edit_card of the module

    # --- what the user writes ---
    wording: str | None = None
    """What the source says ("N. N., Maximilian's secretary")"""
    criteria: SearchPattern | None = None
    """A pattern of structured search whose root is one of the classes T allows"""
    same_as: UUID | None = None
    """Another description of this document: this is the same one, and has no criteria of its own"""
    description: Cites[Description] | None = None
    """A shared description, to which `criteria` adds conditions"""

    # --- what the worker writes ---
    target: Annotated[list[T], Computed()] = []
    candidate_count: Annotated[int, Computed()] = 0             # all of them, though at most 50 are linked
    candidate_count_everyone: Annotated[int, Computed()] = 0    # of what a reader who is not logged in sees
    evaluated_when: Annotated[datetime | None, Computed()] = None
    broken: Annotated[str | None, Computed()] = None            # why it is no longer evaluated (a migration)

    # --- what the server works out from the pattern when it is saved, for the worker ---
    criteria_hash: Annotated[str | None, DBField] = None  # the pattern, normalised
    depends_on: Annotated[list[str], DBField] = []        # the class labels the pattern touches
    names: Annotated[list[str], DBField] = []             # ids of every entity the pattern names
    anchors: Annotated[list[str], DBField] = []           # those of `names` every match must reach
    reach: Annotated[str | None, DBField] = None          # "local" | "far"
    shape: Annotated[str | None, DBField] = None          # the pattern without its ids and values
```

- **One of three forms**, checked on write: `same_as` alone; or `criteria`; or `description`, with or without
  `criteria`.
- **A view gives one count**, `candidateCount`: the reader's own of the two.
- **No label.** A reified relation has none. Its summary is made from `wording` and the criteria.

**`SearchPattern`** is a literal type that `pangloss-criteria` adds to the codec registry (`pangloss_models.literals`):

- It is stored as JSON text, since Neo4j cannot hold nested maps. It is exported with `format: "search-pattern"`.
- In Python it takes a `Model.Where` as well as the JSON.
- A `@create_validator`/`@update_validator` checks it with `check_match`. A field that does not exist is a 422 that
  names the path in the pattern. The root type must be one the relation allows.
- **Refused in a stored pattern:** `$same_as` (it stands for a cluster of entities read when the pattern is
  compiled, which the worker could not keep exact), a `$var`, `$derived` until
  [its step](#derived-facts-in-the-criteria) is built, and a `through` that names `MatchesCriteria` (rule 1 of
  [What is searched](#what-is-searched)).
- **Allowed, as in any search:** a `through` step with conditions (`Through(WeightedAlternative,
  edge=Likelihood.Where(...))`), a condition on a relation's edge (`Rel(edge=...)`), and a flag of an extension
  (`$derived_document`: "said by a document a person wrote"). For the worker a `through` with conditions is part of
  the pattern's `shape`, and the classes it names are in `depends_on`.
- **`via` too** (2026-11-20, [structured search](structured-search.md#the-way-in-order-via-built-2026-11-20)): the class
  of a wrapper item is in `depends_on` (an edge model is no node), what a wrapper's own relation points at is not
  (it is asked by id), and a `via` does not make criteria `far` (all it asks is inside the document that holds the
  relation); a migration rewrites its items as `through` steps; the
  criteria form edits a `via` of edge models on a field (2026-12-16, [the search form](search-form.md)) and shows
  one with a wrapper item read-only, and `describeCriteria` says "by way of …, then …".
- **Ids of merged entities** are resolved to their survivors when the pattern is evaluated. The stored pattern is
  not rewritten: that would change the document outside a save.

**`Description`** is a document, described under [Shared descriptions](#shared-descriptions).

### Why a reified relation

A `MatchesCriteria[T]` stands between a relation and its target, has fields of its own, and has a `target: list[T]`.
That is a reified relation, and most of what is needed follows:

| Needed | Already there, for a reified relation |
|---|---|
| Stored in the document, written and read with it | A node below the head, with `head_node_id` |
| Linked to every candidate | `target: list[T]` is an edge pair to each one |
| Read with the document | `build_fetch_document_query` follows forward edges to entities |
| Each candidate's page lists the documents it may be in | `read_incoming` through wrappers |
| Shown as a head bar with chips | The reified-relation card, which `InterfaceMeta(view_card=…)` replaces |
| A search can pass through it or not | The search form's "Through" pills |
| What derived rules do with it | `DerivedMeta(derivation=…)` |
| Nested inside other wrappers | `InRole[Agent \| MatchesCriteria[Agent]]`, as `Identification[WeightedAlternative[Person]]` is today |

What a reified relation lacks, and so what is new: a target the user does not write
([`Computed()`](#computed-what-the-server-keeps-up-to-date)); being offered without being in the annotation
([stand-ins](#stand-ins-that-are-generic)); a field that holds a search pattern (`SearchPattern`); and running
again when other data changes ([the worker](#the-worker)).

The other way considered was a document stand-in, as `Unreconciled` is, with the candidates kept apart as derived
facts are. It keeps computed edges out of the document's tree, but the incoming lists, the search form, the derived
rules and the display would each need their own code.

## What the core gains

Each of these is general: none names `pangloss-criteria`.

### `Computed()`: what the server keeps up to date

A marker in `Annotated` (`pangloss_models.markers`), for a relation or a literal of any model. A computed field:

| | |
|---|---|
| **In the models** | In `View`, `HeadView` and `ReferenceView`, and in the export (`computed: true`: the form shows it and does not edit it). Not in `Create` or `Update`; a value sent back from a read is taken out before the check. A computed literal is in the class's `Where` (a wrapper has one of its own values since 2026-11-17), so a search or a rule can ask "a description with at most three candidates" |
| **Written by** | **`operations.set_computed(node_id, values, based_on_version)`**, a new operation of the kit, so an add-on needs no Cypher of its own. It writes the node's computed edges and properties in one transaction, only if the head is still at `based_on_version`. Otherwise it changes nothing and says so. In that transaction it marks the head with the pending work of its class, less the kinds its caller names (`pending.mark_written(..., less=)`, new), and after the commit it tells `hooks.work_marked` (built), so that another app's worker wakes |
| **No version** | No `PGUpdate`, no new `meta.version`, no history entry. One write event of a new kind, `computed`, which history ignores and the interface's live feeds use |
| **History** | Left out of diffs, comparisons and restores. (Snapshots are the `UpdateDB` payload, which has no computed fields, so this needs little.) |
| **No reference** | A computed relation does not keep its target from being deleted, is not listed by `/deletable`, and does not count for `Usage`. The edge pair carries `computed: true`, and one fragment (`fragments.asserted(edge)`) leaves it out of `uses_of`, the check before a delete and the merge's relinking. This is by edge, where `hooks.references_not_counted` (built for derived documents) is by class. In the three queries that count every edge of every item of a class the test is made only if some model has a computed relation: that is what the same test cost for shortcut edges (a fifth more, measured 2026-11-18) |
| **Merges** | A merge neither moves nor records a computed edge. It removes those that lead to the absorbed entity and marks their heads as written (`pending.mark_written`), so that whoever computes them does so again. No new version of those heads, and they do not count against `MERGE_LIMIT`. An undo marks in the same way |
| **Updates** | An update deletes the subtree and writes it again. For a node whose id is in the new tree and whose other fields are unchanged, the computed edges and values are **carried over**: read from the old tree before it is deleted, written with the new one. A node that changed starts empty |
| **Stand-ins** | A computed relation takes none (`stand_in_options` leaves it out). Otherwise `MatchesCriteria[Person].target` would itself be offered a `MatchesCriteria[Person]` |
| **Visibility** | A computed edge may carry `seen_by: "everyone" \| "logged_in"`. One fragment, `fragments.edge_visible(edge)` (`$see_unpublished OR coalesce(edge.seen_by, "everyone") = "everyone"`), is applied where a computed relation is followed: in the document read, in `read_incoming` and in the search compiler. `fragments.visible` judges nodes only, so this is new |
| **Reads** | Otherwise followed like any relation, so a candidate's incoming lists see it |
| **A change of class** | A document whose class is changed in place (`changing_class_from`, built 2026-11-18) is an update: carried over under the same rule |
| **Tools** | `make-stubs`, the generated TypeScript types and `pangloss check` know it: read-only, not in `Create`/`Update` |

### Stand-ins that are generic

`hooks.StandIn` names a document class today, offered where an entity of the classes it stands for goes. It is
extended so that a stand-in may be a **generic class**, given the relation's entity classes as its parameter: a
relation to `Agent` (Person or Group, each with `CriteriaMeta(allowed=True)`) gets `MatchesCriteria[Person | Group]`.
The option is made at `initialise()`, as the generic uses that are written out are, with its own generated models.

- `NoCriteria()` on a field opts it out, as `NoUnreconciled()` does.
- A `ViaEdge[Person, Certainty]` takes it with the same edge properties, so "perhaps (60%) the secretary" can be said.
- Written in the annotation (`Person | MatchesCriteria[Person]`), the class works without this hook.

### Smaller additions

| Addition | Where | For |
|---|---|---|
| `exclude_wrappers` | an option of a search (`Match`), applied where the compiler handles wrappers (`Dialect.through_wrappers`), and handed to search extensions | A search that does not pass through named wrappers |
| `before_refs` | `hooks.pending_work`: a kind may ask that an update record what the old tree referred to | [The worker](#1-marking-in-the-writes-transaction) |
| A mark on a change of review status ✅ | **Built 2026-11-18** for derived documents: `review.mark_status_changed` (a change of status, and `set_published` of a class that is not reviewed) marks the head for every kind its class asks for, and `hooks.work_marked` wakes the workers | Publishing changes what everyone sees |
| Conditions on the head of each document of a pattern | `pangloss_models.search.head_conditions`: for a search with `exclude_wrappers`, an app gives a condition that the compiler puts where it tests whether the reader sees the head. An ordinary search has none | [Documents derived through a description](#with-derived-edges-and-documents) |
| An app hook in `migrate` | An app is given each change as it is applied, and may rewrite its own stored data | [Migrations](#migrations-that-make-a-pattern-invalid) |
| `migrations.patterns` | The walk over a stored search pattern, one change at a time | Shared by migrations and history |
| Search from an anchor | A second way to compile a pattern | [Evaluating](#5-evaluating) |

## What is searched

The criteria are a structured search with the root type they name, under five rules:

1. **Not through other descriptions.** A path of the search never passes through a `MatchesCriteria`
   (`exclude_wrappers=["MatchesCriteria"]`). If it could, one description's result would depend on another's
   candidates, and two descriptions could keep changing each other's results.
2. **Not what the same document names.** "N. N. and Johann, both his secretaries" does not offer Johann for N. N.
   The entities the head refers to are taken out of the result.
3. **Two results, by what may be seen.** One is of what everyone sees (published documents), one of what a
   logged-in reader sees. Each candidate edge carries `seen_by`, and a read keeps the edges its reader may see
   (`fragments.edge_visible`). There are two counts.
4. **A cap.** At most `CRITERIA_MAX_CANDIDATES` (50) edges are written, the first by label. The count is of all.
   More than the cap is shown as "too broad", in the dialog before saving and on the card after. Saving is allowed.
5. **Merged ids resolved.** The structured search does not do this today (`{"is": id}` of a merged entity matches
   nothing), so evaluation rewrites the ids in the pattern first.

What others see of the candidates:

| Reader | Sees |
|---|---|
| An ordinary search | Through to the candidates by default, as through any wrapper: "activities carried out by Waldauf" finds those where he is a candidate. "Through" in the search form leaves them out |
| Rules that derive edges | Through it (`qualify`), with "MatchesCriteria" in the context of the justification, so such facts are not plain and can be filtered. **One candidate of a description for each justification** (`exclusive`), so its candidates are never related to each other. **Only the candidates everyone may see**: a derived fact is shown by the documents it rests on, and the document behind a `logged_in` candidate is not among them |
| Rules that derive documents | Not through it, unless the rule says `allow=[MatchesCriteria]`. Then the document records it (`derived_context`), and criteria do not read that document: [below](#with-derived-edges-and-documents) |
| Identity clusters | Nothing: a cluster follows an edge from a claim straight to an entity |
| RDF, usage, deletion | Nothing, by default: [below](#other-parts-of-pangloss) |

## When it is evaluated

**A save does not evaluate. It marks.** The head that holds the description is left pending in the save's
transaction, and the worker evaluates a moment later. So the candidates are **eventually consistent** from the first
save, as they are for every later change.

| | Evaluating on save (rejected) | Marking on save |
|---|---|---|
| Save time | One search for each description before the transaction: 1 to 60 ms, more for a broad one | One `MERGE` |
| Bulk imports | Every N. N. evaluated in the upload's path | Saves stay fast, and identical criteria are evaluated once |
| Code | Two paths that must agree, and a race between them | One path: the worker |
| Right after the save | Candidates there | Candidates follow (derived's delay was 291 ms median, 444 ms p95) |

**What the page shows right after a save:**

- A description with `evaluated_when` unset, or older than its head's last write, is **pending**. The card shows
  "Finding candidates…" with a faint spinner, never "No candidates".
- A description that was saved again unchanged keeps its candidates meanwhile (they are carried over).
- The page listens for the `computed` event of its head on a `live()` feed, as the review panel does, and fills
  the card in when it comes.
- Until then the card may show **the dialog's preview** (the count and 5 chips, greyed, marked "preview"), which
  the form still holds. This is optional. It keeps the card from flashing empty.
- If the worker is not running, the pending state lasts. After a few seconds the card says "Not yet evaluated: the
  background worker may be stopped", and `pangloss criteria status` shows the queue.

**For scripts and tests:** `save()` returns before the candidates are there.
`await pangloss_criteria.settled(head_id, timeout=...)` waits until that head's mark is completed. That is the
description's first result. With `pangloss-derived` a later one may follow (a derived document that the criteria
read is written by its own worker, after the save): `await pangloss_criteria.idle(timeout=...)` waits until no work
of any kind is pending (`pending.count` of every kind the apps ask for), which is what a test of the two together
needs.

## The worker

It keeps every description's candidates right as data changes. It is built on the queue `pangloss-derived` uses
(`pangloss_cypher.pending`), with the same guarantees:

- **Nothing is forgotten.** A mark is part of the write's transaction, so a committed write is always followed by
  a run, however the server stops.
- **It is exact in the end.** When writes stop and the queue is empty, each description's candidates are what a
  fresh evaluation would give. (One stated exception: [the count over the cap](#why-it-is-exact).)
- **It does not loop.** Writing candidates can never change another description's result (rule 1), nor, by way
  of a derived rule, its own ([with derived edges and documents](#with-derived-edges-and-documents)).
- **Saves stay fast.** A save adds one `MERGE`, and an update one read more.

### A worked example

Three descriptions exist: *A* "secretary of Maximilian", *B* "secretary of Sigismund", *C* "courier of
Maximilian". Someone saves a new `HoldsOffice`: Waldauf, secretary, employer Maximilian.

1. The save's transaction leaves `(:PGPending {kind: "criteria", head_id: <the HoldsOffice>})`.
2. A moment later the worker claims it and reads the head: its labels (`HoldsOffice`, `Statement`, …) and the
   entities it refers to (Waldauf, Maximilian, the office Secretary).
3. All three descriptions depend on `HoldsOffice`. *B* needs a document that names Sigismund, and this one does not,
   so *B* is skipped. *A* and *C* stay.
4. *A* and *C* are evaluated **from Maximilian**: the query starts at him and walks back along the pattern to the
   people it reaches. That is a full evaluation, in about a millisecond, against 110 ms for testing every person. A
   hundred descriptions of the same shape ("secretary of X") would be one query. Waldauf matches *A*; nobody
   matches *C*.
5. *A*'s candidates gain Waldauf. One `set_computed` writes the edge, with *A*'s head still at the version read.
   *C* has not changed, so nothing is written for it.
6. The claim is completed. An open page of *A*'s document gets a `computed` event and shows Waldauf.

### 1. Marking, in the write's transaction

There is **one kind of mark, `criteria`**, on a head. `hooks.pending_work` gives it for a class if either holds
(both worked out once at `initialise()`):

- some `MatchesCriteria[T]` could reach the class: the classes that `T`'s fields and incoming relations reach;
- the class can hold a description.

In the demo that is nearly every class. A write of any other class marks nothing.

| Write | Marks |
|---|---|
| Create, update, delete, undelete (`write_functions`) | The head, today |
| Merge and unmerge (`merge.py`) | The survivor and the absorbed entity, today. **New:** the heads whose computed edges led to the absorbed entity |
| Typology's `move` and `merge` (`relink.py`) | The heads, today |
| A change of review status | The head, today (built 2026-11-18): publishing changes the result for everyone |
| The derived worker writes, changes, deletes or publishes a derived document | The head, today: each is an ordinary write, or a change of whether it is published |
| The author of a converted document clears its `derived_context` | The head, today (`convert.clear_context`): criteria may read it from then on |
| `set_computed` | **Never `criteria`** (`less=["criteria"]`). No description searches through candidates, so writing them changes no other result. It does mark the head's other kinds (`derive`), and wakes their workers: derived rules read the candidates |
| A bulk load | Nothing: `pangloss criteria rebuild` afterwards |

**What an update took away (`before_refs`).** A mark holds the head's id and a token. An update that removes
Waldauf from an activity leaves no trace of him, so nothing would say that he may no longer match. So an update of a
class that marks `criteria` collects, in its transaction and before it deletes the old tree, the ids of the
entities the old tree referred to. They are stored on the mark, joined with any already there (a head may be written
twice before it is claimed). It costs one read of the old tree's edges to entities (1.8 ms from Python, measured).
A delete needs none of this: a deleted head keeps its edges. (`pending.mark` sets a mark's properties today; a list
that is joined is new in it, and is given only for a kind that asks.)

### 2. Claiming

`pending.claim`, unchanged: up to 200 heads under a 30-second lease. One worker runs at a time, as a
`BackgroundTask` of the server or as `pangloss criteria worker`. A write wakes it. One worker is what makes the
result exact, as for derived: each head is processed after its last write, reading the data as it then is.

### 3. Reading what was written

One query for the batch reads, for each claimed head, deleted or not:

- the **labels** of its nodes;
- the **descriptions inside it**, if any;
- the **seeds**: the entities its tree refers to now, plus `before_refs`, plus the head itself if it is an entity.
  Merged ids are resolved to their survivors, and the seeds are then widened with the ids of the entities merged
  into each of them (`PGMerge` by survivor). A description's `anchors` are stored as written, so without this one
  that names an absorbed entity would never be chosen. Nothing stored is rewritten, so undoing a merge needs no
  repair.

### 4. Choosing the descriptions

What the worker needs to know of a description is worked out from its pattern when it is saved:

| Field | What it is |
|---|---|
| `depends_on` | The class labels the pattern touches |
| `anchors` | Entity ids that every match must reach: `is`/`is_any` conditions outside `$not` and `$any_of`. For *A*, Maximilian |
| `reach` | **`local`** if every condition is on the root itself, or on documents that refer to it directly (with their nested parts, and which entities those name). **`far`** if the pattern goes on through a second entity to that entity's documents ("an office held under someone who was born in Vienna"), or has a condition on a field of an entity other than the root ("a transfer from someone whose gender is…": a write of that entity has only itself as a seed) |
| `shape` | The pattern with its ids and values taken out: every "secretary of X" has one shape |
| `criteria_hash` | The pattern, normalised: identical descriptions are evaluated once |

A description is chosen for a batch in one of three ways:

| The description | Chosen when |
|---|---|
| **Inside a claimed head** | Always, and evaluated in full. Its head was saved, or what its head names changed (rule 2), or a merge removed one of its candidates |
| **Cites a shared `Description`** that is a claimed head | Always (found by the citation's `target_id`) |
| **Any other**, if `depends_on` shares a label with the batch | By the table below |

| | Chosen when | Why that is enough |
|---|---|---|
| Anchored, `local` | An anchor, or one of its current candidates, is among the seeds | A match of *A* is a person with a document that refers both to them and to Maximilian. A document that names (and named) neither cannot make or unmake one |
| Anchored, `far` | Always | A document between the anchor and the root may name neither. Cheap all the same: from the anchor, grouped by shape |
| Not anchored, `local` | Always, evaluated only for the seeds | The seeds are all the roots a write can change |
| Not anchored, `far` | Always, in full | Nothing narrows it. The dialog warns of these, and `status` counts them |

Choosing is a scan of the descriptions: 9.4 ms for 10,000 with anchors and candidates as lists on each node, 5 ms
with them as small index nodes. The scan is enough to begin with.

### 5. Evaluating

| The description | How | Measured |
|---|---|---|
| Anchored | **From the anchor**: the query starts at the anchor and walks back along the pattern to the root, with the other conditions on the way. A full evaluation. The descriptions of one shape are one query (`UNWIND $rows`, a row for each: its anchor and values) | 0.9 to 1.6 ms for one; 4 ms from an entity with 3,113 activities; 116 of one shape in 15 ms; 5,000 in 105 ms |
| Not anchored, `local` | Root first, as the compiler does now, restricted to the seeds (`root.id IN $seeds`). The new candidates are the old ones, less the seeds, plus the seeds that match now | 1.7 to 2.5 ms with the seeds of one head; 8 to 11 ms with those of 200; 28 ms for a broad pattern |
| Not anchored, `far` | A full search | 80 to 166 ms each, more for broad patterns |
| Over the cap | A full count, and the first 50 by label linked | As a full search |

- **"From the anchor" is new work in the search compiler**: a second way to compile a pattern, starting at an
  entity it names and inverting the path to the root. It needs `WITH *` between its clauses, so that Memgraph starts
  where it is told (without them the same query took 35 to 119 ms). The anchor used is the one with the fewest edges
  of the relation it is reached by.
- **It takes edges as the compiler does**: through `fragments.forward` and the dialect's wrapper paths (which
  followed reverse edges until 2026-11-17), with the path's tests (`Compiler.path_tests`, `edge_tests`) for
  `through` steps and edge conditions, and with `edge_visible` and the head conditions. So a shortcut of a derived
  edge (an edge between two entities that is of no field) is never walked. A pattern it cannot invert (a `through`
  with a condition on the way to the anchor, at first) is evaluated by seeds.
- **Two results** (rule 3): each query runs once as everyone and once as a logged-in reader, or once with a flag
  for each row if that measures cheaper.
- **Identical criteria** are evaluated once: [below](#identical-criteria-evaluated-once).
- **Rule 2** is applied afterwards, for each description: the result less the entities its head names.

### 6. Writing

- **Only what changed** is written, through `set_computed`, in transactions of up to 500.
- **A head that changed in the meantime** is refused by the version check, and nothing more need be done. The save
  that changed it marked it, after this batch was claimed, so a later run evaluates its descriptions in full.
- **Completing the claims** (`pending.complete`) is in the last transaction. A head marked again while it was
  worked on has a new token, stays pending, and is done again.
- **Failures.** On a transient error or a timeout the batch is halved and the worker backs off (while a migration
  runs it waits instead, said once, no failure counted: `pangloss_cypher.worker_loop`, 2026-12-09). A description
  whose pattern no longer passes `check_match` is set `broken`, so it is not retried for ever.

### 7. Commands

| Command | Does |
|---|---|
| `pangloss criteria status` | What is pending and claimed, the oldest mark; how many descriptions are `far`, too broad, or broken |
| `pangloss criteria explain <id>` | `local` or `far`, the anchors, which writes trigger it, and the queries |
| `pangloss criteria rebuild [--type Person]` | Every description evaluated in full. After a bulk load, a migration that touches a class the patterns name, or a change of the cap. Also a job of `/admin` (`admin.py`), since it runs long |
| `pangloss criteria check` | Patterns that no longer pass `check_match`, or that name a deleted entity |
| `pangloss criteria worker` | The worker in its own process (`CRITERIA_WORKER_IN_SERVER = False`) |

### Why it is exact

Take a description *D* and a person *P* whose match changed because of a write *W*.

- *D* is inside *W*'s head: it is evaluated in full.
- *D* is anchored and `local`: *W*'s head names, or named (`before_refs`), one of *D*'s anchors, or *P*, who is then
  a current candidate. So *D* is chosen, and evaluated in full from the anchor.
- *D* is anchored and `far`, or has no anchor and is `far`: it is chosen whenever a class it depends on is written,
  and evaluated in full.
- *D* has no anchor and is `local`: *W*'s head refers, or referred, to *P*, so *P* is a seed.
- The run that processes *W* reads the data after *W* committed, and after any later write of the same head, since
  a head written again is done again.
- A result refused by the version check is made good by the mark of the save that caused the refusal.
- *W* is the derived worker's: a derived document is a head like any other, with labels and the entities it names,
  so each case above holds for it. Whether criteria read it at all (`derived_context`) is on its head, and changes
  only by a write of it or by `clear_context`, which both mark.

So when the queue is empty, every description has been evaluated after the last write that could change it. With
`pangloss-derived`, "the queue" is every kind of both packages.

**The stated exception: over the cap, the count is approximate.** A write that unmakes a match that is not linked
(the person is deleted, or a condition on the person's own fields no longer holds) names neither an anchor nor a
linked candidate, so the description is not chosen. The card says "more than 50 (about N)", and `rebuild` makes the
count exact. Counting exactly would be a full search on every such write, for a description already called too
broad.

**The test** is a churn test, as derived's is: several writers create, update, delete, merge and publish while the
worker runs. Then `rebuild` must find nothing to change, on both backends.

### Measured, 2026-11-17, before building

On the identity scratch Memgraph (3.14.0, :7690): **792,907 nodes**, the bulk load of 2026-11-13 (60,000 people,
5,000 sources, 30,000 factoids of 2 or 3 statements: 82,355 activities, 22,307 transfers) and the leftovers of the
measuring then (some people with 3,000 references). Docker on a laptop (8 CPUs), one process, through the models'
connection, so every time includes a round trip from Python (1 to 1.5 ms). Medians of 7 runs after one to warm up.

Nothing is built, so these are **prototypes**: patterns compiled by today's search compiler, that compiler's query
with its first `MATCH` restricted to the seeds by hand, and hand-written Cypher for evaluating from the anchor. The
script is `pangloss-demo/benchmarks/criteria_benchmark.py`, to be run from a copy of the demo whose settings point at a scratch
database (its header says how).

(2026-11-19: that database has since been migrated to the demo's `0022` and holds about 1.03 million nodes, 33,000
derived factoids among them. The numbers below are of the day they were taken. When they are taken again in steps
6 and 7, the derived factoids are there to measure the head condition against.)

The patterns, all of people:

| | Pattern | Found |
|---|---|---|
| P1 | received a transfer from X (`$incoming` `given_to` from a `Transfer` whose `given_by` is X) | 2 |
| P2 | witnessed an activity of X (through `InRole`) | 4 |
| P3 | P1 in a given year (the date's fuzzy bounds compared) | 1 |
| P4 | carried out a battle: no anchor, broad | 15,302 |
| P5 | received a transfer from someone who witnessed an activity of X: `far` | 2 |

**Evaluating one description:**

| | Root first, every person tested | Restricted to the seeds of 1 head (~11) | Of 200 heads (~1,226) | From the anchor |
|---|---|---|---|---|
| P1 | 118 ms | 2.5 ms | 10.8 ms | **0.9 ms** |
| P2 | 132 ms | 2.0 ms | 9.2 ms | **1.6 ms** (4.0 ms from the person with 3,113 activities) |
| P3 | 110 ms | 1.7 ms | 8.2 ms | **1.4 ms** |
| P4 | 81 ms | 2.5 ms | 27.6 ms | (no anchor) |
| P5 | 166 ms | 2.3 ms | 10.1 ms | (not prototyped: the same walk, two steps longer) |

Each restricted result was the full result less what is not a seed, and the anchored P1 was the compiler's full
result. Compiling a pattern in Python (`check_match` and `build_search_query`) takes 0.22 ms.

**A batch:**

| What | Measured |
|---|---|
| Reading the seeds and labels of 1 factoid / of 200, in one query | 1.8 ms (6 entities) / 27 ms (1,225 entities) |
| Choosing among 1,000 / 10,000 descriptions (lists on each node; 5% far, 5% unanchored) | 4.6 ms / 9.4 ms (148 / 1,349 chosen) |
| The same with index nodes for anchors and candidates | 4.1 ms / 5.0 ms |
| 200 written factoids against 5,000 descriptions "received a transfer from X" | 116 chosen |
| Those 116, compiled and evaluated in full, root first | about 12.8 s |
| Those 116, restricted to the seeds, one query each | 974 ms |
| Those 116, from the anchor, one query each | 86 ms |
| **Those 116, from the anchor, one query for the shape** | **15 ms** |
| All 5,000, from the anchor, one query (a rebuild of the shape) | 105 ms, 5,953 candidates |

**What the numbers decided:**

1. **Evaluate from the anchor**: exact and cheapest, and a hub costs little.
2. **Group by shape from the start**: 15 ms against 86 ms. The query's text stays the same, so its plan is kept.
3. **Seeds remain for descriptions with no anchor.** A few hundred of them would make a batch take seconds.
4. **Descriptions that are `far` and not anchored are the expensive case**: 80 to 166 ms each, on every write of a
   class they depend on. With anchored descriptions only, a batch of 200 heads is about 27 (seeds) + 10
   (choosing) + 15 (evaluating) ms before writing: several thousand heads a second, against 900 for derived. Not
   measured end to end.
5. **`WITH *` between the clauses** of the anchored query is necessary.

## Derived facts in the criteria

"Someone of the Medici household" may be a derived fact (`$derived`: the entity has a fact of a derived class,
fitting a filter). Plainly allowed, it would make a loop: candidates make derived facts (`qualify`), and a pattern
with `$derived` would read them back. It is allowed under three rules, each general:

1. **Criteria do not see facts that rest on a description.** A justification records the wrappers it passed through
   (`PGJustification.context_labels`, where `qualify` puts "MatchesCriteria"). Evaluated with
   `exclude_wrappers=["MatchesCriteria"]`, `$derived` counts a fact only if one of its justifications has none of
   the excluded labels. The compiler hands the option to the extension, and `pangloss-derived` adds the condition
   inside the comprehension of `derived_visible` that finds the justifications. This is rule 1 of
   [What is searched](#what-is-searched) again, so the worker still cannot loop. An ordinary search is unchanged.
2. **A change of facts marks.** When derived's worker writes or withdraws facts, it marks, in that transaction, the
   entities they relate for every other kind of work their class asks for (`hooks.pending_kinds`, less its own
   three: `derive`, `derive-retractions`, `derive-documents`), and tells `hooks.work_marked`. The entities are the
   two ends **and every qualifier entity** (the group of a `SameGroup`): a `$derived` filter can name any of them.
   `pangloss-derived` names no other package. The criteria worker finds those entities as claimed heads, and so as
   seeds. Edges declared on a document (`DerivesEdge`) are ordinary derived edges, and are covered. Derived
   documents need none of this: they are written by saves.
3. **Choosing.** `$derived` gives no anchor in the first version (an end that the filter names is the *other* end
   of the edge, as built: it could be an anchor later). On the root it is `local`; on another entity, `far`. The
   ids its filter names are in `names`, so that merged ones are resolved.

What follows:

- **A limit.** A person whose membership of the household is itself derived only through a description is not
  matched. That is the price of not looping.
- **Two stages.** A write is followed by derived's run, then by this one. "When the queue is empty" means every
  queue of both, and the churn test runs both workers ([the order of things](#the-order-of-things)).
- **A derived class that is renamed or removed** is no migration of the models. A pattern that names it no longer
  passes `check_match`: `pangloss criteria check` lists it, and the worker sets it `broken`.
- **Visibility** needs nothing new: `$derived` is compiled with `derived_visible`, so each of the two results sees
  the facts its reader would.
- **A rule that is changed or switched off** changes facts without a write of a document. Derived's rebuild marks
  as in 2, and `pangloss criteria rebuild` is the fallback.
- **Without `pangloss-derived`** the key does not exist, and `check_match` refuses it as today.
- **Until this step is built**, `$derived` in a stored pattern is a 422 that says why.

## With derived edges and documents

Added 2026-11-19. `pangloss-derived` now has derived edges (`DerivedEdge`, and `DerivesEdge` declared on a document
class) and **derived documents**: a rule whose head is a document, written by the worker through the ordinary
saves ([derived.md](derived.md)). The decisions that touch this plan were taken there (D8, D10, D17, D19). This
section says what follows for descriptions, and [step 6](#steps-each-working-alone) builds it.

| | What holds | What it needs |
|---|---|---|
| **A rule that derives an edge** | Reads through a description (Q5). The edge is not plain: "MatchesCriteria" is in the context of the justification | `derivation="qualify"` on the class. It has to be said: since 2026-11-17 a reified relation with no `DerivedMeta` is transparent |
| **Candidates are alternatives** | One justification takes at most one candidate of a description. Otherwise `CoParticipants`, declared on `Activity` as `participants` × `participants`, would relate every two candidates of one "N. N." to each other: 1,225 edges from 50 candidates, all of them wrong | `exclusive=True` on the class. `store.one_of_each` goes by the wrapper's id and the next node of the path, so by the code it holds for a reified relation with a list of targets. It has only been used on conjunctions: tested in step 6 |
| **Only the candidates everyone may see** (Q26) | For edges and for documents alike. A derived document is published when every document it rests on is, and the document behind a `logged_in` candidate is not among them | One condition in the rule compiler, on the edge that leaves a wrapper (where `Through(..., edge=)` is tested): a computed edge is followed only if `seen_by` is "everyone". General: it names no class |
| **A rule that derives a document** | Does not read through a description. A document would say plainly what is only one of several candidates | Nothing: for a document rule `qualify` is `block`, unless the rule says `allow=[MatchesCriteria]` (built) |
| **A document rule that allows it** | The document has "MatchesCriteria" in its `derived_context`. So has a document further down a chain, and one a person has made their own, until its author clears it (D19) | Built |
| **Criteria read derived documents** (D10) | "Someone said by a derived factoid to be a sibling of X" is a criterion like any other. The worker's writes are saves, so they mark `criteria`; the status the worker gives a document makes the two results | Nothing |
| **But not one derived through a description** | Such a document names a candidate plainly, outside any `MatchesCriteria`, so rule 1 of [What is searched](#what-is-searched) does not stop a search reading it. Criteria do not read inside a document whose `derived_context` names an excluded wrapper | `search.head_conditions` ([Smaller additions](#smaller-additions)). `pangloss-derived` gives, for a search with `exclude_wrappers`, `NOT any(l IN coalesce(head.derived_context, []) WHERE l IN $excluded)`. It is on the head property, not the class, because a converted document is a `Factoid` that still has it. Measured in step 6 |
| **A filter of the user's own** | "Said by a document a person wrote": the flag `$derived_document: false` on a document of the pattern | Built. A flag is allowed in a stored pattern |
| **No description in a template** | A derived document says what follows. It does not describe someone anew | A stand-in is not offered in a `Template`, and a class with a computed relation has none. General: `pangloss-derived` reads `Computed()`, and names no class |
| **Asking something of the description** | A rule or a search can pass only through descriptions that are narrow: `Through(MatchesCriteria, where=...)` on `candidate_count_everyone` | Computed literals in the wrapper's `Where`. A change of the count is a `set_computed`, which marks `derive` |
| **Shortcut edges** (`Meta(shortcut=True)`) | No criteria follow one. It is of no field, so no pattern can name it | The compiler from an anchor takes edges through `fragments.forward`. The conformance test of shortcuts (`test_shortcut_edges.py`) gains the anchored search |
| **A shared `Description`** | Never a derived class. Its mentions cite it with `Cites`, which protects | Nothing. Where a project has derived documents, every `Cites` field also takes a `PGCitedBasis`; for this field none is ever made, since a `Description` is not derived |
| **`_derived` on a candidate's page** | Edges derived through a description are listed with their context, as those through a `Negative` are | Nothing |

### The order of things

One save can now be followed by several runs, each marking the next through `hooks.pending_work`:

1. A person saves a document. It is marked `derive` and `criteria`.
2. **Derived:** edges are written. Derived documents are queued (`derive-retractions`, then `derive-documents`) and
   saved one by one. Each such save is marked `criteria`, and `derive` if a rule reads it.
3. **Criteria:** the descriptions are evaluated, reading what people wrote and what step 2 wrote. `set_computed`
   marks the changed heads `derive`, never `criteria`.
4. **Derived again:** rules read the new candidates. Edges through them are written, qualified. Documents through
   them are written only by a rule that allows it, and carry the context. Each such save is marked `criteria`.
5. **Criteria again:** the descriptions chosen are evaluated, and nothing has changed for them. So nothing is
   written, nothing is marked, and it ends.

**Why the last run finds nothing.** A description's result is made from three things: documents people wrote; derived
documents with no "MatchesCriteria" in their `derived_context`; and, with `$derived`, edges that have a
justification with none in its context. None of the three depends on any candidate. (Rules read documents, never
derived edges, and their chains have no cycle, so there is no other way round.) What the fourth run writes is, for the
criteria, not there.

**What it costs.** The last run is work with no result: a description is chosen when a document just written names
one of its anchors or candidates. It is the price of a rule that allows `MatchesCriteria`, and it is in what step 6
measures. The fan-out is the other cost: a document rule over an activity with a description of 50 candidates
writes 50 documents (17 ms each, measured), and writes them again as the candidates change. `pangloss derive
dry-run` before such a rule is switched on.

**The delay** is the sum of the stages. A candidate that rests on a derived document appears after derived's run
(0.95 s median behind a save, measured 2026-11-18) and then this worker's.

**The test** is the churn test with both workers, and a rule of each kind: an edge rule through descriptions, a
document rule that allows them, and criteria that read derived documents. When every queue is empty, a rebuild of
either package finds nothing to change, and no history has gained a version.

## Conditions relative to the document

"N. N., Maximilian's secretary" in a factoid of 1495 means his secretary **in 1495**. So a value in a pattern may
come from the document that holds the description:

```json
{"type": "Person", "$incoming": [{"field": "holder", "from": {"type": "HoldsOffice", "where": {
    "employer": {"is": "…maximilian…"},
    "when": {"overlaps": {"$document": {"field": "date"}}}}}}]}
```

- **`{"$document": {"field": "date", "of": "Factoid"}}`** is the value of a field of the nearest document of that
  class that holds the description (by default, the head). A path may go through embedded objects
  (`"date.earliest"`). The field may be a literal, an embedded date, or a relation to an entity, which gives ids for
  `is`/`is_any` ("employer is the person this factoid is about").
- **Dates:** `overlaps`, `within` (with `days`), `during`, `before` and `after` compare the two dates' bounds as
  `pangloss_dates.rules` does for derived rules, fuzzy by default. They are no new search operators: a function of
  `pangloss-dates`, called when the pattern is resolved, expands them to conditions on the stored bounds. In
  Python: `pangloss_dates.criteria.overlaps(document("date"))`.
- **Checked on write:** the path must exist on the class named, with a type that fits the condition (a 422 that
  names the path). `POST /api/search` refuses `$document`: it has no document. The preview route resolves it from
  the form's current values, which the dialog sends.
- **A document with no value there:** the condition cannot hold, so there are no candidates, and the card says
  "This document has no date: the criteria need it". The condition is never dropped.
- **Evaluating:** `$document` values are resolved for each mention before it is hashed, so mentions with the same
  criteria and different dates are different groups. A change of the document's date is a write of its head, which
  marks it.
- **Migrations:** `$document` paths are field names, rewritten by renames and broken by removals, like the rest of
  a pattern.
- **In the dialog:** a value box has "from this document", listing the fields that fit by type. A date field gets
  "overlaps / within … days of / during / before / after *this document's date*". The summary reads: *holder of a
  HoldsOffice (employer: [Maximilian I], at the time of this factoid's date)*.

## The same one in several places of a document

"N. N., Maximilian's secretary, carried the letter (statement 1) and was paid for it (statement 2)." Both places
mean one person. A second, identical description does not say that: **two descriptions with equal criteria are not
one person** ("two of Maximilian's secretaries witnessed it"). Identity has to be said.

**"The same one as."** The first place holds the criteria. Every other place holds a `MatchesCriteria` with
`same_as: <the id of that part>` and no criteria of its own.

- **A property, not an edge**, as a citation's `target_id` is: an edge between two parts of one tree would make the
  read nest one under the other. Checked on every write: the part must exist in the same head, be a
  `MatchesCriteria`, and be a first place (no chains). It survives updates, since nested parts keep their ids.
- **Candidates:** the worker evaluates the first place and writes the same candidate edges to every place, so each
  field's lists on a candidate's page are right.
- **For derived rules the places are one alternative.** `exclusive` goes by the wrapper's node, so two places would
  let one justification take Waldauf for the first and another candidate for the second, and relate the two. So
  `DerivedMeta(exclusive="same_as")`: the wrapper is exclusive together with the one its field names. A small
  addition to `pangloss-derived` (the rule query returns that property, and `one_of_each` groups by it), which names
  no class.
- **Removing the first place** while others point at it: the form moves the criteria to the next place. The API
  refuses a write that leaves a `same_as` pointing at nothing (a 422 that names the field).
- **In the form:** the relation's search box offers "The one described above: *Maximilian's secretary* (statement
  1)" for each first place in this form. Pasting a description into the same document asks "the same one, or
  another with the same criteria?".
- **On the card:** "the same one as in *statement 1*", with the summary and the candidates. Its pencil edits the
  first place.
- **Resolving** puts the chosen person in every place at once.

Rejected: a hidden list of the document's unknowns at the head, with places pointing into it (one node reached
along several edges of one tree, which the read does not allow, and close to making an entity part of a document, which it never is); and counting
equal criteria in one document as one person (wrong for "two secretaries").

## Shared descriptions

Building the same criteria by hand in 200 documents is slow, and gives 200 copies that a correction must each reach.

**`Description`** is a head document with a label ("Maximilian's secretary"), `criteria`, and a page of its own. A
mention cites it: `MatchesCriteria(description=Cites[Description], criteria=<optional extra conditions>)`. The
mention's criteria are the shared ones **and** its own (both must hold; the root type is the same).

| | |
|---|---|
| **One definition** | Evaluated once for its mentions (they group by hash), and fixed in one place |
| **Editing it** | Changes the candidates of every mention, and citations are built for this: the edit raises `PanglossCitedError` unless acknowledged, each mention shows `changed_since_cited`, history keeps both versions. The worker then chooses every mention that cites it |
| **Who may edit** | Anyone logged in, with the acknowledgement. Finer permissions are the open item in `TODO.md` |
| **Deleting it** | Refused while it is cited, unless an admin says `"removals"` |
| **Its page** | Says first: "A description used by 214 mentions. It does not say that they are one person." It lists its mentions and its candidates, and has no incoming lists of its own. A description with `$document` conditions has no single result: its page says "the candidates depend on each document" |
| **Not an entity** | It asserts nothing, and nothing is said about it. It is a document that is cited, which keeps "documents contain; entities are referred to" true. Listed under its own type, left out of search everything unless the project asks (`global_search`) |
| **Not reviewed** | No `ReviewMeta`: it is always published. Otherwise a published mention could cite an unpublished description |
| **`$document` in it** | Resolved against each citing document. A document that cites one must have the fields it names (checked when cited) |
| **Narrowing** | "Maximilian's secretary, *in 1495*": the summary shows both, *Maximilian's secretary* + date in 1495 |

**Copy beside Use.** The dialog's "Start from" menu lists the shared descriptions, each with **Use** (cite) and
**Copy** (the criteria become the mention's own, with no link).

## Identical criteria, evaluated once

This matters most for imported data, where hundreds of mentions have the same criteria.

- **The canonical form,** from which `criteria_hash` is made: snake_case keys, keys sorted, the members of `is_any`,
  `in` and `$all` sorted, empty conditions dropped, values in their stored form, the root type included. Two
  patterns that mean the same but are written differently (a `$not` of `ne` against `eq`) are not found equal. The
  result is still right, only evaluated twice.
- **The worker groups in memory** at each run, after resolving merged ids and `$document` values. The stored hash,
  of the pattern as written, is for finding duplicates.
- **A group is evaluated once**, without rule 2. Each mention's result is that result less the entities its own
  head names: a set difference in Python.
- **A new mention** whose group has a current result (none of its heads pending) is given a copy. If the copy is a
  moment stale, a later run corrects it, since the write that made it stale left a mark.
- **In the interface:** the dialog says "The same criteria are used in 12 other documents", and offers to make
  them one shared description, for the user to confirm.

## Migrations that make a pattern invalid

A stored pattern names classes, fields, enum values and wrappers, so a migration can make it wrong.
`pangloss_history.upgrade` already brings a stored version of a document forward through the migrations, one change
at a time. Patterns get the same treatment, with the walk in one shared place
(`pangloss_models.migrations.patterns`), used by migrations and by history (so that restoring an old version
upgrades the patterns in it).

**When:** in `pangloss migrate`, through the app hook: an app is given each change as it is applied, and rewrites
its own stored data. A migration is not a user's edit, so this writes no `PGUpdate`.

| Change | What happens to a pattern |
|---|---|
| `RenameModel` | `type` and the classes named in `$incoming`, `$somewhere` and `$spaces` are rewritten; so are a wrapper named in `through` and an edge model named in an `edge` condition |
| `RenameField`, `RenameRelation` | The keys of `where` on that class and its subclasses, `field` in `$incoming`, `order_by` and `$document` paths are rewritten; so are the keys of the `where` of a `through` step (the wrapper's own values) and of an `edge` condition (the edge model's) |
| `RenameEnumMember` | Nothing (the value is stored, not the name) |
| `AlterEnumMemberValue` | The values in `eq`/`in` conditions are rewritten |
| `AlterLiteralType` | The values compared are converted, as history converts them. One that cannot be converted makes the pattern **broken** |
| `AlterCardinality`, `AlterReverseName`, `AlterEdgeModel`, `WrapRelation`, `UnwrapRelation`, `ChangeWrapper` | Nothing, or the wrapper's name in "Through" rewritten |
| `RemoveField`, `RemoveRelation`, `DeleteModel`, `RemoveEnumMember`; `AlterRelationTarget` that leaves a nested type out | **Broken.** The condition is never dropped: dropping "employer is Maximilian" would widen the description to every secretary |
| `RunPython`, `RunCypher` | Unknown. Every pattern is checked again afterwards, and a migration may call `pangloss_criteria.rewrite(function)` |

After the migration every pattern is checked again with `check_match`, and every description whose classes the
migration touched is marked pending.

A key of an extension (`$derived`, `$derived_document`) is the extension's own: the walk leaves it as it is, and the
check afterwards finds one that no longer holds.

**A broken description** is no longer evaluated. It keeps its last candidates, marked "out of date since migration
*0021*". It is listed by `pangloss criteria check` and on a page of broken descriptions, and opens in the dialog
with the failed condition in red. Saving it again is an ordinary update. Reads never fail on one.

## The API

| Route | |
|---|---|
| `POST /api/criteria/preview` | `{criteria, document?, field?}` gives `{count, candidates: [5 ReferenceViews], tooBroad}`, under the rules of an evaluation (so not simply `/api/search`). Open to anyone who may write |
| `GET /api/criteria/{id}/candidates?page=` | All the candidates of one description, in pages |
| `GET /api/criteria?type=&q=&page=` | Descriptions, by the type they describe and their wording |
| `GET /api/criteria/similar/{id}` | Others with the same `criteria_hash` |

The SDK gets each (`pangloss_criteria.preview(...)` and so on), with `settled()`, and the contract tests its rules
ask for. A client never calls `set_computed`.

## The interface

A module of `pangloss-criteria` (`interface/`), with `view_card` and `edit_card` set by the class's
`InterfaceMeta`, as `Unreconciled`'s are. Every string is a `t()` slot, in English, German and French. Every entity
shown is a `ReferenceChip`.

### In a form

- **The relation's search box** offers "+ Describe instead…" under the results (where the buttons of reified
  relations are), and the field's type menu lists "Matches criteria".
- That opens a **dialog** (the pattern of `ReconcilePanel` and the create-entity type dialog), holding:
  - the **type** described: a `TypeGrid`/`TypeMenu` of the relation's classes that allow it, skipped when there is
    one;
  - "**Start from**": the shared descriptions, each with Use and Copy;
  - a **wording** box;
  - the **search form** of that type: `SearchPanel`'s `NodeFields`, taken out of the list page's sliding panel into
    a component both use, with no Order by and no saved searches. A value box has "from this document";
  - **the result**, run a moment after the last change, as the list's search is: up to 5 chips and "N candidates
    found", or "No candidates yet: it will update as data is added", or "Too broad: N found, at most 50 are
    linked". A `far` description with no anchor is warned of here (✅ 2026-12-16, from the preview's `reach` and
    `anchored`: "These criteria may be slow to keep up to date", saying that they reach through other items and name
    no entity to start from, so that they are checked against every possible candidate whenever something they depend
    on is saved; and too broad is said against the cap, "Too broad: N found, more than the 50 a description links",
    from `maxCandidates`; the same on the page of a shared description and its form);
  - Done / Cancel.
- **Closed**, the card is a head bar ("Matches criteria", the reified-relation tint) with the summary and a pencil,
  then the preview's 5 candidates, marked as not saved yet.
- **Editing a saved one** needs the pattern turned back into the form's state. The form keeps a richer state
  (`NodeSearch`, with the labels of the entities picked), and only the compiled `Where` is stored. So a decompiler,
  `whereToForm(match)`, is written beside `compileSearch`, and the labels come from `/api/references`. A pattern the
  form cannot show (written in Python with something the form lacks) opens read-only, with the JSON and a message.
  A round-trip test (`compileSearch ∘ whereToForm` is the identity on what the form makes) keeps the two in step.
  The form's state has flags since 2026-11-18 (`NodeSearch.flags`: "derived: yes / no"), which the decompiler
  gives back. A `through` step with conditions, a condition on the last edge alone (`edge`) and a `via` with a
  wrapper item are not in the form, so a pattern with one opens read-only (a `via` of edge models is, since 2026-12-16).
- **Pasting** a description (the clipboard) drops its computed fields.

### In a view

- **The card:** a head bar with "Matches criteria", the wording in quotation marks, the summary; then the
  candidates as chips (5, then "and N more", which opens the paged list); and "N candidates · updated …" in small
  text. Too broad: the count and no chips. Pending: "Finding candidates…". Broken: "out of date since migration …".
  A deleted entity in the criteria: "names a deleted entity".
- **A derived document never holds one** (no description in a template), so its page, which has no editing, needs
  nothing. It can be among what makes someone a candidate: the short summary on the candidate's page is the same.
- **On a candidate's page** the document is in the ordinary lists of what refers to them, marked **"identified as
  candidate"**, followed by the summary in short form, so the reader sees by what it was matched: *carried out by ·
  identified as candidate · Person · holder of a HoldsOffice (office: [Secretary], employer: [Maximilian I])*.
- **The summary** is made by one function used everywhere (`describeCriteria`), from the pattern and the translated
  names of fields and types: a sentence, with entities as chips and nesting in brackets. Past about 120 characters
  it is cut with "…", with the full text on hover and in the dialog.
- **Resolving:** a button on the card, "This is…", shows the candidates. Choosing one puts it in the description's
  place, in every `same_as` place too, as reconciling an `Unreconciled` does (an update of the document). The
  criteria stay in the document's history.

## Other parts of Pangloss

| Part | What happens |
|---|---|
| History | Computed fields are in no diff, comparison or restore; `computed` events are not recorded. A restored version is evaluated again after it is saved. Patterns in old versions are upgraded with `migrations.patterns` |
| Search | Sees through to the candidates by default; "Through" leaves them out. Criteria never pass through descriptions |
| Derived edges | `qualify` and `exclusive`, reading only the candidates everyone sees. A change of candidates marks `derive`. **Fan-out to watch:** a pair rule over an activity with a description of 50 candidates makes 50 times the facts, which change whenever the candidates do. `pangloss derive dry-run` before a rule is switched on |
| Derived documents | Made through a description only by a rule that allows it, and then not read by criteria. Read by criteria otherwise. Hold no description. [Above](#with-derived-edges-and-documents) |
| Review | An unresolved description is not a task of review: it is a finished statement of what the source says. A change of review status marks |
| Merges | Candidate edges are not moved. Those to the absorbed entity are removed and their heads marked; the worker evaluates again, since the survivor may now fit or not |
| Deletion | A candidate can be deleted. An entity the criteria **name** that is deleted makes them match nothing: the card says so, and `check` lists these. Nothing is shown on the named entity's page |
| Identity clusters | Candidates join none |
| Citations | `Cites` on a reified relation works today. A computed change is no new version, so it changes no `changed_since_cited` |
| Label templates | A placeholder that reaches through the relation gives the wording (or the summary), never the candidates' labels: a label is filled on save, and the candidates change without one |
| RDF | Candidates are left out of the dump by default (they are not assertions). `RDFMeta` can include them as `pangloss:candidate` |
| Usage | A person who is only a candidate is not "referred to" for `Usage(include_only_when_referenced=…)`. Nor is one named only by derived documents (built, by class) |
| Bulk load | Writes the description and no candidates; `rebuild` afterwards |
| Stubs, TS types, language server | Know `Computed()` and the generic stand-in |
| Admin | `rebuild` as a job |

## Where the code goes

`pangloss-criteria` is a package of its own, since it has everything an app can have. (`pangloss-library` is for
ready-made models with no machinery.) It `requires` nothing: it goes through the models and the kit's operations.

| Where | What |
|---|---|
| `pangloss-criteria` | `MatchesCriteria`, `Description`, `CriteriaMeta`, `NoCriteria`, `SearchPattern` and its codec; hashing, `shape`, `reach`, `anchors`; the worker; `/api/criteria/…`; `pangloss criteria …` and the admin job; the migration rewrites; the interface module (dialog, cards, summary); translations |
| `pangloss-models` | `Computed()` in the generated models (`Where` too), the export, stubs and TS types; generic stand-ins; `before_refs` for a kind of pending work; the app hook in `migrate`; `migrations.patterns`; `exclude_wrappers` in `Match`, handed to extensions and to `search.head_conditions` |
| `pangloss-cypher` | `operations.set_computed`; computed edges in an update (carried over), a merge (removed, heads marked), `delete_node` and usage (not counted: `fragments.asserted`); `fragments.edge_visible` in the document read, `read_incoming` and the search compiler; `exclude_wrappers`, the head conditions and compiling from an anchor in the search compiler; `pending.mark_written(less=)`; `before_refs` on update. (The mark on a change of review status is built) |
| `pangloss-derived` | Rules follow a computed edge only if everyone may see it; `exclusive` tested on a reified relation, and by a field (`exclusive="same_as"`); the head condition on `derived_context`; no stand-in and no class with a computed relation in a `Template`. For `$derived` in criteria: the key honours `exclude_wrappers`, and the worker marks the entities whose facts change (ends and qualifiers) |
| `pangloss-dates` | The date conditions of `$document` (`pangloss_dates.criteria`) |
| `pangloss-history` | Computed fields left out of diffs and restores; patterns upgraded |
| `pangloss-testing` | Conformance tests of everything in the `Computed()` table and of `exclude_wrappers`, on both backends |
| `pangloss-sdk` | The criteria routes and `settled()` |
| `pangloss-lsp` | `Computed()` and the stand-in in `pangloss check` |
| `interface-core` | The search form's fields as a component a dialog can hold; `whereToForm`; computed fields read and not edited; a `live()` feed for a pending card |

## Steps, each working alone

1. **`Computed()` in the core.** Everything in [its table](#computed-what-the-server-keeps-up-to-date) but
   visibility: the marker, the models, export, stubs and TS types; `set_computed` with its version check; the
   `computed` event; history; no reference (deletion, usage); merges; carried over by an update; no stand-ins.
   Conformance tests on both backends.
2. **`SearchPattern`**: the codec, the check of a stored pattern and what it refuses, `exclude_wrappers` in the
   search compiler, resolving merged ids in a pattern.
3. **`pangloss-criteria`: the class, the mark on save, and a first worker** that evaluates in full every
   description inside a saved head (claiming, `set_computed`), with the cap, rule 2, and the two results with
   `fragments.edge_visible`. **The edge test is measured on the scratch database before it is kept.** `settled()`.
   Python and API tests, with the class written in the annotation.
4. **Generic stand-ins**, `CriteriaMeta` and `NoCriteria()`. The demo gets `CriteriaMeta` on `Person`, and a
   migration (after `0022_derived_factoid`). The stand-in is offered in the fields of `Factoid`'s statements, and
   not in a `Template`.
5. **Keeping up with other writes**, by full evaluation first: marking by class, `before_refs`, a test that a
   change of review status is followed (the mark is built), and the churn test.
6. **With `pangloss-derived`** ([above](#with-derived-edges-and-documents)): rules follow only the computed edges
   everyone sees; `exclusive` on a reified relation, tested with `CoParticipants`; a document rule with and without
   `allow=[MatchesCriteria]`; no description in a `Template`; `search.head_conditions` and derived's condition on
   `derived_context`, **measured on the scratch database before it is kept**; `idle()`; the churn test with both
   workers. The demo's rules are run against a description (`siblings`, `GaveTo`, `CoParticipants`).
7. **Evaluation from the anchor**, grouped by shape; seeded evaluation; `reach`, `anchors`, `shape`; choosing;
   `explain`, `rebuild`, `check`, `status`. Measured again on the scratch database, and on Neo4j.
8. **The interface**: the shared search form, the dialog, the preview, the cards, the summary, the decompiler,
   resolving. `e2e/COVERAGE.md`, the dev-mode test.
9. **`same_as`** (with `exclusive="same_as"` for rules), and grouping identical criteria.
10. **Migrations of stored patterns**: the shared upgrader, the app hook in `migrate`, broken descriptions and
    their page.
11. **Shared descriptions**: `Description`, cited, with extra conditions; "Start from", Use and Copy; the offer to
    share identical criteria.
12. **Conditions relative to the document**: `$document`, the date conditions, the write check, "from this
    document", the summary.
13. **`$derived` in the criteria**: the option handed to extensions, the condition on `context_labels`, derived's
    marks (ends and qualifiers), the churn test with both workers. Measured first.
14. The RDF rule, the admin job, the docs (`status.md`, a guide page, the "Matches criteria" table of
    `derived-edges-and-documents.md` as built), the Pangloss skill.

## Who builds each step

Added 2026-11-19, at the user's request, after step 4: which agent suits each of the steps that are left. The agents
are those of `.claude/agents/`: **`builder`** (Opus: builds decided work from a written brief, with its tests, and
does not commit) and **`test-runner`** (Sonnet: runs tests and reports what failed). **Main** is the session that
holds the plan (Fable).

The same division holds for every step:

- **Main** settles what the plan leaves open, makes any change to a core write or read path, takes the measurements
  the plan asks for "before it is kept" and decides on them, writes the briefs, reads each diff that comes back,
  writes the step's "As built" section, and commits.
- **`builder`** builds what is decided: the package's own code from a brief, the tests, the demo's changes with
  their migration and stubs, the guide, `status.md` and the skill.
- **`test-runner`** makes every run: a file while building, and `./run_tests.sh` before the commit.
- **`Explore`** (on Sonnet or Haiku) answers "where is this done, and what reads it" before a brief is written.

A step is for `builder` when a brief can say all of it. It stays with main when what to build depends on what is
found on the way, or on a number.

| Step | Mostly | Main keeps | To `builder` |
|---|---|---|---|
| 5. Keeping up with other writes | Main, then `builder` | `before_refs` inside an update, and marking by class reached: both are core write paths, and the marks decide whether the worker is exact | The churn test from a brief; the test that a change of review status is followed |
| 6. With `pangloss-derived` | Main | `search.head_conditions` and derived's condition, measured on the scratch database, and what to do if it measures badly (the user's choice); `exclusive` on a reified relation, which was read and never run | The demo's rules run against a description; the document rule with and without `allow=`; `idle()` and its tests |
| 7. Evaluation from the anchor | Main | The second way to compile a pattern, `reach`, `anchors`, `shape`, and why the result is still exact; the measurements on Memgraph and Neo4j | `explain`, `rebuild`, `check`, `status` as commands with their tests and `guide/cli.md`, once the functions under them exist |
| 8. The interface | `builder`, in parts | The split into parts and the order; the review of each against the interface's rules (Solid 2.0, Tailwind, chips, the styling rules in memory); what the dialog and the cards show, with the user | Each part from its own brief: the search form's fields as a component a dialog can hold; `whereToForm` (the decompiler); the dialog with its preview; the cards and the summary; resolving ("This is…"); translations; the browser tests, `e2e/COVERAGE.md` and the dev-mode test |
| 9. `same_as`, and grouping identical criteria | `builder` | The write check of the three forms; `exclusive="same_as"` in derived's store | The field, its validator and tests; grouping by `criteria_hash` in the worker, with a test that the result is the same as without it |
| 10. Migrations of stored patterns ✅ | Main, then `builder` | The app hook in `migrate`, and whether a migration is one transaction on both backends (not yet known) | `migrations.patterns` (the walk over a pattern, one change at a time) with a test for each kind of change; broken descriptions and their page |
| 11. Shared descriptions ✅ | `builder` | How a citation's acknowledgement meets the carry-over of step 1 (a changed `Description` starts its citers empty) | `Description`, the citation with extra conditions, "Start from", Use and Copy, the offer to share identical criteria: model, API and interface as separate briefs |
| 12. Conditions relative to the document | Main, then `builder` | `$document` in the compiler and in the stored pattern's check; what it does to `shape` and to the marks (a document's own change now changes its descriptions' results) | The date conditions in `pangloss_dates.criteria`, the write check, "from this document" in the dialog, the summary |
| 13. `$derived` in the criteria | Main | All of it but the tests: it is measured first, it adds marks to derived's writes, and "`$derived` stays refused" is its fallback | The churn test with both workers, from a brief |
| 14. RDF rule, admin job, docs, skill | `builder` | A reading of the docs against the code | All of it. The session that runs this step could itself be on a cheaper model |

What this is worth is not known: no step has been built this way yet. Steps 1 to 4 were built by main alone. Two
cautions from that: a brief costs something to write and its result has to be read, so a small change that touches
several core files is cheaper done directly; and a report from an agent is a claim, checked against the diff and a
run of the tests.

## What is not yet known

These can only be settled by building and measuring. Each says where.

| Unknown | If it goes badly | Step |
|---|---|---|
| The cost of `edge_visible` in the document read, the incoming lists and the search | Fall back to one result of published documents only. Then a factoid in review makes nobody a candidate until it is published, and derived needs no special rule | 3 |
| Making a generic stand-in at `initialise()` (read, not prototyped) | The class written in the annotation, field by field | 4 |
| Carrying computed values over in an update, and merges leaving them out: both change core write paths | Candidates emptied on each save and refilled by the worker | 1 |
| The head condition on `derived_context`: a test of a list on the head of every document a criteria search passes | Criteria read no derived document at all (a test of the head's labels, as `block=` by head class, which measured as free). That goes against D10, so it is the user's to decide. A converted document would then be read, context or not | 6 |
| `exclusive` on a reified relation with a list of targets (read in the code, never run) | The exclusive test written for it in `store.one_of_each` | 6 |
| The runs with no result after a document rule that allows descriptions | Such rules are warned of at `initialise()` | 6 |
| Evaluating from the anchor through wrappers (the prototype had none), and everything on **Neo4j** | Seeded evaluation, at 8 to 28 ms a description | 7 |
| Whether a migration is one transaction on both backends, for the app hook | The rewrite of patterns as a step after the migration, with `check` as the guard | 10 |
| `$derived` restricted to seeds, and the extra marks in derived's writes | `$derived` stays refused | 13 |

Also not measured: the mark in a save (derived's was 0.1 to 0.9 ms), `before_refs` inside an update, writing
candidate edges, the delay from a save to the candidates on the page, and saves while the worker runs.

## Not in this plan

- **A lens** (reading under chosen authors, sources, certainty), from the discussion record.
- **Weights** for each candidate (1/k in a network export): `pangloss derive graph` could use the count later.
- **Turning existing singleton people into descriptions** in bulk: a script or an admin job, once the class exists.
- **A shared description as an entity** (the record's "hub"). A cited document is in the plan instead.
- **"The same N. N." across documents**: a claim that parts of two documents are one, like `SameEntity` for parts.
- **`$same_as` in criteria.** Later it could be allowed as `far`, depending on every class with an
  `IdentityClaim()` field.

## Decisions

The user's, 2026-11-17. The options of each question are in the
[draft](../notes/matches-criteria-draft-2026-11-17.md). Q23 to Q28 came from the check against the code.

| Q | Decided |
|---|---|
| Q1 | A field takes a description by a setting on the entity class (`CriteriaMeta(allowed=True)`), with `NoCriteria()` to opt a field out |
| Q2 | `MatchesCriteria`, shown as "Matches criteria" |
| Q3 | A reified relation whose `target` is computed |
| Q4 | Ordinary searches see through to the candidates by default; "Through" leaves them out |
| Q5 | `qualify`: derived rules read through descriptions, with "MatchesCriteria" in the context |
| Q6 | Two results: what everyone sees, what a logged-in reader sees |
| Q7 | At most 50 linked (a setting), the full count stored, "too broad" shown, saving allowed |
| Q8 | Entities the same document names are never candidates |
| Q9 | "This is…" puts the chosen entity in its place (in every `same_as` place); the criteria stay in history |
| Q10 | Not a task of review |
| Q11 | Conditions relative to the document are in the first version (`$document`) |
| Q12 | The ids the criteria name are kept for the worker only; nothing on the named entity's page |
| Q13 | A new package, `pangloss-criteria` |
| Q14 | In the ordinary lists of a candidate's page, marked "identified as candidate" (not "possibly"), with the criteria in short form |
| Q15 | The summary is a sentence, with entity chips and brackets |
| Q16 | The dialog's preview runs a moment after each change |
| Q17 | "The same one as" (`same_as`) |
| Q18 | A shared `Description`, cited, with the mention's own extra conditions; Copy beside Use |
| Q19 | Anyone logged in may change a shared description, with the citation's acknowledgement |
| Q20 | A migration that removes what a pattern needs makes it broken; its last candidates kept, marked out of date |
| Q21 | The dialog offers to make identical criteria one shared description |
| Q22 | A save only marks; the worker evaluates; the card shows "Finding candidates…" until the result arrives |
| Q23 | A merge leaves computed edges out: none moved or recorded, no new versions, not counted |
| Q24 | An entity that is only a candidate can be deleted |
| Q25 | `seen_by` on each computed edge, tested by one fragment in the read, the incoming lists and the search; two counts; to be measured |
| Q26 | Derived rules read only the candidates everyone may see |
| Q27 | An update carries the candidates over where the description is unchanged |
| Q28 | `$same_as` refused in criteria. `$derived` allowed, under three rules, in a step of its own |

Three smaller choices were made by the author under the user's "your recommendations", and are easy to reverse:
**one kind of pending mark** (not a second for "a head that holds a description"); **the count over the cap is
approximate** until a rebuild; **a `Description` is not reviewed**.

Taken in the other plan ([derived-edges-and-documents.md](derived-edges-and-documents.md)), 2026-11-17, and
followed here:

| | Decided |
|---|---|
| D8, D17 | A reified relation is transparent for rules unless its class says otherwise. `MatchesCriteria` says `qualify` |
| D10 | Criteria read derived documents, except those resting on a description |
| D19 | A converted document keeps its `derived_context`, and the exclusion still applies to it until its author clears it |
| Rule 2 there | A document rule reads through a description only with `allow=[MatchesCriteria]`. No `MatchesCriteria` in a `Template` |

**Calls of the author in the review of 2026-11-19, to confirm:**

1. **`exclusive=True`**: the candidates of one description are never related to each other by a rule. (And
   `exclusive="same_as"`, so that the places of one description are one alternative.)
2. **The exclusion is a condition on the head's `derived_context`**, given by `pangloss-derived` through a general
   hook of the search, not a test of the class. If it measures badly, the choice is the user's (the first row added
   to [What is not yet known](#what-is-not-yet-known)).
3. **Computed literals are in `Where`**, so a rule or a search can ask for descriptions with few candidates.
4. **`settled()` waits for the head's own mark**, and `idle()` for every queue.

## As built

The plan above stays as it was written. This says what of it is built, and where the code differs.

### Step 1: `Computed()` in the core ✅ (2026-11-19)

Everything in [its table](#computed-what-the-server-keeps-up-to-date) but visibility (step 3). On both backends.

| What | Where |
|---|---|
| The marker `Computed()`, and `is_computed(definition)` | `pangloss_models.markers`. Exported from the root with `ComputedTarget` and `ComputedWrite` |
| Which fields of which models; `has_computed()`, `has_computed_relations()` | `pangloss_models.computed` |
| Not in `Create`, `Update`, `CreateDB`, `UpdateDB`; a value sent back is taken out before the check | `ModelKind.skip_computed` (`kinds.py`), `without_server_keys` |
| The export says `computed: true`, and the interface's export `readOnly: true` (a form leaves a read-only field out, the item's page shows it) | `export.py`, `pangloss_interface.meta` |
| `set_computed(node_id, values, based_on_version=None, *, less=())` and `set_computed_batch(writes, *, less=(), then=None)` | `pangloss_cypher.computed`, in `operations` |
| An update carries what was computed over | `computed.before_replace`, `carry_over`, called by `replace_head_in` |
| A merge and a delete take the computed edges to the entity away, and mark their heads | `computed.drop_edges_to`; an undo of a merge marks with `mark_heads_with_edges_to` |
| No reference | `fragments.asserted(edge)`; `fragments.reference(edge)` and `counted_edge` apply it only if some model has a computed relation |
| `pending.mark_written(..., less=)` | `pangloss_cypher.pending` |
| The event `computed` | `WriteEvent.op`; `pangloss-history`'s listener leaves it out |

**How the code differs from the plan, or says more than it:**

- **"Unchanged" is decided by a basis.** A node whose class has computed fields is written with `pg_computed_basis`: a
  hash of its class, its own values and everything below it (what it refers to by id; a nested node by what it says,
  not by its id). An update carries over what was computed for a node of the new tree that has the same id and the
  same basis. The plan said "whose other fields are unchanged": the basis also covers what is below the node, so a
  description whose citation of a shared `Description` changes starts empty. A project with no computed field writes
  no such property and reads nothing more in an update.
- **A head's own computed fields** are kept by the same rule, and the head's basis is of the whole document: any
  change to the document starts them again.
- **A delete of an entity takes its computed edges away too**, as a merge does, and marks their heads. The plan said
  only that a candidate can be deleted. Without this a read would show a deleted entity as a candidate until the
  worker had run.
- **`set_computed` leaves a deleted or merged entity out** of what it writes (the worker's result may be a moment
  old), and refuses a target that is not an entity or is not there (`PanglossWriteError`, nothing written). It writes
  nothing to a deleted head, and says so (`False`).
- **A relation is given as a list of ids**, or of `ComputedTarget(id, seen_by=)`, which says who may see the edge
  (`everyone`, the default, is not stored; `logged_in` is). Reads do not test `seen_by` yet: that is step 3.
- **The batch form** is for a worker: several writes in one transaction, and `then(tx)` awaited in it (to complete
  its claims).
- **Two writers of one head.** `set_computed` writes to the head node (`SET head.id = head.id`) after taking its lock
  (`Dialect.before_replace`), so that it and an update cannot both go ahead: on Memgraph the second is run again, on
  Neo4j it waits. The version is read after that.
- **A computed field must be able to be empty**: a relation that is a list or optional, a value with a default or
  optional. Anything else, or `Computed()` on an embedded object or an annotated value, is a `PanglossModelError`.
- **A computed relation is to entities.** The document read follows forward edges to entities only, so one to a
  document would not be read: `set_computed` refuses it.
- **Marking a field `Computed()` is no migration** (`computed` is not in the snapshot's data).
- **The merge's own queries** (what refers to the absorbed entity, the counts of a preview, stray references) test
  `asserted` always: they are of one entity's edges, and are made when the module is loaded, before the models are
  known.

Tests: `pangloss-models/tests/test_computed_fields.py` (31), the conformance suite's `test_computed.py` (36, on both
backends), one in `pangloss-interface/tests/test_interface_meta.py`.

Not measured yet: what `set_computed` costs (the plan's "writing candidate edges"), and the one read more in an
update of a document whose classes have computed fields.

### Step 2: `SearchPattern`, and a search that leaves wrappers out ✅ (2026-11-19)

| What | Where |
|---|---|
| `Match.exclude_wrappers`, checked (`check_excluded`) and compiled (`Compiler.path_allowed`, `node_allowed`), on both backends, through the API and the SDK | `pangloss_models.search`, `pangloss_cypher.search_query`, Neo4j's `search.py`; [structured-search.md](structured-search.md), "A search that leaves wrappers out" |
| `conditions_of(checked)`: every condition of a checked search, at any depth | `pangloss_models.search` |
| `operations.survivors_of(ids)`: the survivor of each id that is a merged entity | `pangloss_cypher.read_functions` |
| The package `pangloss-criteria`, with `SearchPattern` and its codec (`format: "search-pattern"`, stored as JSON text with its keys in order) | `pangloss_criteria.pattern` |
| `check_stored(pattern, allowed, exclude_wrappers)`: the check of a pattern that is to be stored | the same |
| `ids_named`, `with_ids`, `resolve_merged` | the same |

**How the code differs from the plan, or says more than it:**

- **A stored pattern is `{"type", "where"}` and nothing else.** `order_by`, `exclude_wrappers` and a page are of a
  search that is run, and are refused in one that is kept (the evaluation says which wrappers are left out).
- **In Python it takes a `Model.Where`, a `Match`, the JSON, or its own text.** With the typed search as built,
  what refers to an entity is written `IncomingFrom(where=HoldsOffice.Where(...), field="holder")`, not the
  `Incoming(field=, from_=)` of the example at the top.
- **The root type** must be one of the classes allowed or a class below one. A class above them (an abstract
  `Agent` where a `Person` is described) is refused: it would find what cannot be put in that place.
- **Refused in a stored pattern**, each with the path of the key and why: `$same_as`, `$var`, `$is`, and for now
  `$derived` (step 13) and `$document` (step 12). An id that is no UUID is refused with its path too.
- **`exclude_wrappers` also covers the classes below a wrapper**, `$mentions` and `$somewhere`, and `exists`. The
  plan named only where the compiler handles wrapper paths.
- **Handing the option to search extensions** is `compiler.excluded`. No extension reads it yet (step 13 does), and
  `search.head_conditions` is step 6.
- **`resolve_merged` asks the backend** (`survivors_of`), and gives the pattern as it is on a storage that has no
  such operation (the SDK, where nothing is evaluated).

Tests: `pangloss-criteria/tests/test_criteria_pattern.py` (33), `tests/live/test_criteria_pattern_live.py` (5, both
backends), seven more in the conformance suite's `test_search_wrappers_live.py`, five in
`pangloss-models/tests/test_search_match.py`, one each of the API route and the SDK's request.

### Step 3: the class, the mark on save, and a first worker ✅ (2026-11-19)

| What | Where |
|---|---|
| `MatchesCriteria[T]`, with its migration (`0001_initial`: the class, and its label index) and stub | `pangloss_criteria.models` |
| Which heads can hold a description, and the mark (`hooks.pending_work`, kind `criteria`) | `pangloss_criteria.holders` |
| Evaluating criteria in full, under the five rules | `pangloss_criteria.evaluate` |
| The worker; `run_pending()`, `settled(head_id, timeout)`, `pending_status()` | `pangloss_criteria.worker` |
| The worker as a background task of the server (`CRITERIA_WORKER_IN_SERVER`); `pangloss criteria status`, `worker` | `api.py`, `cli.py` |
| `operations.search_ids(cls, pattern, *, limit, see_unpublished, without, among)` | `pangloss_cypher.read_functions`, `search_query.build_search_ids_query` |
| `fragments.edge_visible(edge)`, and `seen(edge)`, which is nothing unless some model has a computed relation | the document read, what refers to an entity, what wrappers hold, the search compilers (both backends), the facets of a list |
| `@read_validator`: what a class says of a read, run on the data its `View` is made from | `pangloss_models.write_checks` |
| `classes_stood_for(model, "T")`: what a generic's type variable stands for in the use a generated model was made for | `pangloss_models.initialise_models.builder` |

**How the code differs from the plan, or says more than it:**

- **The package needs a backend that runs Cypher** (`requires = {"cypher"}`), and depends on `pangloss-cypher`. The
  plan said it would require nothing. Writing goes through `set_computed` and searching through `search_ids`, but
  the worker claims from the kit's queue and reads the descriptions of the heads it claims with three queries of its
  own, through `pangloss_core.backend`, as derived's worker does.
- **Not yet in the class:** `same_as` (step 9), `description` (step 11), `DerivedMeta` (step 6), the interface's
  cards (step 8). So for now a description must have `criteria`. `anchors`, `reach` and `shape` are declared and
  empty until step 7; `criteria_hash`, `names` and `depends_on` are filled.
- **`candidate_count_everyone` is `Computed()` and a `DBField`**: stored, and in no model a client reads. A view has
  `candidate_count` only, which a `@read_validator` of the class makes the reader's own. That decorator is new in
  the core (the plan did not say how a view would give one count).
- **A validator of what is written that refuses is now a 422.** A `ValueError` raised by a `@create_validator` or
  `@update_validator` reached the API as a 500. `write_functions.to_db_model` makes it a `PanglossWriteRefused`
  with the path of the part it is about (`["body", "carriedOutBy", 0]`), for every class, not only this one. In
  Python `save()` raises that, where it raised pydantic's `ValidationError`.
- **A mark of a head that is claimed takes the claim off it** (`pending.mark`). A description whose result was
  refused because its document was saved meanwhile was pending again, but still under the old claim, and so waited
  for the lease to run out (30 s). This holds for derived's queue too.
- **Evaluation asks for ids** (`search_ids`): the count, and the first by label with id, type and label, as rows.
  Rule 2 is `without=` in the query, so the counts leave out what the document names. The two results are two
  searches, one as each reader.
- **A pattern's keys are kept in order** (`SearchPattern`), so that what is worked out of it (`names`, the hash) is
  the same before and after it is read back from the database. Without this an unchanged description lost its
  candidates on its first update: its basis had changed.
- **Which classes are marked:** those that can hold a description, through nested documents, wrappers and embedded
  objects, not through a citation. The classes the criteria can reach are step 5.
- **Only the descriptions inside a written head are evaluated**, each in full. A deleted head is not evaluated; it
  is when it is brought back.
- **Broken:** criteria that no longer pass the check are given `broken` (the reason) and keep their candidates.
- **The plan's Memgraph trap again:** a list of maps made by a comprehension over collected nodes gave the first
  node for each of them. `search_ids` returns rows.

**Measured: `edge_visible`** (2026-11-19, the scratch Memgraph on :7690, 1,026,342 nodes, the demo's models; medians
of 5 to 9 runs after one to warm up; `pangloss-demo/benchmarks/edge_visible_benchmark.py`). Each read with the test in its
query, against the query as it was:

| | Logged in | Not logged in |
|---|---|---|
| 50 factoids read | 87.2 → 86.2 ms | 71.3 → 75.8 ms |
| A person with 6,234 edges read | 380 → 452 ms (+19%) | 12.4 → 14.9 ms (+20%) |
| 25 people read | 67.5 → 68.4 ms | 109 → 99 ms |
| Activities carried out by one person | 7.1 → 7.3 ms | 7.9 → 7.7 ms |
| Factoids that mention one person | 484 → 489 ms | 21.6 → 21.5 ms |
| People referred to by an activity of one person | 207 → 214 ms | 210 → 253 ms |
| Activities that anyone carries out | 7.6 → 8.4 ms | 7.7 → 7.8 ms |

Most of it is within what the runs vary by. It costs something only where one entity's thousands of edges are each
tested (a fifth more). **Kept**, and applied only when some model has a computed relation, so a project without
descriptions has the queries it had. That database has no computed edges: this is the cost of the test, not of
candidates.

Tests: `pangloss-criteria/tests/test_criteria_models.py` (18), `tests/live/test_criteria_worker_live.py` (23) and
`test_criteria_api_live.py` (3), on both backends; the conformance suite's `test_search_ids_live.py` (6);
`pangloss-models/tests/test_read_validator.py` (7).

Not measured: the mark in a save, a batch of the worker, and the delay from a save to the candidates.

### Step 4: generic stand-ins, `CriteriaMeta` and `NoCriteria()` ✅ (2026-11-19)

| What | Where |
|---|---|
| A `hooks.StandIn` may name a generic wrapper with one type variable: the relation takes its use with the entity classes it stands for | `pangloss_models.hooks`; `stand_in_options`, `generic_stand_in_use`, `computed_only_type_vars` in `initialise_field_definitions.py` |
| A use of a generic first made while the fields are analysed is given what the others have had (rebuilt, its fields defined, in the order of the models) | `ModelRegistry._initialise_models` |
| `CriteriaMeta(allowed=True)` (the slot `_criteria_meta`), `NoCriteria()`, and the check that the app is installed | `pangloss_criteria.meta`, exported from the root |
| No template of a derived document writes a stand-in or a wrapper with a computed relation | `pangloss_derived.templates.left_to_people` |
| The demo: `CriteriaMeta(allowed=True)` on `Person`, `pangloss_criteria` installed, migration `0023_describable_person`, stubs | `pangloss-demo` |

**How the code differs from the plan, or says more than it:**

- **The use is made of the topmost classes that allow it**, by name: a relation to `Agent` takes
  `MatchesCriteria[Group | Person]`, and one to `Person` (with a subclass `Monk`) takes `MatchesCriteria[Person]`,
  the same class wherever the same classes meet. Its parameter then stands for every class below them, as the
  parameter of a use that is written out does.
- **A subclass that says `allowed=False`** is not described where a relation takes it alone. Where the relation
  takes its parent, a description of the parent still finds it: a search for a person finds a saint.
- **Nothing stands in inside a stand-in.** What a generic stand-in holds takes no stand-in at all (a description of
  a description would never end), and neither does what a type variable stands for that only computed relations are
  of. So the candidates of a `MatchesCriteria[Person]` are no longer offered an `Unreconciled`: in step 3 its `View`
  had that class among the types of `target`, though nothing could put one there.
- **A use that the annotation writes out is the only one of the field**: `list[Agent | MatchesCriteria[Person]]`
  takes a description of a person, and none of a group, though `Group` allows it.
- **There is no `standsInFor` and no `check`** for a generic stand-in. Its option is the reified relation's, as the
  export and a migration have it for one written out (`reifiedRelation:MatchesCriteria[T=entity:Person]`), and the
  class's own validator checks the criteria against what its parameter stands for (step 3).
- **Allowing descriptions is a migration** of every field that takes the class (`AlterRelationTarget`, safe:
  nothing in the database changes). The demo's is 18 changes.
- **In a template, the rule is general**: derived leaves out any stand-in (`Unreconciled` too, which a template
  could name before) and any wrapper with a computed relation, offered by a hook or written in the annotation. No
  `Template` class is made for one, and a rule that gives one all the same is refused as anything a field does not
  take. That a *rule's body* may not read through a description without `allow=` is step 6.
- **A stub named an incoming class with brackets** (`Person._SameEntity[Person]_target_reverse_incoming`), which is
  no name: a description inside the library's `SameEntity[Person]` was the first wrapper read back through a use of
  a generic. Fixed in `typestubs.incoming_classes`.
- **`pangloss_criteria.models` imported `pangloss_users` when loaded**, which a client of the SDK does not have. It
  is imported where the reader's count is chosen, which only a server does.

**Calls of the author in this step, to confirm:**

1. **The demo's `SamePerson.people` says `NoCriteria()`**: a claim of identity is between two people who are named.
   The library's `SameEntity[Person]` does take a description among its two (its `target` is `list[T]`, and the
   parameter takes what a person's place takes), as it takes an `Unreconciled` today. Whether a claim of identity
   should refuse stand-ins in general is open: "This is…" (Q9) is the planned way to say who a description is.
2. **`Naming.named` and `Gendering.gendered` take a description** ("the secretary was called Hans"). They are also
   the fields of `Person`'s companion, which is only ever filled with the new person.

Tests: `pangloss-models/tests/test_stand_ins.py` (10 more: the generic stand-in, and the stub's name),
`pangloss-criteria/tests/test_criteria_meta.py` (11), `tests/live/test_criteria_meta_live.py` (3, on both backends),
two in `pangloss-derived/tests/test_derived_documents.py`.

Not built: anything of the interface. A form of the demo now lists "MatchesCriteria" among what a person's place
takes, with the generic card of a reified relation, which has no editor for the criteria (step 8).

### Step 5: keeping up with other writes ✅ (2026-11-19)

Built as the plan divides it ([Who builds each step](#who-builds-each-step)): the marks, the update's read and the
worker's choice by the main session; the tests, with the churn test, by `builder` from a brief; the runs by
`test-runner`.

| What | Where |
|---|---|
| `hooks.pending_keeps_before`: the kinds of work whose mark keeps what an update took away | `pangloss_models.hooks` |
| `Before(refs, labels)`, `tree_before`, `keeps_before`, `before_of`; `mark(..., before=)` joins the lists on the mark; `mark_written(..., before=)` | `pangloss_cypher.pending` |
| An update reads its old tree before it replaces it, if a kind of its class asks | `write_functions.replace_head_in` |
| Marking by class reached: `reached()` | `pangloss_criteria.holders` |
| The worker reads the labels of what was written, chooses the descriptions of other documents (`choose`), evaluates them in full and writes those whose result is another (`same_result`) | `pangloss_criteria.worker` |
| `out_of_date()`: the descriptions whose stored result is not what a full evaluation gives | the same |

**How the code differs from the plan, or says more than it:**

- **The mark keeps the old tree's labels too** (`before_labels`), beside `before_refs`. The plan had only the ids. A
  description is chosen "if `depends_on` shares a label with the batch": an update that takes the one `HoldsOffice`
  statement out of a factoid leaves a tree with no `HoldsOffice` node, and so no label to choose by. The same holds
  for a change of class. Both lists come from the one read. A test shows the candidate staying without it.
- **A kind asks through `hooks.pending_keeps_before`** (a set of kinds), and an update of a class none of whose
  kinds ask reads nothing more.
- **`before_refs` are stored and not yet read by the worker.** Choosing by seeds needs `anchors` and `reach`, which
  are step 7.
- **What is reached errs on the side of more.** Two classes are joined if one has a relation that can hold the other
  (through wrappers, with what the wrappers' own fields hold, embedded objects and nested documents), or if one is
  declared below the other; reached is everything joined, by any number of steps, to a class that some
  `MatchesCriteria[T]` of the models stands for. A class with no such path marks nothing. With no use of
  `MatchesCriteria` in the models nothing is marked at all.
- **A description of another document is chosen** if its `depends_on` shares a label with what the batch's heads
  have nodes of now or had before, **or if its `names` holds the id of a written head** (an entity the criteria name
  that was merged, either way round: the ids are resolved when the criteria are evaluated).
- **Every description chosen is evaluated in full, root first**, one after the other. So a write of a person
  evaluates every description of people. That is this step's "by full evaluation first"; step 7 narrows it.
- **A chosen description is written only if its result is another** (candidates in order with who sees each, the
  two counts, `broken`). Its `evaluated_when` is then of the last change, not of the last look. A description inside
  a written head is always written, as before. Without this every write of a person would be a `computed` event and
  a `derive` mark for every document with a description of people.
- **A person made by a save is a head of its own**, marked with the document: a batch after one such save has two.
- **The count over the cap is exact** for now, since every evaluation is full. The stated exception begins with
  step 7.
- **`out_of_date()`** is the test's "rebuild must find nothing to change", before there is a `rebuild`.

**The churn test** (`test_criteria_churn_live.py`): 4 writers, 30 rounds each, with the worker running: offices held
(alone and as statements of factoids) and activities with descriptions made, updated, deleted and brought back;
people's fields changed; people merged and merges undone; documents published and not. When the queue is empty,
`out_of_date()` is empty. Run 5 times on each backend, all passing: 4 to 8 s of writing and under 1 s to catch up
on Memgraph, the same on Neo4j; 15 to 41 batches, 33 to 163 descriptions chosen, of which 25 to 109 unchanged; 2 to
13 results refused by the version check; no failed batch. With `choose` made to give nothing it fails (7 stale).
**It does not catch a missing `before_labels`**: with full evaluation the next write of the class makes a missed
removal good. The test of the statement taken out does. The churn test should become sensitive to it in step 7.

Tests: `pangloss-criteria/tests/test_criteria_reached.py` (6), `tests/live/test_criteria_follow_live.py` (20: a new
holder, updates, delete and undelete, a nested statement removed, published and review status, merges and an undo,
a field of the entity, nothing written when nothing changed, broken, refused and done again), the churn test, and
the conformance suite's `test_pending_before.py` (11, on both backends).

Not measured: the read of the old tree in an update (the plan's 1.8 ms was of a prototype), and a batch with many
descriptions chosen.

### Step 6: with `pangloss-derived` ✅ (2026-11-19)

The core pieces and the measurement by the main session; the tests (with the churn test of both workers) by
`builder`; the runs by `test-runner`.

| What | Where |
|---|---|
| `search.head_conditions`: what hides a document from a search that leaves wrappers out | `pangloss_models.search`; `Compiler.hidden_head`, `head_tests`, `root_allowed` in `pangloss_cypher.search_query`, and Neo4j's `not_in_hidden_document` |
| Derived's condition: the head's `derived_context` names an excluded wrapper | `pangloss_derived.search.derived_through_excluded` |
| A rule follows a path through wrappers only if everyone sees each edge of it | `pangloss_derived.compile.RuleQuery.edge_clause` |
| `DerivedMeta(derivation="qualify", exclusive=True)` on `MatchesCriteria` | `pangloss_criteria.models` |
| `idle(timeout)`: no work of any kind is pending | `pangloss_criteria.worker`, exported from the root |

**Measured: the head condition** (2026-11-19, the scratch Memgraph on :7690, 1,026,342 nodes, 36,285 derived
documents; medians, the better of two rounds; `pangloss-demo/benchmarks/head_condition_benchmark.py`). Each of the criteria is
evaluated as the worker does, without the condition and with it:

| | Logged in | Everyone |
|---|---|---|
| P1 received a transfer from X | 160.6 → 160.8 ms | 198.8 → 200.4 ms |
| P2 witnessed an activity of X | 186.1 → 187.6 ms | 221.9 → 222.5 ms |
| P2 of the person with 3,113 activities | 185.2 → 188.8 ms | 227.6 → 221.0 ms |
| P4 carried out a battle (broad) | 158.5 → 157.4 ms | 217.7 → 213.0 ms |
| P5 far | 252.0 → 249.4 ms | 311.4 → 313.0 ms |

Nothing that can be told from what the runs vary by (-3% to +2%). **Kept**: the exclusion is the condition on the
head's property, as D10 has it, and the fallback is not needed. No document of that database has a context that is
not empty, so this is the cost of the test. (These are full evaluations, root first: 160 to 310 ms each. That is
what step 7 is for.)

**What was read and never run, and holds:**

- **`exclusive` on a reified relation with a list of targets.** For one description of three candidates beside a
  named participant, the pair rule's query gave six rows; three took the one description's id twice
  (`paths = [[mc, a], [mc, b]]`), and `store.one_of_each` dropped exactly those. Candidates of two different
  descriptions in one field are related to each other, as they should be.
- **Computed literals in the wrapper's `Where`** (the author's call 3): a rule and a search can say
  `Through(MatchesCriteria, where=MatchesCriteria.Where(candidate_count_everyone=Compare[int](lte=2)))`. A third
  candidate takes the fact away: the count's change is a `set_computed`, which marks `derive`.
- **It ends.** With an edge rule through descriptions, a document rule that allows them and criteria that read the
  derived class, one save comes to rest in three alternations of the two workers. Then `out_of_date()` is empty, a
  rebuild of every rule changes nothing, and no head has gained a version.

**How the code differs from the plan, or says more than it:**

- **The head condition is also asked of what a search finds**, where that is itself a head document
  (`root_allowed`). The plan had it only for the documents a pattern passes. Criteria are of entities, so this is
  for an ordinary search with `exclude_wrappers`. (Found by `builder`'s test of the compiled text.)
- **A function of `head_conditions` is given the compiler and the head's variable**, and gives a condition that is
  true of a head to leave out, or None. Derived gives None where the models have no derived document class, so such
  a project's queries are as they were.
- **The test of `seen_by` in a rule is of every edge of a path through wrappers**, not only the one that leaves
  the last, and only when some model has a computed relation.
- **`_derived_meta` is set only if `pangloss_derived` can be imported.** `pangloss-criteria` does not depend on it
  (it is a dependency of its tests). The stub writes the same `try`. It is no migration: meta slots are not in a
  snapshot.
- **`idle()` counts every `PGPending`**, of whatever kind, not the kinds the apps ask for by class: derived has
  kinds of its own that no class asks for (`derive-retractions`, `derive-documents`).
- **After derived writes through a description there is one criteria run more**, as "The order of things" says:
  the derived document's save is marked `criteria`, is claimed, and nothing is written.
- **The demo's `siblings` rule has no `allow=`**, so a described child derives no document: only named children do.
  `GaveTo` reaches each candidate, qualified; `CoParticipants` relates the named to each candidate and no two
  candidates. Tested with rules copied in shape from the demo's (the demo has no tests against a database).

**The churn test with both workers** (a second test in `test_criteria_churn_live.py`): the writers of step 5, with
`CoParticipants`, a document rule with `allow=[MatchesCriteria]` and a description whose criteria read the derived
class. Then `idle()`, `out_of_date() == []`, and a rebuild of derived that changes nothing. 5 runs on each backend,
all passing, 8 to 18 s each: 12 to 49 criteria batches, 59 to 193 descriptions chosen of which 44 to 158 unchanged,
12 to 25 derived batches, 49 to 107 derived documents.

**Open, found on the way:**

- **Derived logs an error for a race that is harmless.** A source deleted between the reconciler's read and its
  write gives "could not be written: A citation names what cannot be cited", counted as `failed` (0 to 2 a churn
  run). The delete's own mark removes the justification. It should be `LeftOut`
  (`pangloss_derived.written.reconcile`). Done 2026-12-09: counted `left_out`, logged at debug.
- **One run of the criteria live tests on Neo4j hung** (a client transaction left open, and the emptying of the
  database blocked by it). Three runs after it passed. Which test leaves it is not known.
- **`MatchesCriteria` in a `Template`** was covered by step 4's two tests; nothing added.

Tests: `pangloss-criteria/tests/live/test_criteria_derived_live.py` (14, on both backends),
`pangloss-derived/tests/test_derived_computed_wrappers.py` (5, the compiled text), the second churn test.

### Step 7: evaluation from an anchor, seeds, choosing, and the commands ✅ (2026-11-19)

The analysis of a pattern, the two ways to evaluate, the kit's grouped search and the worker's choosing by the main
session, with the measurements; the tests and the commands by `builder`, whose tests found four wrong results that
were then put right (below); the runs by `test-runner`.

**This step departs from the plan in two things that matter. Both are the author's, to confirm.**

1. **"From the anchor" does not invert the pattern.** It reads what is around the anchor (the heads that refer to
   it, and the entities those heads name; for a `far` pattern, as many times as there are entities on the way), and
   then tests the criteria of each of those entities with the ordinary compiled search, found by their ids. Every
   match is among them, and the test is the search's own, so the result is a full evaluation whatever the pattern
   holds: wrappers, `through`, conditions on an edge, the head conditions of step 6. The plan's "a second way to
   compile a pattern" and its fallbacks ("a pattern it cannot invert is evaluated by seeds") are not needed. It
   costs more than the prototype's hand-written walk (about 1.4 ms a description in a group against 0.13 ms), and
   far less than root first (370 to 620 ms).
2. **The plan's rule for choosing was not exact, and is replaced.** "Anchored and local: chosen when an anchor or a
   candidate is among the seeds" misses a match that a write makes without naming the anchor: for "a doctor who is
   secretary of Maximilian", the secretary who is given the title (the write is of the person: no anchor among its
   seeds, and the person is no candidate yet). What holds for every `local` pattern is that a write changes a match
   only of an entity its head names, now or before, or is. So a local description is evaluated **among the seeds**
   (with the candidates it has), which is exact, and the anchors are used to **skip**: only for a pattern that is
   *complete* (all of it is one condition that holds an anchor, as "secretary of Maximilian"), where a head that
   names no id of some anchor group cannot bear on it.

| What | Where |
|---|---|
| What a pattern is: `reach`, the anchor groups with their hops, `complete`; `shape_of`; kept by the pattern's text | `pangloss_criteria.analysis` |
| `anchors`, `reach`, `shape` filled on save | `MatchesCriteria.check_the_criteria` |
| `evaluate_many(jobs)`: seeded, from an anchor, or root first; merged ids resolved for all at once | `pangloss_criteria.evaluate` |
| `operations.search_ids_among(searches)`: many searches, each among ids of its own; those of one shape one query | `pangloss_cypher.read_functions`, `search_query.build_search_ids_rows_query`, `Compiler.holder` |
| The worker's batch: seeds, the first choice in the database, `job_for` | `pangloss_criteria.worker` (`read_batch`, the table in its docstring) |
| `rebuild(type)`, `description_status()`, `explain(id)`, `check()`; `pangloss criteria rebuild`, `status`, `explain`, `check` | `pangloss_criteria.maintenance`, `cli.py`; `guide/cli.md` |

**Which descriptions a batch evaluates, and how:**

| The description | Chosen | Evaluated |
|---|---|---|
| Inside a written head | Always | In full |
| Names a written entity (one merged, or merged into, through any chain) | Always | In full |
| `far` | Always (if a class it depends on was written) | In full |
| `local`, with more candidates than are linked, or broken | Always | In full |
| `local` and complete | If a written head names (or named) an id of each anchor group; or is an entity that is another than it was (its class changed, another was merged into it); or is one of its candidates | Among what those heads name, and its candidates |
| `local` otherwise | Always | Among everything the batch names, and its candidates |

"In full" is from an anchor where the criteria have one, and root first where they have none or there is too much
around the anchor (`MAX_HEADS`, `MAX_AMONG`: 5,000).

**How the code differs from the plan, or says more than it:**

- **One query for a shape is by the compiled text**, not by a stored `shape`: each description's search is compiled
  with its values read from a row (`row.p3` where a search has `$p3`), and those with the same text are one query
  (`UNWIND $rows`). `shape` is stored for counting and for `explain` only.
- **On Neo4j each is a query of its own.** Its compiler finds what is related to given ids in a subquery before the
  `MATCH`, which cannot read a row, so `build_search_ids_rows_query` gives None there and `search_ids_among` falls
  back. (That subquery is itself a search from the ids back, so the single query is not a scan.)
- **An anchor is any head or node a relation names**, not only an entity: where a field also takes a stand-in
  document (in the demo every person's place takes an `Unreconciled`), `is` may name one. So what a head "names",
  for the seeds and for the mark's `before_refs`, is every node its tree has a relation to (`PGIndexableNode`), not
  only entities; the walk from an anchor reads entities only.
- **The anchor used** is the one with the fewest hops, and of those the one the fewest heads refer to (read for all
  the anchors of a call in one query). The plan said "the fewest edges of the relation it is reached by".
- **Criteria that follow a `Computed()` relation** are `far` with no anchor: such a relation is followed by a
  search, but is no part of what a head names, and changes with no write of a document.
- **`reach` is stricter than the plan's in one place:** a relation to a second entity is `far` even with nothing
  asked of it but its class (a change of class is a write of that entity alone).
- **Merges:** the seeds are widened with the ids merged into them (`PGMerge` by survivor, through chains), as the
  plan says, and a description that names a written entity (or one merged into it) is evaluated in full.
- **A change of an entity's class takes the computed edges to it away and marks their heads** (the core, as a
  delete and a merge do since step 1). Before, the change was refused for a linked candidate: the description's
  edge counted as a reference that the new class could not keep.
- **The count over the cap is exact.** A description with more candidates than are linked is evaluated in full on
  every write of a class it depends on (from its anchor, if it has one). The plan's stated exception is gone.
- **`out_of_date()` stays the plain way**: every description alone, root first. It is what the other ways must
  agree with, and what the churn tests ask.
- **The worker stops when it has lost its lease** (`drain` did not look at what renewing it gave).
- **`rebuild` holds the worker's lease**, and refuses (`CriteriaWorkerBusy`) while a worker has it.

**Wrong results that `builder`'s tests found in the first version, all put right:**

| Found | Cause | Now |
|---|---|---|
| Criteria on a computed relation found nothing from the anchor | The walk reads asserted edges only | Such criteria have no anchor |
| A holder whose class became the one the criteria are of was not gained | Only the entity was written: no anchor among its seeds | An entity that is another than it was bears on every complete description |
| A complete description anchored at a stand-in was never chosen | A stand-in is a node of the document, and "names" held heads only | "Names" is every node a relation is to |
| A linked candidate could not change class | The computed edge counted in `check_class_change` | The edges go first |

**Measured** (2026-11-19, the scratch Memgraph on :7690, 1,026,342 nodes; medians of 3 to 7 runs after one to warm
up; each evaluation is two results, as everyone and as a logged-in reader; `pangloss-demo/benchmarks/criteria_anchor_benchmark.py`,
which also asserts that each result from an anchor is the root-first one):

| One description, in full | Root first | As built |
|---|---|---|
| P1 received a transfer from X | 369 ms | **6.2 ms** (from the anchor) |
| P2 witnessed an activity of X (through `InRole`) | 432 ms | **5.5 ms** |
| P2 of the person with 3,113 activities | 411 ms | **122 ms** |
| P4 carried out a battle (no anchor) | 378 ms | 373 ms (root first) |
| P5 received from someone who witnessed for X (`far`, two hops) | 618 ms | **110 ms** |

| Many of one shape, in full, each from its own anchor | |
|---|---|
| 116 in one call | 167 ms (1.4 ms each; 1,044 ms as a call each) |
| 1,000 | 1,075 ms |
| 3,260 | 3,467 ms |

| Seeded | Among 11 ids (one head) | Among 1,226 (200 heads) |
|---|---|---|
| 1 description | 3.8 ms | 15 ms |
| 116 | 59 ms | 1,266 ms |
| 1,000 | 484 ms | 10.6 s |
| P4 (broad) | 2.5 ms | 20 ms |

What these say: a description that is complete costs about half a millisecond for each written head that bears on
it. **A local description that is not complete, or has no anchor, costs about 10 ms for each batch of 200 heads**,
whatever the batch holds: a thousand of them make a batch take ten seconds. (The plan said the same of descriptions
with no anchor: "a few hundred of them would make a batch take seconds".) A hub is the other cost: 122 ms from a
person 3,113 activities name. The prototype's 15 ms for 116 was a hand-written walk of one pattern; the general
way is ten times that.

**Not measured: Neo4j at scale.** The plan asked for it. Every test of this step runs on Neo4j and gives the same
results, and the churn tests pass there, but the scratch Neo4j (:7698) holds the models of October and was not
loaded again. On Neo4j each description is a query of its own, so a batch that chooses hundreds will be slower
than these numbers. In `TODO.md`.

**The churn tests** now have a description that is not complete, a `far` one and one with `is_any`. 5 runs of each
on each backend, all passing, no failed batch. Of the descriptions looked at in a run, on Memgraph: 22 to 219
chosen, 3 to 17 skipped, 22 to 198 seeded, 5 to 48 from an anchor, 5 to 17 root first. With `job_for` made to skip
every chosen description they fail every time. With the mark's `before_refs` taken away they fail one time in
three (plain) or not at all (with derived): the direct test of an employer taken out of a document is what covers
that.

**Open, found on the way:**

- **On Neo4j a batch of the worker can fail on a deadlock** with the writers (seen once in the churn test, in the
  full run: `DeadlockDetected` after the driver's own retries). The batch is given back and done again, and nothing
  was stale; the churn tests now allow up to three such failures. How often it happens under load is not known.
- `shape_of` left out the classes named in `through` (and `$spaces`) and whether `exists` is true or false; it
  keeps them since 2026-12-09. A description's stored `shape` is that of its last save. Nothing is evaluated by it.
- `search_ids_among` runs every group of a call in one transaction under `SEARCH_TIMEOUT_SECONDS`.
- ~~An `is` on a `Cites` field that names the cited document finds nothing, root first or from an anchor: the
  search compares the citation node's own id. The analysis takes it as an anchor all the same.~~ **Put right
  2026-12-10.** The search now takes such an `is`/`is_any` to name the cited document (`Compiler.target` matches a
  citation whose `target_id` is wanted; [structured-search.md](structured-search.md)), and criteria agree with it:
  - **From the anchor** (`evaluate.referring_heads`): the heads that refer to an id by an edge, and those whose
    citations (`PGCitation`, `PGUnprotectedCitation`, those the models have) have it as `target_id`, one query each
    by the index on `target_id` (planned on the test Memgraph as `ScanAllByLabelProperties (:PGCitation
    {target_id})`, and on the test Neo4j as `NodeIndexSeek` on the range index of `target_id`). `around` (the later hops, from entities) does not ask: an entity is never cited.
  - **The analysis** (`Analysis.cited`): such an anchor is kept, the pattern stays `local`, and it is **never
    complete**. What a write of the citing document changes is of the entities it names, now or before, so
    evaluating it among the seeds is exact; but skipping by anchors is not: a citation an update takes away names
    its document on a node that is gone, and the mark's `before_refs` (`pangloss_cypher.pending.tree_before`) keeps
    only what the old tree had an edge to. With `complete` kept, the worker missed both the new citing document
    and the one whose citation was taken away (tried). Such a description is now chosen on every write of a class
    it depends on, and evaluated among what the batch names.
  - ~~**A write of the cited document changes nothing**: nothing of it is read, neither its fields nor whether it is
    still there (a citation of a deleted document still names it, as an `is` of a deleted entity does).~~ **Changed
    2026-12-15**, with the search: a citation names its document only if that document can be seen. One of a deleted
    document never names it (undeleted, it does again); one of a document that is not published, or of a part of
    one, names it only in the evaluation of a logged-in reader (the two evaluations that give a target its
    `seen_by`), as for anything else not published. A node pattern whose `type` is a class the `Cites` field cites
    is of the cited document, and `$incoming` of a document is what cites it: both are far (the cited document is
    another head). So a write of the cited document (a change, a delete, an undelete, publishing it) has to choose
    the description: the cited classes are in `holders.reached()`, and the worker chooses by `names` the
    descriptions that name a written head **or a part of one that something cites** (`worker.cited_parts`: the
    `target_id` of the citations whose `target_head_id` is a written head), and evaluates them in full. A cited
    basis is named by its `via_id`, as a citation by its `target_id` (`citation_labels` is
    `citations.naming_nodes()`). ✅ (2026-12-17) A basis whose `via` is a part of a written head is found too
    (`worker._via_parts_query`: the head's parts by the index on `head_node_id`, each looked for by the index on
    `via_id`; a basis has no head of what it names), and the classes an installed app makes bases of
    (`hooks.cited_through`) are joined to the holder of a `Cites` field that takes a basis (`holders.reached`), as
    the classes it cites are: a basis may be of a class the field does not cite (a derived document). Not measured
    at size.
  - `explain` says so (`chosen_for`: why it is not complete, and, since 2026-12-15, that a write of what it cites, or
    of the head it is part of, evaluates it in full);
    `check` reports a cited document that is deleted or not there, as it does an entity.

  Tests: `test_criteria_analysis.py` (three cases and `test_cited_says_an_anchor_is_named_through_a_citation`),
  `test_criteria_anchor_live.py::test_an_anchor_that_is_cited` (now found, both ways), and
  `tests/live/test_criteria_citations_live.py` (6: a protected citation, one in a semantic space, a nested one that
  does not protect, the cited document deleted, the worker after a citing document is written, has its citation
  taken away and is deleted, and after the cited document is changed; `explain`; since 2026-12-15 the cited
  document deleted and undeleted, not published then published, a cited part named as its head is, and a pattern
  of the cited document and its `$incoming`).

Tests: `tests/test_criteria_analysis.py` (30), `tests/live/test_criteria_anchor_live.py` (18),
`test_criteria_choosing_live.py` (20), `test_criteria_commands_live.py`, `test_criteria_cli_live.py`, the conformance
suite's `test_search_ids_among_live.py` (7), on both backends.

### Step 8: the interface ✅ (2026-11-20)

Built in four parts, each by `builder` from a brief, read and corrected by the main session (the division of
[Who builds each step](#who-builds-each-step)): A the routes, B what `interface-core` lacked, C the module, D
resolving, the mark on a candidate's page and the browser tests.

**The API** (`pangloss_criteria/api.py`, thin routes over `reading.py` and `resolving.py`; from Python and through
the SDK by `access.py`, as `pangloss_derived.access` does it: `pangloss_criteria.preview`, `candidates`, `resolve`,
`settled`):

| Route | |
|---|---|
| `POST /api/criteria/preview` | `{criteria: {type, where}, named?: [id]}` gives `{count, candidates (≤5, by label), tooBroad, maxCandidates, reach, anchored}` (login): `maxCandidates` the cap `tooBroad` is of (`CRITERIA_MAX_CANDIDATES`); `reach` (`local` or `far`) and `anchored` what `analysis.of` makes of the criteria a description would store, so the form can warn of a `far` one with no anchor (2026-12-15). A 422 with the path for criteria a description could not store |
| `GET /api/criteria/{id}/candidates?page=&page_size=` | The **linked** candidates the reader may see, by label: `{count, tooBroad, pending, evaluatedWhen, broken, page, pageSize, candidates}` |
| `POST /api/criteria/{id}/resolve` | `{entity: {type, id}, version?}`: the entity in the description's place, as an update of its document (login) |
| `GET /api/criteria/settled/{head_id}` | `{settled}` (login): what the SDK's `settled()` asks |

Where it differs from "The API":

- The preview takes **`named`**, the ids of the entities the form's document names, not `document?`/`field?`: the
  document being edited is not saved, so only the form knows what it names.
- The preview accepts **any entity class**, not only one with `CriteriaMeta(allowed=True)`: a field may write
  `MatchesCriteria[Place]` in its annotation.
- The candidates route lists what is **linked** (at most the cap). Those past the cap are not listed, and no search
  is run there.
- `GET /api/criteria?type=&q=` and `/similar/{id}` are not built: they serve steps 9 and 11.
- Resolving does not check that the entity is a candidate: what the field takes is said by the update's own
  validation (a 422). The interface offers only the candidates.
- **A resolve is told to `hooks.resolved` ✅ (2026-11-23)** ([models.md](models.md), "A stand-in resolved"): after
  the update has returned, one event for **each place** it filled (several with `same_one`): the place asked about
  `direct`, the others not; `stand_in_type` as the node says (`MatchesCriteria`), no `label`, no `stood_for`; the
  entity as it was given. A refused resolve (a stale version, a class the field does not take) tells nothing.
  Tests: the last three of `tests/live/test_criteria_resolve_live.py`.

**In `interface-core`** (nothing there names criteria):

- `SearchFields` (`components/search/SearchFields.tsx`, lazy): the form's state, its 250 ms wait and its rows, out
  of `SearchPanel`, which is now the list page's slide, saved searches, Clear and Close around it.
  `order={false}` leaves "Order by" out.
- `whereToForm(definitions, type, where)` (`schema/whereToForm.ts`), with `pickedIds` and `withLabels`. It gives
  `null` for anything the form cannot show, and is guarded by compiling what it made and comparing the meaning with
  what it was given, so it never gives a partial form. The round trip is tested over every form
  `searchForm.test.ts` builds, also with the keys sorted, as a stored pattern has them.
- **`edit_card` on a reified relation or a conjunction** is honoured (it was only for documents).
- `ViewCardProps.incoming`: a view card is told that it is drawn in a list of what refers to an entity.
- `forPaste` drops computed fields; `fitsModel` does not look at them.
- **`cleanForSave` sends a literal field as it is.** A stored pattern is an object with a `type`, which was taken
  for a reference to an entity with no id and dropped, so every save of a description was refused. Side effect: an
  empty string inside a `TypedDict` literal is now sent and no longer stripped. Nothing found depends on it.
- `TypeGrid` is exported.

**In `pangloss-models`, a bug found by the mark on a candidate's page:** where one field reaches an entity both
directly and through a wrapper (`list[Person | MatchesCriteria[Person]]`, and the stand-in form too), the entity's
`HeadView` has a plain reference and a view through the wrapper with one `type` in the union of the incoming field.
Pydantic's smart mode took whichever had more set, so the wrapper was lost when it held little (kept with two
candidates, lost with one). The views through wrappers now come first and the first that fits is taken
(`union_mode="left_to_right"`, only in that case; `initialise_head_view_model.py`,
`tests/test_incoming_through_wrapper.py`). Whether the demo's `Unreconciled` rows showed it was not checked.

**The module** (`pangloss_criteria/interface/`, `translations/ui.jsonc` and `models.jsonc` in English, German and
French; `InterfaceMeta(view_card=…, edit_card=…)` on the class, guarded as review's):

- `describe.ts`: `describeCriteria`, the one summary, read from the `where` itself (so also of a pattern the form
  cannot show; a key it does not know is shown as written). `CriteriaSummary` draws it with chips, cut at 120
  characters.
- `CriteriaDialog`: the type (a `TypeGrid` when several), the wording, `SearchFields`, the preview after each
  change (a stale answer ignored), Done off without a condition. Read-only, with the JSON, when `whereToForm` gives
  `null`.
- `CriteriaEditor` (the edit card): bar with the summary, a pencil and ✕; the wording; the last preview "not saved
  yet", or what the read gave. A new one opens the dialog at once. It writes its parts at their path, not a new
  whole through `onChange`: the list would draw a new card and lose the preview.
- `CriteriaCard` (the view card): the summary, wording, 5 chips, "and N more" (a paged list), "N candidates ·
  updated …", too broad, "Finding candidates…" followed by a `live()` feed over the candidates route that ends
  when the result is there (`PANGLOSS_CRITERIA_POLL_MS`), out of date, names a deleted entity; "This is…" for
  someone logged in (`ResolveDialog`, loaded when asked for). In a list of what refers to an entity: "identified as
  candidate · " and the summary, nothing else.

Where it differs from "The interface":

- The field offers **"+ Matches criteria"** in its row of buttons, not "+ Describe instead…": that wording would
  need a hook in the core.
- **No "from this document", no "Start from", no warning of a `far` description** (steps 12 and 11). The
  preview's answer has had what the warning needs since 2026-12-15 (`reach`, `anchored`); the dialog does not show
  it yet.
- Too broad in the dialog says "more than are linked": the cap is in the answer since 2026-12-15
  (`maxCandidates`), and the dialog does not use it yet.
- **The card in a form has no copy and cut buttons** (the core gives an edit card none), so a description cannot be
  put on the clipboard in the browser. Dropping computed fields on paste is tested in Vitest only.
- "Not saved yet" lasts while the editor lives: leaving the form and coming back, or a stash, loses the preview.
- The mark on a candidate's page is the row of the field inside the document's block (*SEEN: identified as
  candidate · Person · Has role: [Marie's advisor]*), not text after a chip.
- An incoming relation is named as the entity's page names it, so a default reverse name reads "holder reverse".
- **"This is…" is on the page that is read**, as the plan says, which goes against the interface's rule that a read
  page changes nothing. To be confirmed by the user.
- Resolving fills one place (`same_as` is step 9).

**Tests:** `tests/live/test_criteria_routes_live.py` (11) and `test_criteria_resolve_live.py` (8), both backends;
the module's Vitest (through `e2e/test_module_unit_tests.py`); in the core `SearchFields.test.tsx`,
`whereToForm.test.ts` (56), `EditCard.test.tsx`, and additions to the clipboard and `ItemContents` tests;
`e2e/test_criteria.py` (9: the main path, the feed without a reload with the worker's lease held, "and N more",
too broad, a deleted entity, a logged-out reader, the type grid, read-only, resolving with the mark) and a test in
`e2e/test_dev_mode.py`. The e2e project has `pangloss_criteria` installed, a `Sighting` document with the
description written in its annotations, and a cap of 8.

**Open:**

- In the development server a candidate's page drawn with a description reports `SSR_BOUNDARY_WATERFALL` at
  `IncomingRelations.tsx` (the lazy card's code looked up after the read). The dev-mode test reaches the page by a
  link. Whether the built server is free of it is not checked.
- "Out of date since migration …" and a derived document among what makes a candidate have no browser test.
- The translations check lists the class's stored-only fields (`criteria_hash`, `depends_on`, …) as having no
  German name; they are never shown.
- **One stale description at the end of the churn test on Neo4j**, once, in the full run of this step
  (`test_with_the_worker_running_through_concurrent_writes_every_description_is_exact_in_the_end`: the queue was
  empty and one activity's description was out of date; `DeadlockDetected` warnings in the log). It passed in the
  seven runs made alone afterwards. This step changed nothing in the worker, so it is taken to be there since step
  7, and it is not explained: the worker's claim to be exact does not hold on Neo4j until it is. In `TODO.md`.

### Step 9: the same one in several places, and identical criteria evaluated once ✅ (2026-11-20)

**Not `same_as`: a shared mark, `same_one`** (the user's decision, 2026-11-20). The plan's `same_as: <the id of that
part>` cannot be written: a `Create` has no `id` (ids are made on the server), and an id in a payload means "this
part exists", so a new document could not say "the same one" in one save. Instead:

```python
mark = uuid4()                                                          # made by whoever writes the document
MatchesCriteria[Person](wording="N. N.", criteria=..., same_one=mark)   # where he carried the letter
MatchesCriteria[Person](wording="the said secretary", same_one=mark)    # where he was paid
```

- Places of **one document** with the same mark describe the same one. The mark means nothing across documents.
- At least one place of a mark holds the criteria. **Several may, if their criteria are identical** (the author's
  call, to confirm: a copy of a statement pasted into its own document then still saves, and an import may repeat
  the criteria at each place). The others have none. `wording` is each place's own.
- Nothing points at anything, so removing or moving the place that holds the criteria, and copying a document, need
  no care. "No chains" and "pointing at nothing" of the plan have no counterpart.

Built by the main session (the checks, derived) and two `builder` briefs (the backend, the interface).

**In the core** (`pangloss_models.write_checks`): `whole_write()`, the head being written (its `CreateDB` or
`UpdateDB`), for a `@before_create` or `@before_update` of something nested, which is given its own node alone; with
`nodes_of`, exported. A check of several parts of one document together had no way to see them.

**The class** (`pangloss_criteria.models`, migration `0002_addfield_matchescriteria_same_one`):

- `check_the_criteria` lets a place with a mark have no criteria, and clears what is worked out from them.
- `check_the_places` (`@before_create`, `@before_update`) refuses, as a 422 at the place's path: no place of the mark
  holds criteria (`same_one`); places that hold different criteria (`criteria`); criteria of a class this place's
  field does not take (`same_one`).

**For derived rules the places are one alternative.** `DerivedMeta(exclusive="same_one")`: `exclusive` may name a
literal field of the class, and the wrappers of one document with the same value of it are exclusive together.
`CheckedRule.exclusive_with` (in the rule's hash only where there is one, so no other rule is derived again); the
rule's query gives, in `paths`, the document and the value in place of such a wrapper's id, and `store.one_of_each`
is unchanged. A field that is not a literal of the class is refused when the rules are checked.

**The worker** (`worker.evaluated_by`): of a mark, one place that holds criteria is evaluated, and every place of
the mark in its head is given the result. A holder chosen because of another document's write brings the places of
its mark (written only if their result differs), and one skipped leaves them. `out_of_date()` evaluates each place
alone, a place with no criteria by its mark's. `rebuild`, `explain`, `check` (a place whose mark has no holder, which
only a hand edit can make) and `status` (`shared_places`, `no_holder`) know of places.

**Resolving** fills every place of the mark in one update, each keeping the properties of its own relation. If one
place's field does not take the entity, nothing is written.

**The candidates route** gains `criteria` (`{type, where}`: the place's own, or of the holder of its mark) and
`places` (how many places of the document share the mark; 1 without one).

**Identical criteria** (`evaluate.evaluate_many`, so the worker and `rebuild`): jobs evaluated in full with the same
resolved pattern are a group, evaluated once without rule 2, with as many more candidates fetched as the most a
member's document names. Each member's result is the group's less what its own document names. **The counts are
exact**, not approximate as "A group is evaluated once" would have it past the cap: where the group's result is cut,
how many of the ids a member's document names match is asked in one search among those ids, for all members.
Where it differs from the plan:

- Only full evaluations are grouped. Seeded ones are already one query for each shape.
- A member whose document names more than 200 things (`MAX_WITHOUT`) is evaluated alone.
- **A new mention is not given a copy** of a current result: an evaluation from an anchor is a few milliseconds, and
  the copy could be stale.
- The dialog's "the same criteria are used in 12 other documents" and `GET /api/criteria/similar/{id}` are left to
  step 11, which is what they offer.

**The interface** (the module; nothing in `interface-core`):

- A new description's dialog offers **"The same one as"** at its top: a menu of the descriptions of this form that
  hold criteria of a class the field takes. Choosing one gives both the same mark (a new one if the holder had none)
  and this place no criteria.
- The edit card of a place with no criteria: "The same one as" and the holder's summary, its own wording, a pencil
  that edits **the holder's** criteria, and "Describe separately" (a copy of the criteria, no mark).
- ✕ on the last holder of a mark moves its criteria to the next place first.
- The view card of such a place: the summary (from the route), its wording, the candidates and "This is…" as any
  card; a card whose mark has more places says "in N places of this document". "This is…" says the entity is put in
  all N.
- On a candidate's page: "identified as candidate · the same one as another description of this document".

Where it differs from "The same one in several places of a document": the offer is in the dialog, not in the
relation's search box; **pasting does not ask** "the same one, or another with the same criteria?" (an edit card has
no clip buttons; a pasted statement that repeats a marked description is the same one); the card does not say *in
statement 1*, since a view card is given its own part and not the document.

**Tests:** `test_write_checks.py` (+3); `test_derived_exclusive_together.py` (6) and two live tests of
`CoParticipants` over two places; `test_criteria_same_one_live.py` (13), `test_criteria_grouped_live.py` (7: grouped
equals each alone, field by field, anchored and root first, past the cap, with merged ids), additions to the model,
route and resolve tests; the module's Vitest (48); `e2e/test_criteria.py` (+2) and the dev-mode test. The e2e
project's `Sighting` has a second field that takes a person or a description.

**Open:**

- The refusals of `same_one` have no browser test: the form cannot make one.
- The edit card of a place with no criteria walks the whole form on each change to find its holder. Not measured on
  a large document.
- `Stats.shared` is shown nowhere (`status` reads no worker statistics).
- The demo database needs `pangloss migrate` for `0002`.

### Step 10: migrations of stored patterns ✅ (2026-11-20)

Built by the main session (the hook) and two `builder` briefs (the backend, the interface).

**What was not known: is a migration one transaction?** No, on either backend (both apply migrations with the one
runner of `pangloss-cypher`): a change of an index or a constraint is made between transactions, and a migration in
batches is many. So the plan's "app hook in `migrate`" is two hooks, and the fallback ("the rewrite as a step after
the migration") was not needed for the rewrite itself:

| Hook (`pangloss_models.hooks`) | When | What `pangloss-criteria` does |
|---|---|---|
| `migration_changes`: `async (tx, MigrationStep)` | In the transaction of **each change of the data** (`runner.tell_apps`): applying, undoing (`undoing`), a dry run (`dry_run`, rolled back). Once, in a transaction of its own, after a change made in batches. Never for an index or constraint. It may run twice for a change, and one that raises fails the migration | Every stored pattern is brought through the change, by the snapshots (`step.before`, `step.after`): the classes of the code are those of the end of the migrations |
| `after_migrate`: `async (Migrated)` | By `pangloss migrate`, after the migrations have committed and the lock is released; `complete` says whether the database is now where the code's models are (everything pending applied, nothing undone). One that raises is reported; the migrations stay | Only if `complete`: every description checked with the worker's check, what is worked out of the criteria worked out again, documents left for the worker |

**The walk** (`pangloss_models.migrations.patterns`: `upgrade(pattern, change, before, after=None) -> Result(pattern,
changed, broken)`, `may_alter(change)`, `Broken(path, reason)`): pure, by the snapshot alone, over the grammar of
`pangloss_models.search` (`$all`, `$any_of`, `$not`, `$any`, `$mentions`, `$somewhere`, `$incoming`, `$spaces`,
relations and embedded objects with `type`/`where`/`through`/`edge`). It follows the table of "Migrations that make
a pattern invalid", and:

- a renamed field is renamed at the levels of the class and of the classes below it; a relation in `$incoming.field`
  once no class at or below the source still has the old name;
- a conversion (`AlterLiteralType`, and `AlterListItemType`, which the table did not have) only at the level of the
  class the change is of;
- `RemoveField` breaks only if the field is gone in the snapshot after; `AlterRelationTarget` breaks on a nested
  `type`, a `through` wrapper the field no longer has, an `$incoming` that no longer reaches the entity;
- the broken condition is left in place, any other `$` key is left as it is, and nothing raises: what the walk does
  not understand, the check afterwards finds.

The conversions of values were history's: they moved, unchanged, to `pangloss_models.migrations.conversion`.

**History** upgrades the patterns in old versions without knowing of them: `LiteralCodec.migrate` (a stored value,
the change, the snapshot before → the value), found by the format the snapshot gives a field
(`literals.codec_of_format`). `SearchPattern`'s codec sets it. A value a change makes wrong is a blocking `Problem`
(kind `pattern`), raised as `ValueNotMigrated`.

**In `pangloss-criteria`** (`migrating.py`):

- **In a change:** patterns that changed are written back as text, in batches of 500. One that breaks gets `broken`
  (`path: reason`) and the new computed field **`broken_since`** (`app.name` of the migration; migration `0003`);
  its candidates stay. One already broken is still walked and keeps its first reason. No `PGUpdate`, no version.
- **Undoing** the migration that broke a description clears it (the condition was left in place). One that the
  undoing itself breaks says `app.name (undone)`, so that a later change of the same undoing does not clear it.
- **After `migrate`, if complete:** a description that fails the check and was not broken is broken since the last
  migration applied (which of them is not known); one that was broken and passes (a `RunPython` mended it) is
  cleared; `criteria_hash`, `depends_on`, `names`, `anchors`, `reach`, `shape` are written where they differ; the
  head of each description that changed, or whose `depends_on` meets the models the migrations could have altered,
  is marked pending. A server's worker takes the marks at its next poll.
- **`pg_computed_basis`:** the basis hashes what a description says, so a pattern rewritten in place made the next
  ordinary update start the description empty (never keep stale candidates). `pangloss_cypher.computed.renew_bases`
  writes the basis again from the document as it is; the after step calls it for each description whose worked-out
  fields changed. After an incomplete `migrate` the bases stay stale until the one that completes it.
- **`pangloss_criteria.rewrite(tx, function)`** for a `RunPython` (the plan wrote `rewrite(function)`: a `RunPython`
  function is given the transaction, and nothing else holds it).
- **The worker** leaves a broken description whose check still fails exactly as it is, and clears `broken_since`
  with `broken`. Saving it again with criteria that fit is an ordinary update, and it is evaluated.
- `pangloss criteria check`, `status` and `explain` say since which migration.
- `GET /api/criteria/broken` (logged in; paged as the candidates are): `{count, page, pageSize, results: [{id,
  wording, criteria, broken, brokenSince, head}]}` by the head's label; `pangloss_criteria.broken()`. The candidates
  route gives `brokenSince`.

**The interface:** the card (page and form) says "Out of date since migration …" with the reason, or "Out of date:
…", and shows the last candidates faded, as "the last found". The dialog opens a broken description with a red
notice and the row of the failed field in red (`SearchFields` gained `invalid`, the names of root rows; a nested
path marks the root row it is in); a pattern the form can no longer show is given as JSON, read only, with "Start
afresh". Done is off until the criteria are changed. The page `/criteria/broken` (logged in) lists them: the
document as a chip, the wording, the summary, since when and why, and a link to the form. A section of `/admin`
says how many there are and links to it. For an admin, while any are out of date, the navigation bar has "Descriptions out of date" with how many, under "Admin", linking to the page (`slots.nav`, `BrokenNavLink.tsx`, read with the same route, `page_size=1`, when the bar is opened; 2026-12-15).

**Differs from the plan, or was not said there:**

- **A document that holds a broken description cannot be saved until its criteria are mended**, even if the save
  changes something else: a save checks the criteria of every description it holds. Confirmed by the user
  (2026-11-20), and tested (`test_a_document_with_a_broken_description_is_not_saved_until_its_criteria_are_mended`).
- `UnwrapRelation`, `ChangeWrapper` and the like change nothing in a pattern (as the table says): a `through` that
  names a wrapper that is gone is found by the check, not rewritten. `RemoveEnumMember` breaks a pattern even when
  the migration gave a replacement member.
- The check after `migrate` is the worker's, and (2026-12-10) also tests that the criteria are of a class the place
  still takes (`migrating.check_place`): the field that holds the description is found by its stored path, from the
  head through the field of each entry, and what its `MatchesCriteria[T]`'s `T` stands for there now; criteria of a
  class it no longer takes are broken ("description: the criteria are of Office, which is not taken here (Person)"),
  and so is a description in a field that takes none now ("description: Activity.seen takes no description now"),
  since the last migration, as the other reasons are. `stands_for` is written again from it. A path the models
  cannot follow (a class or field gone) says nothing here: the worker's check finds what is wrong with it.
- `migrate --fake` tells `after_migrate` too (`complete` as it then is).
- Fixed on the way: `pangloss_criteria.forget_models` (on every registry reset) imported the models, and so declared
  the class into the registry just reset; a CLI test failed with it now and then.

**Tests:** `test_migration_patterns.py` (26, each kind of change), `test_history_upgrade_values.py` (3), conformance
`test_migrations_app_hook.py` (6: in order with the snapshots, rolled back with a failing change, no DDL, once after
batches, dry run, undoing, a listener that raises), `test_migrations_cli.py` (+4: `complete`, undone, a listener
that fails), `test_criteria_migrations_live.py` (17), the module's Vitest (68), `e2e/test_criteria.py` (+3, a
description made out of date by setting its computed fields) and the dev-mode test.

**Open:**

- ~~Not tested: an `$incoming.field` when only one subclass of the source renames the field (the pattern is left, and
  finds less).~~ Done 2026-12-10: it is **broken** (`patterns._Walk.renamed_alone`), the condition left in place, so
  the check after `migrate` names the description; a class that keeps the old name only because the migration renames
  it in its turn (one the renamed class inherits the field from, or that inherits it from one already renamed: the
  planner writes the classes below first) does not break it (`test_migration_patterns.py`, +2). (Tested since 2026-12-10: `pangloss_criteria.broken()` through the SDK and the blocking SDK,
  `test_criteria_routes_live.py`; `AlterListItemType`, `test_migration_patterns.py`, which needed no change to the
  walk.)
- The dialog on a pattern the form cannot show has no browser test.
- The full run of this step: all passed but one test of `pangloss-sdk-server`, which fails after a test file of
  `pangloss-derived` in the same process, with or without this step (`TODO.md`).
- The demo database needs `pangloss migrate` for `0002` and `0003`.

### Step 11: shared descriptions ✅ (2026-11-20)

Built by two `builder` briefs (the backend, the interface), to decisions the main session took beforehand.

```python
class Description(Document):                 # pangloss_criteria.models
    criteria: SearchPattern                  # and a label: "Maximilian's secretary"

class MatchesCriteria[T](ReifiedRelation[T]):
    description: CitesShared[Description] | None = None    # the shared description it cites
    criteria: SearchPattern | None = None                   # the mention's own; with a citation, extra conditions
```

**The effective criteria** (`pattern.combined(shared, own)`, `effective.py`): the class of the own criteria if there
are any (the shared class, or one below it; anything else is refused), and both `where`s in an `$all`. With no own
criteria they are exactly the shared ones, so mentions that only cite are a group of step 9 and evaluated once.
Everything that used a mention's `criteria` to check, hash, choose, evaluate or explain uses these: the worker,
`out_of_date()` (which works them out its own plain way, as the oracle), `rebuild`/`explain`/`check`, the routes,
the migration steps. One read gives a mention with what it cites (`effective.shared_of`).

**A save:**

- A mention needs `criteria`, a `description`, or `same_one`. Its own criteria are checked as before; the effective
  criteria are checked against the place, and `criteria_hash`, `depends_on`, `names`, `anchors`, `reach` and `shape`
  are worked out of them, in an async hook before the write (it reads the `Description`).
- New stored field `stands_for` (the classes the place takes), so that a change of the shared description can be
  checked against each place inside its transaction.
- `same_one`: a place holds if it has criteria or cites; places that hold must hold the same (the cited id and the
  own criteria's text).
- A `Description`'s criteria are required and checked on every save (of any entity class). No review meta: always
  published. `global_search=False`.

**A write of a `Description`** (`hooks.in_write`): the worked-out fields of every mention that cites it are written
again in its transaction; a mention the new criteria no longer fit is `broken` (no `broken_since`), and cleared
when they fit again; the heads of the mentions that changed are marked. A change of the label alone marks nothing.
Editing one that is cited needs the acknowledgement, and deleting it is refused, by the citation itself.

**Carry-over** (the question kept for the main session): nothing renews the basis. A changed description marks each
citation `changed_since_cited`, so the citing document's next save says another thing: its description starts
empty and that save's own mark refills it. The same for the save that says "Seen". **Found on the way, a general
fix:** the basis hashed what the server sets on a citation and what a read works out of it (`cited_version`,
`target_label`, ...), so *every* save as read of a citing node emptied it; `computed._said` leaves those out.

**Migrations:** a `Description`'s pattern is walked and rewritten like a mention's (`rewrite()` too). One that a
change breaks makes every mention that cites it broken, with the same reason and migration; a broken `Description`
cannot be saved until it is mended, and mending it clears them.

**Routes** (and the same names in Python and the SDK): `GET /api/criteria/shared?types=&q=` (with how many mentions
cite each), `GET /api/criteria/shared/{id}/mentions`, `POST /api/criteria/similar` (mentions in other documents with
exactly these own criteria and the same citation), `POST /api/criteria/share` (makes a `Description` and makes every
such mention cite it: each document an ordinary update by the user, one at a time, failures reported; at most 500
documents by the route; `except` leaves out the document open in the form); the preview takes `description`; the
candidates route gives `shared`. `pangloss criteria status` counts the shared descriptions and the mentions citing.

**The interface:**

- The dialog has **Start from**: the shared descriptions the place takes, filtered while typing, each with how many
  mentions use it, **Use** and **Copy**. Used: the description's chip and summary, read only, and under it the form
  for conditions of the mention's own ("And also, for this mention"); "Stop using" keeps those as its criteria.
- **The offer:** "The same criteria are used in {n} other documents", with the first as chips; the confirmation is a
  step in the dialog that asks for a label, lists the documents and says that each gets a new version and that they
  may be other people's.
- The cards show the description's chip + the own conditions; "changed since cited", "removed" and "Seen" are the
  core's (`CitationMarks`, now a component of its own).
- A `Description` has its own page (`InterfaceMeta(item_page=…)`: "A description used by {n} mentions. It does not
  say that they are one and the same.", what its criteria find, its mentions) and in its form the search form of
  the dialog (`CriteriaForm`, shared by both).

**Differs from the plan, or was not said there:**

- **`CitesShared`, not `Cites`** (the builder's call, kept by the main session; for the user to confirm): a general
  flag `Cites.bases = False`. In a project with derived documents every `Cites` field also takes a `PGCitedBasis`,
  so the field would be another in each such project, and `makemigrations` wanted to write a migration into this
  package there. The plan had accepted the extra option ("none is ever made").
- **A core bug found by the first test:** an optional single relation of a generic wrapper (`Cites[X] | None`,
  `Person | None`) was required wherever the wrapper was used (`_build_generic_model`). Fixed in general.
- The `share` limit is the route's; `pangloss_criteria.share()` on the server has none.
- **Two fixes in the form's checks before a save** (interface core, general; found by the first browser run): a
  literal of a format the core does not know is left to the server (it was checked as a text), and "nothing chosen
  here" is a reference with no id and nothing else (any object that said `type: "Person"` without an id counted as
  empty, so a `Description`'s criteria were "required" though given).
- Identical criteria are those written the same: `{"is": x}` and `{"is_any": [x]}` are not found equal by `similar`
  (as the plan says of the canonical form).
- "Start from" is a list with a filter, not a menu: an option of `MenuSelect` has one action.
- The page of a `Description` shows what it finds only to someone logged in (the preview route).
- `$document` in a shared description is step 12.

**Tests:** `test_criteria_combined.py` (7), `test_criteria_description_model.py` (6), `test_criteria_shared_live.py`
(15: each result equal to the oracle's), `test_criteria_shared_routes_live.py` (8), `test_criteria_shared_migrations_live.py`
(3), `test_generic_optional_relation.py`, `test_citations_no_basis.py`, conformance `test_computed_citation_basis.py`;
the module's Vitest (100); `e2e/test_criteria.py` (+4) and the dev-mode test. The full run passed on both backends; the browser tests after the fixes above: 343 passed.

**Open:**

- ~~In an `Update`, a new citation sent as a reference `{type, id}` is taken for a citation node that exists and
  refused (any document, not only here): `share` and the dialog write it in full.~~ Since 2026-12-15 it is refused
  by validation with a `PanglossReferenceError` (a 422) that says what was sent, that the id is not a citation of
  this document, and shows the create form to send (`citations.refuse_reference_in_update`; conformance
  `test_citations_api.py`).
- `GET /api/criteria/shared` filters by class and pages in its query since 2026-12-09 (it filtered in Python):
  a class by how the stored criteria's text starts, `{"type":NAME,` for each class asked and each below it
  (`reading._type_prefixes`). It still reads every `Description` the reader may see: no index helps the test.
- A project class named `Description` clashes with the package's: refused, not made to work beside it. Since
  2026-12-17 by the general rule, as the second class is declared (`model_registry.refuse_a_second_class_of_one_name`,
  a `PanglossModelError` naming both); the app's own check at `initialise()` (2026-12-15) was removed, as nothing
  reached it but a module imported twice, which it refused wrongly.
- Not tested: "This is…" on a mention that cites; the blocking SDK for the new functions; shared descriptions in
  the churn test; a second `AddIndex` for `PGCitation` on Neo4j when two apps create it.
- The demo database needs `pangloss migrate` for `0002` to `0004`.

**Fixed after step 11 (2026-11-20, found by the user in the demo):** criteria that name a class whose label is worked
out by a template (`MemberOf`) were given `label: ""` and `labelAuto: true` inside the pattern as soon as the form
changed, so the server refused them ("where.label: Extra inputs are not permitted") and the dialog could no longer
show them in the form. The form's labeller (`deriveLabels`, interface core) walked into every object of the form's
data that says `type`; it now leaves the literal fields of a model alone. `labelTemplate.test.ts` has the case;
since 2026-12-17 a browser test too, `e2e/test_criteria.py::test_criteria_that_name_a_class_with_a_label_template_are_saved_as_they_are`
(the e2e project's `Retinue`, in an `Errand` whose label is a template).

**Also fixed (2026-11-20, found by the user in the demo):** in a relation with properties on its edge
(`carried_out_by: ViaEdge[Agent, Certainty]`), a description could not be saved: the form asked for the edge's
`level` and offered nowhere to give it. The form drew an edge's fields only under an entity; it now draws them
under whatever is at the end of the relation (a document, a stand-in with a card of its own), in the core
(`ModelFields`, `withEdge`). "This is…" already carried the edge's properties over to the entity. A page (not a form)
showed them only on an entity's chip; since 2026-12-17 the read view (`ItemContents`) shows the edge's rows under
whatever else is at the end of such a relation (a description's card, a document, a reified relation), as the form
does (`data-edge-of`), only where something is said on the edge. Browser test since 2026-12-17:
`e2e/test_criteria.py::test_a_description_on_an_edge_with_properties_has_them_in_the_form_and_on_its_page` (the e2e
project's `Rumour.heard_of: list[ViaEdge[Person | MatchesCriteria[Person], Credence]]`); Vitest
`ItemContents.test.tsx`.

**And on the server (2026-11-20, the same day, the same cause):** a save of such criteria was refused with
"MemberOf: its label_template gives no label for what it holds" at `criteria.where`. The server's labeller
(`label_templates.derive_labels`) walked into the pattern as the form's did; it leaves the literal fields of a
model alone now (`LabelModel.value_keys`). `test_criteria_label_template_live.py`.

**A description is named in a label by its wording** (2026-11-20, asked for by the user): the class says
`ReifiedRelation.Meta(label_template="{wording}")`. A wrapper with a template of its own is named by it, on the
server and in the form alike (that was already general), so `"{activity_type} by {carried_out_by}"` gives "Meeting
by A guy in John Smith's posse", also once it has candidates. No migration (a template is not in the snapshot). Browser
test (2026-12-17): `e2e/test_criteria.py::test_the_label_of_a_document_that_holds_a_description_names_it_by_what_the_source_says`.

**A mention with no wording is named by the description it cites** (2026-12-17): the template is
`LabelTemplate("{wording}", "{description.target_label}")`, so a mention that only cites a shared `Description`
takes that description's label. On a write `fill_labels` reads the label of everything a citation cites, with the
unnamed references, in the same one query, and puts it in `targetLabel` (what the client sent there is not
trusted); the form has it from the citation picker. A citation's `target_label` can be named by any template so
(`label_cases.json`, "a citation by the label of what it cites"). When the cited description is renamed, the
mention's label is not worked out again until the mention is saved (as for any reference in a template).
Measured 2026-12-17 on 66,962 nodes (scratch Memgraph): that read (`write_functions.read_labels`) is one seek of the
id index for each id, 1.2 ms for six ids, the same at any size: not worth folding into the write's own transaction.
`test_criteria_label_template_live.py::test_a_mention_with_no_wording_that_cites_a_shared_description_is_named_by_its_label`.

