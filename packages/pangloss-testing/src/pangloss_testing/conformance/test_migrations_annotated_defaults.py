"""The value a migration gives a node's annotated value (`WithCertainty[str]`) where it has none: a map, `{value,
certainty}`, for a field added as required (`AddField`) and for one that may no longer be null (`AlterNullability`);
and a list of them. Each backend stores the map as it stores one written by the models (Memgraph as a map, Neo4j as
flat properties, a list as JSON text), a value that is there is kept, and what is read is what was given; at once and
in batches"""

import dataclasses
from types import SimpleNamespace as ns
from typing import no_type_check

import pytest
from pangloss_cypher.migrations import apply_changes, apply_changes_in_batches
from pangloss_models import AnnotatedValue, Entity, PanglossMigrationAnswerNeeded
from pangloss_models.migrations.changes import AlterNullability
from pangloss_testing.under_test.database import current

from .migration_support import declare, migrate, with_answers

pytestmark = pytest.mark.asyncio(loop_scope="session")


def models(kind: str):
    def version():
        class WithCertainty[T](AnnotatedValue[T]):
            certainty: int

        if kind == "none":

            class Person(Entity):
                pass

        elif kind == "required":

            class Person(Entity):
                name: WithCertainty[str]

        elif kind == "list":

            class Person(Entity):
                names: list[WithCertainty[str]]

        else:
            raise AssertionError(kind)

        return ns(Person=Person)

    return version


GIVEN = {"value": "Unknown", "certainty": 0}


@no_type_check
@pytest.mark.parametrize("batch_size", [None, 1])
async def test_an_annotated_value_added_as_required_is_given_the_map_answered(
    db_driver, clear_database, batch_size
):
    old_models, old = declare(models("none"))
    ann = await old_models.Person.Create(label="Ann").save()
    bob = await old_models.Person.Create(label="Bob").save()
    new_models, new = declare(models("required"))

    with pytest.raises(PanglossMigrationAnswerNeeded, match="nodes that exist"):
        await migrate(old, new)
    await migrate(
        old,
        new,
        answer=with_answers(AddField={"default": GIVEN}),
        batch_size=batch_size,
    )

    for person in (ann, bob):
        read = await new_models.Person.get(id=person.id)
        assert (read.name.value, read.name.certainty) == ("Unknown", 0)


@no_type_check
@pytest.mark.parametrize("batch_size", [None, 1])
async def test_an_annotated_value_that_may_no_longer_be_null_is_given_it_where_it_has_none(
    db_driver, clear_database, batch_size
):
    """(the models cannot make it: an optional annotated value is refused by `initialise()`, so the change is written
    by hand, on Bob, written before the field was there, and Ann, who has it)"""
    old_models, _ = declare(models("none"))
    bob = await old_models.Person.Create(label="Bob").save()
    new_models, new = declare(models("required"))
    ann = await new_models.Person.Create(
        label="Ann", name={"value": "Ann", "certainty": 3}
    ).save()

    change = AlterNullability(model="Person", name="name", nullable=False)
    with pytest.raises(PanglossMigrationAnswerNeeded):
        await apply_changes(current(), new, [change])
    answered = [dataclasses.replace(change, default=GIVEN)]
    if batch_size:
        await apply_changes_in_batches(current(), new, answered, batch_size)
    else:
        await apply_changes(current(), new, answered)

    # (the value that was there is kept)
    read = await new_models.Person.get(id=ann.id)
    assert (read.name.value, read.name.certainty) == ("Ann", 3)
    read = await new_models.Person.get(id=bob.id)
    assert (read.name.value, read.name.certainty) == ("Unknown", 0)


@no_type_check
@pytest.mark.parametrize("batch_size", [None, 1])
async def test_a_list_of_annotated_values_added_is_given_the_list_answered(
    db_driver, clear_database, batch_size
):
    old_models, old = declare(models("none"))
    ann = await old_models.Person.Create(label="Ann").save()
    new_models, new = declare(models("list"))

    await migrate(
        old,
        new,
        answer=with_answers(
            AddField={"default": [GIVEN, {"value": "Anna", "certainty": 2}]}
        ),
        batch_size=batch_size,
    )
    read = await new_models.Person.get(id=ann.id)
    assert [(n.value, n.certainty) for n in read.names] == [
        ("Unknown", 0),
        ("Anna", 2),
    ]
