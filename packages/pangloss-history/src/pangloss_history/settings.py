"""The settings of history, declared here (`pangloss_core.Setting`) and read from the project's settings with these
defaults (`config.py`, `listener.py`)"""

from pathlib import Path

from pangloss_core import Setting

DB_PATH = Setting(
    "HISTORY_DB_PATH",
    str | Path,
    ".pangloss/history.sqlite3",
    "The SQLite file every version is kept in (relative to the directory the server or command runs in)",
)
EXCLUDE = Setting(
    "HISTORY_EXCLUDE", list[str], [], "The classes whose versions are not kept"
)
QUEUE_SIZE = Setting(
    "HISTORY_QUEUE_SIZE",
    int,
    1000,
    "The most versions waiting to be written to the store",
)
BATCH_SIZE = Setting(
    "HISTORY_BATCH_SIZE", int, 100, "The most versions written to the store at once"
)
BATCH_MS = Setting(
    "HISTORY_BATCH_MS",
    int,
    50,
    "How many milliseconds the recorder waits for more versions before it writes a batch",
)
