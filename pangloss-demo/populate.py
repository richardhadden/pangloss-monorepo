"""Put some data in the demo database: a few factoids about the years 796 to 803.

    python populate.py            # (from this directory; see implementation_docs/demo-setup.md)

The database must be set up (`pangloss setup-database`, `pangloss migrate`) and have a user called `demo`
(`pangloss users create`): what is written is recorded as written by them. It refuses to
run twice, as the entities have fixed URLs; on a database that has an older demo it writes only the parts that are
missing (`add_...`, each with its `..._missing()` check). Afterwards, `pangloss vectors rebuild` makes the vectors of
similarity (the section "Similar"), which the server then keeps current.

Four sources tell of the same events: the Frankish annals, Einhard's life of Charlemagne (with Alcuin's letter),
the Liber pontificalis and the Lorsch annals (the last two in `add_comparisons`), so that comparison
(`pangloss-compare`) finds statements that agree, disagree, contradict and support one another, and orders carried
out, carried out late, done by another, not carried out, breached and complied with; and one judgement of a pair by
the user `demo`.
"""

import asyncio
import sys

from demo_app import models
from pangloss_cli import load_project
from pangloss_models import Match, initialise
from pangloss_users import current_request_username
from pangloss_zotero import ZoteroObject
from pydantic import AnyHttpUrl

USERNAME = "demo"
BASE = "https://example.org/demo"


def url(kind: str, name: str) -> AnyHttpUrl:
    return AnyHttpUrl(f"{BASE}/{kind}/{name}")


def date(year: int, month: int | None = None, day: int | None = None) -> dict:
    """A date (Julian: that is the setting), as exact as it is given: `date(800)` is the year, `date(800, 12, 25)` the day"""
    given = {"year": year, "month": month, "day": day}
    return {"type": "ExactDate", **{k: v for k, v in given.items() if v}}


def edtf(text: str) -> dict:
    """A date written in EDTF: `1500-03~` is about March 1500"""
    return {"type": "EDTFDate", "edtf": text}


def ref(entity, type: str | None = None) -> dict:
    """A reference to an entity that has been saved"""
    return {"type": type or entity.type, "id": entity.id}


def via(entity, certainty: int) -> dict:
    """A reference to an entity, with how certain the source is of the relation"""
    return {**ref(entity), "edge_properties": {"level": certainty}}


def in_role(entity, role: str) -> dict:
    return {"type": "InRole", "role": role, "target": [ref(entity)]}


async def already_populated() -> bool:
    return (
        await ZoteroObject.get(id=url("source", "annales-regni-francorum")) is not None
    )


