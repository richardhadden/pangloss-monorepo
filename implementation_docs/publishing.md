# Publishing the packages

🚧 The release script is written and has not been used: nothing is on PyPI. This is how a release is made, what the
script checks, and what is still to decide before the first one.

## What is released

Every package under `packages/` is released by itself, all at one version (33 packages at 0.1.0 on 2026-12-09), and
each requires the others at exactly that version. `pangloss-framework` has no code of its own: it depends on all the
others, so `pip install pangloss-framework` is Pangloss in one install. `packages/pydantic-meta-kit` is a clone of
another repository, outside the workspace, and is not released (the copy in use is `pangloss_models.meta_kit`).

A client of a project's API (the generated SDK) needs three of them and nothing else of Pangloss: **`pangloss-core`,
`pangloss-models`, `pangloss-sdk`** (with `pydantic`, `frozendict`, `httpx2`, `pydantic-settings` and what they need;
`pangloss-sdk[keyring]` adds `keyring`). The generated package depends on `pangloss-sdk==<the version the server
has>`, so a server and its clients must be on versions that exist on the index.

Until a release is made, install from this repository (a path, or
`git+https://github.com/richardhadden/pangloss-monorepo#subdirectory=packages/pangloss-sdk`, and the same for the
other two), or set `SDK_REQUIREMENT` in the project's settings to the requirement the generated package should have.

## The script

`scripts/release.py` (its docstring has the detail):

```bash
uv run scripts/release.py version            # the version of every package, and whether they agree
uv run scripts/release.py bump 0.2.0         # set every package to 0.2.0 (then `uv lock`); commit it yourself
uv run scripts/release.py build              # build HEAD into dist/release-<version>/ and check what was built
uv run scripts/release.py publish            # a dry run of the upload of what `build` made
uv run scripts/release.py publish --test     # upload to TestPyPI (UV_PUBLISH_TOKEN = a TestPyPI token)
uv run scripts/release.py publish --pypi     # upload to PyPI (UV_PUBLISH_TOKEN = a PyPI token)
```

- **One version for all.** The workspace's `pyproject.toml` files name each other plainly (`"pangloss-core"`); the
  exact pins (`pangloss-core==0.2.0`) are written only in the scratch copy that is built, so the repository is not
  changed by a release.
- **`build` works from the committed tree** (`git archive HEAD`), so what is untracked is never packed. It checks the
  files of every wheel and sdist (nothing that should not be there, the pins in the metadata), installs every wheel
  into a fresh environment, imports every package and runs `pangloss --help`.
- **From `main` only.** `build` from HEAD and the uploads refuse on any other branch, and an upload refuses a build
  that was not made from the current HEAD. `build --working-tree` and the dry run of `publish` work anywhere.
- **`publish` uploads in the order of the dependencies** and asks the index first whether the version is there, so a
  release that stopped half way can be run again. An upload cannot be replaced: a mistake is a new version.

## Decided

- **The licence is MIT**: `LICENCE.txt` at the root and in every package, `license = "MIT"` and `license-files` in
  every `pyproject.toml` (2026-12-01).
- **Versions are in lockstep**, pinned to each other at a release (above).

## Before the first upload

- **Names.** `pangloss-*` on PyPI are permanent once taken: check they are free, or use a private index.
- **A trial on TestPyPI** (`publish --test`), and an install from it in a new environment.
- **READMEs** of `pangloss-core`, `-models`, `-memgraph`, `-users` and `-sdk` are a few lines: each is the page of
  its package on the index.
- **`pydantic-meta-kit`** is vendored as `pangloss_models.meta_kit`: its repository states no licence (none in its
  `pyproject.toml`, no licence file), so say what the copy is under.
- **`pangloss new-project`** writes `dependencies = ["pangloss-framework"]` (2026-12-17). Run from a checkout
  (`scaffold.checkout_root`: a directory above `pangloss_cli` with `packages/pangloss-framework` and a uv workspace),
  it adds `[tool.uv.sources] pangloss-framework = { path = "<checkout>/packages/pangloss-framework", editable = true }`;
  uv finds the framework's other packages through that package's own workspace sources (tried with `uv lock`). Once
  the packages are on an index, a project made from an installed `pangloss` gets no sources, and the getting-started
  guide's "use a checkout" can go.
- **The add-ons and the server** (2026-12-17, from the smoke test of 2026-11-06, point 1): `pangloss-admin`,
  `-calendar`, `-criteria`, `-derived`, `-history`, `-rdf`, `-review`, `-typology`, `-vectors` and `-zotero` have
  `pangloss-api` as the extra `server`, not a dependency (only their `api.py` imports it; `pangloss-framework`
  depends on `pangloss-api` itself), so an SDK client installs their models without the API; `pangloss-library`
  and `pangloss-names` never depended on it, and no longer reach it through `-derived` and `-vectors`. Checked by
  `pangloss-sdk-server/tests/test_addons_without_the_api.py`. Not yet: `pangloss-reconcile` still depends on it
  (only its `api.py` imports it, so the same change would be clean); the add-ons' other dependencies
  (`pangloss-cypher`, `pangloss-users`, `fastapi`) are still plain ones. A built SDK's `requires` still leaves out
  every `pangloss*` package but `pangloss-sdk` (`pangloss_sdk_server.builder.requirements_for`): listing the add-ons
  there waits for them to be on an index.
