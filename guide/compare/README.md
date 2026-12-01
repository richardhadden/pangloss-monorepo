# Where sources agree and where they do not

`pangloss-compare` finds, for a statement, the other statements that tell of the same event, and says how each
stands to it: two accounts that agree or disagree, an account and its denial, an order and what came of it. It reads
the [semantic spaces](../spaces/README.md) round each statement, so that what is only ordered, reported or denied is
weighed as such. People can give their own verdict on a pair; it overrides what was worked out, and, once there are
enough, the package learns from them.

The reference is [comparison of statements](../../implementation_docs/compare.md); the learning library is
[`pangloss-learn`](../../implementation_docs/learn.md). Works on Memgraph and on Neo4j.

The examples follow the chronicle of [Statements that are not simply asserted](../spaces/README.md): a king, his
captain, a bridge.

## 1. Install it

```python
INSTALLED_APPS = [
    "pangloss_memgraph",
    ...
    "pangloss_compare",
    "my_app",
    "pangloss_interface",
    "pangloss_admin",      # (optional: learning as a job on /admin)
]
```

It needs a Cypher database (Memgraph or Neo4j). `pangloss-learn` comes with it as a dependency; it is a library, not
an app, and is not listed. The pairs through near entities (section 5) also need `pangloss_vectors` with
`pangloss_names`; without them there are none, and everything else works. Then:

```sh
pangloss migrate             # the package's own migrations
```

## 2. Say which statements are compared: `CompareMeta`

A class is compared when it says by which fields two of its statements tell of one event:

```python
from pangloss_compare import CompareMeta


class Burning(Statement):
    burnt: Place
    burnt_by: list[Person]
    _compare_meta = CompareMeta(identifying=["burnt", "burnt_by"])


class Birth(Statement):
    person: Person
    place: Place | None = None
    _compare_meta = CompareMeta(identifying=["person"], once_per="person")


class Payment(Statement):
    paid_by: Person
    paid_to: Person
    _compare_meta = CompareMeta(identifying=["paid_by", "paid_to"], recurs=True)
```

| Option | Default | On | Says |
|---|---|---|---|
| `identifying` | `()` | a class of documents | The fields whose entities say which event a statement tells of. With none, the class is not compared. Each must reach an entity, directly, in a list, or through a wrapper (`InRole[Person]`) |
| `once_per` | `None` | a class of documents | One of `identifying`: there is one event of the class for each entity in it. Two births of one person are one birth, told twice |
| `recurs` | `False` | a class of documents | The same entities do this again and again (rent paid each year): dates apart are two events. Not with `once_per` |
| `values` | `()` | a class of documents | The plain fields (an enum, a choice, a text, a number, a bool) whose value is part of what a statement says: two tellings of one event that give different values disagree on that field. None by default |
| `compared` | `True` | either | `False` on a class leaves it out (and its subclasses, unless they say otherwise); on a semantic space, the statements inside it |
| `orientation` | `"after"` | a semantic space | Whether what answers a prescription of the space comes after it (an order) or before it (a confirmation of what was done) |

```python
class Dreamt[T](SemanticSpace[T]):
    """The source tells of a dream"""

    _compare_meta = CompareMeta(compared=False)        # what was dreamt is compared with nothing


class Confirmed[T](Prescribed[T]):
    """Someone allowed afterwards what had been done"""

    _meta = SemanticSpace.Meta(logical=Modal("possibility", "command"))
    _compare_meta = CompareMeta(orientation="before")  # it is answered by what came before it
```

**Plain values are compared only when named.** By default two statements are compared by their entities and dates
alone: a text or a note differs between any two reports and says nothing of whether they agree. Name the fields whose
value is part of what is said:

```python
class Gendering(Statement):
    gendered: Person
    gender: Gender                      # an enum
    _compare_meta = CompareMeta(identifying=["gendered"], once_per="gendered", values=["gender"])
```

Two sources that give one person two genders now *disagree*, on the gender (without `values` they agreed: one
gendering per person, nothing else to differ). One that gives no value (or an empty text) is silent on it; a `Decimal` is compared by its number, so `20` and `20.0` are the same. Of an order and what was done,
a value is a detail like a date: an order to give three horses and a gift of two is "carried out otherwise".

