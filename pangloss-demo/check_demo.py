"""Check that the demo database shows every feature: one row for each row of the table "Every feature, and where to
see it" of `implementation_docs/demo-setup.md`, each asking the models (or the package that shows it) for the data
that shows it, and printing ✓ or ✗ with what it found. Exits with 1 if any row is ✗.

    ../.venv/bin/python check_demo.py      # from pangloss-demo/, after reset.sh

It reads as an admin would (unpublished data too) and writes nothing.
"""

import asyncio
import sqlite3
import sys
from collections import Counter, defaultdict
from collections.abc import Awaitable, Callable
from typing import Any

from demo_app import models
from pangloss_cli import load_project
from pangloss_models import initialise
from pydantic import AnyHttpUrl

BASE = "https://example.org/demo"
ROWS: list[tuple[str, bool, str]] = []

# What the factoids hold, read once: each node by its type, with the types of the wrappers it is in
NODES: dict[str, list[tuple[Any, tuple[str, ...]]]] = defaultdict(list)
FACTOIDS: list[Any] = []
DATES: Counter = Counter()


def url(kind: str, name: str) -> AnyHttpUrl:
    return AnyHttpUrl(f"{BASE}/{kind}/{name}")


def row(feature: str, ok: bool, found: str) -> None:
    ROWS.append((feature, bool(ok), found))
    print(f"{'✓' if ok else '✗'} {feature}: {found}", flush=True)


async def check(feature: str, test: Callable[[], Awaitable[tuple[bool, str]]]) -> None:
    try:
        ok, found = await test()
    except Exception as error:  # (a row that cannot be asked is a ✗, with why)
        ok, found = False, f"{type(error).__name__}: {error}"
    row(feature, ok, found)


DATE_TYPES = {"ExactDate", "DateRange", "EDTFDate", "OngoingDate", "UnknownDate", "Period", "Recurrence", "NoRule"}
WRAPPERS = {"Negative", "Hypothetical", "Known", "Vision", "PositiveSubjunctive", "NegativeSubjunctive", "Permitted",
            "Confirmed"}  # fmt: skip


def base_name(type_name: str) -> str:
    return type_name.split("[")[0]


def walk(value: Any, wrappers: tuple[str, ...] = ()) -> None:
    if isinstance(value, list):
        for item in value:
            walk(item, wrappers)
        return
    if not hasattr(type(value), "model_fields"):
        return
    kind = getattr(value, "type", None)
    if isinstance(kind, str):
        name = base_name(kind)
        if name in DATE_TYPES:
            DATES[name] += 1
        NODES[name].append((value, wrappers))
        if name in WRAPPERS:
            wrappers = (*wrappers, name)
    for field in type(value).model_fields:
        if field != "meta":
            walk(getattr(value, field), wrappers)


async def every(model) -> list[Any]:
    """Every item of a class, read whole"""
    found, page = [], 1
    while True:
        # (the newest first, by id: a cheap order, and one that does not move while the labels change)
        listed = await model.list(page_number=page, page_size=100, order="newest")
        for item in listed.results:
            read = await model.get(item.id)
            if read is not None:
                found.append(read)
        if not listed.next_page:
            return found
        page = listed.next_page


def with_text(text: str) -> Any:
    for nodes in NODES.values():
        for node, _ in nodes:
            if getattr(node, "text", None) == text:
                return node
    raise LookupError(f"no statement {text!r}")


def count(name: str, where: Callable[[Any, tuple[str, ...]], bool] = lambda n, w: True) -> int:
    return sum(1 for node, wrappers in NODES.get(name, []) if where(node, wrappers))


async def cypher(query: str, **parameters) -> list[dict]:
    from pangloss_core import backend

    database = backend.current().database()

    @database.read_transaction
    async def read(tx):
        return [record.data() async for record in await tx.run(query, **parameters)]

    return await read()


async def person(name: str):
    return await models.Person.get(id=url("person", name))


# --- The rows ---------------------------------------------------------------------------------------------------


