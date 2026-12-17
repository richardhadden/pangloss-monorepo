"""A rebuild: every vector of a part (or of every part) computed again into a new generation, the profiles that weigh
them combined once from all of them, one switch, and the old generations dropped (`pangloss vectors rebuild`, the admin job
`vectors_rebuild`). A search meanwhile reads the generation in use, whole, until the switch.

Only one rebuild runs on a database at a time: it holds a lease (`PGVectorsRebuild`), taken under the backend's lock
(`ensure_lock`, `lock`) so that two cannot take it at once, renewed while it runs, and given up at the end. A second
rebuild is refused (`VectorsRebuildBusy`, which names who holds it and since when); a lease that was not given up (the
process stopped) runs out after `LEASE_SECONDS`. (Two rebuilds at once would take the same generation numbers.)

**Nor does it run beside a batch of the worker** (`worker.py`): once it holds the lease, which stops the worker from
claiming more, it waits until the batch the worker has in hand is done (the mark of it on the `PGVectorsWorker` node is
taken off), or the mark has run out (the worker stopped), and takes it off itself. Both are under the same lock.
Marks made meanwhile are worked after the switch, against the new generation.

(implementation_docs/vectors.md, "Rebuild and status")
"""

import asyncio
import contextlib
import dataclasses
import datetime
import os
import socket
import time
import uuid
from collections.abc import AsyncGenerator, Callable, Iterable
from typing import Any

from pangloss_core import backend
from pangloss_models import PanglossRuntimeError

from pangloss_vectors import store
from pangloss_vectors.parts import Part, VectorRow, part, parts, profiles
from pangloss_vectors.settings import graph_sees
from pangloss_vectors.status import Rebuilding, part_reasons, unavailable

LEASE = "PGVectorsRebuild"
LOCK_KEY = "pangloss_vectors.rebuild"
# (the node of the worker's lease, which holds the mark of the batch it has in hand: `worker.py`)
WORKER = "PGVectorsWorker"
# (seconds a lease holds unless renewed; it is renewed four times as often)
LEASE_SECONDS = 60.0

type Progress = Callable[[int, int, str], None]


class VectorsRebuildBusy(PanglossRuntimeError):
    """Another rebuild holds the lease of this database: a rebuild does not run beside it"""


@dataclasses.dataclass(frozen=True)
class PartRebuilt:
    part: str
    generation: int
    count: int
    seconds: float
    dropped: int
    """Vectors of older generations deleted"""


@dataclasses.dataclass(frozen=True)
class ProfileRebuilt:
    profile: str
    generation: int
    count: int
    seconds: float
    dropped: int
    why: str
    """`"with the X part"`, or why it was combined again alone (its weights changed, it was never built)"""


@dataclasses.dataclass
class Rebuilt:
    """What a rebuild did"""

    parts: list[PartRebuilt] = dataclasses.field(default_factory=list)
    profiles: list[ProfileRebuilt] = dataclasses.field(default_factory=list)
    skipped: dict[str, str] = dataclasses.field(default_factory=dict)
    """What was not done, and why: by `part <name>` or `profile <name>`"""
    seconds: float = 0.0


# ---------------------------------------------------------------------------
# The lease
# ---------------------------------------------------------------------------


TAKE_QUERY = f"""
MERGE (l:{LEASE} {{key: 'rebuild'}})
RETURN l.holder AS holder, l.by AS by, l.since AS since, l.until AS until
"""

HOLD_QUERY = f"""
MATCH (l:{LEASE} {{key: 'rebuild'}})
SET l.holder = $me, l.by = $by, l.since = $since, l.until = $until
"""

RENEW_QUERY = f"""
MATCH (l:{LEASE} {{key: 'rebuild'}}) WHERE l.holder = $me
SET l.until = $until
RETURN count(l) AS kept
"""

BATCHES_QUERY = f"""
MATCH (w:{WORKER}) WHERE w.batch_until IS NOT NULL
RETURN w.batch_until AS until
"""