async def populate() -> None:
    # --- The vocabulary of occupations -----------------------------------------------
    ruler = await models.OccupationTypology.create("Ruler")
    king = await models.OccupationTypology.create("King", supertype=ruler.id)
    cleric = await models.OccupationTypology.create("Cleric")
    pope = await models.OccupationTypology.create("Pope", supertype=cleric.id)
    scholar = await models.OccupationTypology.create("Scholar")
    count = await models.OccupationTypology.create("Count", supertype=ruler.id)

    def typed(*types) -> list[dict]:
        return [{"type": "OccupationType", "id": t.id} for t in types]

    # --- Entities ----------------------------------------------------------
    charlemagne = await models.Person.Create(
        id=url("person", "charlemagne"),
        create_new=True,
        label="Charlemagne",
    ).save()
    leo = await models.Person.Create(
        id=url("person", "leo-iii"),
        create_new=True,
        label="Pope Leo III",
    ).save()
    # (two men the sources call "Wido": see the last factoid)
    wido_of_spoleto = await models.Person.Create(
        label="Wido of Spoleto",
    ).save()
    wido_of_brittany = await models.Person.Create(
        label="Wido, prefect of the Breton March",
    ).save()
    frankish_army = await models.Group.Create(
        label="The Frankish army", name="Franks"
    ).save()
    roman_church = await models.Group.Create(
        label="The Roman Church", name="Roman Church"
    ).save()

    rome = await models.Place.Create(
        label="Rome", coordinates={"latitude": 41.9, "longitude": 12.5}
    ).save()
    peters = await models.Place.Create(
        label="Old St Peter's Basilica",
        coordinates={"latitude": 41.902, "longitude": 12.453},
    ).save()
    paderborn = await models.Place.Create(label="Paderborn").save()

    # (a source is a Zotero item; these two are made here, as if they were, with no library)
    annales = await ZoteroObject.Create(
        id=url("source", "annales-regni-francorum"),
        create_new=True,
        label="Annales regni Francorum",
        item_type="book",
        title="Annales regni Francorum",
        date="829",
    ).save()

    # --- A factoid: the coronation -------------------------------------------------
    # A statement can be a Negative or Hypothetical one, or two that cause one another.
    coronation = await models.Factoid.Create(
        label="Charlemagne is crowned emperor",
        source={"type": "AtPage", "page": "s.a. 800", "target": [ref(annales)]},
        statements=[
            {
                "type": "Activity",
                "label": "Leo crowns Charlemagne",
                "text": "On Christmas Day, Leo placed a crown on Charlemagne's head",
                "date": date(800, 12, 25),
                "activity_type": "ceremony",
                "carried_out_by": via(leo, certainty=5),
                "participants": [
                    in_role(charlemagne, "participant"),
                    in_role(frankish_army, "witness"),
                ],
                "places": [ref(peters)],
            },
            {
                "type": "Causes",
                "cause": {
                    "type": "Activity",
                    "label": "The people acclaim Charlemagne",
                    "text": "The Roman people shouted three times: long life to Charles",
                    "date": date(800, 12, 25),
                    "activity_type": "ceremony",
                    "carried_out_by": via(roman_church, certainty=3),
                    "participants": [],
                    "places": [ref(peters)],
                },
                "result": {
                    "type": "Transfer",
                    "label": "Charlemagne's gifts",
                    "text": "Charlemagne gave silver to the church of St Peter",
                    "date": date(800, 12),
                    "item": "silver, in talents",
                    "quantity": "2.5",
                    "given_by": ref(charlemagne),
                    "given_to": ref(roman_church),
                    "places": [ref(peters)],
                },
            },
            {
                "type": "Hypothetical",
                "contents": [
                    {
                        "type": "Activity",
                        "label": "A coronation at Paderborn",
                        "text": "It was said the crown might have been given at Paderborn",
                        "date": date(799, 7),
                        "activity_type": "meeting",
                        "carried_out_by": via(leo, certainty=1),
                        "participants": [in_role(charlemagne, "leader")],
                        "places": [ref(paderborn)],
                    }
                ],
            },
        ],
    ).save()

    # --- A factoid with its source written in it --------------------------------------
    # (the source, and the person, are made by the same request that makes the factoid)
    einhard_life = await models.Factoid.Create(
        label="Charlemagne did not expect to be crowned",
        source={
            "type": "AtPage",
            "page": "ch. 28",
            "target": [
                {
                    "type": "ZoteroObject",
                    "id": url("source", "vita-karoli"),
                    "create_new": True,
                    "label": "Vita Karoli Magni",
                    "item_type": "book",
                    "title": "Vita Karoli Magni",
                    "creators": "Einhard",
                    "date": "828",
                }
            ],
        },
        statements=[
            {
                "type": "Negative",
                "contents": [
                    {
                        "type": "Activity",
                        "label": "Charlemagne knew of the coronation",
                        "text": "Charlemagne would not have entered the church, had he known",
                        "date": date(800, 12, 25),
                        "activity_type": "ceremony",
                        "carried_out_by": via(charlemagne, certainty=4),
                        "participants": [in_role(leo, "leader")],
                        "places": [ref(peters)],
                    }
                ],
            },
            {
                "type": "Activity",
                "label": "Charlemagne goes to Rome",
                "text": "He went to Rome to restore the state of the church",
                "date": date(800, 11, 24),
                "activity_type": "journey",
                "carried_out_by": via(charlemagne, certainty=5),
                "participants": [in_role(frankish_army, "participant")],
                "places": [ref(rome)],
            },
        ],
    ).save()

    # --- A letter, with a person written in it -------------------------------------------
    # (an entity can be written in the request that refers to it; not where the relation has
    # properties of its own, as `carried_out_by` does)
    letter = await models.Factoid.Create(
        label="Alcuin sends Charlemagne a letter",
        source={
            "type": "AtPage",
            "page": "letter 174",
            "target": [ref(await ZoteroObject.get(id=url("source", "vita-karoli")))],
        },
        statements=[
            {
                "type": "Transfer",
                "label": "Alcuin's letter",
                "text": "Alcuin sent the king a letter about the dangers to the church",
                "date": date(799, 6),
                "item": "letter",
                "quantity": "1",
                "given_by": {
                    "type": "Person",
                    "id": url("person", "alcuin"),
                    "create_new": True,
                    "label": "Alcuin of York",
                },
                "given_to": ref(charlemagne),
                "places": [],
            }
        ],
    ).save()

    # --- Orders, and a name that could be one of two men ------------------------------
    orders = await write_orders(
        charlemagne, leo, wido_of_spoleto, wido_of_brittany, frankish_army, roman_church, paderborn, annales
    )

    print("Wrote 4 factoids:")
    for factoid in (coronation, einhard_life, letter, orders):
        print(f"  {factoid.id}  {factoid.label}")
    await add_order_chain()
    await add_same_person()
    await add_family()
    await add_comparisons()


async def same_person_missing() -> bool:
    return await models.Person.get(id=url("person", "karolus-rex")) is None


async def statement_named(factoid_label: str, statement_label: str) -> dict:
    """A citation of a statement of a demo factoid, found by the labels of both"""
    found = await models.Factoid.search(Match(where={"label": {"eq": factoid_label}}))
    factoid = await models.Factoid.get(found.results[0].id)

    def walk(value):
        if isinstance(value, list):
            for item in value:
                yield from walk(item)
        elif hasattr(value, "model_fields"):
            if getattr(value, "label", None) == statement_label:
                yield value
            for name in type(value).model_fields:
                yield from walk(getattr(value, name))

    statement = next(walk(factoid.statements))
    return {"type": statement.type, "id": str(statement.id)}


