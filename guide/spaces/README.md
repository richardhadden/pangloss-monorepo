# Statements that are not simply asserted

A statement on its own is what the source says happened. Sources also say that something did *not* happen, that it
may have happened, that someone reported it, or that someone ordered it to be done. A **semantic space** is a
wrapper round one or more statements that says how the source holds them: denied, possible, reported, ordered. The
statement inside keeps all its fields, so it can still be found, listed and compared; the space says that it is not
thereby asserted. Each space class declares, in a few options, how it behaves, and Pangloss works out from those
what a statement nested in several spaces comes to ("the walk"). Derived relations, identity claims, the RDF export,
similarity and comparison all read the result.

This page is for the people who write the models. For the people who enter data there is a page without any model
words that a project can hand on: [Entering what a source says](entering-data.md). The reference is
[semantic spaces](../../implementation_docs/semantic-spaces.md); the design and its reasons are in
[the fields of a semantic space](../../implementation_docs/semantic-space-fields.md).

The running example of this page is a chronicle that tells of a king, his captain and a bridge.

## 1. Declaring a space

```python
from typing import Annotated

from pangloss_models import Degree, DegreeStep, Modal, SemanticSpace


class Not[T](SemanticSpace[T]):
    """The source says this did not happen"""

    _meta = SemanticSpace.Meta(logical="not")


class Perhaps[T](SemanticSpace[T]):
    """The source says this may have happened"""

    _meta = SemanticSpace.Meta(logical=Modal("possibility", "epistemic"))
    how_likely: Annotated[DegreeStep | None, Degree()] = None


class Reported[T](SemanticSpace[T]):
    """The source says someone told of this"""
```

A space is generic: `Not[Statement]` in a field holds statements. It is stored as a node of its own, with what it
holds under `contents`, and it is never empty. A field offers it beside the plain statement:

```python
class Factoid(Document):
    source: Source
    statements: list[Statement | Not[Statement] | Perhaps[Statement] | Reported[Statement]]
```

`Reported` sets nothing, and that is a meaning too: what it holds is neither asserted nor denied, and nothing more is
said. A project that sets no option on any space gets exactly that for all of them.

## 2. The four options

They are given in `SemanticSpace.Meta(...)`. They say how a space behaves, not what it is called, so your own
`Rumoured` or `Befehl` needs nothing from the core.

| Option | Values | Left out | What it changes |
|---|---|---|---|
| `veridical` | `1`, `0`, `-1` | `-1` for a "not", else `0` | Whether what is inside is taken to be so (`1`), denied (`-1`), or neither (`0`) |
| `fit` | `"describes"`, `"prescribes"` | `"describes"` | Whether the contents say how things are, or how they are to be made (an order, a permission, a promise) |
| `logical` | `"not"`, `Modal(force, flavour, of_not=False)`, or `None` | `None` | Its logic, where it has one: a negation, or a modality |
| `unary` | `True`, `False` | `True` for a "not" and for a modal with `of_not=True` | Whether it holds one item only |

One example of each:

- **`veridical=1`**: a space whose contents the source commits to, such as "he knew that...":
  `class Known[T](SemanticSpace[T]): _meta = SemanticSpace.Meta(veridical=1)`. What is in a `Known` counts as
  asserted everywhere, as if it were in no space. You rarely need it: nesting with no space is already asserted.
- **`fit="prescribes"`**: what is inside is something someone required, not something that happened. Comparison
  then asks whether it was carried out, instead of whether it agrees.
- **`logical`**: `"not"` is a negation (`Not` above). `Modal("possibility", "epistemic")` is "might have":
  `force` is `"necessity"` or `"possibility"`, and `flavour` is your own word (one word, no spaces) for the kind of
  modality: `"epistemic"` for what is known, `"command"` for orders, `"canon_law"` for what a law allows. With
  `of_not=True` it is a modality of the negation: `Modal("necessity", "command", of_not=True)` is "ordered not to".