async def core() -> None:
    from pangloss_models import Document, Entity, ModelRegistry, NonHeritableTrait, Trait

    # Every class of the demo's models has at least one item (heads by a list, nested ones in the factoids)
    missing = []
    seen = set(NODES)
    for name, model in sorted(ModelRegistry._model_dict.items()):
        if getattr(model, "__module__", "") != "demo_app.models" or not name.isidentifier():
            continue
        if not isinstance(model, type) or getattr(getattr(model, "_meta", None), "abstract", False):
            continue
        # (a trait is a mixin: its classes have the items)
        if issubclass(model, (Trait, NonHeritableTrait)) and not issubclass(model, (Document, Entity)):
            continue
        if name in seen:
            continue
        if issubclass(model, (Document, Entity)) and hasattr(model, "list"):
            listed = await model.list(page_size=1)
            if listed.count:
                continue
        missing.append(name)
    # (edge models, annotated values and the embedded seal are in other rows)
    missing = [m for m in missing if m not in {"Certainty", "Share", "WithCertainty", "Seal"}]
    row("Every class of the models has an item", not missing, "missing: " + ", ".join(missing) if missing else
        f"{len(seen)} kinds of node in the factoids, and every head class listed")  # fmt: skip

    async def arf():
        source = await models.Source.get(id=url("source", "arf"))
        fields = ["kind", "siglum", "author", "written", "catalogued", "edition_price", "folios", "digitised",
                  "edition_url", "editor_email", "shelfmarks", "incipit", "held_at", "editorial_note",
                  "factoid_count"]  # fmt: skip
        empty = [f for f in fields if getattr(source, f, None) in (None, [], "")]
        return not empty, f"empty: {empty}" if empty else f"all {len(fields)} filled; factoids {source.factoid_count}"

    await check("A Source with every literal filled (and the computed count)", arf)

    async def seal():
        source = await models.Source.get(id=url("source", "fulda-charter"))
        return source.seal is not None and source.seal.material == "wax", f"seal {source.seal}"

    await check("The project's Embedded (`Seal`) on a charter", seal)

    async def forged():
        rows = await cypher("MATCH (s:Source {siglum: 'FORGED.1'}) RETURN s.deleted AS deleted")
        return bool(rows) and rows[0]["deleted"] is True, f"{rows}"

    await check("A withdrawn source deleted (`Protection(delete_only_if=)`)", forged)

    async def epithets():
        charlemagne = await person("charlemagne")
        return len(charlemagne.epithets) >= 2 and charlemagne.has_type, (
            f"epithets {[e.value for e in charlemagne.epithets]}, types {len(charlemagne.has_type)}"
        )

    await check("Annotated values in a list, types assigned (`epithets`, `has_type`)", epithets)

    async def dedicated():
        rows = await cypher("MATCH (n:Dedicated) WHERE NOT coalesce(n.deleted, false) RETURN n.type AS type")
        types = {r["type"] for r in rows}
        return {"Monastery", "MonasticCommunity"} <= types, f"{sorted(types)}"

    await check("A plain trait as a label (`Dedicated`)", dedicated)

    async def unreferenced():
        rows = await cypher(
            "MATCH (p:Place) WHERE p.label IN ['Tours', 'Reims'] AND NOT EXISTS { (p)<-[r]-(x) WHERE NOT "
            "coalesce(r.reverse, false) AND NOT x:PGCreation } RETURN p.label AS label"
        )
        return len(rows) == 2, f"{[r['label'] for r in rows]} referred to by nothing (`Usage`)"

    await check("Unreferenced entities, for \"Show all\"", unreferenced)

    async def notes():
        found = await every(models.ResearchNote)
        return len(found) >= 2, f"{len(found)} research notes, with no label"

    await check("Documents with no label (`ResearchNote`)", notes)

    row("Spaces of every kind", all(count(s) for s in WRAPPERS),
        ", ".join(f"{s} {count(s)}" for s in sorted(WRAPPERS)))  # fmt: skip
    row("A degree on a space (`Hypothetical.how_likely`)",
        count("Hypothetical", lambda n, w: getattr(n, "how_likely", None) is not None) > 0,
        f"{count('Hypothetical', lambda n, w: getattr(n, 'how_likely', None) is not None)}")  # fmt: skip
    row("Conjunctions (`Causes`, `OneOf`)", count("Causes") and count("OneOf"),
        f"Causes {count('Causes')}, OneOf {count('OneOf')}")  # fmt: skip
    row("Reified relations (`AtPage`, `InRole`, `Witness`)", count("AtPage") and count("InRole") and count("Witness"),
        f"AtPage {count('AtPage')}, InRole {count('InRole')}, Witness {count('Witness')}")  # fmt: skip

    def shares_ok() -> tuple[bool, str]:
        partitions = NODES.get("Partition", [])
        sums = [sum(h.edge_properties.percent for h in node.heirs) for node, _ in partitions]
        return bool(sums) and all(s == 100 for s in sums), f"shares sum to {sums}"

    row("Shares that add up to 100 (`SumsTo`, `Slider`)", *shares_ok())

    async def cited():
        node = with_text("Charlemagne meant to be crowned, whatever Einhard says")
        changed = [c for c in node.evidence if getattr(c, "changed_since_cited", False)]
        return len(changed) == 1, f"{len(node.evidence)} cited, {len(changed)} changed since cited"

    await check("An Inference citing statements, one changed since cited", cited)

    async def fulfils():
        presences = await models.PresenceAt.list(page_size=50)
        coronations = [r for r in presences.results if r.type == "Coronation"]
        return bool(coronations), f"{presences.count} presences, {len(coronations)} of them coronations"

    await check("A class that is also another (`Coronation` fulfils `PresenceAt`)", fulfils)

    async def found_by():
        # (after `pangloss search-text rebuild`: "Albinus" is only an alias of Alcuin, "Einhardus" only what a naming
        # calls Einhard)
        said = []
        for word, label in (("Albinus", "Alcuin of York"), ("Einhardus", "Einhard")):
            listed = await models.Person.list(search_terms=word, page_size=10)
            hit = next((r for r in listed.results if r.label == label), None)
            words = (listed.found_by or {}).get(str(hit.id), []) if hit else []
            said.append((word, label, words))
        ok = all(word.lower() in words for word, _, words in said)
        return ok, "; ".join(f"{w!r}: {label} found by {words}" for w, label, words in said)

    await check("A person found by an alias and by a naming's name (`Searchable`, `search-text rebuild`)", found_by)


