"""The `pangloss` command.

Core commands are here; an installed app (`INSTALLED_APPS`) that has a `cli.py` with a
Typer object named `cli` adds its commands as `pangloss <name> <command>`, where
`<name>` is the name of that Typer object (or the app's, without a `pangloss_`
prefix). For example `pangloss_memgraph` adds `pangloss memgraph info`.
"""

import contextlib
import json
import sys
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any

import typer
from pangloss_models import PanglossModelsChanged, PanglossReadOnlyError
from typer.core import TyperGroup

from pangloss_cli.migrations import (
    backups,
    check_data_command,
    cleanmigrations,
    makemigrations,
    migrate,
    record_edge_models_command,
    restore,
    showmigrations,
    squashmigrations,
    unmigrated_diagnostics,
)
from pangloss_cli.merges import merge_command, merges_command, unmerge_command
from pangloss_cli.project import (
    NO_SETTINGS_MESSAGE,
    Project,
    app_command_group,
    fail,
    group_name,
    import_if_present,
    load_project,
)
from pangloss_cli.search_text import cli as search_text_cli
from pangloss_cli.scaffold import (
    ScaffoldError,
    add_to_installed_apps,
    plan_app,
    plan_project,
    settings_file,
)
from pangloss_cli.server import serve
from pangloss_cli.settings_command import settings_command, settings_diagnostics
from pangloss_cli.users import run_with_database, users_cli


def setup_database(ctx: typer.Context) -> None:
    """Make what the database needs: indexes, constraints and so on (safe to repeat)"""
    project: Project = ctx.obj
    backend = project.require_database()

    from pangloss_models import initialise
    from pangloss_models.exceptions import MODEL_ERRORS

    try:
        project.import_models()
        initialise()
    except MODEL_ERRORS as error:
        fail(f"Cannot initialise the models: {error}")

    from pangloss_models.migrations.files import graph_of

    if graph_of(list(project.require_settings().INSTALLED_APPS)).migrations:
        typer.secho(
            "This project has migrations: `pangloss migrate` makes and changes the database "
            "(this makes the enums of the models as they are now, which can get ahead of the "
            "migrations). Use it for a project without migrations.",
            fg="yellow",
            err=True,
        )

    async def run() -> list[str]:
        return await backend.setup_database()

    for line in run_with_database(project, run):
        typer.echo(line)
    typer.secho("Database is set up", fg="green")


def make_stubs(
    ctx: typer.Context,
    force: bool = typer.Option(
        False,
        "--force",
        help="Write over a .pyi file that was not made by this command",
    ),
) -> None:
    """Write type stubs (.pyi) for the modules that declare models, so that an editor
    can complete `Person.Create(...)`, `Person.HeadView` and the like

    The models of the installed apps (and the modules they import models from, if they
    are in the project) are initialised, and a stub is written beside each module that
    declares models. Run it again when the models change."""
    project: Project = ctx.obj
    settings = project.require_settings()
    assert project.location is not None

    from pangloss_models import initialise
    from pangloss_models.exceptions import MODEL_ERRORS
    from pangloss_models.typestubs import write_stubs

    try:
        project.import_models()
        initialise()
    except MODEL_ERRORS as error:
        fail(f"Cannot initialise the models: {error}")

    root = project.location.root
    written, skipped = write_stubs(root, force=force)
    for path in written:
        typer.echo(f"  wrote {path.relative_to(root)}")
    for path in skipped:
        typer.secho(
            f"  skipped {path.relative_to(root)}: it was not made by this command "
            "(use --force to write over it)",
            fg="yellow",
        )
    if not written and not skipped:
        typer.echo(
            f"No models found in {', '.join(settings.INSTALLED_APPS) or 'the project'}"
        )
    else:
        typer.secho(f"Wrote {len(written)} stub file(s)", fg="green")


