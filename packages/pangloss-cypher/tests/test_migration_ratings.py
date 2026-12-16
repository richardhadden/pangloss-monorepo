"""The rating of every change (`safety`), stated once: it says what the change does to the data, as it is written with
its answers, and so agrees with what the data handler does (`operations.DATA_HANDLERS`, `DDL_HANDLERS`) and with
whether undoing it brings back what was there (`reverse.loses_information`).

- `safe`: nothing stored is changed (nothing, the database's structure, or a check that fails the migration);
- `additive`: values are given only where there were none;
- `transforming`: what is stored is rewritten, and none of it is lost;
- `lossy`: something stored is removed or written over;
- `manual`: it cannot be made (written by hand).

`ROWS` has a row for each change (several where its answers change what it does): a change class with no row fails
the test. Only `lossy` changes what a command does (`[LOSES DATA]`, the backup and the confirmation): see
implementation_docs/migrations.md, 7.1. No database: the checks are run on a transaction that records what it is
given."""

import asyncio
from dataclasses import dataclass
from types import SimpleNamespace

import pytest
from pangloss_cypher.migrations import operations
from pangloss_models import PanglossMigrationAnswerNeeded, PanglossMigrationNotSupported
from pangloss_models.migrations import changes as c
from pangloss_models.migrations.reverse import loses_information

# What a change does to what is stored, and the rating that says it
RATING = {
    "nothing": "safe",
    "structure": "safe",
    "checks": "safe",
    "adds": "additive",
    "rewrites": "transforming",
    "removes": "lossy",
    "refused": "manual",
}


@dataclass(frozen=True)
class Row:
    change: c.Change
    does: str
    # Whether undoing it does not bring back what was there, though it is not lossy
    loses: bool = False


INDEX = {"kind": "label", "label": "Person", "properties": []}
UNIQUE = {"kind": "unique", "label": "Person", "properties": ["id"]}
INT, TEXT = {"type": "int"}, {"type": "str"}
WRAPPER = dict(
    model="Statement", name="about", wrapper="Sure", wrapper_kind="reifiedRelation"
)
EMBEDDED = dict(model="Statement", name="date", old_model="A", new_model="B")
TARGET = dict(model="Statement", name="about", removed=["entity:Group"])

