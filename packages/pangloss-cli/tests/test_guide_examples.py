"""The examples of the guides that can be checked without a database are checked: each fenced Python block marked
`<!-- example: GROUP -->` on the line before it is run, and every `pangloss …` command the guides name (in a fenced
shell block, or in backticks) must be a command with those options (`pangloss <command> --help`, as `guide/cli.md` is
held to in `test_cli_guide.py`).

The blocks of a group, in one file, are run together in their order: the classes they declare first (with the group's
own models, `SETUPS`, where it has any), then `initialise(bind_database=False)`, then the rest. Nothing reaches a
database: what would (`Model.list`, `search`, `autocomplete`, `save`, a typology's operations) is a stand-in that takes
its arguments as the real one does (`inspect.Signature.bind`) and gives an empty answer of its real kind; a search
checks its pattern as the server would (`search_match`, `check_match`, `check_order`), and so does a `Where` that a
block only builds. What an example says comes back from a database (the counts, which is found) is not checked here:
the guides' own lists of what needs one are in the report of 2026-12-17 and in each guide's live tests."""

import ast
import asyncio
import datetime
import inspect
import re
import shlex
import sys
import textwrap
import types
import typing
import uuid
from pathlib import Path
from typing import Any

import pytest
from pangloss_models import ModelRegistry, initialise
from pydantic import BaseModel

from test_cli_guide import every_command

GUIDES = Path(__file__).parents[3] / "guide"
CHECKED = [
    GUIDES / "search" / "README.md",
    GUIDES / "search" / "search-text.md",
    GUIDES / "typology" / "README.md",
    GUIDES / "history" / "README.md",
    GUIDES / "accounts" / "README.md",
    GUIDES / "backends" / "README.md",
]

MARK = re.compile(r"^<!-- example: ([\w-]+) -->$")


def blocks(path: Path) -> list[tuple[str, str, int]]:
    """The marked Python blocks of a guide: (group, code, line)"""
    lines = path.read_text().splitlines()
    found = []
    for number, line in enumerate(lines):
        mark = MARK.match(line.strip())
        if not mark:
            continue
        assert lines[number + 1].strip() == "```python", (
            f"{path.name}:{number + 1}: the mark is not above a Python block"
        )
        end = next(
            i for i in range(number + 2, len(lines)) if lines[i].strip() == "```"
        )
        found.append((mark.group(1), "\n".join(lines[number + 2 : end]), number + 3))
    return found


def groups() -> list[tuple[str, str, list[tuple[str, int]]]]:
    by: dict[tuple[str, str], list[tuple[str, int]]] = {}
    for path in CHECKED:
        for group, code, line in blocks(path):
            by.setdefault((path.relative_to(GUIDES).as_posix(), group), []).append(
                (code, line)
            )
    return [(file, group, parts) for (file, group), parts in by.items()]


# --- what would reach a database --------------------------------------------------------------------------------


def taking_as(real: Any, answer: Any, skip: int = 1):
    """A stand-in that binds its arguments as `real` does (without its first `skip`: the transaction, the class)"""
    parameters = list(inspect.signature(real).parameters.values())[skip:]
    signature = inspect.Signature(parameters)

    async def stand_in(cls, *args, **kwargs):
        bound = signature.bind(*args, **kwargs)
        return answer(cls, bound.arguments)

    return stand_in


def empty_list(cls, arguments):
    from pangloss_models.model_bases.base_models import _ListItems

    return _ListItems(
        results=[], count=0, page=1, page_size=25, next_page=None, previous_page=None
    )


def empty_autocomplete(cls, arguments):
    from pangloss_models.autocomplete import AutocompleteResults

    return AutocompleteResults(
        results=[], count=0, page=1, page_size=10, next_page=None, previous_page=None
    )


def checked_search(cls, arguments):
    check_search(cls, arguments.get("pattern"), arguments.get("order_by"))
    return empty_list(cls, arguments)


def check_search(cls, pattern, order_by=None) -> None:
    from pangloss_models.search import (
        check_match,
        check_order,
        resolve_search_type,
        search_match,
    )

    match = search_match(cls, pattern, order_by)
    model = resolve_search_type(match.type)
    check_match(model, match)
    check_order(model, match.order_by)


def stand_ins_for_the_database() -> None:
    from pangloss_memgraph.databases.memgraph import exposed_functions as real
    from pangloss_models import Document, Entity

    for base in (Document, Entity):
        base.list = classmethod(taking_as(real.list_items, empty_list, skip=2))
        base.search = classmethod(taking_as(real.search, checked_search, skip=2))
    Entity.autocomplete = classmethod(
        taking_as(real.autocomplete, empty_autocomplete, skip=2)
    )


