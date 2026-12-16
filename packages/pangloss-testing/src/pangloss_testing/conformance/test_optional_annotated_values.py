"""An annotated value declared optional (`nickname: WithCertainty[str] | None`) may be left out or given as `None`: it
is stored as no map (no property; on Neo4j no flattened properties) and read back as `None`; one given is the map, as a
required one is; an update can take it away or give it again, on a head and on a node below it. It is not searchable (as
a required one is not): a search of the class finds the items with and without it"""

from typing import no_type_check

import pytest
from pangloss_models import (
    AnnotatedValue,
    Document,
    Entity,
    Match,
    PanglossSearchError,
    initialise,
)

from .helpers import count_nodes, run

pytestmark = pytest.mark.asyncio(loop_scope="session")


@no_type_check
def declare():
    class WithCertainty[T](AnnotatedValue[T]):
        certainty: int

    class Person(Entity):
        nickname: WithCertainty[str] | None = None

    class Naming(Document):
        name: WithCertainty[str] | None = None

    class Register(Document):
        namings: list[Naming]

    initialise()
    return Person, Naming, Register


def stored(db_driver, label: str, field: str) -> list:
    """The field as it is on the nodes of a class (decoded on Neo4j), each node's, by label; a node without it as None"""
    rows = run(db_driver, f"MATCH (n:{label}) RETURN n ORDER BY n.label")
    return [row["n"].get(field) for row in rows]


@no_type_check
async def test_left_out_is_no_map_and_reads_back_as_none(db_driver, clear_database):
    Person, Naming, _ = declare()

    left_out = await Person.Create(label="Ann").save()
    given_none = await Person.Create(label="Bob", nickname=None).save()
    naming = await Naming.Create(label="A naming").save()

    assert stored(db_driver, "Person", "nickname") == [None, None]
    # (no flattened property either: nothing of the field's name is on the node)
    for row in run(db_driver, "MATCH (n:Person) RETURN keys(n) AS k"):
        assert not [key for key in row["k"] if key.startswith("nickname")]
    assert (await Person.get(left_out.id)).nickname is None
    assert (await Person.get(given_none.id)).nickname is None
    assert (await Naming.get(naming.id)).name is None
    # (a property of the node, never a node of its own)
    assert count_nodes(db_driver, "WithCertainty") == 0


@no_type_check
async def test_given_is_the_map_and_reads_back_as_it(db_driver, clear_database):
    Person, Naming, _ = declare()

    saved = await Person.Create(
        label="Ann", nickname={"value": "Annie", "certainty": 2}
    ).save()
    naming = await Naming.Create(
        label="A naming", name={"value": "Ann", "certainty": 3}
    ).save()

    assert stored(db_driver, "Person", "nickname") == [
        {"value": "Annie", "certainty": 2}
    ]
    read = await Person.get(saved.id)
    assert (read.nickname.value, read.nickname.certainty) == ("Annie", 2)
    assert (await Naming.get(naming.id)).name.value == "Ann"
    dumped = read.model_dump(by_alias=True)
    assert dumped["nickname"] == {"value": "Annie", "certainty": 2}


@no_type_check
async def test_an_update_takes_it_away_and_gives_it_again(db_driver, clear_database):
    Person, _, _ = declare()
    saved = await Person.Create(
        label="Ann", nickname={"value": "Annie", "certainty": 2}
    ).save()

    # (left out of the update: taken away)
    await Person.Update(id=saved.id, label="Ann").save()
    assert (await Person.get(saved.id)).nickname is None
    assert stored(db_driver, "Person", "nickname") == [None]
    for row in run(db_driver, "MATCH (n:Person) RETURN keys(n) AS k"):
        assert not [key for key in row["k"] if key.startswith("nickname")]

    await Person.Update(
        id=saved.id, label="Ann", nickname={"value": "Nan", "certainty": 1}
    ).save()
    read = await Person.get(saved.id)
    assert (read.nickname.value, read.nickname.certainty) == ("Nan", 1)

    # (given as None: taken away)
    await Person.Update(id=saved.id, label="Ann", nickname=None).save()
    assert (await Person.get(saved.id)).nickname is None


@no_type_check
async def test_on_a_node_below_the_head_an_update_takes_it_away_and_gives_it_again(
    db_driver, clear_database
):
    _, _, Register = declare()
    saved = await Register.Create(
        label="Register",
        namings=[
            {
                "type": "Naming",
                "label": "First",
                "name": {"value": "Ann", "certainty": 3},
            },
            {"type": "Naming", "label": "Second"},
        ],
    ).save()

    read = await Register.get(saved.id)
    by_label = {naming.label: naming for naming in read.namings}
    assert by_label["First"].name.value == "Ann"
    assert by_label["Second"].name is None
    assert stored(db_driver, "Naming", "name") == [
        {"value": "Ann", "certainty": 3},
        None,
    ]

    await Register.Update(
        id=saved.id,
        label="Register",
        namings=[
            {"type": "Naming", "label": "First"},
            {
                "type": "Naming",
                "label": "Second",
                "name": {"value": "Bo", "certainty": 1},
            },
        ],
    ).save()
    read = await Register.get(saved.id)
    by_label = {naming.label: naming for naming in read.namings}
    assert by_label["First"].name is None
    assert (by_label["Second"].name.value, by_label["Second"].name.certainty) == (
        "Bo",
        1,
    )


@no_type_check
async def test_it_is_not_searched_by_and_a_search_finds_items_with_and_without_it(
    db_driver, clear_database
):
    Person, _, _ = declare()
    await Person.Create(label="Ann", nickname={"value": "Annie", "certainty": 2}).save()
    await Person.Create(label="Bob").save()

    found = await Person.search(Match(where={}))
    assert sorted(item.label for item in found.results) == ["Ann", "Bob"]
    with pytest.raises(PanglossSearchError, match="cannot be searched yet"):
        await Person.search(Match(where={"nickname": {"exists": True}}))
