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
from collections.abc import Iterator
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

# Every key the snapshot can have, at each place in it, and whether it is data: `None` for what is stored (and is
# compared by `diff`, which finds a change of it that `state.replay` makes again), else why it is not. What is not data is
# left out of `data_view`, so a change of it is no change of the data, makes no migration and is not in the hash. A key
# is looked up at its place only, never wherever it is met: a `TypedDict`'s field may be called `description` or
# `default`, and a type is compared whole. A key at a place it is not listed for is kept, as data (so a key the export
# gains is seen as a difference, and `differences` names it), and `unclassified` lists it: the tests
# (`test_migration_snapshot_keys.py`) fail until it is put here. (`pangloss_interface.meta.export_definitions` adds keys
# of its own to `export_models()`, which a snapshot does not have: `extras`, `interfaceMeta`, `readOnly`, ...)
#
# The places: `snapshot` (the whole), `model` (an entry of `models`), `field` (of a model's `fields`), `option` (what a
# relation can be to, also inside a parameter), `parameter` (a wrapper option's `params`, by type variable),
# `fulfilment` (an entry of a model's `fulfils`), `enum`, `member` (of an enum), `structure` (an index or a
# constraint). A key not walked into (a field's `type`, `storage`, a model's `labels`) is compared whole.
KEYS: dict[str, dict[str, str | None]] = {
    "snapshot": {
        "version": "the version of the snapshot's own format",
        "models": None,
        "enums": None,
        "indexes": None,
        "constraints": None,
    },
    "model": {
        "name": None,  # (what it is matched by: the key it is under in `models`)
        "kind": None,
        "abstract": None,
        "parent": None,
        "typeParameters": None,
        "createWithId": None,
        "acceptUrlAsId": None,
        "requireLabel": None,
        "useInSemanticSpaceLabel": None,
        "labels": None,
        "fields": None,
        "fulfils": None,
        "module": "where the class is (for which app a change belongs to)",
        "description": "documentation",
        "concreteTypes": "follows from the models that exist",
        "incoming": "follows from the fields of the other models",
        "traits": "the labels say it",
        "semanticTraits": "which of the traits mean something as a class: the labels are the same",
        "createDirectly": "whether one can be made on its own, or only as part of another document",
        "writtenByPeople": "whether people write its items (`hooks.not_written_by_people`): what the API and the "
        "interface offer, not what is stored",
        "globalSearch": 'whether "search everything" finds it',
        "companions": "documents offered with a new entity, and written with it as documents of their own",
        "labelTemplate": "how a label is worked out when it is written: the label is stored as given",
        "citedWith": "which of a head's fields are part of what is cited when one of its parts is: read when a "
        "citation is written or checked, no node's shape",
        "searchText": "worked out from the markers of fields (`Searchable`), which are not data",
        "ground": "what a head class says of what it holds outside any space: of the class, not stored",
        # (what a semantic space says of its contents, `export.export_space`: of the class, not stored on its nodes)
        "veridical": "what a semantic space says of its contents: of the class",
        "fit": "what a semantic space says of its contents: of the class",
        "logical": "what a semantic space says of its contents: of the class",
        "unary": "what a semantic space says of its contents: of the class",
        "degree": "what a semantic space says of its contents: of the class",
    },
    "field": {
        "name": None,  # (what it is matched by)
        "key": "its name in JSON: follows from the name",
        "kind": None,
        "nullable": None,
        "storage": None,
        "type": None,
        "item": None,
        "model": None,
        "valueType": None,
        "many": None,
        "types": None,
        "reverseName": None,
        "options": None,
        "typeVar": "which type parameter of its class it is: what is stored is the values of the class's uses, whose "
        "parameters are compared where it is used",
        "description": "documentation",
        "dbField": "only whether it is in `CreateDB`",
        "computed": "who writes it (`Computed()`): how it is stored is in its `storage`, as any field's",
        "required": "whether it has a default",
        "default": "the default the class declares: a value the generated models fill in, not one that is stored",
        "validators": "checked when writing; see `check-data`",
        "itemValidators": "checked when writing; see `check-data`",
        "markers": "what the server or the interface does with the value (`Searchable`, `SortDefault`, `KeepOnMerge`)",
        "subclasses": "the fields a relation stands for: in its `storage`, as their edges",
        "defaultReifiedType": "what the interface offers first",
        "bindings": "a value given to the fields of what a relation holds when it is written (they are stored as given)",
        "attribution": "whose a space held through it is (`Attribution`): of the class, not stored",
    },
    "option": {
        "kind": None,
        "type": None,
        "name": None,  # (a type variable's)
        "edgeModel": None,
        "params": None,
        "standsInFor": "the entities a stand-in document is given in place of: checked when one is written",
        "cites": "the classes a citation may be of: checked when one is written",
        "protects": "whether a citation protects what it cites: follows from its class (`PGUnprotectedCitation`), "
        "which `type` says",
    },
    "parameter": {
        "options": None,
        "typeVar": "the name it is under in `params`",
    },
    "fulfilment": {"class": None, "fields": None},
    "enum": {"name": None, "members": None},
    "member": {"name": None, "value": None},
    "structure": {
        "app": "the app an index or constraint is for (which migration makes it)",
        # (the rest of an index or constraint is what it is, compared whole: `state.same_structure`)
        "kind": None,
        "label": None,
        "properties": None,
        "name": None,
        "dimension": None,
        "metric": None,
        "capacity": None,
        "quantization": None,
    },
}
# Every key that is not data, wherever it is (for a reader: `data_view` goes by `KEYS`, at each place)
NOT_DATA_KEYS = {
    key for keys in KEYS.values() for key, why in keys.items() if why is not None
}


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
    """The snapshot without what is not stored (documentation, validators, what is derived: `KEYS`), in an order of
    its own (the order things were declared in is not stored): what a hash and a comparison are of"""
    view = _kept(snapshot, "snapshot")
    models = {
        name: _model_view(model) for name, model in view.get("models", {}).items()
    }
    for model in models.values():
        for entry in model.get("fields", ()):
            if entry.get("kind") == "embedded" and "types" in entry:
                entry["types"] = named_types(entry["types"], models)
    view["models"] = models
    view["enums"] = {
        name: _enum_view(enum) for name, enum in view.get("enums", {}).items()
    }
    for key in ("indexes", "constraints"):
        view[key] = sorted(
            (_kept(entry, "structure") for entry in view.get(key) or []),
            key=lambda e: json.dumps(e, sort_keys=True),
        )
    return view


