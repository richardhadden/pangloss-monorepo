"""Citations in the models, with no database: a search pattern and `$incoming` that follow a `Cites` field to the
document cited, and a citation sent as a reference in an `Update`, which is refused saying what to send"""

from uuid import uuid4

import pytest
from pangloss_models import (
    Cites,
    Document,
    Entity,
    Match,
    PanglossReferenceError,
    PanglossSearchError,
    SemanticSpace,
    initialise,
)
from pangloss_models.search import CheckedIncoming, CheckedPattern, check_match


def models():
    class Person(Entity):
        pass

    class Statement(Document):
        person: Person | None = None

    class Doubted[T](SemanticSpace[T]):
        pass

    class Inference(Document):
        evidence: list[Cites[Statement]]  # ty: ignore[invalid-type-form]
        doubted: list[Doubted[Cites[Statement]]]  # ty: ignore[invalid-type-form]
        statements: list[Statement]

    initialise()
    return Person, Statement, Inference


def checked(model, where):
    return check_match(model, Match.model_validate({"where": where}))


def test_a_pattern_of_a_class_cited_is_of_the_document_cited():
    _, Statement, Inference = models()

    (condition,) = checked(Inference, {"evidence": {"type": "Statement"}})
    pattern: CheckedPattern = condition.value
    assert (pattern.model, pattern.cited, pattern.direct) == (Statement, True, False)
    # (through a wrapper too; and a field that contains a statement is not followed to a citation)
    (condition,) = checked(Inference, {"doubted": {"type": "Statement"}})
    assert condition.value.cited
    (condition,) = checked(Inference, {"statements": {"type": "Statement"}})
    assert (condition.value.cited, condition.value.direct) == (False, True)
    # (with no `type`, or of the citation's own class, it is of the citation node, as before)
    (condition,) = checked(
        Inference, {"evidence": {"where": {"target_type": {"eq": "x"}}}}
    )
    assert condition.value.model.__name__ == "PGCitation" and not condition.value.cited
    (condition,) = checked(Inference, {"evidence": {"type": "PGCitation"}})
    assert not condition.value.cited
    # (`$any` may reach a citation: a pattern of a document there is of what is cited as well)
    (condition,) = checked(Inference, {"$any": {"type": "Statement"}})
    assert (condition.value.cited, condition.value.direct) == (True, True)


def test_a_typed_where_takes_a_pattern_of_the_class_cited():
    _, Statement, Inference = models()

    where = Inference.Where(evidence=Statement.Where(label={"eq": "One"}))
    (condition,) = check_match(Inference, Match(where=where))
    assert condition.value.model is Statement and condition.value.cited


def test_incoming_of_a_document_is_through_a_citation():
    Person, Statement, Inference = models()

    (condition,) = checked(Statement, {"$incoming": {"type": "Inference"}})
    incoming: CheckedIncoming = condition.value
    assert incoming.cited and incoming.fields == ("doubted", "evidence")
    assert condition.wrapped  # (`doubted` holds its citation in a space)
    (condition,) = checked(
        Statement, {"$incoming": {"type": "Inference", "field": "evidence"}}
    )
    assert condition.value.fields == ("evidence",) and not condition.wrapped
    # (an entity's is as it was)
    (condition,) = checked(Person, {"$incoming": {"type": "Statement"}})
    assert not condition.value.cited
    with pytest.raises(
        PanglossSearchError, match="has no relation 'statements' that cites"
    ):
        checked(Statement, {"$incoming": {"type": "Inference", "field": "statements"}})
    with pytest.raises(
        PanglossSearchError, match="Statement has no relation that cites"
    ):
        checked(Statement, {"$incoming": {"type": "Statement"}})


def test_a_citation_sent_as_a_reference_in_an_update_is_refused_saying_what_to_send():
    _, _, Inference = models()
    cited = uuid4()

    with pytest.raises(PanglossReferenceError) as refused:
        Inference.Update(
            id=uuid4(),
            label="x",
            evidence=[{"type": "Statement", "id": cited}],
            doubted=[],
            statements=[],
        )
    said = str(refused.value)
    assert f'{{"type": "Statement", "id": "{cited}"}} was sent' in said
    assert f"{cited} is not a citation of this document" in said
    assert (
        f'{{"type": "PGCitation", "targetId": "{cited}", "targetType": "Statement"}}'
        in said
    )

    # (the create form is a new citation; one the document has, sent back as read, is as it was)
    made = Inference.Update(
        id=uuid4(),
        label="x",
        evidence=[
            {"type": "PGCitation", "targetId": cited, "targetType": "Statement"},
            {
                "type": "PGCitation",
                "id": uuid4(),
                "targetId": cited,
                "targetType": "Statement",
                "targetLabel": "One",
                "targetState": "there",
            },
        ],
        doubted=[],
        statements=[],
    )
    assert [type(c).__name__ for c in made.evidence] == [
        "PGCitationCreate",
        "PGCitationUpdate",
    ]
    # (in a `Create`, a reference is a new citation)
    created = Inference.Create(
        label="x",
        evidence=[{"type": "Statement", "id": cited}],
        doubted=[],
        statements=[],
    )
    assert created.evidence[0].target_id == cited
