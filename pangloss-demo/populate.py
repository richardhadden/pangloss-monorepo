"""Put the demo's data in its database: factoids of Carolingian sources, about 770 to 830, that between them show every
feature the models declare (the table in `demo_app/models.py`; where to see each, `implementation_docs/demo-setup.md`).

    ../.venv/bin/python populate.py      # from pangloss-demo/, as `reset.sh` runs it
    ../.venv/bin/python populate.py --vectors-pending     # (reset.sh, after `pangloss vectors rebuild`)

The database must be set up and migrated, with the users `demo`, `reviewer` and the toolchain `pangloss-reconcile`,
the days of the calendar (`pangloss calendar seed`) and the typology of occupations (`pangloss typology load`):
`reset.sh` does all of it, in order, and what has to come after this (calendar link, derive, criteria, vectors,
the reconcile worker, compare learn). What is written is recorded as written by `demo`, but where a section says
otherwise (the reviewer's judgements and checks, the toolchain's suggestions).

It writes everything or nothing new: on a database that has the demo's data it says so and writes nothing. Each
section below says what it shows and where to see it; they run in this order:

| Section | Shows |
|---|---|
| `people_groups_places` | Entities: `create_with_id` URLs, traits, a monastery, a figure of legend, unreferenced places, types of occupation, epithets |
| `sources_and_objects` | `Source` with every literal (a charter with a seal, a withdrawn forgery), `Letter` and `Book` by hand, objects |
| `offices` | `Office`, the typology of offices (German, French, a type held as it is) |
| `events` | Every kind of statement, every kind of date, spaces, conjunctions, identifications, label templates, derived rules' data |
| `comparisons` | Agree, disagree, contradict, support; orders carried out, otherwise, not, by another; prohibitions; permission |
| `judgements` | Judgements of pairs, both answers, enough for `compare learn`; a change of mind |
| `identity` | `SameEntity` plain, denied and supposed; a cluster of three; a merge done and one undone; a near duplicate |
| `citations` | An `Inference` citing statements, one later changed (acknowledged): "changed since cited" |
| `descriptions` | `MatchesCriteria`: `$incoming`, `same_one`, a shared `Description` cited twice, one to be resolved |
| `reconciling` | `Unreconciled` mentions (several of one source), a toolchain's identifications, unpublished for the worker |
| `feasts` | Feasts of every kind: a fixed day, from Easter, an nth weekday, a council, a Lent, one attached by hand |
| `notes` | Research notes: documents with no label |
| `history` | Several versions of items, a delete, an undelete |
| `review` | Published, unchecked and errors found; an assignment to `reviewer`; comments |
| `after_derived` | (after derivations and descriptions are worked out) expectations, a description resolved, factoid counts |
"""

import asyncio
import contextlib
import sys
import uuid
from typing import Any

from demo_app import models
from pangloss_cli import load_project
from pangloss_models import initialise
from pangloss_users import current_request_username
from pydantic import AnyHttpUrl

USERNAME = "demo"
REVIEWER = "reviewer"
TOOLCHAIN = "pangloss-reconcile"
BASE = "https://example.org/demo"

# What has been written, by a short name: references to entities, and the head views of factoids
P: dict[str, dict] = {}  # people
NAMES: dict[str, str] = {}  # people's labels, by key
G: dict[str, dict] = {}  # groups
PL: dict[str, dict] = {}  # places
S: dict[str, dict] = {}  # sources
O: dict[str, dict] = {}  # offices
F: dict[str, Any] = {}  # factoids (head views)
X: dict[str, Any] = {}  # anything else


# --- Small helpers ----------------------------------------------------------------------------------------------


def url(kind: str, name: str) -> AnyHttpUrl:
    return AnyHttpUrl(f"{BASE}/{kind}/{name}")


def ref(saved) -> dict:
    """A reference to a saved entity"""
    return {"type": saved.type, "id": saved.id}


def via(entity: dict, level: int) -> dict:
    """A reference with how sure the source is of the relation (`Certainty`, on the edge)"""
    return {**entity, "edge_properties": {"level": level}}


def in_role(entity: dict, role: str = "participant") -> dict:
    return {"type": "InRole", "role": role, "target": [entity]}


# The kinds of date (`pangloss_dates`): each is used somewhere below


def exact(year: int, month: int | None = None, day: int | None = None) -> dict:
    given = {"year": year, "month": month, "day": day}
    return {"type": "ExactDate", **{k: v for k, v in given.items() if v}}


def between(first: dict, last: dict) -> dict:
    return {"type": "DateRange", "not_before": first, "not_after": last}


def edtf(text: str) -> dict:
    return {"type": "EDTFDate", "edtf": text}


def period(start: dict, end: dict) -> dict:
    return {"type": "Period", "start": start, "end": end}


ONGOING = {"type": "OngoingDate"}
UNKNOWN = {"type": "UnknownDate"}


def yearly(start: dict, end: dict, **rule) -> dict:
    """A `Recurrence` once a year (a month and day, an offset from Easter, or the nth weekday of a month)"""
    return {
        "type": "Recurrence",
        "frequency": "yearly",
        "weekdays": rule.pop("weekdays", []),
        "excluded_days": [],
        "start": start,
        "end": end,
        **rule,
    }


def negative(*statements: dict) -> dict:
    return {"type": "Negative", "contents": list(statements)}


def source_at(source: dict, page: str) -> dict:
    return {"type": "AtPage", "page": page, "target": [source]}


def activity(text, when, by, participants=(), places=(), kind="meeting", certainty=5) -> dict:
    return {
        "type": "Activity",
        "text": text,
        "date": when,
        "activity_type": kind,
        "carried_out_by": via(by, certainty),
        "participants": list(participants),
        "places": list(places),
    }


def transfer(text, when, item, quantity, given_to, given_by=None, places=()) -> dict:
    # (in an order, `given_by` is left out: it is bound from the order's `ordered_to`, `FieldBinding`)
    made = {
        "type": "Transfer",
        "text": text,
        "date": when,
        "item": item,
        "quantity": quantity,
        "given_to": given_to,
        "places": list(places),
    }
    return made if given_by is None else {**made, "given_by": given_by}


def order(text, when, by, to, wished, space="PositiveSubjunctive", places=()) -> dict:
    return {
        "type": "Order",
        "text": text,
        "date": when,
        "ordered_by": by,
        "ordered_to": to,
        "places": list(places),
        "thing_ordered": {"type": space, "contents": [wished]},
    }


def member(text, when, who, group) -> dict:
    return {"type": "MemberOf", "text": text, "date": when, "member": who, "group": group, "places": []}


def weighted(*alternatives: tuple[dict, int]) -> dict:
    return {
        "type": "WeightedAlternative",
        "alternatives": [{**entity, "edge_properties": {"percent": percent}} for entity, percent in alternatives],
    }


def find_part(value: Any, text: str) -> Any:
    """The part of a saved document whose `text` is this (the statements below have texts of their own)"""
    if isinstance(value, list):
        for item in value:
            found = find_part(item, text)
            if found is not None:
                return found
        return None
    if hasattr(value, "model_fields"):
        if getattr(value, "text", None) == text:
            return value
        for name in type(value).model_fields:
            found = find_part(getattr(value, name), text)
            if found is not None:
                return found
    return None


def for_update(value: Any) -> Any:
    """A document as read, made a payload of its update: every entity it names given as a reference (a read gives
    the entity's reference view, which an update does not take), with the properties of its relation"""
    from pangloss_models import Entity
    from pangloss_models.model_registry import ModelRegistry

    if isinstance(value, list):
        return [for_update(item) for item in value]
    if not isinstance(value, dict):
        return value
    model = ModelRegistry._model_dict.get(str(value.get("type")))
    if isinstance(model, type) and issubclass(model, Entity) and "id" in value:
        kept = {"type": value["type"], "id": value["id"]}
        if value.get("edge_properties"):
            kept["edge_properties"] = value["edge_properties"]
        return kept
    return {key: for_update(item) for key, item in value.items()}


async def updated_factoid(key: str, change) -> None:
    """The factoid written again with a change (`change(data)`, on its payload), based on the version read"""
    read = await models.Factoid.get(F[key].id)
    data = for_update(read.model_dump(mode="json"))
    change(data)
    await models.Factoid.Update(**data).save(expected_version=read.meta.version)


def cite(factoid_key: str, text: str) -> dict:
    """A citation of a statement of a factoid written above, found by its text"""
    found = find_part(F[factoid_key].statements, text)
    if found is None:
        raise LookupError(f"No statement {text!r} in the factoid {factoid_key}")
    return {"type": found.type, "id": str(found.id)}


async def factoid(key: str, source: dict, page: str, statements: list[dict], **save) -> Any:
    saved = await models.Factoid.Create(source=source_at(source, page), statements=statements).save(
        detail=True, **save
    )
    F[key] = saved
    return saved


@contextlib.contextmanager
def as_user(name: str):
    """What is written inside the block is written by this user"""
    token = current_request_username.set(name)
    try:
        yield
    finally:
        current_request_username.reset(token)


async def person(key: str, label: str, *, fixed: bool = True, types=(), aliases=(), epithets=(), model=None):
    """A person, with a fixed URL as its id (`create_with_id`) unless `fixed=False`"""
    model = model or models.Person
    values: dict[str, Any] = {
        "label": label,
        "aliases": list(aliases),
        "epithets": [{"value": value, "certainty": certainty} for value, certainty in epithets],
        "has_type": [OCCUPATIONS[name] for name in types],
    }
    if fixed:
        values |= {"id": url("person", key), "create_new": True}
    P[key] = ref(await model.Create(**values).save())
    NAMES[key] = label
    return P[key]


