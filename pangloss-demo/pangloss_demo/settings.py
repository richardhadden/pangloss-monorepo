"""Settings for pangloss_demo.

Values can also be set in the environment, or in the `.env` file next to
`pyproject.toml` (which is not for version control). `AUTHJWT_SECRET_KEY`, which signs
login tokens, is set there.
"""

from typing import Annotated

from pangloss_core import BaseSettings
from pangloss_memgraph import MemgraphDatabaseSettings
from pydantic import AnyHttpUrl
from pydantic_settings import NoDecode


class Settings(BaseSettings[MemgraphDatabaseSettings]):
    PROJECT_NAME: str = "pangloss_demo"
    # The sites that may use the API from a browser: the frontend, here as the dev
    # server of Vite or SvelteKit runs (add the real address when it is deployed)
    BACKEND_CORS_ORIGINS: Annotated[list[str], NoDecode] = ["http://localhost:5173"]

    # The packages whose commands and models are used, and your own apps (made with
    # `pangloss new-app <name>`, which adds them here)
    INSTALLED_APPS: list[str] = [
        "pangloss_memgraph",
        "pangloss_users",
        "pangloss_api",
        "pangloss_dates",
        "pangloss_calendar",
        "pangloss_typology",
        "pangloss_review",
        "pangloss_derived",
        "pangloss_library",
        "pangloss_criteria",
        # (similarity: the section "Similar" on every item's page; `pangloss vectors rebuild` after `populate.py`)
        "pangloss_vectors",
        "pangloss_fastrp",
        # (the name part: a search by a name, `pangloss names search "Wido" --type Person`, in the profile "who")
        "pangloss_names",
        # (reconciliation: the candidates of a mention not yet identified, in review's dialog, and the worker that
        # suggests who it is, as the toolchain user `pangloss-reconcile`; `pangloss reconcile suggest`)
        "pangloss_reconcile",
        # (the time part: the dates of a document, in the profile "when", for the other reports of an event)
        "pangloss_dates_vectors",
        # (comparison of statements: the section "Compared" on a statement's page, the page of two side by side, and
        # "Similar" labelled by how each statement stands to this one)
        "pangloss_compare",
        # (network graphs: the link "Network" in the console of a person's page, the graph of the derived edges
        # between people two edges out, drawn with Sigma.js; nothing is stored, each graph is read when asked for)
        "pangloss_network",
        "demo_app",
        "pangloss_interface",
        "pangloss_history",
        "pangloss_sdk_server",
        "pangloss_zotero",
        "pangloss_rdf",
        "pangloss_admin",
    ]

    STORAGE: str | None = "pangloss_memgraph:storage"
    DATABASE: MemgraphDatabaseSettings = MemgraphDatabaseSettings(
        # (the Memgraph container for the demo: `pangloss-memgraph-demo`; port 7687 is
        # the one the tests of the packages use, and clear)
        DB_URL="bolt://localhost:7688",
        DB_USERNAME="test",
        DB_PASSWORD="test",
        DATABASE_NAME="memgraph",
    )

    # The sources are medieval: Julian dates, a start that is not known is not earlier than 700, and an end that is
    # not known not later than 900 (the padding of doubt is left at its defaults)
    DATES_DEFAULT_CALENDAR: str = "julian"
    DATES_EARLIEST_YEAR: int = 700
    DATES_OPEN_END_YEAR: int = 900
    CALENDAR_DEFAULT: str = "julian"
    CALENDAR_FIRST_YEAR: int = 730
    CALENDAR_LAST_YEAR: int = 830
    # The date fields the calendar's days list (`Class.field`; a class's subclasses too)
    CALENDAR_FIELDS: list[str] | None = ["Statement.date", "Source.written"]

    # Derived (`pangloss_derived`): the user the worker writes derived documents as
    DERIVED_USER: str = "demo-derived"

    # Similarity (`pangloss_vectors`). "default" is not given, so it stays the parts at their own weights (the graph
    # at 1, the class at 0.1). "who" is for finding a person by name: the name first, and a little of the graph, the
    # company a person keeps (much graph puts a person's family, who share the surname, before the person). "when" is
    # for the other reports of an event: the default's parts at their own weights, and the time part
    # (`pangloss_dates_vectors`) at 0.5: the other reports of an event near, and the years of one that recurs apart.
    # "what_happened" is the network of what the sources say happened (the part "actual", `pangloss_fastrp`: a
    # statement weighed by what the walk says of it, a denied one not at all)
    VECTORS_PROFILES: dict[str, dict[str, float]] = {
        "who": {"name": 1, "graph": 0.25},
        "when": {"graph": 1, "class": 0.1, "time": 0.5},
        "what_happened": {"actual": 1, "class": 0.1},
    }
    # The editors' notes have no vectors; a mention not yet identified (review's `Unreconciled`) has, so that "Similar"
    # lists the mentions like it
    VECTORS_EXCLUDE: list[str] = ["ResearchNote"]
    VECTORS_INCLUDE: list[str] = ["Unreconciled"]
    # The table of given-name variants of the name part (`pangloss_names`), beside this file: a canonical form and
    # its variants on each line
    NAMES_VARIANTS: str | None = "name_variants.csv"
    # Reconciliation (`pangloss_reconcile`): candidates are found by the profile "who" (the name and the graph), and
    # the worker's suggestions are judged by the demo's own judge before they are written
    RECONCILE_PROFILE: str | None = "who"
    RECONCILE_SUGGEST_WITH: str | None = "demo_app.judges:judge"
    # Comparison (`pangloss_compare`): the profile of the entities near those a statement names, for the pairs that
    # are one event if two entities are one ("If these are the same person"); the same as reconciliation's, said
    COMPARE_PROFILE: str | None = "who"
    # (a fitted model is used from 10 judgements of one kind of pair: low, so that the demo's data shows learning)
    COMPARE_LEARN_FROM: int = 10

    INTERFACE_LANGUAGES: list[str] = ["en", "de", "fr"]
    ENTITY_BASE_URL: AnyHttpUrl = AnyHttpUrl("http://pangloss-demo-rdf.com/entity/")
    # RDF (`pangloss_rdf`): where a person's browser is sent for an item's page (the interface), the licence of the
    # data, and the prefix of the project's ontology
    RDF_HTML_URL: AnyHttpUrl | None = AnyHttpUrl("http://localhost:5173")
    RDF_LICENSE: AnyHttpUrl | None = AnyHttpUrl("https://creativecommons.org/licenses/by/4.0/")
    RDF_PREFIX: str | None = "carol"

    # (no default: it is read from the environment or `.env`)
    AUTHJWT_SECRET_KEY: str

    # Zotero (`pangloss_zotero`): an API key from https://www.zotero.org/settings/keys, read
    # from the environment or `.env`, and the libraries to keep, as "users/N" or "groups/N".
    # With no key or no library the server does not watch Zotero
    ZOTERO_API_KEY: str | None = None
    ZOTERO_LIBRARIES: list[str] = []


Settings()
