"""The text a search of a class reads beside labels, as the Cypher backends store it (implementation_docs/search-text.md,
"The build"). What the models say of it (which fields, which classes) is `pangloss_models.search_text`; here is what is
written, and the index it is in.

- `search_folded`: on a node of a class with fields of its own marked `Searchable()`, the distinct folded words of
  those fields, one text (`pangloss_models.search_text.own_text`). Written with the node, in the same write
  (`write_plan.get_node_fields_as_writable_dict`); absent when there are none, so an update that empties the fields
  leaves none (an update replaces the head's properties).
- `search_arriving`, `search_public`: on an entity, what other nodes say of it, written by the worker
  (`search_text_worker`), which a write leaves pending (the kind `search_text`, `KIND`: `pending.mark_written` asks
  `kinds_of` beside the apps' `hooks.pending_work`). An update of the entity keeps them
  (`build_update_query.KEPT_PROPERTIES`).

None of the three is a field of a model: a read never gives them (the views are made from the fields the models
declare). One text index, `search_text`, is on the first two (`index_entry`), made by each backend for a new database
and by a migration it ships."""

from collections.abc import Iterable, Mapping
from typing import TYPE_CHECKING, Any

from pangloss_models import search_text

if TYPE_CHECKING:
    from pangloss_cypher.dialect import Dialect, SearchTerm

SEARCH_FOLDED = "search_folded"
SEARCH_ARRIVING = "search_arriving"
SEARCH_PUBLIC = "search_public"

# What a node may have of search text, none of it a field of a model
STORED = (SEARCH_FOLDED, SEARCH_ARRIVING, SEARCH_PUBLIC)
# What the worker writes on an entity, and an update of it keeps
KEPT_BY_UPDATE = (SEARCH_ARRIVING, SEARCH_PUBLIC)

INDEX_NAME = "search_text"
INDEX_LABEL = "PGIndexableNode"
# (one index of two properties costs a commit what one of one costs; a search of it reads both)
INDEX_PROPERTIES = (SEARCH_FOLDED, SEARCH_ARRIVING)


def index_entry() -> dict[str, Any]:
    """The text index `search_text`, as the snapshot of the database's structure has an index"""
    return {
        "kind": "text",
        "label": INDEX_LABEL,
        "properties": list(INDEX_PROPERTIES),
        "name": INDEX_NAME,
    }


def own_text_of(instance: Any) -> str | None:
    """What the node of an instance of a generated model (`CreateDB`, `UpdateDB`) keeps as `search_folded`: None for a
    class with no field of its own text, or none with words"""
    model = getattr(type(instance), "_owner", None)
    if model is None:
        return None
    fields = search_text.own_fields(model)
    if not fields:
        return None
    values: Mapping[str, Any] = {name: getattr(instance, name, None) for name in fields}
    return search_text.own_text(model, values)


# The kind of pending work the worker does (`pangloss_cypher.pending`): the core's own, not an app's
KIND = "search_text"


def kinds_of(model: type) -> list[str]:
    """(`pending.mark_written`, beside `hooks.pending_work`) the core's kinds of work a write of a head of the class
    leaves: `search_text` for a class whose tree can hold a node that says text of an entity
    (`search_text.holding_heads`); nothing for any other, and nothing at all in a project with no
    `Searchable(of=...)`. Its mark keeps what an update took away (`pending.keeps_before`)"""
    name = getattr(model, "__name__", None)
    return [KIND] if name is not None and name in search_text.holding_heads() else []


SAID_OF_QUERY = """
UNWIND $ids AS id
MATCH (n:PGIndexableNode {id: id})
WHERE n:Entity AND n.type IN $targets
RETURN n.id AS id
"""


async def entities_said_of(tx: Any, ids: Iterable[Any]) -> list[str]:
    """Of these ids, those of entities of the classes text can be said of (`search_text.target_classes`). Nothing
    is read in a project with no `Searchable(of=...)`"""
    targets = search_text.target_classes()
    asked = sorted({str(id) for id in ids})
    if not targets or not asked:
        return []
    return [
        str(record["id"])
        async for record in await tx.run(
            SAID_OF_QUERY, ids=asked, targets=sorted(targets)
        )
    ]


