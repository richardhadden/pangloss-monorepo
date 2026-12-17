"""Squashed migrations on a database that had every original, in a project of two apps (the smoke test of 2026-10-21
covered neither): one app's run is squashed and its originals' files deleted (`squashmigrations`, `cleanmigrations`)
while the other app's migration depends on one of them. The record of the database stays the originals'; the squashed
migration stands for them, nothing is pending or wrong, the data reads; going on adds only what is new; undoing the
squashed one takes the originals' records with it, after what depends on it. The CLI's side, against a fake backend,
is `pangloss-cli`'s `test_squash_clean_applied_cli.py`"""

from dataclasses import replace
from types import SimpleNamespace as ns
from typing import no_type_check

import pytest
from pangloss_models import Document, Entity
from pangloss_models.migrations import Migration
from pangloss_models.migrations.files import EMPTY_SNAPSHOT, MigrationGraph, squash
from pangloss_models.migrations.history import (
    pending,
    problems,
    states_around,
    to_unapply,
)
from pangloss_models.migrations.planner import plan
from pangloss_models.migrations.reverse import reverse_changes
from pangloss_testing.under_test import migration_backend as backend

from .migration_support import declare

pytestmark = pytest.mark.asyncio(loop_scope="session")

PEOPLE, LETTERS = "sqpeople", "sqletters"
APPS = [PEOPLE, LETTERS]
HOME = {"Person": PEOPLE, "Letter": LETTERS}


def in_apps(snapshot: dict) -> dict:
    for name, model in snapshot["models"].items():
        model["module"] = f"{HOME[name]}.models"
    return snapshot


@no_type_check
def v1():
    class Person(Entity):
        name: str

    return ns(Person=Person)


@no_type_check
def v2():
    class Person(Entity):
        name: str
        nickname: str | None

    class Letter(Document):
        writer: Person

    return ns(Person=Person, Letter=Letter)


@no_type_check
def v3():
    class Person(Entity):
        name: str
        nickname: str | None
        born: int | None

    class Letter(Document):
        writer: Person

    return ns(Person=Person, Letter=Letter)


@no_type_check
def v4():
    class Person(Entity):
        name: str
        nickname: str | None
        born: int | None

    class Letter(Document):
        writer: Person
        sent: int | None

    return ns(Person=Person, Letter=Letter)


def planned(graph: MigrationGraph, version) -> tuple[ns, list[Migration]]:
    models, snapshot = declare(version)
    result = plan(graph, in_apps(snapshot), APPS)
    assert result.is_final
    return models, result.migrations


@no_type_check
async def test_a_squash_across_apps_on_a_database_that_had_every_original(
    db_driver, clear_database
):
    originals: list[Migration] = []
    for version in (v1, v2, v3):
        _, made = planned(MigrationGraph.of(originals), version)
        originals += made
    people = [m for m in originals if m.app == PEOPLE]
    letters = [m for m in originals if m.app == LETTERS]
    assert len(people) == 3 and len(letters) == 1
    assert letters[0].dependencies == (people[0].key,)

    # every original applied, and data written
    await backend.ensure_ready()
    state = await backend.apply(MigrationGraph.of(originals).order(), EMPTY_SNAPSHOT)
    models, _ = declare(v3)
    ann = await models.Person.Create(label="Ann", name="Ann", born=1900).save()
    letter = await models.Letter.Create(
        label="A letter", writer=models.Person.ReferenceSet(id=ann.id)
    ).save()

    # the people squashed, and their originals' files gone: only the squashed migration and the letters are left
    squashed = squash(MigrationGraph.of(originals), PEOPLE, "0001", "0003")
    assert set(squashed.replaces) == {m.key for m in people}
    left = [squashed, *letters]
    applied = await backend.applied()
    assert set(applied) == {m.key for m in originals}
    graph = MigrationGraph.of(left, applied)
    view = graph.reconcile(applied)
    assert pending(graph, view) == []
    assert problems(graph, view) == []

    # the data reads with the models of the squashed migration
    assert (await models.Person.get(id=ann.id)).born == 1900
    assert (await models.Letter.get(id=letter.id)).writer.id == ann.id

    # going on: a new migration of the letters is the only one applied
    models, later = planned(graph, v4)
    assert [m.app for m in later] == [LETTERS]
    state = await backend.apply(later, state)
    applied = await backend.applied()
    graph = MigrationGraph.of([*left, *later], applied)
    assert pending(graph, graph.reconcile(applied)) == []
    assert (await models.Letter.get(id=letter.id)).sent is None

    # undoing the people undoes the letters first, and the squashed one takes the originals' records with it
    view = graph.reconcile(applied)
    chosen = to_unapply(graph, view, PEOPLE, None)
    assert [m.key for m in chosen] == [later[0].key, letters[0].key, squashed.key]
    keys = {key for key, record in view.items() if record.get("status") == "applied"}
    before, _, now = states_around(graph, keys)
    undoing = [
        replace(m, changes=tuple(reverse_changes(m.changes, before[m.key]).changes))
        for m in chosen
    ]
    await backend.unapply(undoing, now)
    assert await backend.applied() == {}
