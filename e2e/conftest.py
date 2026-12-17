"""End-to-end tests: a real project (API, database, built interface) driven in a browser by Playwright.

Run with `uv run pytest e2e` (`./run_tests.sh` runs them last). Needs the
test Memgraph on :7687 (wiped), Node, and a browser: `uv run playwright install chromium`.

With `PANGLOSS_TEST_DATABASE_PER_WORKER=1` and xdist (`-n 4 --dist=loadfile`, as `run_tests.sh` runs them), each worker
has a project, servers and a Memgraph of its own (`pangloss_testing.backends`: 7687, 7711, ...; started in Docker if
it is not there), and runs whole modules.

The project is made new for the session, in a temporary directory, with the commands a user would run
(`pangloss new-project`, `makemigrations`, `migrate`, `interface build`, ...). The interface is the built one
(`pangloss interface serve`), which passes `/api` on to the API itself: nothing is in front of it.
"""

import http.cookiejar
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import textwrap
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

import neo4j
import pytest
from pangloss_testing.backends import backend_named
from pangloss_testing.live import database_running

BIN = Path(sys.executable).parent
# (this worker's test Memgraph: 7687, or its own when each has one)
MEMGRAPH = backend_named("memgraph")
MEMGRAPH_URI = MEMGRAPH.uri
MEMGRAPH_AUTH = MEMGRAPH.auth
USERNAME, PASSWORD = "e2e", "e2e-password"
# (a second user, for what someone else does: comments in the review panel)
OTHER_USERNAME, OTHER_PASSWORD = "bob", "bob-password"
# (and a third, who makes the documents the review tests check: no one may check what they made themselves)
AUTHOR_USERNAME, AUTHOR_PASSWORD = "ann", "ann-password"
# (a toolchain: a user that cannot log in, named as a maker of what it made)
TOOLCHAIN = "extractor"
# (how often the review feed asks the API, on the interface's server: often, so the tests do not wait)
REVIEW_POLL_MS = "300"
# (and the typology tree's feed)
TYPOLOGY_POLL_MS = "300"
# (and the feed of a description's candidates, until the worker has found them: `test_criteria.py`)
CRITERIA_POLL_MS = "300"
# (and the feed of the vectors' status on /admin, until a rebuild has ended: `test_similar.py`)
VECTORS_POLL_MS = "300"
# (and the feed of where an item being edited stands: `test_editing.py`)
EDIT_POLL_MS = "300"

