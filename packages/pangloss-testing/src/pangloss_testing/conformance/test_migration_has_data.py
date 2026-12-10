"""Whether a database holds data (`has_data`, `pangloss_cypher.migrations.record`), by which `pangloss migrate` says
that a database made before migrations needs `--fake`: a node the models wrote (every one has `PGIndexableNode`) or
a user, as before; never what the framework and its apps keep beside the data (the record of migrations and its
lock, locks, marks of pending work, leases, the search text's state, vectors, fits)"""

from typing import no_type_check

import pytest
from pangloss_models import Document, Entity, initialise
from pangloss_testing.under_test import migration_backend as backend

from .helpers import run

pytestmark = pytest.mark.asyncio(loop_scope="session")

# (nodes the framework and its apps make that are not data: each as the query that makes one)
NOT_DATA = [
    "CREATE (:PGMigration {app: 'x', name: '0001_initial', status: 'applied'})",
    "CREATE (:PGMigrationLock {id: 'migrate'})",
    "CREATE (:PGLock {key: 'some-lock'})",
    "CREATE (:PGPending {kind: 'search_text', head_id: 'h'})",
    "CREATE (:PGSearchText {key: 'lease'})",
    "CREATE (:PGVectorState {profile: 'p'})",
    "CREATE (:PGVectorsWorker {key: 'lease'})",
    "CREATE (:PGDeriveWorker {key: 'lease'})",
    "CREATE (:PGReconcileModel {id: 'm'})",
    "CREATE (:PGCompareModel {id: 'm'})",
]


@no_type_check
async def test_what_is_kept_beside_the_data_is_not_data(db_driver, clear_database):
    run(db_driver, "MATCH (n) DETACH DELETE n")  # (the tests' user is data)
    await backend.ensure_ready()
    assert await backend.has_data() is False
    for query in NOT_DATA:
        run(db_driver, query)
        assert await backend.has_data() is False, query


@no_type_check
async def test_a_user_is_data_as_before(db_driver, clear_database):
    run(db_driver, "MATCH (n) DETACH DELETE n")
    await backend.ensure_ready()
    run(db_driver, "CREATE (:PGLock {key: 'some-lock'})")
    assert await backend.has_data() is False
    run(db_driver, "CREATE (:PGUser {username: 'ann'})")
    assert await backend.has_data() is True


@no_type_check
async def test_what_the_models_write_is_data(db_driver, clear_database):
    class Person(Entity):
        pass

    class Note(Document):
        about: list[Person]

    initialise()
    ann = await Person.Create(label="Ann").save()
    await Note.Create(label="N", about=[{"type": "Person", "id": ann.id}]).save()
    # (the user who wrote them taken away: the data and its records alone)
    run(db_driver, "MATCH (n:PGUser) DETACH DELETE n")
    assert await backend.has_data() is True
    run(db_driver, "MATCH (n:Note) DETACH DELETE n")
    assert await backend.has_data() is True
    # (the records of creation left behind belong to no data)
    run(db_driver, "MATCH (n:PGIndexableNode) DETACH DELETE n")
    assert await backend.has_data() is False
