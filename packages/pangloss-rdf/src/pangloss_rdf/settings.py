"""The settings of `pangloss-rdf`, declared here (`pangloss_core.Setting`; implementation_docs/rdf.md, guide/rdf). The
start of the URIs of items is the core's `ENTITY_BASE_URL`"""

from pangloss_core import Setting
from pydantic import AnyUrl

HTML_URL: Setting[AnyUrl | None] = Setting(
    "RDF_HTML_URL",
    AnyUrl | None,
    None,
    "Where a browser asking for an item's URI is sent (the interface); None: it is given the RDF",
)
ONTOLOGY_URL: Setting[AnyUrl | None] = Setting(
    "RDF_ONTOLOGY_URL",
    AnyUrl | None,
    None,
    "Where the project's classes and properties are; None: `ontology/` under ENTITY_BASE_URL",
)
CORE_URL: Setting[AnyUrl | None] = Setting(
    "RDF_CORE_URL",
    AnyUrl | None,
    None,
    "Where the structural terms (Edge, inSpace...) are, if shared with other projects; None: the project's own, "
    "beside its ontology",
)
PREFIX: Setting[str | None] = Setting(
    "RDF_PREFIX",
    str | None,
    None,
    "The prefix of the project's ontology; None: made from PROJECT_NAME",
)
CORE_PREFIX = Setting(
    "RDF_CORE_PREFIX", str, "core", "The prefix of the structural terms"
)
LICENSE: Setting[AnyUrl | None] = Setting(
    "RDF_LICENSE", AnyUrl | None, None, "The licence of the data, said of the dataset"
)
DUMP_URL: Setting[AnyUrl | None] = Setting(
    "RDF_DUMP_URL",
    AnyUrl | None,
    None,
    "Where a dump of every item can be downloaded, said of the dataset",
)
EXPOSE_USERS = Setting(
    "RDF_EXPOSE_USERS",
    bool,
    True,
    "Whether usernames are in the provenance of an item",
)
REFERENCED_BY_LIMIT = Setting(
    "RDF_REFERENCED_BY_LIMIT",
    int,
    1000,
    "The most `core:referencedBy` of an entity, for each incoming field (no more than 500 are read of each)",
)