async def dates_and_calendar() -> None:
    wanted = DATE_TYPES - {"NoRule"}
    row("Every kind of date", wanted <= set(DATES), ", ".join(f"{k} {DATES[k]}" for k in sorted(wanted)))

    async def timeline():
        charlemagne = await person("charlemagne")
        dated = [n for name in NODES for n, _ in NODES[name] if getattr(n, "date", None) is not None
                 and str(charlemagne.id) in n.model_dump_json()]  # fmt: skip
        return len(dated) >= 5, f"{len(dated)} dated statements of Charlemagne (his timeline)"

    await check("Several dated documents of one person", timeline)

    async def feasts():
        found = await every(models.Feast)
        kinds = set()
        for feast in found:
            when = feast.when
            name = base_name(when.type)
            if name == "Recurrence":
                name += ":easter" if when.easter_offset is not None else ":nth" if when.nth else ":day"
            kinds.add(name)
        wanted = {"Recurrence:day", "Recurrence:easter", "Recurrence:nth", "ExactDate", "DateRange", "Period",
                  "NoRule"}  # fmt: skip
        return wanted <= kinds, f"{len(found)} feasts: {sorted(kinds)}"

    await check("Feasts of every kind", feasts)

    async def linked():
        rows = await cypher("MATCH (d:CalendarDay)-[r]-(f:Feast) RETURN f.label AS label, count(r) AS n")
        labels = {r["label"] for r in rows}
        return {"Christmas", "Pentecost", "The day the Avar treasure came"} <= labels, (
            f"{len(labels)} feasts on their days"
        )

    await check("Feasts linked to their days (`calendar link`, attached by hand)", linked)


