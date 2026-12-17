"""A citation (`Cites[...]`) in RDF: the document whose field it is references what it cites (`dcterms:references`),
and the citation's node is the statement of that, with the version cited (`core:citedVersion`); nothing of what the
reader may not see, what is gone, or a class not exported (entity-identity.md part 3)"""

from typing import Annotated
from uuid import uuid4

from pangloss_models import Cites, Document, initialise

from pangloss_rdf import RDFField, RDFMeta
from pangloss_rdf.convert import convert
from pangloss_rdf.vocabulary import RDF_OBJECT, RDF_PREDICATE, RDF_SUBJECT, dcterms, pgo

REFERENCES = dcterms("references").value
BASE = "https://example.org"


def declare():
    class Statement(Document):
        text: str

    class Secret(Document):
        text: str

        _rdf_meta = RDFMeta(exclude=True)

    class Inference(Document):
        evidence: list[Cites[Statement | Secret]] = []
        quiet: Annotated[list[Cites[Statement]], RDFField(exclude=True)] = []

    initialise()
    return Inference


def citation(
    target_type: str, target_id, state: str = "there", version: int | None = 3
):
    return {
        "type": "PGCitation",
        "id": str(uuid4()),
        "label": None,
        "target_id": str(target_id),
        "target_type": target_type,
        "target_state": state,
        "cited_version": version,
        "target_head_id": str(target_id),
    }


def quads_of(model, **fields):
    """(the head made as a read makes it, but for `meta`, which is not wanted here; the citations validated as read)"""
    from pydantic import TypeAdapter

    views = model.HeadView.model_fields
    made = {
        name: TypeAdapter(views[name].annotation).validate_python(value)
        for name, value in fields.items()
    }
    view = model.HeadView.model_construct(
        type=model.__name__, id=uuid4(), label="Why", meta=None, **made
    )
    return view, list(convert(view))


def test_a_citation_is_a_reference_and_its_node_the_statement_of_it_with_the_version_cited():
    Inference = declare()
    cited = uuid4()
    view, quads = quads_of(Inference, evidence=[citation("Statement", cited)])
    head = f"{BASE}/Inference/{view.id}"
    target = f"{BASE}/Statement/{cited}"
    direct = [q for q in quads if q.predicate.value == REFERENCES]
    assert [(q.subject.value, q.object.value) for q in direct] == [(head, target)]

    node = f"{BASE}/PGCitation/{view.evidence[0].id}"
    said = {
        (q.predicate.value, getattr(q.object, "value", None))
        for q in quads
        if q.subject.value == node
    }
    assert (RDF_SUBJECT.value, head) in said
    assert (RDF_PREDICATE.value, REFERENCES) in said
    assert (RDF_OBJECT.value, target) in said
    versions = [
        q.object
        for q in quads
        if q.subject.value == node and q.predicate == pgo("citedVersion")
    ]
    assert [v.lexical for v in versions] == ["3"]


def test_nothing_is_said_of_what_is_hidden_gone_or_not_exported():
    Inference = declare()
    _, quads = quads_of(
        Inference,
        evidence=[
            citation("Statement", uuid4(), state="hidden"),
            citation("Statement", uuid4(), state="removed"),
            citation("Secret", uuid4()),
        ],
        quiet=[citation("Statement", uuid4())],
    )
    assert not any(q.predicate.value == REFERENCES for q in quads)
    assert not any(q.predicate == pgo("citedVersion") for q in quads)


def test_the_version_cited_is_a_term_of_the_core():
    from pangloss_rdf.ontology import core_quads

    declare()
    assert any(q.subject == pgo("citedVersion") for q in core_quads())