async def saved(self, *args, **kwargs):
    return types.SimpleNamespace(id=uuid.uuid7(), label=getattr(self, "label", None))


class Saved(BaseModel):
    """An item as a script has it after reading or saving it: its id and label"""

    id: uuid.UUID
    label: str


def a_reference(label: str) -> Saved:
    return Saved(id=uuid.uuid7(), label=label)


# --- the models of a group ----------------------------------------------------------------------------------------


def search_models(namespace: dict) -> None:
    """The classes the search guide's examples name, as a project might declare them"""
    from typing import Annotated

    import pangloss_models as models
    from annotated_types import MinLen
    from pangloss_models import (
        Conjunction,
        Document,
        EdgeModel,
        Entity,
        ReifiedRelation,
        SemanticSpace,
        ViaEdge,
    )

    class Certainty(EdgeModel):
        value: int
        note: str | None = None

    class Likelihood(EdgeModel):
        percent: int

    class WeightedAlternative[T](Conjunction):
        alternatives: Annotated[list[ViaEdge[T, Likelihood]], MinLen(1)]

    class Identification[T](ReifiedRelation[T]):
        identified_by: str | None = None

    class Role(Entity):
        pass

    class InRole[T](ReifiedRelation[T]):
        role: Role

    class Negative[T](SemanticSpace[T]):
        pass

    class Agent(Entity):
        pass

    class Person(Agent):
        pass

    class Place(Entity):
        pass

    class Letter(Document):
        sender: Person
        addressee: Person
        date: datetime.date
        title: str

    class Transfer(Document):
        given_by: list[
            Person
            | WeightedAlternative[Person]
            | Identification[Person]
            | Negative[Person]
        ]
        witnesses: list[ViaEdge[Person, Certainty]] = []

    namespace.update(
        {name: getattr(models, name) for name in models.__all__ if name[0].isupper()}
    )
    namespace.update(
        Certainty=Certainty,
        Likelihood=Likelihood,
        WeightedAlternative=WeightedAlternative,
        Identification=Identification,
        Role=Role,
        InRole=InRole,
        Negative=Negative,
        Agent=Agent,
        Person=Person,
        Place=Place,
        Letter=Letter,
        Transfer=Transfer,
        smith=a_reference("Smith"),
        john=a_reference("John"),
        maximilian=a_reference("Maximilian"),
        baker=a_reference("Baker"),
    )


def typology_stand_ins(namespace: dict) -> None:
    """A typology's operations, which read and write the database"""
    pytest.importorskip("pangloss_typology")
    from pangloss_typology import Typology, service

    def answer(cls, arguments):
        return types.SimpleNamespace(id=uuid.uuid7())

    operations = {
        "create": service.create,
        "move": service.move,
        "tree": service.tree_of,
        "path": service.path,
        "view": service.view,
        "merge": service.merge,
        "delete": service.delete,
    }
    for name, real in operations.items():
        setattr(Typology, name, classmethod(taking_as(real, answer)))
    namespace["chancery"] = a_reference("Chancery")
    namespace["a"], namespace["b"] = a_reference("A"), a_reference("B")
    namespace["id"] = uuid.uuid7()


SETUPS = {"search": search_models, "typology": typology_stand_ins}


@pytest.fixture
def settings():
    """Settings for the models alone, as a project's settings module makes them (no database is reached)"""
    from pangloss_core import BaseSettings, DatabaseSettings
    from pangloss_core import settings as core_settings
    from pydantic import AnyHttpUrl

    before = core_settings.__dict__.get("SETTINGS")

    class Settings(BaseSettings):
        PROJECT_NAME: str = "Guides"
        BACKEND_CORS_ORIGINS: list[typing.Any] = []
        INSTALLED_APPS: list[str] = []
        STORAGE: str | None = "pangloss_sdk.storage:api"
        DATABASE: DatabaseSettings = DatabaseSettings()
        INTERFACE_LANGUAGES: list[str] = ["en", "de"]
        DEFAULT_INTERFACE_LANGUAGE: str = "en"
        AUTHJWT_SECRET_KEY: str = "a secret for the tests, of a decent length"
        ENTITY_BASE_URL: AnyHttpUrl = AnyHttpUrl("http://test.com/")

    Settings()
    yield
    if before is None:
        core_settings.__dict__.pop("SETTINGS", None)
    else:
        core_settings.SETTINGS = before


