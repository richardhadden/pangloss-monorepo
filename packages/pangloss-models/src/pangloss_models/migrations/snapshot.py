"""The schema snapshot: the initialised models as plain data, with how they are stored.

It is `export_models()` (what the interface reads), with what a migration needs on top:

- `module` of each model: where the class is, to say which app a change to it belongs to;
- `labels` of each model: the labels of its nodes (its name, its parents and traits, its
  kind);
- `storage` of each field: how it is written to the graph (`property`, `map_property`,
  `embedded_node` or `edge`), and for the last two the edge types: `[forward, reverse]`
  for the field and, after them, one pair for each parent field it narrows
  (`subclasses_parent_fields`), since an edge pair is written for each.
"""

import copy
import hashlib
import json
from typing import Any

from pangloss_models.export import export_models
from pangloss_models.field_definitions import (
    AnnotatedValueFieldDefinition,
    EmbeddedFieldDefinition,
    FieldDefinition,
    RelationFieldDefinition,
)
from pangloss_models.model_bases.labels import labels_for_model
from pangloss_models.model_registry import ModelRegistry

SNAPSHOT_VERSION = 1

# Not part of what is stored, or derived from other parts: a change of these is not a change
# of the data, and is not in the hash
NOT_DATA_KEYS = {
    "module",  # where the class is (for which app a change belongs to)
    "description",  # documentation
    "validators",  # checked when writing; see `check-data`
    "itemValidators",
    "dbField",  # only whether it is in `CreateDB`
    "computed",  # who writes it (`Computed()`): how it is stored is in its `storage`, as any field's
    "required",  # whether it has a default
    "default",  # the default the class declares: a value the generated models fill in, not one that is stored
    "concreteTypes",  # follows from the models that exist
    "incoming",  # follows from the fields of the other models
    "traits",  # the labels say it
    "semanticTraits",  # which of the traits mean something as a class: the labels are the same
    "subclasses",  # the fields a relation stands for: in its `storage`, as their edges
    "defaultReifiedType",  # what the interface offers first
    "bindings",  # a value given to the fields of what a relation holds when it is written (they are stored as given)
    "markers",  # what an embedded field's values are given when written (a sort day), shown by the interface
    "createDirectly",  # whether one can be made on its own, or only as part of another document
    "globalSearch",  # whether "search everything" finds it
    "companions",  # documents offered with a new entity, and written with it as documents of their own
    "labelTemplate",  # how a label is worked out when it is written (implementation_docs/label-templates.md): the label is stored as given
    "cites",  # the classes a citation may be of: checked when one is written
    "app",  # the app an index or constraint is for (which migration makes it)
}
# What a semantic space says of its contents (`export.export_space`): of the class, not stored on its nodes. Left out of
# a model only, not wherever the key is met (as `NOT_DATA_KEYS` are), since a `TypedDict` may have a field `degree`
SPACE_KEYS = {"veridical", "fit", "logical", "unary", "degree"}
# Of a model's field, and not stored: whose a space held through it is (`Attribution`, `export.export_attribution`).
# Left out of a field's entry only: a `TypedDict` may have a field `attribution`
FIELD_KEYS = {"attribution"}
# The ground of a head class (`export.export_ground`): of the class, not stored. Left out of a model only
HEAD_KEYS = {"ground"}
# Of a class, worked out from the markers of fields (`Searchable`, `export`'s `searchText`), which are not data. Left out
# of a model only
CLASS_KEYS = {"searchText"}


def field_storage(definition: FieldDefinition) -> dict[str, Any]:
    if isinstance(definition, AnnotatedValueFieldDefinition):
        return (
            {"kind": "map_property", "many": True}
            if definition.many
            else {"kind": "map_property"}
        )

    if isinstance(definition, EmbeddedFieldDefinition):
        return {
            "kind": "embedded_node",
            "edges": [[definition.field_name, f"{definition.field_name}_reverse"]],
        }

    if isinstance(definition, RelationFieldDefinition):
        edges = [[definition.field_name, definition.reverse_name]]
        for parent in sorted(
            definition.subclasses_parent_fields,
            key=lambda p: getattr(p, "field_name", str(p)),
        ):
            name = getattr(parent, "field_name", str(parent))
            reverse = None
            on_model = getattr(parent, "field_on_model", None)
            if on_model is not None:
                parent_field = on_model._meta.fields.relation_fields.get(name)
                reverse = parent_field.reverse_name if parent_field else None
            edges.append([name, reverse])
        return {"kind": "edge", "edges": edges}

    return {"kind": "property"}


