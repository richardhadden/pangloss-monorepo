"""`pangloss memgraph bulk-load`, end to end: a project made in a temporary directory, the real
`pangloss` command, and the Memgraph that `test_bulk_load.py` has (port 7691, started if it is not
there)."""

import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import neo4j
import pytest

from .helpers import BULK_URI

# (the bulk load tests share the Memgraph on 7691: one worker runs them all, `pangloss_testing.backends.database_group`)
DATABASE_GROUP = "memgraph-bulk"

pytestmark = pytest.mark.usefixtures("bulk_memgraph")


SETTINGS = """
    from pangloss_core import BaseSettings
    from pangloss_memgraph import MemgraphDatabaseSettings
    from pydantic import AnyHttpUrl


    class Settings(BaseSettings[MemgraphDatabaseSettings]):
        PROJECT_NAME: str = "bulkproj"
        BACKEND_CORS_ORIGINS: list = []
        INSTALLED_APPS: list[str] = ["pangloss_memgraph", "bulkapp"]
        STORAGE: str | None = "pangloss_memgraph:storage"
        DATABASE: MemgraphDatabaseSettings = MemgraphDatabaseSettings(
            DB_URL="bolt://localhost:7691",
            DB_USERNAME="test",
            DB_PASSWORD="test",
            DATABASE_NAME="memgraph",
        )
        INTERFACE_LANGUAGES: list[str] = ["en"]
        ENTITY_BASE_URL: AnyHttpUrl = AnyHttpUrl("http://localhost:8000/entity/")
        AUTHJWT_SECRET_KEY: str = "a secret for the tests, of a decent length"


    Settings()
"""

MODELS = """
    from typing import Annotated

    from pangloss_models import Cites, Document, Entity, Searchable


    class Person(Entity):
        _meta = Entity.Meta(create_with_id=True)
        aliases: Annotated[list[str], Searchable()] = []


    class Note(Document):
        text: Annotated[str, Searchable()]
        by: Person


    class Remark(Document):
        text: str
        about: list[Cites[Note]]


    # (text said of a person: the worker's, which a load leaves nothing pending for)
    class Naming(Document):
        named: Person
        called: Annotated[str, Searchable(of="named")]
"""


def write(root: Path, name: str, content: str) -> None:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(content))


def pangloss(project: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [str(Path(sys.executable).parent / "pangloss"), *args],
        cwd=project,
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, "_ZO_DOCTOR": "0"},
        timeout=300,
    )


def person_url(i: int) -> str:
    return f"https://example.org/bulk/person/{i}"


def records(people: int = 300, notes: int = 200) -> list[dict]:
    return [
        *[
            {
                "type": "Person",
                "id": person_url(i),
                "create_new": True,
                "label": f"Person {i}",
            }
            for i in range(people)
        ],
        *[
            {
                "type": "Note",
                "label": f"Note {i}",
                "text": f"A note, number {i}",
                "by": {"type": "Person", "id": person_url(i % people)},
            }
            for i in range(notes)
        ],
    ]


def jsonl(path: Path, rows: list[dict]) -> Path:
    path.write_text("\n".join(json.dumps(row) for row in rows) + "\n")
    return path


@pytest.fixture(scope="module")
def project(bulk_memgraph, tmp_path_factory) -> Path:
    root = tmp_path_factory.mktemp("bulkproj")
    write(
        root,
        "pyproject.toml",
        """
        [project]
        name = "bulkproj"
        version = "0.1.0"
        requires-python = ">=3.15"
        dependencies = []

        [tool.pangloss]
        settings = "bulkproj.settings"
        """,
    )
    write(root, "bulkproj/__init__.py", "")
    write(root, "bulkproj/settings.py", SETTINGS)
    write(root, "bulkapp/__init__.py", "")
    write(root, "bulkapp/models.py", MODELS)

    # a database of its own: nothing in it, and in the usual mode
    driver = neo4j.GraphDatabase.driver(BULK_URI, auth=("test", "test"))
    with driver.session(database="memgraph") as session:
        session.run("STORAGE MODE IN_MEMORY_TRANSACTIONAL").consume()
        session.run("MATCH (n) DETACH DELETE n").consume()
    driver.close()

    for command in (
        ("makemigrations",),
        ("migrate",),
        (
            "users",
            "create",
            "--username",
            "loader",
            "--email",
            "loader@example.org",
            "--password",
            "a-long-enough-password",
            "--no-admin",
        ),
    ):
        done = pangloss(root, *command)
        assert done.returncode == 0, (command, done.stdout, done.stderr)
    return root


@pytest.fixture
def empty(project):
    """The database without data (the user, the migrations and the constraints stay)"""
    query(
        "MATCH (n) WHERE NOT n:PGUser AND NOT n:PGMigration DETACH DELETE n",
    )
    assert state()["locks"] == 0
    yield