MODELS = textwrap.dedent(
    """
    from enum import Enum
    from typing import Annotated

    from annotated_types import MaxLen, MinLen
    from pangloss_interface import InterfaceMeta
    from pangloss_models import (
        AnnotatedValue,
        Attribution,
        Cites,
        Companion,
        CompanionPart,
        CopyFromOuter,
        Degree,
        DegreeStep,
        Document,
        EdgeModel,
        Entity,
        FieldBinding,
        FieldSubclassing,
        Ground,
        Modal,
        PanglossWriteRefused,
        ReifiedRelation,
        ReifiedRelationDocument,
        RelationConfig,
        Searchable,
        SemanticSpace,
        Standalone,
        ViaEdge,
        Within,
        before_create,
    )
    from pangloss_calendar import DateCharacterisation
    from pangloss_compare import CompareMeta, EventJudgement
    from pangloss_criteria import MatchesCriteria
    from pangloss_dates import Date, Dateable
    from pangloss_derived import DerivedDocument, DerivedFrom
    from pangloss_derived.network import DerivedEdges
    from pangloss_network import EgoNetwork, NetworkMeta
    from pangloss_library import Excludes, Expectation, ExpectationMeta, Identification, IdentificationByToolchain, IdentityClaim, SameEntity, WeightedAlternative
    from pangloss_review import ReviewMeta
    from pangloss_typology import Typed, Typology, TypologyMeta
    from pangloss_vectors import VectorsMeta
    from pangloss_zotero import ZoteroBacked, ZoteroObject


    class Role(Entity):
        has_type: list[Typed[RoleTypology]]


    class RoleTypology(Typology):
        _typology_meta = TypologyMeta(name="RoleType", also=Role)


    # (a group of similarity: the menu of types of the section "Similar" offers people; and its page lists everything
    # found, as a document's does, where the page of any other entity lists only what is very similar, the default:
    # `test_similar.py`. A search of people reads the aliases, and what a naming says of a person, below, besides the
    # label: `test_found_by.py`. The network of a person (`pangloss_network`): who is of one group with them, and with
    # those, drawn from the link "Network" in the console of the person's page; the class by its name, as `derived.py`
    # imports this module: `test_network.py`)
    class Person(Entity):
        _vectors_meta = VectorsMeta(searchable=True, listed_from=0)
        _network_meta = NetworkMeta(
            views=[EgoNetwork("relations", source=DerivedEdges(classes=["SameGroup"]), hops=2)]
        )

        has_role: list[Role]
        aliases: Annotated[list[str], Searchable()] = []


    # (what a source calls someone, in a factoid: text a search of people reads, as the named person's)
    class Naming(Document):
        _meta = Document.Meta(create_directly=False)

        named: Person
        first_name: Annotated[str | None, Searchable(of="named")] = None
        family_name: Annotated[str | None, Searchable(of="named")] = None


    class Factoid(Document):
        namings: list[Naming]


    class Statement(Document):
        text: str
        about: Person


    class Group(Entity):
        pass


    # (labels worked out from what they hold: implementation_docs/label-templates.md)
    class Bequest(Document):
        _meta = Document.Meta(create_directly=False, label_template="{item} to {recipient}")

        item: str
        recipient: Person


    class Will(Document):
        _meta = Document.Meta(label_template='Will of {testator}[: {bequests|join("; ")}]')

        testator: Person
        bequests: list[Bequest]


    class Meeting(Document):
        attendees: list[Person | Group]


    # (a noble made in a charter's form is offered a charter of its own, of the same archive, saying what it is called:
    # implementation_docs/companion-documents.md)
    class Noble(Entity):
        _meta = Entity.Meta(
            companions=[
                Companion(
                    name="naming",
                    document="Charter",
                    field="clauses",
                    parts=[CompanionPart(type="NameClause", entity_field="named")],
                    copies=[CopyFromOuter(field="archive")],
                    offered=[Within(heads=["Charter"]), Standalone()],
                )
            ]
        )


    class NameClause(Document):
        _meta = Document.Meta(create_directly=False, label_template="{named} is called {first_name}")

        named: Noble
        first_name: str


    class Charter(Document):
        _meta = Document.Meta(label_template='{archive}[: {clauses|join("; ")}]')

        archive: str
        clauses: list[NameClause]
        witnessed_by: list[Noble]


    # (a companion whose part holds the new entity through a wrapper: a steward made on their own page is offered a
    # household's office, the steward in its `Posting`, with the posting's own title to fill in; an office whose duties
    # are "none" is refused by the server at its duties, shown in the companion's form. `test_companions.py`)
    class Steward(Entity):
        _meta = Entity.Meta(
            companions=[
                Companion(
                    name="appointment",
                    document="Household",
                    field="offices",
                    parts=[CompanionPart(type="Office", entity_field="holder")],
                    offered=[Standalone()],
                )
            ]
        )


    class Posting[T](ReifiedRelation[T]):
        title: str


    class Office(Document):
        _meta = Document.Meta(create_directly=False, require_label=False)

        holder: Posting[Steward]
        duties: str = ""

        @before_create
        async def has_duties(self):
            if self.duties.strip().lower() == "none":
                raise PanglossWriteRefused("An office has duties", field="duties")


    class Household(Document):
        _meta = Document.Meta(require_label=False)

        offices: list[Office]


    # (only ever part of a report: it cannot be made on its own)
    class ReportSection(Document):
        _meta = Document.Meta(create_directly=False)

        body: str


    class Finding[T](ReifiedRelationDocument[T]):
        note: str


    class Report(Document):
        _review_meta = ReviewMeta(reviewable=True)

        text: str
        sections: list[ReportSection]
        findings: list[Finding[ReportSection]]


    # (who it might be, each with how likely: the percentages add up to 100, edited with sliders)
    class Suspicion(Document):
        suspects: WeightedAlternative[Person]


    # (someone a source names who may be left unreconciled, where a witness goes: `test_reconcile.py`)
    class Witness(Entity):
        _review_meta = ReviewMeta(allow_unreconciled=True)


    # (a project's own kind of identification, and of suggestion: one becomes the other when it is confirmed, and
    # keeps the note)
    class Reading[T](Identification[T]):
        note: str | None = None


    class SuggestedReading[T](IdentificationByToolchain[T]):
        confirmed_as = Reading
        note: str | None = None


    # (what a witness said: who gave it, and who they named, which a toolchain may have suggested)
    class Testimony(Document):
        _meta = Document.Meta(create_directly=False)

        given_by: list[Witness]
        names: list[
            Witness
            | Identification[WeightedAlternative[Witness]]
            | IdentificationByToolchain[WeightedAlternative[Witness]]
            | Reading[WeightedAlternative[Witness]]
            | SuggestedReading[WeightedAlternative[Witness]]
        ]


    class Hearing(Document):
        _review_meta = ReviewMeta(reviewable=True)

        testimonies: list[Testimony]


    # (dated: what the calendar shows)
    class Event(Document):
        text: str
        when: Date


    # (a single relation and an embedded object that may each be left out)
    class Letter(Document):
        text: str
        sender: Person | None
        sent: Date | None


    # (dateable: a person's page can show what refers to them by date)
    class Appointment(Document, Dateable):
        appointed: Person


    # (a feast, by rule or attached by hand: what the calendar's days are characterised by)
    class Feast(DateCharacterisation):
        use: str | None = None


    # (an item of the Zotero library made a book by hand: `pangloss_zotero`; the items come in as `ZoteroObject`)
    class Book(ZoteroBacked):
        pages: int | None = None


    # (what cites an item of the library, or a book)
    class Citation(Document):
        source: ZoteroObject | Book


    # (a person said to be a member of a group: two such make the derived fact that they are of one group; or said not to
    # be one, `Not` below: with a plain one, a justification that is denied, `test_derived.py`)
    class Membership(Document):
        member: Person | Not[Person]
        group: Group


    # (things made, and the making of them as a chain of narrower types, each field standing for the one above it:
    # what a document inside another is narrowed to, and widened back from, ↧ and ↥)
    class PhysicalObject(Entity):
        pass


    class Artwork(PhysicalObject):
        pass


    class Painting(Artwork):
        pass


    class CreationOfPhysicalObject(Document):
        _meta = Document.Meta(create_directly=False)

        object_created: PhysicalObject


    class CreationOfArtwork(CreationOfPhysicalObject):
        artwork_created: Annotated[
            Artwork,
            RelationConfig(
                subclasses_parent_fields=[
                    FieldSubclassing("object_created", field_on_model=CreationOfPhysicalObject)
                ]
            ),
        ]
        medium: str | None = None


    class CreationOfPainting(CreationOfArtwork):
        painting_created: Annotated[
            Painting,
            RelationConfig(
                subclasses_parent_fields=[
                    FieldSubclassing("artwork_created", field_on_model=CreationOfArtwork)
                ]
            ),
        ]


    # (what was done to a thing, one step after another: the thing is given to each step, as the object created, or
    # the artwork or painting created of a narrower one)
    class Provenance(Document):
        subject: PhysicalObject
        steps: Annotated[
            list[CreationOfPhysicalObject],
            RelationConfig(
                bind_to_child_field=[
                    FieldBinding(bound_field="subject", child_fields=["object_created"])
                ]
            ),
        ]


    # (the kinds of field and of wrapper the models above do not have: `test_fields_and_wrappers.py`)
    class Grade(Enum):
        CERTAIN = "certain"
        PROBABLE = "probable"
        DOUBTFUL = "doubtful"


    # (more than eight values: a dropdown in the form, not pills)
    class Planet(Enum):
        MERCURY = "mercury"
        VENUS = "venus"
        EARTH = "earth"
        MARS = "mars"
        JUPITER = "jupiter"
        SATURN = "saturn"
        URANUS = "uranus"
        NEPTUNE = "neptune"
        PLUTO = "pluto"


    class WithCertainty[T](AnnotatedValue[T]):
        certainty: int


    class InRole[T](ReifiedRelation[T]):
        role: str


    # (a class below `InRole`: a field that names `InRole[Person]` takes it too)
    class InOffice[T](InRole[T]):
        office: str


    # (all its field holds, one and required: shown without its head)
    class AtPage[T](ReifiedRelation[T]):
        _interface_meta = InterfaceMeta(headless=True)

        page: str
        target: Annotated[list[T], MinLen(1), MaxLen(1)]


    class Denied[T](SemanticSpace[T]):
        _interface_meta = InterfaceMeta(colour="rose")


    class Claim(Document):
        _meta = Document.Meta(create_directly=False)

        text: str


    # (claims that two people are one: as a document's own relation, and as statements held in a document, plainly
    # or denied; an entity's page lists them, `test_identity.py`)
    class Alias(Document):
        entities: Annotated[list[Person], MinLen(2), MaxLen(2), IdentityClaim()]


    # (and in `Not`, which says the two are different: the cluster gives it apart, "said to be different",
    # `test_assertion_marks.py`)
    class Ledger(Document):
        entries: list[SameEntity[Person] | Denied[SameEntity[Person]] | Not[SameEntity[Person]]]


    # (a document that cites parts of another by id, `Cites[T]`: a gloss cites provisions of deeds, which are then
    # not to be changed without saying so, nor removed; `test_citations.py`)
    class Provision(Document):
        _meta = Document.Meta(create_directly=False)
        wording: str = ""


    class Deed(Document):
        provisions: list[Provision | Denied[Provision]]


    class Gloss(Document):
        cites: list[Cites[Provision]]


    # (a derived document, and what it is made when someone makes it their own: two apprentices of one master
    # learned together, says the rule `fellow_apprentices`; `test_derived_documents.py`)
    class Apprenticeship(Document):
        apprentice: Person
        master: Person


    class AbstractFellowship(Document):
        _meta = Document.Meta(abstract=True)

        fellows: list[Person]


    class Fellowship(AbstractFellowship):
        \"\"\"Two people who learned together, as someone says it\"\"\"

        _review_meta = ReviewMeta(reviewable=True)

        note: str | None = None
        evidence: list[Cites[Apprenticeship]]


    class DerivedFellowship(AbstractFellowship, DerivedDocument):
        \"\"\"Two apprentices of one master\"\"\"

        sources: list[DerivedFrom[Apprenticeship]]


    # (what someone writes of a fellowship, citing it: of a derived one, what is cited is what that rests on)
    class Remark(Document):
        cites: list[Cites[AbstractFellowship]]


    # (someone seen, or described: who it might be is whoever fits the criteria; `test_criteria.py`. Written in the
    # annotation, not by `CriteriaMeta` on `Person`, which would offer a description in every person's place)
    class Sighting(Document):
        place: str
        seen: list[Person | MatchesCriteria[Person]]
        # (who was with them: a group, or someone described who may be a person or a group: the dialog asks which first)
        company: list[Group | MatchesCriteria[Person | Group]]
        # (who was seen again, later: perhaps the same one as one of `seen`, which a description says with a mark shared by
        # the two places, `same_one`)
        seen_again: Person | MatchesCriteria[Person] | None = None


    # (a description in a relation with properties on its edge: the form gives the edge's field under it, and its page
    # shows it under the description's card, as the edge's rows; `test_criteria.py`)
    class Credence(EdgeModel):
        percent: int


    class Rumour(Document):
        heard_of: list[ViaEdge[Person | MatchesCriteria[Person], Credence]]


    # (criteria that name a class whose label is worked out by a template: the form's labeller and the server's leave
    # the pattern as it is; `test_criteria.py`)
    class Retinue(Document):
        _meta = Document.Meta(label_template="{member} in {company}")

        member: Person
        company: Group


    # (a document whose label is worked out from what holds a description: named by what the source says)
    class Errand(Document):
        _meta = Document.Meta(label_template="Errand by {carried_out_by}")

        carried_out_by: Person | MatchesCriteria[Person]


    class Dossier(Document):
        grade: Grade
        planet: Planet | None = None
        names: list[WithCertainty[str]]
        # (one, or none: added and taken away as a whole in the form, `test_fields_and_wrappers.py`)
        byname: WithCertainty[str] | None = None
        witnesses: list[InRole[Person]]
        source: AtPage[Group]
        claims: list[Claim | Denied[Claim]]


    # (a space whose class asks for no head: where it is all a field holds, one and required, it has none, in its band
    # on the page; in a field beside something else it has its head. `test_fields_and_wrappers.py`)
    class Reported[T](SemanticSpace[T]):
        _interface_meta = InterfaceMeta(headless=True, colour="amber")

        how_likely: Annotated[DegreeStep | None, Degree()] = None


    class Deposition(Document):
        account: Reported[Claim]


    class Hearsay(Document):
        account: Reported[Claim] | Claim


    # (a "not": where a field offers a type plainly and inside it, an item in the form has a toggle that puts it in the
    # space or takes it out, and the type menu has no "Not" section for it. `test_not_toggle.py`; `Denied` above is a
    # plain space, whose section of the menu other tests use)
    class Not[T](SemanticSpace[T]):
        _meta = SemanticSpace.Meta(logical="not")


    class Affidavit(Document):
        deponent: Person | Not[Person]
        claims: list[Claim | Not[Claim]]


    # (how expected a claim that is denied was, as a person judges it: `pangloss_library`'s `Expectation`, citing the
    # claim and the claims it rests on. `test_expectations.py`)
    class ClaimExpectation(Expectation):
        statement: Cites[Claim]
        grounds: list[Cites[Claim]]


    # (what makes another impossible, `pangloss_library`'s guard of feasibility: nothing of a person after their
    # demise, so a voyage of theirs after it, denied, is suggested to be impossible, the demise its ground; an
    # expectation of a happening may take the suggestion. `test_expectations.py`)
    class Happening(Document):
        _meta = Document.Meta(abstract=True, create_directly=False)

        when: Date


    class Demise(Happening):
        _expectation_meta = ExpectationMeta(excludes=[Excludes(entity="deceased", when="after")])

        deceased: Person


    class Voyage(Happening):
        voyager: Person


    # (what is expected by a rule, `pangloss_library`'s rules of expectation: one who enlisted in a company is expected
    # in what the company does, so a muster of the company with them, denied, is suggested to be "expected", resting on
    # the enlistment (`ExpectedWith`, in derived.py); an ailment at the time defeats it. `test_expectations.py`.
    # Compared by the company (`pangloss_compare`): the muster told without him is, beside his denied one, a notable
    # absence, "Expected, and not there", on its page (step 6.7, `test_compare.py`))
    class Muster(Happening):
        _compare_meta = CompareMeta(identifying=["company"], recurs=True)

        company: Group
        soldiers: list[Person]


    class Enlistment(Happening):
        recruit: Person
        company: Group


    class Ailment(Happening):
        sufferer: Person


    class Obituary(Document):
        told: list[Happening | Not[Happening]]


    class HappeningExpectation(Expectation):
        statement: Cites[Happening]
        grounds: list[Cites[Happening]]


    # (what is compared, `pangloss_compare`: accounts, each its chronicle's claim (`Ground(by="source")`: "According to"
    # under the title), telling of baptisms (one for each person), journeys, and commands that a journey be made; and a
    # person's judgement of two of them. `test_compare.py`)
    class Chronicle(Entity):
        pass


    # (drawn by the project's own card, `roles/interface/` (from `e2e/roles_interface/`), in a list too, where the card
    # is given the words an item was found by: `test_found_by.py`)
    class Codex(Entity):
        _interface_meta = InterfaceMeta(view_card="roles:CodexCard")

        shelfmarks: Annotated[list[str], Searchable()] = []


    class Town(Entity):
        pass


    class Occurrence(Document):
        _meta = Document.Meta(abstract=True, create_directly=False)

        when: Date | None = None


    class Rite(Enum):
        SOLEMN = "solemn"
        PRIVATE = "private"


    class Baptism(Occurrence):
        # (the rite is part of what a telling says: two that give different rites disagree on it)
        _compare_meta = CompareMeta(identifying=["baptised"], once_per="baptised", values=["rite"])

        baptised: Person
        town: Town | None = None
        rite: Rite | None = None


    class Journey(Occurrence):
        _compare_meta = CompareMeta(identifying=["traveller"])

        traveller: Person
        destination: Town | None = None
        # (a field of two words: a judgement sends it as `startingPoint`)
        starting_point: Town | None = None


    class Commanded[T](SemanticSpace[T]):
        _meta = SemanticSpace.Meta(logical=Modal("necessity", "command"), fit="prescribes", degree="expected")


    class Command(Occurrence):
        _compare_meta = CompareMeta(identifying=["commander", "commanded"])

        commander: Person
        commanded: list[Person]
        thing_commanded: Annotated[Commanded[Journey], Attribution(by="commander", to="commanded")]


    # (a prohibition and a permission, for the verdicts that fit each: `test_compare.py`, step 7.5)
    class Forbidden[T](Commanded[T]):
        _meta = SemanticSpace.Meta(logical=Modal("necessity", "command", of_not=True))


    class Permitted[T](SemanticSpace[T]):
        _meta = SemanticSpace.Meta(logical=Modal("possibility", "command"), fit="prescribes")


    class Prohibition(Occurrence):
        _compare_meta = CompareMeta(identifying=["forbidder", "forbidden"])

        forbidder: Person
        forbidden: list[Person]
        thing_forbidden: Annotated[Forbidden[Journey], Attribution(by="forbidder", to="forbidden")]


    class Permission(Occurrence):
        _compare_meta = CompareMeta(identifying=["granter", "permitted"])

        granter: Person
        permitted: list[Person]
        thing_permitted: Annotated[Permitted[Journey], Attribution(by="granter", to="permitted")]


    # (what is told as a tale: not compared, so a statement in it has no comparison, and its page no section)
    class Fiction[T](SemanticSpace[T]):
        _compare_meta = CompareMeta(compared=False)


    class Account(Document):
        _meta = Document.Meta(ground=Ground(by="source"))

        source: Chronicle | None = None
        told: list[Occurrence | Reported[Occurrence] | Fiction[Occurrence]]


    class PairJudgement(EventJudgement):
        statement: Cites[Occurrence]
        other: Cites[Occurrence]
    """
)
# What the project derives (`pangloss_derived`): the members of one group, from two memberships (and from a membership
# denied)
DERIVED = textwrap.dedent(
    """
    from typing import Annotated

    from pangloss_derived import DerivedEdge, Object, RuleType, Subject, SymmetricLabel, Var, rule, unordered
    from pangloss_library import ExpectationMeta

    from roles.models import Apprenticeship, DerivedFellowship, Enlistment, Group, Membership, Person

    family = RuleType("family", "Ties of family and of membership")


    class SameGroup(DerivedEdge):
        \"\"\"Members of the same group\"\"\"

        _meta = DerivedEdge.Meta(symmetric=True)

        first: Annotated[Person, SymmetricLabel("member")]
        second: Annotated[Person, SymmetricLabel("member")]
        group: Group


    @rule(types=[family])
    def same_group(a: Var[Person], b: Var[Person], group: Var[Group]):
        \"\"\"Two people said to be members of one group\"\"\"
        return SameGroup.Derive(first=a, second=b, group=group).when(
            Membership.Where(member=a, group=group),
            Membership.Where(member=b, group=group),
        )


    # (the same fact from a denial: with `same_group`'s, a fact that is contested, `test_derived.py`)
    @rule
    def said_not_of_one_group(a: Var[Person], b: Var[Person], group: Var[Group]):
        \"\"\"One said to be a member of a group, the other said not to be\"\"\"
        return SameGroup.Derive(first=a, second=b, group=group).when(
            Membership.Where(member=a, group=group),
            Membership.Where(member=b, group=group),
            status=["denied"],
        )


    # (a rule of expectation, `pangloss_library`: one who enlisted in a company is expected in what it does; an ailment
    # defeats it. `test_expectations.py`)
    class ExpectedWith(DerivedEdge):
        \"\"\"A recruit is expected in what their company does\"\"\"

        _expectation_meta = ExpectationMeta(expects="expected", defeated_by=["Ailment"])

        recruit: Annotated[Person, Subject()]
        company: Annotated[Group, Object()]


    @rule
    def expected_with(a: Var[Person], company: Var[Group]):
        \"\"\"One who enlisted in a company\"\"\"
        return ExpectedWith.Derive(recruit=a, company=company).when(
            Enlistment.Where(recruit=a, company=company)
        )


    @rule
    def fellow_apprentices(a: Var[Person], b: Var[Person], master: Var[Person]):
        \"\"\"Two apprentices of one master learned together\"\"\"
        return DerivedFellowship.Derive(label="Fellow apprentices", fellows=[a, b]).when(
            Apprenticeship.Where(apprentice=a, master=master),
            Apprenticeship.Where(apprentice=b, master=master),
            unordered(a, b),
        )
    """
)
# A job of the project's own on the admin page (`pangloss_admin` finds `<app>/admin.py`): slow, so that it can be seen
# running and be cancelled, and able to fail, which the RDF dump on a few items is not
ADMIN_JOBS = textwrap.dedent(
    """
    import asyncio

    from pangloss_admin import Choice, Flag, JobContext, JobKind


    async def run_slow(context: JobContext) -> None:
        steps = int(context.options["steps"])
        for step in range(1, steps + 1):
            context.progress(step, steps, f"part {step}", {"parts": step})
            if context.options["fail"]:
                raise RuntimeError("The slow job was told to fail")
            await asyncio.sleep(1)


    jobs = [JobKind("slow", run_slow, options=(Choice("steps", ("2", "120"), "120"), Flag("fail")))]
    """
)
TYPES = (
    '[{"label": "Clerk", "children": [{"label": "Secretary"}]}, {"label": "Advisor"}]'
)


