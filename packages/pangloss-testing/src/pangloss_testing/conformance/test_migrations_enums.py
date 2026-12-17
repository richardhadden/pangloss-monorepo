"""Enums are stored as the values of their members: changing a member, or the enum, is a change
to data like any other, wherever the value is kept (a field, a list, a `TypedDict`, an annotated
value, an edge)"""

from enum import Enum
from types import SimpleNamespace as ns
from typing import TypedDict, no_type_check

import pytest
from pangloss_models import (
    AnnotatedValue,
    Document,
    EdgeModel,
    Entity,
    PanglossMigrationAnswerNeeded,
    PanglossMigrationNotSupported,
    ViaEdge,
)
from pangloss_models.migrations import PossibleRename

from .helpers import run
from .migration_support import declare, migrate, with_answers

pytestmark = pytest.mark.asyncio(loop_scope="session")


def shade(**members: str) -> type[Enum]:
    return Enum("Shade", members)


def models(enum: type[Enum]):
    """A model that keeps the enum in every place it can be kept"""

    def declare_models():
        class Sizes(TypedDict):
            shade: enum
            shades: list[enum]
            other: str

        class Weighted[T](AnnotatedValue[T]):
            shade: enum

        class Certainty(EdgeModel):
            shade: enum

        class Person(Entity):
            pass

        class Statement(Document):
            favourite: enum
            others: list[enum]
            sizes: Sizes
            note: Weighted[str]
            about: ViaEdge[Person, Certainty]

        return ns(Person=Person, Statement=Statement)

    return declare_models


async def write_one(models_, name: str, first, second):
    person = await models_.Person.Create(label="P").save()
    return await models_.Statement.Create(
        label=name,
        favourite=first,
        others=[first, second, first],
        sizes={"shade": first, "shades": [second, first], "other": "green"},
        note={"value": "green", "shade": first},
        about={
            "type": "Person",
            "id": person.id,
            "edge_properties": {"shade": first},
        },
    ).save()


def stored(db_driver) -> dict:
    node = run(db_driver, "MATCH (n:Statement) RETURN n")[0]["n"]
    edges = run(db_driver, "MATCH ()-[e:about]->() RETURN e.shade AS shade")
    reverse = run(db_driver, "MATCH ()-[e:about_reverse]->() RETURN e.shade AS shade")
    return {
        "favourite": node["favourite"],
        "others": node["others"],
        "sizes": node["sizes"],
        "note": node["note"],
        "edge": edges[0]["shade"],
        "reverse": reverse[0]["shade"],
    }


V1 = {"RED": "red", "GREEN": "green", "BLUE": "blue"}


@no_type_check
async def test_a_value_that_changes_is_changed_wherever_it_is_stored(
    db_driver, clear_database
):
    old_enum, new_enum = shade(**V1), shade(**{**V1, "GREEN": "verde"})
    old_models, old = declare(models(old_enum))
    saved = await write_one(old_models, "S", old_enum.GREEN, old_enum.BLUE)
    new_models, new = declare(models(new_enum))

    changes = await migrate(old, new)
    assert [c.kind for c in changes] == ["AlterEnumMemberValue"]

    assert stored(db_driver) == {
        "favourite": "verde",
        "others": ["verde", "blue", "verde"],
        # (what is not the enum is not touched: the text "green" stays)
        "sizes": {"shade": "verde", "shades": ["blue", "verde"], "other": "green"},
        "note": {"value": "green", "shade": "verde"},
        "edge": "verde",
        "reverse": "verde",
    }
    read = await new_models.Statement.get(id=saved.id)
    assert read.favourite is new_enum.GREEN
    assert [m.name for m in read.others] == ["GREEN", "BLUE", "GREEN"]
    assert read.sizes["shade"] is new_enum.GREEN
    assert read.note.shade is new_enum.GREEN and read.note.value == "green"