@pytest.fixture
def fresh_models(settings):
    ModelRegistry._reset()
    typology = None
    try:
        from pangloss_typology import Typology

        typology = Typology
        Typology.registry.clear()
    except ImportError:
        pass
    saved_methods = {
        (base, name): base.__dict__.get(name)
        for base in _bases()
        for name in ("list", "search", "autocomplete")
    }
    saved_typology = (
        {
            name: typology.__dict__.get(name)
            for name in ("create", "move", "tree", "path", "view", "merge", "delete")
        }
        if typology
        else {}
    )
    yield
    for (base, name), method in saved_methods.items():
        if method is None:
            if name in base.__dict__:
                delattr(base, name)
        else:
            setattr(base, name, method)
    for name, method in saved_typology.items():
        setattr(typology, name, method)
    ModelRegistry._reset()
    if typology:
        typology.registry.clear()


def _bases():
    from pangloss_models import Document, Entity

    return (Document, Entity)


class Checked(ast.NodeTransformer):
    """Each expression a block only states (`page.count`, a `Transfer.Where(...)`) is handed to `__check__`"""

    def visit_Expr(self, node: ast.Expr) -> ast.Expr:
        if isinstance(node.value, ast.Await):
            return node
        call = ast.Call(ast.Name("__check__", ast.Load()), [node.value], [])
        return ast.copy_location(ast.Expr(call), node)


def check_stated(value: Any) -> None:
    from pangloss_models.search_where import Where

    if isinstance(value, Where):
        model = type(value)._model
        check_search(model, value)


@pytest.mark.parametrize(
    "file,group,parts",
    groups(),
    ids=lambda value: value if isinstance(value, str) else "",
)
def test_the_examples_of_the_guides_build(fresh_models, file, group, parts):
    source = "\n".join(textwrap.dedent(code) for code, _ in parts)
    tree = ast.parse(source)
    declared = [
        n
        for n in tree.body
        if isinstance(n, (ast.ClassDef, ast.Import, ast.ImportFrom))
    ]
    rest = [n for n in tree.body if n not in declared]

    # (a module of its own, as a project's models are: pydantic finds the names an annotation uses through it)
    module_name = f"guide_example_{group.replace('-', '_')}"
    example = types.ModuleType(module_name)
    sys.modules[module_name] = example
    namespace: dict[str, Any] = example.__dict__
    namespace["__check__"] = check_stated
    try:
        run_example(file, group, namespace, declared, rest)
    finally:
        del sys.modules[module_name]


def run_example(
    file: str, group: str, namespace: dict, declared: list, rest: list
) -> None:
    if group in SETUPS:
        SETUPS[group](namespace)
    exec(compile(ast.Module(declared, []), f"{file}:{group}", "exec"), namespace)
    if not rest:
        if any(isinstance(n, ast.ClassDef) for n in declared):
            initialise(bind_database=False)
        return

    initialise(bind_database=False)
    stand_ins_for_the_database()
    for value in list(namespace.values()):
        create = getattr(value, "Create", None) if isinstance(value, type) else None
        if isinstance(create, type):
            create.save = saved
    statements = ast.fix_missing_locations(Checked().visit(ast.Module(rest, [])))
    code = compile(
        statements, f"{file}:{group}", "exec", flags=ast.PyCF_ALLOW_TOP_LEVEL_AWAIT
    )
    result = eval(code, namespace)
    if inspect.iscoroutine(result):
        asyncio.run(result)


# --- the commands -----------------------------------------------------------------------------------------------

SHELL = re.compile(r"```(?:bash|sh)\n(.*?)```", re.S)
INLINE = re.compile(r"`(pangloss [^`]+)`")


def commands_named(path: Path) -> list[str]:
    text = path.read_text()
    found = []
    for block in SHELL.findall(text):
        for line in block.splitlines():
            line = line.split("#", 1)[0].strip()
            if line.startswith("pangloss "):
                found.append(line)
    found += INLINE.findall(text)
    return found


@pytest.fixture(scope="module")
def known() -> dict[str, list[str]]:
    return dict(every_command())


@pytest.mark.parametrize(
    "path", CHECKED, ids=lambda path: path.relative_to(GUIDES).as_posix()
)
def test_the_commands_of_the_guides_are_commands(
    path: Path, known: dict[str, list[str]]
):
    wrong = []
    for line in commands_named(path):
        words = shlex.split(line.replace("…", "x"))
        command = next(
            (
                " ".join(words[:n])
                for n in range(len(words), 1, -1)
                if " ".join(words[:n]) in known
            ),
            None,
        )
        if command is None:
            # (a group named alone: `pangloss users --help`)
            if any(name.startswith(" ".join(words[:2]) + " ") for name in known):
                continue
            wrong.append(f"{line}: no such command")
            continue
        options = [w.split("=", 1)[0] for w in words if w.startswith("--")]
        unknown = [
            o
            for o in options
            if o != "--help"
            and o not in known[command]
            and o.replace("--no-", "--") not in known[command]
        ]
        if unknown:
            wrong.append(f"{line}: {command} has no {', '.join(unknown)}")
    assert not wrong, "\n".join(wrong)
