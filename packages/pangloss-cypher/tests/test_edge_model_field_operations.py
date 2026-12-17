"""A field of an edge model added, removed or renamed (`migrations.operations`): made on the edges that say they are
of it (`pg_edge_model`), not on nodes of its label, which it has none of; in batches as "edges". No database: the
statements are recorded by a stand-in transaction. What they do to a database is the conformance suite's
(`test_migrations_edge_model_fields.py`)"""

import asyncio

import pytest
from pangloss_cypher.migrations import operations
from pangloss_cypher.migrations.operations import apply_edges, apply_change, batch_kind
from pangloss_models import PanglossMigrationAnswerNeeded
from pangloss_models.migrations import changes as c

LEVEL = {
    "name": "level",
    "kind": "literal",
    "type": {"type": "int"},
    "nullable": False,
    "storage": {"kind": "property"},
}
NOTE = {
    "name": "note",
    "kind": "literal",
    "type": {"type": "str"},
    "nullable": False,
    "storage": {"kind": "property"},
}
STATE = {
    "models": {
        "Certainty": {"kind": "EdgeModel", "fields": [LEVEL], "labels": []},
        "Person": {"kind": "Entity", "fields": [LEVEL], "labels": ["Person"]},
    },
    "enums": {},
}


class Result:
    def __init__(self, rows):
        self.rows = rows

    async def data(self):
        return self.rows


class Transaction:
    """Records each statement; answers `rows` to each (a count of 0 and something found, by default)"""

    def __init__(self, rows=None):
        self.ran: list[tuple[str, dict]] = []
        self.rows = rows if rows is not None else [{"done": 0, "found": 1}]

    async def run(self, query, params):
        self.ran.append((" ".join(query.split()), params))
        return Result(self.rows)


@pytest.fixture(autouse=True)
def no_rederive(monkeypatch):
    async def nothing(tx, change):
        return None

    monkeypatch.setattr(operations, "rederive", nothing)


def add(model="Certainty", default=5):
    return c.AddField(
        model=model,
        name="note",
        field_kind="literal",
        needs_value=True,
        definition=NOTE,
        default=default,
    )


def test_a_change_to_an_edge_model_s_field_is_made_in_batches_of_edges():
    assert batch_kind(add(), STATE) == "edges"
    assert (
        batch_kind(
            c.RemoveField(model="Certainty", name="level", field_kind="literal"), STATE
        )
        == "edges"
    )
    assert (
        batch_kind(c.RenameField(model="Certainty", old="level", new="grade"), STATE)
        == "edges"
    )
    # (a field that needs no value changes no edge)
    optional = c.AddField(
        model="Certainty",
        name="note",
        field_kind="literal",
        needs_value=False,
        definition={**NOTE, "nullable": True},
    )
    assert batch_kind(optional, STATE) is None
    # (a model's field is as it was: its nodes by their ids)
    assert batch_kind(add("Person"), STATE) == "window"


def test_the_statements_select_the_edges_of_the_edge_model_both_of_each_pair():
    tx = Transaction()
    asyncio.run(apply_change(tx, add(), STATE))
    asyncio.run(
        apply_change(
            tx,
            c.RemoveField(model="Certainty", name="level", field_kind="literal"),
            STATE,
        )
    )
    asyncio.run(
        apply_change(
            tx, c.RenameField(model="Certainty", old="level", new="grade"), STATE
        )
    )
    queries = [query for query, _ in tx.ran]
    assert queries == [
        "MATCH ()-[e]->() WHERE e.pg_edge_model = $_edge_model AND (e.`note` IS NULL) SET e.`note` = $default "
        "RETURN count(e) AS done",
        "MATCH ()-[e]->() WHERE e.pg_edge_model = $_edge_model AND (e.`level` IS NOT NULL) SET e.`level` = null "
        # (and the offset an aware datetime was written at, kept beside the value: `literals.offset_name`)
        "REMOVE e.`level#offset` RETURN count(e) AS done",
        "MATCH ()-[e]->() WHERE e.pg_edge_model = $_edge_model AND (e.`level` IS NOT NULL) "
        "SET e.`grade` = e.`level` FOREACH (pg_o IN CASE WHEN e.`level#offset` IS NULL THEN [] "
        "ELSE [e.`level#offset`] END | SET e.`grade#offset` = pg_o) "
        "REMOVE e.`level`, e.`level#offset` RETURN count(e) AS done",
    ]
    assert [params["_edge_model"] for _, params in tx.ran] == ["Certainty"] * 3
    assert tx.ran[0][1]["default"] == 5
    # (no node is looked for)
    assert not any(":`Certainty`" in query for query in queries)


def test_a_batch_takes_that_many_edges_and_says_how_many():
    tx = Transaction(rows=[{"done": 2}])
    assert asyncio.run(apply_edges(tx, add(), STATE, 2)) == 2
    assert "WITH e LIMIT 2 SET e.`note`" in tx.ran[0][0]


def test_a_required_field_wants_a_value_only_when_there_are_edges():
    with pytest.raises(PanglossMigrationAnswerNeeded, match="edges that exist"):
        asyncio.run(apply_change(Transaction(), add(default=None), STATE))
    nothing = Transaction(rows=[])
    asyncio.run(apply_change(nothing, add(default=None), STATE))
    assert len(nothing.ran) == 1 and "LIMIT 1" in nothing.ran[0][0]