@no_type_check
async def test_values_that_are_taken_off_a_member_go_to_the_one_it_is_given(
    db_driver, clear_database
):
    old_enum, new_enum = shade(**V1), shade(RED="red", BLUE="blue")
    old_models, old = declare(models(old_enum))
    saved = await write_one(old_models, "S", old_enum.GREEN, old_enum.BLUE)
    new_models, new = declare(models(new_enum))

    # (it has values: where, and how many, are said)
    with pytest.raises(
        PanglossMigrationAnswerNeeded, match=r"Statement\.favourite.*replacement"
    ):
        await migrate(old, new)

    await migrate(
        old, new, answer=with_answers(RemoveEnumMember={"replacement": "RED"})
    )
    assert stored(db_driver) == {
        "favourite": "red",
        "others": ["red", "blue", "red"],
        "sizes": {"shade": "red", "shades": ["blue", "red"], "other": "green"},
        "note": {"value": "green", "shade": "red"},
        "edge": "red",
        "reverse": "red",
    }
    read = await new_models.Statement.get(id=saved.id)
    assert read.favourite is new_enum.RED


@no_type_check
async def test_a_member_with_no_values_can_go_without_an_answer(
    db_driver, clear_database
):
    old_enum, new_enum = shade(**V1), shade(RED="red", GREEN="green")
    old_models, old = declare(models(old_enum))
    saved = await write_one(old_models, "S", old_enum.GREEN, old_enum.RED)
    new_models, new = declare(models(new_enum))

    await migrate(old, new)
    assert (await new_models.Statement.get(id=saved.id)).favourite is new_enum.GREEN


@no_type_check
async def test_a_member_renamed_with_its_value_changes_no_data(
    db_driver, clear_database
):
    old_enum, new_enum = shade(**V1), shade(RED="red", LIME="green", BLUE="blue")
    old_models, old = declare(models(old_enum))
    saved = await write_one(old_models, "S", old_enum.GREEN, old_enum.BLUE)
    before = stored(db_driver)
    new_models, new = declare(models(new_enum))

    changes = await migrate(old, new)
    assert [c.kind for c in changes] == ["RenameEnumMember"]
    assert stored(db_driver) == before
    assert (await new_models.Statement.get(id=saved.id)).favourite is new_enum.LIME


@no_type_check
async def test_a_member_renamed_and_given_another_value_is_both(
    db_driver, clear_database
):
    old_enum, new_enum = shade(**V1), shade(RED="red", LIME="lime", BLUE="blue")
    old_models, old = declare(models(old_enum))
    saved = await write_one(old_models, "S", old_enum.GREEN, old_enum.BLUE)
    new_models, new = declare(models(new_enum))

    rename = PossibleRename(what="enum_member", scope="Shade", old="GREEN", new="LIME")
    changes = await migrate(old, new, confirmed=[rename])
    assert [c.kind for c in changes] == ["RenameEnumMember", "AlterEnumMemberValue"]
    assert stored(db_driver)["favourite"] == "lime"
    assert (await new_models.Statement.get(id=saved.id)).favourite is new_enum.LIME


@no_type_check
async def test_a_renamed_enum_changes_no_data(db_driver, clear_database):
    old_enum = shade(**V1)
    new_enum = Enum("Hue", V1)
    old_models, old = declare(models(old_enum))
    saved = await write_one(old_models, "S", old_enum.GREEN, old_enum.BLUE)
    before = stored(db_driver)
    new_models, new = declare(models(new_enum))

    rename = PossibleRename(what="enum", old="Shade", new="Hue")
    changes = await migrate(old, new, confirmed=[rename])
    assert [c.kind for c in changes] == ["RenameEnum"]
    assert stored(db_driver) == before
    assert (await new_models.Statement.get(id=saved.id)).favourite is new_enum.GREEN


# ---------------------------------------------------------------------------
# Converting to and from an enum
# ---------------------------------------------------------------------------


def one_field(annotation):
    def declare_models():
        class Item(Entity):
            kind: annotation

        return ns(Item=Item)

    return declare_models


