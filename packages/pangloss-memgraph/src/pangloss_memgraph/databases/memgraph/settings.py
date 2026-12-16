from typing import ClassVar

from pangloss_core import DatabaseSettings


class MemgraphDatabaseSettings(DatabaseSettings):
    # (the password, and the address, which may carry a user and password: never shown)
    secret_settings: ClassVar[frozenset[str]] = frozenset({"DB_URL", "DB_PASSWORD"})

    DB_URL: str
    DB_USERNAME: str
    DB_PASSWORD: str
    DATABASE_NAME: str