# (a mark that ran out: the worker that made it, if it is still at work, finds at its next renewal that it lost it)
TAKE_OFF_BATCHES_QUERY = f"""
MATCH (w:{WORKER}) WHERE w.batch_until IS NOT NULL AND w.batch_until < $now
REMOVE w.batch, w.batch_until
"""

# (a lease that has run out is no rebuild: its process stopped)
RUNNING_QUERY = f"""
MATCH (l:{LEASE} {{key: 'rebuild'}}) WHERE l.holder IS NOT NULL AND l.until > $now
RETURN l.by AS by, l.since AS since
"""

HELD_QUERY = f"""
MATCH (l:{LEASE} {{key: 'rebuild'}}) WHERE l.holder = $me
RETURN l.holder AS holder
"""

GIVE_UP_QUERY = f"""
MATCH (l:{LEASE} {{key: 'rebuild'}}) WHERE l.holder = $me
REMOVE l.holder, l.by, l.since, l.until
"""


async def running(tx: Any) -> Rebuilding | None:
    """The rebuild running now, if one is, in a read of the caller's (`status.status`): the holder of a lease that
    has not run out"""
    record = await (await tx.run(RUNNING_QUERY, now=time.time())).single()
    if record is None:
        return None
    since = datetime.datetime.fromtimestamp(record["since"] or 0, datetime.UTC)
    return Rebuilding(record["by"] or "another rebuild", since)


def _who() -> str:
    from pangloss_users import current_request_username

    user = current_request_username.get()
    where = f"process {os.getpid()} on {socket.gethostname()}"
    # (a command, or a job, is no user's: the default name says nothing)
    return f"{user} ({where})" if user and user != "pangloss_default_user" else where


class Lease:
    """The lease of one rebuild"""

    def __init__(self, seconds: float = LEASE_SECONDS) -> None:
        self.id = str(uuid.uuid4())
        self.seconds = seconds
        self.lost = False

    async def take(self) -> None:
        """Take the lease, or raise `VectorsRebuildBusy` naming who holds it"""
        current = backend.current()
        await current.ensure_lock(LOCK_KEY)
        database = current.database()
        now = time.time()

        @database.write_transaction
        async def take(tx: Any) -> tuple[str, float] | None:
            await current.lock(tx, LOCK_KEY)
            record = await (await tx.run(TAKE_QUERY)).single()
            if (
                record is not None
                and record["holder"] not in (None, self.id)
                and (record["until"] or 0) > now
            ):
                return record["by"] or "another rebuild", record["since"] or now
            await (
                await tx.run(
                    HOLD_QUERY,
                    me=self.id,
                    by=_who(),
                    since=now,
                    until=now + self.seconds,
                )
            ).consume()
            return None

        held = await take()
        if held is not None:
            by, since = held
            when = datetime.datetime.fromtimestamp(since, datetime.UTC).strftime(
                "%Y-%m-%d %H:%M:%S UTC"
            )
            raise VectorsRebuildBusy(
                f"Another rebuild of the vectors is running on this database: {by}, since {when}. Wait for it to "
                f"finish (a rebuild that was stopped gives the lease up after {self.seconds:g} s)"
            )

    async def renew(self) -> bool:
        database = backend.current().database()

        @database.write_transaction
        async def renew(tx: Any) -> bool:
            record = await (
                await tx.run(RENEW_QUERY, me=self.id, until=time.time() + self.seconds)
            ).single()
            return bool(record and record["kept"])

        return await renew()

    async def give_up(self) -> None:
        database = backend.current().database()

        @database.write_transaction
        async def give_up(tx: Any) -> None:
            await (await tx.run(GIVE_UP_QUERY, me=self.id)).consume()

        await give_up()

    async def wait_for_the_worker(self, poll: float = 0.05) -> None:
        """Wait until the worker has no batch in hand (it claims no more while the lease is held): until its mark of
        the batch is taken off, or has run out, when it is taken off here"""
        current = backend.current()
        database = current.database()

        @database.write_transaction
        async def look(tx: Any) -> bool:
            await current.lock(tx, LOCK_KEY)
            now = time.time()
            busy = [
                r["until"]
                async for r in await tx.run(BATCHES_QUERY)
                if r["until"] >= now
            ]
            if busy:
                return True
            await (await tx.run(TAKE_OFF_BATCHES_QUERY, now=now)).consume()
            return False

        while await look():
            self.check()
            await asyncio.sleep(poll)

    async def held_in(self, tx: Any) -> None:
        """In a write transaction of the rebuild: raise if the lease is no longer this rebuild's (another took it once
        it ran out), under the backend's lock that a rebuild takes it under, so that the answer holds until commit"""
        current = backend.current()
        await current.lock(tx, LOCK_KEY)
        record = await (await tx.run(HELD_QUERY, me=self.id)).single()
        if record is None:
            self.lost = True
            self.check()

    def check(self) -> None:
        """Raise if the lease was lost (it ran out, and another rebuild took it)"""
        if self.lost:
            raise VectorsRebuildBusy(
                "The rebuild's lease ran out and another rebuild took it: this one stopped"
            )

    @contextlib.asynccontextmanager
    async def kept(self) -> AsyncGenerator[None]:
        """Renewed in the background while the block runs; given up after it"""

        async def keep() -> None:
            while True:
                await asyncio.sleep(self.seconds / 4)
                try:
                    if not await self.renew():
                        self.lost = True
                        return
                except Exception:  # noqa: BLE001
                    # (tried again at the next beat: the lease holds for four)
                    continue

        task = asyncio.create_task(keep())
        try:
            yield
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
            await self.give_up()