@no_type_check
async def test_a_string_becomes_an_enum_and_back(db_driver, clear_database):
    enum = Enum("Kind", {"BIG": "big", "SMALL": "small"})
    old_models, old = declare(one_field(str))
    good = await old_models.Item.Create(label="a", kind="big").save()
    bad = await old_models.Item.Create(label="b", kind="medium").save()
    new_models, new = declare(one_field(enum))

    # (one of them is not a member: that is said before anything changes)
    with pytest.raises(PanglossMigrationAnswerNeeded, match="cannot be converted"):
        await migrate(old, new)
    assert run(
        db_driver, "MATCH (i:Item) WHERE i.kind = 'medium' RETURN count(i) AS n"
    ) == [{"n": 1}]

    await migrate(
        old,
        new,
        answer=with_answers(
            AlterLiteralType={"on_failure": "default", "default": "small"}
        ),
    )
    assert (await new_models.Item.get(id=good.id)).kind is enum.BIG
    assert (await new_models.Item.get(id=bad.id)).kind is enum.SMALL

    # ... and back: the value is the text
    again_models, again = declare(one_field(str))
    await migrate(new, again)
    assert (await again_models.Item.get(id=good.id)).kind == "big"


@no_type_check
async def test_one_enum_becomes_another_by_the_names_of_the_members_or_a_mapping(
    db_driver, clear_database
):
    old_enum = Enum("Kind", {"BIG": "b", "SMALL": "s"})
    new_enum = Enum("Size", {"BIG": "large", "TINY": "tiny"})
    old_models, old = declare(one_field(old_enum))
    big = await old_models.Item.Create(label="a", kind=old_enum.BIG).save()
    small = await old_models.Item.Create(label="b", kind=old_enum.SMALL).save()
    new_models, new = declare(one_field(new_enum))

    # (not a rename of the enum)
    declined = [PossibleRename(what="enum", old="Kind", new="Size")]
    # BIG is BIG (its value changes with it); SMALL has no member of that name
    with pytest.raises(PanglossMigrationAnswerNeeded, match="cannot be converted"):
        await migrate(old, new, declined=declined)

    await migrate(
        old,
        new,
        declined=declined,
        answer=with_answers(AlterLiteralType={"mapping": {"SMALL": "TINY"}}),
    )
    assert (await new_models.Item.get(id=big.id)).kind is new_enum.BIG
    assert (await new_models.Item.get(id=small.id)).kind is new_enum.TINY
    assert run(db_driver, "MATCH (i:Item) RETURN i.kind AS k ORDER BY k") == [
        {"k": "large"},
        {"k": "tiny"},
    ]


@no_type_check
async def test_a_mapping_to_a_member_that_is_not_there_is_refused(
    db_driver, clear_database
):
    old_enum = Enum("Kind", {"BIG": "b"})
    new_enum = Enum("Size", {"HUGE": "h"})
    old_models, old = declare(one_field(old_enum))
    await old_models.Item.Create(label="a", kind=old_enum.BIG).save()
    _, new = declare(one_field(new_enum))
    with pytest.raises(PanglossMigrationNotSupported, match="not between members"):
        await migrate(
            old,
            new,
            declined=[PossibleRename(what="enum", old="Kind", new="Size")],
            answer=with_answers(AlterLiteralType={"mapping": {"BIG": "NOPE"}}),
        )


@no_type_check
async def test_an_enum_of_numbers_is_stored_as_numbers(db_driver, clear_database):
    enum = Enum("Level", {"LOW": 1, "HIGH": 2})
    bigger = Enum("Level", {"LOW": 1, "HIGH": 20})
    old_models, old = declare(one_field(enum))
    saved = await old_models.Item.Create(label="a", kind=enum.HIGH).save()
    assert run(db_driver, "MATCH (i:Item) RETURN i.kind AS k") == [{"k": 2}]

    new_models, new = declare(one_field(bigger))
    await migrate(old, new)
    assert run(db_driver, "MATCH (i:Item) RETURN i.kind AS k") == [{"k": 20}]
    assert (await new_models.Item.get(id=saved.id)).kind is bigger.HIGH


