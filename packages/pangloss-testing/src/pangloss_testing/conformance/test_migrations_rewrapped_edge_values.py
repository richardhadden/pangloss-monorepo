"""The values of an edge model when a relation is wrapped or unwrapped and the edge model at the new place is another
(`ViaEdge[Person, Certainty]` to `Identification[ViaEdge[Person, Likelihood]]`), and when one wrapper becomes another
(`ChangeWrapper`) and the values change their place, from the edge into the wrapper to the wrapper's edges to what it
holds, or back. Values go with the relation by the names of their fields, as `AlterEdgeModel` keeps them: a field the
edge model at the new place has not is not carried there, and a value moved leaves its old place. (Beside
`test_migrations_wrapped_edge_values.py`, where the edge model stays the same and the wrapper is put on or taken off)"""

from types import SimpleNamespace as ns
from typing import no_type_check

import pytest
from pangloss_models import (
    Document,
    EdgeModel,
    Entity,
    PanglossMigrationAnswerNeeded,
    PanglossMigrationNotSupported,
    ReifiedRelation,
    ViaEdge,
)

from .helpers import run
from .migration_support import declare, migrate, with_answers

pytestmark = pytest.mark.asyncio(loop_scope="session")


def models(kind: str):
    """`about` (single) and `others` (a list) to people. `Certainty` (`level`); `Likelihood`, another (`chance`,
    required); `Maybe`, another whose one field may be left out (`chance`); `Alike`, another with Certainty's field
    (`level`, and `note`, which may be left out). Through `Identification`, or `Attested`, which is another"""

    def version():
        class Certainty(EdgeModel):
            level: int

        class Likelihood(EdgeModel):
            chance: int

        class Maybe(EdgeModel):
            chance: int | None = None

        class Alike(EdgeModel):
            level: int
            note: str | None = None

        class Person(Entity):
            pass

        class Identification[T](ReifiedRelation[T]):
            pass

        class Attested[T](ReifiedRelation[T]):
            pass

        kinds = {
            "plain": lambda: ViaEdge[Person, Certainty],
            "plain likelihood": lambda: ViaEdge[Person, Likelihood],
            "outer": lambda: ViaEdge[Identification[Person], Certainty],
            "inner": lambda: Identification[ViaEdge[Person, Certainty]],
            "outer likelihood": lambda: ViaEdge[Identification[Person], Likelihood],
            "inner likelihood": lambda: Identification[ViaEdge[Person, Likelihood]],
            "inner maybe": lambda: Identification[ViaEdge[Person, Maybe]],
            "inner alike": lambda: Identification[ViaEdge[Person, Alike]],
            "attested outer": lambda: ViaEdge[Attested[Person], Certainty],
            "attested inner": lambda: Attested[ViaEdge[Person, Certainty]],
            "attested inner maybe": lambda: Attested[ViaEdge[Person, Maybe]],
        }
        annotation = kinds[kind]()

        class Statement(Document):
            about: annotation  # ty: ignore[invalid-type-form]
            others: list[annotation]  # ty: ignore[invalid-type-form]

        return ns(Person=Person, Statement=Statement)

    return version


async def written(m, kind: str, field: str = "level"):
    """A statement with the values 1 (`about`, Ann), 2 and 3 (`others`, Ann and Bob) of `field` on the edges that
    keep them in the models of `kind`"""
    ann = await m.Person.Create(label="Ann").save()
    bob = await m.Person.Create(label="Bob").save()

    def to(person, value):
        person = {"type": "Person", "id": person.id}
        if kind.startswith("plain"):
            return {**person, "edge_properties": {field: value}}
        wrapper = "Attested" if kind.startswith("attested") else "Identification"
        if "outer" in kind:
            return {
                "type": wrapper,
                "target": [person],
                "edge_properties": {field: value},
            }
        return {
            "type": wrapper,
            "target": [{**person, "edge_properties": {field: value}}],
        }

    return await m.Statement.Create(
        label="S", about=to(ann, 1), others=[to(ann, 2), to(bob, 3)]
    ).save()


