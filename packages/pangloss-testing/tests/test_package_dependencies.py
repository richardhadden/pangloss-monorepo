"""Every package declares what its source imports: for each package under `packages/`, the top-level modules its
source imports unconditionally at module level (not inside a function, an `if` or a `try`; a `lazy` import counts) are
among its declared dependencies, workspace packages and third-party alike, or are one of the exceptions below, each
with its reason. An import inside a function, or guarded, is an optional dependency by design and is not looked at.

It reads the source and the installed metadata only (the workspace synced with every package): no database."""

import ast
import re
import sys
import tomllib
from collections.abc import Mapping
from functools import cache
from importlib import metadata
from pathlib import Path

PACKAGES = Path(__file__).resolve().parents[2]

# (a clone of another repository, not a member of the workspace)
NOT_IN_THE_WORKSPACE = {"pydantic-meta-kit"}

# A module of a package that only another package imports, by its name, and only when that package is installed:
# what it imports of that package is not a requirement of the package it is in
IMPORTED_ONLY_BY = {
    # (the jobs of `/admin`: `pangloss_admin.kinds.job_kinds` imports `<app>.admin`)
    "admin.py": "pangloss_admin",
    # (the navigation and sections: `pangloss_interface.config` imports `<app>.interface_config`)
    "interface_config.py": "pangloss_interface",
    # (the converters of the RDF export: `pangloss_rdf.convert` imports `<app>.rdf`)
    "rdf.py": "pangloss_rdf",
}

# A module that a project imports only when it uses what the module is for, with the package it needs installed
OPTIONAL_MODULES = {
    # (the constraints of dates in derived rules: "Needs `pangloss-derived`")
    ("pangloss-dates", "pangloss_dates/rules.py"): "pangloss_derived",
}

# What is not looked at
NOT_LOOKED_AT = {
    # (the conformance suite: run in the workspace, where every package is installed, and it tests them all)
    ("pangloss-testing", "pangloss_testing/conformance"),
}

# A library imported directly that comes with another one a package depends on, as a part of it: pydantic's own
# pieces with pydantic (which comes with `pangloss-models`), starlette under fastapi, the types of the language
# server's protocol with pygls. Taken as declared where the package reaches the library through what it declares
COMES_WITH = {
    "pydantic",
    "pydantic_core",
    "pydantic_settings",
    "annotated_types",
    "starlette",
    "lsprotocol",
}

# Not declared, and should be: found when this test was written (2026-12-10) in packages outside that change. Take
# each out when its package declares it (the test below fails while one is listed that is declared or not imported)
NOT_YET_DECLARED = {
    ("pangloss-memgraph", "pangloss_core"),
    ("pangloss-neo4j", "pangloss_core"),
    ("pangloss-review", "pangloss_cypher"),
}