OCCUPATIONS: dict[str, dict] = {}


async def load_occupations() -> None:
    """The types of `OccupationType`, by label: loaded from `demo_app/typologies/occupations.jsonc` by `reset.sh`"""
    from pangloss_typology import service

    rows = await service.rows_of(models.OccupationTypology)
    for id, row in rows.items():
        OCCUPATIONS[row.label] = {"type": "OccupationType", "id": id}
    if "Scholar" not in OCCUPATIONS:
        sys.exit(
            "The typology of occupations is not loaded: ../.venv/bin/pangloss typology load OccupationType "
            "demo_app/typologies/occupations.jsonc --user demo"
        )


# --- Entities -----------------------------------------------------------------------------------------------------


async def people_groups_places() -> None:
    """The people (`/Person`; each page has their statements, timeline, similar people), groups and places. Persons
    have fixed URLs as ids (`create_with_id`): `/Person/https://example.org/demo/person/charlemagne` finds him. Types
    of occupation (`has_type`), aliases and epithets with their certainty (`list[WithCertainty[str]]`)"""
    await load_occupations()
    await person(
        "charlemagne",
        "Charlemagne",
        types=["Warrior"],
        aliases=["Karolus Magnus", "Charles the Great"],
        epithets=[("the Great", 5), ("pater Europae", 2)],
    )
    await person("leo-iii", "Pope Leo III", types=["Cleric"])
    await person("hadrian-i", "Pope Hadrian I", types=["Cleric"])
    await person("pippin-of-italy", "Pippin of Italy", types=["Warrior"])
    await person("louis-the-pious", "Louis the Pious", epithets=[("the Pious", 5), ("the Debonaire", 3)])
    await person("charles-the-younger", "Charles the Younger", types=["Warrior"])
    await person("pippin-the-hunchback", "Pippin the Hunchback", epithets=[("the Hunchback", 4)])
    await person("pippin-iii", "Pippin III", epithets=[("the Short", 4)])
    await person("tassilo-iii", "Tassilo III of Bavaria")
    await person("grimoald", "Grimoald of Benevento", types=["Warrior"])
    await person("irene", "Empress Irene")
    await person("alcuin", "Alcuin of York", types=["Scholar"], aliases=["Albinus"])
    await person("angilbert", "Angilbert of Saint-Riquier", types=["Poet", "Abbot"])
    await person("arn", "Arn of Salzburg", types=["Cleric"])
    await person("hildebald", "Hildebald of Cologne", types=["Chaplain"])
    await person("einhard", "Einhard", types=["Scholar"])
    await person("theodulf", "Theodulf of Orléans", types=["Poet"])
    await person("wido-of-spoleto", "Wido of Spoleto")
    await person("wido-of-brittany", "Wido, prefect of the Breton March", types=["Official"])
    await person("lambert", "Lambert of Nantes", types=["Official"])
    await person("frodoald", "Frodoald of Vannes", types=["Official"])
    await person("gerold", "Gerold of Bavaria")
    await person("eric", "Eric of Friuli")
    await person("ansgar", "Ansgar the messenger", types=["Royal envoy"])
    await person("fardulf", "Fardulf of Saint-Denis", types=["Abbot"])
    await person("ratgar", "Ratgar of Fulda", types=["Abbot"])
    await person("wetti", "Wetti of Reichenau", types=["Monk"])
    await person("bertrada", "Bertrada of Laon")
    # (a figure of legend: a statement that names him cannot have happened, `ExpectationMeta(fictional=True)`)
    await person("ganelon", "Ganelon", model=models.LegendaryFigure)
    # (the near duplicate of Wido of Spoleto, never merged: comparison's "If these are the same person", step 6.4)
    await person("guido-of-spoleto", "Guido of Spoleto")
    # (no URL as id: the default, a UUID)
    await person("pippin-son-of-wido", "Pippin, son of Wido", fixed=False)

    async def group(key, label, name, model=None, **more):
        G[key] = ref(await (model or models.Group).Create(label=label, name=name, **more).save())

    await group("franks", "The Frankish army", "Franks")
    await group("roman-church", "The Roman Church", "Roman Church")
    await group("lombards", "The Lombard army", "Lombards")
    await group("damned", "The souls in torment", "Damned")
    # (a plain trait, `Dedicated`: a search of `Dedicated` finds this and the monastery)
    await group("monks-saint-denis", "The monks of Saint-Denis", "Monks of Saint-Denis", models.MonasticCommunity,
                dedicated_to="Saint Denis")  # fmt: skip
    # (in no statement: `list_used_only` hides it from the list of groups at first)
    await group("saxons", "The Saxons", "Saxons")

    async def place(key, label, lat=None, lon=None, model=None, **more):
        coordinates = {"latitude": lat, "longitude": lon} if lat is not None else None
        PL[key] = ref(await (model or models.Place).Create(label=label, coordinates=coordinates, **more).save())

    await place("rome", "Rome", 41.9, 12.5)
    await place("st-peters", "Old St Peter's Basilica", 41.902, 12.453)
    await place("lateran", "The Lateran", 41.886, 12.506)
    await place("paderborn", "Paderborn", 51.718, 8.754)
    await place("aachen", "Aachen", 50.776, 6.084)
    await place("capua", "Capua", 41.106, 14.213)
    await place("pavia", "Pavia", 45.185, 9.158)
    await place("nantes", "Nantes", 47.218, -1.554)
    await place("frankfurt", "Frankfurt", 50.11, 8.68)
    await place("st-gall", "Abbey library of St Gall", 47.423, 9.377)
    await place("saint-denis", "Saint-Denis", 48.936, 2.357, models.Monastery, dedicated_to="Saint Denis")
    await place("fulda", "Fulda", 50.553, 9.677, models.Monastery, dedicated_to="Saint Boniface")
    # (a gazetteer's places no statement names: `Usage(include_only_when_referenced=True)`, so the list of places
    # leaves them out until "Show all")
    await place("tours", "Tours", 47.394, 0.684)
    await place("orleans", "Orléans", 47.902, 1.909)
    await place("reims", "Reims", 49.258, 4.032)
    print(f"Entities: {len(P)} people, {len(G)} groups, {len(PL)} places")


async def sources_and_objects() -> None:
    """Sources (`/Source`, in the navigation's section "Sources"): every literal of the class is filled in on the
    Frankish annals (enum, `Literal`, bool, int, Decimal, URL, email, `datetime.date`, `list[str]`, a date that sorts
    by its earliest day); a charter with its seal (the project's `Embedded`, labelled by `demo_app:seal`); a forgery
    withdrawn and deleted (`Protection(delete_only_if="withdrawn")`). The siglum is set here: people cannot change it
    (`Protection(read_only=...)`). A `Letter` and a `Book` made by hand (`pangloss-zotero`), and the objects"""
    import datetime
    from decimal import Decimal

    async def source(key, label, **values):
        S[key] = ref(
            await models.Source.Create(id=url("source", key), create_new=True, label=label, **values).save()
        )

    await source(
        "arf",
        "Annales regni Francorum",
        kind="annals",
        siglum="ARF",
        author="Court annalists",
        written=between(exact(788), exact(829)),
        catalogued=datetime.date(2026, 11, 1),
        edition_price=Decimal("24.50"),
        folios=112,
        digitised=True,
        edition_url="https://www.dmgh.de/mgh_ss_rer_germ_6/",
        editor_email="editor@example.org",
        shelfmarks=["Vienna, ÖNB, Cod. 473", "Paris, BnF, lat. 5941"],
        incipit="  Anno incarnationis domini DCCXLI  ",
        held_at=PL["st-gall"],
        editorial_note="Kurze's edition of 1895; the revised version after 801 is not separated",
    )
    await source("vita-karoli", "Vita Karoli Magni", kind="life", siglum="VK", author="Einhard",
                 written=edtf("0828~"))  # fmt: skip
    await source("liber-pontificalis", "Liber pontificalis", kind="chronicle", siglum="LP",
                 written=edtf("08XX"))  # fmt: skip
    await source("lorsch", "Annales Laureshamenses", kind="annals", siglum="AL", written=exact(803))
    await source("metz", "Annales Mettenses priores", kind="annals", siglum="AMP", written=exact(806))
    await source("moissac", "Chronicon Moissiacense", kind="chronicle", siglum="CM", written=exact(818))
    await source("divisio", "Divisio regnorum", kind="capitulary", siglum="MGH.Capit.45", written=exact(806, 2, 6))
    await source("visio", "Visio Wettini", kind="life", siglum="VW", author="Heito", written=exact(824))
    await source(
        "fulda-charter",
        "Charter of Charlemagne for Fulda",
        kind="charter",
        siglum="MGH.DD.Kar.116",
        written=exact(777, 1, 7),
        seal={"material": "wax", "intact": False, "diameter_mm": 70, "legend": "+KAROLUS GRATIA DEI REX"},
    )
    await source("fuldenses", "Annales Fuldenses", kind="annals", siglum="AF")
    # (a forgery found out: withdrawn, and so it can be deleted; it is, and stays in the history)
    forged = await models.Source.Create(
        label="A forged charter for Saint-Denis", kind="charter", siglum="FORGED.1", withdrawn=True
    ).save()
    await models.Source.delete(forged.id)

    # (`pangloss-zotero`: a class that claims Zotero's "letter" items, and a `Book` made by hand, as a person would
    # before linking it to an item of the library)
    letter = await models.Letter.Create(
        id=url("source", "alcuin-letter-174"), create_new=True, label="Alcuin, letter 174",
        item_type="letter", title="Alcuin to Charlemagne", creators="Alcuin", date="799",
    ).save()  # fmt: skip
    S["alcuin-letter"] = ref(letter)
    # (the collection of Alcuin's letters: the factoids that wait for the reconcile worker cite it. A factoid whose
    # source is a `Source` cannot be written again from what a read gives, which the worker and "This is..." do: a
    # bug of pangloss-models, a reference view with `reference_view_extra_fields` of an entity that can be made
    # inline, sent back in an update)
    letters = await models.Letter.Create(
        id=url("source", "alcuini-epistolae"), create_new=True, label="Alcuini epistolae",
        item_type="letter", title="Letters of Alcuin", creators="Alcuin", date="796-804",
    ).save()  # fmt: skip
    S["alcuin-letters"] = ref(letters)
    book = await models.Book.Create(
        id=url("book", "holder-egger-1911"), create_new=True, label="Einhardi Vita Karoli Magni (1911)",
        item_type="book", title="Einhardi Vita Karoli Magni", creators="Oswald Holder-Egger", date="1911",
    ).save()  # fmt: skip
    X["book"] = ref(book)

    # The objects: a thing made, an artwork, a painting
    X["reliquary"] = ref(await models.PhysicalObject.Create(label="The reliquary of the True Cross").save())
    X["mosaic"] = ref(await models.Artwork.Create(label="The mosaic of the Lateran triclinium").save())
    X["portrait"] = ref(await models.Painting.Create(label="A painted portrait of Charlemagne at Aachen").save())
    print(f"Sources: {len(S)}, a Book, objects; a forged charter deleted")


