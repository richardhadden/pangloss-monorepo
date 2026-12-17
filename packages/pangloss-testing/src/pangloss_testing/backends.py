"""The backends a live test may run on, and which one is under test (`PANGLOSS_TEST_BACKEND`)

A run may give each xdist worker a database of its own (`PANGLOSS_TEST_DATABASE_PER_WORKER=1`, as `run_tests.sh`
does): worker `gw0` has the usual one (7687, 7693), worker `gwN` the one on `SHARD_PORTS[name] + N`, started in Docker
if it is not there; at most `MOST_SHARDS + 1` workers, and a port held by anything else is refused (`check_port`). Without it every worker has the usual database, and the tests that use it run one after the
other on one worker (`database_group`)."""

import dataclasses
import importlib
import os
import sys
import tempfile
from pathlib import Path
from typing import IO, Any


@dataclasses.dataclass(frozen=True)
class BackendUnderTest:
    name: str
    storage: str
    database_module: str
    settings_class: str
    uri: str
    username: str
    password: str
    database: str
    image: str
    port: int
    container_environment: dict[str, str]
    container_command: list[str]
    # (more of the environment of a shard's container: Docker's memory is shared by them all)
    shard_environment: dict[str, str] = dataclasses.field(default_factory=dict)

    @property
    def auth(self) -> tuple[str, str]:
        return (self.username, self.password)

    def on_shard(self, shard: int) -> "BackendUnderTest":
        """The same backend on the database of shard `shard` (0 is the usual one)"""
        if shard == 0:
            return self
        port = SHARD_PORTS[self.name] + shard
        return dataclasses.replace(
            self,
            uri=f"bolt://localhost:{port}",
            port=port,
            container_environment=self.container_environment | self.shard_environment,
        )

    @property
    def container_name(self) -> str:
        """(the name of a container the tests start: `docker rm -f` it if a run was killed and left it)"""
        return f"pangloss-test-{self.name}-{self.port}"

    def module(self, name: str) -> Any:
        return importlib.import_module(f"{self.database_module}.{name}")

    @property
    def settings_type(self) -> Any:
        return getattr(self.module("settings"), self.settings_class)


BACKENDS = {
    "memgraph": BackendUnderTest(
        name="memgraph",
        storage="pangloss_memgraph:storage",
        database_module="pangloss_memgraph.databases.memgraph",
        settings_class="MemgraphDatabaseSettings",
        uri="bolt://localhost:7687",
        username="test",
        password="test",
        database="memgraph",
        image="memgraph/memgraph-mage:3.14.0",
        port=7687,
        container_environment={"MEMGRAPH_USER": "test", "MEMGRAPH_PASSWORD": "test"},
        container_command=[
            "--log-level=WARNING",
            "--also-log-to-stderr=true",
            "--storage-properties-on-edges=true",
            "--experimental-enabled=commit-lock-narrowing",
        ],
    ),
    "neo4j": BackendUnderTest(
        name="neo4j",
        storage="pangloss_neo4j:storage",
        database_module="pangloss_neo4j.databases.neo4j",
        settings_class="Neo4jDatabaseSettings",
        uri="bolt://localhost:7693",
        username="neo4j",
        password="test-password",
        database="neo4j",
        image="neo4j:2026.10.1",
        port=7693,
        container_environment={"NEO4J_AUTH": "neo4j/test-password"},
        container_command=[],
        shard_environment={
            "NEO4J_server_memory_heap_initial__size": "512m",
            "NEO4J_server_memory_heap_max__size": "1g",
            "NEO4J_server_memory_pagecache_size": "256m",
        },
    ),
}


# The ports of the other shards' databases are these plus the number of the shard, 1 to `MOST_SHARDS` (7711 to 7729
# for Memgraph, 7741 to 7759 for Neo4j): clear of the ports the docs give (7687-7699, 7731, 7732) and of each other,
# so a run with many workers on one backend cannot take the other's ports
SHARD_PORTS = {"memgraph": 7710, "neo4j": 7740}
MOST_SHARDS = 19


def _shard_ranges_apart() -> None:
    taken: dict[int, str] = {}
    for name, base in SHARD_PORTS.items():
        for port in range(base + 1, base + MOST_SHARDS + 1):
            if port in taken or port in (b.port for b in BACKENDS.values()):
                raise AssertionError(
                    f"The shard ports of {name} and {taken.get(port, 'a usual database')} overlap at {port}"
                )
            taken[port] = name


_shard_ranges_apart()


class TooManyWorkers(RuntimeError):
    pass


class PortTaken(RuntimeError):
    """A database's port is held by something that is not that database of this harness"""


class DatabaseInUse(RuntimeError):
    """Another run of the tests is using the same test database"""


def database_per_worker() -> bool:
    return os.environ.get("PANGLOSS_TEST_DATABASE_PER_WORKER") == "1"


def check_worker_count(workers: int) -> None:
    """Refuse a run with a database for each worker that would have more workers than there are shard ports"""
    if database_per_worker() and workers > MOST_SHARDS + 1:
        raise TooManyWorkers(
            f"With PANGLOSS_TEST_DATABASE_PER_WORKER=1 a run has at most {MOST_SHARDS + 1} workers (a database "
            f"each, on ports {', '.join(f'{base + 1}-{base + MOST_SHARDS}' for base in SHARD_PORTS.values())}): "
            f"{workers} were asked for. Give -n {MOST_SHARDS + 1} or fewer."
        )