class Client:
    """The API as a user with a session (cookies), for what a test sets up or checks"""

    def __init__(self, base: str):
        self.base = base
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
        )

    def send(
        self, method: str, path: str, body=None, form=None, headers=None
    ) -> tuple[int, object]:
        data, more, headers = None, headers or {}, {}
        if body is not None:
            data, headers = (
                json.dumps(body).encode(),
                {"Content-Type": "application/json"},
            )
        if form is not None:
            data = urllib.parse.urlencode(form).encode()
            headers = {"Content-Type": "application/x-www-form-urlencoded"}
        request = urllib.request.Request(
            self.base + path, data, {**headers, **more}, method=method
        )
        try:
            with self.opener.open(request) as response:
                text = response.read()
                return response.status, (json.loads(text) if text else None)
        except urllib.error.HTTPError as error:
            with error:  # (an error holds the response open, as a response does)
                text = error.read()
            return error.code, (json.loads(text) if text else None)

    def ok(self, method: str, path: str, body=None):
        status, result = self.send(method, path, body)
        assert status < 300, (method, path, status, result)
        return result


@dataclass
class Stack:
    url: str
    """What the browser opens: the interface, with the API at `/api`"""
    api: str
    project: Path

    def run(self, *args: str) -> str:
        return run(args, self.project)

    def tree(self) -> list[dict]:
        """The hierarchy of `RoleType` as the API gives it"""
        with urllib.request.urlopen(
            f"{self.api}/api/typology/RoleType/tree"
        ) as response:
            return json.load(response)

    def admin(self) -> Client:
        """A client logged in as the user of the project"""
        return self.client(USERNAME, PASSWORD)

    def client(self, username: str, password: str) -> Client:
        """A client logged in as that user"""
        client = Client(self.api)
        status, result = client.send(
            "POST",
            "/api/users/session",
            form={"username": username, "password": password},
        )
        assert status == 200, result
        return client

    def type_id(self, label: str) -> str:
        def walk(nodes):
            for node in nodes:
                if node["label"] == label:
                    return node["id"]
                if found := walk(node["children"]):
                    return found

        found = walk(self.tree())
        assert found, label
        return found