async def offices() -> None:
    """Offices (`/Office`, section "Offices"), and the typology of their types (`/typology/OfficeType`): German and
    French labels, `defaults={"kind": "secular"}`, and a type that is held as it is (`concrete`), "Abbot of Fulda",
    which a holding names directly"""
    from pangloss_typology import service

    count = await service.create(models.OfficeTypology, "Count", labels={"de": "Graf", "fr": "Comte"})
    bishop = await service.create(
        models.OfficeTypology, "Bishop", labels={"de": "Bischof", "fr": "Évêque"}, kind="ecclesiastical"
    )
    abbot = await service.create(
        models.OfficeTypology, "Abbot", labels={"de": "Abt", "fr": "Abbé"}, kind="ecclesiastical"
    )
    abbot_of_fulda = await service.create(
        models.OfficeTypology, "Abbot of Fulda", supertype=abbot.id,
        labels={"de": "Abt von Fulda", "fr": "Abbé de Fulda"}, kind="ecclesiastical",
    )  # fmt: skip
    await service.set_concrete(models.OfficeTypology, abbot_of_fulda.id, True)
    O["abbot-of-fulda"] = {"type": "OfficeType", "id": abbot_of_fulda.id}

    def typed(t) -> list[dict]:
        return [{"type": "OfficeType", "id": t.id}]

    async def office(key, label, kind, seat=None, types=()):
        O[key] = ref(
            await models.Office.Create(label=label, kind=kind, seat=seat, has_type=list(types)).save()
        )

    await office("breton-march", "Count of the Breton March", "secular", PL["nantes"], typed(count))
    await office("orleans", "Bishop of Orléans", "ecclesiastical", None, typed(bishop))
    await office("saint-denis", "Abbot of Saint-Denis", "ecclesiastical", PL["saint-denis"], typed(abbot))
    await office("king-of-italy", "King of Italy", "secular", PL["pavia"])
    print(f"Offices: {len(O)}, and four types of office")


# --- What the sources say ---------------------------------------------------------------------------------------


