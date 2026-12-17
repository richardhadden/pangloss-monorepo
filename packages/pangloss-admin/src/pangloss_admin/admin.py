"""The admin page's own jobs, of the core's operations (found by `job_kinds` as any installed app's `admin.py` is).
The search text's rebuild (`pangloss search-text rebuild`, implementation_docs/search-text.md): offered only where the
storage keeps search text and the models declare some. The core is reached through the storage's operations by name,
as the API and the CLI reach it, so nothing here knows a database"""

from typing import Any

from pangloss_admin.kinds import JobKind
from pangloss_admin.runner import JobContext

# (the stages a rebuild tells of, in order: `pangloss_cypher.search_text_worker.Progress`)
STAGES = ("own text", "arriving text", "stale")


def _operations() -> Any:
    from pangloss_core import storage_of

    return storage_of().operations


def search_text_offered() -> bool:
    """Whether the storage keeps search text and the models declare any (own or said of an entity)"""
    try:
        declared = getattr(_operations(), "search_text_declared", None)
    except Exception:
        return False
    return declared is not None and bool(declared())


async def run_search_text_rebuild(context: JobContext) -> None:
    rebuild = _operations().search_text_rebuild

    def progress(stage: str, done: int, of: int) -> None:
        step = STAGES.index(stage) + 1 if stage in STAGES else None
        context.progress(step, len(STAGES), f"{stage}: {done:,} of {of:,}")

    done = await rebuild(progress)
    context.progress(
        counts={
            "nodes": done.nodes,
            "folded": done.folded,
            "entities": done.entities,
            "arriving": done.arriving,
        }
    )


jobs = [
    JobKind(
        "search_text_rebuild",
        run_search_text_rebuild,
        offered=search_text_offered,
        counts=("nodes", "folded", "entities", "arriving"),
    )
]
