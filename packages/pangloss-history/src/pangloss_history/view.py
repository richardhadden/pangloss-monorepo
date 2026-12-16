"""A stored version in the **read form** of the API, as the interface shows an item: camelCase keys, without the
bookkeeping of the write form, and each entity it refers to with its label *as it is now* (a restore refers to the
entities as they are now, too). An entity that has been deleted since has the label it last had and is marked
`deleted` (a restore brings it back); one there is no trace of is marked `missing`; one merged into another since has
its own label and `mergedInto`, the other's id, as a reference read in a document has (the interface's chip says
"merged into" and the other's chip beside it). A citation (`Cites[T]`), which the
write form keeps only as the id and class of what it cites, is given what that is called now (`targetLabel`), if the
reader may see it: the interface shows a citation as what it cites. (implementation_docs/history.md)"""

from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from pangloss_models import Entity, ModelRegistry
from pangloss_models.citations import CITATION_TYPES
from pydantic.alias_generators import to_camel

from pangloss_history.restore import called

# Only in the write form: what the graph works out when it is written (`context_path`), and the flag of an entity
# a document names to be made (`create_on_reference`)
WRITE_ONLY = {"create_new", "context_path", "db_labels", "semantic_spaces"}

Labels = dict[str, str | None]
# (the label of an entity now, or of a document a citation cites; or, of an entity merged into another, its own label
# and the other's id)
LookUp = Callable[[str, str], Awaitable["str | Merged | None"]]
# (the label an entity last had in the history, by its id: for one that is deleted now)
LookBack = Callable[[str], str | None]
# (in `Labels`, under this key before an id: the label of an entity that is not there now)
WAS = "was:"
# (in `Labels`, under this key before an id: the id of the entity it was merged into)
INTO = "into:"


@dataclass(frozen=True)
class Merged:
    """An entity merged into another (`merged_into`), as it is itself: its own label, and the other's id"""

    label: str | None
    into: str


def recorded_label(store: Any, id: str) -> str | None:
    """The label of an entity in the last version of it that the history has (`None` if it has none)"""
    try:
        head = UUID(id)
    except ValueError:
        return None
    for record in reversed(store.versions(head)):
        full = store.get(head, record.version)
        data = full.data() if full is not None else None
        if isinstance(data, dict) and data.get("label"):
            return data["label"]
    return None


def entity_types() -> set[str]:
    return {
        name
        for name, model in ModelRegistry.all_models().items()
        if isinstance(model, type) and issubclass(model, Entity)
    }


def cited(data: dict[str, Any]) -> tuple[str, str] | None:
    """The `(type, id)` of what a node cites, if it is a citation that says both"""
    if data.get("type") in CITATION_TYPES and data.get("target_id"):
        if isinstance(data.get("target_type"), str):
            return data["target_type"], str(data["target_id"])
    return None


def references(
    data: Any, entities: set[str], head: Any = None
) -> Iterable[tuple[str, str]]:
    """The `(type, id)` of each reference to an entity in the content (not the head node, which may be one), and of
    what each citation in it cites"""
    if isinstance(data, dict):
        if data is not head and data.get("type") in entities and data.get("id"):
            yield data["type"], str(data["id"])
        if (target := cited(data)) is not None:
            yield target
        for value in data.values():
            yield from references(value, entities, head)
    elif isinstance(data, list):
        for item in data:
            yield from references(item, entities, head)


async def look_up_label(type_name: str, id: str) -> str | Merged | None:
    """The label of an entity, or of a document a citation cites, now (`None` if it is not there, or deleted, or
    the reader may not see it); of an entity merged into another, its own label and the other's id (read as itself,
    `follow_merge=False`: read by its id, it would be the other)"""
    model: Any = ModelRegistry.all_models().get(type_name)
    if model is None:
        return None
    found = await called(model.get(id))
    if found is None:
        return None
    if (
        isinstance(model, type)
        and issubclass(model, Entity)
        and str(found.id) != str(id)
    ):
        itself = await called(model.get(id, follow_merge=False))
        into = getattr(getattr(itself, "meta", None), "merged_into", None)
        if itself is not None and into is not None:
            return Merged(label=itself.label, into=str(into))
    return found.label


async def labels_of(
    contents: Iterable[Any],
    look_up: LookUp = look_up_label,
    entities: set[str] | None = None,
    look_back: LookBack | None = None,
) -> Labels:
    """The labels now of every entity that the contents refer to, each looked up once; and of one that is not there
    now, the label it last had (under `WAS + id`), if `look_back` knows it"""
    entities = entity_types() if entities is None else entities
    labels: Labels = {}
    for content in contents:
        for type_name, id in references(content, entities, content):
            if id not in labels:
                found = await look_up(type_name, id)
                if isinstance(found, Merged):
                    labels[id], labels[INTO + id] = found.label, found.into
                else:
                    labels[id] = found
                if labels[id] is None and look_back is not None:
                    labels[WAS + id] = look_back(id)
    return labels


def to_view(data: Any, labels: Labels, entities: set[str], head: Any = None) -> Any:
    """The content in the read form (`head`: the content itself, whose own label is its own)"""
    if isinstance(data, dict):
        view = {
            to_camel(key): to_view(value, labels, entities)
            for key, value in data.items()
            if key not in WRITE_ONLY
        }
        if data is not head and data.get("type") in entities and data.get("id"):
            label = labels.get(str(data["id"]))
            view["label"] = label
            if (into := labels.get(INTO + str(data["id"]))) is not None:
                view["mergedInto"] = into
            if label is None:
                was = labels.get(WAS + str(data["id"]))
                if was is None:
                    view["missing"] = True
                else:
                    view["label"], view["deleted"] = was, True
        # (a citation: what it cites is called, now; left as it is if that is gone or the reader may not see it)
        if (target := cited(data)) is not None and labels.get(target[1]):
            view["targetLabel"] = labels[target[1]]
        return view
    if isinstance(data, list):
        return [to_view(item, labels, entities) for item in data]
    return data


async def view_of(
    data: Any, look_up: LookUp = look_up_label, look_back: LookBack | None = None
) -> Any:
    entities = entity_types()
    labels = await labels_of([data], look_up, entities, look_back)
    return to_view(data, labels, entities, data)


async def views_of(
    contents: list[Any],
    look_up: LookUp = look_up_label,
    look_back: LookBack | None = None,
) -> list[Any]:
    """Several versions in the read form, the labels looked up once for all"""
    entities = entity_types()
    labels = await labels_of(contents, look_up, entities, look_back)
    return [to_view(data, labels, entities, data) for data in contents]
