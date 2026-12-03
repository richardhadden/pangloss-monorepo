"""Access and refresh tokens (JWTs signed with `AUTHJWT_SECRET_KEY`).

Both hold the username as their subject; the `type` claim says which they are, so that
a refresh token cannot be used as an access token, or the other way round.

A third kind is no login: a **contribution note** (`create_contribution`) says that its user has changed a draft of
one item, from one version of it. Whoever saves the draft sends the notes of the others with the update, and the API
names them on the version (`meta.updated_with`): a list the server can trust, not the saver's word.
"""

import dataclasses
import datetime
import uuid
from typing import Literal

import jwt
from pangloss_core import settings as core_settings

ALGORITHM = "HS256"

TokenType = Literal["access", "refresh"]


class TokenError(Exception):
    """The token is missing, malformed, expired, or of the wrong type"""


@dataclasses.dataclass
class TokenClaims:
    username: str
    type: TokenType
    expires: datetime.datetime
    # Which token this is (to revoke it), and the user's `token_generation` when it was made
    # (the user's sessions are ended by raising theirs)
    jti: str = ""
    generation: int = 0


def lifetime(token_type: TokenType) -> datetime.timedelta:
    settings = core_settings.SETTINGS
    if token_type == "access":
        return datetime.timedelta(minutes=settings.AUTH_ACCESS_TOKEN_EXPIRE_MINUTES)
    return datetime.timedelta(days=settings.AUTH_REFRESH_TOKEN_EXPIRE_DAYS)


def create_token(username: str, token_type: TokenType, generation: int = 0) -> str:
    now = datetime.datetime.now(datetime.UTC)
    return jwt.encode(
        {
            "sub": username,
            "type": token_type,
            "iat": now,
            "exp": now + lifetime(token_type),
            "jti": uuid.uuid4().hex,
            "gen": generation,
        },
        core_settings.SETTINGS.AUTHJWT_SECRET_KEY,
        algorithm=ALGORITHM,
    )


def decode_token(token: str, expected_type: TokenType) -> TokenClaims:
    try:
        claims = jwt.decode(
            token,
            core_settings.SETTINGS.AUTHJWT_SECRET_KEY,
            algorithms=[ALGORITHM],
            options={"require": ["sub", "exp", "type"]},
        )
    except jwt.PyJWTError as error:
        raise TokenError(str(error)) from error

    if claims["type"] != expected_type:
        raise TokenError(f"Not a {expected_type} token")
    return TokenClaims(
        username=claims["sub"],
        type=claims["type"],
        expires=datetime.datetime.fromtimestamp(claims["exp"], datetime.UTC),
        jti=claims.get("jti", ""),
        generation=claims.get("gen", 0),
    )


# How long a contribution note is good for: a draft may wait a working day for its save
CONTRIBUTION_LIFETIME = datetime.timedelta(hours=24)


@dataclasses.dataclass
class ContributionClaims:
    username: str
    # The item whose draft the user changed, and the version it had when they began
    head: uuid.UUID
    version: int
    expires: datetime.datetime


def create_contribution(
    username: str, head: uuid.UUID, version: int
) -> tuple[str, datetime.datetime]:
    """A note that this user contributes to a draft of this head from this version, and when it runs out"""
    now = datetime.datetime.now(datetime.UTC).replace(microsecond=0)
    expires = now + CONTRIBUTION_LIFETIME
    note = jwt.encode(
        {
            "sub": username,
            "type": "contribution",
            "iat": now,
            "exp": expires,
            "head": str(head),
            "ver": version,
        },
        core_settings.SETTINGS.AUTHJWT_SECRET_KEY,
        algorithm=ALGORITHM,
    )
    return note, expires


def decode_contribution(note: str) -> ContributionClaims:
    try:
        claims = jwt.decode(
            note,
            core_settings.SETTINGS.AUTHJWT_SECRET_KEY,
            algorithms=[ALGORITHM],
            options={"require": ["sub", "exp", "type", "head", "ver"]},
        )
        if claims["type"] != "contribution":
            raise TokenError("Not a contribution note")
        return ContributionClaims(
            username=claims["sub"],
            head=uuid.UUID(claims["head"]),
            version=int(claims["ver"]),
            expires=datetime.datetime.fromtimestamp(claims["exp"], datetime.UTC),
        )
    except (jwt.PyJWTError, ValueError, TypeError) as error:
        raise TokenError(str(error)) from error
