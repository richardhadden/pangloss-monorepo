"""A citation in the RDF export, as written and read: the citing document references the cited part
(`dcterms:references`), and the citation's node says the version of the cited head when it was cited"""

from types import SimpleNamespace

import pytest
from pangloss_models import Cites, Document, initialise
from pangloss_rdf import convert, item_uri
from pangloss_rdf.vocabulary import RDF_OBJECT, dcterms, pgo

pytestmark = pytest.mark.asyncio(loop_scope="session")


def declare():
    class Statement(Document):
        _meta = Document.Meta(create_directly=False)
        text: str

    class Factoid(Document):
        statements: list[Statement]

    class Inference(Document):
        evidence: list[Cites[Statement]] = []

    initialise()
    return SimpleNamespace(**locals())


async def test_a_citation_references_what_it_cites_with_the_version_cited(
    clear_database,
):
    m = declare()
    factoid = await m.Factoid.Create(
        label="F", statements=[{"type": "Statement", "label": "S", "text": "s"}]
    ).save(detail=True)
    part = factoid.statements[0]
    made = await m.Inference.Create(
        label="I", evidence=[{"type": "Statement", "id": str(part.id)}]
    ).save()
    read = await m.Inference.get(made.id)
    quads = list(convert(read))

    head, cited = item_uri(m.Inference, made.id), item_uri(m.Statement, part.id)
    assert [
        q.object
        for q in quads
        if q.subject == head and q.predicate == dcterms("references")
    ] == [cited]
    node = next(
        q.subject for q in quads if q.predicate == RDF_OBJECT and q.object == cited
    )
    versions = [
        q.object.lexical
        for q in quads
        if q.subject == node and q.predicate == pgo("citedVersion")
    ]
    assert versions == ["1"]