# ---------------------------------------------------------------------------
# A rebuild
# ---------------------------------------------------------------------------


def _named(names: list[str]) -> str:
    """`"the class part"`, `"the class and graph parts"`"""
    if len(names) == 1:
        return f"the {names[0]} part"
    return f"the {', '.join(names[:-1])} and {names[-1]} parts"


async def _rebuild_parts(
    made: list[Part],
    lease: Lease,
    done: Rebuilt,
    combined_now: set[str],
    progress: Progress | None,
    steps: int,
) -> None:
    """A new generation of each of these parts, written one after another, with what each keeps (`Part.kept`); then
    each profile that weighs any of them combined once, from all their new generations (and the generation in use of
    a part it weighs that is not among them: `rebuild` has left out a part one of whose profiles weighs a part that
    is due, `_held_back`); then one switch to all of them; then the older generations dropped"""
    first = await store.next_generation()
    # (numbers given out here, as `next_generation` cannot: a part that wrote nothing, and kept nothing, leaves no
    # trace of its number)
    generations = {p.name: first + n for n, p in enumerate(made)}
    built: list[store.Built] = []
    part_seconds: dict[str, float] = {}
    for step, rebuilt in enumerate(made, start=1):
        if progress is not None:
            progress(step, steps, f"the {rebuilt.name} part")
        started = time.monotonic()
        generation = generations[rebuilt.name]
        written = 0

        async def write(
            rows: Iterable[VectorRow], name=rebuilt.name, g=generation
        ) -> None:
            nonlocal written
            lease.check()
            written += await store.write_generation(name, g, rows)

        await rebuilt.rebuild(write)
        # (what the part worked out over every item and its refresh needs, kept with the generation before the switch:
        # `Part.kept`, optional)
        kept = getattr(rebuilt, "kept", None)
        text = kept() if callable(kept) else None
        if text is not None:
            lease.check()
            await store.keep(rebuilt.name, generation, text)
        part_seconds[rebuilt.name] = time.monotonic() - started
        built.append(
            store.Built(
                rebuilt.name,
                generation,
                written,
                signature=store.part_signature(rebuilt),
                graph_sees=graph_sees(),
            )
        )
    names = [p.name for p in made]
    weighing = sorted(
        {profile for name in names for profile in store.profiles_weighing(name)}
    )
    using = {b.part: b.generation for b in built}
    combined: list[tuple[store.Combined, float, list[str]]] = []
    if progress is not None:
        progress(steps, steps, "the profiles")
    for offset, profile_name in enumerate(weighing, start=first + len(made)):
        lease.check()
        begun = time.monotonic()
        made_profile = await store.combine(profile_name, offset, using=using)
        weighed = [name for name in names if name in made_profile.weights]
        combined.append((made_profile, time.monotonic() - begun, weighed))
    lease.check()
    await store.switch(built, [made_profile for made_profile, _, _ in combined])
    for made_part in built:
        begun = time.monotonic()
        dropped = await store.drop_older(made_part.part, made_part.generation)
        done.parts.append(
            PartRebuilt(
                made_part.part,
                made_part.generation,
                made_part.count,
                round(part_seconds[made_part.part] + time.monotonic() - begun, 3),
                dropped,
            )
        )
    for made_profile, seconds, weighed in combined:
        begun = time.monotonic()
        gone = await store.drop_older_profile(
            made_profile.profile, made_profile.generation
        )
        done.profiles.append(
            ProfileRebuilt(
                made_profile.profile,
                made_profile.generation,
                made_profile.count,
                round(seconds + time.monotonic() - begun, 3),
                gone,
                f"with {_named(weighed)}",
            )
        )
        combined_now.add(made_profile.profile)


