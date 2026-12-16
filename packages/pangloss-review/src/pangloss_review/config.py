"""The settings of review (declared in `pangloss_review.settings`), read from the project's settings"""

from typing import Any

from pangloss_review import settings as declared


def allow_self_review(settings: Any = None) -> bool:
    return bool(declared.ALLOW_SELF_REVIEW.get(settings))
