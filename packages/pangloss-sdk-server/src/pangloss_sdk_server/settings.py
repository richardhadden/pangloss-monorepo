"""The settings of the SDK builder and server, declared here (`pangloss_core.Setting`) and read from the project's
settings with these defaults (guide/sdk/01-server.md, "Settings")"""

from pathlib import Path

from pangloss_core import Setting

ACCESS = Setting(
    "SDK_ACCESS",
    str,
    "admin",
    'Who may download the SDK: "admin" (administrators), "user" (any logged-in user) or "public" (anyone)',
)
BUILD = Setting(
    "SDK_BUILD",
    str,
    "start",
    'When the SDK is built: "start" (as the server starts, if the models changed) or "off" (by `pangloss sdk build`)',
)
APPS: Setting[list[str] | None] = Setting(
    "SDK_APPS",
    list[str] | None,
    None,
    "The apps that ship; None: every installed app that is not a framework package and declares models",
)
EXCLUDE_APPS = Setting("SDK_EXCLUDE_APPS", list[str], [], "Apps left out of the SDK")
NAME: Setting[str | None] = Setting(
    "SDK_NAME",
    str | None,
    None,
    'The distribution name of the SDK; None: "<PROJECT_NAME>-sdk"',
)
REQUIREMENT: Setting[str | None] = Setting(
    "SDK_REQUIREMENT",
    str | None,
    None,
    'What the SDK requires of the client library; None: "pangloss-sdk==<this version>"',
)
EXTRA_REQUIREMENTS = Setting(
    "SDK_EXTRA_REQUIREMENTS", list[str], [], "More requirements of the SDK"
)
OUTPUT = Setting(
    "SDK_OUTPUT",
    str | Path,
    ".pangloss/sdk",
    "Where the SDK is built (and its bare git repository kept); relative to the project's directory",
)
TYPECHECK = Setting(
    "SDK_TYPECHECK",
    str,
    "auto",
    'Whether the stubs are type-checked with `ty` when a build is made: "auto" (if `ty` is installed), "required" '
    'or "off"',
)
STALE_WRITES = Setting(
    "SDK_STALE_WRITES",
    str,
    "refuse",
    'A write from a client whose models are older than the server\'s: "refuse" (409) or "warn" (let through)',
)
ROOT: Setting[str | Path | None] = Setting(
    "SDK_ROOT",
    str | Path | None,
    None,
    "The project's directory; None: found from the working directory (`[tool.pangloss]` in pyproject.toml)",
)
