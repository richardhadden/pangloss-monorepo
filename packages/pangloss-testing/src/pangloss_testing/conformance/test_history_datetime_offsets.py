"""History (`pangloss-history`) of an aware datetime: a version keeps it as it was written, at its offset (the JSON of
the write, not what is stored, its instant in UTC); an update that changes the offset alone is a version of its own,
and its diff says so, though a search finds both as one value; a restore writes the offset back."""

import datetime
from types import SimpleNamespace
from typing import no_type_check

import pytest
from pangloss_core import settings as core_settings
from pangloss_history import SqliteStore, listener
from pangloss_history.diff import diff
from pangloss_history.restore import restore
from pangloss_models import Compare, Document, hooks, initialise

from .helpers import run

pytestmark = pytest.mark.asyncio(loop_scope="session")

PLUS_TWO = datetime.timezone(datetime.timedelta(hours=2))
WRITTEN = datetime.datetime(2024, 7, 1, 3, 4, 5, tzinfo=PLUS_TWO)
IN_UTC = WRITTEN.astimezone(datetime.UTC)


@pytest.fixture
def history(tmp_path, monkeypatch):
    path = tmp_path / "h.sqlite3"

    def start():
        monkeypatch.setattr(
            core_settings,
            "SETTINGS",
            SimpleNamespace(
                INSTALLED_APPS=[], HISTORY_DB_PATH=str(path), HISTORY_BATCH_MS=1
            ),
            raising=False,
        )
        listener.reset_recorder()
        listener.install()
        return SqliteStore(path)

    yield start
    listener.reset_recorder()
    hooks.after_write[:] = [h for h in hooks.after_write if h is not listener.on_write]


def models():
    class Meeting(Document):
        at: datetime.datetime
        also: list[datetime.datetime] = []

    initialise()
    return Meeting


@no_type_check
async def test_a_version_keeps_the_offset_a_change_of_it_alone_and_a_restore_gives_it_back(
    db_driver, clear_database, history
):
    Meeting = models()
    store = history()

    saved = await Meeting.Create(label="M", at=WRITTEN, also=[WRITTEN]).save()
    await Meeting.Update(id=saved.id, label="M", at=IN_UTC, also=[IN_UTC]).save(
        expected_version=1
    )
    listener.get_recorder().drain()

    first, second = store.get(saved.id, 1), store.get(saved.id, 2)
    assert (first.data()["at"], first.data()["also"]) == (
        "2024-07-01T03:04:05+02:00",
        ["2024-07-01T03:04:05+02:00"],
    )
    assert second.data()["at"] == "2024-07-01T01:04:05Z"
    # (a change, for history, though the instant is the same)
    changes = {change.path: change for change in diff(first.data(), second.data())}
    assert changes["at"].kind == "changed"
    assert (changes["at"].old, changes["at"].new) == (
        "2024-07-01T03:04:05+02:00",
        "2024-07-01T01:04:05Z",
    )
    assert "also" in {path.split("[")[0].split(".")[0] for path in changes}
    assert first.content_hash != second.content_hash

    # (to a search the two are one value)
    for value in (WRITTEN, IN_UTC):
        found = await Meeting.search(Meeting.Where(at=Compare(eq=value)))
        assert [item.id for item in found.results] == [saved.id]

    # (a restore writes the version as it was: the offset again)
    assert await restore(store, Meeting, saved.id, 1, expected_version=2) == 3
    read = await Meeting.get(saved.id)
    assert read.at.isoformat() == "2024-07-01T03:04:05+02:00"
    assert [value.isoformat() for value in read.also] == ["2024-07-01T03:04:05+02:00"]
    (row,) = run(db_driver, "MATCH (n:Meeting) RETURN n")
    assert (row["n"]["at#offset"], row["n"]["also#offset"]) == (7200, [7200])
    listener.get_recorder().drain()
    assert store.get(saved.id, 3).data()["at"] == "2024-07-01T03:04:05+02:00"
