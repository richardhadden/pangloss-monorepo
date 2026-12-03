"""`Expectation`, a person's judgement of how expected a denied (or prescribed) statement's positive was, and what goes
with it (`pangloss_library.models`, `pangloss_library.expectations`; the plan's step 8.1): the checks of a project's
class at `initialise()`, what the write check says of a statement by its path, a ground that is the statement, the
proposers, and whether what they give now is new evidence. No database: what a write reads is stood in for."""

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
    PanglossModelError,
    PanglossWriteRefused,
    SemanticSpace,
    initialise,
)
from pangloss_testing.kept_models import kept, registry_for


@pytest.fixture(scope="module")
def client_settings():
    """(models initialised with a database module that needs no database) Made once, so that the tests marked
    `kept_models` are given models initialised for the same settings: `pangloss_testing.kept_models`"""
    saved = core_settings.__dict__.get("SETTINGS")
    made = ClientSettings(INSTALLED_APPS=[], STORAGE="pangloss_sdk.storage:api")
    yield made
    if saved is None:
        core_settings.__dict__.pop("SETTINGS", None)
    else:
        core_settings.SETTINGS = saved


@pytest.fixture(autouse=True)
def clear_registry(request, client_settings):
    saved = core_settings.__dict__.get("SETTINGS")
    core_settings.SETTINGS = client_settings
    # (emptied before and after, unless the test is marked `kept_models`)
    yield from registry_for(request)
    if saved is None:
        core_settings.__dict__.pop("SETTINGS", None)
    else:
        core_settings.SETTINGS = saved


@pytest.fixture(autouse=True)
def no_proposers():
    from pangloss_library import expectations

    saved = list(expectations.proposers)
    expectations.proposers.clear()
    yield expectations.proposers
    expectations.proposers[:] = saved


@no_type_check
def base():
    """The library's models declared again (the registry is reset for each test)"""
    import pangloss_library.models

    importlib.reload(pangloss_library.models)
    return pangloss_library.models.Expectation


@no_type_check
def statements():
    class Person(Entity):
        pass

    class Statement(Document):
        _meta = Document.Meta(abstract=True, create_directly=False)

    class Attendance(Statement):
        person: Person

    class Note(Document):
        text: str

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

    return SimpleNamespace(
        Person=Person,
        Statement=Statement,
        Attendance=Attendance,
        Note=Note,
        Factoid=Factoid,
    )


@no_type_check
def declared():
    Expectation = base()
    m = statements()

    class NegativeExpectation(Expectation):
        statement: Cites[m.Statement]
        grounds: list[Cites[m.Statement]]

    initialise()
    m.Expectation, m.NegativeExpectation = Expectation, NegativeExpectation
    return m


def cited(kind: str = "Attendance", id=None) -> dict:
    return {"type": kind, "id": str(id or uuid7())}


# ---------------------------------------------------------------------------
# The model, and its checks at initialise()
# ---------------------------------------------------------------------------


@pytest.mark.kept_models
@no_type_check
def test_a_class_with_both_citing_fields_initialises_with_every_field_and_its_defaults():
    m = kept(declared)
    assert m.Expectation._meta.abstract is True
    assert not m.NegativeExpectation._meta.abstract
    fields = set(m.NegativeExpectation.Create.model_fields)
    assert {
        "statement",
        "grounds",
        "how_expected",
        "how_defeated",
        "note",
        "label",
    } <= fields
    made = m.NegativeExpectation.Create(
        label="E", statement=cited(), grounds=[], how_expected="expected"
    )
    assert (made.how_defeated, made.note, made.grounds) == ("not_said", "", [])
    # (what the server keeps of the proposal is in the models it reads back, and None and empty until it writes)
    assert (made.computed_how_expected, made.computed_grounds) == (None, [])


@pytest.mark.kept_models
@no_type_check
def test_how_expected_is_one_of_five_steps_and_how_defeated_one_of_three():
    from pangloss_library.expectations import HOW_DEFEATED, HOW_EXPECTED

    m = kept(declared)
    assert HOW_EXPECTED == ("impossible", "unlikely", "possible", "likely", "expected")
    assert HOW_DEFEATED == ("ground_failed", "exception", "not_said")
    for step in HOW_EXPECTED:
        for how in HOW_DEFEATED:
            m.NegativeExpectation.Create(
                label="E",
                statement=cited(),
                grounds=[],
                how_expected=step,
                how_defeated=how,
            )
    # (no "unknown": an expectation not judged is not there)
    for wrong in (
        {"how_expected": "unknown"},
        {"how_expected": "likely", "how_defeated": "maybe"},
    ):
        with pytest.raises(ValueError):
            m.NegativeExpectation.Create(
                label="E", statement=cited(), grounds=[], **wrong
            )
    with pytest.raises(ValueError):
        m.NegativeExpectation.Create(label="E", statement=cited(), grounds=[])


@no_type_check
def test_a_class_without_its_grounds_is_refused_by_name():
    Expectation = base()
    m = statements()

    class NegativeExpectation(Expectation):
        statement: Cites[m.Statement]

    with pytest.raises(PanglossModelError) as refused:
        initialise()
    message = str(refused.value)
    assert message.startswith("NegativeExpectation: ")
    assert "its field 'grounds' is missing" in message
    assert (
        "`statement: Cites[Statement]` and `grounds: list[Cites[Statement]]`" in message
    )