def check(
    ctx: typer.Context,
    as_json: bool = typer.Option(
        False,
        "--json",
        help="One line of JSON, for tools: the language server reads it",
    ),
    stubs: bool = typer.Option(
        False, "--write-stubs", help="If the models are sound, write their stubs too"
    ),
    database: bool = typer.Option(
        False,
        "--database",
        help="If the models are sound, make the installed apps' checks that read the database too "
        "(`database_checks` in an app's checks.py)",
    ),
) -> None:
    """Say what is wrong with the models, at the file and line, without a database

    Reports every field that initialising the models would refuse, and the warnings.
    With --database, the installed apps' checks that read the database are made too
    (for example, whether the vectors of similarity are due for a rebuild).
    Exits with 1 if there is an error."""
    project: Project = ctx.obj

    from pangloss_models.diagnostics import (
        Diagnostic,
        check_models,
        diagnostic_of_exception,
        field_descriptions,
        field_hints,
        relation_references,
    )
    from pangloss_models.editor_schema import editor_schema
    from pangloss_models.typestubs import write_stubs

    from pangloss_cli.database_checks import database_diagnostics

    diagnostics: list[Diagnostic] = []
    descriptions: dict[str, str] = {}
    schema: dict | None = None
    hints: dict = {}
    references: dict = {}
    # (what the project's own code prints must not come between a tool and the JSON)
    with contextlib.redirect_stdout(sys.stderr if as_json else sys.stdout):
        if project.settings is None:
            message = project.settings_error or "No settings found"
            diagnostics.append(Diagnostic("error", message))
        else:
            assert project.location is not None
            root = project.location.root
            # (the settings the installed apps declare, before their models, which may read them)
            diagnostics += settings_diagnostics(project.settings)
            for installed in project.settings.INSTALLED_APPS:
                try:
                    import_if_present(f"{installed}.models")
                except Exception as error:
                    diagnostics.append(diagnostic_of_exception(error, root))
            if not any(d.severity == "error" for d in diagnostics):
                diagnostics += check_models()
            if not any(d.severity == "error" for d in diagnostics):
                descriptions = field_descriptions()
                hints = field_hints()
                references = relation_references()
                if stubs:
                    write_stubs(root)
                diagnostics += unmigrated_diagnostics(project)
                if database:
                    try:
                        diagnostics += database_diagnostics(project)
                    except Exception as error:
                        diagnostics.append(diagnostic_of_exception(error, root))
            # (best effort: what is complete is offered even if some model is not)
            try:
                schema = editor_schema()
            except Exception:
                schema = None

    failed = any(d.severity == "error" for d in diagnostics)
    if as_json:
        report = {
            "diagnostics": [asdict(d) for d in diagnostics],
            "fields": descriptions,
            "hints": hints,
            "references": references,
            "schema": schema,
        }
        typer.echo(json.dumps(report))
    else:
        for d in diagnostics:
            where = f"{d.file}:{d.line}:{d.column + 1}: " if d.file else ""
            typer.secho(
                f"{where}{d.severity}: {d.message}",
                fg="red" if d.severity == "error" else "yellow",
                err=True,
            )
        if not failed:
            typer.secho("The models are sound", fg="green")
    if failed:
        raise typer.Exit(1)


def new_project(
    name: str = typer.Argument(..., help="The name of the project (a Python name)"),
) -> None:
    """Make a new project in the current directory: its settings, and pyproject.toml"""
    directory = Path.cwd()
    try:
        plan = plan_project(name, directory)
    except ScaffoldError as error:
        fail(str(error))
        return
    plan.apply()

    typer.secho(f"Created project '{name}'", fg="green")
    for path in plan.create:
        typer.echo(f"  created {path.relative_to(directory)}")
    for path in plan.append:
        typer.echo(f"  added to {path.relative_to(directory)}")
    typer.echo(
        f"\nNext: check the database settings in {name}/settings.py, add the Pangloss "
        "packages to the dependencies in pyproject.toml, and make an app with\n"
        "  pangloss new-app <name>"
    )


def new_app(
    ctx: typer.Context,
    name: str = typer.Argument(..., help="The name of the app (a Python name)"),
) -> None:
    """Make a new app (for your models) in the project, and add it to INSTALLED_APPS"""
    project: Project = ctx.obj
    if project.location is None:
        fail(project.settings_error or NO_SETTINGS_MESSAGE)
        return
    root = project.location.root

    try:
        plan = plan_app(name, root)
    except ScaffoldError as error:
        fail(str(error))
        return

    # (the settings are edited only if that can be done reliably)
    settings_path = settings_file(project.location.module, root)
    edited: str | None = None
    if settings_path is not None:
        edited = add_to_installed_apps(settings_path.read_text(), name)

    plan.apply()
    typer.secho(f"Created app '{name}'", fg="green")
    for path in plan.create:
        typer.echo(f"  created {path.relative_to(root)}")

    if settings_path is not None and edited is not None:
        settings_path.write_text(edited)
        typer.echo(
            f'  added "{name}" to INSTALLED_APPS in {settings_path.relative_to(root)}'
        )
    else:
        typer.secho(
            f'\nAdd "{name}" to INSTALLED_APPS in your settings yourself (it could not '
            "be done automatically).",
            fg="yellow",
        )
    typer.echo(f"\nNow declare your models in {name}/models.py")


def run(
    ctx: typer.Context,
    host: str = typer.Option("127.0.0.1", "--host", help="The address to listen on"),
    port: int = typer.Option(8000, "--port", help="The port to listen on"),
) -> None:
    """Start the API server"""
    serve(ctx.obj, host, port, reload=False)


