"""The worker's recompute query (`pangloss_cypher.search_text_worker.saying_query()`), measured on the made-up world of
`load.py` (800,000 nodes; run `built.py prepare` first, for Pangloss's `HeadNode(id)` index). The query is the kit's,
made from models that say what the world holds: a `Person` with aliases, a `Naming` whose `first_name` and
`family_name` say text of the person it names (`named`), and the library's `IdentificationFromText` (`target`).

Timed: the saying query for a chunk of 100 ordinary people (the worker's chunk; people 1,000 to 1,099, none of the
hundred named most), and for the most named person (`p0`, about 1,300 saying nodes); then the whole of `recompute`'s
reads (the state, the saying nodes) and the words worked out in Python, as the worker does them, without the write.
Median of five runs after a first.

    docker start pangloss-memgraph-fulltext
    .venv/bin/python notes/fulltext-search/recompute.py
"""

import statistics
import time
from typing import Annotated

from neo4j import GraphDatabase
from pangloss_core import BaseSettings
from pangloss_memgraph import MemgraphDatabaseSettings
from pydantic import AnyHttpUrl


class Settings(BaseSettings[MemgraphDatabaseSettings]):
    PROJECT_NAME: str = "recompute"
    BACKEND_CORS_ORIGINS: list = []
    INSTALLED_APPS: list[str] = ["pangloss_memgraph", "pangloss_library"]
    STORAGE: str | None = "pangloss_memgraph:storage"
    DATABASE: MemgraphDatabaseSettings = MemgraphDatabaseSettings(
        DB_URL="bolt://localhost:7710", DB_USERNAME="test", DB_PASSWORD="test", DATABASE_NAME="memgraph"
    )
    INTERFACE_LANGUAGES: list[str] = ["en"]
    ENTITY_BASE_URL: AnyHttpUrl = AnyHttpUrl("http://localhost:8000/entity/")
    AUTHJWT_SECRET_KEY: str = "a secret for the measuring, of a decent length"


Settings()

from pangloss_cypher import search_text_worker  # noqa: E402
from pangloss_cypher.named_entities import held_fields  # noqa: E402
from pangloss_library import IdentificationFromText  # noqa: E402
from pangloss_memgraph.databases.memgraph.dialect import MemgraphDialect  # noqa: E402
from pangloss_models import Document, Entity, Searchable, initialise  # noqa: E402
from pangloss_models import search_text as declared  # noqa: E402


class Person(Entity):
    aliases: Annotated[list[str], Searchable()] = []


class Naming(Document):
    named: Person
    first_name: Annotated[str | None, Searchable(of="named")] = None
    family_name: Annotated[str | None, Searchable(of="named")] = None


class Factoid(Document):
    namings: list[Naming]
    identified: list[IdentificationFromText[Person]]


initialise()
# (the query asks the dialect of the storage in use: the Memgraph one, without connecting the kit)
search_text_worker.dialect = MemgraphDialect  # type: ignore[assignment]
QUERY = search_text_worker.saying_query()
says = declared.says_of()
PARAMS = {
    "held": held_fields(),
    "relations": sorted({s.relation for s in says}),
    "models": sorted({s.model for s in says}),
}

driver = GraphDatabase.driver("bolt://localhost:7710", auth=("test", "test"))


def timed(ids: list[str], runs: int = 6) -> tuple[float, int]:
    times = []
    rows = 0
    for _ in range(runs):
        t = time.perf_counter()
        with driver.session() as s:
            found = list(s.run(QUERY, ids=ids, **PARAMS))
        times.append((time.perf_counter() - t) * 1000)
        rows = len(found)
    return statistics.median(times[1:]), rows


def whole(ids: list[str], runs: int = 6) -> float:
    """The reads of `recompute` and its words in Python, as the worker does them (nothing written)"""
    times = []
    for _ in range(runs):
        t = time.perf_counter()
        with driver.session() as s:
            list(s.run(search_text_worker.STATE_QUERY, ids=ids))
            said: dict[str, list[tuple[list[str], bool]]] = {}
            for row in s.run(QUERY, ids=ids, **PARAMS):
                texts = [v for v in row["said"].values() if isinstance(v, str)]
                said.setdefault(row["id"], []).append((texts, row["published"]))
            for entity in said.values():
                search_text_worker.text_of(entity)
        times.append((time.perf_counter() - t) * 1000)
    return statistics.median(times[1:])


if __name__ == "__main__":
    print(QUERY)
    print(PARAMS)
    ordinary = [f"p{i}" for i in range(1000, 1100)]
    hot = ["p0"]
    for name, ids in (("100 ordinary people", ordinary), ("the most named person", hot)):
        ms, rows = timed(ids)
        print(f"| {name} | {ms:.1f} ms | {rows:,} saying nodes | {whole(ids):.1f} ms |")
    with driver.session() as s:
        print(s.run("PROFILE " + QUERY, ids=hot, **PARAMS).data()[:40])


def server_ms(ids: list[str]) -> float:
    """The server's own time of the query (the sum of `PROFILE`'s absolute times), without the transfer of the rows"""
    with driver.session() as s:
        rows = s.run("PROFILE " + QUERY, ids=ids, **PARAMS).data()
    return sum(float(str(r["ABSOLUTE TIME"]).split()[0] or 0) for r in rows if str(r["ABSOLUTE TIME"]).strip())
