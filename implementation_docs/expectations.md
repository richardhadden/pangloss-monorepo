# How expected a denied statement was (`Expectation`, `pangloss-library`) 🚧

A person's judgement of how much a statement that a source denies was to be expected otherwise, or of a statement
that was ordered, forbidden or wished, how likely it was carried out. Built as step 8.1 of [the build plan of
semantic spaces and comparison](spaces-and-comparison-plan.md#phase-8-negatives-that-record-a-relation), from the
design in [Negatives that record a relation](semantic-space-fields.md#negatives-that-record-a-relation) (D9,
decided 2026-11-25 as proposed).

**Built (2026-11-29)**: the model and its checks, the hook that proposes an expectation, the route, the section on a
statement's page, the demo's class and one expectation. **Built (2026-12-01)**: the guard of feasibility (step 8.2):
a marker by which a project says which statements make others impossible, and the first proposer, which suggests
"impossible" (or "possible") from them, shown in the section with its reasons. **Built (2026-12-01)**: expectations
by rules (step 8.3): a project's derived facts marked as expectations, what defeats them, and rules of authority over
an order. **Built (2026-12-01)**: expectations seen from elsewhere (step 8.5): an entity's notable absences, and a
document's denials of what could not have happened ("worth recording?"). **Built (2026-12-01)**: an expectation used
by comparison (its step 6.7): a denial's liveness weighs a contradiction, and "expected, and not there" is a relation
of its own, which gives an event's page who was expected at it and was not
([below](#on-an-events-page-comparisons-step-67)). **Built (2026-12-01)**: an expectation used by similarity (step
8.4): it weighs the joins of what it judges in both graph parts ([below](#in-similarity-the-graph-parts-step-84)).
**Not built**: the source's side (`Not(answers=..., corrects=...)`,
left open by D9); reading the source's own reason (a `Causes`); "expected but absent" as a relation of its own (4.1
(d)); suggesting missing grounds (8.6, moved to [suggested-grounds.md](suggested-grounds.md), for later).

## Why

"Maximilian did not attend the chapter of the Golden Fleece" is news: he was the Order's sovereign and expected
there. "Maximilian did not know Zarglqwargl, an alien from Mars" is true and empty. What runs between the two is how
**live** the positive was. The source does not say it; a historian judges it, from what else is known ("he was in
the army that fought there"). That judgement is not the source's, so it is not written into the source's factoid: it
is a document of its own that cites the statement, as a person's judgement of two statements is in comparison
(`pangloss-compare`'s `EventJudgement`).

## The model ✅

`pangloss_library.Expectation` is an abstract `Document`. It names no class of statement (the library does not know
the project's), so the project declares a class below it with the two citing fields:

```python
from pangloss_library import Expectation
from pangloss_models import Cites


class NegativeExpectation(Expectation):
    statement: Cites[Statement]           # the statement that is denied (or prescribed)
    grounds: list[Cites[Statement]]       # what the judgement rests on (`[]` will do)
```

(A base with a type parameter, `Expectation[T]`, cannot be a top-level document: the plan's "Phase 0 as found", 0.5.)

| Field | What |
|---|---|
| `how_expected` | One of five steps, least first: `impossible`, `unlikely`, `possible`, `likely`, `expected`. The same steps as a space's degree (`DegreeStep`). There is no "unknown": an expectation not judged is simply not there. For a prescription it is its degree: how likely it was carried out |
| `how_defeated` | How the expectation failed, by the reason the source gives: `ground_failed` (what it rested on did not hold: undermining), `exception` (it held, and this was the exception: undercutting), `not_said` (no reason given, only the denial: rebutting). Default `not_said` |
| `note` | Words. Default `""` |
| `computed_how_expected` | What was proposed of the statement when the expectation was written (one of the five steps, or None) |
| `computed_grounds` | The ids of the statements that proposal rested on (a list of text) |

The last two are **set by the server on every create and update**, whatever the write sent: a client cannot set
them. They are left off forms (`InterfaceMeta(hide_on_forms=...)`).

**Checked at `initialise()`** (`expectations.check_expectation_classes`, after the fields are made): each class
below `Expectation` that is not abstract has `statement`, a single `Cites[...]`, and `grounds`, a list of them, each
a citation that protects what it cites (so that a change to it is marked). A `PanglossModelError` names the class,
the field and what to write:

```
NegativeExpectation: an Expectation cites the statement it is of and the statements it rests on, and its field
'grounds' is missing. Declare both on NegativeExpectation, with your class of statements: `statement:
Cites[Statement]` and `grounds: list[Cites[Statement]]`
```

**Checked when written** (`@before_create` and `@before_update`, both `expectations.checked`):

- the statement cited is **denied, leans against, or is prescribed** by its stored path (the walk,
  `pangloss_models.spaces.signature`): one inside a "not" space; one neither asserted nor denied that leans against
  ("perhaps not", a "not" inside a `Hypothetical`: how sure the negative is is another question than how expected the
  positive was, the user 2026-12-01); one in a space that prescribes (an order), or held by a head whose ground
  prescribes. One that is plainly asserted is refused (`PanglossWriteRefused`, a 422 over the API), and so is one
  that is neither and does not lean against (a plain "perhaps", `Hypothetical`):

  ```
  An expectation is of a statement that is denied (said not to have happened) or prescribed (ordered, forbidden,
  wished): the MemberOf “Grimoald in the army” is asserted as it stands (it is said to have happened), so there is
  nothing to have expected of it. Cite a statement inside a space that denies it (a “not”), or one that prescribes it
  ```

- no ground is the statement itself.

A statement that is not there is left to the citation's own check, which refuses it. **Unlike a judgement, an
expectation may be edited**: a person who thinks again changes it, and `pangloss-history` keeps each version. An
update runs the same checks and sets the computed fields again.

Migrations: `pangloss_library` 0006 (the label index of `Expectation` and the class); the demo's 0029.

## Proposers: what is worked out of the data ✅

So that a person confirms instead of judging from nothing, an expectation can be **proposed** from the data: "he was
a member of the army that fought there, so he was expected". The library has the hook, a list an app appends to:

```python
from pangloss_library.expectations import Asked, Proposal, proposers


async def from_memberships(statement: Asked) -> Proposal | None:
    # read what you need of the statement (statement.id, statement.type) ...
    return Proposal("expected", (membership_id,))    # or None: nothing to say


proposers.append(from_memberships)
```

- A proposer is async, is given the statement (`Asked`: its id and class, as stored) and gives a `Proposal` (one of
  the five steps, the ids of the statements it rests on, and, for showing, why: `reasons`, each an
  `expectations.Reason`; how the expectation failed where the data says, `how_defeated`; the statements its reasons
  say defeat it, `defeaters`; and `defers`, a proposal that gives way to any other) or None.
- **Every proposer is asked, and one answer is taken** (`propose`, `expectations.pick`; the user, 2026-12-01): an
  "impossible" that does not defer always wins (the guard's, by every reading of the dates); otherwise the first
  answer that does not defer (a rule of the project's, below); otherwise the first that defers (the guard's
  "possible"); otherwise none. The library registers its guard of feasibility and its rules (`rules.by_rules`) when
  it is imported, in that order; an app appends its own. Only the step and the grounds are kept and compared: the
  reasons, `how_defeated` and the defeaters are for showing.
- It is asked **when an expectation is written** (what it says is kept in `computed_how_expected` and
  `computed_grounds`) and **when expectations are read** (once for the statement).
- Where what it says now differs from what was kept, the expectation has **new evidence**: a different step, other
  grounds (in any order), something proposed where nothing was, or nothing where something was
  (`expectations.new_evidence`; the reasons are not compared). That is how "a statement written after the judgement
  that bears on it" shows, without anything being stored when it is written.

## The guard of feasibility ✅

"Impossible" with nobody judging, only where the data says so (`pangloss_library.feasibility`; the plan's step 8.2).
Not a feature of lifespans alone: a project says, with a marker on a class of statements, that a statement of it makes
others impossible. A birth rules out anything of the person before it, a death anything after it, a childhood the
holding of an office while it lasts:

```python
from pangloss_library import Excludes, ExpectationMeta


class Birth(Statement):
    born: Person
    _expectation_meta = ExpectationMeta(excludes=[Excludes(entity="born", when="before")])


class Death(Statement):
    died: Person
    _expectation_meta = ExpectationMeta(excludes=[Excludes(entity="died", when="after")])


class Childhood(Statement):
    child: Person
    date: Period
    _expectation_meta = ExpectationMeta(
        excludes=[Excludes(entity="child", when="during", what=["HoldingOffice"])]
    )


class Martian(Entity):
    _expectation_meta = ExpectationMeta(fictional=True)
```

| Option | What |
|---|---|
| `Excludes.entity` | The relation field of the class that names the entity the statement is of (the person born). A field that narrows it in a subclass (`FieldSubclassing`) counts as it |
| `Excludes.when` | `"before"`: nothing of that entity before this statement's date (a birth); `"after"`: nothing after it (a death); `"during"`: nothing while it lasts (a childhood) |
| `Excludes.what` | The names of the classes of statements ruled out, with the classes below them; None (the default), every statement |
| `fictional` | On a class of entities: a statement that names one is impossible, with no ground (the reason says the class is marked fictional) |

A subclass has its parent's marker unless it sets its own, which replaces it whole. **Checked at `initialise()`**
(`feasibility.check_meta`), each a `PanglossModelError` by the name of the class that says it: `excludes` only on a
class of documents, `fictional` only on one of entities; `excludes` a list of `Excludes`; `entity` a relation field of
the class that reaches an entity (with "Did you mean"); `when` one of the three; `what` a list of names of classes of
documents (or None); a class with `excludes` has a date of `pangloss_dates` (a marker on a class with no date could
never apply), and `pangloss_dates` is installed.

**What the guard reads.** Asked of a statement S (the one an expectation is of: denied, leaning against, or
prescribed), as the server sees it, whoever reads (what was kept when an expectation was written must be what is
worked out again; the route shows a ground the reader may not see as hidden):

- S's date: the widest bounds of its dates (`earliest_fuzzy` to `latest_fuzzy`). **No date, nothing judged**; a
  date only unknown counts as none.
- The entities S names in any relation field, directly or through wrappers: real ones only, an entity merged into
  another as the one kept (`pangloss_cypher.named_entities`, which comparison reads with too). **A stand-in is not
  judged** (an `Unreconciled`, a `MatchesCriteria`: it usually stands for a real person not yet identified), nor a
  guess no person has confirmed. An entity that is one of several alternatives of an identification (an
  `Identification` holding two `WeightedAlternative`s or more) is only perhaps the one: what rules it out makes S at
  most "possible".
- For each such entity, the statements X that name it in the field their marker names, of a marked class whose
  `what` covers S's class, **asserted** by their path (the walk says `veridical == 1`: a denied or "perhaps" birth
  does not count), not deleted, with a date. One query, from the entity (and the entities merged into it) back along
  those fields, directly or through wrappers; then X's dates, and the entities X names in that field (whether as an
  alternative).

**Under every reading of the dates.** S is taken as happening at some time within its widest bounds, `[s₁, s₂]`. X
starts within `[a, b]` and ends within `[c, d]`: a date of one moment (`ExactDate`, `DateRange`, an EDTF date) starts
and ends within its own widest bounds; a `Period` or a `Recurrence` starts within its `start`'s and ends within its
`end`'s (an end only unknown is no end: a rule that needs it says nothing). A day is the smallest unit: two things on
the same day may be in either order.

| `when` | Impossible: under every reading | Possible: under some readings only |
|---|---|---|
| `before` | `s₂ < a`: S is before the earliest day X can start | `s₁ ≤ b` |
| `after` | `s₁ > d`: S is after the latest day X can end | `s₂ ≥ c` |
| `during` | `b < s₁` and `s₂ < c`: S's widest span lies within X's narrowest, the part of X certain under every reading (from the latest it can start to the earliest it can end) | the widest spans overlap: `s₁ ≤ d` and `s₂ ≥ a` |

So a `during` rule on a date of one moment never gives "impossible" (nothing lies within a moment under every
reading), and a statement that lasts is judged as a whole only where it lies wholly on the wrong side. Several dates
of one class are taken together, as widely as they go (one part only unknown makes that part unknown).

**The rules that stand** (the user, 2026-11-24 and 2026-12-01):

- **Missing data is "not judged", never "impossible"**: no date on either side, no marked statement, a stand-in.
- **Uncertain data stays uncertain**: "impossible" only when even the widest reading of the dates rules it out;
  "possible" where only some readings do, with why.
- **Nothing counts years**: no age, no arithmetic on a birth date ("he was 18" proves nothing by itself); only a
  statement that rules something out counts.
- **Worked out when shown**: a death recorded later counts at once (as "new evidence" on an expectation written
  before it).

**What it proposes** (`feasibility.judge`): `impossible`, with the X that rule S out under every reading as its
grounds (a fictional entity named for certain has none), where something does; else `possible`, with those that rule
it out under some readings; else nothing. Each reason (`expectations.Reason`) names the entity, the X (`ground`), the
rule (`when`, or `"fictional"`), whether the dates rule it out under every reading (`dates_certain`) and whether the
entity is only one of several alternatives (`one_of`). With no marker and no fictional class in the models, the guard
reads nothing. Not measured at size.

## Expectations by rules ✅

Built 2026-12-01 (the plan's step 8.3; `pangloss_library/rules.py`). "He was a member of the army that fought
there, so he was expected": a project says so with a rule of `pangloss-derived` and marks its `DerivedEdge` class as
an expectation, in the guard's marker:

```python
from pangloss_derived import DerivedEdge, Object, Subject, Var, rule
from pangloss_library import ExpectationMeta


class ExpectedWith(DerivedEdge):
    """A member of a group is expected in what the group does"""

    _expectation_meta = ExpectationMeta(expects="expected", defeated_by=["Illness"])

    member: Annotated[Person, Subject()]
    group: Annotated[Group, Object()]


@rule
def expected_with(a: Var[Person], g: Var[Group]):
    return ExpectedWith.Derive(member=a, group=g).when(MemberOf.Where(member=a, group=g))


class HasAuthorityOver(DerivedEdge):
    _expectation_meta = ExpectationMeta(authority=True)      # its subject over its object

    superior: Annotated[Person, Subject()]
    inferior: Annotated[Person, Object()]
```

| Option (on a `DerivedEdge` class) | What |
|---|---|
| `expects` | The step a fact of the class proposes of a statement that names its two ends: `"expected"`, `"likely"`, `"possible"` or `"unlikely"` ("impossible" is only the guard's) |
| `defeated_by` | The names of the classes of statements that defeat it (with the classes below them): an asserted one of them about an end, at the time, is shown against it |
| `authority` | Its subject has authority over its object: it raises or lowers the degree of an order between the two |

**Checked at `initialise()`** (`rules.check_rules`, after `pangloss_derived` has made its classes), each a
`PanglossModelError` by the name of the class that sets it: `expects` one of the four; `defeated_by` a list of names
of classes of statements (documents), with "Did you mean"; `defeated_by` only with `expects`; `authority` only on a
class that is not symmetric (it has a subject and an object); `excludes` and `fictional` not on a `DerivedEdge`; and
`expects`, `defeated_by` and `authority` not on a model class (`feasibility.check_meta`).

**A rule of expectation**, asked of a statement S (what an expectation may be of: denied, leaning against, or
prescribed), as the server sees it:

- S's entities (`pangloss_cypher.named_entities`, as the guard reads them): real ones, a merged one as the one kept;
  stand-ins and unconfirmed guesses left out; **an entity named only as one of several alternatives of an
  identification is left out too** (it is not known to be the one: a rule says nothing of it).
- The stored facts of the marked classes (`PGDerived` nodes, by their `type`) with an end at one of those entities
  (or at one merged into it), **whose two ends are both among them**, in either order (a symmetric class too), each
  end as the one kept, and two of them.
- **Which facts stand**: a fact's justifications whose status (`pangloss_derived.status`, by the walk) is `asserted`
  or `reported` (`rules.STANDING`), and none of whose evidence is deleted. Not the fact's summed `status`: a fact
  that is `contested` (asserted by one, denied by another) still stands by its asserted justifications, and only
  those are counted. A justification's **statements** are the documents among the nodes of its patterns (derived's
  `nodes`; an entity matched by a pattern is not one): they are the grounds.
- **Dates** (`rules.overlap`, `counted`): S's widest bounds against each statement's widest bounds (of its date
  fields, as the guard reads them). A statement with a known date that cannot overlap S's (the widest spans apart)
  leaves its justification out. They overlap **under every reading** where S's widest span lies within the
  statement's (a battle on 3 May 1300 and a membership "1300"); otherwise they only may, and the reason is not
  certain. A statement with no date counts, not certain. S with no date: everything counts, not certain, each reason
  `undated`. A fact with no justification left counts for nothing.
- **The proposal** (`judge_expects`): the class's step; of several classes, the highest, resting on the statements of
  the counted justifications of its facts; a reason for each statement (`when` `"expects"`, `fact_class`, the
  subject as `entity`, the object as `other`, `ground`, `dates_certain`, `undated`).
- **What defeats it, weighed when shown and never derived**: the asserted statements (by the walk) of a class its
  marker names in `defeated_by`, or one below it, not deleted, that name an end of a fact that counts (directly or
  through wrappers, the guard's query from each end and those merged into it), other than S and not among the
  grounds, whose date may overlap S's (one with no date, or S with none: uncertain). They **do not lower the step**:
  the structure held, and he is the exception (undercutting). Each is a reason (`when` `"defeated_by"`, the end it
  names, the fact's class, the statement as `ground`), the statements are the proposal's `defeaters` (not its
  grounds), and the proposal says `how_defeated="exception"`, which "Judge as suggested" takes into the form.

**A rule of authority**, asked of S when its path **prescribes** it (`Signature.fit`):

- Who gave the order and to whom: the node holding the innermost space that prescribes (as `pangloss_compare`'s
  reading finds it), and the entities of the fields its `Attribution(by=..., to=...)` names (an alternative left
  out). None, or no `to` (only the head's ground prescribes): nothing.
- The degree: S's `Signature.degree` (entered on the space, else its class's default); none, `possible`.
- The standing facts of the classes with `authority` between a giver and an addressee, dates as above against the
  date of the statement that gives the order (else S's).
- A fact giver → addressee: **one step above** the degree ("ordered by someone with authority over the addressee");
  addressee → giver: **one step below** ("ordered to someone with authority over the one who ordered"); both: no
  proposal (the reasons say it is contested, and are shown only with a rule of expectation's proposal, if there is
  one: a reason needs a proposal to be shown); neither: no proposal (the degree stands). The step stays between
  `unlikely` and `expected` (`step_by`): authority never gives "impossible". Grounds: the justifications'
  statements; each reason `when` `"authority"` with its `direction` (`over`, `under`, `contested`).

`rules.by_rules` (one proposer) gives the one of the two that proposes, or of both the higher step (the rule of
expectation's on a tie), in one read transaction; with no marked class it reads nothing. **New data counts without
anyone asking**: derived's worker keeps the facts current, and the rules read them when asked; nothing is stored. A
membership recorded later counts once the worker has derived it (an expectation saved before then shows "new
evidence").

**Left out** (the user and main, 2026-12-01): reading the source's own reason for a denial generically (a `Causes`
conjunction that joins a reason to the negative); the virtual edge classes of 4.1 (d) ("expected but absent", "was to
give to"); suggesting missing grounds (8.6, moved to [suggested-grounds.md](suggested-grounds.md), for later). Not measured at size.

## The route ✅

```
GET /api/expectations/{type}/{ref}
```

The expectations of the statement `ref` (its id) of the class `type` (its own or one above it), as the reader may
see them (unpublished ones only for someone logged in, as everywhere). It writes nothing.

```json
{
  "statement": {"id": "…", "type": "MemberOf", "label": "Grimoald in the Frankish army", "path": [...]},
  "classes": ["NegativeExpectation"],
  "expectable": true,
  "proposal": {
    "howExpected": "impossible",
    "grounds": [{"id": "…", "type": "Death", "label": "Hadrian I dies", "path": [...], "state": "there", "changedSinceCited": false}],
    "reasons": [
      {"entity": {"id": "…", "type": "Person", "label": "Pope Hadrian I"}, "when": "after", "ground": "…",
       "certain": true, "datesCertain": true, "oneOf": false, "factClass": null, "other": null, "direction": null,
       "undated": false}
    ],
    "howDefeated": null,
    "defeaters": []
  },
  "expectations": [
    {
      "id": "…", "type": "NegativeExpectation", "label": "Grimoald was expected among the Franks",
      "howExpected": "expected", "howDefeated": "not_said", "note": "…",
      "statement": {"id": "…", "type": "MemberOf", "label": "…", "path": [...], "state": "there", "changedSinceCited": false},
      "grounds": [{"id": "…", "type": "MemberOf", "label": "…", "path": [...], "state": "there", "changedSinceCited": true}],
      "changedSinceCited": true,
      "newEvidence": false,
      "createdBy": [{"username": "ann", "kind": "user", "version": null, "date": null}],
      "createdWhen": "2026-11-29T10:00:00+00:00"
    }
  ]
}
```

- `classes`: the classes of expectation whose `statement` may cite a statement of this class (what "+" makes).
- `expectable`: whether an expectation may be written of it now (its path denies or prescribes it).
- `proposal`: what the proposers give of it now (asked only where it is `expectable` or has expectations), or null:
  the step, its grounds as references (as the reader sees them, as below), its reasons (of a rule's: `factClass`,
  `other`, the fact's object, `direction` of authority, `undated`), `howDefeated` (null, or `"exception"` where
  something defeats a rule's expectation) and `defeaters`, the statements that do, as references.
- `expectations`: newest first (by when each was made, then by id).
- Each cited statement is a reference with its `path` (for the mark of what it says) and its `state`: `there`;
  `hidden` (in a document the reader may not see: no label and no path given); `removed`.
- `changedSinceCited`: on each reference, its citation's mark (`pangloss_cypher.citations`: a change to a cited
  statement, acknowledged, marks every citation of it); on the expectation, the statement's or any ground's. The
  mark stays until the expectation is saved with it taken off (in its form, where a person says they have looked at
  the citation).
- `newEvidence`: above.
- A **404**, the same for each: no class `type`; an id that is not there or not of `type`; a statement the reader
  may not see; a class no expectation may cite. An id that is not a UUID is a 422.

The read is one read transaction of three statements: the statement; the expectations that cite it (from the
citations of its id, by the indexed `target_id`, then the edge `statement` into each, the class tested after the
match, and `fragments.visible` by the expectation's head); and the grounds' citations of those, then each cited node
as the reader sees it. The proposers are asked after the transaction (a proposer reads the database by itself), and
the proposal's grounds are read as the reader sees them in a second read transaction.
Not measured at size.

An expectation is written by the ordinary `POST /api/NAME` of the project's class (logged in, as every write).

## The interface ✅

`pangloss_library`'s module adds a section after the contents of a statement's page, "How expected was it?"
(`itemSections.Expectations`, `components/ExpectationsSection.tsx`). It is drawn only for a class that some class of
expectation may cite: the library tells the interface so through `hooks.definition_extras` (`extras.expectedBy` on
each such class, `extras.expectation` on each class of expectation), so no other page asks the route.

- Each expectation, newest first: its chip (to its own page, where it is edited), its step as five cells (those up to
  it filled) and the step's word (core's `useDegreeName`, as a space's degree is said), how it failed in words, who
  made it and when; "What it cites has changed since it was judged" and "New evidence since this was judged" where
  they hold; the note; "Rests on" and each ground as a `ReferenceChip` with the mark of what its path says (a ground
  the reader may not see is said to be so; one that changed says "changed since cited").
- "No one has judged how expected this was" where there is none.
- For someone logged in, where the statement may be judged (`expectable`), "+ Judge how expected it was" opens the
  form of a new expectation in a dialog (core's `NewEntityDialog`; the type first where several classes may cite it),
  its `statement` filled with the statement of the page. Saved, the section is read again.
- A statement that is plainly asserted and that no one has judged has no section; one that was judged (and has
  changed since) shows its expectations, with no "+".
- Where something is proposed (the route's `proposal`), above the expectations: "Suggested" and its step (five
  cells and the word), and each reason in words, the entity and the statement that rules it out as `ReferenceChip`s:
  "[Pope Hadrian I] nothing after [Hadrian I dies]: this is later, by every reading of the dates" (or "this may be
  later, by some readings of the dates"; "if it is the one meant: it is one of several it may be"; "[Zarglqwargl] is
  of a kind the project marks as fictional"). A rule's reason: the fact's subject, its class in words (its
  translation, else its name, "Expected with") and its object as `ReferenceChip`s, then the statement it rests on:
  "[Grimoald] Expected with [The Frankish army] [Grimoald in the Frankish army]"; "uncertain: the dates may not
  overlap", or "uncertain: the date of this is not known"; one of authority ends with "ordered by someone with
  authority over the addressee" (or "ordered to someone with authority over the one who ordered", "authority runs
  both ways between the two: contested"); a defeater: "[Grimoald] defeated by [Grimoald ill]". Where something
  defeats it, the suggestion says "It held, and this was the exception". For someone logged in, where it may be
  judged, "Judge as suggested" opens the same form, lazily loaded as "+"'s is, with the statement, the step, the
  grounds the reader sees and how it failed filled in (`takingProposal`).

Every string is a slot of the library's `translations/ui.jsonc` (English, German, French); the model's words are in
its `translations/models.jsonc`. In the form, the five steps and the three ways of failing are pills, each by its name ("Likely"; "What it rested on
did not hold", "It held, and this was the exception", "No reason given"), from the `values` of the two fields in
`translations/models.jsonc` (since 2026-12-08: the form said the stored values, `ground_failed`, before; see
[translations](translations.md), "the fixed texts of a field").

## Notable absences, and denials worth recording ✅

Built 2026-12-01 (the plan's step 8.5; `pangloss_library/absences.py`). Expectations seen from elsewhere than the
statement's own page:

```
GET /api/absences/{id}                 the notable absences of the entity `id` (operation `notable_absences`)
GET /api/impossible-denials/{id}       the denials of the document `id` that could not have happened (`impossible_denials`)
```

(Not below `/api/expectations`, whose `/{type}/{ref}` would take them.) Both read as the reader may see, write
nothing, and give a **404** where there is no class of expectation in the project.

**Notable absences of an entity** (`notable_absences`): the statements that **name the entity** (as the guard and
the rules name a statement's entities: in a relation field of the class that reaches an entity, directly or through
the fields a wrapper holds its contents in; no stand-in, nothing below a guess no one has confirmed; an entity merged
into it counts as it), of a class some class of expectation may cite, **denied** as an expectation takes it (the
walk says denied, or "perhaps not"; **not** what is prescribed, though an expectation may be of that), not deleted,
whose positive was **likely or expected**: by a person's judgement, the newest `Expectation` of it the reader may see
(as `read` orders them), else by what the proposers give (`expectations.propose`). A judgement below likely leaves a
statement out, whatever is proposed.

```json
{
  "entity": {"id": "…", "type": "Person", "label": "Grimoald"},
  "absences": [
    {
      "statement": {"id": "…", "type": "Activity", "label": "Grimoald with the army at Capua", "path": [...],
                    "state": "there", "changedSinceCited": false},
      "howExpected": "expected",
      "judged": false,
      "expectation": null,
      "others": [{"id": "…", "type": "Group", "label": "The Frankish army"}]
    }
  ],
  "considered": 2,
  "notConsidered": 0
}
```

- `absences`: expected first, then likely; then by the statement's label. `expectation`: the judgement that decided
  (`judged`), as a reference. `others`: the other entities the statement names (as the ones kept), by label.
- A statement the reader may not see is kept by its id: `state` `hidden`, no label, no path, no `others` (as a ground
  is in the route of a statement's expectations).
- A 404 also where the id is not an entity, is deleted, or is merged into another (its page shows the one kept).

**Denials worth recording** (`impossible_denials`): the denied statements (as above) of the document `id`, itself or
in its contents (those whose path passes through it), whose positive was **impossible**: judged so by the newest
judgement the reader sees, or, with none, so proposed (the guard of feasibility, by every reading of the dates).

```json
{
  "document": {"id": "…", "type": "Factoid", "label": "Hadrian not at the coronation"},
  "denials": [
    {
      "statement": {"id": "…", "type": "Activity", "label": "Hadrian at the coronation", "path": [...], "state": "there",
                    "changedSinceCited": false},
      "judged": false,
      "expectation": null,
      "reasons": [{"entity": {...}, "when": "after", "ground": "…", "certain": true, ...}],
      "grounds": [{"id": "…", "type": "Death", "label": "Hadrian I dies", "path": [...], "state": "there", ...}]
    }
  ],
  "considered": 1,
  "notConsidered": 0
}
```

`reasons` and `grounds` are the proposal's (as in `proposal` of the statement's route), empty for a judged one. A 404
where the reader may not see the document.

**The work is bounded**: the statements are found in one query (from the entity and those merged into it back along
the fields of the classes an expectation may cite, as the guard's query goes, a `UNION` of direct and through
wrappers; of a document, its head's nodes by the indexed `head_node_id`), the judgements of them read in a second, in
one read transaction; the proposers are asked only of those no one has judged, one at a time (each reads by itself);
and at most **50** statements are considered (`absences.MOST`; those judged first, then by id), `notConsidered` the
rest. Measured roughly on the live tests' world (a dozen statements, local Memgraph): see the plan's 8.5 as built. Not
measured at size.

**In the interface**, both in the library's module:

- **"Expected, and not there"** (`itemSections.NotableAbsences`, `components/NotableAbsences.tsx`), after the
  contents of an entity's page, where the project has a class of expectation (some class with `extras.expectation`:
  no other page asks): a line of words, then each absence: the statement as a `ReferenceChip` with the mark of what
  its path says (one the reader may not see said to be so), its step (five cells and the word, as in "How expected
  was it?"), "judged" or "suggested", and "with" and the other entities as `ReferenceChip`s; under them, "N more
  statements that deny something of this were not looked at" past the cap. Nothing where there is none. Read again on
  login and logout.
- **The notice of denials of the impossible** (`itemNotices.ImpossibleDenial`, `components/ImpossibleDenial.tsx`),
  above the contents of a document's page, for someone logged in, of a class people write (core's `canEdit`), not
  itself a class of expectation, in a project with one: a yellow notice (what waits for a person). At its head, once,
  "This document denies what could not have happened anyway". Then each denial under a rule of its own: the statement
  as a chip and, set in from a rule at the left, "Impossible because" and the guard's reasons in words with their
  chips (as in the section's "Suggested"), or "judged impossible in" and the expectation's chip (restyled 2026-12-08:
  the first form said "This denies something..." on every denial and ended "Is it worth recording?", which did not
  say what was asked; the notice now asks nothing). No action of its own: it is a
  prompt to whoever reviews the document. The library does not import `pangloss-review`.

**Left out** (main's brief, 2026-12-01): **an event's page** ("who was expected and was not"): in the demo an event
is a statement, so this needs comparison's pairing of statements that tell of one event, and is left to step 6.7
(built since: next).

### On an event's page: comparison's step 6.7 ✅

`pangloss-compare` reads the liveness of each denied (or "perhaps not") statement it compares, as the routes here do:
`absences.judgements` in its read transaction (the newest expectation the reader may see, in bulk), then
`absences.steps` after it (the proposers, of those no one judged; at most `MOST`). `steps` is the one function the
routes here and comparison share. A contradiction, a tension and a notable absence are weighed by it, and an asserted
event and a denial naming someone more at it, likely or expected, are `notable_absence`: so the event's "Compared"
section lists who was expected at it and was not, the denial as a chip, with how expected it was. The whole of it is
in [compare.md](compare.md#liveness-in-the-verdict-).

## In similarity: the graph parts (step 8.4) ✅

Built 2026-12-01 in `pangloss-fastrp` (the page is [FastRP](fastrp.md#weighted-joins-a-persons-judgement)), by the
user's decision of the same day (both networks). The newest expectation of a statement, as the graph sees it, weighs
the statement's joins:

- in the graph part, `"graph"` (the structural network), a statement denied or leaning against that a person has
  judged joins at the weight of the judged step (`FASTRP_LIVENESS_WEIGHTS`: impossible 0, unlikely 0.25, possible
  0.5, likely 0.75, expected 1). **The empty end joins nothing**: judged impossible, it is out of the graph as a
  deleted statement is. Not judged, it joins at 1, as before;
- in the second part, `"actual"` (who met whom), what is prescribed joins at the judged step in place of its space's
  degree (`FASTRP_DEGREE_WEIGHTS`, the table of degrees: a prescription's judgement is its degree). What is denied
  stays out of it whatever is judged.

**Judgements only, not proposals**: what the guard and the rules propose is worked out when a statement is shown and
stored only when a person confirms it (as everywhere here), and asking every proposer of every statement at a
rebuild would be a query or more for each. A statement no one has judged weighs as it did before 8.4, whatever the
guard would say of it.

It is read only where `pangloss-fastrp` and `pangloss-library` are installed and a class of expectation exists
(`pangloss-fastrp` does not depend on the library). A rebuild reads every judgement at once, from the expectations
(`absences.judgements(tx, None, ...)`, the same reading `pangloss-compare` weighs a denial's liveness by); a refresh
the judgements of what it reads. A write, update, delete or undelete of an expectation marks the heads of the
statements it judges, now and before, for the vectors' worker. Publishing one does not (`TODO.md`).

## The demo

`demo_app.models.NegativeExpectation` cites the demo's `Statement`s. `populate.py`'s `add_comparisons` writes one,
last: "Grimoald was expected among the Franks", of the denied membership in the Liber pontificalis' "Grimoald never
among the Franks", resting on the Lorsch annals' membership, `expected`, `not_said`; `comparisons_missing` asks for
it. The demo's database is not migrated (the user makes it afresh, D18).

`Birth` (nothing of the person before it) and `Death` (nothing after it) are marked; `add_comparisons` writes Pope
Hadrian I's death on Christmas Day 795 (the Frankish annals) and the Lorsch annals' denial that he was at the
coronation of 800, whose page suggests "impossible", resting on the death. Migration 0030 (written and read, not
applied; it also replaces the vector indexes of the class part, whose dimension follows the number of classes).

`demo_app/derived.py` marks the rule `expected_with`: `ExpectedWith(member, group)` from a `MemberOf`,
`ExpectationMeta(expects="expected")`, with no `defeated_by` (the demo has no class of illness or captivity). Its
`add_comparisons` writes, before the expectation, the Frankish army taking Capua in 787 (the Frankish annals) and the
Liber pontificalis' denial that Grimoald was with the army there; once the worker has derived the fact, that page
suggests "expected", resting on the Lorsch annals' membership (787). No migration (a `DerivedEdge` class is no
model). The same rule also proposes "expected" of the denied membership itself (it names Grimoald and the army), so
`add_comparisons` brings the derived facts up to date (`run_pending_derivations`, which takes the worker's lease)
before it writes that expectation: what is proposed is kept with it, and it shows no "new evidence" of what it
already says.

On the demo's data (not checked in the demo's interface: its database is not migrated): **Grimoald**'s page should
list, under "Expected, and not there", the denied membership "Grimoald in the Frankish army" (judged `expected`, with
the Frankish army) and "Grimoald with the army at Capua" (suggested `expected` by the rule once the worker has
derived the fact, with the army and Capua); so should the Frankish army's page, and Capua's the second. Hadrian I's
absence from the coronation is `impossible`, not a notable absence: the page of the Lorsch annals' factoid "Hadrian not
at the coronation" (and of the statement), for someone logged in, has the notice "This document denies what could not have happened anyway".

## Tests

- Similarity (step 8.4), in `pangloss-fastrp`: pure, `tests/test_fastrp_judged.py` (each case of both tables, the
  joins, the settings, the signatures); live on both backends, `tests/live/test_fastrp_judged_live.py` (a rebuild
  reads the newest judgement; a judgement written, changed, moved to another head's statement and deleted, each
  followed by one turn of the worker).

- Pure (`packages/pangloss-library/tests/test_expectation_model.py`): the model and its defaults; the five steps and
  the three ways; each citing field of the wrong shape refused by name; what a path says (asserted, denied,
  prescribed, neither); a refusal's words; a ground that is the statement; what the proposers give kept whatever was
  sent, every proposer asked; `new_evidence`; what the interface is told.
- Pure, the guard (`packages/pangloss-library/tests/test_feasibility.py`): each case of the comparison of dates
  (before, after, during; under every reading, some, none; a part not known), several dates together, what is
  proposed (a missing date on either side, an alternative on either side, a fictional entity, an entity not named,
  the certain deciding), only an asserted statement counting, `what` with a subclass, a field narrowed, the marker's
  refusals, the guard first among the proposers, the route's `proposal`.
- Live, the guard, on both backends (`pangloss_testing/conformance/test_feasibility_live.py`): a death recorded makes
  a statement of the dead after it impossible with the death as its ground (by the guard and in the route), kept
  with an expectation written then; one recorded after an expectation was written is new evidence; an uncertain
  death gives "possible", a denied one nothing; a birth; a childhood (a period, and only of the class it names); an
  entity merged into the one named; one of two alternatives; a fictional entity; a statement with no date.
- Live, on both backends (`pangloss_testing/conformance/test_expectations_live.py`): written and read; of a
  prescribed statement; refused for an asserted one (by the models and over the API); edited, and refused when
  moved to an asserted statement; the computed fields kept on create and update; the route (newest first, the
  references, a class above, an empty list, `expectable`, the 404s, what is unpublished); "changed since cited" of
  a ground and of the statement; "new evidence" with a made-up proposer whose answer changes after the judgement.
- Pure, the rules (`packages/pangloss-library/tests/test_expectation_rules.py`): which proposal is taken (`pick`),
  every proposer asked; facts matched by both ends in either order, symmetric, merged; a justification by its status
  and dates (overlap under every reading, some, none; no date on either side); the highest step, a fact with nothing
  left; defeaters shown, at either end, uncertain, not lowering the step; authority raising, lowering, contested,
  none, kept within the steps; the rules' two answers together; the marker's refusals on a `DerivedEdge` class and on
  a model class; the route's `proposal` with `howDefeated` and `defeaters`.
- Live, the rules, on both backends (`pangloss_testing/conformance/test_expectation_rules_live.py`, with derived's
  worker): a membership makes a denied battle of its group "expected" with the membership as ground (by the rules and
  in the route); one of another time, or denied, nothing; one written after an expectation is new evidence; an
  illness at the time shown as a defeater, not lowering it (others of another year or denied, not); a death before
  the battle still "impossible"; authority raising and lowering an order's degree, another year not counting, both
  ways contested.
- Pure, from elsewhere (`packages/pangloss-library/tests/test_absences.py`): what counts as denied (not what is
  prescribed, "perhaps not" too), the classes and edges read, the newest judgement, the cap (judged first), what a
  document holds, the routes' answers (a hidden statement with no label or path), the paths that do not clash.
- Live, from elsewhere, on both backends (`pangloss_testing/conformance/test_absences_live.py`, with derived's
  worker): a person's absences (one judged likely, one a rule suggests, one judged below likely by the newer of two
  judgements left out, an asserted, a prescribed and one with nothing proposed left out, one naming an entity merged
  into the person, the other entities named, another person's page), the 404s, a statement the reader may not see and
  a judgement the reader may not see; the cap; a document's impossible denial with its reason and ground, a judged
  one, its statement's own page, none of an asserted or a likely one, the 404s.
- The module (Vitest, `expectations.test.ts`, `ExpectationsSection.test.tsx`, `NotableAbsences.test.tsx`,
  `ImpossibleDenial.test.tsx`), and in a browser
  (`e2e/test_expectations.py`, `e2e/test_dev_mode.py::test_how_expected_a_denied_claim_was`,
  `::test_what_the_data_rules_out_of_a_denied_voyage`, `::test_what_a_rule_suggests_of_a_denied_muster` and
  `::test_notable_absences_and_a_denial_worth_recording`,
  `e2e/test_code_splitting.py`; `e2e/COVERAGE.md`).