# (floats: matched by their value, not their text, which Memgraph writes otherwise than Python, `1` for `1.0`, and Neo4j
# too for some, `1.0E20` for `1e+20`; found 2026-12-16)
FLOATS = {"WHOLE": 1.0, "HALF": 0.5, "HUGE": 1e20}


@no_type_check
async def test_a_float_value_that_changes_is_changed_wherever_it_is_stored(
    db_driver, clear_database
):
    old_enum = Enum("Shade", FLOATS)
    new_enum = Enum("Shade", {**FLOATS, "WHOLE": 1.25, "HUGE": 2e20})
    old_models, old = declare(models(old_enum))
    saved = await write_one(old_models, "S", old_enum.WHOLE, old_enum.HUGE)
    new_models, new = declare(models(new_enum))

    changes = await migrate(old, new)
    assert sorted(c.kind for c in changes) == ["AlterEnumMemberValue"] * 2
    assert stored(db_driver) == {
        "favourite": 1.25,
        "others": [1.25, 2e20, 1.25],
        "sizes": {"shade": 1.25, "shades": [2e20, 1.25], "other": "green"},
        "note": {"value": "green", "shade": 1.25},
        "edge": 1.25,
        "reverse": 1.25,
    }
    read = await new_models.Statement.get(id=saved.id)
    assert read.favourite is new_enum.WHOLE
    assert [m.name for m in read.others] == ["WHOLE", "HUGE", "WHOLE"]


@no_type_check
async def test_values_taken_off_a_float_member_go_to_the_one_it_is_given(
    db_driver, clear_database
):
    old_enum = Enum("Shade", FLOATS)
    new_enum = Enum("Shade", {"HALF": 0.5, "HUGE": 1e20})
    old_models, old = declare(models(old_enum))
    saved = await write_one(old_models, "S", old_enum.WHOLE, old_enum.HALF)
    new_models, new = declare(models(new_enum))

    with pytest.raises(
        PanglossMigrationAnswerNeeded, match=r"Statement\.favourite.*replacement"
    ):
        await migrate(old, new)
    await migrate(
        old, new, answer=with_answers(RemoveEnumMember={"replacement": "HUGE"})
    )
    assert stored(db_driver) == {
        "favourite": 1e20,
        "others": [1e20, 0.5, 1e20],
        "sizes": {"shade": 1e20, "shades": [0.5, 1e20], "other": "green"},
        "note": {"value": "green", "shade": 1e20},
        "edge": 1e20,
        "reverse": 1e20,
    }
    assert (await new_models.Statement.get(id=saved.id)).favourite is new_enum.HUGE


@no_type_check
async def test_an_enum_of_floats_becomes_another_by_the_names_or_a_mapping(
    db_driver, clear_database
):
    old_enum = Enum("Kind", {"BIG": 1.0, "SMALL": 1e-300})
    new_enum = Enum("Size", {"BIG": 2.0, "TINY": 0.25})
    old_models, old = declare(one_field(old_enum))
    big = await old_models.Item.Create(label="a", kind=old_enum.BIG).save()
    small = await old_models.Item.Create(label="b", kind=old_enum.SMALL).save()
    new_models, new = declare(one_field(new_enum))

    await migrate(
        old,
        new,
        declined=[PossibleRename(what="enum", old="Kind", new="Size")],
        answer=with_answers(AlterLiteralType={"mapping": {"SMALL": "TINY"}}),
    )
    assert (await new_models.Item.get(id=big.id)).kind is new_enum.BIG
    assert (await new_models.Item.get(id=small.id)).kind is new_enum.TINY


