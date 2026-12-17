# Finding mistakes in your models: `pangloss check` and the language server

A type checker knows Python, not Pangloss. It cannot tell that `list[Place] | None` is refused, that `indexes=["nmae"]`
names no field, or that a model has changed since the last migration. `initialise()` can, and two tools run it for
you before anything else does:

- **`pangloss check`**, a command: what is wrong with the models, at the file and line, with no database.
- **`pangloss-lsp`**, a language server: the same in your editor, on each save, with quick fixes, completion of
  Pangloss's options, hover, and the type stubs kept up to date.

The design is in [the reference](../../implementation_docs/language-server.md).

## `pangloss check`

Run it from anywhere inside the project:

```sh
pangloss check                  # file:line:column: error: message. Exits with 1 if there is an error
pangloss check --write-stubs    # and, if the models are sound, the stubs (as `pangloss make-stubs` does)
pangloss check --json           # one line of JSON, for tools: the language server reads it
pangloss check --database       # and, if the models are sound, the installed apps' checks that read the database
```

`--database` is never the default (the language server does not use it). An installed app declares such checks in its
`checks.py`: a list `database_checks` of async functions, each giving warnings (strings) or
`pangloss_models.diagnostics.Diagnostic`s, made with the database connected:

```python
# myapp/checks.py
async def index_behind() -> list[str]:
    ...
    return ["myapp: the index is behind (`pangloss myapp reindex`)"]

database_checks = [index_behind]
```

A check that raises is reported as an error naming it, and the others are still made. `pangloss_vectors` says a rebuild
is due this way, and `pangloss_criteria` how many descriptions have criteria that no longer fit the models.

With a field that may not be optional, and a misspelt index:

```python
# people/models.py
from pangloss_models import Document, Entity


class Place(Entity):
    pass


class Person(Entity):
    _meta = Entity.Meta(indexes=["nmae"])
    name: str
    visited: list[Place] | None
```

it says

```
/…/people/models.py:11:5: error: Person.visited: an optional list of relations is not supported: `list[Place]` already may be empty (`[]`); declare the field as that
```

and exits with 1. It reports every field that is refused, but once a field is refused it stops after the fields: the
later checks (the names in `indexes`, for instance) need all the fields, so they come on the next run. With
`list[Place]`, the index:

```
/…/people/models.py:9:34: error: Person: indexes names 'nmae', which is not a field of it. Did you mean 'name'?
```

When the models are sound, it says `The models are sound`, and warns of each change that is not in a migration yet,
at the class or field that changed:

```
/…/people/models.py:8:7: warning: Not in a migration yet: Create the Entity Person (`pangloss makemigrations`)
```

Until a project's first `makemigrations`, each of its models is such a warning (the backend's app, `pangloss_memgraph`
or `pangloss_neo4j`, has migrations of its own, so the project's models are counted as new). A warning does not make it
exit with 1. Run it in CI, or before `makemigrations`; it needs no database and reads none.

## The language server

`pangloss-lsp` is started by the editor, over stdio, for Python files. It imports none of your code itself: on the
first file opened and on each save it runs `pangloss check --json --write-stubs` in the project, in a process of its
own, and shows what that says. So a broken model cannot take it down, and what it shows is what `initialise()` would
say of the files **as saved**: diagnostics come on save, not as you type.

What it gives:

- **Errors and warnings** at the field or class (or at the string, for a misspelt name), every one at once. The
  warnings include the changes not in a migration yet.
- **Quick fixes** where the correction is plain: `list[Place] | None` to `list[Place]`, `None` out of a list's items, a
  `model_config` of the class's own removed, a misspelt name to the closest real ones, a misspelt `_x_meta` slot to the
  nearest registered one, and some of the semantic spaces' and `pangloss-library`'s refusals. A fix is offered only if
  the text is still what was saved.