async def typology() -> None:
    from pangloss_typology import service

    async def occupations():
        rows = await service.rows_of(models.OccupationTypology)
        de = [r for r in rows.values() if r.properties.get("label_de")]
        return len(rows) >= 15 and de, f"{len(rows)} types of occupation, {len(de)} with German labels"

    await check("A typology loaded from a file, with German and French labels", occupations)

    async def offices():
        rows = await service.rows_of(models.OfficeTypology)
        concrete = [r.label for r in rows.values() if r.properties.get("is_concrete")]
        held = with_text("Ratgar became abbot of Fulda")
        return concrete and held.office.type == "OfficeType", f"{len(rows)} types of office, concrete {concrete}"

    await check("A second typology (`also`, `concrete`, `defaults`, `languages`)", offices)


async def review() -> None:
    from pangloss_review import ReviewStatus, service

    async def states():
        counts = {}
        for status in ("unchecked", "errors_found", "published"):
            counts[status] = (await service.queue([ReviewStatus(status)], type="Factoid", page_size=1)).count
        return all(counts.values()), f"{counts}"

    await check("Factoids in each state of review", states)

    async def assigned():
        found = await service.queue([ReviewStatus("unchecked")], assigned_to="reviewer", page_size=5)
        return found.count >= 1, f"{found.count} assigned to reviewer"

    await check("An assignment to `reviewer`", assigned)

    async def comments():
        found = await service.queue(
            [ReviewStatus(s) for s in ("unchecked", "errors_found", "published")], commented=True, page_size=5
        )
        return found.count >= 2, f"{found.count} factoids with comments"

    await check("Comments", comments)

    unreconciled = NODES.get("Unreconciled", [])
    labels = Counter(node.label for node, _ in unreconciled)
    # (those the reconcile worker found someone for are its suggestions now: Theodemir, twice, and Ganelon are left)
    row("Unreconciled mentions, several of one source", len(unreconciled) >= 3 and max(labels.values(), default=0) >= 2,
        f"{dict(labels)}")  # fmt: skip

    async def toolchain():
        suggestions = NODES.get("IdentificationByToolchainFromText", []) + NODES.get("IdentificationByToolchain", [])
        by = Counter(node.identified_by for node, _ in suggestions)
        worker = [n.text for n, _ in NODES.get("IdentificationByToolchainFromText", [])
                  if n.text in {"Arn of Salzburg", "Hildebald of Cologne"}]  # fmt: skip
        return len(suggestions) >= 2 and worker, f"by {dict(by)}; the worker's: {worker}"

    await check("Toolchain identifications (populate's and the reconcile worker's)", toolchain)


async def history() -> None:
    from pangloss_history import config

    path = config.db_path()

    async def versions():
        # (read only: a check makes no file where there is none)
        with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as db:
            ops = dict(db.execute("SELECT op, count(*) FROM history GROUP BY op").fetchall())
            most = db.execute("SELECT max(n) FROM (SELECT count(*) AS n FROM history GROUP BY head_id)").fetchone()
        ok = ops.get("delete") and ops.get("undelete") and (most[0] or 0) >= 3
        return ok, f"{ops}; at most {most[0]} versions of one item ({path})"

    await check("Several versions, a delete and an undelete (history)", versions)


async def zotero() -> None:
    async def by_hand():
        books = await models.Book.list(page_size=5)
        letters = await models.Letter.list(page_size=5)
        return books.count and letters.count, f"{books.count} Book, {letters.count} Letter"

    await check("A Book made by hand; a class claiming Zotero items (`Letter`)", by_hand)