async def events() -> None:
    """The factoids of what happened (`/Factoid`, section "Research"): every kind of statement, and of date; the
    spaces (`Negative`, `Hypothetical` with a degree, `Known`, `Vision`, the orders' three, `Confirmed`); the
    conjunctions (`Causes`, `OneOf`); identifications by a person (with and without the source's word); the label
    templates; the data the rules of `derived.py` read. Charlemagne's page has the most (its timeline, "Similar")"""
    c, leo = P["charlemagne"], P["leo-iii"]

    # The coronation: an activity, a coronation (also a presence), what caused what, and what might have been
    await factoid("coronation", S["arf"], "s.a. 801", [
        activity("On Christmas Day, Leo placed a crown on Charlemagne's head", exact(800, 12, 25), leo,
                 [in_role(c), in_role(G["franks"], "witness")], [PL["st-peters"]], kind="ceremony"),
        {"type": "Coronation", "text": "Charlemagne was crowned emperor of the Romans by the pope",
         "date": exact(800, 12, 25), "crowned": c, "crowned_by": leo, "title": "Emperor of the Romans",
         "at": PL["st-peters"], "places": [PL["st-peters"]]},
        {"type": "Causes",
         "cause": activity("The Roman people shouted three times: long life to Charles", exact(800, 12, 25),
                           G["roman-church"], places=[PL["st-peters"]], kind="ceremony", certainty=3),
         "result": transfer("Charlemagne gave silver to the church of St Peter", exact(800, 12), "silver, in talents",
                            "2.5", G["roman-church"], given_by=c, places=[PL["st-peters"]])},
        {"type": "Hypothetical", "how_likely": "likely", "contents": [
            activity("It was said the crown might have been given at Paderborn", exact(799, 7), leo,
                     [in_role(c, "leader")], [PL["paderborn"]], certainty=1)]},
    ])  # fmt: skip
    # (a coronation with no one named who crowned: the second template of `Coronation`)
    await factoid("louis-crowned", S["arf"], "s.a. 813", [
        {"type": "Coronation", "text": "Louis was made co-emperor at Aachen", "date": exact(813, 9, 11),
         "crowned": P["louis-the-pious"], "title": "Co-emperor", "at": PL["aachen"], "places": [PL["aachen"]]},
    ])  # fmt: skip
    # (Einhard: a denial, and what is known to all)
    await factoid("einhard", S["vita-karoli"], "ch. 28", [
        negative(activity("Charlemagne would not have entered the church, had he known", exact(800, 12, 25), c,
                          [in_role(leo, "leader")], [PL["st-peters"]], kind="ceremony", certainty=4)),
        activity("He went to Rome to restore the state of the church", exact(800, 11, 24), c,
                 [in_role(G["franks"])], [PL["rome"]], kind="journey"),
        {"type": "Known", "contents": [
            member("Everyone knew Charlemagne led the Franks", exact(800), c, G["franks"])]},
    ])  # fmt: skip

    # Every kind of date: a range, EDTF, a period (with an unknown start, an ongoing end), a recurrence
    await factoid("alcuin", S["alcuin-letter"], "letter 174", [
        transfer("Alcuin sent the king a letter about the dangers to the church", between(exact(799, 5), exact(799, 7)),
                 "letter", "1", c, given_by=P["alcuin"]),
        activity("Alcuin taught at the palace school every Monday", yearly(exact(782), exact(796)) | {
            "frequency": "weekly", "weekdays": [1]}, P["alcuin"], places=[PL["aachen"]]),
    ])  # fmt: skip
    await factoid("births", S["vita-karoli"], "ch. 2-4", [
        {"type": "Birth", "text": "Charlemagne was born, the year not quite sure", "date": edtf("0748-04~"),
         "born": c, "places": []},
        {"type": "Birth", "text": "Louis was born at Chasseneuil", "date": exact(778, 6, 16),
         "born": P["louis-the-pious"], "places": []},
        {"type": "Birth", "text": "Pippin the Hunchback was born, when nobody says", "date": UNKNOWN,
         "born": P["pippin-the-hunchback"], "places": []},
        {"type": "Childhood", "text": "Louis was a child until he was girded with a sword",
         "date": period(exact(778, 6, 16), exact(791)), "child": P["louis-the-pious"], "places": []},
        {"type": "Childhood", "text": "Pippin the Hunchback's childhood, its start not known",
         "date": period(UNKNOWN, exact(785)), "child": P["pippin-the-hunchback"], "places": []},
    ])  # fmt: skip
    await factoid("deaths", S["arf"], "s.a. 795, 814", [
        {"type": "Death", "text": "Pope Hadrian died on Christmas Day", "date": exact(795, 12, 25),
         "died": P["hadrian-i"], "places": [PL["rome"]]},
        {"type": "Death", "text": "The emperor died at Aachen", "date": exact(814, 1, 28), "died": c,
         "places": [PL["aachen"]]},
    ])  # fmt: skip

    # Offices held (`PeriodDateable`): two counts of the March at once (`colleagues`) and a third after them
    # (`succeeded`), and an abbot of Fulda who holds a concrete type, ongoing
    await factoid("offices", S["arf"], "s.a. 799, 802", [
        {"type": "HoldingOffice", "text": "Wido held the Breton March", "date": period(exact(799), exact(802)),
         "holder": P["wido-of-brittany"], "office": O["breton-march"], "places": []},
        {"type": "HoldingOffice", "text": "Frodoald held the Breton March beside Wido",
         "date": period(exact(800), exact(801)), "holder": P["frodoald"], "office": O["breton-march"], "places": []},
        {"type": "HoldingOffice", "text": "Lambert held the Breton March after Wido",
         "date": period(exact(803), exact(818)), "holder": P["lambert"], "office": O["breton-march"], "places": []},
        {"type": "HoldingOffice", "text": "Theodulf was bishop of Orléans", "date": period(exact(798), exact(818)),
         "holder": P["theodulf"], "office": O["orleans"], "places": [PL["orleans"]]},
        {"type": "HoldingOffice", "text": "Fardulf was abbot of Saint-Denis", "date": period(exact(793), exact(806)),
         "holder": P["fardulf"], "office": O["saint-denis"], "places": []},
        {"type": "HoldingOffice", "text": "Ratgar became abbot of Fulda", "date": period(exact(802), ONGOING),
         "holder": P["ratgar"], "office": O["abbot-of-fulda"], "places": [PL["fulda"]]},
        {"type": "HoldingOffice", "text": "Pippin was made king of Italy", "date": period(exact(781), exact(810, 7, 8)),
         "holder": P["pippin-of-italy"], "office": O["king-of-italy"], "places": [PL["pavia"]]},
    ])  # fmt: skip

    # Family: children of one parent (the rule `siblings` writes a `DerivedFactoid`), siblings said by a source,
    # a parentage denied, namings (two in one factoid: `named_together`), genderings
    await factoid("family", S["arf"], "s.a. 781", [
        {"type": "ChildOf", "child": P["pippin-of-italy"], "parent": c, "places": []},
        {"type": "ChildOf", "child": P["louis-the-pious"], "parent": c, "places": []},
        {"type": "ChildOf", "child": P["charles-the-younger"], "parent": c, "places": []},
        {"type": "ChildOf", "child": c, "parent": P["pippin-iii"], "places": []},
        negative({"type": "ChildOf", "text": "Wido was no son of the king", "child": P["wido-of-spoleto"],
                  "parent": c, "places": []}),
    ])  # fmt: skip
    await factoid("brothers", S["vita-karoli"], "ch. 18", [
        {"type": "Sibling", "text": "Pippin and Louis were brothers",
         "people": [via(P["pippin-of-italy"], 5), via(P["louis-the-pious"], 4)], "places": []},
    ])  # fmt: skip
    await factoid("namings", S["vita-karoli"], "ch. 1", [
        {"type": "Naming", "named": c, "title": "rex", "first_name": "Karolus", "places": []},
        {"type": "Naming", "named": P["einhard"], "first_name": "Einhardus", "places": []},
        {"type": "Naming", "named": {"type": "Person", "id": url("person", "bertrada-the-younger"), "create_new": True,
                                     "label": "Bertha, daughter of Charlemagne", "aliases": [], "epithets": [],
                                     "has_type": []},
         "first_name": "Berta", "places": []},
        {"type": "Gendering", "gendered": c, "gender": "male", "places": []},
    ])  # fmt: skip

    # Membership (`same_group`, `expected_with`), what is only possible (`possibly_member_of`), a vision (blocked,
    # but allowed by that rule), an illness (what defeats an expectation, `defeated_by`)
    await factoid("army", S["lorsch"], "s.a. 787, 792", [
        member("Grimoald served in the Frankish army as a hostage", exact(787), P["grimoald"], G["franks"]),
        member("Pippin the Hunchback rode with the Frankish army", exact(792), P["pippin-the-hunchback"], G["franks"]),
        {"type": "Illness", "text": "Pippin the Hunchback lay ill with a fever", "date": exact(792),
         "ill": P["pippin-the-hunchback"], "diagnosis": {"value": "febris", "certainty": 3}, "places": []},
        {"type": "Hypothetical", "contents": [
            member("Gerold perhaps fought with the Lombards", exact(788), P["gerold"], G["lombards"])]},
    ])  # fmt: skip
    await factoid("vision", S["visio"], "ch. 11", [
        {"type": "Vision", "contents": [
            member("Wetti saw the emperor among the souls in torment", exact(824), c, G["damned"])]},
    ])  # fmt: skip

    # Lordship (`lord_of`: authority over an order), a presence, a division of the realm with shares that add to 100
    # (sliders), a grant before witnesses, a confirmation, the makings of things
    await factoid("lordship", S["arf"], "s.a. 757, 787", [
        {"type": "Commendation", "text": "Tassilo commended himself to Pippin by the hands",
         "date": exact(757), "vassal": P["tassilo-iii"], "lord": P["pippin-iii"], "places": []},
        {"type": "Commendation", "text": "Wido commended himself to the emperor",
         "date": exact(799), "vassal": P["wido-of-brittany"], "lord": c, "places": []},
        {"type": "PresenceAt", "text": "The pope was at Paderborn", "date": exact(799, 7),
         "present": leo, "at": PL["paderborn"], "places": [PL["paderborn"]]},
    ])  # fmt: skip
    await factoid("divisio", S["divisio"], "c. 1-4", [
        {"type": "Partition", "text": "The emperor divided his realms among his three sons",
         "date": exact(806, 2, 6), "divided_by": c,
         "heirs": [{**P["charles-the-younger"], "edge_properties": {"percent": 40}},
                   {**P["pippin-of-italy"], "edge_properties": {"percent": 30}},
                   {**P["louis-the-pious"], "edge_properties": {"percent": 30}}],
         "places": [PL["aachen"]]},
    ])  # fmt: skip
    await factoid("grant", S["fulda-charter"], "lines 1-20", [
        {"type": "Grant", "text": "The king gave the villa of Hammelburg to the monastery of Fulda",
         "date": exact(777, 1, 7), "item": "the villa of Hammelburg", "quantity": "1",
         "given_by": c, "given_to": G["monks-saint-denis"], "places": [PL["fulda"]],
         "witnesses": [{"type": "Witness", "signum": True, "target": [P["hildebald"]]},
                       {"type": "Witness", "signum": True, "target": [P["fardulf"]], "witnessed_at": PL["aachen"]},
                       {"type": "Witness", "target": [P["alcuin"]]}]},
    ])  # fmt: skip
    await factoid("confirmation", S["arf"], "s.a. 814", [
        {"type": "Confirmation", "text": "Louis confirmed his grandfather's grant to Saint-Denis",
         "date": exact(814, 4), "confirmed_by": P["louis-the-pious"], "places": [],
         "thing_confirmed": {"type": "Confirmed", "contents": [
             {"type": "Grant", "text": "Pippin III granted land to the monks of Saint-Denis", "date": exact(768),
              "item": "land", "quantity": "1", "given_by": P["pippin-iii"], "given_to": G["monks-saint-denis"],
              "places": [PL["saint-denis"]], "witnesses": []}]}},
    ])  # fmt: skip
    await factoid("makings", S["lorsch"], "s.a. 799", [
        {"type": "CreationOfPhysicalObject", "text": "The reliquary was made for the chapel", "date": exact(799),
         "created_by": P["angilbert"], "object_created": X["reliquary"], "places": [PL["aachen"]]},
        {"type": "CreationOfPainting", "text": "A painter made the king's likeness on the palace wall",
         "date": edtf("080X"), "created_by": P["einhard"], "painting_created": X["portrait"],
         "places": [PL["aachen"]]},
    ])  # fmt: skip

    # Who: an identification by a person, with likelihoods (sliders), keeping the source's word or not; one of
    # several, not known which (`OneOf`); and what a person and a group are both (`Agent`)
    await factoid("wido-silver", S["arf"], "s.a. 802", [
        order("The emperor ordered the pope to give silver to Wido", exact(802, 3), c, leo,
              transfer("Silver was to be given to Wido for his service", exact(802, 3), "silver, in talents", "1",
                       {"type": "IdentificationFromText", "text": "Wido",
                        "target": [weighted((P["wido-of-spoleto"], 70), (P["wido-of-brittany"], 30))]}),
              places=[PL["paderborn"]]),
        order("He commanded that no arms be sold beyond the border", exact(802, 10),
              {"type": "Identification", "target": [weighted((c, 90), (leo, 10))]}, G["franks"],
              transfer("Arms were sold to the Saxons across the border", exact(802, 10), "swords", "40",
                       G["saxons"]),
              space="NegativeSubjunctive"),
        transfer("A reward went to one of the two counts, the annals do not say which", exact(802), "a sword", "1",
                 {"type": "OneOf", "mention": "N.", "alternatives": [P["gerold"], P["eric"]]}, given_by=c),
    ])  # fmt: skip
    # (a chain of orders, each passed on: the `given_by` and `ordered_by` of what is ordered come from the order's
    # `ordered_to`, `FieldBinding`)
    await factoid("order-chain", S["arf"], "s.a. 803", [
        order("The emperor ordered the count to have silver sent to the pope", exact(803, 1), c,
              {"type": "Identification", "target": [weighted((P["gerold"], 60), (P["eric"], 40))]},
              {"type": "Order", "text": "The count told his messenger to have the silver carried to Rome",
               "date": exact(803, 2), "ordered_to": P["ansgar"], "places": [],
               "thing_ordered": {"type": "PositiveSubjunctive", "contents": [
                   transfer("Ansgar's deputy was to bring the silver to Pope Leo", exact(803, 4),
                            "silver, in talents", "2", leo)]}}),
    ])  # fmt: skip
    # (a factoid whose source and person are made in the same write, by their URLs: `create_inline`)
    await factoid(
        "inline",
        {"type": "Source", "id": url("source", "annales-sancti-amandi"), "create_new": True,
         "label": "Annales Sancti Amandi", "kind": "annals"},
        "s.a. 772",
        [transfer("Abbot Sturmi gave a book to the king", exact(772), "a book", "1", c,
                  given_by={"type": "Person", "id": url("person", "sturmi"), "create_new": True,
                            "label": "Sturmi of Fulda", "aliases": [], "epithets": [], "has_type": []})],
    )  # fmt: skip
    S["sancti-amandi"] = {"type": "Source", "id": url("source", "annales-sancti-amandi")}
    print(f"Events: {len(F)} factoids so far")


