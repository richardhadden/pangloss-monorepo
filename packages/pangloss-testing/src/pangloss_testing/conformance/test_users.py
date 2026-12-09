"""Users: creating, finding, changing, and logging in"""

import pytest
from pangloss_models import Document, Entity, PanglossUserDisabledError, initialise
from pangloss_users import (
    PanglossInvalidUserError,
    PanglossLastAdminError,
    PanglossUserDoesNotExistError,
    PanglossUserExistsError,
    UserUpdate,
    current_request_username,
    service,
)

from .helpers import run

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def make_user(username="john", email="john@example.com", **kwargs):
    return await service.create_user(
        username=username, email=email, password="correct horse", **kwargs
    )


def stored(db_driver, username) -> dict:
    return run(db_driver, "MATCH (u:PGUser {username: $u}) RETURN u", u=username)[0][
        "u"
    ]


async def test_the_backend_says_whether_a_user_exists(clear_database):
    from pangloss_core import backend

    await make_user()
    user_exists = backend.current().user_exists
    assert await user_exists("john") is True
    assert await user_exists("nobody") is False


async def test_what_a_user_has_made_or_changed_the_latest_first(clear_database):
    class Person(Entity):
        pass

    class Note(Document):
        pass

    initialise()
    await make_user("ann", "ann@example.com")
    await make_user("bob", "bob@example.com")

    made = {}
    for username, name in (("ann", "One"), ("ann", "Two"), ("bob", "Theirs")):
        token = current_request_username.set(username)
        made[name] = await Person.Create(label=name).save()
        current_request_username.reset(token)
    token = current_request_username.set("ann")
    note = await Note.Create(label="A note").save()
    current_request_username.reset(token)

    # Bob changes Ann's item: on Bob's list as modified, and Ann's is unchanged (still created)
    one = await Person.get(made["One"].id)
    token = current_request_username.set("bob")
    await Person.Update(**one.model_dump(include={"id", "type", "label"})).save(
        expected_version=one.meta.version
    )
    current_request_username.reset(token)

    ann = await service.list_user_items("ann")
    assert [(i.label, i.action) for i in ann.results] == [
        ("A note", "created"),
        ("Two", "created"),
        ("One", "created"),
    ]
    assert ann.count == 3 and ann.results[0].type == "Note"
    assert ann.results[0].when is not None

    bob = await service.list_user_items("bob")
    assert [(i.label, i.action) for i in bob.results] == [
        ("One", "modified"),
        ("Theirs", "created"),
    ]

    # An update of their own: one row, modified, and first
    two = await Person.get(made["Two"].id)
    token = current_request_username.set("ann")
    await Person.Update(**two.model_dump(include={"id", "type", "label"})).save(
        expected_version=two.meta.version
    )
    current_request_username.reset(token)
    ann = await service.list_user_items("ann", page_size=2)
    assert ann.count == 3
    assert [(i.label, i.action) for i in ann.results] == [
        ("Two", "modified"),
        ("A note", "created"),
    ]
    second = await service.list_user_items("ann", page=2, page_size=2)
    assert [i.label for i in second.results] == ["One"]

    # What is deleted is left out; and there has to be such a user
    await Note.delete(note.id)
    assert (await service.list_user_items("ann")).count == 2
    with pytest.raises(PanglossUserDoesNotExistError):
        await service.list_user_items("nobody")


async def test_create_and_get_a_user(db_driver, clear_database):
    user = await make_user(full_name="John Smith")
    assert user.username == "john"
    assert user.email == "john@example.com"
    assert user.full_name == "John Smith"
    assert user.admin is False
    assert user.disabled is False
    assert user.created_when is not None

    assert await service.get_user("john") == user
    assert (await service.get_user_by_email("john@example.com")) == user
    assert await service.get_user("nobody") is None
    assert await service.get_user_by_email("nobody@example.com") is None

    # The password is stored only as a hash, and is never given back
    node = stored(db_driver, "john")
    assert node["hashed_password"].startswith("$argon2")
    assert "correct horse" not in str(node)
    assert "hashed_password" not in user.model_dump()


