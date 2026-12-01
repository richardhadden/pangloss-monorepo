# How expected a denied statement was (`Expectation`, `pangloss-library`) 🚧

A person's judgement of how much a statement that a source denies was to be expected otherwise, or of a statement
that was ordered, forbidden or wished, how likely it was carried out. Built as step 8.1 of [the build plan of
semantic spaces and comparison](spaces-and-comparison-plan.md#phase-8-negatives-that-record-a-relation), from the
design in [Negatives that record a relation](semantic-space-fields.md#negatives-that-record-a-relation) (D9,
decided 2026-11-25 as proposed).

**Built (2026-11-29)**: the model and its checks, the hook that proposes an expectation, the route, the section on a
statement's page, the demo's class and one expectation. **Built (2026-12-01)**: the guard of feasibility (step 8.2):
a marker by which a project says which statements make others impossible, and the first proposer, which suggests
"impossible" (or "possible") from them, shown in the section with its reasons. **Not built**: rules of expectation
(step 8.3); the use of an expectation by similarity (8.4), the other parts of the interface (8.5: notable absences on
a person's and an event's page, review); the source's side (`Not(answers=..., corrects=...)`, left open by D9).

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
  `expectations.Reason`) or None.
- **The first proposer that proposes something decides** (`propose`); the rest are not asked. The library puts its
  guard of feasibility first (below), when it is imported; an app's proposers come after it. So where the guard has
  something to say ("impossible", or "possible" where only some readings of the dates rule it out) no rule of
  expectation (8.3) is asked.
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
       "certain": true, "datesCertain": true, "oneOf": false}
    ]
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
  the step, its grounds as references (as the reader sees them, as below), and its reasons.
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
  of a kind the project marks as fictional"). For someone logged in, where it may be judged, "Judge as suggested"
  opens the same form, lazily loaded as "+"'s is, with the statement, the step and the grounds the reader sees filled
  in (`takingProposal`).

Every string is a slot of the library's `translations/ui.jsonc` (English, German, French); the model's words are in
its `translations/models.jsonc`. In the form, the five steps and the three ways of failing are pills with their
stored values (`likely`, `ground_failed`): the form says a literal's values as they are, except a space's degree.

## The demo

`demo_app.models.NegativeExpectation` cites the demo's `Statement`s. `populate.py`'s `add_comparisons` writes one,
last: "Grimoald was expected among the Franks", of the denied membership in the Liber pontificalis' "Grimoald never
among the Franks", resting on the Lorsch annals' membership, `expected`, `not_said`; `comparisons_missing` asks for
it. The demo's database is not migrated (the user makes it afresh, D18).

`Birth` (nothing of the person before it) and `Death` (nothing after it) are marked; `add_comparisons` writes Pope
Hadrian I's death on Christmas Day 795 (the Frankish annals) and the Lorsch annals' denial that he was at the
coronation of 800, whose page suggests "impossible", resting on the death. Migration 0030 (written and read, not
applied; it also replaces the vector indexes of the class part, whose dimension follows the number of classes).

## Tests

- Pure (`packages/pangloss-library/tests/test_expectation_model.py`): the model and its defaults; the five steps and
  the three ways; each citing field of the wrong shape refused by name; what a path says (asserted, denied,
  prescribed, neither); a refusal's words; a ground that is the statement; what the proposers give kept whatever was
  sent, the first proposal deciding; `new_evidence`; what the interface is told.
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
- The module (Vitest, `expectations.test.ts`, `ExpectationsSection.test.tsx`), and in a browser
  (`e2e/test_expectations.py`, `e2e/test_dev_mode.py::test_how_expected_a_denied_claim_was` and
  `::test_what_the_data_rules_out_of_a_denied_voyage`, `e2e/test_code_splitting.py`; `e2e/COVERAGE.md`).