def nested_orders_statements(c: dict, pippin: dict, eric: dict, ansgar: dict, grimoald: dict) -> list[dict]:
    """An order passed down four hands, each inside the one before: the emperor to his son, the son to the margrave,
    the margrave to his envoy, the envoy to the duke, who is to pay tribute. Below the first, nobody says who gives an
    order or who pays: each is bound from the `ordered_to` of the order it is inside (`FieldBinding`), so the form
    fills it in. Beside the first, a prohibition of Pippin's to the same margrave (`NegativeSubjunctive`)"""
    pay = transfer("Grimoald was to pay a tribute of seven thousand solidi to the emperor", exact(801, 9),
                   "solidi", "7000", c)  # fmt: skip
    to_the_duke = {
        "type": "Order", "text": "The envoy was to tell Grimoald to pay the tribute at once", "date": exact(801, 8),
        "ordered_to": grimoald, "places": [], "thing_ordered": {"type": "PositiveSubjunctive", "contents": [pay]},
    }  # fmt: skip
    to_the_envoy = {
        "type": "Order", "text": "Eric sent Ansgar to Benevento with the emperor's demand", "date": exact(801, 7),
        "ordered_to": ansgar, "places": [],
        "thing_ordered": {"type": "PositiveSubjunctive", "contents": [to_the_duke]},
    }  # fmt: skip
    to_the_margrave = {
        "type": "Order", "text": "Pippin charged Eric of Friuli with bringing the duke to obedience",
        "date": exact(801, 6), "ordered_to": eric, "places": [],
        "thing_ordered": {"type": "PositiveSubjunctive", "contents": [to_the_envoy]},
    }  # fmt: skip
    return [
        order("The emperor commanded his son Pippin to see that Grimoald paid what he owed", exact(801, 5), c,
              pippin, to_the_margrave),
        order("Pippin forbade Eric to march before the envoy returned", exact(801, 6), pippin, eric,
              activity("The army of Friuli was to march into Benevento", exact(801, 7), eric, kind="journey"),
              space="NegativeSubjunctive"),
    ]  # fmt: skip


async def nested_orders() -> None:
    """A series of nested orders (`Order` inside `Order`, four deep): the factoid "s.a. 801, Benevento"; open any of
    the orders to see the chain, and the form to see who gives each order filled in from the one above"""
    await factoid("nested-orders", S["arf"], "s.a. 801 (Benevento)", nested_orders_statements(
        P["charlemagne"], P["pippin-of-italy"], P["eric"], P["ansgar"], P["grimoald"]))  # fmt: skip


def many_orders_statements() -> list[dict]:
    """Fifty orders, each two deep and then the thing: A orders B to order C to do something (a payment, a journey,
    a meeting...). The middle order's giver and the payer of a payment are bound (`FieldBinding`); an activity's doer
    is given. Most are commands; every seventh middle order is a prohibition, every ninth a permission"""
    tops = ["charlemagne", "louis-the-pious", "pippin-of-italy", "leo-iii"]
    middles = ["eric", "gerold", "arn", "hildebald", "angilbert", "wido-of-brittany", "lambert", "alcuin"]
    doers = ["ansgar", "frodoald", "fardulf", "ratgar", "wetti", "theodulf", "einhard", "grimoald"]
    places = ["aachen", "rome", "pavia", "nantes", "frankfurt", "paderborn", "capua", "tours", "orleans", "reims"]
    items = [("silver, in talents", "2"), ("solidi", "300"), ("horses", "12"), ("a book", "1"), ("swords", "20"),
             ("wax, in pounds", "50"), ("wine, in measures", "30")]  # fmt: skip
    kinds = ["journey", "meeting", "ceremony", "correspondence", "battle"]
    spaces = ["PositiveSubjunctive", "NegativeSubjunctive", "Permitted"]
    label = NAMES
    made = []
    for n in range(50):
        top, middle, doer = tops[n % 4], middles[n % 8], doers[(n * 3) % 8]
        place = places[n % 10]
        year, month = 790 + n // 4, n % 12 + 1
        inner_space = spaces[1] if n % 7 == 6 else spaces[2] if n % 9 == 8 else spaces[0]
        if n % 2 == 0:
            item, quantity = items[n % 7]
            recipient = top if n % 4 == 0 else middle
            thing = transfer(f"{label[doer]} was to give {quantity} × {item} to {label[recipient]}",
                             exact(year, month), item, quantity, P[recipient], places=[PL[place]])  # fmt: skip
        else:
            kind = kinds[n % 5]
            thing = activity(f"{label[doer]}: a {kind} at {place.capitalize()}", exact(year, month), P[doer],
                             places=[PL[place]], kind=kind)  # fmt: skip
        verb = {"PositiveSubjunctive": "to tell", "NegativeSubjunctive": "to forbid", "Permitted": "to allow"}
        inner = {
            "type": "Order", "text": f"{label[middle]} was {verb[inner_space]} {label[doer]}", "date": exact(year, month),
            "ordered_to": P[doer], "places": [], "thing_ordered": {"type": inner_space, "contents": [thing]},
        }  # fmt: skip
        made.append(order(f"Order {n + 1}: {label[top]} commanded {label[middle]}", exact(year, month), P[top],
                          P[middle], inner))  # fmt: skip
    return made


async def many_orders() -> None:
    """A factoid of fifty statements, each an order two deep and then the thing ordered"""
    await factoid("many-orders", S["lorsch"], "s.a. 790-802 (fifty orders)", many_orders_statements())


