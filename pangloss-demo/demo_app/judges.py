"""The demo's judge of the reconcile worker's suggestions (`RECONCILE_SUGGEST_WITH = "demo_app.judges:judge"`;
implementation_docs/reconcile.md, "A project's judge").

The worker asks it of each mention it would make a suggestion for, after it has decided, with plain data (`Asked`).
The rule here is small, and of the demo's own world:

- a figure of legend (`LegendaryFigure`) is never suggested as who a mention is: if the worker's best is one, nothing
  is suggested (`Leave()`), so that a person looks at the mention themselves;
- where the worker would suggest several people and the best is far ahead of the rest (twice the score of the next),
  only the best is suggested;
- otherwise the worker's decision stands (`Unchanged()`).
"""

from pangloss_reconcile import Asked, Leave, Suggest, Unchanged

LEGEND = "LegendaryFigure"


def judge(asked: Asked) -> Unchanged | Leave | Suggest:
    candidates = asked.candidates
    if not candidates:
        return Unchanged()
    best = candidates[0]
    if best.get("type") == LEGEND:
        return Leave()
    decided = asked.decision.get("alternatives") or []
    if len(decided) < 2 or len(candidates) < 2:
        return Unchanged()
    if best.get("score", 0) >= 2 * candidates[1].get("score", 0):
        return Suggest(alternatives=[({"type": best["type"], "id": best["id"]}, 1)])
    return Unchanged()
