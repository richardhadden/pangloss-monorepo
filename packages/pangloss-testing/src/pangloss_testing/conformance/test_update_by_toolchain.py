"""An update made by a toolchain (`Update.save(toolchain=...)`, `creators.writing_as` around it; over the API an
admin's `?toolchain=`): recorded as the toolchain's (`meta.updatedBy`, the parts it writes, the version history
keeps), with the user of the write as who uploaded it; refused for a name that is no toolchain, or a disabled one.
What review is told of such an update is in `test_confirmed_live.py`"""

import datetime
from types import SimpleNamespace
from typing import no_type_check

import pytest
from pangloss_core import settings as core_settings
from pangloss_models import (
    Document,
    Entity,
    PanglossWriteRefused,
    ToolchainRun,
    hooks,
    initialise,
)
from pangloss_models.creators import creators_asked, writing_as
from pangloss_users import service

from .helpers import DATABASE_NAME, run

pytestmark = pytest.mark.asyncio(loop_scope="session")

RUN = ToolchainRun("extractor", version="1.2", date=datetime.date(2026, 11, 1))
ME = "pangloss_default_user"


async def users(db_driver) -> None:
    db_driver.execute_query(
        "MERGE (:PGUser {username: 'ann'})", database_=DATABASE_NAME
    )
    await service.create_toolchain("extractor", "The extractor")
    # (a toolchain that is disabled)
    db_driver.execute_query(
        "MERGE (:PGUser {username: 'old', kind: 'toolchain', disabled: true})",
        database_=DATABASE_NAME,
    )


def models():
    class Person(Entity):
        _meta = Entity.Meta(create_with_id=True, create_on_reference=True)

    class Note(Document):
        text: str

    class Letter(Document):
        about: list[Person]
        notes: list[Note]

    initialise()
    return SimpleNamespace(Person=Person, Note=Note, Letter=Letter)


async def letter(m):
    return await m.Letter.Create(
        label="L", about=[], notes=[{"type": "Note", "label": "N", "text": "t"}]
    ).save(detail=True)


def update_of(m, made, *, label="L, again"):
    """An update that keeps the first note and adds one"""
    return m.Letter.Update(
        id=made.id,
        label=label,
        about=[],
        notes=[
            {"type": "Note", "id": made.notes[0].id, "label": "N", "text": "t"},
            {"type": "Note", "label": "Later", "text": "t"},
        ],
    )


@no_type_check
async def test_an_update_named_as_a_toolchain_s_is_recorded_as_made_by_it(
    clear_database, db_driver
):
    m = models()
    await users(db_driver)
    made = await letter(m)
    saved = await update_of(m, made).save(expected_version=1, toolchain=RUN)
    assert saved.meta.updated_by == "extractor"

    read = await m.Letter.get(made.id)
    assert (read.meta.version, read.meta.updated_by) == (2, "extractor")
    # (the creation is as it was)
    assert [c.username for c in read.meta.created_by] == [ME]
    # (the record of the update: made by the toolchain, at its version and date, uploaded by the user of the write)
    rows = run(
        db_driver,
        """
        MATCH (:Letter)<-[:is_update_of]-(u:PGUpdate)-[e:updated_by]->(user:PGUser)
        RETURN user.username AS username, u.uploaded_by AS uploaded_by, e.version AS version, e.date AS date
        """,
    )
    assert [
        (r["username"], r["uploaded_by"], r["version"], str(r["date"])) for r in rows
    ] == [("extractor", ME, "1.2", "2026-11-01")]
    # (each part of the tree was last updated by it; the new part was made by it, the old keeps its maker)
    rows = run(db_driver, "MATCH (n:Note) RETURN n.label AS label, n.meta AS meta")
    meta = {r["label"]: r["meta"] for r in rows}
    assert meta["N"]["updated_by"] == "extractor"
    assert meta["N"]["created_by"] == ME
    assert meta["Later"]["updated_by"] == "extractor"
    assert "extractor" in meta["Later"]["created_by"]

    # (an update without it is the user's again, and its record names no uploader)
    await update_of(m, made, label="L, by me").save(expected_version=2)
    read = await m.Letter.get(made.id)
    assert (read.meta.version, read.meta.updated_by) == (3, ME)
    rows = run(
        db_driver,
        """
        MATCH (:Letter)<-[:is_update_of]-(u:PGUpdate)-[:updated_by]->(:PGUser {username: $me})
        RETURN u.uploaded_by AS uploaded_by
        """,
        me=ME,
    )
    assert [r["uploaded_by"] for r in rows] == [None]