async def add_same_person() -> None:
    """Two people the sources name, said to be one, with the evidence: the annals' "king Karolus" who met the pope at
    Paderborn is Charlemagne (`SamePerson`: an `IdentityClaim()` relation, and statements of other factoids cited by
    id). Safe to run on a database that already has the rest of the demo: it adds only this."""
    # (found before anything is written)
    planned_coronation = await statement_named(
        "Charlemagne is crowned emperor", "A coronation at Paderborn"
    )
    karolus = await person_for_chain(
        "karolus-rex",
        label="Karolus, king of the Franks",
    )
    annales = by_id("source", "annales-regni-francorum", "ZoteroObject")
    vita = by_id("source", "vita-karoli", "ZoteroObject")
    leo = by_id("person", "leo-iii", "Person")
    # (what the annals say of "king Karolus", in a factoid of its own: they do not say which Charles he is)
    meeting = await models.Factoid.Create(
        label="King Karolus meets the pope at Paderborn",
        source={"type": "AtPage", "page": "s.a. 799", "target": [annales]},
        statements=[
            {
                "type": "Activity",
                "label": "Karolus receives Leo at Paderborn",
                "text": "The king received the pope at Paderborn with great honour",
                "date": date(799, 7),
                "activity_type": "meeting",
                "carried_out_by": {**karolus, "edge_properties": {"level": 4}},
                "participants": [{"type": "InRole", "role": "participant", "target": [leo]}],
                "places": [],
            }
        ],
    ).save(detail=True)
    received = meeting.statements[0]
    # (and a scholar's statement that he is Charlemagne: why, and the two statements it rests on, which stay where
    # they are. One of them is in a semantic space, `Hypothetical`, and the citation says so)
    identified = await models.Factoid.Create(
        label="Karolus of Paderborn is Charlemagne",
        source={"type": "AtPage", "page": "ch. 6", "target": [vita]},
        statements=[
            {
                "type": "SamePerson",
                "label": "Karolus is Charlemagne",
                "people": [
                    by_id("person", "charlemagne", "Person"),
                    {"type": "Person", "id": karolus["id"]},
                ],
                "argument": (
                    "The king who met Leo at Paderborn in 799 is the king the pope crowned the next year: the "
                    "Franks had one king then, and the coronation was even said to have been planned there"
                ),
                "evidence": [
                    {"type": received.type, "id": str(received.id)},
                    planned_coronation,
                ],
            }
        ],
    ).save()
    print("Wrote 2 factoids: a king Karolus, and that he is Charlemagne")
    print(f"  {meeting.id}  {meeting.label}")
    print(f"  {identified.id}  {identified.label}")


def identified(name: str, alternatives: list[tuple]) -> dict:
    """A name the source gives, identified with one of several people, each with how likely it is that he is meant"""
    return {
        "type": "Identification",
        "identified_by": name,
        "target": [
            {
                "type": "WeightedAlternative",
                "alternatives": [
                    {**ref(person), "edge_properties": {"percent": percent}}
                    for person, percent in alternatives
                ],
            }
        ],
    }


async def write_orders(
    charlemagne, leo, wido_of_spoleto, wido_of_brittany, frankish_army, roman_church, paderborn, annales
):
    """The factoid of two orders (each `ordered_to` someone, who gives what is ordered: the `given_by` of the transfers
    is left out, and comes from it)"""
    # An order holds another statement, said in a subjunctive space: it was wished (or
    # wished not), and not necessarily done. In the Transfer, the source says only
    # "Wido": `Identification` records that, and the `WeightedAlternative` it is identified with
    # holds both men, each with how likely it is that he is the one meant.
    return await models.Factoid.Create(
        label="Charlemagne orders gifts, and forbids a trade",
        source={"type": "AtPage", "page": "s.a. 802", "target": [ref(annales)]},
        statements=[
            {
                "type": "Order",
                "label": "Charlemagne orders a gift to Wido",
                "text": "The emperor ordered the pope to give silver to Wido",
                "date": date(802, 3),
                "ordered_by": ref(charlemagne),
                # (the one who gives what is ordered, unless it says: `given_by` is left out below)
                "ordered_to": ref(leo),
                "places": [ref(paderborn)],
                "thing_ordered": {
                    "type": "PositiveSubjunctive",
                    "contents": [
                        {
                            "type": "Transfer",
                            "label": "Silver for Wido",
                            "text": "Silver was to be given to Wido for his service",
                            "date": date(802, 3),
                            "item": "silver, in talents",
                            "quantity": "1",
                            "given_to": identified(
                                "Wido", [(wido_of_spoleto, 70), (wido_of_brittany, 30)]
                            ),
                            "places": [],
                        }
                    ],
                },
            },
            {
                "type": "Order",
                "label": "Charlemagne forbids the sale of arms",
                "text": "He commanded that no arms be sold beyond the border",
                "date": date(802, 10),
                "ordered_by": identified("the lord", [(charlemagne, 90), (leo, 10)]),
                "ordered_to": ref(frankish_army),
                "places": [],
                "thing_ordered": {
                    "type": "NegativeSubjunctive",
                    "contents": [
                        {
                            "type": "Transfer",
                            "label": "Arms sold abroad",
                            "text": "Arms were sold to the Saxons across the border",
                            "date": date(802, 10),
                            "item": "swords",
                            "quantity": "40",
                            "given_to": ref(roman_church),
                            "places": [],
                        }
                    ],
                },
            },
        ],
    ).save()