ROWS = [
    # --- enums (stored as their values)
    Row(c.CreateEnum(enum="Mood"), "nothing"),
    Row(c.AddEnumMember(enum="Mood", member="CALM", value="calm"), "nothing"),
    Row(c.RenameEnumMember(enum="Mood", old="SAD", new="GLUM"), "nothing"),
    Row(c.RenameEnum(old="Mood", new="Humour"), "nothing"),
    Row(c.RemoveEnum(enum="Mood"), "nothing"),
    Row(c.AlterEnumMemberValue(enum="Mood", member="SAD", old="sad", new="glum"), "rewrites"),
    # (no replacement: it fails if any value has it; with one, merged with that member's, they cannot be told apart)
    Row(c.RemoveEnumMember(enum="Mood", member="SAD"), "checks"),
    Row(c.RemoveEnumMember(enum="Mood", member="SAD", replacement="HAPPY"), "removes"),
    # --- models
    Row(c.CreateModel(model="Place", model_kind="Entity"), "nothing"),
    Row(c.DeleteModel(model="Place", model_kind="Entity"), "removes"),
    Row(c.RenameModel(old="Place", new="Site"), "rewrites"),
    Row(c.AlterModelKind(model="Place", old="Entity", new="Document"), "refused"),
    Row(c.AlterModelLabels(model="Place", added=["Located"]), "rewrites"),
    Row(c.AlterModelOption(model="Place", option="abstract", old=False, new=True), "nothing"),
    Row(c.RecomputeFulfils(model="Place"), "rewrites"),
    # --- fields
    Row(c.AddField(model="Person", name="born", field_kind="literal", needs_value=True, default=1), "adds"),
    Row(c.AddField(model="Person", name="home", field_kind="relation", needs_value=False), "nothing"),
    Row(c.RemoveField(model="Person", name="born", field_kind="literal"), "removes"),
    Row(c.RemoveField(model="Person", name="home", field_kind="relation", absorbed=True), "nothing"),
    Row(c.RenameField(model="Person", old="born", new="birth"), "rewrites"),
    Row(c.ChangeFieldKind(model="Person", name="born", old="literal", new="relation"), "refused"),
    # (a value converted may not convert back as it was: undone, it is not what it was)
    Row(c.AlterLiteralType(model="Person", name="born", old=TEXT, new=INT), "rewrites", loses=True),
    Row(c.AlterLiteralType(model="Person", name="born", old=TEXT, new=INT, on_failure="fail"), "rewrites", loses=True),
    Row(c.AlterLiteralType(model="Person", name="born", old=TEXT, new=INT, on_failure="null"), "removes"),
    Row(c.AlterLiteralType(model="Person", name="born", old=TEXT, new=INT, on_failure="default", default=0), "removes"),
    Row(
        c.AlterLiteralType(
            model="Person", name="mood", old=TEXT, new={"type": "enum", "enum": "Mood"}, mapping={"sad": "SAD", "low": "SAD"}
        ),
        "removes",
    ),
    Row(c.AlterListItemType(model="Person", name="years", old=TEXT, new=INT), "rewrites", loses=True),
    Row(c.AlterListItemType(model="Person", name="years", old=TEXT, new=INT, on_failure="null"), "removes"),
    Row(c.AlterNullability(model="Person", name="born", nullable=True), "nothing"),
    # (made required: a literal is given `default` where it has none, and undone, those values stay; a relation or an
    # embedded object has no default, and is checked)
    Row(c.AlterNullability(model="Person", name="born", nullable=False, default=1), "adds", loses=True),
    Row(c.AlterNullability(model="Statement", name="about", nullable=False), "checks"),
    Row(c.LiteralToAnnotatedValue(model="Person", name="name", annotated_model="Sure"), "rewrites"),
    Row(c.AnnotatedValueToLiteral(model="Person", name="name", annotated_model="Sure"), "removes"),
    Row(
        c.AlterAnnotatedValue(
            model="Person", name="name", old_model="Sure", new_model="Sourced", old_value_type=TEXT, new_value_type=TEXT
        ),
        "rewrites",
    ),
    Row(
        c.AlterAnnotatedValue(
            model="Person", name="name", old_model="Sure", new_model="Sure", old_value_type=TEXT, new_value_type=INT
        ),
        "rewrites",
        loses=True,
    ),
    Row(
        c.AlterAnnotatedValue(
            model="Person",
            name="name",
            old_model="Sure",
            new_model="Sourced",
            old_value_type=TEXT,
            new_value_type=TEXT,
            dropped=["certainty"],
        ),
        "removes",
    ),
    Row(
        c.AlterAnnotatedValue(
            model="Person",
            name="name",
            old_model="Sure",
            new_model="Sure",
            old_value_type=TEXT,
            new_value_type=INT,
            on_failure="null",
        ),
        "removes",
    ),
    # --- embedded objects
    Row(
        c.AlterEmbedded(
            model="Statement", name="date", old_model="A", new_model=None, added_types=["B"], types=["A", "B"]
        ),
        "nothing",
    ),
    Row(c.AlterEmbedded(**EMBEDDED), "checks"),
    Row(c.AlterEmbedded(**EMBEDDED, on_narrowing="fail"), "checks"),
    Row(c.AlterEmbedded(**EMBEDDED, on_narrowing="remove"), "removes"),
    Row(c.LiteralsToEmbedded(model="Person", name="date", embedded_model="A", fields=["year"]), "rewrites"),
    Row(c.EmbeddedToLiterals(model="Person", name="date", embedded_model="A", fields=["year"]), "removes"),
    # --- relations
    Row(c.AlterRelationTarget(model="Statement", name="about", added=["entity:Group"]), "nothing"),
    Row(c.AlterRelationTarget(**TARGET), "checks"),
    Row(c.AlterRelationTarget(**TARGET, on_narrowing="remove"), "removes"),
    Row(c.AlterCardinality(model="Statement", name="about", many=True), "nothing"),
    Row(c.AlterCardinality(model="Statement", name="about", many=False), "checks"),
    Row(c.AlterCardinality(model="Statement", name="about", many=False, keep="first"), "removes"),
    Row(c.AlterReverseName(model="Statement", name="about", old="about_reverse", new="is_about"), "rewrites"),
    Row(c.AlterParentFields(model="Statement", name="about", added=["subject"]), "adds"),
    Row(c.AlterParentFields(model="Statement", name="about", removed=["subject"]), "removes"),
    Row(c.AlterEdgeModel(model="Statement", name="about", new=["Certainty"]), "adds"),
    Row(c.AlterEdgeModel(model="Statement", name="about", old=["Certainty"]), "removes"),
    Row(c.WrapRelation(**WRAPPER), "rewrites"),
    Row(c.UnwrapRelation(**WRAPPER), "removes"),
    # (the values of the fields the new wrapper has not are taken off: the change does not know whether there are any)
    Row(
        c.ChangeWrapper(
            model="Statement", name="about", old_wrapper="Sure", new_wrapper="Doubted", wrapper_kind="reifiedRelation"
        ),
        "removes",
    ),
    Row(c.RecordEdgeModels(), "rewrites"),
    # --- the database's structure
    Row(c.AddIndex(index=INDEX), "structure"),
    Row(c.RemoveIndex(index=INDEX), "structure"),
    Row(c.AddConstraint(constraint=UNIQUE), "structure"),
    Row(c.RemoveConstraint(constraint=UNIQUE), "structure"),
    # --- by hand: as they say
    Row(c.RunCypher(query="MATCH (n) RETURN n"), "rewrites"),
    Row(c.RunCypher(query="MATCH (n) DETACH DELETE n", lossy=True), "removes"),
    Row(c.RunPython(function="somewhere:move"), "rewrites"),
    Row(c.RunPython(function="somewhere:drop", lossy=True), "removes"),
    Row(c.StateOnly(changes=(c.RenameField(model="Person", old="born", new="birth"),)), "nothing"),
]  # fmt: skip