def dev(
    ctx: typer.Context,
    host: str = typer.Option("127.0.0.1", "--host", help="The address to listen on"),
    port: int = typer.Option(8000, "--port", help="The port to listen on"),
) -> None:
    """Start the API server, restarting it when the code or settings change"""
    serve(ctx.obj, host, port, reload=True)


def openapi(
    ctx: typer.Context,
    output: Path | None = typer.Option(
        None, "--output", "-o", help="A file to write (otherwise it is printed)"
    ),
) -> None:
    """Write the OpenAPI document of the project's API (as `/openapi.json` gives it), without a database

    The app is made as the server makes it, from the models and the installed apps, but not started: nothing
    connects to the database, and the migrations are not checked."""
    project: Project = ctx.obj
    project.require_settings()
    if import_if_present("pangloss_api") is None:
        fail(
            "The OpenAPI document needs the pangloss-api package: add pangloss-api to "
            "the dependencies of the project."
        )

    from pangloss_api.app import create_app
    from pangloss_models.exceptions import MODEL_ERRORS

    # (what the project's own code prints must not come between the document and a file it is piped to)
    with contextlib.redirect_stdout(sys.stderr):
        try:
            document = create_app().openapi()
        except MODEL_ERRORS as error:
            fail(f"Cannot initialise the models: {error}")
    text = json.dumps(document, indent=2) + "\n"
    if output is None:
        typer.echo(text, nl=False)
    else:
        output.write_text(text)
        typer.echo(f"Wrote {output}")


def add_app_commands(app: typer.Typer, project: Project) -> None:
    if project.settings is None:
        return

    taken = {
        command.name or getattr(command.callback, "__name__", "").replace("_", "-")
        for command in app.registered_commands
        if command.callback
    } | {group.name for group in app.registered_groups}

    for installed_app in project.settings.INSTALLED_APPS:
        try:
            group = app_command_group(installed_app)
            if group is None:
                continue
            name = group_name(installed_app, group)
            if name in taken:
                raise ValueError(f"'{name}' is already a command")
        except Exception as error:
            project.app_errors.append((installed_app, str(error)))
            typer.secho(
                f"Warning: no commands from '{installed_app}': {error}",
                fg="yellow",
                err=True,
            )
            continue
        taken.add(name)
        app.add_typer(group, name=name)


class CommandGroup(TyperGroup):
    """The `pangloss` command's group. What any command may meet that is no fault of its own, of the core or of an
    app, is said here once, in one line with the error's own words, and the command fails (1), in place of a
    traceback: a write while `pangloss migrate` holds its lock (`PanglossReadOnlyError`, which names the
    migration's way out), and a background worker that finds the database migrated since it started
    (`PanglossModelsChanged`: it must be started again). A command that says it otherwise catches it first (`pangloss history restore`)"""

    def invoke(self, ctx: Any) -> Any:
        try:
            return super().invoke(ctx)
        except (PanglossReadOnlyError, PanglossModelsChanged) as error:
            typer.secho(f"Stopped: {error}", fg="red", err=True)
            raise typer.Exit(1) from error


def build_app(
    argv: Sequence[str] | None = None,
    environment: Mapping[str, str] | None = None,
    directory: Path | None = None,
) -> typer.Typer:
    project = load_project(argv, environment, directory)

    app = typer.Typer(
        name="pangloss",
        help="Pangloss",
        add_completion=False,
        no_args_is_help=True,
        cls=CommandGroup,
    )

    @app.callback()
    def callback(
        ctx: typer.Context,
        settings: str | None = typer.Option(
            None,
            "--settings",
            metavar="MODULE",
            help="The settings module of the project. Otherwise "
            "PANGLOSS_SETTINGS, or the 'settings' of 'tool.pangloss' in pyproject.toml",
        ),
    ) -> None:
        ctx.obj = project

    app.command("setup-database")(setup_database)
    app.command("check")(check)
    app.command("settings")(settings_command)
    app.command("make-stubs")(make_stubs)
    app.command("makemigrations")(makemigrations)
    app.command("migrate")(migrate)
    app.command("showmigrations")(showmigrations)
    app.command("squashmigrations")(squashmigrations)
    app.command("cleanmigrations")(cleanmigrations)
    app.command("backups")(backups)
    app.command("restore")(restore)
    app.command("check-data")(check_data_command)
    app.command("record-edge-models")(record_edge_models_command)
    app.command("merge")(merge_command)
    app.command("unmerge")(unmerge_command)
    app.command("merges")(merges_command)
    app.command("new-project")(new_project)
    app.command("new-app")(new_app)
    app.command("run")(run)
    app.command("openapi")(openapi)
    app.command("dev")(dev)
    app.add_typer(users_cli, name="users")
    app.add_typer(search_text_cli, name="search-text")
    add_app_commands(app, project)
    return app


def main() -> None:
    build_app()()


if __name__ == "__main__":
    main()