@no_type_check
async def test_an_enum_of_floats_becomes_text_as_python_writes_it(
    db_driver, clear_database
):
    enum = Enum("Level", {"WHOLE": 1.0, "HUGE": 1e20})
    old_models, old = declare(one_field(enum))
    whole = await old_models.Item.Create(label="a", kind=enum.WHOLE).save()
    huge = await old_models.Item.Create(label="b", kind=enum.HUGE).save()
    new_models, new = declare(one_field(str))
    await migrate(old, new)
    assert (await new_models.Item.get(id=whole.id)).kind == "1.0"
    assert (await new_models.Item.get(id=huge.id)).kind == "1e+20"


def in_lists(enum: type[Enum]):
    """The enum in lists of maps: of annotated values and of `TypedDict`s, on a node and on an edge (Neo4j keeps each
    as JSON text, Memgraph as a list of maps)"""

    def declare_models():
        class Sized(TypedDict):
            shade: enum
            shades: list[enum]
            other: str

        class Weighted[T](AnnotatedValue[T]):
            shade: enum

        class Kept(EdgeModel):
            sizes: list[Sized] = []

        class Person(Entity):
            pass

        class Item(Entity):
            notes: list[Weighted[str]]
            sizes: list[Sized] = []
            about: list[ViaEdge[Person, Kept]] = []

        return ns(Item=Item, Person=Person)

    return declare_models


@no_type_check
async def write_in_lists(m, first, second, count=2):
    person = await m.Person.Create(label="P").save()
    saved = []
    for n in range(count):
        saved.append(
            await m.Item.Create(
                label=f"i{n}",
                notes=[
                    {"value": "green", "shade": first},
                    {"value": "x", "shade": second},
                ],
                sizes=[{"shade": second, "shades": [first, second], "other": "green"}],
                about=[
                    {
                        "type": "Person",
                        "id": person.id,
                        "edge_properties": {
                            "sizes": [{"shade": first, "shades": [], "other": "o"}]
                        },
                    }
                ],
            ).save()
        )
    # (and one with none of it)
    await m.Item.Create(label="empty", notes=[], about=[]).save()
    return saved


@no_type_check
async def read_in_lists(m, saved):
    out = []
    for one in saved:
        read = await m.Item.get(id=one.id)
        out.append(
            (
                [(n.value, n.shade.name) for n in read.notes],
                [
                    (s["shade"].name, [x.name for x in s["shades"]], s["other"])
                    for s in read.sizes
                ],
                [
                    [s["shade"].name for s in edge.edge_properties.sizes]
                    for edge in read.about
                ],
            )
        )
    return out


@no_type_check
@pytest.mark.parametrize("batch_size", [None, 1])
async def test_a_value_that_changes_is_changed_in_lists_of_maps_and_back(
    db_driver, clear_database, batch_size
):
    """On Neo4j the lists are JSON text, rewritten in Python a page at a time (`operations.rewrite_enum_in_text`); on
    Memgraph in Cypher. The same values, the same dry run, and going back gives the values back"""
    from pangloss_cypher.migrations import dry_run
    from pangloss_models.migrations import data_view, diff
    from pangloss_models.migrations.reverse import reverse_changes
    from pangloss_testing.under_test.database import current

    from pangloss_cypher.migrations import apply_changes

    old_enum, new_enum = shade(**V1), shade(**{**V1, "GREEN": "verde"})
    old_models, old = declare(in_lists(old_enum))
    saved = await write_in_lists(old_models, old_enum.GREEN, old_enum.BLUE)
    before = await read_in_lists(old_models, saved)
    new_models, new = declare(in_lists(new_enum))

    # (a dry run counts what would be set, and sets nothing: a property of each of the two items, and of each of their
    # four edges, forward and reverse, for the list on the edges)
    reports, _ = await dry_run(current(), old, diff(old, new).changes)
    (report,) = reports
    assert report.status == "counted", report
    assert report.counts.get("properties_set") == 2 + 2 + 4, report
    assert await read_in_lists(old_models, saved) == before

    changes = await migrate(old, new, batch_size=batch_size)
    assert [c.kind for c in changes] == ["AlterEnumMemberValue"]
    assert (
        await read_in_lists(new_models, saved)
        == [
            (
                [("green", "GREEN"), ("x", "BLUE")],
                [("BLUE", ["GREEN", "BLUE"], "green")],
                [["GREEN"]],
            )
        ]
        * 2
    )
    # (what is stored is the new value, and the text "green" that is not the enum is not touched)
    stored = run(db_driver, "MATCH (n:Item) WHERE n.label = 'i0' RETURN n")[0]["n"]
    text = str(stored)
    assert "verde" in text and "green" in text

    # (and back)
    reversal = reverse_changes(list(changes), data_view(old))
    await apply_changes(current(), new, reversal.changes)
    old_again, _ = declare(in_lists(old_enum))
    assert await read_in_lists(old_again, saved) == before


