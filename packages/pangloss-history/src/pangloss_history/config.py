"""The settings of history (declared in `pangloss_history.settings`), read from the project's settings"""

from pathlib import Path
from typing import Any

from pangloss_history import settings as declared


def db_path(settings: Any = None) -> Path:
    return Path(declared.DB_PATH.get(settings))


def excluded_models(settings: Any = None) -> set[str]:
    return set(declared.EXCLUDE.get(settings))
