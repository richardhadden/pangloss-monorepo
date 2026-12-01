# Suggested grounds for an expectation ⏳

Not built. Moved here on 2026-12-01 from step 8.6 of [the build plan of semantic spaces and
comparison](spaces-and-comparison-plan.md#phase-8-negatives-that-record-a-relation), so that the plan could be
closed. The user's word on 2026-12-01: left for later. The design it comes from is in [Negatives that record a
relation](semantic-space-fields.md#negatives-that-record-a-relation), "Suggesting the grounds". What is built
already is in [expectations.md](expectations.md).

## What it is for

A person judges how expected a denied statement was (an `Expectation`) and cites the statements the judgement rests
on, its grounds. For example, "Grimoald was not with the Frankish army at Capua" is notable because "Grimoald served in
the Frankish army as a hostage". The ground is often missing from the data, or present and not cited. The aim is
for Pangloss to suggest grounds for a person to confirm. It must never suggest a ground the source itself
undermines, as in "he was not there, because he had left the army".

## A proposal, in three stages (main's, 2026-12-01; not yet agreed)

Build stage 1, then stage 2, then judge whether stage 3 is needed.

### 1. Point to what is recorded already

In "How expected was it?" (`ExpectationsSection`), a short list headed "Possible grounds" shows statements
that are in the data and not yet cited. One click adds a statement to the form's grounds. Nothing is created and
nothing new is needed in review.

- **Where candidates come from**:
  - statements naming the same entities as the denied statement (named as the guard and the rules name them:
    `pangloss_cypher.named_entities`);
  - within its dates (widest bounds, as 8.2 and 8.3 read them);
  - of classes the project marks as able to ground an expectation. A marker is needed, perhaps on
    `ExpectationMeta` (membership, whereabouts).
- **Rules one fact short**: a rule of expectation (8.3, `ExpectationMeta(expects=)` on a `DerivedEdge`) whose
  derived fact is missing because one premise is missing or only nearly there. The statement nearest to the
  missing premise is offered.
- **Order**: by comparison's verdict and by the vectors' nearness (`pangloss-compare`, `pangloss-vectors`).
- **When**: on asking ("Find grounds"), not computed for every page and not as a background job.

### 2. Leave out what the source undermines

Before a candidate is shown, it is compared (`pangloss_compare.maths.verdict`) with the other statements of the
denial's own source, meaning its factoid and the factoids sharing its ground (`Told.source`). A candidate in
`contradiction` or `tension` with something the source says is dropped. A `Causes` the source gives with the denial
counts here too; reading it is also left open in 8.3.

### 3. Propose a new statement where none is recorded

Where a rule needs a premise ("Grimoald was a member of the army") and nothing in the data is near it, Pangloss
drafts the statement from the rule's pattern, with the entities filled in, and a person confirms or rejects it.

- **Whose claim it is**: every statement in Pangloss is some source's claim, and this one has no source. It is the
  historian's own inference, so a confirmed draft is saved as the confirming person's own claim, in a document of
  the inference kind, never as if a source had said it. A project needs such a class (the demo has `Inference`).
- **New in review**: today only an entity can be suggested (`hooks.unconfirmed`, an identification a toolchain
  suggested). A statement waiting to be confirmed or rejected needs its own place in `pangloss-review`: a queue
  of suggested statements, confirm and reject, and what a rejection keeps so that the suggestion is not made again.
  This is the large part of the work.
- A batch of suggestions in review, made by a worker, could follow once the suggestions on asking are seen to be
  worth having.

## Open

- The marker for the classes that can ground an expectation (stage 1).
- Whether stage 3 is wanted at all.
- The cost on a large database of finding candidates by entity and date (not measured).