def environment(**more: str) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
    env["PATH"] = f"{BIN}{os.pathsep}{env['PATH']}"
    env["_ZO_DOCTOR"] = "0"
    return {**env, **more}


def run(args, cwd: Path, **env: str) -> str:
    done = subprocess.run(
        [str(BIN / "pangloss"), *args],
        cwd=cwd,
        env=environment(**env),
        capture_output=True,
        text=True,
        check=False,
        timeout=600,
    )
    if done.returncode != 0:
        raise RuntimeError(
            f"pangloss {' '.join(args)} failed:\n{done.stdout}\n{done.stderr}"
        )
    return done.stdout


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wipe_database() -> None:
    from pangloss_testing.live import refuse_to_empty_real_data

    driver = neo4j.GraphDatabase.driver(MEMGRAPH_URI, auth=MEMGRAPH_AUTH)
    try:
        # (a database with a great deal in it is somebody's data, not what a test run left)
        refuse_to_empty_real_data(driver, MEMGRAPH_URI, "memgraph")
        driver.execute_query("MATCH (n) DETACH DELETE n", database_="memgraph")
    finally:
        driver.close()


def make_project(root: Path) -> Path:
    run(["new-project", "e2e_project"], root)
    run(["new-app", "roles"], root)
    (root / "roles" / "models.py").write_text(MODELS)
    (root / "roles" / "derived.py").write_text(DERIVED)
    (root / "roles" / "admin.py").write_text(ADMIN_JOBS)
    # (the app's own interface module: a card of its own)
    shutil.copytree(Path(__file__).parent / "roles_interface", root / "roles" / "interface")
    settings = root / "e2e_project" / "settings.py"
    text = settings.read_text()
    text = text.replace(
        '"pangloss_memgraph",',
        '"pangloss_memgraph",\n        "pangloss_interface",\n        "pangloss_typology",\n        "pangloss_dates",\n'
        '        "pangloss_calendar",\n        "pangloss_review",\n        "pangloss_library",\n        "pangloss_history",\n'
        '        "pangloss_derived",\n        "pangloss_zotero",\n        "pangloss_rdf",\n        "pangloss_admin",\n'
        '        "pangloss_criteria",\n        "pangloss_vectors",\n        "pangloss_fastrp",\n'
        '        "pangloss_names",\n        "pangloss_reconcile",\n        "pangloss_compare",\n        "pangloss_network",',
        1,
    )
    text = text.replace('DB_URL="bolt://localhost:7687"', f'DB_URL="{MEMGRAPH_URI}"')
    text = text.replace('DB_USERNAME="memgraph"', 'DB_USERNAME="test"')
    text = text.replace('DB_PASSWORD="memgraph"', 'DB_PASSWORD="test"')
    text = text.replace('["en"]', '["en", "de"]')
    # (a user may not check what they made or last changed: the review tests make documents as another user)
    # (the calendar: Julian, three years, and only the events' dates are counted, not the feasts' rules)
    text = text.replace(
        "    INTERFACE_LANGUAGES:",
        "    REVIEW_ALLOW_SELF_REVIEW: bool = False\n"
        # (a search that finds more than this says so, and counts no further: `test_fields_and_wrappers.py`)
        "    SEARCH_HIT_LIMIT: int = 40\n"
        # (a description that finds more than this is too broad, and links none: `test_criteria.py`)
        "    CRITERIA_MAX_CANDIDATES: int = 8\n"
        # (the library the Zotero items are from; with no key, nothing is synced and nothing is watched)
        '    ZOTERO_LIBRARIES: list[str] = ["groups/1"]\n'
        '    DATES_DEFAULT_CALENDAR: str = "julian"\n'
        "    CALENDAR_FIRST_YEAR: int = 1499\n"
        "    CALENDAR_LAST_YEAR: int = 1501\n"
        '    CALENDAR_FIELDS: list[str] = ["Event.when"]\n'
        # (a profile of the name and the graph, by which the candidates of a mention are found: `default` stays as the
        # parts' own weights, class and graph, the name at 0 there: `test_reconcile_candidates.py`)
        '    VECTORS_PROFILES: dict[str, dict[str, float]] = {"who": {"name": 1, "graph": 0.25}}\n'
        '    RECONCILE_PROFILE: str | None = "who"\n'
        "    INTERFACE_LANGUAGES:",
        1,
    )
    settings.write_text(text)
    (root / "types.json").write_text(TYPES)
    return root


