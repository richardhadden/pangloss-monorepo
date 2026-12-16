"""`pangloss settings`: every setting a project has (the core's, the database's, each installed app's, the
project's own), and what `pangloss check` says of them. No value of the project's is ever shown: a setting may be a
password or a key (implementation_docs/settings.md, "An app's settings")."""

import json
import warnings
from dataclasses import asdict

import typer
from pangloss_core import PanglossSettingsError, PanglossSettingsWarning
from pangloss_core.app_settings import markdown, rows
from pangloss_models.diagnostics import Diagnostic

from pangloss_cli.project import Project, fail


def settings_diagnostics(settings) -> list[Diagnostic]:
    """What `pangloss check` says of the settings: an error for a setting of an installed app given a value of the
    wrong type, or declared twice differently; a warning for each name of `.env` or the environment that no one
    declares (each said once, as the settings say it)"""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", PanglossSettingsWarning)
        try:
            declared = settings.declared_settings()
        except PanglossSettingsError as error:
            return [Diagnostic("error", str(error))]
    return [Diagnostic("warning", said) for said in declared.warned]


def settings_command(
    ctx: typer.Context,
    as_json: bool = typer.Option(False, "--json", help="A JSON list, for tools"),
    as_markdown: bool = typer.Option(
        False, "--markdown", help="A table in Markdown, for the docs"
    ),
) -> None:
    """List every setting of the project: the core's, the database's, each installed app's and the project's own,
    with its type, the default the core or the app declares, the app, "secret" if it is or may hold a secret, and what
    it is. No value of the project's is shown"""
    project: Project = ctx.obj
    settings = project.require_settings()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", PanglossSettingsWarning)
        try:
            found = rows(settings)
        except PanglossSettingsError as error:
            fail(str(error))
    if as_json:
        typer.echo(json.dumps([asdict(row) for row in found]))
        return
    if as_markdown:
        typer.echo(markdown(found), nl=False)
        return
    name_width = max((len(row.name) for row in found), default=0)
    for row in found:
        default = f" = {row.default}" if row.default else ""
        secret = "  secret" if row.secret else ""
        typer.echo(
            f"{row.name.ljust(name_width)}  {row.type}{default}  [{row.app}]{secret}"
        )
        if row.description:
            typer.echo(f"{' ' * name_width}  {' '.join(row.description.split())}")
