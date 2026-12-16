"""Zotero for Pangloss: a library kept in the database, one way (implementation_docs/zotero.md)"""

lazy from pangloss_zotero.client import ZoteroAuthError, ZoteroClient, ZoteroError

from pangloss_zotero.item_types import ZoteroItemType, ZoteroMeta
from pangloss_zotero.models import ZoteroBacked, ZoteroLibrary, ZoteroObject

__all__ = [
    "ZoteroAuthError",
    "ZoteroBacked",
    "ZoteroClient",
    "ZoteroError",
    "ZoteroItemType",
    "ZoteroLibrary",
    "ZoteroMeta",
    "ZoteroObject",
]


def _install() -> None:
    from pangloss_models import hooks

    from pangloss_zotero.mapping import definition_extras

    # (which classes an item can be made into, and which the items are, told to the interface: its link action is
    # loaded only on the pages of the first)
    if definition_extras not in hooks.definition_extras:
        hooks.definition_extras.append(definition_extras)


_install()