def logged(command: list[str], log: Path, mode: str, **options) -> subprocess.Popen:
    """A server started with its output (and errors) going to the file `log` (a file, not a pipe, which would fill), in a
    process group of its own (so that the `node` under `pangloss interface serve` stops with it)"""
    with open(log, mode) as output:  # (the server has its own copy of the file: this one is closed at once)
        return subprocess.Popen(
            command,
            stdout=output,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            **options,
        )


def wait_for(
    url: str, what: str, process: subprocess.Popen, seconds: float = 60
) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(
                f"{what} stopped: {process.stdout.read() if process.stdout else ''}"
            )
        try:
            with urllib.request.urlopen(url, timeout=2):
                return
        except urllib.error.HTTPError as error:
            error.close()
            return  # (it answers)
        except OSError:
            time.sleep(0.3)
    raise RuntimeError(f"{what} did not start at {url}")


def stop(process: subprocess.Popen, sent: int) -> None:
    """Signal the process and what it started"""
    try:
        os.killpg(process.pid, sent)
    except ProcessLookupError:
        pass


@pytest.fixture(scope="session")
def memgraph() -> Iterator[None]:
    """This worker's test Memgraph: 7687 must be there; a worker's own is started if it is not"""
    if MEMGRAPH.port == 7687:
        yield
        return
    with database_running(MEMGRAPH):
        yield


@pytest.fixture(scope="session")
def stack(tmp_path_factory, memgraph) -> Iterator[Stack]:
    # (the database is claimed before it is emptied, as the package tests claim theirs: a run of database tests on the
    # same port, or a second e2e run, stops at once with `DatabaseInUse` instead of emptying it under the other)
    from pangloss_testing.backends import claim_database

    claim_database(MEMGRAPH)
    try:
        wipe_database()
    except (
        neo4j.exceptions.DriverError,
        neo4j.exceptions.Neo4jError,
        OSError,
    ) as error:
        pytest.skip(f"the test Memgraph is not on {MEMGRAPH_URI} ({error})")
    root = make_project(tmp_path_factory.mktemp("project"))
    run(["makemigrations"], root)
    run(["migrate"], root)
    run(
        [
            "users",
            "create",
            "--username",
            USERNAME,
            "--email",
            "e2e@example.com",
            "--password",
            PASSWORD,
            "--admin",
        ],
        root,
    )
    for username, password in (
        (OTHER_USERNAME, OTHER_PASSWORD),
        (AUTHOR_USERNAME, AUTHOR_PASSWORD),
    ):
        run(
            [
                "users",
                "create",
                "--username",
                username,
                "--email",
                f"{username}@example.com",
                "--password",
                password,
                "--no-admin",
            ],
            root,
        )
    # (a program that makes data, named as its creator: `test_reconcile.py`)
    run(["users", "create-toolchain", TOOLCHAIN, "--full-name", "The extractor"], root)
    run(["typology", "load", "RoleType", "types.json", "--user", USERNAME], root)
    # (the first vectors of similarity: after this the worker in the server keeps them current: `test_similar.py`)
    run(["vectors", "rebuild"], root)
    # (a homepage and a page of the project's own, as the CLI makes them: `test_homepage.py`)
    run(["interface", "new-homepage"], root)
    run(["interface", "new-page", "About"], root)
    run(["interface", "build"], root)

    api_port, port = free_port(), free_port()
    commands = {
        "api": ([str(BIN / "pangloss"), "run", "--port", str(api_port)], {}),
        "interface": (
            [
                str(BIN / "pangloss"),
                "interface",
                "serve",
                "--api-path",
                "/entity",
                "--port",
                str(port),
                "--api-url",
                f"http://127.0.0.1:{api_port}",
            ],
            {
                "PANGLOSS_REVIEW_POLL_MS": REVIEW_POLL_MS,
                "PANGLOSS_TYPOLOGY_POLL_MS": TYPOLOGY_POLL_MS,
                "PANGLOSS_CRITERIA_POLL_MS": CRITERIA_POLL_MS,
                "PANGLOSS_VECTORS_POLL_MS": VECTORS_POLL_MS,
                "PANGLOSS_EDIT_POLL_MS": EDIT_POLL_MS,
            },
        ),
    }
    processes = [
        logged(command, root / f"{name}.log", "w", cwd=root, env=environment(**more))
        for name, (command, more) in commands.items()
    ]
    try:
        wait_for(
            f"http://127.0.0.1:{api_port}/api/typology/RoleType/tree",
            "the API",
            processes[0],
        )
        wait_for(f"http://127.0.0.1:{port}/", "the interface", processes[1])
        yield Stack(f"http://127.0.0.1:{port}", f"http://127.0.0.1:{api_port}", root)
    finally:
        for process in processes:
            stop(process, signal.SIGTERM)
        for process in processes:
            try:
                process.wait(10)
            except subprocess.TimeoutExpired:
                stop(process, signal.SIGKILL)
        wipe_database()


