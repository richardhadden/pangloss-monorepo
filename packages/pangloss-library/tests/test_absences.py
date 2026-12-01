"""Expectations seen from an entity and from a document (`pangloss_library.absences`; the plan's step 8.5), without a
database: which statements count as denied (not prescribed), which classes and edges are read, the newest judgement,
which statements are considered under the cap, what a document holds, and what the routes give."""

import datetime
import importlib
from types import SimpleNamespace
from typing import no_type_check
from uuid import uuid7

import pytest
from pangloss_core import ClientSettings
from pangloss_core import settings as core_settings
from pangloss_models import (
    Cites,
    Document,
    Entity,
    Modal,
    ModelRegistry,
    SemanticSpace,
    initialise,
)


@pytest.fixture(autouse=True)
def clear_registry():
    # (models initialised with a database module that needs no database)
    saved = core_settings.__dict__.get("SETTINGS")
    ClientSettings(INSTALLED_APPS=[], STORAGE="pangloss_sdk.storage:api")
    ModelRegistry._reset()
    yield
    ModelRegistry._reset()
    if saved is None:
        core_settings.__dict__.pop("SETTINGS", None)
    else:
        core_settings.SETTINGS = saved


@no_type_check
def declared(expectations: bool = True):
    import pangloss_library.models

    importlib.reload(pangloss_library.models)
    Expectation = pangloss_library.models.Expectation

    class Person(Entity):
        pass

    class Group(Entity):
        pass

    class Statement(Document):
        _meta = Document.Meta(abstract=True, create_directly=False)

    class Attendance(Statement):
        person: Person
        group: Group | None = None

    class Note(Document):
        text: str
        about: Person

    class Not[T](SemanticSpace[T]):
        _meta = SemanticSpace.Meta(logical="not")

    class Ordered[T](SemanticSpace[T]):
        _meta = SemanticSpace.Meta(
            logical=Modal("necessity", "command"), fit="prescribes"
        )

    class Maybe[T](SemanticSpace[T]):
        _meta = SemanticSpace.Meta(logical=Modal("possibility", "epistemic"))

    class Factoid(Document):
        statements: list[
            Statement | Not[Statement] | Ordered[Statement] | Maybe[Statement]
        ]

    if expectations:

        class NegativeExpectation(Expectation):
            statement: Cites[Statement]
            grounds: list[Cites[Statement]]

    initialise()
    return SimpleNamespace(Attendance=Attendance, Note=Note)


def entry(
    kind: str, type: str, field: str | None = None, id: str | None = None
) -> dict:
    return {"kind": kind, "type": type, "id": id or str(uuid7()), "field": field}


def stored(path: list, id: str | None = None, visible: bool = True):
    from pangloss_library.expectations import Stored

    return Stored(
        id=id or str(uuid7()),
        type="Attendance",
        label="Ada at the diet",
        path=path,
        visible=visible,
    )


FACTOID = entry("document", "Factoid", "statements")


@pytest.mark.parametrize(
    "path, is_denied",
    [
        ([FACTOID], False),
        ([FACTOID, entry("space", "Not", "contents")], True),
        # (ordered: prescribed, not denied, though an expectation may be of it)
        ([FACTOID, entry("space", "Ordered", "contents")], False),
        # (forbidden: an order not to; prescribed all the same)
        (
            [
                FACTOID,
                entry("space", "Ordered", "contents"),
                entry("space", "Not", "contents"),
            ],
            False,
        ),
        ([FACTOID, entry("space", "Maybe", "contents")], False),
        # ("perhaps not": leans against, as an expectation takes it)
        (
            [
                FACTOID,
                entry("space", "Maybe", "contents"),
                entry("space", "Not", "contents"),
            ],
            True,
        ),
    ],
)
def test_what_is_denied_is_what_an_expectation_takes_as_denied_and_not_what_is_prescribed(
    path, is_denied
):
    from pangloss_library.absences import denied

    declared()
    assert denied(stored(path)) is is_denied


def test_the_classes_read_are_those_an_expectation_may_cite_and_their_edges_those_that_reach_an_entity():
    from pangloss_library.absences import entity_edges, statement_classes

    declared()
    classes = statement_classes()
    assert sorted(classes) == ["Attendance"]
    assert entity_edges(classes.values()) == ["group", "person"]


