"""The settings of the SDK builder (declared in `pangloss_sdk_server.settings`), read from the project's settings"""

from pathlib import Path
from typing import Any

from pangloss_sdk_server import settings as declared


def output_directory(root: Path, settings: Any = None) -> Path:
    path = Path(declared.OUTPUT.get(settings))
    return path if path.is_absolute() else root / path