@pytest.fixture(scope="session")
def dev_url(stack: Stack) -> Iterator[str]:
    """The interface from its development server (`pangloss interface dev`), on the same API and database: the
    development build of Solid checks what the production build does not (a write while rendering stops the whole
    app there), so a page that works in `stack` can still be broken here. It passes `/api` on itself."""
    port = free_port()
    process = logged(
        [
            str(BIN / "pangloss"),
            "interface",
            "dev",
            "--port",
            str(port),
            "--api-url",
            stack.api,
        ],
        stack.project / "dev.log",
        "w",
        cwd=stack.project,
        env=environment(
            PANGLOSS_REVIEW_POLL_MS=REVIEW_POLL_MS,
            PANGLOSS_TYPOLOGY_POLL_MS=TYPOLOGY_POLL_MS,
            PANGLOSS_CRITERIA_POLL_MS=CRITERIA_POLL_MS,
            PANGLOSS_VECTORS_POLL_MS=VECTORS_POLL_MS,
            PANGLOSS_EDIT_POLL_MS=EDIT_POLL_MS,
        ),
    )
    try:
        # (Vite listens on `localhost`, which can be IPv6 only; a login there is a cookie of that host, not of
        # 127.0.0.1. The first page is compiled when it is asked for: slower than a built one)
        url = f"http://localhost:{port}"
        wait_for(f"{url}/", "the development server", process, 120)
        yield url
    finally:
        stop(process, signal.SIGTERM)
        try:
            process.wait(10)
        except subprocess.TimeoutExpired:
            stop(process, signal.SIGKILL)
    said = development_warnings((stack.project / "dev.log").read_text())
    if said:
        pytest.fail(
            "The development server reported, while the tests used it:\n  "
            + "\n  ".join(said),
            pytrace=False,
        )


# What Solid's development build says of a page that works but is not right: on the server (a page rendered in
# passes one after another, state written while rendering) and in the browser, whose warnings Vite passes on to the
# server's log (a value read where it will not update; nodes of the server's page that the browser did not take over)
DIAGNOSTIC = re.compile(r"\[([A-Z]+(?:_[A-Z]+)+)\] (?!what it means|agent repair guide|deeper evidence)")
HYDRATION = re.compile(r"Hydration (key miss|completed with \d+ unclaimed)")
EXPECTED_DIAGNOSTICS = {
    # (a page for what is not there is an error that is caught, and said: that is what the tests ask for)
    "SSR_RENDER_ERROR_CONTAINED",
    # (advice, not a fault: a document in a form that is made another type is put in the form's store as a new
    # object, on purpose, as all of it is shown anew)
    "IMMUTABLE_UPDATE_IN_STORE",
}


# One more that is known, and is the development server's own. A page asks for the code its modules add when it asks
# for the item (`preloadItemPage`), so that code is loaded by the time the item has come. But Solid's development
# server then looks up the assets of each lazily loaded component when it is rendered, a pass of the boundary for
# each, and does not count that as work already started: an item's page with two such components or more is "3
# sequential async waits" there, whatever the page does. The built server looks assets up at once, with no pass.
#
# And one that is the router's (to be reported to solidjs/solid-router, 2026-11-18; remove this when it is fixed):
# after a link has been preloaded on hover, a page whose lazy code lands after its data reads its query in a memo that
# the query's own version write makes run again, several times in one navigation, for the same cached answer. The
# development server compiles a page the first time it is asked for, so its code is often the slower. It happens with
# the router used as its documentation says, and was there with Solid rc.21 too. (Where is the end of the path: the
# browser's warnings have the server's address and port in front)
KNOWN_IN_DEVELOPMENT = [
    ("SSR_BOUNDARY_WATERFALL", "src/pages/Item.tsx"),
    ("ABANDONED_FLIGHTS", "src/pages/Item.tsx"),
]


def development_warnings(log: str) -> list[str]:
    """The diagnostics in a development server's log, each kind once with how often, without those that are
    expected"""
    found: dict[str, int] = {}
    lines = log.splitlines()
    for number, line in enumerate(lines):
        code = DIAGNOSTIC.search(line)
        if code and code.group(1) not in EXPECTED_DIAGNOSTICS:
            # (with where: the line that says `at src/pages/Item.tsx:163:9`, if one follows)
            where = next(
                (
                    after.strip()
                    for after in lines[number + 1 : number + 4]
                    if after.strip().startswith("at ")
                ),
                "",
            )
            source = where.rsplit(":", 2)[0]
            if any(
                code.group(1) == known and source.endswith(path)
                for known, path in KNOWN_IN_DEVELOPMENT
            ):
                continue
            text = f"{line[code.start() :][:200]} {where}".strip()
        elif HYDRATION.search(line):
            text = re.sub(r'"[0-9a-z]{20,}"', '"…"', line[HYDRATION.search(line).start() :])[:160]  # type: ignore[union-attr]
        else:
            continue
        found[text] = found.get(text, 0) + 1
    return [f"{text} (x{count})" for text, count in found.items()]


@pytest.fixture(scope="session")
def base_url(stack: Stack) -> str:
    return stack.url


def forget(*labels: str) -> None:
    driver = neo4j.GraphDatabase.driver(MEMGRAPH_URI, auth=MEMGRAPH_AUTH)
    try:
        for label in labels:
            driver.execute_query(  # ty: ignore[no-matching-overload]
                f"MATCH (n:{label}) DETACH DELETE n", database_="memgraph"
            )
    finally:
        driver.close()