@no_type_check
async def test_a_toolchain_named_around_an_update_makes_it(clear_database, db_driver):
    m = models()
    await users(db_driver)
    made = await letter(m)
    with writing_as(creators_asked(toolchain="extractor")):
        await update_of(m, made).save(expected_version=1)
    assert (await m.Letter.get(made.id)).meta.updated_by == "extractor"


@no_type_check
async def test_an_update_names_only_a_toolchain_that_is_not_disabled(
    clear_database, db_driver
):
    m = models()
    await users(db_driver)
    made = await letter(m)
    with pytest.raises(PanglossWriteRefused, match="no user 'nobody'"):
        await update_of(m, made).save(expected_version=1, toolchain="nobody")
    with pytest.raises(PanglossWriteRefused, match="cannot be named as a toolchain"):
        await update_of(m, made).save(expected_version=1, toolchain="ann")
    with pytest.raises(PanglossWriteRefused, match="'old' is disabled"):
        await update_of(m, made).save(expected_version=1, toolchain="old")
    read = await m.Letter.get(made.id)
    assert (read.meta.version, read.meta.updated_by) == (1, None)


@no_type_check
async def test_history_keeps_the_version_as_the_toolchain_s(
    clear_database, db_driver, tmp_path, monkeypatch
):
    from pangloss_history import SqliteStore, listener

    m = models()
    await users(db_driver)
    path = tmp_path / "h.sqlite3"
    # (after `initialise`, which reads the real settings, the ones history reads are swapped)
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
    try:
        made = await letter(m)
        await update_of(m, made).save(expected_version=1, toolchain=RUN)
        listener.get_recorder().drain()
        versions = SqliteStore(path).versions(made.id)
        assert [(r.version, r.op, r.who) for r in versions] == [
            (1, "create", ME),
            (2, "update", "extractor"),
        ]
    finally:
        listener.reset_recorder()
        hooks.after_write[:] = [
            h for h in hooks.after_write if h is not listener.on_write
        ]


@no_type_check
async def test_an_admin_updates_as_a_toolchain_over_the_api(clear_database, db_driver):
    from pangloss_api import create_app

    from .test_api_models import PASSWORD, client_for, logged_in

    m = models()
    await users(db_driver)
    await service.create_user("root", "root@example.com", PASSWORD, admin=True)
    made = await letter(m)
    body = update_of(m, made).model_dump(mode="json", by_alias=True)
    async with client_for(create_app()) as client:
        bob = await logged_in(client, "bob")
        root = await logged_in(client, "root")
        refused = await client.put(
            f"/api/Letter/{made.id}",
            params={"toolchain": "extractor"},
            json=body,
            headers={**bob, "If-Match": '"1"'},
        )
        assert refused.status_code == 403, refused.text
        disabled = await client.put(
            f"/api/Letter/{made.id}",
            params={"toolchain": "old"},
            json=body,
            headers={**root, "If-Match": '"1"'},
        )
        assert disabled.status_code == 422, disabled.text
        done = await client.put(
            f"/api/Letter/{made.id}",
            params={
                "toolchain": "extractor",
                "toolchainVersion": "1.2",
                "detail": "true",
            },
            json=body,
            headers={**root, "If-Match": '"1"'},
        )
        assert done.status_code == 200, done.text
        assert done.json()["meta"]["updatedBy"] == "extractor"
        version = await client.get(f"/api/Letter/{made.id}/version", headers=root)
        assert version.json()["updatedBy"] == "extractor"