def test_with_no_class_of_expectation_nothing_is_read():
    from pangloss_library.absences import statement_classes

    declared(expectations=False)
    assert statement_classes() == {}


def judged(id: str, when: datetime.datetime | None, how: str = "likely"):
    from pangloss_library.absences import Judged

    return Judged(id, "NegativeExpectation", f"Judged {id}", how, when)


def test_the_newest_judgement_counts_one_with_no_date_the_oldest_and_then_by_id():
    from pangloss_library.absences import newest

    day = datetime.datetime(2026, 12, 1, tzinfo=datetime.UTC)
    assert newest([]) is None
    assert newest([judged("a", day), judged("b", day.replace(day=2))]).id == "b"
    assert newest([judged("a", day), judged("z", None)]).id == "a"
    assert newest([judged("a", day), judged("b", day)]).id == "b"


def test_those_judged_are_considered_first_then_the_rest_by_id_up_to_the_cap():
    from pangloss_library.absences import considered

    ids = ["d", "c", "b", "a", "c"]
    assert considered(ids, {}, 2) == (["a", "b"], 2)
    assert considered(ids, {"d": judged("d", None)}, 2) == (["d", "a"], 2)
    assert considered(ids, {}, 50) == (["a", "b", "c", "d"], 0)


def test_a_document_holds_itself_and_what_its_path_passes_through():
    from pangloss_library.absences import inside

    declared()
    space = entry("space", "Not", "contents")
    statement = stored([FACTOID, space])
    assert inside(statement, statement.id)
    assert inside(statement, FACTOID["id"])
    assert inside(statement, space["id"])
    assert not inside(statement, str(uuid7()))


def test_an_absence_and_a_denial_as_the_routes_give_them_a_hidden_statement_with_no_label_or_path():
    from pangloss_library.absences import (
        Absence,
        Absences,
        Denial,
        Denials,
        Named,
        _statement,
    )
    from pangloss_library.expectations import Proposal, Reason

    declared()
    path = [FACTOID, entry("space", "Not", "contents")]
    seen, hidden = stored(path, "s1"), stored(path, "s2", visible=False)
    army = Named("g1", "Group", "The army")
    absences = Absences(
        Named("p1", "Person", "Ann"),
        (
            Absence(_statement(seen), "expected", None, (army,)),
            Absence(_statement(hidden), "likely", judged("x1", None)),
        ),
        2,
        3,
    ).as_json()
    assert absences["entity"] == {"id": "p1", "type": "Person", "label": "Ann"}
    assert (absences["considered"], absences["notConsidered"]) == (2, 3)
    first, second = absences["absences"]
    assert first == {
        "statement": {
            "id": "s1",
            "type": "Attendance",
            "label": "Ada at the diet",
            "path": path,
            "state": "there",
            "changedSinceCited": False,
        },
        "howExpected": "expected",
        "judged": False,
        "expectation": None,
        "others": [{"id": "g1", "type": "Group", "label": "The army"}],
    }
    assert second["statement"] == {
        "id": "s2",
        "type": "Attendance",
        "label": None,
        "path": [],
        "state": "hidden",
        "changedSinceCited": False,
    }
    assert (second["judged"], second["expectation"]) == (
        True,
        {"id": "x1", "type": "NegativeExpectation", "label": "Judged x1"},
    )

    reason = Reason("p1", "Person", "Ann", "after", ground="d1", ground_type="Death")
    denials = Denials(
        Named("f1", "Factoid", "Annals"),
        (Denial(_statement(seen), None, Proposal("impossible", ("d1",), (reason,))),),
        1,
        0,
    ).as_json()
    [denial] = denials["denials"]
    assert denial["reasons"] == [reason.as_json()]
    assert (denial["judged"], denial["expectation"], denial["grounds"]) == (
        False,
        None,
        [],
    )


def test_the_routes_do_not_clash_with_the_expectations_of_a_statement():
    from pangloss_library.api import absences, denials, expectations

    routes = {
        getattr(route, "path", None): getattr(route, "operation_id", None)
        for router in (absences, denials, expectations)
        for route in router.routes
    }
    assert routes == {
        "/api/absences/{id}": "notable_absences",
        "/api/impossible-denials/{id}": "impossible_denials",
        "/api/expectations/{model_name}/{ref}": "expectations_of",
    }