def _behind(
    weights: dict[str, float],
    found: store.States,
    sees: str,
    rebuilt_now: Iterable[str] = (),
) -> list[str]:
    """The parts a profile weighs (but those `rebuilt_now`) that are due for a rebuild themselves (`part_reasons`):
    combined from their vectors in use, the profile would be of what they made before (perhaps of another
    dimension, which `store.combine` refuses). A part never built, or one the backend cannot build, is not"""
    leaving_out = set(rebuilt_now)
    return [
        p
        for p in sorted(weights)
        if p not in leaving_out
        and p in found.parts
        and unavailable(part(p)) is None
        and part_reasons(part(p), found.parts[p], sees)
    ]


def _due(name: str, found: store.States, sees: str) -> bool:
    """Whether a part that has been built is due for a rebuild (`part_reasons`)"""
    return name in found.parts and bool(
        part_reasons(part(name), found.parts[name], sees)
    )


def _first(
    why: str, behind: list[str], weighs: str = "it weighs", together: bool = False
) -> str:
    """Why a profile (or a part it weighs) was skipped: the part the profile weighs that has to be rebuilt first. Or
    `together` with it, where the part skipped is due itself: neither can be rebuilt alone (each would be held back
    by the other), so what is said to run is the whole rebuild"""
    if together:
        return (
            f"{why}, but the {', '.join(behind)} part {weighs} is due for a rebuild too, and neither can be "
            "rebuilt without the other: rebuild them together (pangloss vectors rebuild)"
        )
    return (
        f"{why}, but the {', '.join(behind)} part {weighs} has to be rebuilt first "
        f"(pangloss vectors rebuild --part {behind[0]})"
    )


def _held_back(
    available: list[Part], found: store.States, sees: str, done: Rebuilt
) -> list[Part]:
    """Of the parts to be rebuilt, those that can be: not one that a profile weighs which also weighs a part that is
    due for a rebuild and not among them (`_behind`). Such a profile cannot be combined (from that part's vectors in
    use, perhaps of another dimension, `store.combine` refuses), and a part cannot be switched to without every
    profile that weighs it (`store.switch`): the part and the profile are skipped, and said (found measuring step 9:
    a part rebuilt alone raised `VectorLengthError` where the class part was due). Where the part held back is due
    itself, the other could not be rebuilt alone either, and what is said is to rebuild them together"""
    kept = list(available)
    while True:
        names = [p.name for p in kept]
        held = {}
        for made in kept:
            for profile_name in store.profiles_weighing(made.name):
                behind = _behind(
                    profiles()[profile_name], found, sees, rebuilt_now=names
                )
                if behind:
                    held.setdefault(made.name, (profile_name, behind))
        if not held:
            return kept
        for name, (profile_name, behind) in held.items():
            weighed = [n for n in names if n in profiles()[profile_name]]
            due = [n for n in weighed if _due(n, found, sees)]
            done.skipped[f"part {name}"] = _first(
                f"the profile {profile_name} weighs it",
                behind,
                "that profile weighs",
                together=name in due,
            )
            done.skipped.setdefault(
                f"profile {profile_name}",
                _first(
                    f"it weighs {_named(weighed)}, which was to be rebuilt",
                    behind,
                    together=bool(due),
                ),
            )
        kept = [p for p in kept if p.name not in held]