def test_every_change_has_a_row():
    covered = {type(row.change) for row in ROWS}
    missing = sorted(
        name for name, cls in c._change_types().items() if cls not in covered
    )
    assert missing == [], f"give these a row of ROWS: {missing}"


@pytest.mark.parametrize("row", ROWS, ids=lambda row: f"{row.change.kind}-{row.does}")
def test_the_rating_says_what_the_change_does(row: Row):
    assert row.change.safety == RATING[row.does]
    assert loses_information(row.change) == row.loses
    if row.loses:
        # (undoing what changed nothing loses nothing, and a lossy change makes its undoing lossy by its rating)
        assert row.does in ("adds", "rewrites")


def test_the_rating_agrees_with_the_handler_of_the_change():
    for row in ROWS:
        kind = type(row.change)
        handler = operations.DATA_HANDLERS.get(kind)
        assert (kind in operations.DDL_HANDLERS) == (row.does == "structure"), row
        if row.does == "structure":
            continue
        assert handler is not None, row
        if handler is operations.nothing:
            assert row.does == "nothing", row
        refused = "manual" in handler.__qualname__
        assert refused == (row.does == "refused"), row


class Recorded:
    def __init__(self, rows):
        self.rows = rows

    async def data(self):
        return self.rows


class Transaction:
    """Records each statement; answers each with a count of 2 of whatever it counts"""

    def __init__(self):
        self.ran: list[str] = []

    async def run(self, query, params):
        self.ran.append(" ".join(query.split()))
        return Recorded(
            [{"violations": 2, "several": 2, "without": 2, "count": 2, "done": 0}]
        )


PERSON = {"kind": "Entity", "labels": ["Person"], "fields": []}
STATEMENT = {
    "kind": "Document",
    "labels": ["Statement"],
    "fields": [
        {
            "name": "about",
            "kind": "relation",
            "many": False,
            "nullable": True,
            "options": [
                {"kind": "entity", "type": "Person"},
                {"kind": "entity", "type": "Group"},
            ],
            "storage": {"kind": "edge", "edges": [["about", "about_reverse"]]},
        },
        {
            "name": "date",
            "kind": "embedded",
            "model": "A",
            "types": [],
            "nullable": True,
            "storage": {"kind": "edge", "edges": [["date", "date_reverse"]]},
        },
        {
            "name": "mood",
            "kind": "literal",
            "type": {"type": "enum", "enum": "Mood"},
            "storage": {"kind": "property"},
        },
    ],
}
STATE = {
    "models": {"Person": PERSON, "Group": {**PERSON, "labels": ["Group"]}, "Statement": STATEMENT},
    "enums": {"Mood": {"name": "Mood", "members": [{"name": "HAPPY", "value": "happy"}, {"name": "SAD", "value": "sad"}]}},
}  # fmt: skip
WRITES = ("SET ", "DELETE ", "REMOVE ", "CREATE ", "MERGE ")


@pytest.mark.parametrize(
    "row",
    [row for row in ROWS if row.does == "checks"],
    ids=lambda row: row.change.kind,
)
def test_a_change_that_only_checks_fails_before_it_writes_anything(
    row: Row, monkeypatch
):
    """Where something is in the way (a count of 2), it fails, and nothing it ran writes"""
    # (an enum's values are tested as the backend stores them: a stand-in)
    monkeypatch.setattr(
        operations,
        "migration_dialect",
        lambda: SimpleNamespace(
            enum_test=lambda node, prop, *_: f"{node}.{prop} IN $keys",
            enum_rewrite=lambda node, prop, *_: [(f"{node}.{prop}", "$values")],
        ),
    )
    tx = Transaction()
    with pytest.raises((PanglossMigrationAnswerNeeded, PanglossMigrationNotSupported)):
        asyncio.run(operations.DATA_HANDLERS[type(row.change)](tx, row.change, STATE))
    assert tx.ran, "it looked at nothing"
    assert not [query for query in tx.ran if any(write in query for write in WRITES)]
