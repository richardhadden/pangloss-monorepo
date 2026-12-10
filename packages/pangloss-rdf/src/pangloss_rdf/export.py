"""An item, read and converted: what the routes and the dump do"""

import inspect
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from pangloss_core.settings import get_settings
from pangloss_core.storage import storage_of
from pangloss_models import Entity, ModelRegistry

from pangloss_rdf.convert import convert
from pangloss_rdf.literals import to_literal
from pangloss_rdf.terms import IRI, Quad
from pangloss_rdf.uris import item_uri
from pangloss_rdf.vocabulary import OWL_SAME_AS, pgo

DEFAULT_REFERENCED_BY_LIMIT = 1000


async def _called(result: Any) -> Any:
    return await result if inspect.isawaitable(result) else result


def referenced_by_limit() -> int:
    return int(
        getattr(get_settings(), "RDF_REFERENCED_BY_LIMIT", DEFAULT_REFERENCED_BY_LIMIT)
    )


async def read(model: Any, item_id: UUID) -> Any | None:
    """The item with its own data: an entity without what refers to it, which is said in the documents that do"""
    if issubclass(model, Entity):
        return await _called(
            storage_of().operations.get_entity_without_incoming(model, item_id)
        )
    return await _called(model.get(item_id))


async def referenced_by(item: Any, limit: int | None = None) -> list[Quad]:
    """A triple for each document that refers to an entity, up to `limit` for each incoming field, and how many there are"""
    limit = limit if limit is not None else referenced_by_limit()
    found = await _called(
        storage_of().operations.get_incoming_fields(
            item._owner, item.id, min(limit, 500)
        )
    )
    if found is None:
        return []
    subject = item_uri(item._owner, item.id)
    documents = {
        item_uri(referrer._owner, referrer.id)
        for referrers in found.fields.values()
        for referrer in referrers
    }
    quads = [
        Quad(subject, pgo("referencedBy"), uri, subject)
        for uri in sorted(documents, key=str)
    ]
    total = sum(found.counts.values())
    quads.append(Quad(subject, pgo("referenceCount"), to_literal(total), subject))
    return quads


@dataclass(frozen=True)
class Absorbed:
    """An entity merged into another, whose URI stays published: its class, its id, and the one it was merged into
    (implementation_docs/entity-identity.md, "Reading a merged entity"). Read where an item is (`_owner`, `id`,
    `meta`)"""

    _owner: type
    id: UUID
    into: IRI
    meta: None = None


def same_as(absorbed: IRI, survivor: IRI) -> Quad:
    """The whole of what is said of an entity merged into another, in its own graph"""
    return Quad(absorbed, OWL_SAME_AS, survivor, absorbed)


def merged_through(item: Any, asked: UUID) -> UUID | None:
    """The entity `asked` was merged into (the next of a chain of merges), when the read of it gave another"""
    merged_from = list(getattr(getattr(item, "meta", None), "merged_from", None) or [])
    if item.id == asked or asked not in merged_from:
        return None
    chain = [*merged_from, item.id]
    return chain[chain.index(asked) + 1]


async def absorbed(item: Any, asked: UUID) -> tuple[Absorbed, list[Quad]] | None:
    """Of an entity merged into another, read through to that other: its own class and the one statement of it,
    `B owl:sameAs A`. None if `asked` is the item read"""
    into = merged_through(item, asked)
    if into is None:
        return None
    found = await _called(Entity.references([asked, into]))  # ty: ignore[unresolved-attribute]
    types = {str(known.id): known.type for known in found}
    models = ModelRegistry.all_models()
    own = models.get(types.get(str(asked), ""))
    survivor = item._owner if into == item.id else models.get(types.get(str(into), ""))
    if own is None or survivor is None:
        return None
    target = item_uri(survivor, into)
    return Absorbed(own, asked, target), [same_as(item_uri(own, asked), target)]


async def item_quads(model: type, item_id: UUID) -> tuple[Any, list[Quad]] | None:
    """`(item, quads)`, or None if a reader of this request cannot see one. Of an entity merged into another, `item`
    is an `Absorbed` and the quads the one statement that it is that other"""
    item = await read(model, item_id)
    if item is None:
        return None
    merged = await absorbed(item, item_id) if issubclass(model, Entity) else None
    if merged is not None:
        return merged
    quads = list(convert(item))
    if issubclass(item._owner, Entity):
        quads.extend(await referenced_by(item))
    return item, quads