@no_type_check
def test_a_class_without_its_statement_is_refused_by_name():
    Expectation = base()
    m = statements()

    class NegativeExpectation(Expectation):
        grounds: list[Cites[m.Statement]]

    with pytest.raises(
        PanglossModelError, match="NegativeExpectation: .* 'statement' is missing"
    ):
        initialise()


@no_type_check
@pytest.mark.parametrize(
    "statement, grounds, refused",
    [
        ("list", "list", "'statement' is a list"),
        ("optional", "list", "'statement' may be None"),
        ("entity", "list", "'statement' is not a citation"),
        ("one", "one", "'grounds' is a single citation"),
        ("one", "entities", "'grounds' is not a citation"),
    ],
)
def test_citing_fields_of_the_wrong_shape_are_refused(statement, grounds, refused):
    Expectation = base()
    m = statements()
    statement_types = {
        "one": Cites[m.Statement],
        "list": list[Cites[m.Statement]],
        "optional": Cites[m.Statement] | None,
        "entity": m.Person,
    }
    grounds_types = {
        "list": list[Cites[m.Statement]],
        "one": Cites[m.Statement],
        "entities": list[m.Person],
    }
    namespace = {
        "__annotations__": {
            "statement": statement_types[statement],
            "grounds": grounds_types[grounds],
        },
        "__module__": __name__,
    }
    if statement == "optional":
        namespace["statement"] = None
    type("NegativeExpectation", (Expectation,), namespace)
    with pytest.raises(PanglossModelError, match=refused):
        initialise()


@no_type_check
def test_a_citation_that_does_not_protect_is_refused():
    Expectation = base()
    m = statements()

    class Loosely[T](Cites[T]):
        protect = False

    class NegativeExpectation(Expectation):
        statement: Cites[m.Statement]
        grounds: list[Loosely[m.Statement]]

    with pytest.raises(
        PanglossModelError, match="'grounds' is a citation that does not protect"
    ):
        initialise()


@no_type_check
def test_an_abstract_class_below_it_declares_nothing_and_a_project_s_class_below_that_does():
    Expectation = base()
    m = statements()

    class ScholarlyExpectation(Expectation):
        _meta = Document.Meta(abstract=True)
        reviewer: str | None = None

    class NegativeExpectation(ScholarlyExpectation):
        statement: Cites[m.Statement]
        grounds: list[Cites[m.Statement]]

    initialise()
    assert "reviewer" in NegativeExpectation.Create.model_fields


# ---------------------------------------------------------------------------
# What the interface is told
# ---------------------------------------------------------------------------


@pytest.mark.kept_models
@no_type_check
def test_the_interface_is_told_which_classes_an_expectation_may_cite_and_which_are_expectations():
    from pangloss_library import expectations
    from pangloss_models import hooks

    m = kept(declared)
    assert expectations.definition_extras in hooks.definition_extras
    assert expectations.classes_citing(m.Attendance) == ["NegativeExpectation"]
    assert expectations.definition_extras(m.Attendance) == {
        "expectedBy": ["NegativeExpectation"]
    }
    # (the abstract class too, which the route takes)
    assert expectations.definition_extras(m.Statement) == {
        "expectedBy": ["NegativeExpectation"]
    }
    assert expectations.definition_extras(m.Note) == {}
    assert expectations.definition_extras(m.Person) == {}
    assert expectations.definition_extras(m.NegativeExpectation) == {
        "expectation": True
    }
    assert expectations.definition_extras(m.Expectation) == {}


@pytest.mark.kept_models
@no_type_check
def test_the_computed_fields_are_not_asked_in_a_form():
    from pangloss_interface.meta import resolved_meta

    m = kept(declared)
    hidden = resolved_meta(m.NegativeExpectation)["hideOnForms"]
    assert {"computed_how_expected", "computed_grounds"} <= set(hidden)


# ---------------------------------------------------------------------------
# What the write check says
# ---------------------------------------------------------------------------


def entry(kind: str, type: str, field: str | None = None) -> dict:
    return {"kind": kind, "type": type, "id": str(uuid7()), "field": field}


@no_type_check
@pytest.mark.parametrize(
    "path, refused",
    [
        # (a factoid's statement: asserted)
        ([entry("document", "Factoid", "statements")], "is asserted as it stands"),
        # (inside a "not": denied)
        (
            [
                entry("document", "Factoid", "statements"),
                entry("space", "Not", "contents"),
            ],
            None,
        ),
        # (ordered: prescribed)
        (
            [
                entry("document", "Factoid", "statements"),
                entry("space", "Ordered", "contents"),
            ],
            None,
        ),
        # (a possibility: neither)
        (
            [
                entry("document", "Factoid", "statements"),
                entry("space", "Maybe", "contents"),
            ],
            "neither asserted nor denied",
        ),
        # (a "not" inside a possibility, "perhaps not": neither, leaning against; accepted, how sure the negative
        # is being another question than how expected the positive was)
        (
            [
                entry("document", "Factoid", "statements"),
                entry("space", "Maybe", "contents"),
                entry("space", "Not", "contents"),
            ],
            None,
        ),
    ],
)
@pytest.mark.kept_models
def test_what_a_statement_s_path_says_decides_whether_it_can_be_expected(path, refused):
    from pangloss_library.expectations import Stored, what_it_says

    kept(declared)
    said = what_it_says(
        Stored(id=str(uuid7()), type="Attendance", label="Ada at the diet", path=path)
    )
    if refused is None:
        assert said is None
    else:
        assert refused in said


