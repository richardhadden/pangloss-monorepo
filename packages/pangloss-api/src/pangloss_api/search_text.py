"""The search text a storage keeps (implementation_docs/search-text.md, "As built: step 3"), as the server sees it: a
warning at start when a rebuild is due, and the worker that keeps what other nodes say of an entity, as a background
task. Both only where the storage has them (the Cypher backends: `operations.search_text_status`, `search_text_worker`);
the worker only when the models say text of some entity, and `SEARCH_TEXT_WORKER_IN_SERVER` is not False.

A rebuild that is due does not stop the server: searches still work, and find less than they should (what was stored
before the declarations changed) until `pangloss search-text rebuild` has run. So it is said, not refused."""

import logging
from typing import Any

from fastapi import FastAPI
from pangloss_core import storage_of
from pangloss_core.settings import core_setting

from pangloss_api.background import BackgroundTask

logger = logging.getLogger("pangloss.api.search_text")

DUE = (
    "The search text is out of date ({reason}): searches find less than they should until `pangloss search-text "
    "rebuild` has run"
)


def add_search_text(app: FastAPI, settings: Any) -> None:
    """Add the check at start, and the worker, if the storage has them"""
    operations = storage_of(settings).operations
    check = getattr(operations, "search_text_status", None)
    if check is not None:

        async def warn_if_due() -> None:
            try:
                found = await check()
            except Exception:
                logger.exception(
                    "Could not tell whether the search text is to be rebuilt"
                )
                return
            if found.rebuild_due:
                reason = getattr(found, "reason", None) or "a rebuild is due"
                logger.warning("%s", DUE.format(reason=reason))

        app.state.startup_hooks.append(warn_if_due)

    run = getattr(operations, "search_text_worker", None)
    said = getattr(operations, "search_text_said", None)
    if (
        run is not None
        and said is not None
        and said()
        and core_setting("SEARCH_TEXT_WORKER_IN_SERVER", settings)
    ):
        app.state.background_tasks.append(BackgroundTask("search_text", run))
