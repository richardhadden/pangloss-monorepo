"""Every meta class, of the core and of every package in the workspace, refuses an option it does not have, naming
the class being declared, the meta class and the option (`pangloss_models.meta_options`).

The meta classes are found, not listed: a process of its own imports every module of every package under `packages/`
and gives the subclasses of the two bases, `BaseMeta` (`Entity.Meta` and the other `Meta`s of the core) and
`MetaOptions` (a meta slot's class, `Collapse`, `Ground`, ...), and the class of every meta slot registered. Only those
modules are imported here. A new meta class is tested without a change to this file; a meta slot whose class is on
neither base fails it. No database."""

import importlib
import json
import subprocess
import sys
from pathlib import Path

import pytest
from pangloss_models.exceptions import PanglossMetaError

PACKAGES = Path(__file__).resolve().parents[2]

# (run in a process of its own: importing every module declares classes, registers slots and the like, which this
# process should not have)
FIND = r"""
import importlib, json, pathlib, pkgutil, sys

packages = pathlib.Path(sys.argv[1])
for init in sorted(packages.glob("*/src/*/__init__.py")):
    package = importlib.import_module(init.parent.name)
    for module in pkgutil.walk_packages(package.__path__, package.__name__ + "."):
        if module.name.rsplit(".", 1)[-1] == "__main__":
            continue
        importlib.import_module(module.name)

from pangloss_models.meta_kit import BaseMeta
from pangloss_models.meta_options import MetaOptions
from pangloss_models.meta_slots import meta_slots

def below(cls):
    for sub in cls.__subclasses__():
        yield sub
        yield from below(sub)

found = sorted({
    (cls.__module__, cls.__qualname__)
    for base in (BaseMeta, MetaOptions)
    for cls in below(base)
    # (a parametrisation of a generic meta class, `TraitMeta[Trait]`, is the class it parametrises)
    if "[" not in cls.__qualname__ and "<locals>" not in cls.__qualname__
})
# (a slot that is not settings but a declaration, `_derives = [DerivesEdge(...)]`, holds a builtin)
off_base = sorted(
    f"{name}: {cls.__module__}.{cls.__qualname__}"
    for name, cls in meta_slots().items()
    if cls.__module__ != "builtins" and not issubclass(cls, (BaseMeta, MetaOptions))
)
print(json.dumps({"found": found, "off_base": off_base}))
"""


def _find() -> dict:
    done = subprocess.run(
        [sys.executable, "-c", FIND, str(PACKAGES)],
        capture_output=True,
        text=True,
        check=True,
        cwd=PACKAGES,
    )
    return json.loads(done.stdout.strip().splitlines()[-1])


FOUND = _find()


def _meta_class(module: str, qualname: str) -> type:
    found = importlib.import_module(module)
    for part in qualname.split("."):
        found = getattr(found, part)
    assert isinstance(found, type)
    return found


def test_the_meta_classes_are_found():
    names = {qualname for _, qualname in FOUND["found"]}
    # (one of each base, of the core and of an app, so that an empty search does not pass)
    assert {"EntityMeta", "DocumentMeta", "InterfaceMeta", "VectorsMeta"} <= names


def test_every_meta_slot_refuses_what_it_does_not_have():
    assert FOUND["off_base"] == [], (
        "the class of a meta slot is built on `pangloss_models.meta_options.MetaOptions` (or is a `BaseMeta`), so that "
        "an option it does not have is refused"
    )


@pytest.mark.parametrize(
    ("module", "qualname"),
    [tuple(found) for found in FOUND["found"]],
    ids=[qualname for _, qualname in FOUND["found"]],
)
def test_an_unknown_option_is_refused_naming_the_class_and_the_option(module, qualname):
    meta_class = _meta_class(module, qualname)

    with pytest.raises(PanglossMetaError) as refused:

        class Declared:
            _meta = meta_class(not_an_option_of_any_meta=True)

    message = str(refused.value)
    assert f"{meta_class.__name__} has no option 'not_an_option_of_any_meta'" in message
    assert "(in the class Declared)" in message