async def comparisons() -> None:
    """Statements of several sources about the same events, for comparison (`pangloss-compare`): the section
    "Compared" of a statement's page, "Carried out?" on what was ordered, and the page of two side by side.
    Agree, disagree (on the place), two events (another day), a contradiction, support ("might have"); orders carried
    out, carried out otherwise (late), done by another, not carried out; a prohibition breached and one complied
    with; a permission used; one making with two makers (once per); one person with two genders (a value)"""
    c, leo = P["charlemagne"], P["leo-iii"]
    pontificalis, lorsch, arf = S["liber-pontificalis"], S["lorsch"], S["arf"]
    await factoid("lp-coronation", pontificalis, "Life of Leo III, ch. 23", [
        activity("The venerable pope crowned him with his own hands with a most precious crown", exact(800, 12, 25),
                 leo, [in_role(c)], [PL["st-peters"]], kind="ceremony"),
    ])  # fmt: skip
    await factoid("lp-paderborn", pontificalis, "Life of Leo III, ch. 19", [
        activity("The pope came to the king at Paderborn and was received with honour", exact(799, 7), leo,
                 [in_role(c, "leader")], [PL["paderborn"]]),
    ])  # fmt: skip
    await factoid("al-coronation", lorsch, "s.a. 801", [
        activity("In the Lateran the pope set the crown on the king's head", exact(800, 12, 25), leo, [in_role(c)],
                 [PL["lateran"]], kind="ceremony"),
        activity("The king came to St Peter's knowing that the pope would crown him", exact(800, 12, 25), c,
                 [in_role(leo, "leader")], [PL["st-peters"]], kind="ceremony", certainty=3),
        activity("On the feast of St Stephen the pope crowned the king", exact(800, 12, 26), leo, [in_role(c)],
                 [PL["st-peters"]], kind="ceremony"),
    ])  # fmt: skip
    await factoid("orders", arf, "s.a. 796-801", [
        order("The king sent Angilbert to carry a great part of the Avar treasure to the pope", exact(796), c,
              P["angilbert"], transfer("A part of the treasure of the Avars was to go to Rome", exact(796),
                                       "treasure of the Avars", "1", leo, places=[PL["rome"]])),
        order("The king ordered Arn to see the pope home with horses in October", exact(799, 9), c, P["arn"],
              transfer("Horses for the pope's journey home", exact(799, 10), "horses", "20", leo)),
        order("The king ordered the duke of Benevento to pay his tribute", exact(800, 4), c, P["grimoald"],
              transfer("The tribute owed by Benevento", exact(800), "gold solidi", "7000", c)),
        order("The king forbade the duke to send gifts to the empress", exact(801, 3), c, P["grimoald"],
              transfer("Gifts for the empress at Constantinople", exact(801), "gifts", "1", P["irene"]),
              space="NegativeSubjunctive"),
        order("The king forbade his son to send help to the duke", exact(801, 3), c, P["pippin-of-italy"],
              transfer("Troops for the duke of Benevento", exact(801), "troops", "100", P["grimoald"]),
              space="NegativeSubjunctive"),
        order("The king allowed Angilbert to give relics to his abbey", exact(800, 5), c, P["angilbert"],
              transfer("Relics for Saint-Riquier", exact(800), "relics", "3", G["monks-saint-denis"]),
              space="Permitted"),
        order("The emperor ordered Wido to give horses to Grimoald", exact(799, 4), c, P["wido-of-brittany"],
              transfer("Horses for Grimoald", exact(799, 6), "horses", "12", P["grimoald"])),
    ])  # fmt: skip
    await factoid("lp-gifts", pontificalis, "Life of Leo III, ch. 20", [
        transfer("Angilbert brought the pope the treasure the king had sent", exact(796, 6), "treasure of the Avars",
                 "1", leo, given_by=P["angilbert"], places=[PL["rome"]]),
        transfer("Arn gave the pope horses when he came to Rome", exact(799, 11, 29), "horses", "20", leo,
                 given_by=P["arn"], places=[PL["rome"]]),
        transfer("Angilbert gave the relics to his monks", exact(800, 9), "relics", "3", G["monks-saint-denis"],
                 given_by=P["angilbert"]),
    ])  # fmt: skip
    await factoid("al-orders", lorsch, "s.a. 799-801", [
        transfer("Hildebald gave the pope horses", exact(799, 10), "horses", "12", leo, given_by=P["hildebald"]),
        negative(transfer("The duke paid no tribute that year", exact(800), "gold solidi", "7000", c,
                          given_by=P["grimoald"])),
        transfer("The duke sent gifts to Constantinople", exact(801, 8), "gifts", "1", P["irene"],
                 given_by=P["grimoald"]),
        negative(transfer("Pippin sent the duke no help", exact(801), "troops", "100", P["grimoald"],
                          given_by=P["pippin-of-italy"])),
        negative(transfer("Wido gave Grimoald no horses", exact(799, 6), "horses", "12", P["grimoald"],
                          given_by=P["wido-of-brittany"])),
    ])  # fmt: skip

    def made(text, by) -> dict:
        return {"type": "CreationOfArtwork", "text": text, "date": exact(798), "created_by": by,
                "artwork_created": X["mosaic"], "places": [PL["lateran"]]}  # fmt: skip

    await factoid("lp-mosaic", pontificalis, "Life of Leo III, ch. 39", [made("Leo had the triclinium adorned", leo)])
    await factoid("al-mosaic", lorsch, "s.a. 798", [made("The king had the triclinium mosaic made", c)])

    def gendering(text, gender) -> dict:
        return {"type": "Gendering", "text": text, "gendered": P["irene"], "gender": gender, "places": []}

    await factoid("al-irene", lorsch, "s.a. 801, Irene", [gendering("The Greeks were ruled by a woman", "female")])
    await factoid("lp-irene", pontificalis, "Life of Leo III, ch. 21", [gendering("Irene, the emperor of the Greeks", "male")])  # fmt: skip

    # A membership said and denied (a contradiction; "said not member of"), a death and a presence denied after it
    # (impossible), an army at Capua and a member denied there (expected: `expected_with`), an illness that excuses
    await factoid("lp-grimoald", pontificalis, "Life of Hadrian I, ch. 88", [
        negative(member("Grimoald was never with the Frankish army", exact(787), P["grimoald"], G["franks"])),
    ])  # fmt: skip
    await factoid("al-hadrian", lorsch, "s.a. 801, the coronation", [
        negative(activity("Pope Hadrian was not among those at the coronation", exact(800, 12, 25), leo,
                          [in_role(P["hadrian-i"])], [PL["st-peters"]], kind="ceremony")),
    ])  # fmt: skip
    await factoid("capua", arf, "s.a. 787", [
        activity("The army came to Capua", exact(787), G["franks"], places=[PL["capua"]], kind="battle"),
    ])  # fmt: skip
    await factoid("lp-capua", pontificalis, "Life of Hadrian I, ch. 89", [
        negative(activity("Grimoald was not with the Franks at Capua", exact(787), G["franks"],
                          [in_role(P["grimoald"])], [PL["capua"]], kind="battle")),
    ])  # fmt: skip
    await factoid("al-hunchback", lorsch, "s.a. 792", [
        negative(activity("Pippin the Hunchback did not ride out with the army", exact(792), G["franks"],
                          [in_role(P["pippin-the-hunchback"])], kind="battle")),
    ])  # fmt: skip
    # (what cannot have been: before a birth, during a childhood, of a figure of legend)
    await factoid("impossible", S["metz"], "s.a. 770, 785", [
        negative(activity("Louis was not at the assembly of 770", exact(770), P["louis-the-pious"],
                          places=[PL["aachen"]])),
        negative({"type": "Commendation", "text": "Louis did not commend himself to his brother",
                  "date": exact(785), "vassal": P["louis-the-pious"], "lord": P["pippin-of-italy"], "places": []}),
        negative(activity("Ganelon did not ride with the emperor to Roncevaux", exact(778, 8, 15), P["ganelon"],
                          kind="battle")),
    ])  # fmt: skip
    print("Comparisons written")


# (a fit of "one event or two" has 12 features, and needs at least 14 judgements: 20, half each way)
ASSEMBLIES = 20


async def judgements() -> None:
    """Judgements of pairs (`StatementJudgement`, made on the page of two side by side): two sources that tell of
    Charlemagne's journeys year by year, each pair judged one event (`agree`) or two (`two_events`), so that
    `pangloss compare learn` has more than `COMPARE_LEARN_FROM` (10), and enough to fit, of "one event or two" and puts a fit in use
    (`pangloss compare status`); and judgements of what came of orders. One pair is judged twice: the reviewer's
    "two events", then the demo user's "agree" (a change of mind: the newest decides)"""
    c = P["charlemagne"]
    places = [PL["aachen"], PL["paderborn"], PL["frankfurt"], PL["pavia"], PL["rome"], PL["nantes"]]
    metz, moissac = [], []
    for n in range(ASSEMBLIES):
        year = 790 + n
        where = places[n % len(places)]
        metz.append(activity(f"The king held his assembly of the year {year}", exact(year, 5, 1 + n), c,
                             places=[where], kind="meeting"))  # fmt: skip
        # (the second source has the same assembly, a few days apart, for the first half; another assembly, months
        # later, for the second)
        if n < ASSEMBLIES // 2:
            when = exact(year, 5, 3 + n)
        else:
            when = exact(year, 10, 1 + n)
        moissac.append(activity(f"The emperor met his great men in {year}", when, c, places=[where], kind="meeting"))
    await factoid("metz-assemblies", S["metz"], "s.a. 790-809", metz)
    await factoid("moissac-assemblies", S["moissac"], "s.a. 790-809", moissac)
    for n in range(ASSEMBLIES):
        first = cite("metz-assemblies", metz[n]["text"])
        second = cite("moissac-assemblies", moissac[n]["text"])
        await models.StatementJudgement.Create(
            label=f"Assemblies of {790 + n}",
            statement=first,
            other=second,
            verdict="agree" if n < ASSEMBLIES // 2 else "two_events",
            note="The same assembly, told by both" if n < ASSEMBLIES // 2 else "A spring assembly and an autumn one",
        ).save()
    # (the coronation in the Lateran: the reviewer first said two events, then the demo user that they disagree)
    crowned = cite("coronation", "On Christmas Day, Leo placed a crown on Charlemagne's head")
    lateran = cite("al-coronation", "In the Lateran the pope set the crown on the king's head")
    with as_user(REVIEWER):
        await models.StatementJudgement.Create(
            label="Coronation in the Lateran: another one?", statement=crowned, other=lateran,
            verdict="two_events", note="Perhaps a second ceremony",
        ).save()  # fmt: skip
    await models.StatementJudgement.Create(
        label="Disagrees: the coronation at St Peter's and in the Lateran", statement=crowned, other=lateran,
        verdict="disagree", fields=["places"], note="Only the Lorsch annals have the Lateran; the rest have St Peter's",
    ).save()  # fmt: skip
    # (what came of orders: carried out, otherwise, not, permission used, and "done, not carried out": done by
    # another than the one ordered)
    for ordered, done, verdict in (
        (("orders", "A part of the treasure of the Avars was to go to Rome"),
         ("lp-gifts", "Angilbert brought the pope the treasure the king had sent"), "carried_out"),
        (("orders", "Horses for the pope's journey home"),
         ("lp-gifts", "Arn gave the pope horses when he came to Rome"), "carried_out_otherwise"),
        (("orders", "Horses for the pope's journey home"), ("al-orders", "Hildebald gave the pope horses"),
         "done_not_carried_out"),
        (("orders", "The tribute owed by Benevento"), ("al-orders", "The duke paid no tribute that year"),
         "not_carried_out"),
        (("orders", "Relics for Saint-Riquier"), ("lp-gifts", "Angilbert gave the relics to his monks"),
         "permission_used"),
        (("orders", "Gifts for the empress at Constantinople"), ("al-orders", "The duke sent gifts to Constantinople"),
         "breach"),
    ):  # fmt: skip
        await models.StatementJudgement.Create(
            label=f"{verdict.replace('_', ' ').capitalize()}: {ordered[1]}",
            statement=cite(*ordered), other=cite(*done), verdict=verdict,
        ).save()  # fmt: skip
    print(f"Judgements: {ASSEMBLIES} of assemblies, a change of mind, 6 of orders")


