"""The settings of Zotero, declared here (`pangloss_core.Setting`) and read from the project's settings with these
defaults (`config.py`). With no key or no library the server does not watch Zotero"""

from pangloss_core import Setting

API_KEY: Setting[str | None] = Setting(
    "ZOTERO_API_KEY",
    str | None,
    None,
    "An API key of Zotero (https://www.zotero.org/settings/keys), secret: in `.env` or the environment",
    secret=True,
)
LIBRARIES = Setting(
    "ZOTERO_LIBRARIES",
    list[str],
    [],
    'The libraries to keep, as "users/N" or "groups/N"',
)
WATCH = Setting(
    "ZOTERO_WATCH",
    bool,
    True,
    "Whether the server watches Zotero for changes (when there is a key and a library)",
)
SKIP_TYPES = Setting(
    "ZOTERO_SKIP_TYPES",
    list[str],
    ["attachment", "note", "annotation"],
    "The types of Zotero item that are not kept",
)
SYNC_USER = Setting("ZOTERO_SYNC_USER", str, "zotero_sync", "The user a sync writes as")
API_URL = Setting(
    "ZOTERO_API_URL", str, "https://api.zotero.org", "The address of Zotero's API"
)
STREAM_URL = Setting(
    "ZOTERO_STREAM_URL",
    str,
    "wss://stream.zotero.org",
    "The address of Zotero's stream of changes",
)
