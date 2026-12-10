"""Everything a reader who is not logged in can see, as RDF. One read for each head, a page of them at a time."""

import asyncio
import datetime
import gzip
from collections.abc import AsyncIterator, Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID

from pangloss_core.storage import storage_of
from pangloss_models import Document, Entity, ModelRegistry
from pangloss_users import see_unpublished

from pangloss_rdf.convert import convert
from pangloss_rdf.dataset import dataset_quads, dataset_uri
from pangloss_rdf.export import _called, read, same_as
from pangloss_rdf.literals import to_literal
from pangloss_rdf.meta import dumps_only_used, is_excluded
from pangloss_rdf.ontology import exported_models
from pangloss_rdf.sections import (
    DumpSection as DumpSection,
    dump_sections as dump_sections,
    register_dump_section as register_dump_section,
    sections_named as sections_named,
)
from pangloss_rdf.serialise import line, serialise, without_repeated_prefixes
from pangloss_rdf.terms import Quad
from pangloss_rdf.uris import class_name, item_uri
from pangloss_rdf.vocabulary import dcterms

PAGE_SIZE = 200
MERGES_PAGE_SIZE = 500
DUMP_FORMATS = ("nq", "trig", "ttl")
CONCURRENT_READS = 16


@dataclass
class DumpResult:
    items: int = 0
    quads: int = 0


def models_to_dump(names: Iterable[str] | None = None) -> list[Any]:
    wanted = set(names) if names else None
    models = []
    for model in exported_models():
        if not issubclass(model, (Document, Entity)) or is_excluded(model):
            continue
        if model._meta.abstract:  # type: ignore[attr-defined]
            continue
        if wanted is None or model.__name__ in wanted or class_name(model) in wanted:
            models.append(model)
    return models


async def _head_ids(model: Any, used_only: bool = False) -> Any:
    """A page at a time, the heads that are this class: a list of a class also has its subclasses, which have their own turn"""
    page = 1
    while True:
        listing = await model.list(
            # (the newest first, by id: a cheap order, and one that does not move while the labels change)
            page_number=page,
            page_size=PAGE_SIZE,
            used_only=used_only,
            order="newest",
        )
        ids = [item.id for item in listing.results if item.type == model.__name__]
        if ids:
            yield ids
        if not listing.next_page:
            return
        page = listing.next_page


async def _merged(models: list[Any]) -> AsyncIterator[list[Quad]]:
    """Each entity merged into another, of a class dumped, as the one statement of it (`B owl:sameAs A`): lists leave
    it out, but its URI stays published. Only where the merge stands and the one it was merged into is there and of a
    class that is exported (implementation_docs/entity-identity.md, "Reading a merged entity")"""
    list_merges = getattr(storage_of().operations, "list_merges", None)
    if list_merges is None:
        return
    dumped = {model.__name__ for model in models}
    skip = 0
    while True:
        page, total = await list_merges(
            states=["done", "running"], skip=skip, limit=MERGES_PAGE_SIZE
        )
        if not page:
            return
        skip += len(page)
        # (the classes as they are now: the one kept may have changed class since, or have been deleted)
        found = await _called(
            Entity.references(  # ty: ignore[unresolved-attribute]
                [id for merge in page for id in (merge.absorbed, merge.survivor)]
            )
        )
        types = {str(known.id): known.type for known in found}
        everything = ModelRegistry.all_models()
        for merge in page:
            own = everything.get(types.get(str(merge.absorbed), ""))
            survivor = everything.get(types.get(str(merge.survivor), ""))
            if own is None or own.__name__ not in dumped or survivor is None:
                continue
            if is_excluded(survivor):
                continue
            yield [
                same_as(
                    item_uri(own, merge.absorbed), item_uri(survivor, merge.survivor)
                )
            ]
        if skip >= total:
            return


def _is_head(item: Any) -> bool:
    head = getattr(getattr(item, "meta", None), "head_node_id", None)
    return head is None or head == item.id


def _write(
    output: Any, quads: list[Quad], format: str, declared: dict[str, str]
) -> None:
    if format == "nq":
        output.writelines(line(quad) for quad in quads)
    else:
        # (one document for each item, one after another, each prefix said once)
        output.write(without_repeated_prefixes(serialise(quads, format), declared))


async def dump(
    path: Path,
    format: str = "nq",
    types: Iterable[str] | None = None,
    include_unpublished: bool = False,
    include_unused: bool = False,
    progress: Callable[[int, int, str, int, int], None] | None = None,
    include: Iterable[str] = (),
) -> DumpResult:
    """`format` is `nq`, `trig` or `ttl` (Turtle has no named graphs: every item's statements are in the one graph); a `path` ending `.gz` is compressed. An entity's export has no `referencedBy` here:
    the documents that refer to it are all in the file. `include_unused` also has the items of a class that is dumped
    only where something refers to them (`dumps_only_used`). `progress` is told, after each page of items, the class it is
    at, how many classes there are, the name of the class, and the items and quads so far. `include`: the names of the
    parts other packages add (`DumpSection`) to write after the items: `["derived"]`"""
    if format not in DUMP_FORMATS:
        raise ValueError(f"A dump is one of {', '.join(DUMP_FORMATS)}, not {format!r}")
    sections = sections_named(include)
    see_unpublished.set(include_unpublished)
    result = DumpResult()
    declared: dict[str, str] = {}
    limit = asyncio.Semaphore(CONCURRENT_READS)

    async def one(model: Any, item_id: UUID) -> list[Quad] | None:
        async with limit:
            item = await read(model, item_id)
        if item is None or not _is_head(item):
            return None
        return list(convert(item))

    opened = gzip.open if path.suffix == ".gz" else open
    with opened(path, "wt", encoding="utf-8") as output:
        description = [
            *dataset_quads(),
            Quad(
                dataset_uri(),
                dcterms("issued"),
                to_literal(datetime.datetime.now(datetime.timezone.utc)),
            ),
        ]
        _write(output, description, format, declared)
        result.quads += len(description)
        models = models_to_dump(types)
        for step, model in enumerate(models, start=1):
            used_only = not include_unused and dumps_only_used(model)
            async for ids in _head_ids(model, used_only):
                found = await asyncio.gather(*(one(model, i) for i in ids))
                for quads in found:
                    if quads is None:
                        continue
                    _write(output, quads, format, declared)
                    result.items += 1
                    result.quads += len(quads)
                if progress is not None:
                    progress(
                        step, len(models), model.__name__, result.items, result.quads
                    )
        async for quads in _merged(models):
            _write(output, quads, format, declared)
            result.items += 1
            result.quads += len(quads)
        for section in sections:
            async for quads in section.quads():
                _write(output, quads, format, declared)
                result.items += 1
                result.quads += len(quads)
    return result