async def identity() -> None:
    """Identity (`pangloss-library`): a source says two people are one (`SameEntity`), not one (in a `Negative`), or
    perhaps one (in a `Hypothetical`); a cluster of three (A = B by a `SamePerson` that cites its evidence, B = C by a
    `SameEntity`: a person's page lists them, `$same_as` finds them); a duplicate merged into Charlemagne (its label
    goes into his aliases, `MergeRules`), and one merged into Alcuin and the merge undone (`/merges`). The near
    duplicate (Guido of Spoleto, never merged) has a statement that mirrors Wido's: comparison's near pairs"""
    c = P["charlemagne"]
    karolus = await person("karolus-rex", "Karolus, king of the Franks")
    carolus = await person("carolus-imperator", "Carolus imperator")
    await factoid("karolus-paderborn", S["arf"], "s.a. 799", [
        activity("The king received the pope at Paderborn with great honour", exact(799, 7), karolus,
                 [in_role(P["leo-iii"])], [PL["paderborn"]], certainty=4),
    ])  # fmt: skip
    await factoid("karolus-is-charlemagne", S["vita-karoli"], "ch. 6", [
        {"type": "SamePerson", "people": [c, karolus],
         "argument": "The king who met Leo at Paderborn in 799 is the king the pope crowned the next year",
         "evidence": [cite("karolus-paderborn", "The king received the pope at Paderborn with great honour"),
                      cite("coronation", "It was said the crown might have been given at Paderborn")]},
    ])  # fmt: skip
    await factoid("same-entities", S["moissac"], "s.a. 801, 802", [
        {"type": "SameEntity", "label": "Karolus is Carolus imperator", "target": [karolus, carolus],
         "argument": "The chronicle calls the king emperor from 801 on"},
        negative({"type": "SameEntity", "label": "The two Widos are not one", "target": [P["wido-of-spoleto"],
                  P["wido-of-brittany"]], "argument": "One was in Italy, the other in Brittany, in the same year"}),
        {"type": "Hypothetical", "contents": [
            {"type": "SameEntity", "label": "Perhaps Gerold is Eric", "target": [P["gerold"], P["eric"]],
             "argument": "Both are called 'the count' in letters of the same year"}]},
    ])  # fmt: skip

    # (a merge kept, and one undone)
    duplicate = await person("charles-duplicate", "Carolus Magnus", fixed=False)
    await models.Person.merge(absorb=duplicate["id"], into=c["id"])
    alchuine = await person("alchuine", "Alchuine", fixed=False)
    await factoid("alchuine", S["alcuin-letter"], "salutation", [
        {"type": "Naming", "named": alchuine, "first_name": "Alchuine", "places": []},
    ])  # fmt: skip
    undone = await models.Person.merge(absorb=alchuine["id"], into=P["alcuin"]["id"])
    await models.Person.unmerge(undone.merge.id)

    # (the near duplicate: what one source says of Wido, another says of "Guido", and neither names both)
    await factoid("wido-pavia", S["arf"], "s.a. 799, Pavia", [
        activity("Wido met the king's son at Pavia", exact(799, 3), P["wido-of-spoleto"],
                 [in_role(P["pippin-of-italy"])], [PL["pavia"]]),
    ])  # fmt: skip
    await factoid("guido-pavia", S["fuldenses"], "s.a. 799", [
        activity("Guido came to Pippin at Pavia", exact(799, 3), P["guido-of-spoleto"],
                 [in_role(P["pippin-of-italy"])], [PL["pavia"]]),
    ])  # fmt: skip
    print("Identity: claims, a cluster of three, a merge kept and one undone, a near duplicate")


async def citations() -> None:
    """An `Inference` that cites statements of other factoids as its evidence (`Cites[Statement]`); one of them is
    then changed, acknowledged (`acknowledging("changes")`): the citation shows "changed since cited". (Deleting a
    cited statement's factoid is refused unless an admin says "removals")"""
    from pangloss_models.citations import acknowledging

    await factoid("inference", S["vita-karoli"], "ch. 28, commentary", [
        {"type": "Inference", "label": "Charlemagne meant to be crowned",
         "text": "Charlemagne meant to be crowned, whatever Einhard says",
         "date": exact(800, 12), "involves": [P["charlemagne"]], "places": [],
         "evidence": [cite("al-coronation", "The king came to St Peter's knowing that the pope would crown him"),
                      cite("coronation", "Charlemagne was crowned emperor of the Romans by the pope")]},
    ])  # fmt: skip
    # (the Lorsch annals' statement is corrected: its date said more exactly)
    def corrected(data: dict) -> None:
        for statement in data["statements"]:
            if statement.get("text") == "The king came to St Peter's knowing that the pope would crown him":
                statement["text"] = (
                    "The king came to St Peter's on Christmas morning, knowing that the pope would crown him"
                )

    with acknowledging("changes"):
        await updated_factoid("al-coronation", corrected)
    print("Citations: an inference, and a cited statement changed since")


async def descriptions() -> None:
    """Someone described and not named (`MatchesCriteria`, `pangloss-criteria`): its candidates are worked out by
    the worker (`pangloss criteria rebuild`). "Whoever held the Breton March" by `$incoming`, a shared `Description`
    cited by two mentions, two places of one factoid that are the same one (`same_one`), and "the pope" who is
    resolved ("This is...") once the candidates are there (`after_derived`). (`$document` and `$derived` in stored
    criteria are refused by `pangloss-criteria`: not built yet)"""
    from pangloss_criteria.models import Description

    def holder_of(office: dict) -> dict:
        return {"type": "Person", "where": {"$incoming": [
            {"type": "HoldingOffice", "field": "holder", "where": {"office": {"is": str(office["id"])}}}]}}  # fmt: skip

    shared = await Description.Create(label="A count of the Breton March", criteria=holder_of(O["breton-march"])).save()
    X["description"] = ref(shared)
    cited = {"type": "MatchesCriteria", "wording": "the count of the March",
             "description": {"type": "Description", "id": str(shared.id)}}  # fmt: skip
    await factoid("count-of-the-march", S["fuldenses"], "s.a. 800", [
        {"type": "PresenceAt", "text": "The count of the March came to Aachen", "date": exact(800, 3),
         "present": cited, "at": PL["aachen"], "places": [PL["aachen"]]},
        {"type": "Commendation", "text": "The count of the March commended himself again", "date": exact(800, 3),
         "vassal": {**cited, "wording": "the said count"}, "lord": P["charlemagne"], "places": []},
    ])  # fmt: skip
    mark = str(uuid.uuid4())
    abbot = {"type": "MatchesCriteria", "wording": "the abbot of Saint-Denis", "same_one": mark,
             "criteria": holder_of(O["saint-denis"])}  # fmt: skip
    await factoid("abbot", S["moissac"], "s.a. 799", [
        {"type": "PresenceAt", "text": "The abbot of Saint-Denis was at Aachen", "date": exact(799, 12),
         "present": abbot, "at": PL["aachen"], "places": [PL["aachen"]]},
        {"type": "Gendering", "text": "The same abbot, a man", "gendered":
            {"type": "MatchesCriteria", "wording": "the same abbot", "same_one": mark}, "gender": "male",
         "places": []},
    ])  # fmt: skip
    crowner = {"type": "Person", "where": {"$incoming": [{"type": "Coronation", "field": "crowned_by", "where": {}}]}}
    await factoid("the-pope", S["alcuin-letters"], "letter 217", [
        {"type": "PresenceAt", "text": "The pope who crowned the emperor went home to Rome", "date": exact(801),
         "present": {"type": "MatchesCriteria", "wording": "the pope", "criteria": crowner}, "at": PL["rome"],
         "places": [PL["rome"]]},
    ])  # fmt: skip
    print("Descriptions: a shared one cited twice, the same one in two places, one to resolve")


async def reconciling() -> None:
    """Mentions not identified yet (`Unreconciled`, `pangloss-review`: `/review/reconciliations`), several of one
    source (Alcuin's letters: "reconcile together"), in fields that take an identification, in factoids left
    unpublished: the reconcile worker (`reset.sh`: `reconcile suggest`, `reconcile worker --once`) writes its
    suggestions there, as the toolchain. And a factoid written with a toolchain's identifications
    (`save(toolchain=...)`): `/review/identifications`"""

    def mention(label: str) -> dict:
        return {"type": "Unreconciled", "unreconciled_type": "Person", "label": label}

    letters = S["alcuin-letters"]
    # (each mention is named with entities its person is named with elsewhere: the pope and Rome, the monks and Fulda.
    # What a candidate shares with the document lifts its score over `RECONCILE_SUGGEST_ABOVE`, 0.6; the name alone,
    # with no graph of its own for an unpublished mention, gives about 0.57)
    await factoid("unreconciled-1", letters, "letter 145", [
        transfer("Arn of Salzburg gave the pope horses at Rome", exact(798), "horses", "4", P["leo-iii"],
                 given_by=mention("Arn of Salzburg"), places=[PL["rome"]]),
        transfer("Hildebald of Cologne gave the monks a book at Fulda", exact(798), "a book", "1",
                 G["monks-saint-denis"], given_by=mention("Hildebald of Cologne"), places=[PL["fulda"]]),
        # (no one in the database: left by the worker, and named again in the next letter, "reconcile together")
        member("Theodemir rode with the Franks against the Avars", exact(796), mention("Theodemir"), G["franks"]),
    ])  # fmt: skip
    await factoid("unreconciled-2", letters, "letter 156", [
        transfer("Arn of Salzburg was given land by the king at Rome", exact(799), "land", "1",
                 mention("Arn of Salzburg"), given_by=P["charlemagne"], places=[PL["rome"]]),
        transfer("Ganelon took a gift from the Saracens", exact(778), "gold", "1", mention("Ganelon"),
                 given_by=G["lombards"]),
        member("Theodemir served with the Franks", exact(799), mention("Theodemir"), G["franks"]),
    ])  # fmt: skip
    # (a toolchain's suggestions: an `IdentificationByToolchain`, and one that keeps the source's word)
    await factoid("toolchain", letters, "letter 100", [
        transfer("Angilbert brought the treasure to the king", exact(796), "treasure", "1", P["charlemagne"],
                 given_by={"type": "IdentificationByToolchainFromText", "text": "Angilbertus",
                           "target": [weighted((P["angilbert"], 80), (P["alcuin"], 20))]}),
        member("Eric of Friuli led the Franks against the Avars", exact(796), {
            "type": "IdentificationByToolchain", "target": [weighted((P["eric"], 100))]}, G["franks"]),
    ], created_by=USERNAME, toolchain=TOOLCHAIN)  # fmt: skip
    print("Reconciling: five mentions, a toolchain's identifications")


