"""Plain values compared (`CompareMeta(values=[...])`; found in step 9 of implementation_docs/spaces-and-comparison-plan.md:
two genderings of one person by two sources, one female and one male, agreed), on the backend under test: the value
read with the statement (an enum by its stored value), the pair disagreeing on it in the route's answer by its
camelCase name, a judgement naming it, and a class that names none unchanged."""

import enum
import importlib
from decimal import Decimal
from types import SimpleNamespace
from typing import no_type_check

import pytest
from pangloss_compare import maths
from pangloss_compare.reading import read
from pangloss_testing.live import run

pytestmark = pytest.mark.asyncio(loop_scope="session")


class Gender(enum.Enum):
    FEMALE = "female"
    MALE = "male"


@no_type_check
def declare() -> SimpleNamespace:
    """A gendering of a person, once per person, whose stated gender is compared; a naming, whose note is not"""
    import pangloss_compare.models
    from pangloss_compare import CompareMeta
    from pangloss_models import Cites, Document, Entity, ModelRegistry, initialise

    ModelRegistry._reset()
    importlib.reload(pangloss_compare.models)
    EventJudgement = pangloss_compare.models.EventJudgement

    class Person(Entity):
        pass

    class Gendering(Document):
        gendered: Person
        stated_gender: Gender | None = None
        note: str = ""
        rank: str = ""
        tithe: Decimal | None = None
        _compare_meta = CompareMeta(
            identifying=["gendered"],
            once_per="gendered",
            values=["stated_gender", "rank", "tithe"],
        )

    class Naming(Document):
        named: Person
        note: str = ""
        _compare_meta = CompareMeta(identifying=["named"], once_per="named")

    class GenderingJudgement(EventJudgement):
        statement: Cites[Gendering]
        other: Cites[Gendering]

    initialise()
    return SimpleNamespace(
        Person=Person,
        Gendering=Gendering,
        Naming=Naming,
        GenderingJudgement=GenderingJudgement,
    )


async def read_all(ids: list[str]) -> dict[str, maths.Told]:
    from pangloss_core import backend

    database = backend.current().database()

    @database.read_transaction
    async def go(tx):
        return await read(tx, ids, see_unpublished=True)

    return await go()


@no_type_check
async def irene(m) -> dict[str, str]:
    """Irene, gendered female by one report, male by another, and by a third that says no gender; named twice with
    different notes"""
    person = (await m.Person.Create(label="Irene").save()).id
    ref = {"type": "Person", "id": person}
    ids = {"irene": str(person)}
    for label, gender, note in (
        ("female", Gender.FEMALE, "one report"),
        ("male", Gender.MALE, "another report"),
        ("unsaid", None, "a third"),
    ):
        made = m.Gendering.Create(label=label, gendered=ref, stated_gender=gender, note=note)  # fmt: skip
        ids[label] = str((await made.save()).id)
    for label in ("named once", "named again"):
        ids[label] = str((await m.Naming.Create(label=label, named=ref, note=label).save()).id)  # fmt: skip
    return ids


@no_type_check
async def test_a_value_compared_is_read_with_the_statement_as_one_made_up_member(
    clear_database, db_driver
):
    m = declare()
    ids = await irene(m)
    stored = run(
        db_driver,
        "MATCH (n:Gendering {label: 'female'}) RETURN n.stated_gender AS gender",
    )
    assert stored == [{"gender": "female"}]

    told = await read_all(
        [ids["female"], ids["male"], ids["unsaid"], ids["named once"]]
    )

    assert told[ids["female"]].fields == {
        "gendered": frozenset({ids["irene"]}),
        "stated_gender": frozenset({'="female"'}),
    }
    assert told[ids["male"]].fields["stated_gender"] == {'="male"'}
    # (no value, no field; a text the class does not name is not read)
    assert told[ids["unsaid"]].fields == {"gendered": frozenset({ids["irene"]})}
    assert told[ids["named once"]].fields == {"named": frozenset({ids["irene"]})}
    assert maths.entities_in(told[ids["female"]]) == {ids["irene"]}


@no_type_check
async def test_two_genderings_that_differ_disagree_on_the_value_by_its_camel_case_name(
    clear_database, db_driver
):
    from pangloss_compare.compare import compare

    m = declare()
    ids = await irene(m)

    found = (await compare(ids["female"], see_unpublished=True)).as_json()

    pairs = {entry["other"]["label"]: entry for entry in found["pairs"]}
    assert set(pairs) == {"male", "unsaid"}
    assert pairs["male"]["relation"] == "disagree"
    assert pairs["male"]["fields"] == ["statedGender"]
    assert pairs["male"]["how"] == {"statedGender": "different"}
    assert pairs["male"]["likelihood"] == 1.0
    # (one that says no gender is silent on it)
    assert pairs["unsaid"]["relation"] == "agree" and pairs["unsaid"]["fields"] == []
    # (a class that names no value: two notes that differ agree)
    named = (await compare(ids["named once"], see_unpublished=True)).as_json()
    assert [(e["relation"], e["fields"]) for e in named["pairs"]] == [("agree", [])]


@no_type_check
async def test_a_judgement_may_name_a_value_compared(clear_database, db_driver):
    from pangloss_compare.compare import compare

    m = declare()
    ids = await irene(m)

    judgement = await m.GenderingJudgement.Create(
        label="they disagree on the gender",
        verdict="disagree",
        statement={"type": "Gendering", "id": ids["female"]},
        other={"type": "Gendering", "id": ids["male"]},
        fields=["statedGender"],
    ).save()

    stored = run(
        db_driver,
        "MATCH (j:GenderingJudgement {id: $id}) RETURN j.fields AS fields",
        id=str(judgement.id),
    )
    assert stored == [{"fields": ["stated_gender"]}]
    found = (await compare(ids["female"], see_unpublished=True)).as_json()
    (entry,) = [e for e in found["pairs"] if e["other"]["label"] == "male"]
    assert entry["relation"] == "disagree" and entry["fields"] == ["statedGender"]
    assert entry["judgements"][0]["fields"] == ["statedGender"]


@no_type_check
async def test_an_empty_text_says_nothing_and_a_decimal_is_compared_by_its_number(
    clear_database, db_driver
):
    """(the genderings of `irene` have the empty text as their rank, which the first test finds is no field)"""
    m = declare()
    person = (await m.Person.Create(label="Irene").save()).id
    ref = {"type": "Person", "id": person}
    ids = {}
    for label, tithe, rank in (("a", "20", "3"), ("b", "20.0", ""), ("c", "20.5", "3")):
        made = m.Gendering.Create(label=label, gendered=ref, tithe=Decimal(tithe), rank=rank)  # fmt: skip
        ids[label] = str((await made.save()).id)
    stored = run(db_driver, "MATCH (n:Gendering) RETURN n.tithe AS tithe ORDER BY n.label")  # fmt: skip
    assert [r["tithe"] for r in stored] == ["20", "20.0", "20.5"]

    told = await read_all(list(ids.values()))

    assert told[ids["a"]].fields["tithe"] == told[ids["b"]].fields["tithe"] == {"=20"}
    assert told[ids["c"]].fields["tithe"] == {"=20.5"}
    assert told[ids["a"]].fields["rank"] == {'="3"'} and "rank" not in told[ids["b"]].fields  # fmt: skip
    from pangloss_compare.rules import rules as compare_rules

    rules = compare_rules()
    assert maths.verdict(told[ids["a"]], told[ids["b"]], rules).relation == "agree"
    found = maths.verdict(told[ids["a"]], told[ids["c"]], rules)
    assert (found.relation, found.fields) == ("disagree", ("tithe",))
