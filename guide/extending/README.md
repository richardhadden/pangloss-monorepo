# Extending Pangloss: what an app or an add-on can hook into

An **app** is a Python package named in `INSTALLED_APPS`. Your project's own apps hold your models; the optional
packages (`pangloss-review`, `pangloss-history`, `pangloss-vectors`, ...) are apps too, and they add what they do in
the same ways as yours can. This page lists those ways, each with a short example taken from a real package (the
file is named, so you can read the whole of it).

**The rule: the core knows nothing of the optional packages.** `pangloss-models`, `pangloss-api`, `pangloss-cli` and
the interface's core never import an add-on, nor name one. An add-on puts itself in: it declares a file the core
looks for in every installed app, or appends a function to one of the lists in `pangloss_models.hooks`, or registers
a `Meta` slot. So does your app. If you find yourself wanting the core to know about your package, there is a hook
missing: add the hook, not the knowledge.

Two habits the packages keep:

- **Register once.** An app's `__init__.py` usually has an `_install()` (or `install()`) that appends its functions,
  each only if it is not there already (`if f not in hooks.after_write: hooks.after_write.append(f)`), and calls it
  at import. Importing twice then does no harm.
- **Import late what only a server has.** A hook that needs the database driver, FastAPI or `pangloss_api` imports it
  inside the function, so that an SDK client can import your models without them (a test checks this for the
  framework's apps: `pangloss-sdk-server/tests/test_addons_without_the_api.py`).

## Files the core looks for in an app

| File | Who reads it | What it declares |
|---|---|---|
| `models.py` | the CLI and the server, before `initialise()` | your models |
| `migrations/` | `makemigrations`, `migrate` | the app's migrations |
| `settings.py` | the settings, at `initialise()` | `Setting`s at the module's top level |
| `api.py` | the API | `router` (routes), `configure_app(app, settings)` (middleware, background tasks) |
| `cli.py` | `pangloss` | `cli`, a `typer.Typer`: `pangloss <name> ...` |
| `checks.py` | `pangloss check --database` | `database_checks`, checks that read the database |
| `admin.py` | `pangloss-admin` | `jobs`, long work started from `/admin` |
| `interface/` | `pangloss interface ...` | an interface module, with a manifest |
| `labels.py` | label templates | formatters (`{"date": format_date}`) |
| `derived.py` | `pangloss-derived` | rules that derive relations |

### `settings.py`: settings of your own

```python
# packages/pangloss-network/src/pangloss_network/settings.py
MAX_NODES = Setting(
    "NETWORK_MAX_NODES", int, 1000, "The most nodes of a graph, the ego among them"
)
```

Read it with `MAX_NODES.get(settings)`. It is checked against its type at `initialise()` and listed by
`pangloss settings`; `secret=True` for a key or a password ([Settings](../settings/README.md)).

### `api.py`: routes, and work kept running beside the server

```python
# packages/pangloss-criteria/src/pangloss_criteria/api.py
router = APIRouter(prefix="/api/criteria", tags=["criteria"])

def configure_app(app: FastAPI, settings: Any) -> None:
    if WORKER_IN_SERVER.get(settings):
        app.state.background_tasks.append(BackgroundTask("criteria", worker.run))
```

The routes show in `pangloss openapi` like the core's. A `BackgroundTask` is restarted with a backoff if it fails.

### `cli.py`: commands

```python
# packages/pangloss-vectors/src/pangloss_vectors/cli.py
cli = typer.Typer(
    name="vectors",
    help="Similarity: the vectors of documents and entities, their rebuild and status",
    no_args_is_help=True,
)
```

Each `@cli.command()` is then `pangloss vectors <command>`. List new commands in [the command list](../cli.md):
a test fails if a command or an option is missing there.

### `checks.py`: what `pangloss check --database` says

```python
# packages/pangloss-vectors/src/pangloss_vectors/checks.py
async def rebuild_due() -> list[Diagnostic]:
    from pangloss_vectors.status import status

    return rebuild_due_diagnostics(await status())

database_checks = [rebuild_due]
```

Each check is an async function that takes nothing and gives `Diagnostic`s or strings (a string is a warning). They
run only with `pangloss check --database`, with the database connected, and never at import. A check that raises is
reported as an error naming it. (`pangloss_criteria/checks.py` is the other example.)

### `admin.py`: jobs on the admin page

```python
# packages/pangloss-rdf/src/pangloss_rdf/admin.py
jobs = [
    JobKind(
        "rdf_dump",
        run_dump,
        options=(Choice("format", ("nq", "trig", "ttl"), "nq"), Flag("compress", True)),
    )
]
```

(Shortened: the file has three more flags.) Each job runs in a process of its own and reports progress through its
`JobContext`. Work too heavy for the server's event loop belongs here, not in a `BackgroundTask`
([Admin](../admin/README.md)).

### `interface/`: an interface module

```ts
// packages/pangloss-network/src/pangloss_network/interface/src/index.ts
export default defineModule({
  name: "pangloss_network",
  places: ["networkEdge"],
  components: { NetworkPage: () => import("./components/NetworkPage") },
  routes: [{ path: "/network/:type/:id", component: "NetworkPage" }],
  consoleActions: { Network: () => import("./components/NetworkLink") },
});
```

A manifest can fill these places in the core's pages: `routes`, `consoleActions` (the console of an item's page),
`itemSections` and `itemNotices` (an item's page), `incomingViews`, `newItemActions`, `newItemFields`,
`editItemFields`, `partActions`, `resultMarks`, `listLabels`, `listFilters`, `collapseRules`, `labelFormatters`,
`userHref`, `notOffered`, and the places of other modules (`slots`). With `places` it opens places of its own, for
other modules to fill: `pangloss_derived` fills `networkEdge`. The full list is the type `ModuleManifest`
(`interface-core/src/types/modules.ts`; [the reference](../../implementation_docs/interface-modules-implementation.md)).

## Hooks in `pangloss_models`

### A `Meta` slot: an option on a model class

```python
# packages/pangloss-review/src/pangloss_review/meta.py
SLOT = "_review_meta"

@dataclasses.dataclass(frozen=True)
class ReviewMeta(MetaOptions):
    reviewable: bool = False
    allow_unreconciled: bool = False

register_meta_slot(SLOT, ReviewMeta)
```

(Shortened: `ReviewMeta` has a third option.) A project then writes `_review_meta = ReviewMeta(reviewable=True)` on
a class. The option is typed and inherited by subclasses. A slot that no installed app registered is a warning at
`initialise()`.

### `hooks.definition_extras`: telling the interface about a class

```python
# packages/pangloss-network/src/pangloss_network/meta.py, registered in its __init__.py
def definition_extras(model: type) -> dict[str, Any]:
    views = views_of(model)
    if not views:
        return {}
    return {"network": [...]}  # (each view: its name, kind, hops)
```

What it gives goes in the model's `extras` in the export, which the interface module reads (`extras.network`). Give
`{}` for every class it does not concern. Here is the same idea in a few lines that run without a database (checked
2026-12-17):

```python
import dataclasses
from typing import Any

from pangloss_interface.meta import export_definitions
from pangloss_models import Entity, hooks, initialise, register_meta_slot
from pangloss_models.meta_options import MetaOptions


@dataclasses.dataclass(frozen=True)
class MapMeta(MetaOptions):
    shown: bool = False


register_meta_slot("_map_meta", MapMeta)


def definition_extras(model: type) -> dict[str, Any]:
    meta = getattr(model, "_map_meta", None)
    return {"onMap": True} if meta is not None and meta.shown else {}


hooks.definition_extras.append(definition_extras)


class Place(Entity):
    _map_meta = MapMeta(shown=True)


class Person(Entity):
    pass


initialise(bind_database=False)
models = export_definitions()["models"]
print(models["Place"]["extras"], "extras" in models["Person"])  # {'onMap': True} False
```

### Write events: `hooks.after_write` and `hooks.in_write`

```python
# packages/pangloss-history/src/pangloss_history/listener.py
def install() -> None:
    """Listen to writes (once)"""
    if on_write not in hooks.after_write:
        hooks.after_write.append(on_write)
```

An `after_write` listener is given a `WriteEvent` (`op`, `model`, `id`, `version`, `user`, `at`, the `payload`, and
more: `hooks.WriteEvent`) after the write has been committed. It must be quick; queue the work. `in_write` functions run *inside* the write's transaction:
`async def in_write(tx, op, model, id)` (`pangloss_criteria/__init__.py`). They may run twice if the transaction is
retried, so they must only do what can be done twice; one that raises fails the write.

### `hooks.cited_through`: classes a citation may be resolved to

```python
# packages/pangloss-derived/src/pangloss_derived/__init__.py
def cited_through_classes() -> list[str]:
    from pangloss_derived.citing import classes_inside

    return sorted(classes_inside())

hooks.cited_through.append(cited_through_classes)
```

This is for an app that also uses `hooks.resolve_citation` to replace a [citation](../citations/README.md) with a
"basis" (what a derived document rests on). It names the classes such a basis can be of, which may be classes the
`Cites` field does not name. Anything that must know them before a write reads them (`pangloss-criteria` does) through
`hooks.cited_through_classes()`.

### `hooks.stand_ins`, and `unknowns_of`

```python
# packages/pangloss-review/src/pangloss_review/meta.py
STAND_IN = hooks.StandIn(
    document=UNRECONCILED,
    stands_for=allows_unreconciled,
    check=check_unreconciled,
    refused_by=NoUnreconciled,
    named_type="unreconciled_type",
)
```

A stand-in is a document class that a relation to an entity accepts in place of the entity (review's
`Unreconciled`: "someone called Johann, not yet identified"). With `named_type`, it says which entity class it stands
for, and `pangloss_vectors.unknowns_of(plan)` then finds it in a write as an unknown that something should be found
for. `pangloss-reconcile` works from that list. Neither package names the other.

### Other hooks

`pangloss_models/hooks.py` has more, each with a comment that says when it is called and what it is given:
`references_not_counted`, `not_updated`, `new_head_properties`, `kept_head_properties`, `pending_work`,
`migration_changes`, `resolve_citation`, `work_marked`, `edges_of_no_field`, and `ModelRegistry.before_finalise` /
`after_finalise` (checks run at `initialise()`). Search the packages for `hooks.<name>.append` to see one in use.
