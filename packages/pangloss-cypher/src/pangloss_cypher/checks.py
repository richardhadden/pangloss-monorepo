"""Checks made inside a write transaction"""

from pangloss_models import (
    PanglossUserDisabledError,
    PanglossUserNotFoundError,
    PanglossWriteRefused,
)
from pangloss_models.creators import (
    contributors_beside,
    creator_refused,
    requested_creators,
)
from pangloss_users import current_request_username

from pangloss_cypher.transaction import Transaction


async def check_user_exists(tx: Transaction) -> None:
    username = current_request_username.get()
    result = await tx.run(
        """
        MATCH (user:PGUser {username: $username})
        RETURN coalesce(user.disabled, false) AS disabled
        """,
        username=username,
    )
    found = await result.value()
    if not found:
        raise PanglossUserNotFoundError(f"There is no user '{username}'")
    if found[0]:
        raise PanglossUserDisabledError(f"The user '{username}' is disabled")


async def check_creators_exist(
    tx: Transaction, *, refuse_disabled: bool = False, field: str = "created_by"
) -> None:
    """Those a write names as the creators (`pangloss_models.creators`) are users, and each is of the kind it is named
    as: a toolchain is not named as a person, nor a person as a toolchain. A toolchain named is never disabled (a
    create's, and an update's, which it makes: `creators.update_made_by`); a disabled person may be named as a
    creator (old data, imported, is by people who have left), unless `refuse_disabled`. `field`: what a refusal is
    about"""
    asked = requested_creators.get()
    if asked is None:
        return
    result = await tx.run(
        """
        UNWIND $usernames AS username
        MATCH (user:PGUser {username: username})
        RETURN user.username AS username, coalesce(user.kind, 'user') AS kind,
            coalesce(user.disabled, false) AS disabled
        """,
        usernames=[creator.username for creator in asked],
    )
    found = {
        username: (kind, disabled) for username, kind, disabled in await result.values()
    }
    for creator in asked:
        kind, disabled = found.get(creator.username, (None, False))
        refused = creator_refused(
            creator,
            kind,
            disabled and (refuse_disabled or creator.kind == "toolchain"),
        )
        if refused is not None:
            raise PanglossWriteRefused(refused, field=field)


async def check_contributors_exist(tx: Transaction) -> None:
    """Those an update names as the others whose changes it writes (`creators.writing_with`) are users, and people:
    a toolchain's work is its own write"""
    asked = contributors_beside(current_request_username.get())
    if not asked:
        return
    result = await tx.run(
        """
        UNWIND $usernames AS username
        MATCH (user:PGUser {username: username})
        RETURN user.username AS username, coalesce(user.kind, 'user') AS kind
        """,
        usernames=list(asked),
    )
    kinds = {username: kind for username, kind in await result.values()}
    for name in asked:
        if name not in kinds:
            raise PanglossWriteRefused(
                f"There is no user '{name}' to name as a contributor",
                field="updated_with",
            )
        if kinds[name] != "user":
            raise PanglossWriteRefused(
                f"'{name}' is a {kinds[name]}, and cannot be named as a contributor",
                field="updated_with",
            )