@pytest.fixture
def types(stack: Stack) -> Stack:
    """The `RoleType` hierarchy as loaded (Clerk > Secretary, Advisor), and nothing else, whatever an earlier test did.
    (Every document goes too: one left that requires a person, an `Appointment` say, cannot be read once the people
    are gone, and an RDF dump of everything then fails. Run one after the other `test_admin.py` came first and never
    met one; on several workers it runs after other modules)"""
    # (and what `test_compare.py`'s accounts make that is no document: their chronicles and towns, and the spaces of
    # what they tell, so that nothing of one test's is left for the next on the worker)
    forget("Document", "Person", "Role", "RoleType", "Chronicle", "Town", "SemanticSpace")
    # (through the API, as `pangloss typology load` makes them at the start of the session: a command is a new
    # process that loads the whole project, over a second for each of the two hundred tests that use this)
    api = stack.admin()

    def make(entries: list[dict], supertype: str | None = None) -> None:
        for entry in entries:
            made = api.ok("POST", "/api/typology/RoleType", {"label": entry["label"], "supertype": supertype})
            make(entry.get("children", []), made["id"])

    make(json.loads(TYPES))
    return stack


@pytest.fixture
def data(types: Stack) -> SimpleNamespace:
    """The types, and some people and roles: Maximilian (his secretary: a Role of the type Secretary), Marie (her advisor)
    and Charles (no role)"""
    api = types.admin()

    def made(kind: str, label: str, **fields) -> str:
        return api.ok("POST", f"/api/{kind}", {"label": label, **fields})["id"]

    def typed(label: str, type_label: str) -> str:
        return made(
            "Role",
            label,
            has_type=[{"type": "RoleType", "id": types.type_id(type_label)}],
        )

    secretary = typed("Maximilian's secretary", "Secretary")
    advisor = typed("Marie's advisor", "Advisor")
    marie = made(
        "Person", "Marie of Burgundy", has_role=[{"type": "Role", "id": advisor}]
    )
    statement = made(
        "Statement",
        "Court at Ghent",
        text="Marie held court at Ghent",
        about={"type": "Person", "id": marie},
    )
    ids = SimpleNamespace(
        statement=statement,
        api=api,
        type_id=types.type_id,
        tree=types.tree,
        secretary_role=secretary,
        advisor_role=advisor,
        maximilian=made(
            "Person", "Maximilian", has_role=[{"type": "Role", "id": secretary}]
        ),
        marie=marie,
        charles=made("Person", "Charles the Bold", has_role=[]),
    )
    return ids


@pytest.fixture
def logged_in(page, types: Stack):
    """A page whose browser has a session (the API's `POST /session` sets the cookies; the login dialog is not used,
    because it is the test of the login, not of what needs one)"""
    response = page.request.post(
        "/api/users/session", form={"username": USERNAME, "password": PASSWORD}
    )
    assert response.ok, response.text()
    return page


def julian(year: int, month: int | None = None, day: int | None = None) -> dict:
    return {
        "type": "ExactDate",
        "calendar": "julian",
        "year": year,
        "month": month,
        "day": day,
    }


def between(first: dict, last: dict) -> dict:
    return {
        "type": "DateRange",
        "calendar": "julian",
        "not_before": first,
        "not_after": last,
    }


@pytest.fixture
def appointed(types: Stack) -> SimpleNamespace:
    """Ada: a bishop in 1510, a notary not before 1490 (when it ended, nobody knows), an abbot at a date nobody knows;
    and a statement about her, which has no date"""
    forget("Appointment")
    api = types.admin()

    def made(kind: str, label: str, **fields) -> str:
        return api.ok("POST", f"/api/{kind}", {"label": label, **fields})["id"]

    ada = made("Person", "Ada", has_role=[])
    person = {"type": "Person", "id": ada}
    notary = made(
        "Appointment",
        "Notary",
        appointed=person,
        date={
            "type": "DateRange",
            "calendar": "julian",
            "not_before": julian(1490),
            "not_after": {"type": "UnknownDate"},
        },
    )
    made("Appointment", "Bishop", appointed=person, date=julian(1510))
    made("Appointment", "Abbot", appointed=person, date={"type": "UnknownDate"})
    made("Statement", "She was there", text="She was there", about=person)
    return SimpleNamespace(ada=ada, notary=notary)


@pytest.fixture
def grouped(types: Stack) -> SimpleNamespace:
    """Jan, a member of the guild (with Pieter and Margriet) and of the council (with 25 councillors), and appointed a
    notary in 1495; Hendrik, a member of nothing. The rule `same_group` derives that Jan is of one group with 27 people:
    one more than the first page. Waits for the worker to have derived them all."""
    forget("Membership", "Group", "Appointment", "PGDerived", "PGJustification")
    api = types.admin()

    def made(kind: str, label: str, **fields) -> str:
        return api.ok("POST", f"/api/{kind}", {"label": label, **fields})["id"]

    names: dict[str, str] = {}

    def named(kind: str, label: str, **fields) -> str:
        names[(made_id := made(kind, label, **fields))] = label
        return made_id

    def member(person: str, group: str) -> str:
        return made(
            "Membership",
            f"{names[person]} in {names[group]}",
            member={"type": "Person", "id": person},
            group={"type": "Group", "id": group},
        )

    guild, council = named("Group", "The guild"), named("Group", "The council")
    jan, pieter, margriet = (
        named("Person", name, has_role=[]) for name in ("Jan", "Pieter", "Margriet")
    )
    memberships = {
        "jan_guild": member(jan, guild),
        "pieter": member(pieter, guild),
        "margriet": member(margriet, guild),
        "jan_council": member(jan, council),
    }
    for n in range(25):
        member(named("Person", f"Councillor {n + 1:02}", has_role=[]), council)
    made(
        "Appointment",
        "Notary",
        appointed={"type": "Person", "id": jan},
        date=julian(1495),
    )
    deadline = time.monotonic() + 60
    while api.ok("GET", f"/api/derived/SameGroup?entity={jan}")["count"] < 27:
        assert time.monotonic() < deadline, "the worker did not derive the facts"
        time.sleep(0.3)
    return SimpleNamespace(
        api=api,
        jan=jan,
        pieter=pieter,
        margriet=margriet,
        guild=guild,
        council=council,
        hendrik=made("Person", "Hendrik", has_role=[]),
        memberships=memberships,
    )


@pytest.fixture
def dated(types: Stack) -> SimpleNamespace:
    """Events in March 1500 (Julian): a coronation on the 2nd, a siege from the 3rd to the 10th (a period: a bar in the
    month), a fair on the 4th or the 5th (one day, known only within two: a hollow bar between them), a birth sometime
    in 1500 (listed under the month); a reign from 1490 to 1510 (a long period over the whole span: counted on a day
    and a month, and read when asked for); a feast by rule (Benedict, 21 March) and one with no rule (Market), to attach
    by hand"""
    forget("Event", "Feast")
    api = types.admin()

    def made(kind: str, label: str, **fields) -> str:
        return api.ok("POST", f"/api/{kind}", {"label": label, **fields})["id"]

    rule = {
        "type": "Recurrence",
        "calendar": "julian",
        "frequency": "yearly",
        "weekdays": [],
        "excluded_days": [],
        "month": 3,
        "month_day": 21,
        "start": julian(1450),
        "end": julian(1530, 12, 31),
    }
    return SimpleNamespace(
        api=api,
        coronation=made("Event", "Coronation", text="Crowned", when=julian(1500, 3, 2)),
        # (one day, known only to the year: listed under a month, not drawn)
        birth=made("Event", "Birth of Alcuin", text="Born", when=julian(1500)),
        siege=made(
            "Event",
            "Siege of the town",
            text="Besieged",
            when={
                "type": "Period",
                "calendar": "julian",
                "start": julian(1500, 3, 3),
                "end": julian(1500, 3, 10),
            },
        ),
        fair=made(
            "Event",
            "The fair",
            text="Traded",
            when=between(julian(1500, 3, 4), julian(1500, 3, 5)),
        ),
        reign=made(
            "Event",
            "Reign of the king",
            text="Reigned",
            when={
                "type": "Period",
                "calendar": "julian",
                "start": julian(1490, 1, 1),
                "end": julian(1510, 12, 31),
            },
        ),
        benedict=made("Feast", "Benedict", use="sarum", when=rule),
        market=made("Feast", "Market day", when={"type": "NoRule"}),
    )