def _kept(entry: Any, place: str) -> Any:
    """A copy of an entry of a place, without its keys that are not data"""
    if not isinstance(entry, dict):
        return copy.deepcopy(entry)
    keys = KEYS[place]
    return {
        key: copy.deepcopy(value)
        for key, value in entry.items()
        if key not in keys or keys[key] is None
    }


def _model_view(model: dict) -> dict:
    view = _kept(model, "model")
    if isinstance(view.get("fields"), list):
        view["fields"] = sorted(
            (_field_view(entry) for entry in view["fields"]), key=lambda f: f["name"]
        )
    if isinstance(view.get("labels"), list):
        view["labels"] = sorted(view["labels"])
    if isinstance(view.get("fulfils"), list):
        view["fulfils"] = [_kept(entry, "fulfilment") for entry in view["fulfils"]]
    return view


def _field_view(entry: dict) -> dict:
    view = _kept(entry, "field")
    if isinstance(view.get("options"), list):
        view["options"] = [_option_view(option) for option in view["options"]]
    return view


def _option_view(option: dict) -> dict:
    view = _kept(option, "option")
    if isinstance(view.get("params"), dict):
        view["params"] = {
            name: _parameter_view(parameter)
            for name, parameter in view["params"].items()
        }
    return view


def _parameter_view(parameter: dict) -> dict:
    view = _kept(parameter, "parameter")
    if isinstance(view.get("options"), list):
        view["options"] = [_option_view(option) for option in view["options"]]
    return view


def _enum_view(enum: dict) -> dict:
    view = _kept(enum, "enum")
    if isinstance(view.get("members"), list):
        view["members"] = sorted(
            (_kept(member, "member") for member in view["members"]),
            key=lambda m: str(m.get("name") if isinstance(m, dict) else m),
        )
    return view


def places(snapshot: dict) -> Iterator[tuple[str, str, dict]]:
    """Each entry of the snapshot with its place (of `KEYS`) and where it is, for a person: `("field", "Person.born",
    {...})`"""
    yield "snapshot", "the snapshot", snapshot
    for name, model in (snapshot.get("models") or {}).items():
        yield "model", name, model
        for entry in model.get("fields") or []:
            where = f"{name}.{entry.get('name')}"
            yield "field", where, entry
            for option in entry.get("options") or []:
                yield from _option_places(option, where)
        for fulfilment in model.get("fulfils") or []:
            yield "fulfilment", f"{name} (fulfils)", fulfilment
    for name, enum in (snapshot.get("enums") or {}).items():
        yield "enum", name, enum
        for member in enum.get("members") or []:
            yield "member", f"{name}.{member.get('name')}", member
    for key in ("indexes", "constraints"):
        for entry in snapshot.get(key) or []:
            yield "structure", key, entry


