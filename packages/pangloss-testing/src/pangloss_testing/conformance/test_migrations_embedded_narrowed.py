"""An embedded field that stops allowing a class (`AlterEmbedded`, lossy when it removes them): as a relation narrowed
(`AlterRelationTarget.on_narrowing`), the migration fails while any embedded object of that class is under the field,
saying how many, unless the file says `on_narrowing: "remove"`, which deletes them with what they own; at once and in
batches. One embedded class for another is the same; a widening changes nothing"""

import dataclasses
from types import SimpleNamespace as ns
from typing import no_type_check

import pytest
from pangloss_models import Document, Embedded, PanglossMigrationAnswerNeeded
from pangloss_models.migrations import AlterEmbedded, diff

from .helpers import run
from .migration_support import declare, migrate, with_answers

pytestmark = pytest.mark.asyncio(loop_scope="session")


def models(allows: str):
    def version():
        class Remark(Embedded):
            text: str

        class ExactDate(Embedded):
            year: int

        class UnknownDate(Embedded):
            remark: Remark

        if allows == "both":

            class Event(Document):
                date: ExactDate | UnknownDate | None

        elif allows == "exact":

            class Event(Document):
                date: ExactDate | None

        elif allows == "unknown":

            class Event(Document):
                date: UnknownDate | None

        else:
            raise AssertionError(allows)

        return ns(Event=Event)

    return version


@no_type_check
async def written(m):
    exact = await m.Event.Create(
        label="Exact", date={"type": "ExactDate", "year": 1200}
    ).save()
    unknown = await m.Event.Create(
        label="Unknown",
        date={"type": "UnknownDate", "remark": {"type": "Remark", "text": "lost"}},
    ).save()
    undated = await m.Event.Create(label="Undated", date=None).save()
    return exact.id, unknown.id, undated.id


def counts(db_driver) -> dict[str, int]:
    return {
        label: run(db_driver, f"MATCH (n:{label}) RETURN count(n) AS n")[0]["n"]
        for label in ("ExactDate", "UnknownDate", "Remark")
    }


@no_type_check
@pytest.mark.parametrize("batch_size", [None, 1])
async def test_a_class_no_longer_allowed_fails_while_any_is_there_or_is_removed_when_asked(
    db_driver, clear_database, batch_size
):
    old_models, old = declare(models("both"))
    exact, unknown, undated = await written(old_models)
    new_models, new = declare(models("exact"))
    (change,) = [ch for ch in diff(old, new).changes if isinstance(ch, AlterEmbedded)]
    # (as found it fails where an object is in the way: nothing is lost unless the answer removes them)
    assert change.narrows and change.safety == "safe"
    assert dataclasses.replace(change, on_narrowing="remove").safety == "lossy"

    with pytest.raises(PanglossMigrationAnswerNeeded, match="1 Event.date"):
        await migrate(old, new, batch_size=batch_size)
    assert counts(db_driver) == {"ExactDate": 1, "UnknownDate": 1, "Remark": 1}

    await migrate(
        old,
        new,
        answer=with_answers(AlterEmbedded={"on_narrowing": "remove"}),
        batch_size=batch_size,
    )

    # (the unknown date and the remark it owned are gone; the exact date is kept)
    assert counts(db_driver) == {"ExactDate": 1, "UnknownDate": 0, "Remark": 0}
    assert (await new_models.Event.get(id=exact)).date.year == 1200
    assert (await new_models.Event.get(id=unknown)).date is None
    assert (await new_models.Event.get(id=undated)).date is None


@no_type_check
async def test_one_embedded_class_for_another_is_the_same_and_a_widening_changes_nothing(
    db_driver, clear_database
):
    old_models, old = declare(models("exact"))
    exact = await old_models.Event.Create(
        label="Exact", date={"type": "ExactDate", "year": 1200}
    ).save()
    _, wider = declare(models("both"))

    # (a widening: nothing to do, and nothing done)
    await migrate(old, wider)
    assert counts(db_driver) == {"ExactDate": 1, "UnknownDate": 0, "Remark": 0}

    new_models, other = declare(models("unknown"))
    with pytest.raises(PanglossMigrationAnswerNeeded, match="on_narrowing"):
        await migrate(old, other)
    await migrate(
        old, other, answer=with_answers(AlterEmbedded={"on_narrowing": "remove"})
    )
    assert counts(db_driver) == {"ExactDate": 0, "UnknownDate": 0, "Remark": 0}
    assert (await new_models.Event.get(id=exact.id)).date is None