async def feasts() -> None:
    """Feasts (`Feast`, `pangloss-calendar`: the calendar's pages, `/calendar`): a fixed day every year (Christmas),
    one that moves with Easter (Pentecost), the nth weekday of a month, a council that sat once (an exact date and a
    range), a span of one year (Lent 800, a `Period`), and one with no rule attached to a day by hand (`NoRule`).
    `pangloss calendar link` (in `reset.sh`) puts those with a rule on their days"""
    from pangloss_calendar import graph, service
    from pangloss_calendar.days import parse_day

    span = (exact(730), exact(830))
    await models.Feast.Create(label="Christmas", use="Roman", rank="double",
                              when=yearly(*span, month=12, month_day=25)).save()  # fmt: skip
    await models.Feast.Create(label="Pentecost", use="Roman", rank="double", when=yearly(*span, easter_offset=49)).save()  # fmt: skip
    await models.Feast.Create(label="Saint Martin's fair", rank="simple",
                              when=yearly(*span, month=11, weekdays=[0], nth=2)).save()  # fmt: skip
    await models.Feast.Create(label="Council of Frankfurt", when=between(exact(794, 6, 1), exact(794, 6, 30))).save()
    await models.Feast.Create(label="Synod of Aachen", when=exact(809, 11, 1)).save()
    await models.Feast.Create(label="Lent of 800", use="Roman", when=period(exact(800, 2, 26), exact(800, 4, 12))).save()  # fmt: skip
    arrival = await models.Feast.Create(label="The day the Avar treasure came", when={"type": "NoRule"}).save()
    day = parse_day("J0796-06-01")
    await service.attach(arrival.id, graph.Target("day", first=day, last=day))
    print("Feasts: seven, one attached by hand")


async def notes() -> None:
    """Research notes (`ResearchNote`, section "Research"): not claims of a source, not reviewed, left out of the RDF
    export and of similarity. They have no label (`require_label=False`: the class has none)"""
    await models.ResearchNote.Create(
        text="Which Wido? The annals' Wido of 802 may be either man: see the identification",
        about=[P["wido-of-spoleto"], P["wido-of-brittany"]], cites=[source_at(S["arf"], "s.a. 802")],
    ).save()  # fmt: skip
    await models.ResearchNote.Create(
        text="Check Kurze's apparatus for the coronation", about=[S["arf"]], cites=[]
    ).save()
    print("Notes: two, with no label")


async def history() -> None:
    """History (`pangloss-history`: the panel "History" of an item, and `/compare` of two versions): Charlemagne
    and a factoid in several versions, a factoid deleted and given back (undeleted)"""
    for change in (
        lambda data: data["aliases"].append("Karl der Große"),
        lambda data: data["epithets"][1].update(certainty=3),
    ):
        editing = await models.Person.get_for_edit(P["charlemagne"]["id"])
        data = editing.model_dump(mode="json")
        change(data)
        await models.Person.Update(**data).save(expected_version=editing.meta.version)
    for page in ("s.a. 787 (Kurze p. 74)", "s.a. 787 (Kurze p. 74-75)"):
        await updated_factoid("capua", lambda data, page=page: data["source"].update(page=page))
    await models.Factoid.delete(F["louis-crowned"].id)
    await models.Factoid.undelete(F["louis-crowned"].id)
    print("History: versions, a delete and an undelete")


async def review() -> None:
    """Review (`pangloss-review`: `/review`): most factoids published by the reviewer (so readers who are not
    logged in see them, and the graph part of similarity counts them); some left unchecked; two with errors found and
    a comment; one assigned to `reviewer`; comments on a part. Those that wait for the reconcile worker stay
    unpublished, as the worker touches only those"""
    from pangloss_review import ReviewStatus, service

    unchecked = {"unreconciled-1", "unreconciled-2", "toolchain", "the-pope", "guido-pavia", "inference"}
    errors = {"vision", "alchuine"}
    with as_user(REVIEWER):
        for key, saved in F.items():
            if key in unchecked:
                continue
            if key in errors:
                await service.set_status(saved.id, ReviewStatus("errors_found"), REVIEWER,
                                         "The page is wrong: check the edition")  # fmt: skip
            else:
                await service.set_status(saved.id, ReviewStatus("published"), REVIEWER)
    await service.assign(F["inference"].id, REVIEWER, USERNAME, admin=True)
    await service.add_comment(F["inference"].id, USERNAME, "Is this argument strong enough to keep?")
    part = find_part(F["the-pope"].statements, "The pope who crowned the emperor went home to Rome")
    with as_user(REVIEWER):
        await service.add_comment(F["the-pope"].id, REVIEWER, "Which pope? Resolve the description first", part.id)
    print(f"Review: {len(F) - len(unchecked) - len(errors)} published, {len(errors)} with errors, the rest unchecked")


async def after_derived() -> None:
    """What needs the derived facts and the descriptions' candidates first: they are brought up to date here (the
    workers' leases are taken, so a running server's workers wait), derived, then the descriptions, then derived
    again (rules read candidates). Then the expectations (`NegativeExpectation`, "How expected was it?"): one
    judged by two users, one excused by an illness (`exception`), one whose ground failed; written before the facts
    they would show "new evidence". Then "the pope" resolved ("This is..."). Then the count of factoids of each
    source (the admin job `demo_counts`, "store on sources": `Source.factoid_count`)"""
    from pangloss_criteria.access import Reference
    from pangloss_criteria.resolving import resolve
    from pangloss_criteria.worker import run_pending
    from pangloss_derived.worker import run_pending_derivations

    from demo_app.admin import count

    await run_pending_derivations()
    await run_pending()
    await run_pending_derivations()

    denied_member = cite("lp-grimoald", "Grimoald was never with the Frankish army")
    said_member = cite("army", "Grimoald served in the Frankish army as a hostage")
    await models.NegativeExpectation.Create(
        label="Grimoald was expected among the Franks", statement=denied_member, grounds=[said_member],
        how_expected="expected", note="The Lorsch annals have him in the Frankish army as a hostage that year",
    ).save()  # fmt: skip
    with as_user(REVIEWER):
        await models.NegativeExpectation.Create(
            label="Grimoald with the Franks: only likely", statement=denied_member, grounds=[said_member],
            how_expected="likely", note="A hostage need not have ridden with the army",
        ).save()  # fmt: skip
    await models.NegativeExpectation.Create(
        label="Pippin the Hunchback was expected with the army, but ill",
        statement=cite("al-hunchback", "Pippin the Hunchback did not ride out with the army"),
        grounds=[cite("army", "Pippin the Hunchback rode with the Frankish army")],
        how_expected="expected", how_defeated="exception", note="He lay ill with a fever that year",
    ).save()  # fmt: skip
    await models.NegativeExpectation.Create(
        label="The tribute was likely paid, but the duke rebelled",
        statement=cite("al-orders", "The duke paid no tribute that year"),
        grounds=[cite("orders", "The tribute owed by Benevento")],
        how_expected="likely", how_defeated="ground_failed", note="The order stood; the duke's loyalty did not",
    ).save()  # fmt: skip

    pope = find_part(F["the-pope"].statements, "The pope who crowned the emperor went home to Rome")
    # (the entity by its UUID: `Reference` takes no URL)
    leo = await models.Person.get(id=P["leo-iii"]["id"])
    await resolve(pope.present.id, Reference(type="Person", id=leo.id))

    class Context:
        options = {"statuses": "all", "store_on_sources": True}

        def progress(self, *args, **kwargs) -> None:
            pass

    await count(Context())  # ty: ignore[invalid-argument-type]
    print("After derived: four expectations, a description resolved, factoid counts")


# --- Running it -------------------------------------------------------------------------------------------------


async def already_populated() -> bool:
    # (a person with a URL that only this script makes: not anything Zotero could make)
    return await models.Person.get(id=url("person", "charlemagne")) is not None


async def populate() -> None:
    await people_groups_places()
    await sources_and_objects()
    await offices()
    await events()
    await nested_orders()
    await many_orders()
    await comparisons()
    await judgements()
    await identity()
    await citations()
    await descriptions()
    await reconciling()
    await feasts()
    await notes()
    await history()
    await review()
    await after_derived()


async def main() -> None:
    project = load_project()
    if project.settings is None:
        sys.exit(project.settings_error)
    backend = project.require_database()
    project.import_models()
    initialise()

    # (what is written is recorded as written by this user, but where a section says otherwise)
    current_request_username.set(USERNAME)

    await backend.connect()
    try:
        if "--vectors-pending" in sys.argv:
            # (`reset.sh`, after `pangloss vectors rebuild`: the vectors of what was written, as the server's worker
            # would make them, so that the reconcile worker, which waits for them, can suggest)
            from pangloss_vectors.worker import run_pending

            print(f"Vectors brought up to date: {await run_pending()} items")
            return
        if await already_populated():
            sys.exit("The database already has the demo data: nothing written")
        await populate()
    finally:
        await backend.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