A subclass has its parent's setting unless it sets its own, which replaces it whole; a trait's counts for the
documents that have it. A field that a subclass narrows counts as the field it narrows. Whether a statement is
denied, ordered or likely is not said here: it comes from its spaces. Who gave an order and to whom comes from
`Attribution(by=..., to=...)` on the field that holds what was ordered
([section 4 of the spaces guide](../spaces/README.md#4-a-statement-type-that-brings-its-space-with-it)), and whose
claim a statement is from the head's `Ground(by=...)`.

`initialise()` refuses, by the class's name, the setting on an entity or a reified relation, `identifying` or
`once_per` or `recurs` on a space, an `orientation` other than `"after"` on a document, a name that is no field of the class (with the nearest name), a
field that reaches no entity, `once_per` not among `identifying`, `once_per` with `recurs=True`, `values` on a space,
and a name in `values` that is a relation, a date, a list or a map.

**Which statements are paired.** A statement is compared with the statements of the same class, or of one above or
below it, that name one of the same entities in the same identifying field; and a prescribed one also with those that
name, in any identifying field, someone it was addressed to. Two statements of one document are paired too: a source
can contradict itself, and an order is often told with what came of it. At most `COMPARE_MOST_PAIRS` (200), those
with the most in common first.

## 3. The relations

For each pair the package asks three things in turn: what each says of its contents (asserted, denied, leaning for
or against, prescribed: [the walk](../spaces/README.md#8-the-walk-in-two-examples)); whether the contents are one
thing (the identifying fields, the dates, `once_per`, `recurs`); and then which relation that makes.

| Relation | In the interface | When |
|---|---|---|
| `agree` | Agrees | Two that assert (or two that deny) tell of one event, alike |
| `disagree` | Disagrees | One event, told otherwise in some fields ("on Place"): two births of one person in two towns |
| `two` | Two events | They are not one event (not shown in the lists) |
| `contradiction` | Contradicts | One asserts what the other denies: "the captain burnt the bridge" and "the bridge was not burnt" |
| `support` | Supports | One asserts, the other only reports it, or says it might have been; or one denies and the other reports it did not happen |
| `tension` | In tension | One asserts and the other reports it did not happen; or one denies what the other reports. Never a contradiction: "might have" is consistent with "did not" |
| `compatible` | Compatible | Two that neither assert nor deny, leaning the same way; two prescriptions that point the same way |
| `at_odds` | At odds | Two reports that lean opposite ways (where news changed as it spread) |
| `notable_absence` | Expected, and not there | One asserts an event, the other denies (or doubts) it with someone or something more in it, who was expected there: "the army took the town" and "the captain was not with the army at the town", where how expected he was is likely or expected (below) |
| `carried_out` | Carried out | Something ordered, and an account of someone it was addressed to doing it, after it was ordered |
| `carried_out_otherwise` | Carried out otherwise | The same, but a target missed: done late, early, elsewhere (`different`) or in part |
| `done_not_carried_out` | Done, but not carried out | The thing was done, but by someone else, or before it was ordered |
| `not_carried_out` | Not carried out | Something ordered, and a denial that it was done |
| `breach` | Breached | Something forbidden (ordered not to be done), and an account of the one it applied to doing it |
| `complied` | Complied with | Something forbidden, and a denial that it was done |
| `permission_used` | Permission used | Something allowed, and an account of it being done. A permission is used or not, never carried out or breached |
| `conflict` | Conflicts | Two prescriptions of one thing that cannot both hold (ordered and forbidden), of one flavour and one authority |
| `orders_at_odds` | Orders at odds | The same, from two authorities or of two flavours (canon law against a ruler's prohibition) |
| `nothing` | Nothing in common | One of the two says nothing either way of its contents ("the king did not order it burnt" says nothing of the burning), or their classes are not related (not shown) |

What came of a prescription that is only reported has the same relation, marked "Reported". Each verdict also says
whether the two are within one source or one document, and has a strength (how likely one event, times how far
each side commits), by which a list is ordered.

**How expected a denial was** counts where `pangloss-library` is installed and the project has a class of
[`Expectation`](../../implementation_docs/expectations.md): a person's judgement of the denied statement, else what the
library suggests. A contradiction, a tension and a notable absence are weighed by it (the denial of something
impossible counts for a tenth, of something expected in full; one no one judged and nothing suggests, in full), and
the row says it ("the denial was of something expected", judged or suggested). A denial that names someone the
asserted event does not, and in each such field everyone it does, is a notable absence only where it was likely or
expected; otherwise it is as before (a contradiction where the assertion is silent there). This is how an event's
page shows who was expected at it and was not. In the chronicle's terms:

| This | That | Relation |
|---|---|---|
| The king ordered the captain to burn the bridge | The annals: the captain burnt the bridge | Carried out |
| The king ordered the bridge not to be burnt | The annals: the captain burnt the bridge | Breached |
| The king ordered the bridge not to be burnt | The register: the bridge was not burnt | Complied with |
| The king ordered it burnt; the king ordered it not to be burnt (one source) | | Conflicts, within the same document |
| The king did not order the bridge burnt | The annals: the captain burnt the bridge | Nothing in common |
| The annals: the captain burnt the bridge | A letter: some say the captain burnt the bridge | Supports |
| The annals: the army crossed the bridge | The register: the captain was not with the army on the bridge, and he was expected | Expected, and not there |

## 4. In the interface

On the page of a statement of a compared class (a head's, or a nested statement's own page), after its contents:

- **"Compared"** (headed **"Carried out?"** on what is prescribed): a row for each pair, in order of strength: the
  relation in words, which links to the page of the two side by side; the fields disagreed on, or the targets
  missed ("(When: late)"); "Reported"; the other statement as a chip, "according to" its sources; "within the same
  source" or "document"; and "Judged" by whom, where a person has judged it. The likelihood is the row's tooltip.
  Pairs superseded by a fuller account, and those someone judged two events, are folded behind a line. The pairs
  through near entities follow by themselves, once the rest is drawn (section 5).
- **The page of two side by side**, `/compare/:type/:a/:b`: what is said of the pair (and, of something carried out,
  each target met or missed); the two statements in columns, the prescription first, aligned field by field with
  what differs marked; for someone logged in, **"Your judgement"**: only the verdicts that fit the pair, the fields
  to tick for "disagree" and "carried out otherwise", a note, and **Record**; then the pair's judgements, newest
  first, each with Delete.
- **"Similar"** (with `pangloss-vectors`) keeps its order, and labels each statement it lists with its relation to
  this one, linked to the page of the two. Two filters in its head: "Only what the sources assert" and "Only what
  stands against this" (disagree, contradiction, not carried out, breach, conflict, orders at odds, where neither
  side only reports it).

What the people who enter data see of it, in their words: [Entering what a source says](../spaces/entering-data.md#6-what-you-get-for-it).

## 5. Pairs through near entities

The rule above finds nothing between two statements that name two entities who may be one person (a person and an
unreconciled double). With `pangloss_vectors` and `pangloss_names` installed, the package also looks, for each
entity a statement names, at the entities nearest it by a profile that weighs names, and finds the statements that
name those. Such a pair is given only where it would be a relation ("if these are the same person"), never "two
events" or nothing; in the interface it is under "If these are the same Person", with the two entities, their score
and "Compare, or merge". A statement that names both entities itself is the best sign they are two, and gives no such
pair.

| Setting | Default | |
|---|---|---|
| `COMPARE_PROFILE` | `None` | The profile of `pangloss-vectors` near entities are found by. Left out: reconciliation's, when `pangloss_reconcile` is installed and its profile weighs a name part; otherwise there are no such pairs. A profile that weighs no name part is refused at `initialise()` |
| `COMPARE_NEAR_K` | `5` | How many near entities each entity is given |
| `COMPARE_NEAR` | `0.6` | The least score of a near entity, from 0 to 1. Only a floor: the score does not tell the right person from a namesake |

Make the entity classes it searches (the people, usually) a group of similarity, `VectorsMeta(searchable=True)`
([similar items](../vectors/README.md)): without that each search reads every vector of the class, a third of a
second at 38,000 people.

## 6. Judgements

What a person says of a pair is a document of the project's own class below `EventJudgement`, which cites the two
statements:

```python
from pangloss_compare import EventJudgement
from pangloss_models import Cites


class StatementJudgement(EventJudgement):
    statement: Cites[Statement]       # the prescription, where one of the two is
    other: Cites[Statement]
```

Then `pangloss makemigrations` and `pangloss migrate` for it. It has, from `EventJudgement`:

| Field | |
|---|---|
| `verdict` | One of ten: `agree`, `disagree`, `two_events`, `carried_out`, `carried_out_otherwise`, `not_carried_out`, `breach`, `complied`, `permission_used`, `done_not_carried_out` |
| `fields` | The fields the two disagree on, or the targets missed; given in camelCase or Python's names, stored by Python's, and checked when it is made: each must be a field of one of the two statements' classes |
| `note` | Free text |

- **The newest judgement of a pair decides**: its verdict is the pair's relation wherever it is shown, and what the
  package worked out is kept beside it. In "Compared", the pairs judged two events are folded behind a line of
  their own.
- **A judgement is never changed.** Every update is refused (the API's `PUT`, a script's update, a restore from
  history): someone who thinks otherwise makes a new one, which, being newer, decides, and the old one stays as the
  record. It can be deleted.
- `statement` and `other` must each be a single `Cites[...]`, both there; one statement cited twice is refused, and
  no class may hold a judgement as a part of it (cite it instead). Each is refused at `initialise()`, or at the write,
  with what to write.
- What a judgement cites is protected as any citation is: a statement changed since shows "changed since it was
  judged", and such a judgement is not learnt from.
- Any logged-in user may make one, by the ordinary `POST /api/StatementJudgement`, or on the page of the two.

## 7. Learning from judgements

How likely two statements are one event, and whether an account answers an order, are first worked out by weights
set by hand. Once people have judged enough pairs, the package can fit both from their verdicts, with
`pangloss-learn`:

```sh
pangloss compare learn --dry-run     # do it all, write nothing: see what it would do
pangloss compare learn               # fit, check, and write the fit
pangloss compare status              # what is in use, and how many more judgements are needed
```

`learn` reads every judgement (the newest of each pair, with the two statements as they are now), fits two models,
"one event or two" and "does this answer that", and tries each, on judgements held back from its fitting, against
the hand-set weights. A model is put in use only when it is made of at least `COMPARE_LEARN_FROM` judgements (100),
and is not worse than the hand-set weights by more than chance allows (`COMPARE_LEARN_MARGIN`, 1.0; 0 asks for "no
worse"). Each model is checked by itself; a new fit that would lose a model the fit in use has is written but not put
in use, and `learn` says why. With nothing new since the last fit, it writes nothing. `--use ID` puts an earlier fit
in use through the same check, `--use none` none. The admin page has the same as the job "compare_learn".

The comparison then uses the fit, and says so (`model` in the route's answer). A person's judgement still overrides
it. A fit is of today's hand-set weights and rules: change a class's `CompareMeta`, and no fit is used until you learn
again.

## 8. The API

```sh
curl "http://127.0.0.1:8000/api/compare/Burning/$ID"                  # its pairs by rule
curl "http://127.0.0.1:8000/api/compare/Statement/$ID?near=true"      # only the pairs through near entities
curl "http://127.0.0.1:8000/api/compare/Burning/$ID?other=$OTHER"     # this pair, found or not
curl "http://127.0.0.1:8000/api/compare/Burning/$ID?others=$A,$B,$C"  # several pairs at once (at most 50)
```

`GET /api/compare/{type}/{id}` is for any reader, as the reader may see the statements, and writes nothing. `type` is
the statement's class or one above it. A class that is not compared, a statement the reader may not see, or an id of
nothing is a 404. The answer has `statement` (with its head and sources, whether it prescribes, and what it says of
its contents), `pairs` (each with `other`, `relation`, `fields`, `reported`, `likelihood`, `within`, `strength`,
`workedOut`, what the pair was found by, and its `judgements`, newest first), `more`, `model` (the fit used, or
null) and `near`. The whole answer is in [the reference](../../implementation_docs/compare.md#the-comparison-and-its-route-).

## 9. The commands

| Command | |
|---|---|
| `pangloss compare learn [--dry-run] [--use ID]` | Learn from the judgements (section 7) |
| `pangloss compare status` | The fit in use, whether it is of today's rules, how many judgements there are and how many more are needed |

## Not yet

- Measured at size: the route on a large database.
- An order's degree learnt from how often such orders were carried out (phase 8 of [the build
  plan](../../implementation_docs/spaces-and-comparison-plan.md)); a person cannot yet judge a pair "Expected, and not
  there".