- **`unary=True`**: the space holds exactly one item. A "not" is unary already, since "not (A and B)" is not "not A
  and not B". A space that is not unary may hold several items, and each is read by itself: a `Perhaps` holding A and
  B says that A may be so and that B may be so, not that both together may be.

`initialise()` refuses what cannot mean anything, by the class's name. For example,
`SemanticSpace.Meta(logical="not", veridical=0)` gives `Never: logical='not' with veridical=0: what is under a 'not' is
denied, so veridical can only be -1 (or left out)`. The other refusals are in
[the reference](../../implementation_docs/semantic-spaces.md#refused-at-initialise-). None of these options is data:
changing one needs no migration.

## 3. A family of spaces

A subclass inherits every option and may set any anew, so one base can say what a family has in common, and its
subclasses are the kinds:

```python
class Prescribed[T](SemanticSpace[T]):
    """Someone required, or allowed, that this be done"""

    _meta = SemanticSpace.Meta(abstract=True, fit="prescribes")


class Ordered[T](Prescribed[T]):
    """Someone ordered that this be done"""

    _meta = SemanticSpace.Meta(logical=Modal("necessity", "command"), degree="expected")


class Allowed[T](Prescribed[T]):
    """Someone allowed this to be done"""

    _meta = SemanticSpace.Meta(logical=Modal("possibility", "command"), degree="possible")
```

Both prescribe, inherited from `Prescribed`; one is a necessity, the other a possibility, of the same flavour. A
field that names a space also takes the classes below it.

## 4. A statement type that brings its space with it

Most of the time the kind of statement already says which space its contents are in. An order holds what was
ordered, and what was ordered is never simply asserted. Give the statement a field whose only option is the space:

```python
from pangloss_models import Attribution


class Order(Statement):
    ordered_by: Person
    ordered_to: list[Person]
    thing_ordered: Annotated[
        Ordered[Statement | Not[Statement]],
        Attribution(by="ordered_by", to="ordered_to"),
    ]


class Licence(Statement):
    granted_by: Person
    granted_to: list[Person]
    thing_allowed: Annotated[Allowed[Statement], Attribution(by="granted_by", to="granted_to")]
```

The person entering an order then chooses "Order" because the source tells of one, and fills in what was ordered.
They never choose a space. `Ordered[Statement | Not[Statement]]` lets them say "ordered *not* to".

**`Attribution(by=..., to=...)`** names two other fields of the class: `by`, whose act or attitude the space is (who
orders, believes, reports); `to`, whom it is addressed to (who is ordered, who is allowed; leave it out for a
belief). Each must be a relation that reaches an entity, directly or through a wrapper such as `InRole[Person]`.
Comparison reads it: an order is carried out when someone it was addressed to does the thing ordered.
`initialise()` refuses a misspelt name with "Did you mean...", and a field that reaches only documents.

## 5. The degree

An order from a king is more likely to have been carried out than a request from a stranger; a hypothesis can be
likely or unlikely. The **degree** says how far contents that are neither asserted nor denied count as having
happened, in five steps: `"impossible"`, `"unlikely"`, `"possible"`, `"likely"`, `"expected"`.

- **For a whole class**: `degree=` in its `Meta`, as `Ordered` has `"expected"` above. It is a default.
- **For each item**: a field of the space marked `Degree()`, which the person entering it fills in:

  ```python
  class Perhaps[T](SemanticSpace[T]):
      _meta = SemanticSpace.Meta(logical=Modal("possibility", "epistemic"))
      how_likely: Annotated[DegreeStep | None, Degree()] = None
  ```

  It is an ordinary field (stored, versioned, in history); adding it is a migration as any field is. The value
  entered wins over the class's default.

A degree is only of contents that are neither asserted nor denied: `initialise()` refuses it on a "not" or on a
space with `veridical=1`, and refuses a second `Degree()` field on one class. The degree never changes whether a
statement is asserted; it is given beside it.

## 6. The ground: whose commitment a document is

A space says something of what it holds. The **ground** says something of everything a document (or entity) holds
outside any space. A statement directly in a factoid is what the factoid's source says; a person's date of birth on
the person is what the record says. Both are asserted. The difference is whose commitment it is, and whether it can
be contradicted:

```python
from pangloss_models import Ground


class Factoid(Document):
    _meta = Document.Meta(ground=Ground(by="source"))     # a claim, the source's
    source: Source
    statements: list[Statement | Not[Statement] | Perhaps[Statement] | Reported[Statement]]


class Rumour(Document):
    _meta = Document.Meta(ground=Ground(veridical=0, degree="possible"))   # nothing in it is asserted
    statements: list[Statement | Not[Statement]]
```

| Option of `Ground` | Left out | Says |
|---|---|---|
| `veridical` | `1` | `1`: what the head holds is asserted; `0`: neither (a rumour). A ground never denies |
| `fit` | `"describes"` | `"prescribes"`: everything the head holds is prescribed by it (a statute) |
| `degree` | `None` | With `veridical=0` only: how far what it holds counts |
| `by` | `None` | The field that says whose commitment it is (the factoid's `source`): a relation that reaches an entity |
| `standing` | `"claim"` for a document, `"record"` for an entity | A claim can be contradicted by another claim; the record is what claims are held against. A record has no `by` |

The ground is by class only, inherited, and counts only where an item of the class is the head: a document nested in
a factoid has the factoid's ground. A class that says nothing reads as before. The interface shows `by` as "According
to" and the source's chip under the title of the head's page, and beside each statement in a comparison.

## 7. In the form and on the page

All of this comes from the classes; there is nothing to configure but two options of `InterfaceMeta`
(`pangloss_interface`).

- **A space with no choice, drawn without its head.** `Order.thing_ordered` can hold an `Ordered` and nothing else,
  so its head bar ("Ordered", the type menu, remove) says nothing. Ask for it to be left out:

  ```python
  from pangloss_interface import InterfaceMeta


  class Ordered[T](Prescribed[T]):
      _meta = SemanticSpace.Meta(logical=Modal("necessity", "command"), degree="expected")
      _interface_meta = InterfaceMeta(headless=True)
  ```

  It works where the field is single and required and the space is its only option (a class below the space offered
  in the field makes two options, and the head comes back). The form shows what was ordered, then the space's own
  fields; a new order has the space from the start. On the page it keeps its band and colour, with no head.
- **"Not" as a toggle.** Where a field (or a space's contents) offers a type plainly and inside exactly one "not"
  space (`logical="not"`) that has no fields of its own, such as `Statement | Not[Statement]`, each statement in the
  form has a toggle in its bar, named by the space ("Not"), that puts it in the space or takes it out. Anything else
  (two "not" spaces, a "not" with a degree field) is chosen in the type menu, where each space has a section of its
  own with the same types inside.
- **The degree** of a space with a head is a small menu in its head bar (the five steps, and an empty choice that
  names the default or says "No degree"); on the page it is beside the space's name, the default shown muted
  ("expected (default)").
- **Bands.** A nested statement is drawn in a coloured band for each space round it. Over the colour, a faint
  pattern says what kind of space it is: diagonal lines for one that denies, both ways for one that forbids,
  horizontal lines for one that prescribes, a grid for a necessity, dots for a possibility, nothing for a plain space
  or one that asserts. `InterfaceMeta(band="dots")` changes a class's pattern (`"none"` for none), and
  `InterfaceConfig(space_bands={"denies": "cross"})`, in an app's `interface_config.py`, a project's, kind by kind.
- **Marks.** Where a statement is shown out of its document (a list's rows, "search everything", what refers to an
  entity, the nested statement's own page), a small mark says what the walk makes of it: "Denied", "Reported",
  "Prescribed", "Reported not", "Forbidden", "Not said either way", with the degree in its tooltip. What is asserted
  has none, nor does a statement in a plain space with no degree (its band says it).

## 8. The walk, in two examples

`pangloss_models.spaces.signature(path)` reads the path of a nested node (stored in `meta.path`: the head, then
every node it is nested in) and what each space class says, and gives a `Signature`:

| Of a signature | |
|---|---|
| `veridical` | `1` asserted, `-1` denied, `0` neither |
| `lean` | Where `veridical` is `0`: `"for"`, `"against"` or `"neither"` (it says nothing of it) |
| `degree` | Where it leans: the degree entered on the innermost space that leaves it neither, else that class's default |
| `fit`, `prescribed_by` | `"prescribes"` where a space on the path prescribes, and the id of the statement that holds that space (the order) |
| `force`, `flavour` | Of the innermost modality |
| `standing`, `grounded_by` | From the head's ground: `"claim"` or `"record"`, and the field whose entity's commitment it is |

It starts from the head's ground (asserted, for our `Factoid`), and goes inwards. A "not" turns the sign. The first
space that neither asserts nor denies makes the node neither, and from there the walk only follows which way it
leans. Once something is denied, anything further in says nothing either way. Two "not"s next to each other cancel;
"not possible" is read as "necessarily not" of the same flavour, never of another.

**"The chronicle says the king ordered the bridge not to be burnt."**

```python
Factoid.Create(
    label="Chronicle, folio 12",
    source=chronicle,
    statements=[{
        "type": "Order", "label": "The king orders the bridge spared",
        "ordered_by": king, "ordered_to": [captain],
        "thing_ordered": {"type": "Ordered", "contents": [
            {"type": "Not", "contents": [
                {"type": "Burning", "label": "The bridge is burnt", "burnt": bridge, "burnt_by": [captain]}
            ]}
        ]},
    }],
)
```

| Layer, outside in | What it does | So far |
|---|---|---|
| `Factoid`, ground `by="source"` | Asserted, the chronicle's claim | asserted |
| `Order` | A statement directly in the factoid: the order itself is asserted | asserted |
| `Ordered` | Neither asserts nor denies its contents; it prescribes, as a command, at the class's degree | neither, leaning for, prescribed |
| `Not` | Turns the lean | neither, leaning against |

The burning: `veridical` `0`, `lean` `"against"`, `degree` `"expected"`, `fit` `"prescribes"`, `prescribed_by` the
order's id, `force` `"necessity"`, `flavour` `"command"`, `standing` `"claim"`, `grounded_by` the factoid's
`source`. In words: it was ordered not to happen, by an order the chronicle asserts. The interface marks it
"Forbidden"; comparison calls an account of the captain burning the bridge a **breach**.

**"The chronicle says the king did not order the bridge burnt."**

```python
statements=[{"type": "Not", "contents": [{
    "type": "Order", "label": "The king orders the bridge burnt",
    "ordered_by": king, "ordered_to": [captain],
    "thing_ordered": {"type": "Ordered", "contents": [
        {"type": "Burning", "label": "The bridge is burnt", "burnt": bridge, "burnt_by": [captain]}
    ]},
}]}]
```

| Layer, outside in | What it does | So far |
|---|---|---|
| `Factoid` | Asserted, the chronicle's claim | asserted |
| `Not` | Turns the sign | denied |
| `Order` | A statement inside a denial: the order is what is denied | the order: denied |
| `Ordered` | Something further in than a denial | the burning: neither, leaning neither way |

The order: `veridical` `-1`. The burning: `veridical` `0`, `lean` `"neither"`, still `fit` `"prescribes"` with
`prescribed_by` the order. In words: there was no such order, and that says nothing of whether the bridge was burnt.
It is marked "Not said either way"; comparison finds **nothing** between it and an account of the burning.

Two shorter ones, with the same factoid: a `Burning` in `Perhaps` with `how_likely="likely"` is `0`, leaning for,
`"likely"`, a possibility of the flavour `"epistemic"`; in `Reported`, `0`, leaning for, with no degree. In the
`Rumour` above, a plain `Burning` is `0`, leaning for, at the ground's `"possible"`, and one in `Not` leans against.

From Python, after `initialise()`:

```python
from pangloss_models import spaces

factoid = await Factoid.get(some_id)
burning = factoid.statements[0].thing_ordered.contents[0].contents[0]
said = spaces.signature(burning.meta.path)
said.veridical, said.lean, said.degree      # 0, "against", "expected"
```

For many nodes, make the classes' facts once and pass them: `spaces.signature(path, spaces.registered_spaces(),
spaces.registered_grounds())`. The walk reads no database and nothing it gives is stored; a changed `Meta` changes
what it gives at once. The interface has the same walk in TypeScript.

## 9. What reads the walk

| Package | What it does with it | More |
|---|---|---|
| `pangloss-derived` | Each justification of a derived fact has a status (asserted, reported, prescribed, denied, reported not, forbidden, nothing); by default a rule derives from the first three only, so a denial or a prohibition makes no positive edge. A fact is summed up (asserted, contested, reported...), and has a standing (claim or record) | [Derived relations](../derived/README.md), [reference](../../implementation_docs/derived.md#through-semantic-spaces-how-a-justification-holds-) |
| `pangloss-library` (identity) | A `SameEntity` asserted joins its two entities; one denied lists them as "Said to be different from"; one only reported joins nothing | [Merging duplicate entities](../merging/README.md), [reference](../../implementation_docs/entity-identity.md) |
| `pangloss-library` (expectations) | An expectation may cite only a statement that is denied, leans against ("perhaps not") or is prescribed | [How expected a denial was](#10-how-expected-a-denial-was) |
| `pangloss-rdf` | Only what is asserted has its direct triples; everything else keeps its classes and values and says which spaces it is in | [Exporting as RDF](../rdf/README.md) |
| Similarity | The time part leaves out the dates of what is denied; the `actual` network weighs each statement by its degree, and what is denied joins nothing | [Similar items](../vectors/README.md#5-profiles-weighing-the-parts), [time](../vectors/time.md) |
| `pangloss-compare` | Turns "are these one event?" into a relation: agree, contradiction, carried out, breach... | [Where sources agree and where they do not](../compare/README.md) |

## 10. How expected a denial was

"Grimoald was never among the Franks" says more when another source has him in the Frankish army: the reader
expected him there. "Charlemagne never met an alien from Mars" says nothing. How much a denial tells depends on how
much its positive was to be expected, and the source does not say: a historian judges it. That judgement is not
written into the source's factoid; it is a document of its own that cites the statement, an **expectation**
(`pangloss-library`). It works for an order too: there it says how likely the order was carried out.

Declare one class for your project, below the library's `Expectation`, saying which statements it may cite:

```python
from pangloss_library import Expectation
from pangloss_models import Cites


class NegativeExpectation(Expectation):
    statement: Cites[Statement]         # the statement that is denied, "perhaps not", or ordered
    grounds: list[Cites[Statement]]     # the statements the judgement rests on ([] will do)
```

Then `pangloss makemigrations` (the library brings a migration of its own too) and `pangloss make-stubs`. Each
expectation has:

| Field | What a person enters |
|---|---|
| `how_expected` | One of five steps: `impossible`, `unlikely`, `possible`, `likely`, `expected`. There is no "unknown": if no one has judged it, there is simply no expectation |
| `how_defeated` | Why it did not happen, as the source tells it: `ground_failed` (what the expectation rested on was not so: "he was too young to serve"), `exception` (it was so, and this was the exception: "he was in the army, but ill on the day"), or `not_said` (the source only denies it). `not_said` if left out |
| `note` | Anything else |

What it may cite is checked when it is saved: the statement must be one that its path **denies** (inside a "not"
space) or **prescribes** (inside an order). An expectation of a statement that is simply asserted is refused, with a
message that says so. An expectation can be edited later; the history keeps each version.

On the page of a statement your class may cite, a section **"How expected was it?"** lists the expectations people
have made of it, with what each rests on as chips, and offers "+" to make one (the form opens with the statement
already filled in). It says **"changed since cited"** when the statement or one of its grounds has been changed since
the expectation was saved, so that someone looks again.

Two other pages show expectations. On the page of a person (or any entity), **"Expected, and not there"** lists the
denied statements that name them which were likely or expected, as someone judged or, where no one has, as the data
suggests, with the others each names: "Grimoald with the army at Capua", expected, suggested, with the Frankish army
and Capua. On the page of a document, someone logged in sees **"Is it worth recording?"** where the document denies
something that could not have happened anyway (a pope denied at a coronation five years after his death), with the
reason: a prompt to whoever checks it, nothing more.

Over the API: `POST /api/NegativeExpectation` makes one, `GET /api/expectations/{type}/{id}` lists those of a
statement, `GET /api/absences/{id}` gives an entity's notable absences and `GET /api/impossible-denials/{id}` a
document's denials of what could not have happened. The full reference is
[Expectations](../../implementation_docs/expectations.md).

### What makes a statement impossible

Some statements rule others out. Nobody can do anything before they are born or after they die; a child does not
hold an office. Say so on the class of the statement that rules out, and Pangloss suggests **"impossible"** of a
denied (or ordered) statement that the data rules out, with nobody judging:

```python
from pangloss_dates import Period
from pangloss_library import Excludes, ExpectationMeta


class Birth(Statement):
    born: Person
    # nothing of the person born before this
    _expectation_meta = ExpectationMeta(excludes=[Excludes(entity="born", when="before")])


class Death(Statement):
    died: Person
    # nothing of the person who died after this
    _expectation_meta = ExpectationMeta(excludes=[Excludes(entity="died", when="after")])


class Childhood(Statement):
    child: Person
    date: Period                        # from when to when
    # no office held while it lasts (other statements are not ruled out)
    _expectation_meta = ExpectationMeta(
        excludes=[Excludes(entity="child", when="during", what=["HoldingOffice"])]
    )
```

- `entity` is the field that names who the statement is of; `when` is `"before"`, `"after"` or `"during"`; `what`
  lists the kinds of statement ruled out (and the kinds below them), or leave it out for every kind.
- The class needs a date (`date: Date`, or your statements' `Dateable`); a marker on a class without one is refused
  when the models are loaded, as is a field or a kind that is not there.
- A class of entities that are not real (characters of a romance, say) can say so:
  `_expectation_meta = ExpectationMeta(fictional=True)`. A statement that names one is "impossible".

On the page of a denied statement, "How expected was it?" then says **"Suggested: impossible"**, with why ("[Pope
Hadrian I] nothing after [Hadrian I dies]: this is later, by every reading of the dates") and the death as a chip; a
button takes the suggestion into the form, filled in, for a person to confirm and save. What it will and will not say:

- **Only what the data says.** No date on the statement, no recorded birth or death: nothing is suggested. It never
  counts years ("he was 18" proves nothing): only a statement you have marked rules anything out.
- **Uncertain dates stay uncertain.** "Impossible" only when even the widest reading of both dates rules it out
  (a death "about 795" against something "800"). Where only some readings do (a death some time in 800, a coronation
  on Christmas Day 800), it suggests **"possible"**, and says that it may be later "by some readings of the dates".
- **Only what is asserted counts.** A birth that a source denies, or says only "perhaps", rules nothing out.
- **Someone not yet identified is not judged** (a mention not reconciled, a description), and where a source names
  one of several people, a death of one of them makes it at most "possible".
- **It is worked out when the page is shown**, so a death recorded later counts at once: an expectation saved
  before it then says **"new evidence since this was judged"**.

The full rules are in [Expectations](../../implementation_docs/expectations.md#the-guard-of-feasibility).

### What makes a statement expected

"He was a member of that army, so he was expected at its battle." Say so with a rule of `pangloss-derived` (see
[Derived relations](../derived/README.md)) whose fact joins the two, and mark its class as an expectation:

```python
from typing import Annotated

from pangloss_derived import DerivedEdge, Object, Subject, Var, rule
from pangloss_library import ExpectationMeta


class ExpectedWith(DerivedEdge):
    """A member of a group is expected in what the group does"""

    # how expected; and the kinds of statement that explain an absence (the kinds below them too)
    _expectation_meta = ExpectationMeta(expects="expected", defeated_by=["Illness", "Captivity"])

    member: Annotated[Person, Subject()]
    group: Annotated[Group, Object()]


@rule
def expected_with(a: Var[Person], group: Var[Group]):
    return ExpectedWith.Derive(member=a, group=group).when(MemberOf.Where(member=a, group=group))
```

On the page of a denied (or ordered) statement that names **both** a member and the group (a battle of the army with
him in it, said not to have happened), "How expected was it?" then says **"Suggested: expected"**, with the fact
("[Grimoald] Expected with [The Frankish army]") and the membership it rests on as chips. "Judge as suggested" takes
it into the form.

- `expects` is how expected: `"expected"`, `"likely"`, `"possible"` or `"unlikely"` (never "impossible": that is only
  for what the data rules out, above). Of several rules that apply, the highest step is suggested.
- **Dates count.** A membership dated at another time than the statement does not count; one whose dates only may
  overlap counts, marked "uncertain"; one with no date counts. A membership that a source denies counts for nothing.
- **What defeats it** (`defeated_by`): an asserted statement of one of those kinds, about the member or the group, at
  the time, is shown as "defeated by [Grimoald ill]". It does not lower the step: he was expected, and this is why he
  was not there. The suggestion then says "It held, and this was the exception", and the form takes that too.
- **"Impossible" still wins**: if the data rules the statement out (a death before it), that is suggested instead.
- Nothing is stored: a membership recorded later counts as soon as the rule has derived it, and an expectation saved
  before then says "new evidence since this was judged".

**Who has authority over whom.** An order from someone's superior is more likely to have been carried out; an order
to one's superior less. Mark a rule whose subject has authority over its object:

```python
class HasAuthorityOver(DerivedEdge):
    _expectation_meta = ExpectationMeta(authority=True)

    superior: Annotated[Person, Subject()]
    inferior: Annotated[Person, Object()]


@rule
def reports_to(a: Var[Person], b: Var[Person]):
    return HasAuthorityOver.Derive(superior=a, inferior=b).when(ReportsTo.Where(reporter=b, superior=a))
```

For a statement inside an order (a space that prescribes, whose field has `Attribution(by=..., to=...)`: who ordered,
and whom), a fact from who ordered to whom it was ordered suggests **one step above** the order's degree ("ordered by
someone with authority over the addressee"); the other way round, **one step below** ("ordered to someone with
authority over the one who ordered"). Both ways: nothing is suggested. No such fact: nothing either, and the degree
stands. It never goes below "unlikely" or above "expected". A rule of authority has to have a subject and an object
(not `symmetric`).

What is refused when the models are loaded: an `expects` that is none of the four, a name in `defeated_by` that is
not a kind of statement ("Did you mean…?"), `defeated_by` without `expects`, `authority` on a symmetric class, and
these options on a model class instead of a `DerivedEdge`. The full rules are in
[Expectations](../../implementation_docs/expectations.md#expectations-by-rules).

**Not yet**: the reason a source gives with a denial (a `Causes`) is not read; nor are "expected but absent" relations
derived, nor missing grounds suggested.

## Not yet

- Expectations used by similarity and comparison (the guard and the rules are built); who was expected at an event
  and was not, on the event's page; "expected but absent" as a relation of its own; an order's degree learnt
  from how often orders were carried out: phase 8 of [the build plan](../../implementation_docs/spaces-and-comparison-plan.md).
- Criteria reading the walk (`$derived` in stored criteria).