def by_id(kind: str, name: str, type: str) -> dict:
    """A reference to a demo entity that was made with a fixed address"""
    return {"type": type, "id": url(kind, name)}


async def order_chain_missing() -> bool:
    return await models.Person.get(id=url("person", "wido-the-deputy")) is None


async def person_for_chain(name: str, **fields) -> dict:
    """A reference to a demo person made with a fixed address: made now if there is none yet, in the same write as the
    factoid (a person can be created inline), so that a write that fails leaves nothing behind"""
    address = url("person", name)
    if await models.Person.get(id=address) is not None:
        return {"type": "Person", "id": address}
    return {
        "type": "Person",
        "id": address,
        "create_new": True,
        **fields,
    }


async def add_order_chain() -> None:
    """One factoid with a chain of orders passed from man to man: the king orders a count, who orders a messenger, who
    orders his man, that silver be taken to the pope. Each order holds the next in a PositiveSubjunctive space, so they
    nest (to any depth), and only the last is something that was done, if at all. The count is not known for sure (Gerold
    or Eric), as in the last factoid. Safe to run on a database that already has the rest of the demo: it adds only this."""
    gerold = await person_for_chain(
        "gerold-of-bavaria",
        label="Gerold of Bavaria",
    )
    eric = await person_for_chain(
        "eric-of-friuli",
        label="Eric of Friuli",
    )
    ansgar = await person_for_chain(
        "ansgar-the-messenger",
        label="Ansgar the messenger",
    )
    wido = await person_for_chain(
        "wido-the-deputy",
        label="Wido the deputy",
    )
    charlemagne = by_id("person", "charlemagne", "Person")
    leo = by_id("person", "leo-iii", "Person")
    annales = by_id("source", "annales-regni-francorum", "ZoteroObject")

    def reference(person: dict) -> dict:
        return {"type": "Person", "id": person["id"]}

    the_count = {
        "type": "Identification",
        "identified_by": "the count",
        "target": [
            {
                "type": "WeightedAlternative",
                "alternatives": [
                    {**person, "edge_properties": {"percent": percent}}
                    for person, percent in ((gerold, 60), (eric, 40))
                ],
            }
        ],
    }
    chain = await models.Factoid.Create(
        label="Silver for the pope, by four hands",
        source={"type": "AtPage", "page": "s.a. 803", "target": [annales]},
        statements=[
            {
                "type": "Order",
                "label": "Charlemagne orders the count to see that silver reaches the pope",
                "text": "The emperor ordered the count to have silver sent to the pope",
                "date": date(803, 1),
                "ordered_by": charlemagne,
                # (each order passed on is given by the one who received the order above it)
                "ordered_to": the_count,
                "places": [],
                "thing_ordered": {
                    "type": "PositiveSubjunctive",
                    "contents": [
                        {
                            "type": "Order",
                            "label": "The count orders Ansgar to see the silver carried to Rome",
                            "text": "The count told his messenger to have the silver carried to Rome",
                            "date": date(803, 2),
                            "ordered_to": ansgar,
                            "places": [],
                            "thing_ordered": {
                                "type": "PositiveSubjunctive",
                                "contents": [
                                    {
                                        "type": "Order",
                                        "label": "Ansgar orders Wido to take the silver to Rome",
                                        "text": "Ansgar sent his deputy to take the silver to Rome",
                                        "date": date(803, 3),
                                        "ordered_to": wido,
                                        "places": [],
                                        "thing_ordered": {
                                            "type": "PositiveSubjunctive",
                                            "contents": [
                                                {
                                                    "type": "Transfer",
                                                    "label": "Silver for the pope",
                                                    "text": "Wido was to bring the silver to Pope Leo",
                                                    "date": date(803, 4),
                                                    "item": "silver, in talents",
                                                    "quantity": "2",
                                                    "given_to": leo,
                                                    "places": [],
                                                }
                                            ],
                                        },
                                    }
                                ],
                            },
                        }
                    ],
                },
            }
        ],
    ).save()
    print(f"Wrote the chain of orders:\n  {chain.id}  {chain.label}")


async def family_missing() -> bool:
    return await models.Person.get(id=url("person", "pippin-of-italy")) is None