async def test_username_and_email_must_be_unique(db_driver, clear_database):
    await make_user()
    with pytest.raises(PanglossUserExistsError):
        await make_user(email="other@example.com")
    with pytest.raises(PanglossUserExistsError):
        await make_user(username="jane")


async def test_invalid_details_are_refused(db_driver, clear_database):
    with pytest.raises(PanglossInvalidUserError):
        await service.create_user("john", "not an email", "correct horse")
    with pytest.raises(PanglossInvalidUserError):
        await service.create_user("john smith", "john@example.com", "correct horse")
    with pytest.raises(PanglossInvalidUserError):
        await service.create_user("john", "john@example.com", "short")
    assert await service.get_user("john") is None


async def test_authenticate(db_driver, clear_database):
    user = await make_user()
    assert await service.authenticate("john", "correct horse") == user
    assert await service.authenticate("john", "wrong horse") is None
    assert await service.authenticate("nobody", "correct horse") is None


async def test_a_user_with_no_password_cannot_log_in(db_driver, clear_database):
    # (as the default user, made by hand, has none)
    assert await service.authenticate("pangloss_default_user", "") is None
    assert (
        await service.authenticate("pangloss_default_user", "anything at all") is None
    )
    user = await service.get_user("pangloss_default_user")
    assert user is not None and user.email is None


async def test_update_a_user(db_driver, clear_database):
    await make_user()
    await make_user("jane", "jane@example.com")

    updated = await service.update_user(
        "john", UserUpdate(full_name="John Smith", email="js@example.com")
    )
    assert updated.full_name == "John Smith"
    assert updated.email == "js@example.com"

    # Only what is given is changed
    updated = await service.update_user("john", UserUpdate(full_name="J. Smith"))
    assert updated.full_name == "J. Smith"
    assert updated.email == "js@example.com"
    assert (await service.update_user("john", UserUpdate())).full_name == "J. Smith"

    with pytest.raises(PanglossUserExistsError):
        await service.update_user("john", UserUpdate(email="jane@example.com"))
    with pytest.raises(PanglossUserDoesNotExistError):
        await service.update_user("nobody", UserUpdate(full_name="Nobody"))


async def test_change_password(db_driver, clear_database):
    await make_user()

    with pytest.raises(PanglossInvalidUserError):
        await service.change_password("john", "wrong horse", "a new password")
    await service.change_password("john", "correct horse", "a new password")
    assert await service.authenticate("john", "correct horse") is None
    assert await service.authenticate("john", "a new password") is not None

    with pytest.raises(PanglossInvalidUserError):
        await service.set_password("john", "short")
    await service.set_password("john", "set by an admin")
    assert await service.authenticate("john", "set by an admin") is not None
    with pytest.raises(PanglossUserDoesNotExistError):
        await service.set_password("nobody", "set by an admin")


async def test_admin_and_disabled(db_driver, clear_database):
    await make_user()
    # (another admin: the last one cannot be made an ordinary user, below)
    await make_user("root", "root@example.com", admin=True)

    assert (await service.set_admin("john", True)).admin is True
    assert (await service.get_user("john")).admin is True
    assert (await service.set_admin("john", False)).admin is False

    assert (await service.set_disabled("john", True)).disabled is True
    assert await service.authenticate("john", "correct horse") is None
    assert (await service.set_disabled("john", False)).disabled is False
    assert await service.authenticate("john", "correct horse") is not None

    admin = await service.get_user("root")
    assert admin is not None and admin.admin is True


async def test_the_last_admin_who_is_not_disabled_is_kept(db_driver, clear_database):
    await make_user("root", "root@example.com", admin=True)
    await make_user("ann", "ann@example.com", admin=True)
    await make_user("john")

    # Two admins: either may go, but not both
    await service.set_disabled("ann", True)
    with pytest.raises(PanglossLastAdminError):
        await service.set_admin("root", False)
    with pytest.raises(PanglossLastAdminError):
        await service.set_disabled("root", True)
    root = await service.get_user("root")
    assert root is not None and root.admin is True and root.disabled is False

    # (a disabled admin does not count, and may be made an ordinary user)
    assert (await service.set_admin("ann", False)).admin is False
    # (a change that leaves an admin as one is not refused)
    assert (await service.set_admin("root", True)).admin is True
    assert (await service.set_disabled("root", False)).disabled is False
    # (nor is one of any other user)
    assert (await service.set_disabled("john", True)).disabled is True
    assert (await service.set_admin("john", False)).admin is False

    # With another admin, the first may go
    await service.set_admin("john", True)
    await service.set_disabled("john", False)
    assert (await service.set_admin("root", False)).admin is False
    with pytest.raises(PanglossLastAdminError):
        await service.set_disabled("john", True)


