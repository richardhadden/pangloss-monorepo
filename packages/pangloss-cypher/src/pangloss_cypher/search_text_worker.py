"""The worker that keeps `search_arriving` and `search_public` on entities, the rebuild of all the search text, and its
status (implementation_docs/search-text.md, "As built: step 3"). The core's first worker: the apps' (vectors,
criteria) are the pattern.

**What is kept.** On an entity of a class text can be said of (`pangloss_models.search_text.target_classes`):
`search_arriving`, the distinct folded words that nodes with `Searchable(of=...)` say of it, from every document
that is not deleted, published or not; `search_public`, the same from published documents alone, written only where
it differs from `search_arriving` (an empty text where nothing published says anything). An entity with no arriving
words has neither. The words are sorted, so that the same words are the same text and nothing is written again.

**What is said of an entity** (`recompute`): from the entity, back along forward edges of a field through any chain
of wrappers (reified relations, alternatives, conjunctions, semantic spaces) by the fields in which they hold what
they are made for (`named_entities.held_fields`), to a node whose `type` is the class of a `Says` and whose edge of
its relation starts the chain. Whatever the wrappers are: a toolchain's suggestion not yet confirmed counts, each of
several candidates counts, a denied or hypothetical space counts. An edge the server computes is not followed
(`fragments.asserted`: a `MatchesCriteria`'s `target` is what the criteria found, not what the document says), nor an
edge of no field (`fragments.model_edge`).

**The work** is left by writes (`pangloss_cypher.pending`, the kind `search_text`, `search_text.kinds_of`): a create,
update, delete, undelete, a change of publication or review status of a head of a class that can hold a node that
says text (`holding_heads`), an update's mark keeping what its tree referred to before; and a merge, its batches, its
undoing and a relink, which mark the two entities themselves (`search_text.mark_said_of`). For each head claimed, the
entities of the target classes its tree refers to now, those its mark kept of before, and the head itself if it is
one, are worked out again.

**One writer at a time.** Each transaction that writes the text (a batch of the worker, a batch of a rebuild) takes the
backend's lock `search_text` first (`backend.lock`), so no two of them read and write the same entity at once: on Neo4j,
which reads what is committed, a later one waits and then reads what the first wrote; on Memgraph the later is made to
run again. One worker works on a database at a time (a lease on `PGSearchText {key: "worker"}`); a rebuild beside a
running worker is safe, as each of its transactions takes the lock too.

The words are written with plain Cypher: no `PGUpdate`, no new version, no write event (nothing that other workers
would follow: no field changed)."""

import asyncio
import dataclasses
import logging
import time
import uuid
from collections.abc import Callable, Iterable, Sequence
from typing import Any

from pangloss_core import backend
from pangloss_models import hooks
from pangloss_models import search_text as declared

from pangloss_cypher import fragments, pending, search_text
from pangloss_cypher.named_entities import held_fields
from pangloss_cypher.transactions import current, dialect

logger = logging.getLogger("pangloss.search_text")

KIND = search_text.KIND
# The label of the worker's lease (`{key: "worker"}`) and of what the last rebuild left (`{key: "state"}`)
LABEL = "PGSearchText"
WORKER_KEY = "worker"
STATE_KEY = "state"
# The backend's lock that each transaction writing the text takes (`backend.lock`)
LOCK_KEY = "search_text"


@dataclasses.dataclass
class Settings:
    batch: int = 200
    """Heads claimed at once"""
    entities: int = 100
    """Entities worked out again in one transaction"""
    lease: float = 30.0
    """Seconds a claim, and the worker's lease, hold unless renewed"""
    idle: float = 10.0
    """Seconds between looks for work when nothing wakes the worker"""


@dataclasses.dataclass
class Stats:
    batches: int = 0
    heads: int = 0
    entities: int = 0
    """Entities worked out again"""
    written: int = 0
    """Of those, the ones whose text changed (and was written)"""
    failures: int = 0
    last_batch_at: float | None = None


