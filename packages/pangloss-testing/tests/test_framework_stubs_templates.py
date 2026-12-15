"""The stubs of the packages' models (`pangloss_testing.framework_stubs`) have the `Template` that `pangloss-derived` makes
in a project for a class its derived documents can hold, which the project's stub names
(`pangloss_dates.models.DateRange.Template`), and none for what a template never writes (a stand-in). Read from the
stubs as written: `run_tests.sh` checks that they are current."""

import ast
import importlib.util
from pathlib import Path

import pytest


def nested_classes(module: str) -> dict[str, set[str]]:
    """The classes in each class of the stub of a module, by the class's name"""
    spec = importlib.util.find_spec(module)
    assert spec is not None and spec.origin is not None
    tree = ast.parse(Path(spec.origin).with_suffix(".pyi").read_text())
    return {
        node.name: {
            inner.name for inner in node.body if isinstance(inner, ast.ClassDef)
        }
        for node in tree.body
        if isinstance(node, ast.ClassDef)
    }


@pytest.mark.parametrize(
    ("module", "name"),
    [
        ("pangloss_dates.models", "DateRange"),
        ("pangloss_dates.models", "ExactDate"),
        ("pangloss_dates.julian.models", "JulianExactDate"),
        ("pangloss_library.models", "Identification"),
        ("pangloss_library.models", "IdentificationByToolchainFromText"),
        ("pangloss_library.models", "Likelihood"),
        ("pangloss_criteria.models", "Description"),
    ],
)
def test_a_class_a_derived_document_could_hold_has_a_template(module, name):
    assert "Template" in nested_classes(module)[name]


@pytest.mark.parametrize(
    ("module", "name"),
    [
        # (stand-ins, which a template never writes)
        ("pangloss_review.models", "Unreconciled"),
        ("pangloss_criteria.models", "MatchesCriteria"),
        # (an entity, which a template names)
        ("pangloss_zotero.models", "ZoteroObject"),
    ],
)
def test_what_a_template_never_writes_has_none(module, name):
    assert "Template" not in nested_classes(module)[name]
