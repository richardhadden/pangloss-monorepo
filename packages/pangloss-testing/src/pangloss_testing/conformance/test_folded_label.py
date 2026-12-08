"""The folded label every node keeps beside its label (`label_folded`, `pangloss_cypher.folded_label`), on both backends:
written with the node by every write, written again by an update and a change of class, by a migration that changes
labels in Cypher (`MigrationDialect.rederive`) and by `refold_in_migration` for nodes that have none. It is not a field:
no read gives it."""

from typing import no_type_check

import pytest
from pangloss_cypher import folded_label as folding
from pangloss_cypher.migrations.operations import migration_dialect
from pangloss_cypher.transactions import current
from pangloss_models import Document, Entity, initialise
from pangloss_testing.kept_models import kept

from .helpers import run

pytestmark = pytest.mark.asyncio(loop_scope="session")


class Names(dict):
    __getattr__ = dict.__getitem__


@no_type_check
def declare() -> Names:
    class Person(Entity):
        pass

    class Ruler(Person):
        pass

    class Letter(Document):
        to: list[Person]

    initialise()
    return Names(Person=Person, Ruler=Ruler, Letter=Letter)


def folded(db_driver, node_id) -> str | None:
    rows = run(
        db_driver,
        f"MATCH (n {{id: $id}}) RETURN n.{folding.FOLDED_LABEL} AS f",
        id=str(node_id),
    )
    assert len(rows) == 1
    return rows[0]["f"]


@pytest.mark.kept_models
@no_type_check
async def test_every_node_written_has_its_label_folded_and_no_read_gives_it(
    db_driver, clear_database
):
    m = kept(declare)
    person = await m.Person.Create(label="Élan Zürich").save()
    letter = await m.Letter.Create(
        label="Brief an Élan, Straße",
        to=[{"type": "Person", "id": person.id}],
    ).save()

    assert folded(db_driver, person.id) == "elan zurich"
    assert folded(db_driver, letter.id) == "brief an elan, strasse"

    for read in (
        await m.Person.get(person.id),
        await m.Letter.get(letter.id),
    ):
        assert folding.FOLDED_LABEL not in read.model_dump_json()
    listed = await m.Person.list()
    assert folding.FOLDED_LABEL not in listed.model_dump_json()


@pytest.mark.kept_models
@no_type_check
async def test_an_update_and_a_change_of_class_fold_the_new_label(
    db_driver, clear_database
):
    m = kept(declare)
    person = await m.Person.Create(label="Karl").save()
    edit = await m.Person.get_for_edit(person.id)
    await m.Person.Update(id=person.id, label="Kärl der Große").save(
        expected_version=edit.meta.version
    )
    assert folded(db_driver, person.id) == "karl der grosse"

    edit = await m.Person.get_for_edit(person.id)
    await m.Ruler.Update(id=person.id, label="Émpereur").save(
        expected_version=edit.meta.version, changing_class_from=m.Person
    )
    assert folded(db_driver, person.id) == "empereur"


@pytest.mark.kept_models
@no_type_check
async def test_a_migration_writes_again_what_a_change_in_cypher_left_stale_or_missing(
    db_driver, clear_database
):
    m = kept(declare)
    stale = await m.Person.Create(label="Anna").save()
    missing = await m.Person.Create(label="Bärbel").save()
    run(db_driver, "MATCH (n {id: $id}) SET n.label = 'Ödön'", id=str(stale.id))
    run(
        db_driver,
        f"MATCH (n {{id: $id}}) REMOVE n.{folding.FOLDED_LABEL}",
        id=str(missing.id),
    )

    @current().write_transaction
    async def rederive(tx):
        await migration_dialect().rederive(tx, ["Person"])

    await rederive()
    assert folded(db_driver, stale.id) == "odon"
    assert folded(db_driver, missing.id) == "barbel"

    # (and the shipped migrations' function, for what was written before there was one)
    run(db_driver, f"MATCH (n) REMOVE n.{folding.FOLDED_LABEL}")

    @current().write_transaction
    async def refold(tx):
        await folding.refold_in_migration(tx, None)

    await refold()
    assert folded(db_driver, stale.id) == "odon"
    assert folded(db_driver, missing.id) == "barbel"