# --- what is said of entities -----------------------------------------------------------------------------------------


def _said_fields() -> list[str]:
    """The properties of the saying nodes to read (every field of every `Says`), each checked as a name"""
    names = sorted({field for says in declared.says_of() for field in says.fields})
    for name in names:
        fragments.property_name(
            name
        )  # (refused if it cannot be the name of a property)
    return names


def saying_query() -> str:
    """The nodes that say text of each entity of `$ids`, with the text and whether the document is deleted or
    published. From the entity by its id, back through wrappers, to the saying node: one query of a bounded shape
    whatever the number of saying nodes"""
    head = fragments.head_of("s", "s_head")
    fields = _said_fields()
    said = "s {" + ", ".join(f".{name}" for name in fields) + "}" if fields else "{}"
    return f"""
        UNWIND $ids AS vid
        MATCH (v:PGIndexableNode {{id: vid}})
        MATCH held = (v){dialect().through_wrappers("w", backwards=True)}(x)
        WHERE all(hop IN relationships(held) WHERE type(hop) IN $held AND {fragments.asserted("hop")})
        MATCH (x)<-[e]-(s:PGIndexableNode)
        WHERE type(e) IN $relations AND s.type IN $models
          AND {fragments.forward("e")} AND {fragments.asserted("e")}
        {head.match}
        RETURN vid AS id, s.id AS node, s.type AS type, type(e) AS relation, {said} AS said,
               {fragments.deleted(str(head))} AS deleted, {fragments.published(head)} AS published
    """


STATE_QUERY = """
UNWIND $ids AS vid
MATCH (v:PGIndexableNode {id: vid})
WHERE v:Entity
RETURN v.id AS id, v.type AS type, v.search_arriving AS arriving, v.search_public AS public
"""

WRITE_QUERY = """
UNWIND $rows AS row
MATCH (v:PGIndexableNode {id: row.id})
SET v.search_arriving = row.arriving, v.search_public = row.public
"""


@dataclasses.dataclass(frozen=True)
class Text:
    """What an entity keeps of what is said of it"""

    arriving: str | None
    public: str | None


def text_of(said: Iterable[tuple[list[str], bool]]) -> Text:
    """The two properties, from the texts each saying node gives with whether its document is published (those of a
    deleted document are not given): the distinct folded words, sorted; `public` only where it differs (an empty
    text where nothing published says anything); neither with no words"""
    everything: list[str] = []
    published: list[str] = []
    for texts, is_published in said:
        everything += texts
        if is_published:
            published += texts
    arriving = sorted(declared.words(everything))
    if not arriving:
        return Text(None, None)
    public = sorted(declared.words(published))
    return Text(" ".join(arriving), None if public == arriving else " ".join(public))