def values(db_driver) -> list[tuple]:
    """Every edge with a value of an edge model, or that says one: its type, the edge model it says, and its values"""
    rows = run(
        db_driver,
        """
        MATCH (a)-[e]->(b)
        WHERE e.pg_edge_model IS NOT NULL OR e.level IS NOT NULL OR e.chance IS NOT NULL
        RETURN type(e) AS type, e.pg_edge_model AS model, e.level AS level, e.chance AS chance
        """,
    )
    return sorted((r["type"], r["model"], r["level"], r["chance"]) for r in rows)


def own(model: str, **values) -> list:
    """The relation's own edges (`about` for 1, `others` for 2 and 3) with the edge model and the values given (a
    value `True`: the relation's own)"""
    rows = []
    for n, name in ((1, "about"), (2, "others"), (3, "others")):
        level = n if values.get("level") is True else values.get("level")
        chance = n if values.get("chance") is True else values.get("chance")
        rows += [
            (name, model, level, chance),
            (f"{name}_reverse", model, level, chance),
        ]
    return sorted(rows)


def held(model: str, **values) -> list:
    """The wrapper's edges to the people (`target`) with the edge model and the values given (a value `True`: the
    relation's own)"""
    rows = []
    for n in (1, 2, 3):
        level = n if values.get("level") is True else values.get("level")
        chance = n if values.get("chance") is True else values.get("chance")
        rows += [
            ("target", model, level, chance),
            ("target_reverse", model, level, chance),
        ]
    return sorted(rows)


async def read_levels(m, statement, inner: bool, field: str = "level") -> list:
    read = await m.Statement.get(id=statement.id)

    def of(value):
        edge = value.target[0] if inner else value
        return getattr(edge.edge_properties, field)

    return [of(read.about), *[of(o) for o in read.others]]


# --- wrapped and unwrapped, the edge model another ----------------------------------------------------------------


@no_type_check
@pytest.mark.parametrize("batch_size", [None, 1])
async def test_a_relation_wrapped_with_another_edge_model_on_the_edge_into_the_wrapper(
    db_driver, clear_database, batch_size
):
    old_models, old = declare(models("plain"))
    statement = await written(old_models, "plain")
    new_models, new = declare(models("outer likelihood"))

    with pytest.raises(PanglossMigrationAnswerNeeded, match="chance"):
        await migrate(old, new)
    await migrate(
        old,
        new,
        answer=with_answers(AlterEdgeModel={"defaults": {"chance": 7}}),
        batch_size=batch_size,
    )
    # (Certainty's `level` is not Likelihood's: it is gone, and `chance` is the value answered)
    assert values(db_driver) == own("Likelihood", chance=7)
    assert await read_levels(new_models, statement, False, "chance") == [7, 7, 7]


@no_type_check
@pytest.mark.parametrize("batch_size", [None, 1])
async def test_a_relation_wrapped_with_another_edge_model_inside_carries_only_its_fields(
    db_driver, clear_database, batch_size
):
    old_models, old = declare(models("plain"))
    statement = await written(old_models, "plain")
    new_models, new = declare(models("inner maybe"))
    await migrate(old, new, batch_size=batch_size)

    # (`level` is no field of Maybe: not carried to the wrapper's edges)
    assert values(db_driver) == held("Maybe")
    assert await read_levels(new_models, statement, True, "chance") == [None] * 3


@no_type_check
@pytest.mark.parametrize("batch_size", [None, 1])
async def test_a_relation_wrapped_with_an_alike_edge_model_inside_keeps_the_fields_of_the_same_names(
    db_driver, clear_database, batch_size
):
    old_models, old = declare(models("plain"))
    statement = await written(old_models, "plain")
    new_models, new = declare(models("inner alike"))
    await migrate(old, new, batch_size=batch_size)

    assert values(db_driver) == held("Alike", level=True)
    assert await read_levels(new_models, statement, True) == [1, 2, 3]


