"""The settings of `pangloss-vectors`, declared here (`pangloss_core.Setting`) and read from the project's settings
object with these defaults (implementation_docs/similarity-build-plan.md):

- `VECTORS_PROFILES`: a weight for each part, by profile (`{"default": {"graph": 1, "class": 0.1}}`); read and
  checked by `parts.profiles`, at `initialise()`. Without it, `"default"` is every registered part at its own weight.
- `VECTORS_OVERFETCH` (4): a search asks the vector index for this many times the hits it wants, since some of
  those it gives are of items the reader may not see, or that were deleted since. An int of 1 or more.
- `VECTORS_EXACT_UP_TO` (20,000): a search of a profile with at most this many vectors in use reads them all and
  scores each (exact), and does not ask the vector index, which on Memgraph leaves out items whose vectors repeat
  (`search.py`, "Exact while it is small"). Above it the index is asked. A whole number of 0 or more; 0: always
  the index.
- `VECTORS_GRAPH_SEES` (`"everyone"`): what the graph a vector is computed from holds. `"everyone"`, the cautious
  default: only what a reader who is not logged in may see (no unpublished documents, no candidates with
  `seen_by: "logged_in"`). `"logged_in"`: everything that is not deleted, as soon as it is written. Search results
  are cut to what the reader may see either way, but with `"logged_in"` what they cannot see has shaped the vectors
  (implementation_docs/graph-embeddings.md, "The joined graph, as now proposed").
- `VECTORS_MIGRATIONS_APP` (none): the installed app whose migrations make the vector indexes of the profiles. Without
  it, the app that holds the most classes of documents and entities outside the `pangloss_*` packages; read by
  `structure.project_app`.
- `VECTORS_CLASS_DECAY` (0.5): how much of a class the class part gives each class above it (`class_part.py`): the
  class's parent at this, the parent's parent at its square, and so on. A number from 0 (no hierarchy: only the class
  itself) to 1 (every class above counts as the class itself).
- `VECTORS_WORKER_IN_SERVER` (true): the worker that keeps the vectors current after writes runs in the server, as a
  background task (`api.py`); false to run it in a process of its own, `pangloss vectors worker`.
- `VECTORS_REBUILD_AFTER` (none): a number of stale vectors (written approximately, or left out of date, by a refresh
  past a part's cap) past which the worker starts a rebuild of the part: the admin job `vectors_rebuild` if
  `pangloss_admin` is installed, or else the rebuild itself, in the worker. None: a rebuild is started by hand.
- `VECTORS_EXCLUDE` (none): classes of documents or entities, by name, whose items have no vectors, nor those of the
  classes below them: the project's last word, over a class's own `VectorsMeta` (`meta.included`).
- `VECTORS_INCLUDE` (none): the documents that stand in for an entity (`hooks.stand_ins`: review's `Unreconciled`)
  have no vectors unless this names them (or a class above them). Both lists are checked at `initialise()`
  (`meta.check_settings`).
- `VECTORS_ENTITIES_LISTED_FROM` (0.95): the least similarity at which the section "Similar" of an **entity's** page
  lists an item; with nothing that near, the page has no such section. On an entity's page only what is nearly the
  same is worth showing (a likely duplicate); a document's page lists everything. A number from 0 (everything, as on
  a document's page) to 1, or None: no section on any entity's page. A class says its own with
  `VectorsMeta(listed_from=...)` (`meta.listed_from`). It changes what the page shows, not the vectors nor what the
  route finds.
"""

from typing import Any, Literal

from pangloss_core import Setting
from pangloss_models.exceptions import PanglossInitialisationError

PROFILES: Setting[dict[str, dict[str, float]] | None] = Setting(
    "VECTORS_PROFILES",
    dict[str, dict[str, float]] | None,
    None,
    "A weight for each part, by profile; without it, 'default' is every registered part at its own weight",
)
OVERFETCH = Setting(
    "VECTORS_OVERFETCH",
    int,
    4,
    "How many times the hits it wants a search asks the vector index for",
)
EXACT_UP_TO = Setting(
    "VECTORS_EXACT_UP_TO",
    int,
    20_000,
    "A search of a profile with at most this many vectors is an exact scan, not the vector index (0: always the "
    "index)",
)
GRAPH_SEES = ("everyone", "logged_in")
SEES: Setting[str] = Setting(
    "VECTORS_GRAPH_SEES",
    Literal["everyone", "logged_in"],
    "everyone",
    "What the graph the vectors are computed from holds: what everyone may see, or all that is not deleted",
)
MIGRATIONS_APP: Setting[str | None] = Setting(
    "VECTORS_MIGRATIONS_APP",
    str | None,
    None,
    "The installed app whose migrations make the vector indexes of the profiles (None: the project's app with the "
    "most classes)",
)
CLASS_DECAY = Setting(
    "VECTORS_CLASS_DECAY",
    float,
    0.5,
    "How much of a class the class part gives each class above it, from 0 to 1",
)
WORKER_IN_SERVER = Setting(
    "VECTORS_WORKER_IN_SERVER",
    bool,
    True,
    "Whether the worker that keeps the vectors current runs in the server (False: `pangloss vectors worker`)",
)
REBUILD_AFTER: Setting[int | None] = Setting(
    "VECTORS_REBUILD_AFTER",
    int | None,
    None,
    "How many stale vectors of a part make the worker start its rebuild (None: a rebuild is started by hand)",
)
EXCLUDE: Setting[list[str] | None] = Setting(
    "VECTORS_EXCLUDE",
    list[str] | None,
    None,
    "Classes, by name, whose items (and those of the classes below them) have no vectors",
)
INCLUDE: Setting[list[str] | None] = Setting(
    "VECTORS_INCLUDE",
    list[str] | None,
    None,
    "The documents that stand in for an entity, by class, that have vectors all the same",
)
ENTITIES_LISTED_FROM: Setting[float | None] = Setting(
    "VECTORS_ENTITIES_LISTED_FROM",
    float | None,
    0.95,
    "The least similarity at which 'Similar' on an entity's page lists an item (None: no section there)",
)