@pytest.mark.kept_models
@no_type_check
@pytest.mark.asyncio
async def test_a_write_of_an_asserted_statement_is_refused_in_words(monkeypatch):
    from pangloss_library import expectations

    m = kept(declared)
    statement = str(uuid7())

    async def stored(id):
        return expectations.Stored(
            id=id,
            type="Attendance",
            label="Ada at the diet",
            path=[entry("document", "Factoid", "statements")],
        )

    monkeypatch.setattr(expectations, "_stored", stored)
    made = m.NegativeExpectation.Create(
        label="E", statement=cited(id=statement), grounds=[], how_expected="likely"
    )
    with pytest.raises(PanglossWriteRefused) as refused:
        await expectations.checked(
            SimpleNamespace(statement=made.statement, grounds=[])
        )
    message = str(refused.value)
    assert "An expectation is of a statement that is denied" in message
    assert "the Attendance “Ada at the diet” is asserted as it stands" in message
    assert refused.value.field == "statement"


@pytest.mark.kept_models
@no_type_check
@pytest.mark.asyncio
async def test_a_ground_that_is_the_statement_itself_is_refused():
    from pangloss_library import expectations

    statement = str(uuid7())
    given = SimpleNamespace(
        statement=SimpleNamespace(target_id=statement),
        grounds=[
            SimpleNamespace(target_id=str(uuid7())),
            SimpleNamespace(target_id=statement),
        ],
    )
    with pytest.raises(
        PanglossWriteRefused, match="the statement it is of is among its grounds"
    ) as refused:
        await expectations.checked(given)
    assert refused.value.field == "grounds"


@pytest.mark.kept_models
@no_type_check
@pytest.mark.asyncio
async def test_what_the_proposers_give_is_kept_whatever_the_write_sent(
    monkeypatch, no_proposers
):
    from pangloss_library import expectations

    kept(declared)
    statement, ground = str(uuid7()), str(uuid7())
    asked = []

    async def stored(id):
        return expectations.Stored(
            id=id,
            type="Attendance",
            label="Ada not at the diet",
            path=[
                entry("document", "Factoid", "statements"),
                entry("space", "Not", "contents"),
            ],
        )

    monkeypatch.setattr(expectations, "_stored", stored)
    given = SimpleNamespace(
        statement=SimpleNamespace(target_id=statement),
        grounds=[],
        computed_how_expected="impossible",
        computed_grounds=["sent by the client"],
    )
    # (no proposer: nothing kept, whatever was sent)
    await expectations.checked(given)
    assert (given.computed_how_expected, given.computed_grounds) == (None, [])

    async def nothing(on):
        asked.append(("nothing", on))
        return None

    async def member(on):
        asked.append(("member", on))
        return expectations.Proposal("expected", (ground,))

    async def later(on):
        asked.append(("later", on))
        return expectations.Proposal("likely", ())

    # (every proposer is asked; of two that propose and do not defer, the first is taken: `expectations.pick`)
    no_proposers.extend([nothing, member, later])
    await expectations.checked(given)
    assert (given.computed_how_expected, given.computed_grounds) == (
        "expected",
        [ground],
    )
    assert asked == [
        ("nothing", expectations.Asked(statement, "Attendance")),
        ("member", expectations.Asked(statement, "Attendance")),
        ("later", expectations.Asked(statement, "Attendance")),
    ]


# ---------------------------------------------------------------------------
# Proposals, and new evidence
# ---------------------------------------------------------------------------


def test_a_proposal_says_one_of_the_five_steps():
    from pangloss_library.expectations import Proposal

    assert Proposal("likely", [uuid := str(uuid7())]).grounds == (uuid,)
    with pytest.raises(
        ValueError, match="one of impossible, unlikely, possible, likely, expected"
    ):
        Proposal("unknown")


@pytest.mark.parametrize(
    "kept_how, kept_grounds, now, new",
    [
        (None, [], None, False),
        ("expected", ["a", "b"], ("expected", ("b", "a")), False),
        ("expected", ["a"], ("likely", ("a",)), True),
        ("expected", ["a"], ("expected", ("a", "c")), True),
        (None, [], ("possible", ()), True),
        ("likely", [], None, True),
    ],
)
def test_new_evidence_is_what_the_proposers_give_now_differing_from_what_was_kept(
    kept_how, kept_grounds, now, new
):
    from pangloss_library.expectations import Proposal, new_evidence

    proposal = None if now is None else Proposal(*now)
    assert new_evidence(kept_how, kept_grounds, proposal) is new
