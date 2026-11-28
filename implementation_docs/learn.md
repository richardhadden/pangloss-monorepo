# Learning (`pangloss-learn`) 🚧

A small library that fits a weighted model from people's decisions. It is **not an app**: it has no settings, no
models, no database and nothing of Pangloss in it, and depends on numpy alone. **Used by `pangloss-reconcile`**
(step 11.5 of [the build plan](similarity-build-plan.md)): its retraining, `pangloss reconcile learn`, fits a ranking
model with `fit` and compares it with the hand-set score by `compare`, and fits a "none of these" model and compares
it with always answering the commoner by `compare_calls` ([reconcile.md](reconcile.md), "Learning from decisions").
**A model is used at a request** by reconciliation's stored route (step 11.6): `Model.score` of the "none of these"
model of the fit in use, over the head of the list answered, gives `new` ([reconcile.md](reconcile.md), "None of
these"); the ranking model is fitted and recorded, and used by nothing. Comparison uses it too (`pangloss compare learn`: [compare.md](compare.md)).

## What it has ✅

```python
from pangloss_learn import Example, compare, fit

examples = [
    Example({"name": 0.97, "graph": 0.41, "shared": 1.1}, yes=True, group="mention-1"),
    Example({"name": 0.97, "graph": 0.12, "shared": 0.0}, yes=False, group="mention-1"),
    ...
]
model = fit(examples, ["name", "graph", "shared"])
model.score({"name": 0.9, "graph": 0.3, "shared": 0.7})     # a likelihood, 0 to 1
found = compare(examples, ["name", "graph", "shared"], lambda f: f["name"] + 0.25 * f["graph"])
found.no_worse                                               # is the fitted model at least as often right
```

- **An example** is one thing that was offered when a person decided: its features (numbers by name), whether it
  was the one taken, and the decision it was offered in (`group`).
- **`fit`** is a logistic regression: the likelihood of "yes" is `1 / (1 + exp(-(w·x + c)))`, found by Newton's
  steps with a ridge (every weight but the constant is pulled towards 0, so that examples a feature divides
  cleanly do not send its weight off). The rows are put in one order first: the same examples, in any order, give
  the same model to the last bit. Features are not rescaled.
- **A `Model`** is plain data (`features`, `weights`, `constant`, how many `examples` and how many `yes`, the
  `ridge`, and `fitted_at`, which the caller says: the maths knows no clock), `to_json()` and `Model.from_json()`.
  `score` refuses features that lack one the model weighs.
- **`compare`** deals the decisions into folds by a seed; for each fold a model is fitted on the others; in each
  decision of the fold, is the one taken the one the model scores highest, and the one the baseline does. A
  decision in which nothing offered was taken is not counted. `Compared(decisions, model, baseline)`.
- **`compare_calls`** is the same question of a model that says yes or no of a whole decision ("none of those
  offered is the one"): each example is a decision by itself; the model's call is "yes" at a likelihood of a half
  or more; it is compared with always answering whichever was the commoner among the examples of the other folds,
  or, given `baseline` (a likelihood set by hand, of an example's features), with that likelihood's call at a half,
  on the same held-out examples (what comparison compares its fits with: [compare.md](compare.md), "Learning from
  judgements").
  The examples are put in one order first, so any order gives the same answer. Two options, off unless asked for,
  so that reconciliation gets what it always did: `stratified=True` deals the "yes" and the "no" into the folds
  apart (each shuffled by the seed, round the folds in turn), so every fold has as many of each as another, give or
  take one, and every part a model is fitted on has both answers wherever there are two of each or more;
  `count_differences=True` gives a **`CallsCompared`**, the same with `differ`, how many of the held-out examples
  the model and the baseline call differently, and `within(margin)`: the baseline right more often than the model
  by no more than `margin × √differ` (0 is `no_worse`). `folds_of` gives the examples each fold holds out, as
  `compare_calls` deals them.
- **`Unfittable`** (a `ValueError`) says why: no features, a feature named twice, a ridge not above 0, too few
  examples (fewer than the features and two), all of one answer, an example without a feature, a number that is not
  one; and of `compare` and `compare_calls`, fewer than two folds or fewer decisions than folds.

## What was measured before it ([the build plan](similarity-build-plan.md), phase 11)

On the planted world, for reconciliation: a fitted **ranking** is no better at size than a score set by hand once
the shared entities are in it, and is much worse fitted on few decisions or on the five a dialog shows. What
fitting buys is the likelihood that a mention is **none of those offered** (AUC 0.80 to 0.87 against 0.6 by the
best score). So reconciliation puts a fit in use only past a least number of decisions (`RECONCILE_LEARN_FROM`) and
when `compare_calls` says its "none of these" model is no worse than always answering the commoner; the ranking's
`compare` is recorded, and the ranking stays the hand-set score's. A seeded floor of it, in memory on the planted
world: `pangloss-reconcile`'s `test_reconcile_learning_planted.py` (step 11.7).

## Used by comparison ✅

`pangloss-compare` fits "one event or two" and "does this answer that" with `fit`, and compares each with the
hand-set score by `compare_calls(baseline=..., stratified=True, count_differences=True)` ([compare.md](compare.md),
"Learning from judgements"; step 6.6 of [the spaces plan](spaces-and-comparison-plan.md), and its "6.8").
