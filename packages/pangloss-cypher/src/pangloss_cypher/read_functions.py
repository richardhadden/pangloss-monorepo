"""The reads the models are bound to (`get`, `list`, `search`, `autocomplete`), on the backend in use"""

from dataclasses import dataclass
from dataclasses import field as dataclass_field
from typing import Any, LiteralString, Union, cast
from uuid import UUID

from pangloss_models.autocomplete import (
    AutocompleteItem,
    AutocompleteResults,
    labels_to_match,
)
from pangloss_models.creators import contributors_from
from pangloss_models.model_bases.base_models import _ListItems
from pangloss_models import (
    Document,
    Entity,
    Match,
    ModelRegistry,
    OrderBy,
    PanglossReferenceError,
    Where,
)
from pangloss_models.model_bases.document import (
    _DocumentHeadViewBase,
    _DocumentReferenceViewBase,
)
from pangloss_models.model_bases.entity import (
    _EntityEditViewBase,
    _EntityHeadViewBase,
    _EntityReferenceViewBase,
)
from pangloss_models.search import (
    ListOrder,
    check_field_types,
    check_excluded,
    check_match,
    prepare_extensions,
    check_order,
    search_match,
)
from pangloss_models.utils import get_concrete_types, get_listed_types
from pydantic import AnyHttpUrl, TypeAdapter
from pydantic.alias_generators import to_camel

from pangloss_cypher import citations, fragments, search_text
from pangloss_cypher.heads import VERSION_OF_HEAD
from pangloss_cypher.autocomplete_query import (
    autocomplete_query,
    autocomplete_text_query,
    most_connected_query,
    most_used_query,
    search_everything_query,
    search_everything_text_query,
)
from pangloss_cypher.build_tree import GraphFragment
from pangloss_cypher.list_query import (
    DEFAULT_HIT_LIMIT,
    build_generic_list_query,
    build_truncation_query,
)
from pangloss_cypher.lookup import resolve_id
from pangloss_cypher.read_incoming import fetch_incoming_relations
from pangloss_cypher.read_query import build_fetch_document_query
from pangloss_cypher.search_query import (
    build_field_types_query,
    build_search_ids_query,
    build_search_ids_rows_query,
    build_search_query,
)
from pangloss_cypher.validate_write import MERGE_CHAIN_LIMIT
from pangloss_cypher.validate_write import survivors_of as _survivors_of
from pangloss_cypher.transactions import (
    Transaction,
    current,
    dialect,
    read_transaction,
    timeout_from_setting,
)
from pangloss_cypher.values import convert_type_for_writing
from pangloss_cypher.visibility import unpublished_visible