async def test_list_users(db_driver, clear_database):
    await make_user("john", "john@example.com")
    await make_user("alice", "alice@example.com")
    users = await service.list_users()
    assert [u.username for u in users] == ["alice", "john", "pangloss_default_user"]


async def test_a_disabled_user_cannot_write(db_driver, clear_database):
    class Statement(Document):
        pass

    initialise()

    await make_user()
    token = current_request_username.set("john")
    try:
        await Statement.Create(label="One").save()

        await service.set_disabled("john", True)
        with pytest.raises(PanglossUserDisabledError):
            await Statement.Create(label="Two").save()

        await service.set_disabled("john", False)
        await Statement.Create(label="Three").save()
    finally:
        current_request_username.reset(token)

    # What the user wrote while enabled is still there
    labels = {
        r["label"]
        for r in run(db_driver, "MATCH (s:Statement) RETURN s.label AS label")
    }
    assert labels == {"One", "Three"}


# --- revoked sessions, sessions ended, personal access tokens ----------------------------


async def test_a_password_change_and_logout_everywhere_raise_the_token_generation(
    db_driver, clear_database
):
    user = await make_user()
    assert user.token_generation == 0

    assert (await service.set_password("john", "another horse")).token_generation == 1
    assert (await service.end_sessions("john")).token_generation == 2
    assert (await service.get_user("john")).token_generation == 2  # type: ignore[union-attr]
    assert stored(db_driver, "john")["token_generation"] == 2


async def test_a_revoked_session_is_remembered_until_it_would_have_expired(
    db_driver, clear_database
):
    import datetime

    now = datetime.datetime.now(datetime.UTC)
    assert not await service.is_session_revoked("abc")

    await service.revoke_session("abc", now + datetime.timedelta(hours=1))
    await service.revoke_session("abc", now + datetime.timedelta(hours=1))  # (once)
    assert await service.is_session_revoked("abc")
    assert not await service.is_session_revoked("other")
    assert len(run(db_driver, "MATCH (r:PGRevokedSession) RETURN r")) == 1

    # (one that has expired is cleared out when the next is revoked)
    await service.revoke_session("old", now - datetime.timedelta(hours=1))
    await service.revoke_session("new", now + datetime.timedelta(hours=1))
    assert not await service.is_session_revoked("old")
    assert await service.is_session_revoked("abc")


async def test_personal_access_tokens_are_kept_hashed_and_found_by_the_token(
    db_driver, clear_database
):
    await make_user()
    await make_user("jane", "jane@example.com")

    info, token = await service.create_access_token(
        "john", "scripts", "read", expires_days=7
    )
    assert token.startswith("pgl_")
    assert info.scope == "read" and info.expires_when is not None

    node = run(db_driver, "MATCH (t:PGAccessToken) RETURN t")[0]["t"]
    assert node["token_hash"] == service.hash_access_token(token)
    assert token not in str(dict(node))

    found = await service.authenticate_access_token(token)
    assert found is not None and found[0].username == "john" and found[1] == "read"
    assert await service.authenticate_access_token(token + "x") is None
    assert await service.authenticate_access_token("not a token") is None

    # (using it is noted, once in a while)
    listed = await service.list_access_tokens("john")
    assert [t.id for t in listed] == [info.id]
    assert listed[0].last_used_when is not None
    assert await service.list_access_tokens("jane") == []
    assert not await service.revoke_access_token("jane", info.id)
    assert await service.revoke_access_token("john", info.id)
    assert await service.authenticate_access_token(token) is None
    assert not await service.revoke_access_token("john", info.id)


async def test_a_token_of_a_disabled_user_is_not_good(db_driver, clear_database):
    await make_user()
    _, token = await service.create_access_token("john", "scripts")
    await service.set_disabled("john", True)
    assert await service.authenticate_access_token(token) is None
