"""Models built once for the tests that share them.

Every test starts from an empty `ModelRegistry` (each package's autouse fixture calls `ModelRegistry._reset()`), and
most then declare and `initialise()` the models they need. Many tests of a module build the same models (one of
`pangloss_testing.similar_models.declare`'s worlds takes about three seconds), and the tests that make an
application build them a second time, in `create_app()`. Measured on 2026-12-03, two thirds of the time of the
packages' tests was spent in `initialise()`, four fifths of it on models already built that way.

A test marked `kept_models` is not given an empty registry: it asks for its models with `kept(build, ...)`, which
builds them only when the registry is not still what the last `kept` left (the same classes, initialised for the
same settings, with nothing declared, reset or initialised since); and an `initialise()` of those models, unchanged,
is not done again during the test. So a module of tests that share one world builds it once, on its worker.

A module may be marked as a whole (`pytestmark = pytest.mark.kept_models`). A marked test must not change the models
it is given, nor what they were built from (`build`'s arguments are its key; the settings object is compared, not
what is in it: a setting monkeypatched on it is not seen, and an `initialise()` after it is still not done). A marked test
that does not call `kept` is given whatever models the last one left: that is an error if it declares, resets or
initialises models itself (it fails, and the registry is emptied), and harmless if it uses none.

`registry_for(request)` is the reset of each package's fixture; `group_kept(items)` keeps the tests of a marked
module on one worker (`--dist=loadgroup`), where they are not already in a group."""

from __future__ import annotations

import typing
from collections.abc import Callable, Generator
from dataclasses import dataclass

import pangloss_core.settings as core_settings
import pangloss_models
import pytest
from pangloss_models import ModelRegistry

MARK = "kept_models"


@dataclass
class _Kept:
    key: tuple
    result: typing.Any
    settings: typing.Any
    registry: list
    models: tuple
    made: tuple


_kept: _Kept | None = None
_asked = False


def _settings() -> typing.Any:
    return core_settings.__dict__.get("SETTINGS")


def _made(models: tuple) -> tuple:
    """What initialising put on the classes (their generated models, ...): a new `initialise()` replaces them"""
    return tuple(tuple(vars(model).items()) for model in models)


def _still(kept: _Kept) -> bool:
    """The registry is as `kept` left it: no reset (which makes a new list), nothing declared, the same settings, not
    initialised again"""
    if not (
        ModelRegistry._models is kept.registry
        and tuple(ModelRegistry._models) == kept.models
        and _settings() is kept.settings
    ):
        return False
    return _same(_made(kept.models), kept.made)


def _same(made: tuple, then: tuple) -> bool:
    """Two of `_made`: the same names, holding the same objects"""
    return len(made) == len(then) and all(
        len(now) == len(was)
        and all(a == c and b is d for (a, b), (c, d) in zip(now, was, strict=True))
        for now, was in zip(made, then, strict=True)
    )


def kept[T](build: Callable[..., T], *args: typing.Any, **kwargs: typing.Any) -> T:
    """`build(*args, **kwargs)` from an empty registry (it declares the models and initialises them), or what it gave
    last time if nothing has changed the registry since. Only in a test marked `kept_models`"""
    global _kept, _asked
    _asked = True
    key = (build, args, tuple(sorted(kwargs.items())))
    if _kept is not None and _kept.key == key and _still(_kept):
        return _kept.result
    _kept = None
    ModelRegistry._reset()
    result = build(*args, **kwargs)
    _kept = _Kept(
        key=key,
        result=result,
        settings=_settings(),
        registry=ModelRegistry._models,
        models=tuple(ModelRegistry._models),
        made=_made(tuple(ModelRegistry._models)),
    )
    return result


def _skipping_repeats(original: Callable[..., None]) -> Callable[..., None]:
    """`ModelRegistry.finalise`, doing nothing when what it would initialise is the kept models, unchanged"""

    def finalise(cls, *args: typing.Any, **kwargs: typing.Any) -> None:
        global _kept
        if _kept is not None and _still(_kept):
            return None
        # (initialised again, the models are no longer those that were kept)
        _kept = None
        return original(cls, *args, **kwargs)

    return finalise


def registry_for(
    request: pytest.FixtureRequest, *, after: bool = True
) -> Generator[None]:
    """The registry of a test: emptied before it (and after, with `after`), unless it is marked `kept_models`"""
    global _kept, _asked
    if request.node.get_closest_marker(MARK) is None:
        _kept = None
        ModelRegistry._reset()
        yield
        # (a `kept` of an unmarked test is not kept for the next)
        _kept = None
        if after:
            ModelRegistry._reset()
        return

    _asked = False
    registry, models = ModelRegistry._models, tuple(ModelRegistry._models)
    made = _made(models)
    # (`pangloss_models.initialise` is `ModelRegistry.finalise` as it was when the package was imported: both)
    original = ModelRegistry.finalise.__func__
    original_initialise = pangloss_models.initialise
    setattr(ModelRegistry, "finalise", classmethod(_skipping_repeats(original)))  # noqa: B010 (a classmethod in place of one: ty refuses the assignment)
    pangloss_models.initialise = ModelRegistry.finalise
    try:
        yield
    finally:
        setattr(ModelRegistry, "finalise", classmethod(original))  # noqa: B010 (a classmethod in place of one: ty refuses the assignment)
        pangloss_models.initialise = original_initialise
    if not _asked and not (
        ModelRegistry._models is registry
        and tuple(ModelRegistry._models) == models
        and _same(_made(models), made)
    ):
        _kept = None
        ModelRegistry._reset()
        pytest.fail(
            f"{request.node.nodeid} is marked {MARK} but made models of its own without asking `kept` for them",
            pytrace=False,
        )


def group_kept(items: list[pytest.Item]) -> None:
    """Puts the tests of each module marked `kept_models` in a group of their own (for `--dist=loadgroup`), so that
    they share their models on one worker; a test already in a group (a database's) is left in it"""
    for item in items:
        if item.get_closest_marker(MARK) is None or item.get_closest_marker(
            "xdist_group"
        ):
            continue
        item.add_marker(pytest.mark.xdist_group(f"kept:{item.nodeid.split('::')[0]}"))