def fulfils_of(model) -> list[dict[str, Any]]:
    """The classes a model fulfils (`Fulfils[...]`, also from a parent class), and which of their
    fields its own fields stand in for. (Nothing for most models, which then have no `fulfils`.)"""
    from pangloss_models.initialise_models.initialise_field_definitions import (
        get_fulfilled_types,
    )

    classes = get_fulfilled_types(model)
    stands_in: dict[str, dict[str, str]] = {cls.__name__: {} for cls in classes}
    for name, definition in model._meta.field_definitions.fields.items():
        for fulfilment in getattr(definition, "field_required_to_fulfil", ()):
            stands_in.setdefault(fulfilment.fulfils_class.__name__, {})[
                fulfilment.field_name
            ] = name
    return [
        {"class": cls, "fields": dict(sorted(fields.items()))}
        for cls, fields in sorted(stands_in.items())
    ]


def build_snapshot(structure: dict[str, Any] | None = None) -> dict[str, Any]:
    """The snapshot of the models that are registered (initialise them first).

    `structure` is what the database needs besides the models, as the database package says it
    (`indexes` and `constraints`: lists of `{"kind", "label", "properties", ...}`, each perhaps with
    the `app` whose migration is to make it); without it the snapshot has none."""
    exported = export_models()
    models = ModelRegistry.all_models()

    for name, entry in exported["models"].items():
        model = models[name]
        entry["labels"] = labels_for_model(model, model.__metatype__)
        entry["module"] = model.__module__
        definitions = model._meta.field_definitions.fields
        for field in entry["fields"]:
            field["storage"] = field_storage(definitions[field["name"]])
        fulfils = fulfils_of(model)
        if fulfils:
            entry["fulfils"] = fulfils

    snapshot = {"version": SNAPSHOT_VERSION, **exported}
    if structure:
        snapshot["indexes"] = copy.deepcopy(structure.get("indexes", []))
        snapshot["constraints"] = copy.deepcopy(structure.get("constraints", []))
    return snapshot


def data_view(snapshot: Any) -> Any:
    """The snapshot without what is not stored (documentation, validators, what is
    derived): what a hash and a comparison are of"""
    if isinstance(snapshot, dict):
        view = {
            key: data_view(value)
            for key, value in snapshot.items()
            if key not in NOT_DATA_KEYS
        }
        # (the order they were declared in is not stored)
        if isinstance(view.get("fields"), list):
            view["fields"] = sorted(view["fields"], key=lambda f: f["name"])
        if isinstance(view.get("labels"), list):
            view["labels"] = sorted(view["labels"])
        if "models" in view:  # (the snapshot as a whole)
            for model in view["models"].values():
                for field in model.get("fields", ()):
                    if field.get("kind") == "embedded" and "types" in field:
                        field["types"] = named_types(field["types"], view["models"])
                if model.get("kind") == "SemanticSpace":
                    for key in SPACE_KEYS:
                        model.pop(key, None)
                for key in HEAD_KEYS | CLASS_KEYS:
                    model.pop(key, None)
                for field in model.get("fields", ()):
                    for key in FIELD_KEYS:
                        field.pop(key, None)
            for key in ("indexes", "constraints"):
                view[key] = sorted(
                    view.get(key, []), key=lambda e: json.dumps(e, sort_keys=True)
                )
        if isinstance(view.get("members"), list) and all(
            isinstance(m, dict) and "name" in m for m in view["members"]
        ):
            view["members"] = sorted(view["members"], key=lambda m: m["name"])
        return view
    if isinstance(snapshot, list):
        return [data_view(item) for item in snapshot]
    return copy.deepcopy(snapshot)


def named_types(types: list[str], models: dict[str, Any]) -> list[str]:
    """Of the classes an embedded field can hold, those that are not a subclass of another among them: what the field
    names. A subclass that another app declares (`JulianExactDate` of `ExactDate`) is held by the fields that name its
    parent without their being changed, and nothing is stored for it, so it is no change of those fields: which classes
    exist is in the snapshot as models of their own"""
    present = set(types)
    return [
        name
        for name in types
        if not any(
            parent != name and parent in present
            for parent in models.get(name, {}).get("labels", ())
        )
    ]


def snapshot_hash(snapshot: dict[str, Any]) -> str:
    """A hash of what is stored, the same for models that are stored the same"""
    canonical = json.dumps(data_view(snapshot), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()
