"""Meta slots: settings that an optional package keeps on a model class, next to `_meta`.

    register_meta_slot("_interface_meta", InterfaceMeta)

    class Person(Entity):
        _interface_meta = InterfaceMeta(card="PersonCard")

`Person._interface_meta` is then the object. A subclass that sets none has its parent's, one that sets its own
replaces it, and a class with none anywhere has `None`. Which classes set a slot *themselves* is kept too
(`declared_slots`), for a slot where only the class that says it counts and not the ones that inherit it.

Pydantic turns an unannotated `_name = value` into a private attribute and removes it from the class, so the
value is taken from `__private_attributes__` and put back as a plain class attribute. A slot written with its type,
`_interface_meta: ClassVar[InterfaceMeta] = InterfaceMeta(...)`, is no private attribute but a class variable, and is
taken from the class's own `__dict__` (see implementation_docs/meta-slots.md).
"""

from typing import TYPE_CHECKING, Any

from pangloss_models.exceptions import PanglossMetaError

if TYPE_CHECKING:
    from pangloss_models.model_bases.base_models import _DeclaredClass

_slots: dict[str, type] = {}

OWN = "__own_meta_slots__"
# (the slots set on a class from a parent's value, by `apply_meta_slot`: they are in the class's `__dict__` as a class
# variable of its own would be, and must not be taken for one when the slot is applied again)
INHERITED = "__inherited_meta_slots__"


def register_meta_slot(name: str, meta_class: type, plain_name: bool = False) -> None:
    """Say that `name` on a model class holds an instance of `meta_class`. Applies the slot to the models that
    were declared already, so the order of imports does not matter.

    A slot's name ends in `_meta`, as the settings of a class do. `plain_name` is for a slot that is not settings but
    a declaration that reads as one (`_derives = [DerivesEdge(...)]`, of `pangloss-derived`): any name with one leading
    underscore."""
    if not (
        name.startswith("_")
        and name.isidentifier()
        and not name.startswith("__")
        and name != "_meta"
        and (name.endswith("_meta") or plain_name)
    ):
        raise PanglossMetaError(
            f"{name!r} cannot be a meta slot: it must start with an underscore and end with '_meta' "
            "(and not be '_meta' itself)"
        )
    taken = _slots.get(name)
    if taken is not None and taken is not meta_class:
        raise PanglossMetaError(
            f"The meta slot {name!r} is already used for {taken.__module__}.{taken.__qualname__}"
        )
    _slots[name] = meta_class

    from pangloss_models.model_registry import ModelRegistry

    for model in list(ModelRegistry._models):
        apply_meta_slot(model, name, meta_class)


def meta_slots() -> dict[str, type]:
    return dict(_slots)


def declared_slots(cls: type) -> frozenset[str]:
    """The slots the class sets in its own body (not those it inherits)"""
    return cls.__dict__.get(OWN, frozenset())


def _own_class_var(cls: type, name: str) -> tuple[bool, Any]:
    """(whether the class declares the slot as a class variable in its own body, `_x_meta: ClassVar[X] = X()`, its
    value). Pydantic leaves a class variable in the class's `__dict__`, where `apply_meta_slot` also puts the value
    a class inherits: that one is not the class's own"""
    if name not in getattr(cls, "__class_vars__", ()) or name not in cls.__dict__:
        return False, None
    if name in cls.__dict__.get(INHERITED, ()):
        return False, None
    return True, cls.__dict__[name]


def _own_value(cls: type, name: str) -> tuple[bool, Any]:
    """(whether the class set the slot itself, its value). A private attribute that is the one of a parent
    is inherited."""
    own, value = _own_class_var(cls, name)
    if own:
        return True, value
    private = getattr(cls, "__private_attributes__", {}).get(name)
    if private is None:
        return False, None
    for base in cls.__bases__:
        if getattr(base, "__private_attributes__", {}).get(name) is private:
            return False, None
    return True, private.default


def _inherited_value(cls: type, name: str) -> Any:
    # (every class has the slot, None where nothing is set: with two parents, one that has none must not hide
    # the other's, as `class Book(PhysicalObject, ZoteroBacked)` would lose `ZoteroBacked`'s)
    for parent in cls.__mro__[1:]:
        if parent.__dict__.get(name) is not None:
            return parent.__dict__[name]
    return None