def _recombine_reason(
    name: str, weights: dict[str, float], state: store.ProfileState | None
) -> str | None:
    """Why a profile not combined in this rebuild is combined again alone: it was never built, or its weights or
    dimension are not those of its state"""
    lay = store.layout(name, weights)
    if state is None:
        return "it had never been built"
    if dict(state.weights) != dict(lay.weights):
        return "its weights changed"
    if state.dimension != lay.dimension:
        return "its dimension changed"
    return None


async def _recombine(name: str, why: str, lease: Lease, done: Rebuilt) -> None:
    lease.check()
    begun = time.monotonic()
    made = await store.combine(name, await store.next_generation())
    lease.check()
    await store.switch(None, [made])
    gone = await store.drop_older_profile(name, made.generation)
    done.profiles.append(
        ProfileRebuilt(
            name,
            made.generation,
            made.count,
            round(time.monotonic() - begun, 3),
            gone,
            why,
        )
    )


async def rebuild(
    part_name: str | None = None, *, progress: Progress | None = None
) -> Rebuilt:
    """Rebuild one part (`part_name`) or every registered part, in the order of their names: a new generation of the
    vectors of each, then each profile that weighs one of them combined once from all the new generations, then one
    switch to all of them, then the older generations dropped. Then each profile not combined so whose weights or
    dimension are not those it was built with (or that was never built) is combined again from the parts in use.
    A profile one of whose other parts is due for a rebuild itself is combined in neither case: it is skipped, and
    `skipped` says which part to rebuild first; a part it weighs is then not rebuilt either (it could not be switched
    to without the profile), and is said too. A part whose `requires` the backend lacks is skipped and said.
    Raises `VectorsRebuildBusy` if another rebuild is running; waits for a batch the worker has in hand to be done"""
    started = time.monotonic()
    names = [part(part_name).name] if part_name is not None else list(parts())
    done = Rebuilt()
    lease = Lease()
    await lease.take()
    async with lease.kept():
        await lease.wait_for_the_worker()
        # (each transaction that writes what the rebuild makes asks first, in itself, whether the lease is still this
        # one's: one that ran out and was taken by another rebuild, before the renewal noticed, writes nothing over
        # the other's, though both may have been given the same generation numbers)
        with store.guarded_by(lease.held_in):
            combined_now: set[str] = set()
            available: list[Part] = []
            for name in names:
                made = part(name)
                why_not = unavailable(made)
                if why_not is not None:
                    done.skipped[f"part {name}"] = why_not
                    continue
                available.append(made)
            found = await store.states()
            sees = graph_sees()
            available = _held_back(available, found, sees, done)
            steps = len(available) + 1
            if available:
                await _rebuild_parts(
                    available, lease, done, combined_now, progress, steps
                )
            elif progress is not None:
                progress(steps, steps, "the profiles")
            found = await store.states()
            for name, weights in profiles().items():
                # (one skipped above, as a part it weighs is due, is said once)
                if (
                    name in combined_now
                    or f"profile {name}" in done.skipped
                    or not weights
                ):
                    continue
                why = _recombine_reason(name, weights, found.profiles.get(name))
                if why is None:
                    continue
                behind = _behind(weights, found, sees)
                if behind:
                    done.skipped[f"profile {name}"] = _first(why, behind)
                    continue
                await _recombine(name, why, lease, done)
    done.seconds = round(time.monotonic() - started, 3)
    return done