@no_type_check
async def test_values_taken_off_a_member_in_lists_of_maps_are_counted_and_moved(
    db_driver, clear_database
):
    old_enum, new_enum = shade(**V1), shade(RED="red", BLUE="blue")
    old_models, old = declare(in_lists(old_enum))
    saved = await write_in_lists(old_models, old_enum.GREEN, old_enum.BLUE, count=1)
    new_models, new = declare(in_lists(new_enum))

    # (where they are, and how many, are said before anything changes)
    with pytest.raises(PanglossMigrationAnswerNeeded, match=r"1 Item\.notes"):
        await migrate(old, new)
    await migrate(
        old, new, answer=with_answers(RemoveEnumMember={"replacement": "RED"})
    )
    assert await read_in_lists(new_models, saved) == [
        (
            [("green", "RED"), ("x", "BLUE")],
            [("BLUE", ["RED", "BLUE"], "green")],
            [["RED"]],
        )
    ]


@no_type_check
async def test_a_rewrite_of_lists_of_maps_in_batches_goes_on_from_where_the_last_batch_stopped(
    db_driver, clear_database, monkeypatch
):
    """On Neo4j, a rewrite in batches of the JSON text keeps its place in the database between batches (a
    `PGMigrationCursor`): each row is read about once, not again from the start by every batch, and the place is
    forgotten when the holder is done. (A dry run, and a rewrite at once, keep no place)"""
    from pangloss_cypher.migrations import dry_run, operations
    from pangloss_models.migrations import diff

    from pangloss_testing.backends import under_test
    from pangloss_testing.under_test.database import current

    if under_test().name != "neo4j":
        pytest.skip(
            "only Neo4j keeps lists of maps as text, rewritten a page at a time"
        )
    # (small pages, so that reading from the start would be seen)
    monkeypatch.setattr(operations, "ANNOTATED_PAGE", 4)
    count = 20
    old_enum, new_enum = shade(**V1), shade(**{**V1, "GREEN": "verde"})
    old_models, old = declare(in_lists(old_enum))
    saved = await write_in_lists(old_models, old_enum.GREEN, old_enum.BLUE, count)
    new_models, new = declare(in_lists(new_enum))

    await dry_run(current(), old, diff(old, new).changes)
    assert run(db_driver, f"MATCH (c:{operations.CURSOR_LABEL}) RETURN c") == []

    operations.TEXT_ROWS_READ[0] = 0
    await migrate(old, new, batch_size=3)
    read = operations.TEXT_ROWS_READ[0]
    # (four holders: the items' notes and sizes, the sizes on the edges each way. Each is read once, with a page more
    # for each batch, where it stopped; read again from the start by each of the batches it would be over 600)
    items, edges = count + 1, count
    rows = 2 * items + 2 * edges
    batches = -(-count // 3) + 1
    assert read <= rows + 4 * batches * 4, read
    assert run(db_driver, f"MATCH (c:{operations.CURSOR_LABEL}) RETURN c") == []
    assert (
        await read_in_lists(new_models, saved)
        == [
            (
                [("green", "GREEN"), ("x", "BLUE")],
                [("BLUE", ["GREEN", "BLUE"], "green")],
                [["GREEN"]],
            )
        ]
        * count
    )