def _texts(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return [item for item in value if isinstance(item, str)]
    return [value] if isinstance(value, str) else []


async def recompute(tx: Any, ids: Iterable[Any]) -> tuple[int, int]:
    """Work out again what is said of each entity of `ids` (in the open transaction), and write the two properties of
    those whose text changed. An id that is not an entity is passed over. Gives how many entities were worked out and
    how many written"""
    asked = sorted({str(id) for id in ids})
    if not asked:
        return 0, 0
    now: dict[str, Text] = {}
    types: dict[str, str] = {}
    async for row in await tx.run(STATE_QUERY, ids=asked):
        now[row["id"]] = Text(row["arriving"], row["public"])
        types[row["id"]] = row["type"]
    if not now:
        return 0, 0

    says = {(s.model, s.relation): s for s in declared.says_of()}
    said: dict[str, dict[tuple[str, str], tuple[list[str], bool]]] = {
        id: {} for id in now
    }
    if says:
        result = await tx.run(
            saying_query(),
            ids=sorted(now),
            held=held_fields(),
            relations=sorted({s.relation for s in says.values()}),
            models=sorted({s.model for s in says.values()}),
        )
        async for row in result:
            entry = says.get((row["type"], row["relation"]))
            entity = row["id"]
            if entry is None or row["deleted"] or types[entity] not in entry.targets:
                continue
            texts = [
                text
                for field in entry.fields
                for text in _texts((row["said"] or {}).get(field))
            ]
            # (a node reached twice, by two ways through wrappers, counts once)
            said[entity][(row["node"], row["relation"])] = (texts, row["published"])

    rows = []
    for entity, was in now.items():
        text = text_of(said[entity].values())
        if text != was:
            rows.append(
                {"id": entity, "arriving": text.arriving, "public": text.public}
            )
    if rows:
        await (await tx.run(WRITE_QUERY, rows=rows)).consume()
    return len(now), len(rows)


# --- which entities a batch of heads concerns -------------------------------------------------------------------------

# (two queries: each finds its nodes by an index. What is computed is not "said": `asserted`)
REFERRED_QUERIES = tuple(
    f"""
    UNWIND $ids AS hid
    MATCH (node:{label} {{{key}: hid}})
    RETURN node.id AS id, node.type AS type,
           [(node)-[edge]->(entity:Entity)
            WHERE {fragments.forward("edge")} AND {fragments.asserted("edge")} AND entity.type IN $targets
            | entity.id] AS refs
    """
    for label, key in (("HeadNode", "id"), ("PGIndexableNode", "head_node_id"))
)


async def entities_of_heads(tx: Any, head_ids: Sequence[str]) -> list[str]:
    """The entities to work out again for these heads: those of the target classes that any node of each head's tree
    refers to now (through wrappers too: the entity at the end of a wrapper's edge is referred to by the wrapper, a
    node of the tree), those the head's mark kept of before an update, and the head itself if it is one of a target
    class (a merge marks the entities)"""
    targets = sorted(declared.target_classes())
    if not targets or not head_ids:
        return []
    found: set[str] = set()
    for index, query in enumerate(REFERRED_QUERIES):
        async for row in await tx.run(query, ids=list(head_ids), targets=targets):
            found.update(str(ref) for ref in row["refs"])
            if index == 0 and row["type"] in targets:
                found.add(str(row["id"]))
    kept = await pending.before_of(tx, KIND, head_ids)
    before = {ref for b in kept.values() for ref in b.refs} - found
    if before:
        found |= set(await search_text.entities_said_of(tx, before))
    return sorted(found)


# --- the lock and the lease -------------------------------------------------------------------------------------------


async def ensure_lock() -> None:
    await backend.current().ensure_lock(LOCK_KEY)


async def lock(tx: Any) -> None:
    await backend.current().lock(tx, LOCK_KEY)


TAKE_LEASE_QUERY = f"""
MERGE (w:{LABEL} {{key: $key}})
WITH w
WHERE w.holder IS NULL OR w.holder = $me OR w.until < $now
SET w.holder = $me, w.until = $until
RETURN w.holder AS holder
"""

GIVE_UP_LEASE_QUERY = f"""
MATCH (w:{LABEL} {{key: $key}})
WHERE w.holder = $me
REMOVE w.holder, w.until
"""


class Worker:
    """The worker of a process: `run` (a background task of the server, `pangloss search-text worker`), or
    `run_once` (`--once`, the tests)"""

    def __init__(self, settings: Settings | None = None):
        self.settings = settings or Settings()
        self.id = str(uuid.uuid4())
        self.stats = Stats()
        self._wake: asyncio.Event | None = None
        self._loop: asyncio.AbstractEventLoop | None = None

    # -- waking --

    def wake(self) -> None:
        if self._wake is not None and self._loop is not None:
            self._loop.call_soon_threadsafe(self._wake.set)

    @staticmethod
    def concerns(model: type) -> bool:
        name = getattr(model, "__name__", None)
        return name in declared.holding_heads() or name in declared.target_classes()

    def listen(self, event: hooks.WriteEvent) -> None:
        """(`hooks.after_write`) a write that may have left work (a merge's is of the entities): wake up"""
        if self.concerns(event.model):
            self.wake()

    def marked(self, model: type) -> None:
        """(`hooks.work_marked`) a head was marked by something that is not a write (its publication changed)"""
        if self.concerns(model):
            self.wake()

    # -- the lease --

    async def take_lease(self) -> bool:
        """Whether this worker is the one that works (it takes the lease, or renews it)"""

        async def take(tx: Any) -> bool:
            now = time.time()
            result = await tx.run(
                TAKE_LEASE_QUERY,
                key=WORKER_KEY,
                me=self.id,
                now=now,
                until=now + self.settings.lease,
            )
            return await result.single() is not None

        return await current().run_write(take)

    async def give_up_lease(self) -> None:
        async def give(tx: Any) -> None:
            await (
                await tx.run(GIVE_UP_LEASE_QUERY, key=WORKER_KEY, me=self.id)
            ).consume()

        await current().run_write(give)

    # -- a batch --

    async def process_batch(self) -> int:
        """Claim a batch of pending heads and work out again what is said of the entities they concern; the claims are
        completed in the transaction of the last writes, and given back if anything fails. Gives how many heads were
        claimed (0: none pending)"""
        settings = self.settings
        database = current()

        async def claim(tx: Any) -> list[tuple[str, str]]:
            return await pending.claim(tx, KIND, settings.batch, settings.lease)

        claimed = await database.run_write(claim)
        if not claimed:
            return 0
        head_ids = [head_id for head_id, _ in claimed]
        try:

            async def read(tx: Any) -> list[str]:
                return await entities_of_heads(tx, head_ids)

            entities = await database.run_read(read)
            chunks = [
                entities[at : at + settings.entities]
                for at in range(0, len(entities), settings.entities)
            ] or [[]]
            done = written = 0
            for index, chunk in enumerate(chunks):
                last = index == len(chunks) - 1

                async def write(
                    tx: Any, chunk: list[str] = chunk, last: bool = last
                ) -> tuple[int, int]:
                    await lock(tx)
                    counted = await recompute(tx, chunk)
                    if last:
                        await pending.complete(tx, KIND, claimed)
                    return counted

                counted = await database.run_write(write)
                done += counted[0]
                written += counted[1]
        except BaseException:
            # (given back, to be tried again: a claim not completed would wait for its lease to run out)
            try:

                async def release(tx: Any) -> None:
                    await pending.release(tx, KIND, head_ids)

                await database.run_write(release)
            except Exception:
                logger.exception("Could not give back the claims of a failed batch")
            raise
        stats = self.stats
        stats.batches += 1
        stats.heads += len(claimed)
        stats.entities += done
        stats.written += written
        stats.last_batch_at = time.time()
        logger.debug(
            "Search text: %s heads, %s entities worked out, %s written",
            len(claimed),
            done,
            written,
        )
        return len(claimed)

    async def drain(self) -> int:
        """Do every batch there is now, while this worker holds the lease. Gives how many heads were done"""
        # (the node of the lock, made once for each turn: the tests empty the database between them)
        await ensure_lock()
        done = 0
        while True:
            claimed = await self.process_batch()
            if not claimed:
                return done
            done += claimed
            if not await self.take_lease():
                return done

    async def run_once(self) -> int | None:
        """Take the lease, do all the work pending now, and give the lease up. None, and nothing done, if another
        worker holds the lease"""
        if not await self.take_lease():
            return None
        try:
            return await self.drain()
        finally:
            await self.give_up_lease()

    async def run(self, settings: Any = None) -> None:
        """Runs until cancelled (a `BackgroundTask`): woken at once by a write that concerns it, and looking every
        `idle` seconds besides"""
        self._loop = asyncio.get_running_loop()
        self._wake = asyncio.Event()
        hooks.after_write.append(self.listen)
        hooks.work_marked.append(self.marked)
        try:
            while not await self.take_lease():
                await asyncio.sleep(self.settings.idle)
            batch, delay = self.settings.batch, 1.0
            while True:
                self._wake.clear()
                try:
                    await self.drain()
                except Exception:
                    # (the claims were given back. Smaller batches meet fewer writes; the size grows back as they go)
                    self.stats.failures += 1
                    self.settings.batch = max(10, self.settings.batch // 2)
                    logger.warning(
                        "Search text: a batch failed; trying again in %.0f s, %s heads at a time",
                        delay,
                        self.settings.batch,
                        exc_info=True,
                    )
                    await asyncio.sleep(delay)
                    delay = min(delay * 2, 60.0)
                    continue
                delay = 1.0
                self.settings.batch = batch
                try:
                    await asyncio.wait_for(self._wake.wait(), self.settings.idle)
                except TimeoutError:
                    pass
                while not await self.take_lease():
                    await asyncio.sleep(self.settings.idle)
        finally:
            for listeners, listener in (
                (hooks.after_write, self.listen),
                (hooks.work_marked, self.marked),
            ):
                if listener in listeners:
                    listeners.remove(listener)
            self._wake = None
            self._loop = None
            try:
                await self.give_up_lease()
            except Exception:
                logger.debug("The lease was not given up", exc_info=True)


# The worker of this process (the server's background task; `run_pending`)
worker = Worker()


async def run_worker(settings: Any = None) -> None:
    """(The server's `BackgroundTask`, `pangloss search-text worker`) the worker of this process, until cancelled"""
    await worker.run(settings)


async def run_pending() -> int | None:
    """Do all the work pending now (`pangloss search-text worker --once`, tests and scripts). None if another worker
    holds the lease (nothing is done)"""
    return await worker.run_once()


# --- the rebuild ------------------------------------------------------------------------------------------------------


@dataclasses.dataclass
class Rebuilt:
    folded: int = 0
    """Nodes whose `search_folded` was written (or taken away: its class has no field of its own text now, or they
    are empty)"""
    arriving: int = 0
    """Entities whose `search_arriving` or `search_public` was written (or taken away)"""
    nodes: int = 0
    """Nodes of classes with their own text, looked at"""
    entities: int = 0
    """Entities of target classes, worked out again"""
    digest: str = ""
    seconds: float = 0.0


type Progress = Callable[[str, int, int], None]
"""Told as a rebuild goes: what it is doing (`"own text"`, `"arriving text"`, `"stale"`), how many of how many"""


IDS_OF_CLASS_QUERY = "MATCH (n:{label}) WHERE n.type = $type RETURN n.id AS id"

FOLDED_READ_QUERY = """
UNWIND $ids AS id
MATCH (n:PGIndexableNode {id: id})
RETURN n.id AS id, n.search_folded AS folded, {said} AS said
"""

# (only where it is still what was read: a write of the node meanwhile wrote it as its values are now)
FOLDED_WRITE_QUERY = """
UNWIND $rows AS row
MATCH (n:PGIndexableNode {id: row.id})
WHERE coalesce(n.search_folded, '') = coalesce(row.was, '')
SET n.search_folded = row.folded
"""

STALE_FOLDED_QUERY = f"""
MATCH (n:PGIndexableNode)
WHERE n.{search_text.SEARCH_FOLDED} IS NOT NULL AND NOT n.type IN $classes
RETURN n.id AS id
"""

STALE_ARRIVING_QUERY = f"""
MATCH (n:PGIndexableNode)
WHERE (n.{search_text.SEARCH_ARRIVING} IS NOT NULL OR n.{search_text.SEARCH_PUBLIC} IS NOT NULL)
  AND NOT (n:Entity AND n.type IN $targets)
RETURN n.id AS id
"""

REMOVE_QUERY = f"""
UNWIND $ids AS id
MATCH (n:PGIndexableNode {{id: id}})
REMOVE n.{search_text.SEARCH_FOLDED}
"""

REMOVE_ARRIVING_QUERY = f"""
UNWIND $ids AS id
MATCH (n:PGIndexableNode {{id: id}})
REMOVE n.{search_text.SEARCH_ARRIVING}, n.{search_text.SEARCH_PUBLIC}
"""

# (a rebuild clears the mark a migration left, `mark_stale`)
STORE_STATE_QUERY = f"""
MERGE (s:{LABEL} {{key: $key}})
SET s.digest = $digest, s.rebuilt_at = $at
REMOVE s.stale
"""

MARK_STALE_QUERY = f"""
MERGE (s:{LABEL} {{key: $key}})
SET s.stale = true
"""


async def _read_ids(query: str, **params: Any) -> list[str]:
    async def read(tx: Any) -> list[str]:
        return [str(row["id"]) async for row in await tx.run(query, **params)]

    return await current().run_read(read)


def _chunks(ids: Sequence[str], size: int) -> list[Sequence[str]]:
    return [ids[at : at + size] for at in range(0, len(ids), size)]


async def _rebuild_own(model: type, ids: Sequence[str], size: int) -> int:
    """`search_folded` of the nodes of a class, from their stored values. Gives (looked at, written)"""
    fields = declared.own_fields(model)
    for name in fields:
        fragments.property_name(name)
    said = "n {" + ", ".join(f".{name}" for name in fields) + "}"
    query = FOLDED_READ_QUERY.replace("{said}", said)
    written = 0
    for chunk in _chunks(ids, size):

        async def write(tx: Any, chunk: Sequence[str] = chunk) -> int:
            rows = []
            async for row in await tx.run(query, ids=list(chunk)):
                text = declared.own_text(model, row["said"] or {})
                if text != row["folded"]:
                    rows.append({"id": row["id"], "was": row["folded"], "folded": text})
            if rows:
                await (await tx.run(FOLDED_WRITE_QUERY, rows=rows)).consume()
            return len(rows)

        written += await current().run_write(write)
    return written


async def rebuild(progress: Progress | None = None, batch: int = 500) -> Rebuilt:
    """Write all the search text again, for the whole database: `search_folded` of every node of a class with fields
    of its own text (from its stored values), taken away from any node that has it and should not; `search_arriving`
    and `search_public` of every entity of a target class, taken away from any node that is not one; then the digest of
    the declarations (`pangloss_models.search_text.digest`) is stored, which `status` compares. In batches, each a
    transaction of its own; safe to run twice, and beside a running worker (each of its batches takes the lock the
    worker's do). Pending marks are left for the worker"""
    began = time.monotonic()
    done = Rebuilt(digest=declared.digest())
    await ensure_lock()

    # (a) each node's own text
    own = declared.classes_with_own_fields()
    by_class = {
        model: await _read_ids(
            IDS_OF_CLASS_QUERY.replace("{label}", fragments.label(model.__name__)),
            type=model.__name__,
        )
        for model in own
    }
    total = sum(len(ids) for ids in by_class.values())
    looked = 0
    for model, ids in by_class.items():
        done.folded += await _rebuild_own(model, ids, batch)
        looked += len(ids)
        done.nodes += len(ids)
        if progress is not None:
            progress("own text", looked, total)
    stale = await _read_ids(STALE_FOLDED_QUERY, classes=[m.__name__ for m in own])
    for chunk in _chunks(stale, batch):

        async def remove(tx: Any, chunk: Sequence[str] = chunk) -> None:
            await (await tx.run(REMOVE_QUERY, ids=list(chunk))).consume()

        await current().run_write(remove)
    done.folded += len(stale)

    # (b) what arrives at each entity
    targets = sorted(declared.target_classes())
    entities: list[str] = []
    for name in targets:
        entities += await _read_ids(
            IDS_OF_CLASS_QUERY.replace("{label}", fragments.label(name)), type=name
        )
    size = max(1, min(batch, worker.settings.entities))
    for index, chunk in enumerate(_chunks(entities, size)):

        async def write(tx: Any, chunk: Sequence[str] = chunk) -> tuple[int, int]:
            await lock(tx)
            return await recompute(tx, chunk)

        counted = await current().run_write(write)
        done.entities += counted[0]
        done.arriving += counted[1]
        if progress is not None:
            progress(
                "arriving text", min((index + 1) * size, len(entities)), len(entities)
            )
    stale = await _read_ids(STALE_ARRIVING_QUERY, targets=targets)
    for chunk in _chunks(stale, batch):

        async def remove_arriving(tx: Any, chunk: Sequence[str] = chunk) -> None:
            await lock(tx)
            await (await tx.run(REMOVE_ARRIVING_QUERY, ids=list(chunk))).consume()

        await current().run_write(remove_arriving)
    done.arriving += len(stale)
    if progress is not None:
        progress("stale", len(stale), len(stale))

    await _store_state(done.digest)
    done.seconds = time.monotonic() - began
    return done


async def after_bulk_load(progress: Progress | None = None) -> Rebuilt | None:
    """The rebuild's work at the end of a bulk load (`pangloss memgraph bulk-load`, `pangloss neo4j bulk-load`), which
    leaves nothing pending for the worker: run when the database is back to its usual mode (on Memgraph a rebuild
    cannot run in analytical mode, which has no lock to take). None, and nothing done, when the models declare no
    search text"""
    if not declares_anything():
        return None
    return await rebuild(progress)


async def _store_state(digest: str) -> None:
    async def store(tx: Any) -> None:
        await (
            await tx.run(
                STORE_STATE_QUERY, key=STATE_KEY, digest=digest, at=time.time()
            )
        ).consume()

    await current().run_write(store)


# --- the status -------------------------------------------------------------------------------------------------------


@dataclasses.dataclass
class Status:
    pending: int
    """Heads waiting for the worker"""
    claimed: int
    """Of those, the ones a worker has claimed"""
    oldest: float | None
    """When the oldest was marked (seconds since the epoch)"""
    worker: bool
    """Whether a worker holds the lease"""
    digest: str
    """The digest of what the models declare now"""
    stored_digest: str | None
    """The digest the last rebuild stored (None: never rebuilt)"""
    rebuilt_at: float | None
    """When (seconds since the epoch)"""
    rebuild_due: bool
    """Whether what is stored may be incomplete or stale until `pangloss search-text rebuild`: the declarations have
    changed since the last rebuild, or a migration was applied since, or there was never one and there is data"""
    reason: str | None = None
    """Why a rebuild is due, in words (`CHANGED`, `MIGRATED`, `NEVER`), None when none is"""
    why: str | None = None
    """The same as a name (`"changed"`, `"migrated"`, `"never"`: the keys of `REASONS`), for an interface to say in
    its own words"""


# Why a rebuild is due (`Status.reason`, and by name `Status.why`)
CHANGED = "the declarations of search text have changed since the last rebuild"
MIGRATED = "a migration was applied since the last rebuild"
NEVER = "the search text was never built, and the database has data"
REASONS = {"changed": CHANGED, "migrated": MIGRATED, "never": NEVER}


READ_STATE_QUERY = f"""
OPTIONAL MATCH (s:{LABEL} {{key: $state}})
OPTIONAL MATCH (w:{LABEL} {{key: $worker}})
RETURN s.digest AS digest, s.rebuilt_at AS rebuilt_at, s.stale AS stale, w.holder AS holder, w.until AS until
"""

ANY_OF_CLASS_QUERY = "MATCH (n:{label}) RETURN n.id AS id LIMIT 1"

ANY_STORED_QUERY = f"""
MATCH (n:PGIndexableNode)
WHERE n.{search_text.SEARCH_FOLDED} IS NOT NULL OR n.{search_text.SEARCH_ARRIVING} IS NOT NULL
   OR n.{search_text.SEARCH_PUBLIC} IS NOT NULL
RETURN n.id AS id LIMIT 1
"""


def declares_anything() -> bool:
    """Whether the models declare any search text (a field of a class's own text, or text said of an entity)"""
    return bool(declared.classes_with_own_fields() or declared.says_of())


def concerned_classes() -> list[str]:
    """The classes whose nodes a rebuild writes to: those with their own text, those whose nodes say text, and those
    text is said of"""
    return sorted(
        {model.__name__ for model in declared.classes_with_own_fields()}
        | {says.model for says in declared.says_of()}
        | set(declared.target_classes())
    )


async def nothing_to_rebuild() -> bool:
    """Whether a rebuild would find nothing to write: no node of a class concerned, and no node with any of the three
    properties (a fresh database, or one with none of these classes yet)"""

    async def read(tx: Any) -> bool:
        for name in concerned_classes():
            query = ANY_OF_CLASS_QUERY.replace("{label}", fragments.label(name))
            if await (await tx.run(query)).single() is not None:
                return False
        return await (await tx.run(ANY_STORED_QUERY)).single() is None

    return await current().run_read(read)


async def status(store_if_fresh: bool = True) -> Status:
    """What the worker has to do, whether a worker holds the lease, and whether a rebuild is due: a migration was
    applied since the last rebuild (`after_migrate` marked the state stale), or the digest the last rebuild stored is
    not today's (compared whatever today's models declare: a digest of none differs from any other, so markers all
    taken away are a rebuild due, which takes away what they left). With none stored, a project whose models declare no
    search text needs none; and one whose database has nothing to rebuild (`nothing_to_rebuild`: a new project) counts
    as rebuilt, and, with `store_if_fresh`, has today's digest stored at once, so that it is never told a rebuild is
    due"""
    digest = declared.digest()

    async def read(tx: Any) -> tuple[dict[str, Any], dict[str, Any]]:
        counted = await pending.count(tx, KIND)
        record = await (
            await tx.run(READ_STATE_QUERY, state=STATE_KEY, worker=WORKER_KEY)
        ).single()
        return counted, dict(record) if record else {}

    counted, state = await current().run_read(read)
    stored = state.get("digest")
    rebuilt_at = state.get("rebuilt_at")
    reason: str | None = None
    if stored is None:
        if not declares_anything():
            pass
        elif await nothing_to_rebuild():
            if store_if_fresh:
                await _store_state(digest)
                stored, rebuilt_at = digest, time.time()
        else:
            reason = NEVER
    elif state.get("stale"):
        reason = MIGRATED
    elif stored != digest:
        reason = CHANGED
    until = state.get("until")
    return Status(
        pending=counted.get("pending") or 0,
        claimed=counted.get("claimed") or 0,
        oldest=counted.get("oldest"),
        worker=state.get("holder") is not None
        and until is not None
        and until >= time.time(),
        digest=digest,
        stored_digest=stored,
        rebuilt_at=rebuilt_at,
        rebuild_due=reason is not None,
        reason=reason,
        why=next((name for name, said in REASONS.items() if said == reason), None),
    )


async def after_migrate(changed: bool) -> None:
    """After `pangloss migrate` has applied migrations (`changed`: one of them changes data or models, not only indexes
    and constraints), for models that declare search text: a database with nothing to rebuild has today's digest stored
    (so a project migrated from its start always has one, and a later removal of every marker is a digest that
    differs); otherwise, if `changed`, the state is marked stale (`stale: true` on `PGSearchText {key: "state"}`, which a
    rebuild clears): a migration that moves or renames a marked field's values leaves `search_folded` as it was, and
    which do is not told apart. Nothing for models that declare none"""
    if not declares_anything():
        return
    if await nothing_to_rebuild():
        await _store_state(declared.digest())
        return
    if not changed:
        return

    async def mark(tx: Any) -> None:
        await (await tx.run(MARK_STALE_QUERY, key=STATE_KEY)).consume()

    await current().run_write(mark)


def models_say_text() -> bool:
    """Whether the models say text of any entity, so that there is work for a worker"""
    return bool(declared.says_of())
