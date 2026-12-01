# How expected a denied statement was (`Expectation`, `pangloss-library`) 🚧

A person's judgement of how much a statement that a source denies was to be expected otherwise, or of a statement
that was ordered, forbidden or wished, how likely it was carried out. Built as step 8.1 of [the build plan of
semantic spaces and comparison](spaces-and-comparison-plan.md#phase-8-negatives-that-record-a-relation), from the
design in [Negatives that record a relation](semantic-space-fields.md#negatives-that-record-a-relation) (D9,
decided 2026-11-25 as proposed).

**Built (2026-11-29)**: the model and its checks, the hook that proposes an expectation (empty), the route, the
section on a statement's page, the demo's class and one expectation. **Not built**: anything that proposes (the
guard of feasibility, step 8.2; rules of expectation, step 8.3); the use of an expectation by similarity (8.4), the
other parts of the interface (8.5: notable absences on a person's and an event's page, review); the source's side
(`Not(answers=..., corrects=...)`, left open by D9).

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

## Proposers: what is worked out of the data ✅ (the hook; nothing fills it yet)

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
  the five steps, and the ids of the statements it rests on) or None.
- **The first proposer that proposes something decides** (`propose`); the rest are not asked.
- It is asked **when an expectation is written** (what it says is kept in `computed_how_expected` and
  `computed_grounds`) and **when expectations are read** (once for the statement).
- Where what it says now differs from what was kept, the expectation has **new evidence**: a different step, other
  grounds (in any order), something proposed where nothing was, or nothing where something was
  (`expectations.new_evidence`). That is how "a statement written after the judgement that bears on it" shows,
  without anything being stored when it is written.

Nothing registers a proposer in 8.1, so both computed fields are None and empty, and there is never new evidence.
Steps 8.2 (the guard of feasibility) and 8.3 (rules of expectation) will add proposers.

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
as the reader sees it. The proposers are asked after the transaction (a proposer reads the database by itself).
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

Every string is a slot of the library's `translations/ui.jsonc` (English, German, French); the model's words are in
its `translations/models.jsonc`. In the form, the five steps and the three ways of failing are pills with their
stored values (`likely`, `ground_failed`): the form says a literal's values as they are, except a space's degree.

## The demo

`demo_app.models.NegativeExpectation` cites the demo's `Statement`s. `populate.py`'s `add_comparisons` writes one,
last: "Grimoald was expected among the Franks", of the denied membership in the Liber pontificalis' "Grimoald never
among the Franks", resting on the Lorsch annals' membership, `expected`, `not_said`; `comparisons_missing` asks for
it. The demo's database is not migrated (the user makes it afresh, D18).

## Tests

- Pure (`packages/pangloss-library/tests/test_expectation_model.py`): the model and its defaults; the five steps and
  the three ways; each citing field of the wrong shape refused by name; what a path says (asserted, denied,
  prescribed, neither); a refusal's words; a ground that is the statement; what the proposers give kept whatever was
  sent, the first proposal deciding; `new_evidence`; what the interface is told.
- Live, on both backends (`pangloss_testing/conformance/test_expectations_live.py`): written and read; of a
  prescribed statement; refused for an asserted one (by the models and over the API); edited, and refused when
  moved to an asserted statement; the computed fields kept on create and update; the route (newest first, the
  references, a class above, an empty list, `expectable`, the 404s, what is unpublished); "changed since cited" of
  a ground and of the statement; "new evidence" with a made-up proposer whose answer changes after the judgement.
- The module (Vitest, `expectations.test.ts`, `ExpectationsSection.test.tsx`), and in a browser
  (`e2e/test_expectations.py`, `e2e/test_dev_mode.py::test_how_expected_a_denied_claim_was`; `e2e/COVERAGE.md`).