def apply_meta_slot(cls: type, name: str, meta_class: type) -> None:
    own, value = _own_value(cls, name)
    if own:
        if not isinstance(value, meta_class):
            raise PanglossMetaError(
                f"{cls.__name__}.{name} must be a {meta_class.__qualname__}, not {value!r}"
            )
    else:
        value = _inherited_value(cls, name)
    setattr(cls, name, value)
    inherited = cls.__dict__.get(INHERITED, frozenset())
    if own:
        setattr(cls, OWN, declared_slots(cls) | {name})
        if name in inherited:
            setattr(cls, INHERITED, inherited - {name})
    else:
        setattr(cls, INHERITED, inherited | {name})
        if OWN not in cls.__dict__:
            setattr(cls, OWN, frozenset())


def apply_meta_slots(cls: type[_DeclaredClass]) -> None:
    """Set every registered slot on a class that has just been declared"""
    if OWN not in cls.__dict__:
        setattr(cls, OWN, frozenset())
    for name, meta_class in _slots.items():
        apply_meta_slot(cls, name, meta_class)


def _shaped_like_a_slot(name: str) -> bool:
    return (
        name.startswith("_")
        and not name.startswith("__")
        and name.endswith("_meta")
        and name != "_meta"
    )


def unregistered_slots(cls: type) -> dict[str, Any]:
    """The names shaped like a meta slot (`_something_meta = ...`, or `_something_meta: ClassVar[X] = ...`) that the
    class sets in its own body and that no slot is registered for, with their values. Nothing reads them: pydantic
    keeps each as a private attribute, or a class variable"""
    found: dict[str, Any] = {}
    names = [
        *getattr(cls, "__private_attributes__", {}),
        *getattr(cls, "__class_vars__", ()),
    ]
    for name in dict.fromkeys(names):
        if not _shaped_like_a_slot(name) or name in _slots:
            continue
        own, value = _own_value(cls, name)
        if own:
            found[name] = value
    return found


def nearest_slots(name: str, value: Any) -> list[str]:
    """The registered slots that `name`, which is not one, was most likely meant to be: first the slot whose class
    the value is an instance of (`_vectrs_meta = VectorsMeta()` is `_vectors_meta`), then the nearest in spelling"""
    from difflib import get_close_matches

    def stem(slot: str) -> str:
        # (compared without the `_` and `_meta` that every slot has, which would make them all alike)
        return slot.removeprefix("_").removesuffix("_meta")

    by_class = [
        slot
        for slot, meta_class in _slots.items()
        if type(value) is meta_class and meta_class.__module__ != "builtins"
    ]
    stems = {stem(slot): slot for slot in _slots}
    by_name = [
        stems[close]
        for close in get_close_matches(stem(name), list(stems), n=3, cutoff=0.6)
    ]
    return list(dict.fromkeys([*by_class, *by_name]))


def warn_of_unregistered_slots(models: list[type]) -> None:
    """(At the end of `initialise()`, when the installed apps have been imported and have registered their slots) a
    class that sets `_something_meta` that no slot is registered for is told of it, once, at the class that sets it: a
    misspelt slot, or a package's setting whose package is not installed or not imported, is otherwise read by
    nothing, without a word"""
    import warnings

    from pangloss_models.exceptions import PanglossModelWarning

    for model in models:
        for name, value in unregistered_slots(model).items():
            nearest = nearest_slots(name, value)
            meant = (
                " Did you mean " + " or ".join(f"'{slot}'" for slot in nearest) + "?"
                if nearest
                else ""
            )
            of_class = type(value)
            what = (
                f" (it is a {of_class.__module__}.{of_class.__qualname__})"
                if of_class.__module__ != "builtins"
                else ""
            )
            warnings.warn(
                PanglossModelWarning(
                    f"{model.__name__}.{name} is shaped like a meta slot, but no slot of that name is "
                    f"registered, so nothing reads it{what}.{meant} If it is the setting of an app, the app may "
                    "not be installed (INSTALLED_APPS) or not imported before initialise()",
                    model=model,
                    member=name,
                    fix="meta_slot_name" if nearest else None,
                ),
                stacklevel=2,
            )