async def identity() -> None:
    from pangloss_library import clusters

    plain = count("SameEntity", lambda n, w: not w)
    denied = count("SameEntity", lambda n, w: "Negative" in w)
    supposed = count("SameEntity", lambda n, w: "Hypothetical" in w)
    row("`SameEntity` plain, in a Negative, in a Hypothetical", plain and denied and supposed,
        f"{plain}, {denied}, {supposed}")  # fmt: skip

    async def cluster():
        charlemagne = await person("charlemagne")
        found = await clusters.cluster(charlemagne)
        return found.size >= 3, f"{found.size} in Charlemagne's cluster: {[m.label for m in found.members]}"

    await check("A cluster of three (`SamePerson`, then `SameEntity`)", cluster)

    async def merges():
        charlemagne = await person("charlemagne")
        rows = await cypher("MATCH (m:PGMerge) RETURN m AS m")
        states = Counter(str(r["m"].get("state") or r["m"].get("status")) for r in rows)
        return "Carolus Magnus" in charlemagne.aliases and len(rows) >= 2, (
            f"aliases {charlemagne.aliases}; merges {dict(states)}"
        )

    await check("A merge done (label into aliases) and one undone", merges)


async def derived() -> None:
    async def facts():
        rows = await cypher("MATCH (f:PGDerived) RETURN f.type AS type, count(*) AS n")
        found = {r["type"]: r["n"] for r in rows}
        wanted = {"SameGroup", "SaidNotMemberOf", "ExpectedWith", "LordOf", "Colleagues", "Succeeded",
                  "NamedTogether", "PossiblyMemberOf", "OrderedToGive", "ReceivedShare", "CoParticipants", "GaveTo"}  # fmt: skip
        missing = wanted - set(found)
        return not missing, f"missing {sorted(missing)}" if missing else f"{found}"

    await check("Derived facts of every rule", facts)

    async def documents():
        found = await models.DerivedFactoid.list(page_size=5)
        return found.count >= 1, f"{found.count} derived factoids (siblings)"

    await check("A derived document (`DerivedFactoid`)", documents)


async def network() -> None:
    from pangloss_network import meta, read, settings

    async def graph():
        rows = await cypher("MATCH (p:Person) WHERE p.label STARTS WITH 'Charlemagne' RETURN p.id AS id LIMIT 1")
        view = meta.view_of(models.Person)
        kinds = meta.kinds_of(models.Person, view)
        found = await read.ego_network(
            models.Person, str(rows[0]["id"]), view, view.hops, settings.limits_of(view), kinds, True, kinds
        )
        if found is None:
            return False, "no person called Charlemagne is seen"
        drawn = sorted({edge["kind"] for edge in found["edges"]})
        far = sum(1 for node in found["nodes"] if node["hop"] == 2)
        groups = [node["label"] for node in found["nodes"] if node["type"] != "Person"]
        return len(drawn) >= 2 and far >= 1 and not groups, (
            f"{len(found['nodes'])} people ({far} two steps away), {len(found['edges'])} lines of {drawn}"
        )

    await check("Network graphs (Charlemagne's network, `/network/Person/{id}`)", graph)


async def library() -> None:
    from pangloss_library import expectations

    async def judged():
        found = await every(models.NegativeExpectation)
        defeated = Counter(e.how_defeated for e in found)
        by_statement = defaultdict(set)
        for e in found:
            by_statement[str(e.statement.target_id)].update(c.username for c in e.meta.created_by)
        two = [s for s, users in by_statement.items() if len(users) >= 2]
        ok = defeated["exception"] and defeated["ground_failed"] and two
        return ok, f"{len(found)} expectations; defeated {dict(defeated)}; judged by two users: {len(two)}"

    await check("Expectations (exception, ground failed, two users)", judged)

    async def proposed(text: str, wanted: str):
        node = with_text(text)
        found = await expectations.read(str(node.id), see_unpublished=True)
        said = found.proposal.how_expected if found and found.proposal else None
        return said == wanted, f"{text!r}: {said}"

    for text, wanted in (
        ("Louis was not at the assembly of 770", "impossible"),
        ("Louis did not commend himself to his brother", "impossible"),
        ("Ganelon did not ride with the emperor to Roncevaux", "impossible"),
        ("Pope Hadrian was not among those at the coronation", "impossible"),
        ("Grimoald was not with the Franks at Capua", "expected"),
    ):
        await check(f"Suggested \"{wanted}\"", lambda t=text, w=wanted: proposed(t, w))