def query(statement: str) -> list[dict]:
    driver = neo4j.GraphDatabase.driver(BULK_URI, auth=("test", "test"))
    try:
        with driver.session(database="memgraph") as session:
            return session.run(statement).data()
    finally:
        driver.close()


def state() -> dict:
    mode = next(
        row["value"]
        for row in query("SHOW STORAGE INFO ON CURRENT DATABASE")
        if row["storage info"] == "storage_mode"
    )
    return {
        "mode": mode,
        "constraints": len(query("SHOW CONSTRAINT INFO")),
        "locks": query("MATCH (l:PGMigrationLock) RETURN count(l) AS c")[0]["c"],
        "people": query("MATCH (n:Person) RETURN count(n) AS c")[0]["c"],
        "notes": query("MATCH (n:Note) RETURN count(n) AS c")[0]["c"],
    }


def test_a_file_is_loaded_and_the_database_is_normal_after(project, empty, tmp_path):
    constraints = state()["constraints"]
    assert constraints >= 10
    path = jsonl(tmp_path / "data.jsonl", records())

    done = pangloss(project, "memgraph", "bulk-load", str(path), "--user", "loader")

    assert done.returncode == 0, done.stdout + done.stderr
    assert "500 records: 300 Person, 200 Note" in done.stdout
    assert "Wrote 500 records" in done.stdout
    assert state() == {
        "mode": "IN_MEMORY_TRANSACTIONAL",
        "constraints": constraints,
        "locks": 0,
        "people": 300,
        "notes": 200,
    }
    # ... and it is all as the models write it: they can read it
    read = pangloss(project, "check-data")
    assert read.returncode == 0, read.stdout + read.stderr
    assert "All 500 can be read" in read.stdout


def test_a_load_writes_the_search_text_of_what_it_loads_and_its_index_finds_it(
    project, empty, tmp_path
):
    rows = records(5, 3)
    rows[2]["aliases"] = ["Karolus Magnus", "Charles"]
    path = jsonl(tmp_path / "data.jsonl", rows)

    done = pangloss(project, "memgraph", "bulk-load", str(path), "--user", "loader")

    assert done.returncode == 0, done.stdout + done.stderr
    stored = {
        row["label"]: row["text"]
        for row in query(
            "MATCH (n:PGIndexableNode) WHERE n.search_folded IS NOT NULL "
            "RETURN n.label AS label, n.search_folded AS text"
        )
    }
    assert stored == {
        "Person 2": "karolus magnus charles",
        "Note 0": "a note number 0",
        "Note 1": "a note number 1",
        "Note 2": "a note number 2",
    }
    # (the text index is made again after the load, of both its properties)
    found = query(
        "CALL text_search.regex_search('search_text', '.*karol.*') YIELD node "
        "RETURN node.label AS label"
    )
    assert [row["label"] for row in found] == ["Person 2"]
    assert any(
        row["index type"] == "label_text (name: search_text)"
        and row["property"] == ["search_folded", "search_arriving"]
        for row in query("SHOW INDEX INFO")
    )


def test_a_load_ends_with_the_search_text_built_and_no_rebuild_due(
    project, empty, tmp_path
):
    rows = records(5, 3)
    rows.append(
        {
            "type": "Naming",
            "label": "Naming of Person 1",
            "named": {"type": "Person", "id": person_url(1)},
            "called": "Carolus Calvus",
        }
    )
    path = jsonl(tmp_path / "data.jsonl", rows)

    done = pangloss(project, "memgraph", "bulk-load", str(path), "--user", "loader")

    assert done.returncode == 0, done.stdout + done.stderr
    assert "Search text built: 8 nodes of their own text, 5 entities" in done.stdout
    # (what a naming says of a person arrives at the person, which nothing pending would have done)
    assert query(
        "MATCH (n:Person) WHERE n.search_arriving IS NOT NULL "
        "RETURN n.label AS label, n.search_arriving AS text"
    ) == [{"label": "Person 1", "text": "calvus carolus"}]
    assert query(
        "MATCH (s:PGSearchText {key: 'state'}) RETURN s.digest IS NOT NULL AS d"
    ) == [{"d": True}]
    status = pangloss(project, "search-text", "status")
    assert status.returncode == 0, status.stdout + status.stderr
    assert "rebuild due: no" in status.stdout


def test_a_database_with_data_is_refused(project, empty, tmp_path):
    path = jsonl(tmp_path / "data.jsonl", records(5, 3))
    assert (
        pangloss(
            project, "memgraph", "bulk-load", str(path), "--user", "loader"
        ).returncode
        == 0
    )

    again = pangloss(project, "memgraph", "bulk-load", str(path), "--user", "loader")

    assert again.returncode == 1
    assert "only for an empty database" in again.stderr
    assert state()["people"] == 5 and state()["locks"] == 0