@pytest.fixture
def provenance(types) -> SimpleNamespace:
    """An artwork and a painting, and the provenance of each: one step, a creation of a physical object (the broadest)"""
    forget(
        "PhysicalObject",
        "Provenance",
        "CreationOfPhysicalObject",
    )
    api = types.admin()

    def made(kind: str, label: str, **fields) -> str:
        return api.ok("POST", f"/api/{kind}", {"label": label, **fields})["id"]

    artwork = made("Artwork", "The thing")
    painting = made("Painting", "The portrait")

    def history(label: str, thing: dict) -> tuple[str, str]:
        id = made(
            "Provenance",
            label,
            subject=thing,
            steps=[
                {
                    "type": "CreationOfPhysicalObject",
                    "label": "Making it",
                    "object_created": thing,
                }
            ],
        )
        return id, api.ok("GET", f"/api/Provenance/{id}")["steps"][0]["id"]

    of_artwork, artwork_step = history(
        "History of the thing", {"type": "Artwork", "id": artwork}
    )
    of_painting, painting_step = history(
        "History of the portrait", {"type": "Painting", "id": painting}
    )
    return SimpleNamespace(
        api=api,
        artwork=artwork,
        painting=painting,
        of_artwork=of_artwork,
        artwork_step=artwork_step,
        of_painting=of_painting,
        painting_step=painting_step,
    )


def exact(year: int, month: int | None = None, day: int | None = None) -> dict:
    """An `ExactDate` of a payload"""
    found: dict = {"type": "ExactDate", "year": year}
    if month is not None:
        found["month"] = month
    if day is not None:
        found["day"] = day
    return found


@pytest.fixture
def obituary(data) -> SimpleNamespace:
    """An obituary in which Marie died on 27 March 1482 (a `Demise`, asserted) and did not sail to England in 1490 (a
    `Voyage` in a "not", denied): the guard of feasibility suggests the voyage was impossible, resting on the demise
    (`test_expectations.py`)"""
    forget("Obituary", "Not", "Happening", "HappeningExpectation", "PGCitation")
    api = data.api
    marie = {"type": "Person", "id": data.marie}
    made = api.ok(
        "POST",
        "/api/Obituary?detail=true",
        {
            "label": "Obituary of Marie",
            "told": [
                {"type": "Demise", "label": "Marie dies", "when": exact(1482, 3, 27), "deceased": marie},
                {
                    "type": "Not",
                    "contents": [{"type": "Voyage", "label": "Marie sails to England", "when": exact(1490), "voyager": marie}],
                },
            ],
        },
    )
    return SimpleNamespace(
        **vars(data),
        obituary=made["id"],
        demise=made["told"][0]["id"],
        voyage=made["told"][1]["contents"][0]["id"],
    )


@pytest.fixture
def muster(data) -> SimpleNamespace:
    """A chronicle in which Hugo enlisted in the company in 1488 (an `Enlistment`, asserted), was ill in June 1488 (an
    `Ailment`), and was not at the company's muster on 1 June 1488 (a `Muster` in a "not", denied): the project's rule
    `expected_with` suggests that he was expected there, resting on the enlistment, and the ailment defeats it; and the
    muster itself, told with no soldiers named (`mustered`: on its page, his denied muster is a notable absence)
    (`test_expectations.py`). Waits for the worker to have derived the fact"""
    forget("Obituary", "Not", "Happening", "HappeningExpectation", "PGCitation")
    api = data.api
    hugo = api.ok("POST", "/api/Person", {"label": "Hugo", "has_role": []})["id"]
    company = api.ok("POST", "/api/Group", {"label": "The company"})["id"]
    recruit = {"type": "Person", "id": hugo}
    made = api.ok(
        "POST",
        "/api/Obituary?detail=true",
        {
            "label": "Chronicle of the company",
            "told": [
                {
                    "type": "Enlistment",
                    "label": "Hugo enlists",
                    "when": exact(1488),
                    "recruit": recruit,
                    "company": {"type": "Group", "id": company},
                },
                {"type": "Ailment", "label": "Hugo ill", "when": exact(1488, 6), "sufferer": recruit},
                {
                    "type": "Not",
                    "contents": [
                        {
                            "type": "Muster",
                            "label": "Muster of the company, with Hugo",
                            "when": exact(1488, 6, 1),
                            "company": {"type": "Group", "id": company},
                            "soldiers": [recruit],
                        }
                    ],
                },
                # (the muster itself, told with no soldiers named: on its page, Hugo's denied muster is a notable
                # absence, `test_compare.py`)
                {
                    "type": "Muster",
                    "label": "The company mustered",
                    "when": exact(1488, 6, 1),
                    "company": {"type": "Group", "id": company},
                    "soldiers": [],
                },
            ],
        },
    )
    found = SimpleNamespace(
        **vars(data),
        hugo=hugo,
        company=company,
        enlistment=made["told"][0]["id"],
        ailment=made["told"][1]["id"],
        muster=made["told"][2]["contents"][0]["id"],
        mustered=made["told"][3]["id"],
    )
    deadline = time.monotonic() + 60
    while api.ok("GET", f"/api/expectations/Muster/{found.muster}")["proposal"] is None:
        assert time.monotonic() < deadline, "the worker did not derive the expectation"
        time.sleep(0.3)
    return found


@pytest.fixture
def deposition(data) -> SimpleNamespace:
    """An affidavit in which Marie served the duke (a claim, asserted) and was not at the court (a claim in a "not",
    denied): what an expectation (`ClaimExpectation`, `test_expectations.py`) is of, and rests on"""
    forget("Affidavit", "Not", "Claim", "ClaimExpectation", "PGCitation")
    api = data.api
    made = api.ok(
        "POST",
        "/api/Affidavit?detail=true",
        {
            "label": "Deposition of Joos",
            "deponent": {"type": "Person", "id": data.marie},
            "claims": [
                {"type": "Claim", "label": "Marie served the duke", "text": "She served the duke that year"},
                {
                    "type": "Not",
                    "contents": [{"type": "Claim", "label": "Marie was not at the court", "text": "She was not at court"}],
                },
            ],
        },
    )
    return SimpleNamespace(
        **vars(data),
        affidavit=made["id"],
        served=made["claims"][0]["id"],
        absent=made["claims"][1]["contents"][0]["id"],
    )