async def add_family() -> None:
    """Two factoids, from two places in the annals, that each name the father of one of Charlemagne's sons. Neither
    says the two were brothers: the rule `siblings` (`demo_app/derived.py`) writes a `DerivedFactoid` that does, with
    these two as its sources, once the worker has run (`pangloss derive run`, or the server). A third, in a `Negative`
    space, denies a parentage, and derives nothing. Safe to run on a database that has the rest of the demo."""
    async def person(name: str, label: str) -> dict:
        address = url("person", name)
        if await models.Person.get(id=address) is not None:
            return {"type": "Person", "id": address}
        return {"type": "Person", "id": address, "create_new": True, "label": label}

    pippin = await person("pippin-of-italy", "Pippin of Italy")
    louis = await person("louis-the-pious", "Louis the Pious")
    charlemagne = by_id("person", "charlemagne", "Person")
    wido = by_id("person", "wido-the-deputy", "Person")
    annales = by_id("source", "annales-regni-francorum", "ZoteroObject")

    def child_of(child: dict, parent: dict, label: str) -> dict:
        return {
            "type": "ChildOf",
            "label": label,
            "child": child,
            "parent": parent,
            "places": [],
        }

    written = []
    for child, page, label in (
        (pippin, "s.a. 781", "Pippin, son of the king"),
        (louis, "s.a. 781, a line on", "Louis, son of the king"),
    ):
        written.append(
            await models.Factoid.Create(
                label=label,
                source={"type": "AtPage", "page": page, "target": [annales]},
                statements=[child_of(child, charlemagne, label)],
            ).save()
        )
    if await models.Person.get(id=url("person", "wido-the-deputy")) is not None:
        written.append(
            await models.Factoid.Create(
                label="Wido was no son of the king",
                source={"type": "AtPage", "page": "s.a. 803", "target": [annales]},
                statements=[
                    {
                        "type": "Negative",
                        "contents": [
                            child_of(wido, charlemagne, "Wido, son of the king")
                        ],
                    }
                ],
            ).save()
        )
    print("Wrote the family:")
    for factoid in written:
        print(f"  {factoid.id}  {factoid.label}")


JUDGEMENT_LABEL = "Disagrees: Leo crowns Charlemagne and Leo crowns Charlemagne in the Lateran"
# (the label of the last thing `add_comparisons` writes: what says it ran to its end)
EXPECTATION_LABEL = "Grimoald was expected among the Franks"


async def comparisons_missing() -> bool:
    """Whether `add_comparisons` has not run to its end: its last write, the expectation, is not there (its first, a
    source, would be there after a run that failed halfway)"""
    found = await models.NegativeExpectation.search(
        Match(where={"label": {"eq": EXPECTATION_LABEL}})
    )
    return not found.results


async def entity_named(model, label: str, **fields) -> dict:
    """A reference to a demo entity that has no fixed address, found by its label: made now if there is none"""
    found = await model.search(Match(where={"label": {"eq": label}}))
    if found.results:
        return ref(found.results[0])
    return ref(await model.Create(label=label, **fields).save())


async def person_made(name: str, label: str) -> dict:
    """A reference to a demo person with a fixed address, made now if there is none (by itself, not inline: some
    are named twice in one factoid)"""
    address = url("person", name)
    if await models.Person.get(id=address) is None:
        await models.Person.Create(id=address, create_new=True, label=label).save()
    return {"type": "Person", "id": address}