def normalised(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def requirement_name(requirement: str) -> str:
    return normalised(re.split(r"[\s\[<>=!~;@(]", requirement.strip(), maxsplit=1)[0])


def declared(pyproject: dict) -> set[str]:
    """The distributions a package declares, with those of its extras (a module that needs an extra is imported
    where the extra is installed)"""
    project = pyproject.get("project", {})
    every = list(project.get("dependencies", []))
    for extra in project.get("optional-dependencies", {}).values():
        every.extend(extra)
    return {requirement_name(each) for each in every}


@cache
def requirements_of(distribution: str) -> frozenset[str]:
    """What an installed distribution requires, without its extras"""
    try:
        requires = metadata.requires(distribution) or []
    except metadata.PackageNotFoundError:
        return frozenset()
    return frozenset(
        requirement_name(each) for each in requires if "extra ==" not in each
    )


def reached(distributions: set[str]) -> set[str]:
    """The distributions given and all they require, and so on"""
    seen: set[str] = set()
    waiting = list(distributions)
    while waiting:
        each = waiting.pop()
        if each not in seen:
            seen.add(each)
            waiting.extend(requirements_of(each))
    return seen


@cache
def distributions_by_module() -> Mapping[str, list[str]]:
    return metadata.packages_distributions()


def distributions_of(module: str) -> set[str]:
    """The distributions that give a top-level module (a workspace package installed editable may not say: its
    name, `pangloss_core` of `pangloss-core`)"""
    return {normalised(each) for each in distributions_by_module().get(module, [])} or {
        normalised(module)
    }


def imported_at_module_level(source: str) -> set[str]:
    """The top-level modules a file imports in statements of its own body (not in a function, a class, an `if` or a
    `try`), lazily or not"""
    found: set[str] = set()
    for statement in ast.parse(source).body:
        if isinstance(statement, ast.Import):
            found.update(alias.name.split(".")[0] for alias in statement.names)
        elif (
            isinstance(statement, ast.ImportFrom)
            and statement.level == 0
            and statement.module
        ):
            found.add(statement.module.split(".")[0])
    return found


def packages() -> list[Path]:
    return sorted(
        directory
        for directory in PACKAGES.iterdir()
        if (directory / "pyproject.toml").is_file()
        and directory.name not in NOT_IN_THE_WORKSPACE
    )


def undeclared(package: Path) -> dict[str, list[str]]:
    """The modules a package's source imports at module level that it does not declare, by the files that do"""
    name = package.name
    source = package / "src"
    if not source.is_dir():
        return {}
    wants = declared(tomllib.loads((package / "pyproject.toml").read_text()))
    reachable = reached(wants)
    own = {path.name.removesuffix(".py") for path in source.iterdir()}
    found: dict[str, list[str]] = {}
    for file in sorted(source.rglob("*.py")):
        relative = file.relative_to(source).as_posix()
        if "node_modules" in file.parts or any(
            name == where and (relative == path or relative.startswith(f"{path}/"))
            for where, path in NOT_LOOKED_AT
        ):
            continue
        for module in imported_at_module_level(file.read_text()):
            if (
                module in sys.stdlib_module_names
                or module in own
                or module == "__future__"
            ):
                continue
            if (
                IMPORTED_ONLY_BY.get(file.name) == module
                and file.parent.parent == source
            ):
                continue
            if OPTIONAL_MODULES.get((name, relative)) == module:
                continue
            gives = distributions_of(module)
            if gives & wants or (module in COMES_WITH and gives & reachable):
                continue
            found.setdefault(module, []).append(relative)
    return found


def test_every_package_declares_what_it_imports_at_module_level():
    missing = {
        f"{package.name}: {module} (in {', '.join(files[:3])}{', ...' if len(files) > 3 else ''})"
        for package in packages()
        for module, files in undeclared(package).items()
        if (package.name, module) not in NOT_YET_DECLARED
    }
    assert not missing, (
        "Imported at module level and not declared in the package's pyproject.toml (declare it, or import it "
        "inside the function that needs it if it is optional):\n  "
        + "\n  ".join(sorted(missing))
    )


def test_each_listed_gap_is_still_a_gap():
    found = {
        (package.name, module)
        for package in packages()
        for module in undeclared(package)
    }
    assert not NOT_YET_DECLARED - found, (
        "Declared now, or no longer imported: take it out of NOT_YET_DECLARED"
    )


def test_only_what_a_file_imports_in_its_own_body_is_read():
    # (what the exceptions rest on, read off a small source)
    source = (
        "import os\nfrom pangloss_admin import JobKind\nlazy from fastapi import APIRouter\n"
        "try:\n    import pangloss_interface\nexcept ImportError:\n    pass\n"
        "if True:\n    import typer\n"
        "def f():\n    import pangloss_library\n"
    )
    assert imported_at_module_level(source) == {"os", "pangloss_admin", "fastapi"}
    assert (
        requirement_name('pangloss-derived[network] >= 1; python_version > "3"')
        == "pangloss-derived"
    )
