"""The settings of Zotero (declared in `pangloss_zotero.settings`), read from the project's settings"""

from typing import Any

from pangloss_zotero import settings as declared

BATCH_SIZE = 50  # (the most keys Zotero gives items for in one request)


def api_key(settings: Any = None) -> str | None:
    return declared.API_KEY.get(settings) or None


def libraries(settings: Any = None) -> list[str]:
    return list(declared.LIBRARIES.get(settings))


def watch_wanted(settings: Any = None) -> bool:
    """Whether the server runs the watcher: on unless turned off, if there is a key and a library"""
    return bool(
        declared.WATCH.get(settings) and api_key(settings) and libraries(settings)
    )


def skip_types(settings: Any = None) -> set[str]:
    return set(declared.SKIP_TYPES.get(settings))


def sync_user(settings: Any = None) -> str:
    return declared.SYNC_USER.get(settings)


def api_url(settings: Any = None) -> str:
    return declared.API_URL.get(settings).rstrip("/")


def stream_url(settings: Any = None) -> str:
    return declared.STREAM_URL.get(settings)
