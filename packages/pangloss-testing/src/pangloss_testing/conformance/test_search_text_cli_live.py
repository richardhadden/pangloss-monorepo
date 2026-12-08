"""`pangloss search-text status`, `rebuild` and `worker --once`, run against the database (implementation_docs/search-text.md,
"As built: step 3"). (The commands run their own event loop, so these tests are not async themselves.)"""

from typing import Annotated, no_type_check

import pytest
from pangloss_cli.search_text import cli
from pangloss_models import Document, Entity, Searchable, initialise

from pangloss_testing.live import run_command, run_connected

from .helpers import run

pytestmark = pytest.mark.requires("cypher")


@no_type_check
def declare():
    class Person(Entity):
        aliases: Annotated[list[str], Searchable()] = []

    class Naming(Document):
        named: Person
        first_name: Annotated[str | None, Searchable(of="named")] = None

    initialise()
    return Person, Naming


@no_type_check
def test_the_status_the_worker_and_a_rebuild_from_the_command_line(
    clear_database, db_driver, command_backend
):
    Person, Naming = declare()

    async def seed():
        karl = await Person.Create(label="Charlemagne", aliases=["Karl"]).save()
        await Naming.Create(
            label="Named", named={"type": "Person", "id": karl.id}, first_name="Carolus"
        ).save()
        return karl

    karl = run_connected(command_backend, seed)

    found = run_command(cli, command_backend, "status")
    assert found.exit_code == 0, found.output
    assert "waiting: 1 documents (0 claimed)" in found.output
    assert "worker: none running" in found.output
    # (data written, never rebuilt)
    assert "rebuild due: the search text was never built" in found.output

    worked = run_command(cli, command_backend, "worker", "--once")
    assert worked.exit_code == 0, worked.output
    assert "1 documents done" in worked.output
    assert run(
        db_driver, "MATCH (n {id: $id}) RETURN n.search_arriving AS a", id=str(karl.id)
    ) == [{"a": "carolus"}]

    run(db_driver, "MATCH (n {id: $id}) REMOVE n.search_folded", id=str(karl.id))
    rebuilt = run_command(cli, command_backend, "rebuild")
    assert rebuilt.exit_code == 0, rebuilt.output
    assert "own text: 1 nodes looked at, 1 written or taken away" in rebuilt.output
    assert run(
        db_driver, "MATCH (n {id: $id}) RETURN n.search_folded AS f", id=str(karl.id)
    ) == [{"f": "karl"}]

    found = run_command(cli, command_backend, "status")
    assert "waiting: 0 documents" in found.output
    assert "rebuild due: no" in found.output
    assert "last rebuilt: never" not in found.output
