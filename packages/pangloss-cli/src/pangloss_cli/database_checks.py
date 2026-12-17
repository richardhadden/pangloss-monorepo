"""The checks of the installed apps that read the database, for `pangloss check --database`.

An app's `checks.py` may have a list `database_checks` of async functions that take nothing and give what is worth
saying: each item a `pangloss_models.diagnostics.Diagnostic`, or a string, which is a warning. They run with the
database connected and the models initialised, only when `pangloss check` is given `--database` and the models are
sound; the module is not imported otherwise. A check that raises is an error naming it (the core knows nothing of
what an app checks)"""

import asyncio
from collections.abc import Awaitable, Callable, Iterable
from types import ModuleType

from pangloss_models.diagnostics import Diagnostic

from pangloss_cli.project import Project, import_if_present

type DatabaseCheck = Callable[[], Awaitable[Iterable[Diagnostic | str]]]


def declared_database_checks(apps: Iterable[str]) -> list[tuple[str, DatabaseCheck]]:
    """The checks the `checks.py` of each app declares, in the order of the apps, each with the name it is reported
    by (`app.checks.function`)"""
    found: list[tuple[str, DatabaseCheck]] = []
    for app in apps:
        module = import_if_present(f"{app}.checks")
        for check in getattr(module, "database_checks", ()):
            found.append((f"{app}.checks.{getattr(check, '__name__', check)}", check))
    return found


def _said(item: Diagnostic | str) -> Diagnostic:
    return item if isinstance(item, Diagnostic) else Diagnostic("warning", str(item))


def _failed(what: str, error: BaseException) -> Diagnostic:
    from pangloss_core.logs import redact

    return Diagnostic("error", redact(f"{what}: {type(error).__name__}: {error}"))


async def run_database_checks(
    checks: list[tuple[str, DatabaseCheck]],
) -> list[Diagnostic]:
    """What the checks say, one after the other; one that raises is an error and the others are still made"""
    said: list[Diagnostic] = []
    for name, check in checks:
        try:
            said += [_said(item) for item in await check()]
        except Exception as error:
            said.append(_failed(f"The check {name} could not be made", error))
    return said


def database_diagnostics(project: Project) -> list[Diagnostic]:
    """`pangloss check --database`: the checks of the installed apps, with the database connected. The models are
    imported and initialised already. No database, or one that cannot be reached, is an error"""
    settings = project.require_settings()
    checks = declared_database_checks(settings.INSTALLED_APPS)
    if not checks:
        return []
    backend: ModuleType | None = project.backend
    if backend is None:
        return [
            Diagnostic(
                "error",
                f"--database: {project.database_error or 'the database could not be set up'}",
            )
        ]

    from pangloss_models.model_registry import ModelRegistry

    async def main() -> list[Diagnostic]:
        try:
            # (`pangloss check` makes the models without the database's functions: a check may use them)
            ModelRegistry._bind_database_functions()
            await backend.connect()
        except Exception as error:
            return [_failed("--database: the database cannot be reached", error)]
        try:
            return await run_database_checks(checks)
        finally:
            await backend.disconnect()

    return asyncio.run(main())