- **Fresh stubs.** After each save with no error the `.pyi` stubs are written again, so `Person.Create(...)` completes
  in your type checker without `pangloss make-stubs`.
- **Hover** on a field's name: what it is to Pangloss (a value on the node, or a relation and its edge back; its type in
  `Create`, and whether it is required). On a model's name: its kind, its docstring, the classes above it, its indexes,
  and fields that can hold it. On an option's name (`indexes=`): what the option does.
- **Completion** of the options of every `Meta`, of `RelationConfig`, `FieldBinding` and the `_x_meta` slots of the
  installed apps, and of the values they take (field names in `indexes=[...]`, model names in `allowed_type_names`,
  the components of interface modules in `InterfaceMeta(item_page=...)`); of the camelCase keys of a payload dict that
  says `"type": "Person"`, and of the model names for `"type"`; of the keywords of `Person.Where(`.
- **Find references** on a model's name: the relation fields that can hold one (through the classes above it, and in
  reified relations such as `InRole[Person]`), which a type checker does not list.
- **Inlay hints**: after each relation field, the name of the edge back (`born_in: Place  ⇄ born_in_reverse`).

A hover and completion use the last run that had no error, so they work while the file you are typing in does not
parse.

## Setting it up

The server has to run in the project's own environment, since it is that Python which imports the models. Install
`pangloss-lsp` there, as a development dependency (it is also in `pangloss-framework[all]`). The project must have
`settings` under `[tool.pangloss]` in its `pyproject.toml`, as `pangloss new-project` writes it: a file outside such a
project is left alone.

The repository has two editor extensions, in `packages/pangloss-lsp/editors/`. **Neither is published**: each is
installed from the repository by hand.

| Editor | State |
|---|---|
| Zed | Installed and used |
| VS Code | Compiles; **not yet tried in VS Code** |
| Any other | Start `pangloss-lsp` over stdio for Python files, as the editor's settings say |

### Zed

1. Install Rust with `rustup`, then `rustup target add wasm32-wasip2`. Quit Zed and open it again, as it reads the
   `PATH` when it starts. If Homebrew's `rust` is installed, remove it: its `cargo` comes first on Zed's `PATH` and has
   no wasm target.
2. In the command palette, *zed: install dev extension*, and choose `packages/pangloss-lsp/editors/zed`.
3. If your Zed settings give the `language_servers` of `Python` and the list does not contain `"..."`, add `"pangloss"`
   to it. For the hints, `"inlay_hints": {"enabled": true}`.

The extension runs, in this order: the path in `"lsp": {"pangloss": {"binary": {"path": "..."}}}` of Zed's settings,
if there is one; a `pangloss-lsp` on the `PATH`; `.venv/bin/pangloss-lsp` in the folder that is open. If another
project's `pangloss-lsp` is on your `PATH`, name this one's in the settings.

### VS Code

In `packages/pangloss-lsp/editors/vscode`, run `npm install` and `npm run compile`. To try it, open that folder in VS
Code and press F5. To install it, `npx @vscode/vsce package --allow-missing-repository`, then *Extensions: Install from
VSIX* with the `.vsix` it makes. It runs the setting `pangloss.serverPath` if given, else `.venv/bin/pangloss-lsp` in a
folder of the workspace, else `pangloss-lsp` on the `PATH`.

## When it shows nothing

- Save the file: nothing is checked until then.
- Run `pangloss check` in a terminal. If the settings cannot be loaded, or an app's models cannot be imported, it says
  so there, and the editor is given the same error.
- A check that takes more than two minutes, or that fails before it can answer, is shown as one error saying so.
- After an edit that leaves a file the same size within the same second (`"nmae"` to `"name"`), Python may still use
  the file it compiled before, and the old error comes back. Delete the app's `__pycache__` and save again. (Seen while
  writing this guide, with `pangloss check` run by hand.)
- The server is found by the rules above. If the editor cannot start it, it says so when it starts.