async def add_comparisons() -> None:
    """Factoids of two more sources about the same years, so that comparison (`pangloss-compare`) has something to
    find: each statement's page has a section "Compared" ("Carried out?" on what was ordered), each row a link to the
    two side by side. On purpose:

    - the coronation told again: alike by the Liber pontificalis (agree), in another place by the Lorsch annals
      (disagree, on the place; a person's judgement says so too), and on another day (two events: a ceremony is held
      again and again);
    - that Charlemagne came knowing he was to be crowned, which Einhard denies (a contradiction);
    - the pope at Paderborn in 799, which the annals say the coronation "perhaps" was (support: "might have");
    - orders and what came of them: carried out, carried out late, done by another than the one ordered, not carried
      out; two prohibitions, one breached, one complied with;
    - who made the mosaic of the Lateran (one making of one thing, two makers: disagree);
    - Irene a woman by the Lorsch annals and an emperor, a man, by the Liber pontificalis (one person's gender, two
      genders: disagree, on the gender);
    - a membership asserted and denied (a contradiction; the denial also gives a derived "said not to be a member of",
      `derived.py`), and how expected the denied one was, as a person judged it (a `NegativeExpectation`, resting on
      the asserted one: the section "How expected was it?" on the denied statement's page);
    - Hadrian I's death in 795, and the denial that he was at the coronation of 800: "How expected was it?" on the
      denied statement's page suggests "impossible", resting on the death (the guard of feasibility, `Death`'s
      `ExpectationMeta`);
    - the Frankish army at Capua in 787, and the denial that Grimoald was with it: "How expected was it?" suggests
      "expected", resting on his membership of the army (the rule `expected_with`, `derived.py`, once the worker has
      run).

    Safe to run on a database that has the rest of the demo: it adds only this, and makes what it names if missing."""
    charlemagne = by_id("person", "charlemagne", "Person")
    leo = by_id("person", "leo-iii", "Person")
    annales = by_id("source", "annales-regni-francorum", "ZoteroObject")
    angilbert = await person_made("angilbert", "Angilbert of Saint-Riquier")
    arn = await person_made("arn-of-salzburg", "Arn of Salzburg")
    hildebald = await person_made("hildebald-of-cologne", "Hildebald of Cologne")
    grimoald = await person_made("grimoald-of-benevento", "Grimoald of Benevento")
    irene = await person_made("irene", "Empress Irene")
    pippin = await person_made("pippin-of-italy", "Pippin of Italy")
    peters = await entity_named(models.Place, "Old St Peter's Basilica")
    paderborn = await entity_named(models.Place, "Paderborn")
    rome = await entity_named(models.Place, "Rome")
    lateran = await entity_named(models.Place, "The Lateran")
    army = await entity_named(models.Group, "The Frankish army", name="Franks")
    mosaic = await entity_named(models.Artwork, "The mosaic of the Lateran triclinium")
    lorsch = by_id("source", "annales-laureshamenses", "ZoteroObject")
    pontificalis = by_id("source", "liber-pontificalis", "ZoteroObject")

    def activity(label, text, when, by, participants, places, kind="ceremony", certainty=5) -> dict:
        return {
            "type": "Activity",
            "label": label,
            "text": text,
            "date": when,
            "activity_type": kind,
            "carried_out_by": {**by, "edge_properties": {"level": certainty}},
            "participants": participants,
            "places": places,
        }

    def transfer(label, text, when, item, quantity, given_to, given_by=None, places=()) -> dict:
        # (in an order, `given_by` is left out: it is the one the order is given to, `Order.ordered_to`)
        made = {
            "type": "Transfer",
            "label": label,
            "text": text,
            "date": when,
            "item": item,
            "quantity": quantity,
            "given_to": given_to,
            "places": list(places),
        }
        return made if given_by is None else {**made, "given_by": given_by}

    def order(label, text, when, to, wished, space="PositiveSubjunctive") -> dict:
        return {
            "type": "Order",
            "label": label,
            "text": text,
            "date": when,
            "ordered_by": charlemagne,
            "ordered_to": to,
            "places": [],
            "thing_ordered": {"type": space, "contents": [wished]},
        }

    def negative(statement: dict) -> dict:
        return {"type": "Negative", "contents": [statement]}

    def factoid(label, source, page, statements) -> dict:
        return {
            "label": label,
            "source": {"type": "AtPage", "page": page, "target": [source]},
            "statements": statements,
        }

    def participant(entity: dict, role: str = "participant") -> dict:
        return {"type": "InRole", "role": role, "target": [entity]}

    written = []

    async def write(payload: dict):
        saved = await models.Factoid.Create(**payload).save(detail=True)
        written.append(saved)
        return saved

    # --- The Liber pontificalis (the life of Leo III): its source made in the same write ----------------------
    await write(
        {
            **factoid(
                "The Liber pontificalis on the coronation",
                {
                    "type": "ZoteroObject",
                    "id": pontificalis["id"],
                    "create_new": True,
                    "label": "Liber pontificalis",
                    "item_type": "book",
                    "title": "Liber pontificalis",
                    "date": "9th century",
                },
                "Life of Leo III, ch. 23",
                [
                    # (as the annals tell it: they agree)
                    activity(
                        "Leo crowns Charlemagne at St Peter's",
                        "The venerable pope crowned him with his own hands with a most precious crown",
                        date(800, 12, 25),
                        leo,
                        [participant(charlemagne)],
                        [peters],
                    )
                ],
            )
        }
    )
    await write(
        factoid(
            "The pope at Paderborn",
            pontificalis,
            "Life of Leo III, ch. 19",
            [
                # (the annals say a coronation was perhaps planned there, then: what is said "perhaps" is supported)
                activity(
                    "Leo meets Charlemagne at Paderborn",
                    "The pope came to the king at Paderborn and was received with honour",
                    date(799, 7),
                    leo,
                    [participant(charlemagne, "leader")],
                    [paderborn],
                    kind="meeting",
                )
            ],
        )
    )
    # --- The Lorsch annals: their source made in the same write -------------------------------------------------
    told_otherwise = await write(
        {
            **factoid(
                "The Lorsch annals on the coronation",
                {
                    "type": "ZoteroObject",
                    "id": lorsch["id"],
                    "create_new": True,
                    "label": "Annales Laureshamenses",
                    "item_type": "book",
                    "title": "Annales Laureshamenses",
                    "date": "803",
                },
                "s.a. 801",
                [
                    # (another place: they disagree, on the place)
                    activity(
                        "Leo crowns Charlemagne in the Lateran",
                        "In the Lateran the pope set the crown on the king's head",
                        date(800, 12, 25),
                        leo,
                        [participant(charlemagne)],
                        [lateran],
                    ),
                    # (what Einhard denies: a contradiction)
                    activity(
                        "Charlemagne comes to be crowned",
                        "The king came to St Peter's knowing that the pope would crown him",
                        date(800, 12, 25),
                        charlemagne,
                        [participant(leo, "leader")],
                        [peters],
                        certainty=3,
                    ),
                ],
            )
        }
    )
    await write(
        factoid(
            "A crowning on St Stephen's day",
            lorsch,
            "s.a. 801, a line on",
            [
                # (another day: a ceremony is held again and again, so another day is another event)
                activity(
                    "Leo crowns Charlemagne on St Stephen's day",
                    "On the feast of St Stephen the pope crowned the king",
                    date(800, 12, 26),
                    leo,
                    [participant(charlemagne)],
                    [peters],
                )
            ],
        )
    )

    # --- Orders, in the Frankish annals; what came of them, in the other two ------------------------------------
    await write(
        factoid(
            "Charlemagne's orders and prohibitions",
            annales,
            "s.a. 796-801",
            [
                order(
                    "Charlemagne sends Angilbert with the Avar treasure",
                    "The king sent Angilbert to carry a great part of the Avar treasure to the pope",
                    date(796),
                    angilbert,
                    transfer(
                        "The Avar treasure for the pope",
                        "A part of the treasure of the Avars was to go to Rome",
                        date(796),
                        "treasure of the Avars",
                        "1",
                        leo,
                        places=[rome],
                    ),
                ),
                order(
                    "Charlemagne orders Arn to give the pope horses",
                    "The king ordered Arn to see the pope home with horses in October",
                    date(799, 9),
                    arn,
                    transfer("Horses for the pope", "Horses for the pope's journey home", date(799, 10), "horses", "20", leo),
                ),
                order(
                    "Charlemagne orders Grimoald to pay tribute",
                    "The king ordered the duke of Benevento to pay his tribute",
                    date(800, 4),
                    grimoald,
                    transfer("Grimoald's tribute", "The tribute owed by Benevento", date(800), "gold solidi", "7000", charlemagne),
                ),
                order(
                    "Charlemagne forbids Grimoald gifts to Irene",
                    "The king forbade the duke to send gifts to the empress",
                    date(801, 3),
                    grimoald,
                    transfer("Gifts for Irene", "Gifts for the empress at Constantinople", date(801), "gifts", "1", irene),
                    space="NegativeSubjunctive",
                ),
                order(
                    "Charlemagne forbids Pippin to help Grimoald",
                    "The king forbade his son to send help to the duke",
                    date(801, 3),
                    pippin,
                    transfer("Help for Grimoald", "Troops for the duke of Benevento", date(801), "troops", "100", grimoald),
                    space="NegativeSubjunctive",
                ),
            ],
        )
    )
    await write(
        factoid(
            "Gifts to the pope",
            pontificalis,
            "Life of Leo III, ch. 20",
            [
                # (as ordered: carried out)
                transfer(
                    "Angilbert brings the Avar treasure",
                    "Angilbert brought the pope the treasure the king had sent",
                    date(796, 6),
                    "treasure of the Avars",
                    "1",
                    leo,
                    given_by=angilbert,
                    places=[rome],
                ),
                # (a month late: carried out otherwise)
                transfer(
                    "Arn gives the pope horses",
                    "Arn gave the pope horses when he came to Rome",
                    date(799, 11, 29),
                    "horses",
                    "20",
                    leo,
                    given_by=arn,
                    places=[rome],
                ),
            ],
        )
    )
    await write(
        factoid(
            "What came of the king's orders",
            lorsch,
            "s.a. 799-801",
            [
                # (done, when it was to be done, by another than the one ordered)
                transfer("Hildebald gives the pope horses", "Hildebald gave the pope horses", date(799, 10), "horses", "12", leo, given_by=hildebald),
                # (not done: not carried out)
                negative(
                    transfer("Grimoald pays tribute", "The duke paid no tribute that year", date(800), "gold solidi", "7000", charlemagne, given_by=grimoald)
                ),
                # (done though forbidden: breached)
                transfer("Grimoald sends gifts to Irene", "The duke sent gifts to Constantinople", date(801, 8), "gifts", "1", irene, given_by=grimoald),
                # (not done, as forbidden: complied with)
                negative(
                    transfer("Pippin helps Grimoald", "Pippin sent the duke no help", date(801), "troops", "100", grimoald, given_by=pippin)
                ),
            ],
        )
    )

    # --- One thing made, and two makers ----------------------------------------------------------------------
    def made(source: dict, page: str, by: dict, label: str) -> dict:
        return factoid(
            label,
            source,
            page,
            [
                {
                    "type": "CreationOfArtwork",
                    "label": label,
                    "text": "The mosaic of the hall of the Lateran was made",
                    "date": date(798),
                    "created_by": by,
                    "artwork_created": mosaic,
                    "places": [lateran],
                }
            ],
        )

    await write(made(pontificalis, "Life of Leo III, ch. 39", leo, "Leo has the triclinium mosaic made"))
    await write(made(lorsch, "s.a. 798", charlemagne, "Charlemagne has the triclinium mosaic made"))

    # --- One person, two genders -------------------------------------------------------------------------------
    def gendering(label: str, text: str, gender: str) -> dict:
        return {"type": "Gendering", "label": label, "text": text, "gendered": irene, "gender": gender, "places": []}

    await write(factoid("Irene, a woman", lorsch, "s.a. 801", [gendering("Irene: female", "The Greeks were ruled by a woman", "female")]))  # fmt: skip
    await write(factoid("Irene, the emperor", pontificalis, "Life of Leo III, ch. 21", [gendering("Irene: male", "Irene, the emperor of the Greeks", "male")]))  # fmt: skip

    # --- A membership, said and denied ------------------------------------------------------------------------
    def member(label: str) -> dict:
        return {
            "type": "MemberOf",
            "label": label,
            "text": "Grimoald served in the Frankish army as a hostage",
            "date": date(787),
            "member": grimoald,
            "group": army,
            "places": [],
        }

    await write(factoid("Grimoald among the Franks", lorsch, "s.a. 787", [member("Grimoald in the Frankish army")]))
    await write(factoid("Grimoald never among the Franks", pontificalis, "Life of Hadrian I, ch. 88", [negative(member("Grimoald in the Frankish army"))]))

    # --- What a death makes impossible (`pangloss-library`'s guard of feasibility) ------------------------------
    # Hadrian I died on Christmas Day 795, by the Frankish annals; the Lorsch annals deny that he was at the
    # coronation of 800, where he could not have been. The denied statement's page suggests "impossible" ("How
    # expected was it?"), resting on the death, with nobody judging
    hadrian = await person_made("hadrian-i", "Pope Hadrian I")
    died = {
        "type": "Death",
        "label": "Hadrian I dies",
        "text": "Pope Hadrian died on Christmas Day",
        "date": date(795, 12, 25),
        "died": hadrian,
        "places": [rome],
    }
    await write(factoid("Hadrian I dies", annales, "s.a. 795", [died]))
    absent = activity(
        "Hadrian at the coronation",
        "Pope Hadrian was not among those at the coronation",
        date(800, 12, 25),
        leo,
        [participant(hadrian)],
        [peters],
    )
    await write(factoid("Hadrian not at the coronation", lorsch, "s.a. 801, the coronation", [negative(absent)]))

    # --- What a rule makes expected (`pangloss-library`'s rules of expectation, `ExpectedWith` in `derived.py`) -----
    # The Frankish army took Capua in 787; the Liber pontificalis denies that Grimoald, a member of the army that year
    # by the Lorsch annals, was among them. The denied statement's page suggests "expected", resting on the
    # membership, once the worker has derived it. (The denied membership above names the two as well, and is
    # suggested "expected" by the same rule)
    capua = await entity_named(models.Place, "Capua")
    await write(factoid("The Franks at Capua", annales, "s.a. 787", [activity("The Frankish army takes Capua", "The army came to Capua", date(787), army, [], [capua], kind="battle")]))  # fmt: skip
    without = activity(
        "Grimoald with the army at Capua",
        "Grimoald was not with the Franks at Capua",
        date(787),
        army,
        [participant(grimoald)],
        [capua],
        kind="battle",
    )
    await write(factoid("Grimoald not at Capua", pontificalis, "Life of Hadrian I, ch. 89", [negative(without)]))

    # --- A person's judgement of one of the pairs: the place of the coronation ---------------------------------
    crowned = await statement_named("Charlemagne is crowned emperor", "Leo crowns Charlemagne")
    lateran_statement = told_otherwise.statements[0]
    judgement = await models.StatementJudgement.Create(
        label=JUDGEMENT_LABEL,
        statement=crowned,
        other={"type": lateran_statement.type, "id": str(lateran_statement.id)},
        verdict="disagree",
        fields=["places"],
        note="Only the Lorsch annals have the Lateran; the rest have St Peter's",
    ).save()

    # --- How expected the denied membership was (`pangloss-library`'s `Expectation`): the Lorsch annals have him in
    # the army, so a reader of the Liber pontificalis would expect him there; the source gives no reason. Written last:
    # `comparisons_missing` asks for it. The derived facts are brought up to date first (the worker's lease is taken,
    # so a running server's worker waits): the rule `expected_with` (`derived.py`) proposes "expected" of it from the
    # Lorsch membership, and what is proposed is kept with the expectation; written before the facts, the expectation
    # would show "new evidence since this was judged" once they were derived, of what it already says
    from pangloss_derived.worker import run_pending_derivations

    await run_pending_derivations()
    expectation = await models.NegativeExpectation.Create(
        label=EXPECTATION_LABEL,
        statement=await statement_named("Grimoald never among the Franks", "Grimoald in the Frankish army"),
        grounds=[await statement_named("Grimoald among the Franks", "Grimoald in the Frankish army")],
        how_expected="expected",
        how_defeated="not_said",
        note="The Lorsch annals have him in the Frankish army as a hostage that year",
    ).save()

    print(f"Wrote {len(written)} factoids to compare, a judgement and an expectation:")
    for saved in written:
        print(f"  {saved.id}  {saved.label}")
    print(f"  {judgement.id}  {judgement.label}")
    print(f"  {expectation.id}  {expectation.label}")


async def main() -> None:
    project = load_project()
    if project.settings is None:
        sys.exit(project.settings_error)
    backend = project.require_database()
    project.import_models()
    initialise()

    # (what is written is recorded as written by this user)
    current_request_username.set(USERNAME)

    await backend.connect()
    try:
        if "--chain" in sys.argv:
            # (only the chain of orders, whatever else is there)
            await add_order_chain()
        elif await already_populated():
            # (the rest is there: only what was added to the demo since is written)
            chain, same = await order_chain_missing(), await same_person_missing()
            family = await family_missing()
            comparisons = await comparisons_missing()
            if not (chain or same or family or comparisons):
                sys.exit("The database already has the demo data: nothing was written")
            if chain:
                await add_order_chain()
            if same:
                await add_same_person()
            if family:
                await add_family()
            if comparisons:
                await add_comparisons()
        else:
            await populate()
    finally:
        await backend.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