def test_an_invalid_record_is_found_before_the_database_is_touched(
    project, empty, tmp_path
):
    rows = records(5, 3)
    del rows[6]["text"]  # (a note with no text: line 7)
    path = jsonl(tmp_path / "bad.jsonl", rows)

    done = pangloss(project, "memgraph", "bulk-load", str(path), "--user", "loader")

    assert done.returncode == 1
    assert "line 7" in done.stderr and "text" in done.stderr
    assert state()["people"] == 0 and state()["mode"] == "IN_MEMORY_TRANSACTIONAL"

    # `--validate-only` says the same, and says so for a good file without writing it
    assert (
        pangloss(
            project,
            "memgraph",
            "bulk-load",
            str(path),
            "--user",
            "loader",
            "--validate-only",
        ).returncode
        == 1
    )
    good = jsonl(tmp_path / "good.jsonl", records(5, 3))
    done = pangloss(
        project,
        "memgraph",
        "bulk-load",
        str(good),
        "--user",
        "loader",
        "--validate-only",
    )
    assert done.returncode == 0 and "nothing was written" in done.stdout
    assert state()["people"] == 0


def test_a_user_that_does_not_exist_is_refused(project, empty, tmp_path):
    path = jsonl(tmp_path / "data.jsonl", records(5, 3))

    done = pangloss(project, "memgraph", "bulk-load", str(path), "--user", "nobody")

    assert done.returncode == 1
    assert "no user called 'nobody'" in done.stderr
    assert state()["people"] == 0 and state()["constraints"] >= 10


def test_a_record_that_cannot_be_written_stops_the_load_and_all_is_put_back(
    project, empty, tmp_path
):
    # the same id twice: the second is refused (one writer, so in order), at its line
    rows = records(5, 3)
    rows.insert(3, dict(rows[1]))
    path = jsonl(tmp_path / "dup.jsonl", rows)

    done = pangloss(
        project,
        "memgraph",
        "bulk-load",
        str(path),
        "--user",
        "loader",
        "--concurrency",
        "1",
    )

    assert done.returncode == 1
    assert "line 4" in done.stderr
    assert "back to normal" in done.stderr
    after = state()
    assert after["mode"] == "IN_MEMORY_TRANSACTIONAL" and after["locks"] == 0
    assert after["constraints"] >= 10
    assert after["people"] == 3  # (what came before it stays: nothing is rolled back)


def test_a_citation_of_nothing_stops_the_load_and_leaves_nothing_of_its_record(
    project, empty, tmp_path
):
    """A citation is checked before its document is written: in analytical mode nothing is rolled back, and a
    check after the write left the refused record in the database, citing nothing"""
    import uuid

    rows = records(3, 2)
    rows.append(
        {
            "type": "Remark",
            "label": "Of nothing",
            "text": "It cites what is not there",
            "about": [{"type": "Note", "id": str(uuid.uuid4())}],
        }
    )
    rows.append({**rows[3], "label": "Written after"})
    path = jsonl(tmp_path / "cites.jsonl", rows)

    done = pangloss(
        project,
        "memgraph",
        "bulk-load",
        str(path),
        "--user",
        "loader",
        "--concurrency",
        "1",
    )

    assert done.returncode == 1
    assert "line 6" in done.stderr and "cannot be cited" in done.stderr
    after = state()
    assert after["mode"] == "IN_MEMORY_TRANSACTIONAL" and after["locks"] == 0
    assert (after["people"], after["notes"]) == (3, 2)
    assert query("MATCH (n:Remark) RETURN count(n) AS c")[0]["c"] == 0
    assert query("MATCH (n:PGCitation) RETURN count(n) AS c")[0]["c"] == 0


def test_recover_does_nothing_when_there_is_nothing_to_recover(project, empty):
    done = pangloss(project, "memgraph", "bulk-recover")

    assert done.returncode == 1
    assert "no bulk load to recover" in done.stderr


def test_refold_writes_the_folded_labels_of_labels_written_without_them(project, empty):
    query("CREATE (:PGIndexableNode {id: 'refold-1', label: 'Straße in Zürich'})")

    done = pangloss(project, "memgraph", "refold")

    assert done.returncode == 0, done.stderr
    assert "Folded the labels of 1 nodes" in done.stdout
    assert "deprecated" in done.stderr
    [row] = query(
        "MATCH (n:PGIndexableNode {id: 'refold-1'}) RETURN n.label_folded AS folded"
    )
    assert row["folded"] == "strasse in zurich"
