# /// script
# requires-python = ">=3.11"
# ///
"""Build, check and publish the Pangloss packages to PyPI.

Every package under `packages/` is released separately, all at one version (lockstep): a release is the whole set,
and each package requires the others at exactly that version (`pangloss-core==0.2.0`), which the workspace's plain
`"pangloss-core"` does not say. The pins are written only in a scratch copy: the repository is not changed.

    uv run scripts/release.py version            # the version of every package, and whether they agree
    uv run scripts/release.py bump 0.2.0         # set every package to 0.2.0 (then `uv lock`); commit it yourself
    uv run scripts/release.py build              # build HEAD into dist/release-<version>/ and check what was built
    uv run scripts/release.py publish            # a dry run of the upload of what `build` made
    uv run scripts/release.py publish --test     # upload to TestPyPI (UV_PUBLISH_TOKEN = a TestPyPI token)
    uv run scripts/release.py publish --pypi     # upload to PyPI (UV_PUBLISH_TOKEN = a PyPI token)

`build` works from the committed tree (`git archive HEAD`), so what is untracked (node_modules, caches, scratch
folders) is never packed; it warns when the working tree has changes that will be left out. It then checks the files
(nothing that should not be there, the pins in their metadata), installs every wheel into a fresh environment and
imports every package, and runs `pangloss --help`.

Releases are made from `main` only: `build` from HEAD and the uploads of `publish` (`--test`, `--pypi`) refuse on any
other branch, and an upload refuses a build that was not made from the current HEAD. `build --working-tree` and the
dry run of `publish` work anywhere: neither can reach an index.

`publish` uploads in the order of the dependencies (pangloss-core first), and asks PyPI first whether the version is
already there, so a release that stopped half way can be run again: what is uploaded is skipped.
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import urllib.error
import urllib.request
import zipfile
from email.parser import Parser
from graphlib import TopologicalSorter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKAGES = ROOT / "packages"
DIST = ROOT / "dist"

# a separate repository cloned into packages/, not a member of the workspace and not released from here
NOT_RELEASED = {"pydantic-meta-kit"}

# what must never be inside a wheel or an sdist
FORBIDDEN = re.compile(
    r"(^|/)(node_modules|__pycache__|\.vite|\.vitest-cache|mm_live|mutants|\.pytest_cache|\.ruff_cache)(/|$)"
    r"|(^|/)\.env$|\.pyc$|\.DS_Store$|\.tsbuildinfo$"
)

INDEXES = {
    "test": ("https://test.pypi.org/legacy/", "https://test.pypi.org"),
    "pypi": ("https://upload.pypi.org/legacy/", "https://pypi.org"),
}


# -- the packages --------------------------------------------------------------------------------------------------


class Package:
    def __init__(self, directory: Path):
        self.directory = directory
        self.pyproject = directory / "pyproject.toml"
        project = tomllib.loads(self.pyproject.read_text())["project"]
        self.name: str = project["name"]
        self.version: str = project["version"]
        self.module = self.name.replace("-", "_")
        self.dependencies: list[str] = list(project.get("dependencies", []))
        for extra in project.get("optional-dependencies", {}).values():
            self.dependencies.extend(extra)
        self.scripts: dict[str, str] = project.get("scripts", {})

    def own_dependencies(self, names: set[str]) -> set[str]:
        """The other released packages this one requires."""
        return {_requirement_name(d) for d in self.dependencies} & names


def _requirement_name(requirement: str) -> str:
    return (
        re.split(r"[\s\[<>=!~;@]", requirement, maxsplit=1)[0].lower().replace("_", "-")
    )


def load_packages(root: Path = PACKAGES) -> list[Package]:
    """Every released package, in the order of their dependencies (what a package requires comes before it)."""
    found = {
        p.name: p
        for p in (
            Package(d)
            for d in sorted(root.iterdir())
            if (d / "pyproject.toml").exists()
        )
        if p.name not in NOT_RELEASED
    }
    names = set(found)
    order = TopologicalSorter(
        {n: p.own_dependencies(names) for n, p in found.items()}
    ).static_order()
    return [found[n] for n in order]


def single_version(packages: list[Package]) -> str:
    versions = {p.version for p in packages}
    if len(versions) != 1:
        lines = "\n".join(f"  {p.name} {p.version}" for p in packages)
        sys.exit(
            f"The packages are not all at one version:\n{lines}\nSet them with `bump <version>`."
        )
    return versions.pop()


# -- small helpers -------------------------------------------------------------------------------------------------


def run(*args: str | Path, cwd: Path = ROOT, capture: bool = False) -> str:
    result = subprocess.run(
        [str(a) for a in args], cwd=cwd, text=True, capture_output=capture
    )
    if result.returncode != 0:
        if capture:
            sys.stderr.write(result.stdout + result.stderr)
        sys.exit(f"Failed: {' '.join(str(a) for a in args)}")
    return result.stdout if capture else ""


def say(message: str) -> None:
    print(f"\033[1m{message}\033[0m", flush=True)


def on_index(name: str, version: str, base_url: str) -> bool:
    """Whether the index already has this version of the package."""
    try:
        with urllib.request.urlopen(
            f"{base_url}/pypi/{name}/{version}/json", timeout=20
        ):
            return True
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return False
        raise


def files_of(archive: Path) -> list[str]:
    if archive.suffix == ".whl":
        with zipfile.ZipFile(archive) as z:
            return z.namelist()
    with tarfile.open(archive) as t:
        return t.getnames()


def metadata_of(wheel: Path):
    with zipfile.ZipFile(wheel) as z:
        name = next(n for n in z.namelist() if n.endswith(".dist-info/METADATA"))
        return Parser().parsestr(z.read(name).decode())


RELEASE_BRANCH = "main"


def require_release_branch(what: str) -> None:
    """Stop unless the checkout is the release branch (a detached HEAD is not)."""
    branch = run("git", "branch", "--show-current", capture=True).strip()
    if branch != RELEASE_BRANCH:
        on = f"on {branch!r}" if branch else "on a detached HEAD"
        sys.exit(
            f"{what} is only done from {RELEASE_BRANCH!r}, and this is {on}. "
            f"Merge into {RELEASE_BRANCH}, `git switch {RELEASE_BRANCH}`, then run it again."
            + (
                " (`build --working-tree` tries a build anywhere.)"
                if what == "A release build"
                else ""
            )
        )


def release_dir(version: str) -> Path:
    return DIST / f"release-{version}"


# -- version, bump ---------------------------------------------------------------------------------------------------


def cmd_version(_args) -> None:
    packages = load_packages()
    for p in packages:
        print(f"{p.version:>10}  {p.name}")
    versions = {p.version for p in packages}
    print(
        f"\n{len(packages)} packages, "
        + ("all at " + versions.pop() if len(versions) == 1 else "NOT at one version")
    )


def cmd_bump(args) -> None:
    new = args.new_version
    if not re.fullmatch(r"\d+\.\d+\.\d+((a|b|rc)\d+|\.post\d+|\.dev\d+)?", new):
        sys.exit(f"{new!r} is not a version (e.g. 0.2.0, 0.2.0rc1)")
    for p in load_packages():
        text = p.pyproject.read_text()
        changed = re.sub(
            r'(?m)^version = "[^"]*"$', f'version = "{new}"', text, count=1
        )
        if changed == text and p.version != new:
            sys.exit(f"Could not find the version line in {p.pyproject}")
        p.pyproject.write_text(changed)
    say(f"Every package is now {new}; updating uv.lock")
    run("uv", "lock")
    print(
        "Commit the change (and tag it, e.g. `git tag v"
        + new
        + "`) before `build`: build works from HEAD."
    )


# -- build -----------------------------------------------------------------------------------------------------------


def pin_own_dependencies(pyproject: Path, names: set[str], version: str) -> None:
    """Write `"pangloss-core==<version>"` for every plain `"pangloss-core"` among the dependencies and extras of
    [project] (the dependency groups are not part of what is published, and are left)."""
    lines = pyproject.read_text().splitlines(keepends=True)
    section = None
    out = []
    for line in lines:
        header = re.match(r"\s*\[([^\[\]]+)\]\s*$", line)
        if header:
            section = header.group(1).strip()
        # (only the items of a list: `name = "pangloss-core"` is not a requirement)
        elif section in ("project", "project.optional-dependencies") and (
            line.lstrip().startswith('"') or re.search(r"=\s*\[", line)
        ):
            line = re.sub(
                r'"([A-Za-z0-9_.-]+)(\[[^\]]*\])?"',
                lambda m: (
                    f'"{m.group(1)}{m.group(2) or ""}=={version}"'
                    if m.group(1).lower().replace("_", "-") in names
                    else m.group(0)
                ),
                line,
            )
        out.append(line)
    pyproject.write_text("".join(out))


def check_built(packages: list[Package], out: Path, version: str) -> list[str]:
    """What is wrong with what was built (an empty list when nothing is)."""
    problems = []
    names = {p.name for p in packages}
    for p in packages:
        stem = f"{p.module}-{version}"
        wheel, sdist = out / f"{stem}-py3-none-any.whl", out / f"{stem}.tar.gz"
        for archive in (wheel, sdist):
            if not archive.exists():
                problems.append(f"{p.name}: {archive.name} was not built")
                continue
            bad = sorted({f for f in files_of(archive) if FORBIDDEN.search(f)})
            if bad:
                problems.append(
                    f"{archive.name} holds {len(bad)} files it should not, e.g. {bad[0]}"
                )
        if not wheel.exists():
            continue
        files = files_of(wheel)
        if not any(f.startswith(f"{p.module}/") for f in files):
            problems.append(f"{wheel.name} has no {p.module}/ package")
        for requirement in metadata_of(wheel).get_all("Requires-Dist") or []:
            name = _requirement_name(requirement)
            if name in names and f"=={version}" not in requirement.replace(" ", ""):
                problems.append(
                    f"{wheel.name} requires {requirement!r}, not pinned to {version}"
                )
    return problems


def smoke_install(packages: list[Package], out: Path) -> None:
    """Install every wheel into a new environment (third-party packages from PyPI) and import every package."""
    with tempfile.TemporaryDirectory(prefix="pangloss-smoke-") as tmp:
        venv = Path(tmp) / "venv"
        python = venv / "bin" / "python"
        requires_python = tomllib.loads(packages[0].pyproject.read_text())["project"][
            "requires-python"
        ]
        run("uv", "venv", "--quiet", "--python", requires_python.lstrip(">=~ "), venv)
        wheels = sorted(out.glob("*.whl"))
        run("uv", "pip", "install", "--quiet", "--python", python, *wheels)
        # (imported from the temporary directory, so that nothing of the repository is on the path)
        modules = [p.module for p in packages]
        script = (
            "import importlib, sys\n"
            "bad = []\n"
            f"for m in {modules!r}:\n"
            "    try:\n"
            "        f = importlib.import_module(m).__file__\n"
            "        assert 'site-packages' in f, f'{m} came from {f}'\n"
            "    except Exception as e:\n"
            "        bad.append(f'{m}: {type(e).__name__}: {e}')\n"
            "print('\\n'.join(bad)); sys.exit(1 if bad else 0)\n"
        )
        result = subprocess.run(
            [python, "-I", "-c", script], cwd=tmp, text=True, capture_output=True
        )
        if result.returncode != 0:
            sys.exit(
                "Some packages do not import once installed:\n"
                + result.stdout
                + result.stderr
            )
        # every console script's target is there; only `pangloss --help` is run (`pangloss-lsp` takes no --help: it
        # starts the server and waits on stdin)
        targets = {c: target for p in packages for c, target in p.scripts.items()}
        check = (
            "import importlib\n"
            f"for c, t in {targets!r}.items():\n"
            "    module, _, attr = t.partition(':')\n"
            "    assert callable(getattr(importlib.import_module(module), attr)), c\n"
        )
        run(python, "-I", "-c", check, cwd=Path(tmp), capture=True)
        if "pangloss" in targets:
            run(venv / "bin" / "pangloss", "--help", cwd=Path(tmp), capture=True)
        print(
            f"  {len(wheels)} wheels installed into Python {requires_python}, every package imports, the scripts"
            f" ({', '.join(targets)}) are there, and `pangloss --help` runs"
        )


def cmd_build(args) -> None:
    packages = load_packages()
    version = single_version(packages)
    names = {p.name for p in packages}
    out = release_dir(version)

    dirty = bool(
        run(
            "git", "status", "--porcelain", "--untracked-files=no", capture=True
        ).strip()
    )
    head = run("git", "rev-parse", "--short", "HEAD", capture=True).strip()
    if args.working_tree:
        source = f"{head}+changes" if dirty else head
        say(
            "Building the working tree (as a commit of everything would be): only for trying, not for a release"
        )
    else:
        require_release_branch("A release build")
        source = head
        if dirty:
            say(
                "Warning: there are uncommitted changes; they are not in the build (it is made from HEAD)"
            )

    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)

    with tempfile.TemporaryDirectory(prefix="pangloss-release-") as tmp:
        tree = Path(tmp) / "tree"
        tree.mkdir()
        say(f"Exporting {source} to a scratch copy")
        if args.working_tree:
            # (the tracked files as they are, and the new ones git does not ignore; deleted ones left out)
            listed = run(
                "git",
                "ls-files",
                "-z",
                "--cached",
                "--others",
                "--exclude-standard",
                capture=True,
            ).split("\0")
            for name in filter(None, listed):
                src = ROOT / name
                if src.is_file():
                    (tree / name).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src, tree / name)
        else:
            archive = Path(tmp) / "head.tar"
            run("git", "archive", "--format=tar", "-o", archive, "HEAD")
            with tarfile.open(archive) as t:
                t.extractall(tree, filter="data")

        say(f"Pinning the packages to each other at {version}")
        for p in load_packages(tree / "packages"):
            pin_own_dependencies(p.pyproject, names, version)

        say(f"Building {len(packages)} packages")
        # (with the workspace's sources: `--no-sources` would look for the not yet published packages on PyPI)
        run("uv", "build", "--all-packages", "--quiet", "-o", out, cwd=tree)

    (out / "BUILT_FROM").write_text(f"{source}\n")
    (out / ".gitignore").write_text("*\n")

    say("Checking the files")
    problems = check_built(packages, out, version)
    if problems:
        sys.exit("The build is not fit to publish:\n  " + "\n  ".join(problems))
    print(
        f"  {len(packages)} wheels and {len(packages)} sdists, nothing stray, every pin at {version}"
    )

    if not args.no_install:
        say("Installing them into a fresh environment")
        smoke_install(packages, out)

    say(f"Built {version} from {source} into {out.relative_to(ROOT)}")
    print(
        "Next: `uv run scripts/release.py publish` (a dry run), then `publish --test`, then `publish --pypi`."
    )


# -- publish ---------------------------------------------------------------------------------------------------------


def cmd_publish(args) -> None:
    packages = load_packages()
    version = single_version(packages)
    out = release_dir(version)
    if not out.exists():
        sys.exit(f"Nothing built for {version}: run `build` first.")
    problems = check_built(packages, out, version)
    if problems:
        sys.exit("The build is not fit to publish:\n  " + "\n  ".join(problems))
    if args.test or args.pypi:
        require_release_branch("An upload")
    head = run("git", "rev-parse", "--short", "HEAD", capture=True).strip()
    built_from = (out / "BUILT_FROM").read_text().strip()
    if built_from != head:
        if args.test or args.pypi:
            sys.exit(
                f"{out.name} was built from {built_from}, not from HEAD ({head}) on {RELEASE_BRANCH}: "
                "`build` again, then upload."
            )
        say(f"Warning: {out.name} was built from {built_from}, HEAD is now {head}")

    target = "pypi" if args.pypi else "test" if args.test else None
    publish_url, base_url = INDEXES[target or "pypi"]
    where = {"pypi": "PyPI", "test": "TestPyPI", None: "PyPI (dry run)"}[target]

    to_upload = []
    for p in packages:
        if on_index(p.name, version, base_url):
            print(f"  {p.name} {version} is already on {where.split()[0]}: skipped")
        else:
            to_upload.append(p)
    if not to_upload:
        say("Nothing left to upload.")
        return

    if target and not args.yes:
        print(f"\nAbout to upload {len(to_upload)} packages at {version} to {where}:")
        print("  " + ", ".join(p.name for p in to_upload))
        if input("Type the version to go on: ").strip() != version:
            sys.exit("Stopped; nothing uploaded.")

    for p in to_upload:
        stem = f"{p.module}-{version}"
        files = [out / f"{stem}-py3-none-any.whl", out / f"{stem}.tar.gz"]
        say(f"{'Uploading' if target else 'Dry run of'} {p.name} {version}")
        command = [
            "uv",
            "publish",
            "--publish-url",
            publish_url,
            "--check-url",
            f"{base_url}/simple/",
        ]
        if not target:
            command.append("--dry-run")
        run(*command, *files)

    if target == "pypi":
        say(
            f"Released {version}. Tag it if it is not: git tag v{version} {built_from} && git push origin v{version}"
        )


# -- the command line ------------------------------------------------------------------------------------------------


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    commands = parser.add_subparsers(dest="command", required=True)

    commands.add_parser("version", help="the version of every package").set_defaults(
        func=cmd_version
    )

    bump = commands.add_parser("bump", help="set every package to one version")
    bump.add_argument("new_version")
    bump.set_defaults(func=cmd_bump)

    build = commands.add_parser(
        "build", help="build HEAD into dist/release-<version>/ and check it"
    )
    build.add_argument(
        "--working-tree",
        action="store_true",
        help="build the files as they are now (tracked, and new ones not ignored), not HEAD (to try; it cannot be uploaded)",
    )
    build.add_argument(
        "--no-install",
        action="store_true",
        help="leave out installing the wheels to try them",
    )
    build.set_defaults(func=cmd_build)

    publish = commands.add_parser(
        "publish", help="upload what `build` made (a dry run unless --test or --pypi)"
    )
    to = publish.add_mutually_exclusive_group()
    to.add_argument("--test", action="store_true", help="upload to TestPyPI")
    to.add_argument("--pypi", action="store_true", help="upload to PyPI")
    publish.add_argument(
        "--yes", action="store_true", help="do not ask before uploading"
    )
    publish.set_defaults(func=cmd_publish)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