def _settings(settings: Any) -> Any:
    if settings is not None:
        return settings
    from pangloss_core import settings as core_settings

    return core_settings.__dict__.get("SETTINGS")


def overfetch(settings: Any = None) -> int:
    """`VECTORS_OVERFETCH`: how many times the hits wanted a search asks the vector index for (4)"""
    value = OVERFETCH.get(_settings(settings))
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise PanglossInitialisationError(
            f"VECTORS_OVERFETCH is a whole number of 1 or more (how many times the hits wanted a search asks the "
            f"vector index for), not {value!r}"
        )
    return value


def exact_up_to(settings: Any = None) -> int:
    """`VECTORS_EXACT_UP_TO`: the most vectors in use a profile has for a search of it to be an exact scan, and not
    through the vector index (20,000; 0: always the index)"""
    value = EXACT_UP_TO.get(_settings(settings))
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise PanglossInitialisationError(
            f"VECTORS_EXACT_UP_TO is a whole number of 0 or more (the most vectors a profile has for a search of it "
            f"to read them all, and not ask the vector index; 0: always the index), not {value!r}"
        )
    return value


def graph_sees(settings: Any = None) -> Literal["everyone", "logged_in"]:
    """`VECTORS_GRAPH_SEES`: what the graph the vectors are computed from holds, `"everyone"` (the default) or
    `"logged_in"`"""
    value = SEES.get(_settings(settings))
    if value == "everyone":
        return "everyone"
    if value == "logged_in":
        return "logged_in"
    raise PanglossInitialisationError(
        f"VECTORS_GRAPH_SEES is 'everyone' or 'logged_in' (what the graph the vectors are computed from holds), "
        f"not {value!r}"
    )


def class_decay(settings: Any = None) -> float:
    """`VECTORS_CLASS_DECAY`: what the class part gives a parent class, against 1 for the class itself (0.5)"""
    value = CLASS_DECAY.get(_settings(settings))
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not 0 <= value <= 1
    ):
        raise PanglossInitialisationError(
            f"VECTORS_CLASS_DECAY is a number from 0 to 1 (what the class part gives a parent class, against 1 for "
            f"the class itself), not {value!r}"
        )
    return float(value)


def rebuild_after(settings: Any = None) -> int | None:
    """`VECTORS_REBUILD_AFTER`: how many stale vectors of a part make the worker start its rebuild (None: never)"""
    value = REBUILD_AFTER.get(_settings(settings))
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise PanglossInitialisationError(
            f"VECTORS_REBUILD_AFTER is a whole number of 0 or more (how many stale vectors of a part make the worker "
            f"start its rebuild), or None, not {value!r}"
        )
    return value


def worker_in_server(settings: Any = None) -> bool:
    """`VECTORS_WORKER_IN_SERVER`: whether the worker runs in the server (true)"""
    return bool(WORKER_IN_SERVER.get(_settings(settings)))


def entities_listed_from(settings: Any = None) -> float | None:
    """`VECTORS_ENTITIES_LISTED_FROM`: the least similarity at which "Similar" on an entity's page lists an item (0.95;
    None: no section there)"""
    value = ENTITIES_LISTED_FROM.get(_settings(settings))
    if value is None:
        return None
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not 0 <= value <= 1
    ):
        raise PanglossInitialisationError(
            f"VECTORS_ENTITIES_LISTED_FROM is a number from 0 to 1 (the least similarity at which the section "
            f"'Similar' of an entity's page lists an item), or None (no section there), not {value!r}"
        )
    return float(value)


def _names(setting: Setting[list[str] | None], settings: Any) -> list[str]:
    value = setting.get(_settings(settings))
    if value is None:
        return []
    if not isinstance(value, (list, tuple)) or not all(
        isinstance(name, str) for name in value
    ):
        raise PanglossInitialisationError(
            f"{setting.name} is a list of the names of classes of documents or entities (['Note']), not {value!r}"
        )
    return list(value)


def vectors_exclude(settings: Any = None) -> list[str]:
    """`VECTORS_EXCLUDE`: the classes, by name, whose items (and those of the classes below them) have no vectors"""
    return _names(EXCLUDE, settings)


def vectors_include(settings: Any = None) -> list[str]:
    """`VECTORS_INCLUDE`: the stand-ins' documents, by name, that have vectors all the same"""
    return _names(INCLUDE, settings)