def shard() -> int:
    """The shard of this process: the number of its xdist worker when each has a database, else 0"""
    if not database_per_worker():
        return 0
    worker = os.environ.get("PYTEST_XDIST_WORKER", "gw0")
    number = int(worker.removeprefix("gw"))
    check_worker_count(number + 1)
    return number


@dataclasses.dataclass(frozen=True)
class PortHolder:
    """A running Docker container that publishes a port"""

    name: str
    image: str


def _repository(image: str) -> str:
    return image.rsplit(":", 1)[0] if ":" in image.rsplit("/", 1)[-1] else image


def check_port_holders(
    backend: BackendUnderTest, holders: list[PortHolder], listening: bool
) -> None:
    """Refuse `backend`'s port when it is held by something else: a container of another image (another backend's
    shard, say), or, on a shard's port, anything but the container this harness starts there (`container_name`).
    `holders` are the running containers that publish the port; `listening`, whether anything answers on it. (The
    usual databases, 7687 and 7693, may be any container of the backend's image: they are often started by hand.)"""
    usual = BACKENDS[backend.name].port == backend.port
    for holder in holders:
        if _repository(holder.image) != _repository(backend.image):
            raise PortTaken(
                f"Port {backend.port}, wanted for the test {backend.name}, is held by the container {holder.name!r} "
                f"of {holder.image}, not {backend.image}: stop it, or run with fewer workers"
            )
        if not usual and holder.name != backend.container_name:
            raise PortTaken(
                f"Port {backend.port}, wanted for the test {backend.name} of a worker, is held by the container "
                f"{holder.name!r}, which this harness did not start (the one it starts is {backend.container_name!r}): "
                "stop it, or give it another port"
            )
    if not holders and listening and not usual:
        raise PortTaken(
            f"Port {backend.port}, wanted for the test {backend.name} of a worker, is held by something that is not "
            "a container of this harness: stop it, or give it another port"
        )


def check_port(backend: BackendUnderTest) -> None:
    """`check_port_holders` with what Docker and the port say now; nothing is checked when Docker is not running
    (nothing can be started then either)"""
    import socket

    try:
        import docker

        client = docker.from_env()
        client.ping()
    except Exception:
        return
    try:
        holders = [
            PortHolder(container.name, container.attrs["Config"]["Image"])
            for container in client.containers.list()
            if any(
                binding.get("HostPort") == str(backend.port)
                for bindings in (container.ports or {}).values()
                for binding in bindings or []
            )
        ]
    finally:
        client.close()
    with socket.socket() as probe:
        probe.settimeout(1)
        listening = probe.connect_ex(("localhost", backend.port)) == 0
    check_port_holders(backend, holders, listening)


def backend_named(name: str) -> BackendUnderTest:
    """A backend on this process's database"""
    return BACKENDS[name].on_shard(shard())


def under_test() -> BackendUnderTest:
    name = os.environ.get("PANGLOSS_TEST_BACKEND", "memgraph")
    if name not in BACKENDS:
        raise ValueError(
            f"PANGLOSS_TEST_BACKEND={name!r} is not a backend: one of {', '.join(BACKENDS)}"
        )
    return backend_named(name)


def database_group(item) -> str:
    """The xdist group of a test that uses the database: one group for all of them when there is one database, so
    they run one after the other; when each worker has its own, one for each module (its module-scoped fixtures are
    made once), or what the module names as `DATABASE_GROUP` (modules that share something else, such as a second
    database on a fixed port, run on one worker)"""
    if not database_per_worker():
        return "db"
    module = getattr(item, "module", None)
    named = getattr(module, "DATABASE_GROUP", None)
    return named or item.nodeid.split("::")[0]


# (the claims this process holds, by port: kept open, and so held, until the process ends)
_CLAIMS: dict[int, IO[str]] = {}


def claim_database(backend: BackendUnderTest, directory: Path | None = None) -> None:
    """Claim the test database on `backend`'s port for this process, for as long as it runs; `DatabaseInUse`, naming
    the other, if another process holds it. Two runs of the tests on one database (two terminals, two agents) empty
    it under each other: a write of one then finds its user gone (`PanglossUserNotFoundError`, after a conflict with
    the other's delete) or its nodes gone. A claim is a lock on a file in the temporary directory (`directory`), which
    the system lets go of when the process ends, however it ends"""
    if backend.port in _CLAIMS:
        return
    try:
        import fcntl
    except ImportError:  # (not on Windows: nothing is claimed there)
        return
    path = (directory or Path(tempfile.gettempdir())) / (
        f"pangloss-test-database-{backend.port}.lock"
    )
    handle = path.open("a+")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        handle.seek(0)
        holder = handle.read().strip() or "another process"
        handle.close()
        raise DatabaseInUse(
            f"The test {backend.name} on port {backend.port} is in use by another run of the tests ({holder}): "
            "the two would empty it under each other. Wait for it to end, or give this run databases of its own"
        ) from None
    handle.seek(0)
    handle.truncate()
    handle.write(f"pid {os.getpid()}: {' '.join(sys.argv)[:300]}")
    handle.flush()
    _CLAIMS[backend.port] = handle