def _option_places(option: dict, where: str) -> Iterator[tuple[str, str, dict]]:
    here = f"{where} ({option.get('kind')} {option.get('type') or option.get('name')})"
    yield "option", here, option
    for name, parameter in (option.get("params") or {}).items():
        yield "parameter", f"{here}[{name}]", parameter
        for inner in parameter.get("options") or []:
            yield from _option_places(inner, f"{here}[{name}]")


def unclassified(snapshot: dict) -> list[tuple[str, str, str]]:
    """The keys of a snapshot (as `build_snapshot` makes it) that `KEYS` does not say are data or not: `(place, key,
    where)`, each place and key once"""
    found: dict[tuple[str, str], str] = {}
    for place, where, entry in places(snapshot):
        for key in entry:
            if key not in KEYS[place]:
                found.setdefault((place, key), where)
    return [(place, key, where) for (place, key), where in sorted(found.items())]


def differences(old: dict, new: dict, most: int = 10) -> list[str]:
    """What differs between two snapshots, as sentences that name the model, field, enum or index and the key: for a
    person told that the models are not what the migrations come to. `old` is what the migrations come to, `new` the
    models. At most `most`, and a last line saying how many more"""
    old, new = data_view(old), data_view(new)
    found: list[str] = []

    def shown(value: Any) -> str:
        text = json.dumps(value, sort_keys=True, default=str)
        return text if len(text) <= 80 else text[:77] + "..."

    def compare(a: Any, b: Any, where: str) -> None:
        if a == b:
            return
        if isinstance(a, dict) and isinstance(b, dict):
            for key in sorted(set(a) | set(b)):
                if key not in b:
                    found.append(
                        f"{where}: '{key}' is {shown(a[key])} in the migrations, and not in the models"
                    )
                elif key not in a:
                    found.append(
                        f"{where}: '{key}' is {shown(b[key])} in the models, and not in the migrations"
                    )
                else:
                    compare(a[key], b[key], f"{where}, '{key}'")
            return
        found.append(f"{where}: {shown(a)} in the migrations, {shown(b)} in the models")

    def by_name(entries: list) -> dict[str, Any]:
        return {
            str(e.get("name")) if isinstance(e, dict) else str(e): e for e in entries
        }

    for name in sorted(set(old["models"]) | set(new["models"])):
        a, b = old["models"].get(name), new["models"].get(name)
        if a is None:
            found.append(
                f"The model {name} is in the models, and not in the migrations"
            )
        elif b is None:
            found.append(
                f"The model {name} is in the migrations, and not in the models"
            )
        elif a != b:
            fields_a, fields_b = (
                by_name(a.get("fields", [])),
                by_name(b.get("fields", [])),
            )
            rest_a = {k: v for k, v in a.items() if k != "fields"}
            rest_b = {k: v for k, v in b.items() if k != "fields"}
            compare(rest_a, rest_b, f"The model {name}")
            for field in sorted(set(fields_a) | set(fields_b)):
                if field not in fields_b:
                    found.append(
                        f"The field {name}.{field} is in the migrations, and not in the models"
                    )
                elif field not in fields_a:
                    found.append(
                        f"The field {name}.{field} is in the models, and not in the migrations"
                    )
                else:
                    compare(
                        fields_a[field], fields_b[field], f"The field {name}.{field}"
                    )
    for name in sorted(set(old["enums"]) | set(new["enums"])):
        compare(old["enums"].get(name), new["enums"].get(name), f"The enum {name}")
    for key in ("indexes", "constraints"):
        for entry in old.get(key, []):
            if entry not in new.get(key, []):
                found.append(
                    f"{key}: {shown(entry)} is in the migrations, and not in the models"
                )
        for entry in new.get(key, []):
            if entry not in old.get(key, []):
                found.append(
                    f"{key}: {shown(entry)} is in the models, and not in the migrations"
                )
    rest = {
        k: v
        for k, v in old.items()
        if k not in ("models", "enums", "indexes", "constraints")
    }
    compare(
        rest,
        {
            k: v
            for k, v in new.items()
            if k not in ("models", "enums", "indexes", "constraints")
        },
        "The snapshot",
    )
    if len(found) > most:
        found = [*found[:most], f"and {len(found) - most} more"]
    return found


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