async def mark_said_of(tx: Any, ids: Iterable[Any]) -> None:
    """Mark the entities of these ids that text can be said of for the worker, in the transaction of a write that
    moved what refers to them without writing the heads that say it (a merge, its batches and its undoing, a relink):
    their text is worked out again from the edges each has then. Nothing (no statement) in a project with no
    `Searchable(of=...)`"""
    found = await entities_said_of(tx, ids)
    if found:
        from pangloss_cypher import pending

        await pending.mark(tx, KIND, found)


# --- the searches (implementation_docs/search-text.md, "As built: step 4") ---------------------------------------------


def searched(models: Iterable[Any]) -> bool:
    """Whether a search of these classes (any of them) reads `search_text` beside labels: decided once for a search,
    in Python, so that a search of classes with no search text is the query it was, text and all"""
    return any(search_text.has_search_text(model) for model in models)


def searched_names(names: Iterable[str]) -> bool:
    """`searched`, of classes by name (what search-everything is given)"""
    from pangloss_models.model_registry import ModelRegistry

    models = ModelRegistry.all_models()
    return searched(models[name] for name in names if name in models)


def terms(d: "Dialect", search_terms: str | None) -> list["SearchTerm"]:
    """The words of a search as the two indexes are asked for them (`Dialect.search_terms`, which gives each word once:
    a word typed twice is one word that must be found)"""
    return d.search_terms(search_terms)


def readable(node: str, word: str) -> str:
    """A condition: a hit of `search_text` (`node`) counts for the word (`word`, an expression: the folded word of the
    pattern it was found by) for the reader. A reader who sees what is unpublished (`$see_unpublished`) reads all of
    it; another reads the node's own text, and what arrives from published documents: `search_public` where there is
    one (`""` when only unpublished documents say anything), else `search_arriving`. (The index is on `search_folded`
    and `search_arriving` only; a word of `search_public` is also in `search_arriving`, so the index finds every hit
    this lets through)"""
    return (
        f'($see_unpublished OR coalesce({node}.{SEARCH_FOLDED}, "") CONTAINS {word} '
        f'OR coalesce({node}.{SEARCH_PUBLIC}, {node}.{SEARCH_ARRIVING}, "") CONTAINS {word})'
    )


def visible_text(node: str) -> str:
    """An expression: the search text of the node that the reader reads (`readable`), one text, the node's own words
    first. What `found_by` is worked out from"""
    arriving = (
        f"CASE WHEN $see_unpublished THEN {node}.{SEARCH_ARRIVING} "
        f"ELSE coalesce({node}.{SEARCH_PUBLIC}, {node}.{SEARCH_ARRIVING}) END"
    )
    return (
        f'trim(coalesce({node}.{SEARCH_FOLDED}, "") + " " + coalesce({arriving}, ""))'
    )


def hits(d: "Dialect", limit: str = "$limit") -> str:
    """The clauses that ask both indexes for each word of `$terms` (`terms`): for each `term`, a row for each hit as
    `node`, with `score` (the label index's; 0 for a hit of the other text, whose scores do not count) and `inLabel`
    (1 for a hit of the label, 0 for one of the other text). A hit of `search_text` is there only where the reader may
    read the word in it (`readable`). Each index call is given `limit`"""
    options = "{limit: " + limit + "}"
    return f"""
    UNWIND $terms AS term
    CALL (term) {{
      CALL {d.text_search("label_text", "term.pattern", options)} YIELD node, score
      RETURN node, score, 1 AS inLabel
      UNION ALL
      CALL {d.text_search(INDEX_NAME, "term.pattern", options)} YIELD node
      WITH node
      WHERE {readable("node", "term.word")}
      RETURN node, 0.0 AS score, 0 AS inLabel
    }}"""


# The most stored words an item says it was found by (`found_by`)
FOUND_BY_MOST = 5


def found_by(text: str | None, words: Iterable[str]) -> list[str]:
    """The stored words of a search text (`visible_text`) that have a word of the search in them (`SearchTerm.word`),
    each once, in the order of the text (the item's own words first, then what arrives, sorted), at most
    `FOUND_BY_MOST`: why an item whose label lacks a word was found"""
    asked = list(words)
    found = [
        stored
        for stored in dict.fromkeys((text or "").split())
        if any(word in stored for word in asked)
    ]
    return found[:FOUND_BY_MOST]
