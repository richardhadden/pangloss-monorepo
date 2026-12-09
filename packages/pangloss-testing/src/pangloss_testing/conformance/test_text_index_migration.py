"""A text index that a migration changes under the same name (another property): the old one is dropped before the new
one is made, so that the database has the new one after it (`RemoveIndex.phase`), as with a vector index"""

import copy

import pytest
from pangloss_cypher.migrations import apply_changes
from pangloss_models.migrations import diff
from pangloss_models.migrations import changes as c
from pangloss_models.migrations.files import EMPTY_SNAPSHOT
from pangloss_testing.backends import under_test
from pangloss_testing.under_test.database import current

from .helpers import DATABASE_NAME

pytestmark = pytest.mark.asyncio(loop_scope="session")

LABEL = "PgTestText"
NAME = "pg_test_text"
OLD = {"kind": "text", "label": LABEL, "properties": ["label"], "name": NAME}
NEW = {**OLD, "properties": ["note"]}


def text_indexes(db_driver) -> dict[str, tuple[str, tuple[str, ...]]]:
    """The text indexes of the database, by name: (label, properties), as the backend lists them"""
    with db_driver.session(database=DATABASE_NAME) as session:  # (not in a transaction)
        if under_test().name == "neo4j":
            rows = session.run(
                "SHOW INDEXES YIELD name, type, labelsOrTypes, properties WHERE type = 'FULLTEXT' RETURN *"
            ).data()
            return {
                r["name"]: (r["labelsOrTypes"][0], tuple(r["properties"])) for r in rows
            }
        found = {}
        for r in session.run("SHOW INDEX INFO").data():
            kind = r["index type"]
            if kind.startswith("label_text (name: "):
                name = kind.removeprefix("label_text (name: ").removesuffix(")")
                properties = r["property"]
                found[name] = (
                    r["label"],
                    tuple(properties)
                    if isinstance(properties, list)
                    else (properties,),
                )
        return found


def with_indexes(*entries) -> dict:
    state = copy.deepcopy(EMPTY_SNAPSHOT)
    state["indexes"] = [copy.deepcopy(e) for e in entries]
    return state


async def drop_test_index() -> None:
    for entry in (OLD, NEW):
        await apply_changes(current(), EMPTY_SNAPSHOT, [c.RemoveIndex(index=entry)])


async def test_a_text_index_whose_property_changes_under_the_same_name_is_made_again_on_the_new_property(
    db_driver, clear_database
):
    await drop_test_index()
    try:
        state = await apply_changes(current(), EMPTY_SNAPSHOT, [c.AddIndex(index=OLD)])
        assert text_indexes(db_driver)[NAME] == (LABEL, ("label",))

        changes = diff(with_indexes(OLD), with_indexes(NEW)).changes
        assert changes == [c.RemoveIndex(index=OLD), c.AddIndex(index=NEW)]
        state = await apply_changes(current(), state, changes)

        assert text_indexes(db_driver).get(NAME) == (LABEL, ("note",))
        assert state["indexes"] == [NEW]
    finally:
        await drop_test_index()
    assert NAME not in text_indexes(db_driver)