async def criteria() -> None:
    mentions = NODES.get("MatchesCriteria", [])

    def mention_rows() -> tuple[bool, str]:
        with_candidates = [n for n, _ in mentions if getattr(n, "candidate_count", 0)]
        same_one = [n for n, _ in mentions if getattr(n, "same_one", None)]
        cites = [n for n, _ in mentions if getattr(n, "description", None)]
        ok = len(with_candidates) >= 3 and len(same_one) >= 2 and len(cites) >= 2
        return ok, (f"{len(mentions)} descriptions, {len(with_candidates)} with candidates, {len(same_one)} the same "
                    f"one, {len(cites)} citing a shared Description")  # fmt: skip

    row("Descriptions (`$incoming`, `same_one`, a shared `Description` cited twice)", *mention_rows())
    resolved = with_text("The pope who crowned the emperor went home to Rome")
    row("A description resolved (\"This is...\")", resolved.present.type == "Person",
        f"the pope is now {resolved.present.type} {getattr(resolved.present, 'label', '')}")  # fmt: skip


async def compare() -> None:
    from pangloss_compare import compare as comparing
    from pangloss_compare import fits

    relations: Counter = Counter()
    for name in ("Activity", "Transfer", "CreationOfArtwork", "Gendering", "MemberOf"):
        for node, _ in NODES.get(name, []):
            found = await comparing.compare(str(node.id), True)
            for entry in found.entries if found else ():
                relations[entry.verdict.relation] += 1
    wanted = {"agree", "disagree", "contradiction", "support", "carried_out", "carried_out_otherwise",
              "done_not_carried_out", "not_carried_out", "breach", "complied", "permission_used"}  # fmt: skip
    missing = wanted - set(relations)
    row("Comparison: every relation of the old cases, and permission used", not missing,
        f"missing {sorted(missing)}" if missing else f"{dict(relations)}")  # fmt: skip

    async def near():
        node = with_text("Wido met the king's son at Pavia")
        found = await comparing.compare_near(str(node.id), True)
        return found is not None and len(found.entries) >= 1, f"{len(found.entries) if found else 0} near pairs"

    await check("Near pairs (\"If these are the same person\")", near)

    async def learnt():
        found = await fits.status()
        in_use = found.get("in_use") or found.get("fit")
        return bool(in_use), f"judgements {found.get('judgements')}; in use: {bool(in_use)}"

    await check("Judgements learnt from (`compare learn`: a fit in use)", learnt)


async def similarity() -> None:
    from pangloss_vectors.status import status

    async def built():
        found = await status()
        parts = {p.part: p.count for p in found.parts}
        due = [p.part for p in found.parts if p.reasons or not p.count]
        return not due, f"due: {due}" if due else f"vectors of each part: {parts}"

    await check("Vectors built (`vectors rebuild`)", built)


async def users() -> None:
    async def made():
        rows = await cypher("MATCH (u:PGUser) RETURN u.username AS name")
        names = {r["name"] for r in rows}
        return {"demo", "reviewer", "pangloss-reconcile"} <= names, f"{sorted(names)}"

    await check("Users: demo, reviewer, the toolchain", made)


async def main() -> None:
    project = load_project()
    if project.settings is None:
        sys.exit(project.settings_error)
    backend = project.require_database()
    project.import_models()
    initialise()
    await backend.connect()
    try:
        for factoid in await every(models.Factoid):
            FACTOIDS.append(factoid)
            walk(factoid)
        for feast in await every(models.Feast):
            walk(feast)
        for section in (core, dates_and_calendar, typology, review, history, zotero, identity, derived, network, library,
                        criteria, compare, similarity, users):  # fmt: skip
            await section()
    finally:
        await backend.disconnect()
    failed = [feature for feature, ok, _ in ROWS if not ok]
    print(f"\n{len(ROWS) - len(failed)} of {len(ROWS)} rows ✓" + (f"; ✗: {', '.join(failed)}" if failed else ""))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    asyncio.run(main())
