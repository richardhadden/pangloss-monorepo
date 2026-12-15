"""The type stubs of the models that Pangloss's own packages declare (`pangloss_dates/models.pyi`, ...).

    uv run python -m pangloss_testing.framework_stubs            # write them
    uv run python -m pangloss_testing.framework_stubs --check    # fail if one is not what would be written

A project's stubs (`pangloss make-stubs`, and those of its SDK) name the classes made for these models
(`pangloss_dates.models.ExactDate.Create`), which a type checker cannot see without a stub of the package's module:
it then refuses every field that holds a date. So the packages ship stubs of their model modules, made here as a
project's are, from the models of the packages alone (no project: a class has no more than the package gives it, but
for the `Template` of `pangloss-derived`, which a project makes for the classes its derived documents reach: here,
for each class one could, `give_templates`).
`run_tests.sh` runs the check; write them again after changing a model of a package.
"""

import importlib
import sys
from pathlib import Path

# The modules of the packages that declare models (a new one goes here)
MODULES = (
    "pangloss_dates.models",
    "pangloss_dates.julian.models",
    "pangloss_dates.gregorian.models",
    "pangloss_dates.dateable",
    "pangloss_calendar.models",
    "pangloss_compare.models",
    "pangloss_criteria.models",
    "pangloss_library.models",
    "pangloss_review.models",
    "pangloss_zotero.models",
)
# (imported as well, so that what they add to the models is there as on a server: they declare none themselves)
ALSO = ("pangloss_typology", "pangloss_review", "pangloss_derived")


def stubs() -> dict[Path, str]:
    """The stub of each module, by its path"""
    from pangloss_core import ClientSettings
    from pangloss_models import initialise
    from pangloss_models.typestubs import (
        modules_with_models,
        registered_class_names,
        stub_for_module,
        stub_path,
    )

    # (a storage that needs no database)
    ClientSettings(INSTALLED_APPS=[], STORAGE="pangloss_sdk.storage:api")
    modules = [importlib.import_module(name) for name in (*MODULES, *ALSO)]
    initialise()
    give_templates()

    names = registered_class_names()
    found: dict[Path, str] = {}
    for module in modules[: len(MODULES)]:
        root = Path(module.__file__ or "").resolve().parent
        models = modules_with_models(root).get(module.__name__)
        if not models:
            raise SystemExit(
                f"{module.__name__} declares no models: take it out of MODULES"
            )
        found[stub_path(module)] = stub_for_module(module, models, names)
    return found


# The kinds of class a derived document can hold, and so that `pangloss-derived` gives a `Template` in a project
TEMPLATED_KINDS = {
    "Document",
    "Embedded",
    "ReifiedRelation",
    "ReifiedRelationDocument",
    "Conjunction",
    "SemanticSpace",
    "EdgeModel",
}


def templated_classes() -> list[type]:
    """The classes of `MODULES` that a project's derived document could hold: not an entity, nor what a template
    never writes (a stand-in, `hooks.stand_ins`: an `Unreconciled`, a `MatchesCriteria`), nor a use of a generic
    (`Identification[T]`: its class is the generic)"""
    from pangloss_models import hooks
    from pangloss_models.model_registry import ModelRegistry

    stand_ins = {stand_in.document for stand_in in hooks.stand_ins}
    return [
        model
        for model in ModelRegistry._models
        if model.__module__ in MODULES
        and getattr(model, "__metatype__", None) in TEMPLATED_KINDS
        and "[" not in model.__qualname__
        and model.__name__ not in stand_ins
    ]


def give_templates() -> None:
    """`Template` (`pangloss-derived`) for each class a project's derived document could hold. In a project it is made
    for the classes its derived documents reach (`DateRange.Template`, which its stub names), and a stub of a package
    cannot know which: so the package's stub has it for each that one could"""
    from pangloss_derived.templates import make_templates_of

    make_templates_of(templated_classes())


def main(arguments: list[str]) -> int:
    check = "--check" in arguments
    stale = []
    for path, text in sorted(stubs().items()):
        current = path.read_text() if path.exists() else None
        if current == text:
            continue
        if check:
            stale.append(path)
        else:
            path.write_text(text)
            print(f"  wrote {path}")
    for path in stale:
        print(f"  not current: {path}")
    if stale:
        print("Write them again: uv run python -m pangloss_testing.framework_stubs")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
