"""An option a class's meta does not have is refused, by the same words for every meta class.

`Entity.Meta(bogus=True)`, `InterfaceMeta(colur="rose")` and every other meta object of the core or of an app raise a
`PanglossMetaError` that names the class being declared, the meta class and the option, with the nearest known option
if there is one, and the new name of an option that was renamed (`RENAMED`). A misspelt option would otherwise do
nothing and say nothing.

The meta classes of `pangloss_models.meta_kit` (`Entity.Meta`, `Document.Meta`, ...) are pydantic models: their base,
`BaseMeta`, forbids extra keys and asks `refuse_unknown_options` first. Every other meta class, a frozen dataclass (a
meta slot's class, `Collapse`, `Ground`), is built on `MetaOptions`, which asks it before the dataclass's `__init__`.

A meta object is made in the body of the class it is for, before that class exists: the class's name is taken from
the frame that called the meta class (`declaring_class`), and is left out where it was made anywhere else.
"""

import dataclasses
import inspect
import sys
from collections.abc import Iterable
from difflib import get_close_matches
from functools import cache
from typing import Any, Self

from pangloss_models.exceptions import PanglossMetaError, did_you_mean

# An option's old name and its new one. The old name is refused as any unknown option is, and the refusal says the
# new name (only to a meta class that has the new one)
RENAMED: dict[str, str] = {
    "create_inline": "create_on_reference",
}

# (frames of these modules are the machinery between the meta class and the code that called it)
_MACHINERY = ("pydantic", "pydantic_core", "dataclasses", "pangloss_models.meta_kit")


def declaring_class(depth: int = 2) -> str | None:
    """The name of the class whose body made the meta object (`Person` for `_meta = Entity.Meta(...)` in `class
    Person`), or `None` where it was made in a function or at the top of a module. The first frame from `depth` up
    that is not pydantic's, a dataclass's or this module's is the one that called the meta class"""
    frame = sys._getframe(depth)
    while frame is not None:
        module = frame.f_globals.get("__name__", "")
        if module != __name__ and not any(
            module == name or module.startswith(name + ".") for name in _MACHINERY
        ):
            break
        frame = frame.f_back
    if frame is None:
        return None
    names = frame.f_locals
    qualname = names.get("__qualname__")
    if (
        isinstance(qualname, str)
        and "__module__" in names
        and frame.f_code.co_name == qualname.rsplit(".", 1)[-1]
    ):
        return qualname.rsplit(".", 1)[-1]
    return None


def refuse_unknown_options(
    meta_class: type, given: Iterable[str], known: Iterable[str]
) -> None:
    """Raises `PanglossMetaError` if any of `given` is not one of `known`, the options of `meta_class`"""
    known = set(known)
    unknown = [name for name in given if name not in known]
    if not unknown:
        return
    model = declaring_class()
    where = f" (in the class {model})" if model else ""
    sentences = []
    options: dict[str, tuple[str, ...]] = {}
    for name in unknown:
        renamed = RENAMED.get(name)
        if renamed is not None and renamed in known:
            hint = f" It is now {renamed!r}."
            options[name] = (renamed,)
        else:
            hint = did_you_mean(name, sorted(known))
            options[name] = tuple(
                get_close_matches(name, sorted(known), n=3, cutoff=0.6)
            )
        sentences.append(f"{meta_class.__name__} has no option {name!r}{where}.{hint}")
    raise PanglossMetaError(" ".join(sentences), options=options)


@cache
def _init_options(meta_class: type) -> frozenset[str]:
    """The keyword arguments the class takes: a dataclass's fields that are in its `__init__` (a pydantic dataclass's
    `__init__` takes anything, and validates), else what its `__init__` takes"""
    if dataclasses.is_dataclass(meta_class):
        # (`fields` leaves out an `InitVar`, which `__init__` takes)
        return frozenset(
            field.name for field in dataclasses.fields(meta_class) if field.init
        ) | frozenset(
            name
            for name, field in meta_class.__dataclass_fields__.items()
            if isinstance(field.type, dataclasses.InitVar)
        )
    parameters = inspect.signature(meta_class.__init__).parameters
    return frozenset(
        name
        for name, parameter in parameters.items()
        if name != "self"
        and parameter.kind
        in (inspect.Parameter.POSITIONAL_OR_KEYWORD, inspect.Parameter.KEYWORD_ONLY)
    )


class MetaOptions:
    """The base of a meta class that is not a `BaseMeta` (a frozen dataclass): an option it does not have is refused
    with a `PanglossMetaError`, as for every meta class (`refuse_unknown_options`)

        @dataclass(frozen=True)
        class VectorsMeta(MetaOptions):
            include: bool = True
    """

    __slots__ = ()

    def __new__(cls, *args: Any, **options: Any) -> Self:
        if options:
            refuse_unknown_options(cls, options, _init_options(cls))
        return super().__new__(cls)
