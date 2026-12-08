# pangloss-library

Ready-made models for Pangloss, built from its primitives.

- `WeightedAlternative[T]` (a `Conjunction`): one of several things, not known which, each with how likely it
  is the one meant, and exclusive for derived relations (one at a time). `alternatives: Annotated[list[ViaEdge[T, Likelihood]], MinLen(1), SumsTo("percent")]`.
- `Likelihood` (an `EdgeModel`): `percent`, 1 to 100, edited with a slider.
- `Identification[T]` and `IdentificationByToolchain[T]` (`ReifiedRelation`s): a name in a source identified, by a
  person or (to be confirmed, with `pangloss-review`) by a toolchain; `IdentificationFromText[T]` and
  `IdentificationByToolchainFromText[T]` keep what the source wrote (`text`), and the second becomes the first when
  it is confirmed. Each class of suggestion is checked at `initialise()` against the class it becomes
  (`confirmed_as`; [shares-plan.md](../../implementation_docs/shares-plan.md), "Identifications that keep what the
  source wrote").
- `SameEntity[T]` (a `ReifiedRelationDocument`): a statement that two entities are one, `target` (exactly two) and
  `argument`. Its relation is an `IdentityClaim()`, a field marker (a `KeepOnMerge()`) that a project can put on a
  relation of its own statement class instead. An entity's page lists what it is said to be the same as (the
  interface module's `IdentitySection`), and a merge of the two leaves the statement naming both
  ([duplicate entities](../../implementation_docs/entity-identity.md)).
- `pangloss_library.clusters.cluster(entity)`: the entities joined to one by such statements, at any number of
  steps (or `steps="one"`), with the statements and what to warn of; `GET /api/identity/{id}/cluster`; and the
  search key `$same_as` (`Person.Where(same_as_=a)`). Read when asked, never stored, and used by nothing that
  does not ask. It needs a backend that runs Cypher (or the SDK, which asks the API).
- `Expectation` (an abstract `Document`): a person's judgement of how expected a denied statement was (or how likely
  one that was ordered was carried out): `how_expected` (five steps, impossible to expected), `how_defeated`, `note`,
  and what was proposed when it was judged (`computed_how_expected`, `computed_grounds`, set by the server). The
  project's class below it cites the statement and what it rests on (`statement: Cites[Statement]`, `grounds:
  list[Cites[Statement]]`); an app adds what proposes an expectation to `pangloss_library.expectations.proposers`;
  `GET /api/expectations/{type}/{ref}`; the section "How expected was it?" on a statement's page; an entity's
  notable absences (`GET /api/absences/{id}`, the section "Expected, and not there") and a document's denials of
  what could not have happened (`GET /api/impossible-denials/{id}`, the notice "This document denies what could not have happened anyway")
  ([expectations](../../implementation_docs/expectations.md)). It needs a backend that runs Cypher.
- The guard of feasibility, the first of those proposers: a class of statements marked
  `_expectation_meta = ExpectationMeta(excludes=[Excludes(entity="died", when="after")])` (`before`, `after`,
  `during`, `what=[...]`) makes others impossible, and a class of entities marked `ExpectationMeta(fictional=True)`
  is not real; a denied statement the data rules out under every reading of the dates is suggested "impossible"
  ("possible" under some readings only; missing data and stand-ins not judged).

On an item's page a `WeightedAlternative` has its own card (its interface module, `pangloss_library:WeightedAlternativeCard`):
no head, each alternative with its likelihood at the end of its chip ("19%"), and the name of the field only when
there are several. The library has the translations of its models (`translations/models.jsonc`: "% likelihood"); a
project changes them in its own overrides.

The percentages add up to 100: the server refuses what does not, and the interface keeps them to it (dragging
one, the others give way in proportion; one added is given an even share; one taken away, the others share
the whole).

```python
INSTALLED_APPS = [..., "pangloss_library"]
```

```python
from pangloss_library import WeightedAlternative


class Statement(Document):
    suspect: WeightedAlternative[Person]
```

The same can be declared in a project with the primitives (another name, another edge model):

```python
from pangloss_interface import Slider
from pangloss_models import SumsTo


class Probability(EdgeModel):
    percent: Annotated[int, Ge(1), Le(100), Slider()]


class Alternative[T](Conjunction):
    alternatives: Annotated[list[ViaEdge[T, Probability]], SumsTo("percent")]
```

See implementation_docs/shares-plan.md.