@no_type_check
@pytest.mark.xfail(
    strict=True,
    reason="the planner gives a wrap's own edges an AlterEdgeModel, and no change of what the wrapper holds (a wrap "
    "carries the values itself): nothing asks for a required field of the edge model inside the wrapper that the "
    "edge model of the relation had not (WrapRelation's `defaults` are the wrapper's fields)",
)
async def test_a_relation_wrapped_with_another_edge_model_inside_asks_for_its_required_fields(
    db_driver, clear_database
):
    old_models, old = declare(models("plain"))
    await written(old_models, "plain")
    _, new = declare(models("inner likelihood"))
    with pytest.raises(PanglossMigrationAnswerNeeded, match="chance"):
        await migrate(old, new)


@no_type_check
@pytest.mark.parametrize("batch_size", [None, 1])
async def test_a_relation_unwrapped_with_another_edge_model_carries_only_its_fields(
    db_driver, clear_database, batch_size
):
    old_models, old = declare(models("inner likelihood"))
    statement = await written(old_models, "inner likelihood", "chance")
    new_models, new = declare(models("plain"))

    # (Likelihood's `chance` is not Certainty's: not carried, and `level` is asked for)
    with pytest.raises(PanglossMigrationAnswerNeeded, match="level"):
        await migrate(old, new)
    await migrate(
        old,
        new,
        answer=with_answers(AlterEdgeModel={"defaults": {"level": 8}}),
        batch_size=batch_size,
    )
    assert values(db_driver) == own("Certainty", level=8)
    assert await read_levels(new_models, statement, False) == [8, 8, 8]


# --- one wrapper for another, the values moving ------------------------------------------------------------------


@no_type_check
@pytest.mark.parametrize("batch_size", [None, 1])
async def test_values_on_the_edge_into_a_wrapper_move_to_its_edges_to_what_it_holds(
    db_driver, clear_database, batch_size
):
    old_models, old = declare(models("outer"))
    statement = await written(old_models, "outer")
    new_models, new = declare(models("attested inner"))
    changes = await migrate(old, new, batch_size=batch_size)
    assert "ChangeWrapper" in [change.kind for change in changes]

    assert values(db_driver) == held("Certainty", level=True)
    assert await read_levels(new_models, statement, True) == [1, 2, 3]


@no_type_check
@pytest.mark.parametrize("batch_size", [None, 1])
async def test_values_on_a_wrappers_edges_to_what_it_holds_move_to_the_edge_into_it(
    db_driver, clear_database, batch_size
):
    old_models, old = declare(models("inner"))
    statement = await written(old_models, "inner")
    new_models, new = declare(models("attested outer"))
    # (no value asked for: each edge has the one it had)
    changes = await migrate(old, new, batch_size=batch_size)
    assert "ChangeWrapper" in [change.kind for change in changes]

    assert values(db_driver) == own("Certainty", level=True)
    assert await read_levels(new_models, statement, False) == [1, 2, 3]


@no_type_check
@pytest.mark.parametrize("batch_size", [None, 1])
async def test_values_moved_into_a_wrapper_of_another_edge_model_keep_only_its_fields(
    db_driver, clear_database, batch_size
):
    old_models, old = declare(models("outer"))
    statement = await written(old_models, "outer")
    new_models, new = declare(models("attested inner maybe"))
    await migrate(old, new, batch_size=batch_size)

    assert values(db_driver) == held("Maybe")
    assert await read_levels(new_models, statement, True, "chance") == [None] * 3


@no_type_check
async def test_a_wrapper_whose_targets_have_different_values_cannot_give_them_to_one_edge(
    db_driver, clear_database
):
    """(a reified relation may hold several: their values cannot all go on the one edge into it, and none is
    chosen)"""
    old_models, old = declare(models("inner"))
    ann = await old_models.Person.Create(label="Ann").save()
    bob = await old_models.Person.Create(label="Bob").save()

    def to(person, level):
        return {"type": "Person", "id": person.id, "edge_properties": {"level": level}}

    await old_models.Statement.Create(
        label="S",
        about={"type": "Identification", "target": [to(ann, 1), to(bob, 2)]},
        others=[],
    ).save()
    before = values(db_driver)
    _, new = declare(models("attested outer"))

    with pytest.raises(PanglossMigrationNotSupported, match="different values"):
        await migrate(old, new)
    assert values(db_driver) == before
