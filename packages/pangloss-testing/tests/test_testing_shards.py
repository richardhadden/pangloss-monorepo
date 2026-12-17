"""Which database a worker of a test run has (`pangloss_testing.backends`)"""

from types import SimpleNamespace

import pytest
from pangloss_testing.backends import (
    BACKENDS,
    MOST_SHARDS,
    DatabaseInUse,
    SHARD_PORTS,
    PortHolder,
    PortTaken,
    TooManyWorkers,
    backend_named,
    check_port_holders,
    claim_database,
    check_worker_count,
    database_group,
    shard,
)


def test_without_a_database_per_worker_every_worker_has_the_usual_one(monkeypatch):
    monkeypatch.delenv("PANGLOSS_TEST_DATABASE_PER_WORKER", raising=False)
    monkeypatch.setenv("PYTEST_XDIST_WORKER", "gw3")
    assert shard() == 0
    assert backend_named("memgraph") == BACKENDS["memgraph"]
    assert database_group(SimpleNamespace(nodeid="a/test_x.py::test_y")) == "db"


def test_with_a_database_per_worker_each_has_its_own_port(monkeypatch):
    monkeypatch.setenv("PANGLOSS_TEST_DATABASE_PER_WORKER", "1")
    monkeypatch.setenv("PYTEST_XDIST_WORKER", "gw0")
    assert backend_named("memgraph").uri == "bolt://localhost:7687"

    monkeypatch.setenv("PYTEST_XDIST_WORKER", "gw2")
    memgraph, neo4j = backend_named("memgraph"), backend_named("neo4j")
    assert (memgraph.uri, memgraph.port) == ("bolt://localhost:7712", 7712)
    assert (neo4j.uri, neo4j.port) == ("bolt://localhost:7742", 7742)
    assert memgraph.container_name == "pangloss-test-memgraph-7712"
    # (a shard's Neo4j is given less memory: Docker's is shared by them all)
    assert neo4j.container_environment["NEO4J_AUTH"] == "neo4j/test-password"
    assert "NEO4J_server_memory_heap_max__size" in neo4j.container_environment
    assert (
        "NEO4J_server_memory_heap_max__size"
        not in BACKENDS["neo4j"].container_environment
    )


def test_with_a_database_per_worker_the_tests_are_grouped_by_module_or_as_the_module_says(
    monkeypatch,
):
    monkeypatch.setenv("PANGLOSS_TEST_DATABASE_PER_WORKER", "1")
    plain = SimpleNamespace(nodeid="a/test_x.py::test_y", module=SimpleNamespace())
    named = SimpleNamespace(
        nodeid="a/test_z.py::test_y", module=SimpleNamespace(DATABASE_GROUP="bulk")
    )
    assert database_group(plain) == "a/test_x.py"
    assert database_group(named) == "bulk"


def test_the_shard_ports_of_the_backends_do_not_overlap():
    ports = {
        name: set(range(base + 1, base + MOST_SHARDS + 1))
        for name, base in SHARD_PORTS.items()
    }
    assert not ports["memgraph"] & ports["neo4j"]
    assert not (ports["memgraph"] | ports["neo4j"]) & {7687, 7688, 7693, 7694}


def test_more_workers_than_shard_ports_are_refused(monkeypatch):
    monkeypatch.setenv("PANGLOSS_TEST_DATABASE_PER_WORKER", "1")
    check_worker_count(MOST_SHARDS + 1)
    with pytest.raises(TooManyWorkers, match=f"at most {MOST_SHARDS + 1} workers"):
        check_worker_count(MOST_SHARDS + 2)
    monkeypatch.setenv("PYTEST_XDIST_WORKER", f"gw{MOST_SHARDS + 1}")
    with pytest.raises(TooManyWorkers):
        shard()
    # (with one database for all, any number)
    monkeypatch.delenv("PANGLOSS_TEST_DATABASE_PER_WORKER")
    check_worker_count(100)


def test_a_shard_port_held_by_another_backend_or_by_something_else_is_refused(
    monkeypatch,
):
    monkeypatch.setenv("PANGLOSS_TEST_DATABASE_PER_WORKER", "1")
    monkeypatch.setenv("PYTEST_XDIST_WORKER", "gw1")
    neo4j, memgraph = backend_named("neo4j"), backend_named("memgraph")
    mage = BACKENDS["memgraph"].image

    # (its own container, or nothing: well)
    check_port_holders(memgraph, [PortHolder(memgraph.container_name, mage)], True)
    check_port_holders(memgraph, [], False)
    # (another backend's database on the port: the failure seen as an error of authentication)
    with pytest.raises(PortTaken, match="memgraph/memgraph-mage"):
        check_port_holders(
            neo4j, [PortHolder("pangloss-test-memgraph-7741", mage)], True
        )
    # (the same image, but not a container of this harness)
    with pytest.raises(PortTaken, match="did not start"):
        check_port_holders(memgraph, [PortHolder("someones-scratch", mage)], True)
    # (something not in Docker)
    with pytest.raises(PortTaken, match="not a container"):
        check_port_holders(memgraph, [], True)


def test_the_usual_databases_may_be_any_container_of_their_image(monkeypatch):
    monkeypatch.delenv("PANGLOSS_TEST_DATABASE_PER_WORKER", raising=False)
    neo4j, memgraph = backend_named("neo4j"), backend_named("memgraph")
    check_port_holders(
        neo4j, [PortHolder("elastic_stonebraker", "neo4j:2026.10.1")], True
    )
    check_port_holders(memgraph, [], True)
    with pytest.raises(PortTaken):
        check_port_holders(neo4j, [PortHolder("x", BACKENDS["memgraph"].image)], True)


def test_a_database_another_process_has_claimed_is_refused(tmp_path):
    import subprocess
    import sys
    import textwrap

    memgraph = BACKENDS["memgraph"]
    # (a second claim by the same process is no claim at all: the fixtures of several packages ask)
    holder = subprocess.Popen(
        [
            sys.executable,
            "-c",
            textwrap.dedent(
                f"""
                import pathlib, sys, time
                from pangloss_testing.backends import BACKENDS, claim_database
                claim_database(BACKENDS["memgraph"], pathlib.Path({str(tmp_path)!r}))
                claim_database(BACKENDS["memgraph"], pathlib.Path({str(tmp_path)!r}))
                print("claimed", flush=True)
                sys.stdin.read()
                """
            ),
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert holder.stdout.readline().strip() == "claimed"
        from pangloss_testing import backends

        claims = dict(backends._CLAIMS)
        backends._CLAIMS.clear()
        try:
            with pytest.raises(DatabaseInUse, match=f"pid {holder.pid}"):
                claim_database(memgraph, tmp_path)
        finally:
            backends._CLAIMS.clear()
            backends._CLAIMS.update(claims)
    finally:
        holder.communicate("")
    # (and once that process has ended, it is free)
    claims = dict(backends._CLAIMS)
    backends._CLAIMS.clear()
    try:
        claim_database(memgraph, tmp_path)
        assert memgraph.port in backends._CLAIMS
    finally:
        backends._CLAIMS[memgraph.port].close()
        backends._CLAIMS.clear()
        backends._CLAIMS.update(claims)