async def empty_page(tx: Transaction, query: str, params: dict) -> dict[str, Any]:
    """The result of a list that has no items on the page asked for: nothing is
    listed, but there may be a count of what there is on the other pages. (The query
    gives no row at all then, so the count comes from the first page.)"""
    page_key = "page" if "page" in params else "page_number"
    page, page_size = params[page_key], params["page_size"]

    total = 0
    if page > 1:
        result = await tx.run(query, **{**params, page_key: 1})  # ty: ignore[invalid-argument-type]
        first_page = await result.value()
        if first_page:
            total = first_page[0]["count"]

    page_count = -(-total // page_size)
    return {
        "results": [],
        "count": total,
        "page": page,
        "page_size": page_size,
        "page_count": page_count,
        "previous_page": page - 1 if page > 1 else None,
        "next_page": page + 1 if page < page_count else None,
    }


# (asked apart from the list, for the items of the one page: the list's own query stays as it is)
# (made when asked: what counts as a use is known once the apps are installed, `hooks.references_not_counted`)
def use_counts_query() -> str:
    return f"""
    UNWIND $ids AS listed_id
    MATCH (n:PGIndexableNode {{id: listed_id}})
    {fragments.uses_of("n")}
    RETURN n.id AS id, uses
"""


async def count_uses(tx: Transaction, items: list[dict]) -> dict[str, int]:
    """How many things the reader sees refer to each of the items, by id (`fragments.uses_of`)"""
    result = await tx.run(
        use_counts_query(),  # ty: ignore[invalid-argument-type]
        ids=[item["id"] for item in items],
        see_unpublished=unpublished_visible(),
    )
    return {record["id"]: record["uses"] async for record in result}


@read_transaction
@timeout_from_setting("SEARCH_TIMEOUT_SECONDS")
async def list_items(
    tx: Transaction,
    cls: type[Document | Entity],
    search_terms: str | None = None,
    page_number: int | None = None,
    page_size: int | None = None,
    deep_search: bool = False,
    published: bool | None = None,
    review_status: str | None = None,
    used_only: bool = False,
    use_counts: bool = False,
    order: ListOrder | None = None,
    by: str | None = None,
) -> _ListItems[_DocumentReferenceViewBase | _EntityReferenceViewBase]:
    """`used_only`: only what something the reader sees refers to. `use_counts`: how many things refer to each item of
    the page (`use_counts` of the page, by id). `order`: a list that is not searched is in its class's own order
    (`default_list_order`: an entity's by the labels, a document's the newest made first); `"label"` asks for the labels,
    `"newest"` for the newest made first, `"recent"` for what was last made or changed first, `"oldest"` last
    (`list_query._ordered_page`). With words to search for it raises `PanglossSearchError`: what is found is in the order
    of how well it fits. `by`: only what the user of that name made or has changed"""
    hit_limit = getattr(current().settings, "SEARCH_HIT_LIMIT", DEFAULT_HIT_LIMIT)
    query, params = build_generic_list_query(
        cls,
        search_terms=search_terms,
        page_number=page_number,
        page_size=page_size,
        deep_search=deep_search,
        published=published,
        review_status=review_status,
        hit_limit=hit_limit,
        used_only=used_only,
        order=order,
        by=by,
    )

    # (with the classes that fulfil it: their nodes have its label, and are given as their own type)
    concrete_ref_types = [t.ReferenceView for t in get_listed_types(cls)]

    type_adapter = TypeAdapter(list[Union[*concrete_ref_types]])  # type: ignore

    result = await tx.run(query, **params)
    result_values = await result.value()

    # (a list with nothing in it, or a page past the end, gives no row at all)
    results: dict = (
        result_values[0] if result_values else await empty_page(tx, query, params)
    )

    # (whether the words had more hits than were looked at: asked apart, so that it is also known of an empty list)
    results["truncated"] = False
    if "patterns" in params or "tokens" in params or "terms" in params:
        check, check_params = build_truncation_query(
            search_terms, hit_limit, text="terms" in params
        )
        checked = await (await tx.run(check, **check_params)).value()
        results["truncated"] = bool(checked and checked[0])

    # (the stored words each item of the page was found by whose label lacks a word: only the search text the
    # reader reads reaches here, `search_text.visible_text`)
    found = results.pop("found", None) or []
    if "terms" in params:
        words = [term["word"] for term in params["terms"]]
        results["found_by"] = {
            row["id"]: by
            for row in found
            if (by := search_text.found_by(row["text"], words))
        } or None

    if "facets" in results:
        results["facets"] = dialect().read_facets(results["facets"])
    if use_counts:
        results["use_counts"] = await count_uses(tx, results["results"])
    results["results"] = type_adapter.validate_python(results["results"])
    result = _ListItems(**results)

    return result


@read_transaction
@timeout_from_setting("SEARCH_TIMEOUT_SECONDS")
async def field_types(
    tx: Transaction,
    cls: type[Document | Entity],
    field: str,
    where: Any = None,
    parts: bool = False,
) -> dict[str, int]:
    """The concrete types that the relation `field` of the nodes of the class (and its subclasses) that fit `where`
        points at, through wrappers, each with how many of the nodes point at one (`where` as a search takes it: JSON, or a
    `Model.Where`). `parts`: the nodes are any of the class
        the reader sees, parts of documents too; otherwise those a search finds (head documents, or entities). For the
        API (the search form offers only the types there are), not bound to the models. Raises `PanglossSearchError`."""
    name, conditions, head = check_field_types(cls, field, where, parts)
    await prepare_extensions(conditions)
    query, params = build_field_types_query(cls, name, conditions, head)
    result = await tx.run(query, **params)
    return {record["type"]: record["count"] async for record in result}


@read_transaction
@timeout_from_setting("SEARCH_TIMEOUT_SECONDS")
async def search(
    tx: Transaction,
    cls: type[Document | Entity],
    pattern: Match | Where | None = None,
    page_number: int | None = None,
    page_size: int | None = None,
    *,
    order_by: list[OrderBy | str] | None = None,
    used_only: bool = False,
    use_counts: bool = False,
    review_status: str | None = None,
    by: str | None = None,
) -> _ListItems[_DocumentReferenceViewBase | _EntityReferenceViewBase]:
    """The head documents (or entities) of the class, and its subclasses, that fit the pattern (a `Match`, or a
    `Where`; all of them, without one), as a page of reference views, like `list_items`. A pattern that cannot be
    made raises `PanglossSearchError`. `review_status`, `by`: as `list_items` takes them."""
    match = search_match(cls, pattern, order_by)
    conditions = check_match(cls, match)
    # (what a package's own key stands for, read before the query is made: the entities of a `$same_as`)
    await prepare_extensions(conditions)
    query, params = build_search_query(
        cls,
        conditions,
        page_number or 1,
        page_size or 25,
        check_order(cls, match.order_by),
        used_only,
        check_excluded(match),
        review_status,
        by,
    )
    result = await tx.run(query, **params)
    rows = await result.value()
    found: dict = rows[0] if rows else await empty_page(tx, query, params)
    if use_counts:
        found["use_counts"] = await count_uses(tx, found["results"])

    concrete_ref_types = [t.ReferenceView for t in get_listed_types(cls)]
    adapter = TypeAdapter(list[Union[*concrete_ref_types]])  # type: ignore
    found["results"] = adapter.validate_python(found["results"])
    return _ListItems(**found)


@dataclass(frozen=True)
class FoundIds:
    """What `search_ids` finds: how many fit, and the first of them by label, each as `{id, type, label}`"""

    count: int
    items: list[dict[str, Any]]

    @property
    def ids(self) -> list[str]:
        return [item["id"] for item in self.items]


@read_transaction
@timeout_from_setting("SEARCH_TIMEOUT_SECONDS")
async def search_ids(
    tx: Transaction,
    cls: type[Document | Entity],
    pattern: Match | Where | None = None,
    *,
    limit: int = 100,
    see_unpublished: bool | None = None,
    without: list[UUID | str] | None = None,
    among: list[UUID | str] | None = None,
) -> FoundIds:
    """A structured search (as `search`) that gives ids: how many head documents or entities of the class fit the
    pattern, and the first `limit` of them by label. For what works with a result rather than shows it (an app
    that keeps what a stored pattern finds): nothing but the id, type and label of each is read.

    `see_unpublished`: the reader the search is made as (None: whoever asks). `without`: ids left out of the count
    and of what is given. `among`: only these ids are looked at."""
    match = search_match(cls, pattern)
    conditions = check_match(cls, match)
    await prepare_extensions(conditions)
    query, params = build_search_ids_query(
        cls,
        conditions,
        limit,
        unpublished_visible() if see_unpublished is None else see_unpublished,
        check_excluded(match),
        None if without is None else [str(id) for id in without],
        None if among is None else list(dict.fromkeys(str(id) for id in among)),
    )
    count = 0
    items: list[dict[str, Any]] = []
    async for record in await tx.run(query, **params):
        count = record["count"]
        if record["id"] is not None:
            items.append(
                {"id": record["id"], "type": record["type"], "label": record["label"]}
            )
    return FoundIds(count, items)


@read_transaction
@timeout_from_setting("SEARCH_TIMEOUT_SECONDS")
async def search_ids_among(
    tx: Transaction,
    searches: list[tuple[Any, type[Document | Entity], Match, list[str], list[str]]],
    *,
    limit: int = 100,
    see_unpublished: bool | None = None,
) -> dict[Any, FoundIds]:
    """Several searches as `search_ids`, each among ids of its own: `(key, class, pattern, among, without)`. What
    each finds, by its key. Searches of one shape (patterns that differ only in the ids and values they name) are
    one query, however many they are; where the backend cannot make them so, each is a query of its own. For what
    keeps the results of many stored patterns up to date (`pangloss-criteria`)."""
    seeing = unpublished_visible() if see_unpublished is None else see_unpublished
    found: dict[Any, FoundIds] = {}
    grouped: dict[str, list[dict[str, Any]]] = {}
    keys: list[Any] = []
    for key, cls, pattern, among, without in searches:
        ids = list(dict.fromkeys(str(id) for id in among))
        found[key] = FoundIds(0, [])
        if not ids:
            continue
        match = search_match(cls, pattern)
        conditions = check_match(cls, match)
        await prepare_extensions(conditions)
        excluded = check_excluded(match)
        left_out = [str(id) for id in without]
        rows_query = build_search_ids_rows_query(cls, conditions, excluded)
        if rows_query is None:
            query, params = build_search_ids_query(
                cls, conditions, limit, seeing, excluded, left_out, ids
            )
            count = 0
            items: list[dict[str, Any]] = []
            async for record in await tx.run(query, **params):
                count = record["count"]
                if record["id"] is not None:
                    items.append(
                        {
                            "id": record["id"],
                            "type": record["type"],
                            "label": record["label"],
                        }
                    )
            found[key] = FoundIds(count, items)
            continue
        text, values = rows_query
        # (the key of a row is its place: a key may be anything)
        grouped.setdefault(text, []).append(
            {"key": len(keys), "among": ids, "without": left_out, **values}
        )
        keys.append(key)
    for text, rows in grouped.items():
        for start in range(0, len(rows), SEARCH_ROWS_AT_ONCE):
            result = await tx.run(
                cast(LiteralString, text),
                rows=rows[start : start + SEARCH_ROWS_AT_ONCE],
                limit=limit,
                see_unpublished=seeing,
            )
            async for record in result:
                found[keys[record["key"]]] = FoundIds(
                    record["count"],
                    [
                        {"id": id, "type": type_name, "label": label}
                        for id, type_name, label in zip(
                            record["ids"],
                            record["types"],
                            record["labels"],
                            strict=True,
                        )
                    ],
                )
    return found


# How many searches of one shape are one query (`search_ids_among`)
SEARCH_ROWS_AT_ONCE = 500


@read_transaction
async def autocomplete(
    tx: Transaction,
    cls: type[Entity],
    search_terms: str = "",
    types: list[type[Entity]] | None = None,
    page_number: int | None = None,
    page_size: int | None = None,
) -> AutocompleteResults:
    """The entities of the given types (or of `cls`) whose label has every word of the search
    terms in it: a label that begins with them first, then by how well the index scores them.
    With no search terms (blank), the entities of the types most used first (`most_used_query`)."""
    d = dialect()
    page, size = page_number or 1, page_size or 10
    params: dict[str, Any] = {
        "labels": labels_to_match(types or [cls]),
        "page": page,
        "page_size": size,
    }
    if search_terms.strip():
        patterns = d.search_patterns(search_terms)
        if not patterns:
            return AutocompleteResults(
                results=[],
                count=0,
                page=page,
                page_size=size,
                next_page=None,
                previous_page=page - 1 if page > 1 else None,
            )
        params |= {
            "start": d.autocomplete_start(search_terms),
            "limit": getattr(current().settings, "SEARCH_HIT_LIMIT", DEFAULT_HIT_LIMIT),
        }
        if search_text.searched(types or [cls]):
            # (a type asked for has search text: the words are looked for in it too)
            params |= {
                "terms": search_text.terms(d, search_terms),
                "see_unpublished": unpublished_visible(),
            }
            query = autocomplete_text_query(d)
        else:
            params["patterns"] = patterns
            query = autocomplete_query(d)
    else:
        query = most_used_query(d)
    result = await tx.run(query, **params)
    rows = await result.value()
    found: dict = rows[0] if rows else await empty_page(tx, query, params)
    return AutocompleteResults.model_validate(with_found_by(found, params))


def with_found_by(page: dict, params: dict[str, Any]) -> dict:
    """The page of an autocomplete or search-everything with each item's `found_by` made of its `found_text` (the
    search text the reader reads, given only for an item whose label lacks a word: `search_text.visible_text`), which
    is taken away"""
    if "terms" not in params:
        return page
    words = [term["word"] for term in params["terms"]]
    for item in page["results"]:
        text = item.pop("found_text", None)
        if text is not None:
            item["found_by"] = search_text.found_by(text, words) or None
    return page


@read_transaction
@timeout_from_setting("SEARCH_TIMEOUT_SECONDS")
async def search_everything(
    tx: Transaction,
    search_terms: str,
    labels: list[str] | None,
    excluded: list[str],
    page_number: int | None = None,
    page_size: int | None = None,
    documents_only: bool = False,
) -> AutocompleteResults:
    """The head documents and entities whose label has every word (with no words, all of `labels`; without those too,
    nothing), the most connected first; with `documents_only`, no entities
    (`pangloss_models.autocomplete.search_everything` decides `labels` and `excluded`)"""
    d = dialect()
    page, size = page_number or 1, page_size or 25
    params: dict[str, Any] = {
        "patterns": d.search_patterns(search_terms),
        "labels": labels,
        "excluded": excluded,
        "documents_only": documents_only,
        "see_unpublished": unpublished_visible(),
        "limit": getattr(current().settings, "SEARCH_HIT_LIMIT", DEFAULT_HIT_LIMIT),
        "page": page,
        "page_size": size,
    }
    if not params["patterns"] and not labels:
        return AutocompleteResults(
            results=[],
            count=0,
            page=page,
            page_size=size,
            next_page=None,
            previous_page=None,
        )
    if params["patterns"] and labels and search_text.searched_names(labels):
        # (a class asked for has search text: the words are looked for in it too. Without a class, labels only)
        params["terms"] = search_text.terms(d, search_terms)
        del params["patterns"]
        query = search_everything_text_query(d)
    elif params["patterns"]:
        query = search_everything_query(d)
    else:
        query = most_connected_query(d, labels or [])
    result = await tx.run(query, **params)
    rows = await result.value()
    found: dict = rows[0] if rows else await empty_page(tx, query, params)
    return AutocompleteResults.model_validate(with_found_by(found, params))


# $ids: the ids looked for (strings)
REFERENCES_QUERY = cast(
    LiteralString,
    f"""
    UNWIND $ids AS id
    MATCH (n:PGIndexableNode {{id: id}})
    WHERE n:Entity AND {fragments.not_deleted("n")}
    RETURN n.id AS id, n.type AS type, n.label AS label
""",
)


@read_transaction
async def references(
    tx: Transaction, cls: type[Entity], ids: list[UUID]
) -> list[AutocompleteItem]:
    """The entities with these ids that are there (not deleted), each with its type and label as they are now, in the
    order asked for. An id that is not an entity's (or not of `cls` or a subclass), or whose entity is deleted, is left
    out. For what refers to entities by a copy of their label (a stashed form): to see what is gone, and what is
    renamed"""
    if not ids:
        return []
    asked = list(dict.fromkeys(convert_type_for_writing(id) for id in ids))
    result = await tx.run(REFERENCES_QUERY, ids=asked)
    found = {row["id"]: row for row in await result.data()}
    allowed = {t.__name__ for t in get_concrete_types(cls, include_abstract=True)}
    return [
        AutocompleteItem.model_validate(found[id])
        for id in asked
        if id in found and (cls is Entity or found[id]["type"] in allowed)
    ]


@read_transaction
async def survivors_of(tx: Transaction, ids: list[UUID | str]) -> dict[str, str]:
    """For each of the ids that is an entity merged into another: the id of its survivor, at the end of the chain of
    merges. An id that is not merged is not in the result. For what keeps ids of its own, outside any document (a
    stored search pattern): a structured search does not resolve the ids it is given"""
    asked = list(dict.fromkeys(str(id) for id in ids))
    if not asked:
        return {}
    return await _survivors_of(tx, asked)


async def class_of_node[T: (Document, Entity)](
    tx: Transaction, cls: type[T], id: UUID
) -> type[T]:
    """The class a node was made as, if that is a subclass of `cls`; otherwise `cls`.

    A read by a class finds the nodes of its subclasses too (it matches the label), but must read them as
    the subclass, whose fields are its own: so the node's `type` is looked up first. Not looked up for a
    class that has no subclass. A node of a class that fulfils `cls` (`Fulfils`) has its label too, and is read as
    the class it was made as in the same way."""
    listed = get_listed_types(cls)
    if (get_concrete_types(cls, include_abstract=True) | listed) <= {cls}:
        return cls
    result = await tx.run(
        "MATCH (node:PGIndexableNode {id: $id}) WHERE $type IN labels(node) RETURN node.type AS type",
        id=convert_type_for_writing(id),
        type=cls.__name__,
    )
    found = await result.value()
    made_as = ModelRegistry._model_dict.get(found[0]) if found else None
    if made_as is not None and (issubclass(made_as, cls) or made_as in listed):
        # (a class that fulfils `cls` is not below it, but its views are read in the same places)
        return cast(type[T], made_as)
    return cls


@dataclass
class HeadState:
    """Where a head node stands (`head_state`): what an open form asks, to learn that it was written to"""

    type: str
    """The class it is now (an update may have changed it in place)"""
    version: int
    updated_by: str | None
    """Who made the latest update, and when: None for one never updated"""
    updated_when: Any
    deleted: bool
    merged_into: UUID | None
    """(an entity) the one it was merged into: the next one, not the end of a chain of merges"""
    updated_with: list[str] = dataclass_field(default_factory=list)
    """The others whose changes the latest update wrote (`creators.writing_with`)"""


HEAD_STATE_QUERY = f"""
    MATCH (head:PGIndexableNode {{id: $id}})
    WHERE head:HeadNode AND ($see_unpublished OR {fragments.published("head")})
    CALL {{
        WITH head
        OPTIONAL MATCH (head)<-[:is_update_of]-(latest:PGUpdate)-[:updated_by]->(editor:PGUser)
        RETURN latest, latest.updated_when AS updated_when, editor.username AS updated_by
        ORDER BY latest.updated_when DESC
        LIMIT 1
    }}
    RETURN head.type AS type, {VERSION_OF_HEAD} AS version, updated_by, updated_when,
           {fragments.contributors("latest")} AS updated_with,
           {fragments.deleted("head")} AS deleted, head.merged_into AS merged_into
"""


@read_transaction
async def head_state(tx: Transaction, id: UUID) -> HeadState | None:
    """Where the head node of this id stands: its class, its version, who updated it last and when, whether it is
    deleted, and (an entity) what it was merged into. One read of the head, with nothing below it: for a form that
    asks every few seconds whether what it edits was written to (`GET /api/NAME/{id}/version`).

    Unlike every other read, one that is deleted or merged is found, and said to be so: the asker has it open. One
    that is not published is found only by a reader who may see it. None if no head node has the id"""
    result = await tx.run(
        HEAD_STATE_QUERY,  # ty: ignore[invalid-argument-type]
        id=convert_type_for_writing(id),
        see_unpublished=unpublished_visible(),
    )
    records = await result.data()
    if not records:
        return None
    found = records[0]
    when = found["updated_when"]
    into = found["merged_into"]
    return HeadState(
        type=found["type"],
        version=found["version"],
        updated_by=found["updated_by"],
        updated_with=contributors_from(found["updated_with"]),
        updated_when=when.to_native() if hasattr(when, "to_native") else when,
        deleted=bool(found["deleted"]),
        merged_into=UUID(str(into)) if into is not None else None,
    )


@read_transaction
async def get_document(
    tx: Transaction, cls: type[Document], id: UUID | AnyHttpUrl
) -> _DocumentHeadViewBase | None:
    """A head document. Of a class that has subclasses, this gives the view of the subclass the document
    is (its `type` says which)"""
    cls = await class_of_node(tx, cls, cast(UUID, id))
    query_string, query_params = build_fetch_document_query(cls, cast(UUID, id))

    result = await tx.run(query_string, **query_params)  # ty: ignore[invalid-argument-type]
    records = await result.data()
    if records:
        tree = tree_of(records[0])
        await citations.hydrate(tx, tree)
        return cls.HeadView(**tree)
    return None


def tree_of(record: dict) -> dict:
    """The document, from a record returned by the query of `get_document`"""
    return GraphFragment.from_record(record).tree()


async def read_entity(
    tx: Transaction,
    cls: type[Entity],
    id: UUID | AnyHttpUrl,
    incoming: bool,
    incoming_limit: int | None = None,
    counts: dict[str, int] | None = None,
    follow_merge: bool = True,
) -> tuple[dict, type[Entity]] | None:
    """The data of an entity (with the incoming relations, if `incoming`: all of them, or `incoming_limit` of each
    field), and the class it is: `cls`, or the subclass it was made as. `counts`, if given, is filled with how many
    there are in each incoming field.

    An entity that was merged into another (`Entity.merge`) is read as the one it was merged into, as that one is
    (of whatever class), with the ids passed through in `meta.merged_from`; with `follow_merge=False` it is read as
    itself, with `meta.merged_into`."""
    resolved_id = await resolve_id(tx, id)
    if resolved_id is None:
        return None
    cls = await class_of_node(tx, cls, resolved_id)
    merged_from: list[UUID] = []

    while True:
        query_string, query_params = build_fetch_document_query(cls, resolved_id)
        result = await tx.run(query_string, **query_params)  # ty: ignore[invalid-argument-type]
        records = await result.data()
        if not records:
            return None
        into = records[0]["root"].get("merged_into")
        if into is None or not follow_merge or len(merged_from) >= MERGE_CHAIN_LIMIT:
            break
        # (the survivor is read as what it is: it may be of a wider class than the one asked for)
        merged_from.append(resolved_id)
        resolved_id = UUID(str(into))
        survivor = await class_of_survivor(tx, resolved_id)
        if survivor is None:
            return None
        cls = survivor

    data = tree_of(records[0])
    await citations.hydrate(tx, data)
    data["urls"] = sorted(records[0]["urls"])
    merged_into = data.pop("merged_into", None)
    if merged_from:
        data["meta"]["merged_from"] = merged_from
    if merged_into is not None:
        data["meta"]["merged_into"] = merged_into
    if incoming:
        found, totals = await fetch_incoming_relations(
            tx, cls, resolved_id, limit=incoming_limit
        )
        data.update(found)
        if counts is not None:
            counts.update(totals)
    return data, cls


async def class_of_survivor(tx: Transaction, id: UUID) -> type[Entity] | None:
    """The class of an entity that others were merged into, by its `type`"""
    result = await tx.run(
        "MATCH (node:PGIndexableNode {id: $id}) WHERE node:Entity RETURN node.type AS type",
        id=convert_type_for_writing(id),
    )
    found = await result.value()
    model = ModelRegistry._model_dict.get(found[0]) if found else None
    if model is None or not issubclass(model, Entity):
        return None
    return model


@read_transaction
async def get_entity(
    tx: Transaction,
    cls: type[Entity],
    id: UUID | AnyHttpUrl,
    follow_merge: bool = True,
) -> _EntityHeadViewBase | None:
    """An entity, with its own values and relations, and the documents (and
    entities) that refer to it, in the fields named after the reverse relations. Of a class that has
    subclasses, this gives the view of the subclass the entity is (its `type` says which).

    The id of an entity that was merged into another gives that other (`meta.merged_from` says so), of whatever
    class it is; with `follow_merge=False`, the merged entity itself (`meta.merged_into`)."""
    read = await read_entity(tx, cls, id, incoming=True, follow_merge=follow_merge)
    if read is None:
        return None
    data, made_as = read
    return made_as.HeadView(**data)


@read_transaction
async def get_entity_with_some(
    tx: Transaction, cls: type[Entity], id: UUID | AnyHttpUrl, incoming_limit: int
) -> tuple[_EntityHeadViewBase, dict[str, int]] | None:
    """An entity as `get_entity` gives it, but with no more than `incoming_limit` of what refers to it in each
    field (the first by label), and how many there are in each field. For a page that shows an entity which
    thousands of documents refer to: the rest is read a page at a time (`get_incoming`)"""
    counts: dict[str, int] = {}
    read = await read_entity(
        tx, cls, id, incoming=True, incoming_limit=incoming_limit, counts=counts
    )
    if read is None:
        return None
    data, made_as = read
    return made_as.HeadView(**data), counts


@read_transaction
async def get_entity_without_incoming(
    tx: Transaction, cls: type[Entity], id: UUID | AnyHttpUrl
) -> _EntityHeadViewBase | None:
    """An entity as `get_entity` gives it, but with none of what refers to it (its incoming fields are empty, and
    not looked for). For a page that reads the entity first and what refers to it apart (`get_incoming_fields`)"""
    read = await read_entity(tx, cls, id, incoming=False)
    if read is None:
        return None
    data, made_as = read
    return made_as.HeadView(**data)


@dataclass
class IncomingFields:
    """What refers to an entity, the first of each relation (`get_incoming_fields`)"""

    model: type[Entity]
    """The class the entity is"""
    counts: dict[str, int]
    """How many there are in each incoming field that has any (by the field's Python name)"""
    fields: dict[str, list[Any]]
    """The first of each, by the field's Python name, as they are in that field of the entity's `HeadView`"""


@read_transaction
async def get_incoming_fields(
    tx: Transaction, cls: type[Entity], id: UUID | AnyHttpUrl, limit: int
) -> IncomingFields | None:
    """What refers to an entity, in every incoming field at once: no more than `limit` of each (the first by label),
    and how many there are in each. None if there is no such entity. With `get_entity_without_incoming`, the two
    halves of `get_entity_with_some`, for a page that reads them apart"""
    # (the entity is read first, as `get_incoming` reads it: whether it is there to be seen, and the class it is)
    read = await read_entity(tx, cls, id, incoming=False)
    if read is None:
        return None
    data, made_as = read
    found, counts = await fetch_incoming_relations(
        tx, made_as, UUID(str(data["id"])), limit=limit
    )
    fields = {
        name: TypeAdapter(
            made_as.HeadView.model_fields[name].annotation
        ).validate_python(items)
        for name, items in found.items()
        if name in made_as.HeadView.model_fields
    }
    return IncomingFields(
        model=made_as, counts={k: v for k, v in counts.items() if v}, fields=fields
    )


@dataclass
class IncomingPage:
    """Some of what refers to an entity by one relation (`get_incoming`)"""

    model: type[Entity]
    """The class the entity is"""
    field: str
    count: int
    """How many there are in all"""
    items: list[Any]
    """As they are in the field of the entity's `HeadView`"""


def incoming_field_named(cls: type[Entity], name: str) -> str | None:
    """The incoming field of a class called `name`, as Python has it or as JSON does (`given_to_reverse`,
    `givenToReverse`)"""
    names = cls._meta.field_definitions.incoming_fields
    return next((n for n in names if name in (n, to_camel(n)) and names[n]), None)


@read_transaction
async def get_incoming(
    tx: Transaction,
    cls: type[Entity],
    id: UUID | AnyHttpUrl,
    field: str,
    skip: int = 0,
    limit: int = 50,
) -> IncomingPage | None:
    """What refers to an entity by one relation (`field`: an incoming field of its `HeadView`), `limit` of them from
    `skip`, by the label of what refers. None if there is no such entity; a `PanglossReferenceError` if the class
    the entity is has no such field"""
    read = await read_entity(tx, cls, id, incoming=False)
    if read is None:
        return None
    data, made_as = read
    name = incoming_field_named(made_as, field)
    if name is None:
        raise PanglossReferenceError(
            f"Nothing refers to a {made_as.__name__} by a relation called {field}"
        )
    found, counts = await fetch_incoming_relations(
        tx, made_as, UUID(str(data["id"])), field=name, skip=skip, limit=limit
    )
    items = TypeAdapter(made_as.HeadView.model_fields[name].annotation).validate_python(
        found.get(name, [])
    )
    return IncomingPage(
        model=made_as, field=name, count=counts.get(name, 0), items=items
    )


@read_transaction
async def get_entity_for_edit(
    tx: Transaction,
    cls: type[Entity],
    id: UUID | AnyHttpUrl,
    follow_merge: bool = True,
) -> _EntityEditViewBase | None:
    """An entity as it is edited: its own values and outgoing relations, without
    the incoming relations (which are not looked for). As for `get_entity`, the subclass's view if the entity
    is one, and the survivor of a merged one unless `follow_merge=False`"""
    read = await read_entity(tx, cls, id, incoming=False, follow_merge=follow_merge)
    if read is None:
        return None
    data, made_as = read
    return made_as.EditView(**data)


@read_transaction
async def cited_by(
    tx: Transaction, head_id: UUID | str, unprotected: bool = False
) -> list[dict[str, Any]]:
    """Who cites a head document and its parts (`Cites[...]`): a row for each citation, in documents that are not
    deleted, with what it cites (`target`, `target_label`), whether it is marked `changed`, and the head document it
    is in (`id`, `type`, `label`, `published`); `hidden`, and without its document, if the reader may not see that.
    `unprotected`: instead, the citations that do not protect it (those of documents derived from it)"""
    return await citations.cited_by(tx, head_id, unprotected)


async def document_cited_by(cls: type[Document], id: UUID) -> list[dict[str, Any]]:
    """`Document.cited_by(id)`: who cites the document and its parts"""
    return await cited_by(id)


@read_transaction
async def citations_pointing_at_nothing(tx: Transaction) -> list[dict[str, Any]]:
    """The citations of what is not there any more (`pangloss check-data`)"""
    return await citations.pointing_at_nothing(tx)


# The ids of the nodes, by a scan of the label: not by the index on `id`, which is what is checked (nor with a test of
# `id` that Memgraph could answer from that index)
SCANNED_IDS_QUERY = (
    "MATCH (n:PGIndexableNode) RETURN n.id AS id, n.type AS type, n:HeadNode AS head"
)
# Of the ids given, those the indexes on `id` find (of every indexable node; of the head nodes)
SEEK_IDS_QUERY = (
    "UNWIND $ids AS id MATCH (n:PGIndexableNode {id: id}) RETURN DISTINCT n.id AS id"
)
SEEK_HEAD_IDS_QUERY = (
    "UNWIND $ids AS id MATCH (n:HeadNode {id: id}) RETURN DISTINCT n.id AS id"
)
ID_SEEK_BATCH = 10_000


@read_transaction
async def nodes_missing_from_id_index(tx: Transaction) -> list[dict[str, Any]]:
    """The nodes that a scan of their label finds and a seek of the index on `id` does not (`id`, `type`, and which
    index misses it: `PGIndexableNode(id)`, `HeadNode(id)`). Such a node reads as not there wherever it is looked up
    by its id. Seen twice on Memgraph 3.14, after long transactions that were rolled back (merge previews: the
    "Found, not fixed" of `implementation_docs/entity-identity.md`); writing the property again (`SET n.id = n.id`)
    put the node back in the index. For `pangloss check-data`. (Every node with an id is read once, and each id
    sought in batches: linear in the nodes)"""
    scanned = [
        row
        for row in await (await tx.run(SCANNED_IDS_QUERY)).data()
        if row["id"] is not None
    ]
    found: set[str] = set()
    found_heads: set[str] = set()
    for start in range(0, len(scanned), ID_SEEK_BATCH):
        batch = scanned[start : start + ID_SEEK_BATCH]
        ids = [row["id"] for row in batch]
        found.update(
            row["id"] for row in await (await tx.run(SEEK_IDS_QUERY, ids=ids)).data()
        )
        heads = [row["id"] for row in batch if row["head"]]
        if heads:
            found_heads.update(
                row["id"]
                for row in await (await tx.run(SEEK_HEAD_IDS_QUERY, ids=heads)).data()
            )
    missing = []
    for row in scanned:
        indexes = [] if row["id"] in found else ["PGIndexableNode(id)"]
        if row["head"] and row["id"] not in found_heads:
            indexes.append("HeadNode(id)")
        if indexes:
            missing.append(
                {"id": row["id"], "type": row["type"], "missing_from": indexes}
            )
    return missing


@read_transaction
async def citations_of_classes(
    tx: Transaction, classes: list[str]
) -> list[dict[str, Any]]:
    """The citations of nodes of these classes (what a migration that deletes them would leave citing nothing:
    `pangloss migrate` says so before it asks)"""
    return await citations.of_classes(tx, classes)
