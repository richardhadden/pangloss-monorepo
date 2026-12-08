"""Reading every document and entity with the models as they are, to find what they cannot read.

A migration is checked by what it leaves: data that the models can read. `check_data` reads each
head node (a Document or Entity that is not deleted) as the model of its `type` does, and reports
what fails and why. It needs the models initialised and the database connected.
"""

import asyncio
import contextlib
from collections.abc import Callable, Generator
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from pangloss_models.model_registry import ModelRegistry

PAGE_SIZE = 100
# How many nodes are read at once. Measured against a local Memgraph with 30,000 factoids (each with
# 2 or 3 nested statements): 103 factoids a second one at a time, 208 with four, 312 with eight, 410
# with sixteen, and about 460 with 32 or 64. (On a small database of small documents, concurrency
# was slower: the time was in building the models. It is not, when the documents are large.)
CONCURRENCY = 16
# While they are read at once, a read is only "slow" (to a backend that warns of slow reads) past this many
# milliseconds
QUIET_MS = 10_000


@contextlib.contextmanager
def reading_many_at_once(concurrency: int) -> Generator[None]:
    """For the length of the check, a backend that warns of slow reads warns only of very slow ones.

    Sixteen reads at once each wait for the others, so each takes far longer than it would alone (500 ms, on a
    database where one alone takes 7): a Cypher backend, which logs a warning for a read over `SLOW_QUERY_MS`,
    logged one for nearly every item, hundreds of lines that buried the one line of result. Its threshold
    (`Database.slow_query_threshold`) is raised to `QUIET_MS` and put back. A backend with no such thing is left
    alone."""
    database = None
    if concurrency > 1:
        with contextlib.suppress(Exception):
            from pangloss_core import backend

            database = backend.current().database()
    if database is None or not hasattr(database, "slow_query_threshold"):
        yield
        return
    before = database.slow_query_threshold
    database.slow_query_threshold = max(before or 0, QUIET_MS)
    try:
        yield
    finally:
        database.slow_query_threshold = before


@dataclass
class DataProblem:
    model: str
    id: str
    label: str | None
    errors: list[str] = field(default_factory=list)

    def __str__(self) -> str:
        shown = "; ".join(self.errors[:3]) + (" ..." if len(self.errors) > 3 else "")
        return f"{self.model} {self.id} ({self.label}): {shown}"


@dataclass
class DataCheck:
    checked: int = 0
    problems: list[DataProblem] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems


def describe_error(error: Exception) -> list[str]:
    if isinstance(error, ValidationError):
        return [
            f"{'.'.join(str(part) for part in e['loc'])}: {e['msg']}"
            for e in error.errors()
        ]
    return [f"{type(error).__name__}: {error}"]


def head_models() -> list[type]:
    """The models whose nodes can be read on their own: Documents and Entities, not abstract"""
    found = []
    for model in ModelRegistry.all_models().values():
        if getattr(model, "__metatype__", None) not in ("Document", "Entity"):
            continue
        if (model.__pydantic_generic_metadata__ or {}).get("origin"):
            continue
        if getattr(model._meta, "abstract", False):  # type: ignore[attr-defined]
            continue
        found.append(model)
    return sorted(found, key=lambda m: m.__name__)


async def check_data(
    types: list[str] | None = None,
    limit: int | None = None,
    progress: Callable[[str, int], None] | None = None,
    concurrency: int = CONCURRENCY,
) -> DataCheck:
    """Read the head nodes (of the models named, or all), up to `limit` of each model, `concurrency`
    at a time. The problems are in the order the nodes were listed in."""
    models = {m.__name__: m for m in head_models()}
    wanted = [models[name] for name in (types or models) if name in models]
    result = DataCheck()
    seen: set[str] = set()
    gate = asyncio.Semaphore(max(1, concurrency))

    async def read(model: type, reference: Any) -> DataProblem | None:
        # (read as the model of its own type does, not of the one it was listed under)
        own = models.get(reference.type, model)
        async with gate:
            try:
                await own.get(id=reference.id)  # type: ignore[attr-defined]
            except Exception as error:
                return DataProblem(
                    model=reference.type,
                    id=str(reference.id),
                    label=getattr(reference, "label", None),
                    errors=describe_error(error),
                )
        return None

    with reading_many_at_once(concurrency):
        for model in wanted:
            page, count = 1, 0
            while True:
                # (the newest first, by id: a cheap order, and one that does not move while the labels change)
                listing: Any = await model.list(  # type: ignore[attr-defined]
                    page_number=page, page_size=PAGE_SIZE, order="newest"
                )
                to_read = []
                for reference in listing.results:
                    node_id = str(reference.id)
                    if node_id in seen:
                        continue  # (a node is listed with each model above it)
                    seen.add(node_id)
                    count += 1
                    if limit is not None and count > limit:
                        break
                    to_read.append(reference)
                found = await asyncio.gather(
                    *(read(model, reference) for reference in to_read)
                )
                result.checked += len(to_read)
                result.problems += [problem for problem in found if problem is not None]
                if (limit is not None and count > limit) or listing.next_page is None:
                    break
                page = listing.next_page
            if progress:
                progress(model.__name__, count)
    return result
