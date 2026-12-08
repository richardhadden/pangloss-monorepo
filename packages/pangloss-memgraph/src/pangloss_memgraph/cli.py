"""Commands for Memgraph, added to the `pangloss` command line as `pangloss memgraph
<command>` when `pangloss_memgraph` is in `INSTALLED_APPS`.

(Setting up the database is the core command `pangloss setup-database`, which calls
`databases.memgraph.setup.setup_database`.)
"""

import asyncio
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import typer
from pangloss_models.bulk_upload import read_records, upload, validate
from pangloss_models import (
    PanglossBulkLoadError,
    PanglossBulkRecordError,
    PanglossMigrationError,
)
from pangloss_users import current_request_username

from pangloss_memgraph.databases.memgraph.backend import user_exists
from pangloss_memgraph.databases.memgraph.bulk import bulk_ingest, restore
from pangloss_memgraph.databases.memgraph.database import current
from pangloss_memgraph.databases.memgraph.initialise_database import run_statement
from pangloss_memgraph.databases.memgraph.setup import connect, disconnect

cli = typer.Typer(
    name="memgraph", help="Memgraph database commands", no_args_is_help=True
)


def run_connected[T](function: Callable[[], Awaitable[T]]) -> T:
    """Run a coroutine function with the database connected"""

    async def main() -> T:
        await connect()
        try:
            return await function()
        finally:
            await disconnect()

    return asyncio.run(main())


async def show(statement: str) -> list[dict[str, Any]]:
    database = current()
    return await run_statement(
        await database.ensure_driver(),
        database.settings.DATABASE.DATABASE_NAME,
        statement,
    )


@cli.command()
def info() -> None:
    """Show the indexes and constraints in the database"""

    async def collect():
        return {
            "indexes": await show("SHOW INDEX INFO"),
            # (not among those of `SHOW INDEX INFO`)
            "vector_indexes": await show("SHOW VECTOR INDEX INFO"),
            "constraints": await show("SHOW CONSTRAINT INFO"),
        }

    try:
        found = run_connected(collect)
    except Exception as error:
        typer.secho(f"Cannot read the database: {error}", fg="red", err=True)
        raise typer.Exit(1) from error

    typer.secho("Indexes", bold=True)
    for row in found["indexes"]:
        typer.echo(
            f"  {row['index type']}: :{row['label']}"
            + (f"({', '.join(row['property'])})" if row["property"] else "")
        )
    for row in found["vector_indexes"]:
        typer.echo(
            f"  vector (name: {row['index_name']}): {row['label']}({row['property']}), "
            f"dimension {row['dimension']}, metric {row['metric']}"
        )
    typer.secho("Unique constraints", bold=True)
    for row in found["constraints"]:
        typer.echo(
            f"  {row['constraint type']}: :{row['label']}({', '.join(row['properties'])})"
        )


def fail(message: str) -> typer.Exit:
    typer.secho(message, fg="red", err=True)
    return typer.Exit(1)


@cli.command("bulk-load")
def bulk_load(
    ctx: typer.Context,
    file: Path = typer.Argument(
        ..., exists=True, dir_okay=False, help="A JSON Lines file: a record a line"
    ),
    user: str = typer.Option(
        ..., "--user", help="The user the records are written as (they must exist)"
    ),
    concurrency: int = typer.Option(
        4,
        "--concurrency",
        min=1,
        help="How many are written at once, among records of one type (1 for a type whose records refer to each other)",
    ),
    validate_only: bool = typer.Option(
        False, "--validate-only", help="Check the file and write nothing"
    ),
) -> None:
    """Load a file of records into an EMPTY database, several times faster than writing them as usual

    Each line is a JSON object: its "type" (the model) and the fields of that model's `Create`.
    What a record refers to must be earlier in the file, so entities need ids of their own
    (`create_with_id`). The database is put into Memgraph's analytical storage mode for the
    load, with the unique constraints dropped, and put back after, which fails (and keeps the
    database read-only) if the file had a duplicate id or URL. See implementation_docs/large-data.md.
    """
    from pangloss_models import initialise

    project = ctx.obj
    project.import_models()
    initialise()

    # (every record is checked before the database is touched)
    try:
        counts = validate(read_records(file))
    except PanglossBulkRecordError as error:
        raise fail(f"{file}, {error}") from error
    total = sum(counts.values())
    typer.echo(
        f"{total} records: " + ", ".join(f"{n} {name}" for name, n in counts.items())
    )
    if validate_only:
        typer.secho("All are valid; nothing was written", fg="green")
        return

    started = time.monotonic()

    def progress(done: int) -> None:
        if done % 5000 == 0:
            typer.echo(f"  {done} of {total} ...", err=True)

    async def load() -> tuple[dict[str, int], Any]:
        from pangloss_cypher.search_text_worker import after_bulk_load

        if not await user_exists(user):
            raise PanglossBulkLoadError(
                f"There is no user called {user!r}: `pangloss users create` makes one"
            )
        current_request_username.set(user)
        async with bulk_ingest(who=user):
            written = await upload(
                read_records(file), concurrency=concurrency, progress=progress
            )
        # (a load leaves nothing pending for the search text's worker: its rebuild is run here, once the database is
        # back to its usual mode, so that what one record says of another's entity is found)
        try:
            rebuilt = await after_bulk_load()
        except Exception as error:
            raise PanglossBulkLoadError(
                f"The {sum(written.values())} records were written, but the search text was not built ({error}): "
                "run `pangloss search-text rebuild`"
            ) from error
        return written, rebuilt

    try:
        written, rebuilt = run_connected(load)
    except PanglossBulkRecordError as error:
        raise fail(
            f"{file}, {error}\nThe records before it were written, and the database is back to "
            "normal, with what was written so far (nothing is rolled back)."
        ) from error
    except (PanglossBulkLoadError, PanglossMigrationError) as error:
        raise fail(str(error)) from error

    seconds = max(time.monotonic() - started, 0.001)
    typer.secho(
        f"Wrote {sum(written.values())} records in {seconds:.0f} s "
        f"({sum(written.values()) / seconds:.0f} a second)",
        fg="green",
    )
    if rebuilt is not None:
        typer.echo(
            f"Search text built: {rebuilt.nodes:,} nodes of their own text, "
            f"{rebuilt.entities:,} entities of what others say of them ({rebuilt.seconds:.1f} s)"
        )


@cli.command("bulk-recover")
def bulk_recover() -> None:
    """Put the database back after a bulk load that stopped, or left duplicates

    Switches Memgraph back to its usual mode, makes the unique constraints again and the text
    index, and removes the lock. If the data has a duplicate, says which constraint it is, and
    leaves the lock: remove the duplicate, and run this again.
    """
    try:
        run_connected(restore)
    except (PanglossBulkLoadError, PanglossMigrationError) as error:
        raise fail(str(error)) from error
    typer.secho("The database is back to normal", fg="green")


@cli.command()
def refold() -> None:
    """(Deprecated) Write the folded label (`label_folded`, which the text index is on) of every node from its label

    What the models write has it already, and so does a migration, after a change by hand (`RunCypher`, `RunPython`)
    as well. Only a query of your own, run outside both, leaves labels without it. Searches find "Zürich" for `zurich`
    by it.
    """
    from pangloss_memgraph.databases.memgraph.folding import refold as refold_labels

    typer.secho(
        "`pangloss memgraph refold` is deprecated: migrations keep the folded labels up to date. "
        "It is only needed after a query of your own that set labels",
        fg="yellow",
        err=True,
    )
    done = run_connected(refold_labels)
    typer.secho(f"Folded the labels of {done} nodes", fg="green")
