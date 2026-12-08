"""`pangloss search-text status`, `rebuild` and `worker`: the search text a storage keeps beside labels
(implementation_docs/search-text.md, "As built: step 3"). Only where the storage has it (the Cypher backends)."""

import asyncio
import datetime
from typing import Any

import typer

from pangloss_cli.merges import run_connected
from pangloss_cli.project import fail

cli = typer.Typer(
    name="search-text",
    no_args_is_help=True,
    help="The text a search of a class reads beside labels (Searchable)",
)


def operation(name: str) -> Any:
    from pangloss_core import storage_of

    found = getattr(storage_of().operations, name, None)
    if found is None:
        fail(f"The storage {storage_of().name} keeps no search text")
    return found


def when(at: float | None) -> str:
    if at is None:
        return "never"
    return datetime.datetime.fromtimestamp(at, datetime.UTC).isoformat(
        timespec="seconds"
    )


@cli.command("status")
def status_command(ctx: typer.Context) -> None:
    """What the worker has to do, whether one is running, and whether a rebuild is due and why: the declarations have
    changed since the search text was last rebuilt, or a migration was applied since (then `pangloss search-text
    rebuild`)"""
    found = run_connected(ctx, lambda: operation("search_text_status")())
    typer.echo(f"waiting: {found.pending:,} documents ({found.claimed:,} claimed)")
    if found.pending:
        typer.echo(f"oldest: {when(found.oldest)}")
    typer.echo(f"worker: {'running' if found.worker else 'none running'}")
    typer.echo(f"last rebuilt: {when(found.rebuilt_at)}")
    if found.rebuild_due:
        typer.echo(f"rebuild due: {found.reason} (pangloss search-text rebuild)")
    else:
        typer.echo("rebuild due: no")


@cli.command("rebuild")
def rebuild_command(ctx: typer.Context) -> None:
    """Write all the search text again: the text of each node's own fields, and what other nodes say of each entity;
    then note the declarations it was written for. Safe to run again, and beside a running server"""
    shown: dict[str, int] = {}

    def progress(stage: str, done: int, of: int) -> None:
        # (a line every tenth of the way, and at the end)
        step = max(1, of // 10)
        if done == of or done // step != shown.get(stage, -1):
            shown[stage] = done // step
            typer.echo(f"{stage}: {done:,} of {of:,}")

    done = run_connected(ctx, lambda: operation("search_text_rebuild")(progress))
    typer.echo(
        f"own text: {done.nodes:,} nodes looked at, {done.folded:,} written or taken away; "
        f"arriving text: {done.entities:,} entities worked out, {done.arriving:,} written or taken away "
        f"({done.seconds:.1f} s)"
    )


@cli.command("worker")
def worker_command(
    ctx: typer.Context,
    once: bool = typer.Option(False, "--once", help="Do what is waiting now, and stop"),
) -> None:
    """Run the worker that keeps what other nodes say of each entity, until stopped (Ctrl-C): for a deployment whose
    server does not run it (`SEARCH_TEXT_WORKER_IN_SERVER = False`). One runs at a time on a database"""
    if once:
        done = run_connected(ctx, lambda: operation("search_text_run_pending")())
        if done is None:
            fail("Another worker is running: nothing was done")
        typer.echo(f"{done:,} documents done")
        return

    async def run() -> None:
        try:
            await operation("search_text_worker")()
        except asyncio.CancelledError:
            pass

    try:
        run_connected(ctx, run)
    except KeyboardInterrupt:
        typer.echo("stopped")
